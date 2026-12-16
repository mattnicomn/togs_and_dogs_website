"""B2: visit execution rules (start / complete) shared by the backend handlers.

Authoritative server time and the business timezone decide whether a visit may start:

* A visit's schedule comes from its own JOB record (exact occurrence):
  - fixed services (canonical OVERNIGHT): ``fixedStartTime`` on the visit date until
    ``fixedEndTime`` (next day when the service crosses midnight);
  - window services (canonical MORNING / MIDDAY / EVENING): the window's start/end on the
    visit date (shared/constants/service-types.json);
  - anything else (legacy services, ANYTIME / AFTERNOON, no window): the whole visit date.
* Start is refused before the schedule start, allowed during it, and allowed after it ends
  with ``start_timing = LATE`` and a warning.
* Only ASSIGNED, not-yet-started, not-completed, not-cancelled visits can start; completion
  requires a recorded start. No minimum duration and no override are applied.

The business timezone is the one the calendar integration already uses (America/New_York).
If the platform's tz database is unavailable, the US Eastern rule (DST from the second
Sunday of March 02:00 to the first Sunday of November 02:00) is used instead; schedule
boundaries never fall inside the 01:00-03:00 transition hours.
"""
import re
from datetime import date, datetime, time, timedelta, timezone

from common.generated_service_types import SERVICE_TYPES

BUSINESS_TIMEZONE = "America/New_York"
_SERVICES = SERVICE_TYPES["services"]
_WINDOWS = SERVICE_TYPES["windows"]
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Stable codes (also returned to clients with HTTP 409).
VISIT_ALREADY_COMPLETED = "VISIT_ALREADY_COMPLETED"
VISIT_CANCELLED = "VISIT_CANCELLED"
VISIT_NOT_ASSIGNED = "VISIT_NOT_ASSIGNED"
VISIT_SCHEDULE_UNKNOWN = "VISIT_SCHEDULE_UNKNOWN"
VISIT_NOT_YET_STARTABLE = "VISIT_NOT_YET_STARTABLE"
VISIT_NOT_STARTED = "VISIT_NOT_STARTED"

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
    fixed = job.get("occurrence_schedule_mode") == "fixed" or job.get("canonical_schedule_mode") == "fixed"
    if fixed:
        start_t = _parse_hhmm(job.get("canonical_fixed_start_time") or meta.get("fixedStartTime"))
        end_t = _parse_hhmm(job.get("canonical_fixed_end_time") or meta.get("fixedEndTime"))
        crosses = job.get("canonical_crosses_midnight")
        if crosses is None:
            crosses = meta.get("crossesMidnight", False)
        if start_t and end_t:
            end_d = d + timedelta(days=1) if crosses else d
            return {"kind": "fixed", "window": None, "date": d.isoformat(),
                    "start": local_to_utc(d, start_t, zone), "end": local_to_utc(end_d, end_t, zone)}
    window = job.get("occurrence_window") or job.get("visit_window")
    wm = _WINDOWS.get(window) if isinstance(window, str) else None
    start_t = _parse_hhmm((wm or {}).get("start"))
    end_t = _parse_hhmm((wm or {}).get("end"))
    if start_t and end_t:
        return {"kind": "window", "window": window, "date": d.isoformat(),
                "start": local_to_utc(d, start_t, zone), "end": local_to_utc(d, end_t, zone)}
    return {"kind": "date", "window": window if isinstance(window, str) else None, "date": d.isoformat(),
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


def evaluate_start(job, now=None, zone=_zone):
    """Return (allowed, code, message, timing, schedule)."""
    status = job.get("status") or "JOB_CREATED"
    if status == "COMPLETED" or job.get("completed_at"):
        return False, VISIT_ALREADY_COMPLETED, "This visit is already completed.", None, None
    if status == "CANCELLED":
        return False, VISIT_CANCELLED, "This visit was cancelled and cannot be started.", None, None
    if status != "ASSIGNED":
        return False, VISIT_NOT_ASSIGNED, "This visit must be assigned before it can be started.", None, None
    sched = visit_schedule(job, zone)
    if sched is None:
        return (False, VISIT_SCHEDULE_UNKNOWN,
                "This visit has no valid scheduled date, so it cannot be started. Ask the office to fix the booking.",
                None, None)
    now = _now(now)
    if now < sched["start"]:
        return (False, VISIT_NOT_YET_STARTABLE,
                f"This visit can be started from {_label(sched['start'], zone)}.", None, sched)
    return True, None, None, (START_LATE if now >= sched["end"] else START_ON_TIME), sched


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


def describe(job, now=None, zone=_zone):
    """Client-facing execution state for read APIs (display only; actions are re-checked)."""
    now = _now(now)
    status = job.get("status") or "JOB_CREATED"
    sched = visit_schedule(job, zone)
    out = {"timezone": BUSINESS_TIMEZONE, "schedule_kind": sched["kind"] if sched else None,
           "start_available_at": _iso(sched["start"]) if sched else None,
           "window_end_at": _iso(sched["end"]) if sched else None,
           "start_available_label": _label(sched["start"], zone) if sched else None,
           "window_end_label": _label(sched["end"], zone) if sched else None}
    allowed, code, _msg, timing, _s = evaluate_start(job, now, zone)
    started = bool(job.get("started_at"))
    out["can_start"] = bool(allowed) and not started
    out["start_blocked_reason"] = None if (allowed or started) else code
    out["late"] = timing == START_LATE and not started
    out["can_complete"] = evaluate_complete(job)[0] and status != "COMPLETED"
    return out
