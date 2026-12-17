import React from 'react';
import { Alert, AppState, AppStateStatus, Platform } from 'react-native';
import { act, fireEvent, render, waitFor } from '@testing-library/react-native';

const mockReview = jest.fn();
const mockRead = jest.fn();
const mockStart = jest.fn();
const mockComplete = jest.fn();
const mockAssign = jest.fn();
const mockDecide = jest.fn();
const mockLogout = jest.fn();
let mockRole: string | null = 'owner';

let modalMounts = 0;
let modalUnmounts = 0;
let lastConfirmDismiss: (() => void) | undefined;
let staffPickerDismiss: (() => void) | undefined;
let staffPickerSelect: ((id: string, name: string) => void) | undefined;

jest.mock('../src/api/client', () => ({
  reviewRequest: (...a: any[]) => mockReview(...a),
  getAdminRequest: (...a: any[]) => mockRead(...a),
  startJob: (...a: any[]) => mockStart(...a),
  completeJob: (...a: any[]) => mockComplete(...a),
  assignWorker: (...a: any[]) => mockAssign(...a),
  processCancellationDecision: (...a: any[]) => mockDecide(...a),
}));

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({ role: mockRole, logout: mockLogout }),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));

jest.mock('../src/components/StatusBadge', () => ({ StatusBadge: () => null }));
jest.mock('../src/components/ContentContainer', () => ({ ContentContainer: ({ children }: any) => children }));
jest.mock('../src/components/AdminQuoteEditor', () => ({
  AdminQuoteEditor: () => null,
  mergeQuoteRefresh: (p: any) => p,
}));

jest.mock('../src/components/StaffPickerSheet', () => ({
  StaffPickerSheet: ({ visible, onDismiss, onSelect }: any) => {
    staffPickerDismiss = onDismiss;
    staffPickerSelect = onSelect;
    const { Text } = require('react-native');
    return visible ? <Text testID="staff-picker-open">Picker Open</Text> : null;
  },
}));

jest.mock('../src/components/ConfirmationModal', () => {
  const ReactLocal = require('react');
  const { Text, TouchableOpacity } = require('react-native');
  return {
    ConfirmationModal: ({ visible, title, message, onConfirm, onCancel, onDismiss }: any) => {
      lastConfirmDismiss = onDismiss;
      ReactLocal.useEffect(() => {
        modalMounts += 1;
        return () => { modalUnmounts += 1; };
      }, []);
      return visible ? (
        <>
          <Text>{message}</Text>
          <TouchableOpacity onPress={onConfirm}>
            <Text testID="confirm-open">{`Confirm ${title}`}</Text>
          </TouchableOpacity>
          <TouchableOpacity onPress={onCancel}>
            <Text>{`Cancel ${title}`}</Text>
          </TouchableOpacity>
        </>
      ) : null;
    },
  };
});

import { CancellationDecisionPanel } from '../src/components/CancellationDecisionPanel';
import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';

beforeEach(() => {
  jest.clearAllMocks();
  mockRole = 'owner';
  modalMounts = 0;
  modalUnmounts = 0;
  lastConfirmDismiss = undefined;
  staffPickerDismiss = undefined;
  staffPickerSelect = undefined;
  mockReview.mockResolvedValue({});
  mockAssign.mockResolvedValue({});
  mockComplete.mockResolvedValue({});
  mockDecide.mockResolvedValue({ message: 'Denied.', new_status: 'ASSIGNED' });
});

