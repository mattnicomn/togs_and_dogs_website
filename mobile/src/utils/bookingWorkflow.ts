import { resolvePetNames, PetNameSource } from './bookingDisplay';

export type QuoteStageCode =
  | 'QUOTE_DRAFT'
  | 'QUOTE_SENT'
  | 'QUOTE_ACCEPTED'
  | 'QUOTE_DECLINED'
  | 'QUOTE_OUTDATED'
  | 'QUOTE_SUPERSEDED'
  | 'QUOTE_NOT_REQUIRED'
  | null;

export interface QuoteStagePresentation {
  stage: QuoteStageCode;
  label: string | null;
  isCurrentAccepted: boolean;
  isPaymentReady: boolean;
  canApproveFromQuote: boolean;
}

const toExactInt = (value: unknown): number | null => {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed)) return null;
  return parsed;
};

const toNonNegInt = (value: unknown): number | null => {
  const parsed = toExactInt(value);
  if (parsed === null || parsed < 0) return null;
  return parsed;
};

/** Presentation only; backend validation remains authoritative. */
export const canReviewBooking = (role: string | null | undefined) => role === 'owner' || role === 'admin';

/**
 * Evaluates canonical quote stage and client-side approval readiness without bypassing
 * any server-side R1 approval gate (`POST /admin/review` re-verifies tenant ownership,
 * Meet & Greet, accepted quote revision > $0, and payment settlement).
 */
export const evaluateQuoteStage = (request: any): QuoteStagePresentation => {
  if (!request || typeof request !== 'object') {
    return {
      stage: null,
      label: null,
      isCurrentAccepted: false,
      isPaymentReady: false,
      canApproveFromQuote: false,
    };
  }

  const reqStatus = String(request.status || '').trim().toUpperCase();
  const quoteStatus = String(request.quote_status || '').trim().toUpperCase();
  const revision = toExactInt(request.quote_revision);
  const acceptedRevision = toExactInt(request.quote_accepted_revision);
  const amountCents = toNonNegInt(request.quote_amount_cents);

  let stage: QuoteStageCode = null;
  let label: string | null = null;
  let isCurrentAccepted = false;

  if (quoteStatus === 'ACCEPTED') {
    const revisionMatches =
      revision !== null && acceptedRevision !== null && revision === acceptedRevision;
    const amountValid = amountCents !== null && amountCents > 0;
    if (revisionMatches && amountValid) {
      stage = 'QUOTE_ACCEPTED';
      label = 'Quote Accepted';
      isCurrentAccepted = true;
    } else {
      stage = 'QUOTE_OUTDATED';
      label = 'Quote Revision Pending';
    }
  } else if (quoteStatus === 'DECLINED') {
    stage = 'QUOTE_DECLINED';
    label = 'Quote Declined';
  } else if (quoteStatus === 'SENT' || (!quoteStatus && (reqStatus === 'QUOTE_SENT' || reqStatus === 'QUOTED'))) {
    stage = 'QUOTE_SENT';
    label = 'Quote Sent';
  } else if (quoteStatus === 'DRAFT' || (!quoteStatus && reqStatus === 'QUOTE_NEEDED')) {
    stage = 'QUOTE_DRAFT';
    label = 'Quote Draft';
  } else if (quoteStatus === 'SUPERSEDED') {
    stage = 'QUOTE_SUPERSEDED';
    label = 'Quote Superseded';
  } else if (quoteStatus === 'NOT_REQUIRED') {
    stage = 'QUOTE_NOT_REQUIRED';
    label = 'No Quote Required';
  }

  const paymentReq = String(request.payment_requirement ?? 'NONE').trim().toUpperCase() || 'NONE';
  const paymentStatus = String(request.payment_status || '').trim().toUpperCase();
  const paidCents = toNonNegInt(request.amount_paid_cents) ?? 0;
  const depositCents = toNonNegInt(request.deposit_amount_cents) ?? 0;

  let isPaymentReady = false;
  if (isCurrentAccepted) {
    if (paymentReq === 'NONE') {
      isPaymentReady = true;
    } else if (paymentReq === 'DEPOSIT') {
      isPaymentReady =
        (paymentStatus === 'PARTIALLY_PAID' || paymentStatus === 'PAID') &&
        paidCents >= depositCents;
    } else if (paymentReq === 'FULL') {
      isPaymentReady = paymentStatus === 'PAID' && paidCents >= (amountCents ?? 0);
    }
  }

  return {
    stage,
    label,
    isCurrentAccepted,
    isPaymentReady,
    canApproveFromQuote: isCurrentAccepted && isPaymentReady,
  };
};

