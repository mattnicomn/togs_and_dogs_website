import React, { useRef, useState } from 'react';
import { StyleSheet, View, Text, TouchableOpacity, LayoutAnimation, Platform, UIManager } from 'react-native';
import { useNavigation } from '@react-navigation/native';
import { PetRequest, Staff } from '../types';
import { StatusBadge } from './StatusBadge';
import { ConfirmationModal } from './ConfirmationModal';
import { reviewRequest, assignWorker, getAdminRequest } from '../api/client';
import { useAuth } from '../auth/useAuth';
import { COLORS } from '../theme/colors';
import { StaffPickerSheet } from './StaffPickerSheet';
import { getServiceTypeLabel } from '../utils/serviceLabels';
import { approvalConfirmation, bookingPetLabel, canOfferApproval, evaluateQuoteStage } from '../utils/bookingWorkflow';
import { formatBookingPetDisplay, formatBookingWindow } from '../utils/bookingDisplay';
import { resolveLinkedVisitIds } from '../utils/occurrences';
import { summarizeAuthoritativeVisitOutcomes } from '../utils/visitHistorySummary';

if (Platform.OS === 'android' && UIManager.setLayoutAnimationEnabledExperimental) {
  UIManager.setLayoutAnimationEnabledExperimental(true);
}

interface RequestCardProps {
  request: PetRequest;
  onApproveSuccess?: (updatedRequest?: PetRequest) => void;
  staffList: Staff[];
  isStaffLoading: boolean;
  staffError: string | null;
  refreshStaff: () => void;
  defaultExpanded?: boolean;
  isDetailView?: boolean;
}

