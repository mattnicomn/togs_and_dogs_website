import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import AdminDashboard, { CancellationDecisionModal } from '../src/components/AdminDashboard';
import ClientPortal from '../src/components/ClientPortal';
import { getEffectiveRole, getSession } from '../src/api/auth';
import {
  getAdminRequest,
  getAdminRequests,
  getClientRequests,
  getClients,
  getGoogleStatus,
  getPet,
  getStaff,
  getTenantInfo,
  requestCancellation,
  sendAdminRequestQuote,
  updateAdminRequestQuote,
} from '../src/api/client';

vi.mock('../src/api/auth', () => ({
  signIn: vi.fn(),
  forgotPassword: vi.fn(),
  confirmForgotPassword: vi.fn(),
  getSession: vi.fn(),
  getEffectiveRole: vi.fn(),
}));

vi.mock('../src/api/client', () => ({
  getAdminRequests: vi.fn(),
  getAdminRequest: vi.fn(),
  reviewRequest: vi.fn(),
  assignWorker: vi.fn(),
  getGoogleStatus: vi.fn(),
  initiateGoogleAuth: vi.fn(),
  getPet: vi.fn(),
  updatePet: vi.fn(),
  createPet: vi.fn(),
  processCancellationDecision: vi.fn(),
  performAdminAction: vi.fn(),
  purgeRecord: vi.fn(),
  purgeRecordsBulk: vi.fn(),
  getStaff: vi.fn(),
  createStaff: vi.fn(),
  updateStaff: vi.fn(),
  disableStaff: vi.fn(),
  onboardStaff: vi.fn(),
  linkCognitoUser: vi.fn(),
  resendInvite: vi.fn(),
  resetStaffPassword: vi.fn(),
  setStaffTempPassword: vi.fn(),
  getClients: vi.fn(),
  createClient: vi.fn(),
  updateClient: vi.fn(),
  disableClient: vi.fn(),
  onboardClient: vi.fn(),
  resendClientInvite: vi.fn(),
  resetClientPassword: vi.fn(),
  setClientTempPassword: vi.fn(),
  linkClientCognitoUser: vi.fn(),
  getExportData: vi.fn(),
  createAdminBooking: vi.fn(),
  listAdminClientPets: vi.fn(),
  getTenantInfo: vi.fn(),
  verifyClientMeetGreet: vi.fn(),
  updateAdminRequestQuote: vi.fn(),
  sendAdminRequestQuote: vi.fn(),
  createPaymentSession: vi.fn(),
  sendPaymentEmail: vi.fn(),
  getClientRequests: vi.fn(),
  requestCancellation: vi.fn(),
  getClientQuote: vi.fn().mockResolvedValue({ quote: null }),
  respondToClientQuote: vi.fn(),
}));

window.HTMLElement.prototype.scrollIntoView = vi.fn();

const ownerSession = {
  getIdToken: () => ({
    payload: {
      email: 'owner@example.test',
      sub: 'owner-sub-b3',
      name: 'Owner User',
    },
  }),
};

const clientSession = {
  getIdToken: () => ({
    payload: {
      email: 'client@example.test',
      sub: 'client-sub-b3',
      name: 'Client User',
    },
  }),
};

const makeAdminRecord = (id, status, overrides = {}) => ({
  PK: `REQ#${id}`,
  SK: 'CLIENT#client-1',
  entity_type: 'REQUEST',
  workflow_type: 'VISIT_BOOKING',
  request_id: id,
  client_id: 'client-1',
  client_name: 'Jordan Sample',
  pet_name: 'Milo',
  pet_names: 'Milo',
  service_type: 'WALK_20MIN',
  start_date: '2027-01-22',
  selected_dates: ['2027-01-22', '2027-01-23'],
  visit_windows: ['MIDDAY'],
  status,
  ...overrides,
});

