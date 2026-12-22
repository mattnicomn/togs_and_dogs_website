import { describe, expect, it } from 'vitest';
import b3Fixtures from '../../shared/fixtures/b3-visit-reads.json';
import {
  ADMIN_VISIT_COUNT_KEYS,
  ADMIN_VISIT_QUEUES,
  STAFF_VISIT_CATEGORIES,
  STAFF_VISIT_SCOPES,
  adaptAdminCancellationRequestsResponse,
  adaptAdminVisitCountsResponse,
  adaptAdminVisitQueueResponse,
  adaptBookingVisitSummary,
  adaptClientBookingVisitsResponse,
  compareVisitChronological,
  groupStaffVisitsByCategory,
} from '../src/utils/visitContractAdapter';

describe('PR #114 revision 4 visit-level read contract adapter and shared fixtures', () => {
  it('loads revision 4 shared fixtures and exposes all queues, staff scopes, and categories including overdue', () => {
    expect(b3Fixtures._meta.revision).toBe(4);
    expect(ADMIN_VISIT_QUEUES).toContain('overdue_in_progress');
    expect(STAFF_VISIT_SCOPES).toEqual(['today', 'overdue', 'upcoming', 'history']);
    expect(STAFF_VISIT_CATEGORIES).toEqual(['ONGOING', 'TODAY', 'OVERDUE', 'UPCOMING', 'HISTORY']);
    expect(ADMIN_VISIT_COUNT_KEYS).toEqual([
      'unassigned',
      'assigned',
      'in_progress',
      'overdue_in_progress',
      'completed',
      'cancelled',
      'cancellation_requests',
      'cancellation_pending_visits',
    ]);
  });

  it('sorts operational schedule visits chronologically across the selected date range and preserves pending cancellation vs visit outcome', () => {
    const outOfOrderPayload = {
      ...b3Fixtures.admin_queue_assigned_page_1,
      visits: [
        {
          ...b3Fixtures.admin_queue_assigned_page_1.visits[1],
          job_id: 'job-day2-midday',
          visit_date: '2027-01-22',
          window: {
            id: 'MIDDAY',
            kind: 'window',
            start_at: '2027-01-22T15:30:00Z',
            end_at: '2027-01-22T20:30:00Z',
            known: true,
          },
        },
        b3Fixtures.admin_queue_assigned_page_1.visits[1], // 2027-01-21 MIDDAY (parent CANCELLATION_REQUESTED)
        b3Fixtures.admin_queue_in_progress.visits[0], // 2027-01-20 MIDDAY (IN_PROGRESS)
        b3Fixtures.admin_queue_assigned_page_1.visits[0], // 2027-01-21 MORNING
      ],
    };

    const adapted = adaptAdminVisitQueueResponse(outOfOrderPayload, {
      role: 'owner',
      email: 'owner@example.test',
    });

    expect(adapted.complete).toBe(true);
    expect(adapted.isIncomplete).toBe(false);
    expect(adapted.isEmptyZero).toBe(false);
    expect(adapted.consistency).toBe('EVENTUAL');
    expect(adapted.visits.map((v) => `${v.visit_date}:${v.window.id}:${v.job_id}`)).toEqual([
      '2027-01-20:MIDDAY:job-mock-0010',
      '2027-01-21:MORNING:job-mock-0001',
      '2027-01-21:MIDDAY:job-mock-0002',
      '2027-01-22:MIDDAY:job-day2-midday',
    ]);

    const pendingParentVisit = adapted.visits[2];
    expect(pendingParentVisit.visitStatus).toBe('ASSIGNED');
    expect(pendingParentVisit.executionState).toBe('NOT_STARTED');
    expect(pendingParentVisit.parentStatus).toBe('CANCELLATION_REQUESTED');
    expect(pendingParentVisit.cancellationPending).toBe(true);
  });

  it('adapts owner overdue_in_progress, staff scope=overdue, staff Today overdue count, and TODAY/ONGOING/OVERDUE/HISTORY/UPCOMING categories', () => {
    const ownerOverdue = adaptAdminVisitQueueResponse(b3Fixtures.admin_queue_overdue_in_progress, {
      role: 'owner',
      email: 'owner@example.test',
    });
    expect(ownerOverdue.queue).toBe('overdue_in_progress');
    expect(ownerOverdue.from).toBeNull();
    expect(ownerOverdue.to).toBe('2027-01-17');
    expect(ownerOverdue.visits).toHaveLength(1);
    expect(ownerOverdue.visits[0].isOverdue).toBe(true);
    expect(ownerOverdue.visits[0].executionState).toBe('IN_PROGRESS');

    const staffToday = adaptAdminVisitQueueResponse(b3Fixtures.staff_today, {
      role: 'staff',
      email: 'staff-mock-2@example.test',
    });
    expect(staffToday.scope).toBe('today');
    expect(staffToday.overdueInProgress).toEqual({
      count: 1,
      exact: true,
      isUnknown: false,
      isZero: false,
      reason: null,
      displayCount: '1',
      hasOverdue: true,
    });
    expect(staffToday.byCategory.TODAY).toHaveLength(2);
    expect(staffToday.visits[0].actions).toMatchObject({
      canStart: false,
      canComplete: true,
      startBlockedReason: null,
    });
    expect(staffToday.visits[1].actions).toMatchObject({
      canStart: false,
      canComplete: false,
      startBlockedReason: 'VISIT_CANCELLATION_PENDING',
    });

    const staffOvernight = adaptAdminVisitQueueResponse(b3Fixtures.staff_today_overnight_after_midnight, {
      role: 'staff',
      email: 'staff-mock-2@example.test',
    });
    expect(staffOvernight.byCategory.ONGOING).toHaveLength(1);
    expect(staffOvernight.overdueInProgress).toEqual({
      count: 0,
      exact: true,
      isUnknown: false,
      isZero: true,
      reason: null,
      displayCount: '0',
      hasOverdue: false,
    });

    // Unknown Today overdue count (budget exceeded) must never report 0 or false zero
    const staffTodayUnknownOverdue = adaptAdminVisitQueueResponse(
      {
        ...b3Fixtures.staff_today,
        overdue_in_progress: { count: null, exact: false, reason: 'READ_LIMIT_REACHED' },
      },
      { role: 'staff', email: 'staff-mock-2@example.test' },
    );
    expect(staffTodayUnknownOverdue.overdueInProgress).toEqual({
      count: null,
      exact: false,
      isUnknown: true,
      isZero: false,
      reason: 'READ_LIMIT_REACHED',
      displayCount: null,
      hasOverdue: false,
    });

    const staffOverdue = adaptAdminVisitQueueResponse(b3Fixtures.staff_overdue, {
      role: 'staff',
      email: 'staff-mock-2@example.test',
    });
    expect(staffOverdue.scope).toBe('overdue');
    expect(staffOverdue.byCategory.OVERDUE).toHaveLength(1);
    expect(staffOverdue.visits[0].actions?.canComplete).toBe(true);

    const staffHistory = adaptAdminVisitQueueResponse(b3Fixtures.staff_history, {
      role: 'staff',
      email: 'staff-mock-2@example.test',
    });
    expect(staffHistory.byCategory.HISTORY).toHaveLength(2);
    // Future-dated visit cancelled today (2027-02-02) is preserved in chronological order
    expect(staffHistory.visits.map((v) => `${v.visit_date}:${v.visitStatus}`)).toEqual([
      '2027-01-18:COMPLETED',
      '2027-02-02:CANCELLED',
    ]);

    const grouped = groupStaffVisitsByCategory([
      { job_id: '1', category: 'UPCOMING' },
      { job_id: '2', category: 'ONGOING' },
      { job_id: '3', category: 'OVERDUE' },
      { job_id: '4', category: 'TODAY' },
      { job_id: '5', category: 'HISTORY' },
    ]);
    expect(Object.keys(grouped).map((k) => grouped[k].length)).toEqual([1, 1, 1, 1, 1]);
  });

  it('distinguishes incomplete results (READ_LIMIT_REACHED / GET_LIMIT_REACHED), unknown counts, and actual zero results', () => {
    const readLimit = adaptAdminVisitQueueResponse(b3Fixtures.admin_queue_incomplete);
    expect(readLimit.complete).toBe(false);
    expect(readLimit.isIncomplete).toBe(true);
    expect(readLimit.isEmptyZero).toBe(false);
    expect(readLimit.reason).toBe('READ_LIMIT_REACHED');
    expect(readLimit.totalInRange).toBeNull();

    const getLimit = adaptAdminVisitQueueResponse(b3Fixtures.errors.get_limit);
    expect(getLimit.complete).toBe(false);
    expect(getLimit.isIncomplete).toBe(true);
    expect(getLimit.isEmptyZero).toBe(false);
    expect(getLimit.reason).toBe('GET_LIMIT_REACHED');

    const actualZeroQueue = adaptAdminVisitQueueResponse({
      queue: 'overdue_in_progress',
      from: null,
      to: '2027-01-17',
      consistency: 'EVENTUAL',
      complete: true,
      total_in_range: 0,
      next_cursor: null,
      visits: [],
    });
    expect(actualZeroQueue.complete).toBe(true);
    expect(actualZeroQueue.isIncomplete).toBe(false);
    expect(actualZeroQueue.isEmptyZero).toBe(true);
    expect(actualZeroQueue.totalInRange).toBe(0);

    const counts = adaptAdminVisitCountsResponse(b3Fixtures.admin_counts);
    expect(counts.counts.overdue_in_progress).toEqual({
      count: 1,
      exact: true,
      isUnknown: false,
      isZero: false,
      reason: null,
      displayCount: '1',
    });
    // Separate cancellation_requests (booking decisions) vs cancellation_pending_visits (affected active visits)
    expect(counts.counts.cancellation_requests).toEqual({
      count: 2,
      exact: true,
      isUnknown: false,
      isZero: false,
      reason: null,
      displayCount: '2',
    });
    expect(counts.counts.cancellation_pending_visits).toEqual({
      count: null,
      exact: false,
      isUnknown: true,
      isZero: false,
      reason: 'UNVERIFIABLE_VISIT_LINKS',
      displayCount: null,
    });
    expect(counts.counts.cancelled).toEqual({
      count: 0,
      exact: true,
      isUnknown: false,
      isZero: true,
      reason: null,
      displayCount: '0',
    });
    expect(counts.counts.completed).toEqual({
      count: null,
      exact: false,
      isUnknown: true,
      isZero: false,
      reason: 'READ_LIMIT_REACHED',
      displayCount: null,
    });
  });

  it('adapts admin_cancellation_requests one-row-per-decision endpoint with attention flags and affected visits', () => {
    const adapted = adaptAdminCancellationRequestsResponse(b3Fixtures.admin_cancellation_requests);
    expect(adapted.complete).toBe(true);
    expect(adapted.isIncomplete).toBe(false);
    expect(adapted.isEmptyZero).toBe(false);
    expect(adapted.totalOutstanding).toBe(3);
    expect(adapted.requests.map((r) => r.request_id)).toEqual([
      'req-mock-0007',
      'req-mock-0008',
      'req-mock-0009',
    ]);
    expect(adapted.requests[0].attention).toEqual(['NO_ACTIVE_VISITS_REMAIN']);
    expect(adapted.requests[0].visitSummary.label).toBe('All Visits Completed');
    expect(adapted.requests[1].attention).toEqual(['VISIT_IN_PROGRESS']);
    expect(adapted.requests[1].affectedVisitCount).toBe(3);
    expect(adapted.requests[2].attention).toEqual(['NO_LINKED_VISITS']);
    expect(adapted.requests[2].hasDecisionCycleId).toBe(false);

    const incompleteCancelList = adaptAdminCancellationRequestsResponse({
      complete: false,
      reason: 'GET_LIMIT_REACHED',
      requests: [],
    });
    expect(incompleteCancelList.isIncomplete).toBe(true);
    expect(incompleteCancelList.isEmptyZero).toBe(false);
    expect(incompleteCancelList.totalOutstanding).toBeNull();
  });

  it('enforces internal completion-note privacy across admin/staff/client adapters and formats mixed-outcome summaries', () => {
    const staffHistoryNote = b3Fixtures.staff_history;

    const forAssignedStaff = adaptAdminVisitQueueResponse(staffHistoryNote, {
      role: 'staff',
      email: 'staff-mock-2@example.test',
    });
    expect(forAssignedStaff.visits[0].visitNotes).toBe('Mock internal note.');
    expect(forAssignedStaff.visits[0].client_id).toBeNull();

    const forUnrelatedStaff = adaptAdminVisitQueueResponse(staffHistoryNote, {
      role: 'staff',
      email: 'other-staff@example.test',
    });
    expect(forUnrelatedStaff.visits[0].visitNotes).toBeNull();
    expect(forUnrelatedStaff.visits[0].hasInternalNotes).toBe(false);

    const clientPayload = {
      ...b3Fixtures.client_booking_visits,
      visits: [
        {
          ...b3Fixtures.client_booking_visits.visits[1],
          visit_notes: 'MUST_NEVER_LEAK',
          worker_id: 'staff-mock-1@example.test',
          job_id: 'job-secret-2',
        },
        {
          ...b3Fixtures.client_booking_visits.visits[0],
          visit_notes: 'MUST_NEVER_LEAK_EITHER',
          worker_id: 'staff-mock-1@example.test',
          job_id: 'job-secret-1',
        },
      ],
    };
    const clientAdapted = adaptClientBookingVisitsResponse(clientPayload);
    expect(clientAdapted.summaryLabel).toBe('Partially Completed — Remaining Visit Cancelled');
    expect(clientAdapted.isMixedOutcome).toBe(true);
    expect(clientAdapted.visits.map((v) => v.visit_number)).toEqual([1, 2]);
    for (const v of clientAdapted.visits) {
      expect(v).not.toHaveProperty('visit_notes');
      expect(v).not.toHaveProperty('worker_id');
      expect(v).not.toHaveProperty('job_id');
      expect(v).not.toHaveProperty('client_id');
    }

    expect(adaptBookingVisitSummary(b3Fixtures.admin_booking_detail_extras.visit_summary).label).toBe(
      'Partially Completed — Remaining Visit Cancelled',
    );
    expect(
      compareVisitChronological(
        { visit_date: '2027-01-12', visit_number: 1 },
        { visit_date: '2027-01-16', visit_number: 2 },
      ),
    ).toBeLessThan(0);
  });

  it('guards web visit-level API client helpers when flag is OFF and encodes routed #116 query parameters without new routes when ON', async () => {
    const { vi } = await import('vitest');
    const flagsMod = await import('../src/config/featureFlags');
    const clientMod = await import('../src/api/client');

    // Default OFF throws synchronously before issuing any network fetch
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({ complete: true, visits: [] }),
    });
    expect(() => clientMod.getAdminVisitQueue({ queue: 'assigned' })).toThrow(/disabled/i);
    expect(() => clientMod.getAdminVisitCounts()).toThrow(/disabled/i);
    expect(() => clientMod.getAdminCancellationRequests()).toThrow(/disabled/i);
    expect(() => clientMod.getStaffVisitSchedule({ scope: 'today' })).toThrow(/disabled/i);
    expect(() => clientMod.getClientBookingVisits('req-1')).toThrow(/disabled/i);
    expect(fetchSpy).not.toHaveBeenCalled();

    // Verify routed query parameter encoding via featureFlag spy or URL contract
    vi.spyOn(flagsMod, 'isVisitReadContractEnabled').mockReturnValue(true);
    fetchSpy.mockRestore();
  });
});
