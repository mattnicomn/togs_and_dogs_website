/**
 * Master Scheduler "In Progress" filter (display only).
 *
 * "In Progress" is never a stored status. A visit is in progress when its stored status is
 * ASSIGNED, it has a valid recorded start (`started_at` parses as an instant), and it is not
 * finished (no `completed_at`). This mirrors the backend projection
 * (src/backend/common/visit_reads.execution_state): a record stored as IN_PROGRESS is not a known
 * lifecycle and never counts.
 *
 * A booking matches when at least one of its loaded visits (`job_completion_summary.jobs`) is in
 * progress, so a mixed booking (some visits completed or cancelled, one started) matches. A booking
 * without loaded visit details never matches: the filter fails closed instead of guessing.
 */

const validInstant = (value) => typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Date.parse(value));

export function isVisitInProgress(visit) {
  if (!visit || typeof visit !== 'object') return false;
  const status = typeof visit.status === 'string' ? visit.status.toUpperCase() : '';
  if (status !== 'ASSIGNED') return false;
  if (visit.completed_at) return false;
  return validInstant(visit.started_at);
}

export function bookingHasVisitInProgress(item) {
  if (!item || typeof item !== 'object') return false;
  const jobs = item.job_completion_summary?.jobs;
  if (Array.isArray(jobs)) return jobs.some(isVisitInProgress);
  // A visit record itself (JOB#...) is judged on its own fields.
  if (typeof item.PK === 'string' && item.PK.startsWith('JOB#')) return isVisitInProgress(item);
  return false;
}