describe('AG-1 deterministic modal and AppState lifecycle', () => {
  it('keeps CancellationDecisionPanel ConfirmationModal mounted across ready -> decided on Deny', async () => {
    const pendingReq = {
      request_id: 'req-1',
      client_id: 'client-1',
      status: 'CANCELLATION_REQUESTED',
      cancellation_request_id: 'cycle-1',
      cancellation_prior_status: 'ASSIGNED',
      cancellation_reason: 'Changed plans',
      cancellation_requested_at: '2026-12-16T10:00:00Z',
      sync_failures: [],
    };
    const restoredReq = { ...pendingReq, status: 'ASSIGNED' };
    mockRead
      .mockResolvedValueOnce(pendingReq)
      .mockResolvedValueOnce(pendingReq)
      .mockResolvedValueOnce(restoredReq);

    const Harness = () => {
      const [req, setReq] = React.useState(pendingReq);
      return (
        <CancellationDecisionPanel
          request={req}
          role="owner"
          onAuthoritativeRequest={setReq}
        />
      );
    };

    const view = await render(<Harness />);
    await fireEvent.press(await view.findByLabelText('Deny Cancellation'));
    await fireEvent.press(view.getByText('Confirm Deny cancellation?'));
    await waitFor(() => expect(view.getByText(/The booking is back to Assigned/)).toBeTruthy());

    expect(modalMounts).toBe(1);
    expect(modalUnmounts).toBe(0);
    expect(mockDecide).toHaveBeenCalledTimes(1);
    await view.unmount();
    expect(modalUnmounts).toBe(1);
  });

  it('sequences StaffPickerSheet -> Assign Confirm deterministically via onDismiss on iOS with zero overlap', async () => {
    const originalOS = Platform.OS;
    Object.defineProperty(Platform, 'OS', { value: 'ios', configurable: true });
    try {
      const req = {
        request_id: 'req-assign',
        client_id: 'client-1',
        status: 'APPROVED',
        job_id: 'job-1',
        service_type: 'WALK_20MIN',
        selected_dates: ['2026-12-20'],
        pet_names: ['Bella'],
      };
      const view = await render(
        <RequestDetailScreen route={{ params: { request: req } }} navigation={{ goBack: jest.fn(), canGoBack: () => true }} />,
      );

      await fireEvent.press(view.getByText('Assign Staff'));
      expect(view.getByTestId('staff-picker-open')).toBeTruthy();
      expect(view.queryByTestId('confirm-open')).toBeNull();

      await act(async () => { staffPickerSelect?.('staff@example.test', 'Alex'); });
      expect(view.queryByTestId('staff-picker-open')).toBeNull();
      expect(view.queryByTestId('confirm-open')).toBeNull();

      await act(async () => { staffPickerDismiss?.(); });
      expect(view.getByTestId('confirm-open')).toBeTruthy();

      await fireEvent.press(view.getByTestId('confirm-open'));
      await waitFor(() => expect(mockAssign).toHaveBeenCalledTimes(1));
      await view.unmount();
    } finally {
      Object.defineProperty(Platform, 'OS', { value: originalOS, configurable: true });
    }
  });

  it('prevents duplicate Approve submission on rapid double-press', async () => {
    let resolveReview!: () => void;
    mockReview.mockReturnValue(new Promise<void>(r => { resolveReview = r; }));
    const req = {
      request_id: 'req-approve',
      client_id: 'client-1',
      status: 'PENDING_REVIEW',
      service_type: 'WALK_20MIN',
      selected_dates: ['2026-12-20'],
      pet_names: ['Bella'],
    };
    const view = await render(
      <RequestDetailScreen route={{ params: { request: req } }} navigation={{ goBack: jest.fn(), canGoBack: () => true }} />,
    );

    await fireEvent.press(view.getByText('Approve Booking'));
    const confirmBtn = view.getByText('Confirm Approve Pet Booking?');
    await act(async () => {
      fireEvent.press(confirmBtn);
      fireEvent.press(confirmBtn);
    });
    expect(mockReview).toHaveBeenCalledTimes(1);

    await act(async () => { resolveReview(); });
    await waitFor(() => expect(view.getByText('Assign Staff')).toBeTruthy());
    await view.unmount();
  });

  it('navigates back deterministically after Complete Visit modal dismisses on iOS', async () => {
    const originalOS = Platform.OS;
    Object.defineProperty(Platform, 'OS', { value: 'ios', configurable: true });
    const alertSpy = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
    const goBack = jest.fn();

    try {
      const req = {
        request_id: 'req-complete',
        client_id: 'client-1',
        status: 'ASSIGNED',
        job_ids: ['job-1'],
        service_type: 'WALK_20MIN',
        selected_dates: ['2026-12-20'],
        pet_names: ['Bella'],
      };
      const occ = {
        job_id: 'job-1',
        request_id: 'req-complete',
        occurrence_date: '2026-12-20',
        occurrence_window: 'MIDDAY',
        status: 'ASSIGNED',
        started_at: '2026-12-20T15:00:00Z',
      };
      const view = await render(
        <RequestDetailScreen
          route={{ params: { request: req, occurrence: occ, jobId: 'job-1' } }}
          navigation={{ goBack, canGoBack: () => true }}
        />,
      );

      await fireEvent.press(view.getByText('Complete Visit'));
      await fireEvent.press(view.getByText('Confirm Mark Visit Completed?'));
      await waitFor(() => expect(mockComplete).toHaveBeenCalledTimes(1));

      // On iOS, navigation waits deterministically for modal onDismiss rather than racing mid-dismissal
      expect(goBack).not.toHaveBeenCalled();
      await act(async () => { lastConfirmDismiss?.(); });
      expect(goBack).toHaveBeenCalledTimes(1);
      expect(alertSpy).toHaveBeenCalledWith('Success', 'Visit marked as completed ✓');
      await view.unmount();
    } finally {
      alertSpy.mockRestore();
      Object.defineProperty(Platform, 'OS', { value: originalOS, configurable: true });
    }
  });

  it('foreground resume triggers read-only refresh without repeating any mutation', async () => {
    let appStateHandler: ((state: AppStateStatus) => void) | null = null;
    const addListenerSpy = jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, handler) => {
      appStateHandler = handler as (state: AppStateStatus) => void;
      return { remove: jest.fn() } as any;
    });

    try {
      const req = {
        request_id: 'req-bg',
        client_id: 'client-1',
        status: 'ASSIGNED',
        job_ids: ['job-1'],
        service_type: 'WALK_20MIN',
        selected_dates: ['2026-12-20'],
        pet_names: ['Bella'],
      };
      const occ = {
        job_id: 'job-1',
        request_id: 'req-bg',
        occurrence_date: '2026-12-20',
        occurrence_window: 'MIDDAY',
        status: 'ASSIGNED',
      };
      mockRead.mockResolvedValue({ ...req, job_completion_summary: { jobs: [occ] } });

      const view = await render(
        <RequestDetailScreen route={{ params: { request: req } }} navigation={{ goBack: jest.fn(), canGoBack: () => true }} />,
      );

      // Load visits once so visitsLoaded = true
      await fireEvent.press(view.getByText('Load / refresh visits'));
      await waitFor(() => expect(mockRead).toHaveBeenCalledTimes(1));

      // Simulate device lock/unlock: background -> active
      await act(async () => { appStateHandler?.('background'); });
      await act(async () => { appStateHandler?.('active'); });

      await waitFor(() => expect(mockRead).toHaveBeenCalledTimes(2));
      expect(mockReview).not.toHaveBeenCalled();
      expect(mockStart).not.toHaveBeenCalled();
      expect(mockComplete).not.toHaveBeenCalled();
      expect(mockAssign).not.toHaveBeenCalled();
      expect(mockDecide).not.toHaveBeenCalled();
      await view.unmount();
    } finally {
      addListenerSpy.mockRestore();
    }
  });
});
