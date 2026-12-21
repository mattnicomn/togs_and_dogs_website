"""B3/B4 visit-level read contract (read-only).

Routing: API Gateway only defines ``GET /admin/requests``, ``GET /admin/requests/{requestId}`` and
``GET /client/requests`` for these reads (``modules/api/main.tf``). The reads are served as views
of those routed paths:

* ``GET /admin/requests?view=visits``                 owner/admin visit queues; staff schedule for staff
* ``GET /admin/requests?view=visit_counts``           owner/admin counts (same filters as the lists)
* ``GET /admin/requests?view=cancellation_requests``  owner/admin outstanding cancellation decisions
* ``GET /admin/requests/{id}?clientId=``              booking detail + summary/history/follow-ups
* ``GET /client/requests?view=visits&request_id=``    the client's own booking visits

The canonical paths (``/admin/visits``, ``/admin/visits/counts``, ``/staff/visits``,
``/client/requests/{id}/visits``) are accepted by the same dispatch for a later route change
(Terraform; not part of this source change).

Ordering: lists are globally chronological within the requested range, across pages. Every page
re-reads the bounded range (``StatusIndex``, tenant-filtered), sorts every match and returns the
rows after the cursor key.

Work bounds are per HTTP request (``ReadBudget``): index query calls, items evaluated by those
queries, and GetItem calls (hydration and verification). Each status partition is read at most
once per request. If the work would exceed a bound the response is ``complete: false`` with no
rows (lists) or ``count: null`` (counts); incomplete data is never presented as complete or zero.

Consistency: ``StatusIndex`` is eventually consistent. Every returned visit row is re-read with a
strongly consistent GetItem and must still match its list and the caller's authorization
(staff: still assigned to the caller) before it is returned; stale index entries are dropped.
"""
import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone

from boto3.dynamodb.conditions import Attr, Key

from common import visit_execution as vx
from common.tenant_read_scope import build_tenant_read_filter, effective_record_company
from common.visit_links import resolve_linked_visit_ids

# Range and page bounds.
MAX_RANGE_DAYS = 62            # inclusive date span
DEFAULT_PAGE = 50
MAX_PAGE = 100
QUERY_PAGE_LIMIT = 200         # items evaluated per index query call
MAX_MATCHES = 2000             # matching records held in memory per request
# Per-request work budget (see ReadBudget).
MAX_QUERY_CALLS = 30
MAX_ITEMS_EVALUATED = 6000
MAX_GET_ITEMS = 400
# A started, not completed visit stays on the staff Today list for this many earlier days.
# Older unfinished visits are OVERDUE: staff scope=overdue, admin queue=overdue_in_progress,
# a Today indicator and a dashboard count. No date bound; the read budget still applies.
IN_PROGRESS_LOOKBACK_DAYS = 2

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
    'overdue': (('ASSIGNED',), ('IN_PROGRESS',)),
}
COUNT_QUEUES = ('unassigned', 'assigned', 'in_progress', 'completed', 'cancelled')
OVERDUE_QUEUE = 'overdue_in_progress'
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class ReadError(Exception):
    def __init__(self, status, code, message):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


