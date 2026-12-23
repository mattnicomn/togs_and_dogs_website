import React from 'react';
import { fireEvent, render, waitFor } from '@testing-library/react-native';

const mockGetAdminRequest = jest.fn();
const mockStartJob = jest.fn();
const mockCompleteJob = jest.fn();
const mockReviewRequest = jest.fn();
const mockProcessCancellationDecision = jest.fn();
const mockLogout = jest.fn();
let mockRole: string | null = 'owner';
let mockUser: string | null = 'owner@example.test';

jest.mock('@react-navigation/native', () => {
  const ReactLocal = require('react');
  return {
    useNavigation: () => ({ navigate: jest.fn(), goBack: jest.fn(), canGoBack: () => true }),
    useFocusEffect: (cb: any) => ReactLocal.useEffect(() => cb(), [cb]),
  };
});

jest.mock('react-native-safe-area-context', () => {
  const ReactLocal = require('react');
  const { View } = require('react-native');
  return {
    SafeAreaView: ({ children, ...props }: any) => ReactLocal.createElement(View, props, children),
    useSafeAreaInsets: () => ({ top: 0, right: 0, bottom: 0, left: 0 }),
  };
});

jest.mock('../src/api/client', () => ({
  getAdminRequest: (...args: any[]) => mockGetAdminRequest(...args),
  startJob: (...args: any[]) => mockStartJob(...args),
  completeJob: (...args: any[]) => mockCompleteJob(...args),
  reviewRequest: (...args: any[]) => mockReviewRequest(...args),
  processCancellationDecision: (...args: any[]) => mockProcessCancellationDecision(...args),
  assignWorker: jest.fn(),
}));

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({
    user: mockUser,
    role: mockRole,
    isAuthenticated: Boolean(mockRole && mockUser !== null),
    logout: mockLogout,
  }),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));

jest.mock('../src/components/AdminQuoteEditor', () => ({
  AdminQuoteEditor: () => null,
  mergeQuoteRefresh: (prev: any) => prev,
}));
jest.mock('../src/components/StaffPickerSheet', () => ({ StaffPickerSheet: () => null }));
jest.mock('../src/components/ContentContainer', () => ({ ContentContainer: ({ children }: any) => children }));

import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';
import { summarizeAuthoritativeVisitOutcomes } from '../src/utils/visitHistorySummary';

const makeMultiVisitAssigned = (overrides: any = {}) => ({
  request_id: 'req-ag4a-1',
  client_id: 'client-ag4a-1',
  client_name: 'Pat Example',
  pet_names: 'Rex',
  service_type: 'WALK_20MIN',
  selected_dates: ['2026-12-17', '2026-12-18'],
  visit_windows: ['MIDDAY'],
  status: 'ASSIGNED',
  worker_id: 'sam@example.test',
  worker_name: 'Sam Mock',
  job_ids: ['job-dec-17', 'job-dec-18'],
  ...overrides,
});

