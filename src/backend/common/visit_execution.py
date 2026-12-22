"""B2: visit execution rules (start / complete) shared by the backend handlers.

Authoritative server time and the business timezone decide whether a visit may start:

* A visit's schedule comes from its own JOB record (exact occurrence):
  - fixed services (canonical OVERNIGHT): ``fixedStartTime`` on the visit date until
    ``fixedEndTime`` (next day when the service crosses midnight);
  - window services (canonical MORNING / MIDDAY / EVENING): the window's start/end on the
    visit date (shared/constants/service-types.json);
  - anything else (legacy services, ANYTIME / AFTERNOON, no window): the whole visit date.
* Start is refused before the schedule start, allowed during it, and allowed after it ends
  with ``start_timing = LATE`` and a warning, but only through the scheduled business-local
  date (or a cross-midnight window's configured end); later it is refused
  (``VISIT_START_DATE_PASSED``). No automatic rollover and no bypass.
* A pending cancellation request on the parent booking blocks new starts
  (``VISIT_CANCELLATION_PENDING``); an already-started visit can still be completed.
* Only ASSIGNED, not-yet-started, not-completed, not-cancelled visits can start; completion
  requires a recorded start. No minimum duration and no override are applied.

The business timezone is the one the calendar integration already uses (America/New_York).
If the platform's tz database is unavailable, the US Eastern rule (DST from the second
Sunday of March 02:00 to the first Sunday of November 02:00) is used instead; schedule
boundaries never fall inside the 01:00-03:00 transition hours.
"""
import re
from datetime import date, datetime, time, timedelta, timezone

from common.service_contract import SERVICE_METADATA, WINDOW_METADATA

BUSINESS_TIMEZONE = "America/New_York"
_SERVICES = SERVICE_METADATA
_WINDOWS = WINDOW_METADATA
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Stable codes (also returned to clients with HTTP 409).
VISIT_ALREADY_COMPLETED = "VISIT_ALREADY_COMPLETED"
VISIT_CANCELLED = "VISIT_CANCELLED"
VISIT_NOT_ASSIGNED = "VISIT_NOT_ASSIGNED"
VISIT_SCHEDULE_UNKNOWN = "VISIT_SCHEDULE_UNKNOWN"
VISIT_NOT_YET_STARTABLE = "VISIT_NOT_YET_STARTABLE"
VISIT_NOT_STARTED = "VISIT_NOT_STARTED"
VISIT_CANCELLATION_PENDING = "VISIT_CANCELLATION_PENDING"
VISIT_BOOKING_UNKNOWN = "VISIT_BOOKING_UNKNOWN"
VISIT_START_DATE_PASSED = "VISIT_START_DATE_PASSED"

START_ON_TIME = "ON_TIME"
START_LATE = "LATE"


def _zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(BUSINESS_TIMEZONE)
    except Exception:
        return None


def _nth_sunday(year, month, n):
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _eastern_offset_hours(local_dt):
    """UTC offset for a naive US Eastern wall-clock time (fallback rule)."""
    start = datetime.combine(_nth_sunday(local_dt.year, 3, 2), time(2, 0))
    end = datetime.combine(_nth_sunday(local_dt.year, 11, 1), time(2, 0))
    return -4 if start <= local_dt < end else -5


def local_to_utc(d, t, zone=_zone):
    """Business-local wall clock (date + time) -> aware UTC datetime."""
    naive = datetime.combine(d, t)
    tz = zone() if callable(zone) else zone
    if tz is not None:
        return naive.replace(tzinfo=tz).astimezone(timezone.utc)
    return (naive - timedelta(hours=_eastern_offset_hours(naive))).replace(tzinfo=timezone.utc)


def utc_to_local(dt, zone=_zone):
    tz = zone() if callable(zone) else zone
    if tz is not None:
        return dt.astimezone(tz).replace(tzinfo=None)
    probe = (dt.astimezone(timezone.utc) + timedelta(hours=-5)).replace(tzinfo=None)
    return (dt.astimezone(timezone.utc) + timedelta(hours=_eastern_offset_hours(probe))).replace(tzinfo=None)


def _parse_hhmm(value):
    m = _TIME_RE.match(value) if isinstance(value, str) else None
    return time(int(m.group(1)), int(m.group(2))) if m else None


def visit_date(job):
    for key in ("occurrence_date", "scheduled_date", "start_date"):
        v = job.get(key)
        if isinstance(v, str) and _DATE_RE.match(v):
            try:
                return date.fromisoformat(v)
            except ValueError:
                return None
    return None


