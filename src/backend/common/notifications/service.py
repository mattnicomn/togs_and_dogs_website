import logging
import json
import os
from .config import NotificationConfig
from .templates import NotificationTemplates
from .resolver import resolve_notification_recipients, get_client_name, get_staff_name
from .ses_client import SESClient
from .postmark_client import PostmarkClient

logger = logging.getLogger(__name__)

from datetime import datetime, timezone
from common.db import table

def get_notification_client(config):
    """
    Factory to get the appropriate notification client based on provider.
    Strictly prioritizes Postmark in production.
    """
    provider = config.NOTIFICATION_PROVIDER
    
    if provider == 'postmark':
        return PostmarkClient(config)
    elif provider == 'ses':
        # SES is currently restricted to sandbox/explicit enablement
        return SESClient(config)
    elif provider == 'log_only':
        return SESClient(config)
    else:
        # If unknown, default to log_only via SESClient to prevent accidental delivery
        logger.warning(f"NOTIFICATION_CONFIG_WARNING: Unknown provider '{provider}'. Defaulting to log_only.")
        config.NOTIFICATION_MODE = 'log_only'
        return SESClient(config)

def _get_monthly_send_count(month_key, company_id="tog_and_dogs"):
    """Retrieves the current monthly send count from DynamoDB. Non-blocking.
    Release 11E: Parameterized per tenant via company_id.
    """
    try:
        from common.db import get_item
        item = get_item(f"QUOTA#{company_id}", f"MONTH#{month_key}")
        if item:
            return int(item.get('sent_count', 0))
        return 0
    except Exception as e:
        print(f"WARNING: Failed to fetch monthly send quota count: {e}")
        return 0


def _increment_monthly_send_count(month_key, company_id="tog_and_dogs"):
    """Atomically increments the monthly send count in DynamoDB. Non-blocking.
    Release 11E: Parameterized per tenant via company_id.
    """
    try:
        from common.db import table
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        table.update_item(
            Key={"PK": f"QUOTA#{company_id}", "SK": f"MONTH#{month_key}"},
            UpdateExpression="ADD sent_count :inc SET updated_at = :now, entity_type = :type",
            ExpressionAttributeValues={
                ":inc": 1,
                ":now": now,
                ":type": "QUOTA_COUNTER"
            }
        )
    except Exception as e:
        print(f"WARNING: Failed to increment monthly send quota count: {e}")


def _write_ledger_entry(request_id, event_type, recipient, status, provider=None, provider_message_id=None, error_message=None, record=None, cycle_key=None):
    """
    Writes a single audit record to the Notification Ledger (DynamoDB).
    Completely isolated and non-blocking.

    B1A: one row per recipient per delivery attempt. A delivered row is keyed by its own provider
    message id (every message has exactly one recipient, so ids are distinct); every other row gets
    a fresh uuid, so rows never overwrite one another.
    """
    try:
        import uuid
        from datetime import datetime, timezone
        from common.db import put_item

        # Use provider_message_id as notification_id if present to make webhook queries trivial!
        notification_id = provider_message_id if provider_message_id else str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        month_key = created_at[:7] # YYYY-MM

        company_id = "tog_and_dogs"
        client_id = None
        stripe_checkout_session_id = None
        stripe_payment_url = None
        if record and isinstance(record, dict):
            company_id = record.get('company_id') or "tog_and_dogs"
            client_id = record.get('client_id')
            stripe_checkout_session_id = record.get('stripe_checkout_session_id')
            stripe_payment_url = record.get('stripe_payment_url')

        ledger_item = {
            "PK": f"NOTIF#{notification_id}",
            "SK": f"REQUEST#{request_id or 'UNKNOWN'}",
            "entity_type": "NOTIFICATION_LEDGER",
            "notification_id": notification_id,
            "request_id": request_id or "UNKNOWN",
            "event_type": event_type,
            "recipient_email": recipient.strip().lower() if recipient else "unknown",
            "status": status,
            "provider": provider or "log_only",
            "provider_message_id": provider_message_id,
            "error_message": error_message,
            "company_id": company_id,
            "month_key": month_key,
            "created_at": created_at
        }

        if client_id:
            ledger_item["client_id"] = client_id
        if stripe_checkout_session_id:
            ledger_item["stripe_checkout_session_id"] = stripe_checkout_session_id
        if stripe_payment_url:
            ledger_item["stripe_payment_url"] = stripe_payment_url
        if cycle_key:
            ledger_item["cycle_key"] = cycle_key

        put_item(ledger_item)
        return notification_id
    except Exception as e:
        print(f"WARNING: Notification Ledger write failed: {e}")
        return None


