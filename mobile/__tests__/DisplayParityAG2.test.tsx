import React from 'react';
import { NativeModules } from 'react-native';
import { fireEvent, render, waitFor } from '@testing-library/react-native';

const mockNavigate = jest.fn();
const mockGoBack = jest.fn();
const mockLogout = jest.fn();
const mockLogin = jest.fn();
const mockUser = { email: 'owner@example.test', name: 'Owner' };
const mockGetAdminRequests = jest.fn();
const mockGetAdminRequest = jest.fn();
const mockGetClientRequests = jest.fn();
const mockGetStaff = jest.fn();
let mockRole: string | null = 'owner';

jest.mock('@react-navigation/native', () => {
  const ReactLocal = require('react');
  const nav = { navigate: (...args: any[]) => mockNavigate(...args), goBack: (...args: any[]) => mockGoBack(...args), canGoBack: () => true };
  return {
    useNavigation: () => nav,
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

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({
    role: mockRole,
    user: mockUser,
    logout: mockLogout,
    login: mockLogin,
  }),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));

jest.mock('../src/api/client', () => ({
  getAdminRequests: (...args: any[]) => mockGetAdminRequests(...args),
  getAdminRequest: (...args: any[]) => mockGetAdminRequest(...args),
  getClientRequests: (...args: any[]) => mockGetClientRequests(...args),
  getStaff: (...args: any[]) => mockGetStaff(...args),
  reviewRequest: jest.fn(),
  assignWorker: jest.fn(),
  startVisit: jest.fn(),
  completeVisit: jest.fn(),
  verifyClientMeetGreet: jest.fn(),
  isAuthError: () => false,
}));

jest.mock('../src/components/AdminQuoteEditor', () => ({ AdminQuoteEditor: () => null }));
jest.mock('../src/components/CancellationDecisionPanel', () => ({ CancellationDecisionPanel: () => null }));
jest.mock('../src/components/ContentContainer', () => ({ ContentContainer: ({ children }: any) => children }));

import {
  formatBookingPetDisplay,
  formatBookingWindow,
  formatPaymentDisplay,
  formatPaymentRequirementLabel,
  formatWindowIdLabel,
  resolvePetNames,
} from '../src/utils/bookingDisplay';
import { formatAppVersionLabel, resolveAppVersionInfo } from '../src/utils/appVersion';
import { RequestCard } from '../src/components/RequestCard';
import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';
import { ScheduleScreen } from '../src/screens/ScheduleScreen';
import { BookingsScreen } from '../src/screens/BookingsScreen';
import { LoginScreen } from '../src/screens/LoginScreen';

describe('AG-2 mobile bookingDisplay and appVersion utilities', () => {
  afterEach(() => {
    delete (NativeModules as any).ExpoApplication;
  });

  it('resolves valid pet names across all supported booking shapes and never returns generic fallback when valid data exists', () => {
    expect(resolvePetNames({ pet_name: 'Bella' })).toBe('Bella');
    expect(resolvePetNames({ pet_names: 'Bella, Max' })).toBe('Bella, Max');
    expect(resolvePetNames({ pet_names: ['Bella', ' Max '] })).toBe('Bella, Max');
    expect(resolvePetNames({ pets: [{ name: 'Milo' }, { pet_name: 'Otis' }] })).toBe('Milo, Otis');
    expect(resolvePetNames({ pet_name: '  ', pet_names: '' })).toBeNull();
    expect(formatBookingPetDisplay({})).toBe('Pet not listed');
  });

  it('uses authoritative shared schedule constants and never converts missing or unknown schedules to Anytime', () => {
    expect(formatWindowIdLabel('MORNING')).toBe('Morning (6:30 AM–9:30 AM)');
    expect(formatWindowIdLabel('MIDDAY')).toBe('Mid-day (10:30 AM–3:30 PM)');
    expect(formatWindowIdLabel('EVENING')).toBe('Evening (6:00 PM–9:30 PM)');
    expect(formatWindowIdLabel('ANYTIME')).toBe('Anytime');
    expect(formatWindowIdLabel('AFTERNOON')).toBe('Afternoon');
    expect(formatWindowIdLabel('Legacy 2 PM drop-in')).toBe('Legacy 2 PM drop-in');

    expect(formatBookingWindow({ service_type: 'WALK_30MIN', visit_windows: ['MIDDAY'] }))
      .toBe('Mid-day (10:30 AM–3:30 PM)');
    expect(formatBookingWindow({ service_type: 'OVERNIGHT' }))
      .toBe('9:00 PM–7:00 AM next morning');
    expect(formatBookingWindow({ service_type: 'WALK_30MIN' }))
      .toBe('Schedule not specified');
  });

  it('displays "No payment required" for NONE and NOT_REQUIRED while preserving unpaid, paid, refunded, and unknown states', () => {
    expect(formatPaymentRequirementLabel('NONE')).toBe('No payment required');
    expect(formatPaymentRequirementLabel('DEPOSIT')).toBe('Deposit required');
    expect(formatPaymentRequirementLabel('FULL')).toBe('Full payment required');

    expect(formatPaymentDisplay({ payment_requirement: 'NONE' }).label).toBe('No payment required');
    expect(formatPaymentDisplay({ payment_requirement: 'NONE', payment_status: 'UNPAID' }).label).toBe('No payment required');
    expect(formatPaymentDisplay({ payment_status: 'NOT_REQUIRED' }).label).toBe('No payment required');
    expect(formatPaymentDisplay({ payment_requirement: 'FULL', payment_status: 'UNPAID' }).label).toBe('Unpaid');
    expect(formatPaymentDisplay({ payment_status: 'PAID' }).label).toBe('Paid');
    expect(formatPaymentDisplay({ payment_status: 'PARTIALLY_PAID' }).label).toBe('Partially Paid');
    expect(formatPaymentDisplay({ payment_status: 'REFUNDED' }).label).toBe('Refunded');
    expect(formatPaymentDisplay({ payment_status: 'PAYMENT_LINK_SENT' }).label).toBe('Link Sent — payment pending');
    expect(formatPaymentDisplay({ payment_status: 'UNEXPECTED_STATE' }).label).toBe('Payment Status: UNEXPECTED_STATE');
  });

  it('displays truthful version metadata without exposing static placeholder build number "1"', () => {
    delete (NativeModules as any).ExpoApplication;
    const info = resolveAppVersionInfo();
    expect(info.version).toBe('1.0.0');
    expect(info.build).toBeNull();
    expect(formatAppVersionLabel()).toMatch(/^Version 1\.0\.0 · /);
    expect(formatAppVersionLabel()).not.toContain('(1)');

    (NativeModules as any).ExpoApplication = {
      nativeApplicationVersion: '1.2.3',
      nativeBuildVersion: '42',
    };
    const runtimeInfo = resolveAppVersionInfo();
    expect(runtimeInfo.version).toBe('1.2.3');
    expect(runtimeInfo.build).toBe('42');
    expect(formatAppVersionLabel()).toMatch(/^Version 1\.2\.3 \(42\) · /);
  });
});

describe('AG-2 mobile screens and cards display parity', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockRole = 'owner';
    mockGetStaff.mockResolvedValue([]);
    mockGetAdminRequests.mockResolvedValue([]);
    mockGetClientRequests.mockResolvedValue([]);
  });

  it('RequestCard shows pet names from string pet_names and canonical Mid-day window instead of Anytime', async () => {
    const cardReq: any = {
      request_id: 'req-card-1',
      client_id: 'client-1',
      client_name: 'Alex Morgan',
      pet_names: 'Bella, Max',
      service_type: 'WALK_30MIN',
      visit_windows: ['MIDDAY'],
      start_date: '2027-01-20',
      status: 'PENDING_REVIEW',
      created_at: '2027-01-01T12:00:00Z',
    };
    const view = await render(
      <RequestCard
        request={cardReq}
        staffList={[]}
        isStaffLoading={false}
        staffError={null}
        refreshStaff={jest.fn()}
      />
    );

    expect(view.getByText(/Bella, Max/)).toBeTruthy();
    expect(view.getByText('Mid-day (10:30 AM–3:30 PM)')).toBeTruthy();
    expect(view.queryByText('Anytime')).toBeNull();
  });

  it('RequestDetailScreen shows pet name, canonical Mid-day window, and "No payment required" for NONE', async () => {
    const request: any = {
      request_id: 'req-detail-1',
      client_id: 'client-1',
      client_name: 'Alex Morgan',
      pet_names: 'Bella',
      service_type: 'WALK_30MIN',
      visit_windows: ['MIDDAY'],
      start_date: '2027-01-20',
      status: 'APPROVED',
      payment_requirement: 'NONE',
      payment_status: 'UNPAID',
      created_at: '2027-01-01T12:00:00Z',
    };
    mockGetAdminRequest.mockResolvedValue(request);

    const view = await render(
      <RequestDetailScreen
        route={{ params: { request } } as any}
        navigation={{ goBack: jest.fn(), canGoBack: () => true, navigate: mockNavigate } as any}
      />
    );

    expect(view.getByText(/Bella/)).toBeTruthy();
    expect(view.getByText('Mid-day (10:30 AM–3:30 PM)')).toBeTruthy();
    expect(view.getByText('No payment required')).toBeTruthy();
    expect(view.queryByText('Unpaid / Not Set')).toBeNull();
    expect(view.queryByText('Anytime')).toBeNull();
  });

  it('ScheduleScreen renders pet_names, canonical Mid-day window, "No payment required", and version label for staff', async () => {
    mockRole = 'staff';
    const parent: any = {
      request_id: 'req-sched-1',
      client_id: 'client-1',
      client_name: 'Alex Morgan',
      pet_names: 'Clover',
      service_type: 'CHECK_IN',
      selected_dates: ['2099-09-01'],
      visit_windows: ['MIDDAY'],
      status: 'ASSIGNED',
      payment_requirement: 'NONE',
      payment_status: 'UNPAID',
      created_at: '2027-01-01T12:00:00Z',
    };
    mockGetAdminRequests.mockResolvedValue([parent]);
    mockGetAdminRequest.mockResolvedValue({
      ...parent,
      job_completion_summary: {
        jobs: [
          {
            job_id: 'job-sched-1',
            request_id: 'req-sched-1',
            occurrence_date: '2099-09-01',
            occurrence_window: 'MIDDAY',
            occurrence_index: 0,
            status: 'ASSIGNED',
          },
        ],
      },
    });

    const view = await render(<ScheduleScreen />);
    await waitFor(() => expect(view.getByTestId('app-version-label')).toBeTruthy());
    fireEvent.press(view.getByText('Upcoming'));
    await waitFor(() => expect(view.getByText(/Clover/)).toBeTruthy());
    expect(view.getByText('Mid-day (10:30 AM–3:30 PM)')).toBeTruthy();
    expect(view.getByText('No payment required')).toBeTruthy();
  });

  it('BookingsScreen renders pets[], canonical Mid-day window, and version label for clients', async () => {
    mockRole = 'client';
    mockGetClientRequests.mockResolvedValue([
      {
        request_id: 'req-client-1',
        client_id: 'client-1',
        pets: [{ name: 'Biscuit' }],
        service_type: 'WALK_30MIN',
        visit_windows: ['MIDDAY'],
        start_date: '2027-01-20',
        status: 'APPROVED',
        created_at: '2027-01-01T12:00:00Z',
      },
    ]);

    const view = await render(<BookingsScreen />);
    await waitFor(() => expect(view.getByText(/Biscuit/)).toBeTruthy());
    expect(view.getByText('Mid-day (10:30 AM–3:30 PM)')).toBeTruthy();
    expect(view.getByTestId('app-version-label')).toBeTruthy();
  });

  it('LoginScreen renders truthful version label without fake build number', async () => {
    const view = await render(<LoginScreen />);
    const versionNode = view.getByTestId('app-version-label');
    expect(versionNode.props.children).toMatch(/^Version 1\.0\.0 · /);
    expect(versionNode.props.children).not.toContain('(1)');
  });
});
