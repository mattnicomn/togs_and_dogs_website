import React from 'react';
import { act, fireEvent, render, waitFor } from '@testing-library/react-native';

const mockReview = jest.fn();
const mockRead = jest.fn();
const mockAssign = jest.fn();
const mockStart = jest.fn();
const mockComplete = jest.fn();
const mockUpdateQuote = jest.fn();
const mockSendQuote = jest.fn();
const mockLogout = jest.fn();
const mockNavigate = jest.fn();
const mockGoBack = jest.fn();
let mockRole: string | null = 'owner';

jest.mock('@react-navigation/native', () => {
  const ReactLocal = require('react');
  const nav = {
    navigate: (...args: any[]) => mockNavigate(...args),
    goBack: (...args: any[]) => mockGoBack(...args),
    canGoBack: () => true,
  };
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

jest.mock('../src/api/client', () => ({
  reviewRequest: (...args: any[]) => mockReview(...args),
  getAdminRequest: (...args: any[]) => mockRead(...args),
  assignWorker: (...args: any[]) => mockAssign(...args),
  startJob: (...args: any[]) => mockStart(...args),
  completeJob: (...args: any[]) => mockComplete(...args),
  updateAdminQuote: (...args: any[]) => mockUpdateQuote(...args),
  sendAdminQuote: (...args: any[]) => mockSendQuote(...args),
}));

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({ role: mockRole, logout: mockLogout }),
}));

jest.mock('../src/hooks/useStaff', () => ({
  useStaff: () => ({ staff: [], isLoading: false, error: null, refresh: jest.fn() }),
}));

jest.mock('../src/components/StaffPickerSheet', () => ({ StaffPickerSheet: () => null }));
jest.mock('../src/components/ContentContainer', () => ({ ContentContainer: ({ children }: any) => children }));

import { RequestDetailScreen } from '../src/screens/RequestDetailScreen';
import { RequestCard } from '../src/components/RequestCard';
import { canOfferApproval, evaluateQuoteStage, bookingNextStep } from '../src/utils/bookingWorkflow';

const makeQuoteBooking = (overrides: any = {}) => ({
  request_id: 'req-ag3-1',
  client_id: 'client-ag3-1',
  client_name: 'Jordan Lee',
  pet_names: 'Buddy',
  service_type: 'WALK_20MIN',
  selected_dates: ['2027-01-22', '2027-01-23'],
  visit_windows: ['MIDDAY'],
  status: 'QUOTE_SENT',
  workflow_type: 'VISIT_BOOKING',
  quote_status: 'ACCEPTED',
  quote_revision: 1,
  quote_accepted_revision: 1,
  quote_amount_cents: 4500,
  currency: 'USD',
  payment_requirement: 'NONE',
  payment_status: 'NOT_REQUIRED',
  created_at: '2027-01-10T12:00:00Z',
  ...overrides,
});

