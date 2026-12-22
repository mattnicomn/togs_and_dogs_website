import CONFIG from './config';
import { getIdToken } from './auth';
import { API_PATHS, buildPath } from '../generated/contracts.js';
import { isVisitReadContractEnabled } from '../config/featureFlags';



export const request = async (path, method = 'GET', data = null, isProtected = false) => {
  const options = {
    method,
    headers: {
      'Content-Type': 'application/json'
    }
  };

  if (isProtected) {
    const token = await getIdToken();
    if (token) {
      options.headers['Authorization'] = token;
    }
  }

  if (data) {
    options.body = JSON.stringify(data);
  }

  const response = await fetch(`${CONFIG.API_URL}${path}`, options);
  
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    const errorMessage = errorData.error || errorData.message || `Request failed with status ${response.status}`;
    // WEB-CANCEL-1: keep the HTTP status on the error (message unchanged for all callers).
    const err = new Error(errorMessage);
    err.status = response.status;
    // R2: keep the server's machine-readable code (e.g. APPROVAL_BLOCKED_MEET_GREET).
    if (typeof errorData.code === 'string') err.code = errorData.code;
    throw err;
  }
  
  return response.json();
};

export const submitRequest = (data) => request(API_PATHS.public.submitRequest, 'POST', data);

// Release 6F: Admin-created booking (authenticated, owner/admin only)
export const createAdminBooking = (data) => request(API_PATHS.client.submitRequest, 'POST', { ...data, source: 'admin_created' }, true);

// Release 6F / 1B.5B-A: List pets for a specific client.
// includeInactive=true returns both active and archived pets (staff/admin only).
export const listAdminClientPets = (clientId, includeInactive = false) => {
  const base = `${API_PATHS.admin.getPets}?clientId=${encodeURIComponent(clientId)}`;
  return request(includeInactive ? `${base}&includeInactive=true` : base, 'GET', null, true);
};

// Release 2: Public staff-options endpoint for preferred sitter selection.
// Returns only sanitized display names — no sensitive data exposed.
export const getStaffOptions = () => request(API_PATHS.public.staffOptions, 'POST', { action: 'staff-options' });

// Authenticated Client Portal Calls
export const getClientRequests = () => request(API_PATHS.client.getRequests, 'GET', null, true);
export const submitClientRequest = (data) => request(API_PATHS.client.submitRequest, 'POST', data, true);
export const getClientPets = () => request(API_PATHS.client.getPets, 'GET', null, true);
export const updateClientPet = (petId, data) => request(buildPath(API_PATHS.client.updatePet, { petId }), 'PUT', data, true);

// R2: client quote view and accept/decline (deployed OPS-3A.2 routes). The server
// resolves the client from the session; no client_id is ever sent. Accept/decline
// carry only the revision the client saw, so a changed quote returns 409.
export const getClientQuote = (requestId) =>
  request(buildPath(API_PATHS.client.getQuote, { requestId }), 'GET', null, true);

export const acceptClientQuote = (requestId, expectedRevision) =>
  request(buildPath(API_PATHS.client.acceptQuote, { requestId }), 'POST',
    { expected_revision: expectedRevision }, true);

export const declineClientQuote = (requestId, expectedRevision, declineReason) => {
  const body = { expected_revision: expectedRevision };
  const trimmed = typeof declineReason === 'string' ? declineReason.trim() : '';
  if (trimmed) body.decline_reason = trimmed;
  return request(buildPath(API_PATHS.client.declineQuote, { requestId }), 'POST', body, true);
};

// Protected Admin Calls
export const getAdminRequests = (status = 'PENDING_REVIEW', startKey = null, timeframe = null) => {
  let url = `${API_PATHS.admin.getRequests}?status=${status}`;
  if (startKey) url += `&startKey=${encodeURIComponent(startKey)}`;
  if (timeframe) url += `&timeframe=${timeframe}`;
  return request(url, 'GET', null, true);
};


