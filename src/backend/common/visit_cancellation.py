"""A single visit cancelled on its own (admin bulk on a JOB record) with a stable operation identity.

Each successful cancellation of one visit mints ``visit_cancellation_id`` in the SAME conditional
write that sets the visit to CANCELLED (condition: it is not already CANCELLED, and its tenant tag is
unchanged). The notice is keyed per recipient by ``visit-<job_id>-<visit_cancellation_id>``, so:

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


def notice_key(job_id, op_id):
    return f"visit-{job_id}-{op_id}"


def _job_id(job, pk):
    jid = job.get('job_id') if isinstance(job, dict) else None
    if isinstance(jid, str) and jid:
        return jid
    return pk[len('JOB#'):] if isinstance(pk, str) and pk.startswith('JOB#') else None


def _strong_read(table, pk, sk):
    item = table.get_item(Key={'PK': pk, 'SK': sk}, ConsistentRead=True).get('Item')
    return item if isinstance(item, dict) and item else None


def cancel_single_visit(table, job, pk, sk, actor, now, audit_entry, extra_attrs=None, mint=None):
    """Cancel one visit. Returns ``(outcome, record, op_id)``; ``record`` is the visit after the
    operation (committed state) or None on failure. Never raises for a refused write."""
    mint = mint or (lambda: str(uuid.uuid4()))
    if not isinstance(job, dict) or not job:
        return OUTCOME_FAILED, None, None
    if job.get('status') == CANCELLED:
        op_id = job.get('visit_cancellation_id')
        return (OUTCOME_REPEAT, job, op_id) if isinstance(op_id, str) and op_id else (OUTCOME_REPEAT_LEGACY, job, None)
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
    condition = Attr('PK').exists() & Attr('status').ne(CANCELLED)
    owner = job.get('company_id')
    condition = condition & (Attr('company_id').eq(owner) if owner is not None else Attr('company_id').not_exists())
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
