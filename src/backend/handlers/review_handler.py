import json
import os
import boto3
from datetime import datetime, timezone
from common.db import get_item, update_status, table
from common.response import success, bad_request, internal_error, not_found
from common.status import RequestStatus, WorkflowType, is_valid_transition, determine_workflow_type
from common.google_calendar import sync_calendar_event, delete_event
from common.email import send_transactional_email, get_approval_email_body, get_rejection_email_body
from common.audit import log_action
from common.notifications.service import notify_event
from botocore.exceptions import ClientError

# BE-CANCEL-1C: cancellation state is owned exclusively by the cancellation handler
# (client request: POST /client/cancel; owner/admin decision: PUT /admin/cancel/decision),
# which enforces the conditional decision gate, cycle identity and D1 restoration.
# /admin/review must never enter or leave these states, for any role.
CANCELLATION_REQUESTED_STATUS = 'CANCELLATION_REQUESTED'
REVIEW_FORBIDDEN_TARGET_STATUSES = frozenset({'CANCELLATION_REQUESTED', 'CANCELLATION_DENIED'})
CODE_CANCELLATION_TRANSITION_NOT_ALLOWED = 'CANCELLATION_TRANSITION_NOT_ALLOWED'


def _cancellation_guard_violation(current_status, new_status):
    """True when a review transition would enter or leave cancellation state."""
    target = str(new_status or '').strip().upper()
    current = str(current_status or '').strip().upper()
    return target in REVIEW_FORBIDDEN_TARGET_STATUSES or current == CANCELLATION_REQUESTED_STATUS


def _cancellation_conflict(event, current_status):
    from common.response import format_response
    return format_response(409, {
        "error": ("Cancellation state can only be changed through the cancellation request "
                  "and cancellation decision workflow."),
        "code": CODE_CANCELLATION_TRANSITION_NOT_ALLOWED,
        "current_status": current_status,
    }, event)


def _transition_conflict(event, code, current_status):
    """B2 cascade safeguards: a refused direct cancellation / Back to Approved (nothing written)."""
    from common.booking_transition import MESSAGES
    from common.response import format_response
    return format_response(409, {
        "error": MESSAGES.get(code, "This booking could not be changed. Reload and try again."),
        "code": code,
        "current_status": current_status,
    }, event)


