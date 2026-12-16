/**
 * B1B: user-safe text for cancellation follow-up failures (decision `warnings` and
 * REQUEST.sync_failures). Only allowlisted codes/types map to fixed messages; the
 * server-supplied `error` text is NEVER rendered, so legacy entries that hold raw
 * exception text (ARNs, account ids, provider errors) cannot reach the screen.
 * Keep the codes in sync with src/backend/common/followup_failures.py.
 */
export const FOLLOWUP_FAILURE_MESSAGES: Readonly<Record<string, string>> = Object.freeze({
  AUDIT_LOG_FAILED: 'The audit record for this decision could not be written.',
  JOB_MISSING: 'One or more visit records for this booking were not found.',
  JOB_CASCADE_FAILED: 'One or more visits could not be updated.',
  JOB_NOT_CANCELLABLE: 'One or more visits were left unchanged because their status could not be verified as cancellable.',
  JOB_TENANT_MISMATCH: 'One or more visit records were left unchanged because they belong to a different business.',
  CALENDAR_CLEANUP_FAILED: 'A calendar event could not be removed.',
  CALENDAR_TENANT_MISMATCH: 'A calendar event was not removed because its visit belongs to a different business.',
  CALENDAR_CLEANUP_SKIPPED: 'Calendar cleanup was skipped for this booking because its visit records could not be verified.',
  NOTIFICATION_FAILED: 'Cancellation emails could not be sent.',
  NOTIFICATION_PARTIAL: 'Some cancellation emails could not be sent.',
  SMS_NOTIFICATION_FAILED: 'The staff text alert could not be sent.',
  FOLLOW_UP_FAILED: 'A follow-up step did not complete.',
});

/** Legacy entries carry only a `type`; map it to its default code. */
const TYPE_DEFAULT_CODE: Readonly<Record<string, string>> = Object.freeze({
  AUDIT_LOG: 'AUDIT_LOG_FAILED',
  JOB_MISSING: 'JOB_MISSING',
  JOB_CASCADE: 'JOB_CASCADE_FAILED',
  GOOGLE_CALENDAR: 'CALENDAR_CLEANUP_FAILED',
  NOTIFICATION: 'NOTIFICATION_FAILED',
  SNS_NOTIFICATION: 'SMS_NOTIFICATION_FAILED',
});

const has = (o: Readonly<Record<string, string>>, k: unknown): k is string =>
  typeof k === 'string' && Object.prototype.hasOwnProperty.call(o, k);

const TYPE_LABEL: Readonly<Record<string, string>> = Object.freeze({
  AUDIT_LOG: 'Audit record',
  JOB_MISSING: 'Visit records',
  JOB_CASCADE: 'Visit update',
  GOOGLE_CALENDAR: 'Google Calendar cleanup',
  NOTIFICATION: 'Cancellation email',
  SNS_NOTIFICATION: 'Staff text alert',
});

/** "<allowlisted step label>: <fixed safe message>" — never server-supplied text. */
export function formatFollowupFailure(entry: unknown): string {
  const e = (entry && typeof entry === 'object' ? entry : {}) as { type?: unknown };
  const label = has(TYPE_LABEL, e.type) ? TYPE_LABEL[e.type] : 'Follow-up step';
  return `${label}: ${describeFollowupFailure(entry)}`;
}

export function describeFollowupFailure(entry: unknown): string {
  const e = (entry && typeof entry === 'object' ? entry : {}) as { code?: unknown; type?: unknown };
  if (has(FOLLOWUP_FAILURE_MESSAGES, e.code)) return FOLLOWUP_FAILURE_MESSAGES[e.code];
  if (has(TYPE_DEFAULT_CODE, e.type)) return FOLLOWUP_FAILURE_MESSAGES[TYPE_DEFAULT_CODE[e.type]];
  return FOLLOWUP_FAILURE_MESSAGES.FOLLOW_UP_FAILED;
}
