/**
 * Master Scheduler: in-progress visits from the #116 visit-level read contract.
 *
 * One bounded set of queue reads per load (never one request per booking):
 *   owner/admin: GET /admin/requests?view=visits&queue=in_progress and queue=overdue_in_progress
 *   staff:       GET /admin/requests?view=visits&scope=today and scope=overdue (server-scoped to
 *                the signed-in staff member)
 * The server applies tenant isolation and role scoping; this module never widens either.
 *
 * Result statuses:
 *   READY        every page of every source was read completely
 *   UNAVAILABLE  any page incomplete, incompatible, failed, or the page budget ran out. Callers
 *                must show "unavailable", never an empty list or a zero count.
 *   DISABLED     contract flag off or a role without visit reads: no requests are made
 */
import { adaptAdminVisitQueueResponse } from './visitContractAdapter';
import { isCompatibleVisitListPayload } from './visitContractCompat';

export const INDEX_STATUS = Object.freeze({
  READY: 'READY',
  UNAVAILABLE: 'UNAVAILABLE',
  DISABLED: 'DISABLED',
  LOADING: 'LOADING',
});

export const MAX_PAGES_PER_SOURCE = 10;

const validInstant = (value) => typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Date.parse(value));

/** Same rule as schedulerVisitState.isVisitInProgress, applied to an adapted contract row. */
export function isContractVisitInProgress(visit) {
  if (!visit || typeof visit !== 'object') return false;
  if (visit.executionState !== 'IN_PROGRESS') return false;
  if (String(visit.visitStatus || '').toUpperCase() !== 'ASSIGNED') return false;
  if (visit.completedAt) return false;
  return validInstant(visit.startedAt);
}

export function inProgressSourcesForRole(role) {
  if (role === 'owner' || role === 'admin') {
    return [
      { fn: 'getAdminVisitQueue', params: { queue: 'in_progress' } },
      { fn: 'getAdminVisitQueue', params: { queue: 'overdue_in_progress' } },
    ];
  }
  if (role === 'staff') {
    return [
      { fn: 'getStaffVisitSchedule', params: { scope: 'today' } },
      { fn: 'getStaffVisitSchedule', params: { scope: 'overdue' } },
    ];
  }
  return [];
}

const unavailable = (reason) => ({ status: INDEX_STATUS.UNAVAILABLE, reason, byRequest: new Map() });

/**
 * @param {object} api       functions by name (getAdminVisitQueue / getStaffVisitSchedule)
 * @param {object} viewer    { role, email }
 * @returns {Promise<{status, reason, byRequest: Map<string, object[]>}>}
 */
export async function loadInProgressIndex(api, viewer, { maxPages = MAX_PAGES_PER_SOURCE } = {}) {
  const sources = inProgressSourcesForRole(viewer?.role);
  if (sources.length === 0) return { status: INDEX_STATUS.DISABLED, reason: null, byRequest: new Map() };
  const byRequest = new Map();
  const seen = new Set();
  for (const source of sources) {
    const fetcher = api && typeof api[source.fn] === 'function' ? api[source.fn] : null;
    if (!fetcher) return unavailable('READ_UNAVAILABLE');
    let cursor = null;
    let pages = 0;
    do {
      if (pages >= maxPages) return unavailable('PAGE_LIMIT_REACHED');
      pages += 1;
      let raw;
      try {
        raw = await fetcher({ ...source.params, cursor });
      } catch (err) {
        return unavailable(err?.code || 'READ_FAILED');
      }
      if (!isCompatibleVisitListPayload(raw)) return unavailable('INCOMPATIBLE_VISIT_RESPONSE');
      const adapted = adaptAdminVisitQueueResponse(raw, viewer);
      if (adapted.isIncomplete) return unavailable(adapted.reason || 'INCOMPLETE_RESPONSE');
      for (const visit of adapted.visits) {
        if (!isContractVisitInProgress(visit) || !visit.request_id) continue;
        const key = `${visit.request_id}::${visit.job_id || ''}`;
        if (seen.has(key)) continue;
        seen.add(key);
        if (!byRequest.has(visit.request_id)) byRequest.set(visit.request_id, []);
        byRequest.get(visit.request_id).push(visit);
      }
      cursor = adapted.nextCursor;
    } while (cursor);
  }
  return { status: INDEX_STATUS.READY, reason: null, byRequest };
}

export function requestIdOf(item) {
  if (!item || typeof item !== 'object') return null;
  if (typeof item.request_id === 'string' && item.request_id) return item.request_id;
  const pk = typeof item.PK === 'string' ? item.PK : '';
  return pk.startsWith('REQ#') ? pk.slice(4) : null;
}