def visit_schedule(job, zone=_zone):
    """Return the visit's business-local schedule as UTC instants, or None if unknown."""
    d = visit_date(job)
    if d is None:
        return None
    meta = _SERVICES.get(job.get("service_type")) or {}
    mode = meta.get("scheduleMode")
    fixed = (job.get("occurrence_schedule_mode") == "fixed" or job.get("canonical_schedule_mode") == "fixed"
             or mode == "fixed")
    if fixed:
        # A fixed-schedule visit with unreadable times is malformed, never a whole day.
        start_t = _parse_hhmm(job.get("canonical_fixed_start_time") or meta.get("fixedStartTime"))
        end_t = _parse_hhmm(job.get("canonical_fixed_end_time") or meta.get("fixedEndTime"))
        crosses = job.get("canonical_crosses_midnight")
        if crosses is None:
            crosses = meta.get("crossesMidnight", False)
        if not (start_t and end_t):
            return None
        end_d = d + timedelta(days=1) if crosses else d
        return {"kind": "fixed", "window": None, "date": d.isoformat(),
                "start": local_to_utc(d, start_t, zone), "end": local_to_utc(end_d, end_t, zone)}
    window = job.get("occurrence_window") or job.get("visit_window")
    if isinstance(window, str) and window.strip():
        wm = _WINDOWS.get(window)
        if wm is None:
            return None   # unrecognized window value: malformed, not a whole day
        start_t = _parse_hhmm(wm.get("start"))
        end_t = _parse_hhmm(wm.get("end"))
        if start_t and end_t:
            allowed = meta.get("allowedWindowIds") or []
            if allowed and window not in allowed:
                return None   # a modern service booked with a window it does not offer
            return {"kind": "window", "window": window, "date": d.isoformat(),
                    "start": local_to_utc(d, start_t, zone), "end": local_to_utc(d, end_t, zone)}
        if wm.get("start") is not None or wm.get("end") is not None:
            return None   # configured window with unreadable times
        # Genuine legacy flexible windows (ANYTIME, AFTERNOON: no times configured).
    elif window is not None and not isinstance(window, str):
        return None
    elif mode == "selectable_windows":
        return None   # a modern windowed service without its window is malformed
    # Legacy / flexible visit: the whole business-local date.
    return {"kind": "date", "window": window if isinstance(window, str) and window.strip() else None,
            "date": d.isoformat(),
            "start": local_to_utc(d, time(0, 0), zone), "end": local_to_utc(d + timedelta(days=1), time(0, 0), zone)}


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _label(dt, zone=_zone):
    lt = utc_to_local(dt, zone)
    hour = lt.hour % 12 or 12
    return f"{lt.strftime('%a, %b')} {lt.day} at {hour}:{lt.minute:02d} {'PM' if lt.hour >= 12 else 'AM'}"


def utc_now():
    """Authoritative server time (single seam so tests can pin the clock)."""
    return datetime.now(timezone.utc)


def _now(now):
    return now if now is not None else utc_now()


def start_deadline(sched, zone=_zone):
    """Last instant (exclusive) at which a visit may still be started.

    Owner decision (2026-12-17): late starts are allowed through the scheduled
    business-local date, never on a later date. A service whose configured window
    crosses midnight (fixed OVERNIGHT) may start until its configured window end on the
    following day; the end time comes from the visit or the service configuration, so it
    is never hardcoded here.
    """
    day_end = local_to_utc(date.fromisoformat(sched["date"]) + timedelta(days=1), time(0, 0), zone)
    return max(sched["end"], day_end)


def evaluate_start(job, now=None, zone=_zone, parent_status=None):
    """Return (allowed, code, message, timing, schedule).

    ``parent_status`` is the parent booking's status when the caller has read it. A
    pending cancellation request blocks new starts (owner decision 2026-12-17); an
    already-started visit is not affected (see evaluate_complete).
    """
    status = job.get("status") or "JOB_CREATED"
    if status == "COMPLETED" or job.get("completed_at"):
        return False, VISIT_ALREADY_COMPLETED, "This visit is already completed.", None, None
    if status == "CANCELLED" or parent_status == "CANCELLED":
        return False, VISIT_CANCELLED, "This visit was cancelled and cannot be started.", None, None
    if status != "ASSIGNED":
        return False, VISIT_NOT_ASSIGNED, "This visit must be assigned before it can be started.", None, None
    if parent_status == "CANCELLATION_REQUESTED":
        return (False, VISIT_CANCELLATION_PENDING,
                "A cancellation request is pending for this booking, so new visits cannot be started.",
                None, None)
    sched = visit_schedule(job, zone)
    if sched is None:
        return (False, VISIT_SCHEDULE_UNKNOWN,
                "This visit has no valid scheduled date, so it cannot be started. Ask the office to fix the booking.",
                None, None)
    now = _now(now)
    if now < sched["start"]:
        return (False, VISIT_NOT_YET_STARTABLE,
                f"This visit can be started from {_label(sched['start'], zone)}.", None, sched)
    if now >= start_deadline(sched, zone):
        return (False, VISIT_START_DATE_PASSED,
                "This visit's scheduled date has passed, so it can no longer be started. "
                "Contact the office to correct it.", None, sched)
    return True, None, None, (START_LATE if now >= sched["end"] else START_ON_TIME), sched


START_JOB_CONDITION = ("attribute_not_exists(started_at) AND attribute_not_exists(completed_at) "
                       "AND #stat = :assigned")