def _is_conditional_failure(exc):
    return (isinstance(exc, ClientError)
            and exc.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException')


def handle_notifications(workflow_type, current_status, new_status, request_item, body):
    """
    Modular, fail-safe notification dispatcher.
    Returns: { "success": bool, "message": str }
    """
    result = {"success": True, "message": "No notification needed."}
    
    # 1. Customer Intake Notifications
    if workflow_type == WorkflowType.CUSTOMER_INTAKE:
        if new_status == 'APPROVED':
            result = notify_event('CUSTOMER_APPROVED', request_item)
        elif new_status == 'MG_SCHEDULED':
            # Placeholder for future M&G specific template
            pass
        elif new_status == 'DECLINED':
            # Placeholder for modular REJECTION
            pass
            
    # 2. Visit Booking Notifications
    elif workflow_type == WorkflowType.VISIT_BOOKING:
        if new_status == 'APPROVED':
            result = notify_event('CUSTOMER_APPROVED', request_item)
        elif new_status == 'ASSIGNED':
            notify_event('STAFF_ASSIGNED', request_item)
            notify_event('VISIT_SCHEDULED', request_item)
        elif new_status == 'CANCELLED':
            # N2: outside the booking transition the cancelled visits are not established,
            # so the notice uses neutral wording without dates.
            from common.notifications import cancellation_summary as csum
            notify_event('VISIT_CANCELLED', dict(request_item, cancellation_summary=csum.unknown('REVIEW')))

    return result

def handler(event, context):
    try:
        from common.entitlement import require_active_tenant
        block_resp = require_active_tenant(event)
        if block_resp:
            return block_resp

        # Extract user context
        from common.auth import get_effective_role, get_claims
        from common.response import error
        role = get_effective_role(event)
        if role not in ['owner', 'admin', 'staff']:
            return error(403, "Forbidden", event)
            
        claims = get_claims(event)
        user_email = (claims.get('email') or "").lower().strip()



        updated_by = user_email or claims.get('username') or 'admin-api'

        body = json.loads(event.get('body', '{}'))
        request_id = body.get('request_id')
        client_id = body.get('client_id')
        new_status = body.get('status')
        
        # request_id is optional for client-level verification
        if not (client_id and new_status) or (new_status != 'VERIFY_MEET_GREET' and not request_id):
            return bad_request("Missing required fields: client_id, status (and request_id for status transitions)", event)

        request_item = {}
        if request_id:
            request_item = get_item(f"REQ#{request_id}", f"CLIENT#{client_id}") or {}

        # R1: every /admin/review status change (including Meet & Greet verification)
        # is owner/admin only. Staff execute visits through /admin/job/start|complete.
        if role not in ['owner', 'admin']:
            return error(403, "Forbidden: Only owners and admins can change booking status", event)

        # 4. Handle VERIFY_MEET_GREET pseudo-status (updates Client Metadata)
        if new_status == 'VERIFY_MEET_GREET':
            from common.auth import get_current_company_id, validate_tenant_ownership
            try:
                company_id = get_current_company_id(event)
            except PermissionError:
                return error(403, "Forbidden", event)

            # BE-CANCEL-1C-R1 (A): authorize tenant ownership BEFORE any write. A missing
            # or foreign booking gets the same generic 403 (no stub REQ is created and no
            # cross-tenant existence or status is disclosed).
            if request_id:
                if not request_item:
                    return error(403, "Forbidden", event)
                try:
                    validate_tenant_ownership(request_item, event)
                except PermissionError:
                    print(f"SECURITY: Cross-tenant VERIFY_MEET_GREET attempt by {user_email} for REQ#{request_id}")
                    return error(403, "Forbidden", event)
                # BE-CANCEL-1C: never move a booking out of CANCELLATION_REQUESTED.
                if str(request_item.get('status') or '').upper() == CANCELLATION_REQUESTED_STATUS:
                    return _cancellation_conflict(event, request_item.get('status'))
            else:
                # R1: client-level verification only for an existing, non-deleted tenant
                # client profile, so it can never create a stray metadata record.
                from common.approval_gate import tenant_client_profile_exists
                if not tenant_client_profile_exists(company_id, client_id):
                    print(f"SECURITY: Client-level VERIFY_MEET_GREET for unknown CLIENT#{client_id} by {user_email}")
                    return error(403, "Forbidden", event)
                # Client-level verification: refuse client metadata owned by another tenant.
                existing_meta = get_item(f"CLIENT#{client_id}", "METADATA") or {}
                meta_company = existing_meta.get('company_id')
                if meta_company and meta_company != company_id:
                    print(f"SECURITY: Cross-tenant client-level VERIFY_MEET_GREET attempt by {user_email} for CLIENT#{client_id}")
                    return error(403, "Forbidden", event)

            booking_written = False
            try:
                # BE-CANCEL-1C-R1 (B): the guarded booking write runs FIRST. If it is
                # rejected (cancellation race, booking deleted), no Meet & Greet metadata
                # has been written.
                if request_id:
                    now = datetime.now(timezone.utc).isoformat()
                    audit_note = {
                        "action": "STATUS_CHANGE",
                        "from": request_item.get('status', 'MEET_GREET_REQUIRED'),
                        "to": "MG_COMPLETED",
                        "timestamp": now,
                        "reason": "M&G Verified",
                        "metadata": {"request_id": request_id, "client_id": client_id}
                    }
                    try:
                        table.update_item(
                            Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                            UpdateExpression="SET #stat = :s, updated_at = :now, audit_log = list_append(if_not_exists(audit_log, :empty_list), :n)",
                            # Must still exist (no stub) and must not have become
                            # CANCELLATION_REQUESTED after it was read.
                            ConditionExpression="attribute_exists(PK) AND (attribute_not_exists(#stat) OR #stat <> :cancel_requested)",
                            ExpressionAttributeNames={"#stat": "status"},
                            ExpressionAttributeValues={
                                ":s": "MG_COMPLETED",
                                ":now": now,
                                ":n": [audit_note],
                                ":empty_list": [],
                                ":cancel_requested": CANCELLATION_REQUESTED_STATUS,
                            }
                        )
                    except Exception as cond_err:
                        if _is_conditional_failure(cond_err):
                            return _cancellation_conflict(event, request_item.get('status'))
                        raise
                    booking_written = True

                # Client metadata: conditioned so a concurrent foreign-tenant owner can't be overwritten.
                table.update_item(
                    Key={'PK': f"CLIENT#{client_id}", 'SK': "METADATA"},
                    UpdateExpression="SET meet_and_greet_completed = :t, entity_type = :et, company_id = :cid",
                    ConditionExpression="attribute_not_exists(company_id) OR company_id = :cid",
                    ExpressionAttributeValues={":t": True, ":et": "CLIENT", ":cid": company_id}
                )

                pet_id = request_item.get('pet_id')
                if pet_id:
                    table.update_item(
                        Key={'PK': f"PET#{pet_id}", 'SK': f"CLIENT#{client_id}"},
                        UpdateExpression="SET meet_and_greet_completed = :t",
                        ExpressionAttributeValues={":t": True}
                    )

                print(f"INFO: [Client:{client_id}] Meet & Greet manually verified by admin.")

                return success({
                    "message": "Meet & Greet status updated successfully",
                    "client_id": client_id,
                    "meet_and_greet_completed": True
                }, event)
            except Exception as db_err:
                print(f"ERROR: [Client:{client_id}] Failed to update M&G status: {db_err}")
                if not booking_written and _is_conditional_failure(db_err):
                    return error(403, "Forbidden", event)
                if booking_written:
                    # Not atomic: the booking advanced but the metadata write failed. The
                    # SET operations are idempotent, so re-running verification repairs it.
                    return internal_error(
                        "Booking was marked Meet & Greet completed, but the Meet & Greet "
                        "metadata update failed. Retry verification.", event)
                return internal_error("Failed to update client metadata", event)
 
        # 1. Get current Request state
        request_item = get_item(f"REQ#{request_id}", f"CLIENT#{client_id}")
        if not request_item:
            print(f"ERROR: Request {request_id} (Client {client_id}) not found.")
            return not_found(f"Request {request_id} not found", event)

        # Release 11E: Post-read tenant ownership validation
        from common.auth import validate_tenant_ownership, get_claims as _get_claims
        try:
            validate_tenant_ownership(request_item, event)
        except PermissionError:
            _claims = _get_claims(event)
            print(f"SECURITY: Cross-tenant access attempt by {_claims.get('email')} for REQ#{request_id}")
            from common.response import error as _error
            return _error(403, "Forbidden", event)
 
        current_status = request_item.get('status') or 'PENDING_REVIEW'
        workflow_type = determine_workflow_type(request_item)
        print(f"INFO: [Req:{request_id}] Workflow: {workflow_type.value}, Transition: {current_status} -> {new_status}")

        # BE-CANCEL-1C: no role may enter CANCELLATION_REQUESTED / CANCELLATION_DENIED or
        # leave CANCELLATION_REQUESTED through /admin/review (checked after the existing
        # RBAC and tenant checks, before any write).
        if _cancellation_guard_violation(current_status, new_status):
            print(f"REJECTED: [Req:{request_id}] Review cannot change cancellation state "
                  f"({current_status} -> {new_status})")
            return _cancellation_conflict(event, current_status)
        
        # 2. Validate transition
        if not is_valid_transition('REQUEST', current_status, new_status):
            print(f"REJECTED: Invalid transition from {current_status} to {new_status}")
            return bad_request(f"Invalid transition from {current_status} to {new_status}", event)
 
        # 3. R1 approval gate: every NEW approval (including restoring a cancelled
        #    booking to APPROVED) needs tenant-tagged client Meet & Greet evidence, the
        #    accepted current quote revision (> $0) and payment readiness. No status-
        #    based or pet-flag bypass. Runs before any write, notification, job,
        #    cascade or calendar call. Reverts from an already-approved working state
        #    (e.g. ASSIGNED -> APPROVED) are not new approvals.
        from common.approval_gate import requires_approval_gate, evaluate_approval
        if requires_approval_gate(current_status, new_status):
            from common.auth import get_current_company_id
            try:
                gate_company_id = get_current_company_id(event)
            except PermissionError:
                return error(403, "Forbidden", event)
            decision = evaluate_approval(request_item, gate_company_id, workflow_type.value)
            if not decision.ok:
                print(f"REJECTED: [Req:{request_id}] Approval blocked: {decision.code} ({decision.reason})")
                from common.response import format_response
                return format_response(409, {
                    "error": decision.message,
                    "code": decision.code,
                    "current_status": current_status,
                }, event)

        if new_status == 'ASSIGNED':
            # Ensure a worker is assigned
            has_worker = request_item.get('worker_id') or body.get('worker_id')
            if not has_worker:
                return bad_request(
                    "Cannot move to Assigned status without a selected team member.",
                    event
                )

        # 4. Perform update
        now = datetime.now(timezone.utc).isoformat()
        audit_note = {
            "action": "STATUS_CHANGE",
            "from": current_status,
            "to": new_status,
            "timestamp": now,
            "reason": body.get('reason', 'Admin review'),
            "updated_by": updated_by,
            "metadata": {
                "request_id": request_id,
                "client_id": client_id
            }
        }
        
        # Prepare Update Expression
        update_expr = "SET #stat = :s, updated_at = :now, updated_by = :ub, audit_log = list_append(if_not_exists(audit_log, :empty_list), :n)"
        expr_attr_names = {"#stat": "status"}
        expr_attr_vals = {
            ":s": new_status,
            ":now": now,
            ":ub": updated_by,
            ":n": [audit_note],
            ":empty_list": []
        }

        # SPECIAL CASE: Rollback ASSIGNED -> APPROVED clears worker_id
        if current_status == 'ASSIGNED' and new_status == 'APPROVED':
            update_expr += " REMOVE worker_id"
        
        # SPECIAL CASE: Transition to ASSIGNED from body worker_id
        if new_status == 'ASSIGNED' and body.get('worker_id'):
            update_expr += ", worker_id = :w"
            expr_attr_vals[":w"] = body.get('worker_id')

        # Release 8V: Completion metadata + optional visit notes
        if new_status == 'COMPLETED':
            visit_notes = (body.get('visit_notes') or '').strip()
            if len(visit_notes) > 500:
                return bad_request("Visit notes must not exceed 500 characters.", event)
            
            update_expr += ", completed_at = :cat, completed_by = :cby"
            expr_attr_vals[":cat"] = now
            expr_attr_vals[":cby"] = updated_by
            
            if visit_notes:
                update_expr += ", visit_notes = :vn"
                expr_attr_vals[":vn"] = visit_notes

        # B2 cascade safeguards: a direct cancellation or Back to Approved changes the booking
        # and its eligible visits in ONE transaction, refused before any write when a visit is
        # in progress or unverifiable, or the booking or a visit changed (common.booking_transition).
        from common import booking_transition as bt
        transition = bt.transition_kind(current_status, new_status)
        direct_cancellation_id = None
        def _repeat_cancel_response():
            # A repeat never writes, audits or cancels again. It re-checks the idempotent calendar
            # cleanup and the claim-keyed notice, so an interrupted follow-up completes without
            # another business cancellation.
            repeat_warnings = bt.recover_direct_cancellation(
                table, request_item, request_id, client_id,
                notify_event if workflow_type == WorkflowType.VISIT_BOOKING else None)
            if repeat_warnings is None:
                return _transition_conflict(event, bt.CODE_STATE_CHANGED, current_status)
            return success({"message": "This booking is already cancelled. Follow-ups were re-checked.",
                            "idempotent_replay": True, "new_status": "CANCELLED",
                            "warnings": repeat_warnings}, event)

        if str(current_status).upper() == 'CANCELLED' and str(new_status).upper() == 'CANCELLED':
            return _repeat_cancel_response()
        if str(current_status).upper() == 'APPROVED' and str(new_status).upper() == 'APPROVED':
            # A repeated Approve / Back to Approved writes nothing: no default visit cascade (which
            # would reset in-progress visits and resurrect cancelled ones), no second customer
            # approval email and no second job-creation call.
            return _transition_conflict(event, bt.CODE_ALREADY_APPROVED, current_status)
        if transition:
            try:
                tx_items, tx_plan, direct_cancellation_id = bt.prepare(
                    table, request_item, request_id, client_id, transition, new_status,
                    updated_by, now, audit_note)
            except bt.TransitionRefused as refused:
                if refused.code == bt.CODE_ALREADY_CANCELLED:
                    return _repeat_cancel_response()    # a stale read hid an already-applied cancel
                if refused.code == bt.CODE_CANCELLATION_PENDING:
                    # BE-CANCEL-1C: a cancellation request that landed first keeps its own contract.
                    return _cancellation_conflict(event, CANCELLATION_REQUESTED_STATUS)
                print(f"REJECTED: [Req:{request_id}] {transition} refused: {refused.code}")
                return _transition_conflict(event, refused.code, current_status)
            refused_code = bt.commit_transition(table, tx_items)
            if refused_code:
                # BE-CANCEL-1C: a cancellation request that landed first keeps its own contract.
                try:
                    latest = table.get_item(Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                                            ConsistentRead=True).get('Item') or {}
                except Exception:
                    latest = {}
                if str(latest.get('status') or '').upper() == CANCELLATION_REQUESTED_STATUS:
                    return _cancellation_conflict(event, CANCELLATION_REQUESTED_STATUS)
                return _transition_conflict(event, refused_code, current_status)
            # From here the booking is the committed snapshot (a reset has no staff identity left).
            request_item = bt.committed_parent(tx_plan)

        # BE-CANCEL-1C: the write is conditioned on the booking not having become
        # CANCELLATION_REQUESTED after it was read, so review cannot race the
        # cancellation workflow.
        expr_attr_vals[":cancel_requested"] = CANCELLATION_REQUESTED_STATUS
        try:
            try:
                if not transition:   # a booking transition above already committed the write
                    table.update_item(
                        Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                        UpdateExpression=update_expr,
                        ConditionExpression="attribute_not_exists(#stat) OR #stat <> :cancel_requested",
                        ExpressionAttributeNames=expr_attr_names,
                        ExpressionAttributeValues=expr_attr_vals
                    )
            except Exception as cond_err:
                if _is_conditional_failure(cond_err):
                    print(f"REJECTED: [Req:{request_id}] Booking entered CANCELLATION_REQUESTED during review")
                    return _cancellation_conflict(event, CANCELLATION_REQUESTED_STATUS)
                raise
            
            # Audit log
            log_action(
                event, 
                f"REVIEW_{new_status}", 
                f"REQ#{request_id}", 
                f"CLIENT#{client_id}", 
                previous_status=current_status, 
                new_status=new_status,
                metadata={"client_name": request_item.get('client_name'), "pet_names": request_item.get('pet_names'), "workflow_type": workflow_type.value}
            )
            
            # 4b. Trigger modular notifications
            if transition == bt.CANCEL:
                # After the commit: calendar cleanup with the cancellation decision's rules and
                # one notice per recipient for this direct cancellation.
                cancel_warnings = bt.direct_cancel_followups(
                    request_item, request_id, client_id, direct_cancellation_id,
                    notify_event if workflow_type == WorkflowType.VISIT_BOOKING else None,
                    plan=tx_plan)
                cancel_calendar_failed = any(w.get('type') == 'GOOGLE_CALENDAR' for w in cancel_warnings)
                cancel_calendar_result = {
                    "status": "calendar_failed" if cancel_calendar_failed else "calendar_deleted",
                    "message": ("Some calendar events were kept or could not be removed."
                                if cancel_calendar_failed else "Calendar cleanup completed.")}
                notif_result = {"success": not cancel_warnings,
                                "message": ("Cancellation follow-ups completed." if not cancel_warnings
                                            else "Cancelled; some follow-ups did not complete."),
                                "warnings": cancel_warnings}
            elif transition == bt.RESET:
                # A reset is not a new approval: no customer approval email, no job-creation call.
                notif_result = {"success": True, "message": "No notification needed."}
            else:
                notif_result = handle_notifications(workflow_type, current_status, new_status, request_item, body)
            
            # Release 1: Cascade REQ → JOB status change via shared utility.
            # This replaces the previous inline JOB update and ensures ALL transitions
            # cascade consistently (including CANCELLED, ARCHIVED, DELETED, rollback).
            # Cascade is one-directional (REQ → JOB only) to prevent loops.
            from common.cascade import cascade_status_to_job
            remove_worker_on_cascade = (current_status == 'ASSIGNED' and new_status == 'APPROVED')
            if not transition:   # transitions wrote their visits atomically above
                cascade_status_to_job(
                    request_item,
                    new_status,
                    updated_by=updated_by,
                    remove_worker=remove_worker_on_cascade
                )

            # 5. Trigger Job Creation Lambda if APPROVED
            # --- GOOGLE CALENDAR SYNC LOGIC ---
            calendar_result = None
            
            # Merge body updates into request_item for sync logic (e.g. worker_id, schedule changes)
            sync_data = {**request_item, **body}
            
            if new_status in ['APPROVED', 'ASSIGNED', 'BOOKED', 'SCHEDULED']:
                try:
                    existing_event_id = request_item.get('google_event_id')
                    assigned_worker = sync_data.get('worker_id')
                    
                    is_multi_day_req = False
                    if request_item.get('end_date') and request_item.get('start_date') != request_item.get('end_date'):
                        is_multi_day_req = True
                    if request_item.get('job_ids'):
                        is_multi_day_req = True
                    if request_item.get('service_type') == 'CHECK_IN':
                        is_multi_day_req = True
                    if request_item.get('canonical_schedule_mode') == 'fixed':
                        is_multi_day_req = True
                        
                    if not is_multi_day_req:
                        print(f"INFO: [Req:{request_id}] Attempting Google Calendar sync (Status: {new_status})")
                        if not request_item.get('company_id'):
                            raise ValueError('MISSING_CALENDAR_TENANT_CONTEXT')
                        calendar_result = sync_calendar_event(
                            {**sync_data, 'company_id': request_item['company_id']},
                            google_event_id=existing_event_id, assigned_worker=assigned_worker)
                        
                        if calendar_result.get('event_id') and calendar_result.get('event_id') != existing_event_id:
                            # Persist the event ID back to the Request record
                            table.update_item(
                                Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                                UpdateExpression="SET google_event_id = :gid",
                                ExpressionAttributeValues={":gid": calendar_result['event_id']}
                            )
                            print(f"INFO: [Req:{request_id}] Persisted new google_event_id: {calendar_result['event_id']}")
                        
                        # Update Job record if it exists
                        job_id = request_item.get('job_id')
                        if job_id and calendar_result.get('event_id'):
                            table.update_item(
                                Key={'PK': f"JOB#{job_id}", 'SK': f"REQ#{request_id}"},
                                UpdateExpression="SET google_event_id = :gid",
                                ExpressionAttributeValues={":gid": calendar_result['event_id']}
                            )
                    else:
                        print(f"INFO: [Req:{request_id}] Suppressing parent REQ Google Calendar sync for multi-day request.")
                        calendar_result = {"status": "skipped", "message": "Child jobs sync their own calendar events."}
                except Exception as sync_err:
                    print(f"WARNING: [Req:{request_id}] Google Calendar sync failed: {sync_err}")
                    calendar_result = {"status": "calendar_failed", "message": str(sync_err)}

            elif transition == bt.CANCEL:
                calendar_result = cancel_calendar_result
            elif new_status in ['CANCELLED', 'ARCHIVED', 'DELETED']:
                is_multi_day_req = False
                if request_item.get('end_date') and request_item.get('start_date') != request_item.get('end_date'):
                    is_multi_day_req = True
                if request_item.get('job_ids'):
                    is_multi_day_req = True

                if not is_multi_day_req:
                    existing_event_id = request_item.get('google_event_id')
                    if existing_event_id:
                        try:
                            if not request_item.get('company_id'):
                                raise ValueError('MISSING_CALENDAR_TENANT_CONTEXT')
                            success_delete = delete_event(
                                existing_event_id, request_id, company_id=request_item['company_id'])
                            if success_delete:
                                calendar_result = {"status": "calendar_deleted", "message": "Calendar event deleted."}
                                table.update_item(
                                    Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                                    UpdateExpression="REMOVE google_event_id"
                                )
                            else:
                                calendar_result = {"status": "calendar_failed", "message": "Failed to delete calendar event."}
                        except Exception as del_err:
                            print(f"WARNING: [Req:{request_id}] Calendar delete failed: {del_err}")
                            calendar_result = {"status": "calendar_failed", "message": str(del_err)}
                else:
                    if request_item.get('job_ids'):
                        deleted_count = 0
                        failed_count = 0
                        for jid in request_item.get('job_ids'):
                            job_item = get_item(f"JOB#{jid}", f"REQ#{request_id}")
                            if job_item and job_item.get('google_event_id'):
                                try:
                                    if (not request_item.get('company_id') or
                                            job_item.get('company_id') != request_item['company_id']):
                                        raise ValueError('INVALID_CALENDAR_TENANT_CONTEXT')
                                    if not delete_event(job_item['google_event_id'], request_id,
                                                        company_id=job_item['company_id']):
                                        raise ValueError('CALENDAR_DELETE_FAILED')
                                    table.update_item(
                                        Key={'PK': f"JOB#{jid}", 'SK': f"REQ#{request_id}"},
                                        UpdateExpression="REMOVE google_event_id"
                                    )
                                    deleted_count += 1
                                except Exception as del_err:
                                    failed_count += 1
                                    print(f"WARNING: [Job:{jid}] Calendar delete failed: {del_err}")
                        calendar_result = {"status": "calendar_failed" if failed_count else "calendar_deleted", "message": f"Deleted {deleted_count} child calendar events; {failed_count} failed."}

            # --- JOB CREATION LAMBDA TRIGGER ---
            if new_status == 'APPROVED' and transition != bt.RESET:
                try:
                    lambda_client = boto3.client('lambda')
                    job_fn_name = os.environ.get('JOB_FUNCTION_NAME')
                    if job_fn_name:
                        import re
                        owner = request_item.get('company_id')
                        if not isinstance(owner, str) or not re.fullmatch(r'[a-z0-9_]{3,64}', owner):
                            raise ValueError('INVALID_JOB_TENANT_CONTEXT')
                        payload = {
                            "expected_company_id": owner,
                            "request_id": request_id,
                            "client_id": client_id,
                            "google_event_id": calendar_result.get('event_id') if calendar_result else request_item.get('google_event_id')
                        }
                        lambda_client.invoke(
                            FunctionName=job_fn_name,
                            InvocationType='Event', # Async
                            Payload=json.dumps(payload)
                        )
                        print(f"INFO: [Req:{request_id}] Triggered Job creation (Lambda: {job_fn_name})")
                except Exception as invoke_err:
                    print(f"ERROR: [Req:{request_id}] Failed to trigger job creation: {invoke_err}")

            # --- Release 3: CLIENT PROFILE AUTO-CREATION ---
            # When a CUSTOMER_INTAKE request is approved, auto-create or link a Client Management profile.
            # This is fail-safe: if it fails, approval still succeeds.
            # Only runs for CUSTOMER_INTAKE workflow (not VISIT_BOOKING — those clients already have profiles).
            # Idempotency: Skip if request already has a linked_client_profile_id (prevents duplicate
            # processing on Restore to Approved or re-approval scenarios).
            if new_status == 'APPROVED' and workflow_type == WorkflowType.CUSTOMER_INTAKE:
                already_linked = request_item.get('linked_client_profile_id')
                if already_linked:
                    print(f"INFO: [Req:{request_id}] Auto-profile skipped — already linked to {already_linked}")
                    profile_result = {"link_status": "ALREADY_LINKED", "message": "Already linked to client profile."}
                else:
                    try:
                        from common.client_profile import auto_create_or_link_client_profile
                        from common.auth import get_current_company_id
                        profile_company_id = request_item.get('company_id') or get_current_company_id(event)
                        profile_result = auto_create_or_link_client_profile(
                            request_item=request_item,
                            request_id=request_id,
                            client_id=client_id,
                            company_id=profile_company_id,
                            updated_by=updated_by
                        )
                        # R1: a profile created FROM this intake keeps the intake's
                        # verified, tenant-tagged Meet & Greet (no repeat verification).
                        # Email-matched existing profiles are never given it.
                        if profile_result.get('action') == 'created':
                            from common.client_profile import carry_verified_meet_greet_to_new_profile
                            carry = carry_verified_meet_greet_to_new_profile(
                                request_item=request_item,
                                request_id=request_id,
                                source_client_id=client_id,
                                profile_id=profile_result.get('client_profile_id'),
                                company_id=profile_company_id,
                                updated_by=updated_by,
                            )
                            profile_result['meet_greet_carried'] = carry.get('carried') is True
                    except Exception as profile_err:
                        # FAIL-SAFE: Log but do not block approval
                        print(f"WARNING: [Req:{request_id}] Client profile automation failed: {profile_err}")
                        try:
                            table.update_item(
                                Key={'PK': f"REQ#{request_id}", 'SK': f"CLIENT#{client_id}"},
                                UpdateExpression="SET client_profile_link_status = :s",
                                ExpressionAttributeValues={":s": "FAILED"}
                            )
                        except:
                            pass  # Even this failure shouldn't block
                        profile_result = {"link_status": "FAILED", "message": str(profile_err)}

            # Prepare final message
            final_msg = f"Request {new_status}."
            if calendar_result and calendar_result.get('message'):
                final_msg += f" {calendar_result['message']}"
            
            if notif_result and notif_result.get('message'):
                # Append notification status if it's informative
                if "logged" in notif_result['message'].lower() or "sent" in notif_result['message'].lower():
                    final_msg += f" ({notif_result['message']})"
            
            # Release 3: Include client profile automation result in response
            if new_status == 'APPROVED' and workflow_type == WorkflowType.CUSTOMER_INTAKE:
                try:
                    if profile_result and profile_result.get('message'):
                        final_msg += f" Client profile: {profile_result['message']}"
                except NameError:
                    pass  # profile_result not defined if workflow wasn't CUSTOMER_INTAKE

            return success({
                "message": final_msg,
                "request_id": request_id,
                "status": new_status,
                "calendar_result": calendar_result,
                "notification_result": notif_result
            }, event)

        except Exception as db_err:
            print(f"ERROR: [Req:{request_id}] DB update failed: {db_err}")
            return internal_error("Failed to update status in database", event)
            
    except Exception as e:
        print(f"Unhandled error: {e}")
        return internal_error(str(e), event)