export const RequestCard: React.FC<RequestCardProps> = ({
  request,
  onApproveSuccess,
  staffList,
  isStaffLoading,
  staffError,
  refreshStaff,
  defaultExpanded = false,
  isDetailView = false,
}) => {
  const { logout, role } = useAuth();
  // Backend RBAC is authoritative: approve and staff assignment are owner/admin-only
  // (sensitive /admin/review transitions and owner/admin-only /admin/assign). Use an
  // explicit owner/admin allowlist rather than `role !== 'staff'`: the runtime role
  // domain also includes 'client', 'unknown', and null (during bootstrap), for which
  // a negative gate would fail open. Allowlist fails closed for any non-manager role.
  const canManage = role === 'owner' || role === 'admin';
  const navigation = useNavigation<any>();
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [activeModal, setActiveModal] = useState<null | 'approve' | 'staffPicker' | 'assignConfirm'>(null);
  const [selectedStaff, setSelectedStaff] = useState<{ emailOrDisplayName: string; displayName: string } | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const mutationLockRef = useRef(false);
  const pendingAssignConfirmAfterPickerRef = useRef(false);

  const handlePressCard = () => {
    if (isDetailView) return;
    navigation.navigate('RequestDetail', {
      request,
    });
  };

  const toggleExpand = () => {
    LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut);
    setExpanded(!expanded);
  };

  const formatDateRange = (dates: string[]) => {
    if (!dates || dates.length === 0) return 'No dates selected';
    if (dates.length === 1) return dates[0];
    return `${dates[0]} to ${dates[dates.length - 1]} (${dates.length} days)`;
  };

  const handleApprove = async () => {
    if (mutationLockRef.current) return;
    mutationLockRef.current = true;
    setMutationError(null);
    setIsMutating(true);
    try {
      await reviewRequest(request.request_id, request.client_id, 'APPROVED');
      setActiveModal(null);
      let nextRecord: PetRequest = {
        ...request,
        status: 'APPROVED',
      };
      if (typeof getAdminRequest === 'function') {
        try {
          const fresh = await getAdminRequest(request.request_id, request.client_id);
          if (fresh && fresh.request_id === request.request_id && fresh.client_id === request.client_id) {
            nextRecord = fresh;
          }
        } catch {
          setMutationError('Booking approved, but latest visit details could not be refreshed automatically.');
        }
      }
      if (onApproveSuccess) {
        onApproveSuccess(nextRecord);
      }
    } catch (error: any) {
      setActiveModal(null);
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        // Safe redirect/session purge if token is expired/unauthorized
        await logout();
      } else {
        if (typeof getAdminRequest === 'function' && (error?.status === 409 || error?.status === 400)) {
          try {
            const fresh = await getAdminRequest(request.request_id, request.client_id);
            if (fresh && fresh.request_id === request.request_id && onApproveSuccess) {
              onApproveSuccess(fresh);
            }
          } catch {
            // Keep original refusal visible below
          }
        }
        setMutationError(msg || 'An error occurred during approval.');
      }
    } finally {
      mutationLockRef.current = false;
      setIsMutating(false);
    }
  };

  const handleAssignPress = () => {
    const linkedIds = resolveLinkedVisitIds(request);
    const jobId = linkedIds && linkedIds.length > 0 ? linkedIds[0] : null;
    if (!jobId) {
      setMutationError("This booking is still initializing and cannot be assigned yet.");
      return;
    }
    setMutationError(null);
    setActiveModal('staffPicker');
  };

  const handleSelectStaff = (emailOrDisplayName: string, displayName: string) => {
    setSelectedStaff({ emailOrDisplayName, displayName });
    if (Platform.OS === 'ios') {
      // Wait for iOS slide modal onDismiss before presenting the confirmation modal
      // so two native UIModalPresentationControllers never overlap.
      pendingAssignConfirmAfterPickerRef.current = true;
      setActiveModal(null);
    } else {
      setActiveModal('assignConfirm');
    }
  };

  const handleStaffPickerDismiss = () => {
    if (pendingAssignConfirmAfterPickerRef.current) {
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
      setActiveModal(null);
      if (onApproveSuccess) {
        const updated: PetRequest = {
          ...request,
          status: 'ASSIGNED',
          worker_id: workerId,
          worker_name: workerName,
          assigned_sitter_id: workerId,
          assigned_sitter: workerName,
        };
        onApproveSuccess(updated);
      }
    } catch (error: any) {
      setActiveModal(null);
      const msg = error.message || '';
      if (msg.toLowerCase().includes('unauthorized') || msg.toLowerCase().includes('expired')) {
        await logout();
      } else {
        setMutationError(msg || 'An error occurred during staff assignment.');
      }
    } finally {
      mutationLockRef.current = false;
      setIsMutating(false);
      setSelectedStaff(null);
    }
  };

  const canApproveCard = canManage && canOfferApproval(request);
  const quoteStage = evaluateQuoteStage(request);
  const isApproved = request.status === 'APPROVED';
  const isAssigned = ['ASSIGNED', 'SCHEDULED', 'JOB_CREATED'].includes(request.status);
  const petDisplay = formatBookingPetDisplay(request);
  const windowDisplay = formatBookingWindow(request);
  const hasExplicitWindow = windowDisplay !== 'Schedule not specified';
  const visitOutcomeSummary = summarizeAuthoritativeVisitOutcomes(request);
  const savedCompletionNotes = canManage
    ? (request.job_completion_summary?.jobs || [])
        .filter((j) => typeof j?.visit_notes === 'string' && j.visit_notes.trim().length > 0)
        .map((j, idx) => ({
          key: j.job_id || String(idx),
          date: j.occurrence_date,
          note: j.visit_notes!.trim(),
        }))
    : [];

  return (
    <View style={styles.cardWrapper}>
      <TouchableOpacity
        style={styles.card}
        onPress={isDetailView ? undefined : handlePressCard}
        disabled={isDetailView}
        activeOpacity={isDetailView ? 1 : 0.7}
        accessibilityRole={isDetailView ? undefined : 'button'}
        accessibilityLabel={isDetailView ? undefined : `Care request for ${petDisplay} by ${request.client_name || 'client'}, status ${request.status}`}
        accessibilityState={isDetailView ? undefined : { expanded: expanded }}
      >
        <View style={styles.header}>
          <View style={styles.headerLeft}>
            <Text style={styles.clientName}>{request.client_name}</Text>
            <Text style={styles.petText}>🐾 {petDisplay}</Text>
          </View>
          <StatusBadge status={request.status} request={request} />
        </View>
        {visitOutcomeSummary.isMixedOutcome && visitOutcomeSummary.label ? (
          <View style={styles.mixedOutcomeBanner} testID="card-mixed-outcome-summary">
            <Text style={styles.mixedOutcomeTitle}>{visitOutcomeSummary.label}</Text>
            {visitOutcomeSummary.detail ? (
              <Text style={styles.mixedOutcomeDetail}>{visitOutcomeSummary.detail}</Text>
            ) : null}
          </View>
        ) : null}

        <View style={styles.details}>
          <View style={styles.row}>
            <Text style={styles.label}>Service:</Text>
            <Text style={styles.value}>{getServiceTypeLabel(request.service_type)}</Text>
          </View>
          <View style={styles.row}>
            <Text style={styles.label}>Dates:</Text>
            <Text style={styles.value}>
              {formatDateRange(request.selected_dates)}
            </Text>
          </View>
          {hasExplicitWindow ? (
            <View style={styles.row}>
              <Text style={styles.label}>Window:</Text>
              <Text style={styles.value}>{windowDisplay}</Text>
            </View>
          ) : null}
          {(request.worker_name || request.assigned_sitter) ? (
            <View style={styles.row}>
              <Text style={styles.label}>Staff:</Text>
              <Text style={styles.value}>👤 {request.worker_name || request.assigned_sitter}</Text>
            </View>
          ) : null}
          {canManage && quoteStage.label ? (
            <View style={styles.row}>
              <Text style={styles.label}>Quote:</Text>
              <Text style={styles.value}>{quoteStage.label}</Text>
            </View>
          ) : null}
        </View>

        {expanded && (
          <View style={styles.expandedContent}>
            {request.special_instructions ? (
              <View style={styles.instructionsContainer}>
                <Text style={styles.instructionLabel}>Special Instructions:</Text>
                <Text style={styles.instructionText}>{request.special_instructions}</Text>
              </View>
            ) : (
              <Text style={styles.noInstructions}>No special instructions provided.</Text>
            )}

            {hasExplicitWindow && (
              <View style={styles.metaRow}>
                <Text style={styles.metaLabel}>Preferred Timeframe:</Text>
                <Text style={styles.metaValue}>{windowDisplay}</Text>
              </View>
            )}

            {request.preferred_sitter && (
              <View style={styles.metaRow}>
                <Text style={styles.metaLabel}>Preferred Sitter:</Text>
                <Text style={styles.metaValue}>{request.preferred_sitter}</Text>
              </View>
            )}

            {canManage && (savedCompletionNotes.length > 0 || request.visit_notes) && (
              <View style={styles.instructionsContainer}>
                <Text style={styles.instructionLabel}>Completion Notes:</Text>
                {savedCompletionNotes.length > 0 ? (
                  savedCompletionNotes.map((entry) => (
                    <Text key={entry.key} style={styles.instructionText}>
                      {entry.date ? `${entry.date}: ` : ''}{entry.note}
                    </Text>
                  ))
                ) : (
                  <Text style={styles.instructionText}>{request.visit_notes}</Text>
                )}
              </View>
            )}

            {mutationError && (
              <View style={styles.errorContainer}>
                <Text style={styles.errorText}>⚠️ {mutationError}</Text>
              </View>
            )}

            {canApproveCard && (
              <TouchableOpacity
                style={styles.approveBtn}
                onPress={() => setActiveModal('approve')}
                disabled={isMutating}
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Approve Booking"
                accessibilityState={{ disabled: isMutating, busy: isMutating }}
              >
                <Text style={styles.approveBtnText}>Approve Booking</Text>
              </TouchableOpacity>
            )}

            {isApproved && canManage && (
              <TouchableOpacity
                style={styles.assignBtn}
                onPress={handleAssignPress}
                disabled={isMutating}
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Assign Staff"
                accessibilityState={{ disabled: isMutating, busy: isMutating }}
              >
                <Text style={styles.assignBtnText}>Assign Staff</Text>
              </TouchableOpacity>
            )}

            {isAssigned && canManage && (
              <TouchableOpacity
                style={styles.changeBtn}
                onPress={handleAssignPress}
                disabled={isMutating}
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Change Staff"
                accessibilityState={{ disabled: isMutating, busy: isMutating }}
              >
                <Text style={styles.changeBtnText}>Change Staff</Text>
              </TouchableOpacity>
            )}
          </View>
        )}

        {!isDetailView && (
          <Text style={styles.tapPrompt}>
            {expanded ? 'Tap to collapse' : 'Tap to expand details'}
          </Text>
        )}
      </TouchableOpacity>

      {canManage && (expanded || activeModal !== null) && (
        <>
          <StaffPickerSheet
            visible={activeModal === 'staffPicker'}
            onClose={() => {
              pendingAssignConfirmAfterPickerRef.current = false;
              setActiveModal(null);
            }}
            onDismiss={handleStaffPickerDismiss}
            onSelect={handleSelectStaff}
            currentStaffId={request.worker_id || request.assigned_sitter_id || null}
            staff={staffList}
            isLoading={isStaffLoading}
            error={staffError}
            onRefresh={refreshStaff}
          />

          <ConfirmationModal
            visible={activeModal === 'approve' || activeModal === 'assignConfirm'}
            title={
              activeModal === 'assignConfirm'
                ? (request.worker_id ? 'Change Staff Assignment?' : 'Assign Staff Member?')
                : 'Approve Pet Booking?'
            }
            message={
              activeModal === 'assignConfirm'
                ? `Submit assignment of ${selectedStaff?.displayName || 'the selected staff member'} for ${bookingPetLabel(request)}? If accepted by the server, calendar updates and staff notifications may follow.`
                : approvalConfirmation(request)
            }
            onConfirm={activeModal === 'assignConfirm' ? handleConfirmAssignment : handleApprove}
            onCancel={() => {
              if (!mutationLockRef.current) {
                setActiveModal(null);
                if (activeModal === 'assignConfirm') setSelectedStaff(null);
              }
            }}
            isLoading={isMutating}
          />
        </>
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  cardWrapper: {
    marginBottom: 12,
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
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 12,
  },
  headerLeft: {
    flex: 1,
  },
  mixedOutcomeBanner: {
    backgroundColor: COLORS.warning + '18',
    borderColor: COLORS.warning,
    borderWidth: 1,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    marginBottom: 10,
  },
  mixedOutcomeTitle: {
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.warning,
  },
  mixedOutcomeDetail: {
    fontSize: 11,
    color: COLORS.textMuted,
    marginTop: 2,
  },
  clientName: {
    fontSize: 16,
    fontWeight: '800',
    color: COLORS.text,
  },
  petText: {
    fontSize: 13,
    color: COLORS.primary,
    fontWeight: '700',
    marginTop: 2,
  },
  details: {
    borderTopWidth: 1,
    borderTopColor: COLORS.borderSoft,
    paddingTop: 12,
    gap: 6,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  label: {
    fontSize: 13,
    fontWeight: '700',
    color: COLORS.textMuted,
    width: 65,
  },
  value: {
    fontSize: 13,
    color: COLORS.text,
    fontWeight: '600',
    flex: 1,
  },
  expandedContent: {
    marginTop: 12,
    paddingTop: 12,
    borderTopWidth: 1,
    borderTopColor: COLORS.borderSoft,
  },
  instructionsContainer: {
    backgroundColor: COLORS.background,
    padding: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: COLORS.border,
    marginBottom: 12,
  },
  instructionLabel: {
    fontSize: 12,
    fontWeight: '800',
    color: COLORS.text,
    marginBottom: 4,
  },
  instructionText: {
    fontSize: 13,
    color: COLORS.text,
    lineHeight: 18,
    fontWeight: '500',
  },
  noInstructions: {
    fontSize: 13,
    color: COLORS.textMuted,
    fontStyle: 'italic',
    marginBottom: 12,
  },
  metaRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 6,
  },
  metaLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: COLORS.textMuted,
  },
  metaValue: {
    fontSize: 12,
    color: COLORS.text,
    fontWeight: '600',
  },
  errorContainer: {
    backgroundColor: '#fff1f2',
    borderWidth: 1,
    borderColor: '#fecdd3',
    borderRadius: 8,
    padding: 12,
    marginBottom: 12,
  },
  errorText: {
    color: COLORS.danger,
    fontSize: 13,
    fontWeight: '600',
  },
  approveBtn: {
    backgroundColor: COLORS.success,
    borderRadius: 8,
    paddingVertical: 12,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 8,
    shadowColor: COLORS.success,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.15,
    shadowRadius: 8,
    elevation: 2,
  },
  approveBtnText: {
    color: COLORS.white,
    fontSize: 15,
    fontWeight: '700',
  },
  assignBtn: {
    backgroundColor: COLORS.primary,
    borderRadius: 8,
    paddingVertical: 12,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 8,
    shadowColor: COLORS.primary,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.15,
    shadowRadius: 8,
    elevation: 2,
  },
  assignBtnText: {
    color: COLORS.white,
    fontSize: 15,
    fontWeight: '700',
  },
  changeBtn: {
    backgroundColor: COLORS.info,
    borderRadius: 8,
    paddingVertical: 12,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 8,
    shadowColor: COLORS.info,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.15,
    shadowRadius: 8,
    elevation: 2,
  },
  changeBtnText: {
    color: COLORS.white,
    fontSize: 15,
    fontWeight: '700',
  },
  tapPrompt: {
    fontSize: 10,
    color: COLORS.textMuted,
    fontWeight: '600',
    textAlign: 'center',
    marginTop: 10,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },
});
