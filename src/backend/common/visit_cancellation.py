"""A single visit cancelled on its own (admin bulk on a JOB record) with a stable operation identity.

Each successful cancellation of one visit mints ``visit_cancellation_id`` in the SAME conditional
write that sets the visit to CANCELLED. The write only succeeds while the visit is still exactly the
lifecycle that was read: same status (never CANCELLED), not started and not completed, same tenant
tag, same assigned staff (the notice recipient), and the same ``updated_at`` / cancellation id (so a
stale cancel cannot hit a visit that was cancelled and restored meanwhile). A visit that is completed
or in progress is refused before any write and keeps its calendar event. The notice is keyed per
recipient by ``visit-<job_id>-<visit_cancellation_id>``, so:

- different visits of one booking, cancelled seconds apart, each get their own notice (the booking-
  wide 5-minute window no longer applies to them);
- a retry or a concurrent duplicate of the same cancellation finds the stored id and reuses the same
  key, so the per-recipient send claims deliver at most once and re-send only what failed;
- a later, separate cancellation cycle of the same visit (after it was restored) mints a new id.

A legacy visit already CANCELLED without an id is never re-notified from here.
"""
import uuid

from boto3.dynamodb.conditions import Attr

from common.notifications import cancellation_summary as cs

CANCELLED = 'CANCELLED'
OUTCOME_CANCELLED = 'CANCELLED_NOW'
OUTCOME_REPEAT = 'ALREADY_CANCELLED'
OUTCOME_REPEAT_LEGACY = 'ALREADY_CANCELLED_LEGACY'
OUTCOME_FAILED = 'FAILED'
OUTCOME_REFUSED_COMPLETED = 'REFUSED_COMPLETED'
OUTCOME_REFUSED_IN_PROGRESS = 'REFUSED_IN_PROGRESS'
OUTCOME_REFUSED_UNKNOWN = 'REFUSED_STATE_UNKNOWN'
REFUSED_OUTCOMES = frozenset({OUTCOME_REFUSED_COMPLETED, OUTCOME_REFUSED_IN_PROGRESS, OUTCOME_REFUSED_UNKNOWN})
REFUSAL_MESSAGES = {
    OUTCOME_REFUSED_COMPLETED: "This visit is completed and cannot be cancelled. Nothing was changed.",
    OUTCOME_REFUSED_IN_PROGRESS: "This visit has started and cannot be cancelled. Nothing was changed.",
    OUTCOME_REFUSED_UNKNOWN: "This visit's status could not be confirmed, so nothing was changed.",
}

# Attributes whose observed value must be unchanged at write time. worker_id / assigned_to_email
# resolve the staff recipient of the notice; updated_at and visit_cancellation_id identify the
# lifecycle that was read (a restore or any status write changes updated_at).
_PINNED_ATTRS = ('worker_id', 'assigned_to_email', 'updated_at', 'visit_cancellation_id')
_ABSENT = object()


def notice_key(job_id, op_id):
    return f"visit-{job_id}-{op_id}"


def _job_id(job, pk):
    jid = job.get('job_id') if isinstance(job, dict) else None
    if isinstance(jid, str) and jid:
        return jid
    return pk[len('JOB#'):] if isinstance(pk, str) and pk.startswith('JOB#') else None


def _blank(value):
    return value is None or value == ''


def _refusal(job):
    """The refusal outcome for a visit that must not be cancelled on its own, else None."""
    status = job.get('status')
    if job.get('completed_at') or status == 'COMPLETED':
        return OUTCOME_REFUSED_COMPLETED
    if job.get('started_at') or status == 'IN_PROGRESS':
        return OUTCOME_REFUSED_IN_PROGRESS
    if not isinstance(status, str) or not status:
        return OUTCOME_REFUSED_UNKNOWN
    return None


def _unset(attr):
    return Attr(attr).not_exists() | Attr(attr).attribute_type('NULL') | Attr(attr).eq('')


def _pin(attr, observed):
    if observed is _ABSENT:
        return Attr(attr).not_exists()
    if observed is None:
        return Attr(attr).attribute_type('NULL')
    return Attr(attr).eq(observed)


def _strong_read(table, pk, sk):
    item = table.get_item(Key={'PK': pk, 'SK': sk}, ConsistentRead=True).get('Item')
    return item if isinstance(item, dict) and item else None


