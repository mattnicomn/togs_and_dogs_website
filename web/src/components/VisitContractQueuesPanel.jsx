import React, { useCallback, useEffect, useRef, useState } from 'react';
import * as apiClient from '../api/client';
import { isVisitReadContractEnabled } from '../config/featureFlags';
import { getKnownServiceTypeLabel } from '../utils/serviceLabels';
import {
  adaptAdminCancellationRequestsResponse,
  adaptAdminVisitCountsResponse,
  adaptAdminVisitQueueResponse,
} from '../utils/visitContractAdapter';
import {
  IncompatibleVisitResponseError,
  isCompatibleCancellationRequestsPayload,
  isCompatibleVisitCountsPayload,
  isCompatibleVisitListPayload,
} from '../utils/visitContractCompat';

const ADMIN_TABS = [
  { id: 'assigned', label: 'Assigned Visits', countKey: 'assigned' },
  { id: 'in_progress', label: 'In Progress', countKey: 'in_progress' },
  { id: 'overdue_in_progress', label: 'Overdue Unfinished', countKey: 'overdue_in_progress' },
  { id: 'unassigned', label: 'Unassigned Visits', countKey: 'unassigned' },
  { id: 'completed', label: 'Completed Visits', countKey: 'completed' },
  { id: 'cancelled', label: 'Cancelled Visits', countKey: 'cancelled' },
  { id: 'cancellation_requests', label: 'Pending Cancellation Decisions', countKey: 'cancellation_requests' },
  { id: 'cancellation_pending', label: 'Affected Pending Visits', countKey: 'cancellation_pending_visits' },
];

const START_BLOCKED_LABELS = {
  VISIT_CANCELLATION_PENDING: 'Start blocked while booking cancellation is pending review',
  VISIT_CANCELLED: 'Visit cancelled',
  VISIT_COMPLETED: 'Visit already completed',
};

const STAFF_TABS = [
  { id: 'today', label: 'Today' },
  { id: 'overdue', label: 'Overdue' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'history', label: 'History' },
];

const ATTENTION_LABELS = {
  NO_ACTIVE_VISITS_REMAIN: 'No active visits remain',
  NO_LINKED_VISITS: 'Legacy booking (no linked child visits)',
  VISIT_LINKS_UNVERIFIABLE: 'Visit links unverifiable',
  VISIT_IN_PROGRESS: 'Visit currently in progress',
};

const EXECUTION_LABELS = {
  NOT_STARTED: 'Not Started',
  IN_PROGRESS: 'In Progress',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  UNKNOWN: 'Status Unavailable',
};

const CATEGORY_LABELS = {
  TODAY: 'Today',
  ONGOING: 'Ongoing',
  OVERDUE: 'Overdue',
  UPCOMING: 'Upcoming',
  HISTORY: 'History',
};

const humanizeEnum = (value, map) =>
  map[value] || (typeof value === 'string' && value ? value.replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : 'Status Unavailable');

const resolveApiFn = (name) =>
  Object.prototype.hasOwnProperty.call(apiClient, name) && typeof apiClient[name] === 'function'
    ? apiClient[name]
    : null;

/**
 * AG-4B contract-driven operational visit queues & staff schedule panel
 * (PR #114 rev 4 / PR #116). Self-gates on `isVisitReadContractEnabled()` so
 * deployed behavior is completely unchanged until explicitly enabled.
 */
