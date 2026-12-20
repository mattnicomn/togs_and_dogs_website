import React from 'react';
import { Alert, AppState, AppStateStatus } from 'react-native';
import { act, fireEvent, render, waitFor } from '@testing-library/react-native';

const mockRead = jest.fn();
const mockStart = jest.fn();
const mockComplete = jest.fn();
const mockReview = jest.fn();
const mockLogout = jest.fn();
const mockGoBack = jest.fn();
let mockRole: string | null = 'staff';

jest.mock('@react-navigation/native', () => {
  const ReactLocal = require('react');
  return {
    useNavigation: () => ({ navigate: jest.fn(), goBack: mockGoBack, canGoBack: () => true }),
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
  getAdminRequest: (...args: any[]) => mockRead(...args),
  startJob: (...args: any[]) => mockStart(...args),
  completeJob: (...args: any[]) => mockComplete(...args),
  reviewRequest: (...args: any[]) => mockReview(...args),
  assignWorker: jest.fn(),
}));

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({ role: mockRole, logout: mockLogout }),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));

jest.mock('../src/components/AdminQuoteEditor', () => ({
  AdminQuoteEditor: () => null,
  mergeQuoteRefresh: (prev: any) => prev,
}));
jest.mock('../src/components/CancellationDecisionPanel', () => ({ CancellationDecisionPanel: () => null }));
jest.mock('../src/components/StaffPickerSheet', () => ({ StaffPickerSheet: () => null }));
jest.mock('../src/components/ContentContainer', () => ({ ContentContainer: ({ children }: any) => children }));

import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';

const makeTwoVisitBooking = (overrides: any = {}) => ({
  request_id: 'req-notes-1',
  client_id: 'client-notes-1',
  client_name: 'Sam Carter',
  pet_names: 'Milo',
  service_type: 'WALK_20MIN',
  selected_dates: ['2027-01-22', '2027-01-23'],
  visit_windows: ['MIDDAY'],
  status: 'ASSIGNED',
  job_ids: ['job-1', 'job-2'],
  special_instructions: 'Front gate code on file',
  job_completion_summary: {
    total: 2,
    completed: 0,
    jobs: [
      {
        job_id: 'job-1',
        request_id: 'req-notes-1',
        occurrence_date: '2027-01-22',
        occurrence_window: 'MIDDAY',
        occurrence_index: 1,
        status: 'ASSIGNED',
        started_at: '2027-01-22T15:35:00Z',
      },
      {
        job_id: 'job-2',
        request_id: 'req-notes-1',
        occurrence_date: '2027-01-23',
        occurrence_window: 'MIDDAY',
        occurrence_index: 2,
        status: 'ASSIGNED',
        started_at: '2027-01-23T15:35:00Z',
      },
    ],
  },
  ...overrides,
});