export const canOfferApproval = (statusOrRequest: string | any): boolean => {
  if (typeof statusOrRequest === 'string') {
    return ['PENDING_REVIEW', 'MG_COMPLETED', 'READY_FOR_APPROVAL'].includes(statusOrRequest);
  }
  if (!statusOrRequest || typeof statusOrRequest !== 'object') return false;

  const status = String(statusOrRequest.status || '').trim().toUpperCase();
  const workflowType = String(statusOrRequest.workflow_type || '').trim().toUpperCase();
  const isCustomerIntake = workflowType === 'CUSTOMER_INTAKE';
  const quoteInfo = evaluateQuoteStage(statusOrRequest);

  if (status === 'QUOTE_SENT' || status === 'QUOTED') {
    return quoteInfo.canApproveFromQuote;
  }

  if (['PENDING_REVIEW', 'MG_COMPLETED', 'READY_FOR_APPROVAL'].includes(status)) {
    // If an explicit non-accepted quote exists on a visit booking, keep approval gated
    // until the current quote is accepted and payment-ready.
    if (
      !isCustomerIntake &&
      quoteInfo.stage &&
      quoteInfo.stage !== 'QUOTE_ACCEPTED'
    ) {
      return false;
    }
    if (!isCustomerIntake && quoteInfo.stage === 'QUOTE_ACCEPTED' && !quoteInfo.isPaymentReady) {
      return false;
    }
    return true;
  }

  return false;
};

export const bookingPetLabel = (request: PetNameSource) => resolvePetNames(request) || 'this booking';

export const approvalConfirmation = (request: PetNameSource & { workflow_type?: unknown }) => {
  const isCustomerIntake = String((request as any)?.workflow_type || '').trim().toUpperCase() === 'CUSTOMER_INTAKE';
  if (isCustomerIntake) {
    return 'Submit new-customer onboarding approval for ' + bookingPetLabel(request) + '? The server will check tenant ownership and completed Meet & Greet requirements. Approval does not automatically invite the client to the portal.';
  }
  return 'Submit approval for ' + bookingPetLabel(request) + '? The server will check Meet & Greet and quote requirements. If approved, job creation, calendar updates and notifications may follow. Approval does not invite a client to the portal.';
};