class Incomplete(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class ReadBudget:
    """All DynamoDB work of one HTTP request. Status partitions are read once and cached."""

    def __init__(self, table):
        self.table = table
        self.query_calls = 0
        self.items_evaluated = 0
        self.get_items = 0
        self._partitions = {}

    def get(self, pk, sk, consistent=True):
        if self.get_items >= MAX_GET_ITEMS:
            raise Incomplete('GET_LIMIT_REACHED')
        self.get_items += 1
        kwargs = {'Key': {'PK': pk, 'SK': sk}}
        if consistent:
            kwargs['ConsistentRead'] = True
        item = self.table.get_item(**kwargs).get('Item')
        return item if isinstance(item, dict) and item else None

    def partition(self, status, prefix, company_id):
        """Every item of one StatusIndex partition with the given key prefix, tenant-filtered."""
        key = (status, prefix, company_id)
        if key in self._partitions:
            return self._partitions[key]
        flt = (build_tenant_read_filter(company_id, allow_primary_legacy=True)
               & Attr('PK').begins_with(prefix))
        kwargs = {"IndexName": "StatusIndex", "KeyConditionExpression": Key('status').eq(status),
                  "FilterExpression": flt, "Limit": QUERY_PAGE_LIMIT}
        items = []
        while True:
            if self.query_calls >= MAX_QUERY_CALLS:
                raise Incomplete('READ_LIMIT_REACHED')
            self.query_calls += 1
            resp = self.table.query(**kwargs)
            self.items_evaluated += int(resp.get('ScannedCount', len(resp.get('Items', []))))
            if self.items_evaluated > MAX_ITEMS_EVALUATED:
                raise Incomplete('READ_LIMIT_REACHED')
            items.extend(i for i in resp.get('Items', []) if effective_record_company(i) == company_id)
            if len(items) > MAX_MATCHES:
                raise Incomplete('MATCH_LIMIT_REACHED')
            lek = resp.get('LastEvaluatedKey')
            if not lek:
                break
            kwargs['ExclusiveStartKey'] = lek
        self._partitions[key] = items
        return items

    def stats(self):
        return {"query_calls": self.query_calls, "items_evaluated": self.items_evaluated,
                "get_items": self.get_items}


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


def _job_id(job):
    pk = job.get('PK') or ''
    return pk[len('JOB#'):] if pk.startswith('JOB#') else ''


def _request_id(job):
    sk = job.get('SK') or ''
    return sk[len('REQ#'):] if sk.startswith('REQ#') else ''


def sort_key(job):
    d = vx.visit_date(job)
    sched = _schedule(job)
    start = vx._iso(sched['start']) if sched else '~'      # unknown time sorts last in its day
    return [d.isoformat() if d else '9999-12-31', start, str(job.get('job_id') or _job_id(job)),
            str(job.get('request_id') or _request_id(job))]


def _local_date_of(instant):
    try:
        dt = datetime.fromisoformat(str(instant).replace('Z', '+00:00'))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return vx.utc_to_local(dt).date()


def outcome_date(job):
    """Business-local date the visit reached its outcome (completion or cancellation time)."""
    state = execution_state(job)
    if state == 'COMPLETED' and job.get('completed_at'):
        return _local_date_of(job['completed_at'])
    if state == 'CANCELLED' and job.get('updated_at'):
        return _local_date_of(job['updated_at'])
    return None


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


def decode_cursor(cursor, fp, size=4):
    if cursor is None:
        return None
    try:
        if not isinstance(cursor, str) or len(cursor) > 1024:
            raise ValueError()
        pad = '=' * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(cursor + pad).decode('utf-8'))
        key = data.get('k')
        if (data.get('v') != 1 or data.get('f') != fp or not isinstance(key, list) or len(key) != size
                or not all(isinstance(k, str) and len(k) <= 200 for k in key)):
            raise ValueError()
        return key
    except Exception:
        raise ReadError(400, 'INVALID_CURSOR', "The page cursor is invalid for this query. Reload the list.")


# --- collection ---------------------------------------------------------------------------------------

def collect_visits(budget, company_id, statuses, keep):
    """Every tenant visit in ``statuses`` for which ``keep(job)`` is true, sorted globally."""
    seen, out = set(), []
    for status in statuses:
        for job in budget.partition(status, 'JOB#', company_id):
            key = (job.get('PK'), job.get('SK'))
            if key in seen or not keep(job):
                continue
            seen.add(key)
            out.append(job)
            if len(out) > MAX_MATCHES:
                raise Incomplete('MATCH_LIMIT_REACHED')
    out.sort(key=sort_key)
    return out


def _in_range(job, start, end):
    d = vx.visit_date(job)
    return d is not None and start <= d <= end


def queue_predicate(queue, start, end):
    states = QUEUES[queue][1]
    return lambda job: _in_range(job, start, end) and execution_state(job) in states


def _staff_today_keep(job, today, now):
    """Today: the business date's visits, an overnight visit from yesterday still inside its
    window, and any started visit not yet completed (for a bounded lookback)."""
    state = execution_state(job)
    d = vx.visit_date(job)
    if d is None or state not in STAFF_SCOPES['today'][1]:
        return False
    if d == today:
        return True
    if state == 'IN_PROGRESS':
        return today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS) <= d < today
    if state == 'NOT_STARTED' and d == today - timedelta(days=1):
        sched = _schedule(job)
        return bool(sched) and sched['end'] > now      # still inside an overnight window
    return False


