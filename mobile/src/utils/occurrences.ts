import { JobOccurrence, PetRequest } from '../types';

export interface MobileOccurrence extends JobOccurrence {
  legacy?: boolean;
  actionBlocked?: boolean;
}

export interface ActionJobResolution {
  jobId: string | null;
  error: string | null;
}

const windowRank: Record<string, number> = { MORNING: 0, MIDDAY: 1, EVENING: 2 };

export const VISIT_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/;

export const isValidVisitId = (value: unknown): value is string =>
  typeof value === 'string' && VISIT_ID_RE.test(value);

/**
 * Aligns mobile linked-visit resolution with backend `src/backend/common/visit_links.py`:
 * - `job_ids` (when present and non-null) must be an Array of valid visit IDs, deduplicated in stored order.
 * - `job_id` (when present and non-null) must be a valid visit ID, appended if distinct from `job_ids`.
 * - Returns `[]` when neither attribute is present.
 * - Returns `null` (unverifiable) when `job_ids` is not an Array or any candidate fails `VISIT_ID_RE`.
 */
export const resolveLinkedVisitIds = (record: any): string[] | null => {
  if (!record || typeof record !== 'object') return null;
  const rawIds = record.job_ids;
  const rawSingle = record.job_id;
  const candidates: unknown[] = [];

  if (rawIds !== undefined && rawIds !== null) {
    if (!Array.isArray(rawIds)) return null;
    candidates.push(...rawIds);
  }
  if (rawSingle !== undefined && rawSingle !== null) {
    candidates.push(rawSingle);
  }

  const seen = new Set<string>();
  const ordered: string[] = [];
  for (const raw of candidates) {
    if (!isValidVisitId(raw)) return null;
    if (!seen.has(raw)) {
      seen.add(raw);
      ordered.push(raw);
    }
  }
  return ordered;
};

/**
 * Verifies whether every linked visit on `record` is confirmed `COMPLETED` in an
 * authoritative child collection. Never asserts completion when links are empty,
 * malformed/unverifiable, or missing from `job_completion_summary.jobs`.
 */
export const areAllLinkedVisitsCompleted = (record: any): boolean => {
  if (!record || typeof record !== 'object' || record.occurrence_hydration_failed) {
    return false;
  }
  const linkedIds = resolveLinkedVisitIds(record);
  if (!linkedIds || linkedIds.length === 0) {
    return false;
  }
  const jobs = record.job_completion_summary?.jobs;
  if (!Array.isArray(jobs) || jobs.length < linkedIds.length) {
    return false;
  }
  const byId = new Map<string, any>();
  for (const job of jobs) {
    if (!job || !isValidVisitId(job.job_id)) {
      return false;
    }
    byId.set(job.job_id, job);
  }
  return linkedIds.every((id) => byId.get(id)?.status === 'COMPLETED');
};

export const sortOccurrences = (items: MobileOccurrence[]) => [...items].sort((a, b) =>
  (a.occurrence_date || '').localeCompare(b.occurrence_date || '') ||
  ((a.occurrence_index ?? Number.MAX_SAFE_INTEGER) - (b.occurrence_index ?? Number.MAX_SAFE_INTEGER)) ||
  ((windowRank[a.occurrence_window || ''] ?? 99) - (windowRank[b.occurrence_window || ''] ?? 99)) ||
  a.job_id.localeCompare(b.job_id)
);

export const projectOccurrences = (request: PetRequest): MobileOccurrence[] => {
  const authoritative = request.job_completion_summary?.jobs;
  if (Array.isArray(authoritative) && authoritative.length) {
    return sortOccurrences(authoritative.map(job => ({ ...job, request_id: job.request_id || request.request_id })));
  }

  if (request.occurrence_hydration_failed) {
    const dates = request.selected_dates?.length ? request.selected_dates : [''];
    const windows = request.visit_windows?.length ? request.visit_windows : [undefined];
    return sortOccurrences(dates.flatMap(date => windows.map(window => ({
      job_id: '', request_id: request.request_id, occurrence_date: date,
      occurrence_window: window, status: request.status, legacy: true, actionBlocked: true,
    }))));
  }

  const uniqueIds = resolveLinkedVisitIds(request);
  if (uniqueIds === null) {
    return [{
      job_id: '', request_id: request.request_id,
      occurrence_date: request.selected_dates?.[0], status: request.status,
      legacy: true, actionBlocked: true,
    }];
  }
  if (uniqueIds.length === 1) {
    return [{
      job_id: uniqueIds[0], request_id: request.request_id,
      occurrence_date: request.selected_dates?.[0], status: request.status, legacy: true,
      worker_id: request.worker_id, worker_name: request.worker_name,
    }];
  }

  if (uniqueIds.length > 1) {
    return [{
      job_id: '', request_id: request.request_id,
      occurrence_date: request.selected_dates?.[0], status: request.status,
      legacy: true, actionBlocked: true,
    }];
  }
  return [];
};

export const resolveActionJobId = (
  request: PetRequest,
  occurrence?: MobileOccurrence | null,
  routeJobId?: string | null,
): ActionJobResolution => {
  if (occurrence?.request_id && occurrence.request_id !== request.request_id) {
    return { jobId: null, error: 'Visit details changed. Refresh before continuing.' };
  }
  if (occurrence && !occurrence.legacy) {
    if (!isValidVisitId(occurrence.job_id)) return { jobId: null, error: 'Exact occurrence identity is unavailable. Refresh and retry.' };
    if (routeJobId && routeJobId !== occurrence.job_id) {
      return { jobId: null, error: 'Visit details changed. Refresh before continuing.' };
    }
    return { jobId: occurrence.job_id, error: null };
  }
  if (occurrence?.actionBlocked) return { jobId: null, error: 'Occurrence details are unavailable. Refresh before continuing.' };

  const unique = resolveLinkedVisitIds(request);
  if (!unique || unique.length !== 1) return { jobId: null, error: 'An exact visit could not be identified safely. Refresh and retry.' };
  if (occurrence?.job_id && occurrence.job_id !== unique[0]) {
    return { jobId: null, error: 'Visit details changed. Refresh before continuing.' };
  }
  if (routeJobId && routeJobId !== unique[0]) return { jobId: null, error: 'Visit details changed. Refresh before continuing.' };
  return { jobId: unique[0], error: null };
};
