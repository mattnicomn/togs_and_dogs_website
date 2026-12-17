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
from common.status import JOB_TRANSITIONS
from common.tenant_read_scope import effective_record_company, record_belongs_to_company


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


def _guarded_cancellation_write(job_id, job_record, request_item, request_id, job_status, owner,
                                now, updated_by, remove_worker):
    """B1B (require_existing mode, used only by cancellation): change one existing JOB only
    when it verifiably belongs to the parent's tenant and the documented JOB lifecycle allows
    the transition. Returns 'written', 'unchanged', 'tenant_mismatch' or 'ineligible';
    raises on a write failure (including a failed condition).

    * Ownership: the JOB's verifiable owner (exact tag, or absent tag = primary tenant) must
      equal the parent's; NULL/empty/malformed tags and other tenants are never mutated.
    * Completed history (status COMPLETED or completed_at populated) is never written.
    * A JOB already in the target status is left unchanged (no redundant write).
    * Otherwise the observed status must be a string whose JOB_TRANSITIONS entry allows the
      target status; missing, empty, unknown and ineligible statuses are left unchanged.
    * The write is conditioned on the record still existing with the observed status, no
      completed_at, and the same ownership tag, so a concurrent change is never overwritten.
    """
    if not record_belongs_to_company(job_record, owner):
        print(f"WARNING: [Cascade] JOB#{job_id} is not owned by the booking's tenant; not written")
        return 'tenant_mismatch'
    observed = job_record.get('status')
    if observed == 'COMPLETED' or job_record.get('completed_at'):
        print(f"INFO: [Cascade] Preserving completed JOB#{job_id}")
        return 'unchanged'
    if observed == job_status:
        return 'unchanged'
    if not isinstance(observed, str) or job_status not in JOB_TRANSITIONS.get(observed, []):
        print(f"WARNING: [Cascade] JOB#{job_id} status is not eligible for {job_status}; not written")
        return 'ineligible'

    names = {"#stat": "status", "#cat": "completed_at", "#cid": "company_id"}
    values = {":s": job_status, ":obs": observed, ":now": now, ":ub": updated_by,
              ":nul": "NULL", ":blank": ""}
    condition = ("attribute_exists(PK) AND #stat = :obs AND "
                 "(attribute_not_exists(#cat) OR attribute_type(#cat, :nul) OR #cat = :blank)")
    if 'company_id' in job_record:
        condition += " AND #cid = :cid"
        values[":cid"] = job_record['company_id']
    else:
        condition += " AND attribute_not_exists(#cid)"
    update_expr = "SET #stat = :s, updated_at = :now, updated_by = :ub"
    if 'is_test_booking' in request_item:
        update_expr += ", is_test_booking = :itb"
        values[":itb"] = request_item['is_test_booking']
    if remove_worker:
        update_expr += " REMOVE worker_id, worker_name"
    table.update_item(
        Key={'PK': f"JOB#{job_id}", 'SK': f"REQ#{request_id}"},
        UpdateExpression=update_expr,
        ConditionExpression=condition,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )
    print(f"INFO: [Cascade] JOB#{job_id} updated (status={job_status})")
    return 'written'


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
            after it was read is not overwritten. B1B: in this mode every JOB goes through
            ``_guarded_cancellation_write`` (tenant ownership, completed history, documented
            JOB_TRANSITIONS eligibility, conditional write); other-tenant and ineligible JOB
            ids are reported in ``tenant_mismatch_job_ids`` / ``ineligible_job_ids``. Missing JOB ids are reported in
            ``missing_job_ids``. Default False keeps the legacy behaviour for other callers.

    Returns:
        dict: {"success": bool, "message": str} (+ "missing_job_ids" when require_existing)
    """
    if require_existing:
        # B2: the cancellation path uses the shared linked-visit contract (job_ids plus a
        # distinct legacy job_id, de-duplicated), the same set its guard and calendar cleanup
        # use. Unverifiable links write nothing.
        from common.visit_links import resolve_linked_visit_ids
        job_ids = resolve_linked_visit_ids(request_item)
        if job_ids is None:
            print("WARNING: [Cascade] linked visit ids are unverifiable; nothing written")
            return {"success": False, "message": "Cascade: linked visit ids are unverifiable; nothing written.",
                    "missing_job_ids": [], "tenant_mismatch_job_ids": [], "ineligible_job_ids": [],
                    "malformed_links": True}   # no failed_count: the caller reports JOB_CASCADE_FAILED
    else:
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
    tenant_mismatch_job_ids = []
    ineligible_job_ids = []
    # B1B: the tenant that owns the parent booking (absent tag = primary tenant).
    owner = effective_record_company(request_item) if require_existing else None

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
            if require_existing:
                outcome = _guarded_cancellation_write(job_id, job_record, request_item, request_id,
                                                      job_status, owner, now, updated_by, remove_worker)
                if outcome == 'tenant_mismatch':
                    tenant_mismatch_job_ids.append(job_id)
                elif outcome == 'ineligible':
                    ineligible_job_ids.append(job_id)
                else:
                    success_count += 1
                continue
            current_job_status = job_record.get('status', 'JOB_CREATED') if job_record else 'JOB_CREATED'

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

            table.update_item(
                Key={'PK': f"JOB#{job_id}", 'SK': f"REQ#{request_id}"},
                UpdateExpression=update_expr,
                **(dict(ExpressionAttributeNames=expr_attr_names) if expr_attr_names else {}),
                ExpressionAttributeValues=expr_attr_vals,
            )

            print(f"INFO: [Cascade] JOB#{job_id} updated (status={current_job_status if current_job_status == 'COMPLETED' else job_status})")
            success_count += 1

        except Exception as e:
            # Fail-safe: log but do not block the parent operation
            print(f"WARNING: [Cascade] Failed to update JOB#{job_id} for REQ#{request_id}: {e}")
            fail_count += 1
            
    if require_existing:
        result = {"success": (fail_count == 0 and not missing_job_ids
                              and not tenant_mismatch_job_ids and not ineligible_job_ids),
                  "message": (f"Cascade: {success_count} succeeded, {fail_count} failed, "
                              f"{len(missing_job_ids)} missing (not created), "
                              f"{len(tenant_mismatch_job_ids)} other-tenant, "
                              f"{len(ineligible_job_ids)} not eligible (left unchanged)."),
                  "missing_job_ids": missing_job_ids,
                  "tenant_mismatch_job_ids": tenant_mismatch_job_ids,
                  "ineligible_job_ids": ineligible_job_ids,
                  "failed_count": fail_count}
        return result
    if fail_count > 0:
        return {"success": False, "message": f"Cascade partially failed: {success_count} succeeded, {fail_count} failed."}
    return {"success": True, "message": f"Cascaded to {success_count} JOB(s)."}