def is_overdue(job, today):
    """Started, not completed, and dated before the Today carry-over window (any age)."""
    d = vx.visit_date(job)
    return (execution_state(job) == 'IN_PROGRESS' and d is not None
            and d < today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS))


def staff_category(job, today):
    """How a staff row relates to the business day."""
    d = vx.visit_date(job)
    if d is not None and d == today:
        return 'TODAY'
    if execution_state(job) in ('COMPLETED', 'CANCELLED'):
        return 'HISTORY'
    if d is None:
        return 'UNKNOWN'
    if d > today:
        return 'UPCOMING'
    return 'OVERDUE' if is_overdue(job, today) else 'ONGOING'


def _staff_history_keep(job, start, end):
    state = execution_state(job)
    if state not in STAFF_SCOPES['history'][1]:
        return False
    od = outcome_date(job)
    return _in_range(job, start, end) or (od is not None and start <= od <= end)


def booking_visit_records(budget, booking, company_id):
    """Strongly consistent reads of the booking's linked visits (``visit_links``)."""
    pk = booking.get('PK') or ''
    request_id = booking.get('request_id') or (pk[len('REQ#'):] if pk.startswith('REQ#') else '')
    ids = resolve_linked_visit_ids(booking)
    res = {'records': [], 'unverifiable': 0, 'foreign': 0, 'malformed_links': ids is None,
           'linked': bool(ids)}
    if ids is None:
        res['unverifiable'] = 1
        return res
    for jid in ids:
        try:
            item = budget.get(f"JOB#{jid}", f"REQ#{request_id}")
        except Incomplete:
            raise
        except Exception:
            item = None
        if item is None:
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
            "state": execution_state(job),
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


def project_staff_visit(job, parent, actions):
    out = project_admin_visit(job, parent, include_notes=True)
    out.pop('client_id', None)
    out["staff"] = {"worker_name": job.get('worker_name')}
    out["actions"] = actions
    return out


def _parent_view(budget, job, company_id, cache):
    request_id = job.get('request_id') or _request_id(job)
    client_id = job.get('client_id')
    unknown = {"status": None, "cancellation_pending": None, "known": False}
    if not request_id or not client_id:
        return unknown
    key = (request_id, client_id)
    if key not in cache:
        item = budget.get(f"REQ#{request_id}", f"CLIENT#{client_id}")
        if not isinstance(item, dict) or effective_record_company(item) != company_id:
            cache[key] = unknown
        else:
            cache[key] = {"status": item.get('status'),
                          "cancellation_pending": item.get('status') == 'CANCELLATION_REQUESTED',
                          "known": True}
    return cache[key]


def summarize(rr):
    counts = {"not_started": 0, "in_progress": 0, "completed": 0, "cancelled": 0, "unknown_state": 0}
    for job in rr['records']:
        counts[{"NOT_STARTED": "not_started", "IN_PROGRESS": "in_progress", "COMPLETED": "completed",
                "CANCELLED": "cancelled"}.get(execution_state(job), "unknown_state")] += 1
    total = len(rr['records'])
    if rr['malformed_links'] or rr['unverifiable'] or counts['unknown_state']:
        outcome = 'UNVERIFIABLE'
    elif not rr['linked'] and total == 0:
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
    return dict(counts, total=total, unverifiable=rr['unverifiable'],
                excluded_other_tenant=rr['foreign'], outcome=outcome)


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


