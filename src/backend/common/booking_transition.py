"""B2 cascade safeguards: atomic booking-level status transitions that touch linked visits.

Used by the direct status paths that previously cascaded to visits one write at a time:

* admin bulk ``CANCELLED`` and review-handler ``CANCELLED`` (direct cancellation), and
* "Back to Approved" (``ASSIGNED -> APPROVED``) from either path (visit reset).

``plan_transition`` re-reads the booking with a strongly consistent read (the caller's copy may
be a stale eventually consistent read) and reads its linked visits (``common.visit_links``) the
same way. It refuses, before anything is written, when a visit is in progress, any linked visit
is missing, unreadable or has an unverifiable tenant tag or status, the booking has no
verifiable owner, or the transaction would exceed DynamoDB limits.

``commit_transition`` then writes the booking and every eligible visit in ONE
``TransactWriteItems`` call. Each operand re-checks, inside the transaction, what the plan
observed: the booking's status, tenant tag, visit links and assigned staff identity; each visit's
status, tenant tag, assigned staff identity, and that it is still not started and not
completed. If any condition fails, nothing is written. A required booking transition is never
split into several transactions.

Completed visits and confirmed other-tenant records are never written. Only ``Update``
operands are used, so the transaction needs ``dynamodb:UpdateItem`` only (no
``dynamodb:ConditionCheckItem``).

Assignment contract (authoritative, from the review handler's "rollback" rule): a reset clears
the booking's and every reset visit's staff identity and display labels
(``ASSIGNMENT_ATTRS``). Completed visits keep their staff history.

External effects (calendar cleanup, notifications) run only after a successful commit and stay
separately fallible; callers report them, never roll the booking back. A direct cancellation
stores its own ``direct_cancellation_id`` (notification claim key) and the staff identity that was
committed, so a recovery re-run (``recover_direct_cancellation``) can finish calendar cleanup and
an unsent notice without a second business action and without a duplicate notice (per-recipient
claims in the notification service).
"""
import json
import uuid
from decimal import Decimal

from common.tenant_read_scope import effective_record_company
from common.visit_links import resolve_linked_visit_ids

# DynamoDB TransactWriteItems limits (documented service quotas).
MAX_TRANSACTION_ACTIONS = 100
MAX_TRANSACTION_BYTES = 4 * 1024 * 1024
# Safety margin for request overhead the estimate does not model exactly.
TRANSACTION_BYTES_BUDGET = int(MAX_TRANSACTION_BYTES * 0.9)

CANCEL = 'CANCEL'
RESET = 'RESET'

CODE_IN_PROGRESS = 'BOOKING_VISIT_IN_PROGRESS'
CODE_STATE_UNKNOWN = 'BOOKING_VISIT_STATE_UNKNOWN'
CODE_TOO_LARGE = 'BOOKING_TRANSITION_TOO_LARGE'
CODE_STATE_CHANGED = 'BOOKING_STATE_CHANGED'
CODE_CANCELLATION_PENDING = 'BOOKING_CANCELLATION_PENDING'
CODE_ALREADY_CANCELLED = 'BOOKING_ALREADY_CANCELLED'
CODE_COMMIT_FAILED = 'BOOKING_TRANSITION_FAILED'
CODE_ALREADY_APPROVED = 'BOOKING_ALREADY_APPROVED'

MESSAGES = {
    CODE_IN_PROGRESS: "A visit for this booking is in progress. Complete it before changing the booking.",
    CODE_STATE_UNKNOWN: "The state of this booking's visits could not be confirmed, so nothing was changed.",
    CODE_TOO_LARGE: "This booking has too many visits to change in one step, so nothing was changed. "
                    "Contact support.",
    CODE_STATE_CHANGED: "This booking or one of its visits changed while it was being updated, so nothing "
                        "was changed. Reload and try again.",
    CODE_CANCELLATION_PENDING: "This booking has a pending cancellation request. Use the cancellation "
                               "decision instead.",
    CODE_ALREADY_CANCELLED: "This booking is already cancelled. Nothing was changed.",
    CODE_COMMIT_FAILED: "This booking could not be changed, so nothing was changed. Try again.",
    CODE_ALREADY_APPROVED: "This booking is already approved. Nothing was changed.",
}