def _query_status_index_since(status, cutoff_iso, filter_expression):
    """Query StatusIndex (hash=status, range=created_at) for rows newer than cutoff.

    B1A: created_at is the index RANGE key, so it must be in KeyConditionExpression;
    DynamoDB rejects key attributes in a FilterExpression (ValidationException), which made
    every earlier dedup/rate-limit check fail open. Paginates.
    """
    from common.db import table
    from boto3.dynamodb.conditions import Key

    items = []
    kwargs = {
        'IndexName': 'StatusIndex',
        'KeyConditionExpression': Key('status').eq(status) & Key('created_at').gt(cutoff_iso),
        'FilterExpression': filter_expression,
    }
    while True:
        resp = table.query(**kwargs)
        items.extend(resp.get('Items', []))
        last = resp.get('LastEvaluatedKey')
        if not last:
            return items
        kwargs['ExclusiveStartKey'] = last


def _is_recent_duplicate(event_type, recipient, request_id, window_minutes=5, company_id=None):
    """
    Checks the notification ledger for a recent send matching the same
    event_type + recipient + request_id (+ company_id when known) within the dedup window.
    Returns True if a duplicate exists (should skip), False otherwise.
    Fail-open: if the query fails, returns False (allow send).
    """
    if not request_id or not recipient or not event_type:
        return False
        
    try:
        from boto3.dynamodb.conditions import Attr
        from datetime import datetime, timezone, timedelta
        
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=window_minutes)).isoformat()
        recipient_clean = recipient.strip().lower()
        flt = (Attr('request_id').eq(request_id) &
               Attr('event_type').eq(event_type) &
               Attr('recipient_email').eq(recipient_clean))
        if company_id:
            flt = flt & Attr('company_id').eq(company_id)

        # 'sent' rows, then dry-run/disabled skips (unchanged semantics)
        for status in ('sent', 'skipped_disabled'):
            if _query_status_index_since(status, cutoff, flt):
                return True
        return False
    except Exception as e:
        print(f"WARNING: Dedup check failed (fail-open): {type(e).__name__}")
        return False


# --- B1A: per-recipient send claims (idempotency for events with a workflow cycle id) ------------

_CLAIM_STALE_SECONDS = 600          # a 'pending' claim older than this is treated as abandoned
_CLAIM_TTL_SECONDS = 30 * 24 * 3600  # DynamoDB TTL (expires_at) cleans claims up


def _quote_revision(record):
    """The quote revision as a positive integer string (revision 1 when absent or invalid)."""
    try:
        rev = int(record.get('quote_revision') or 1)
    except (TypeError, ValueError):
        rev = 1
    return str(rev if rev > 0 else 1)


def _quote_amount_display(record):
    """'$123.45' from stored integer cents (int or Decimal), or '' when unknown."""
    cents = record.get('quote_amount_cents')
    try:
        if cents is None or isinstance(cents, bool):
            return ''
        value = int(cents)
        if value != cents or value < 0:
            return ''
        return f"${value / 100:,.2f}"
    except (TypeError, ValueError):
        return ''


def _notification_cycle_key(event_type, record):
    """Workflow occurrence/cycle id that scopes idempotency, or None when the event has none."""
    if event_type == 'QUOTE_SENT':
        # N-C: one notice per quote revision. The claim key adds tenant, booking and the
        # intended recipient, so a repeat send of the same revision is never re-emailed and
        # a new revision gets its own notice.
        return f"quote:r{_quote_revision(record)}"
    if event_type == 'VISIT_CANCELLED':
        cycle = record.get('cancellation_request_id')
        if isinstance(cycle, str) and cycle.strip():
            return f"cancellation:{cycle.strip()}"
    if event_type == 'BOOKING_REQUESTED':
        # I-1: one admin notice per booking request (B1A per-recipient send claim).
        request_id = record.get('request_id')
        if isinstance(request_id, str) and request_id.strip():
            return f"booking:{request_id.strip()}"
    return None