def follow_ups(booking, rr):
    from common.followup_failures import sanitize_sync_failures
    failures = sanitize_sync_failures(booking.get('sync_failures'))
    calendar_pending = None
    if booking.get('status') == 'CANCELLED':
        has_completed = any(execution_state(j) == 'COMPLETED' for j in rr['records'])
        calendar_pending = any(execution_state(j) == 'CANCELLED' and j.get('google_event_id')
                               for j in rr['records'])
        if booking.get('google_event_id') and not has_completed and not rr['unverifiable']:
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
    budget = ReadBudget(table)
    try:
        rr = booking_visit_records(budget, booking, company_id)
    except Incomplete as inc:
        return {"visit_summary": {"outcome": "UNAVAILABLE", "reason": inc.reason}, "visits": [],
                "cancellation_history": cancellation_history(booking),
                "follow_ups": {"recorded_failures": [], "calendar_cleanup_pending": None,
                               "notification_state": "UNKNOWN", "recovery_available": None}}
    return {
        "visit_summary": summarize(rr),
        "visits": [project_admin_visit(j) for j in rr['records']],
        "cancellation_history": cancellation_history(booking),
        "follow_ups": follow_ups(booking, rr),
    }


CLIENT_STATE = {"NOT_STARTED": "SCHEDULED", "IN_PROGRESS": "IN_PROGRESS", "COMPLETED": "COMPLETED",
                "CANCELLED": "CANCELLED", "UNKNOWN": "UNAVAILABLE"}


def project_client_booking_visits(table, booking, company_id):
    budget = ReadBudget(table)
    rr = booking_visit_records(budget, booking, company_id)
    summary = summarize(rr)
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


# --- verification of returned rows -----------------------------------------------------------------------

def _verify_rows(budget, candidates, company_id, keep, worker=None):
    """Re-read each candidate strongly; keep only rows that still match and are authorized."""
    out = []
    for job in candidates:
        fresh = budget.get(job.get('PK'), job.get('SK'))
        if fresh is None or effective_record_company(fresh) != company_id:
            continue
        if worker is not None and str(fresh.get('worker_id') or '').strip().lower() != worker:
            continue                  # reassigned or unassigned since the index entry was written
        if not keep(fresh):
            continue
        out.append(fresh)
    return out


def _page(budget, rows, fp, after, limit, company_id, keep, worker=None):
    if after is not None:
        rows = [r for r in rows if sort_key(r) > after]
    candidates = rows[:limit]
    more = len(rows) > limit
    page = _verify_rows(budget, candidates, company_id, keep, worker)
    nxt = encode_cursor(fp, sort_key(candidates[-1])) if more and candidates else None
    return page, nxt


def _incomplete_body(reason, extra=None):
    body = {"complete": False, "reason": reason, "visits": [], "next_cursor": None,
            "message": "This list could not be read completely. Choose a shorter date range."}
    body.update(extra or {})
    return body


# --- handlers ----------------------------------------------------------------------------------------

def admin_visits(table, company_id, params):
    queue = params.get('queue') or 'assigned'
    if queue not in QUEUES and queue not in ('cancellation_pending', OVERDUE_QUEUE):
        raise ReadError(400, 'INVALID_QUEUE', "Unknown queue")
    limit = _limit(params)
    budget = ReadBudget(table)
    if queue == OVERDUE_QUEUE:
        # Every unfinished visit dated before the in_progress window, oldest first. Not date-ranged.
        today = business_today()
        fp = _fingerprint(['admin', company_id, queue, today.isoformat()])
        after = decode_cursor(params.get('cursor'), fp)
        meta = {"queue": queue, "from": None,
                "to": (today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS + 1)).isoformat(),
                "consistency": "EVENTUAL"}
        keep = lambda j: is_overdue(j, today)
        try:
            rows = collect_visits(budget, company_id, QUEUES['in_progress'][0], keep)
            page, nxt = _page(budget, rows, fp, after, limit, company_id, keep)
            cache = {}
            visits = [project_admin_visit(j, _parent_view(budget, j, company_id, cache)) for j in page]
        except Incomplete as inc:
            return _incomplete_body(inc.reason, dict(meta, work=budget.stats()))
        return dict(meta, complete=True, visits=visits, next_cursor=nxt, page_size=limit,
                    total_in_range=len(rows), work=budget.stats())
    back, fwd = (29, 0) if queue in ('completed', 'cancelled') else (
        (IN_PROGRESS_LOOKBACK_DAYS, 13) if queue == 'in_progress' else (0, 13))
    start, end = resolve_range(params, back, fwd)
    fp = _fingerprint(['admin', company_id, queue, start.isoformat(), end.isoformat()])
    after = decode_cursor(params.get('cursor'), fp)
    meta = {"queue": queue, "from": start.isoformat(), "to": end.isoformat(), "consistency": "EVENTUAL"}
    try:
        if queue == 'cancellation_pending':
            rows, unverifiable = _pending_visits(budget, company_id, start, end)
            meta["unverifiable_requests"] = unverifiable
            keep = lambda j: _in_range(j, start, end) and execution_state(j) in ('NOT_STARTED', 'IN_PROGRESS')
        else:
            keep = queue_predicate(queue, start, end)
            rows = collect_visits(budget, company_id, QUEUES[queue][0], keep)
        page, nxt = _page(budget, rows, fp, after, limit, company_id, keep)
        cache = {}
        visits = [project_admin_visit(j, _parent_view(budget, j, company_id, cache)) for j in page]
    except Incomplete as inc:
        return _incomplete_body(inc.reason, dict(meta, work=budget.stats()))
    return dict(meta, complete=True, visits=visits, next_cursor=nxt, page_size=limit,
                total_in_range=len(rows), work=budget.stats())


