import { formatBusinessTimestamp, formatWindowIdLabel } from './bookingDisplay.js';

export const ADMIN_VISIT_QUEUES = Object.freeze([
  'unassigned',
  'assigned',
  'in_progress',
  'overdue_in_progress',
  'completed',
  'cancelled',
  'cancellation_pending',
]);

export const ADMIN_VISIT_COUNT_KEYS = Object.freeze([
  'unassigned',
  'assigned',
  'in_progress',
  'overdue_in_progress',
  'completed',
  'cancelled',
  'cancellation_requests',
  'cancellation_pending_visits',
]);

export const STAFF_VISIT_SCOPES = Object.freeze(['today', 'overdue', 'upcoming', 'history']);

export const STAFF_VISIT_CATEGORIES = Object.freeze([
  'ONGOING',
  'TODAY',
  'OVERDUE',
  'UPCOMING',
  'HISTORY',
]);

export const CANCELLATION_ATTENTION_FLAGS = Object.freeze([
  'NO_ACTIVE_VISITS_REMAIN',
  'NO_LINKED_VISITS',
  'VISIT_LINKS_UNVERIFIABLE',
  'VISIT_IN_PROGRESS',
]);

const WINDOW_FALLBACK_ORDER = {
  MORNING: '01',
  MIDDAY: '02',
  AFTERNOON: '03',
  EVENING: '04',
  OVERNIGHT: '05',
  ANYTIME: '06',
};

function normalizeIdentity(value) {
  return typeof value === 'string' ? value.trim().toLowerCase() : '';
}

function canViewerReadInternalVisitNotes(viewerContext, visit) {
  const role = viewerContext?.role;
  if (role === 'owner' || role === 'admin') return true;
  if (role !== 'staff') return false;
  const viewerEmail = normalizeIdentity(viewerContext?.email);
  const assignedWorker = normalizeIdentity(visit?.staff?.worker_id || visit?.worker_id);
  const completedBy = normalizeIdentity(visit?.execution?.completed_by || visit?.completed_by);
  if (!viewerEmail) return false;
  if (assignedWorker) return assignedWorker === viewerEmail;
  if (completedBy) return completedBy === viewerEmail;
  return false;
}

function sortWindowKey(visit) {
  const startAt = typeof visit?.window?.start_at === 'string' ? visit.window.start_at.trim() : '';
  if (startAt) return `0:${startAt}`;
  const winId = typeof visit?.window?.id === 'string' ? visit.window.id.trim().toUpperCase() : '';
  if (winId && Object.prototype.hasOwnProperty.call(WINDOW_FALLBACK_ORDER, winId)) {
    return `1:${WINDOW_FALLBACK_ORDER[winId]}`;
  }
  return `2:${winId}`;
}

function adaptCountEntry(entry) {
  const isExactNumber = Boolean(
    entry && entry.exact === true && typeof entry.count === 'number' && Number.isFinite(entry.count)
  );
  const exactCount = isExactNumber ? entry.count : null;
  return {
    count: exactCount,
    exact: isExactNumber,
    isUnknown: !isExactNumber,
    isZero: isExactNumber && exactCount === 0,
    reason: isExactNumber ? null : (entry?.reason || 'UNAVAILABLE'),
    displayCount: isExactNumber ? String(exactCount) : null,
  };
}

/**
 * Global chronological comparator aligned with PR #114 rev 4:
 * `(visit_date ASC, window.start_at ASC, job_id/visit_number ASC, request_id ASC)`.
 */
export function compareVisitChronological(a, b) {
  const dateA = typeof a?.visit_date === 'string' ? a.visit_date : '';
  const dateB = typeof b?.visit_date === 'string' ? b.visit_date : '';
  if (dateA !== dateB) return dateA.localeCompare(dateB);

  const winA = sortWindowKey(a);
  const winB = sortWindowKey(b);
  if (winA !== winB) return winA.localeCompare(winB);

  const idA = typeof a?.job_id === 'string' ? a.job_id : String(a?.visit_number ?? '').padStart(6, '0');
  const idB = typeof b?.job_id === 'string' ? b.job_id : String(b?.visit_number ?? '').padStart(6, '0');
  if (idA !== idB) return idA.localeCompare(idB);

  const reqA = typeof a?.request_id === 'string' ? a.request_id : '';
  const reqB = typeof b?.request_id === 'string' ? b.request_id : '';
  return reqA.localeCompare(reqB);
}

