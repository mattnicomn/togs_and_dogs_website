import React, { useEffect, useRef, useState } from 'react';
import { getAdminRequest, startJob, completeJob } from '../api/client';
import { visitActionState, visitProgress } from '../utils/visitExecution';

/**
 * R2: Start / Complete for each exact visit of a scheduled booking (web).
 *
 * Loads the booking detail (GET /admin/requests/{id}?clientId=…), whose visit list
 * the server already scopes to the signed-in staff member's own visits. Each button
 * sends that visit's exact job_id + request_id. The server enforces ownership:
 * staff can act only on visits assigned to them (403 otherwise).
 *
 * A shared in-flight lock prevents double submits and Start/Complete races.
 */
const resolveIds = (item) => {
  const reqId = item?.request_id || (String(item?.PK || '').startsWith('REQ#') ? String(item.PK).slice(4) : null);
  const clientId = item?.client_id || (String(item?.SK || '').startsWith('CLIENT#') ? String(item.SK).slice(7) : null);
  return { reqId, clientId };
};

const formatDay = (d) => {
  if (!d) return 'Date TBD';
  const parsed = new Date(`${d}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? d : parsed.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
};

const fetchVisits = (reqId, clientId) =>
  new Promise((resolve) => resolve(getAdminRequest(reqId, clientId)))
    .then((detail) => ({ ok: true, jobs: detail?.job_completion_summary?.jobs || [] }))
    .catch((err) => ({ ok: false, status: err?.status }));

const normalizeIdentity = (value) => (typeof value === 'string' ? value.trim().toLowerCase() : '');

const canViewerReadNote = (userRole, userEmail, request, jobItem) => {
  if (userRole === 'owner' || userRole === 'admin') return true;
  if (userRole !== 'staff') return false;
  if (userEmail === null) return false;
  const viewer = normalizeIdentity(userEmail);
  const jobWorker = normalizeIdentity(jobItem?.worker_id || jobItem?.assigned_sitter_id);
  const parentWorker = normalizeIdentity(request?.worker_id || request?.assigned_sitter_id);
  const assignedWorker = jobWorker || parentWorker;
  const completedBy = normalizeIdentity(jobItem?.completed_by || request?.completed_by);
  if (viewer) {
    if (assignedWorker) return assignedWorker === viewer;
    if (completedBy) return completedBy === viewer;
    return false;
  }
  if (jobWorker && parentWorker && jobWorker !== parentWorker) return false;
  return userEmail === undefined;
};

const VisitExecutionPanel = ({ request, userRole, userEmail, selectedJobId = null, onChanged }) => {
  const { reqId, clientId } = resolveIds(request);
  const [jobs, setJobs] = useState([]);
  const [loadState, setLoadState] = useState('loading');
  const [busyJob, setBusyJob] = useState(null);
  const [notes, setNotes] = useState({});
  const [message, setMessage] = useState(null);
  const lockRef = useRef(false);

  useEffect(() => {
    let active = true;
    if (!reqId || !clientId) return undefined;
    fetchVisits(reqId, clientId).then((res) => {
      if (!active) return;
      setJobs(res.ok ? res.jobs : []);
      setLoadState(res.ok ? 'ready' : (res.status === 403 ? 'forbidden' : 'error'));
    });
    return () => { active = false; };
  }, [reqId, clientId]);

  if (!['owner', 'admin', 'staff'].includes(userRole)) return null;
  if (!reqId || !clientId) return null;

  const reload = () => fetchVisits(reqId, clientId).then((res) => {
    setJobs(res.ok ? res.jobs : []);
    setLoadState(res.ok ? 'ready' : (res.status === 403 ? 'forbidden' : 'error'));
  });

  const act = async (job, kind) => {
    if (lockRef.current) return;
    if (typeof job?.job_id !== 'string' || !job.job_id.trim()) {
      setMessage({ type: 'error', text: 'Exact visit identity is unavailable. Refresh before updating this visit.' });
      return;
    }
    lockRef.current = true;
    setBusyJob(job.job_id);
    setMessage(null);
    try {
      if (kind === 'start') {
        const result = await startJob(job.job_id, job.request_id || reqId);
        // B2: the server records a late start and explains it.
        setMessage(result?.warning
          ? { type: 'warning', text: `Visit started. ${result.warning}` }
          : { type: 'success', text: 'Visit started.' });
      } else {
        await completeJob(job.job_id, job.request_id || reqId, notes[job.job_id] || '');
        setNotes((prev) => ({ ...prev, [job.job_id]: '' }));
        setMessage({ type: 'success', text: 'Visit marked complete. Thank you!' });
      }
      await reload();
      onChanged?.();
    } catch (err) {
      if (err?.status === 403) {
        setMessage({ type: 'error', text: err.message || 'You can only update visits assigned to you.' });
      } else if (err?.status === 401) {
        setMessage({ type: 'error', text: 'Your session has ended. Please sign in again.' });
      } else {
        setMessage({ type: 'error', text: `Couldn't update this visit: ${err?.message || 'please try again.'}` });
      }
    } finally {
      lockRef.current = false;
      setBusyJob(null);
    }
  };

  return (
    <section className="card-section visit-execution-panel" data-testid="visit-execution-panel" style={{ marginTop: '24px' }}>
      <h3>Visits</h3>
      {loadState === 'loading' && <p className="micro-text">Loading visits…</p>}
      {loadState === 'error' && (
        <div role="alert">
          <p>We couldn&apos;t load the visits for this booking.</p>
          <button type="button" className="btn-small" onClick={reload}>Try again</button>
        </div>
      )}
      {loadState === 'forbidden' && <p role="alert">You can only see visits assigned to you.</p>}
      {loadState === 'ready' && jobs.length === 0 && (
        <p className="micro-text">No visits are scheduled for you on this booking yet.</p>
      )}
      {message && (
        <p className={`visit-message visit-message--${message.type}`} role={message.type === 'error' ? 'alert' : 'status'}>
          {message.text}
        </p>
      )}
      {loadState === 'ready' && jobs.length > 0 && (
        <ul className="visit-list" style={{ listStyle: 'none', padding: 0, margin: '12px 0 0', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {jobs.map((job, idx) => {
            const statusUpper = String(job.status || '').toUpperCase();
            const done = statusUpper === 'COMPLETED';
            const cancelled = statusUpper === 'CANCELLED';
            const terminal = done || cancelled;
            const started = Boolean(job.started_at) || statusUpper === 'IN_PROGRESS';
            const hasExactId = typeof job.job_id === 'string' && job.job_id.trim().length > 0;
            const isSelected = Boolean(selectedJobId && hasExactId && selectedJobId === job.job_id);
            // B2: Start only when the server schedule allows it; Complete only after Start.
            // AG-4B: never offer an action without the exact visit identity.
            const state = visitActionState(job);
            const busy = busyJob === job.job_id;
            const label = `Visit ${job.occurrence_index || idx + 1} – ${formatDay(job.occurrence_date)}`;
            return (
              <li
                key={job.job_id || idx}
                className="content-box visit-row"
                data-testid={`visit-row-${job.job_id || idx}`}
                data-selected-visit={isSelected ? 'true' : undefined}
                style={{
                  padding: '12px 16px',
                  ...(isSelected ? { borderLeft: '4px solid var(--primary, #2563eb)' } : {}),
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
                  <div>
                    <strong>{label}</strong>
                    {isSelected && (
                      <span className="status-chip" style={{ marginLeft: '8px', fontSize: '0.7rem', padding: '2px 8px', minWidth: 'auto' }}>
                        Selected Visit
                      </span>
                    )}
                    <div className="micro-text">
                      {done ? 'Completed' : cancelled ? 'Cancelled' : started ? 'In Progress' : 'Not started'}
                      {visitProgress(job).lateStart && (
                        <span className="visit-late-start" data-testid={`visit-late-${job.job_id}`}> · Late start</span>
                      )}
                      {job.worker_name ? ` · ${job.worker_name}` : ''}
                    </div>
                    {!done && state.message && (
                      <div className="micro-text visit-execution-note" data-testid={`visit-note-${job.job_id}`}>{state.message}</div>
                    )}
                  </div>
                  {!terminal && hasExactId && (state.canStart || state.canComplete) && (
                    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                      {state.canStart && (
                        <button type="button" className="button-secondary btn-visit-start" disabled={Boolean(busyJob)}
                          onClick={() => act(job, 'start')} aria-label={`Start ${label}`}>
                          {busy ? 'Starting…' : 'Start Visit'}
                        </button>
                      )}
                      {state.canComplete && (
                        <button type="button" className="button-primary btn-visit-complete" disabled={Boolean(busyJob)}
                          onClick={() => act(job, 'complete')} aria-label={`Complete ${label}`}>
                          {busy ? 'Saving…' : 'Complete Visit'}
                        </button>
                      )}
                    </div>
                  )}
                  {!terminal && !hasExactId && (
                    <span className="micro-text" style={{ color: 'var(--danger, #dc2626)' }}>
                      Refresh required: exact visit identity unavailable.
                    </span>
                  )}
                </div>
                {!terminal && hasExactId && state.canComplete && (
                  <div style={{ marginTop: '8px' }}>
                    <label className="micro-text" htmlFor={`visit-notes-${job.job_id}`}>Visit notes (optional)</label>
                    <textarea id={`visit-notes-${job.job_id}`} rows="2" maxLength={500}
                      value={notes[job.job_id] || ''}
                      onChange={(e) => setNotes((prev) => ({ ...prev, [job.job_id]: e.target.value }))}
                      style={{ width: '100%', marginTop: '4px' }} />
                  </div>
                )}
                {done && job.visit_notes && canViewerReadNote(userRole, userEmail, request, job) && (
                  <p className="micro-text" style={{ marginTop: '6px' }}>Notes: {job.visit_notes}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
};

export default VisitExecutionPanel;
