import { formatWindowIdLabel } from './bookingDisplay';

export const AUTHORITATIVE_BUSINESS_TIMEZONE = 'America/New_York';
export const EVENTUAL_RECONCILE_DELAY_MS = 1500;

export const ADMIN_VISIT_QUEUES = [
  'unassigned',
  'assigned',
  'in_progress',
  'overdue_in_progress',
  'completed',
  'cancelled',
  'cancellation_pending',
] as const;
export type AdminVisitQueue = (typeof ADMIN_VISIT_QUEUES)[number];

export const ADMIN_VISIT_COUNT_KEYS = [
  'unassigned',
  'assigned',
  'in_progress',
  'overdue_in_progress',
  'completed',
  'cancelled',
  'cancellation_requests',
  'cancellation_pending_visits',
] as const;
export type AdminVisitCountKey = (typeof ADMIN_VISIT_COUNT_KEYS)[number];

export const STAFF_VISIT_SCOPES = ['today', 'overdue', 'upcoming', 'history'] as const;
export type StaffVisitScope = (typeof STAFF_VISIT_SCOPES)[number];

export const STAFF_VISIT_CATEGORIES = ['ONGOING', 'TODAY', 'OVERDUE', 'UPCOMING', 'HISTORY'] as const;
export type StaffVisitCategory = (typeof STAFF_VISIT_CATEGORIES)[number];

export interface AdaptedCountEntry {
  count: number | null;
  exact: boolean;
  isUnknown: boolean;
  isZero: boolean;
  reason: string | null;
  displayCount: string | null;
}

export interface AdaptedVisitRow {
  job_id: string | null;
  request_id: string | null;
  client_id: string | null;
  client_name: string;
  pet_names: string;
  service_type: string;
  visit_date: string;
  category: StaffVisitCategory | null;
  isOverdue: boolean;
  window: {
    id: string | null;
    kind: string | null;
    start_at: string | null;
    end_at: string | null;
    known: boolean;
    label: string;
  };
  visitStatus: string;
  executionState: string;
  startedAt: string | null;
  startedAtDisplay: string | null;
  startTiming: string | null;
  completedAt: string | null;
  completedAtDisplay: string | null;
  completedBy: string | null;
  hasInternalNotes: boolean;
  visitNotes: string | null;
  staff: {
    worker_id: string | null;
    worker_name: string;
  };
  parentStatus: string;
  cancellationPending: boolean;
  parentKnown: boolean;
  actions: {
    canStart: boolean;
    canComplete: boolean;
    startBlockedReason: string | null;
    startDeadlineAt: string | null;
    startDeadlineDisplay: string | null;
  } | null;
}

export interface ViewerContext {
  role?: string | null;
  email?: string | null;
}

const WINDOW_FALLBACK_ORDER: Record<string, string> = {
  MORNING: '01',
  MIDDAY: '02',
  AFTERNOON: '03',
  EVENING: '04',
  OVERNIGHT: '05',
  ANYTIME: '06',
};

export const formatBusinessTimestamp = (
  isoValue: unknown,
  timeZone: string = AUTHORITATIVE_BUSINESS_TIMEZONE,
): string | null => {
  if (isoValue === null || isoValue === undefined) return null;
  const raw = String(isoValue).trim();
  if (!raw) return null;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  try {
    return new Intl.DateTimeFormat('en-US', {
      timeZone,
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZoneName: 'short',
    }).format(parsed);
  } catch {
    return raw;
  }
};

const normalizeIdentity = (value: unknown): string =>
  typeof value === 'string' ? value.trim().toLowerCase() : '';

const canViewerReadInternalVisitNotes = (viewerContext: ViewerContext | undefined, visit: any): boolean => {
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
};

const sortWindowKey = (visit: any): string => {
  const startAt = typeof visit?.window?.start_at === 'string' ? visit.window.start_at.trim() : '';
  if (startAt) return `0:${startAt}`;
  const winId = typeof visit?.window?.id === 'string' ? visit.window.id.trim().toUpperCase() : '';
  if (winId && Object.prototype.hasOwnProperty.call(WINDOW_FALLBACK_ORDER, winId)) {
    return `1:${WINDOW_FALLBACK_ORDER[winId]}`;
  }
  return `2:${winId}`;
};

const adaptCountEntry = (entry: any): AdaptedCountEntry => {
  const isExactNumber = Boolean(
    entry && entry.exact === true && typeof entry.count === 'number' && Number.isFinite(entry.count),
  );
  const exactCount = isExactNumber ? (entry.count as number) : null;
  return {
    count: exactCount,
    exact: isExactNumber,
    isUnknown: !isExactNumber,
    isZero: isExactNumber && exactCount === 0,
    reason: isExactNumber ? null : (entry?.reason || 'UNAVAILABLE'),
    displayCount: isExactNumber ? String(exactCount) : null,
  };
};

export const compareVisitChronological = (a: any, b: any): number => {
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
};

export const groupStaffVisitsByCategory = (visits: AdaptedVisitRow[] = []) => {
  const groups: Record<StaffVisitCategory, AdaptedVisitRow[]> = {
    ONGOING: [],
    TODAY: [],
    OVERDUE: [],
    UPCOMING: [],
    HISTORY: [],
  };
  if (!Array.isArray(visits)) return groups;
  for (const visit of visits) {
    const key: StaffVisitCategory =
      visit.category && (STAFF_VISIT_CATEGORIES as readonly string[]).includes(visit.category)
        ? visit.category
        : 'TODAY';
    groups[key].push(visit);
  }
  return groups;
};

