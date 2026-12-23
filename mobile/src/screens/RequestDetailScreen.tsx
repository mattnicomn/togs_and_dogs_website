import React, { useEffect, useRef, useState } from 'react';
import {
  StyleSheet,
  View,
  Text,
  ScrollView,
  TouchableOpacity,
  Linking,
  Platform,
  Alert,
  TextInput,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useStaff } from '../hooks/useStaff';
import { StatusBadge } from '../components/StatusBadge';
import { COLORS } from '../theme/colors';
import { ContentContainer } from '../components/ContentContainer';
import { reviewRequest, assignWorker, completeJob, getAdminRequest, startJob } from '../api/client';
import { useAuth } from '../auth/useAuth';
import { ConfirmationModal } from '../components/ConfirmationModal';
import { StaffPickerSheet } from '../components/StaffPickerSheet';
import { getServiceTypeLabel } from '../utils/serviceLabels';
import { projectOccurrences, resolveActionJobId } from '../utils/occurrences';
import { visitActionState, visitProgress } from '../utils/visitExecution';
import { approvalConfirmation, bookingNextStep, bookingPetLabel, canOfferApproval, canReviewBooking } from '../utils/bookingWorkflow';
import { AdminQuoteEditor, mergeQuoteRefresh } from '../components/AdminQuoteEditor';
import { CancellationDecisionPanel } from '../components/CancellationDecisionPanel';
import { useAppForeground } from '../hooks/useAppForeground';
import { safeNavigateBack } from '../navigation/navigationSafety';
import {
  formatBookingPetDisplay,
  formatBookingWindow,
  formatPaymentDisplay,
} from '../utils/bookingDisplay';
import { canViewerReadVisitNotes, evaluateQuoteStage, normalizeViewerIdentity } from '../utils/bookingWorkflow';
import { resolveLinkedVisitIds } from '../utils/occurrences';
import { summarizeAuthoritativeVisitOutcomes } from '../utils/visitHistorySummary';

type DetailActiveModal =
  | null
  | 'approve'
  | 'decline'
  | 'verifyMg'
  | 'complete'
  | 'staffPicker'
  | 'assignConfirm';