def _pending_bookings(budget, company_id):
    rows = budget.partition('CANCELLATION_REQUESTED', 'REQ#', company_id)
    return sorted(rows, key=lambda b: (str(b.get('cancellation_requested_at') or ''),
                                       str(b.get('request_id') or b.get('PK') or '')))


def _pending_visits(budget, company_id, start, end):
    """Active visits affected by outstanding cancellation requests (one row per visit)."""
    out, unverifiable = [], 0
    for booking in _pending_bookings(budget, company_id):
        rr = booking_visit_records(budget, booking, company_id)
        if rr['unverifiable']:
            unverifiable += 1
        for job in rr['records']:
            if _in_range(job, start, end) and execution_state(job) in ('NOT_STARTED', 'IN_PROGRESS'):
                out.append(job)
    out.sort(key=sort_key)
    return out, unverifiable


def cancellation_requests(table, company_id, params):
    """Every outstanding cancellation decision: one row per booking in CANCELLATION_REQUESTED,
    including bookings with no remaining active visits, legacy parent-only bookings and
    bookings whose visit links cannot be verified. Not date-filtered."""
    limit = _limit(params)
    fp = _fingerprint(['requests', company_id])
    after = decode_cursor(params.get('cursor'), fp, size=2)
    budget = ReadBudget(table)
    try:
        bookings = _pending_bookings(budget, company_id)
        keyed = [([str(b.get('cancellation_requested_at') or ''), str(b.get('request_id') or b.get('PK') or '')], b)
                 for b in bookings]
        if after is not None:
            keyed = [kb for kb in keyed if kb[0] > after]
        candidates = keyed[:limit]
        rows = []
        for key, b in candidates:
            fresh = budget.get(b.get('PK'), b.get('SK'))
            if (fresh is None or effective_record_company(fresh) != company_id
                    or fresh.get('status') != 'CANCELLATION_REQUESTED'):
                continue                                     # decided since the index entry
            rr = booking_visit_records(budget, fresh, company_id)
            summary = summarize(rr)
            active = [j for j in rr['records'] if execution_state(j) in ('NOT_STARTED', 'IN_PROGRESS')]
            attention = []
            if summary['outcome'] == 'UNVERIFIABLE':
                attention.append('VISIT_LINKS_UNVERIFIABLE')
            if summary['outcome'] == 'NO_VISITS':
                attention.append('NO_LINKED_VISITS')
            elif not active and summary['outcome'] != 'UNVERIFIABLE':
                attention.append('NO_ACTIVE_VISITS_REMAIN')
            if any(execution_state(j) == 'IN_PROGRESS' for j in active):
                attention.append('VISIT_IN_PROGRESS')
            rows.append({
                "request_id": fresh.get('request_id'), "client_id": fresh.get('client_id'),
                "client_name": fresh.get('client_name'), "pet_names": fresh.get('pet_names'),
                "service_type": fresh.get('service_type'), "status": fresh.get('status'),
                "cancellation_request_id": fresh.get('cancellation_request_id'),
                "requested_at": fresh.get('cancellation_requested_at'),
                "visit_summary": summary,
                "affected_visits": [{"job_id": j.get('job_id') or _job_id(j), "visit_date": _visit_date(j),
                                     "state": execution_state(j),
                                     "staff": ({"worker_name": j.get('worker_name')} if j.get('worker_id') else None)}
                                    for j in active],
                "attention": attention,
            })
        nxt = encode_cursor(fp, candidates[-1][0]) if len(keyed) > limit and candidates else None
    except Incomplete as inc:
        return {"complete": False, "reason": inc.reason, "requests": [], "next_cursor": None,
                "consistency": "EVENTUAL", "work": budget.stats()}
    return {"complete": True, "requests": rows, "next_cursor": nxt, "page_size": limit,
            "total_outstanding": len(bookings), "consistency": "EVENTUAL", "work": budget.stats()}


