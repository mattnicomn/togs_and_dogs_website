import React from 'react';
import { fireEvent, render, waitFor, within } from '@testing-library/react-native';
import b3Fixtures from '../../shared/fixtures/b3-visit-reads.json';

let mockContractFlag = false;
let mockRole: string | null = 'owner';
let mockUser: string | null = 'owner@example.test';
const mockNavigate = jest.fn();
const mockSetParams = jest.fn();
const mockLogout = jest.fn();

const mockGetAdminRequests = jest.fn();
const mockGetAdminRequest = jest.fn();
const mockGetAdminVisitCounts = jest.fn();
const mockGetAdminVisitQueue = jest.fn();
const mockGetAdminCancellationRequests = jest.fn();
const mockGetStaffVisitSchedule = jest.fn();
const mockGetClientQuote = jest.fn();
const mockGetClientBookingVisits = jest.fn();
const mockStartJob = jest.fn();
const mockCompleteJob = jest.fn();

jest.mock('../src/config/featureFlags', () => {
  const actual = jest.requireActual('../src/config/featureFlags');
  return {
    ...actual,
    isVisitReadContractEnabled: () => mockContractFlag,
  };
});

jest.mock('@react-navigation/native', () => {
  const ReactLocal = require('react');
  return {
    useNavigation: () => ({
      navigate: mockNavigate,
      setParams: mockSetParams,
      goBack: jest.fn(),
      canGoBack: () => true,
    }),
    useFocusEffect: (cb: () => void | (() => void)) => {
      ReactLocal.useEffect(() => {
        const cleanup = cb();
        return typeof cleanup === 'function' ? cleanup : undefined;
      }, [cb]);
    },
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

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({
    user: mockUser,
    role: mockRole,
    isAuthenticated: Boolean(mockRole && mockUser !== null),
    isLoading: false,
    logout: mockLogout,
  }),
}));