export const reviewRequest = (requestId, clientId, status, reason = "") => 
  request(API_PATHS.admin.review, 'POST', { 
    request_id: requestId, 
    client_id: clientId, 
    status, 
    reason 
  }, true);

// R2: client-level Meet & Greet verification (no request_id). Marks only the client
// profile; the booking's status is not changed.
export const verifyClientMeetGreet = (clientId) =>
  request(API_PATHS.admin.review, 'POST', { client_id: clientId, status: 'VERIFY_MEET_GREET' }, true);

// R2: visit Start / Complete for one exact visit. Staff may act only on visits
// assigned to them (enforced by the server).
export const startJob = (jobId, requestId) =>
  request(API_PATHS.admin.jobStart, 'POST', { job_id: jobId, request_id: requestId }, true);

export const completeJob = (jobId, requestId, visitNotes = '') => {
  const body = { job_id: jobId, request_id: requestId };
  const notes = typeof visitNotes === 'string' ? visitNotes.trim() : '';
  if (notes) body.visit_notes = notes;
  return request(API_PATHS.admin.jobComplete, 'POST', body, true);
};

export const assignWorker = (jobId, reqId, clientId, workerId, workerName) => 
  request(API_PATHS.admin.assign, 'POST', { 
    job_id: jobId, 
    req_id: reqId, 
    client_id: clientId,
    worker_id: workerId,
    worker_name: workerName
  }, true);

// W2A: Owner/admin canonical REQUEST-based quote bridge (OPS-3A).
// These call the already-deployed canonical endpoints:
//   PATCH /admin/requests/{requestId}/quote     (draft/update)
//   POST  /admin/requests/{requestId}/quote/send (DRAFT -> SENT)
// No Stripe/payment coupling and no booking-status mutation — quote_status is the
// authoritative commercial lifecycle (see docs/planning/petcare-hero-quote-contract.md).

// Draft/update the canonical quote. `payload` carries only the deployed recognized
// fields: quote_amount_cents, currency, deposit_amount_cents, payment_requirement
// (NONE|DEPOSIT|FULL), quote_notes_client, quote_notes_internal, internal_pricing_notes.
// requestId-only lookup is server-resolved; no client_id is required in the body.
export const updateAdminRequestQuote = (requestId, payload) =>
  request(buildPath(API_PATHS.admin.updateQuote, { requestId }), 'PATCH', payload, true);

// Transition the canonical quote DRAFT -> SENT. The send endpoint takes no
// client-supplied revision; the server reads the current revision and guards it
// atomically (409 on a concurrent change). No request body is sent.
export const sendAdminRequestQuote = (requestId) =>
  request(buildPath(API_PATHS.admin.sendQuote, { requestId }), 'POST', null, true);

export const getGoogleStatus = () => request('/admin/auth/status', 'GET', null, true);

export const initiateGoogleAuth = () => request('/admin/auth/google', 'GET', null, true);

export const getStaff = () => request(API_PATHS.admin.getStaff, 'GET', null, true);
export const createStaff = (data) => request(API_PATHS.admin.getStaff, 'POST', data, true);
export const updateStaff = (staffId, data) => request(`/admin/staff/${staffId}`, 'PATCH', data, true);
export const disableStaff = (staffId, data = null) => request(`/admin/staff/${staffId}`, 'DELETE', data, true);

export const onboardStaff = (data) => request('/admin/staff/onboard', 'POST', data, true);
export const linkCognitoUser = (staffId, data) => request(`/admin/staff/${staffId}/link-cognito`, 'POST', data, true);
export const resendInvite = (staffId) => request(`/admin/staff/${staffId}/resend-invite`, 'POST', null, true);
export const resetStaffPassword = (staffId) => request(`/admin/staff/${staffId}/reset-password`, 'POST', null, true);
export const setStaffTempPassword = (staffId, password) => request(`/admin/staff/${staffId}/set-temp-password`, 'POST', { password }, true);

