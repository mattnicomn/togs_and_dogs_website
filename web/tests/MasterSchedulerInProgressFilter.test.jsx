import { describe, test, expect } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import MasterScheduler from '../src/components/MasterScheduler.jsx';
import { isVisitInProgress, bookingHasVisitInProgress } from '../src/utils/schedulerVisitState.js';

const today = new Date().toLocaleDateString('sv-SE');
const STARTED = '2030-01-01T15:30:00Z';
const DONE = '2030-01-01T16:00:00Z';

const visit = (job_id, status, extra = {}) => ({ job_id, status, ...extra });
const booking = (n, jobs, extra = {}) => ({
  PK: `REQ#r${n}`, SK: 'CLIENT#c1', request_id: `r${n}`, status: 'ASSIGNED', pet_name: `Pet${n}`,
  client_name: 'Client', service_type: 'WALK_30MIN', start_date: today, worker_id: 'w1',
  ...(jobs ? { job_completion_summary: { total: jobs.length, jobs } } : {}),
  ...extra,
});

const ITEMS = [
  booking(1, [visit('a', 'ASSIGNED', { started_at: STARTED })]),                                  // started
  booking(2, [visit('a', 'COMPLETED', { started_at: STARTED, completed_at: DONE })]),             // completed
  booking(3, [visit('a', 'CANCELLED')]),                                                           // cancelled
  booking(4, [visit('a', 'ASSIGNED')]),                                                            // not started
  booking(5, [visit('a', 'COMPLETED', { started_at: STARTED, completed_at: DONE }),
              visit('b', 'ASSIGNED', { started_at: STARTED })]),                                   // mixed: one started
  booking(6, [visit('a', 'COMPLETED', { completed_at: DONE }), visit('b', 'CANCELLED')]),          // mixed: none started
  booking(7, [visit('a', 'CANCELLED'), visit('b', 'ASSIGNED')]),                                   // mixed: none started
  booking(8, null),                                                                                // no visit details
  booking(9, null, { status: 'IN_PROGRESS' }),                                                     // legacy stored status
];

function renderAndFilter(value) {
  render(<MasterScheduler items={ITEMS} onReview={() => {}} onSelectPet={() => {}} staffList={[]} />);
  fireEvent.change(screen.getByDisplayValue('All Active'), { target: { value } });
  const timeline = document.querySelector('.timeline-container');
  return within(timeline).queryAllByText(/^Pet\d$/).map((el) => el.textContent).sort();
}

describe('Master Scheduler In Progress filter uses execution state, not a stored status', () => {
  test('lists only bookings with a started, unfinished ASSIGNED visit (single and mixed)', () => {
    expect(renderAndFilter('IN_PROGRESS')).toEqual(['Pet1', 'Pet5']);
  });

  test('other status filters are unchanged (exact stored status)', () => {
    expect(renderAndFilter('ASSIGNED')).toEqual(['Pet1', 'Pet2', 'Pet3', 'Pet4', 'Pet5', 'Pet6', 'Pet7', 'Pet8']);
  });
});

describe('isVisitInProgress', () => {
  test.each([
    ['started', visit('a', 'ASSIGNED', { started_at: STARTED }), true],
    ['lowercase status', visit('a', 'assigned', { started_at: STARTED }), true],
    ['not started', visit('a', 'ASSIGNED'), false],
    ['blank start', visit('a', 'ASSIGNED', { started_at: '' }), false],
    ['invalid start', visit('a', 'ASSIGNED', { started_at: 'not-a-date' }), false],
    ['started and completed', visit('a', 'ASSIGNED', { started_at: STARTED, completed_at: DONE }), false],
    ['completed', visit('a', 'COMPLETED', { started_at: STARTED, completed_at: DONE }), false],
    ['cancelled after start data', visit('a', 'CANCELLED', { started_at: STARTED }), false],
    ['legacy stored IN_PROGRESS', visit('a', 'IN_PROGRESS', { started_at: STARTED }), false],
    ['unassigned with start data', visit('a', 'JOB_CREATED', { started_at: STARTED }), false],
    ['missing', null, false],
  ])('%s', (_label, v, expected) => {
    expect(isVisitInProgress(v)).toBe(expected);
  });
});

describe('bookingHasVisitInProgress', () => {
  test('fails closed without loaded visit details', () => {
    expect(bookingHasVisitInProgress(booking(1, null))).toBe(false);
    expect(bookingHasVisitInProgress(booking(1, null, { status: 'IN_PROGRESS' }))).toBe(false);
    expect(bookingHasVisitInProgress(booking(1, []))).toBe(false);
    expect(bookingHasVisitInProgress(null)).toBe(false);
  });

  test('judges a visit record on its own fields', () => {
    expect(bookingHasVisitInProgress({ PK: 'JOB#a', status: 'ASSIGNED', started_at: STARTED })).toBe(true);
    expect(bookingHasVisitInProgress({ PK: 'JOB#a', status: 'ASSIGNED' })).toBe(false);
  });
});
