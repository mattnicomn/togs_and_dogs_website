import json

class NotificationTemplates:
    """Polished, Tog and Dogs branded notification templates."""

    @staticmethod
    def get_template(event_type, context):
        """
        Returns (subject, body_text, body_html) for a given event.
        """
        # Normalize data for friendly rendering
        friendly_context = NotificationTemplates.normalize_context(context)
        
        if event_type == 'REQUEST_RECEIVED':
            return NotificationTemplates.request_received(friendly_context)
        elif event_type == 'BOOKING_REQUESTED':
            return NotificationTemplates.booking_requested(friendly_context)
        elif event_type == 'CUSTOMER_APPROVED':
            return NotificationTemplates.customer_approved(friendly_context)
        elif event_type == 'VISIT_SCHEDULED':
            return NotificationTemplates.visit_scheduled(friendly_context)
        elif event_type == 'STAFF_ASSIGNED':
            return NotificationTemplates.staff_assigned(friendly_context)
        elif event_type == 'VISIT_CANCELLED':
            return NotificationTemplates.visit_cancelled(friendly_context)
        elif event_type == 'VISIT_TIME_CHANGED':
            return NotificationTemplates.visit_time_changed(friendly_context)
        elif event_type == 'WELCOME_INVITE_STAFF':
            return NotificationTemplates.welcome_invite_staff(friendly_context)
        elif event_type == 'WELCOME_INVITE_CLIENT':
            return NotificationTemplates.welcome_invite_client(friendly_context)
        elif event_type == 'WELCOME_INVITE':
            # Generic fallback
            return NotificationTemplates.welcome_invite_client(friendly_context)
        elif event_type == 'PAYMENT_LINK_EMAIL':
            return NotificationTemplates.payment_link_email(friendly_context)
        elif event_type == 'QUOTE_SENT':
            return NotificationTemplates.quote_sent(friendly_context)
        
        return None, None, None


    @staticmethod
    def _safe(value, default=''):
        """Returns value as a string, or default if value is None/empty."""
        if value is None:
            return default
        return str(value) if not isinstance(value, str) else value

    @staticmethod
    def catalog_service_label(service_type):
        """Customer-facing long label from the shared service catalog, or None."""
        try:
            # common.service_contract is the single approved runtime boundary for the catalog.
            from common.service_contract import SERVICE_METADATA
            entry = SERVICE_METADATA.get(str(service_type or '').strip().upper())
            label = entry.get('labelLong') or entry.get('label') if isinstance(entry, dict) else None
            return label if isinstance(label, str) and label.strip() else None
        except Exception:
            return None

    @staticmethod
    def format_date_list(dates):
        """'Jan 21, 2027' / 'Jan 21–23, 2027' / 'Jan 21, Jan 24, 2027' for ISO dates, or ''."""
        from datetime import datetime
        parsed = []
        for d in dates or []:
            try:
                parsed.append(datetime.strptime(str(d)[:10], "%Y-%m-%d"))
            except (TypeError, ValueError):
                return ''
        parsed = sorted(set(parsed))
        if not parsed:
            return ''
        fmt = lambda dt, y=False: dt.strftime("%b %d, %Y" if y else "%b %d").replace(" 0", " ")
        if len(parsed) == 1:
            return fmt(parsed[0], True)
        if (parsed[-1] - parsed[0]).days + 1 == len(parsed):
            return f"{fmt(parsed[0])}–{fmt(parsed[-1], True)}"
        return ", ".join([fmt(d) for d in parsed[:-1]] + [fmt(parsed[-1], True)])

    @staticmethod
    def normalize_context(context):
        """Safely renders friendly labels for raw data."""
        normalized = dict(context)
        safe = NotificationTemplates._safe
        
        # 1. Fallbacks for names
        normalized['client_name'] = safe(context.get('client_name'), 'Valued Client') or 'Valued Client'
        normalized['staff_name'] = safe(context.get('staff_name'), 'Team Member') or 'Team Member'
        normalized['user_name'] = safe(context.get('client_name'), '') or safe(context.get('staff_name'), '') or 'Valued Member'
        normalized['pet_names'] = safe(context.get('pet_names'), 'your pets') or 'your pets'
        
        # 2. Service type mapping (null-safe: service_type may be None even if key exists)
        service_type = context.get('service_type') or 'PET_SITTING'
        friendly_services = {
            'WALK_30MIN': '30-Minute Walk',
            'WALK_60MIN': '60-Minute Walk',
            'DROPIN_1HR': '1-Hour Drop-in',
            'DROPIN_3HR': '3-Hour Drop-in',
            'OVERNIGHT': 'Overnight Care',
            'PET_SITTING': 'Pet Sitting',
            'MEET_GREET': 'Meet & Greet'
        }
        # The shared service catalog (shared/contracts -> generated_service_types) is the
        # authoritative customer-facing label; the local map and title-casing are fallbacks only.
        normalized['service_label'] = (NotificationTemplates.catalog_service_label(service_type)
                                       or friendly_services.get(service_type, service_type.replace('_', ' ').title()))
        
        # 3. Date/Time normalization (if present)
        date_val = safe(context.get('start_date'), 'scheduled date') or 'scheduled date'
        time_val = context.get('start_time')
        
        # Phase B: Multi-day context logic
        from datetime import datetime
        def _parse_date(d_str):
            try:
                return datetime.strptime(d_str.split('T')[0], "%Y-%m-%d")
            except:
                return None

        def _format_date(dt, include_year=False):
            if not dt: return ""
            fmt = "%b %d, %Y" if include_year else "%b %d"
            return dt.strftime(fmt).replace(" 0", " ")

        selected_dates = context.get('selected_dates')
        start_date_str = context.get('start_date')
        end_date_str = context.get('end_date')

        is_multi = False
        date_display = date_val

        if isinstance(selected_dates, list) and len(selected_dates) > 1:
            is_multi = True
            parsed_dates = sorted([_parse_date(d) for d in selected_dates if _parse_date(d)])
            if len(parsed_dates) == len(selected_dates):
                delta = (parsed_dates[-1] - parsed_dates[0]).days + 1
                if delta == len(parsed_dates):
                    d1 = _format_date(parsed_dates[0])
                    d2 = _format_date(parsed_dates[-1], include_year=True)
                    date_display = f"{d1}–{d2}"
                else:
                    formatted = [_format_date(d) for d in parsed_dates[:-1]]
                    formatted.append(_format_date(parsed_dates[-1], include_year=True))
                    date_display = ", ".join(formatted)
            else:
                date_display = f"{start_date_str} to {end_date_str}"
        elif start_date_str and end_date_str and start_date_str != end_date_str:
            is_multi = True
            p_start = _parse_date(start_date_str)
            p_end = _parse_date(end_date_str)
            if p_start and p_end:
                date_display = f"{_format_date(p_start)}–{_format_date(p_end, include_year=True)}"
            else:
                date_display = f"{start_date_str} to {end_date_str}"
        elif start_date_str:
            p_start = _parse_date(start_date_str)
            if p_start:
                date_display = _format_date(p_start, include_year=True)
            else:
                date_display = start_date_str

        normalized['is_multi_visit'] = is_multi
        normalized['date_display'] = date_display
        normalized['date_heading'] = 'Dates:' if is_multi else 'Date:'
        normalized['date_text'] = 'Visit Dates' if is_multi else 'Visit Date'
        
        normalized['date_label'] = f"{date_display} at {time_val}" if time_val else date_display
        
        return normalized

    @staticmethod
    def customer_approved(ctx):
        """Approval confirmation email sent to the client."""
        subject = "Your Tog & Dogs Request Has Been Approved!"
        client_name = ctx.get('client_name', 'Valued Client')
        pet_names = ctx.get('pet_names', 'your pets')
        service_label = ctx.get('service_label', 'Pet Sitting')
        date_label = ctx.get('date_label', 'your scheduled date')
        date_heading = ctx.get('date_heading', 'Date:')
        date_text = ctx.get('date_text', 'Visit Date')
        portal_url = ctx.get('portal_url', 'https://toganddogs.usmissionhero.com')
        is_multi_visit = ctx.get('is_multi_visit', False)
        visit_word = 'visits' if is_multi_visit else 'visit'

        body_text = (
            f"Hi {client_name},\n\n"
            f"Great news! Your {service_label} request for {pet_names} has been approved.\n\n"
            f"BOOKING DETAILS:\n"
            f"- Service: {service_label}\n"
            f"- Pet(s): {pet_names}\n"
            f"- {date_text}: {date_label}\n\n"
            f"WHAT HAPPENS NEXT:\n"
            f"1. A team member will be assigned to your {visit_word} shortly.\n"
            f"2. You'll receive a confirmation once your sitter is confirmed.\n"
            f"3. You can view your booking details anytime in the client portal.\n\n"
            f"Access your portal: {portal_url}\n\n"
            f"If you have any questions or need to make changes, please reply to this email "
            f"or contact us through the portal.\n\n"
            f"Thank you for choosing Tog & Dogs!\n\n"
            f"Best,\n"
            f"The Tog & Dogs Team"
        )

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Request Approved!</h1>
                    <div style="width: 50px; height: 4px; background: #27ae60; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{client_name}</strong>,</p>

                <p>Great news! Your <strong>{service_label}</strong> request for <strong>{pet_names}</strong> has been approved.</p>

                <div style="background-color: #f9fdfa; border-left: 4px solid #27ae60; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Booking Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 100px;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">{date_heading}</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>
                    </table>
                </div>

                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0; font-weight: bold;">What happens next:</p>
                    <ol style="margin: 0; padding-left: 20px;">
                        <li style="margin-bottom: 6px;">A team member will be assigned to your {visit_word} shortly.</li>
                        <li style="margin-bottom: 6px;">You'll receive a confirmation once your sitter is confirmed.</li>
                        <li style="margin-bottom: 6px;">You can view your booking details anytime in the client portal.</li>
                    </ol>
                </div>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #27ae60; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">View in Portal</a>
                </div>

                <p>If you have any questions or need to make changes, simply reply to this email or reach out through the portal.</p>

                <p style="margin-top: 25px;">Thank you for choosing Tog & Dogs!</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Premium Pet Care & Management</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def booking_requested(ctx):
        """I-1: admin notification when a signed-in client requests a visit from the portal."""
        return NotificationTemplates.request_received(
            ctx,
            heading="New Visit Booking Request",
            subject_prefix="New Booking Request",
            text_heading="NEW VISIT BOOKING REQUEST",
            intro="An existing client requested a visit from the client portal. It is awaiting review.",
        )

    @staticmethod
    def request_received(ctx, heading="New Request Received", subject_prefix="New Request",
                         text_heading="NEW REQUEST RECEIVED",
                         intro="A new service request has been submitted and is awaiting review."):
        """Admin notification when a new request is submitted. Branded internal template."""
        safe = NotificationTemplates._safe
        client_name = safe(ctx.get('client_name'), 'Unknown Client') or 'Unknown Client'
        client_email = safe(ctx.get('client_email'), '')
        client_phone = safe(ctx.get('client_phone'), '')
        pet_names = safe(ctx.get('pet_names'), 'Not specified') or 'Not specified'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        date_label = safe(ctx.get('date_label'), 'Not specified') or 'Not specified'
        date_heading = safe(ctx.get('date_heading'), 'Date:')
        date_text = safe(ctx.get('date_text'), 'Requested Date')
        request_id = safe(ctx.get('request_id'), 'N/A') or 'N/A'
        details = safe(ctx.get('details'), '')
        dashboard_url = 'https://toganddogs.usmissionhero.com'

        # Build contact line for plain text
        contact_parts = []
        if client_email:
            contact_parts.append(f"Email: {client_email}")
        if client_phone:
            contact_parts.append(f"Phone: {client_phone}")
        contact_line = "\n".join(contact_parts) if contact_parts else "No contact info available"

        subject = f"{subject_prefix}: {client_name} — {service_label}"
        body_text = (
            f"{text_heading}\n"
            f"{'=' * 40}\n\n"
            f"Client: {client_name}\n"
            f"{contact_line}\n\n"
            f"REQUEST DETAILS:\n"
            f"- Service: {service_label}\n"
            f"- Pet(s): {pet_names}\n"
            f"- {date_text}: {date_label}\n"
            f"- Request ID: {request_id}\n"
        )
        if details and details != 'No details provided.':
            body_text += f"- Notes: {details}\n"
        body_text += (
            f"\nACTION REQUIRED:\n"
            f"Please review this request in the admin dashboard:\n"
            f"{dashboard_url}\n\n"
            f"— Tog & Dogs Notification System"
        )

        # Build contact HTML rows
        contact_rows = ""
        if client_email:
            contact_rows += f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Email:</td>
                            <td style="padding: 6px 0;"><a href="mailto:{client_email}" style="color: #2980b9;">{client_email}</a></td>
                        </tr>"""
        if client_phone:
            contact_rows += f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Phone:</td>
                            <td style="padding: 6px 0;">{client_phone}</td>
                        </tr>"""

        # Build details row
        details_section = ""
        if details and details != 'No details provided.':
            details_section = f"""
                <div style="background-color: #f8f9fa; border: 1px solid #e9ecef; padding: 15px; border-radius: 8px; margin: 20px 0; font-size: 14px; color: #555;">
                    <p style="margin: 0 0 5px 0; font-weight: bold; color: #2c3e50;">Client Notes:</p>
                    <p style="margin: 0; white-space: pre-wrap;">{details}</p>
                </div>"""

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">{heading}</h1>
                    <div style="width: 50px; height: 4px; background: #e67e22; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>{intro}</p>

                <div style="background-color: #fef9f4; border-left: 4px solid #e67e22; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Client Information</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 120px;">Client:</td>
                            <td style="padding: 6px 0;"><strong>{client_name}</strong></td>
                        </tr>{contact_rows}
                    </table>
                </div>

                <div style="background-color: #f9fdfa; border-left: 4px solid #27ae60; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Request Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 120px;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">{date_heading}</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Request ID:</td>
                            <td style="padding: 6px 0; font-family: monospace; font-size: 12px;">{request_id}</td>
                        </tr>
                    </table>
                </div>
                {details_section}
                <div style="text-align: center; margin: 35px 0;">
                    <a href="{dashboard_url}" style="background-color: #e67e22; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">Review in Dashboard</a>
                </div>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Admin Notification System</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def visit_scheduled(ctx):
        """Client notification when their visit is confirmed with an assigned sitter."""
        safe = NotificationTemplates._safe
        client_name = safe(ctx.get('client_name'), 'Valued Client') or 'Valued Client'
        pet_names = safe(ctx.get('pet_names'), 'your pets') or 'your pets'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        date_label = safe(ctx.get('date_label'), 'your scheduled date') or 'your scheduled date'
        date_heading = safe(ctx.get('date_heading'), 'Date:')
        date_text = safe(ctx.get('date_text'), 'Visit Date')
        # Use worker_name (only set when a real worker is assigned) — do NOT fall back to
        # staff_name which normalize_context defaults to 'Team Member'
        staff_name = safe(ctx.get('worker_name'), '') or ''
        if not staff_name:
            # Check if staff_name is a real value (not the 'Team Member' default)
            raw_staff = safe(ctx.get('staff_name'), '')
            if raw_staff and raw_staff != 'Team Member':
                staff_name = raw_staff
        portal_url = safe(ctx.get('portal_url'), 'https://toganddogs.usmissionhero.com')

        # Build sitter line only if we have a name
        sitter_text = f"Your sitter: {staff_name}\n" if staff_name else ""
        sitter_row = ""
        if staff_name:
            sitter_row = f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Your Sitter:</td>
                            <td style="padding: 6px 0;">{staff_name}</td>
                        </tr>"""

        is_multi_visit = ctx.get('is_multi_visit', False)
        visit_word = 'visits' if is_multi_visit else 'visit'

        # Conditional sitter confirmation sentence
        if staff_name:
            sitter_confirmed_text = f"Your {service_label} {visit_word} for {pet_names} has been confirmed and {staff_name} will be your sitter."
        else:
            sitter_confirmed_text = f"Your {service_label} {visit_word} for {pet_names} has been confirmed. A sitter will be assigned shortly."

        subject = f"Your {service_label} Visit Is Confirmed — Tog & Dogs"
        body_text = (
            f"Hi {client_name},\n\n"
            f"Great news! {sitter_confirmed_text}\n\n"
            f"VISIT DETAILS:\n"
            f"- Service: {service_label}\n"
            f"- Pet(s): {pet_names}\n"
            f"- {date_text}: {date_label}\n"
            f"{sitter_text}\n"
            f"WHAT TO EXPECT:\n"
            f"1. Your sitter will arrive at the scheduled time.\n"
            f"2. Visit notes will be available in your portal after the {visit_word}.\n"
            f"3. You can view or manage your booking anytime in the client portal.\n\n"
            f"Access your portal: {portal_url}\n\n"
            f"If you need to make changes or have questions, please reply to this email.\n\n"
            f"Best,\n"
            f"The Tog & Dogs Team"
        )

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Visit Confirmed!</h1>
                    <div style="width: 50px; height: 4px; background: #2980b9; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{client_name}</strong>,</p>

                <p>{sitter_confirmed_text}</p>

                <div style="background-color: #f0f7fd; border-left: 4px solid #2980b9; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Visit Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 100px;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">{date_heading}</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>{sitter_row}
                    </table>
                </div>

                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0; font-weight: bold;">What to expect:</p>
                    <ol style="margin: 0; padding-left: 20px;">
                        <li style="margin-bottom: 6px;">Your sitter will arrive at the scheduled time.</li>
                        <li style="margin-bottom: 6px;">Visit notes will be available in your portal after the visit.</li>
                        <li style="margin-bottom: 6px;">You can view or manage your booking anytime.</li>
                    </ol>
                </div>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #2980b9; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">View in Portal</a>
                </div>

                <p>If you need to make changes or have questions, simply reply to this email.</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Premium Pet Care & Management</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def staff_assigned(ctx):
        """Staff notification when assigned to a visit. Branded internal template."""
        safe = NotificationTemplates._safe
        staff_name = safe(ctx.get('staff_name'), '') or safe(ctx.get('worker_name'), '') or 'Team Member'
        client_name = safe(ctx.get('client_name'), 'a client') or 'a client'
        client_phone = safe(ctx.get('client_phone'), '')
        pet_names = safe(ctx.get('pet_names'), 'their pets') or 'their pets'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        date_label = safe(ctx.get('date_label'), 'scheduled date') or 'scheduled date'
        date_heading = safe(ctx.get('date_heading'), 'Date:')
        date_text = safe(ctx.get('date_text'), 'Visit Date')
        details = safe(ctx.get('details'), '')
        portal_url = safe(ctx.get('portal_url'), 'https://toganddogs.usmissionhero.com')

        # Build client phone row
        phone_row = ""
        phone_text = ""
        if client_phone:
            phone_row = f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Client Phone:</td>
                            <td style="padding: 6px 0;">{client_phone}</td>
                        </tr>"""
            phone_text = f"- Client Phone: {client_phone}\n"

        # Build details section
        details_section = ""
        details_text = ""
        if details and details != 'No details provided.':
            details_section = f"""
                <div style="background-color: #f8f9fa; border: 1px solid #e9ecef; padding: 15px; border-radius: 8px; margin: 20px 0; font-size: 14px; color: #555;">
                    <p style="margin: 0 0 5px 0; font-weight: bold; color: #2c3e50;">Care Notes:</p>
                    <p style="margin: 0; white-space: pre-wrap;">{details}</p>
                </div>"""
            details_text = f"- Care Notes: {details}\n"

        is_multi_visit = ctx.get('is_multi_visit', False)
        assignment_intro = (
            f"You've been assigned a new {service_label} booking spanning multiple visits."
            if is_multi_visit else
            f"You've been assigned a new visit."
        )
        portal_note = (
            "Please check the staff portal for full care instructions and the complete visit schedule."
            if is_multi_visit else
            "Please check the staff portal for full care instructions and client details."
        )

        subject = f"New Assignment: {service_label} — {client_name}"
        body_text = (
            f"Hi {staff_name},\n\n"
            f"{assignment_intro}\n\n"
            f"ASSIGNMENT DETAILS:\n"
            f"- Client: {client_name}\n"
            f"{phone_text}"
            f"- Pet(s): {pet_names}\n"
            f"- Service: {service_label}\n"
            f"- {date_text}: {date_label}\n"
            f"{details_text}\n"
            f"{portal_note}\n\n"
            f"Access your portal: {portal_url}\n\n"
            f"If you have questions or need to discuss this assignment, please reply to this email.\n\n"
            f"Best,\n"
            f"The Tog & Dogs Management Team"
        )

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">New Assignment</h1>
                    <div style="width: 50px; height: 4px; background: #8e44ad; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{staff_name}</strong>,</p>

                <p>{assignment_intro} Here are the details:</p>

                <div style="background-color: #f8f4fb; border-left: 4px solid #8e44ad; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Assignment Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 120px;">Client:</td>
                            <td style="padding: 6px 0;"><strong>{client_name}</strong></td>
                        </tr>{phone_row}
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">{date_heading}</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>
                    </table>
                </div>
                {details_section}
                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #8e44ad; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">View in Staff Portal</a>
                </div>

                <p>{portal_note}</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Staff Management System</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def visit_cancelled(ctx):
        """Cancellation notice.

        ``audience`` ('client' | 'staff' | 'admin') selects recipient-specific wording; the
        notification service renders one message per recipient role, so no recipient sees
        another audience's content. ``cancellation_summary`` (common.notifications.
        cancellation_summary) lists only the visits cancelled by this operation; UNKNOWN omits
        dates. Without an audience or summary (direct template use) the original shared
        wording and booking dates are kept.
        """
        safe = NotificationTemplates._safe
        audience = ctx.get('audience') if ctx.get('audience') in ('client', 'staff', 'admin') else None
        summary = ctx.get('cancellation_summary') if isinstance(ctx.get('cancellation_summary'), dict) else None
        client_name = safe(ctx.get('client_name'), 'a client') or 'a client'
        pet_names = safe(ctx.get('pet_names'), 'pets') or 'pets'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        cancellation_reason = safe(ctx.get('cancellation_reason'), '')
        staff_name = safe(ctx.get('worker_name'), '') or ''
        if not staff_name:
            raw_staff = safe(ctx.get('staff_name'), '')
            if raw_staff and raw_staff != 'Team Member':
                staff_name = raw_staff
        portal_url = safe(ctx.get('portal_url'), 'https://toganddogs.usmissionhero.com')

        # Dates: only the visits this operation cancelled (or the legacy booking dates).
        scope = None
        if summary is None:
            date_label = safe(ctx.get('date_label'), '') or ''
            date_heading = safe(ctx.get('date_heading'), 'Date:')
        else:
            scope = summary.get('scope') if summary.get('scope') in ('FULL', 'PARTIAL', 'VISIT') else 'UNKNOWN'
            dates = summary.get('cancelled_dates') if isinstance(summary.get('cancelled_dates'), list) else []
            date_label = NotificationTemplates.format_date_list(dates) if scope != 'UNKNOWN' else ''
            if not date_label:
                scope = 'UNKNOWN'
            date_heading = 'Cancelled visits:' if len(dates) > 1 else 'Cancelled visit:'
        try:
            completed_count = int((summary or {}).get('completed_count') or 0)
        except (TypeError, ValueError):
            completed_count = 0

        # The customer's own reason belongs to a customer cancellation request only.
        show_reason = (bool(cancellation_reason)
                       and cancellation_reason not in ['No reason provided.', 'No reason provided']
                       and audience != 'staff'
                       and (summary is None or summary.get('source') == 'REQUEST'))

        if scope is None:
            lead = "A scheduled visit has been cancelled."
            lead_html = f"A scheduled <strong>{service_label}</strong> visit has been cancelled."
        elif scope == 'FULL':
            lead = f"This {service_label} booking has been cancelled."
            lead_html = f"This <strong>{service_label}</strong> booking has been cancelled."
        elif scope == 'PARTIAL':
            lead = (f"The remaining visits of this {service_label} booking have been cancelled. "
                    f"Visits already completed are not affected.")
            lead_html = (f"The remaining visits of this <strong>{service_label}</strong> booking have been "
                         f"cancelled. Visits already completed are not affected.")
        elif scope == 'VISIT':
            lead = (f"A {service_label} visit has been cancelled. "
                    f"Other visits on this booking are not affected.")
            lead_html = (f"A <strong>{service_label}</strong> visit has been cancelled. "
                         f"Other visits on this booking are not affected.")
        else:
            lead = (f"This {service_label} booking has been cancelled. "
                    f"Any visits already completed are not affected.")
            lead_html = (f"This <strong>{service_label}</strong> booking has been cancelled. "
                         f"Any visits already completed are not affected.")

        if audience == 'staff':
            subject = f"Visit Cancelled: {service_label} for {pet_names} — Tog & Dogs"
            lead = f"A visit assigned to you was cancelled. {lead}"
            lead_html = f"A visit assigned to you was cancelled. {lead_html}"
        elif audience == 'admin':
            subject = f"Booking Cancelled: {client_name} — {service_label}"
        elif scope == 'PARTIAL':
            subject = f"Some of Your {service_label} Visits Have Been Cancelled — Tog & Dogs"
        else:
            subject = f"Your {service_label} Visit Has Been Cancelled — Tog & Dogs"

        rows = []
        if audience != 'client':
            rows.append(("Client:", client_name))
        rows.append(("Pet(s):", pet_names))
        rows.append(("Service:", service_label))
        if date_label:
            rows.append((date_heading, date_label))
        if staff_name and audience != 'staff':
            # Customers see the sitter's first name only.
            rows.append(("Assigned Sitter:", staff_name.split()[0] if audience == 'client' else staff_name))
        if audience == 'admin' and scope == 'PARTIAL' and completed_count:
            rows.append(("Completed visits kept:", str(completed_count)))
        if audience is None:
            # Original shared layout: client first.
            rows.sort(key=lambda r: 0 if r[0] == "Client:" else 1)

        row_text = "".join(f"- {k} {v}\n" for k, v in rows)
        reason_text = f"- Reason: {cancellation_reason}\n" if show_reason else ""
        closing = ("If you have questions or need to reschedule, please reply to this email "
                   "or visit the portal.")
        if audience == 'staff':
            closing = "Your schedule in the portal is up to date."
        elif audience == 'admin':
            closing = "Review the booking in the portal for follow-ups."
        body_text = (
            f"VISIT CANCELLATION NOTICE\n"
            f"{'=' * 40}\n\n"
            f"Hello,\n\n"
            f"{lead}\n\n"
            f"DETAILS:\n"
            f"{row_text}"
            f"{reason_text}\n"
            f"{closing}\n\n"
            f"Portal: {portal_url}\n\n"
            f"— Tog & Dogs Notification System"
        )

        rows_html = "".join(
            f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 130px;">{k}</td>
                            <td style="padding: 6px 0;">{v}</td>
                        </tr>""" for k, v in rows)
        reason_section_html = ""
        if show_reason:
            reason_section_html = f"""
                <div style="background-color: #f8f9fa; border: 1px solid #e9ecef; padding: 15px; border-radius: 8px; margin: 20px 0; font-size: 14px; color: #555;">
                    <p style="margin: 0 0 5px 0; font-weight: bold; color: #2c3e50;">Cancellation Reason:</p>
                    <p style="margin: 0;">{cancellation_reason}</p>
                </div>"""

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Visit Cancelled</h1>
                    <div style="width: 50px; height: 4px; background: #c0392b; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hello,</p>

                <p>{lead_html}</p>

                <div style="background-color: #fdf2f2; border-left: 4px solid #c0392b; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Cancelled Visit Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">{rows_html}
                    </table>
                </div>
                {reason_section_html}
                <p>{closing}</p>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #7f8c8d; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">View in Portal</a>
                </div>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Notification System</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def visit_time_changed(ctx):
        """Time change notification. Full branded template — not yet wired to a handler."""
        safe = NotificationTemplates._safe
        client_name = safe(ctx.get('client_name'), 'Valued Client') or 'Valued Client'
        pet_names = safe(ctx.get('pet_names'), 'your pets') or 'your pets'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        date_label = safe(ctx.get('date_label'), 'your updated date') or 'your updated date'
        date_heading = safe(ctx.get('date_heading'), 'Date:')
        portal_url = safe(ctx.get('portal_url'), 'https://toganddogs.usmissionhero.com')

        subject = f"Visit Schedule Updated — {service_label} for {pet_names}"
        body_text = (
            f"Hi {client_name},\n\n"
            f"We've updated the schedule for your {service_label} visit for {pet_names}.\n\n"
            f"UPDATED VISIT DETAILS:\n"
            f"- Service: {service_label}\n"
            f"- Pet(s): {pet_names}\n"
            f"- {date_heading} {date_label}\n\n"
            f"If this change doesn't work for you or you have any questions, please reply to this email.\n\n"
            f"Access your portal: {portal_url}\n\n"
            f"Best,\n"
            f"The Tog & Dogs Team"
        )
        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Visit Schedule Updated</h1>
                    <div style="width: 50px; height: 4px; background: #2980b9; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{client_name}</strong>,</p>

                <p>We've updated the schedule for your <strong>{service_label}</strong> visit for <strong>{pet_names}</strong>.</p>

                <div style="background-color: #f0f7fd; border-left: 4px solid #2980b9; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Updated Visit Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 100px;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">{date_heading}</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>
                    </table>
                </div>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #2980b9; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">View in Portal</a>
                </div>

                <p>If this change doesn't work for you or you have any questions, please reply to this email.</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog &amp; Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Premium Pet Care &amp; Management</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def welcome_invite_staff(ctx):
        subject = "You're invited to the Tog & Dogs Staff Portal"
        portal_url = ctx.get('portal_url', 'https://toganddogs.usmissionhero.com')
        staff_name = ctx.get('staff_name', 'Team Member')
        temp_password = ctx.get('temp_password')
        
        password_section_text = f"Temporary Password: {temp_password}\n" if temp_password else "Please check your inbox for a separate email containing your temporary password."
        
        body_text = (
            f"Hi {staff_name},\n\n"
            f"Welcome to the Tog & Dogs team! We've set up your access to our Staff Portal where you can manage "
            f"your schedule, review assignments, and stay connected with the team.\n\n"
            f"Access your portal here: {portal_url}\n\n"
            f"SETUP INSTRUCTIONS:\n"
            f"1. {password_section_text}\n"
            f"2. Log in using the portal link above and your email address.\n"
            f"3. You will be prompted to set a permanent password upon your first login.\n\n"
            f"Once logged in, you can view your upcoming visits, manage client care notes, and update your availability.\n\n"
            f"If you have any questions or need assistance, please contact Ryan or reply to this email.\n\n"
            f"Best,\n"
            f"The Tog & Dogs Management Team"
        )
        
        password_html = f"""
                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0;"><strong>Setup Instructions:</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li><strong>Your Temporary Password:</strong> <span style="font-family: monospace; font-size: 16px; background: #eee; padding: 2px 6px; border-radius: 4px;">{temp_password}</span></li>
                        <li>Log in using your email address and the password above.</li>
                        <li>You will be prompted to set a permanent password upon your first login.</li>
                    </ul>
                </div>
        """ if temp_password else f"""
                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0;"><strong>Setup Instructions:</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li>Check your inbox for a separate email from Cognito (Tog & Dogs) containing your <strong>temporary password</strong>.</li>
                        <li>Log in using your email address and that temporary password.</li>
                        <li>You will be prompted to set a permanent password upon your first login.</li>
                    </ul>
                </div>
        """

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Tog & Dogs Staff Portal</h1>
                    <div style="width: 50px; height: 4px; background: #8e44ad; margin: 15px auto; border-radius: 2px;"></div>
                </div>
                
                <p>Hi <strong>{staff_name}</strong>,</p>
                
                <p>Welcome to the team! We're excited to have you with us. Your access to the Tog & Dogs Staff Portal is now ready.</p>
                
                <div style="background-color: #f8f4fb; border-left: 4px solid #8e44ad; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0; font-weight: bold; color: #2c3e50;">In the staff portal you can:</p>
                    <ul style="margin: 10px 0 0 0; padding-left: 20px; color: #555;">
                        <li>View and manage your visit assignments</li>
                        <li>Access client care instructions and pet details</li>
                        <li>Log visit notes and updates</li>
                        <li>Manage your profile and availability</li>
                    </ul>
                </div>
                
                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #8e44ad; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">Access Staff Portal</a>
                </div>
                
                {password_html}
                
                <p style="margin-top: 30px;">We look forward to working with you!</p>
                
                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />
                
                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Team Management System</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def welcome_invite_client(ctx):
        subject = "Your Tog & Dogs Client Portal Account Is Ready"
        portal_url = ctx.get('portal_url', 'https://toganddogs.usmissionhero.com')
        client_name = ctx.get('client_name', 'Valued Client')
        temp_password = ctx.get('temp_password')
        
        password_section_text = f"Temporary Password: {temp_password}\n" if temp_password else "Please check your inbox for a separate email containing your temporary password."

        body_text = (
            f"Hi {client_name},\n\n"
            f"Welcome to Tog & Dogs! Your client portal account is now ready. The portal is your "
            f"one-stop shop for managing your bookings, updating pet care details, and staying connected with our team.\n\n"
            f"Access your portal here: {portal_url}\n\n"
            f"LOGIN INSTRUCTIONS:\n"
            f"1. {password_section_text}\n"
            f"2. Log in using your email address and the password provided.\n"
            f"3. You'll be prompted to set a secure permanent password during your first login.\n\n"
            f"In the portal, you can request new visits, view your schedule, and update important details about your pets' care.\n\n"
            f"If you have any questions, please reply to this email or contact us at any time.\n\n"
            f"Best,\n"
            f"The Tog & Dogs Team"
        )
        
        password_html = f"""
                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0;"><strong>Setup Instructions:</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li><strong>Your Temporary Password:</strong> <span style="font-family: monospace; font-size: 16px; background: #eee; padding: 2px 6px; border-radius: 4px;">{temp_password}</span></li>
                        <li>Log in using your email address and the password above.</li>
                        <li>You will be prompted to set a secure permanent password upon your first login.</li>
                    </ul>
                </div>
        """ if temp_password else f"""
                <div style="background-color: #fff9eb; border: 1px solid #ffeeba; padding: 20px; border-radius: 8px; font-size: 14px; color: #856404; margin: 25px 0;">
                    <p style="margin: 0 0 10px 0;"><strong>Setup Instructions:</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li>Check your inbox for a separate email from Cognito (Tog & Dogs) containing your <strong>temporary password</strong>.</li>
                        <li>Log in using your email address and that temporary password.</li>
                        <li>You'll be prompted to set a secure permanent password upon your first login.</li>
                    </ul>
                </div>
        """

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Welcome to Tog & Dogs!</h1>
                    <div style="width: 50px; height: 4px; background: #27ae60; margin: 15px auto; border-radius: 2px;"></div>
                </div>
                
                <p>Hi <strong>{client_name}</strong>,</p>
                
                <p>We're thrilled to have you as part of the Tog & Dogs family! Your portal access is now ready for you to use.</p>
                
                <div style="background-color: #f9fdfa; border-left: 4px solid #27ae60; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0; font-weight: bold; color: #2c3e50;">In the portal you can:</p>
                    <ul style="margin: 10px 0 0 0; padding-left: 20px; color: #555;">
                        <li>Manage your bookings and requests</li>
                        <li>Update important care details for your pets</li>
                        <li>Stay updated with the latest visit notes</li>
                        <li>Manage your profile and payment methods</li>
                    </ul>
                </div>
                
                <div style="text-align: center; margin: 35px 0;">
                    <a href="{portal_url}" style="background-color: #27ae60; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">Access Client Portal</a>
                </div>
                
                {password_html}
                
                <p style="margin-top: 30px;">We look forward to providing premium care for your best friends!</p>
                
                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />
                
                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                    <p style="margin: 5px 0;">Premium Pet Care & Management</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def payment_link_email(ctx):
        """Payment link email sent to the client."""
        subject = f"Payment Link for {ctx.get('pet_names')}'s Care — Tog & Dogs"
        client_name = ctx.get('client_name', 'Valued Client')
        pet_names = ctx.get('pet_names', 'your pets')
        service_label = ctx.get('service_label', 'Pet Sitting')
        date_label = ctx.get('date_label', 'your scheduled date')
        amount_display = ctx.get('amount_display', '$0.00')
        payment_url = ctx.get('payment_url', '#')
        business_name = ctx.get('business_name', 'Tog & Dogs')
        business_email = ctx.get('business_email', 'support@usmissionhero.com')
        expiry_note = ctx.get('expiry_note', 'For security, Stripe Checkout links may expire after a short period once opened. If the link no longer works, contact us and we can send a new one.')
        is_sandbox = ctx.get('sandbox', False)

        sandbox_banner_text = ""
        sandbox_banner_html = ""
        if is_sandbox:
            sandbox_banner_text = "--- SANDBOX/TEST MODE: No real charges will be processed ---\n\n"
            sandbox_banner_html = """
                <div style="background-color: #fff3cd; border: 1px solid #ffeeba; color: #856404; padding: 12px; margin-bottom: 20px; border-radius: 8px; text-align: center; font-size: 14px; font-weight: bold;">
                    ⚠️ Stripe Sandbox Mode: Test Payment Only
                </div>
            """

        body_text = (
            f"{sandbox_banner_text}"
            f"Hi {client_name},\n\n"
            f"A secure payment link has been generated for {pet_names}'s upcoming {service_label}.\n\n"
            f"PAYMENT DETAILS:\n"
            f"- Service: {service_label}\n"
            f"- Pet(s): {pet_names}\n"
            f"- Date: {date_label}\n"
            f"- Amount Due: {amount_display}\n\n"
            f"To complete your payment, please use the following secure link:\n"
            f"{payment_url}\n\n"
            f"After payment, you'll see a confirmation page and receive a receipt from Stripe.\n\n"
            f"{expiry_note}\n\n"
            f"If you have any questions or need support, contact us at {business_email}.\n\n"
            f"Thank you for choosing {business_name}!\n\n"
            f"Best,\n"
            f"The {business_name} Team"
        )

        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                {sandbox_banner_html}
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Payment Link Generated</h1>
                    <div style="width: 50px; height: 4px; background: #2980b9; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{client_name}</strong>,</p>

                <p>A secure payment link has been generated for <strong>{pet_names}</strong>'s upcoming <strong>{service_label}</strong>.</p>

                <div style="background-color: #f0f7fd; border-left: 4px solid #2980b9; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Payment Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 120px;">Service:</td>
                            <td style="padding: 6px 0;">{service_label}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Pet(s):</td>
                            <td style="padding: 6px 0;">{pet_names}</td>
                        </tr>
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold;">Date:</td>
                            <td style="padding: 6px 0;">{date_label}</td>
                        </tr>
                        <tr style="font-size: 16px; color: #2c3e50;">
                            <td style="padding: 10px 0 6px 0; font-weight: bold;">Amount Due:</td>
                            <td style="padding: 10px 0 6px 0; font-weight: bold;">{amount_display}</td>
                        </tr>
                    </table>
                </div>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{payment_url}" style="background-color: #2980b9; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block; box-shadow: 0 2px 5px rgba(0,0,0,0.1);">Pay Securely Now</a>
                    <p style="font-size: 14px; color: #555; margin-top: 15px; margin-bottom: 0;">
                        After payment, you'll see a confirmation page and receive a receipt from Stripe.
                    </p>
                </div>

                <p style="font-size: 13px; color: #7f8c8d; text-align: center; margin-top: 20px;">
                    {expiry_note}
                </p>

                <p style="margin-top: 25px;">If you have any questions or need assistance, please reply to this email or contact us at <a href="mailto:{business_email}" style="color: #2980b9;">{business_email}</a>.</p>

                <p>Thank you for choosing {business_name}!</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 {business_name} Pet Sitting</p>
                    <p style="margin: 5px 0;">Secure Online Payments via Stripe</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html

    @staticmethod
    def quote_sent(ctx):
        """N-C: the customer's quote is ready (sent once per quote revision). Customer only; no
        payment link, no Stripe data and no internal notes."""
        import html as _html
        safe = NotificationTemplates._safe
        esc = lambda v: _html.escape(str(v), quote=True)
        client_name = safe(ctx.get('client_name'), 'Valued Client') or 'Valued Client'
        pet_names = safe(ctx.get('pet_names'), 'your pets') or 'your pets'
        service_label = safe(ctx.get('service_label'), 'Pet Sitting') or 'Pet Sitting'
        date_label = safe(ctx.get('date_label'), '') or ''
        date_heading = safe(ctx.get('date_heading'), 'Date:') or 'Date:'
        amount = safe(ctx.get('quote_amount_display'), '') or ''
        portal_url = safe(ctx.get('portal_url'), 'https://toganddogs.usmissionhero.com') or 'https://toganddogs.usmissionhero.com'

        subject = f"Your {service_label} Quote Is Ready — Tog & Dogs"
        rows = [("Service:", service_label), ("Pet(s):", pet_names)]
        if date_label and date_label != 'scheduled date':
            rows.append((date_heading, date_label))
        if amount:
            rows.append(("Quoted Price:", amount))
        body_text = (
            f"Hi {client_name},\n\n"
            f"Your quote for {pet_names}'s {service_label} is ready.\n\n"
            f"QUOTE DETAILS:\n"
            + "".join(f"- {k} {v}\n" for k, v in rows)
            + f"\nPlease review the quote in the portal, where you can accept or decline it.\n\n"
            f"Portal: {portal_url}\n\n"
            f"If you have any questions, reply to this email.\n\n"
            f"— Tog & Dogs"
        )
        rows_html = "".join(
            f"""
                        <tr>
                            <td style="padding: 6px 0; font-weight: bold; width: 130px;">{esc(k)}</td>
                            <td style="padding: 6px 0;">{esc(v)}</td>
                        </tr>""" for k, v in rows)
        body_html = f"""
        <html>
        <body style="font-family: Arial, Helvetica, sans-serif; line-height: 1.6; color: #333; background-color: #f4f7f6; padding: 20px;">
            <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; background-color: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 10px rgba(0,0,0,0.05);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0; font-size: 24px; font-weight: bold;">Your Quote Is Ready</h1>
                    <div style="width: 50px; height: 4px; background: #27ae60; margin: 15px auto; border-radius: 2px;"></div>
                </div>

                <p>Hi <strong>{esc(client_name)}</strong>,</p>

                <p>Your quote for <strong>{esc(pet_names)}</strong>'s <strong>{esc(service_label)}</strong> is ready.</p>

                <div style="background-color: #f1f9f4; border-left: 4px solid #27ae60; padding: 20px; margin: 25px 0; border-radius: 0 8px 8px 0;">
                    <p style="margin: 0 0 12px 0; font-weight: bold; color: #2c3e50;">Quote Details</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px; color: #555;">{rows_html}
                    </table>
                </div>

                <p>Please review the quote in the portal, where you can accept or decline it.</p>

                <div style="text-align: center; margin: 35px 0;">
                    <a href="{esc(portal_url)}" style="background-color: #27ae60; color: #ffffff; padding: 14px 30px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">Review Your Quote</a>
                </div>

                <p>If you have any questions, reply to this email.</p>

                <hr style="border: 0; border-top: 1px solid #eee; margin: 30px 0;" />

                <div style="text-align: center; color: #7f8c8d; font-size: 12px;">
                    <p style="margin: 5px 0;">&copy; 2026 Tog & Dogs Pet Sitting</p>
                </div>
            </div>
        </body>
        </html>
        """
        return subject, body_text, body_html