export const adaptAdminVisitQueueResponse = (
  payload: any,
  viewerContext: ViewerContext = { role: 'owner', email: null },
) => {
  if (!payload || typeof payload !== 'object') {
    return {
      queue: null as string | null,
      scope: null as string | null,
      from: null as string | null,
      to: null as string | null,
      consistency: 'EVENTUAL',
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: 'INVALID_PAYLOAD',
      message: 'Visit schedule response could not be read.',
      visits: [] as AdaptedVisitRow[],
      byCategory: groupStaffVisitsByCategory([]),
      overdueInProgress: null as (AdaptedCountEntry & { hasOverdue: boolean }) | null,
      totalInRange: null as number | null,
      nextCursor: null as string | null,
      work: null as any,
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
      visits: [] as AdaptedVisitRow[],
      byCategory: groupStaffVisitsByCategory([]),
      overdueInProgress,
      totalInRange: null as number | null,
      nextCursor: null as string | null,
      work: payload.work || null,
    };
  }

  const rawVisits = Array.isArray(payload.visits) ? payload.visits : [];
  const sorted = [...rawVisits].sort(compareVisitChronological);

  const visits: AdaptedVisitRow[] = sorted.map((visit) => {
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
    const rawCat = typeof visit?.category === 'string' ? visit.category.trim().toUpperCase() : '';
    const category = (STAFF_VISIT_CATEGORIES as readonly string[]).includes(rawCat)
      ? (rawCat as StaffVisitCategory)
      : null;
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
    reason: null as string | null,
    message: null as string | null,
    visits,
    byCategory: groupStaffVisitsByCategory(visits),
    overdueInProgress,
    totalInRange,
    nextCursor: payload.next_cursor || null,
    work: payload.work || null,
  };
};

export const adaptAdminVisitCountsResponse = (payload: any) => {
  const rawCounts =
    payload && typeof payload === 'object' && payload.counts && typeof payload.counts === 'object'
      ? payload.counts
      : {};
  const adapted = {} as Record<AdminVisitCountKey, AdaptedCountEntry>;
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
};

export const adaptBookingVisitSummary = (visitSummary: any) => {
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
};

export const adaptAdminCancellationRequestsResponse = (payload: any) => {
  if (!payload || typeof payload !== 'object' || payload.complete === false) {
    return {
      complete: false,
      isIncomplete: true,
      isEmptyZero: false,
      reason: payload?.reason || 'INCOMPLETE_RESPONSE',
      message: payload?.message || 'Cancellation requests could not be read completely.',
      totalOutstanding: null as number | null,
      nextCursor: null as string | null,
      consistency: payload?.consistency || 'EVENTUAL',
      requests: [] as Array<{
        request_id: string | null;
        client_id: string | null;
        client_name: string;
        pet_names: string;
        service_type: string;
        status: string;
        cancellation_request_id: string | null;
        hasDecisionCycleId: boolean;
        requestedAt: string | null;
        requestedAtDisplay: string | null;
        visitSummary: ReturnType<typeof adaptBookingVisitSummary>;
        affectedVisits: Array<{ job_id: string | null; visit_date: string; state: string; worker_name: string }>;
        affectedVisitCount: number;
        attention: string[];
      }>,
      work: payload?.work || null,
    };
  }

  const rawRequests = Array.isArray(payload.requests) ? payload.requests : [];
  const sorted = [...rawRequests].sort(
    (a, b) =>
      String(a?.requested_at || '').localeCompare(String(b?.requested_at || '')) ||
      String(a?.request_id || '').localeCompare(String(b?.request_id || '')),
  );

  const requests = sorted.map((item) => {
    const visitSummary = adaptBookingVisitSummary(item?.visit_summary);
    const affectedVisits = Array.isArray(item?.affected_visits)
      ? item.affected_visits.map((av: any) => ({
          job_id: av?.job_id || null,
          visit_date: av?.visit_date || '',
          state: av?.state || 'UNKNOWN',
          worker_name: av?.staff?.worker_name || 'Unassigned',
        }))
      : [];
    const attention = Array.isArray(item?.attention)
      ? item.attention.filter((flag: unknown) => typeof flag === 'string' && flag.trim().length > 0)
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
        typeof item?.cancellation_request_id === 'string' && item.cancellation_request_id.trim(),
      ),
      requestedAt: item?.requested_at || null,
      requestedAtDisplay: formatBusinessTimestamp(item?.requested_at),
      visitSummary,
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
    reason: null as string | null,
    message: null as string | null,
    totalOutstanding,
    nextCursor: payload.next_cursor || null,
    consistency: payload.consistency || 'EVENTUAL',
    requests,
    work: payload.work || null,
  };
};

export interface AdaptedClientVisit {
  visit_number: number;
  visit_date: string;
  window: {
    id: string | null;
    start_at: string | null;
    end_at: string | null;
    label: string;
  };
  service_type: string;
  outcome: string;
  completed_at: string | null;
  completed_at_display: string | null;
  staff_first_name: string | null;
}

export const adaptClientBookingVisitsResponse = (payload: any) => {
  if (!payload || typeof payload !== 'object') {
    return {
      request_id: null as string | null,
      service_type: '',
      pet_names: '',
      booking_status: 'UNKNOWN',
      summaryLabel: 'Visit summary unavailable',
      summaryOutcome: 'UNVERIFIABLE',
      isMixedOutcome: false,
      visits: [] as AdaptedClientVisit[],
    };
  }

  const summary = adaptBookingVisitSummary(payload.summary);
  const rawVisits = Array.isArray(payload.visits) ? payload.visits : [];
  const sorted = [...rawVisits].sort(compareVisitChronological);

  const visits: AdaptedClientVisit[] = sorted.map((v, index) => ({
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
      typeof v?.staff_first_name === 'string' && v.staff_first_name.trim() ? v.staff_first_name.trim() : null,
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
};