jest.mock('../src/api/client', () => ({
  getAdminRequests: (...args: any[]) => mockGetAdminRequests(...args),
  getAdminRequest: (...args: any[]) => mockGetAdminRequest(...args),
  getAdminVisitCounts: (...args: any[]) => mockGetAdminVisitCounts(...args),
  getAdminVisitQueue: (...args: any[]) => mockGetAdminVisitQueue(...args),
  getAdminCancellationRequests: (...args: any[]) => mockGetAdminCancellationRequests(...args),
  getStaffVisitSchedule: (...args: any[]) => mockGetStaffVisitSchedule(...args),
  getClientQuote: (...args: any[]) => mockGetClientQuote(...args),
  getClientBookingVisits: (...args: any[]) => mockGetClientBookingVisits(...args),
  acceptClientQuote: jest.fn(),
  declineClientQuote: jest.fn(),
  startJob: (...args: any[]) => mockStartJob(...args),
  completeJob: (...args: any[]) => mockCompleteJob(...args),
  reviewRequest: jest.fn(),
  assignWorker: jest.fn(),
  processCancellationDecision: jest.fn(),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));
jest.mock('../src/components/AdminQuoteEditor', () => ({
  AdminQuoteEditor: () => null,
  mergeQuoteRefresh: (prev: any) => prev,
}));
jest.mock('../src/components/StaffPickerSheet', () => ({ StaffPickerSheet: () => null }));
jest.mock('../src/components/ContentContainer', () => ({
  ContentContainer: ({ children }: any) => children,
}));

import { DashboardScreen } from '../src/screens/DashboardScreen';
import { ScheduleScreen } from '../src/screens/ScheduleScreen';
import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';
import { ClientRequestDetailScreen } from '../src/screens/ClientRequestDetailScreen';
import { summarizeAuthoritativeVisitOutcomes } from '../src/utils/visitHistorySummary';

describe('AG-4B Mobile live screen integration for PR #114 rev 4 / PR #116 visit contract', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockContractFlag = false;
    mockRole = 'owner';
    mockUser = 'owner@example.test';
    mockGetAdminRequests.mockResolvedValue([]);
  });

  it('preserves legacy behavior and produces zero contract requests when EXPO_PUBLIC_B3_VISIT_READ_CONTRACT is OFF', async () => {
    const dash = await render(<DashboardScreen />);
    await waitFor(() => expect(mockGetAdminRequests).toHaveBeenCalledWith('ALL'));
    expect(dash.queryByTestId('mobile-visit-contract-counts')).toBeNull();
    expect(mockGetAdminVisitCounts).not.toHaveBeenCalled();
    await dash.unmount();

    const sched = await render(<ScheduleScreen />);
    await waitFor(() => expect(mockGetAdminRequests).toHaveBeenCalledTimes(2));
    expect(mockGetAdminVisitQueue).not.toHaveBeenCalled();
    expect(mockGetStaffVisitSchedule).not.toHaveBeenCalled();
    await sched.unmount();

    mockRole = 'client';
    mockUser = 'client@example.test';
    mockGetClientQuote.mockRejectedValueOnce(Object.assign(new Error('Not found'), { status: 404 }));
    const clientDetail = await render(<ClientRequestDetailScreen route={{ params: { requestId: 'req-1' } }} />);
    expect(await clientDetail.findByText('No quote available yet')).toBeTruthy();
    expect(mockGetClientBookingVisits).not.toHaveBeenCalled();
    await clientDetail.unmount();
  });

  it('connects DashboardScreen and owner ScheduleScreen to visit counts, separate cancellation counts, incomplete/unknown states, pagination, and exact-visit RequestDetail navigation', async () => {
    mockContractFlag = true;
    mockGetAdminVisitCounts.mockResolvedValue(b3Fixtures.admin_counts);

    const dash = await render(<DashboardScreen />);
    const countsCard = await dash.findByTestId('mobile-visit-contract-counts');
    expect(within(countsCard).getByLabelText('Assigned Visits: 3')).toBeTruthy();
    expect(within(countsCard).getByLabelText('Overdue Unfinished: 1')).toBeTruthy();
    expect(within(countsCard).getByLabelText('Completed Visits: Unavailable')).toBeTruthy();
    expect(within(countsCard).getByLabelText('Cancellation Requests: 2')).toBeTruthy();
    expect(within(countsCard).getByLabelText('Affected Pending Visits: Unavailable')).toBeTruthy();

    await fireEvent.press(within(countsCard).getByLabelText('Overdue Unfinished: 1'));
    expect(mockNavigate).toHaveBeenCalledWith('Schedule', { initialQueue: 'overdue_in_progress' });
    await dash.unmount();

    mockNavigate.mockClear();
    mockGetAdminVisitQueue.mockImplementation(async ({ queue, cursor }) => {
      if (queue === 'overdue_in_progress') return b3Fixtures.admin_queue_overdue_in_progress;
      if (queue === 'completed') return b3Fixtures.admin_queue_incomplete;
      if (queue === 'assigned' && cursor) {
        return {
          ...b3Fixtures.admin_queue_assigned_page_1,
          next_cursor: null,
          visits: [
            {
              ...b3Fixtures.admin_queue_assigned_page_1.visits[0],
              job_id: 'job-mock-0099',
              pet_names: 'Scout',
              visit_date: '2027-01-23',
            },
          ],
        };
      }
      return b3Fixtures.admin_queue_assigned_page_1;
    });
    mockGetAdminCancellationRequests.mockResolvedValue(b3Fixtures.admin_cancellation_requests);

    const sched = await render(<ScheduleScreen route={{ params: { initialQueue: 'overdue_in_progress' } }} />);
    expect(await sched.findByTestId('mobile-separate-cancel-counts')).toBeTruthy();
    expect(sched.getByText('Cancellation Requests: 2 · Affected Pending Visits: Unavailable')).toBeTruthy();
    expect(await sched.findByTestId('mobile-contract-visit-job-mock-0012')).toBeTruthy();

    // Incomplete range response (READ_LIMIT_REACHED) never renders as empty/zero
    await fireEvent.press(sched.getByRole('tab', { name: /Completed/i }));
    expect(await sched.findByTestId('mobile-visit-incomplete-alert')).toBeTruthy();
    expect(sched.queryByTestId('mobile-visit-empty-zero')).toBeNull();

    // Assigned queue pagination + exact-visit navigation to RequestDetail
    await fireEvent.press(sched.getByRole('tab', { name: /^Assigned/i }));
    expect(await sched.findByTestId('mobile-visit-cancel-pending-job-mock-0002')).toBeTruthy();
    await fireEvent.press(sched.getByText('Load More Visits'));
    expect(await sched.findByTestId('mobile-contract-visit-job-mock-0099')).toBeTruthy();

    await fireEvent.press(sched.getByTestId('mobile-contract-visit-job-mock-0002'));
    expect(mockNavigate).toHaveBeenCalledWith(
      'RequestDetail',
      expect.objectContaining({
        jobId: 'job-mock-0002',
        selectedDate: '2027-01-21',
        occurrence: expect.objectContaining({ job_id: 'job-mock-0002' }),
      }),
    );

    // Cancel Decisions tab navigates to RequestDetail for authoritative cancellation decision
    mockNavigate.mockClear();
    await fireEvent.press(sched.getByRole('tab', { name: /Cancel Decisions/i }));
    const cancelDecisionCard = await sched.findByTestId('mobile-cancel-decision-req-mock-0007');
    expect(within(cancelDecisionCard).getByText('No active visits remain')).toBeTruthy();
    await fireEvent.press(cancelDecisionCard);
    expect(mockNavigate).toHaveBeenCalledWith(
      'RequestDetail',
      expect.objectContaining({
        request: expect.objectContaining({
          request_id: 'req-mock-0007',
          client_id: 'client-mock-03',
          status: 'CANCELLATION_REQUESTED',
        }),
      }),
    );
    await sched.unmount();
  });

  it('connects staff ScheduleScreen to Today (Ongoing + Today + Overdue banner), Overdue, Upcoming, History, note privacy, and server-authoritative RequestDetail action gating', async () => {
    mockContractFlag = true;
    mockRole = 'staff';
    mockUser = 'staff-mock-2@example.test';

    const combinedToday = {
      ...b3Fixtures.staff_today,
      visits: [
        ...b3Fixtures.staff_today_overnight_after_midnight.visits,
        ...b3Fixtures.staff_today.visits,
      ],
    };

    mockGetStaffVisitSchedule.mockImplementation(async ({ scope }) => {
      if (scope === 'today') return combinedToday;
      if (scope === 'overdue') return b3Fixtures.staff_overdue;
      if (scope === 'history') return b3Fixtures.staff_history;
      return { scope: 'upcoming', complete: true, total_in_range: 0, next_cursor: null, visits: [] };
    });

    const sched = await render(<ScheduleScreen />);
    const overdueBanner = await sched.findByTestId('mobile-staff-overdue-banner');
    expect(within(overdueBanner).getByText(/1 overdue started visit awaiting completion/i)).toBeTruthy();
    expect(sched.getByTestId('mobile-staff-ongoing-section')).toBeTruthy();
    expect(sched.getByTestId('mobile-staff-today-section')).toBeTruthy();

    // Tapping blocked pending-cancellation visit routes exact occurrence with contractActions into RequestDetailScreen
    await fireEvent.press(sched.getByTestId('mobile-contract-visit-job-mock-0011'));
    const routedArgs = mockNavigate.mock.calls[0][1];
    expect(routedArgs.jobId).toBe('job-mock-0011');

    // Switch via overdue banner -> Overdue tab
    await fireEvent.press(within(overdueBanner).getByText('View Overdue'));
    expect(await sched.findByTestId('mobile-contract-visit-job-mock-0012')).toBeTruthy();

    // History tab shows own completion note & future-dated cancelled visit
    await fireEvent.press(sched.getByRole('tab', { name: /^History$/i }));
    const histRow = await sched.findByTestId('mobile-contract-visit-job-mock-0031');
    expect(within(histRow).getByText('Mock internal note.')).toBeTruthy();
    expect(sched.getByTestId('mobile-contract-visit-job-mock-0032')).toBeTruthy();
    await sched.unmount();

    // Verify RequestDetailScreen honors server-authoritative start_blocked_reason=VISIT_CANCELLATION_PENDING
    const blockedDetail = await render(
      <RequestDetailScreen
        route={{ params: routedArgs }}
        navigation={{ goBack: jest.fn(), canGoBack: () => true }}
      />,
    );
    expect(blockedDetail.getByTestId('contract-start-blocked-notice')).toBeTruthy();
    expect(blockedDetail.queryByText('Start Visit')).toBeNull();
    expect(blockedDetail.queryByText('Complete Visit')).toBeNull();
    await blockedDetail.unmount();

    // Unrelated staff member must never see internal completion notes
    mockUser = 'other-staff@example.test';
    const otherSched = await render(<ScheduleScreen />);
    await otherSched.findByTestId('mobile-staff-overdue-banner');
    await fireEvent.press(otherSched.getByRole('tab', { name: /^History$/i }));
    await otherSched.findByTestId('mobile-contract-visit-job-mock-0031');
    expect(otherSched.queryByText('Mock internal note.')).toBeNull();
    await otherSched.unmount();
  });

  it('connects customer ClientRequestDetailScreen to client-safe individual visit history (even when no quote exists) and fails closed on incomplete linked-visit summaries', async () => {
    mockContractFlag = true;
    mockRole = 'client';
    mockUser = 'client@example.test';

    // Non-quoted booking (getClientQuote -> 404) still displays full chronological client-safe visit history
    mockGetClientQuote.mockRejectedValueOnce(Object.assign(new Error('Not found'), { status: 404 }));
    mockGetClientBookingVisits.mockResolvedValueOnce({
      ...b3Fixtures.client_booking_visits,
      visits: [
        {
          ...b3Fixtures.client_booking_visits.visits[0],
          visit_notes: 'INTERNAL_SECRET_NOTE',
          worker_id: 'staff-mock-1@example.test',
        },
        b3Fixtures.client_booking_visits.visits[1],
      ],
    });

    const view = await render(<ClientRequestDetailScreen route={{ params: { requestId: 'req-mock-0001' } }} />);
    const historyCard = await view.findByTestId('mobile-client-visit-history');
    expect(within(historyCard).getByText('Partially Completed — Remaining Visit Cancelled')).toBeTruthy();
    expect(within(historyCard).getByTestId('client-visit-item-1')).toBeTruthy();
    expect(within(historyCard).getByTestId('client-visit-item-2')).toBeTruthy();
    expect(within(historyCard).getByText(/Sitter: Sam/)).toBeTruthy();
    expect(view.queryByText(/INTERNAL_SECRET_NOTE/)).toBeNull();
    expect(view.queryByText(/staff-mock-1@example\.test/)).toBeNull();
    await view.unmount();

    // Mixed-outcome summary fails closed when linked visits are missing or partial
    expect(
      summarizeAuthoritativeVisitOutcomes({
        request_id: 'req-partial',
        client_id: 'c1',
        client_name: 'Pat',
        service_type: 'WALK_20MIN',
        selected_dates: ['2027-01-12', '2027-01-16'],
        status: 'CANCELLED',
        created_at: '',
        job_ids: ['job-1', 'job-2'],
        job_completion_summary: {
          total: 2,
          completed: 1,
          jobs: [{ job_id: 'job-1', request_id: 'req-partial', status: 'COMPLETED' }],
        },
      } as any).isVerified,
    ).toBe(false);
  });

  it('guards mobile visit-level API client helpers when flag is OFF and encodes existing #116 routed query parameters when ON', async () => {
    const actualClient = jest.requireActual('../src/api/client');
    const origFetch = global.fetch;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ complete: true, visits: [] }),
    });
    global.fetch = fetchMock as any;

    try {
      mockContractFlag = false;
      expect(() => actualClient.getAdminVisitQueue({ queue: 'assigned' })).toThrow(/disabled/i);
      expect(() => actualClient.getAdminVisitCounts()).toThrow(/disabled/i);
      expect(() => actualClient.getAdminCancellationRequests()).toThrow(/disabled/i);
      expect(() => actualClient.getStaffVisitSchedule({ scope: 'today' })).toThrow(/disabled/i);
      expect(() => actualClient.getClientBookingVisits('req-1')).toThrow(/disabled/i);
      expect(fetchMock).not.toHaveBeenCalled();

      mockContractFlag = true;
      await actualClient.getAdminVisitQueue({ queue: 'overdue_in_progress', cursor: 'cur-1' });
      await actualClient.getAdminVisitCounts({ from: '2027-01-20', to: '2027-02-02' });
      await actualClient.getAdminCancellationRequests({ limit: 25 });
      await actualClient.getStaffVisitSchedule({ scope: 'today' });
      await actualClient.getClientBookingVisits('req-mock-0001');

      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls[0]).toContain('/admin/requests?view=visits&queue=overdue_in_progress&cursor=cur-1');
      expect(urls[1]).toContain('/admin/requests?view=visit_counts&from=2027-01-20&to=2027-02-02');
      expect(urls[2]).toContain('/admin/requests?view=cancellation_requests&limit=25');
      expect(urls[3]).toContain('/admin/requests?view=visits&scope=today');
      expect(urls[4]).toContain('/client/requests?view=visits&request_id=req-mock-0001');
    } finally {
      global.fetch = origFetch;
    }
  });
});