describe('AG-4A exact visit selection, auto-hydration, and mixed-outcome history', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockRole = 'owner';
    mockUser = 'owner@example.test';
    mockStartJob.mockResolvedValue({ started_at: '2026-12-17T16:00:00Z', status: 'ASSIGNED' });
    mockCompleteJob.mockResolvedValue({ status: 'COMPLETED' });
  });

  it('automatically hydrates missing occurrence details on mount, shows a neutral selection prompt instead of a false exact-visit warning, and never selects a visit arbitrarily', async () => {
    const hydrated = makeMultiVisitAssigned({
      job_completion_summary: {
        total: 2,
        completed: 0,
        jobs: [
          {
            job_id: 'job-dec-17',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-17',
            occurrence_window: 'MIDDAY',
            occurrence_index: 1,
            worker_id: 'sam@example.test',
            worker_name: 'Sam Mock',
            status: 'ASSIGNED',
          },
          {
            job_id: 'job-dec-18',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-18',
            occurrence_window: 'MIDDAY',
            occurrence_index: 2,
            worker_id: 'sam@example.test',
            worker_name: 'Sam Mock',
            status: 'ASSIGNED',
          },
        ],
      },
    });
    mockGetAdminRequest.mockResolvedValueOnce(hydrated);

    // Open with list-level parent record lacking job_completion_summary
    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: makeMultiVisitAssigned() } }}
        navigation={{ goBack: jest.fn(), canGoBack: () => true }}
      />,
    );

    await waitFor(() => expect(mockGetAdminRequest).toHaveBeenCalledWith('req-ag4a-1', 'client-ag4a-1'));
    expect(await view.findByText(/^Visit 1: 2026-12-17/)).toBeTruthy();
    expect(view.getByText(/^Visit 2: 2026-12-18/)).toBeTruthy();

    // No false exact-visit error on a valid hydrated multi-visit summary
    expect(view.queryByText(/An exact visit could not be identified safely/i)).toBeNull();
    // Neutral selection prompt is shown, and no visit is selected arbitrarily
    expect(view.getByTestId('visit-selection-prompt')).toBeTruthy();
    expect(view.queryByText(/^Selected visit:/)).toBeNull();
    expect(view.queryByText('Start Visit')).toBeNull();
    expect(view.queryByText('Complete Visit')).toBeNull();

    // Selecting Visit 2 explicitly unlocks Start Visit only for Visit 2
    await fireEvent.press(view.getByText(/^Visit 2: 2026-12-18/));
    expect(view.getByText(/Selected visit: 2026-12-18/)).toBeTruthy();
    expect(view.queryByTestId('visit-selection-prompt')).toBeNull();
    expect(view.getByText('Start Visit')).toBeTruthy();
  });

  it('clears false exact-visit warning after a cancellation denial restores a valid multi-visit ASSIGNED booking', async () => {
    const cycleId = 'cyc-ag4a-deny-1';
    const pendingCancel = makeMultiVisitAssigned({
      status: 'CANCELLATION_REQUESTED',
      cancellation_request_id: cycleId,
      cancellation_prior_status: 'ASSIGNED',
      cancellation_requested_at: '2026-12-16T15:00:00Z',
      cancellation_reason: 'Schedule question',
      job_completion_summary: {
        total: 2,
        completed: 0,
        jobs: [
          {
            job_id: 'job-dec-17',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-17',
            occurrence_window: 'MIDDAY',
            occurrence_index: 1,
            worker_name: 'Sam Mock',
            status: 'ASSIGNED',
          },
          {
            job_id: 'job-dec-18',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-18',
            occurrence_window: 'MIDDAY',
            occurrence_index: 2,
            worker_name: 'Sam Mock',
            status: 'ASSIGNED',
          },
        ],
      },
    });
    const afterDeny = {
      ...pendingCancel,
      status: 'ASSIGNED',
      cancellation_denied: true,
    };

    mockGetAdminRequest
      .mockResolvedValueOnce(pendingCancel) // CancellationDecisionPanel initial read
      .mockResolvedValueOnce(pendingCancel) // pre-submit verification read
      .mockResolvedValueOnce(afterDeny); // post-DENY reconciliation read
    mockProcessCancellationDecision.mockResolvedValueOnce({
      message: 'Cancellation denied',
      new_status: 'ASSIGNED',
    });

    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: { ...pendingCancel, job_completion_summary: undefined } } }}
        navigation={{ goBack: jest.fn(), canGoBack: () => true }}
      />,
    );

    const denyBtn = await view.findByText('Deny Cancellation');
    await fireEvent.press(denyBtn);
    await fireEvent.press(await view.findByText('Confirm'));

    await waitFor(() =>
      expect(mockProcessCancellationDecision).toHaveBeenCalledWith(
        'req-ag4a-1',
        'client-ag4a-1',
        'DENY',
        '',
        cycleId,
      ),
    );

    // Booking returns to ASSIGNED with two valid visits and neutral selection prompt — NO false exact-visit warning!
    await waitFor(() => expect(view.getByTestId('visit-selection-prompt')).toBeTruthy());
    expect(view.queryByText(/An exact visit could not be identified safely/i)).toBeNull();
    expect(view.queryByText('Start Visit')).toBeNull();
  });

  it('presents mixed-outcome summary ("Partially Completed — Remaining Visit Cancelled") with individual dates, windows, staff, outcomes, and role-gated notes, and never infers outcomes from parent status alone', async () => {
    // Parent status alone without verified children must NEVER fabricate completion/cancellation outcomes
    expect(
      summarizeAuthoritativeVisitOutcomes(
        makeMultiVisitAssigned({ status: 'CANCELLED', completed_count: 1 }),
      ).isVerified,
    ).toBe(false);

    const mixedHistory = makeMultiVisitAssigned({
      status: 'CANCELLED',
      completed_count: 1,
      job_completion_summary: {
        total: 2,
        completed: 1,
        jobs: [
          {
            job_id: 'job-dec-17',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-17',
            occurrence_window: 'MIDDAY',
            occurrence_index: 1,
            worker_id: 'sam@example.test',
            worker_name: 'Sam Mock',
            status: 'COMPLETED',
            completed_at: '2026-12-17T16:15:00Z',
            completed_by: 'sam@example.test',
            visit_notes: 'Dec 17 walk completed; paws wiped clean.',
          },
          {
            job_id: 'job-dec-18',
            request_id: 'req-ag4a-1',
            occurrence_date: '2026-12-18',
            occurrence_window: 'MIDDAY',
            occurrence_index: 2,
            worker_id: 'sam@example.test',
            worker_name: 'Sam Mock',
            status: 'CANCELLED',
          },
        ],
      },
    });

    mockGetAdminRequest.mockResolvedValueOnce(mixedHistory);

    const ownerView = await render(
      <RequestDetailScreen
        route={{ params: { request: { ...mixedHistory, job_completion_summary: undefined } } }}
        navigation={{ goBack: jest.fn(), canGoBack: () => true }}
      />,
    );

    expect(await ownerView.findByText('Partially Completed — Remaining Visit Cancelled')).toBeTruthy();
    expect(ownerView.getByText('1 of 2 visits completed · 1 cancelled')).toBeTruthy();
    expect(ownerView.getByText(/Visit 1: 2026-12-17 · Mid-day \(10:30 AM–3:30 PM\) · COMPLETED/)).toBeTruthy();
    expect(ownerView.getByText(/Outcome: Completed · Staff: Sam Mock/)).toBeTruthy();
    expect(ownerView.getByText(/Visit 2: 2026-12-18 · Mid-day \(10:30 AM–3:30 PM\) · CANCELLED/)).toBeTruthy();
    expect(ownerView.getByText(/Outcome: Cancelled · Staff: Sam Mock/)).toBeTruthy();
    expect(ownerView.getAllByText(/Dec 17 walk completed; paws wiped clean\./).length).toBeGreaterThanOrEqual(1);

    // Genuinely read-only verified history shows zero execution warnings and zero selection prompt
    expect(ownerView.queryByText(/An exact visit could not be identified safely/i)).toBeNull();
    expect(ownerView.queryByTestId('visit-selection-prompt')).toBeNull();
    expect(ownerView.queryByTestId('history-verification-warning')).toBeNull();
    expect(ownerView.queryByText('Start Visit')).toBeNull();
    expect(ownerView.queryByText('Complete Visit')).toBeNull();
    await ownerView.unmount();

    // Unverified historical multi-visit booking surfaces a history verification warning (no execution controls)
    mockGetAdminRequest.mockRejectedValueOnce(new Error('Network unavailable'));
    const failedHistoryView = await render(
      <RequestDetailScreen
        route={{ params: { request: { ...mixedHistory, job_completion_summary: undefined } } }}
        navigation={{ goBack: jest.fn(), canGoBack: () => true }}
      />,
    );
    expect(await failedHistoryView.findByTestId('history-verification-warning')).toBeTruthy();
    expect(failedHistoryView.queryByText('Start Visit')).toBeNull();
    expect(failedHistoryView.queryByText('Complete Visit')).toBeNull();
  });
});