START_PARENT_CONDITION = ("attribute_exists(PK) AND (attribute_not_exists(#pstat) OR "
                          "(#pstat <> :p_requested AND #pstat <> :p_cancelled))")


def start_visit_transaction(table, job_key, parent_key, parent_item, update_expression, values):
    """Write a visit Start atomically with a check of its parent booking.

    One DynamoDB TransactWriteItems call: the conditional JOB update (not started, not
    completed, ASSIGNED) and a ConditionCheck on the parent REQ (exists, same tenant tag as
    observed, no pending cancellation request, not cancelled). Either both conditions hold
    and the start is written, or nothing is written. No other record is written.

    IAM: the ConditionCheck operand is authorized by ``dynamodb:ConditionCheckItem`` and the
    Update operand by ``dynamodb:UpdateItem`` (the TransactWriteItems action name itself
    grants nothing). Raises the botocore ClientError (TransactionCanceledException) on a
    failed condition so the caller can re-read and classify.

    Serialization: ``table`` is a boto3 *resource* Table, whose ``meta.client`` applies the
    DynamoDB attribute-value transformer itself, so operands are passed as NATIVE Python
    values (pre-serialized AttributeValues would be double-serialized).
    """
    def enc(mapping):
        return dict(mapping)

    parent_condition = START_PARENT_CONDITION
    parent_names = {"#pstat": "status"}
    parent_values = {":p_requested": "CANCELLATION_REQUESTED", ":p_cancelled": "CANCELLED"}
    if "company_id" in parent_item:
        parent_condition += " AND #pcid = :p_cid"
        parent_names["#pcid"] = "company_id"
        parent_values[":p_cid"] = parent_item["company_id"]
    else:
        parent_condition += " AND attribute_not_exists(#pcid)"
        parent_names["#pcid"] = "company_id"
    items = [
        {"Update": {
            "TableName": table.name,
            "Key": enc(job_key),
            "UpdateExpression": update_expression,
            "ConditionExpression": START_JOB_CONDITION,
            "ExpressionAttributeNames": {"#stat": "status"},
            "ExpressionAttributeValues": enc(values),
        }},
        {"ConditionCheck": {
            "TableName": table.name,
            "Key": enc(parent_key),
            "ConditionExpression": parent_condition,
            "ExpressionAttributeNames": parent_names,
            "ExpressionAttributeValues": enc(parent_values),
        }},
    ]
    table.meta.client.transact_write_items(TransactItems=items)
    return items


def late_start_warning(sched, zone=_zone):
    return (f"This visit's scheduled time ended {_label(sched['end'], zone)}. "
            "It has been recorded as a late start.")


def evaluate_complete(job):
    """Return (allowed, code, message). COMPLETED is handled by callers as an idempotent replay."""
    status = job.get("status") or "JOB_CREATED"
    if status == "CANCELLED":
        return False, VISIT_CANCELLED, "This visit was cancelled and cannot be completed."
    if status != "ASSIGNED":
        return False, VISIT_NOT_ASSIGNED, "This visit must be assigned and started before it can be completed."
    if not job.get("started_at"):
        return False, VISIT_NOT_STARTED, "Start this visit before marking it complete."
    return True, None, None


def _parse_instant(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def describe(job, now=None, zone=_zone, parent_status=None):
    """Client-facing execution state for read APIs (display only; actions are re-checked)."""
    now = _now(now)
    status = job.get("status") or "JOB_CREATED"
    sched = visit_schedule(job, zone)
    deadline = start_deadline(sched, zone) if sched else None
    out = {"timezone": BUSINESS_TIMEZONE, "schedule_kind": sched["kind"] if sched else None,
           "start_available_at": _iso(sched["start"]) if sched else None,
           "window_end_at": _iso(sched["end"]) if sched else None,
           "start_deadline_at": _iso(deadline) if deadline else None,
           "start_available_label": _label(sched["start"], zone) if sched else None,
           "window_end_label": _label(sched["end"], zone) if sched else None,
           "start_deadline_label": _label(deadline, zone) if deadline else None}
    allowed, code, _msg, timing, _s = evaluate_start(job, now, zone, parent_status=parent_status)
    started = bool(job.get("started_at"))
    completed = status == "COMPLETED" or bool(job.get("completed_at"))
    out["can_start"] = bool(allowed) and not started
    out["start_blocked_reason"] = None if (allowed or started) else code
    out["late"] = timing == START_LATE and not started
    out["can_complete"] = evaluate_complete(job)[0] and status != "COMPLETED"
    out["cancellation_pending"] = parent_status == "CANCELLATION_REQUESTED"
    # Display only (no persisted status): a started, not completed, not cancelled visit.
    out["in_progress"] = started and not completed and status != "CANCELLED"
    out["late_start"] = job.get("start_timing") == START_LATE
    started_dt = _parse_instant(job.get("started_at"))
    out["started_label"] = _label(started_dt, zone) if started_dt else None
    return out
