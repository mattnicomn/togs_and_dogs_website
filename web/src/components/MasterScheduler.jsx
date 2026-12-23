import React, { useState, useEffect } from 'react';
import * as apiClient from '../api/client';
import { isVisitReadContractEnabled } from '../config/featureFlags';
import { getKnownServiceTypeLabel } from '../utils/serviceLabels.js';
import { formatBookingWindow } from '../utils/bookingDisplay.js';
import { bookingHasVisitInProgress, isVisitInProgress } from '../utils/schedulerVisitState.js';
import { INDEX_STATUS, loadInProgressIndex, requestIdOf } from '../utils/schedulerInProgressIndex.js';
import { REQUEST_STATUSES, SERVICE_TYPES } from '../generated/contracts.js';
import '../Admin.css';

const schedulerServiceOptions = Object.entries(SERVICE_TYPES.services).map(
  ([value, service]) => ({ value, label: service.labelLong })
);

const DISABLED_INDEX = Object.freeze({ status: INDEX_STATUS.DISABLED, reason: null, byRequest: new Map() });
const LOADING_INDEX = Object.freeze({ status: INDEX_STATUS.LOADING, reason: null, byRequest: new Map() });

const MasterScheduler = ({ items, onReview, onSelectPet, staffList = [], role = null, userEmail = null, refreshKey = null }) => {
  const [viewMode, setViewMode] = useState('DAY'); // DAY or WEEK

  // #116 visit-level reads: in-progress visits on initial load and after every dashboard refresh
  // (refreshKey), in one bounded set of queue reads. Off (no requests) unless the contract flag is on.
  const contractEnabled = isVisitReadContractEnabled() && ['owner', 'admin', 'staff'].includes(role);
  // One load per (role, viewer, refresh). A result only applies to the load it belongs to, so a
  // stale or superseded read is never shown; until the current load finishes the state is LOADING.
  const loadKey = contractEnabled ? JSON.stringify([role, userEmail, refreshKey]) : null;
  const [loadedIndex, setLoadedIndex] = useState(null);
  useEffect(() => {
    if (!loadKey) return undefined;
    let active = true;
    loadInProgressIndex(apiClient, { role, email: userEmail }).then((result) => {
      if (active) setLoadedIndex({ key: loadKey, result });
    });
    return () => {
      active = false;
    };
  }, [loadKey, role, userEmail]);
  const inProgressIndex = !loadKey
    ? DISABLED_INDEX
    : loadedIndex && loadedIndex.key === loadKey
      ? loadedIndex.result
      : LOADING_INDEX;
  const usesContractIndex = inProgressIndex.status !== INDEX_STATUS.DISABLED;
  const inProgressVisitsFor = (item) => {
    if (usesContractIndex) {
      return inProgressIndex.status === INDEX_STATUS.READY ? (inProgressIndex.byRequest.get(requestIdOf(item)) || []) : [];
    }
    const jobs = item?.job_completion_summary?.jobs;
    if (Array.isArray(jobs)) return jobs.filter(isVisitInProgress);
    return bookingHasVisitInProgress(item) ? [item] : [];
  };
  const inProgressUnavailable = filters => filters.status === 'IN_PROGRESS' && usesContractIndex
    && inProgressIndex.status !== INDEX_STATUS.READY;
  const [isMobile, setIsMobile] = useState(window.innerWidth <= 480);

  useEffect(() => {
    const handleResize = () => setIsMobile(window.innerWidth <= 480);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);
  const [filters, setFilters] = useState({
    staff: 'ALL',
    status: 'ALL',
    service: 'ALL'
  });

  const staffPalette = {};
  if (staffList && staffList.length > 0) {
    staffList.forEach(s => {
      const color = s.assignment_color || `var(--staff-${(s.display_name || 'unknown').toLowerCase()})`;
      if (s.email) staffPalette[s.email] = color;
      if (s.display_name) staffPalette[s.display_name] = color;
    });
  } else {
    staffPalette['Ryan'] = 'var(--staff-ryan)';
    staffPalette['Wife'] = 'var(--staff-wife)';
    staffPalette['Nephew1'] = 'var(--staff-nephew1)';
    staffPalette['Nephew2'] = 'var(--staff-nephew2)';
  }
  staffPalette['Unassigned'] = 'var(--staff-unassigned)';


  const getWorkerColor = (workerId) => {
    return staffPalette[workerId] || staffPalette['Unassigned'];
  };

  // Helper to get start of week (Sunday)
  const getStartOfWeek = (date) => {
    const d = new Date(date);
    const day = d.getDay();
    const diff = d.getDate() - day;
    return new Date(d.setDate(diff)).toISOString().split('T')[0];
  };

  // Use local date for "today" to match user expectations in their timezone
  const today = new Date().toLocaleDateString('sv-SE'); // Swedish locale returns YYYY-MM-DD
  const startOfWeek = getStartOfWeek(new Date());

  // In-progress visits whose booking is not in the loaded list (e.g. a later list page) are shown
  // from the contract row itself, so every started visit appears without opening bookings.
  const loadedRequestIds = new Set(items.map(requestIdOf).filter(Boolean));
  const contractOnlyItems = filters.status === 'IN_PROGRESS' && inProgressIndex.status === INDEX_STATUS.READY
    ? [...inProgressIndex.byRequest.entries()]
        .filter(([rid]) => !loadedRequestIds.has(rid))
        .map(([rid, visits]) => {
          const v = visits[0];
          return {
            PK: `REQ#${rid}`,
            SK: v.client_id ? `CLIENT#${v.client_id}` : undefined,
            request_id: rid,
            client_id: v.client_id || undefined,
            client_name: v.client_name,
            pet_name: v.pet_names,
            service_type: v.service_type,
            start_date: v.visit_date,
            worker_id: v.staff?.worker_id || null,
            status: 'ASSIGNED',
            _fromVisitContract: true,
          };
        })
    : [];

  // Advanced Filtering Logic
  const filteredJobs = (inProgressUnavailable(filters) ? [] : [...items, ...contractOnlyItems]).filter(i => {
    const status = (i.status || "").toUpperCase();
    const terminalStatuses = ['ARCHIVED', 'DELETED', 'COMPLETED', 'CANCELLED', 'DECLINED'];
    
    // Quick Filters
    const staffMatch = filters.staff === 'ALL' || 
      (filters.staff === '__HAS_PREFERENCE__' ? !!i.preferred_sitter : i.worker_id === filters.staff);
    const statusMatch = filters.status === 'ALL' 
      ? !terminalStatuses.includes(status) // Exclude terminal from 'ALL Active'
      : filters.status === 'IN_PROGRESS'
        ? inProgressVisitsFor(i).length > 0 // Execution state (ASSIGNED + recorded start, unfinished), never a stored status
        : status === filters.status;       // Exact match for specific status selection
    const serviceMatch = filters.service === 'ALL' || i.service_type === filters.service;
    
    // Search Filter
    const searchTerm = (filters.search || "").toLowerCase();
    const searchMatch = !searchTerm || 
                        (i.pet_name || "").toLowerCase().includes(searchTerm) || 
                        (i.client_name || "").toLowerCase().includes(searchTerm);

    if (!statusMatch || !staffMatch || !serviceMatch || !searchMatch) return false;

    // A started, unfinished visit is current whatever the booking's first date (multi-day
    // bookings, overdue visits), so the In Progress filter is not limited to the day/week window.
    if (filters.status === 'IN_PROGRESS') return true;
    
    // Date Filtering (Day/Week View)
    const visitDate = i.start_date;
    if (!visitDate) return false;

    let dateMatch = true;
    if (viewMode === 'DAY') {
      dateMatch = visitDate === today;
    } else if (viewMode === 'WEEK') {
      const visitStartOfWeek = getStartOfWeek(visitDate);
      dateMatch = visitStartOfWeek === startOfWeek;
    }

    return dateMatch;
  });

  // Sort filtered jobs chronologically (nearest upcoming first) for mobile view
  const sortedJobs = [...filteredJobs].sort((a, b) => {
    const dateA = a.start_date || '';
    const dateB = b.start_date || '';
    if (dateA !== dateB) return dateA.localeCompare(dateB);
    const timeA = a.start_time || a.window_start || '';
    const timeB = b.start_time || b.window_start || '';
    return timeA.localeCompare(timeB);
  });

  // Helper to resolve staff display name
  const resolveStaffName = (workerId) => {
    if (!workerId) return 'Unassigned';
    const resolved = staffList.find(s => (s.email || s.display_name) === workerId);
    return resolved ? resolved.display_name : workerId;
  };

  // Helper to format visit time for mobile display
  const formatVisitTime = (job) => {
    if (job.start_time) return job.start_time;
    if (job.window_start) return job.window_start;
    if (job.window_type) return job.window_type;
    return '';
  };

  const formatOccurrenceWindow = (job) => {
    return formatBookingWindow(job, job, { fallback: '' });
  };

  const formatVisitEnd = (job) => {
    if (job.occurrence_schedule_mode !== 'fixed' || !job.end_time) return '';
    const endDate = job.occurrence_end_date || job.end_date;
    return `${endDate || ''}${endDate ? ' ' : ''}${job.end_time}`;
  };

  // Never present an unavailable or still-loading in-progress read as zero visits.
  const inProgressLoading = inProgressUnavailable(filters) && inProgressIndex.status === INDEX_STATUS.LOADING;
  const inProgressNotice = !inProgressUnavailable(filters) ? null : inProgressLoading ? (
    <p className="micro-text" role="status" data-testid="scheduler-in-progress-loading">Loading in-progress visits…</p>
  ) : (
    <div role="alert" className="scheduler-in-progress-unavailable" data-testid="scheduler-in-progress-unavailable">
      In-progress visits are unavailable right now ({inProgressIndex.reason || 'UNAVAILABLE'}). Nothing is listed rather than an incomplete list.
    </div>
  );
  const countLabel = (n) => (!inProgressNotice ? n : inProgressLoading ? '…' : 'Unavailable');
  const renderInProgressBadge = (job) => {
    const n = inProgressVisitsFor(job).length;
    if (!n) return null;
    return (
      <span className="status-chip scheduler-in-progress" data-testid={`scheduler-in-progress-${requestIdOf(job)}`}>
        In progress · {n} visit{n === 1 ? '' : 's'}
      </span>
    );
  };
  // A contract-only row without a client id (staff view) cannot open a booking detail.
  const selectJob = (job) => {
    if (job._fromVisitContract && !job.client_id) return;
    onSelectPet(job);
  };

  const pendingIntake = items.filter(i => ['PENDING_REVIEW', 'MEET_GREET_REQUIRED', 'PROFILE_CREATED', 'READY_FOR_APPROVAL'].includes(i.status));
  const pendingChanges = items.filter(i => i.status === 'CANCELLATION_REQUESTED');

  return (
    <div className="master-scheduler">
      <div className="scheduler-header">
        <div className="header-left">
          <h2>Master Scheduler</h2>
          <div className="view-toggle">
            <button className={viewMode === 'DAY' ? 'active' : ''} onClick={() => setViewMode('DAY')}>Day View</button>
            <button className={viewMode === 'WEEK' ? 'active' : ''} onClick={() => setViewMode('WEEK')}>Week View</button>
          </div>
        </div>
      </div>

      <div className="filter-bar card">
        <div className="filter-group search">
          <label>Search</label>
          <input 
            type="text" 
            placeholder="Customer or pet..."
            value={filters.search || ''} 
            onChange={(e) => setFilters({...filters, search: e.target.value})}
            className="search-input"
          />
        </div>
        <div className="filter-group">
          <label>Staff</label>
          <select value={filters.staff} onChange={(e) => setFilters({...filters, staff: e.target.value})}>
            <option value="ALL">All Staff</option>
            {staffList.map(s => (
              <option key={s.email || s.display_name} value={s.email || s.display_name}>
                {s.display_name}
              </option>
            ))}
            <option value="">Unassigned</option>
            {/* Release 2: Filter by preferred sitter preference */}
            <option value="__HAS_PREFERENCE__">Has Sitter Preference</option>
          </select>
        </div>
        <div className="filter-group">
          <label>Status</label>
          <select value={filters.status} onChange={(e) => setFilters({...filters, status: e.target.value})}>
            <option value="ALL">All Active</option>
            <option value="ASSIGNED">Scheduled</option>
            <option value="IN_PROGRESS">In Progress</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Canceled</option>
            <option value="RESCHEDULED">Rescheduled</option>
          </select>
        </div>
        <div className="filter-group">
          <label>Service</label>
          <select value={filters.service} onChange={(e) => setFilters({...filters, service: e.target.value})}>
            <option value="ALL">All Services</option>
            {schedulerServiceOptions.map(service => (
              <option key={service.value} value={service.value}>{service.label}</option>
            ))}
          </select>
        </div>
        <div className="filter-actions">
          <button 
            className="btn-micro" 
            onClick={() => setFilters({ staff: 'ALL', status: 'ALL', service: 'ALL', search: '' })}
          >
            Clear Filters
          </button>
        </div>
      </div>

      <div className="scheduler-grid">
        {isMobile ? (
          /* Mobile: vertically scrollable list */
          <div className="scheduler-mobile-list">
            <div className="scheduler-mobile-list-header">
              <h3>{viewMode === 'DAY' ? "Today's" : "This Week's"} Visits</h3>
              <span className="badge-light">{countLabel(sortedJobs.length)}</span>
            </div>
            {inProgressNotice ? inProgressNotice : sortedJobs.length === 0 ? (
              <p className="scheduler-mobile-empty">No visits scheduled for the selected {viewMode === 'DAY' ? 'day' : 'week'}.</p>
            ) : (
              <div className="scheduler-mobile-visits">
                {sortedJobs.map(job => (
                  <div
                    key={job.PK}
                    className={`scheduler-mobile-visit-card ${!job.worker_id ? 'urgent' : ''}`}
                    style={{ borderLeftColor: getWorkerColor(job.worker_id) }}
                    onClick={() => selectJob(job)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') selectJob(job); }}
                  >
                    <div className="scheduler-mobile-visit-date">{job.start_date}</div>
                    {renderInProgressBadge(job)}
                    <div className="scheduler-mobile-visit-time">{formatVisitTime(job)}</div>
                    {(job.occurrence_window || job.occurrence_schedule_mode === 'fixed') && (
                      <>
                        <div className="scheduler-mobile-visit-service">
                          {getKnownServiceTypeLabel(job.service_type) ?? job.service_type}
                        </div>
                        <div className="scheduler-mobile-visit-window">{formatOccurrenceWindow(job)}</div>
                        {formatVisitEnd(job) && (
                          <div className="scheduler-mobile-visit-time">Ends {formatVisitEnd(job)}</div>
                        )}
                      </>
                    )}
                    <div className="scheduler-mobile-visit-client">{job.client_name || 'Unknown Client'}</div>
                    <div className="scheduler-mobile-visit-pet">{job.pet_name || ''}</div>
                    <div className="scheduler-mobile-visit-staff" style={{ color: getWorkerColor(job.worker_id) }}>
                      {!job.worker_id ? '⚠️ Unassigned' : resolveStaffName(job.worker_id)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          /* Desktop: timeline view */
          <div className="timeline-view card">
            <div className="card-header">
              <h3>{viewMode} Dispatcher Timeline</h3>
              <span className="badge-light" data-testid="scheduler-visit-count">{countLabel(filteredJobs.length)} Visits</span>
            </div>
            <div className="timeline-container">
              {inProgressNotice ? inProgressNotice : filteredJobs.length === 0 ? (
                <p className="empty-state">No matching visits found.</p>
              ) : (
                filteredJobs.map(job => (
                  <div 
                    key={job.PK} 
                    className={`scheduled-visit ${!job.worker_id ? 'urgent' : ''}`} 
                    style={{ borderLeftColor: getWorkerColor(job.worker_id) }}
                    onClick={() => selectJob(job)}
                    title="Click to view Care Card"
                    data-testid={`scheduler-row-${requestIdOf(job) || job.PK}`}
                  >
                    <div className="visit-main">
                      <span className="visit-pet">{job.pet_name || job.client_name}</span>
                      {renderInProgressBadge(job)}
                      <span className="visit-type">
                        {job.window_type
                          ? job.window_type
                          : getKnownServiceTypeLabel(job.service_type) ?? job.service_type}
                      </span>
                    </div>
                    <div className="visit-meta">
                      <span className="visit-time">
                        {job.start_date}{formatVisitTime(job) ? ` ${formatVisitTime(job)}` : ''}
                        {formatVisitEnd(job) ? ` – ${formatVisitEnd(job)}` : ''}
                      </span>
                      {formatOccurrenceWindow(job) && (
                        <span className="visit-window">{formatOccurrenceWindow(job)}</span>
                      )}
                      <span className="visit-staff" style={{ color: getWorkerColor(job.worker_id) }}>
                        {(() => {
                          if (!job.worker_id) return '⚠️ UNASSIGNED';
                          const resolved = staffList.find(s => (s.email || s.display_name) === job.worker_id);
                          return `Assigned to ${resolved ? resolved.display_name : job.worker_id}`;
                        })()}
                      </span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        <div className="sidebar-queue">
          {pendingChanges.length > 0 && (
            <div className="queue-card card urgent-border">
              <div className="card-header">
                <h3 className="urgent-text">Change Requests</h3>
                <span className="badge-urgent">{pendingChanges.length}</span>
              </div>
              <div className="queue-list">
                {pendingChanges.map(req => (
                  <div key={req.PK} className="queue-item cancellation-item" onClick={() => onSelectPet(req)}>
                    <div className="queue-info">
                      <strong>{req.client_name} - {req.pet_name}</strong>
                      <span className="urgent-text">CANCELLATION REQUESTED</span>
                      <p className="reason-preview">"{req.cancellation_reason?.substring(0, 40)}..."</p>
                    </div>
                    <button onClick={(e) => { e.stopPropagation(); onReview(req); }} className="btn-small urgent-bg">Review</button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="queue-card card">
            <div className="card-header">
              <h3>Intake Queue</h3>
              {pendingIntake.length > 0 && <span className="badge-light">{pendingIntake.length}</span>}
            </div>
            <div className="queue-list">
              {pendingIntake.map(req => (
                <div key={req.PK} className="queue-item" onClick={() => onSelectPet(req)}>
                  <div className="queue-info">
                    <strong>{req.client_name}</strong>
                    <span>{getKnownServiceTypeLabel(req.service_type) ?? req.service_type}</span>
                    <span className={`status-pill ${req.status}`}>{REQUEST_STATUSES.statuses?.[req.status]?.label || req.status.replace(/_/g, ' ')}</span>
                  </div>
                  <button onClick={(e) => { e.stopPropagation(); onReview(req); }} className="btn-small">Process</button>
                </div>
              ))}
              {pendingIntake.length === 0 && <p className="empty-state">Queue is empty</p>}
            </div>
          </div>
        </div>
      </div>

    </div>
  );
};

export default MasterScheduler;
