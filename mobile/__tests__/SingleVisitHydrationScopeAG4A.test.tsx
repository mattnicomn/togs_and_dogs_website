import React from 'react';
import { act, fireEvent, render, waitFor } from '@testing-library/react-native';

// AG-4A single-visit auto-hydration scope. A single linked visit is hydrated
// automatically only when the parent booking is COMPLETED, or when a
// CANCELLED/ARCHIVED booking carries genuine completion history
// (completed_count > 0 or more than one selected date). A cancelled or archived
// single visit without completion history keeps the navigation record and
// makes no automatic read; an explicit refresh stays authoritative.

const mockGetAdminRequest = jest.fn();
let mockRole: string | null = 'owner';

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
  startJob: jest.fn(),
  completeJob: jest.fn(),
  reviewRequest: jest.fn(),
  processCancellationDecision: jest.fn(),
  assignWorker: jest.fn(),
}));

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({
    user: mockRole === 'staff' ? 'sam@example.test' : 'owner@example.test',
    role: mockRole,
    isAuthenticated: Boolean(mockRole),
    logout: jest.fn(),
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

const singleVisit = (overrides: any = {}) => ({
  request_id: 'req-single-1',
  client_id: 'client-single-1',
  client_name: 'Pat Example',
  pet_name: 'Rex',
  service_type: 'DROPIN_1HR',
  selected_dates: ['2026-12-17'],
  status: 'CANCELLED',
  worker_id: 'sam@example.test',
  worker_name: 'Sam Mock',
  job_id: 'job-single-1',
  ...overrides,
});

const completedJob = (overrides: any = {}) => ({
  job_id: 'job-single-1',
  request_id: 'req-single-1',
  occurrence_date: '2026-12-17',
  occurrence_index: 1,
  worker_id: 'sam@example.test',
  worker_name: 'Sam Mock',
  status: 'COMPLETED',
  completed_at: '2026-12-17T16:15:00Z',
  completed_by: 'sam@example.test',
  visit_notes: 'Single visit done; water bowl refilled.',
  ...overrides,
});

const withHistory = (request: any, jobs: any[]) => ({
  ...request,
  job_completion_summary: {
    total: jobs.length,
    completed: jobs.filter(j => j.status === 'COMPLETED').length,
    jobs,
  },
});

const flush = async () => {
  await act(async () => {
    await new Promise(resolve => setTimeout(resolve, 0));
  });
};

const mount = (request: any) =>
  render(
    <RequestDetailScreen
      route={{ params: { request } }}
      navigation={{ goBack: jest.fn(), canGoBack: () => true }}
    />,
  );

describe('AG-4A single-visit auto-hydration scope', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockRole = 'owner';
  });

  it.each(['CANCELLED', 'ARCHIVED'])(
    'makes no automatic read for a %s single visit without completion history and keeps the navigation record',
    async status => {
      const view = await mount(singleVisit({ status }));
      await flush();

      expect(mockGetAdminRequest).not.toHaveBeenCalled();
      expect(view.getByText('1-Hour Drop-in')).toBeTruthy();
      expect(view.queryByText('Start Visit')).toBeNull();
      expect(view.queryByText('Complete Visit')).toBeNull();
    },
  );

  it.each(['CANCELLED', 'ARCHIVED'])(
    'an explicit refresh of a %s single visit stays authoritative',
    async status => {
      const view = await mount(singleVisit({ status }));
      await flush();
      expect(mockGetAdminRequest).not.toHaveBeenCalled();

      mockGetAdminRequest.mockResolvedValueOnce(
        withHistory(singleVisit({ status, service_type: 'WALK_30MIN' }), [completedJob({ status: 'CANCELLED', completed_at: undefined, completed_by: undefined, visit_notes: undefined })]),
      );
      await fireEvent.press(view.getByText('Load / refresh visits'));

      expect(await view.findByText('30-Min Walk')).toBeTruthy();
      expect(mockGetAdminRequest).toHaveBeenCalledTimes(1);
      expect(mockGetAdminRequest).toHaveBeenCalledWith('req-single-1', 'client-single-1');
      expect(view.getByText(/Visit 1: 2026-12-17 .* CANCELLED/)).toBeTruthy();
      expect(view.queryByText('1-Hour Drop-in')).toBeNull();
    },
  );

  it('hydrates a COMPLETED single visit exactly once and shows its completion history and note', async () => {
    mockGetAdminRequest.mockResolvedValueOnce(withHistory(singleVisit({ status: 'COMPLETED' }), [completedJob()]));

    const view = await mount(singleVisit({ status: 'COMPLETED' }));

    expect(await view.findByText(/Visit 1: 2026-12-17 .* COMPLETED/)).toBeTruthy();
    expect(view.getByText(/Outcome: Completed · Staff: Sam Mock/)).toBeTruthy();
    expect(view.getAllByText(/Single visit done; water bowl refilled\./).length).toBeGreaterThanOrEqual(1);
    await flush();
    expect(mockGetAdminRequest).toHaveBeenCalledTimes(1);
    expect(mockGetAdminRequest).toHaveBeenCalledWith('req-single-1', 'client-single-1');
    expect(view.queryByText('Start Visit')).toBeNull();
    expect(view.queryByText('Complete Visit')).toBeNull();
  });

  it.each(['CANCELLED', 'ARCHIVED'])(
    'still hydrates a %s single visit with genuine completion history (completed_count > 0)',
    async status => {
      const parent = singleVisit({ status, completed_count: 1 });
      mockGetAdminRequest.mockResolvedValueOnce(withHistory(parent, [completedJob()]));

      const view = await mount(parent);

      expect(await view.findByText(/Visit 1: 2026-12-17 .* COMPLETED/)).toBeTruthy();
      expect(view.getByText(/Outcome: Completed · Staff: Sam Mock/)).toBeTruthy();
      expect(view.getAllByText(/Single visit done; water bowl refilled\./).length).toBeGreaterThanOrEqual(1);
      await flush();
      expect(mockGetAdminRequest).toHaveBeenCalledTimes(1);
      expect(view.queryByText('Start Visit')).toBeNull();
      expect(view.queryByText('Complete Visit')).toBeNull();
    },
  );

  it.each(['CANCELLED', 'ARCHIVED'])(
    'still hydrates a %s multi-visit booking without a completed count',
    async status => {
      const parent = singleVisit({
        status,
        job_id: undefined,
        job_ids: ['job-single-1', 'job-single-2'],
        selected_dates: ['2026-12-17', '2026-12-18'],
      });
      mockGetAdminRequest.mockResolvedValueOnce(
        withHistory(parent, [
          completedJob({ status: 'CANCELLED', completed_at: undefined, completed_by: undefined, visit_notes: undefined }),
          completedJob({ job_id: 'job-single-2', occurrence_date: '2026-12-18', occurrence_index: 2, status: 'CANCELLED', completed_at: undefined, completed_by: undefined, visit_notes: undefined }),
        ]),
      );

      const view = await mount(parent);

      expect(await view.findByText(/Visit 1: 2026-12-17 .* CANCELLED/)).toBeTruthy();
      expect(view.getByText(/Visit 2: 2026-12-18 .* CANCELLED/)).toBeTruthy();
      await flush();
      expect(mockGetAdminRequest).toHaveBeenCalledTimes(1);
      expect(mockGetAdminRequest).toHaveBeenCalledWith('req-single-1', 'client-single-1');
    },
  );

  it('makes no automatic read for a role that cannot read visits', async () => {
    mockRole = 'client';
    await mount(singleVisit({ status: 'COMPLETED' }));
    await flush();
    expect(mockGetAdminRequest).not.toHaveBeenCalled();
  });
});