export const RequestDetailScreen = ({ route, navigation }: any) => {
  const authState = useAuth() as any;
  const { logout, role } = authState;
  const rawViewerUser = authState?.user;
  const signedInIdentity = normalizeViewerIdentity(rawViewerUser);
  const isExplicitlyUnauthenticated = authState?.isAuthenticated === false || !role || rawViewerUser === null;
  const draftOwnerScope = isExplicitlyUnauthenticated ? '' : `${role}::${signedInIdentity}`;
  const initialRequest = route.params?.request || null;
  const selectedDate = route.params?.selectedDate || null;
  const jobId = route.params?.jobId || null;
  const initialOccurrence = route.params?.occurrence || null;
  const [request, setRequest] = useState<any>(initialRequest);
  const [occurrence, setOccurrence] = useState<any>(initialOccurrence);
  const { staff, isLoading: isStaffLoading, error: staffError, refresh: refreshStaff } = useStaff(role === 'staff');

  const [activeModal, setActiveModal] = useState<DetailActiveModal>(null);
  const [declineReason, setDeclineReason] = useState('');
  const [selectedStaff, setSelectedStaff] = useState<{ emailOrDisplayName: string; displayName: string } | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [visitNoteDraftState, setVisitNoteDraftState] = useState<{ scope: string; entries: Record<string, string> }>({
    scope: draftOwnerScope,
    entries: {},
  });
  if (visitNoteDraftState.scope !== draftOwnerScope) {
    setVisitNoteDraftState({ scope: draftOwnerScope, entries: {} });
  }
  const visitNoteDrafts = draftOwnerScope && visitNoteDraftState.scope === draftOwnerScope ? visitNoteDraftState.entries : {};
  const setVisitNoteDrafts = (updater: (previous: Record<string, string>) => Record<string, string>) => {
    if (!draftOwnerScope) return;
    setVisitNoteDraftState((previous) => {
      const base = previous.scope === draftOwnerScope ? previous.entries : {};
      return { scope: draftOwnerScope, entries: updater(base) };
    });
  };
  const handleSessionLogout = async () => {
    setVisitNoteDraftState({ scope: '', entries: {} });
    await logout();
  };
  const [requiresMeetGreetVerification, setRequiresMeetGreetVerification] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [visitsLoaded, setVisitsLoaded] = useState(false);
  const refreshLockRef = useRef(false);
  const visitMutationLockRef = useRef(false);
  const mutationLockRef = useRef(false);
  const mountedRef = useRef(true);
  const requestSequenceRef = useRef(0);
  const pendingAssignConfirmAfterPickerRef = useRef(false);
  const pendingAfterCompleteDismissRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestSequenceRef.current += 1;
      pendingAssignConfirmAfterPickerRef.current = false;
      pendingAfterCompleteDismissRef.current = null;
    };
  }, []);

  const visitNoteKey = (exactJobId: string) =>
    JSON.stringify([draftOwnerScope, request?.request_id || '', request?.client_id || '', exactJobId]);

  const rememberConfirmedOccurrence = (confirmed: any) => {
    setRequest((previous: any) => {
      const jobs = projectOccurrences(previous);
      const found = jobs.some(item => item.job_id === confirmed.job_id);
      return {
        ...previous,
        job_completion_summary: {
          ...previous.job_completion_summary,
          jobs: found ? jobs.map(item => item.job_id === confirmed.job_id ? { ...item, ...confirmed } : item) : [...jobs, confirmed],
        },
      };
    });
    setOccurrence(confirmed);
  };

  const fetchOccurrence = async (actionJobId: string) => {
    if (!request?.request_id || !request?.client_id) {
      throw new Error('Authoritative booking lookup unavailable without client context.');
    }
    const fresh = await getAdminRequest(request.request_id, request.client_id);
    const jobs = fresh.job_completion_summary?.jobs || [];
    const exact = jobs.find((job: any) => job.job_id === actionJobId);
    return { fresh, exact };
  };

  const handleStart = async () => {
    const resolution = resolveActionJobId(request, occurrence, jobId);
    if (visitMutationLockRef.current || refreshLockRef.current) return;
    if (!resolution.jobId) {
      setMutationError(resolution.error);
      return;
    }
    visitMutationLockRef.current = true;
    const sequence = ++requestSequenceRef.current;
    setMutationError(null);
    setIsMutating(true);
    try {
      const result = await startJob(resolution.jobId, request.request_id);
      if (mountedRef.current && sequence === requestSequenceRef.current) {
        rememberConfirmedOccurrence({ ...(occurrence || {}), job_id: resolution.jobId, request_id: request.request_id, status: result.status || occurrence?.status || 'ASSIGNED', started_at: result.started_at, started_by: result.started_by });
        // B2: the server records a late start and explains it.
        if (result.warning) Alert.alert('Visit started', result.warning);
      }
    } catch (error: any) {
      try {
        const { fresh, exact } = await fetchOccurrence(resolution.jobId);
        if (!exact?.started_at) throw error;
        if (mountedRef.current && sequence === requestSequenceRef.current) {
          setRequest(fresh);
          setOccurrence(exact);
        }
      } catch {
        if (mountedRef.current && sequence === requestSequenceRef.current) {
          // Reconciliation did not prove the visit started. Inspect the ORIGINAL
          // Start error. A genuine authentication/session failure (HTTP 401 /
          // expired / unauthorized, normalized by the API client) must trigger
          // session recovery, consistent with handleMarkCompleted/handleApprove/
          // handleConfirmAssignment. A 403/permission failure stays inline.
          const msg = (error.message || '').toLowerCase();
          if (msg.includes('unauthorized') || msg.includes('expired')) {
            await handleSessionLogout();
          } else {
            setMutationError(error.message || 'Could not confirm Start. Check your connection and retry.');
          }
        }
      }
    } finally {
      visitMutationLockRef.current = false;
      if (mountedRef.current && sequence === requestSequenceRef.current) setIsMutating(false);
    }
  };

  // Refresh is read-only; never retry a mutation or guess a child identity.
  const refreshBooking = async (options: { autoHydrate?: boolean } = {}) => {
    if (!request?.request_id || !request?.client_id) return;
    if (refreshLockRef.current || visitMutationLockRef.current || mutationLockRef.current || isMutating) return;
    refreshLockRef.current = true;
    setIsRefreshing(true);
    setRefreshError(null);
    const sequence = ++requestSequenceRef.current;
    try {
      const fresh = await getAdminRequest(request.request_id, request.client_id);
      if (!fresh && options.autoHydrate) {
        return;
      }
      if (!fresh || fresh.request_id !== request.request_id || fresh.client_id !== request.client_id) {
        throw new Error('Booking identity changed. Reopen the booking before continuing.');
      }
      if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
      setRequest(fresh);
      if (initialOccurrence || jobId) {
        const exactId = occurrence?.job_id || jobId;
        const exact = projectOccurrences(fresh).find(item => item.job_id === exactId && !item.actionBlocked);
        setOccurrence(exact || { job_id: '', request_id: fresh.request_id, actionBlocked: true, legacy: true });
      } else if (occurrence?.job_id) {
        // Keep an already-selected exact visit selected across refresh and background/resume
        // so its in-memory completion-note draft stays visible and attached to the exact visit.
        const exact = projectOccurrences(fresh).find(item => item.job_id === occurrence.job_id && !item.actionBlocked);
        setOccurrence(exact || null);
      } else {
        setOccurrence(null);
      }
      setVisitsLoaded(true);
    } catch (error: any) {
      if (mountedRef.current && sequence === requestSequenceRef.current) {
        const msg = (error?.message || '').toLowerCase();
        if (error?.status === 401 || msg.includes('unauthorized') || msg.includes('expired')) {
          await handleSessionLogout();
          return;
        }
        setVisitsLoaded(false);
        setOccurrence({ job_id: '', request_id: request.request_id, actionBlocked: true, legacy: true });
        setRefreshError(error.message || 'Could not refresh booking. Retry when connected.');
      }
    } finally {
      refreshLockRef.current = false;
      if (mountedRef.current && sequence === requestSequenceRef.current) setIsRefreshing(false);
    }
  };

  // AG-4A: Automatic read-only booking-detail hydration when occurrence details are
  // missing on a parent booking summary view. Never runs when an exact occurrence/jobId
  // was already routed or while a pending cancellation awaits review (CancellationDecisionPanel
  // owns that read for owner/admin and staff triggers no read).
  const autoHydratedKeyRef = useRef<string | null>(null);
  useEffect(() => {
    if (initialOccurrence || jobId) return;
    const reqId = request?.request_id;
    const clientId = request?.client_id;
    if (!reqId || !clientId) return;
    const canRead = role === 'owner' || role === 'admin' || role === 'staff';
    if (!canRead) return;
    const statusUpper = String(request?.status || '').toUpperCase();
    const postApprovalVisitStatuses = [
      'APPROVED',
      'ASSIGNED',
      'SCHEDULED',
      'JOB_CREATED',
      'IN_PROGRESS',
      'COMPLETED',
      'CANCELLED',
      'ARCHIVED',
    ];
    if (!postApprovalVisitStatuses.includes(statusUpper)) return;
    const hasEmbeddedJobs =
      Array.isArray(request?.job_completion_summary?.jobs) && request.job_completion_summary.jobs.length > 0;
    if (hasEmbeddedJobs || visitsLoaded) return;
    const linked = resolveLinkedVisitIds(request);
    const expectsVisitDetails =
      linked === null ||
      linked.length > 1 ||
      (linked.length === 1 && statusUpper === 'COMPLETED') ||
      (['COMPLETED', 'CANCELLED', 'ARCHIVED'].includes(statusUpper) &&
        ((request?.selected_dates?.length ?? 0) > 1 || Number(request?.completed_count || 0) > 0));
    if (!expectsVisitDetails) return;

    const hydrationKey = `${reqId}::${clientId}::${statusUpper}`;
    if (autoHydratedKeyRef.current === hydrationKey) return;
    autoHydratedKeyRef.current = hydrationKey;
    void refreshBooking({ autoHydrate: true });
  }, [request?.request_id, request?.client_id, request?.status, role, initialOccurrence, jobId, visitsLoaded]);

  // Safe foreground recovery after lock/unlock or app switch: never repeat a
  // mutation; only trigger a sequence-guarded read-only refresh if visits were loaded.
  useAppForeground(() => {
    if (!mountedRef.current || visitMutationLockRef.current || mutationLockRef.current || isMutating) return;
    if (visitsLoaded) {
      void refreshBooking();
    }
  });

  // S2: adopt an authoritative REQUEST read supplied by the cancellation panel. Same
  // fail-closed rules as refreshBooking: identity must match exactly, and an exact
  // routed visit is re-resolved from the fresh record (never guessed), so visit actions
  // follow the server's child-job states after an Approve (CANCELLED) or Deny (ASSIGNED).
  const adoptAuthoritativeRequest = (fresh: any) => {
    if (!mountedRef.current || !fresh) return;
    if (fresh.request_id !== request.request_id || fresh.client_id !== request.client_id) return;
    setRequest(fresh);
    setRefreshError(null);
    if (Array.isArray(fresh.job_completion_summary?.jobs)) {
      setVisitsLoaded(true);
    }
    if (initialOccurrence || jobId) {
      const exactId = occurrence?.job_id || jobId;
      const exact = projectOccurrences(fresh).find(item => item.job_id === exactId && !item.actionBlocked);
      setOccurrence(exact || { job_id: '', request_id: fresh.request_id, actionBlocked: true, legacy: true });
    } else if (occurrence?.job_id) {
      const exact = projectOccurrences(fresh).find(item => item.job_id === occurrence.job_id && !item.actionBlocked);
      setOccurrence(exact || null);
    } else {
      setOccurrence(null);
    }
  };

  const handleApprove = async () => {
    if (mutationLockRef.current) return;
    mutationLockRef.current = true;
    const sequence = ++requestSequenceRef.current;
    setMutationError(null);
    setRefreshError(null);
    setIsMutating(true);
    try {
      await reviewRequest(request.request_id, request.client_id, 'APPROVED');
      if (!mountedRef.current) return;
      setActiveModal(null);
      setRequiresMeetGreetVerification(false);
      let nextRecord: any = {
        ...request,
        status: 'APPROVED',
      };
      try {
        const fresh = await getAdminRequest(request.request_id, request.client_id);
        if (
          mountedRef.current &&
          sequence === requestSequenceRef.current &&
          fresh &&
          fresh.request_id === request.request_id &&
          fresh.client_id === request.client_id
        ) {
          nextRecord = fresh;
          if (Array.isArray(fresh.job_completion_summary?.jobs)) {
            setVisitsLoaded(true);
          }
        }
      } catch {
        if (mountedRef.current && sequence === requestSequenceRef.current) {
          setRefreshError(
            'Booking approved, but the latest visit details could not be refreshed automatically. Tap Refresh booking before assigning staff.'
          );
        }
      }
      if (mountedRef.current && sequence === requestSequenceRef.current) {
        setRequest(nextRecord);
      }
    } catch (error: any) {
      if (!mountedRef.current) return;
      setActiveModal(null);
      const msg = error.message || '';
      if (error?.status === 401 || msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        await handleSessionLogout();
      } else {
        if (error?.code === 'APPROVAL_BLOCKED_MEET_GREET' || msg.includes('Meet & Greet must be marked completed')) {
          setRequiresMeetGreetVerification(true);
        }
        // Reconcile against authoritative server state on stale/conflict refusals without retrying
        if (error?.status === 409 || error?.status === 400) {
          try {
            const fresh = await getAdminRequest(request.request_id, request.client_id);
            if (
              mountedRef.current &&
              sequence === requestSequenceRef.current &&
              fresh &&
              fresh.request_id === request.request_id &&
              fresh.client_id === request.client_id
            ) {
              setRequest(fresh);
            }
          } catch {
            // Preserve the backend refusal message below
          }
        }
        setMutationError(msg || 'An error occurred during approval.');
      }
    } finally {
      mutationLockRef.current = false;
      if (mountedRef.current) setIsMutating(false);
    }
  };

  const handleDecline = async () => {
    if (mutationLockRef.current) return;
    mutationLockRef.current = true;
    setMutationError(null);
    setIsMutating(true);
    try {
      // Reuses the existing /admin/review transition; DECLINED is a backend
      // owner/admin-only sensitive transition. Reason is optional context.
      await reviewRequest(request.request_id, request.client_id, 'DECLINED', declineReason.trim());
      if (!mountedRef.current) return;
      setActiveModal(null);
      setDeclineReason('');
      setRequest({ ...request, status: 'DECLINED' });
    } catch (error: any) {
      if (!mountedRef.current) return;
      setActiveModal(null);
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        await handleSessionLogout();
      } else {
        // 403 (insufficient role) and backend validation (400) stay inline; no logout.
        setMutationError(msg || 'An error occurred while declining the request.');
      }
    } finally {
      mutationLockRef.current = false;
      if (mountedRef.current) setIsMutating(false);
    }
  };

  const handleVerifyMeetGreet = async () => {
    if (mutationLockRef.current) return;
    mutationLockRef.current = true;
    setMutationError(null);
    setIsMutating(true);
    try {
      // Reuses the existing /admin/review VERIFY_MEET_GREET pseudo-status. The
      // backend marks the client (and pet) meet_and_greet_completed and, when a
      // request_id is supplied, transitions the request to MG_COMPLETED. No new
      // status, no backend change, no notification/calendar side effect.
      await reviewRequest(request.request_id, request.client_id, 'VERIFY_MEET_GREET');
      if (!mountedRef.current) return;
      setActiveModal(null);
      // The response does not echo the new request status; reflect the backend's
      // MG_COMPLETED transition locally so the action hides and state updates.
      setRequest({ ...request, status: 'MG_COMPLETED' });
      setRequiresMeetGreetVerification(false);
    } catch (error: any) {
      if (!mountedRef.current) return;
      setActiveModal(null);
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        await handleSessionLogout();
      } else {
        // 403 (insufficient role) and backend validation (400) stay inline; no logout.
        setMutationError(msg || 'An error occurred while verifying the Meet & Greet.');
      }
    } finally {
      mutationLockRef.current = false;
      if (mountedRef.current) setIsMutating(false);
    }
  };

  const handleAssignPress = () => {
    const linkedIds = resolveLinkedVisitIds(request);
    const firstLinkedId = linkedIds && linkedIds.length > 0 ? linkedIds[0] : null;
    if (!firstLinkedId) {
      setMutationError("This booking is still initializing and cannot be assigned yet.");
      return;
    }
    setMutationError(null);
    setActiveModal('staffPicker');
  };

  const handleSelectStaff = (emailOrDisplayName: string, displayName: string) => {
    setSelectedStaff({ emailOrDisplayName, displayName });
    if (Platform.OS === 'ios') {
      // Wait deterministically for iOS modal onDismiss before opening the
      // confirmation modal so two native UIModalPresentationControllers never overlap.
      pendingAssignConfirmAfterPickerRef.current = true;
      setActiveModal(null);
    } else {
      setActiveModal('assignConfirm');
    }
  };

  const handleStaffPickerDismiss = () => {
    if (mountedRef.current && pendingAssignConfirmAfterPickerRef.current) {
      pendingAssignConfirmAfterPickerRef.current = false;
      setActiveModal('assignConfirm');
    }
  };

  const handleConfirmAssignment = async () => {
    if (!selectedStaff || mutationLockRef.current) return;
    mutationLockRef.current = true;
    setMutationError(null);
    setIsMutating(true);
    try {
      const reqId = request.request_id;
      const clientId = request.client_id;
      const workerId = selectedStaff.emailOrDisplayName;
      const workerName = selectedStaff.displayName;

      if (!reqId || !clientId) {
        throw new Error('Error: Record has no valid Request or Client ID.');
      }

      await assignWorker(reqId, reqId, clientId, workerId, workerName);
      if (!mountedRef.current) return;
      setActiveModal(null);
      const updated = {
        ...request,
        status: 'ASSIGNED',
        worker_id: workerId,
        worker_name: workerName,
        assigned_sitter_id: workerId,
        assigned_sitter: workerName,
      };
      setRequest(updated);
    } catch (error: any) {
      if (!mountedRef.current) return;
      setActiveModal(null);
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        await handleSessionLogout();
      } else {
        setMutationError(msg || 'An error occurred during staff assignment.');
      }
    } finally {
      mutationLockRef.current = false;
      if (mountedRef.current) {
        setIsMutating(false);
        setSelectedStaff(null);
      }
    }
  };

  const handleConfirmModalDismiss = () => {
    const nextAction = pendingAfterCompleteDismissRef.current;
    pendingAfterCompleteDismissRef.current = null;
    if (mountedRef.current && nextAction) {
      nextAction();
    }
  };

  const handleMarkCompleted = async () => {
    const resolution = resolveActionJobId(request, occurrence, jobId);
    if (visitMutationLockRef.current || refreshLockRef.current) return;
    if (!resolution.jobId) {
      setActiveModal(null);
      setMutationError(resolution.error);
      return;
    }
    visitMutationLockRef.current = true;
    const sequence = ++requestSequenceRef.current;
    setMutationError(null);
    setRefreshError(null);
    setIsMutating(true);
    try {
      const exactJobId = resolution.jobId;
      const submittedNoteKey = visitNoteKey(exactJobId);
      const submittedNote = (visitNoteDrafts[submittedNoteKey] || '').trim();
      await completeJob(exactJobId, request.request_id, submittedNote);
      if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
      setVisitNoteDraftState((previous) => {
        if (previous.scope !== draftOwnerScope) return { scope: draftOwnerScope, entries: {} };
        const next = { ...previous.entries };
        delete next[submittedNoteKey];
        return { scope: draftOwnerScope, entries: next };
      });
      const completedAtIso = new Date().toISOString();
      const completedJobs = Array.isArray(request.completed_job_ids) ? [...request.completed_job_ids] : [];
      if (!completedJobs.includes(exactJobId)) {
        completedJobs.push(exactJobId);
      }
      const existingJobs = projectOccurrences(request);
      const hasExistingJob = existingJobs.some(item => item.job_id === exactJobId);
      const confirmedOcc = {
        ...(occurrence || {}),
        job_id: exactJobId,
        request_id: request.request_id,
        status: 'COMPLETED',
        completed_at: completedAtIso,
        ...(signedInIdentity ? { completed_by: occurrence?.completed_by || signedInIdentity } : {}),
        ...(submittedNote ? { visit_notes: submittedNote } : {}),
      };
      const updatedJobs = hasExistingJob
        ? existingJobs.map(item => (item.job_id === exactJobId ? { ...item, ...confirmedOcc } : item))
        : [...existingJobs, confirmedOcc];
      // Never overwrite parent `request.status` locally (e.g., B2 intentionally keeps
      // `CANCELLATION_REQUESTED` when an already-started visit completes while a
      // cancellation decision is pending). Prefer authoritative server state below.
      const updated: any = {
        ...request,
        completed_job_ids: completedJobs,
        job_completion_summary: {
          ...(request.job_completion_summary || {}),
          jobs: updatedJobs,
        },
      };
      let authoritativeAfterComplete = updated;
      if (!initialOccurrence && !jobId) {
        try {
          const fresh = await getAdminRequest(request.request_id, request.client_id);
          if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
          if (
            fresh &&
            fresh.request_id === request.request_id &&
            fresh.client_id === request.client_id
          ) {
            const freshJobs = Array.isArray(fresh.job_completion_summary?.jobs)
              ? fresh.job_completion_summary.jobs
              : null;
            const freshExact = freshJobs?.find((item: any) => item?.job_id === exactJobId);
            if (freshJobs && (!freshExact || freshExact.status !== 'COMPLETED')) {
              // Preserve the confirmed completed outcome on this exact child if the
              // read replica lags, without mutating the authoritative parent `fresh.status`.
              const mergedJobs = freshExact
                ? freshJobs.map((item: any) => (item?.job_id === exactJobId ? { ...item, ...confirmedOcc } : item))
                : [...freshJobs, confirmedOcc];
              authoritativeAfterComplete = {
                ...fresh,
                job_completion_summary: {
                  ...fresh.job_completion_summary,
                  jobs: mergedJobs,
                },
              };
            } else {
              authoritativeAfterComplete = fresh;
            }
            setVisitsLoaded(true);
          }
        } catch {
          if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
          setRefreshError(
            'Visit completed, but latest booking status could not be refreshed automatically. Tap Refresh booking to verify.'
          );
        }
      }
      if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
      setRequest(authoritativeAfterComplete);
      const refreshedOcc = projectOccurrences(authoritativeAfterComplete).find(item => item.job_id === exactJobId && !item.actionBlocked);
      setOccurrence(refreshedOcc || confirmedOcc);
      const shouldReturnToSchedule = Boolean(initialOccurrence || jobId);
      const finishAfterDismiss = () => {
        Alert.alert('Success', 'Visit marked as completed ✓');
        if (shouldReturnToSchedule) {
          safeNavigateBack(navigation, role);
        }
      };
      if (Platform.OS === 'ios') {
        pendingAfterCompleteDismissRef.current = finishAfterDismiss;
        setActiveModal(null);
      } else {
        setActiveModal(null);
        finishAfterDismiss();
      }
    } catch (error: any) {
      if (!mountedRef.current || sequence !== requestSequenceRef.current) return;
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        setActiveModal(null);
        await handleSessionLogout();
      } else {
        setMutationError(msg || 'Failed to update visit status');
        Alert.alert('Error', msg || 'Failed to update visit status');
      }
    } finally {
      visitMutationLockRef.current = false;
      if (mountedRef.current && sequence === requestSequenceRef.current) setIsMutating(false);
    }
  };

  if (!request) {
    return (
      <SafeAreaView style={styles.centerContainer} edges={['bottom', 'left', 'right']}>
        <Text style={styles.errorText}>No booking details provided.</Text>
      </SafeAreaView>
    );
  }

  const openMaps = (address: string) => {
    if (!address) return;
    const query = encodeURIComponent(address);
    const url = Platform.OS === 'ios' ? `maps://app?q=${query}` : `geo:0,0?q=${query}`;
    Linking.openURL(url).catch((err) => console.warn('Failed to open Maps', err));
  };

  const openPhone = (phone: string) => {
    if (!phone) return;
    const cleaned = phone.replace(/[^\d+]/g, '');
    Linking.openURL(`tel:${cleaned}`).catch((err) => console.warn('Failed to open phone dialer', err));
  };

  const openEmail = (email: string) => {
    if (!email) return;
    Linking.openURL(`mailto:${email}`).catch((err) => console.warn('Failed to open email client', err));
  };

  const formatDateRange = (dates: string[]) => {
    if (!dates || dates.length === 0) return 'No dates selected';
    if (dates.length === 1) return dates[0];
    return `${dates[0]} to ${dates[dates.length - 1]} (${dates.length} days)`;
  };

  const renderPaymentStatusBadge = (bookingRecord: any) => {
    const payment = formatPaymentDisplay(bookingRecord);
    const info = role === 'staff' ? ' (Informational only)' : '';

    return (
      <View style={[styles.paymentBadge, { backgroundColor: payment.bgColor, borderColor: payment.borderColor }]}>
        <Text style={[styles.paymentBadgeText, { color: payment.color }]}>
          {payment.label}{info}
        </Text>
      </View>
    );
  };

  // Resolve emergency contact
  const emergencyContact = request.emergency_contact_info || request.emergency_contact;
  const hasEmergencyContact = emergencyContact && (emergencyContact.name || emergencyContact.phone);

  // Resolve vet info
  const vetInfo = request.vet_info;
  const hasVetInfo = vetInfo && (vetInfo.vet_name || vetInfo.clinic_name || vetInfo.clinic_phone || vetInfo.clinic_address);

  const getCompleteModalMessage = () => {
    const pet = bookingPetLabel(request);
    const client = request.client_name || 'the client';
    
    const visitDate = occurrence?.occurrence_date || selectedDate || (request.selected_dates?.length === 1 ? request.selected_dates[0] : 'Date unavailable');
    const visitWindow = formatBookingWindow(request, occurrence);
    const dateInfo = `Selected Visit Date: ${visitDate}\nSelected Window: ${visitWindow}`;

    return `Confirm completion of the selected care visit for ${pet} (${client}).\n\n${dateInfo}\n\nOnly the exact selected visit is submitted. Other visits are not completed by this action, and any pending booking cancellation decision remains unchanged until reviewed.`;
  };

  const isPending = request.status === 'PENDING_REVIEW';
  const isMeetGreetPending = request.status === 'MEET_GREET_REQUIRED' || request.status === 'MG_SCHEDULED' || (isPending && requiresMeetGreetVerification);
  const isApproved = request.status === 'APPROVED';
  const childStatus = occurrence?.status || request.status;
  const isAssigned = childStatus === 'ASSIGNED' || childStatus === 'IN_PROGRESS';
  const actionResolution = resolveActionJobId(request, occurrence, jobId);
  const hasExactJob = Boolean(actionResolution.jobId);
  const canUseVisitDraft = (role === 'owner' || role === 'admin' || role === 'staff') && Boolean(draftOwnerScope);
  const selectedNoteKey = canUseVisitDraft && actionResolution.jobId ? visitNoteKey(actionResolution.jobId) : null;
  const visitNotes = selectedNoteKey ? visitNoteDrafts[selectedNoteKey] || '' : '';
  const setVisitNotes = (value: string) => {
    if (selectedNoteKey) setVisitNoteDrafts(previous => ({ ...previous, [selectedNoteKey]: value }));
  };
  const isStarted = Boolean(occurrence?.started_at) || childStatus === 'IN_PROGRESS';
  const contractActions =
    occurrence?.contractActions && typeof occurrence.contractActions === 'object'
      ? occurrence.contractActions
      : null;
  // B2: Start only when the server schedule allows it (server re-checks); Complete only
  // after a recorded Start. Legacy single-visit bookings follow the same rule.
  // A legacy single-visit request without a loaded occurrence has no schedule block;
  // fall back to the request status (no execution block = the server decides).
  const visitState = visitActionState(occurrence ? { ...occurrence, status: childStatus } : { status: request.status });
  const visitProgressState = visitProgress(occurrence ? { ...occurrence, status: childStatus } : null);
  // AG-4B: a visit-contract action block (e.g. a pending booking cancellation) can also
  // block a start; both the B2 rules and the contract must allow it.
  const isContractStartBlocked = Boolean(contractActions && !contractActions.canStart && !isStarted);
  const canStartVisit = !isStarted && visitState.canStart && !isContractStartBlocked;
  const canComplete = visitState.canComplete;
  // Backend RBAC is authoritative: Approve/Decline/Assign are owner/admin-only
  // sensitive transitions. Use an explicit owner/admin allowlist rather than
  // `role !== 'staff'`: the runtime role domain also includes 'client', 'unknown',
  // and null (during bootstrap), for which a negative gate would fail open.
  const canManage = canReviewBooking(role);
  const quoteStage = evaluateQuoteStage(request);
  const canApprove = canManage && canOfferApproval(request);
  const canVerifyMeetGreet = canManage && (isMeetGreetPending || (canApprove && requiresMeetGreetVerification));
  const nextStep = canManage ? bookingNextStep(request) : null;
  const canReadVisits = canManage || role === 'staff';
  // S1-VISIT-RBAC-A1: visit execution (Start, Complete, visit notes) is offered to an
  // explicit allowlist: owner, admin and staff. Client, unknown, empty and null roles
  // never receive these controls (no negative/fallback gate). The backend remains the
  // authority: it requires staff to be the assigned worker (403 otherwise) and lets
  // owner/admin act without being the assigned worker.
  const canExecuteVisits = (role === 'owner' || role === 'admin' || role === 'staff') && !isExplicitlyUnauthenticated;
  const parentVisitView = !initialOccurrence && !jobId;
  const hasAuthoritativeVisits = Array.isArray(request.job_completion_summary?.jobs) && request.job_completion_summary.jobs.length > 0;
  const visits = visitsLoaded || hasAuthoritativeVisits ? projectOccurrences(request) : [];
  const linkedVisitIds = resolveLinkedVisitIds(request);
  const terminalHistoryStatuses = ['COMPLETED', 'CANCELLED', 'ARCHIVED', 'DECLINED', 'DELETED'];
  const isReadOnlyHistoryBooking = terminalHistoryStatuses.includes(String(request.status || '').toUpperCase());
  const hasBlockedVisitRow = visits.some((v) => Boolean(v.actionBlocked) || !v.job_id);
  const hasVerifiedMultiVisitSummary =
    hasAuthoritativeVisits &&
    linkedVisitIds !== null &&
    !request.occurrence_hydration_failed &&
    !hasBlockedVisitRow;
  const hasExecutableChildVisit =
    hasVerifiedMultiVisitSummary && visits.some((v) => String(v.status || '').toUpperCase() === 'ASSIGNED');
  const needsNeutralVisitSelection =
    parentVisitView &&
    !occurrence &&
    !hasExactJob &&
    hasVerifiedMultiVisitSummary &&
    !isReadOnlyHistoryBooking;
  const hasUnverifiedHistoryWarning =
    canReadVisits &&
    isReadOnlyHistoryBooking &&
    !isRefreshing &&
    (linkedVisitIds === null ||
      Boolean(request.occurrence_hydration_failed) ||
      (Array.isArray(linkedVisitIds) && linkedVisitIds.length > 1 && !hasVerifiedMultiVisitSummary));
  const showExactVisitErrorInFooter =
    canExecuteVisits &&
    isAssigned &&
    !hasExactJob &&
    !isReadOnlyHistoryBooking &&
    !isRefreshing &&
    !needsNeutralVisitSelection;
  const visitOutcomeSummary = summarizeAuthoritativeVisitOutcomes(request);
  const canShowVisitsCard =
    canReadVisits &&
    (request.status === 'ASSIGNED' ||
      isApproved ||
      visitsLoaded ||
      hasAuthoritativeVisits ||
      ['COMPLETED', 'CANCELLED', 'ARCHIVED', 'CANCELLATION_REQUESTED', 'SCHEDULED', 'JOB_CREATED'].includes(request.status));
  const persistedVisitNotes = canReadVisits
    ? (() => {
        const fromJobs = (Array.isArray(request.job_completion_summary?.jobs) ? projectOccurrences(request) : [])
          .filter(
            (item) =>
              typeof item.visit_notes === 'string' &&
              item.visit_notes.trim().length > 0 &&
              canViewerReadVisitNotes(role, rawViewerUser, request, item)
          )
          .map((item, idx) => ({
            key: item.job_id || `occ-${idx}`,
            label: `${item.occurrence_date || 'Date unavailable'} · ${formatBookingWindow(request, item)}`,
            note: item.visit_notes!.trim(),
            completedAt: item.completed_at,
            completedBy: item.completed_by,
          }));
        if (fromJobs.length > 0) return fromJobs;
        if (
          occurrence?.visit_notes &&
          typeof occurrence.visit_notes === 'string' &&
          occurrence.visit_notes.trim() &&
          canViewerReadVisitNotes(role, rawViewerUser, request, occurrence)
        ) {
          return [{
            key: occurrence.job_id || 'routed-occ',
            label: `${occurrence.occurrence_date || selectedDate || 'Selected visit'} · ${formatBookingWindow(request, occurrence)}`,
            note: occurrence.visit_notes.trim(),
            completedAt: occurrence.completed_at,
            completedBy: occurrence.completed_by,
          }];
        }
        if (
          typeof request.visit_notes === 'string' &&
          request.visit_notes.trim() &&
          canViewerReadVisitNotes(role, rawViewerUser, request, null)
        ) {
          return [{
            key: 'legacy-parent-note',
            label: formatDateRange(request.selected_dates),
            note: request.visit_notes.trim(),
            completedAt: request.completed_at,
            completedBy: request.completed_by,
          }];
        }
        return [];
      })()
    : [];
  const selectedVisitContextLabel = `${formatBookingPetDisplay(request)} · ${
    occurrence?.occurrence_date || selectedDate || (request.selected_dates?.length === 1 ? request.selected_dates[0] : 'Select an exact visit')
  } · ${formatBookingWindow(request, occurrence)}`;
  const showFooter = (canManage && (canApprove || isPending || canVerifyMeetGreet || isApproved || isAssigned)) || (canExecuteVisits && isAssigned);

  const confirmModalProps = (() => {
    switch (activeModal) {
      case 'approve':
        return {
          visible: true,
          title: 'Approve Pet Booking?',
          message: approvalConfirmation(request),
          onConfirm: handleApprove,
        };
      case 'decline':
        return {
          visible: true,
          title: 'Decline Pet Booking?',
          message: `Submit a decline for ${bookingPetLabel(request)}? If accepted by the server, the request becomes DECLINED.${declineReason.trim() ? `\n\nReason: ${declineReason.trim()}` : ''}\n\nThe business record is retained in history. Are you sure you want to decline?`,
          onConfirm: handleDecline,
        };
      case 'verifyMg':
        return {
          visible: true,
          title: 'Verify Meet & Greet?',
          message: `Record a completed Meet & Greet for ${bookingPetLabel(request)}? Confirm it has actually taken place. If accepted by the server, the request advances to Meet & Greet Completed; approval remains a separate action.`,
          onConfirm: handleVerifyMeetGreet,
        };
      case 'complete':
        return {
          visible: true,
          title: 'Mark Visit Completed?',
          message: getCompleteModalMessage(),
          onConfirm: handleMarkCompleted,
        };
      case 'assignConfirm':
        return {
          visible: true,
          title: request.worker_id ? 'Change Staff Assignment?' : 'Assign Staff Member?',
          message: `Submit assignment of ${selectedStaff?.displayName || 'the selected staff member'} for ${bookingPetLabel(request)}? If accepted by the server, calendar updates and staff notifications may follow.`,
          onConfirm: handleConfirmAssignment,
        };
      default:
        return {
          visible: false,
          title: '',
          message: '',
          onConfirm: () => {},
        };
    }
  })();

  return (
    <SafeAreaView style={styles.container} edges={['bottom', 'left', 'right']}>
      <ContentContainer>
        <ScrollView 
          showsVerticalScrollIndicator={false} 
          contentContainerStyle={[styles.scrollContent, { paddingBottom: showFooter ? 110 : 24 }]}
        >
          
          {canManage && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Next step</Text>
              <Text>{nextStep || 'Review the booking details. Use web client management for profile, account-linking and invitation steps not available here.'}</Text>
              <TouchableOpacity accessibilityRole="button" onPress={() => refreshBooking()} disabled={isRefreshing || isMutating}>
                <Text>{isRefreshing ? 'Refreshing booking…' : 'Refresh booking'}</Text>
              </TouchableOpacity>
            </View>
          )}
          {canShowVisitsCard && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Visits in this booking</Text>
              {!isReadOnlyHistoryBooking ? (
                <Text>Select an exact visit before starting or completing it. Owners, admins and the assigned staff member can start and complete visits; Change Staff changes assignment, not visit progress.</Text>
              ) : (
                <Text>Individual visit outcomes, scheduled windows, and assigned staff for this booking.</Text>
              )}
              <TouchableOpacity accessibilityRole="button" onPress={() => refreshBooking()} disabled={isRefreshing || isMutating}>
                <Text>{isRefreshing ? 'Loading visits…' : 'Load / refresh visits'}</Text>
              </TouchableOpacity>
              {visitsLoaded && visits.length === 0 && <Text>No visits returned yet. Refresh after job setup finishes.</Text>}
              {needsNeutralVisitSelection && hasExecutableChildVisit && (
                <Text style={styles.selectionPromptText} testID="visit-selection-prompt">
                  Select a visit below to start or complete it.
                </Text>
              )}
              {hasUnverifiedHistoryWarning && (
                <Text accessibilityRole="alert" style={styles.errorText} testID="history-verification-warning">
                  Individual visit history could not be verified completely. Tap Load / refresh visits to retry.
                </Text>
              )}
              {parentVisitView && visits.map((item, index) => {
                const resolution = resolveActionJobId(request, item);
                const blocked = !resolution.jobId || Boolean(item.actionBlocked);
                const isSelectedVisit = Boolean(occurrence?.job_id && item.job_id && occurrence.job_id === item.job_id);
                const assignedWorkerDisplay =
                  item.worker_name || request.worker_name || request.assigned_sitter || item.worker_id || 'Unassigned';
                const visitExecutionBadge =
                  item.status === 'COMPLETED'
                    ? 'Completed'
                    : item.status === 'CANCELLED'
                      ? 'Cancelled'
                      : item.started_at
                        ? 'In Progress'
                        : item.status;
                return (
                  <View
                    key={item.job_id || 'blocked-' + index}
                    style={[
                      styles.visitSelectRow,
                      isSelectedVisit && styles.visitSelectRowActive,
                    ]}
                  >
                    <TouchableOpacity
                      accessibilityRole="button"
                      accessibilityState={{ selected: isSelectedVisit, disabled: blocked || isRefreshing || isMutating }}
                      disabled={blocked || isRefreshing || isMutating}
                      onPress={() => { setOccurrence(item); setMutationError(null); }}
                    >
                      <Text style={isSelectedVisit ? styles.visitSelectTitleActive : styles.visitSelectTitle}>
                        {`Visit ${index + 1}: ${item.occurrence_date || 'Date unavailable'} · ${formatBookingWindow(request, item)} · ${item.status}`}
                      </Text>
                      <Text style={styles.datesSubText}>
                        {`Outcome: ${visitExecutionBadge} · Staff: ${assignedWorkerDisplay}${isSelectedVisit ? ' · Selected' : ''}`}
                      </Text>
                      {blocked && <Text style={styles.errorText}>Refresh required: exact visit identity unavailable.</Text>}
                    </TouchableOpacity>
                    {item.visit_notes && canViewerReadVisitNotes(role, rawViewerUser, request, item) ? (
                      <Text style={styles.datesSubText}>{`Saved completion note: ${item.visit_notes}`}</Text>
                    ) : null}
                  </View>
                );
              })}
              {occurrence && !occurrence.actionBlocked && (
                <Text>Selected visit: {occurrence.occurrence_date || 'Date unavailable'} · {formatBookingWindow(request, occurrence)} · {occurrence.status}</Text>
              )}
            </View>
          )}
          {/* Discoverable Completion Note Input directly in the visit execution area */}
          {isAssigned && canExecuteVisits && !isReadOnlyHistoryBooking && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Completion Note (optional)</Text>
              <Text style={styles.datesSubText}>{selectedVisitContextLabel}</Text>
              <Text>
                {hasExactJob
                  ? 'Enter observations for this exact visit before tapping Complete Visit. Unsaved text stays with this visit across modal checks, temporary backgrounding, and recoverable errors.'
                  : 'Unsaved notes stay with this visit while this screen is open. Select an exact visit before writing.'}
              </Text>
              <TextInput
                style={styles.notesInput}
                placeholder="How did the visit go? Any observations..."
                placeholderTextColor={COLORS.textMuted}
                multiline={true}
                numberOfLines={4}
                maxLength={500}
                editable={hasExactJob && !isMutating && !isRefreshing}
                value={visitNotes}
                onChangeText={setVisitNotes}
                accessibilityLabel="Visit completion note (optional)"
              />
              <Text style={styles.charCounter}>{visitNotes.length}/500 characters</Text>
            </View>
          )}
          {refreshError && <Text accessibilityRole="alert" style={styles.errorText}>{refreshError}</Text>}
          {/* S2: owner/admin cancellation decision (self-gating; renders nothing otherwise) */}
          <CancellationDecisionPanel
            request={request}
            role={role}
            onAuthoritativeRequest={adoptAuthoritativeRequest}
            onSessionExpired={handleSessionLogout}
          />
          {/* Core Status Summary */}
          <View style={styles.card}>
            {selectedDate && (
              <View style={styles.selectedDateBanner}>
                <Text style={styles.selectedDateBannerLabel}>Target Visit Date</Text>
                <Text style={styles.selectedDateBannerValue}>🗓️ {selectedDate}</Text>
              </View>
            )}
            {/* B2: a started visit shows as In Progress (display only; no stored status). The
                start time is the server's business-local label, never the device timezone. */}
            {isStarted && visitProgressState.inProgress && (
              <Text style={styles.datesSubText} accessibilityRole="text">In Progress</Text>
            )}
            {isStarted && (
              <Text style={styles.datesSubText}>
                Started {occurrence?.execution?.started_label || new Date(occurrence.started_at).toLocaleString()}
                {visitProgressState.lateStart ? ' · Late start' : ''}
              </Text>
            )}
            <View style={styles.rowBetween}>
              <Text style={styles.petTitle}>🐾 {formatBookingPetDisplay(request)}</Text>
              <StatusBadge status={request.status} />
            </View>
            {visitOutcomeSummary.isVerified && visitOutcomeSummary.label && (visitOutcomeSummary.isMixedOutcome || visitOutcomeSummary.total > 1) && (
              <View style={styles.mixedOutcomeBanner} testID="visit-outcome-summary">
                <Text style={styles.mixedOutcomeTitle}>{visitOutcomeSummary.label}</Text>
                {visitOutcomeSummary.detail ? (
                  <Text style={styles.mixedOutcomeDetail}>{visitOutcomeSummary.detail}</Text>
                ) : null}
              </View>
            )}
            
            <View style={styles.divider} />
            {canManage && quoteStage.label && (
              <View style={styles.metaRow}>
                <Text style={styles.metaLabel}>Quote Stage</Text>
                <Text
                  testID="detail-quote-stage-label"
                  style={[
                    styles.metaValue,
                    quoteStage.isCurrentAccepted
                      ? { color: COLORS.success }
                      : quoteStage.stage === 'QUOTE_DECLINED'
                        ? { color: COLORS.danger }
                        : { color: COLORS.primary },
                  ]}
                >
                  {quoteStage.label}
                </Text>
              </View>
            )}
            
            <View style={styles.detailGrid}>
              <View style={styles.detailCol}>
                <Text style={styles.metaLabel}>Service</Text>
                <Text style={styles.metaValue}>{getServiceTypeLabel(request.service_type)}</Text>
              </View>
              <View style={styles.detailCol}>
                <Text style={styles.metaLabel}>Window</Text>
                <Text style={styles.metaValue}>{formatBookingWindow(request, occurrence)}</Text>
              </View>
            </View>

            <View style={styles.metaRow}>
              <Text style={styles.metaLabel}>Selected Dates</Text>
              <Text style={styles.metaValue}>{formatDateRange(request.selected_dates)}</Text>
            </View>
            {request.selected_dates && request.selected_dates.length > 1 && (
              <Text style={styles.datesSubText}>
                Dates: {request.selected_dates.join(', ')}
              </Text>
            )}

            {(request.worker_name || request.assigned_sitter) && (
              <View style={styles.metaRow}>
                <Text style={styles.metaLabel}>Assigned Sitter</Text>
                <Text style={[styles.metaValue, { color: COLORS.primary }]}>
                  👤 {request.worker_name || request.assigned_sitter}
                </Text>
              </View>
            )}

            <View style={styles.metaRow}>
              <Text style={styles.metaLabel}>Payment Status</Text>
              {renderPaymentStatusBadge(request)}
            </View>
          </View>

          {/* Client Contact Info */}
          <View style={styles.card}>
            <Text style={styles.sectionHeader}>Client Information</Text>
            
            <View style={styles.infoRow}>
              <Text style={styles.infoLabel}>Owner Name:</Text>
              <Text style={styles.infoValue}>{request.client_name || 'Not provided'}</Text>
            </View>

            {request.phone || request.client_phone ? (
              <TouchableOpacity 
                style={styles.actionRow} 
                onPress={() => openPhone(request.phone || request.client_phone)}
                activeOpacity={0.7}
              >
                <Text style={styles.infoLabel}>Phone:</Text>
                <Text style={[styles.infoValue, styles.linkText]}>
                  📞 {request.phone || request.client_phone}
                </Text>
              </TouchableOpacity>
            ) : (
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Phone:</Text>
                <Text style={styles.infoValue}>Not provided</Text>
              </View>
            )}

            {request.client_email || request.email ? (
              <TouchableOpacity 
                style={styles.actionRow} 
                onPress={() => openEmail(request.client_email || request.email)}
                activeOpacity={0.7}
              >
                <Text style={styles.infoLabel}>Email Address:</Text>
                <Text style={[styles.infoValue, styles.linkText]}>
                  ✉️ {request.client_email || request.email}
                </Text>
              </TouchableOpacity>
            ) : (
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Email:</Text>
                <Text style={styles.infoValue}>Not provided</Text>
              </View>
            )}

            {request.address ? (
              <TouchableOpacity 
                style={styles.actionRow} 
                onPress={() => openMaps(request.address)}
                activeOpacity={0.7}
              >
                <Text style={styles.infoLabel}>Service Address:</Text>
                <Text style={[styles.infoValue, styles.linkText]}>
                  📍 {request.address}
                </Text>
              </TouchableOpacity>
            ) : (
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Address:</Text>
                <Text style={styles.infoValue}>Not provided</Text>
              </View>
            )}
          </View>

          {/* S1: owner/admin quote create/edit/send (renders nothing for other roles) */}
          <AdminQuoteEditor
            request={request}
            role={role}
            onRequestRefreshed={(fresh: any) => {
              if (!mountedRef.current || fresh?.request_id !== request.request_id) return;
              setRequest((previous: any) => mergeQuoteRefresh(previous, fresh));
            }}
            onSessionExpired={handleSessionLogout}
          />

          {/* Saved Completion Notes (Read-only, authorized owner/admin/staff only) */}
          {canReadVisits && persistedVisitNotes.length > 0 && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Saved Completion Notes</Text>
              {persistedVisitNotes.map((entry) => (
                <View key={entry.key} style={styles.noteSection}>
                  <Text style={styles.noteLabel}>{entry.label}</Text>
                  <Text style={styles.instructionText}>{entry.note}</Text>
                  {entry.completedAt && (
                    <Text style={styles.datesSubText}>
                      Completed on {entry.completedAt.split('T')[0]}{entry.completedBy ? ` by ${entry.completedBy}` : ''}
                    </Text>
                  )}
                </View>
              ))}
            </View>
          )}

          {/* Pet Profiles Details */}
          {request.pets && Array.isArray(request.pets) && request.pets.length > 0 ? (
            request.pets.map((pet: any, idx: number) => (
              <View key={pet.name || idx} style={styles.card}>
                <Text style={styles.sectionHeader}>🐾 Pet Profile: {pet.name || 'Unknown'}</Text>
                
                <View style={styles.detailGrid}>
                  <View style={styles.detailCol}>
                    <Text style={styles.metaLabel}>Species / Breed</Text>
                    <Text style={styles.metaValue}>
                      {pet.species || 'Not provided'} {pet.breed ? `(${pet.breed})` : ''}
                    </Text>
                  </View>
                  <View style={styles.detailCol}>
                    <Text style={styles.metaLabel}>Age</Text>
                    <Text style={styles.metaValue}>{pet.age || 'Not provided'}</Text>
                  </View>
                </View>

                <View style={styles.divider} />

                <View style={styles.noteSection}>
                  <Text style={styles.noteLabel}>Feeding Notes</Text>
                  <Text style={styles.noteText}>{pet.feeding_notes || 'None provided'}</Text>
                </View>

                <View style={styles.noteSection}>
                  <Text style={styles.noteLabel}>Medication Notes</Text>
                  <Text style={styles.noteText}>{pet.medication_notes || 'None provided'}</Text>
                </View>

                <View style={styles.noteSection}>
                  <Text style={styles.noteLabel}>Behavioral / Care Notes</Text>
                  <Text style={styles.noteText}>{pet.behavior_notes || 'None provided'}</Text>
                </View>
              </View>
            ))
          ) : (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Pet Information</Text>
              <Text style={styles.infoValue}>No detailed pet profile list provided.</Text>
            </View>
          )}

          {/* Emergency Contact */}
          {hasEmergencyContact && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Emergency Contact</Text>
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Name:</Text>
                <Text style={styles.infoValue}>{emergencyContact.name || 'Not provided'}</Text>
              </View>
              {emergencyContact.phone ? (
                <TouchableOpacity 
                  style={styles.actionRow} 
                  onPress={() => openPhone(emergencyContact.phone)}
                  activeOpacity={0.7}
                >
                  <Text style={styles.infoLabel}>Phone:</Text>
                  <Text style={[styles.infoValue, styles.linkText]}>
                    📞 {emergencyContact.phone}
                  </Text>
                </TouchableOpacity>
              ) : (
                <View style={styles.infoRow}>
                  <Text style={styles.infoLabel}>Phone:</Text>
                  <Text style={styles.infoValue}>Not provided</Text>
                </View>
              )}
            </View>
          )}

          {/* Vet Information */}
          {hasVetInfo && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Veterinary Information</Text>
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Clinic:</Text>
                <Text style={styles.infoValue}>{vetInfo.clinic_name || 'Not provided'}</Text>
              </View>
              <View style={styles.infoRow}>
                <Text style={styles.infoLabel}>Vet Name:</Text>
                <Text style={styles.infoValue}>{vetInfo.vet_name || 'Not provided'}</Text>
              </View>
              {vetInfo.clinic_phone ? (
                <TouchableOpacity 
                  style={styles.actionRow} 
                  onPress={() => openPhone(vetInfo.clinic_phone)}
                  activeOpacity={0.7}
                >
                  <Text style={styles.infoLabel}>Clinic Phone:</Text>
                  <Text style={[styles.infoValue, styles.linkText]}>
                    📞 {vetInfo.clinic_phone}
                  </Text>
                </TouchableOpacity>
              ) : (
                <View style={styles.infoRow}>
                  <Text style={styles.infoLabel}>Phone:</Text>
                  <Text style={styles.infoValue}>Not provided</Text>
                </View>
              )}
              {vetInfo.clinic_address && (
                <TouchableOpacity 
                  style={styles.actionRow} 
                  onPress={() => openMaps(vetInfo.clinic_address)}
                  activeOpacity={0.7}
                >
                  <Text style={styles.infoLabel}>Clinic Address:</Text>
                  <Text style={[styles.infoValue, styles.linkText]}>
                    📍 {vetInfo.clinic_address}
                  </Text>
                </TouchableOpacity>
              )}
            </View>
          )}

          {/* Special Instructions */}
          {request.special_instructions && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Special Instructions</Text>
              <Text style={styles.instructionText}>{request.special_instructions}</Text>
            </View>
          )}

          {/* Optional Decline Reason Input for Owner/Admin (only when status is PENDING_REVIEW) */}
          {isPending && canManage && (
            <View style={styles.card}>
              <Text style={styles.sectionHeader}>Decline Reason (optional)</Text>
              <TextInput
                style={styles.notesInput}
                placeholder="Why is this request being declined? (internal reason)"
                placeholderTextColor={COLORS.textMuted}
                multiline={true}
                numberOfLines={3}
                maxLength={500}
                value={declineReason}
                onChangeText={setDeclineReason}
                accessibilityLabel="Decline reason (optional)"
              />
              <Text style={styles.charCounter}>{declineReason.length}/500 characters</Text>
            </View>
          )}
        </ScrollView>

        {/* Sticky Action Footer */}
        {showFooter && (
          <View style={styles.actionFooter}>
            {showExactVisitErrorInFooter && (
              <View style={styles.footerErrorContainer}>
                <Text style={styles.footerErrorText}>{actionResolution.error}</Text>
              </View>
            )}
            {canExecuteVisits && isAssigned && needsNeutralVisitSelection && hasExecutableChildVisit && (
              <View style={styles.footerNeutralContainer}>
                <Text style={styles.footerNeutralText}>Select an exact visit above to enable Start or Complete.</Text>
              </View>
            )}
            {mutationError && (
              <View style={styles.footerErrorContainer}>
                <Text style={styles.footerErrorText}>⚠️ {mutationError}</Text>
              </View>
            )}
            {isAssigned && canExecuteVisits && hasExactJob && !mutationError && visitState.message && (
              <View style={styles.footerErrorContainer}>
                <Text style={styles.footerErrorText} accessibilityRole="text">{visitState.message}</Text>
              </View>
            )}

            {canApprove && (
              <TouchableOpacity
                style={styles.approveBtn}
                onPress={() => setActiveModal('approve')}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
              >
                <Text style={styles.approveBtnText}>Approve Booking</Text>
              </TouchableOpacity>
            )}

            {isPending && canManage && (
              <TouchableOpacity
                style={styles.declineBtn}
                onPress={() => setActiveModal('decline')}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Decline Booking"
                accessibilityState={{ disabled: isMutating, busy: isMutating }}
              >
                <Text style={styles.declineBtnText}>Decline Booking</Text>
              </TouchableOpacity>
            )}

            {canVerifyMeetGreet && (
              <TouchableOpacity
                style={styles.verifyMgBtn}
                onPress={() => setActiveModal('verifyMg')}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Verify Meet & Greet"
                accessibilityState={{ disabled: isMutating, busy: isMutating }}
              >
                <Text style={styles.verifyMgBtnText}>Verify Meet & Greet</Text>
              </TouchableOpacity>
            )}

            {isApproved && canManage && (
              <TouchableOpacity
                style={styles.assignBtn}
                onPress={handleAssignPress}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
              >
                <Text style={styles.assignBtnText}>Assign Staff</Text>
              </TouchableOpacity>
            )}

            {isAssigned && canManage && (
              <TouchableOpacity
                style={styles.changeBtn}
                onPress={handleAssignPress}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
              >
                <Text style={styles.changeBtnText}>Change Staff</Text>
              </TouchableOpacity>
            )}

            {canExecuteVisits && isAssigned && hasExactJob && isContractStartBlocked && (
              <View style={styles.footerNeutralContainer}>
                <Text style={styles.footerNeutralText} testID="contract-start-blocked-notice">
                  {contractActions?.startBlockedReason === 'VISIT_CANCELLATION_PENDING'
                    ? 'Start is blocked while a booking cancellation request is awaiting review.'
                    : 'This visit cannot be started right now.'}
                </Text>
              </View>
            )}

            {isAssigned && canExecuteVisits && hasExactJob && canStartVisit && (
              <TouchableOpacity style={styles.completeBtn} onPress={handleStart} disabled={isMutating || isRefreshing || !hasExactJob}>
                <Text style={styles.completeBtnText}>Start Visit</Text>
              </TouchableOpacity>
            )}

            {isAssigned && canExecuteVisits && hasExactJob && canComplete && (
              <TouchableOpacity
                style={styles.completeBtn}
                onPress={() => setActiveModal('complete')}
                disabled={isMutating || isRefreshing}
                activeOpacity={0.8}
              >
                <Text style={styles.completeBtnText}>Complete Visit</Text>
              </TouchableOpacity>
            )}
          </View>
        )}
      </ContentContainer>

      {/* Modals — single mutually exclusive confirmation modal + staff picker */}
      <ConfirmationModal
        visible={confirmModalProps.visible}
        title={confirmModalProps.title}
        message={confirmModalProps.message}
        onConfirm={confirmModalProps.onConfirm}
        onCancel={() => {
          if (!mutationLockRef.current && !visitMutationLockRef.current) {
            setActiveModal(null);
            if (activeModal === 'assignConfirm') setSelectedStaff(null);
          }
        }}
        onDismiss={handleConfirmModalDismiss}
        isLoading={isMutating}
      >
        {activeModal === 'complete' && hasExactJob ? (
          <View>
            <Text style={styles.noteLabel}>Completion Note (optional)</Text>
            <TextInput
              style={styles.notesInput}
              placeholder="Add an optional completion note for this visit..."
              placeholderTextColor={COLORS.textMuted}
              multiline={true}
              numberOfLines={3}
              maxLength={500}
              editable={!isMutating}
              value={visitNotes}
              onChangeText={setVisitNotes}
              accessibilityLabel="Modal completion note (optional)"
            />
            <Text style={styles.charCounter}>{visitNotes.length}/500 characters</Text>
          </View>
        ) : null}
      </ConfirmationModal>

      <StaffPickerSheet
        visible={activeModal === 'staffPicker'}
        onClose={() => {
          pendingAssignConfirmAfterPickerRef.current = false;
          setActiveModal(null);
        }}
        onDismiss={handleStaffPickerDismiss}
        onSelect={handleSelectStaff}
        currentStaffId={request.worker_id || request.assigned_sitter_id || null}
        staff={staff}
        isLoading={isStaffLoading}
        error={staffError}
        onRefresh={refreshStaff}
      />
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.background,
  },
  scrollContent: {
    padding: 16,
  },
  centerContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
    backgroundColor: COLORS.background,
  },
  card: {
    backgroundColor: COLORS.cardBg,
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
    shadowColor: COLORS.text,
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.02,
    shadowRadius: 6,
    elevation: 2,
    marginBottom: 16,
  },
  rowBetween: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  visitSelectRow: {
    marginTop: 8,
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
    backgroundColor: COLORS.background,
  },
  visitSelectRowActive: {
    borderColor: COLORS.primary,
    backgroundColor: COLORS.cardBg,
  },
  visitSelectTitle: {
    fontSize: 14,
    fontWeight: '600',
    color: COLORS.text,
  },
  visitSelectTitleActive: {
    fontSize: 14,
    fontWeight: '700',
    color: COLORS.primary,
  },
  selectionPromptText: {
    marginTop: 8,
    fontSize: 13,
    fontWeight: '600',
    color: COLORS.primary,
  },
  mixedOutcomeBanner: {
    marginTop: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: COLORS.warning,
    backgroundColor: COLORS.warning + '18',
  },
  mixedOutcomeTitle: {
    fontSize: 13,
    fontWeight: '700',
    color: COLORS.warning,
  },
  mixedOutcomeDetail: {
    fontSize: 12,
    color: COLORS.textMuted,
    marginTop: 2,
  },
  footerNeutralContainer: {
    width: '100%',
    paddingVertical: 6,
    paddingHorizontal: 10,
    marginBottom: 8,
    borderRadius: 8,
    backgroundColor: COLORS.background,
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
  },
  footerNeutralText: {
    fontSize: 13,
    color: COLORS.textMuted,
    textAlign: 'center',
    fontWeight: '600',
  },
  petTitle: {
    fontSize: 20,
    fontWeight: '800',
    color: COLORS.text,
  },
  divider: {
    height: 1,
    backgroundColor: COLORS.borderSoft,
    marginVertical: 12,
  },
  detailGrid: {
    flexDirection: 'row',
    marginBottom: 10,
  },
  detailCol: {
    flex: 1,
  },
  metaLabel: {
    fontSize: 11,
    fontWeight: '800',
    color: COLORS.textMuted,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },
  metaValue: {
    fontSize: 14,
    fontWeight: '700',
    color: COLORS.text,
    marginTop: 2,
  },
  metaRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 6,
  },
  datesSubText: {
    fontSize: 12,
    color: COLORS.textMuted,
    marginTop: 4,
    fontWeight: '500',
  },
  sectionHeader: {
    fontSize: 11,
    fontWeight: '800',
    color: COLORS.textMuted,
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.borderSoft,
    paddingBottom: 6,
  },
  infoRow: {
    flexDirection: 'row',
    paddingVertical: 4,
    alignItems: 'flex-start',
  },
  actionRow: {
    flexDirection: 'row',
    paddingVertical: 6,
    alignItems: 'flex-start',
  },
  infoLabel: {
    width: 120,
    fontSize: 13,
    fontWeight: '700',
    color: COLORS.textMuted,
  },
  infoValue: {
    flex: 1,
    fontSize: 13,
    color: COLORS.text,
    fontWeight: '600',
  },
  linkText: {
    color: COLORS.info,
    fontWeight: '700',
  },
  noteSection: {
    marginBottom: 10,
  },
  noteLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.textMuted,
  },
  noteText: {
    fontSize: 13,
    color: COLORS.text,
    marginTop: 2,
    fontWeight: '500',
  },
  instructionText: {
    fontSize: 13,
    color: COLORS.text,
    lineHeight: 18,
    fontWeight: '500',
  },
  errorText: {
    fontSize: 14,
    color: COLORS.danger,
    fontWeight: '700',
  },
  actionFooter: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    backgroundColor: COLORS.cardBg,
    borderTopWidth: 1,
    borderTopColor: COLORS.borderSoft,
    padding: 16,
    shadowColor: COLORS.text,
    shadowOffset: { width: 0, height: -4 },
    shadowOpacity: 0.05,
    shadowRadius: 8,
    elevation: 8,
  },
  approveBtn: {
    backgroundColor: COLORS.success,
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
  },
  approveBtnText: {
    color: COLORS.white,
    fontSize: 16,
    fontWeight: '700',
  },
  declineBtn: {
    backgroundColor: 'transparent',
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: COLORS.danger,
    marginTop: 10,
  },
  declineBtnText: {
    color: COLORS.danger,
    fontSize: 16,
    fontWeight: '700',
  },
  verifyMgBtn: {
    backgroundColor: 'transparent',
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: COLORS.primary,
    marginTop: 10,
  },
  verifyMgBtnText: {
    color: COLORS.primary,
    fontSize: 16,
    fontWeight: '700',
  },
  assignBtn: {
    backgroundColor: COLORS.primary,
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
  },
  assignBtnText: {
    color: COLORS.white,
    fontSize: 16,
    fontWeight: '700',
  },
  changeBtn: {
    backgroundColor: 'transparent',
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: COLORS.primary,
  },
  changeBtnText: {
    color: COLORS.primary,
    fontSize: 16,
    fontWeight: '700',
  },
  footerErrorContainer: {
    backgroundColor: '#fef2f2',
    borderRadius: 6,
    padding: 8,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: '#fee2e2',
  },
  footerErrorText: {
    color: COLORS.danger,
    fontSize: 13,
    fontWeight: '600',
  },
  completeBtn: {
    backgroundColor: COLORS.success,
    borderRadius: 8,
    paddingVertical: 14,
    alignItems: 'center',
  },
  completeBtnText: {
    color: COLORS.white,
    fontSize: 16,
    fontWeight: '700',
  },
  notesInput: {
    borderWidth: 1,
    borderColor: COLORS.borderSoft,
    borderRadius: 8,
    padding: 12,
    fontSize: 14,
    color: COLORS.text,
    minHeight: 100,
    textAlignVertical: 'top',
    backgroundColor: COLORS.background,
  },
  charCounter: {
    fontSize: 12,
    color: COLORS.textMuted,
    textAlign: 'right',
    marginTop: 6,
    fontWeight: '500',
  },
  selectedDateBanner: {
    backgroundColor: '#eff6ff',
    borderColor: '#bfdbfe',
    borderWidth: 1,
    borderRadius: 8,
    padding: 12,
    marginBottom: 12,
  },
  selectedDateBannerLabel: {
    fontSize: 10,
    fontWeight: '800',
    color: '#1e40af',
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },
  selectedDateBannerValue: {
    fontSize: 16,
    fontWeight: '800',
    color: '#1e3a8a',
    marginTop: 4,
  },
  paymentBadge: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  paymentBadgeText: {
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.3,
  },
});
