"""B1B: stable, user-safe follow-up failure records for cancellation side effects.

A follow-up failure (audit write, job cascade, calendar cleanup, email, staff SMS) is
reported to callers and persisted on REQUEST.sync_failures ONLY as an allowlisted
``type`` + ``code`` with a fixed safe ``error`` message. Raw exception text (AWS error
messages, ARNs, account ids, stack traces, provider responses, event ids) never leaves
the server; it goes to logs in redacted form.

``sanitize_sync_failures`` is also applied when REQUEST records are returned by the
admin/staff booking APIs, so legacy entries written before B1B (which may contain raw
exception text) are never served verbatim. Stored records are not modified.
"""
import re

# code -> fixed user-safe message
FOLLOWUP_FAILURE_MESSAGES = {
    "AUDIT_LOG_FAILED": "The audit record for this decision could not be written.",
    "JOB_MISSING": "One or more visit records for this booking were not found.",
    "JOB_CASCADE_FAILED": "One or more visits could not be updated.",
    "JOB_NOT_CANCELLABLE": "One or more visits were left unchanged because their status could not be verified as cancellable.",
    "JOB_TENANT_MISMATCH": "One or more visit records were left unchanged because they belong to a different business.",
    "CALENDAR_CLEANUP_FAILED": "A calendar event could not be removed.",
    "CALENDAR_TENANT_MISMATCH": "A calendar event was not removed because its visit belongs to a different business.",
    "CALENDAR_CLEANUP_SKIPPED": "Calendar cleanup was skipped for this booking because its visit records could not be verified.",
    "NOTIFICATION_FAILED": "Cancellation emails could not be sent.",
    "NOTIFICATION_PARTIAL": "Some cancellation emails could not be sent.",
    "SMS_NOTIFICATION_FAILED": "The staff text alert could not be sent.",
    "FOLLOW_UP_FAILED": "A follow-up step did not complete.",
}

# legacy/current ``type`` -> default code (types are kept for client compatibility)
TYPE_DEFAULT_CODE = {
    "AUDIT_LOG": "AUDIT_LOG_FAILED",
    "JOB_MISSING": "JOB_MISSING",
    "JOB_CASCADE": "JOB_CASCADE_FAILED",
    "GOOGLE_CALENDAR": "CALENDAR_CLEANUP_FAILED",
    "NOTIFICATION": "NOTIFICATION_FAILED",
    "SNS_NOTIFICATION": "SMS_NOTIFICATION_FAILED",
}

_CODE_TYPES = {
    "JOB_NOT_CANCELLABLE": "JOB_CASCADE",
    "JOB_TENANT_MISMATCH": "JOB_CASCADE",
    "CALENDAR_TENANT_MISMATCH": "GOOGLE_CALENDAR",
    "CALENDAR_CLEANUP_SKIPPED": "GOOGLE_CALENDAR",
    "NOTIFICATION_PARTIAL": "NOTIFICATION",
}

_MAX_TS_LEN = 40


def followup_failure(kind, code):
    """Build a safe failure entry. Unknown kinds/codes collapse to FOLLOW_UP/FOLLOW_UP_FAILED."""
    kind = kind if kind in TYPE_DEFAULT_CODE else "FOLLOW_UP"
    if code not in FOLLOWUP_FAILURE_MESSAGES:
        code = TYPE_DEFAULT_CODE.get(kind, "FOLLOW_UP_FAILED")
    return {"type": kind, "code": code, "error": FOLLOWUP_FAILURE_MESSAGES[code]}


def sanitize_failure_entry(entry):
    """Return a safe copy of one stored/legacy failure entry; never echoes raw ``error`` text."""
    if not isinstance(entry, dict):
        return followup_failure("FOLLOW_UP", "FOLLOW_UP_FAILED")
    kind = entry.get("type") if isinstance(entry.get("type"), str) else None
    code = entry.get("code") if isinstance(entry.get("code"), str) else None
    if code not in FOLLOWUP_FAILURE_MESSAGES:
        code = TYPE_DEFAULT_CODE.get(kind, "FOLLOW_UP_FAILED")
    if kind not in TYPE_DEFAULT_CODE:
        kind = _CODE_TYPES.get(code) or next(
            (k for k, c in TYPE_DEFAULT_CODE.items() if c == code), "FOLLOW_UP")
    safe = {"type": kind, "code": code, "error": FOLLOWUP_FAILURE_MESSAGES[code]}
    ts = entry.get("timestamp")
    if isinstance(ts, str) and len(ts) <= _MAX_TS_LEN and re.fullmatch(r"[0-9T:.+\-Z]+", ts):
        safe["timestamp"] = ts
    return safe


def sanitize_sync_failures(value):
    """Sanitize a REQUEST.sync_failures value (list of entries); anything else -> []."""
    if not isinstance(value, list):
        return []
    return [sanitize_failure_entry(e) for e in value]


_ARN = re.compile(r"arn:aws[a-z-]*:[^\s\"',)]*")
_ACCOUNT = re.compile(r"\b\d{12}\b")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def redact_for_log(value, limit=300):
    """Redact ARNs, 12-digit account ids and email addresses for diagnostic logs."""
    text = str(value)
    text = _ARN.sub("<arn>", text)
    text = _ACCOUNT.sub("<account>", text)
    text = _EMAIL.sub("<email>", text)
    return text[:limit]