def admin_counts(table, company_id, params):
    """Counts for the dashboard. One request-level budget; each status partition is read once and
    shared by every count that needs it. An unknown count is null, never zero."""
    start, end = resolve_range(params, 0, 13)
    today = business_today()
    budget = ReadBudget(table)
    counts = {}
    for queue in COUNT_QUEUES:
        # in_progress defaults to the same carry-over window as its queue (from today - 2 days).
        q_start = (min(start, today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS))
                   if queue == 'in_progress' and params.get('from') is None else start)
        try:
            counts[queue] = {"count": len(collect_visits(budget, company_id, QUEUES[queue][0],
                                                         queue_predicate(queue, q_start, end))),
                             "exact": True}
        except Incomplete as inc:
            counts[queue] = {"count": None, "exact": False, "reason": inc.reason}
    try:
        counts[OVERDUE_QUEUE] = {"count": len(collect_visits(budget, company_id, QUEUES['in_progress'][0],
                                                             lambda j: is_overdue(j, today))),
                                 "exact": True}
    except Incomplete as inc:
        counts[OVERDUE_QUEUE] = {"count": None, "exact": False, "reason": inc.reason}
    try:
        bookings = _pending_bookings(budget, company_id)
        counts['cancellation_requests'] = {"count": len(bookings), "exact": True}
    except Incomplete as inc:
        counts['cancellation_requests'] = {"count": None, "exact": False, "reason": inc.reason}
        bookings = None
    if bookings is None:
        counts['cancellation_pending_visits'] = {"count": None, "exact": False,
                                                 "reason": counts['cancellation_requests']['reason']}
    else:
        try:
            rows, unverifiable = _pending_visits(budget, company_id, start, end)
            counts['cancellation_pending_visits'] = (
                {"count": len(rows), "exact": True} if not unverifiable else
                {"count": None, "exact": False, "reason": "UNVERIFIABLE_VISIT_LINKS"})
        except Incomplete as inc:
            counts['cancellation_pending_visits'] = {"count": None, "exact": False, "reason": inc.reason}
    return {"from": start.isoformat(), "to": end.isoformat(), "consistency": "EVENTUAL",
            "as_of": vx._iso(vx.utc_now()), "counts": counts, "work": budget.stats()}