def cancel_single_visit(table, job, pk, sk, actor, now, audit_entry, extra_attrs=None, mint=None):
    """Cancel one visit. Returns ``(outcome, record, op_id)``; ``record`` is the visit after the
    operation (committed state) or None on failure or refusal. Never raises for a refused write.

    A completed, in-progress or status-less visit is refused (``REFUSED_*``) with no write."""
    mint = mint or (lambda: str(uuid.uuid4()))
    if not isinstance(job, dict) or not job:
        return OUTCOME_FAILED, None, None
    if job.get('status') == CANCELLED:
        op_id = job.get('visit_cancellation_id')
        return (OUTCOME_REPEAT, job, op_id) if isinstance(op_id, str) and op_id else (OUTCOME_REPEAT_LEGACY, job, None)
    refused = _refusal(job)
    if refused:
        return refused, None, None
    op_id = mint()
    names = {"#stat": "status", "#vcid": "visit_cancellation_id"}
    values = {":c": CANCELLED, ":vcid": op_id, ":now": now, ":ub": actor,
              ":n": [audit_entry] if audit_entry else [], ":empty": []}
    sets = ["#stat = :c", "#vcid = :vcid", "updated_at = :now", "updated_by = :ub",
            "audit_log = list_append(if_not_exists(audit_log, :empty), :n)"]
    for i, (k, v) in enumerate(sorted((extra_attrs or {}).items())):
        names[f"#x{i}"] = k
        values[f":x{i}"] = v
        sets.append(f"#x{i} = :x{i}")
    # Observed status is a non-empty string other than CANCELLED (checked above), so pinning it
    # also keeps "not already cancelled".
    condition = (Attr('PK').exists() & Attr('status').eq(job['status'])
                 & _unset('started_at') & _unset('completed_at'))
    owner = job.get('company_id')
    condition = condition & (Attr('company_id').eq(owner) if owner is not None else Attr('company_id').not_exists())
    for attr in _PINNED_ATTRS:
        condition = condition & _pin(attr, job.get(attr, _ABSENT))
    try:
        table.update_item(Key={'PK': pk, 'SK': sk}, UpdateExpression="SET " + ", ".join(sets),
                          ConditionExpression=condition, ExpressionAttributeNames=names,
                          ExpressionAttributeValues=values)
    except Exception as exc:
        code = getattr(exc, 'response', {}).get('Error', {}).get('Code') if hasattr(exc, 'response') else None
        if code != 'ConditionalCheckFailedException':
            print(f"ERROR: [VisitCancel] write failed for {pk}: {type(exc).__name__}")
            return OUTCOME_FAILED, None, None
        # Lost a race (or the visit changed): the stored state decides.
        try:
            fresh = _strong_read(table, pk, sk)
        except Exception:
            fresh = None
        if isinstance(fresh, dict) and fresh.get('status') == CANCELLED and fresh.get('company_id') == owner:
            stored = fresh.get('visit_cancellation_id')
            if isinstance(stored, str) and stored:
                return OUTCOME_REPEAT, fresh, stored
            return OUTCOME_REPEAT_LEGACY, fresh, None
        if isinstance(fresh, dict) and fresh.get('company_id') == owner:
            refused = _refusal(fresh)
            if refused in (OUTCOME_REFUSED_COMPLETED, OUTCOME_REFUSED_IN_PROGRESS):
                return refused, None, None             # started or completed meanwhile
        return OUTCOME_FAILED, None, None
    committed = dict(job)
    committed.update({'status': CANCELLED, 'visit_cancellation_id': op_id, 'updated_at': now, 'updated_by': actor})
    committed.update(extra_attrs or {})
    return OUTCOME_CANCELLED, committed, op_id


def notice_record(record, pk, op_id, prev_status=None):
    """The notification record for a single-visit cancellation operation (never for a legacy repeat)."""
    jid = _job_id(record, pk)
    if not jid or not op_id:
        return None
    summary = (cs.for_single_visit(record, prev_status) if prev_status is not None
               else cs.for_cancelled_visit(record))
    return dict(record, cancellation_request_id=notice_key(jid, op_id), cancellation_summary=summary)
