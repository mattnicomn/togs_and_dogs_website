import json
import os
import re
import uuid
import boto3
from botocore.exceptions import ClientError
from datetime import datetime, timezone
from common.db import get_item, update_status, update_item, table
from common.response import success, error, bad_request, internal_error, format_response
from common.status import RequestStatus, is_valid_transition
from common.google_calendar import delete_event
from common.audit import log_action
from common.notifications.service import notify_event
from common.followup_failures import followup_failure, redact_for_log
from common.tenant_read_scope import record_belongs_to_company

# SNS client
sns = boto3.client('sns')


def _staff_sms_enabled():
    """B1B: staff SMS (SNS) is OFF unless STAFF_SMS_ENABLED is exactly 'true'."""
    return os.environ.get('STAFF_SMS_ENABLED', 'false').strip().lower() == 'true'


def _log_failure(code, exc):
    """Sanitized diagnostic log: stable code, exception class and redacted detail only."""
    detail = redact_for_log(exc) if exc is not None else ''
    print(json.dumps({"event": "CANCELLATION_FOLLOWUP_FAILED", "code": code,
                      "error_type": type(exc).__name__ if isinstance(exc, BaseException) else None,
                      "detail": detail}))

# ---------------------------------------------------------------------------
# BE-CANCEL-1: cancellation decision safety contract
# ---------------------------------------------------------------------------
# The only decision literals accepted (exact, case-sensitive).
CANCELLATION_DECISIONS = ('APPROVE', 'DENY')
CANCELLATION_REQUESTED = 'CANCELLATION_REQUESTED'
MAX_DECISION_NOTE_LEN = 500

# D1 Option A: the only statuses that are captured when a client requests
# cancellation and that a DENY may restore. These are exactly the canonical
# predecessors of CANCELLATION_REQUESTED in common.status.REQUEST_TRANSITIONS.
# Anything else (absent, legacy synonyms, CANCELLATION_DENIED, unknown values) is
# never captured and never guessed.
RESTORABLE_PRIOR_STATUSES = frozenset({'APPROVED', 'ASSIGNED'})

# Legacy display synonyms (shared/constants/request-statuses.json) that the web
# client portal still offers "request cancellation" for. Accepted for compatibility,
# but never captured as a prior status: a DENY on such a request fails closed with
# LEGACY_PRIOR_STATUS_UNKNOWN instead of restoring a non-canonical status.
LEGACY_CANCELLABLE_SYNONYMS = frozenset({'BOOKED', 'SCHEDULED', 'JOB_CREATED'})

# A client may request cancellation only from these statuses (plus a repeat request
# while already CANCELLATION_REQUESTED). This mirrors the canonical transition map
# and the web portal's canCancel list; every other status is refused.
CANCELLATION_REQUESTABLE_STATUSES = (
    RESTORABLE_PRIOR_STATUSES | LEGACY_CANCELLABLE_SYNONYMS | {'CANCELLATION_REQUESTED'}
)

PRIOR_STATUS_ATTR = 'cancellation_prior_status'

# BE-CANCEL-1A: server-generated cancellation-cycle identity. A new UUID4 is written
# when a client starts a new cancellation cycle and is never replaced while that cycle
# is pending (cancellation_requested_at is NOT used: a repeat request rewrites it).
# Every decision write is pinned to the cycle it was made against, and the decision
# records which cycle it decided.
CYCLE_ATTR = 'cancellation_request_id'
DECISION_CYCLE_ATTR = 'cancellation_decision_request_id'
_CYCLE_ID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')

# Stable machine-readable classifications returned with 409 responses.
CODE_BOOKING_NOT_CANCELLABLE = 'BOOKING_NOT_CANCELLABLE'
CODE_BOOKING_STATE_UNKNOWN = 'BOOKING_STATE_UNKNOWN'
CODE_STATE_CHANGED = 'CANCELLATION_STATE_CHANGED'
CODE_NOT_PENDING = 'CANCELLATION_NOT_PENDING'
CODE_LEGACY_PRIOR_STATUS_UNKNOWN = 'LEGACY_PRIOR_STATUS_UNKNOWN'
CODE_CYCLE_MISMATCH = 'CANCELLATION_CYCLE_MISMATCH'
CODE_VISIT_IN_PROGRESS = 'CANCELLATION_VISIT_IN_PROGRESS'
CODE_VISIT_STATE_UNKNOWN = 'CANCELLATION_VISIT_STATE_UNKNOWN'
UNKNOWN_VISIT = object()

_ABSENT = object()


def _linked_visit_ids(item):
    """B2: the booking's linked visits per ``common.visit_links`` (None when malformed).

    The APPROVE guard, the cascade (``require_existing``) and calendar cleanup all use this
    one contract, so a visit can never pass the guard and then be skipped by the cascade or
    calendar cleanup (or the reverse).
    """
    from common.visit_links import resolve_linked_visit_ids
    return resolve_linked_visit_ids(item)