def staff_visits(table, company_id, worker, params):
    scope = params.get('scope') or 'today'
    if scope not in STAFF_SCOPES:
        raise ReadError(400, 'INVALID_SCOPE', "scope must be today, upcoming, overdue or history")
    today = business_today()
    now = vx.utc_now()
    overdue_keep = lambda j: is_overdue(j, today)
    if scope == 'overdue':
        start = None
        end = today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS + 1)
        keep = overdue_keep
    elif scope == 'today':
        start = today - timedelta(days=IN_PROGRESS_LOOKBACK_DAYS)
        end = today
        keep = lambda j: _staff_today_keep(j, today, now)
    elif scope == 'upcoming':
        start, end = resolve_range(params, -1, 14)
        start = max(start, today + timedelta(days=1))
        if start > end:
            raise ReadError(400, 'INVALID_RANGE', "upcoming starts tomorrow")
        keep = lambda j: _in_range(j, start, end) and execution_state(j) in STAFF_SCOPES['upcoming'][1]
    else:
        # History: outcomes in the range by visit date OR by outcome date (a future-dated visit
        # cancelled or completed early is still found).
        start, end = resolve_range(params, 30, 0)
        keep = lambda j: _staff_history_keep(j, start, end)
    limit = _limit(params)
    s_iso = start.isoformat() if start else None
    fp = _fingerprint(['staff', company_id, worker, scope, s_iso, end.isoformat(),
                       today.isoformat() if scope in ('today', 'overdue') else ''])
    after = decode_cursor(params.get('cursor'), fp)
    meta = {"scope": scope, "from": s_iso, "to": end.isoformat(), "consistency": "EVENTUAL"}
    budget = ReadBudget(table)

    def mine(j):
        return str(j.get('worker_id') or '').strip().lower() == worker

    try:
        def staff_keep(j):
            return mine(j) and keep(j)
        rows = collect_visits(budget, company_id, STAFF_SCOPES[scope][0], staff_keep)
        page, nxt = _page(budget, rows, fp, after, limit, company_id, keep, worker=worker)
        cache = {}
        visits = []
        for j in page:
            parent = _parent_view(budget, j, company_id, cache)
            d = vx.describe(j, now=now, parent_status=parent.get('status'))
            actions = {"can_start": d['can_start'], "can_complete": d['can_complete'],
                       "start_blocked_reason": d['start_blocked_reason'],
                       "start_deadline_at": d['start_deadline_at']}
            row = project_staff_visit(j, parent, actions)
            row["category"] = staff_category(j, today)
            visits.append(row)
    except Incomplete as inc:
        return _incomplete_body(inc.reason, dict(meta, work=budget.stats()))
    body = dict(meta, complete=True, visits=visits, next_cursor=nxt, page_size=limit,
                total_in_range=len(rows), work=budget.stats())
    if scope == 'today':
        # Attention indicator for the caller's own older unfinished visits (scope=overdue lists them).
        # Shares the cached ASSIGNED partition; each candidate is re-verified like a returned row.
        try:
            cands = collect_visits(budget, company_id, STAFF_SCOPES['overdue'][0],
                                   lambda j: mine(j) and overdue_keep(j))
            n = len(_verify_rows(budget, cands, company_id, overdue_keep, worker=worker))
            body["overdue_in_progress"] = {"count": n, "exact": True}
        except Incomplete as inc:
            body["overdue_in_progress"] = {"count": None, "exact": False, "reason": inc.reason}
        body["work"] = budget.stats()
    return body


def is_visit_read(path, params):
    p = (path or '').rstrip('/')
    return (params.get('view') in ('visits', 'visit_counts', 'cancellation_requests')
            and p.endswith('/admin/requests')) or \
        p.endswith('/admin/visits') or p.endswith('/admin/visits/counts') or p.endswith('/staff/visits')


def handle_admin_get(event, params, path):
    """Dispatch for the owner/admin queues, counts, cancellation requests and the staff schedule."""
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
    view = params.get('view')
    want_counts = view == 'visit_counts' or p.endswith('/admin/visits/counts')
    want_requests = view == 'cancellation_requests'
    want_staff = p.endswith('/staff/visits') or (role == 'staff' and not want_counts and not want_requests)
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
        if want_counts:
            body = admin_counts(table, company_id, params)
        elif want_requests:
            body = cancellation_requests(table, company_id, params)
        else:
            body = admin_visits(table, company_id, params)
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
    booking = table.get_item(Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                             ConsistentRead=True).get('Item')
    if not isinstance(booking, dict) or not booking:
        return format_response(404, {"error": "Booking not found"}, event)
    try:
        validate_tenant_ownership(booking, event)
        require_client_booking_access(event, booking)
    except PermissionError:
        return format_response(404, {"error": "Booking not found"}, event)
    if effective_record_company(booking) != company_id:
        return format_response(404, {"error": "Booking not found"}, event)
    try:
        return format_response(200, project_client_booking_visits(table, booking, company_id), event)
    except Incomplete:
        return format_response(200, {"request_id": booking.get('request_id'), "visits": [],
                                     "summary": {"outcome": "UNAVAILABLE"}}, event)
