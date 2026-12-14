"""R1 pilot approval gate.

One fail-closed check that every booking approval path runs BEFORE any write,
notification, job, cascade or calendar call. It never writes anything itself.

Rules (owner decisions D1-D3, B3, 2026-12-14):

1. Tenant and ownership: the request belongs to the caller's tenant. For a visit
   booking the tenant client profile ``COMPANY#<tenant>/CLIENT#<client_id>`` must
   exist and must not be deleted. (A new-customer intake has no profile yet; its
   profile is created by the approval itself.)

New-customer onboarding (stored ``workflow_type == CUSTOMER_INTAKE``) needs rules
1 and 2 only: the client cannot reach a quote before this approval creates their
profile, so rules 3-4 would make onboarding impossible. Every visit booking
(including the new client's later portal bookings) needs all four rules.
2. Client-level Meet & Greet: ``CLIENT#<client_id>/METADATA`` has
   ``meet_and_greet_completed is True`` AND ``company_id`` equal to the caller's
   tenant. Pet flags and request status are never evidence (pet records created
   from intake are stamped completed automatically). Legacy records without a
   tenant tag are not eligible until the owner verifies the Meet & Greet again.
3. Accepted current quote: ``quote_status == ACCEPTED``,
   ``quote_accepted_revision == quote_revision`` and an amount above 0. There is no
   implicit exemption: no quote, a zero amount, DRAFT/SENT/DECLINED/SUPERSEDED and
   legacy pet pricing are all blocked. (Pilot rule; not a permanent pricing policy.)
4. Payment readiness: ``payment_domain.is_booking_payment_ready`` unchanged. No
   waiver path.
"""
from common.db import get_item
from common.quote_contract import QuoteStatus, normalize_stored_cents, QuoteContractError
from common.payment_domain import is_booking_payment_ready, PaymentDomainError

APPROVAL_TARGET_STATUSES = frozenset({'APPROVED', 'BOOKED'})
BULK_GATED_TARGET_STATUSES = frozenset({'APPROVED', 'BOOKED', 'ASSIGNED'})
# Moving back to APPROVED from an already-approved working state is a revert, not a
# new approval (e.g. ASSIGNED -> APPROVED clears the worker).
ALREADY_APPROVED_STATUSES = frozenset({'APPROVED', 'BOOKED', 'JOB_CREATED', 'ASSIGNED',
                                       'SCHEDULED', 'IN_PROGRESS'})

CODE_TENANT = 'APPROVAL_BLOCKED_TENANT'
CODE_MEET_GREET = 'APPROVAL_BLOCKED_MEET_GREET'
CODE_QUOTE = 'APPROVAL_BLOCKED_QUOTE'
CODE_PAYMENT = 'APPROVAL_BLOCKED_PAYMENT'

MESSAGES = {
    CODE_TENANT: "This booking's client profile could not be confirmed for this business.",
    CODE_MEET_GREET: "The client's Meet & Greet must be marked completed before this booking can be approved.",
    CODE_QUOTE: "The client must accept the current quote (above $0) before this booking can be approved.",
    CODE_PAYMENT: "The required payment has not been received for this booking yet.",
}


class ApprovalDecision:
    __slots__ = ('ok', 'code', 'message', 'reason')

    def __init__(self, ok, code=None, reason=None):
        self.ok = ok
        self.code = code
        self.message = MESSAGES.get(code) if code else None
        self.reason = reason

    def __repr__(self):  # pragma: no cover - debugging aid
        return f"ApprovalDecision(ok={self.ok}, code={self.code}, reason={self.reason})"


def _blocked(code, reason):
    return ApprovalDecision(False, code, reason)


def requires_approval_gate(current_status, target_status, targets=APPROVAL_TARGET_STATUSES):
    """True when moving ``current_status`` -> ``target_status`` is a new approval."""
    target = str(target_status or '').strip().upper()
    current = str(current_status or '').strip().upper()
    if target not in targets:
        return False
    return current not in ALREADY_APPROVED_STATUSES


def _client_id_of(request_item):
    client_id = request_item.get('client_id')
    if not client_id:
        sk = request_item.get('SK') or ''
        if isinstance(sk, str) and sk.startswith('CLIENT#'):
            client_id = sk[len('CLIENT#'):]
    return client_id if isinstance(client_id, str) and client_id else None


