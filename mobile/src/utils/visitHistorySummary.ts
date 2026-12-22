import { PetRequest } from '../types';
import { isValidVisitId, resolveLinkedVisitIds } from './occurrences';

export type VisitOutcomeKind =
  | 'PARTIALLY_COMPLETED_CANCELLED'
  | 'ALL_COMPLETED'
  | 'ALL_CANCELLED'
  | 'ACTIVE'
  | 'NO_VISITS'
  | 'UNVERIFIABLE';

export interface VisitOutcomeSummary {
  outcome: VisitOutcomeKind;
  label: string | null;
  detail: string | null;
  total: number;
  completed: number;
  cancelled: number;
  active: number;
  isMixedOutcome: boolean;
  isVerified: boolean;
}

const buildLabel = (
  outcome: VisitOutcomeKind,
  total: number,
  completed: number,
  cancelled: number,
  parentStatus: string,
): { label: string | null; detail: string | null; isMixedOutcome: boolean } => {
  if (outcome === 'PARTIALLY_COMPLETED_CANCELLED') {
    return {
      label:
        cancelled === 1
          ? 'Partially Completed — Remaining Visit Cancelled'
          : 'Partially Completed — Remaining Visits Cancelled',
      detail: `${completed} of ${total} visits completed · ${cancelled} cancelled`,
      isMixedOutcome: true,
    };
  }
  if (outcome === 'ALL_COMPLETED') {
    return {
      label: total > 1 ? `All ${total} Visits Completed` : 'Visit Completed',
      detail: total > 1 ? `${completed} of ${total} visits completed` : null,
      isMixedOutcome: false,
    };
  }
  if (outcome === 'ALL_CANCELLED') {
    return {
      label: total > 1 ? `All ${total} Visits Cancelled` : 'Visit Cancelled',
      detail: total > 1 ? `${cancelled} of ${total} visits cancelled` : null,
      isMixedOutcome: false,
    };
  }
  if (outcome === 'ACTIVE') {
    if (completed > 0) {
      const suffix =
        parentStatus === 'CANCELLATION_REQUESTED' ? ' · Cancellation Decision Pending' : '';
      return {
        label: `${completed} of ${total} Visits Completed${suffix}`,
        detail:
          cancelled > 0
            ? `${completed} completed · ${cancelled} cancelled · ${total - completed - cancelled} remaining`
            : `${total - completed} visit${total - completed === 1 ? '' : 's'} remaining`,
        isMixedOutcome: cancelled > 0,
      };
    }
    return { label: null, detail: null, isMixedOutcome: false };
  }
  return { label: null, detail: null, isMixedOutcome: false };
};

/**
 * Computes a truthful booking-level visit outcome summary strictly from authoritative
 * server `visit_summary` or verified `job_completion_summary.jobs`.
 * Never infers completion or cancellation from the parent booking status alone.
 */
export const summarizeAuthoritativeVisitOutcomes = (
  request: (PetRequest & { visit_summary?: any }) | null | undefined,
): VisitOutcomeSummary => {
  const unverified: VisitOutcomeSummary = {
    outcome: 'UNVERIFIABLE',
    label: null,
    detail: null,
    total: 0,
    completed: 0,
    cancelled: 0,
    active: 0,
    isMixedOutcome: false,
    isVerified: false,
  };

  if (!request || typeof request !== 'object') return unverified;
  const parentStatus = String(request.status || '').toUpperCase();

  const serverSummary = request.visit_summary;
  if (serverSummary && typeof serverSummary === 'object' && typeof serverSummary.outcome === 'string') {
    const rawOutcome = serverSummary.outcome.toUpperCase() as VisitOutcomeKind;
    if (rawOutcome === 'UNVERIFIABLE') return unverified;
    const total = typeof serverSummary.total === 'number' ? serverSummary.total : 0;
    const completed = typeof serverSummary.completed === 'number' ? serverSummary.completed : 0;
    const cancelled = typeof serverSummary.cancelled === 'number' ? serverSummary.cancelled : 0;
    const active =
      (typeof serverSummary.not_started === 'number' ? serverSummary.not_started : 0) +
      (typeof serverSummary.in_progress === 'number' ? serverSummary.in_progress : 0);
    const { label, detail, isMixedOutcome } = buildLabel(rawOutcome, total, completed, cancelled, parentStatus);
    return {
      outcome: rawOutcome,
      label,
      detail,
      total,
      completed,
      cancelled,
      active,
      isMixedOutcome,
      isVerified: rawOutcome !== 'NO_VISITS' || total === 0,
    };
  }

  if (request.occurrence_hydration_failed) return unverified;
  const linkedIds = resolveLinkedVisitIds(request);
  if (linkedIds === null) return unverified;

  const jobs = request.job_completion_summary?.jobs;
  if (!Array.isArray(jobs) || jobs.length === 0) {
    return unverified;
  }

  const jobsById = new Map<string, any>();
  for (const job of jobs) {
    if (!job || !isValidVisitId(job.job_id)) {
      return unverified;
    }
    jobsById.set(job.job_id, job);
  }

  if (linkedIds.length > 0 && !linkedIds.every((id) => jobsById.has(id))) {
    return unverified;
  }

  // AG-4B (Codex review): a partial jobs array must never be presented as the complete
  // history. Without linked IDs, a declared server total is required; any conflicting
  // declared total or duplicate/extra visit identities fail closed.
  const rawDeclared = request.job_completion_summary?.total;
  const declaredTotal =
    typeof rawDeclared === 'number' && Number.isFinite(rawDeclared) ? rawDeclared : null;
  if (jobsById.size !== jobs.length) return unverified;
  if (linkedIds.length === 0) {
    if (declaredTotal === null || declaredTotal !== jobs.length) return unverified;
  } else {
    if (jobsById.size !== linkedIds.length) return unverified;
    if (declaredTotal !== null && declaredTotal !== linkedIds.length) return unverified;
  }

  const targetJobs = linkedIds.length > 0 ? linkedIds.map((id) => jobsById.get(id)) : jobs;
  const total = targetJobs.length;
  let completed = 0;
  let cancelled = 0;
  let active = 0;

  for (const job of targetJobs) {
    const st = String(job?.status || '').toUpperCase();
    if (st === 'COMPLETED') completed += 1;
    else if (st === 'CANCELLED') cancelled += 1;
    else if (['ASSIGNED', 'APPROVED', 'SCHEDULED', 'JOB_CREATED', 'IN_PROGRESS'].includes(st)) active += 1;
    else return unverified;
  }

  let outcome: VisitOutcomeKind = 'ACTIVE';
  if (completed === total) outcome = 'ALL_COMPLETED';
  else if (cancelled === total) outcome = 'ALL_CANCELLED';
  else if (completed > 0 && cancelled > 0 && active === 0) outcome = 'PARTIALLY_COMPLETED_CANCELLED';

  const { label, detail, isMixedOutcome } = buildLabel(outcome, total, completed, cancelled, parentStatus);
  return {
    outcome,
    label,
    detail,
    total,
    completed,
    cancelled,
    active,
    isMixedOutcome,
    isVerified: true,
  };
};
