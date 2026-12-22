"""B2: the one linked-visit resolution contract for a booking (REQ) record.

A booking's linked visits are its ``job_ids`` (in stored order, duplicates removed) plus a
singular legacy ``job_id`` that is not already among them. This is the same set the job
handler's idempotency guard treats as existing visits, and job creation always writes
``job_id`` as the first of ``job_ids``.

* Neither attribute, a NULL value, or an empty ``job_ids`` with no ``job_id`` means a genuine
  parent-only legacy booking: ``[]``.
* ``job_ids`` that is not a list/set, or any id that is not a plain token (non-string, empty,
  whitespace, key delimiter ``#``, oversized), makes the links unverifiable: ``None``.

Callers that change visits or calendar events on behalf of a booking (the cancellation
APPROVE guard, its cascade and its calendar cleanup) must use this resolver so they never
disagree about which visits belong to the booking. Other callers keep their own behaviour.
"""
import re

VISIT_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
_ABSENT = object()


def resolve_linked_visit_ids(item):
    """Ordered, de-duplicated linked visit ids, or None when the link data is malformed."""
    if not isinstance(item, dict):
        return None
    raw_ids = item.get('job_ids', _ABSENT)
    raw_single = item.get('job_id', _ABSENT)
    candidates = []
    if raw_ids is not _ABSENT and raw_ids is not None:
        if not isinstance(raw_ids, (list, tuple, set, frozenset)):
            return None
        # A DynamoDB string set has no order; sort it so every caller sees the same order.
        candidates = (sorted(raw_ids, key=str) if isinstance(raw_ids, (set, frozenset))
                      else list(raw_ids))
    if raw_single is not _ABSENT and raw_single is not None:
        candidates.append(raw_single)
    ids = []
    for jid in candidates:
        if not isinstance(jid, str) or not VISIT_ID_RE.match(jid):
            return None
        if jid not in ids:
            ids.append(jid)
    return ids