def _as_int(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        as_int = int(value)
    except (TypeError, ValueError):
        return None
    return as_int if as_int == value or str(as_int) == str(value) else None


def tenant_client_profile_exists(company_id, client_id):
    """True when the tenant's client-management profile exists and is not deleted."""
    if not (isinstance(company_id, str) and company_id and isinstance(client_id, str) and client_id):
        return False
    profile = get_item(f"COMPANY#{company_id}", f"CLIENT#{client_id}")
    return bool(profile) and not profile.get('deleted_at')


def evaluate_approval(request_item, company_id, workflow_type=None):
    """Return an ``ApprovalDecision`` for approving ``request_item`` in ``company_id``.

    ``workflow_type`` is the resolved workflow string ('VISIT_BOOKING' or
    'CUSTOMER_INTAKE'); when omitted the stored ``workflow_type`` is used and an
    unknown value is treated as a visit booking (the stricter rule).
    """
    if not isinstance(request_item, dict) or not request_item:
        return _blocked(CODE_TENANT, 'request missing')
    if not (isinstance(company_id, str) and company_id):
        return _blocked(CODE_TENANT, 'caller tenant missing')
    # Same request-ownership semantics as common.auth.validate_tenant_ownership: a
    # legacy request without company_id belongs to the default tenant. (The client
    # Meet & Greet record below is stricter: it must carry the tenant tag.)
    from common.auth import DEFAULT_COMPANY_ID
    request_company = request_item.get('company_id') or DEFAULT_COMPANY_ID
    if request_company != company_id:
        return _blocked(CODE_TENANT, 'request tenant mismatch')

    client_id = _client_id_of(request_item)
    if not client_id:
        return _blocked(CODE_TENANT, 'client id missing')

    # New-customer onboarding is identified ONLY by the server-written stored
    # workflow_type (the public intake path writes CUSTOMER_INTAKE; the client portal
    # writes VISIT_BOOKING). The caller's resolved/heuristic workflow is never used
    # to relax a rule, so a legacy record without workflow_type gets the strict
    # visit-booking rules. ``workflow_type`` stays in the signature for callers.
    del workflow_type
    is_new_customer_intake = str(request_item.get('workflow_type') or '').upper() == 'CUSTOMER_INTAKE'
    if not is_new_customer_intake and not tenant_client_profile_exists(company_id, client_id):
        return _blocked(CODE_TENANT, 'tenant client profile missing or deleted')

    # Client-level, tenant-tagged Meet & Greet evidence only.
    meta = get_item(f"CLIENT#{client_id}", "METADATA") or {}
    if meta.get('company_id') != company_id:
        return _blocked(CODE_MEET_GREET, 'meet & greet record not tagged with this tenant')
    if meta.get('meet_and_greet_completed') is not True:
        return _blocked(CODE_MEET_GREET, 'meet & greet not completed')

    # New-customer onboarding approval (CUSTOMER_INTAKE): the client has no profile
    # or portal access until this approval creates/links the profile, so they cannot
    # see or accept a quote for the intake request (GET /client/quotes resolves the
    # request under the signed-in client's own profile id). Requiring an accepted
    # quote here would make onboarding impossible. The onboarding approval therefore
    # requires tenant ownership + verified Meet & Greet only; the accepted-quote and
    # payment rules (B3) apply to every visit-booking approval, including the new
    # client's later bookings from the portal.
    if is_new_customer_intake:
        return ApprovalDecision(True, reason='new-customer onboarding: meet & greet verified')

    # Accepted current quote revision, amount above 0, no implicit exemption.
    quote_status = request_item.get('quote_status')
    if quote_status != QuoteStatus.ACCEPTED:
        return _blocked(CODE_QUOTE, f'quote not accepted (quote_status={quote_status})')
    revision = _as_int(request_item.get('quote_revision'))
    accepted_revision = _as_int(request_item.get('quote_accepted_revision'))
    if revision is None or accepted_revision is None or revision != accepted_revision:
        return _blocked(CODE_QUOTE, 'accepted revision is not the current quote revision')
    try:
        amount_cents = normalize_stored_cents(request_item.get('quote_amount_cents'))
    except (QuoteContractError, TypeError, ValueError):
        return _blocked(CODE_QUOTE, 'quote amount invalid')
    if amount_cents <= 0:
        return _blocked(CODE_QUOTE, 'quote amount must be above zero')

    # Existing amount-aware payment readiness (no waiver).
    try:
        ready, reason = is_booking_payment_ready(
            quote_status,
            request_item.get('payment_requirement'),
            request_item.get('payment_status'),
            quote_amount_cents=request_item.get('quote_amount_cents'),
            deposit_amount_cents=request_item.get('deposit_amount_cents'),
            amount_paid_cents=request_item.get('amount_paid_cents'),
        )
    except (PaymentDomainError, QuoteContractError, TypeError, ValueError) as exc:
        return _blocked(CODE_PAYMENT, f'payment state invalid: {exc}')
    if not ready:
        return _blocked(CODE_PAYMENT, reason)

    return ApprovalDecision(True, reason='ok')


def has_prior_approval_evidence(request_item):
    """True when the record shows it was approved before (for safe restoration)."""
    if not isinstance(request_item, dict):
        return False
    if request_item.get('job_ids') or request_item.get('job_id'):
        return True
    for entry in request_item.get('audit_log') or []:
        if not isinstance(entry, dict):
            continue
        to_status = str(entry.get('to') or entry.get('new_status') or '').upper()
        if to_status in ('APPROVED', 'BOOKED', 'ASSIGNED'):
            return True
    return False