describe('AG-3 quote approval eligibility and display rules', () => {
  it('distinguishes Quote Sent, Quote Accepted, Quote Declined, revision mismatch, payment readiness, and CUSTOMER_INTAKE', () => {
    const sent = makeQuoteBooking({ quote_status: 'SENT', quote_accepted_revision: null });
    expect(evaluateQuoteStage(sent).label).toBe('Quote Sent');
    expect(canOfferApproval(sent)).toBe(false);
    expect(bookingNextStep(sent)).toMatch(/awaiting client acceptance/i);

    const acceptedNone = makeQuoteBooking();
    expect(evaluateQuoteStage(acceptedNone).label).toBe('Quote Accepted');
    expect(canOfferApproval(acceptedNone)).toBe(true);
    expect(bookingNextStep(acceptedNone)).toMatch(/Quote accepted by client.*Approve Booking/i);

    const declined = makeQuoteBooking({ quote_status: 'DECLINED' });
    expect(evaluateQuoteStage(declined).label).toBe('Quote Declined');
    expect(canOfferApproval(declined)).toBe(false);

    const revisionMismatch = makeQuoteBooking({ quote_revision: 2, quote_accepted_revision: 1 });
    expect(evaluateQuoteStage(revisionMismatch).label).toBe('Quote Revision Pending');
    expect(canOfferApproval(revisionMismatch)).toBe(false);

    const zeroAmount = makeQuoteBooking({ quote_amount_cents: 0 });
    expect(canOfferApproval(zeroAmount)).toBe(false);

    const depositUnpaid = makeQuoteBooking({
      payment_requirement: 'DEPOSIT',
      deposit_amount_cents: 1500,
      payment_status: 'UNPAID',
      amount_paid_cents: 0,
    });
    expect(evaluateQuoteStage(depositUnpaid).isCurrentAccepted).toBe(true);
    expect(canOfferApproval(depositUnpaid)).toBe(false);
    expect(bookingNextStep(depositUnpaid)).toMatch(/awaiting required payment/i);

    const depositPaid = makeQuoteBooking({
      payment_requirement: 'DEPOSIT',
      deposit_amount_cents: 1500,
      payment_status: 'PARTIALLY_PAID',
      amount_paid_cents: 1500,
    });
    expect(canOfferApproval(depositPaid)).toBe(true);

    const fullUnpaid = makeQuoteBooking({
      payment_requirement: 'FULL',
      payment_status: 'PARTIALLY_PAID',
      amount_paid_cents: 1500,
    });
    expect(canOfferApproval(fullUnpaid)).toBe(false);

    const fullPaid = makeQuoteBooking({
      payment_requirement: 'FULL',
      payment_status: 'PAID',
      amount_paid_cents: 4500,
    });
    expect(canOfferApproval(fullPaid)).toBe(true);

    const customerIntake = {
      request_id: 'intake-1',
      client_id: 'client-new',
      status: 'READY_FOR_APPROVAL',
      workflow_type: 'CUSTOMER_INTAKE',
    };
    expect(canOfferApproval(customerIntake)).toBe(true);
  });
});

