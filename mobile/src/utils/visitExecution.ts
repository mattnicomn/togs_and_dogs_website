/**
 * B2: Start / Complete availability for one exact visit (display only).
 *
 * The server is authoritative: it re-checks every action with its own clock and the
 * business timezone. This helper only reads the server-provided `execution` block
 * (UTC instants + business-local labels), so the device's own timezone never matters.
 * Keep identical to web/src/utils/visitExecution.js (shared/fixtures/visit-execution-ui-cases.json).
 *
 * Owner decisions (2026-12-17): a pending cancellation blocks new starts but an
 * already-started visit can still be completed; late starts are allowed only through the
 * scheduled business-local date (the server's start_deadline_at); a started visit shows as
 * In Progress without any stored status change.
 */
export const VISIT_NOTICE = Object.freeze({
  NOT_YET: 'NOT_YET',
  LATE: 'LATE',
  MISSED: 'MISSED',
  CANCELLATION_PENDING: 'CANCELLATION_PENDING',
  COMPLETED: 'COMPLETED',
  CANCELLED: 'CANCELLED',
  NOT_ASSIGNED: 'NOT_ASSIGNED',
} as const);

export type VisitNotice = (typeof VISIT_NOTICE)[keyof typeof VISIT_NOTICE];

export interface VisitExecutionInfo {
  start_available_at?: string | null;
  window_end_at?: string | null;
  start_deadline_at?: string | null;
  start_available_label?: string | null;
  window_end_label?: string | null;
  start_deadline_label?: string | null;
  cancellation_pending?: boolean | null;
  in_progress?: boolean | null;
  late_start?: boolean | null;
  started_label?: string | null;
}

export interface VisitActionState {
  canStart: boolean;
  canComplete: boolean;
  notice: VisitNotice | null;
  message: string | null;
}

interface VisitLike {
  status?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  start_timing?: string | null;
  execution?: VisitExecutionInfo | null;
}

const instant = (value: unknown): number | null => {
  const ms = typeof value === 'string' ? Date.parse(value) : NaN;
  return Number.isNaN(ms) ? null : ms;
};

export function visitActionState(job: VisitLike | null | undefined, nowMs: number = Date.now()): VisitActionState {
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
  if (ex?.cancellation_pending) {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.CANCELLATION_PENDING,
      message: 'This visit cannot be started while a cancellation request is pending.' };
  }
  const start = instant(ex?.start_available_at);
  if (start !== null && nowMs < start) {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.NOT_YET,
      message: `This visit can be started from ${ex?.start_available_label}.` };
  }
  const deadline = instant(ex?.start_deadline_at);
  if (deadline !== null && nowMs >= deadline) {
    return { canStart: false, canComplete: false, notice: VISIT_NOTICE.MISSED,
      message: `This visit's scheduled date has passed, so it can no longer be started. Contact the office to correct it.` };
  }
  const end = instant(ex?.window_end_at);
  if (end !== null && nowMs >= end) {
    return { canStart: true, canComplete: false, notice: VISIT_NOTICE.LATE,
      message: `This visit's scheduled time ended ${ex?.window_end_label}. Starting now will be recorded as a late start.` };
  }
  return { canStart: true, canComplete: false, notice: null, message: null };
}

/** B2 display labels (no stored status): In Progress for a started visit, and a late-start marker. */
export function visitProgress(job: VisitLike | null | undefined): { inProgress: boolean; lateStart: boolean } {
  const status = job?.status;
  const done = status === 'COMPLETED' || Boolean(job?.completed_at);
  const inProgress = Boolean(job?.started_at) && !done && status !== 'CANCELLED';
  const lateStart = job?.start_timing === 'LATE';
  return { inProgress, lateStart };
}
