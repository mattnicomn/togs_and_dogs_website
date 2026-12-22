import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import b3Fixtures from '../../shared/fixtures/b3-visit-reads.json';

let mockVisitContractFlag = false;

vi.mock('../src/config/featureFlags', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    isVisitReadContractEnabled: () => mockVisitContractFlag,
  };
});

vi.mock('../src/api/auth', () => ({
  signIn: vi.fn(),
  forgotPassword: vi.fn(),
  confirmForgotPassword: vi.fn(),
  getSession: vi.fn(),
  getEffectiveRole: vi.fn(),
  getIdToken: vi.fn().mockResolvedValue('mock-token'),
}));

vi.mock('../src/api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getAdminRequests: vi.fn(),
    getAdminRequest: vi.fn(),
    getAdminVisitQueue: vi.fn(),
    getAdminVisitCounts: vi.fn(),
    getAdminCancellationRequests: vi.fn(),
    getStaffVisitSchedule: vi.fn(),
    getClientRequests: vi.fn(),
    getClientBookingVisits: vi.fn(),
    requestCancellation: vi.fn(),
    processCancellationDecision: vi.fn(),
    reviewRequest: vi.fn(),
    assignWorker: vi.fn(),
    startJob: vi.fn(),
    completeJob: vi.fn(),
    getGoogleStatus: vi.fn(),
    getStaff: vi.fn(),
    getClients: vi.fn(),
    getTenantInfo: vi.fn(),
    getPet: vi.fn(),
    getClientQuote: vi.fn().mockResolvedValue({ quote: null }),
  };
});

import AdminDashboard from '../src/components/AdminDashboard';
import CareCard from '../src/components/CareCard';
import ClientPortal from '../src/components/ClientPortal';
import { resolveVisitReadContractEnabled } from '../src/config/featureFlags';
import { summarizeLinkedVisitHistory } from '../src/utils/visitHistorySummary';
import { getEffectiveRole, getSession } from '../src/api/auth';
import * as apiClient from '../src/api/client';

window.HTMLElement.prototype.scrollIntoView = vi.fn();

const makeSession = (email, sub = 'sub-1', name = 'Test User') => ({
  getIdToken: () => ({
    payload: { email, sub, name },
  }),
});