def _claim_keys(company_id, request_id, event_type, cycle_key, recipient):
    import hashlib
    digest = hashlib.sha256(recipient.strip().lower().encode('utf-8')).hexdigest()[:32]
    return (f"NOTIFCLAIM#{company_id}#{request_id}#{event_type}#{cycle_key}", f"RCPT#{digest}")


def _acquire_send_claim(company_id, request_id, event_type, cycle_key, recipient):
    """Atomically claim the right to send one message to one recipient for one cycle.

    Returns (state, claim): state is 'acquired', 'already_sent', 'in_flight' or 'unavailable'.
    An acquired claim carries a unique ownership token; only that owner can finish it.
    'unavailable' (storage/unexpected error) means the caller must NOT send: without a claim a
    retry or a concurrent attempt could not tell whether this recipient was already emailed.
    At-most-once per recipient/cycle under normal operation, not a proven exactly-once guarantee.
    """
    import time
    import uuid
    keys = _claim_keys(company_id, request_id, event_type, cycle_key, recipient)
    now = int(time.time())
    owner = str(uuid.uuid4())
    try:
        from common.db import table
        from botocore.exceptions import ClientError
        try:
            table.put_item(
                Item={
                    'PK': keys[0], 'SK': keys[1], 'entity_type': 'NOTIFICATION_CLAIM',
                    'claim_status': 'pending', 'claim_owner': owner, 'claimed_epoch': now,
                    'expires_at': now + _CLAIM_TTL_SECONDS, 'company_id': company_id,
                    'request_id': request_id, 'event_type': event_type, 'cycle_key': cycle_key,
                },
                ConditionExpression=('attribute_not_exists(PK) OR claim_status = :released '
                                     'OR (claim_status = :pending AND claimed_epoch < :stale)'),
                ExpressionAttributeValues={':released': 'released', ':pending': 'pending',
                                           ':stale': now - _CLAIM_STALE_SECONDS},
            )
            return 'acquired', {'keys': keys, 'owner': owner}
        except ClientError as ce:
            if ce.response.get('Error', {}).get('Code') != 'ConditionalCheckFailedException':
                raise
        existing = table.get_item(Key={'PK': keys[0], 'SK': keys[1]}, ConsistentRead=True).get('Item') or {}
        return ('already_sent' if existing.get('claim_status') == 'sent' else 'in_flight'), None
    except Exception as e:
        print(f"WARNING: Notification claim unavailable; send withheld: {type(e).__name__}")
        return 'unavailable', None


def _finish_send_claim(claim, delivered, message_id=None):
    """Mark an owned pending claim 'sent' (blocks re-sends for this cycle) or 'released'
    (a retry may send). Conditioned on this execution's ownership token and pending status, so
    an expired execution can never overwrite or release a newer execution's claim."""
    if not claim:
        return False
    try:
        from common.db import table
        from botocore.exceptions import ClientError
        keys = claim['keys']
        values = {':s': 'sent' if delivered else 'released', ':o': claim['owner'], ':pending': 'pending'}
        expr = "SET claim_status = :s"
        if delivered and message_id:
            expr += ", provider_message_id = :m"
            values[':m'] = message_id
        try:
            table.update_item(Key={'PK': keys[0], 'SK': keys[1]}, UpdateExpression=expr,
                              ConditionExpression="claim_owner = :o AND claim_status = :pending",
                              ExpressionAttributeValues=values)
            return True
        except ClientError as ce:
            if ce.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
                print("WARNING: Notification claim superseded by a newer execution; left unchanged.")
                return False
            raise
    except Exception as e:
        print(f"WARNING: Notification claim update failed: {type(e).__name__}")
        return False


