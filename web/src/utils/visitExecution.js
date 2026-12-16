/**
 * B2: Start / Complete availability for one exact visit (display only).
 *
 * The server is authoritative: it re-checks every action with its own clock and the
 * business timezone. This helper only reads the server-provided `execution` block
 * (UTC instants + business-local labels), so the device's own timezone never matters.
 * Keep identical to mobile/src/utils/visitExecution.ts (shared/fixtures/visit-execution-ui-cases.json).
 */
// R2: request statuses whose visits can be started/completed on the web.
export const EXECUTABLE_REQUEST_STATUSES = ['ASSIGNED', 'SCHEDULED', 'IN_PROGRESS'];

export const VISIT_NOTICE = Object.freeze({
  NOT_YET: 'NOT_YET',
  LATE: 'LATE',
  COMPLETED: 'COMPLETED',
  CANCELLED: 'CANCELLED',
  NOT_ASSIGNED: 'NOT_ASSIGNED',
});

const instant = (value) => {
  const ms = typeof value === 'string' ? Date.parse(value) : NaN;
  return Number.isNaN(ms) ? null : ms;
};

export function visitActionState(job, nowMs = Date.now()) {
  const status = job?.status;
  const ex = job?.execution || null;
  if (status === 'COMPLETED' || job?.completed_at) {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.COMPLETED, message: 'This visit is complete.' };
  }
  if (status === 'CANCELLED') {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.CANCELLED, message: 'This visit was cancelled.' };
  }
  if (status !== 'ASSIGNED') {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.NOT_ASSIGNED,
      message: 'This visit must be assigned before it can be started.' };
  }
  if (job?.started_at) return { canStart: false, canComplete: true, notice: null, message: null };
  const start = instant(ex?.start_available_at);
  if (start !== null && nowMs < start) {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.NOT_YET,
      message: `This visit can be started from ${ex.start_available_label}.` };
  }
  const end = instant(ex?.window_end_at);
  if (end !== null && nowMs >= end) {
    return { canStart: true, canComplete: false, notice: VISIT_NOTICE.LATE,
      message: `This visit's scheduled time ended ${ex.window_end_label}. Starting now will be recorded as a late start.` };
  }
  return { canStart: true, canComplete: false, notice: null, message: null };
}
