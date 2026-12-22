import React, { useEffect, useState } from 'react';
import * as apiClient from '../api/client';
import { isVisitReadContractEnabled } from '../config/featureFlags';
import { getKnownServiceTypeLabel } from '../utils/serviceLabels';
import { adaptClientBookingVisitsResponse } from '../utils/visitContractAdapter';
import { INCOMPATIBLE_VISIT_RESPONSE_MESSAGE, isCompatibleClientVisitsPayload } from '../utils/visitContractCompat';

const resolveGetClientBookingVisits = () =>
  Object.prototype.hasOwnProperty.call(apiClient, 'getClientBookingVisits') &&
  typeof apiClient.getClientBookingVisits === 'function'
    ? apiClient.getClientBookingVisits
    : null;

const OUTCOME_LABEL = {
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  IN_PROGRESS: 'In Progress',
  SCHEDULED: 'Scheduled',
  ASSIGNED: 'Scheduled',
  NOT_STARTED: 'Scheduled',
};

/**
 * AG-4B customer per-visit chronological history section for `ClientPortal`.
 * Self-gates on `isVisitReadContractEnabled()` so zero undeployed endpoints are
 * called until backend compatibility is enabled. Uses `adaptClientBookingVisitsResponse`
 * to enforce the strict client-safe allowlist (zero internal `visit_notes` or emails).
 */
export default function ClientBookingVisitHistory({ request, refreshToken = 0 }) {
  const enabled = isVisitReadContractEnabled();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [adapted, setAdapted] = useState(null);
  const [loadedToken, setLoadedToken] = useState(null);

  const requestId =
    request?.request_id || (String(request?.PK || '').startsWith('REQ#') ? String(request.PK).slice(4) : null);

  useEffect(() => {
    if (!enabled || !requestId || !open) return undefined;
    if (loadedToken === null || loadedToken === refreshToken) return undefined;
    const fetchVisits = resolveGetClientBookingVisits();
    if (!fetchVisits) return undefined;
    let active = true;
    Promise.resolve(fetchVisits(requestId))
      .then((payload) => {
        if (!active) return;
        if (!isCompatibleClientVisitsPayload(payload)) {
          setAdapted(null);
          setError(INCOMPATIBLE_VISIT_RESPONSE_MESSAGE);
          return;
        }
        setAdapted(adaptClientBookingVisitsResponse(payload));
        setLoadedToken(refreshToken);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(err?.message || 'Unable to load individual visit history right now.');
      });
    return () => {
      active = false;
    };
  }, [enabled, loadedToken, open, refreshToken, requestId]);

  if (!enabled || !requestId) {
    return null;
  }

  const loadVisits = async () => {
    const fetchVisits = resolveGetClientBookingVisits();
    if (!fetchVisits) return;
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchVisits(requestId);
      if (!isCompatibleClientVisitsPayload(payload)) {
        setAdapted(null);
        setError(INCOMPATIBLE_VISIT_RESPONSE_MESSAGE);
        return;
      }
      setAdapted(adaptClientBookingVisitsResponse(payload));
      setLoadedToken(refreshToken);
    } catch (err) {
      setError(err?.message || 'Unable to load individual visit history right now.');
    } finally {
      setLoading(false);
    }
  };

  const toggleAndLoad = async () => {
    const nextOpen = !open;
    setOpen(nextOpen);
    if (!nextOpen || (adapted && loadedToken === refreshToken) || loading) return;
    await loadVisits();
  };

  return (
    <div style={{ marginTop: '10px' }} data-testid={`client-visit-history-${requestId}`}>
      <button
        type="button"
        className="button-secondary btn-small"
        aria-expanded={open}
        onClick={toggleAndLoad}
      >
        {open ? 'Hide Visit Schedule & History' : 'View Visit Schedule & History'}
      </button>

      {open && (
        <div
          className="content-box"
          style={{ marginTop: '8px', padding: '12px 14px', borderRadius: '8px' }}
        >
          {loading && <p className="micro-text">Loading visits…</p>}
          {error && (
            <p role="alert" style={{ color: '#dc2626', fontSize: '0.85rem', margin: 0 }}>
              {error}
            </p>
          )}
          {adapted && (
            <>
              <div style={{ marginBottom: '8px', fontSize: '0.88rem' }}>
                <strong>{adapted.summaryLabel}</strong>
              </div>
              {adapted.visits.length === 0 ? (
                <p className="micro-text" style={{ margin: 0 }}>
                  Individual visit details are not yet scheduled for this booking.
                </p>
              ) : (
                <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {adapted.visits.map((visit) => (
                    <li
                      key={`${visit.visit_number}-${visit.visit_date}`}
                      style={{
                        padding: '8px 10px',
                        borderRadius: '6px',
                        border: '1px solid var(--border-soft, rgba(128,128,128,0.25))',
                        fontSize: '0.85rem',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                        <span>
                          <strong>Visit {visit.visit_number}:</strong> {visit.visit_date} · {visit.window.label}
                        </span>
                        <strong>{OUTCOME_LABEL[visit.outcome] || 'Status unavailable'}</strong>
                      </div>
                      <div style={{ marginTop: '4px', fontSize: '0.8rem', color: 'var(--text-secondary, #666)' }}>
                        <span>{getKnownServiceTypeLabel(visit.service_type) || visit.service_type}</span>
                        {visit.staff_first_name ? <span> · Sitter: {visit.staff_first_name}</span> : null}
                        {visit.completed_at_display ? <span> · Completed {visit.completed_at_display}</span> : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