/**
 * Groups adapted staff schedule visits into PR #114 rev 4 categories
 * (`ONGOING`, `TODAY`, `OVERDUE`, `UPCOMING`, `HISTORY`) while preserving
 * chronological order within each category.
 */
export function groupStaffVisitsByCategory(visits = []) {
  const groups = {
    ONGOING: [],
    TODAY: [],
    OVERDUE: [],
    UPCOMING: [],
    HISTORY: [],
  };
  if (!Array.isArray(visits)) return groups;

  for (const visit of visits) {
    const rawCat = typeof visit?.category === 'string' ? visit.category.trim().toUpperCase() : '';
    const key = Object.prototype.hasOwnProperty.call(groups, rawCat) ? rawCat : 'TODAY';
    groups[key].push(visit);
  }
  return groups;
}

/**
 * Adapts an admin or staff visit-queue payload (`GET /admin/requests?view=visits&queue=...`
 * or `GET /admin/requests?view=visits&scope=...`).
 * - Preserves incomplete/truncated responses (`complete === false`, including
 *   `READ_LIMIT_REACHED`, `MATCH_LIMIT_REACHED`, `GET_LIMIT_REACHED`) as `isIncomplete: true`
 *   and `isEmptyZero: false` (never rendered as zero results).
 * - Preserves `overdue_in_progress` count summary on staff `scope=today` responses, keeping
 *   unknown overdue counts (`count: null` / `exact: false`) distinct from `0`.
 * - Preserves row `category` (`TODAY`, `ONGOING`, `OVERDUE`, `HISTORY`, `UPCOMING`) and
 *   display-only `actions` (`can_start`, `can_complete`, `start_blocked_reason`, `start_deadline_at`).
 * - Enforces global chronological ordering across the selected date range.
 * - Keeps parent `cancellation_pending` explicitly distinct from the individual visit outcome.
 * - Enforces internal completion-note privacy (`visit_notes` stripped for clients and unrelated staff).
 */
