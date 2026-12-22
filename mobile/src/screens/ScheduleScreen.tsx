import React, { useState, useCallback, useRef } from 'react';
import {
  StyleSheet,
  View,
  Text,
  FlatList,
  SectionList,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  RefreshControl,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../auth/useAuth';
import { useFocusEffect, useNavigation } from '@react-navigation/native';
import { getAdminRequest, getAdminRequests } from '../api/client';
import * as apiClient from '../api/client';
import { isVisitReadContractEnabled } from '../config/featureFlags';
import {
  AdaptedVisitRow,
  StaffVisitScope,
  adaptAdminCancellationRequestsResponse,
  adaptAdminVisitCountsResponse,
  adaptAdminVisitQueueResponse,
} from '../utils/visitContractAdapter';
import {
  IncompatibleVisitResponseError,
  isCompatibleCancellationRequestsPayload,
  isCompatibleVisitCountsPayload,
  isCompatibleVisitListPayload,
} from '../utils/visitContractCompat';
import { PetRequest } from '../types';
import { StatusBadge } from '../components/StatusBadge';
import { COLORS } from '../theme/colors';
import { ContentContainer } from '../components/ContentContainer';
import { getServiceTypeLabel } from '../utils/serviceLabels';
import { MobileOccurrence, projectOccurrences } from '../utils/occurrences';
import { useAppForeground } from '../hooks/useAppForeground';
import {
  formatBookingPetDisplay,
  formatBookingWindow,
  formatPaymentDisplay,
} from '../utils/bookingDisplay';
import { canViewerReadVisitNotes } from '../utils/bookingWorkflow';
import { formatAppVersionLabel } from '../utils/appVersion';

interface ExpandedVisit {
  request_id: string;
  client_id: string;
  client_name: string;
  pet_name: string;
  service_type: string;
  date: string;
  timeframe: string;
  status: string;
  worker_name?: string;
  assigned_sitter?: string;
  job_id?: string;
  payment_status?: string;
  payment_requirement?: string | null;
  occurrence: MobileOccurrence;
}

type AdminContractTabId =
  | 'assigned'
  | 'in_progress'
  | 'overdue_in_progress'
  | 'unassigned'
  | 'completed'
  | 'cancelled'
  | 'cancellation_requests'
  | 'cancellation_pending';

const ADMIN_CONTRACT_TABS: Array<{
  id: AdminContractTabId;
  label: string;
  countKey:
    | 'assigned'
    | 'in_progress'
    | 'overdue_in_progress'
    | 'unassigned'
    | 'completed'
    | 'cancelled'
    | 'cancellation_requests'
    | 'cancellation_pending_visits';
}> = [
  { id: 'assigned', label: 'Assigned', countKey: 'assigned' },
  { id: 'in_progress', label: 'In Progress', countKey: 'in_progress' },
  { id: 'overdue_in_progress', label: 'Overdue', countKey: 'overdue_in_progress' },
  { id: 'unassigned', label: 'Unassigned', countKey: 'unassigned' },
  { id: 'completed', label: 'Completed', countKey: 'completed' },
  { id: 'cancelled', label: 'Cancelled', countKey: 'cancelled' },
  { id: 'cancellation_requests', label: 'Cancel Decisions', countKey: 'cancellation_requests' },
  { id: 'cancellation_pending', label: 'Affected Pending Visits', countKey: 'cancellation_pending_visits' },
];

const STAFF_CONTRACT_TABS: Array<{ id: StaffVisitScope; label: string }> = [
  { id: 'today', label: 'Today' },
  { id: 'overdue', label: 'Overdue' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'history', label: 'History' },
];

const CONTRACT_EXECUTION_LABELS: Record<string, string> = {
  NOT_STARTED: 'Not Started',
  IN_PROGRESS: 'In Progress',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  UNKNOWN: 'Status Unavailable',
};

const CONTRACT_ATTENTION_LABELS: Record<string, string> = {
  NO_ACTIVE_VISITS_REMAIN: 'No active visits remain',
  NO_LINKED_VISITS: 'Legacy booking (no linked child visits)',
  VISIT_LINKS_UNVERIFIABLE: 'Visit links unverifiable',
  VISIT_IN_PROGRESS: 'Visit currently in progress',
};

const CONTRACT_START_BLOCKED_LABELS: Record<string, string> = {
  VISIT_CANCELLATION_PENDING: 'Start blocked while booking cancellation is pending review',
  VISIT_CANCELLED: 'Visit cancelled',
  VISIT_COMPLETED: 'Visit already completed',
};

const resolveClientFn = <K extends keyof typeof apiClient>(name: K): ((typeof apiClient)[K]) | null =>
  Object.prototype.hasOwnProperty.call(apiClient, name) && typeof apiClient[name] === 'function'
    ? apiClient[name]
    : null;

export const ScheduleScreen = ({ route }: any = {}) => {
  const { user, logout, role } = useAuth();
  const navigation = useNavigation<any>();
  const contractEnabled = isVisitReadContractEnabled();
  const isManager = role === 'owner' || role === 'admin';
  const isStaff = role === 'staff';
  const [visits, setVisits] = useState<ExpandedVisit[]>([]);
  const [originalRequests, setOriginalRequests] = useState<PetRequest[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'today' | 'upcoming'>('today');
  const [activeAdminQueue, setActiveAdminQueue] = useState<AdminContractTabId>('assigned');
  const [activeStaffScope, setActiveStaffScope] = useState<StaffVisitScope>('today');
  const activeAdminQueueRef = useRef<AdminContractTabId>('assigned');
  const activeStaffScopeRef = useRef<StaffVisitScope>('today');
  const [contractCounts, setContractCounts] = useState<ReturnType<typeof adaptAdminVisitCountsResponse> | null>(null);
  const [contractList, setContractList] = useState<ReturnType<typeof adaptAdminVisitQueueResponse> | null>(null);
  const [contractCancels, setContractCancels] = useState<ReturnType<typeof adaptAdminCancellationRequestsResponse> | null>(null);
  const [staffOverdueSummary, setStaffOverdueSummary] = useState<
    NonNullable<ReturnType<typeof adaptAdminVisitQueueResponse>['overdueInProgress']> | null
  >(null);
  const fetchSeqRef = useRef(0);
  const focusedRef = useRef(false);
  const logoutRef = useRef(logout);
  logoutRef.current = logout;
  const navigationRef = useRef(navigation);
  navigationRef.current = navigation;

  const formatDisplayDate = (dateStr: string) => {
    if (!dateStr) return '';
    const dateObj = new Date(dateStr + 'T00:00:00');
    return dateObj.toLocaleDateString('en-US', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  };

  const getPaymentPresentation = (item: Pick<ExpandedVisit, 'payment_status' | 'payment_requirement'>) =>
    formatPaymentDisplay(item);

  const fetchSchedule = useCallback(async (showRefreshingIndicator = false) => {
    const seq = ++fetchSeqRef.current;
    if (showRefreshingIndicator) {
      setIsRefreshing(true);
    } else {
      setIsLoading(true);
    }
    setError(null);

    try {
      const data = await getAdminRequests('ALL');
      if (seq !== fetchSeqRef.current) return;
      const requestList = Array.isArray(data) ? data : data.requests || [];
      
      // Filter for active bookings
      const activeStatuses = ['APPROVED', 'ASSIGNED', 'SCHEDULED', 'JOB_CREATED'];
      const activeRequests = requestList.filter((r: PetRequest) => activeStatuses.includes(r.status));
      const hydratedRequests = await Promise.all(activeRequests.map(async (r: PetRequest) => {
        if (!r.request_id || !r.client_id) return r;
        try { return await getAdminRequest(r.request_id, r.client_id); }
        catch { return { ...r, occurrence_hydration_failed: true }; }
      }));
      if (seq !== fetchSeqRef.current) return;

      const getLocalDateString = (d: Date = new Date()) => {
        const year = d.getFullYear();
        const month = String(d.getMonth() + 1).padStart(2, '0');
        const date = String(d.getDate()).padStart(2, '0');
        return `${year}-${month}-${date}`;
      };
      
      const todayStr = getLocalDateString();
      const expanded: ExpandedVisit[] = [];

      hydratedRequests.forEach((req: PetRequest) => {
        projectOccurrences(req).forEach((occurrence) => {
            const dateStr = occurrence.occurrence_date || '';
            if (dateStr >= todayStr) {
                expanded.push({
                  request_id: req.request_id,
                  client_id: req.client_id,
                  client_name: req.client_name,
                  pet_name: formatBookingPetDisplay(req),
                  service_type: req.service_type,
                  date: dateStr,
                  timeframe: formatBookingWindow(req, occurrence),
                  status: occurrence.status,
                  worker_name: occurrence.worker_name || req.worker_name,
                  assigned_sitter: req.assigned_sitter,
                  job_id: occurrence.job_id || undefined,
                  payment_status: req.payment_status,
                  payment_requirement: req.payment_requirement,
                  occurrence,
                });
            }
        });
      });

      // Sort chronologically by date
      expanded.sort((a, b) => a.date.localeCompare(b.date));
      if (seq !== fetchSeqRef.current) return;
      setVisits(expanded);
      setOriginalRequests(hydratedRequests);
    } catch (e: any) {
      if (seq !== fetchSeqRef.current) return;
      const msg = e.message || '';
      if (msg.includes('session expired') || msg.toLowerCase().includes('expired') || msg.toLowerCase().includes('unauthorized')) {
        setError('Your session expired. Please sign in again.');
        await logoutRef.current();
      } else {
        setError(msg || 'Failed to retrieve dispatch schedule. Please retry.');
      }
    } finally {
      if (seq === fetchSeqRef.current) {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    }
  }, []);

  const fetchContractSchedule = useCallback(
    async (options: {
      showRefreshingIndicator?: boolean;
      cursor?: string | null;
      adminQueue?: AdminContractTabId;
      staffScope?: StaffVisitScope;
    } = {}) => {
      const {
        showRefreshingIndicator = false,
        cursor = null,
        adminQueue = activeAdminQueueRef.current,
        staffScope = activeStaffScopeRef.current,
      } = options;
      const seq = ++fetchSeqRef.current;
      if (cursor) {
        setIsLoadingMore(true);
      } else if (showRefreshingIndicator) {
        setIsRefreshing(true);
      } else {
        setIsLoading(true);
      }
      setError(null);

      try {
        if (isManager) {
          const fetchCounts = resolveClientFn('getAdminVisitCounts');
          if (fetchCounts && !cursor) {
            const rawCounts = await fetchCounts();
            if (seq === fetchSeqRef.current) {
              setContractCounts(
                isCompatibleVisitCountsPayload(rawCounts) ? adaptAdminVisitCountsResponse(rawCounts) : null,
              );
            }
          }

          if (adminQueue === 'cancellation_requests') {
            const fetchCancels = resolveClientFn('getAdminCancellationRequests');
            if (!fetchCancels) throw new IncompatibleVisitResponseError();
            const rawCancel = await fetchCancels({ cursor });
            if (seq !== fetchSeqRef.current) return;
            if (!isCompatibleCancellationRequestsPayload(rawCancel)) throw new IncompatibleVisitResponseError();
            const adapted = adaptAdminCancellationRequestsResponse(rawCancel);
            setContractCancels((prev) =>
              cursor && prev && adapted.complete
                ? { ...adapted, requests: [...prev.requests, ...adapted.requests] }
                : adapted,
            );
            setContractList(null);
          } else {
            const fetchQueue = resolveClientFn('getAdminVisitQueue');
            if (!fetchQueue) throw new IncompatibleVisitResponseError();
            const rawQueue = await fetchQueue({ queue: adminQueue, cursor });
            if (seq !== fetchSeqRef.current) return;
            if (!isCompatibleVisitListPayload(rawQueue)) throw new IncompatibleVisitResponseError();
            const adapted = adaptAdminVisitQueueResponse(rawQueue, { role, email: user });
            setContractList((prev) =>
              cursor && prev && adapted.complete
                ? { ...adapted, visits: [...prev.visits, ...adapted.visits] }
                : adapted,
            );
            setContractCancels(null);
          }
        } else if (isStaff) {
          const fetchStaff = resolveClientFn('getStaffVisitSchedule');
          if (!fetchStaff) throw new IncompatibleVisitResponseError();
          const rawSchedule = await fetchStaff({ scope: staffScope, cursor });
          if (seq !== fetchSeqRef.current) return;
          if (!isCompatibleVisitListPayload(rawSchedule)) throw new IncompatibleVisitResponseError();
          const adapted = adaptAdminVisitQueueResponse(rawSchedule, { role: 'staff', email: user });
          if (staffScope === 'today' && adapted.overdueInProgress) {
            setStaffOverdueSummary(adapted.overdueInProgress);
          }
          setContractList((prev) =>
            cursor && prev && adapted.complete
              ? { ...adapted, visits: [...prev.visits, ...adapted.visits] }
              : adapted,
          );
          setContractCancels(null);
        }
      } catch (e: any) {
        if (seq !== fetchSeqRef.current) return;
        const msg = e?.message || '';
        if (
          e?.status === 401 ||
          msg.includes('session expired') ||
          msg.toLowerCase().includes('expired') ||
          msg.toLowerCase().includes('unauthorized')
        ) {
          setError('Your session expired. Please sign in again.');
          await logoutRef.current();
        } else if (e?.code === 'INCOMPATIBLE_VISIT_RESPONSE') {
          setContractList(null);
          setContractCancels(null);
          setError(e.message);
        } else if (e?.code === 'INVALID_CURSOR' || /cursor is invalid/i.test(msg)) {
          setError('The page cursor expired or changed. Pull to refresh to load current visits.');
        } else {
          setError(msg || 'Failed to retrieve visit schedule. Please retry.');
        }
      } finally {
        if (seq === fetchSeqRef.current) {
          setIsLoading(false);
          setIsRefreshing(false);
          setIsLoadingMore(false);
        }
      }
    },
    [isManager, isStaff, role, user],
  );

  useFocusEffect(
    useCallback(() => {
      focusedRef.current = true;
      if (contractEnabled) {
        const requestedQueue = route?.params?.initialQueue as AdminContractTabId | undefined;
        if (isManager && requestedQueue && ADMIN_CONTRACT_TABS.some((t) => t.id === requestedQueue)) {
          activeAdminQueueRef.current = requestedQueue;
          setActiveAdminQueue(requestedQueue);
          void fetchContractSchedule({ adminQueue: requestedQueue });
        } else {
          void fetchContractSchedule();
        }
      } else {
        fetchSchedule();
      }
      return () => {
        focusedRef.current = false;
        fetchSeqRef.current += 1;
        if (route?.params?.initialQueue && typeof navigationRef.current?.setParams === 'function') {
          navigationRef.current.setParams({ initialQueue: undefined });
        }
      };
    }, [contractEnabled, fetchContractSchedule, fetchSchedule, isManager, route?.params?.initialQueue])
  );

  useAppForeground(() => {
    if (focusedRef.current) {
      if (contractEnabled) {
        void fetchContractSchedule({ showRefreshingIndicator: true });
      } else {
        void fetchSchedule(true);
      }
    }
  });

  const handleRefresh = () => {
    if (contractEnabled) {
      void fetchContractSchedule({ showRefreshingIndicator: true });
    } else {
      fetchSchedule(true);
    }
  };

  const handleVisitPress = (item: ExpandedVisit) => {
    const original = originalRequests.find((r) => r.request_id === item.request_id);
    if (original) {
      navigation.navigate('RequestDetail', {
        request: original,
        selectedDate: item.date,
        jobId: item.job_id,
        occurrence: item.occurrence,
      });
    }
  };

  const handleContractVisitPress = (visit: AdaptedVisitRow) => {
    if (!visit.request_id) return;
    const occurrencePayload: MobileOccurrence & { contractActions?: AdaptedVisitRow['actions'] } = {
      job_id: visit.job_id || '',
      request_id: visit.request_id,
      occurrence_date: visit.visit_date || undefined,
      occurrence_window: visit.window.id || undefined,
      status: visit.visitStatus,
      started_at: visit.startedAt || undefined,
      completed_at: visit.completedAt || undefined,
      completed_by: visit.completedBy || undefined,
      visit_notes: visit.visitNotes || undefined,
      worker_id: visit.staff.worker_id || undefined,
      worker_name: visit.staff.worker_name,
      actionBlocked: !visit.job_id,
      legacy: false,
      contractActions: visit.actions,
    };
    const parentRequest: PetRequest = {
      request_id: visit.request_id,
      client_id: visit.client_id || '',
      client_name: visit.client_name,
      pet_name: visit.pet_names,
      pet_names: visit.pet_names,
      service_type: visit.service_type,
      selected_dates: visit.visit_date ? [visit.visit_date] : [],
      visit_windows: visit.window.id ? [visit.window.id] : [],
      status:
        visit.parentStatus && visit.parentStatus !== 'UNKNOWN'
          ? visit.parentStatus
          : visit.visitStatus,
      worker_id: visit.staff.worker_id || undefined,
      worker_name: visit.staff.worker_name,
      created_at: '',
      ...(visit.job_id ? { job_ids: [visit.job_id] } : {}),
    };
    navigation.navigate('RequestDetail', {
      request: parentRequest,
      selectedDate: visit.visit_date || null,
      jobId: visit.job_id || undefined,
      occurrence: occurrencePayload,
    });
  };

  const renderContractVisitCard = (visit: AdaptedVisitRow) => {
    const executionLabel = CONTRACT_EXECUTION_LABELS[visit.executionState] || visit.executionState;
    return (
      <TouchableOpacity
        key={`${visit.job_id || visit.visit_date}-${visit.request_id}`}
        style={[
          styles.visitCard,
          visit.isOverdue ? { borderColor: COLORS.danger, borderWidth: 1.5 } : null,
        ]}
        testID={`mobile-contract-visit-${visit.job_id}`}
        onPress={() => handleContractVisitPress(visit)}
        activeOpacity={0.7}
      >
        <View style={styles.visitHeader}>
          <Text style={styles.clientPetText}>🐾 {visit.pet_names || 'Pet'}</Text>
          <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            {visit.isOverdue ? (
              <View style={[styles.contractPill, styles.contractPillDanger]}>
                <Text style={styles.contractPillTextDanger}>Overdue</Text>
              </View>
            ) : null}
            <View style={styles.contractPill}>
              <Text style={styles.contractPillText}>{executionLabel}</Text>
            </View>
          </View>
        </View>
        {visit.cancellationPending ? (
          <View
            style={styles.contractUrgentBanner}
            testID={`mobile-visit-cancel-pending-${visit.job_id}`}
          >
            <Text style={styles.contractUrgentText}>Booking Cancellation Pending</Text>
          </View>
        ) : null}
        <View style={styles.visitBody}>
          <View style={styles.visitDetails}>
            {visit.client_name ? (
              <View style={styles.detailRow}>
                <Text style={styles.detailLabel}>Client:</Text>
                <Text style={styles.detailValue}>{visit.client_name}</Text>
              </View>
            ) : null}
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Date:</Text>
              <Text style={styles.detailValue}>{formatDisplayDate(visit.visit_date) || visit.visit_date}</Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Service:</Text>
              <Text style={styles.detailValue}>{getServiceTypeLabel(visit.service_type)}</Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Window:</Text>
              <Text style={styles.detailValue}>{visit.window.label}</Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Staff:</Text>
              <Text style={styles.detailValue}>👤 {visit.staff.worker_name}</Text>
            </View>
            {visit.startedAtDisplay && visit.executionState === 'IN_PROGRESS' ? (
              <Text style={styles.detailValue}>{`Started ${visit.startedAtDisplay}`}</Text>
            ) : null}
            {visit.completedAtDisplay && visit.executionState === 'COMPLETED' ? (
              <Text style={styles.detailValue}>{`Completed ${visit.completedAtDisplay}`}</Text>
            ) : null}
            {visit.actions?.startBlockedReason ? (
              <Text style={styles.contractBlockedText}>
                {CONTRACT_START_BLOCKED_LABELS[visit.actions.startBlockedReason] ||
                  visit.actions.startBlockedReason}
              </Text>
            ) : null}
            {visit.visitNotes ? (
              <View style={styles.detailRow}>
                <Text style={styles.detailLabel}>Note:</Text>
                <Text style={styles.detailValue}>{visit.visitNotes}</Text>
              </View>
            ) : null}
          </View>
        </View>
      </TouchableOpacity>
    );
  };

  if (contractEnabled) {
    return (
      <SafeAreaView style={styles.container} edges={['top', 'left', 'right']}>
        <View style={styles.header}>
          <View style={styles.headerLeft}>
            <Text style={styles.title}>{isStaff ? 'My Schedule' : 'Dispatch Schedule'}</Text>
            <Text style={styles.subtitle}>
              {isStaff ? 'Chronological visit schedule' : 'Visit-level operational queues'}
            </Text>
          </View>
          <TouchableOpacity style={styles.logoutBtn} onPress={logout}>
            <Text style={styles.logoutText}>Log Out</Text>
          </TouchableOpacity>
        </View>

        <ContentContainer>
          {isManager && contractCounts ? (
            <View style={styles.contractCountsBar} testID="mobile-separate-cancel-counts">
              <Text style={styles.contractCountsText}>
                {`Cancellation Requests: ${
                  contractCounts.counts.cancellation_requests.displayCount ?? 'Unavailable'
                } · Affected Pending Visits: ${
                  contractCounts.counts.cancellation_pending_visits.displayCount ?? 'Unavailable'
                }`}
              </Text>
            </View>
          ) : null}

          {isStaff && staffOverdueSummary && (staffOverdueSummary.hasOverdue || staffOverdueSummary.isUnknown) ? (
            <View style={styles.contractOverdueAlert} testID="mobile-staff-overdue-banner" accessibilityRole="alert">
              <Text style={styles.contractOverdueText}>
                {staffOverdueSummary.isUnknown
                  ? 'Overdue unfinished visits count could not be verified completely. Check Overdue.'
                  : `You have ${staffOverdueSummary.displayCount} overdue started visit${
                      staffOverdueSummary.count === 1 ? '' : 's'
                    } awaiting completion.`}
              </Text>
              <TouchableOpacity
                style={styles.contractOverdueBtn}
                onPress={() => {
                  activeStaffScopeRef.current = 'overdue';
                  setActiveStaffScope('overdue');
                  void fetchContractSchedule({ staffScope: 'overdue' });
                }}
              >
                <Text style={styles.contractOverdueBtnText}>View Overdue</Text>
              </TouchableOpacity>
            </View>
          ) : null}

          <View style={styles.contractFilterWrap}>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.contractFilterRow}>
              {isStaff
                ? STAFF_CONTRACT_TABS.map((tab) => {
                    const active = activeStaffScope === tab.id;
                    const badge =
                      tab.id === 'overdue' && staffOverdueSummary
                        ? staffOverdueSummary.displayCount ?? 'Unavailable'
                        : null;
                    return (
                      <TouchableOpacity
                        key={tab.id}
                        accessibilityRole="tab"
                        accessibilityState={{ selected: active }}
                        style={[styles.contractTabPill, active && styles.contractTabPillActive]}
                        onPress={() => {
                          if (activeStaffScopeRef.current === tab.id) return;
                          activeStaffScopeRef.current = tab.id;
                          setActiveStaffScope(tab.id);
                          void fetchContractSchedule({ staffScope: tab.id });
                        }}
                      >
                        <Text style={[styles.contractTabPillText, active && styles.contractTabPillTextActive]}>
                          {tab.label}
                          {badge !== null ? ` (${badge})` : ''}
                        </Text>
                      </TouchableOpacity>
                    );
                  })
                : ADMIN_CONTRACT_TABS.map((tab) => {
                    const active = activeAdminQueue === tab.id;
                    const entry = contractCounts ? contractCounts.counts[tab.countKey] : null;
                    const badge = entry ? (entry.displayCount ?? 'Unavailable') : null;
                    return (
                      <TouchableOpacity
                        key={tab.id}
                        accessibilityRole="tab"
                        accessibilityState={{ selected: active }}
                        style={[styles.contractTabPill, active && styles.contractTabPillActive]}
                        onPress={() => {
                          if (activeAdminQueueRef.current === tab.id) return;
                          activeAdminQueueRef.current = tab.id;
                          setActiveAdminQueue(tab.id);
                          void fetchContractSchedule({ adminQueue: tab.id });
                        }}
                      >
                        <Text style={[styles.contractTabPillText, active && styles.contractTabPillTextActive]}>
                          {tab.label}
                          {badge !== null ? ` (${badge})` : ''}
                        </Text>
                      </TouchableOpacity>
                    );
                  })}
            </ScrollView>
          </View>

          {isLoading ? (
            <View style={styles.centerContainer}>
              <ActivityIndicator size="large" color={COLORS.primary} />
              <Text style={styles.loadingText}>Loading visit schedule...</Text>
            </View>
          ) : error ? (
            <View style={styles.centerContainer}>
              <Text style={styles.errorIcon}>⚠️</Text>
              <Text style={styles.errorText} accessibilityRole="alert">{error}</Text>
              <TouchableOpacity style={styles.retryBtn} onPress={() => void fetchContractSchedule()}>
                <Text style={styles.retryText}>Retry Connection</Text>
              </TouchableOpacity>
            </View>
          ) : (
            <ScrollView
              contentContainerStyle={styles.listContent}
              refreshControl={
                <RefreshControl
                  refreshing={isRefreshing}
                  onRefresh={handleRefresh}
                  tintColor={COLORS.primary}
                />
              }
            >
              {contractList && contractList.isIncomplete ? (
                <View style={styles.contractIncompleteAlert} testID="mobile-visit-incomplete-alert" accessibilityRole="alert">
                  <Text style={styles.contractIncompleteTitle}>
                    {`Range could not be read completely (${contractList.reason}).`}
                  </Text>
                  <Text style={styles.contractIncompleteBody}>{contractList.message}</Text>
                </View>
              ) : null}

              {contractCancels && contractCancels.isIncomplete ? (
                <View style={styles.contractIncompleteAlert} testID="mobile-cancel-incomplete-alert" accessibilityRole="alert">
                  <Text style={styles.contractIncompleteTitle}>{contractCancels.message}</Text>
                </View>
              ) : null}

              {contractList && contractList.complete && contractList.isEmptyZero ? (
                <View style={styles.emptyContainer} testID="mobile-visit-empty-zero">
                  <Text style={styles.emptyTitle}>No Visits Match This View</Text>
                  <Text style={styles.emptySub}>No visits were returned for the selected operational view.</Text>
                </View>
              ) : null}

              {contractList && contractList.complete && contractList.visits.length > 0 ? (
                isStaff && activeStaffScope === 'today' ? (
                  <View>
                    {contractList.byCategory.ONGOING.length > 0 ? (
                      <View testID="mobile-staff-ongoing-section">
                        <Text style={styles.contractGroupTitle}>Ongoing Overnight &amp; Active Visits</Text>
                        {contractList.byCategory.ONGOING.map(renderContractVisitCard)}
                      </View>
                    ) : null}
                    {contractList.byCategory.TODAY.length > 0 ? (
                      <View testID="mobile-staff-today-section">
                        <Text style={styles.contractGroupTitle}>Scheduled Today</Text>
                        {contractList.byCategory.TODAY.map(renderContractVisitCard)}
                      </View>
                    ) : null}
                  </View>
                ) : (
                  <View>{contractList.visits.map(renderContractVisitCard)}</View>
                )
              ) : null}

              {contractList && contractList.complete && contractList.nextCursor ? (
                <TouchableOpacity
                  style={styles.retryBtn}
                  disabled={isLoadingMore}
                  onPress={() => void fetchContractSchedule({ cursor: contractList.nextCursor })}
                >
                  <Text style={styles.retryText}>{isLoadingMore ? 'Loading...' : 'Load More Visits'}</Text>
                </TouchableOpacity>
              ) : null}

              {contractCancels && contractCancels.complete && contractCancels.isEmptyZero ? (
                <View style={styles.emptyContainer}>
                  <Text style={styles.emptyTitle}>No Pending Cancellation Decisions</Text>
                  <Text style={styles.emptySub}>No client cancellation requests are waiting for a decision.</Text>
                </View>
              ) : null}

              {contractCancels && contractCancels.complete && contractCancels.requests.length > 0 ? (
                <View>
                  {contractCancels.requests.map((req) => (
                    <TouchableOpacity
                      key={req.request_id || `${req.client_id}-${req.requestedAt}`}
                      style={styles.visitCard}
                      testID={`mobile-cancel-decision-${req.request_id}`}
                      activeOpacity={0.7}
                      onPress={() => {
                        if (!req.request_id || !req.client_id) return;
                        navigation.navigate('RequestDetail', {
                          request: {
                            request_id: req.request_id,
                            client_id: req.client_id,
                            client_name: req.client_name,
                            pet_names: req.pet_names,
                            service_type: req.service_type,
                            selected_dates: [],
                            status: 'CANCELLATION_REQUESTED',
                            cancellation_request_id: req.cancellation_request_id || undefined,
                            created_at: req.requestedAt || '',
                          },
                        });
                      }}
                    >
                      <View style={styles.visitHeader}>
                        <Text style={styles.clientPetText}>
                          {`🐾 ${req.pet_names || 'Pet'} (${req.client_name})`}
                        </Text>
                        <View style={[styles.contractPill, styles.contractPillDanger]}>
                          <Text style={styles.contractPillTextDanger}>Decision Needed</Text>
                        </View>
                      </View>
                      <Text style={styles.detailValue}>
                        {`${getServiceTypeLabel(req.service_type)} · ${req.visitSummary.label}`}
                      </Text>
                      <Text style={styles.detailValue}>
                        {`Requested: ${req.requestedAtDisplay || 'Unknown'} · Affected active visits: ${req.affectedVisitCount}`}
                      </Text>
                      {req.attention.length > 0 ? (
                        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                          {req.attention.map((flag: string) => (
                            <View key={flag} style={[styles.contractPill, styles.contractPillDanger]}>
                              <Text style={styles.contractPillTextDanger}>
                                {CONTRACT_ATTENTION_LABELS[flag] || flag}
                              </Text>
                            </View>
                          ))}
                        </View>
                      ) : null}
                    </TouchableOpacity>
                  ))}
                  {contractCancels.nextCursor ? (
                    <TouchableOpacity
                      style={styles.retryBtn}
                      disabled={isLoadingMore}
                      onPress={() => void fetchContractSchedule({ cursor: contractCancels.nextCursor })}
                    >
                      <Text style={styles.retryText}>
                        {isLoadingMore ? 'Loading...' : 'Load More Cancellation Requests'}
                      </Text>
                    </TouchableOpacity>
                  ) : null}
                </View>
              ) : null}

              {isStaff ? (
                <Text style={styles.versionFooter} testID="app-version-label">
                  {formatAppVersionLabel()}
                </Text>
              ) : null}
            </ScrollView>
          )}
        </ContentContainer>
      </SafeAreaView>
    );
  }
  const getLocalDateString = (d: Date = new Date()) => {
    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, '0');
    const date = String(d.getDate()).padStart(2, '0');
    return `${year}-${month}-${date}`;
  };

  const getSections = () => {
    const todayStr = getLocalDateString(new Date());
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const tomorrowStr = getLocalDateString(tomorrow);

    // Filter visits based on activeTab for staff
    const filteredVisits = visits.filter((visit) => {
      if (role === 'staff') {
        if (activeTab === 'today') {
          return visit.date === todayStr;
        } else {
          return visit.date > todayStr;
        }
      }
      return true; // admins/owners see all
    });

    const sectionsMap: { [dateStr: string]: ExpandedVisit[] } = {};
    filteredVisits.forEach((visit) => {
      if (!sectionsMap[visit.date]) {
        sectionsMap[visit.date] = [];
      }
      sectionsMap[visit.date].push(visit);
    });

    const sections = Object.keys(sectionsMap)
      .sort((a, b) => a.localeCompare(b))
      .map((dateStr) => {
        let title = formatDisplayDate(dateStr);
        if (dateStr === todayStr) {
          title = `Today (${title})`;
        } else if (dateStr === tomorrowStr) {
          title = `Tomorrow (${title})`;
        }

        return {
          title,
          dateStr,
          data: sectionsMap[dateStr],
        };
      });

    return sections;
  };

  const renderSectionHeader = ({ section }: { section: { title: string; dateStr: string } }) => {
    const todayStr = getLocalDateString(new Date());
    const isToday = section.dateStr === todayStr;

    return (
      <View style={[styles.sectionHeader, isToday && styles.sectionHeaderToday]}>
        <Text style={[styles.sectionHeaderText, isToday && styles.sectionHeaderTextToday]}>
          {section.title}
        </Text>
      </View>
    );
  };

  const renderVisitCard = ({ item }: { item: ExpandedVisit }) => {
    const parentReq = originalRequests.find((r) => r.request_id === item.request_id);
    const showVisitNote = Boolean(
      item.occurrence.visit_notes && canViewerReadVisitNotes(role, user, parentReq, item.occurrence)
    );
    return (
      <TouchableOpacity
        style={styles.visitCard}
        onPress={() => handleVisitPress(item)}
        activeOpacity={0.7}
      >
        <View style={styles.visitHeader}>
          <Text style={styles.clientPetText}>🐾 {item.pet_name}</Text>
            <StatusBadge status={item.status} />
        </View>
        
        <View style={styles.visitBody}>
          <View style={styles.visitDetails}>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Client:</Text>
              <Text style={styles.detailValue}>{item.client_name}</Text>
            </View>
            {item.occurrence.started_at && <Text style={styles.detailValue}>Started</Text>}
            {item.occurrence.actionBlocked && <Text style={styles.errorText}>Refresh required to identify this visit safely.</Text>}
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Service:</Text>
              <Text style={styles.detailValue}>{getServiceTypeLabel(item.service_type)}</Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Window:</Text>
              <Text style={styles.detailValue}>{item.timeframe}</Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Staff:</Text>
              <Text style={styles.detailValue}>
                👤 {item.worker_name || item.assigned_sitter || 'Unassigned'}
              </Text>
            </View>
            <View style={styles.detailRow}>
              <Text style={styles.detailLabel}>Payment:</Text>
              <Text style={[styles.detailValue, { color: getPaymentPresentation(item).color, fontWeight: '700' }]}>
                {getPaymentPresentation(item).label}
              </Text>
            </View>
            {showVisitNote ? (
              <View style={styles.detailRow}>
                <Text style={styles.detailLabel}>Note:</Text>
                <Text style={styles.detailValue}>{item.occurrence.visit_notes}</Text>
              </View>
            ) : null}
          </View>
        </View>
      </TouchableOpacity>
    );
  };

  return (
    <SafeAreaView style={styles.container} edges={['top', 'left', 'right']}>
      <View style={styles.header}>
        <View style={styles.headerLeft}>
          <Text style={styles.title}>
            {role === 'staff' ? 'My Schedule' : 'Dispatch Schedule'}
          </Text>
          <Text style={styles.subtitle}>
            {role === 'staff' ? 'Your assigned visits and pet care' : 'Visits and pet care assignments'}
          </Text>
        </View>
        <TouchableOpacity style={styles.logoutBtn} onPress={logout}>
          <Text style={styles.logoutText}>Log Out</Text>
        </TouchableOpacity>
      </View>

      {isLoading ? (
        <ContentContainer>
          <View style={styles.centerContainer}>
            <ActivityIndicator size="large" color={COLORS.primary} />
            <Text style={styles.loadingText}>Loading calendar schedule...</Text>
          </View>
        </ContentContainer>
      ) : error ? (
        <ContentContainer>
          <View style={styles.centerContainer}>
            <Text style={styles.errorIcon}>⚠️</Text>
            <Text style={styles.errorText}>{error}</Text>
            <TouchableOpacity style={styles.retryBtn} onPress={() => fetchSchedule()}>
              <Text style={styles.retryText}>Retry Connection</Text>
            </TouchableOpacity>
          </View>
        </ContentContainer>
      ) : (
        <ContentContainer>
          {role === 'staff' && (
            <View style={styles.tabContainer}>
              <TouchableOpacity
                style={[styles.tabButton, activeTab === 'today' && styles.tabButtonActive]}
                onPress={() => setActiveTab('today')}
                activeOpacity={0.7}
              >
                <Text style={[styles.tabButtonText, activeTab === 'today' && styles.tabButtonTextActive]}>
                  Today
                </Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.tabButton, activeTab === 'upcoming' && styles.tabButtonActive]}
                onPress={() => setActiveTab('upcoming')}
                activeOpacity={0.7}
              >
                <Text style={[styles.tabButtonText, activeTab === 'upcoming' && styles.tabButtonTextActive]}>
                  Upcoming
                </Text>
              </TouchableOpacity>
            </View>
          )}
          <SectionList
            sections={getSections()}
            keyExtractor={(item, index) => `${item.request_id}-${item.job_id || 'blocked'}-${index}`}
            renderItem={renderVisitCard}
            renderSectionHeader={renderSectionHeader}
            refreshControl={
              <RefreshControl
                refreshing={isRefreshing}
                onRefresh={handleRefresh}
                tintColor={COLORS.primary}
              />
            }
            ListEmptyComponent={
              role === 'staff' ? (
                activeTab === 'today' ? (
                  <View style={styles.emptyContainer}>
                    <Text style={styles.emptyIcon}>☀️</Text>
                    <Text style={styles.emptyTitle}>No Visits Today</Text>
                    <Text style={styles.emptySub}>
                      You have no assigned visits scheduled for today. Enjoy your day off!
                    </Text>
                  </View>
                ) : (
                  <View style={styles.emptyContainer}>
                    <Text style={styles.emptyIcon}>🗓️</Text>
                    <Text style={styles.emptyTitle}>No Upcoming Visits</Text>
                    <Text style={styles.emptySub}>
                      You have no upcoming assigned visits scheduled. Check back later.
                    </Text>
                  </View>
                )
              ) : (
                <View style={styles.emptyContainer}>
                  <Text style={styles.emptyIcon}>🗓️</Text>
                  <Text style={styles.emptyTitle}>No Upcoming Visits</Text>
                  <Text style={styles.emptySub}>
                    No visits scheduled for today or this week. Check Requests tab for pending approvals.
                  </Text>
                </View>
              )
            }
            contentContainerStyle={styles.listContent}
            showsVerticalScrollIndicator={false}
            stickySectionHeadersEnabled={true}
            ListFooterComponent={
              role === 'staff' ? (
                <Text style={styles.versionFooter} testID="app-version-label">
                  {formatAppVersionLabel()}
                </Text>
              ) : null
            }
          />
        </ContentContainer>
      )}
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.background,
  },
  sectionHeader: {
    backgroundColor: COLORS.background,
    paddingVertical: 10,
    paddingHorizontal: 24,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.borderSoft,
  },
  sectionHeaderToday: {
    backgroundColor: '#fffbeb',
    borderBottomColor: '#fef3c7',
  },
  sectionHeaderText: {
    fontSize: 12,
    fontWeight: '800',
    color: COLORS.textMuted,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },
  sectionHeaderTextToday: {
    color: '#854d0e',
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 24,
    paddingTop: 16,
    paddingBottom: 16,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.borderSoft,
  },
  headerLeft: {
    flex: 1,
  },
  title: {
    fontSize: 24,
    fontWeight: '800',
    color: COLORS.text,
  },
  subtitle: {
    fontSize: 14,
    color: COLORS.textMuted,
    marginTop: 2,
    fontWeight: '600',
  },
  logoutBtn: {
    paddingVertical: 6,
    paddingHorizontal: 12,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: COLORS.danger,
    backgroundColor: 'transparent',
  },
  logoutText: {
    color: COLORS.danger,
    fontSize: 12,
    fontWeight: '700',
  },
  centerContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 32,
  },
  loadingText: {
    marginTop: 12,
    fontSize: 14,
    color: COLORS.textMuted,
    fontWeight: '600',
  },
  errorIcon: {
    fontSize: 48,
    marginBottom: 12,
  },
  errorText: {
    fontSize: 14,
    color: COLORS.danger,
    textAlign: 'center',
    lineHeight: 20,
    fontWeight: '600',
    marginBottom: 20,
  },
  retryBtn: {
    backgroundColor: COLORS.primary,
    paddingVertical: 10,
    paddingHorizontal: 20,
    borderRadius: 8,
  },
  retryText: {
    color: COLORS.white,
    fontSize: 14,
    fontWeight: '700',
  },
  emptyContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingTop: 80,
  },
  emptyIcon: {
    fontSize: 64,
    marginBottom: 16,
    opacity: 0.8,
  },
  emptyTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: COLORS.text,
    marginBottom: 8,
  },
  emptySub: {
    fontSize: 13,
    color: COLORS.textMuted,
    textAlign: 'center',
    lineHeight: 18,
    paddingHorizontal: 32,
  },
  listContent: {
    paddingHorizontal: 24,
    paddingBottom: 24,
    paddingTop: 16,
    flexGrow: 1,
  },
  visitCard: {
    backgroundColor: COLORS.cardBg,
    borderRadius: 12,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
    shadowColor: COLORS.text,
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.02,
    shadowRadius: 6,
    elevation: 2,
  },
  visitHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    borderBottomWidth: 1,
    borderBottomColor: COLORS.borderSoft,
    paddingBottom: 10,
    marginBottom: 10,
  },
  visitDateText: {
    fontSize: 15,
    fontWeight: '800',
    color: COLORS.text,
  },
  visitBody: {
    gap: 8,
  },
  clientPetText: {
    fontSize: 14,
    color: COLORS.primary,
    fontWeight: '800',
  },
  visitDetails: {
    gap: 4,
  },
  detailRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  detailLabel: {
    fontSize: 13,
    fontWeight: '700',
    color: COLORS.textMuted,
    width: 80,
  },
  detailValue: {
    fontSize: 13,
    color: COLORS.text,
    fontWeight: '600',
    flex: 1,
  },
  tabContainer: {
    flexDirection: 'row',
    backgroundColor: COLORS.border,
    borderRadius: 8,
    padding: 4,
    marginHorizontal: 24,
    marginTop: 16,
  },
  tabButton: {
    flex: 1,
    paddingVertical: 8,
    alignItems: 'center',
    borderRadius: 6,
  },
  tabButtonActive: {
    backgroundColor: COLORS.white,
    shadowColor: COLORS.text,
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.1,
    shadowRadius: 2,
    elevation: 1,
  },
  tabButtonText: {
    fontSize: 14,
    fontWeight: '700',
    color: COLORS.textMuted,
  },
  tabButtonTextActive: {
    color: COLORS.primary,
  },
  versionFooter: {
    fontSize: 11,
    color: COLORS.textMuted,
    textAlign: 'center',
    marginTop: 16,
    marginBottom: 8,
    fontWeight: '600',
  },
  contractCountsBar: {
    marginHorizontal: 24,
    marginTop: 12,
    paddingVertical: 8,
    paddingHorizontal: 12,
    borderRadius: 8,
    backgroundColor: COLORS.cardBg,
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
  },
  contractCountsText: {
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.text,
  },
  contractFilterWrap: {
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.borderSoft,
  },
  contractFilterRow: {
    paddingHorizontal: 24,
    gap: 8,
  },
  contractTabPill: {
    paddingHorizontal: 14,
    paddingVertical: 7,
    borderRadius: 99,
    backgroundColor: COLORS.cardBg,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  contractTabPillActive: {
    backgroundColor: COLORS.primary,
    borderColor: COLORS.primary,
  },
  contractTabPillText: {
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.text,
  },
  contractTabPillTextActive: {
    color: COLORS.white,
  },
  contractPill: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 99,
    backgroundColor: COLORS.background,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  contractPillText: {
    fontSize: 11,
    fontWeight: '700',
    color: COLORS.text,
  },
  contractPillDanger: {
    backgroundColor: '#fef2f2',
    borderColor: '#fecaca',
  },
  contractPillTextDanger: {
    fontSize: 11,
    fontWeight: '700',
    color: COLORS.danger,
  },
  contractUrgentBanner: {
    backgroundColor: '#fffbeb',
    borderColor: '#fde68a',
    borderWidth: 1,
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 4,
    marginBottom: 8,
  },
  contractUrgentText: {
    fontSize: 11,
    fontWeight: '800',
    color: '#92400e',
  },
  contractBlockedText: {
    fontSize: 12,
    fontWeight: '600',
    color: '#92400e',
    marginTop: 4,
  },
  contractOverdueAlert: {
    marginHorizontal: 24,
    marginTop: 12,
    padding: 12,
    borderRadius: 8,
    backgroundColor: '#fef2f2',
    borderWidth: 1,
    borderColor: '#fecaca',
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
  },
  contractOverdueText: {
    flex: 1,
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.danger,
  },
  contractOverdueBtn: {
    backgroundColor: COLORS.danger,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 6,
  },
  contractOverdueBtnText: {
    color: COLORS.white,
    fontSize: 12,
    fontWeight: '700',
  },
  contractIncompleteAlert: {
    padding: 14,
    borderRadius: 8,
    backgroundColor: '#fffbeb',
    borderWidth: 1,
    borderColor: '#fde68a',
    marginBottom: 12,
  },
  contractIncompleteTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: '#92400e',
  },
  contractIncompleteBody: {
    fontSize: 12,
    color: '#78350f',
    marginTop: 4,
  },
  contractGroupTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: COLORS.textMuted,
    textTransform: 'uppercase',
    marginTop: 4,
    marginBottom: 8,
  },
});