def _visits_in_progress(item, request_id):
    """B2: classify this booking's linked visits before a cancellation APPROVE.

    Returns the ids of the booking's own visits that are started but not completed or
    cancelled, plus ``UNKNOWN_VISIT`` for every link whose state cannot be confirmed. Any
    ``UNKNOWN_VISIT`` must refuse the APPROVE before anything is written.

    Each linked JOB is read with a strongly consistent read. A link fails safe
    (``UNKNOWN_VISIT``) when the booking has no verifiable owner, the link data is malformed,
    the read fails, the read returns no item, or the item has no verifiable owner. A JOB
    verifiably owned by another tenant is a confirmed unrelated record: it is not this
    booking's visit, it never blocks, and it is never read further or changed here.
    """
    from common.tenant_read_scope import effective_record_company
    owner = effective_record_company(item)
    if owner is None:
        return [UNKNOWN_VISIT]
    job_ids = _linked_visit_ids(item)
    if job_ids is None:
        return [UNKNOWN_VISIT]
    found = []
    for jid in job_ids:
        try:
            resp = table.get_item(Key={'PK': f"JOB#{jid}", 'SK': f"REQ#{request_id}"},
                                  ConsistentRead=True)
        except Exception as read_err:
            print(f"WARNING: [B2] Visit state unreadable: {type(read_err).__name__}")
            found.append(UNKNOWN_VISIT)
            continue
        job_item = resp.get('Item') if isinstance(resp, dict) else None
        if not isinstance(job_item, dict) or not job_item:
            found.append(UNKNOWN_VISIT)   # a linked visit that cannot be found
            continue
        job_owner = effective_record_company(job_item)
        if job_owner is None:
            found.append(UNKNOWN_VISIT)   # unresolved or corrupted tenant tag
            continue
        if job_owner != owner:
            continue   # confirmed unrelated tenant record: not this booking's visit
        if (job_item.get('started_at') and not job_item.get('completed_at')
                and job_item.get('status') not in ('COMPLETED', 'CANCELLED')):
            found.append(jid)
    return found


def _read_visit_strong(jid, request_id):
    """One linked visit with a strongly consistent read (post-commit calendar cleanup must not
    mistake a just-cancelled visit for an active one). None when missing or unreadable, which
    callers treat as an unverifiable visit (its event is kept)."""
    try:
        resp = table.get_item(Key={'PK': f"JOB#{jid}", 'SK': f"REQ#{request_id}"}, ConsistentRead=True)
    except Exception as read_err:
        print(f"WARNING: [B2] Visit unreadable during calendar cleanup: {type(read_err).__name__}")
        return None
    item = resp.get('Item') if isinstance(resp, dict) else None
    return item if isinstance(item, dict) and item else None


def _linked_visit_snapshot(item, request_id):
    """N2: strongly read this booking's own linked visits, keyed by visit id, so the notice can
    name exactly the visits this cancellation cancelled. Visits of another tenant are left out
    (never this booking's). None when the links or the booking owner are unverifiable; a
    missing or unreadable visit maps to None (the summary then becomes UNKNOWN)."""
    from common.tenant_read_scope import effective_record_company
    try:
        owner = effective_record_company(item)
        job_ids = _linked_visit_ids(item)
    except Exception:
        return None
    if owner is None or job_ids is None:
        return None
    snapshot = {}
    for jid in job_ids:
        job_item = _read_visit_strong(jid, request_id)
        if isinstance(job_item, dict):
            job_owner = effective_record_company(job_item)
            if job_owner is not None and job_owner != owner:
                continue
            if job_owner is None:
                job_item = None
        snapshot[jid] = job_item
    return snapshot


def _conflict(code, message, event, **extra):
    body = {"error": message, "code": code}
    body.update({k: v for k, v in extra.items() if v is not None})
    return format_response(409, body, event)


