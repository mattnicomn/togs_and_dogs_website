import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

let mockFlag = true;
vi.mock('../src/config/featureFlags', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, isVisitReadContractEnabled: () => mockFlag };
});
vi.mock('../src/api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, getAdminVisitQueue: vi.fn(), getStaffVisitSchedule: vi.fn(), getAdminRequest: vi.fn() };
});

import MasterScheduler from '../src/components/MasterScheduler.jsx';
import * as apiClient from '../src/api/client';
import { MAX_PAGES_PER_SOURCE } from '../src/utils/schedulerInProgressIndex.js';

const today = new Date().toLocaleDateString('sv-SE');
const STARTED = '2030-01-01T15:30:00Z';
const DONE = '2030-01-01T16:00:00Z';

const booking = (rid, extra = {}) => ({
  PK: `REQ#${rid}`, SK: 'CLIENT#c1', request_id: rid, client_id: 'c1', status: 'ASSIGNED', pet_name: `Pet-${rid}`,
  client_name: 'Client', service_type: 'WALK_30MIN', start_date: today, worker_id: 'w1', ...extra,
});
const visit = (rid, jid, { state = 'IN_PROGRESS', status = 'ASSIGNED', started = STARTED, completed = null, ...extra } = {}) => ({
  job_id: jid, request_id: rid, client_id: 'c1', client_name: 'Client', pet_names: `Pet-${rid}`, service_type: 'WALK_30MIN',
  visit_date: today, window: { id: 'MORNING', known: true }, status,
  execution: { state, started_at: started, completed_at: completed }, staff: { worker_id: 'w1', worker_name: 'Sam' },
  parent: { status: 'ASSIGNED', known: true, cancellation_pending: false }, ...extra,
});
const page = (queue, visits, extra = {}) => ({ queue, complete: true, visits, next_cursor: null, total_in_range: visits.length, ...extra });

// r1 started (booking details NOT loaded), r2 not started, r3 mixed (one visit completed, one started),
// r9 started but its booking is not in the loaded list page.
const ITEMS = [booking('r1'), booking('r2'), booking('r3')];
let inProgress;
let overdue;
const installQueues = () => {
  apiClient.getAdminVisitQueue.mockImplementation(async ({ queue }) =>
    (queue === 'in_progress' ? inProgress() : overdue()));
};

function renderScheduler(props = {}) {
  const onSelectPet = vi.fn();
  const utils = render(<MasterScheduler items={ITEMS} onReview={() => {}} onSelectPet={onSelectPet} staffList={[]}
                                        role="owner" userEmail="owner@example.test" refreshKey={0} {...props} />);
  return { ...utils, onSelectPet };
}
const chooseInProgress = () => fireEvent.change(screen.getByDisplayValue('All Active'), { target: { value: 'IN_PROGRESS' } });
const timeline = () => document.querySelector('.timeline-container');
const listedIds = () => [...timeline().querySelectorAll('[data-testid^="scheduler-row-"]')]
  .map((el) => el.getAttribute('data-testid').replace('scheduler-row-', '')).sort();
const queueCalls = (queue) => apiClient.getAdminVisitQueue.mock.calls.filter(([p]) => p.queue === queue);

beforeEach(() => {
  vi.clearAllMocks();
  mockFlag = true;
  inProgress = async () => page('in_progress', [
    visit('r1', 'j1'),
    visit('r3', 'j3b'),
    visit('r9', 'j9'),
    visit('r2', 'j2x', { state: 'COMPLETED', status: 'COMPLETED', completed: DONE }),   // never in progress
    visit('r2', 'j2y', { completed: DONE }),                                            // finished: excluded
    visit('r2', 'j2z', { state: 'UNKNOWN' }),                                           // server cannot confirm: excluded
  ]);
  overdue = async () => page('overdue_in_progress', []);
  installQueues();
});
afterEach(() => vi.restoreAllMocks());