export const getClients = () => request(API_PATHS.admin.getClients, 'GET', null, true);
export const createClient = (data) => request(API_PATHS.admin.getClients, 'POST', data, true);
export const updateClient = (clientId, data) => request(`/admin/clients/${clientId}`, 'PATCH', data, true);
export const disableClient = (clientId) => request(`/admin/clients/${clientId}/disable`, 'POST', null, true);

export const onboardClient = (data) => request('/admin/clients/onboard', 'POST', data, true);
export const resendClientInvite = (clientId) => request(`/admin/clients/${clientId}/resend-invite`, 'POST', null, true);
export const resetClientPassword = (clientId) => request(`/admin/clients/${clientId}/reset-password`, 'POST', null, true);
export const setClientTempPassword = (clientId, password) => request(`/admin/clients/${clientId}/set-temp-password`, 'POST', { password }, true);
export const linkClientCognitoUser = (clientId, data) => request(`/admin/clients/${clientId}/link-cognito`, 'POST', data, true);






export const completeGoogleAuth = (code, state) => 
  request(`/admin/auth/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`, 'GET', null, false);

// Care Card / Pet Operations
export const getPet = (petId, clientId) => 
  request(`${buildPath(API_PATHS.admin.getPetById, { petId })}?clientId=${clientId}`, 'GET', null, true);

export const updatePet = (petId, clientId, data) => 
  request(buildPath(API_PATHS.admin.updatePet, { petId }), 'PUT', { ...data, client_id: clientId }, true);

export const createPet = (data) => 
  request(API_PATHS.admin.createPet, 'POST', data, true);

// Booking Change Management
export const requestCancellation = (requestId, clientId, reason) =>
  request(API_PATHS.client.requestCancellation, 'POST', { request_id: requestId, client_id: clientId, reason }, true);

// WEB-CANCEL-1: authoritative single-request read (owner/admin/staff; tenant-checked
// server-side). Used to verify a pending cancellation before and after a decision.
export const getAdminRequest = (requestId, clientId) =>
  request(`${buildPath(API_PATHS.admin.getRequest, { requestId })}?clientId=${encodeURIComponent(clientId)}`, 'GET', null, true);

// WEB-CANCEL-1: errors carry the HTTP status and the server's machine-readable `code`
// so callers can branch on 4xx/409 without parsing message text. The message is
// unchanged from `request()` for every existing caller.
export class CancellationDecisionError extends Error {
  constructor(message, status, code) {
    super(message);
    this.name = 'CancellationDecisionError';
    this.status = status;
    this.code = code;
  }
}

// WEB-CANCEL-1: owner/admin cancellation decision.
// PUT /admin/cancel/decision with exactly
//   { request_id, client_id, decision: 'APPROVE' | 'DENY', note, cancellation_request_id }.
// The cycle id is required here (callers must take it from an authoritative read).
// NOTE: the currently deployed backend may ignore cancellation_request_id; server-side
// cycle enforcement requires the separately approved BE-CANCEL-1 backend release.
// Never retried automatically.
export const processCancellationDecision = async (requestId, clientId, decision, note, cancellationRequestId) => {
  if (decision !== 'APPROVE' && decision !== 'DENY') {
    throw new CancellationDecisionError("Decision must be exactly 'APPROVE' or 'DENY'.", 0, 'INVALID_DECISION');
  }
  if (typeof cancellationRequestId !== 'string' || !cancellationRequestId.trim()) {
    throw new CancellationDecisionError('Missing cancellation request identity.', 0, 'MISSING_CANCELLATION_REQUEST_ID');
  }
  const token = await getIdToken();
  const response = await fetch(`${CONFIG.API_URL}${API_PATHS.admin.cancelDecision}`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: token } : {})
    },
    body: JSON.stringify({
      request_id: requestId,
      client_id: clientId,
      decision,
      note: typeof note === 'string' ? note : '',
      cancellation_request_id: cancellationRequestId
    })
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    const message = errorData.error || errorData.message || `Request failed with status ${response.status}`;
    throw new CancellationDecisionError(message, response.status, errorData.code);
  }
  return response.json();
};

