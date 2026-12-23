import type { VisitExecutionInfo } from '../utils/visitExecution';

export interface PetRequest {
  request_id: string;
  client_id: string;
  client_name: string;
  pet_name: string;
  pet_names?: string | string[] | null;
  service_type: string;
  selected_dates: string[];
  status: string;
  created_at: string;
  special_instructions?: string;
  address?: string;
  phone?: string;
  preferred_sitter?: string;
  timeframe?: string;
  worker_name?: string;
  assigned_sitter?: string;
  worker_id?: string;
  assigned_sitter_id?: string;
  job_id?: string;
  job_ids?: string[];
  completed_job_ids?: string[];
  payment_status?: string;
  job_completion_summary?: { total?: number; completed?: number; jobs?: JobOccurrence[] };
  visit_windows?: string[];
  occurrence_hydration_failed?: boolean;
  // S1: canonical commercial quote fields carried on the raw admin REQUEST read.
  quote_status?: string | null;
  quote_revision?: number | null;
  quote_amount_cents?: number | null;
  currency?: string | null;
  deposit_amount_cents?: number | null;
  payment_requirement?: string | null;
  quote_notes_client?: string | null;
  quote_notes_internal?: string | null;
  internal_pricing_notes?: string | null;
  quote_sent_at?: string | null;
  quote_accepted_at?: string | null;
  quote_accepted_revision?: number | null;
  quote_declined_at?: string | null;
  quote_declined_revision?: number | null;
  quote_declined_reason_client?: string | null;
  amount_paid_cents?: number | null;
  workflow_type?: string | null;
  visit_notes?: string | null;
  completed_at?: string | null;
  completed_by?: string | null;
  completed_count?: number | null;
}

/** S1: body of PATCH /admin/requests/{id}/quote (hard allowlist; integer cents). */
export interface AdminQuoteUpdatePayload {
  quote_amount_cents?: number;
  currency: string;
  deposit_amount_cents: number;
  payment_requirement: 'NONE' | 'DEPOSIT' | 'FULL';
  quote_notes_client: string;
  quote_notes_internal: string;
  internal_pricing_notes: string;
}

/** S1: partial responses; never used as editor truth (the request is re-read instead). */
export interface AdminQuoteUpdateResponse {
  message: string;
  request_id: string;
  quote_status: string;
  quote_revision: number;
  quote_amount_cents: number;
  currency: string;
  status?: string;
}

/** S2: the only decision literals the cancellation-decision route recognizes. */
export type CancellationDecision = 'APPROVE' | 'DENY';

/** S2: response of PUT /admin/cancel/decision (never used as the final truth; re-read instead). */
export interface CancellationDecisionResponse {
  message?: string;
  new_status?: string;
  sns_message_id?: string | null;
  /** D-4 (BE-CANCEL-1): the decision literal that was applied. */
  decision?: CancellationDecision;
  /** D-4 (BE-CANCEL-1): true when the same decision was already applied to this cycle. */
  idempotent_replay?: boolean;
  /** D-4 (BE-CANCEL-1): follow-up failures (also appended to REQUEST.sync_failures). */
  warnings?: Array<{ type?: string; error?: string }>;
}

/** S2: entry the backend appends to REQUEST.sync_failures (calendar cleanup, SNS, ...). */
export interface SyncFailureEntry {
  type?: string;
  error?: string;
  timestamp?: string;
}

export interface AdminQuoteSendResponse {
  message: string;
  request_id: string;
  quote_status: string;
  quote_revision: number;
  quote_amount_cents: number;
  status?: string;
}

export interface JobOccurrence {
  job_id: string;
  request_id: string;
  occurrence_date?: string;
  occurrence_end_date?: string;
  occurrence_window?: string;
  occurrence_index?: number;
  total_occurrences?: number;
  status: string;
  worker_id?: string;
  worker_name?: string;
  start_time?: string;
  end_time?: string;
  started_at?: string;
  started_by?: string;
  completed_at?: string;
  completed_by?: string;
  visit_notes?: string;
  /** B2: 'ON_TIME' | 'LATE', recorded by the server at Start. */
  start_timing?: string | null;
  /** B2: server-computed schedule for this exact visit (display only; actions re-checked). */
  execution?: VisitExecutionInfo | null;
}

/**
 * OPS-3A.3A: Client-safe quote projection returned by GET /client/quotes/{requestId}.
 *
 * Mirrors the backend hard-allowlist projection (build_client_quote_projection /
 * CLIENT_QUOTE_ALLOWLIST). Only client-safe fields are modeled here — internal/
 * admin quote fields (quote_notes_internal, quote_history, audit_log, Stripe ids,
 * etc.) are deliberately absent, as are quote_declined_revision /
 * quote_declined_reason_client (not emitted to clients).
 *
 * Nullability reflects actual API behavior: the allowlist always emits these keys,
 * but values can be null when the underlying record has not set them (e.g. no
 * acceptance timestamp before acceptance, no client notes).
 *
 * quote_status is one of: NOT_REQUIRED | DRAFT | SENT | ACCEPTED | DECLINED | SUPERSEDED.
 */
export interface ClientQuote {
  request_id: string;
  quote_status: string;
  quote_revision: number;
  quote_amount_cents: number;
  currency: string;
  deposit_amount_cents: number;
  payment_requirement: string;
  payment_status: string | null;
  payment_required: boolean;
  quote_notes_client: string | null;
  quote_sent_at: string | null;
  quote_accepted_at: string | null;
  quote_accepted_revision: number | null;
  // Client-safe booking/request context (from the REQUEST record).
  service_type: string | null;
  pet_names: string[] | null;
  selected_dates: string[] | null;
  start_date: string | null;
  end_date: string | null;
}

/**
 * OPS-3A.3A: Response of POST /client/quotes/{requestId}/accept.
 *
 * Includes the read-only booking-readiness echo (booking_ready / booking_ready_reason)
 * which is NOT part of the GET projection — it is computed per-accept and never
 * persists an APPROVED booking. payment_requirement/payment_status are informational.
 */
export interface ClientQuoteAcceptResponse {
  message: string;
  request_id: string;
  quote_status: string;
  quote_revision: number;
  quote_accepted_revision: number | null;
  quote_accepted_at: string | null;
  booking_ready: boolean;
  booking_ready_reason: string | null;
  payment_requirement: string | null;
  payment_status: string | null;
}

/**
 * OPS-3A.3A: Response of POST /client/quotes/{requestId}/decline.
 *
 * quote_declined_reason_client is echoed only when a reason was submitted; the
 * client UI (Decision 4) does not re-display it after a successful decline.
 */
export interface ClientQuoteDeclineResponse {
  message: string;
  request_id: string;
  quote_status: string;
  quote_revision: number;
  quote_declined_at: string | null;
  quote_declined_reason_client?: string;
}

export interface Staff {
  staff_id: string;
  name: string;
  display_name?: string;
  email: string;
  role: string;
  status: string;
  is_active?: boolean;
  is_assignable?: boolean;
}

export interface Client {
  client_id: string;
  name: string;
  email: string;
  phone: string;
  status: string;
}