def _is_conditional_failure(exc):
    return (isinstance(exc, ClientError)
            and exc.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException')


def _consistent_read(request_id, client_id):
    resp = table.get_item(
        Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
        ConsistentRead=True,
    )
    return resp.get('Item')


def handler(event, context):
    try:
        from common.entitlement import require_active_tenant
        block_resp = require_active_tenant(event)
        if block_resp:
            return block_resp

        http_method = event.get('httpMethod')
        path = event.get('path', '')
        body = json.loads(event.get('body', '{}'))

        # 1. Customer Request Path
        if http_method == 'POST' and 'cancel' in path:
            return handle_customer_request(body, event)
        
        # 2. Admin Decision Path
        if http_method == 'PUT' and 'decision' in path:
            return handle_admin_decision(body, event)

        return bad_request("Invalid endpoint for cancellation management", event)

    except Exception as e:
        print(f"Cancellation Handler Error: {type(e).__name__}: {redact_for_log(e)}")
        return internal_error("An unexpected error occurred while processing the cancellation.", event)

def handle_customer_request(body, event):
    request_id = body.get('request_id')
    client_id = body.get('client_id')
    reason = body.get('reason', 'No reason provided.')

    if not request_id or not client_id:
        return bad_request("Missing request_id or client_id", event)

    item = get_item(f"REQ#{request_id}", f"CLIENT#{client_id}")
    if not item:
        return error(403, "Forbidden", event)

    # Release 11E: Post-read tenant ownership validation
    from common.auth import validate_tenant_ownership, get_claims as _get_claims
    try:
        validate_tenant_ownership(item, event)
    except PermissionError:
        _claims = _get_claims(event)
        print(f"SECURITY: Cross-tenant cancel attempt by {_claims.get('email')} for REQ#{request_id}")
        return error(403, "Forbidden", event)

    from common.auth import require_client_booking_access
    try:
        require_client_booking_access(event, item)
    except PermissionError:
        return error(403, "Forbidden", event)

    # BE-CANCEL-1: only an approved/assigned (or legacy-synonym) booking may enter the
    # cancellation flow; finished, closed, early-workflow and denied bookings may not.
    observed_status = item.get('status')
    if not isinstance(observed_status, str) or not observed_status:
        return _conflict(CODE_BOOKING_STATE_UNKNOWN,
                         "This booking's status could not be verified, so cancellation cannot be requested.",
                         event)
    if observed_status not in CANCELLATION_REQUESTABLE_STATUSES:
        return _conflict(CODE_BOOKING_NOT_CANCELLABLE,
                         f"Cancellation cannot be requested for a booking in status {observed_status}.",
                         event, current_status=observed_status)

    # 24-hour warning logic check
    service_start_str = item.get('start_date')
    is_urgent = False
    if service_start_str:
        try:
            # Handle start_date which is often just YYYY-MM-DD for MVP
            if len(service_start_str) == 10:
                # Assume start of day if no time
                start_dt = datetime.fromisoformat(service_start_str).replace(tzinfo=timezone.utc)
            else:
                start_dt = datetime.fromisoformat(service_start_str.replace('Z', '+00:00'))
            
            now = datetime.now(timezone.utc)
            hours_diff = (start_dt - now).total_seconds() / 3600
            if hours_diff < 24:
                is_urgent = True
        except ValueError:
            pass

    # Update record with requested status
    audit_entry = {
        "status": "CANCELLATION_REQUESTED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "by": f"CLIENT#{client_id}",
        "reason": reason
    }

    values = {
        ":s": CANCELLATION_REQUESTED,
        ":r": reason,
        ":t": audit_entry["timestamp"],
        ":b": audit_entry["by"],
        ":a": [audit_entry],
        ":empty_list": [],
        ":observed": observed_status,
        ":cyc": str(uuid.uuid4()),
    }
    names = {"#stat": "status", "#cyc": CYCLE_ATTR}
    set_parts = [
        "#stat = :s", "cancellation_reason = :r", "cancellation_requested_at = :t",
        "cancellation_requested_by = :b", "updated_at = :t",
        "audit_log = list_append(if_not_exists(audit_log, :empty_list), :a)",
    ]
    remove_parts = []
    if observed_status != CANCELLATION_REQUESTED:
        # BE-CANCEL-1A: a new cycle always gets a fresh server-generated identity.
        set_parts.append("#cyc = :cyc")
        remove_parts.append(DECISION_CYCLE_ATTR)
    else:
        # Same pending cycle: never replace its identity (a legacy pending request
        # without one is assigned one once).
        set_parts.append("#cyc = if_not_exists(#cyc, :cyc)")
    if observed_status != CANCELLATION_REQUESTED:
        # A new cancellation cycle. D1 Option A: capture the verified prior
        # status atomically (the write is conditioned on the status we observed).
        # Legacy synonyms are never captured, and any stale prior status or decision
        # from an earlier cycle is cleared so it cannot be reused.
        if observed_status in RESTORABLE_PRIOR_STATUSES:
            set_parts.append(f"{PRIOR_STATUS_ATTR} = :observed")
            set_parts.append("cancellation_prior_status_captured_at = :t")
        else:
            remove_parts.append(PRIOR_STATUS_ATTR)
        remove_parts += ["cancellation_decision", "cancellation_decision_result_status"]
    # else: a repeat request while still pending never replaces the recorded prior status.

    update_expr = "SET " + ", ".join(set_parts)
    if remove_parts:
        update_expr += " REMOVE " + ", ".join(remove_parts)

    try:
        table.update_item(
            Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
            UpdateExpression=update_expr,
            ConditionExpression="#stat = :observed",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except Exception as e:
        if _is_conditional_failure(e):
            return _conflict(CODE_STATE_CHANGED,
                             "This booking changed while the cancellation request was being recorded. Reload and try again.",
                             event)
        print(f"Error recording cancellation request: {type(e).__name__}: {redact_for_log(e)}")
        return internal_error("Failed to record cancellation request", event)

    return success({
        "message": "Cancellation request submitted for review.",
        "urgent_warning": is_urgent
    }, event)

def handle_admin_decision(body, event):
    if not isinstance(body, dict):
        return bad_request("Invalid request body", event)
    request_id = body.get('request_id')
    client_id = body.get('client_id')
    decision = body.get('decision')  # exactly 'APPROVE' or 'DENY'
    note = body.get('note', '')

    from common.auth import get_effective_role
    role = get_effective_role(event)
    if role not in ['owner', 'admin']:
        return error(403, "Forbidden: Only owners and admins can process cancellation decisions", event)

    if not request_id or not client_id or not decision:
        return bad_request("Missing required decision fields", event)
    if not isinstance(request_id, str) or not isinstance(client_id, str):
        return bad_request("request_id and client_id must be strings", event)

    # BE-CANCEL-1 A: strict validation BEFORE any read or write.
    if not isinstance(decision, str) or decision not in CANCELLATION_DECISIONS:
        return bad_request("decision must be exactly 'APPROVE' or 'DENY'", event)
    if note is None:
        note = ''
    if not isinstance(note, str):
        return bad_request("note must be a string", event)
    if len(note) > MAX_DECISION_NOTE_LEN:
        return bad_request(f"note must be at most {MAX_DECISION_NOTE_LEN} characters", event)

    # BE-CANCEL-1A: optional expected cancellation-cycle identity. Optional so existing
    # clients (mobile S2) keep working; when supplied it is strictly validated and
    # enforced by the conditional write.
    expected_cycle = body.get(CYCLE_ATTR)
    if expected_cycle is not None and (
            not isinstance(expected_cycle, str) or not _CYCLE_ID_RE.match(expected_cycle)):
        return bad_request(f"{CYCLE_ATTR} must be a cancellation request identifier", event)

    item = get_item(f"REQ#{request_id}", f"CLIENT#{client_id}")
    if not item:
        return error(404, "Booking request not found", event)

    # Release 11E: Post-read tenant ownership validation
    from common.auth import validate_tenant_ownership, get_claims as _get_claims
    try:
        validate_tenant_ownership(item, event)
    except PermissionError:
        _claims = _get_claims(event)
        print(f"SECURITY: Cross-tenant cancel decision attempt by {_claims.get('email')} for REQ#{request_id}")
        return error(403, "Forbidden", event)

    # The initial read is eventually consistent. A non-pending observation is
    # verified with a consistent read before anything is reported.
    if item.get('status') != CANCELLATION_REQUESTED:
        return _reconcile_decision(request_id, client_id, decision, event, expected_cycle)

    # The cycle this decision is bound to: the caller's expected cycle if supplied,
    # otherwise the cycle observed on this read (legacy-client compatibility).
    observed_cycle = item.get(CYCLE_ATTR)
    if expected_cycle is not None and observed_cycle != expected_cycle:
        return _reconcile_decision(request_id, client_id, decision, event, expected_cycle)
    bound_cycle = observed_cycle if isinstance(observed_cycle, str) and observed_cycle else None

    if decision == 'APPROVE':
        # B2 (owner decision 2026-12-17): an already-started visit may still be completed
        # while a cancellation is pending, so APPROVE is refused while any of this
        # booking's own visits is in progress. Otherwise the cascade would cancel it
        # mid-visit and delete its calendar event. DENY is unaffected.
        in_progress = _visits_in_progress(item, request_id)
        if any(v is UNKNOWN_VISIT for v in in_progress):
            return _conflict(
                CODE_VISIT_STATE_UNKNOWN,
                "The state of this booking's visits could not be confirmed. Refresh and try again.",
                event, current_status=CANCELLATION_REQUESTED)
        if in_progress:
            return _conflict(
                CODE_VISIT_IN_PROGRESS,
                "A visit for this booking is in progress. Complete it before approving the cancellation.",
                event, current_status=CANCELLATION_REQUESTED)
        new_status = "CANCELLED"
        prior_status = None
    else:
        # BE-CANCEL-1 C / D1 Option A: restore only a trustworthy, allowlisted prior
        # operational status. Never infer it from job records.
        prior_status = item.get(PRIOR_STATUS_ATTR)
        if not isinstance(prior_status, str) or prior_status not in RESTORABLE_PRIOR_STATUSES:
            return _conflict(
                CODE_LEGACY_PRIOR_STATUS_UNKNOWN,
                "This cancellation request has no verified prior booking status, so it cannot be denied "
                "automatically. The owner must resolve this booking manually.",
                event, current_status=CANCELLATION_REQUESTED)
        new_status = prior_status

    ts = datetime.now(timezone.utc).isoformat()
    actor = (_get_claims(event).get('email') or _get_claims(event).get('username') or 'ADMIN')

    # B1B: the audit records the booking's actual pre-cancellation status for both
    # decisions (APPROVE does not restore it, so it is not part of the write condition).
    captured_prior = item.get(PRIOR_STATUS_ATTR)
    if not (isinstance(captured_prior, str) and captured_prior in RESTORABLE_PRIOR_STATUSES):
        captured_prior = None
    audit_prior = prior_status if decision == 'DENY' else captured_prior

    audit_entry = {
        "status": new_status,
        "timestamp": ts,
        "by": "ADMIN",
        "actor": actor,
        "decision": decision,
        "prior_status": audit_prior,
        "note": note,
        "sync_failures": []
    }

    # BE-CANCEL-1 B: the atomic decision gate. Exactly one decision can win, and a
    # DENY additionally requires the prior status it restores to be the recorded one.
    condition = "#stat = :requested"
    values = {
        ":s": new_status,
        ":d": decision,
        ":t": ts,
        ":b": "ADMIN",
        ":actor": actor,
        ":n": note,
        ":a": [audit_entry],
        ":empty_list": [],
        ":requested": CANCELLATION_REQUESTED,
    }
    names = {"#stat": "status", "#cyc": CYCLE_ATTR, "#dcyc": DECISION_CYCLE_ATTR}
    if prior_status is not None:
        condition += " AND #prior = :prior"
        values[":prior"] = prior_status
        names["#prior"] = PRIOR_STATUS_ATTR

    # BE-CANCEL-1A: pin the write to the bound cancellation cycle, so a decision can
    # never land on a different cycle than the one it was made against (including a
    # new cycle created between this read and this write).
    update_expr = (
        "SET #stat = :s, cancellation_decision = :d, cancellation_decision_result_status = :s, "
        "cancellation_decision_at = :t, cancellation_decision_by = :b, "
        "cancellation_decision_actor = :actor, cancellation_decision_note = :n, "
        "updated_at = :t, "
        "audit_log = list_append(if_not_exists(audit_log, :empty_list), :a)"
    )
    if bound_cycle is not None:
        condition += " AND #cyc = :cyc"
        values[":cyc"] = bound_cycle
        update_expr += ", #dcyc = :cyc"
    else:
        condition += " AND attribute_not_exists(#cyc)"
        update_expr += " REMOVE #dcyc"
    audit_entry["cancellation_request_id"] = bound_cycle

    # B2: pin the booking's observed tenant tag. An exact tag must still be the same value; an
    # absent tag (legacy primary-tenant booking) must still be absent, so no ownership is ever
    # assigned to, or inferred for, a record that changed after it was validated.
    names["#cid"] = "company_id"
    observed_owner = item.get('company_id', _ABSENT)
    if observed_owner is _ABSENT:
        condition += " AND attribute_not_exists(#cid)"
    elif observed_owner is None:
        condition += " AND attribute_type(#cid, :cid_null_type)"
        values[":cid_null_type"] = "NULL"
    else:
        condition += " AND #cid = :cid"
        values[":cid"] = observed_owner

    if decision == 'APPROVE':
        # B2: pin the visit links the in-progress guard checked. If job_ids / job_id changed
        # after the guard's read, the decision is not applied (reconciled as a 409).
        for ph_name, ph_value, attr in (('#jids', ':jids', 'job_ids'), ('#jid', ':jid', 'job_id')):
            names[ph_name] = attr
            observed_link = item.get(attr, _ABSENT)
            if observed_link is _ABSENT:
                condition += f" AND attribute_not_exists({ph_name})"
            elif observed_link is None:
                condition += f" AND attribute_type({ph_name}, :null_type)"
                values[":null_type"] = "NULL"
            else:
                condition += f" AND {ph_name} = {ph_value}"
                values[ph_value] = observed_link

    try:
        table.update_item(
            Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
            UpdateExpression=update_expr,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except Exception as e:
        if _is_conditional_failure(e):
            return _reconcile_decision(request_id, client_id, decision, event, expected_cycle)
        print(f"Error updating cancellation decision: {type(e).__name__}: {redact_for_log(e)}")
        return internal_error("Failed to update cancellation decision", event)

    # ---- The decision is committed. Everything below is separately fallible and is
    # ---- NOT atomic with the decision; failures are recorded, never hidden.
    warnings = []

    def note_failure(kind, code, exc=None):
        entry = followup_failure(kind, code)
        _log_failure(entry["code"], exc)
        record_sync_failure(request_id, client_id, entry)
        warnings.append(entry)

    try:
        log_action(
            event,
            f"CANCEL_DECISION_{decision}",
            f"REQ#{request_id}",
            f"CLIENT#{client_id}",
            previous_status=item.get('status'),
            new_status=new_status,
            metadata={"client_name": item.get('client_name'), "pet_names": item.get('pet_names'),
                      "decision": decision, "note": note, "prior_status": audit_prior}
        )
    except Exception as ex:
        note_failure("AUDIT_LOG", "AUDIT_LOG_FAILED", ex)

    message_id = None
    calendar_msg = ""
    if decision == 'APPROVE':
        # N2: which visits this decision cancels (read around the cascade; never fatal).
        try:
            visits_before = _linked_visit_snapshot(item, request_id)
        except Exception:
            visits_before = None
        # Idempotent steps (also re-run on a same-decision replay).
        calendar_msg = _run_idempotent_approve_effects(item, request_id, client_id, note_failure)
        try:
            visits_after = _linked_visit_snapshot(item, request_id) if visits_before is not None else None
        except Exception:
            visits_after = None
        from common.notifications import cancellation_summary as csum
        cancel_summary = csum.from_visit_snapshots(item, visits_before, visits_after, source='REQUEST')

        # Non-idempotent steps: only the invocation that won the decision write runs
        # them, so a replay can never send a duplicate SNS or notification.
        # B1B: staff SMS is OFF by default (STAFF_SMS_ENABLED); when off there is no
        # publish attempt, no SMS warning and no message id. Email is independent.
        worker_id = item.get('worker_id')
        if worker_id and _staff_sms_enabled():
            try:
                message_id = notify_worker(worker_id, item)
            except Exception as ex:
                note_failure("SNS_NOTIFICATION", "SMS_NOTIFICATION_FAILED", ex)

        # B1B: a delivered-to-nobody or partial email result is reported truthfully as a
        # sanitized warning; the committed cancellation is never reversed and nothing is
        # resent automatically (B1A per-recipient claims keep deliveries idempotent).
        try:
            notify_result = notify_event('VISIT_CANCELLED', dict(item, cancellation_summary=cancel_summary))
            if isinstance(notify_result, dict) and notify_result.get('success') is not True:
                partial = str(notify_result.get('message') or '').startswith('Email sent to ')
                note_failure("NOTIFICATION", "NOTIFICATION_PARTIAL" if partial else "NOTIFICATION_FAILED")
        except Exception as ex:
            note_failure("NOTIFICATION", "NOTIFICATION_FAILED", ex)
    # DENY: D1 Option A restores the parent status only. No job cascade runs, so
    # assigned, unassigned and completed visits all keep their existing state.

    if decision == 'APPROVE':
        final_msg = "Cancellation request approved."
        if calendar_msg:
            final_msg += f" {calendar_msg}"
    else:
        final_msg = f"Cancellation request denied. Booking status restored to {new_status}."

    return success({
        "message": final_msg,
        "new_status": new_status,
        "decision": decision,
        "sns_message_id": message_id,
        "idempotent_replay": False,
        "warnings": warnings,
    }, event)


def _run_idempotent_approve_effects(item, request_id, client_id, note_failure):
    """Job cascade + calendar cleanup for an APPROVED cancellation.

    Both steps are idempotent: the cascade sets non-COMPLETED child jobs to CANCELLED
    (COMPLETED jobs are preserved by common.cascade), and calendar cleanup deletes only
    event IDs still recorded on the records (removed after a successful delete; an
    already-deleted event is treated as success). Returns a user-facing calendar message.

    B1B calendar preservation: the events of COMPLETED visits are never deleted and their
    stored ids are kept, even when the same event id is also recorded on the parent booking
    or another record. A visit is completed when its status is COMPLETED or it has
    completed_at. Only a visit confirmed CANCELLED (re-read after the cascade) has its
    event removed. A visit that is missing, unreadable, or whose status is anything else
    (cascade failure, missing or unknown status) keeps its event and makes the parent's
    own event ambiguous, so that is kept too and CALENDAR_CLEANUP_SKIPPED is reported. When
    a completed visit exists, the parent's event is kept unless it is a confirmed cancelled
    visit's own event. A child record of another tenant is never touched
    (CALENDAR_TENANT_MISMATCH); the parent's own, tenant-validated event is still cleaned.
    """
    # 1. Job cascade (separately fallible).
    try:
        from common.cascade import cascade_status_to_job
        # BE-CANCEL-1A: require_existing=True never creates a stub JOB for a dangling
        # job_ids reference and never overwrites a JOB that became COMPLETED.
        result = cascade_status_to_job(item, "CANCELLED", updated_by="ADMIN", require_existing=True)
        if isinstance(result, dict):
            missing = result.get('missing_job_ids')
            failed = result.get('failed_count')
            if isinstance(missing, list) and missing:
                note_failure("JOB_MISSING", "JOB_MISSING",
                             f"missing job ids: {', '.join(str(m) for m in missing)}")
            foreign = result.get('tenant_mismatch_job_ids')
            if isinstance(foreign, list) and foreign:
                note_failure("JOB_CASCADE", "JOB_TENANT_MISMATCH",
                             f"other-tenant job ids: {', '.join(str(m) for m in foreign)}")
            ineligible = result.get('ineligible_job_ids')
            if isinstance(ineligible, list) and ineligible:
                note_failure("JOB_CASCADE", "JOB_NOT_CANCELLABLE",
                             f"not cancellable job ids: {', '.join(str(m) for m in ineligible)}")
            if (isinstance(failed, int) and failed > 0) or (
                    result.get('success') is False and not isinstance(failed, int)):
                note_failure("JOB_CASCADE", "JOB_CASCADE_FAILED", result.get('message'))
    except Exception as ex:
        note_failure("JOB_CASCADE", "JOB_CASCADE_FAILED", ex)

    return cleanup_cancelled_booking_calendar(item, request_id, client_id, note_failure)


def cleanup_cancelled_booking_calendar(item, request_id, client_id, note_failure):
    """Calendar cleanup for a CANCELLED booking (decision APPROVE, its replay, and the direct
    cancellation paths in common.booking_transition). Idempotent; see
    _run_idempotent_approve_effects for the preservation rules. Returns a user-facing message."""
    # 2. Google Calendar Removal
    from common.google_calendar import delete_event_detailed
    calendar_msg = ""

    # B2: the same linked-visit contract as the guard and the cascade. Unverifiable links
    # (possible only on a replay, which does not re-run the guard) make every event ambiguous.
    resolved_ids = _linked_visit_ids(item)
    job_ids = resolved_ids if resolved_ids is not None else []
    company_id = item.get('company_id')
    parent_event_id = item.get('google_event_id')

    event_to_records = {}   # deletable event id -> records whose stored id is cleared after delete
    protected_ids = set()   # event ids that must never be deleted (completed / unverifiable visits)
    ambiguous = resolved_ids is None   # a visit is missing, unverifiable or not confirmed CANCELLED
    ambiguous_kept = False  # an event was actually kept because of that ambiguity
    has_completed = False

    for jid in job_ids:
        job_item = _read_visit_strong(jid, request_id)
        if not isinstance(job_item, dict) or not job_item:
            ambiguous = True
            continue
        jid_event_id = job_item.get('google_event_id')
        if not company_id or not record_belongs_to_company(job_item, company_id):
            # PTM0-S2D1: a child that is not verifiably the parent's tenant's is never
            # touched (same ownership rule as the cascade: exact tag, or absent tag for
            # the primary tenant); the parent's own validated event is still cleaned up.
            if jid_event_id:
                protected_ids.add(jid_event_id)
                note_failure('GOOGLE_CALENDAR', 'CALENDAR_TENANT_MISMATCH')
            continue
        job_status = job_item.get('status')
        is_completed = job_status == 'COMPLETED' or bool(job_item.get('completed_at'))
        if is_completed:
            has_completed = True
            if jid_event_id:
                protected_ids.add(jid_event_id)
            continue
        if job_status != 'CANCELLED':
            # Not a confirmed cancelled visit (cascade failed, status missing/unknown):
            # keep its event and the parent's, and report the skip.
            ambiguous = True
            if jid_event_id:
                protected_ids.add(jid_event_id)
                ambiguous_kept = True
            continue
        if jid_event_id:
            event_to_records.setdefault(jid_event_id, []).append({
                "PK": f"JOB#{jid}",
                "SK": f"REQ#{request_id}"
            })

    if parent_event_id:
        try:
            completed_count = int(item.get('completed_count') or 0)
        except (TypeError, ValueError):
            completed_count = 1   # unverifiable -> treat as possibly completed
        if ambiguous:
            # The parent's event may belong to an unconfirmed visit: keep it.
            protected_ids.add(parent_event_id)
            ambiguous_kept = True
        elif not job_ids and completed_count > 0:
            # Parent-only booking with a completion: its event cannot be attributed.
            protected_ids.add(parent_event_id)
            note_failure('GOOGLE_CALENDAR', 'CALENDAR_CLEANUP_SKIPPED')
        elif (has_completed or completed_count > 0) and parent_event_id not in event_to_records:
            # A completed visit exists and the parent's event is not a confirmed
            # cancelled visit's own event: it may represent completed history, keep it.
            protected_ids.add(parent_event_id)
        else:
            event_to_records.setdefault(parent_event_id, []).append({
                "PK": f"REQ#{request_id}",
                "SK": f"CLIENT#{client_id}"
            })
    if ambiguous_kept:
        note_failure('GOOGLE_CALENDAR', 'CALENDAR_CLEANUP_SKIPPED')

    for preserved in protected_ids:
        event_to_records.pop(preserved, None)

    unique_event_ids = list(event_to_records.keys())
    event_id_count = len(unique_event_ids)

    if event_id_count > 0:
        # Structured log for collection
        print(json.dumps({
            "event": "CALENDAR_CLEANUP_COLLECTED",
            "company_id": company_id,
            "request_id": request_id,
            "job_count": len(job_ids),
            "event_id_count": event_id_count,
            "preserved_event_count": len(protected_ids)
        }))

        deleted_count = 0
        for event_id in unique_event_ids:
            try:
                if not company_id:
                    raise ValueError('MISSING_CALENDAR_TENANT_CONTEXT')
                gcal_success, already_gone, err_msg = delete_event_detailed(
                    event_id, request_id, company_id=company_id)
                if gcal_success:
                    print(json.dumps({
                        "event": "CALENDAR_CLEANUP_ALREADY_GONE" if already_gone else "CALENDAR_CLEANUP_DELETED",
                        "company_id": company_id,
                        "request_id": request_id,
                        "event_id": event_id,
                        "deletion_status": "already_gone" if already_gone else "deleted"
                    }))
                    if not already_gone:
                        deleted_count += 1

                    # Remove google_event_id from the associated (non-protected) records
                    for rec in event_to_records[event_id]:
                        try:
                            table.update_item(
                                Key={'PK': rec['PK'], 'SK': rec['SK']},
                                UpdateExpression="REMOVE google_event_id"
                            )
                        except Exception as db_err:
                            print(f"WARNING: Failed to remove google_event_id from {rec['PK']}: "
                                  f"{type(db_err).__name__}")
                else:
                    raise RuntimeError(err_msg or "Unknown error")
            except Exception as ex:
                print(json.dumps({
                    "event": "CALENDAR_CLEANUP_WARNING",
                    "company_id": company_id,
                    "request_id": request_id,
                    "event_id": event_id,
                    "deletion_status": "failed",
                    "error_type": type(ex).__name__,
                    "error_detail": redact_for_log(ex, 160)
                }))
                note_failure("GOOGLE_CALENDAR", "CALENDAR_CLEANUP_FAILED")

        if deleted_count > 0:
            calendar_msg = f"Deleted {deleted_count} calendar event(s)."
    else:
        # Structured log for no events
        print(json.dumps({
            "event": "CALENDAR_CLEANUP_NONE",
            "company_id": company_id,
            "request_id": request_id,
            "job_count": len(job_ids),
            "event_id_count": 0,
            "preserved_event_count": len(protected_ids)
        }))
    if protected_ids and calendar_msg:
        calendar_msg += f" Kept {len(protected_ids)} calendar event(s) for completed or unverified visits."
    elif protected_ids:
        calendar_msg = f"Kept {len(protected_ids)} calendar event(s) for completed or unverified visits."
    return calendar_msg


def _reconcile_decision(request_id, client_id, decision, event, expected_cycle=None):
    """Classify a decision that did not win the conditional write (or observed a
    non-pending status) using a CONSISTENT read, with tenant validation."""
    try:
        current = _consistent_read(request_id, client_id)
    except Exception as e:
        print(f"Error reading cancellation state for reconciliation: {e}")
        return internal_error("Could not verify the cancellation state", event)
    if not isinstance(current, dict) or not current:
        # Fail closed: an absent or malformed record is never trusted for reconciliation.
        return error(404, "Booking request not found", event)

    from common.auth import validate_tenant_ownership, get_claims as _get_claims
    try:
        validate_tenant_ownership(current, event)
    except PermissionError:
        _claims = _get_claims(event)
        print(f"SECURITY: Cross-tenant cancel reconciliation by {_claims.get('email')} for REQ#{request_id}")
        return error(403, "Forbidden", event)

    current_status = current.get('status')
    previous_decision = current.get('cancellation_decision')
    result_status = current.get('cancellation_decision_result_status')
    current_cycle = current.get(CYCLE_ATTR) or None
    decided_cycle = current.get(DECISION_CYCLE_ATTR) or None

    if expected_cycle is not None and current_cycle != expected_cycle:
        # BE-CANCEL-1A: the caller decided a different cancellation cycle than the one
        # on the booking now. Never apply or replay it against this cycle.
        return _conflict(CODE_CYCLE_MISMATCH,
                         "This decision was made for an earlier cancellation request. Reload and review "
                         "the current cancellation request.",
                         event, current_status=current_status)

    if current_status == CANCELLATION_REQUESTED:
        # Still pending, but the conditional write failed (e.g. the request or its
        # recorded prior status changed). Never apply a decision to changed state.
        return _conflict(CODE_STATE_CHANGED,
                         "This cancellation request changed before the decision could be applied. Reload and review it.",
                         event, current_status=current_status)

    if (previous_decision == decision and result_status and current_status == result_status
            and decided_cycle == current_cycle):
        # Same-decision replay of an already-applied decision. Only idempotent steps
        # are repeated; SNS / notifications are never re-sent.
        warnings = []

        def note_failure(kind, code, exc=None):
            entry = followup_failure(kind, code)
            _log_failure(entry["code"], exc)
            record_sync_failure(request_id, client_id, entry)
            warnings.append(entry)

        if decision == 'APPROVE':
            _run_idempotent_approve_effects(current, request_id, client_id, note_failure)
        return success({
            "message": "This cancellation decision was already applied.",
            "new_status": current_status,
            "decision": decision,
            "sns_message_id": None,
            "idempotent_replay": True,
            "warnings": warnings,
        }, event)

    return _conflict(CODE_NOT_PENDING,
                     f"This booking is not awaiting a cancellation decision (current status: {current_status}).",
                     event, current_status=current_status, previous_decision=previous_decision)

def notify_worker(worker_id, item):
    """Sends SMS notification via AWS SNS."""
    topic_arn = os.environ.get('STAFF_COORDINATION_SNS_ARN')
    if not topic_arn:
        raise Exception("STAFF_COORDINATION_SNS_ARN environment variable not set")

    message = (
        f"Tog and Dogs ALERT: Visit for {item.get('client_name')} on {item.get('start_date')} "
        f"has been CANCELLED. Please update your schedule accordingly."
    )
    
    response = sns.publish(
        TopicArn=topic_arn,
        Message=message,
        Subject="Visit Cancellation Alert"
    )
    
    msg_id = response.get('MessageId')
    print(f"SUCCESS: SNS Alert sent to {worker_id}, MessageId: {msg_id}")
    return msg_id

def record_sync_failure(request_id, client_id, entry):
    """Records a sanitized follow-up failure (type, code, fixed message) on the REQUEST.
    B1B: raw exception text is never persisted."""
    try:
        failure_log = dict(entry)
        failure_log["timestamp"] = datetime.now(timezone.utc).isoformat()
        
        # We append to the last audit_log entry or just generally to a failure field
        table.update_item(
            Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
            UpdateExpression="SET sync_failures = list_append(if_not_exists(sync_failures, :empty_list), :f)",
            ExpressionAttributeValues={
                ":f": [failure_log],
                ":empty_list": []
            }
        )
    except Exception as e:
        print(f"CRITICAL: Failed to record sync failure for {request_id}: {type(e).__name__}")
