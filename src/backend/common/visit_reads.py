"""B3/B4 visit-level read contract (read-only).

Routing: API Gateway only defines ``GET /admin/requests``, ``GET /admin/requests/{requestId}`` and
``GET /client/requests`` for these reads (``modules/api/main.tf``). The new reads are therefore
served as views of those routed paths:

* ``GET /admin/requests?view=visits``        owner/admin visit queues; staff schedule for staff
* ``GET /admin/requests?view=visit_counts``  owner/admin counts (same filters as the queues)
* ``GET /admin/requests/{id}?clientId=``     booking detail + ``visit_summary``,
  ``cancellation_history`` and ``follow_ups`` (owner/admin)
* ``GET /client/requests?view=visits&request_id=``  the client's own booking visits

The canonical paths (``/admin/visits``, ``/admin/visits/counts``, ``/staff/visits``,
``/client/requests/{id}/visits``) are accepted by the same dispatch so they work once API Gateway
resources exist; adding them is a Terraform change and is not part of this source change.

Ordering: queues are globally chronological within the requested date range, across pages.
Every page re-reads the bounded range (``StatusIndex`` per visit status, tenant-filtered), sorts
all matches by (visit date, scheduled start, job id, request id) and returns the rows after the
cursor key. If the range cannot be read completely within the read and memory bounds, the
response is ``complete: false`` with no rows (never a misleading partial order) and counts are
``null``. ``StatusIndex`` is eventually consistent: a list may lag a mutation by a short time.
"""
import base64
import hashlib
import json
import re
from datetime import date, timedelta

from boto3.dynamodb.conditions import Attr, Key

from common import visit_execution as vx
from common.tenant_read_scope import build_tenant_read_filter, effective_record_company
from common.visit_links import resolve_linked_visit_ids

# Bounds (per request).
MAX_RANGE_DAYS = 62            # inclusive date span
QUERY_PAGE_LIMIT = 200         # items evaluated per index read
MAX_INDEX_READS = 25           # index reads per request across all statuses
MAX_MATCHES = 2000             # matching visits held in memory per request
DEFAULT_PAGE = 50
MAX_PAGE = 100

