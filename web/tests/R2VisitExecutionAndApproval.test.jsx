import { describe, test, expect, beforeEach, vi } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import VisitExecutionPanel from '../src/components/VisitExecutionPanel.jsx';
import { isMeetGreetBlock } from '../src/utils/approvalErrors';
import { getAdminRequest, startJob, completeJob } from '../src/api/client';

vi.mock('../src/api/client', () => ({
  getAdminRequest: vi.fn(),
  startJob: vi.fn(),
  completeJob: vi.fn(),
}));

const request = { PK: 'REQ#req-1', SK: 'CLIENT#client-1', request_id: 'req-1', client_id: 'client-1', status: 'ASSIGNED' };
const detail = (jobs) => ({ ...request, job_completion_summary: { jobs } });
const job = (over = {}) => ({ job_id: 'job-1', request_id: 'req-1', status: 'ASSIGNED', occurrence_index: 1,
  occurrence_date: '2030-01-05', worker_name: 'Sam', ...over });

describe('R2 VisitExecutionPanel', () => {
  beforeEach(() => vi.resetAllMocks());

  test('client role sees nothing', () => {
    const { container } = render(<VisitExecutionPanel request={request} userRole="client" />);
    expect(container).toBeEmptyDOMElement();
  });

  test('staff starts then completes the exact visit', async () => {
    getAdminRequest.mockResolvedValueOnce(detail([job()]))
      // B2: the backend records Start as started_at and keeps the job ASSIGNED.
      .mockResolvedValueOnce(detail([job({ started_at: '2030-01-05T09:00:00Z', status: 'ASSIGNED' })]))
      .mockResolvedValueOnce(detail([job({ status: 'COMPLETED' })]));
    startJob.mockResolvedValue({});
    completeJob.mockResolvedValue({});
    render(<VisitExecutionPanel request={request} userRole="staff" />);
    fireEvent.click(await screen.findByRole('button', { name: /Start Visit 1/ }));
    await waitFor(() => expect(startJob).toHaveBeenCalledWith('job-1', 'req-1'));
    expect(await screen.findByText(/In Progress/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Start Visit 1/ })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Visit notes (optional)'), { target: { value: ' Fed and walked ' } });
    fireEvent.click(screen.getByRole('button', { name: /Complete Visit 1/ }));
    await waitFor(() => expect(completeJob).toHaveBeenCalledWith('job-1', 'req-1', ' Fed and walked '));
    expect(await screen.findByText(/Completed/)).toBeInTheDocument();
    expect(getAdminRequest).toHaveBeenCalledWith('req-1', 'client-1');
  });

  test('double click sends one request', async () => {
    getAdminRequest.mockResolvedValue(detail([job()]));
    let release;
    startJob.mockImplementation(() => new Promise((r) => { release = r; }));
    render(<VisitExecutionPanel request={request} userRole="staff" />);
    const btn = await screen.findByRole('button', { name: /Start Visit 1/ });
    fireEvent.click(btn);
    fireEvent.click(btn);
    expect(startJob).toHaveBeenCalledTimes(1);
    release({});
    await waitFor(() => expect(getAdminRequest).toHaveBeenCalledTimes(2));
  });

  test('403 for a visit assigned to someone else is explained', async () => {
    getAdminRequest.mockResolvedValue(detail([job()]));
    startJob.mockRejectedValue(Object.assign(new Error('You can only start visits assigned to you.'), { status: 403 }));
    render(<VisitExecutionPanel request={request} userRole="staff" />);
    fireEvent.click(await screen.findByRole('button', { name: /Start Visit 1/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('assigned to you');
  });

  test('a load failure offers retry', async () => {
    getAdminRequest.mockRejectedValueOnce(Object.assign(new Error('x'), { status: 500 }))
      .mockResolvedValueOnce(detail([job()]));
    render(<VisitExecutionPanel request={request} userRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: /Start Visit 1/ })).toBeInTheDocument();
  });
});

describe('R2 approval error mapping', () => {
  test.each([
    ['APPROVAL_BLOCKED_MEET_GREET', '', true],
    ['APPROVAL_BLOCKED_QUOTE', "The client's Meet & Greet must be marked completed", false],
    [null, 'Meet & Greet must be marked completed before this request can move forward to Approved.', true],
    [undefined, 'Meet-and-Greet required for new clients.', true],
    [null, 'Quote must be accepted', false],
  ])('code=%s message=%s -> %s', (code, message, expected) => {
    expect(isMeetGreetBlock(code, message)).toBe(expected);
  });
});
