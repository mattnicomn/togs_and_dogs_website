"""Which visits a cancellation operation actually cancelled (N2).

A cancellation notice lists only the visits cancelled by the current operation. Completed
visits are never listed as cancelled, visits cancelled earlier (another cycle) are never
listed, and when the affected visits cannot be established reliably the summary is UNKNOWN,
so the notice omits dates and uses neutral wording.

Summary shape (attached to the notification record as ``cancellation_summary``)::

    {"scope": "FULL" | "PARTIAL" | "VISIT" | "UNKNOWN",
     "source": "REQUEST" | "DIRECT" | "VISIT" | "REVIEW",
     "cancelled_dates": ["YYYY-MM-DD", ...],   # sorted, only for FULL / PARTIAL / VISIT
     "completed_count": int}                   # completed visits kept (history preserved)

FULL: the booking is cancelled and no visit had been completed. PARTIAL: the booking is
cancelled and completed visits are kept. VISIT: individual visits were cancelled; the booking
and its other visits are unaffected.
"""
import re

_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
SCOPES = ('FULL', 'PARTIAL', 'VISIT', 'UNKNOWN')


def unknown(source):
    return {"scope": "UNKNOWN", "source": source, "cancelled_dates": [], "completed_count": 0}


def _visit_date(job):
    for key in ("occurrence_date", "scheduled_date", "start_date"):
        v = job.get(key) if isinstance(job, dict) else None
        if isinstance(v, str) and _DATE_RE.match(v[:10]) and len(v) >= 10:
            return v[:10]
    return None


def _is_completed(job):
    return job.get('status') == 'COMPLETED' or bool(job.get('completed_at'))


def _is_active(job):
    return not _is_completed(job) and job.get('status') != 'CANCELLED'


def _summary(scope, source, dates, completed):
    return {"scope": scope, "source": source, "cancelled_dates": sorted(dates),
            "completed_count": int(completed)}


def _parent_only(parent, source):
    """A booking without linked visits: the booking itself is the cancelled schedule, but only
    when nothing was completed (a completion cannot be attributed to a date)."""
    try:
        completed = int(parent.get('completed_count') or 0)
    except (TypeError, ValueError):
        return unknown(source)
    if completed > 0:
        return unknown(source)
    selected = parent.get('selected_dates')
    if isinstance(selected, list) and selected:
        dates = [d[:10] for d in selected if isinstance(d, str) and _DATE_RE.match(d[:10])]
        if len(dates) != len(selected):
            return unknown(source)
        return _summary('FULL', source, sorted(set(dates)), 0)
    start, end = parent.get('start_date'), parent.get('end_date')
    if isinstance(start, str) and _DATE_RE.match(start[:10]) and (not end or end[:10] == start[:10]):
        return _summary('FULL', source, [start[:10]], 0)
    return unknown(source)


def from_transition_plan(plan, source='DIRECT'):
    """Direct cancellation (common.booking_transition): the transaction cancelled exactly
    ``plan["updates"]``; ``plan["preserved"]`` are completed visits it kept; visits already
    cancelled (``plan["unchanged"]``) belong to an earlier cycle and are not listed."""
    try:
        if not isinstance(plan, dict) or plan.get('kind') != 'CANCEL':
            return unknown(source)
        jobs, updates, preserved = plan.get('jobs') or {}, plan.get('updates') or [], plan.get('preserved') or []
        if not jobs and not plan.get('foreign'):
            return _parent_only(plan.get('parent') or {}, source)
        dates = [_visit_date(jobs.get(jid) or {}) for jid in updates]
        if not dates or any(d is None for d in dates):
            return unknown(source)
        return _summary('PARTIAL' if preserved else 'FULL', source, dates, len(preserved))
    except Exception:
        return unknown(source)


def from_visit_snapshots(parent, before, after, source='REQUEST'):
    """Cancellation request approval: ``before`` / ``after`` map each linked visit id to its
    strongly read record (None when missing or unreadable) around the job cascade; ``None``
    instead of a map means the links were unverifiable. Only visits active before and
    confirmed CANCELLED after were cancelled by this operation."""
    try:
        if before is None or after is None:
            return unknown(source)
        if not before:
            return _parent_only(parent or {}, source)
        if set(before) != set(after):
            return unknown(source)
        dates, completed = [], 0
        for jid, prior in before.items():
            now = after.get(jid)
            if not isinstance(prior, dict) or not isinstance(now, dict):
                return unknown(source)
            if _is_completed(now):
                completed += 1
                continue
            if not _is_active(prior):
                continue                       # cancelled earlier: another cycle
            if now.get('status') != 'CANCELLED':
                return unknown(source)         # not confirmed cancelled by this operation
            d = _visit_date(now) or _visit_date(prior)
            if d is None:
                return unknown(source)
            dates.append(d)
        if not dates:
            return unknown(source)
        return _summary('PARTIAL' if completed else 'FULL', source, dates, completed)
    except Exception:
        return unknown(source)


def for_cancelled_visit(job, source='VISIT'):
    """A retry of one identified single-visit cancellation: the visit is CANCELLED and carries the
    operation id, so its own date is exactly what that operation cancelled."""
    if not isinstance(job, dict) or job.get('status') != 'CANCELLED' or _is_completed(job):
        return unknown(source)
    d = _visit_date(job)
    if d is None:
        return unknown(source)
    return _summary('VISIT', source, [d], 0)


def for_single_visit(job, prev_status, source='VISIT'):
    """One visit cancelled on its own (admin bulk on a JOB record)."""
    if not isinstance(job, dict):
        return unknown(source)
    prior = dict(job, status=prev_status)
    if not _is_active(prior):
        return unknown(source)
    d = _visit_date(job)
    if d is None:
        return unknown(source)
    return _summary('VISIT', source, [d], 0)