export function adaptAdminVisitQueueResponse(payload, viewerContext = { role: 'owner', email: null }) {
  if (!payload || typeof payload !== 'object') {
    return {
      queue: null,
      scope: null,
      from: null,
      to: null,
      consistency: 'EVENTUAL',
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: 'INVALID_PAYLOAD',
      message: 'Visit schedule response could not be read.',
      visits: [],
      byCategory: groupStaffVisitsByCategory([]),
      overdueInProgress: null,
      totalInRange: null,
      nextCursor: null,
      work: null,
    };
  }

  const overdueInProgress =
    payload.overdue_in_progress && typeof payload.overdue_in_progress === 'object'
      ? (() => {
          const entry = adaptCountEntry(payload.overdue_in_progress);
          return {
            ...entry,
            hasOverdue: entry.exact && typeof entry.count === 'number' && entry.count > 0,
          };
        })()
      : null;

  if (payload.complete === false) {
    return {
      queue: payload.queue || null,
      scope: payload.scope || null,
      from: payload.from ?? null,
      to: payload.to ?? null,
      consistency: payload.consistency || 'EVENTUAL',
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: payload.reason || 'INCOMPLETE_RESPONSE',
      message: payload.message || 'This list could not be read completely. Choose a shorter date range.',
      visits: [],
      byCategory: groupStaffVisitsByCategory([]),
      overdueInProgress,
      totalInRange: null,
      nextCursor: null,
      work: payload.work || null,
    };
  }

  const rawVisits = Array.isArray(payload.visits) ? payload.visits : [];
  const sorted = [...rawVisits].sort(compareVisitChronological);

  const visits = sorted.map((visit) => {
    const allowNotes = canViewerReadInternalVisitNotes(viewerContext, visit);
    const executionState =
      visit?.execution?.state ||
      (visit?.status === 'COMPLETED' ? 'COMPLETED' : visit?.status === 'CANCELLED' ? 'CANCELLED' : 'UNKNOWN');
    const cancellationPending =
      Boolean(visit?.parent?.cancellation_pending) || visit?.parent?.status === 'CANCELLATION_REQUESTED';
    const rawNote =
      allowNotes && typeof visit?.execution?.visit_notes === 'string' && visit.execution.visit_notes.trim()
        ? visit.execution.visit_notes.trim()
        : null;
    const rawCategory = typeof visit?.category === 'string' ? visit.category.trim().toUpperCase() : null;
    const category = rawCategory && STAFF_VISIT_CATEGORIES.includes(rawCategory) ? rawCategory : null;
    const windowLabel =
      formatWindowIdLabel(visit?.window?.id) ||
      (visit?.window?.kind === 'fixed' && visit?.window?.start_at && visit?.window?.end_at
        ? `${formatBusinessTimestamp(visit.window.start_at)} – ${formatBusinessTimestamp(visit.window.end_at)}`
        : 'Schedule not specified');

    return {
      job_id: visit?.job_id || null,
      request_id: visit?.request_id || null,
      client_id:
        viewerContext?.role === 'owner' || viewerContext?.role === 'admin' ? (visit?.client_id || null) : null,
      client_name: visit?.client_name || '',
      pet_names: visit?.pet_names || '',
      service_type: visit?.service_type || '',
      visit_date: visit?.visit_date || '',
      category,
      isOverdue: category === 'OVERDUE' || payload.queue === 'overdue_in_progress' || payload.scope === 'overdue',
      window: {
        id: visit?.window?.id ?? null,
        kind: visit?.window?.kind || null,
        start_at: visit?.window?.start_at || null,
        end_at: visit?.window?.end_at || null,
        known: Boolean(visit?.window?.known),
        label: windowLabel,
      },
      visitStatus: visit?.status || 'UNKNOWN',
      executionState,
      startedAt: visit?.execution?.started_at || null,
      startedAtDisplay: formatBusinessTimestamp(visit?.execution?.started_at),
      startTiming: visit?.execution?.start_timing || null,
      completedAt: visit?.execution?.completed_at || null,
      completedAtDisplay: formatBusinessTimestamp(visit?.execution?.completed_at),
      completedBy: allowNotes ? (visit?.execution?.completed_by || null) : null,
      hasInternalNotes: allowNotes ? Boolean(visit?.execution?.has_internal_notes || rawNote) : false,
      visitNotes: rawNote,
      staff: {
        worker_id:
          viewerContext?.role === 'owner' || viewerContext?.role === 'admin'
            ? (visit?.staff?.worker_id || null)
            : null,
        worker_name: visit?.staff?.worker_name || 'Unassigned',
      },
      parentStatus: visit?.parent?.status || 'UNKNOWN',
      cancellationPending,
      parentKnown: Boolean(visit?.parent?.known),
      actions:
        visit?.actions && typeof visit.actions === 'object'
          ? {
              canStart: Boolean(visit.actions.can_start),
              canComplete: Boolean(visit.actions.can_complete),
              startBlockedReason: visit.actions.start_blocked_reason || null,
              startDeadlineAt: visit.actions.start_deadline_at || null,
              startDeadlineDisplay: formatBusinessTimestamp(visit.actions.start_deadline_at),
            }
          : null,
    };
  });

  const totalInRange = typeof payload.total_in_range === 'number' ? payload.total_in_range : visits.length;

  return {
    queue: payload.queue || null,
    scope: payload.scope || null,
    from: payload.from ?? null,
    to: payload.to ?? null,
    consistency: payload.consistency || 'EVENTUAL',
    complete: true,
    isIncomplete: false,
    isEmptyZero: visits.length === 0 && totalInRange === 0,
    reason: null,
    message: null,
    visits,
    byCategory: groupStaffVisitsByCategory(visits),
    overdueInProgress,
    totalInRange,
    nextCursor: payload.next_cursor || null,
    work: payload.work || null,
  };
}