# Staff identity and display labels written by assignment (parent and visit records).
ASSIGNMENT_ATTRS = ('worker_id', 'worker_name', 'assigned_at', 'assigned_to_email', 'assigned_to_name')
# Identity attributes pinned inside the transaction (the notice recipient is resolved from them).
_PINNED_STAFF_ATTRS = (('worker_id', '#wid', ':wid'), ('assigned_to_email', '#ate', ':ate'))

_ABSENT = object()
_CANCELLABLE_FROM = frozenset({'JOB_CREATED', 'APPROVED', 'ASSIGNED'})
_RESETTABLE_FROM = frozenset({'ASSIGNED'})
_RESET_TARGET = 'JOB_CREATED'
_CANCEL_TARGET = 'CANCELLED'


class TransitionRefused(Exception):
    """Refused before any write. ``code`` is one of the CODE_* constants."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code
        self.message = MESSAGES[code]


def _is_completed(job):
    return job.get('status') == 'COMPLETED' or bool(job.get('completed_at'))


def _is_in_progress(job):
    return (bool(job.get('started_at')) and not job.get('completed_at')
            and job.get('status') not in ('COMPLETED', 'CANCELLED'))


def _approx_size(value):
    """Conservative byte estimate of a native operand (JSON of its parameters)."""
    def default(v):
        if isinstance(v, Decimal):
            return str(v)
        if isinstance(v, (set, frozenset)):
            return sorted(v, key=str)
        return str(v)
    return len(json.dumps(value, default=default).encode('utf-8'))


def _pin(condition_parts, names, values, attr, name_key, value_key, observed):
    """Condition that the attribute still holds the observed value (or is still absent)."""
    names[name_key] = attr
    if observed is _ABSENT:
        condition_parts.append(f"attribute_not_exists({name_key})")
    elif observed is None:
        condition_parts.append(f"attribute_type({name_key}, :nul_t)")
        values[":nul_t"] = "NULL"
    else:
        condition_parts.append(f"{name_key} = {value_key}")
        values[value_key] = observed


def _strong_read(table, pk, sk):
    resp = table.get_item(Key={'PK': pk, 'SK': sk}, ConsistentRead=True)
    item = resp.get('Item') if isinstance(resp, dict) else None
    return item if isinstance(item, dict) and item else None


def plan_transition(table, parent, request_id, client_id, kind):
    """Read and classify the booking and its visits. Raises TransitionRefused before any write.

    ``parent`` is the caller's (possibly stale) copy. The booking is re-read with a strongly
    consistent read, which becomes the authoritative snapshot (``plan["parent"]``); a caller copy
    that disagrees on status or tenant is refused as changed, and a booking that is already
    ``CANCELLED`` raises CODE_ALREADY_CANCELLED so callers can run the repeat/recovery path.
    """
    if kind not in (CANCEL, RESET):
        raise ValueError(kind)
    if not isinstance(parent, dict) or not parent:
        raise TransitionRefused(CODE_STATE_UNKNOWN)
    try:
        fresh = _strong_read(table, f"REQ#{request_id}", f"CLIENT#{client_id}")
    except Exception as read_err:
        print(f"WARNING: [BookingTransition] booking unreadable: {type(read_err).__name__}")
        raise TransitionRefused(CODE_STATE_UNKNOWN)
    if fresh is None:
        raise TransitionRefused(CODE_STATE_UNKNOWN)
    if fresh.get('status') == 'CANCELLATION_REQUESTED':
        raise TransitionRefused(CODE_CANCELLATION_PENDING)
    if kind == CANCEL and fresh.get('status') == 'CANCELLED':
        raise TransitionRefused(CODE_ALREADY_CANCELLED)
    if (fresh.get('status') != parent.get('status')
            or fresh.get('company_id', _ABSENT) != parent.get('company_id', _ABSENT)):
        raise TransitionRefused(CODE_STATE_CHANGED)
    parent = fresh
    owner = effective_record_company(parent)
    if owner is None:
        raise TransitionRefused(CODE_STATE_UNKNOWN)
    ids = resolve_linked_visit_ids(parent)
    if ids is None:
        raise TransitionRefused(CODE_STATE_UNKNOWN)

    plan = {"kind": kind, "owner": owner, "request_id": request_id, "client_id": client_id,
            "parent": parent, "jobs": {}, "updates": [], "preserved": [], "unchanged": [],
            "foreign": []}
    for jid in ids:
        try:
            job = _strong_read(table, f"JOB#{jid}", f"REQ#{request_id}")
        except Exception as read_err:
            print(f"WARNING: [BookingTransition] visit unreadable: {type(read_err).__name__}")
            raise TransitionRefused(CODE_STATE_UNKNOWN)
        if job is None:
            raise TransitionRefused(CODE_STATE_UNKNOWN)
        job_owner = effective_record_company(job)
        if job_owner is None:
            raise TransitionRefused(CODE_STATE_UNKNOWN)
        if job_owner != owner:
            plan["foreign"].append(jid)          # confirmed unrelated record: never touched
            continue
        linked_request = job.get('request_id', _ABSENT)
        if linked_request is not _ABSENT and linked_request != request_id:
            raise TransitionRefused(CODE_STATE_UNKNOWN)   # not this booking's visit
        plan["jobs"][jid] = job
        if _is_in_progress(job):
            raise TransitionRefused(CODE_IN_PROGRESS)
        if _is_completed(job):
            plan["preserved"].append(jid)
            continue
        status = job.get('status')
        if not isinstance(status, str) or not status:
            raise TransitionRefused(CODE_STATE_UNKNOWN)
        if kind == CANCEL:
            if status == _CANCEL_TARGET:
                plan["unchanged"].append(jid)
            elif status in _CANCELLABLE_FROM:
                plan["updates"].append(jid)
            else:
                raise TransitionRefused(CODE_STATE_UNKNOWN)
        else:
            if status in _RESETTABLE_FROM:
                plan["updates"].append(jid)
            elif status in ('JOB_CREATED', 'APPROVED', 'CANCELLED'):
                plan["unchanged"].append(jid)    # never resurrect a cancelled visit
            else:
                raise TransitionRefused(CODE_STATE_UNKNOWN)
    return plan


def build_transaction(table_name, plan, parent_set, parent_remove, audit_entry, actor, now):
    """TransactWriteItems operands for the plan, after the explicit size/count checks.

    ``parent_set`` maps attribute names to native values set on the booking (status included);
    ``parent_remove`` lists attributes removed from it.
    """
    parent = plan["parent"]
    request_id, client_id = plan["request_id"], plan["client_id"]

    names = {"#stat": "status"}
    values = {":obs_stat": parent.get('status'), ":empty_list": [], ":audit": [audit_entry]}
    sets = ["audit_log = list_append(if_not_exists(audit_log, :empty_list), :audit)"]
    for i, (attr, val) in enumerate(sorted(parent_set.items())):
        names[f"#p{i}"] = attr
        values[f":p{i}"] = val
        sets.append(f"#p{i} = :p{i}")
    expr = "SET " + ", ".join(sets)
    if parent_remove:
        removes = []
        for i, attr in enumerate(parent_remove):
            names[f"#r{i}"] = attr
            removes.append(f"#r{i}")
        expr += " REMOVE " + ", ".join(removes)
    cond = ["attribute_exists(PK)", "#stat = :obs_stat"]
    _pin(cond, names, values, 'company_id', '#cid', ':cid', parent.get('company_id', _ABSENT))
    _pin(cond, names, values, 'job_ids', '#jids', ':jids', parent.get('job_ids', _ABSENT))
    _pin(cond, names, values, 'job_id', '#jid', ':jid', parent.get('job_id', _ABSENT))
    for attr, nk, vk in _PINNED_STAFF_ATTRS:
        _pin(cond, names, values, attr, nk, vk, parent.get(attr, _ABSENT))
    items = [{"Update": {
        "TableName": table_name,
        "Key": {'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
        "UpdateExpression": expr,
        "ConditionExpression": " AND ".join(cond),
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": values,
    }}]

    target = _CANCEL_TARGET if plan["kind"] == CANCEL else _RESET_TARGET
    for jid in plan["updates"]:
        job = plan["jobs"][jid]
        jnames = {"#stat": "status", "#sat": "started_at", "#cat": "completed_at"}
        jvalues = {":s": target, ":obs": job.get('status'), ":now": now, ":ub": actor,
                   ":nul": "NULL", ":blank": ""}
        jexpr = "SET #stat = :s, updated_at = :now, updated_by = :ub"
        if plan["kind"] == RESET:
            removes = []
            for i, attr in enumerate(ASSIGNMENT_ATTRS):
                jnames[f"#r{i}"] = attr
                removes.append(f"#r{i}")
            jexpr += " REMOVE " + ", ".join(removes)
        jcond = ["attribute_exists(PK)", "#stat = :obs",
                 "(attribute_not_exists(#sat) OR attribute_type(#sat, :nul) OR #sat = :blank)",
                 "(attribute_not_exists(#cat) OR attribute_type(#cat, :nul) OR #cat = :blank)"]
        _pin(jcond, jnames, jvalues, 'company_id', '#cid', ':cid', job.get('company_id', _ABSENT))
        for attr, nk, vk in _PINNED_STAFF_ATTRS:
            _pin(jcond, jnames, jvalues, attr, nk, vk, job.get(attr, _ABSENT))
        items.append({"Update": {
            "TableName": table_name,
            "Key": {'PK': f"JOB#{jid}", 'SK': f"REQ#{request_id}"},
            "UpdateExpression": jexpr,
            "ConditionExpression": " AND ".join(jcond),
            "ExpressionAttributeNames": jnames,
            "ExpressionAttributeValues": jvalues,
        }})

    if len(items) > MAX_TRANSACTION_ACTIONS:
        raise TransitionRefused(CODE_TOO_LARGE)
    if sum(_approx_size(i) for i in items) > TRANSACTION_BYTES_BUDGET:
        raise TransitionRefused(CODE_TOO_LARGE)
    return items


def commit_transition(table, items):
    """One TransactWriteItems call. Returns None on success or a CODE_* on a refused commit.

    A cancelled transaction writes nothing. Native operands: ``table`` is a boto3 resource
    Table whose ``meta.client`` serializes values itself.
    """
    try:
        table.meta.client.transact_write_items(TransactItems=items)
        return None
    except Exception as exc:
        code = getattr(exc, 'response', {}).get('Error', {}).get('Code') if hasattr(exc, 'response') else None
        print(f"WARNING: [BookingTransition] transaction not committed: {code or type(exc).__name__}")
        if code in ('TransactionCanceledException', 'ConditionalCheckFailedException'):
            return CODE_STATE_CHANGED
        raise


def new_direct_cancellation_id():
    """Stable identity of one direct cancellation (notification dedup and recovery)."""
    return str(uuid.uuid4())


def transition_kind(current_status, new_status):
    """CANCEL for a direct cancellation, RESET for Back to Approved, else None (unchanged path)."""
    cur = str(current_status or '').strip().upper()
    new = str(new_status or '').strip().upper()
    if new == 'CANCELLED' and cur != 'CANCELLED':
        return CANCEL
    if cur == 'ASSIGNED' and new == 'APPROVED':
        return RESET
    return None


def committed_parent(plan):
    """The booking as it is after the transaction (the snapshot the follow-ups must use)."""
    parent = dict(plan["parent"])
    if plan["kind"] == RESET:
        for attr in ASSIGNMENT_ATTRS:
            parent.pop(attr, None)
        parent['status'] = 'APPROVED'
    else:
        parent['status'] = 'CANCELLED'
    return parent


def prepare(table, parent, request_id, client_id, kind, new_status, actor, now, audit_entry,
            remove_parent_worker=True):
    """Plan and build one booking transition. Raises TransitionRefused before any write.

    Returns ``(items, plan, direct_cancellation_id)``; the id is None for a RESET.
    ``remove_parent_worker`` is kept for caller compatibility: a reset always clears the
    booking's staff identity (the authoritative assignment contract).
    """
    plan = plan_transition(table, parent, request_id, client_id, kind)
    parent_set = {'status': new_status, 'updated_at': now, 'updated_by': actor}
    direct_id = None
    remove = []
    if kind == CANCEL:
        direct_id = new_direct_cancellation_id()
        parent_set['direct_cancellation_id'] = direct_id
        committed_worker = plan["parent"].get('worker_id')
        if isinstance(committed_worker, str) and committed_worker:
            # The staff identity this cancellation was committed against (recovery notices).
            parent_set['direct_cancellation_worker_id'] = committed_worker
    else:
        remove = [a for a in ASSIGNMENT_ATTRS if a in plan["parent"]]
    items = build_transaction(table.name, plan, parent_set, remove, audit_entry, actor, now)
    return items, plan, direct_id


def direct_cancel_followups(parent_snapshot, request_id, client_id, direct_id, notify, recovery=False,
                            plan=None):
    """After a committed direct cancellation (or a recovery re-run): calendar cleanup with the
    cancellation decision's rules, then at most one VISIT_CANCELLED per recipient for this
    direct cancellation (``notify`` None skips the notice).

    The notice is keyed by ``direct-<id>``, so the notification service's per-recipient claims
    make a recovery re-run send only what was never delivered. In recovery the staff recipient is
    the identity committed with the cancellation, never whoever is assigned now.

    Every step is separately fallible; failures are recorded as safe follow-up codes on the
    booking and returned, never rolled back. Returns the list of safe warning entries.
    """
    from common.followup_failures import followup_failure
    from handlers.cancellation_handler import (
        cleanup_cancelled_booking_calendar, record_sync_failure, _log_failure)
    warnings = []

    def note_failure(kind, code, exc=None):
        entry = followup_failure(kind, code)
        _log_failure(entry["code"], exc)
        record_sync_failure(request_id, client_id, entry)
        warnings.append(entry)

    try:
        cleanup_cancelled_booking_calendar(parent_snapshot, request_id, client_id, note_failure)
    except Exception as ex:
        note_failure("GOOGLE_CALENDAR", "CALENDAR_CLEANUP_FAILED", ex)
    if notify is not None and direct_id:
        record = dict(parent_snapshot)
        record['status'] = 'CANCELLED'
        if recovery:
            stored = parent_snapshot.get('direct_cancellation_worker_id')
            record.pop('assigned_to_email', None)
            record.pop('assigned_to_name', None)
            if isinstance(stored, str) and stored:
                record['worker_id'] = stored
            else:
                record.pop('worker_id', None)
        # The notification claim key: one notice per recipient per direct cancellation.
        record['cancellation_request_id'] = f"direct-{direct_id}"
        # N2: the committed plan names exactly the visits this cancellation cancelled. A
        # recovery re-run has no plan, so its notice omits dates (neutral wording).
        from common.notifications import cancellation_summary as csum
        record['cancellation_summary'] = (csum.from_transition_plan(plan, source='DIRECT')
                                          if plan is not None and not recovery else csum.unknown('DIRECT'))
        try:
            result = notify('VISIT_CANCELLED', record)
            if isinstance(result, dict) and result.get('success') is False:
                note_failure("NOTIFICATION", "NOTIFICATION_FAILED")
        except Exception as ex:
            note_failure("NOTIFICATION", "NOTIFICATION_FAILED", ex)
    return warnings


def recover_direct_cancellation(table, parent_hint, request_id, client_id, notify):
    """Repeat of an already-applied direct cancellation: no booking write, no audit entry, no
    new cancellation identity. Re-runs the idempotent calendar cleanup and, for a direct
    cancellation, the claim-keyed notice so an interrupted follow-up completes without another
    business action. Returns the warnings list, or None when the booking is not (or no longer)
    a cancelled booking of the same tenant, so the caller must not treat it as a repeat.
    """
    try:
        fresh = _strong_read(table, f"REQ#{request_id}", f"CLIENT#{client_id}")
    except Exception as read_err:
        print(f"WARNING: [BookingTransition] recovery read failed: {type(read_err).__name__}")
        return None
    if fresh is None or fresh.get('status') != 'CANCELLED':
        return None
    if effective_record_company(fresh) != effective_record_company(parent_hint):
        return None
    direct_id = fresh.get('direct_cancellation_id')
    direct_id = direct_id if isinstance(direct_id, str) and direct_id else None
    return direct_cancel_followups(fresh, request_id, client_id, direct_id, notify, recovery=True)