describe('AG-3 mobile owner/admin approval workflow', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockRole = 'owner';
    mockRead.mockReset();
    mockReview.mockReset().mockResolvedValue({ message: 'Approved' });
  });

  it('displays QUOTE SENT without Approve Booking on RequestCard and RequestDetailScreen while awaiting client response', async () => {
    const sent = makeQuoteBooking({ quote_status: 'SENT', quote_accepted_revision: null });
    mockRead.mockResolvedValue(sent);

    const card = await render(
      <RequestCard
        request={sent}
        staffList={[]}
        isStaffLoading={false}
        staffError={null}
        refreshStaff={jest.fn()}
        defaultExpanded
      />,
    );
    expect(card.getByText('QUOTE SENT')).toBeTruthy();
    expect(card.getByText('Quote Sent')).toBeTruthy();
    expect(card.queryByText('Approve Booking')).toBeNull();
    await card.unmount();

    const detail = await render(
      <RequestDetailScreen
        route={{ params: { request: sent } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );
    await waitFor(() => expect(detail.getByTestId('detail-quote-stage-label').props.children).toBe('Quote Sent'));
    expect(detail.queryByText('Approve Booking')).toBeNull();
    expect(mockReview).not.toHaveBeenCalled();
  });

  it.each(['owner', 'admin'])('allows %s to approve an eligible Quote Accepted booking once, prevents duplicate taps, and refreshes authoritative booking', async (role) => {
    mockRole = role;
    const accepted = makeQuoteBooking();
    const approvedFromServer = {
      ...accepted,
      status: 'APPROVED',
      job_ids: ['job-1', 'job-2'],
      job_completion_summary: {
        total: 2,
        completed: 0,
        jobs: [
          { job_id: 'job-1', request_id: 'req-ag3-1', occurrence_date: '2027-01-22', occurrence_window: 'MIDDAY', status: 'JOB_CREATED' },
          { job_id: 'job-2', request_id: 'req-ag3-1', occurrence_date: '2027-01-23', occurrence_window: 'MIDDAY', status: 'JOB_CREATED' },
        ],
      },
    };

    let resolveApprove!: (value: any) => void;
    mockReview.mockReturnValueOnce(new Promise((res) => { resolveApprove = res; }));
    mockRead
      .mockResolvedValueOnce(accepted) // AdminQuoteEditor initial hydration
      .mockResolvedValueOnce(approvedFromServer); // post-approval authoritative refresh

    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: { request_id: accepted.request_id, client_id: accepted.client_id, status: 'QUOTE_SENT', pet_names: 'Buddy', service_type: 'WALK_20MIN', selected_dates: accepted.selected_dates } } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );

    // List item had no quote fields; after hydration Quote Accepted + Approve Booking appear
    await waitFor(() => expect(view.getByTestId('detail-quote-stage-label').props.children).toBe('Quote Accepted'));
    expect(view.getByText('Approve Booking')).toBeTruthy();

    await fireEvent.press(view.getByText('Approve Booking'));
    const confirmBtn = view.getByText('Confirm');

    // Rapid double-tap on Confirm must submit exactly one reviewRequest
    await act(async () => {
      fireEvent.press(confirmBtn);
      fireEvent.press(confirmBtn);
    });
    expect(mockReview).toHaveBeenCalledTimes(1);
    expect(mockReview).toHaveBeenCalledWith('req-ag3-1', 'client-ag3-1', 'APPROVED');
    expect(mockAssign).not.toHaveBeenCalled();

    await act(async () => {
      resolveApprove({ message: 'Approved' });
    });

    await waitFor(() => expect(view.getByText('Assign Staff')).toBeTruthy());
    expect(view.queryByText('Approve Booking')).toBeNull();
    expect(mockRead).toHaveBeenCalledTimes(2);
  });

  it.each(['staff', 'client', 'unknown', null])('never exposes Quote Accepted approval controls to non-manager role %p', async (role) => {
    mockRole = role;
    const accepted = makeQuoteBooking();
    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: accepted } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );
    expect(view.queryByText('Approve Booking')).toBeNull();
    expect(mockReview).not.toHaveBeenCalled();
  });

  it('preserves Meet & Greet prerequisite on 409 APPROVAL_BLOCKED_MEET_GREET and surfaces Verify Meet & Greet', async () => {
    const accepted = makeQuoteBooking();
    const mgErr: any = Object.assign(
      new Error("The client's Meet & Greet must be marked completed before this booking can be approved."),
      { status: 409, code: 'APPROVAL_BLOCKED_MEET_GREET' },
    );
    mockRead.mockResolvedValue(accepted);
    mockReview.mockRejectedValueOnce(mgErr);

    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: accepted } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );

    await waitFor(() => expect(view.getByText('Approve Booking')).toBeTruthy());
    await fireEvent.press(view.getByText('Approve Booking'));
    await fireEvent.press(view.getByText('Confirm'));

    await waitFor(() => expect(view.getByText(/Meet & Greet must be marked completed/)).toBeTruthy());
    expect(view.getByText('Verify Meet & Greet')).toBeTruthy();
    expect(mockReview).toHaveBeenCalledTimes(1);
  });

  it('reconciles stale state on 409 conflict refusal and handles 403 inline without logging out', async () => {
    const accepted = makeQuoteBooking();
    const cancelledOnServer = makeQuoteBooking({ status: 'CANCELLATION_REQUESTED', cancellation_request_id: 'cyc-1' });
    const conflictErr: any = Object.assign(
      new Error('Cancellation state can only be changed through the cancellation decision workflow.'),
      { status: 409, code: 'CANCELLATION_TRANSITION_NOT_ALLOWED' },
    );

    mockRead
      .mockResolvedValueOnce(accepted)
      .mockResolvedValue(cancelledOnServer);
    mockReview.mockRejectedValueOnce(conflictErr);

    const view = await render(
      <RequestDetailScreen
        route={{ params: { request: accepted } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );

    await waitFor(() => expect(view.getByText('Approve Booking')).toBeTruthy());
    await fireEvent.press(view.getByText('Approve Booking'));
    await fireEvent.press(view.getByText('Confirm'));

    await waitFor(() => expect(view.queryByText('Approve Booking')).toBeNull());
    expect(mockLogout).not.toHaveBeenCalled();
    await view.unmount();

    // 403 authorization refusal stays inline without logout
    mockRead.mockResolvedValue(accepted);
    mockReview.mockRejectedValueOnce(Object.assign(new Error('Forbidden: Only owners and admins can change booking status'), { status: 403 }));
    const view403 = await render(
      <RequestDetailScreen
        route={{ params: { request: accepted } }}
        navigation={{ goBack: mockGoBack, canGoBack: () => true }}
      />,
    );
    await waitFor(() => expect(view403.getByText('Approve Booking')).toBeTruthy());
    await fireEvent.press(view403.getByText('Approve Booking'));
    await fireEvent.press(view403.getByText('Confirm'));
    await waitFor(() => expect(view403.getByText(/Forbidden: Only owners and admins/)).toBeTruthy());
    expect(mockLogout).not.toHaveBeenCalled();
  });
});