describe('AG-3 completion notes discoverability, persistence, and history', () => {
  let alertSpy: jest.SpyInstance;

  beforeEach(() => {
    jest.clearAllMocks();
    mockRole = 'staff';
    mockComplete.mockResolvedValue({ status: 'COMPLETED' });
    alertSpy = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
  });

  afterEach(() => {
    alertSpy.mockRestore();
  });

  it('exposes completion-note entry inside the completion confirmation modal and preserves text across modal cancel, background/resume, failed submission, and retry', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | null = null;
    const addListenerSpy = jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, handler) => {
      appStateListener = handler as (state: AppStateStatus) => void;
      return { remove: jest.fn() } as any;
    });

    try {
      const initial = makeTwoVisitBooking();
      const afterCompleteRead = makeTwoVisitBooking({
        completed_job_ids: ['job-1'],
        completed_count: 1,
        job_completion_summary: {
          total: 2,
          completed: 1,
          jobs: [
            {
              ...initial.job_completion_summary.jobs[0],
              status: 'COMPLETED',
              completed_at: '2027-01-22T16:00:00Z',
              completed_by: 'sitter@example.test',
              visit_notes: 'Walked Milo around the park; refreshed water bowl.',
            },
            initial.job_completion_summary.jobs[1],
          ],
        },
      });

      mockRead
        .mockResolvedValueOnce(initial) // Load / refresh visits
        .mockResolvedValueOnce(initial) // AppState foreground refresh
        .mockResolvedValueOnce(afterCompleteRead); // post-complete authoritative refresh

      const view = await render(
        <RequestDetailScreen
          route={{ params: { request: { ...initial, job_completion_summary: undefined } } }}
          navigation={{ goBack: mockGoBack, canGoBack: () => true }}
        />,
      );

      await fireEvent.press(view.getByText('Load / refresh visits'));
      await fireEvent.press(await view.findByText(/^Visit 1:/));

      // Pet, exact date, and window context are shown right above the inline Completion Note field
      expect(view.getByText(/Milo · 2027-01-22 · Mid-day \(10:30 AM–3:30 PM\)/)).toBeTruthy();

      // Open Complete Visit directly -> modal also exposes editable Completion Note before Confirm
      await fireEvent.press(view.getByText('Complete Visit'));
      const modalInput = view.getByLabelText('Modal completion note (optional)');
      await fireEvent.changeText(modalInput, 'Walked Milo around the park');

      // Cancel modal -> draft is preserved on the inline input
      await fireEvent.press(view.getByText('Cancel'));
      expect(view.getByLabelText('Visit completion note (optional)').props.value).toBe('Walked Milo around the park');

      // Temporary background -> foreground resume preserves selected visit and draft text
      await act(async () => {
        appStateListener?.('background');
        appStateListener?.('active');
      });
      await waitFor(() => expect(mockRead).toHaveBeenCalledTimes(2));
      expect(view.getByLabelText('Visit completion note (optional)').props.value).toBe('Walked Milo around the park');
      expect(view.getByLabelText('Visit completion note (optional)').props.editable).toBe(true);

      // Update text, fail first submission, verify draft retained, then retry successfully with double-tap guard
      await fireEvent.changeText(
        view.getByLabelText('Visit completion note (optional)'),
        'Walked Milo around the park; refreshed water bowl.',
      );
      mockComplete.mockRejectedValueOnce(new Error('Temporary network timeout'));

      await fireEvent.press(view.getByText('Complete Visit'));
      await fireEvent.press(view.getByText('Confirm'));
      await waitFor(() => expect(view.getByText(/Temporary network timeout/)).toBeTruthy());
      expect(view.getByLabelText('Modal completion note (optional)').props.value).toBe(
        'Walked Milo around the park; refreshed water bowl.',
      );

      let finishComplete!: (val: any) => void;
      mockComplete.mockReturnValueOnce(new Promise((res) => { finishComplete = res; }));
      const confirmBtn = view.getByText('Confirm');
      await act(async () => {
        fireEvent.press(confirmBtn);
        fireEvent.press(confirmBtn);
      });
      expect(mockComplete).toHaveBeenCalledTimes(2); // 1 failed + 1 retry (second rapid tap blocked)
      expect(mockComplete).toHaveBeenLastCalledWith(
        'job-1',
        'req-notes-1',
        'Walked Milo around the park; refreshed water bowl.',
      );

      await act(async () => {
        finishComplete({ status: 'COMPLETED' });
      });

      // Persisted note is immediately visible on Visit 1 and in Saved Completion Notes, while Visit 2 draft stays empty
      await waitFor(() => expect(view.getByText('Saved Completion Notes')).toBeTruthy());
      expect(view.getAllByText(/Walked Milo around the park; refreshed water bowl\./).length).toBeGreaterThanOrEqual(1);

      await fireEvent.press(view.getByText(/^Visit 2:/));
      expect(view.getByLabelText('Visit completion note (optional)').props.value).toBe('');
    } finally {
      addListenerSpy.mockRestore();
    }
  });

  it('displays persisted per-visit completion notes on historical COMPLETED and mixed-outcome CANCELLED bookings for authorized roles, and never for clients', async () => {
    const mixedCancelled = makeTwoVisitBooking({
      status: 'CANCELLED',
      completed_count: 1,
      job_completion_summary: {
        total: 2,
        completed: 1,
        jobs: [
          {
            job_id: 'job-1',
            request_id: 'req-notes-1',
            occurrence_date: '2027-01-22',
            occurrence_window: 'MIDDAY',
            status: 'COMPLETED',
            completed_at: '2027-01-22T16:00:00Z',
            completed_by: 'sitter@example.test',
            visit_notes: 'Day 1 completed cleanly before Day 2 cancellation.',
          },
          {
            job_id: 'job-2',
            request_id: 'req-notes-1',
            occurrence_date: '2027-01-23',
            occurrence_window: 'MIDDAY',
            status: 'CANCELLED',
          },
        ],
      },
    });

    mockRole = 'owner';
    mockRead.mockResolvedValueOnce(mixedCancelled);
    const ownerView = await render(
      <RequestDetailScreen
        route={{ params: { request: { ...mixedCancelled, job_completion_summary: undefined } } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );

    // Visits card is available on historical CANCELLED booking to load persisted visit notes
    await fireEvent.press(ownerView.getByText('Load / refresh visits'));
    await waitFor(() => expect(ownerView.getByText('Saved Completion Notes')).toBeTruthy());
    expect(ownerView.getAllByText(/Day 1 completed cleanly before Day 2 cancellation\./).length).toBeGreaterThanOrEqual(1);
    expect(ownerView.getByText('Front gate code on file')).toBeTruthy(); // kept separate from Special Instructions
    await ownerView.unmount();

    // Client / unauthorized role never sees Saved Completion Notes
    mockRole = 'client';
    const clientView = await render(
      <RequestDetailScreen
        route={{ params: { request: mixedCancelled } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );
    expect(clientView.queryByText('Saved Completion Notes')).toBeNull();
    expect(clientView.queryByText(/Day 1 completed cleanly/)).toBeNull();
  });
});
