import logging

logger = logging.getLogger(__name__)

def get_client_email(record):
    """Extracts client email from the record."""
    return record.get('client_email') or record.get('email')

def get_client_name(record):
    """Extracts client name from the record."""
    return record.get('client_name') or record.get('name') or record.get('client') or 'Valued Client'

def get_pet_names(record):
    """Extracts pet names from the record."""
    return record.get('pet_names') or record.get('pet_name') or record.get('pets') or 'your pets'

def get_staff_email(record):
    """Extracts assigned staff email from the record."""
    email = record.get('assigned_to_email') or record.get('worker_id')
    # Basic check if it looks like an email
    if email and '@' in str(email):
        return email
    return None

def get_staff_name(record):
    """Extracts assigned staff name from the record."""
    return record.get('assigned_to_name') or record.get('worker_name') or record.get('staff_name') or 'Team Member'

def resolve_notification_recipients(event_type, record, previous_record=None, config=None):
    """
    Resolves a list of recipient emails based on event type and record state.
    Returns: list of strings (emails)
    """
    recipients = []
    
    # 1. Check for Data Issues / Malformed
    is_welcome_event = event_type in ['WELCOME_INVITE_CLIENT', 'WELCOME_INVITE_STAFF', 'WELCOME_INVITE']
    
    if record.get('is_data_issue') or (not is_welcome_event and not record.get('request_id')):
        logger.info(f"NOTIFICATION_SKIP: Skipping event {event_type} for malformed record.")
        return []

    # 2. Check for Deleted / Trash (unless cancellation)
    status = record.get('status', '').upper()
    if status in ['DELETED', 'TRASH', 'ARCHIVED'] and event_type != 'VISIT_CANCELLED':
        logger.info(f"NOTIFICATION_SKIP: Skipping event {event_type} for record in status {status}.")
        return []

    # 3. Event-based Routing (Respects preference flags)
    if event_type == 'REQUEST_RECEIVED':
        if config and config.NOTIFY_ADMIN_ON_REQUEST_RECEIVED:
            recipients.append(config.ADMIN_EMAIL)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Admin notification disabled for {event_type}")

    elif event_type == 'BOOKING_REQUESTED':
        # I-1: admin only; never the client or staff.
        if config and config.NOTIFY_ADMIN_ON_BOOKING_REQUESTED:
            recipients.append(config.ADMIN_EMAIL)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Admin notification disabled for {event_type}")
            
    elif event_type == 'CUSTOMER_APPROVED':
        if config and config.NOTIFY_CLIENT_ON_APPROVAL:
            client_email = get_client_email(record)
            if client_email:
                recipients.append(client_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Client notification disabled for {event_type}")
            
    elif event_type == 'VISIT_SCHEDULED':
        if config and config.NOTIFY_CLIENT_ON_SCHEDULED:
            client_email = get_client_email(record)
            if client_email:
                recipients.append(client_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Client notification disabled for {event_type}")
            
    elif event_type == 'STAFF_ASSIGNED':
        if config and config.NOTIFY_STAFF_ON_ASSIGNMENT:
            staff_email = get_staff_email(record)
            if staff_email:
                recipients.append(staff_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Staff notification disabled for {event_type}")
            
    elif event_type == 'VISIT_CANCELLED':
        # Routing to Client
        if config and config.NOTIFY_CLIENT_ON_CANCELLED:
            client_email = get_client_email(record)
            if client_email:
                recipients.append(client_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Client notification disabled for {event_type}")
            
        # Routing to Staff
        if config and config.NOTIFY_STAFF_ON_CANCELLED:
            staff_email = get_staff_email(record)
            if staff_email:
                recipients.append(staff_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Staff notification disabled for {event_type}")

        # Routing to Admin
        if config and config.NOTIFY_ADMIN_ON_CANCELLED:
            recipients.append(config.ADMIN_EMAIL)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Admin notification disabled for {event_type}")
            
    elif event_type == 'VISIT_TIME_CHANGED':
        client_email = get_client_email(record)
        if client_email:
            recipients.append(client_email)

    elif event_type in ['WELCOME_INVITE_CLIENT', 'WELCOME_INVITE_STAFF', 'WELCOME_INVITE']:
        # Extract email from record/context
        email = get_client_email(record)
        if email:
            recipients.append(email)
        else:
            logger.warning(f"NOTIFICATION_RESOLVE_FAIL: No email found in context for {event_type}")

    elif event_type == 'PAYMENT_LINK_EMAIL':
        client_email = get_client_email(record)
        if client_email:
            recipients.append(client_email)
        else:
            logger.warning(f"NOTIFICATION_RESOLVE_FAIL: No client email found in context for {event_type}")

    elif event_type == 'QUOTE_SENT':
        # N-C: the booking's own customer only; never staff or admin.
        if config and config.NOTIFY_CLIENT_ON_QUOTE_SENT:
            client_email = get_client_email(record)
            if client_email:
                recipients.append(client_email)
        else:
            logger.info(f"NOTIFICATION_SKIP_PREF: Client notification disabled for {event_type}")


    # 4. Filter out empty/None values, de-duplicate (case-insensitive), and CHECK SUPPRESSION
    from .suppression import is_suppressed
    
    unique_recipients = []
    seen = set()
    for r in recipients:
        if r and isinstance(r, str):
            r_lower = r.strip().lower()
            if r_lower not in seen:
                # Track B: Suppression Guardrail
                if is_suppressed(r_lower):
                    print(f"NOTIFICATION_FILTERED: Skipping suppressed recipient {r_lower}")
                    continue
                    
                unique_recipients.append(r.strip())
                seen.add(r_lower)
    
    return unique_recipients
