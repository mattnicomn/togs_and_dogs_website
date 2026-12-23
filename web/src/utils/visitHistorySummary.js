// AG-4B (Codex review): truthful booking-level visit outcome summary for web views.
//
// A mixed-outcome or "N of M completed" summary is only presented when the complete
// linked-visit set is verified. Never infer that remaining visits were cancelled from
// a partial `job_completion_summary.jobs` array, a missing link set, or the parent
// booking status. Conflicting backend totals fail closed to "unverified".

const ACTIVE_STATUSES = new Set(['ASSIGNED', 'APPROVED', 'SCHEDULED', 'JOB_CREATED', 'IN_PROGRESS', 'NOT_STARTED']);

const isValidVisitId = (value) => typeof value === 'string' && value.trim().length > 0;

/**
 * Deduplicated linked child visit IDs from `job_ids` plus a distinct legacy `job_id`.
 * Returns `null` when the link set is malformed (unverifiable), `[]` when absent.
 */
export const resolveLinkedVisitIds = (record) => {
  if (!record || typeof record !== 'object') return null;
  const candidates = [];
  if (record.job_ids !== undefined && record.job_ids !== null) {
    if (!Array.isArray(record.job_ids)) return null;
    candidates.push(...record.job_ids);
  }
  if (record.job_id !== undefined && record.job_id !== null) candidates.push(record.job_id);
  const seen = new Set();
  const ordered = [];
  for (const raw of candidates) {
    if (!isValidVisitId(raw)) return null;
    if (!seen.has(raw)) {
      seen.add(raw);
      ordered.push(raw);
    }
  }
  return ordered;
};

const buildLabel = (outcome, total, completed, cancelled) => {
  if (outcome === 'PARTIALLY_COMPLETED_CANCELLED') {
    return {
      label: cancelled === 1
        ? 'Partially Completed — Remaining Visit Cancelled'
        : 'Partially Completed — Remaining Visits Cancelled',
      detail: `${completed} of ${total} visits completed · ${cancelled} cancelled`,
    };
  }
  if (outcome === 'ALL_COMPLETED') return { label: total > 1 ? `All ${total} Visits Completed` : 'Visit Completed', detail: null };
  if (outcome === 'ALL_CANCELLED') return { label: total > 1 ? `All ${total} Visits Cancelled` : 'Visit Cancelled', detail: null };
  return { label: null, detail: null };
};

const unverified = (shown, completedShown, cancelledShown, reason) => ({
  outcome: 'UNVERIFIABLE',
  isVerified: false,
  isMixedOutcome: false,
  label: null,
  detail: null,
  total: null,
  completed: completedShown,
  cancelled: cancelledShown,
  shown,
  reason,
});

/**
 * @param {object|null} parent  parent booking record (job_ids / job_id / occurrence_hydration_failed)
 * @param {object|null} completionSummary  `job_completion_summary` ({ total?, jobs[] })
 */
export const summarizeLinkedVisitHistory = (parent, completionSummary) => {
  const jobs = Array.isArray(completionSummary?.jobs) ? completionSummary.jobs : [];
  const shown = jobs.length;
  const completedShown = jobs.filter((j) => String(j?.status || '').toUpperCase() === 'COMPLETED').length;
  const cancelledShown = jobs.filter((j) => String(j?.status || '').toUpperCase() === 'CANCELLED').length;

  if (shown === 0) return unverified(0, 0, 0, 'NO_VISITS_LOADED');
  if (parent?.occurrence_hydration_failed) return unverified(shown, completedShown, cancelledShown, 'HYDRATION_FAILED');

  const jobsById = new Map();
  for (const job of jobs) {
    if (!job || !isValidVisitId(job.job_id) || jobsById.has(job.job_id)) {
      return unverified(shown, completedShown, cancelledShown, 'VISIT_IDENTITY_UNVERIFIABLE');
    }
    jobsById.set(job.job_id, job);
  }

  const linkedIds = resolveLinkedVisitIds(parent);
  if (linkedIds === null) return unverified(shown, completedShown, cancelledShown, 'LINKS_MALFORMED');

  const declaredTotal = typeof completionSummary?.total === 'number' && Number.isFinite(completionSummary.total)
    ? completionSummary.total
    : null;

  let expectedTotal;
  if (linkedIds.length > 0) {
    if (!linkedIds.every((id) => jobsById.has(id)) || jobsById.size !== linkedIds.length) {
      return unverified(shown, completedShown, cancelledShown, 'LINKED_VISITS_MISSING');
    }
    expectedTotal = linkedIds.length;
  } else if (declaredTotal !== null) {
    expectedTotal = declaredTotal;
  } else {
    return unverified(shown, completedShown, cancelledShown, 'LINKS_ABSENT');
  }

  if (declaredTotal !== null && declaredTotal !== expectedTotal) {
    return unverified(shown, completedShown, cancelledShown, 'CONFLICTING_TOTALS');
  }
  if (shown !== expectedTotal) return unverified(shown, completedShown, cancelledShown, 'INCOMPLETE_HYDRATION');

  let active = 0;
  for (const job of jobs) {
    const st = String(job?.status || '').toUpperCase();
    if (st === 'COMPLETED' || st === 'CANCELLED') continue;
    if (ACTIVE_STATUSES.has(st)) active += 1;
    else return unverified(shown, completedShown, cancelledShown, 'UNKNOWN_VISIT_STATUS');
  }

  let outcome = 'ACTIVE';
  if (completedShown === expectedTotal) outcome = 'ALL_COMPLETED';
  else if (cancelledShown === expectedTotal) outcome = 'ALL_CANCELLED';
  else if (completedShown > 0 && cancelledShown > 0 && active === 0) outcome = 'PARTIALLY_COMPLETED_CANCELLED';

  const { label, detail } = buildLabel(outcome, expectedTotal, completedShown, cancelledShown);
  return {
    outcome,
    isVerified: true,
    isMixedOutcome: outcome === 'PARTIALLY_COMPLETED_CANCELLED',
    label,
    detail,
    total: expectedTotal,
    completed: completedShown,
    cancelled: cancelledShown,
    shown,
    reason: null,
  };
};