QUEUES = {
    # queue -> (visit statuses read from StatusIndex, execution states kept)
    'unassigned': (('JOB_CREATED', 'APPROVED'), ('NOT_STARTED',)),
    'assigned': (('ASSIGNED',), ('NOT_STARTED',)),
    'in_progress': (('ASSIGNED', 'JOB_CREATED', 'APPROVED'), ('IN_PROGRESS',)),
    'completed': (('COMPLETED', 'ASSIGNED'), ('COMPLETED',)),
    'cancelled': (('CANCELLED',), ('CANCELLED',)),
}
STAFF_SCOPES = {
    'today': (('ASSIGNED', 'COMPLETED'), ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED')),
    'upcoming': (('ASSIGNED',), ('NOT_STARTED', 'IN_PROGRESS')),
    'history': (('COMPLETED', 'CANCELLED', 'ASSIGNED'), ('COMPLETED', 'CANCELLED')),
}
COUNT_QUEUES = ('unassigned', 'assigned', 'in_progress', 'completed', 'cancelled', 'cancellation_pending')
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class ReadError(Exception):
    def __init__(self, status, code, message):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


class _Incomplete(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# --- helpers -----------------------------------------------------------------------------------------

def business_today():
    return vx.utc_to_local(vx.utc_now()).date()


def execution_state(job):
    status = job.get('status')
    if status == 'COMPLETED' or job.get('completed_at'):
        return 'COMPLETED'
    if status == 'CANCELLED':
        return 'CANCELLED'
    if status not in ('JOB_CREATED', 'APPROVED', 'ASSIGNED'):
        return 'UNKNOWN'
    if job.get('started_at'):
        return 'IN_PROGRESS'
    return 'NOT_STARTED'


def _schedule(job):
    try:
        return vx.visit_schedule(job)
    except Exception:
        return None


def sort_key(job):
    d = vx.visit_date(job)
    sched = _schedule(job)
    start = vx._iso(sched['start']) if sched else '~'      # unknown time sorts last in its day
    return [d.isoformat() if d else '9999-12-31', start, str(job.get('job_id') or _job_id(job)),
            str(job.get('request_id') or _request_id(job))]


def _job_id(job):
    pk = job.get('PK') or ''
    return pk[len('JOB#'):] if pk.startswith('JOB#') else ''


def _request_id(job):
    sk = job.get('SK') or ''
    return sk[len('REQ#'):] if sk.startswith('REQ#') else ''


def first_name(name):
    if not isinstance(name, str) or not name.strip() or '@' in name:
        return None
    return name.strip().split()[0]


def _parse_date(value, field):
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ReadError(400, 'INVALID_DATE', f"{field} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ReadError(400, 'INVALID_DATE', f"{field} must be a valid date")


def resolve_range(params, default_back, default_forward):
    today = business_today()
    start = _parse_date(params.get('from'), 'from') or today - timedelta(days=default_back)
    end = _parse_date(params.get('to'), 'to') or today + timedelta(days=default_forward)
    if start > end:
        raise ReadError(400, 'INVALID_RANGE', "from must not be after to")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ReadError(400, 'RANGE_TOO_WIDE', f"The date range may cover at most {MAX_RANGE_DAYS} days")
    return start, end


def _limit(params):
    raw = params.get('limit')
    if raw is None:
        return DEFAULT_PAGE
    try:
        n = int(raw)
    except (TypeError, ValueError):
        raise ReadError(400, 'INVALID_LIMIT', "limit must be a number")
    if n < 1 or n > MAX_PAGE:
        raise ReadError(400, 'INVALID_LIMIT', f"limit must be between 1 and {MAX_PAGE}")
    return n


def _fingerprint(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode('utf-8')).hexdigest()[:16]


def encode_cursor(fp, key):
    raw = json.dumps({"v": 1, "f": fp, "k": key}, separators=(',', ':')).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def decode_cursor(cursor, fp):
    if cursor is None:
        return None
    try:
        if not isinstance(cursor, str) or len(cursor) > 1024:
            raise ValueError()
        pad = '=' * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(cursor + pad).decode('utf-8'))
        key = data.get('k')
        if (data.get('v') != 1 or data.get('f') != fp or not isinstance(key, list) or len(key) != 4
                or not all(isinstance(k, str) and len(k) <= 200 for k in key)):
            raise ValueError()
        return key
    except Exception:
        raise ReadError(400, 'INVALID_CURSOR', "The page cursor is invalid for this query. Reload the list.")


# --- bounded collection ------------------------------------------------------------------------------

def _query_status(table, status, extra_filter, budget):
    """All JOB# items of one status matching the tenant filter. Raises _Incomplete on bounds."""
    items = []
    kwargs = {"IndexName": "StatusIndex", "KeyConditionExpression": Key('status').eq(status),
              "FilterExpression": extra_filter, "Limit": QUERY_PAGE_LIMIT}
    while True:
        if budget['reads'] >= MAX_INDEX_READS:
            raise _Incomplete('READ_LIMIT_REACHED')
        budget['reads'] += 1
        resp = table.query(**kwargs)
        items.extend(resp.get('Items', []))
        if len(items) > MAX_MATCHES:
            raise _Incomplete('MATCH_LIMIT_REACHED')
        lek = resp.get('LastEvaluatedKey')
        if not lek:
            return items
        kwargs['ExclusiveStartKey'] = lek


def collect_visits(table, company_id, statuses, states, start, end, worker=None):
    """Every visit of the tenant in [start, end] with one of ``statuses`` and ``states``, sorted
    globally. Raises _Incomplete when the bounded read cannot cover the range."""
    flt = build_tenant_read_filter(company_id, allow_primary_legacy=True) & Attr('PK').begins_with('JOB#')
    if worker is not None:
        flt = flt & Attr('worker_id').eq(worker)
    budget = {'reads': 0}
    seen, out = set(), []
    for status in statuses:
        for job in _query_status(table, status, flt, budget):
            if effective_record_company(job) != company_id:
                continue                       # defence in depth (absent tag = primary tenant only)
            if worker is not None and str(job.get('worker_id') or '').strip().lower() != worker:
                continue
            key = (job.get('PK'), job.get('SK'))
            if key in seen:
                continue
            d = vx.visit_date(job)
            if d is None or d < start or d > end:
                continue
            if execution_state(job) not in states:
                continue
            seen.add(key)
            out.append(job)
            if len(out) > MAX_MATCHES:
                raise _Incomplete('MATCH_LIMIT_REACHED')
    out.sort(key=sort_key)
    return out


def collect_pending_cancellation_visits(table, company_id, start, end):
    """Active visits (not completed, not cancelled) of bookings in CANCELLATION_REQUESTED.
    Returns (visits, unverifiable_bookings)."""
    flt = build_tenant_read_filter(company_id, allow_primary_legacy=True) & Attr('PK').begins_with('REQ#')
    budget = {'reads': 0}
    bookings = _query_status(table, 'CANCELLATION_REQUESTED', flt, budget)
    out, unverifiable = [], 0
    for booking in bookings:
        if effective_record_company(booking) != company_id:
            continue
        summary = booking_visit_records(table, booking, company_id)
        if summary['unverifiable']:
            unverifiable += 1
        for job in summary['records']:
            d = vx.visit_date(job)
            if d is None or d < start or d > end:
                continue
            if execution_state(job) in ('NOT_STARTED', 'IN_PROGRESS', 'UNKNOWN'):
                out.append(job)
        if len(out) > MAX_MATCHES:
            raise _Incomplete('MATCH_LIMIT_REACHED')
    out.sort(key=sort_key)
    return out, unverifiable


def booking_visit_records(table, booking, company_id):
    """Strongly consistent reads of the booking's linked visits (``visit_links``)."""
    pk = booking.get('PK') or ''
    request_id = booking.get('request_id') or (pk[len('REQ#'):] if pk.startswith('REQ#') else '')
    ids = resolve_linked_visit_ids(booking)
    res = {'records': [], 'unverifiable': 0, 'foreign': 0, 'malformed_links': ids is None}
    if ids is None:
        res['unverifiable'] = 1
        return res
    for jid in ids:
        try:
            item = table.get_item(Key={'PK': f"JOB#{jid}", 'SK': f"REQ#{request_id}"},
                                  ConsistentRead=True).get('Item')
        except Exception:
            item = None
        if not isinstance(item, dict) or not item:
            res['unverifiable'] += 1
            continue
        owner = effective_record_company(item)
        if owner is None:
            res['unverifiable'] += 1
            continue
        if owner != company_id:
            res['foreign'] += 1
            continue
        res['records'].append(item)
    res['records'].sort(key=sort_key)
    return res


# --- projections -----------------------------------------------------------------------------------

def _window(job):
    sched = _schedule(job)
    if not sched:
        return {"id": job.get('occurrence_window') or job.get('visit_window'), "kind": None,
                "start_at": None, "end_at": None, "known": False}
    return {"id": sched.get('window'), "kind": sched['kind'], "start_at": vx._iso(sched['start']),
            "end_at": vx._iso(sched['end']), "known": True}


def _visit_date(job):
    d = vx.visit_date(job)
    return d.isoformat() if d else None


def project_admin_visit(job, parent=None, include_notes=True):
    state = execution_state(job)
    out = {
        "job_id": job.get('job_id') or _job_id(job),
        "request_id": job.get('request_id') or _request_id(job),
        "client_id": job.get('client_id'),
        "client_name": job.get('client_name'),
        "pet_names": job.get('pet_names') or job.get('pet_name'),
        "service_type": job.get('service_type'),
        "visit_date": _visit_date(job),
        "window": _window(job),
        "status": job.get('status'),
        "execution": {
            "state": state,
            "started_at": job.get('started_at'),
            "start_timing": job.get('start_timing'),
            "completed_at": job.get('completed_at'),
            "completed_by": job.get('completed_by'),
            "has_internal_notes": bool(job.get('visit_notes')),
        },
        "staff": ({"worker_id": job.get('worker_id'), "worker_name": job.get('worker_name')}
                  if job.get('worker_id') else None),
    }
    if include_notes:
        out["execution"]["visit_notes"] = job.get('visit_notes')
    if parent is not None:
        out["parent"] = parent
    return out


def project_staff_visit(job, parent=None):
    out = project_admin_visit(job, parent, include_notes=True)
    out.pop('client_id', None)
    out["staff"] = {"worker_name": job.get('worker_name')}
    return out


def _parent_view(table, job, company_id, cache):
    request_id = job.get('request_id') or _request_id(job)
    client_id = job.get('client_id')
    if not request_id or not client_id:
        return {"status": None, "cancellation_pending": None, "known": False}
    key = (request_id, client_id)
    if key not in cache:
        try:
            item = table.get_item(Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"}).get('Item')
        except Exception:
            item = None
        if not isinstance(item, dict) or effective_record_company(item) != company_id:
            cache[key] = {"status": None, "cancellation_pending": None, "known": False}
        else:
            cache[key] = {"status": item.get('status'),
                          "cancellation_pending": item.get('status') == 'CANCELLATION_REQUESTED',
                          "known": True}
    return cache[key]


def summarize(records_result, linked):
    counts = {"not_started": 0, "in_progress": 0, "completed": 0, "cancelled": 0, "unknown_state": 0}
    for job in records_result['records']:
        state = execution_state(job)
        counts[{"NOT_STARTED": "not_started", "IN_PROGRESS": "in_progress", "COMPLETED": "completed",
                "CANCELLED": "cancelled"}.get(state, "unknown_state")] += 1
    total = len(records_result['records'])
    unverifiable = records_result['unverifiable']
    if records_result['malformed_links'] or unverifiable or counts['unknown_state']:
        outcome = 'UNVERIFIABLE'
    elif not linked and total == 0:
        outcome = 'NO_VISITS'
    elif total and counts['completed'] == total:
        outcome = 'ALL_COMPLETED'
    elif total and counts['cancelled'] == total:
        outcome = 'ALL_CANCELLED'
    elif counts['not_started'] or counts['in_progress']:
        outcome = 'ACTIVE'
    elif counts['completed'] and counts['cancelled']:
        outcome = 'PARTIALLY_COMPLETED_CANCELLED'
    else:
        outcome = 'UNVERIFIABLE'
    return dict(counts, total=total, unverifiable=unverifiable,
                excluded_other_tenant=records_result['foreign'], outcome=outcome)


def cancellation_history(booking):
    """Available history from the booking's audit_log. Ambiguous relationships are labelled."""
    entries, gaps = [], []
    log = booking.get('audit_log')
    if not isinstance(log, list):
        gaps.append('AUDIT_LOG_ABSENT')
        log = []
    for e in log:
        if not isinstance(e, dict):
            continue
        ts = e.get('timestamp') if isinstance(e.get('timestamp'), str) else None
        if e.get('decision') in ('APPROVE', 'DENY'):
            cyc = e.get('cancellation_request_id')
            entries.append({"type": "DECISION", "decision": e['decision'], "at": ts,
                            "result_status": e.get('status'),
                            "cycle_id": cyc if isinstance(cyc, str) else None,
                            "correlation": "LINKED" if isinstance(cyc, str) and cyc else "UNLINKED"})
        elif e.get('status') == 'CANCELLATION_REQUESTED':
            entries.append({"type": "REQUEST", "at": ts, "cycle_id": None, "correlation": "UNLINKED"})
        elif e.get('action') in ('ADMIN_CANCELLED',) or (e.get('action') == 'STATUS_CHANGE'
                                                         and e.get('to') == 'CANCELLED'):
            entries.append({"type": "DIRECT_CANCELLATION", "at": ts, "direct_cancellation_id": None,
                            "correlation": "BOOKING_LEVEL_ONLY"})
    if any(x['type'] == 'REQUEST' for x in entries):
        gaps.append('REQUEST_ENTRIES_HAVE_NO_CYCLE_ID')
    if any(x['type'] == 'DECISION' and x['correlation'] == 'UNLINKED' for x in entries):
        gaps.append('LEGACY_DECISION_WITHOUT_CYCLE_ID')
    if any(x['type'] == 'DIRECT_CANCELLATION' for x in entries):
        gaps.append('DIRECT_CANCELLATION_ID_STORED_ON_BOOKING_ONLY')
    if booking.get('status') in ('CANCELLED', 'CANCELLATION_REQUESTED') and not entries:
        gaps.append('CURRENT_STATE_WITHOUT_HISTORY')
    current = {
        "cancellation_request_id": booking.get('cancellation_request_id'),
        "decision": booking.get('cancellation_decision'),
        "decision_cycle_id": booking.get('cancellation_decision_request_id'),
        "direct_cancellation_id": booking.get('direct_cancellation_id'),
    }
    return {"entries": entries, "current": current, "gaps": gaps, "complete": not gaps}


def follow_ups(booking, records_result):
    from common.followup_failures import sanitize_sync_failures
    failures = sanitize_sync_failures(booking.get('sync_failures'))
    calendar_pending = None
    if booking.get('status') == 'CANCELLED':
        has_completed = any(execution_state(j) == 'COMPLETED' for j in records_result['records'])
        calendar_pending = any(execution_state(j) == 'CANCELLED' and j.get('google_event_id')
                               for j in records_result['records'])
        if booking.get('google_event_id') and not has_completed and not records_result['unverifiable']:
            calendar_pending = True
    notif = [f for f in failures if f.get('type') in ('NOTIFICATION', 'SNS_NOTIFICATION')]
    return {
        "recorded_failures": failures,
        "calendar_cleanup_pending": calendar_pending,
        "notification_state": "FAILURE_RECORDED" if notif else "NO_FAILURE_RECORDED",
        # A recovery repeats the already-applied cancellation (status CANCELLED) and never
        # creates a new cancellation; it is safe to repeat.
        "recovery_available": booking.get('status') == 'CANCELLED' and bool(failures or calendar_pending),
    }


def booking_detail_extras(table, booking, company_id):
    rr = booking_visit_records(table, booking, company_id)
    linked = resolve_linked_visit_ids(booking)
    return {
        "visit_summary": summarize(rr, bool(linked)),
        "visits": [project_admin_visit(j) for j in rr['records']],
        "cancellation_history": cancellation_history(booking),
        "follow_ups": follow_ups(booking, rr),
    }


CLIENT_STATE = {"NOT_STARTED": "SCHEDULED", "IN_PROGRESS": "IN_PROGRESS", "COMPLETED": "COMPLETED",
                "CANCELLED": "CANCELLED", "UNKNOWN": "UNAVAILABLE"}


def project_client_booking_visits(table, booking, company_id):
    rr = booking_visit_records(table, booking, company_id)
    linked = resolve_linked_visit_ids(booking)
    summary = summarize(rr, bool(linked))
    visits = []
    for i, job in enumerate(rr['records'], start=1):
        state = execution_state(job)
        w = _window(job)
        visits.append({
            "visit_number": i,
            "visit_date": _visit_date(job),
            "window": {"id": w["id"], "start_at": w["start_at"], "end_at": w["end_at"]},
            "service_type": job.get('service_type') or booking.get('service_type'),
            "outcome": CLIENT_STATE.get(state, "UNAVAILABLE"),
            "completed_at": job.get('completed_at') if state == 'COMPLETED' else None,
            "staff_first_name": first_name(job.get('worker_name')) if state != 'CANCELLED' else None,
        })
    return {
        "request_id": booking.get('request_id'),
        "service_type": booking.get('service_type'),
        "pet_names": booking.get('pet_names'),
        "booking_status": booking.get('status'),
        "summary": {k: summary[k] for k in ('total', 'not_started', 'in_progress', 'completed', 'cancelled',
                                            'outcome')},
        "visits": visits,
    }


# --- handlers ----------------------------------------------------------------------------------------

def _page(rows, fp, after, limit):
    if after is not None:
        rows = [r for r in rows if sort_key(r) > after]
    page = rows[:limit]
    nxt = encode_cursor(fp, sort_key(page[-1])) if len(rows) > limit and page else None
    return page, nxt


def _incomplete_body(reason, extra=None):
    body = {"complete": False, "reason": reason, "visits": [], "next_cursor": None,
            "message": "This list could not be read completely. Choose a shorter date range."}
    body.update(extra or {})
    return body


def admin_visits(table, company_id, params):
    queue = params.get('queue') or 'assigned'
    if queue not in QUEUES and queue != 'cancellation_pending':
        raise ReadError(400, 'INVALID_QUEUE', "Unknown queue")
    back, fwd = (29, 0) if queue in ('completed', 'cancelled') else (0, 13)
    start, end = resolve_range(params, back, fwd)
    limit = _limit(params)
    fp = _fingerprint(['admin', company_id, queue, start.isoformat(), end.isoformat()])
    after = decode_cursor(params.get('cursor'), fp)
    meta = {"queue": queue, "from": start.isoformat(), "to": end.isoformat(), "consistency": "EVENTUAL"}
    try:
        if queue == 'cancellation_pending':
            rows, unverifiable = collect_pending_cancellation_visits(table, company_id, start, end)
            meta["unverifiable_bookings"] = unverifiable
        else:
            statuses, states = QUEUES[queue]
            rows = collect_visits(table, company_id, statuses, states, start, end)
    except _Incomplete as inc:
        return _incomplete_body(inc.reason, meta)
    page, nxt = _page(rows, fp, after, limit)
    cache = {}
    visits = [project_admin_visit(j, _parent_view(table, j, company_id, cache)) for j in page]
    return dict(meta, complete=True, visits=visits, next_cursor=nxt, page_size=limit, total_in_range=len(rows))


def admin_counts(table, company_id, params):
    start, end = resolve_range(params, 0, 13)
    counts = {}
    for queue in COUNT_QUEUES:
        try:
            if queue == 'cancellation_pending':
                rows, unverifiable = collect_pending_cancellation_visits(table, company_id, start, end)
                counts[queue] = ({"count": len(rows), "exact": True} if not unverifiable else
                                 {"count": None, "exact": False, "reason": "UNVERIFIABLE_VISIT_LINKS"})
            else:
                statuses, states = QUEUES[queue]
                counts[queue] = {"count": len(collect_visits(table, company_id, statuses, states, start, end)),
                                 "exact": True}
        except _Incomplete as inc:
            counts[queue] = {"count": None, "exact": False, "reason": inc.reason}
    return {"from": start.isoformat(), "to": end.isoformat(), "consistency": "EVENTUAL",
            "as_of": vx._iso(vx.utc_now()), "counts": counts}


def staff_visits(table, company_id, worker, params):
    scope = params.get('scope') or 'today'
    if scope not in STAFF_SCOPES:
        raise ReadError(400, 'INVALID_SCOPE', "scope must be today, upcoming or history")
    today = business_today()
    if scope == 'today':
        start = end = today
    elif scope == 'upcoming':
        start, end = resolve_range(params, -1, 14)
        start = max(start, today + timedelta(days=1))
        if start > end:
            raise ReadError(400, 'INVALID_RANGE', "upcoming starts tomorrow")
    else:
        start, end = resolve_range(params, 30, 0)
        end = min(end, today)
        if start > end:
            raise ReadError(400, 'INVALID_RANGE', "history ends today")
    limit = _limit(params)
    fp = _fingerprint(['staff', company_id, worker, scope, start.isoformat(), end.isoformat()])
    after = decode_cursor(params.get('cursor'), fp)
    meta = {"scope": scope, "from": start.isoformat(), "to": end.isoformat(), "consistency": "EVENTUAL"}
    statuses, states = STAFF_SCOPES[scope]
    try:
        rows = collect_visits(table, company_id, statuses, states, start, end, worker=worker)
    except _Incomplete as inc:
        return _incomplete_body(inc.reason, meta)
    page, nxt = _page(rows, fp, after, limit)
    cache = {}
    visits = [project_staff_visit(j, _parent_view(table, j, company_id, cache)) for j in page]
    return dict(meta, complete=True, visits=visits, next_cursor=nxt, page_size=limit, total_in_range=len(rows))


def is_visit_read(path, params):
    p = (path or '').rstrip('/')
    return (params.get('view') in ('visits', 'visit_counts') and p.endswith('/admin/requests')) or \
        p.endswith('/admin/visits') or p.endswith('/admin/visits/counts') or p.endswith('/staff/visits')


def handle_admin_get(event, params, path):
    """Dispatch for the owner/admin queues, counts and the staff schedule."""
    from common.auth import get_claims, get_current_company_id, get_effective_role
    from common.db import table
    from common.response import format_response
    role = get_effective_role(event)
    try:
        company_id = get_current_company_id(event)
    except PermissionError:
        company_id = None
    if not isinstance(company_id, str) or not company_id:
        return format_response(403, {"error": "Forbidden"}, event)
    p = (path or '').rstrip('/')
    want_counts = params.get('view') == 'visit_counts' or p.endswith('/admin/visits/counts')
    want_staff = p.endswith('/staff/visits') or (role == 'staff' and not want_counts)
    try:
        if want_staff:
            if role != 'staff':
                return format_response(403, {"error": "Forbidden"}, event)
            worker = (get_claims(event).get('email') or '').strip().lower()
            if not worker:
                return format_response(403, {"error": "Forbidden"}, event)
            return format_response(200, staff_visits(table, company_id, worker, params), event)
        if role not in ('owner', 'admin'):
            return format_response(403, {"error": "Forbidden"}, event)
        body = admin_counts(table, company_id, params) if want_counts else admin_visits(table, company_id, params)
        return format_response(200, body, event)
    except ReadError as err:
        return format_response(err.status, {"error": err.message, "code": err.code}, event)


def handle_client_visits(event, client_id, company_id, request_id):
    """The client's own booking visits through a strict allowlist projection (404 otherwise)."""
    from common.auth import get_effective_role, validate_tenant_ownership, require_client_booking_access
    from common.db import table
    from common.response import format_response
    if get_effective_role(event) != 'client':
        return format_response(403, {"error": "Forbidden"}, event)
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', request_id):
        return format_response(404, {"error": "Booking not found"}, event)
    booking = table.get_item(Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"}).get('Item')
    if not isinstance(booking, dict) or not booking:
        return format_response(404, {"error": "Booking not found"}, event)
    try:
        validate_tenant_ownership(booking, event)
        require_client_booking_access(event, booking)
    except PermissionError:
        return format_response(404, {"error": "Booking not found"}, event)
    if effective_record_company(booking) != company_id:
        return format_response(404, {"error": "Booking not found"}, event)
    return format_response(200, project_client_booking_visits(table, booking, company_id), event)