describe('Master Scheduler In Progress from the #116 visit contract', () => {
  it('shows started visits on initial load without opening any booking, in one bounded read per queue', async () => {
    renderScheduler();
    expect(await within(timeline()).findByTestId('scheduler-in-progress-r1')).toHaveTextContent('In progress · 1 visit');
    expect(within(timeline()).getByTestId('scheduler-in-progress-r3')).toBeInTheDocument();
    expect(within(timeline()).queryByTestId('scheduler-in-progress-r2')).not.toBeInTheDocument();
    expect(queueCalls('in_progress')).toHaveLength(1);
    expect(queueCalls('overdue_in_progress')).toHaveLength(1);
    expect(apiClient.getAdminRequest).not.toHaveBeenCalled();   // no per-booking reads

    chooseInProgress();
    expect(listedIds()).toEqual(['r1', 'r3', 'r9']);               // r9: booking outside the loaded list
    expect(screen.getByTestId('scheduler-visit-count')).toHaveTextContent('3 Visits');
  });

  it('re-reads on refresh: a completed visit leaves the list', async () => {
    const { rerender, onSelectPet } = renderScheduler();
    await within(timeline()).findByTestId('scheduler-in-progress-r1');
    chooseInProgress();
    inProgress = async () => page('in_progress', [visit('r3', 'j3b'), visit('r9', 'j9'),
                                                  visit('r1', 'j1', { state: 'COMPLETED', status: 'COMPLETED', completed: DONE })]);
    rerender(<MasterScheduler items={ITEMS} onReview={() => {}} onSelectPet={onSelectPet} staffList={[]}
                              role="owner" userEmail="owner@example.test" refreshKey={1} />);
    await waitFor(() => expect(listedIds()).toEqual(['r3', 'r9']));
    expect(queueCalls('in_progress')).toHaveLength(2);
  });

  it('re-reads on refresh: a cancelled visit leaves the list and its mixed booking stays correct', async () => {
    const { rerender, onSelectPet } = renderScheduler();
    await within(timeline()).findByTestId('scheduler-in-progress-r3');
    chooseInProgress();
    inProgress = async () => page('in_progress', [visit('r1', 'j1'), visit('r3', 'j3a'), visit('r3', 'j3b'),
                                                  visit('r9', 'j9', { state: 'CANCELLED', status: 'CANCELLED', started: null })]);
    rerender(<MasterScheduler items={ITEMS} onReview={() => {}} onSelectPet={onSelectPet} staffList={[]}
                              role="owner" userEmail="owner@example.test" refreshKey={2} />);
    await waitFor(() => expect(listedIds()).toEqual(['r1', 'r3']));
    expect(within(timeline()).getByTestId('scheduler-in-progress-r3')).toHaveTextContent('In progress · 2 visits');
  });

  it('lists an in-progress visit of a booking that began before the day view', async () => {
    renderScheduler({ items: [booking('r1', { start_date: '2029-12-30' }), booking('r2')] });
    chooseInProgress();
    await waitFor(() => expect(listedIds()).toEqual(['r1', 'r3', 'r9']));
  });

  it('follows next_cursor pages and includes overdue unfinished visits', async () => {
    inProgress = vi.fn(async () => page('in_progress', [visit('r1', 'j1')], { next_cursor: 'c1' }));
    apiClient.getAdminVisitQueue.mockImplementation(async ({ queue, cursor }) => {
      if (queue === 'overdue_in_progress') return page('overdue_in_progress', [visit('r2', 'j2old')]);
      return cursor === 'c1' ? page('in_progress', [visit('r3', 'j3b')]) : page('in_progress', [visit('r1', 'j1')], { next_cursor: 'c1' });
    });
    renderScheduler();
    await within(timeline()).findByTestId('scheduler-in-progress-r3');
    chooseInProgress();
    expect(listedIds()).toEqual(['r1', 'r2', 'r3']);
    expect(queueCalls('in_progress').map(([p]) => p.cursor)).toEqual([null, 'c1']);
  });

  it.each([
    ['an incomplete page', async () => ({ queue: 'in_progress', complete: false, reason: 'READ_LIMIT_REACHED', visits: [], next_cursor: null }), 'READ_LIMIT_REACHED'],
    ['a failed read', async () => { throw Object.assign(new Error('boom'), { status: 500 }); }, 'READ_FAILED'],
    ['an older backend response', async () => ({ requests: [], lastKey: null }), 'INCOMPATIBLE_VISIT_RESPONSE'],
  ])('shows unavailable, never zero visits, for %s', async (_label, impl, reason) => {
    inProgress = impl;
    renderScheduler();
    chooseInProgress();
    expect(await screen.findByTestId('scheduler-in-progress-unavailable')).toHaveTextContent(reason);
    expect(screen.getByTestId('scheduler-visit-count')).toHaveTextContent('Unavailable Visits');
    expect(screen.queryByText('No matching visits found.')).not.toBeInTheDocument();
    expect(listedIds()).toEqual([]);
  });

  it('stops at the page budget and reports unavailable', async () => {
    apiClient.getAdminVisitQueue.mockImplementation(async ({ queue, cursor }) =>
      page(queue, [visit('r1', `j-${cursor || 0}`)], { next_cursor: `c${Number(String(cursor || 'c0').slice(1)) + 1}` }));
    renderScheduler();
    chooseInProgress();
    expect(await screen.findByTestId('scheduler-in-progress-unavailable')).toHaveTextContent('PAGE_LIMIT_REACHED');
    expect(queueCalls('in_progress')).toHaveLength(MAX_PAGES_PER_SOURCE);
  });

  it('shows loading (not zero) while the read is pending', async () => {
    let release;
    inProgress = () => new Promise((r) => { release = () => r(page('in_progress', [visit('r1', 'j1')])); });
    renderScheduler();
    chooseInProgress();
    expect(screen.getByTestId('scheduler-in-progress-loading')).toBeInTheDocument();
    expect(screen.getByTestId('scheduler-visit-count')).toHaveTextContent('… Visits');
    await act(async () => release());
    await waitFor(() => expect(listedIds()).toEqual(['r1']));
  });

  it('staff use their own server-scoped schedule; a row without a booking client id does not open', async () => {
    apiClient.getStaffVisitSchedule.mockImplementation(async ({ scope }) =>
      (scope === 'today' ? { scope, complete: true, next_cursor: null, visits: [visit('r9', 'j9', { client_id: undefined })] }
                         : { scope, complete: true, next_cursor: null, visits: [] }));
    const { onSelectPet } = renderScheduler({ role: 'staff', userEmail: 'w1' });
    chooseInProgress();
    await waitFor(() => expect(listedIds()).toEqual(['r9']));
    expect(apiClient.getAdminVisitQueue).not.toHaveBeenCalled();
    expect(apiClient.getStaffVisitSchedule.mock.calls.map(([p]) => p.scope)).toEqual(['today', 'overdue']);
    fireEvent.click(within(timeline()).getByTestId('scheduler-row-r9'));
    expect(onSelectPet).not.toHaveBeenCalled();
  });

  it('makes no visit-contract requests when the flag is off or the role has no visit reads', async () => {
    mockFlag = false;
    const { unmount } = renderScheduler({
      items: [booking('r1', { job_completion_summary: { jobs: [{ job_id: 'j1', status: 'ASSIGNED', started_at: STARTED }] } }), booking('r2')],
    });
    chooseInProgress();
    expect(listedIds()).toEqual(['r1']);                             // loaded-details fallback (#126)
    unmount();
    mockFlag = true;
    renderScheduler({ role: 'client' });
    chooseInProgress();
    expect(listedIds()).toEqual([]);
    expect(apiClient.getAdminVisitQueue).not.toHaveBeenCalled();
    expect(apiClient.getStaffVisitSchedule).not.toHaveBeenCalled();
  });
});