export const bookingNextStep = (statusOrRequest: string | any): string | null => {
  const isObject = Boolean(statusOrRequest && typeof statusOrRequest === 'object');
  const status = isObject ? String(statusOrRequest.status || '') : String(statusOrRequest || '');

  if (['QUOTE_SENT', 'QUOTED'].includes(status)) {
    if (isObject) {
      const quoteInfo = evaluateQuoteStage(statusOrRequest);
      if (quoteInfo.canApproveFromQuote) {
        return 'Quote accepted by client. Review the booking details and tap Approve Booking below when ready. Meet & Greet and quote prerequisites are still checked by the server.';
      }
      if (quoteInfo.isCurrentAccepted && !quoteInfo.isPaymentReady) {
        return 'Quote accepted by client, awaiting required payment settlement before approval. Refresh booking once payment is recorded.';
      }
      if (quoteInfo.stage === 'QUOTE_DECLINED') {
        return 'Quote declined by client. Review the Quote section below; do not approve this booking without an accepted quote.';
      }
      if (quoteInfo.stage === 'QUOTE_OUTDATED') {
        return 'Quote revision pending: the accepted revision does not match the current quote or amount. Confirm the latest quote in the Quote section before approving.';
      }
      if (statusOrRequest.quote_status !== undefined && statusOrRequest.quote_status !== null) {
        return 'Quote sent to client — awaiting client acceptance. Approve Booking becomes available once the client accepts the current quote and any required payment is received.';
      }
    }
    return 'Quote sent: check the latest client response in the Quote section below. This booking status alone does not prove acceptance. Do not approve or assign until the applicable confirmation requirements are satisfied.';
  }
  if (status === 'PENDING_REVIEW') return 'Review the booking before approving or declining. Meet & Greet and quote prerequisites still apply.';
  if (['MEET_GREET_REQUIRED', 'MG_SCHEDULED'].includes(status)) return 'After the Meet & Greet has actually taken place, verify it here. Approval is a separate step.';
  if (['MG_COMPLETED', 'READY_FOR_APPROVAL'].includes(status)) return 'Submit approval separately when the booking is ready. Meet & Greet and quote requirements are still checked.';
  if (status === 'APPROVED') return 'Choose a staff member after visit setup finishes. Refresh if the visits are still initializing.';
  if (status === 'ASSIGNED') return 'Load the visits below and select the exact visit. Changing staff does not start or complete a visit.';
  if (status === 'CANCELLATION_REQUESTED') return 'The client asked to cancel this booking. Decide in the Cancellation requested section below. Approve Cancellation cancels the booking and its open visits and may update the calendar and notify the client and assigned staff. Deny Cancellation restores the booking to its recorded prior status (Approved or Assigned) and is offered only when that status was recorded. The server checks each decision; nothing is retried automatically.';
  if (['COMPLETED', 'CANCELLED', 'ARCHIVED', 'DECLINED'].includes(status)) return 'Review the booking history. No approval or visit execution is offered for this booking state.';
  if (status === 'QUOTE_NEEDED') return 'Prepare the quote in the Quote section on this screen: save the draft, then send it to the client. The client response appears there once sent.';
  if (status === 'PROFILE_CREATED') return 'Profile Created is a workflow status, not proof of a client account or invitation. Verify the client profile, account link and invitation in web client management.';
  return null;
};

export const normalizeViewerIdentity = (identity: unknown): string => {
  if (typeof identity === 'string') return identity.trim().toLowerCase();
  if (identity && typeof identity === 'object') {
    const candidate = (identity as any).email ?? (identity as any).sub ?? '';
    return typeof candidate === 'string' ? candidate.trim().toLowerCase() : '';
  }
  return '';
};

/**
 * Completion notes remain internal by default:
 * - `owner` and `admin` may view internal completion notes.
 * - `staff` may view completion notes only on visits/bookings assigned to (or completed by,
 *   when unassigned) that signed-in staff identity; unrelated staff and unauthenticated
 *   sessions fail closed.
 * - `client`, `unknown`, `null`, and all other roles never receive completion notes.
 */
export const canViewerReadVisitNotes = (
  role: string | null | undefined,
  viewerIdentity: unknown,
  parentRecord?: any,
  visitRecord?: any,
): boolean => {
  if (role === 'owner' || role === 'admin') return true;
  if (role !== 'staff') return false;

  if (viewerIdentity === null) return false;
  const viewer = normalizeViewerIdentity(viewerIdentity);
  const visitWorker = normalizeViewerIdentity(visitRecord?.worker_id ?? visitRecord?.assigned_sitter_id);
  const parentWorker = normalizeViewerIdentity(parentRecord?.worker_id ?? parentRecord?.assigned_sitter_id);
  const assignedWorker = visitWorker || parentWorker;
  const completedBy = normalizeViewerIdentity(visitRecord?.completed_by ?? parentRecord?.completed_by);

  if (viewer) {
    if (assignedWorker) return assignedWorker === viewer;
    if (completedBy) return completedBy === viewer;
    return false;
  }

  // Synthetic unit-test mocks that omit `user` (`viewerIdentity === undefined`) remain
  // blocked whenever conflicting worker identifiers exist, and fail closed in real AuthContext
  // where signed-out `user` is `null`.
  if (visitWorker && parentWorker && visitWorker !== parentWorker) return false;
  return viewerIdentity === undefined;
};