describe('AG-4B Web live screen integration for PR #114 rev 4 / PR #116 visit contract', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockVisitContractFlag = false;
    apiClient.getAdminRequests.mockResolvedValue({ requests: [], lastKey: null });
    apiClient.getStaff.mockResolvedValue({
      staff: [{ staff_id: 's1', display_name: 'Sam Mock', email: 'staff-mock-1@example.test', is_assignable: true, is_active: true }],
    });
    apiClient.getClients.mockResolvedValue({ clients: [] });
    apiClient.getGoogleStatus.mockResolvedValue({ status: 'CONNECTED' });
    apiClient.getTenantInfo.mockResolvedValue({
      company_id: 'tenant-mock',
      display_name: 'Northstar Pet Care',
      timezone: 'America/New_York',
    });
    apiClient.getPet.mockResolvedValue({ pet_id: 'pet-1', client_id: 'client-mock-01', name: 'Rex', species: 'DOG' });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('defaults VITE_B3_VISIT_READ_CONTRACT to OFF and produces zero contract requests across AdminDashboard and ClientPortal when disabled', async () => {
    expect(resolveVisitReadContractEnabled(undefined)).toBe(false);
    expect(resolveVisitReadContractEnabled('false')).toBe(false);
    expect(resolveVisitReadContractEnabled('TRUE')).toBe(false);
    expect(resolveVisitReadContractEnabled('1')).toBe(false);
    expect(resolveVisitReadContractEnabled('true')).toBe(true);

    getSession.mockResolvedValue(makeSession('owner@example.test'));
    getEffectiveRole.mockReturnValue('owner');

    const { unmount } = render(<AdminDashboard />);
    expect(await screen.findByText('Northstar Pet Care')).toBeInTheDocument();
    expect(screen.queryByTestId('visit-contract-queues-panel')).not.toBeInTheDocument();
    expect(apiClient.getAdminVisitCounts).not.toHaveBeenCalled();
    expect(apiClient.getAdminVisitQueue).not.toHaveBeenCalled();
    expect(apiClient.getAdminCancellationRequests).not.toHaveBeenCalled();
    expect(apiClient.getStaffVisitSchedule).not.toHaveBeenCalled();
    unmount();

    getSession.mockResolvedValue(makeSession('client@example.test'));
    getEffectiveRole.mockReturnValue('client');
    apiClient.getClientRequests.mockResolvedValue({
      requests: [
        {
          PK: 'REQ#req-mock-0001',
          SK: 'CLIENT#client-1',
          request_id: 'req-mock-0001',
          client_id: 'client-1',
          pet_names: 'Rex',
          service_type: 'WALK_20MIN',
          start_date: '2027-01-12',
          selected_dates: ['2027-01-12', '2027-01-16'],
          visit_windows: ['MIDDAY'],
          status: 'CANCELLED',
        },
      ],
    });

    render(<ClientPortal />);
    expect(await screen.findByText('Rex')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /View Visit Schedule & History/i })).not.toBeInTheDocument();
    expect(apiClient.getClientBookingVisits).not.toHaveBeenCalled();
  });

  it('connects AdminDashboard owner view to rev 4 queues, separate cancellation counts, unknown/incomplete states, pagination, exact-visit CareCard selection, and post-mutation refresh', async () => {
    mockVisitContractFlag = true;
    getSession.mockResolvedValue(makeSession('owner@example.test'));
    getEffectiveRole.mockReturnValue('owner');

    const page2Payload = {
      ...b3Fixtures.admin_queue_assigned_page_1,
      next_cursor: null,
      visits: [
        {
          ...b3Fixtures.admin_queue_assigned_page_1.visits[0],
          job_id: 'job-mock-0003',
          pet_names: 'Buster',
          visit_date: '2027-01-22',
        },
      ],
    };

    apiClient.getAdminVisitCounts.mockResolvedValue(b3Fixtures.admin_counts);
    apiClient.getAdminVisitQueue.mockImplementation(async ({ queue, cursor }) => {
      if (queue === 'assigned' && cursor) return page2Payload;
      if (queue === 'assigned') return b3Fixtures.admin_queue_assigned_page_1;
      if (queue === 'overdue_in_progress') return b3Fixtures.admin_queue_overdue_in_progress;
      if (queue === 'completed') return b3Fixtures.admin_queue_incomplete;
      return { queue, complete: true, total_in_range: 0, next_cursor: null, visits: [] };
    });
    apiClient.getAdminCancellationRequests.mockResolvedValue(b3Fixtures.admin_cancellation_requests);

    render(<AdminDashboard />);
    const panel = await screen.findByTestId('visit-contract-queues-panel');

    // Accurate counts: unknown counts display Unavailable (never 0), and Cancellation Requests (2) is separate from Affected Pending Visits (Unavailable)
    const countsBox = await within(panel).findByTestId('visit-contract-counts-summary');
    expect(countsBox).toHaveTextContent('Assigned: 3');
    expect(countsBox).toHaveTextContent('Overdue Unfinished: 1');
    expect(countsBox).toHaveTextContent('Completed: Unavailable');
    expect(countsBox).toHaveTextContent('Cancelled: 0');
    expect(countsBox).toHaveTextContent('Cancellation Requests: 2');
    expect(countsBox).toHaveTextContent('Affected Pending Visits: Unavailable');

    // Chronological assigned visits with pending parent cancellation distinct from individual visit execution state
    expect(await within(panel).findByTestId('contract-visit-row-job-mock-0001')).toBeInTheDocument();
    const pendingCancelVisitRow = within(panel).getByTestId('contract-visit-row-job-mock-0002');
    expect(within(pendingCancelVisitRow).getByText('Not Started')).toBeInTheDocument();
    expect(within(pendingCancelVisitRow).getByTestId('visit-cancellation-pending-job-mock-0002')).toHaveTextContent(
      'Booking Cancellation Pending',
    );

    // Cursor pagination appends next page
    fireEvent.click(within(panel).getByRole('button', { name: 'Load More Visits' }));
    expect(await within(panel).findByTestId('contract-visit-row-job-mock-0003')).toHaveTextContent('Buster');

    // Overdue Unfinished queue visibility
    fireEvent.click(within(panel).getByRole('tab', { name: /Overdue Unfinished/i }));
    expect(await within(panel).findByTestId('contract-visit-row-job-mock-0012')).toHaveTextContent('Milo');

    // Incomplete response (READ_LIMIT_REACHED) surfaces warning alert and never renders empty-zero state
    fireEvent.click(within(panel).getByRole('tab', { name: /Completed Visits/i }));
    expect(await within(panel).findByTestId('visit-contract-incomplete-alert')).toHaveTextContent('READ_LIMIT_REACHED');
    expect(within(panel).queryByTestId('visit-contract-empty-zero')).not.toBeInTheDocument();

    // Pending Cancellation Decisions tab + live CancellationDecisionModal integration + post-mutation refresh
    fireEvent.click(within(panel).getByRole('tab', { name: /Pending Cancellation Decisions/i }));
    const decisionRow = await within(panel).findByTestId('contract-cancel-decision-req-mock-0007');
    expect(decisionRow).toHaveTextContent('No active visits remain');

    const pendingRecord = {
      PK: 'REQ#req-mock-0007',
      SK: 'CLIENT#client-mock-03',
      request_id: 'req-mock-0007',
      client_id: 'client-mock-03',
      status: 'CANCELLATION_REQUESTED',
      cancellation_request_id: 'cyc-mock-7',
      cancellation_prior_status: 'ASSIGNED',
      cancellation_requested_at: '2027-01-17T15:00:00Z',
    };
    apiClient.getAdminRequest
      .mockResolvedValueOnce(pendingRecord) // modal initial read
      .mockResolvedValueOnce(pendingRecord) // pre-submit check
      .mockResolvedValueOnce({ ...pendingRecord, status: 'CANCELLED' }); // post-submit reconcile
    apiClient.processCancellationDecision.mockResolvedValueOnce({ message: 'Cancellation approved.' });

    const countsCallsBeforeDecision = apiClient.getAdminVisitCounts.mock.calls.length;
    fireEvent.click(within(decisionRow).getByRole('button', { name: 'Decide Cancellation' }));
    const modal = await screen.findByTestId('cancellation-decision-modal');
    fireEvent.click(await within(modal).findByRole('button', { name: 'Approve Cancellation' }));
    fireEvent.click(await within(modal).findByRole('button', { name: 'Confirm Approve Cancellation' }));
    expect(await within(modal).findByText(/Latest status: Cancelled\./i)).toBeInTheDocument();
    fireEvent.click(within(modal).getByRole('button', { name: 'Close' }));

    await waitFor(() => {
      expect(apiClient.getAdminVisitCounts.mock.calls.length).toBeGreaterThan(countsCallsBeforeDecision);
    });

    // Exact-visit selection into CareCard / VisitExecutionPanel and post-execution queue refresh
    fireEvent.click(within(panel).getByRole('tab', { name: /^Assigned Visits/i }));
    const row2 = await within(panel).findByTestId('contract-visit-row-job-mock-0002');
    const fullBookingDetail = {
      PK: 'REQ#req-mock-0001',
      SK: 'CLIENT#client-mock-01',
      request_id: 'req-mock-0001',
      client_id: 'client-mock-01',
      client_name: 'Pat Example',
      pet_names: 'Rex',
      pet_ids: ['pet-1'],
      service_type: 'WALK_20MIN',
      status: 'ASSIGNED',
      job_ids: ['job-mock-0001', 'job-mock-0002'],
      job_completion_summary: {
        total: 2,
        jobs: [
          { job_id: 'job-mock-0001', request_id: 'req-mock-0001', occurrence_index: 1, occurrence_date: '2027-01-21', status: 'CANCELLED' },
          { job_id: 'job-mock-0002', request_id: 'req-mock-0001', occurrence_index: 2, occurrence_date: '2027-01-21', status: 'IN_PROGRESS', started_at: '2027-01-21T15:35:00Z' },
        ],
      },
    };
    apiClient.getAdminRequest.mockResolvedValue(fullBookingDetail);
    apiClient.completeJob.mockResolvedValueOnce({ status: 'COMPLETED' });

    fireEvent.click(within(row2).getByRole('button', { name: 'Open Booking' }));
    const execPanel = await screen.findByTestId('visit-execution-panel');
    // The panel first renders "Loading visits…" while it reads the booking's visits; await the rows.
    const cancelledVisitItem = await within(execPanel).findByTestId('visit-row-job-mock-0001');
    const selectedVisitItem = within(execPanel).getByTestId('visit-row-job-mock-0002');
    expect(cancelledVisitItem).toHaveTextContent('Cancelled');
    expect(within(cancelledVisitItem).queryByRole('button')).not.toBeInTheDocument();
    expect(selectedVisitItem).toHaveAttribute('data-selected-visit', 'true');
    expect(selectedVisitItem).toHaveTextContent('Selected Visit');

    const queueCallsBeforeComplete = apiClient.getAdminVisitQueue.mock.calls.length;
    fireEvent.click(within(selectedVisitItem).getByRole('button', { name: /Complete Visit 2/i }));
    await waitFor(() => {
      expect(apiClient.completeJob).toHaveBeenCalledWith('job-mock-0002', 'req-mock-0001', '');
      expect(apiClient.getAdminVisitQueue.mock.calls.length).toBeGreaterThan(queueCallsBeforeComplete);
    });
  });

  it('connects AdminDashboard staff view to Today (Ongoing + Today + Overdue banner), Overdue, Upcoming, and History with note privacy', async () => {
    mockVisitContractFlag = true;
    getSession.mockResolvedValue(makeSession('staff-mock-2@example.test', 'staff-sub-2', 'Alex Mock'));
    getEffectiveRole.mockReturnValue('staff');

    const combinedTodayPayload = {
      ...b3Fixtures.staff_today,
      visits: [
        ...b3Fixtures.staff_today_overnight_after_midnight.visits,
        ...b3Fixtures.staff_today.visits,
      ],
    };

    apiClient.getStaffVisitSchedule.mockImplementation(async ({ scope }) => {
      if (scope === 'today') return combinedTodayPayload;
      if (scope === 'overdue') return b3Fixtures.staff_overdue;
      if (scope === 'history') return b3Fixtures.staff_history;
      return { scope: 'upcoming', complete: true, total_in_range: 0, next_cursor: null, visits: [] };
    });

    const { unmount } = render(<AdminDashboard />);
    const panel = await screen.findByTestId('visit-contract-queues-panel');
    expect(within(panel).getByText('My Visit Schedule')).toBeInTheDocument();

    // Overdue banner + Ongoing overnight visit + Scheduled Today visits
    const overdueBanner = await within(panel).findByTestId('staff-overdue-banner');
    expect(overdueBanner).toHaveTextContent('1 overdue started visit awaiting completion');
    expect(within(panel).getByTestId('staff-ongoing-section')).toHaveTextContent('Pepper');
    expect(within(panel).getByTestId('staff-today-section')).toHaveTextContent('Luna');
    expect(within(panel).getByText(/Start blocked while booking cancellation is pending review/i)).toBeInTheDocument();

    // Banner button navigates to Overdue scope
    fireEvent.click(within(overdueBanner).getByRole('button', { name: 'View Overdue Visits' }));
    expect(await within(panel).findByTestId('contract-visit-row-job-mock-0012')).toBeInTheDocument();

    // Upcoming empty-zero state
    fireEvent.click(within(panel).getByRole('tab', { name: /^Upcoming$/i }));
    expect(await within(panel).findByTestId('visit-contract-empty-zero')).toBeInTheDocument();

    // History: assigned/completing staff sees own completion note + future-dated cancelled visit
    fireEvent.click(within(panel).getByRole('tab', { name: /^History$/i }));
    expect(await within(panel).findByTestId('contract-visit-row-job-mock-0031')).toHaveTextContent('Mock internal note.');
    expect(within(panel).getByTestId('contract-visit-row-job-mock-0032')).toHaveTextContent('2027-02-02');
    unmount();

    // Unrelated staff member must NEVER see another staff member's internal completion note
    getSession.mockResolvedValue(makeSession('unrelated-staff@example.test', 'staff-sub-9', 'Other Staff'));
    render(<AdminDashboard />);
    const otherPanel = await screen.findByTestId('visit-contract-queues-panel');
    fireEvent.click(within(otherPanel).getByRole('tab', { name: /^History$/i }));
    expect(await within(otherPanel).findByTestId('contract-visit-row-job-mock-0031')).toBeInTheDocument();
    expect(within(otherPanel).queryByText(/Mock internal note\./)).not.toBeInTheDocument();
  });

  it('connects ClientPortal to per-visit chronological history with strict privacy allowlist and refreshes after cancellation mutation, and verifies complete linked visits in CareCard', async () => {
    mockVisitContractFlag = true;
    getSession.mockResolvedValue(makeSession('client@example.test', 'client-sub-1', 'Pat Example'));
    getEffectiveRole.mockReturnValue('client');

    const activeBooking = {
      PK: 'REQ#req-mock-0001',
      SK: 'CLIENT#client-1',
      request_id: 'req-mock-0001',
      client_id: 'client-1',
      pet_names: 'Rex',
      service_type: 'WALK_20MIN',
      start_date: '2027-01-12',
      selected_dates: ['2027-01-12', '2027-01-16'],
      visit_windows: ['MIDDAY'],
      completed_count: 1,
      total_occurrences: 2,
      status: 'ASSIGNED',
    };

    apiClient.getClientRequests
      .mockResolvedValueOnce({ requests: [activeBooking] })
      .mockResolvedValueOnce({ requests: [{ ...activeBooking, status: 'CANCELLATION_REQUESTED' }] });

    apiClient.getClientBookingVisits
      .mockResolvedValueOnce({
        ...b3Fixtures.client_booking_visits,
        booking_status: 'ASSIGNED',
        summary: { total: 2, completed: 1, cancelled: 0, not_started: 1, in_progress: 0, outcome: 'ACTIVE' },
        visits: [
          {
            ...b3Fixtures.client_booking_visits.visits[0],
            visit_notes: 'SECRET_INTERNAL_NOTE',
            worker_id: 'staff-mock-1@example.test',
          },
          {
            ...b3Fixtures.client_booking_visits.visits[1],
            outcome: 'SCHEDULED',
            visit_notes: 'SECRET_INTERNAL_NOTE_2',
          },
        ],
      })
      .mockResolvedValueOnce(b3Fixtures.client_booking_visits);

    apiClient.requestCancellation.mockResolvedValueOnce({ message: 'Submitted' });

    const { unmount } = render(<ClientPortal />);
    const toggleBtn = await screen.findByRole('button', { name: 'View Visit Schedule & History' });
    fireEvent.click(toggleBtn);

    const historyBox = screen.getByTestId('client-visit-history-req-mock-0001');
    expect(await within(historyBox).findByText('Active Visits Scheduled')).toBeInTheDocument();
    expect(historyBox).toHaveTextContent('Sitter: Sam');
    expect(historyBox).not.toHaveTextContent('SECRET_INTERNAL_NOTE');
    expect(historyBox).not.toHaveTextContent('staff-mock-1@example.test');

    // Submitting a cancellation request triggers booking refresh and reloads open visit history
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    const dialog = await screen.findByRole('dialog', { name: /Request Booking Cancellation/i });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Submit Cancellation Request' }));

    await waitFor(() => expect(apiClient.getClientBookingVisits).toHaveBeenCalledTimes(2));
    expect(await within(historyBox).findByText('Partially Completed — Remaining Visit Cancelled')).toBeInTheDocument();
    unmount();

    // CareCard mixed-outcome verification fails closed when linked visits are only partially hydrated
    expect(
      summarizeLinkedVisitHistory(
        { job_ids: ['job-1', 'job-2'] },
        { total: 2, jobs: [{ job_id: 'job-1', status: 'COMPLETED' }] },
      ).isVerified,
    ).toBe(false);

    render(
      <CareCard
        pet={{
          pet_id: 'pet-1',
          client_id: 'client-1',
          name: 'Rex',
          status: 'CANCELLED',
          _originItem: {
            PK: 'REQ#req-unverified',
            SK: 'CLIENT#client-1',
            request_id: 'req-unverified',
            client_id: 'client-1',
            status: 'CANCELLED',
            job_ids: ['job-1', 'job-2'],
            job_completion_summary: {
              total: 2,
              jobs: [{ job_id: 'job-1', occurrence_date: '2027-01-12', status: 'COMPLETED' }],
            },
          },
        }}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="owner"
      />,
    );

    expect(screen.getByTestId('carecard-visit-history-unverified')).toBeInTheDocument();
    expect(screen.queryByTestId('carecard-mixed-outcome-summary')).not.toBeInTheDocument();
  });
});