/**
 * Adapts `GET /admin/requests?view=visit_counts` (PR #114 rev 4).
 * Keeps `overdue_in_progress`, `cancellation_requests` (owner decisions), and
 * `cancellation_pending_visits` (affected active visits) distinct.
 * Unknown or truncated counts (`count: null` or `exact: false`) NEVER coerce to `0`.
 */
export function adaptAdminVisitCountsResponse(payload) {
  const rawCounts =
    payload && typeof payload === 'object' && payload.counts && typeof payload.counts === 'object'
      ? payload.counts
      : {};
  const adapted = {};

  for (const key of ADMIN_VISIT_COUNT_KEYS) {
    adapted[key] = adaptCountEntry(rawCounts[key]);
  }

  return {
    from: payload?.from ?? null,
    to: payload?.to ?? null,
    consistency: payload?.consistency || 'EVENTUAL',
    asOf: payload?.as_of || null,
    asOfDisplay: formatBusinessTimestamp(payload?.as_of),
    counts: adapted,
    work: payload?.work || null,
  };
}

/**
 * Adapts `GET /admin/requests?view=cancellation_requests` (PR #114 rev 4):
 * one row per pending booking cancellation decision, oldest `requested_at` first,
 * preserving `attention` flags (`NO_ACTIVE_VISITS_REMAIN`, `NO_LINKED_VISITS`,
 * `VISIT_LINKS_UNVERIFIABLE`, `VISIT_IN_PROGRESS`) and `affected_visits` distinct
 * from visit-level `cancellation_pending` rows.
 */
export function adaptAdminCancellationRequestsResponse(payload) {
  if (!payload || typeof payload !== 'object') {
    return {
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: 'INVALID_PAYLOAD',
      message: 'Cancellation requests could not be read.',
      totalOutstanding: null,
      nextCursor: null,
      consistency: 'EVENTUAL',
      requests: [],
      work: null,
    };
  }

  if (payload.complete === false) {
    return {
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: payload.reason || 'INCOMPLETE_RESPONSE',
      message: payload.message || 'Cancellation requests could not be read completely.',
      totalOutstanding: null,
      nextCursor: null,
      consistency: payload.consistency || 'EVENTUAL',
      requests: [],
      work: payload.work || null,
    };
  }

  const rawRequests = Array.isArray(payload.requests) ? payload.requests : [];
  const sorted = [...rawRequests].sort((a, b) =>
    String(a?.requested_at || '').localeCompare(String(b?.requested_at || '')) ||
    String(a?.request_id || '').localeCompare(String(b?.request_id || ''))
  );

  const requests = sorted.map((item) => {
    const summary = adaptBookingVisitSummary(item?.visit_summary);
    const affectedVisits = Array.isArray(item?.affected_visits)
      ? item.affected_visits.map((av) => ({
          job_id: av?.job_id || null,
          visit_date: av?.visit_date || '',
          state: av?.state || 'UNKNOWN',
          worker_name: av?.staff?.worker_name || 'Unassigned',
        }))
      : [];
    const attention = Array.isArray(item?.attention)
      ? item.attention.filter((flag) => typeof flag === 'string' && flag.trim().length > 0)
      : [];

    return {
      request_id: item?.request_id || null,
      client_id: item?.client_id || null,
      client_name: item?.client_name || '',
      pet_names: item?.pet_names || '',
      service_type: item?.service_type || '',
      status: item?.status || 'CANCELLATION_REQUESTED',
      cancellation_request_id: item?.cancellation_request_id || null,
      hasDecisionCycleId: Boolean(
        typeof item?.cancellation_request_id === 'string' && item.cancellation_request_id.trim()
      ),
      requestedAt: item?.requested_at || null,
      requestedAtDisplay: formatBusinessTimestamp(item?.requested_at),
      visitSummary: summary,
      affectedVisits,
      affectedVisitCount: affectedVisits.length,
      attention,
    };
  });

  const totalOutstanding =
    typeof payload.total_outstanding === 'number' ? payload.total_outstanding : requests.length;

  return {
    complete: true,
    isIncomplete: false,
    isEmptyZero: requests.length === 0 && totalOutstanding === 0,
    reason: null,
    message: null,
    totalOutstanding,
    nextCursor: payload.next_cursor || null,
    consistency: payload.consistency || 'EVENTUAL',
    requests,
    work: payload.work || null,
  };
}