// Operational Management
export const performAdminAction = (pk, sk, action, records = null, extraData = null) => {
  const payload = { action, ...extraData };
  if (records) {
    payload.records = records;
  } else if (pk && sk) {
    payload.PK = pk;
    payload.SK = sk;
  }
  return request(API_PATHS.admin.postAction, 'POST', payload, true);
};

// Permanent purge — backend enforces DELETED status guard before removing from DynamoDB
export const purgeRecord = (pk, sk) =>
  request(API_PATHS.admin.postAction, 'POST', { PK: pk, SK: sk, action: 'PURGE' }, true);

export const purgeRecordsBulk = (records, dryRun = false) =>
  request(API_PATHS.admin.postAction, 'POST', { records, action: 'PURGE', dry_run: dryRun }, true);

export const disconnectGoogle = () => 
  request('/admin/auth/google', 'DELETE', null, true);

export const getExportData = () => request(API_PATHS.admin.exportData, 'GET', null, true);

// Release 12R: Stripe Payment Session Creation / Retrieval
export const createPaymentSession = (requestId, clientId, amountCents) =>
  request(`/admin/requests/${requestId}/payment-session`, 'POST', {
    client_id: clientId,
    amount_cents: amountCents
  }, true);

// Release 12V: Send payment-link email
export const sendPaymentEmail = (requestId, clientId) =>
  request(`/admin/requests/${requestId}/send-payment-email`, 'POST', {
    client_id: clientId
  }, true);

// Release 19L: Fetch safe tenant display metadata
export const getTenantInfo = (expectedTenantSlug = null) => {
  const suffix = expectedTenantSlug
    ? `?expectedTenantSlug=${encodeURIComponent(expectedTenantSlug)}`
    : '';
  return request(`${API_PATHS.admin.tenantInfo}${suffix}`, 'GET', null, true);
};

// AG-4B: PR #114 (rev 4) / PR #116 visit-level read endpoints (gated by VITE_B3_VISIT_READ_CONTRACT).
const assertVisitReadContractEnabled = () => {
  if (!isVisitReadContractEnabled()) {
    throw new Error('Visit-level read contract is disabled until backend deployment is enabled.');
  }
};

const encodeVisitParams = (entries) =>
  Object.entries(entries)
    .filter(([, val]) => val !== undefined && val !== null && String(val) !== '')
    .map(([key, val]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(val))}`)
    .join('&');

export const getAdminVisitQueue = ({ queue, from = null, to = null, limit = null, cursor = null }) => {
  assertVisitReadContractEnabled();
  const qs = encodeVisitParams({ view: 'visits', queue, from, to, limit, cursor });
  return request(`${API_PATHS.admin.getRequests}?${qs}`, 'GET', null, true);
};

export const getAdminVisitCounts = ({ from = null, to = null } = {}) => {
  assertVisitReadContractEnabled();
  const qs = encodeVisitParams({ view: 'visit_counts', from, to });
  return request(`${API_PATHS.admin.getRequests}?${qs}`, 'GET', null, true);
};

export const getAdminCancellationRequests = ({ limit = null, cursor = null } = {}) => {
  assertVisitReadContractEnabled();
  const qs = encodeVisitParams({ view: 'cancellation_requests', limit, cursor });
  return request(`${API_PATHS.admin.getRequests}?${qs}`, 'GET', null, true);
};

export const getStaffVisitSchedule = ({ scope, from = null, to = null, limit = null, cursor = null }) => {
  assertVisitReadContractEnabled();
  const qs = encodeVisitParams({ view: 'visits', scope, from, to, limit, cursor });
  return request(`${API_PATHS.admin.getRequests}?${qs}`, 'GET', null, true);
};

export const getClientBookingVisits = (requestId) => {
  assertVisitReadContractEnabled();
  const qs = encodeVisitParams({ view: 'visits', request_id: requestId });
  return request(`${API_PATHS.client.getRequests}?${qs}`, 'GET', null, true);
};


