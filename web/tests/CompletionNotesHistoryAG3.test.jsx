import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import CareCard from '../src/components/CareCard';
import { getAdminRequest } from '../src/api/client';

vi.mock('../src/api/client', () => ({
  createPaymentSession: vi.fn(),
  sendPaymentEmail: vi.fn(),
  getAdminRequest: vi.fn(),
  updateAdminRequestQuote: vi.fn(),
  sendAdminRequestQuote: vi.fn(),
  startJob: vi.fn(),
  completeJob: vi.fn(),
}));

const makeHistoricalPet = (status = 'COMPLETED', extraOrigin = {}) => ({
  pet_id: 'pet-milo',
  client_id: 'client-1',
  name: 'Milo',
  species: 'DOG',
  status,
  _originItem: {
    PK: 'REQ#req-hist-1',
    SK: 'CLIENT#client-1',
    request_id: 'req-hist-1',
    client_id: 'client-1',
    service_type: 'WALK_20MIN',
    status,
    completed_at: '2027-01-22T16:00:00Z',
    completed_by: 'sitter@example.test',
    ...extraOrigin,
  },
});

describe('AG-3 web CareCard persisted completion-note history', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('hydrates and displays persisted per-visit completion notes on COMPLETED and mixed-outcome CANCELLED bookings for authorized roles', async () => {
    getAdminRequest.mockResolvedValueOnce({
      request_id: 'req-hist-1',
      client_id: 'client-1',
      status: 'COMPLETED',
      job_completion_summary: {
        total: 2,
        completed: 2,
        jobs: [
          {
            job_id: 'job-1',
            occurrence_date: '2027-01-22',
            occurrence_index: 1,
            status: 'COMPLETED',
            completed_by: 'sitter@example.test',
            completed_at: '2027-01-22T16:00:00Z',
            visit_notes: 'Morning walk went great; took medication.',
          },
          {
            job_id: 'job-2',
            occurrence_date: '2027-01-23',
            occurrence_index: 2,
            status: 'COMPLETED',
            completed_by: 'sitter@example.test',
            completed_at: '2027-01-23T16:05:00Z',
            visit_notes: 'Second walk completed; fresh water left.',
          },
        ],
      },
    });

    const { unmount } = render(
      <CareCard
        pet={makeHistoricalPet('COMPLETED')}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="owner"
      />,
    );

    expect(getAdminRequest).toHaveBeenCalledWith('req-hist-1', 'client-1');
    expect((await screen.findAllByText(/Morning walk went great; took medication\./)).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Second walk completed; fresh water left\./).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText('No completion notes provided')).not.toBeInTheDocument();
    unmount();

    // Mixed-outcome CANCELLED booking preserves completed visit note in Visit Schedule
    getAdminRequest.mockResolvedValueOnce({
      request_id: 'req-hist-1',
      client_id: 'client-1',
      status: 'CANCELLED',
      job_completion_summary: {
        total: 2,
        completed: 1,
        jobs: [
          {
            job_id: 'job-1',
            occurrence_date: '2027-01-22',
            occurrence_index: 1,
            status: 'COMPLETED',
            completed_by: 'sitter@example.test',
            completed_at: '2027-01-22T16:00:00Z',
            visit_notes: 'Visit 1 completed before Visit 2 was cancelled.',
          },
          {
            job_id: 'job-2',
            occurrence_date: '2027-01-23',
            occurrence_index: 2,
            status: 'CANCELLED',
          },
        ],
      },
    });

    render(
      <CareCard
        pet={makeHistoricalPet('CANCELLED')}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="staff"
      />,
    );

    expect(await screen.findByText(/Visit 1 completed before Visit 2 was cancelled\./)).toBeInTheDocument();
    expect(screen.getByTestId('carecard-mixed-outcome-summary')).toHaveTextContent(
      'Partially Completed — Remaining Visit Cancelled',
    );
  });

  it('never fetches admin request details or exposes completion notes to client role', async () => {
    render(
      <CareCard
        pet={makeHistoricalPet('COMPLETED', {
          visit_notes: 'Internal completion note',
          job_completion_summary: {
            total: 1,
            completed: 1,
            jobs: [{ job_id: 'job-1', status: 'COMPLETED', visit_notes: 'Internal completion note' }],
          },
        })}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="client"
      />,
    );

    await waitFor(() => expect(getAdminRequest).not.toHaveBeenCalled());
    expect(screen.queryByText(/Internal completion note/)).not.toBeInTheDocument();
  });

  it('blocks unrelated staff from hydrating or viewing another staff member’s persisted completion notes', async () => {
    render(
      <CareCard
        pet={makeHistoricalPet('COMPLETED', {
          worker_id: 'assigned-sitter@example.test',
          visit_notes: 'Assigned sitter internal note',
          job_completion_summary: {
            total: 1,
            completed: 1,
            jobs: [
              {
                job_id: 'job-1',
                worker_id: 'assigned-sitter@example.test',
                status: 'COMPLETED',
                visit_notes: 'Assigned sitter internal note',
              },
            ],
          },
        })}
        onClose={vi.fn()}
        onUpdate={vi.fn()}
        onStatusUpdate={vi.fn()}
        userRole="staff"
        userEmail="other-sitter@example.test"
      />,
    );

    await waitFor(() => expect(getAdminRequest).not.toHaveBeenCalled());
    expect(screen.queryByText(/Assigned sitter internal note/)).not.toBeInTheDocument();
  });
});
