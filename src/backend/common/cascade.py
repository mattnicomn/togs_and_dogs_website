"""
Release 1: REQ → JOB Cascade Utility

This module provides one-directional cascade from parent REQ records to linked JOB records.
All lifecycle transitions on a REQ record should cascade to the linked JOB record to prevent
orphaned or inconsistent JOB states.

Design decisions:
- Cascade flows REQ → JOB ONLY. No reverse cascade (JOB → REQ) to prevent loops.
- If no linked job_id exists on the request, cascade is a no-op.
- Failures are logged but do not block the parent operation (fail-safe).

Future enhancement: Track previous_status on the REQ record so recovery can restore
to the exact prior workflow state instead of always defaulting to APPROVED/PENDING_REVIEW.
"""

from datetime import datetime, timezone
from common.db import table


# Maps REQ statuses to their JOB equivalents.
# JOB records use a simpler status set than REQ records.
REQ_TO_JOB_STATUS_MAP = {
    'APPROVED': 'JOB_CREATED',
    'BOOKED': 'JOB_CREATED',
    'ASSIGNED': 'ASSIGNED',
    'COMPLETED': 'COMPLETED',
    'CANCELLED': 'CANCELLED',
    'CANCELLATION_REQUESTED': 'CANCELLED',
    'CANCELLATION_DENIED': 'ASSIGNED',  # Deny cancel = stay assigned
    'ARCHIVED': 'ARCHIVED',
    'DELETED': 'DELETED',
    'PENDING_REVIEW': 'JOB_CREATED',  # Recovery/reopen resets job
}


def cascade_status_to_job(request_item, new_req_status, updated_by='system', remove_worker=False,
                          require_existing=False):
    """
    Cascades a status change from a parent REQ record to its linked JOB record(s).

    Args:
        request_item: The REQ record dict (must contain 'job_ids' or 'job_id', and 'request_id').
        new_req_status: The new status being applied to the REQ record.
        updated_by: Who triggered the change (for audit trail).
        remove_worker: If True, removes worker_id from the JOB record (used on rollback).
        require_existing: BE-CANCEL-1A opt-in guard. When True, a referenced JOB that does
            not exist is never written (UpdateItem would otherwise create a stub JOB), every
            write is conditioned on the JOB still existing, and a JOB that became COMPLETED
            after it was read is not overwritten. B1B: in this mode a JOB with a populated
            ``completed_at`` is treated as COMPLETED (preserved), and the conditional write
            also refuses a JOB whose ``completed_at`` became populated after the read. Missing JOB ids are reported in
            ``missing_job_ids``. Default False keeps the legacy behaviour for other callers.

    Returns:
        dict: {"success": bool, "message": str} (+ "missing_job_ids" when require_existing)
    """
    job_ids = request_item.get('job_ids') or []
    if not job_ids and request_item.get('job_id'):
        job_ids = [request_item.get('job_id')]
        
    request_id = request_item.get('request_id')

    if not job_ids or not request_id:
        # No linked job — cascade is a no-op
        return {"success": True, "message": "No linked jobs to cascade to."}

    # Resolve the JOB-equivalent status
    job_status = REQ_TO_JOB_STATUS_MAP.get(new_req_status, new_req_status)

    now = datetime.now(timezone.utc).isoformat()
    
    success_count = 0
    fail_count = 0
    missing_job_ids = []

    for job_id in job_ids:
        try:
            # Query child job to check status
            resp = table.get_item(Key={'PK': f"JOB#{job_id}", 'SK': f"REQ#{request_id}"})
            job_record = resp.get('Item')
            if require_existing and not job_record:
                # Never create a stub JOB for a dangling job_ids reference.
                print(f"WARNING: [Cascade] JOB#{job_id} referenced by REQ#{request_id} does not exist; not written")
                missing_job_ids.append(job_id)
                continue
            current_job_status = job_record.get('status', 'JOB_CREATED') if job_record else 'JOB_CREATED'
            # B1B (require_existing / cancellation only): a visit with completed_at is
            # completed history even if its status is inconsistent; never overwrite it.
            if require_existing and job_record and job_record.get('completed_at'):
                current_job_status = 'COMPLETED'

            # Build update expression
            expr_attr_names = {}
            expr_attr_vals = {
                ":now": now,
                ":ub": updated_by,
            }

            if current_job_status == 'COMPLETED':
                update_expr = "SET updated_at = :now, updated_by = :ub"
                print(f"INFO: [Cascade] Preserving COMPLETED status for JOB#{job_id}")
            else:
                update_expr = "SET #stat = :s, updated_at = :now, updated_by = :ub"
                expr_attr_names["#stat"] = "status"
                expr_attr_vals[":s"] = job_status

            # Handle is_test_booking cascade
            if 'is_test_booking' in request_item:
                update_expr += ", is_test_booking = :itb"
                expr_attr_vals[":itb"] = request_item['is_test_booking']

            # Remove worker_id on rollback (e.g., ASSIGNED → APPROVED)
            if remove_worker and current_job_status != 'COMPLETED':
                update_expr += " REMOVE worker_id, worker_name"

            guard = {}
            if require_existing:
                # The JOB must still exist (no stub creation if it was deleted after the
                # read) and, when we are changing status, must not have become COMPLETED.
                condition = "attribute_exists(PK)"
                if current_job_status != 'COMPLETED':
                    # B1B: also refuse if completed_at became populated after the read.
                    condition += (" AND (attribute_not_exists(#stat) OR #stat <> :completed)"
                                  " AND (attribute_not_exists(#cat) OR attribute_type(#cat, :nul)"
                                  " OR #cat = :blank)")
                    expr_attr_vals[":completed"] = 'COMPLETED'
                    expr_attr_vals[":nul"] = 'NULL'
                    expr_attr_vals[":blank"] = ''
                    expr_attr_names["#cat"] = "completed_at"
                guard = {"ConditionExpression": condition}

            table.update_item(
                Key={'PK': f"JOB#{job_id}", 'SK': f"REQ#{request_id}"},
                UpdateExpression=update_expr,
                **(dict(ExpressionAttributeNames=expr_attr_names) if expr_attr_names else {}),
                ExpressionAttributeValues=expr_attr_vals,
                **guard
            )

            print(f"INFO: [Cascade] JOB#{job_id} updated (status={current_job_status if current_job_status == 'COMPLETED' else job_status})")
            success_count += 1

        except Exception as e:
            # Fail-safe: log but do not block the parent operation
            print(f"WARNING: [Cascade] Failed to update JOB#{job_id} for REQ#{request_id}: {e}")
            fail_count += 1
            
    if require_existing:
        result = {"success": fail_count == 0 and not missing_job_ids,
                  "message": (f"Cascade: {success_count} succeeded, {fail_count} failed, "
                              f"{len(missing_job_ids)} missing (not created)."),
                  "missing_job_ids": missing_job_ids,
                  "failed_count": fail_count}
        return result
    if fail_count > 0:
        return {"success": False, "message": f"Cascade partially failed: {success_count} succeeded, {fail_count} failed."}
    return {"success": True, "message": f"Cascaded to {success_count} JOB(s)."}