describe('B3 independent web operational workflow corrections', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getSession.mockResolvedValue(ownerSession);
    getEffectiveRole.mockReturnValue('owner');
    getStaff.mockResolvedValue({
      staff: [{ staff_id: 's1', display_name: 'Alex Mock', email: 'alex@example.test', is_assignable: true, is_active: true }],
    });
    getClients.mockResolvedValue({ clients: [] });
    getGoogleStatus.mockResolvedValue({ status: 'CONNECTED' });
    getTenantInfo.mockResolvedValue({ company_id: 'tenant-mock', display_name: 'Northstar Pet Care', timezone: 'America/New_York' });
    getPet.mockResolvedValue({ pet_id: 'pet-1', client_id: 'client-1', name: 'Milo', species: 'DOG' });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('B3-A & B3-F: refreshes CareCard/AdminQuoteEditor cleanly on string requestId after quote save & send, formats business-local timestamps, and presents Quote Accepted', async () => {
    const draftQuoteReq = makeAdminRecord('req-quote-1', 'QUOTE_NEEDED', {
      pet_ids: ['pet-1'],
    });
    const savedDraftReq = makeAdminRecord('req-quote-1', 'QUOTE_NEEDED', {
      pet_ids: ['pet-1'],
      quote_status: 'DRAFT',
      quote_revision: 1,
      quote_amount_cents: 4500,
      currency: 'USD',
      payment_requirement: 'NONE',
    });
    const sentQuoteReq = makeAdminRecord('req-quote-1', 'QUOTE_SENT', {
      pet_ids: ['pet-1'],
      quote_status: 'SENT',
      quote_revision: 1,
      quote_amount_cents: 4500,
      currency: 'USD',
      payment_requirement: 'NONE',
      quote_sent_at: '2027-01-20T15:30:00Z',
    });
    const acceptedQuoteReq = makeAdminRecord('req-quote-2', 'QUOTE_SENT', {
      pet_name: 'Bella',
      pet_names: 'Bella',
      quote_status: 'ACCEPTED',
      quote_revision: 1,
      accepted_quote_revision: 1,
      quote_amount_cents: 6000,
      accepted_quote_amount_cents: 6000,
      payment_requirement: 'NONE',
      quote_accepted_at: '2027-01-20T18:00:00Z',
    });

    getAdminRequests.mockResolvedValue({ requests: [draftQuoteReq, acceptedQuoteReq] });
    updateAdminRequestQuote.mockResolvedValue({ message: 'Saved' });
    sendAdminRequestQuote.mockResolvedValue({ message: 'Sent' });

    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Request List' }));
    fireEvent.click(await screen.findByRole('button', { name: /Price Quotes/i }));

    // Accepted quote row clearly presents "Quote Accepted" instead of generic "Price Quote Sent"
    expect(await screen.findByText('Quote Accepted')).toBeInTheDocument();

    // Open Milo's CareCard -> Meet & Greet / Quote tab
    fireEvent.click(screen.getByText(/Milo \(Jordan Sample\)/));
    fireEvent.click(await screen.findByText('Meet & Greet / Quote'));

    fireEvent.change(screen.getByLabelText('Quote amount in dollars'), { target: { value: '45.00' } });
    getAdminRequest.mockResolvedValueOnce(savedDraftReq);
    getAdminRequests.mockResolvedValue({ requests: [savedDraftReq, acceptedQuoteReq] });
    fireEvent.click(screen.getByRole('button', { name: 'Save Draft' }));

    await waitFor(() => expect(updateAdminRequestQuote).toHaveBeenCalledWith('req-quote-1', expect.objectContaining({ quote_amount_cents: 4500 })));
    expect(await screen.findByTestId('aqe-status')).toHaveTextContent('Status: DRAFT');
    expect(screen.queryByText(/could not be refreshed/i)).not.toBeInTheDocument();

    // Now send the persisted DRAFT quote -> editor updates to SENT with America/New_York EST timestamp
    getAdminRequest.mockResolvedValueOnce(sentQuoteReq);
    getAdminRequests.mockResolvedValue({ requests: [sentQuoteReq, acceptedQuoteReq] });
    fireEvent.click(screen.getByTestId('aqe-send'));
    fireEvent.click(await screen.findByTestId('aqe-send-confirm-ok'));

    await waitFor(() => expect(sendAdminRequestQuote).toHaveBeenCalledWith('req-quote-1'));
    expect(await screen.findByTestId('aqe-status')).toHaveTextContent('Status: SENT');
    expect(screen.getByText(/Jan 20, 2027, 10:30 AM EST/)).toBeInTheDocument();
  });

  it('B3-B: unlocks Assign Sitter for multi-visit job_ids[] bookings and provides actionable Refresh Visit Setup recovery when async job creation lags', async () => {
    const multiVisitReady = makeAdminRecord('req-multi-ready', 'APPROVED', {
      pet_name: 'Rex',
      pet_names: 'Rex',
      job_id: undefined,
      job_ids: ['job-rex-1', 'job-rex-2'],
    });
    const laggingApproved = makeAdminRecord('req-lagging', 'APPROVED', {
      pet_name: 'Luna',
      pet_names: 'Luna',
      job_id: undefined,
      job_ids: [],
    });

    getAdminRequests.mockResolvedValue({ requests: [multiVisitReady, laggingApproved] });

    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Request List' }));
    fireEvent.click(await screen.findByRole('button', { name: /Booking Queue/i }));

    // Multi-visit booking with job_ids[] is immediately assignable (not stuck on Initializing...)
    expect(await screen.findByRole('button', { name: 'Assign Sitter' })).toBeEnabled();

    // Lagging approved booking offers an enabled "Refresh Visit Setup" recovery control instead of a dead disabled button
    const retryBtn = screen.getByRole('button', { name: 'Refresh Visit Setup' });
    expect(retryBtn).toBeEnabled();

    const initializedLuna = { ...laggingApproved, job_ids: ['job-luna-1', 'job-luna-2'] };
    getAdminRequest.mockResolvedValueOnce(initializedLuna);
    fireEvent.click(retryBtn);

    await waitFor(() => {
      expect(screen.getAllByRole('button', { name: 'Assign Sitter' })).toHaveLength(2);
    });
  });

  it('B3-C: renders Actions dropdown in a viewport-aware portal with destructive divider, keyboard navigation, Escape focus return, and outside-click dismissal', async () => {
    const rec = makeAdminRecord('req-menu-1', 'PENDING_REVIEW');
    getAdminRequests.mockResolvedValue({ requests: [rec] });

    const origInnerHeight = window.innerHeight;
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 500 });

    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Request List' }));
    fireEvent.click(await screen.findByRole('button', { name: /Booking Queue/i }));

    const trigger = await screen.findByRole('button', { name: /Actions for Milo/i });
    trigger.getBoundingClientRect = () => ({
      top: 460,
      bottom: 492,
      left: 700,
      right: 820,
      width: 120,
      height: 32,
    });

    fireEvent.click(trigger);

    const popup = await screen.findByTestId('actions-dropdown-menu');
    // Portaled directly under document.body with upward flip near bottom edge
    expect(popup.parentElement).toBe(document.body);
    expect(popup).toHaveAttribute('data-placement', 'top');
    expect(within(popup).getByRole('separator')).toBeInTheDocument();

    // ArrowDown focuses first action item, ArrowUp wraps to destructive action at bottom
    fireEvent.keyDown(document, { key: 'ArrowDown' });
    const menuButtons = within(popup).getAllByRole('button');
    expect(document.activeElement).toBe(menuButtons[0]);

    fireEvent.keyDown(document, { key: 'ArrowUp' });
    expect(document.activeElement).toBe(menuButtons[menuButtons.length - 1]);
    expect(menuButtons[menuButtons.length - 1]).toHaveClass('dangerous');

    // Escape dismisses and restores focus to trigger
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByTestId('actions-dropdown-menu')).not.toBeInTheDocument());
    expect(document.activeElement).toBe(trigger);

    // Reopen and dismiss via outside mousedown
    fireEvent.click(trigger);
    expect(await screen.findByTestId('actions-dropdown-menu')).toBeInTheDocument();
    fireEvent.mouseDown(document.body);
    await waitFor(() => expect(screen.queryByTestId('actions-dropdown-menu')).not.toBeInTheDocument());

    Object.defineProperty(window, 'innerHeight', { configurable: true, value: origInnerHeight });
  });

  it('B3-D & B3-E: exposes Pending Cancellations queue, preserves active queue counts across closed/history filters, and never invents counts from partial pagination', async () => {
    const activeBooking = makeAdminRecord('req-active-1', 'PENDING_REVIEW');
    const pendingCancel = makeAdminRecord('req-cancel-pend', 'CANCELLATION_REQUESTED', {
      pet_name: 'Coco',
      pet_names: 'Coco',
      cancellation_request_id: 'cyc-b3-1',
      cancellation_prior_status: 'ASSIGNED',
      cancellation_requested_at: '2030-01-01T10:00:00Z',
    });
    const historicalCancelled = makeAdminRecord('req-hist-cancelled', 'CANCELLED', {
      pet_name: 'Rocky',
      pet_names: 'Rocky',
    });

    getAdminRequests.mockImplementation(async (status) => {
      if (status === 'CANCELLED') return { requests: [historicalCancelled], lastKey: null };
      return { requests: [activeBooking, pendingCancel], lastKey: null };
    });

    render(<AdminDashboard />);
    // Top Alerts stat card routes directly to Pending Cancellations
    const alertsCard = await screen.findByRole('button', { name: /Alerts: 1 cancellation requests/i });
    fireEvent.click(alertsCard);

    expect(await screen.findByText(/Coco \(Jordan Sample\)/)).toBeInTheDocument();
    expect(screen.queryByText(/Rocky \(Jordan Sample\)/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Decide Cancellation' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Actions for Coco/i }));
    expect(await screen.findByRole('button', { name: 'Review Cancellation' })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: 'Escape' });

    // Active sidebar counts are populated, while unloaded ARCHIVED / Trash do not fabricate (0)
    expect(screen.getByRole('button', { name: /Booking Queue \(1\)/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Pending Cancellations \(1\)/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Saved for Records$/i })).toBeInTheDocument();

    // Switch to Closed / History -> Cancelled: active queue counts MUST NOT reset to 0!
    fireEvent.click(screen.getByRole('button', { name: /^Cancelled$/i }));
    expect(await screen.findByText(/Rocky \(Jordan Sample\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Booking Queue \(1\)/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Pending Cancellations \(1\)/i })).toBeInTheDocument();
  });

  it('B3-E: omits global queue counts when the active query is partially paginated (lastKey present)', async () => {
    const page1Only = makeAdminRecord('req-page-1', 'PENDING_REVIEW');
    getAdminRequests.mockResolvedValue({ requests: [page1Only], lastKey: 'cursor-page-2' });

    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Request List' }));

    expect(await screen.findByText(/Milo \(Jordan Sample\)/)).toBeInTheDocument();
    const bookingQueueBtn = screen.getByRole('button', { name: /^Booking Queue$/i });
    expect(bookingQueueBtn.querySelector('.filter-count')).toBeNull();
  });

  it('B3-E hardening: invalidates or recalculates closed-queue counts across timeframe changes, filter switches, cancellation, archiving/restoring, manual refresh, and incomplete pagination (preserving unknown as unavailable)', async () => {
    let activeRecords = [
      makeAdminRecord('req-act-1', 'PENDING_REVIEW'),
      makeAdminRecord('req-act-2', 'APPROVED', { job_ids: ['job-2'] }),
    ];
    let cancelledRecords = [makeAdminRecord('req-can-1', 'CANCELLED', { pet_name: 'Rocky', pet_names: 'Rocky' })];
    let archivedRecords = [makeAdminRecord('req-arc-1', 'ARCHIVED', { pet_name: 'Buster', pet_names: 'Buster' })];
    let cancelledLastKey = null;

    getAdminRequests.mockImplementation(async (status, startKey) => {
      if (status === 'CANCELLED') {
        return { requests: cancelledRecords, lastKey: startKey ? null : cancelledLastKey };
      }
      if (status === 'ARCHIVED') {
        return { requests: archivedRecords, lastKey: null };
      }
      return { requests: activeRecords, lastKey: null };
    });

    const { reviewRequest, performAdminAction } = await import('../src/api/client');
    reviewRequest.mockImplementation(async (reqId, _clientId, targetStatus) => {
      if (targetStatus === 'CANCELLED') {
        const moved = activeRecords.find((r) => r.request_id === reqId);
        activeRecords = activeRecords.filter((r) => r.request_id !== reqId);
        if (moved) cancelledRecords = [...cancelledRecords, { ...moved, status: 'CANCELLED' }];
      }
      return { message: 'Updated' };
    });
    performAdminAction.mockImplementation(async (pk, _sk, action) => {
      if (action === 'ARCHIVE') {
        const moved = activeRecords.find((r) => r.PK === pk);
        activeRecords = activeRecords.filter((r) => r.PK !== pk);
        if (moved) archivedRecords = [...archivedRecords, { ...moved, status: 'ARCHIVED' }];
      } else if (action === 'UNARCHIVE') {
        const moved = archivedRecords.find((r) => r.PK === pk);
        archivedRecords = archivedRecords.filter((r) => r.PK !== pk);
        if (moved) activeRecords = [...activeRecords, { ...moved, status: 'APPROVED' }];
      }
      return { message: 'Lifecycle updated' };
    });

    render(<AdminDashboard />);
    fireEvent.click(await screen.findByRole('button', { name: 'Request List' }));
    expect(await screen.findByRole('button', { name: /Booking Queue \(2\)/i })).toBeInTheDocument();

    // 1. Load Closed / History -> Cancelled (1) and Saved for Records (1)
    fireEvent.click(screen.getByRole('button', { name: /^Cancelled$/i }));
    expect(await screen.findByRole('button', { name: /^Cancelled \(1\)$/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Saved for Records$/i }));
    expect(await screen.findByRole('button', { name: /^Saved for Records \(1\)$/i })).toBeInTheDocument();

    // 2. Changing timeframe to DAILY hides all global counts (unavailable, not 0); returning to ALL keeps non-viewed closed counts unavailable until visited
    const timeframeSelect = screen.getByDisplayValue('All Time');
    fireEvent.change(timeframeSelect, { target: { value: 'DAILY' } });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Booking Queue$/i }).querySelector('.filter-count')).toBeNull();
      expect(screen.getByRole('button', { name: /^Cancelled$/i }).querySelector('.filter-count')).toBeNull();
      expect(screen.getByRole('button', { name: /^Saved for Records$/i }).querySelector('.filter-count')).toBeNull();
    });
    fireEvent.change(timeframeSelect, { target: { value: 'ALL' } });
    expect(await screen.findByRole('button', { name: /^Saved for Records \(1\)$/i })).toBeInTheDocument();
    // Cancelled was invalidated on timeframe change and remains unavailable (no stale (1) or fake (0))
    expect(screen.getByRole('button', { name: /^Cancelled$/i }).querySelector('.filter-count')).toBeNull();

    // 3. Restoring (Unarchive) from Saved for Records recalculates Saved for Records (0) and invalidates active snapshot until active view is loaded
    fireEvent.click(await screen.findByRole('button', { name: /Actions for Buster/i }));
    fireEvent.click(await screen.findByRole('button', { name: 'Unarchive' }));
    expect(await screen.findByRole('button', { name: /^Saved for Records \(0\)$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Booking Queue$/i }).querySelector('.filter-count')).toBeNull();

    // 4. Switching back to Booking Queue loads fresh active count (3), and cancelling a booking invalidates closed Cancelled count until visited, where it recalculates to (2)
    fireEvent.click(screen.getByRole('button', { name: /^Cancelled$/i }));
    expect(await screen.findByRole('button', { name: /^Cancelled \(1\)$/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Booking Queue$/i }));
    expect(await screen.findByRole('button', { name: /^Booking Queue \(3\)$/i })).toBeInTheDocument();

    const miloActions = await screen.findAllByRole('button', { name: /Actions for Milo/i });
    fireEvent.click(miloActions[0]);
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel Request' }));
    expect(await screen.findByRole('button', { name: /^Booking Queue \(2\)$/i })).toBeInTheDocument();
    // Stale Cancelled (1) was invalidated to unavailable (not stale 1, not 0)
    expect(screen.getByRole('button', { name: /^Cancelled$/i }).querySelector('.filter-count')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /^Cancelled$/i }));
    expect(await screen.findByRole('button', { name: /^Cancelled \(2\)$/i })).toBeInTheDocument();

    // 5. Manual Refresh List invalidates cached non-active closed counts (Saved for Records) while recalculating current view
    fireEvent.click(screen.getByRole('button', { name: 'Refresh List' }));
    expect(await screen.findByRole('button', { name: /^Cancelled \(2\)$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Saved for Records$/i }).querySelector('.filter-count')).toBeNull();

    // 6. Incomplete paginated response on Cancelled clears Cancelled count to unavailable (null, never partial count or 0)
    cancelledLastKey = 'page-2-token';
    fireEvent.click(screen.getByRole('button', { name: 'Refresh List' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Cancelled$/i }).querySelector('.filter-count')).toBeNull();
    });
  });

  it('B3-F: formats CancellationDecisionModal timestamps in business-local America/New_York time instead of raw UTC', async () => {
    getAdminRequest.mockResolvedValue(
      makeAdminRecord('req-tz-1', 'CANCELLATION_REQUESTED', {
        cancellation_request_id: 'cyc-tz-1',
        cancellation_prior_status: 'ASSIGNED',
        cancellation_requested_at: '2030-01-01T10:00:00Z',
        cancellation_reason: 'Flight rescheduled',
      }),
    );

    render(
      <CancellationDecisionModal
        request={{ request_id: 'req-tz-1', client_id: 'client-1', status: 'CANCELLATION_REQUESTED' }}
        role="owner"
        timeZone="America/New_York"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByText(/Requested Jan 1, 2030, 5:00 AM EST/)).toBeInTheDocument();
    expect(screen.queryByText(/2030-01-01T10:00:00Z/)).not.toBeInTheDocument();
  });

  it('B3-G: replaces browser alert/confirm/prompt in ClientPortal with an accessible dialog, clear request acknowledgement, and tenant-neutral wording', async () => {
    getSession.mockResolvedValue(clientSession);
    getEffectiveRole.mockReturnValue('client');

    const confirmSpy = vi.spyOn(window, 'confirm');
    const promptSpy = vi.spyOn(window, 'prompt');
    const alertSpy = vi.spyOn(window, 'alert');

    const booking = {
      PK: 'REQ#client-req-1',
      SK: 'CLIENT#client-1',
      request_id: 'client-req-1',
      client_id: 'client-1',
      pet_names: 'Daisy',
      service_type: 'WALK_20MIN',
      start_date: '2027-02-10',
      selected_dates: ['2027-02-10', '2027-02-11'],
      visit_windows: ['MIDDAY'],
      completed_count: 1,
      total_occurrences: 2,
      status: 'APPROVED',
    };

    getClientRequests
      .mockResolvedValueOnce({ requests: [booking] })
      .mockResolvedValueOnce({ requests: [{ ...booking, status: 'CANCELLATION_REQUESTED' }] });
    requestCancellation.mockResolvedValueOnce({ message: 'Cancellation requested' });

    render(<ClientPortal />);
    expect(await screen.findByText('Daisy')).toBeInTheDocument();
    // Tenant-independent wording: no hardcoded "Ryan"
    expect(screen.queryByText(/\bRyan\b/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    const dialog = await screen.findByRole('dialog', { name: /Request Booking Cancellation/i });
    expect(dialog).toHaveAttribute('aria-modal', 'true');

    fireEvent.change(within(dialog).getByLabelText(/Reason for cancellation/i), {
      target: { value: 'Trip postponed by one week' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Submit Cancellation Request' }));

    await waitFor(() =>
      expect(requestCancellation).toHaveBeenCalledWith('client-req-1', 'client-1', 'Trip postponed by one week'),
    );

    const ack = await screen.findByTestId('cancellation-submitted-ack');
    expect(ack).toHaveTextContent(/Cancellation request submitted — awaiting review/i);
    expect(ack).toHaveTextContent(/Daisy/);
    expect(ack).toHaveTextContent(/not cancelled until reviewed and approved/i);
    expect(ack).toHaveTextContent(/already completed remain preserved/i);
    expect(ack.textContent).not.toMatch(/\bRyan\b/);

    expect(confirmSpy).not.toHaveBeenCalled();
    expect(promptSpy).not.toHaveBeenCalled();
    expect(alertSpy).not.toHaveBeenCalled();
  });
});