def _resolve_potential_recipients_with_reasons(event_type, record, config):
    """
    Analyzes potential recipients for an event type and identifies
    which ones are active, suppressed, or disabled.
    """
    from .resolver import get_client_email, get_staff_email
    from .suppression import is_suppressed
    
    potential = []
    
    def add_pot(email, pref_enabled, role):
        if not email or not isinstance(email, str) or '@' not in email:
            return
        email_clean = email.strip().lower()
        
        # 1. Check suppression
        if is_suppressed(email_clean):
            potential.append({
                "email": email_clean,
                "status": "suppressed",
                "reason": f"Recipient suppressed: {email_clean}"
            })
            return
            
        # 2. Check preference
        if not pref_enabled:
            potential.append({
                "email": email_clean,
                "status": "skipped_disabled",
                "reason": f"Notification preference disabled for {role}."
            })
            return
            
        # 3. Active (even if dry-run/disabled, let it proceed to post-dispatch logging)
        potential.append({
            "email": email_clean,
            "status": "active",
            "reason": "Active recipient",
            "role": role
        })

    is_welcome_event = event_type in ['WELCOME_INVITE_CLIENT', 'WELCOME_INVITE_STAFF', 'WELCOME_INVITE']
    
    # Basic data issue checks
    if record.get('is_data_issue') or (not is_welcome_event and not record.get('request_id')):
        return []

    # Check for deleted/trash unless cancelled
    status = record.get('status', '').upper()
    if status in ['DELETED', 'TRASH', 'ARCHIVED'] and event_type != 'VISIT_CANCELLED':
        return []

    if event_type == 'REQUEST_RECEIVED':
        add_pot(config.ADMIN_EMAIL, config.NOTIFY_ADMIN_ON_REQUEST_RECEIVED, "admin")

    elif event_type == 'BOOKING_REQUESTED':
        add_pot(config.ADMIN_EMAIL, config.NOTIFY_ADMIN_ON_BOOKING_REQUESTED, "admin")
        
    elif event_type == 'CUSTOMER_APPROVED':
        add_pot(get_client_email(record), config.NOTIFY_CLIENT_ON_APPROVAL, "client")
        
    elif event_type == 'VISIT_SCHEDULED':
        add_pot(get_client_email(record), config.NOTIFY_CLIENT_ON_SCHEDULED, "client")
        
    elif event_type == 'STAFF_ASSIGNED':
        add_pot(get_staff_email(record), config.NOTIFY_STAFF_ON_ASSIGNMENT, "staff")
        
    elif event_type == 'VISIT_CANCELLED':
        add_pot(get_client_email(record), config.NOTIFY_CLIENT_ON_CANCELLED, "client")
        add_pot(get_staff_email(record), config.NOTIFY_STAFF_ON_CANCELLED, "staff")
        add_pot(config.ADMIN_EMAIL, config.NOTIFY_ADMIN_ON_CANCELLED, "admin")
        
    elif event_type == 'VISIT_TIME_CHANGED':
        add_pot(get_client_email(record), True, "client")
        
    elif event_type in ['WELCOME_INVITE_CLIENT', 'WELCOME_INVITE_STAFF', 'WELCOME_INVITE']:
        add_pot(get_client_email(record), True, "recipient")

    elif event_type == 'PAYMENT_LINK_EMAIL':
        add_pot(get_client_email(record), True, "client")

    elif event_type == 'QUOTE_SENT':
        add_pot(get_client_email(record), config.NOTIFY_CLIENT_ON_QUOTE_SENT, "client")
        
    return potential