/**
 * Formats PR #114 `visit_summary` into clear mixed-outcome human-readable labels.
 */
export function adaptBookingVisitSummary(visitSummary) {
  if (!visitSummary || typeof visitSummary !== 'object') {
    return { outcome: 'UNVERIFIABLE', label: 'Visit summary unavailable', isMixedOutcome: false };
  }

  const outcome = String(visitSummary.outcome || 'UNVERIFIABLE').toUpperCase();
  const cancelledCount = typeof visitSummary.cancelled === 'number' ? visitSummary.cancelled : 0;

  switch (outcome) {
    case 'PARTIALLY_COMPLETED_CANCELLED':
      return {
        outcome,
        label:
          cancelledCount === 1
            ? 'Partially Completed — Remaining Visit Cancelled'
            : 'Partially Completed — Remaining Visits Cancelled',
        isMixedOutcome: true,
      };
    case 'ALL_COMPLETED':
      return { outcome, label: 'All Visits Completed', isMixedOutcome: false };
    case 'ALL_CANCELLED':
      return { outcome, label: 'All Visits Cancelled', isMixedOutcome: false };
    case 'ACTIVE':
      return { outcome, label: 'Active Visits Scheduled', isMixedOutcome: false };
    case 'NO_VISITS':
      return { outcome, label: 'No Visits Initialized', isMixedOutcome: false };
    default:
      return { outcome: 'UNVERIFIABLE', label: 'Visit Links Unverifiable', isMixedOutcome: false };
  }
}

/**
 * Adapts `GET /client/requests?view=visits&request_id=...` with a strict client-safe
 * allowlist: internal `visit_notes`, staff email/`worker_id`, `job_id`, `client_id`,
 * and `audit_log` are never exposed even if present on an input fixture.
 */
export function adaptClientBookingVisitsResponse(payload) {
  if (!payload || typeof payload !== 'object') {
    return {
      request_id: null,
      booking_status: 'UNKNOWN',
      summaryLabel: 'Visit summary unavailable',
      isMixedOutcome: false,
      visits: [],
    };
  }

  const summary = adaptBookingVisitSummary(payload.summary);
  const rawVisits = Array.isArray(payload.visits) ? payload.visits : [];
  const sorted = [...rawVisits].sort(compareVisitChronological);

  const visits = sorted.map((v, index) => ({
    visit_number: typeof v?.visit_number === 'number' ? v.visit_number : index + 1,
    visit_date: typeof v?.visit_date === 'string' ? v.visit_date : '',
    window: {
      id: v?.window?.id || null,
      start_at: v?.window?.start_at || null,
      end_at: v?.window?.end_at || null,
      label: formatWindowIdLabel(v?.window?.id) || 'Schedule not specified',
    },
    service_type: typeof v?.service_type === 'string' ? v.service_type : (payload.service_type || ''),
    outcome: typeof v?.outcome === 'string' ? v.outcome : 'UNKNOWN',
    completed_at: typeof v?.completed_at === 'string' ? v.completed_at : null,
    completed_at_display: formatBusinessTimestamp(v?.completed_at),
    staff_first_name:
      typeof v?.staff_first_name === 'string' && v.staff_first_name.trim()
        ? v.staff_first_name.trim()
        : null,
  }));

  return {
    request_id: typeof payload.request_id === 'string' ? payload.request_id : null,
    service_type: typeof payload.service_type === 'string' ? payload.service_type : '',
    pet_names: typeof payload.pet_names === 'string' ? payload.pet_names : '',
    booking_status: typeof payload.booking_status === 'string' ? payload.booking_status : 'UNKNOWN',
    summaryLabel: summary.label,
    summaryOutcome: summary.outcome,
    isMixedOutcome: summary.isMixedOutcome,
    visits,
  };
}