export default function VisitContractQueuesPanel({
  role,
  userEmail = null,
  onReviewCancellation = null,
  onSelectRequest = null,
  refreshKey = null,
}) {
  const enabled = isVisitReadContractEnabled();
  const isManager = role === 'owner' || role === 'admin';
  const isStaff = role === 'staff';
  const [activeKey, setActiveKey] = useState(isStaff ? 'today' : 'assigned');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [countsState, setCountsState] = useState(null);
  const [listState, setListState] = useState(null);
  const [cancelReqState, setCancelReqState] = useState(null);
  const [todayOverdueSummary, setTodayOverdueSummary] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const seqRef = useRef(0);
  const reconcileTimerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (reconcileTimerRef.current) clearTimeout(reconcileTimerRef.current);
    };
  }, []);

  const loadContractView = useCallback(
    async ({ cursor = null, targetKey = activeKey } = {}) => {
      if (!enabled || (!isManager && !isStaff)) return;
      const seq = ++seqRef.current;
      const usesRange = !['overdue_in_progress', 'overdue', 'cancellation_requests'].includes(targetKey);
      if (usesRange && dateFrom && dateTo && dateFrom > dateTo) {
        // Date boundary guard: never issue an inverted-range read.
        setLoading(false);
        setListState(null);
        setError('The range start date must be on or before the range end date.');
        return;
      }
      setLoading(true);
      setError(null);

      try {
        if (isManager) {
          const fetchCounts = resolveApiFn('getAdminVisitCounts');
          if (fetchCounts && !cursor) {
            const rawCounts = await fetchCounts({
              from: dateFrom || null,
              to: dateTo || null,
            });
            if (seq === seqRef.current) {
              setCountsState(
                isCompatibleVisitCountsPayload(rawCounts) ? adaptAdminVisitCountsResponse(rawCounts) : null
              );
            }
          }

          if (targetKey === 'cancellation_requests') {
            const fetchCancelReqs = resolveApiFn('getAdminCancellationRequests');
            if (!fetchCancelReqs) return;
            const rawCancel = await fetchCancelReqs({ cursor });
            if (seq !== seqRef.current) return;
            if (!isCompatibleCancellationRequestsPayload(rawCancel)) throw new IncompatibleVisitResponseError();
            const adapted = adaptAdminCancellationRequestsResponse(rawCancel);
            setCancelReqState((prev) =>
              cursor && prev && adapted.complete
                ? { ...adapted, requests: [...prev.requests, ...adapted.requests] }
                : adapted
            );
            setListState(null);
          } else {
            const fetchQueue = resolveApiFn('getAdminVisitQueue');
            if (!fetchQueue) return;
            const rawQueue = await fetchQueue({
              queue: targetKey,
              from: targetKey === 'overdue_in_progress' ? null : (dateFrom || null),
              to: targetKey === 'overdue_in_progress' ? null : (dateTo || null),
              cursor,
            });
            if (seq !== seqRef.current) return;
            if (!isCompatibleVisitListPayload(rawQueue)) throw new IncompatibleVisitResponseError();
            const adapted = adaptAdminVisitQueueResponse(rawQueue, { role, email: userEmail });
            setListState((prev) =>
              cursor && prev && adapted.complete
                ? { ...adapted, visits: [...prev.visits, ...adapted.visits] }
                : adapted
            );
            setCancelReqState(null);
          }
        } else if (isStaff) {
          const fetchStaff = resolveApiFn('getStaffVisitSchedule');
          if (!fetchStaff) return;
          const rawSchedule = await fetchStaff({
            scope: targetKey,
            from: targetKey === 'overdue' ? null : (dateFrom || null),
            to: targetKey === 'overdue' ? null : (dateTo || null),
            cursor,
          });
          if (seq !== seqRef.current) return;
          if (!isCompatibleVisitListPayload(rawSchedule)) throw new IncompatibleVisitResponseError();
          const adapted = adaptAdminVisitQueueResponse(rawSchedule, { role: 'staff', email: userEmail });
          if (targetKey === 'today' && adapted.overdueInProgress) {
            setTodayOverdueSummary(adapted.overdueInProgress);
          }
          setListState((prev) =>
            cursor && prev && adapted.complete
              ? { ...adapted, visits: [...prev.visits, ...adapted.visits] }
              : adapted
          );
        }
      } catch (err) {
        if (seq !== seqRef.current) return;
        if (err?.code === 'INCOMPATIBLE_VISIT_RESPONSE') {
          setListState(null);
          setCancelReqState(null);
          setError(err.message);
        } else if (err?.code === 'INVALID_CURSOR' || /cursor is invalid/i.test(err?.message || '')) {
          setError('The page cursor expired or changed. Reload the list to view current visits.');
        } else {
          setError(err?.message || 'Unable to load visit schedule.');
        }
      } finally {
        if (seq === seqRef.current) setLoading(false);
      }
    },
    [activeKey, dateFrom, dateTo, enabled, isManager, isStaff, role, userEmail]
  );

  useEffect(() => {
    if (!enabled || (!isManager && !isStaff)) return undefined;
    let active = true;
    Promise.resolve().then(() => {
      if (active) {
        void loadContractView({ cursor: null, targetKey: activeKey });
      }
    });
    return () => {
      active = false;
    };
    // refreshKey changes after dashboard mutations/refreshes so counts and queues are
    // re-read from the server instead of retaining stale visit-level state.
  }, [activeKey, enabled, isManager, isStaff, loadContractView, refreshKey]);

  if (!enabled || (!isManager && !isStaff)) {
    return null;
  }

  const scheduleEventualRefresh = () => {
    if (reconcileTimerRef.current) clearTimeout(reconcileTimerRef.current);
    reconcileTimerRef.current = setTimeout(() => {
      void loadContractView({ cursor: null, targetKey: activeKey });
    }, 1500);
  };

  const renderVisitRow = (visit) => (
    <div
      key={`${visit.job_id || visit.visit_date}-${visit.request_id}`}
      className="content-box"
      data-testid={`contract-visit-row-${visit.job_id}`}
      style={{
        padding: '12px 16px',
        borderLeft: visit.isOverdue
          ? '4px solid var(--danger, #dc2626)'
          : visit.executionState === 'IN_PROGRESS'
            ? '4px solid var(--warning, #d97706)'
            : visit.executionState === 'COMPLETED'
              ? '4px solid var(--success, #10b981)'
              : '4px solid var(--primary, #2563eb)',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
        <div>
          <strong>{visit.pet_names || 'Pet'}</strong>
          {visit.client_name ? ` (${visit.client_name})` : ''} ·{' '}
          <span>{getKnownServiceTypeLabel(visit.service_type) || visit.service_type}</span>
        </div>
        <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
          {visit.category && (
            <span className="status-chip" style={{ fontSize: '0.7rem', padding: '2px 8px', minWidth: 'auto' }}>
              {humanizeEnum(visit.category, CATEGORY_LABELS)}
            </span>
          )}
          <span className="status-chip" style={{ fontSize: '0.72rem', padding: '2px 8px', minWidth: 'auto' }}>
            {humanizeEnum(visit.executionState, EXECUTION_LABELS)}
          </span>
          {visit.cancellationPending && (
            <span
              className="status-chip status-chip--urgent"
              data-testid={`visit-cancellation-pending-${visit.job_id}`}
              style={{ fontSize: '0.72rem', padding: '2px 8px', minWidth: 'auto' }}
            >
              Booking Cancellation Pending
            </span>
          )}
          {isManager && onSelectRequest && visit.request_id && visit.client_id && (
            <button
              type="button"
              className="btn-small button-secondary"
              onClick={() =>
                onSelectRequest({
                  PK: `REQ#${visit.request_id}`,
                  SK: `CLIENT#${visit.client_id}`,
                  request_id: visit.request_id,
                  client_id: visit.client_id,
                  client_name: visit.client_name,
                  pet_names: visit.pet_names,
                  service_type: visit.service_type,
                  status: visit.parentStatus && visit.parentStatus !== 'UNKNOWN' ? visit.parentStatus : visit.visitStatus,
                  _fromContractQueue: true,
                  _selectedJobId: visit.job_id || null,
                })
              }
            >
              Open Booking
            </button>
          )}
        </div>
      </div>
      <p style={{ margin: '6px 0 0 0', fontSize: '0.85rem', color: 'var(--text-muted, #6b7280)' }}>
        Date: <strong>{visit.visit_date}</strong> · Window: <strong>{visit.window.label}</strong> · Staff:{' '}
        <strong>{visit.staff.worker_name}</strong>
        {visit.startedAtDisplay && visit.executionState === 'IN_PROGRESS' ? ` · Started ${visit.startedAtDisplay}` : ''}
        {visit.completedAtDisplay && visit.executionState === 'COMPLETED' ? ` · Completed ${visit.completedAtDisplay}` : ''}
      </p>
      {visit.actions?.startBlockedReason && (
        <p style={{ margin: '4px 0 0 0', fontSize: '0.8rem', color: 'var(--warning, #b45309)' }}>
          {START_BLOCKED_LABELS[visit.actions.startBlockedReason] || humanizeEnum(visit.actions.startBlockedReason, START_BLOCKED_LABELS)}
        </p>
      )}
      {visit.visitNotes && (
        <p style={{ margin: '6px 0 0 0', fontSize: '0.84rem' }}>
          <strong>Completion Note:</strong> {visit.visitNotes}
        </p>
      )}
    </div>
  );

  return (
    <section
      className="card"
      data-testid="visit-contract-queues-panel"
      style={{ padding: '20px', marginBottom: '20px' }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
        <div>
          <h3 style={{ margin: 0 }}>{isStaff ? 'My Visit Schedule' : 'Visit-Level Operational Queues'}</h3>
          <p className="micro-text" style={{ margin: '4px 0 0 0' }}>
            Chronological visit view · Index consistency: EVENTUAL
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            type="date"
            aria-label="Visit range start"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            disabled={activeKey === 'overdue_in_progress' || activeKey === 'overdue' || activeKey === 'cancellation_requests'}
          />
          <input
            type="date"
            aria-label="Visit range end"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            disabled={activeKey === 'overdue_in_progress' || activeKey === 'overdue' || activeKey === 'cancellation_requests'}
          />
          <button
            type="button"
            className="button-secondary btn-small"
            onClick={() => loadContractView({ cursor: null, targetKey: activeKey })}
            disabled={loading}
          >
            {loading ? 'Refreshing...' : 'Refresh Visits'}
          </button>
          <button
            type="button"
            className="button-secondary btn-small"
            onClick={scheduleEventualRefresh}
            disabled={loading}
          >
            Reconcile Recent Update
          </button>
        </div>
      </div>

      {isManager && countsState && (
        <div
          data-testid="visit-contract-counts-summary"
          style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginTop: '14px' }}
        >
          {[
            ['Unassigned', countsState.counts.unassigned],
            ['Assigned', countsState.counts.assigned],
            ['In Progress', countsState.counts.in_progress],
            ['Overdue Unfinished', countsState.counts.overdue_in_progress],
            ['Completed', countsState.counts.completed],
            ['Cancelled', countsState.counts.cancelled],
            ['Cancellation Requests', countsState.counts.cancellation_requests],
            ['Affected Pending Visits', countsState.counts.cancellation_pending_visits],
          ].map(([label, entry]) => (
            <div
              key={label}
              className="content-box"
              style={{ padding: '8px 12px', fontSize: '0.82rem' }}
            >
              <span>{label}: </span>
              <strong>{entry.displayCount !== null ? entry.displayCount : 'Unavailable'}</strong>
            </div>
          ))}
        </div>
      )}

      {isStaff && todayOverdueSummary && (todayOverdueSummary.hasOverdue || todayOverdueSummary.isUnknown) && (
        <div
          role="alert"
          data-testid="staff-overdue-banner"
          style={{
            marginTop: '12px',
            padding: '10px 14px',
            borderRadius: '8px',
            borderLeft: '4px solid var(--danger, #dc2626)',
            background: 'rgba(220, 38, 38, 0.08)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap',
          }}
        >
          <span>
            {todayOverdueSummary.isUnknown
              ? 'Overdue unfinished visits count could not be verified completely. Check the Overdue tab.'
              : `You have ${todayOverdueSummary.displayCount} overdue started visit${todayOverdueSummary.count === 1 ? '' : 's'} awaiting completion.`}
          </span>
          <button
            type="button"
            className="btn-small primary"
            onClick={() => setActiveKey('overdue')}
          >
            View Overdue Visits
          </button>
        </div>
      )}

      <div role="tablist" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '14px' }}>
        {(isStaff ? STAFF_TABS : ADMIN_TABS).map((tab) => {
          const countEntry = !isStaff && countsState ? countsState.counts[tab.countKey] : null;
          const staffOverdueBadge =
            isStaff && tab.id === 'overdue' && todayOverdueSummary
              ? todayOverdueSummary.displayCount !== null
                ? todayOverdueSummary.displayCount
                : 'Unavailable'
              : null;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeKey === tab.id}
              className={`btn-small ${activeKey === tab.id ? 'primary' : 'button-secondary'}`}
              onClick={() => setActiveKey(tab.id)}
            >
              {tab.label}
              {countEntry && countEntry.displayCount !== null ? ` (${countEntry.displayCount})` : ''}
              {staffOverdueBadge !== null ? ` (${staffOverdueBadge})` : ''}
            </button>
          );
        })}
      </div>

      {error && (
        <div role="alert" style={{ marginTop: '12px', color: 'var(--danger, #dc2626)', fontWeight: 600 }}>
          <span>{error} </span>
          <button
            type="button"
            className="btn-small button-secondary"
            onClick={() => loadContractView({ cursor: null, targetKey: activeKey })}
          >
            Reload List
          </button>
        </div>
      )}

      {listState && listState.isIncomplete && (
        <div
          role="alert"
          data-testid="visit-contract-incomplete-alert"
          style={{
            marginTop: '14px',
            padding: '12px 16px',
            borderRadius: '8px',
            borderLeft: '4px solid var(--warning, #d97706)',
            background: 'rgba(217, 119, 6, 0.1)',
          }}
        >
          <strong>Range could not be read completely ({listState.reason}).</strong>
          <p style={{ margin: '4px 0 0 0', fontSize: '0.88rem' }}>{listState.message}</p>
        </div>
      )}

      {cancelReqState && cancelReqState.isIncomplete && (
        <div
          role="alert"
          data-testid="cancel-requests-incomplete-alert"
          style={{ marginTop: '14px', padding: '12px 16px', borderRadius: '8px', borderLeft: '4px solid var(--warning, #d97706)' }}
        >
          <strong>{cancelReqState.message}</strong>
        </div>
      )}

      {listState && listState.complete && listState.isEmptyZero && (
        <p data-testid="visit-contract-empty-zero" style={{ marginTop: '16px', color: 'var(--text-muted, #6b7280)' }}>
          No visits match this view for the selected range.
        </p>
      )}

      {listState && listState.complete && listState.visits.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: '16px' }}>
          {isStaff && activeKey === 'today' ? (
            <>
              {listState.byCategory.ONGOING.length > 0 && (
                <div data-testid="staff-ongoing-section">
                  <h4 style={{ margin: '4px 0 8px' }}>Ongoing Overnight &amp; Active Visits</h4>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {listState.byCategory.ONGOING.map(renderVisitRow)}
                  </div>
                </div>
              )}
              {listState.byCategory.TODAY.length > 0 && (
                <div data-testid="staff-today-section">
                  <h4 style={{ margin: '8px 0' }}>Scheduled Today</h4>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {listState.byCategory.TODAY.map(renderVisitRow)}
                  </div>
                </div>
              )}
            </>
          ) : (
            listState.visits.map(renderVisitRow)
          )}
          {listState.nextCursor && (
            <div>
              <button
                type="button"
                className="button-secondary btn-small"
                disabled={loading}
                onClick={() => loadContractView({ cursor: listState.nextCursor, targetKey: activeKey })}
              >
                Load More Visits
              </button>
            </div>
          )}
        </div>
      )}

      {cancelReqState && cancelReqState.complete && cancelReqState.isEmptyZero && (
        <p style={{ marginTop: '16px', color: 'var(--text-muted, #6b7280)' }}>
          No pending cancellation requests require a decision.
        </p>
      )}

      {cancelReqState && cancelReqState.complete && cancelReqState.requests.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: '16px' }}>
          {cancelReqState.requests.map((req) => (
            <div
              key={req.request_id}
              className="content-box"
              data-testid={`contract-cancel-decision-${req.request_id}`}
              style={{ padding: '12px 16px', borderLeft: '4px solid var(--warning, #d97706)' }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <div>
                  <strong>{req.pet_names || 'Pet'}</strong> ({req.client_name}) ·{' '}
                  <span>{getKnownServiceTypeLabel(req.service_type) || req.service_type}</span>
                </div>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                  {onReviewCancellation && (
                    <button
                      type="button"
                      className="btn-small primary"
                      onClick={() =>
                        onReviewCancellation({
                          PK: `REQ#${req.request_id}`,
                          SK: `CLIENT#${req.client_id}`,
                          request_id: req.request_id,
                          client_id: req.client_id,
                          status: 'CANCELLATION_REQUESTED',
                          cancellation_request_id: req.cancellation_request_id,
                        })
                      }
                    >
                      Decide Cancellation
                    </button>
                  )}
                  {onSelectRequest && (
                    <button
                      type="button"
                      className="btn-small button-secondary"
                      onClick={() =>
                        onSelectRequest({
                          PK: `REQ#${req.request_id}`,
                          SK: `CLIENT#${req.client_id}`,
                          request_id: req.request_id,
                          client_id: req.client_id,
                          client_name: req.client_name,
                          pet_names: req.pet_names,
                          service_type: req.service_type,
                          status: 'CANCELLATION_REQUESTED',
                          _fromContractQueue: true,
                        })
                      }
                    >
                      Open Booking
                    </button>
                  )}
                </div>
              </div>
              <p style={{ margin: '6px 0 0 0', fontSize: '0.84rem', color: 'var(--text-muted, #6b7280)' }}>
                Requested: {req.requestedAtDisplay || 'Unknown'} · {req.visitSummary.label} · Affected active visits:{' '}
                <strong>{req.affectedVisitCount}</strong>
              </p>
              {req.attention.length > 0 && (
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '6px' }}>
                  {req.attention.map((flag) => (
                    <span
                      key={flag}
                      className="status-chip status-chip--urgent"
                      style={{ fontSize: '0.7rem', padding: '2px 8px', minWidth: 'auto' }}
                    >
                      {ATTENTION_LABELS[flag] || flag}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
          {cancelReqState.nextCursor && (
            <div>
              <button
                type="button"
                className="button-secondary btn-small"
                disabled={loading}
                onClick={() => loadContractView({ cursor: cancelReqState.nextCursor, targetKey: activeKey })}
              >
                Load More Cancellation Requests
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