def notify_event(event_type, record=None, previous_record=None, **kwargs):
    """
    Main entry point for dispatching notifications.
    Safe and non-blocking.
    Returns: { "success": bool, "message": str }
    """
    try:
        config = NotificationConfig()
        
        # Support both positional 'record' and keyword 'context' (used for welcomes)
        if record is None and 'context' in kwargs:
            record = kwargs.get('context')
            
        if not record:
            msg = f"Notification skipped: No record or context provided for {event_type}."
            print(f"NOTIFICATION_IDLE: {msg}")
            return {"success": False, "message": msg}

        # 0.5. Safely resolve parent REQ context for child JOB records (Release 7K)
        if record.get('entity_type') == 'JOB' or record.get('PK', '').startswith('JOB#'):
            try:
                resolved_req_id = record.get('request_id') or record.get('SK', '').replace('REQ#', '')
                resolved_cli_id = record.get('client_id')
                if resolved_req_id and resolved_cli_id:
                    from common.db import get_item
                    parent_req = get_item(f"REQ#{resolved_req_id}", f"CLIENT#{resolved_cli_id}")
                    if parent_req:
                        # Shallow copy to avoid mutating external references
                        record = dict(record)
                        for key in ['selected_dates', 'end_date', 'start_date', 'job_ids', 'visit_window', 'service_type']:
                            if parent_req.get(key) is not None:
                                record[key] = parent_req[key]
                        for key in ['client_name', 'client_email', 'client_phone', 'pet_names']:
                            if not record.get(key) and parent_req.get(key):
                                record[key] = parent_req[key]
                        record['request_id'] = resolved_req_id
                    else:
                        print(f"WARNING: Parent Request REQ#{resolved_req_id} not found in DB for child JOB#{record.get('PK')}. Failsafe active.")
            except Exception as ex:
                print(f"WARNING: Failed to resolve parent REQ context (fail-open): {ex}")

        request_id = record.get('request_id') or record.get('SK', '').replace('REQ#', '')
        client_id = record.get('client_id')
        
        # 1. Duplicate Prevention for Approval
        if event_type == 'CUSTOMER_APPROVED':
            prev_status = record.get('approval_notification_status')
            if prev_status in ['Email sent.', 'Notification logged only.']:
                msg = f"Approved. Notification already sent via {record.get('approval_notification_mode', 'unknown')}."
                print(f"NOTIFICATION_SKIP: {msg}")
                # Log duplicate skip to ledger
                _write_ledger_entry(
                    request_id=request_id,
                    event_type=event_type,
                    recipient=record.get('client_email') or record.get('email') or 'unknown',
                    status='skipped_duplicate',
                    provider='unknown',
                    record=record
                )
                return {"success": True, "message": msg}

        # 1.5 Quota Check & Warning Logic (Release 6J)
        # Quota check is audit-only and non-blocking unless hard stop is enabled
        from datetime import datetime, timezone
        now_dt = datetime.now(timezone.utc)
        month_key = now_dt.isoformat()[:7] # YYYY-MM

        # Release 11E: Resolve per-tenant quota key from the record's company_id
        quota_company_id = (record.get('company_id') or 'tog_and_dogs') if record else 'tog_and_dogs'
        
        sent_count = _get_monthly_send_count(month_key, company_id=quota_company_id)
        
        # Log quota warnings on standard warning threshold crossings
        limit = config.POSTMARK_MONTHLY_LIMIT
        threshold = config.POSTMARK_QUOTA_WARN_THRESHOLD
        
        if limit > 0:
            usage_pct = (sent_count / limit) * 100
            if usage_pct >= threshold:
                print(f"NOTIFICATION_QUOTA_WARNING: Month {month_key} quota usage is at {usage_pct:.1f}% ({sent_count}/{limit}).")
                
        # Optional hard stop check
        if config.POSTMARK_QUOTA_HARD_STOP and limit > 0 and sent_count >= limit:
            msg = f"Notification skipped: Monthly Postmark quota limit of {limit} reached (current: {sent_count})."
            print(f"NOTIFICATION_QUOTA_HARD_STOP_ACTIVE: {msg}")
            # Write skipped_quota_exceeded to ledger representing the quota skip
            _write_ledger_entry(
                request_id=request_id,
                event_type=event_type,
                recipient=record.get('client_email') or record.get('email') or 'unknown',
                status='skipped_quota_exceeded',
                provider='postmark',
                error_message=msg,
                record=record
            )
            return {"success": True, "message": msg}

        # 2. Pre-Dispatch Ledger Logging
        # Analyze potential recipients and record any skips/suppressions immediately
        potential_recipients = _resolve_potential_recipients_with_reasons(event_type, record, config)
        for pot in potential_recipients:
            if pot["status"] != "active":
                _write_ledger_entry(
                    request_id=request_id,
                    event_type=event_type,
                    recipient=pot["email"],
                    status=pot["status"],
                    provider="log_only" if (config.DRY_RUN or not config.ENABLED) else None,
                    error_message=pot["reason"],
                    record=record
                )

        # 3. Resolve Active Recipients
        recipients = resolve_notification_recipients(event_type, record, previous_record, config)
        if not recipients:
            msg = f"Approved. No recipients resolved for {event_type}."
            print(f"NOTIFICATION_IDLE: {msg}")
            return {"success": True, "message": msg}

        # B1A: events that carry a workflow cycle id are made idempotent per recipient with
        # send claims (see dispatch below); others keep the time-window guard.
        cycle_key = _notification_cycle_key(event_type, record)

        # Multi-day dedup guard (Release 7F)
        if event_type in ['STAFF_ASSIGNED', 'VISIT_SCHEDULED'] or (event_type == 'VISIT_CANCELLED' and not cycle_key):
            valid_recipients = []
            for r in recipients:
                if _is_recent_duplicate(event_type, r, request_id, company_id=quota_company_id):
                    _write_ledger_entry(
                        request_id=request_id,
                        event_type=event_type,
                        recipient=r,
                        status='skipped_duplicate_window',
                        provider='dedup',
                        error_message='Skipped: recent duplicate notification in window',
                        record=record
                    )
                else:
                    valid_recipients.append(r)
            recipients = valid_recipients
            
            if not recipients:
                return {"success": True, "message": "Skipped: recent duplicate notification."}

        # 4. Get Templates
        is_welcome_event = event_type in ['WELCOME_INVITE_CLIENT', 'WELCOME_INVITE_STAFF', 'WELCOME_INVITE']
        
        if is_welcome_event:
            # For welcome events, the 'record' (or context) already contains the necessary fields
            context = record
        else:
            from .resolver import get_pet_names
            context = {
                "client_name": get_client_name(record),
                "client_email": record.get('client_email') or record.get('email') or '',
                "client_phone": record.get('client_phone') or '',
                "staff_name": get_staff_name(record),
                "worker_id": record.get('worker_id') or '',
                "worker_name": record.get('worker_name') or record.get('assigned_to_name') or '',
                "request_id": request_id,
                "pet_names": get_pet_names(record),
                "service_type": record.get('service_type'),
                "start_date": record.get('start_date'),
                "end_date": record.get('end_date') or '',
                "selected_dates": record.get('selected_dates') or [],
                "job_ids": record.get('job_ids') or [],
                "start_time": record.get('start_time'),
                "details": record.get('details', 'No details provided.'),
                "portal_url": config.PORTAL_URL if config else 'https://toganddogs.usmissionhero.com',
                "cancellation_reason": record.get('cancellation_reason') or '',
                # N2: only the visits this cancellation cancelled; UNKNOWN omits dates.
                "cancellation_summary": (
                    (record.get('cancellation_summary') if isinstance(record.get('cancellation_summary'), dict)
                     else {"scope": "UNKNOWN", "source": None, "cancelled_dates": [], "completed_count": 0})
                    if event_type == 'VISIT_CANCELLED' else None),
                # Release 12T Payment Link fields:
                "payment_url": record.get('stripe_payment_url'),
                "amount_cents": record.get('payment_amount_cents'),
                "amount_display": f"${record.get('payment_amount_cents', 0) / 100:.2f}" if record.get('payment_amount_cents') is not None else '$0.00',
                "business_name": "Tog & Dogs",
                "business_email": config.REPLY_TO,
                "expiry_note": "For security, Stripe Checkout links may expire after a short period once opened. If the link no longer works, contact us and we can send a new one.",
                "sandbox": (os.environ.get("STRIPE_ENV") or os.environ.get("STRIPE_ENVIRONMENT") or "sandbox").lower() == 'sandbox'
            }
            if event_type == 'QUOTE_SENT':
                # N-C: quote facts for the customer's own quote; no payment link or Stripe data.
                context["quote_amount_display"] = _quote_amount_display(record)
                context["quote_revision"] = _quote_revision(record)
                for key in ("payment_url", "amount_cents", "amount_display", "expiry_note", "sandbox"):
                    context.pop(key, None)

        
        # Recipient-specific wording: one rendering per recipient role (client / staff / admin),
        # so no recipient ever receives another audience's content. The first role a recipient
        # was resolved for wins (least privileged first: client, staff, admin).
        role_by_email = {}
        for pot in potential_recipients:
            if pot.get("status") == "active" and pot.get("role"):
                role_by_email.setdefault(pot["email"], pot["role"])
        per_audience = event_type == 'VISIT_CANCELLED'
        rendered = {}

        def _template_for(recipient):
            audience = None
            if per_audience:
                audience = role_by_email.get(str(recipient).strip().lower()) or 'staff'
                if audience not in ('client', 'staff', 'admin'):
                    audience = 'staff'          # most restrictive wording for an unknown role
            if audience not in rendered:
                ctx = context if audience is None else dict(context, audience=audience)
                rendered[audience] = NotificationTemplates.get_template(event_type, ctx)
            return rendered[audience]

        subject, body_text, body_html = _template_for(recipients[0])
        if not subject:
            msg = f"Notification failed: No template for {event_type}."
            print(f"NOTIFICATION_MISSING_TEMPLATE: {msg}")
            return {"success": False, "message": msg}

        # 5. Dispatch — B1A: one independently addressed message per intended recipient.
        # No message ever carries another recipient's address (To/Cc/Bcc/headers), and each
        # recipient gets its own provider result, message id and ledger row.
        client = get_notification_client(config)
        event_key = f"{request_id}_{event_type}_{record.get('updated_at', 'v1')}"

        outcomes = []          # (recipient, result or None when skipped as duplicate)
        used_message_ids = set()
        for r in recipients:
            claim = None
            if cycle_key:
                claim_state, claim = _acquire_send_claim(quota_company_id, request_id, event_type, cycle_key, r)
                if claim_state in ('already_sent', 'in_flight'):
                    _write_ledger_entry(
                        request_id=request_id,
                        event_type=event_type,
                        recipient=r,
                        status='skipped_duplicate',
                        provider='dedup',
                        error_message=f"Skipped: notification for this cycle is {claim_state.replace('_', ' ')}",
                        record=record,
                        cycle_key=cycle_key
                    )
                    outcomes.append((r, None))
                    continue
                if claim_state == 'unavailable':
                    # Storage/unexpected error: withhold this recipient's send (a later retry of
                    # the same cycle can claim and send it); other recipients are unaffected.
                    _write_ledger_entry(
                        request_id=request_id,
                        event_type=event_type,
                        recipient=r,
                        status='failed',
                        provider='dedup',
                        error_message='CLAIM_UNAVAILABLE: send withheld; retry later',
                        record=record,
                        cycle_key=cycle_key
                    )
                    outcomes.append((r, {"delivered": False, "mode": config.NOTIFICATION_MODE,
                                         "provider": config.NOTIFICATION_PROVIDER, "message_id": None,
                                         "message": "Notification not sent: delivery could not be safely recorded; retry later."}))
                    continue

            try:
                r_subject, r_text, r_html = _template_for(r)
                result = client.send_email(
                    recipients=[r],
                    subject=r_subject,
                    body_text=r_text,
                    body_html=r_html,
                    event_key=event_key
                )
            except Exception as send_err:
                logger.error(f"NOTIFICATION_ERROR: provider adapter raised {type(send_err).__name__}")
                result = {"delivered": False, "mode": config.NOTIFICATION_MODE, "provider": config.NOTIFICATION_PROVIDER,
                          "message": "Notification failed due to an unexpected error.", "message_id": None}

            message_id = result.get('message_id') if result.get('delivered') else None
            if message_id and message_id in used_message_ids:
                # Never let two recipients share a ledger key (webhook correlation stays per message).
                print("WARNING: Provider returned a repeated message id; ledger row keyed by a new id.")
                message_id = None
            if message_id:
                used_message_ids.add(message_id)
            _finish_send_claim(claim, bool(result.get('delivered')), message_id)
            outcomes.append((r, result))

            # 6. Post-Dispatch Ledger Logging (one row per recipient attempt)
            if result.get('delivered'):
                ledger_kwargs = dict(
                    request_id=request_id,
                    event_type=event_type,
                    recipient=r,
                    status='sent',
                    provider=result.get('provider'),
                    provider_message_id=message_id,
                    record=record
                )
                if cycle_key:
                    ledger_kwargs['cycle_key'] = cycle_key
                _write_ledger_entry(**ledger_kwargs)
                # Increment monthly send count atomically (Release 6J)
                # Release 11E: Pass per-tenant company_id
                _increment_monthly_send_count(month_key, company_id=quota_company_id)
            else:
                is_dry_run_or_log = (
                    "logged only" in result.get('message', '').lower() or
                    "dry run" in result.get('message', '').lower() or
                    config.DRY_RUN or
                    not config.ENABLED or
                    config.NOTIFICATION_MODE == 'log_only'
                )
                ledger_kwargs = dict(
                    request_id=request_id,
                    event_type=event_type,
                    recipient=r,
                    status='skipped_disabled' if is_dry_run_or_log else 'failed',
                    provider='log_only' if is_dry_run_or_log else result.get('provider'),
                    error_message=result.get('message'),
                    record=record
                )
                if cycle_key:
                    ledger_kwargs['cycle_key'] = cycle_key
                _write_ledger_entry(**ledger_kwargs)

        attempted = [res for _, res in outcomes if res is not None]
        delivered = [res for res in attempted if res.get('delivered')]
        if not attempted:
            return {"success": True, "message": "Skipped: duplicate notification already sent."}
        if len(delivered) == len(attempted):
            result = dict(delivered[0])
            result['message'] = "Email sent."
        elif not delivered:
            result = dict(attempted[0])
        else:
            result = dict(delivered[0])
            result['delivered'] = False
            result['message'] = f"Email sent to {len(delivered)} of {len(attempted)} recipients."

        # 7. Metadata Update for Approval
        if event_type == 'CUSTOMER_APPROVED' and request_id and client_id:
            try:
                now = datetime.now(timezone.utc).isoformat()
                table.update_item(
                    Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                    UpdateExpression="SET approval_notification_status = :s, approval_notification_sent_at = :t, approval_notification_mode = :m, approval_notification_provider = :p, approval_notification_last_message = :msg",
                    ExpressionAttributeValues={
                        ":s": result['message'],
                        ":t": now,
                        ":m": result['mode'],
                        ":p": result.get('provider', 'unknown'),
                        ":msg": result['message']
                    }
                )
            except Exception as db_err:
                print(f"WARNING: Failed to update notification metadata for {request_id}: {db_err}")

        # 8. Log Safe Metadata
        try:
            recipient_domains = list(set([r.split('@')[-1] for r in recipients if '@' in r]))
            log_meta = {
                "event_type": event_type,
                "provider": result.get('provider', 'unknown'),
                "mode": result.get('mode', 'unknown'),
                "recipient_domains": recipient_domains,
                "messages_attempted": len(attempted),
                "messages_delivered": len(delivered),
                "duplicates_skipped": len(outcomes) - len(attempted),
                "status": "success" if result.get('delivered') else "failed",
                "message_ids": [res.get('message_id') for res in delivered]
            }
            print(f"NOTIFICATION_METADATA: {json.dumps(log_meta)}")
        except Exception as log_err:
            print(f"WARNING: Failed to log notification metadata: {log_err}")
            
        return {"success": result.get('delivered', False) or 'logged' in result.get('message', '').lower(), "message": result['message']}

    except Exception as e:
        # Crucial safety: notification failures must not block the main workflow
        err_msg = f"Notification failed but approval was completed."
        logger.error(f"NOTIFICATION_CRITICAL_FAILURE: {e}")
        return {"success": False, "message": err_msg}


def check_payment_email_rate_limit(request_id):
    """
    Checks if more than 3 PAYMENT_LINK_EMAIL notifications have been sent
    for the given request_id in the last hour.
    Returns True if rate limited (should block), False otherwise.
    """
    try:
        from common.db import table
        from boto3.dynamodb.conditions import Key, Attr
        from datetime import datetime, timezone, timedelta
        
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        
        # Query StatusIndex for 'sent' (B1A: created_at is the index range key -> key condition)
        sent_count = len(_query_status_index_since(
            'sent', cutoff,
            Attr('request_id').eq(request_id) & Attr('event_type').eq('PAYMENT_LINK_EMAIL')
        ))
        return sent_count >= 3
    except Exception as e:
        print(f"WARNING: Rate limit check failed (fail-open): {e}")
        return False

