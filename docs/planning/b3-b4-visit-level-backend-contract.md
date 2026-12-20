# B3/B4 Visit-Level Backend Contract (proposal)

**Status:** proposal for review, 2026-12-20. Documentation only: no source, API, IAM or Terraform change.
**Depends on:** PR #106 (B2 visit execution and the `common/visit_links.py` contract) and PR #112 (cascade safeguards).
**Audience:** Kiro (backend), Antigravity (web/mobile, building against mocked data), Matthew (decisions in §9).

---

## 1. What exists today (verified in source)

| Item | Current state | Source |
|---|---|---|
| Table | One table, `PK`/`SK`. Booking `REQ#<request_id>` / `CLIENT#<client_id>`; visit `JOB#<job_id>` / `REQ#<request_id>` | `modules/data/main.tf`, `handlers/job_handler.py` |
| GSIs (projection ALL) | `StatusIndex` (`status`, `created_at`), `WorkerIndex` (`worker_id`, `assigned_at`), `ClientPetIndex` (`client_id`, `pet_id`) | `modules/data/main.tf` |
| Visit records in `StatusIndex` | Yes. Job creation writes `status` and `created_at` on every visit, so visits are already indexed. The list API filters them out (`PK contains REQ#`). | `job_handler.py`, `admin_handler.py` list query |
| Visit records in `WorkerIndex` | Only after assignment: `assignment_handler` writes `worker_id` and `assigned_at`. A Back to Approved (PR #112) removes both, so the visit leaves the staff index. | `assignment_handler.py` |
| Admin list API | `GET /admin/requests?status=<S>` queries `StatusIndex` for bookings only. `status=ALL` is a filtered table **scan** (Limit 1000, up to 16 reads, `read_confidential_page`) that returns bookings only. | `admin_handler.py` |
| Booking detail | `GET /admin/requests/{id}?clientId=` returns the booking plus `job_completion_summary` (`_build_job_occurrence_summary`, one read per visit). B2 adds per-visit execution state. | `admin_handler.py` |
| Client list | `GET /client/requests` is a filtered **scan** on `client_email`. | `admin_handler.py` |
| Tenant scoping | `build_tenant_read_filter(company_id, allow_primary_legacy=True)`: exact tag, plus absent tag for the primary tenant only. | `common/tenant_read_scope.py` |

Consequence: the current web and mobile queues list bookings, then hydrate each booking's visits. That is the "download everything, then hydrate" pattern to remove for normal operation.

---

## 2. Proposed contract (application source only, no new infrastructure)

All new endpoints are read-only, `owner`/`admin` unless stated, tenant-scoped with the same filter as today, and paginated with the existing confidential cursor (`read_confidential_page` semantics: the cursor is built only from a returned row).

### 2.1 `GET /admin/visits` (owner/admin visit queue)

Query parameters:

| Param | Values | Default |
|---|---|---|
| `status` | `JOB_CREATED`, `ASSIGNED`, `COMPLETED`, `CANCELLED` (one value; the index hash key) | required |
| `view` | `in_progress` (with `status=ASSIGNED`: started, not completed), `not_started` | none |
| `from`, `to` | business-local dates `YYYY-MM-DD` (filter on the visit date) | none |
| `limit` | 1–100 | 50 |
| `cursor` | opaque string from the previous page | none |

Access path: `StatusIndex` query on `status`, filter `begins_with(PK, 'JOB#')` plus the tenant filter, plus the optional date and execution filters.

Ordering: `StatusIndex` sorts by `created_at` (when the visit was created), not by visit date. The API returns each page sorted by `visit_date`, then `window_start`, then `job_id`. This is **chronological within a page only**; see §5 for the decision on true visit-date ordering across pages.

Response (sanitized example):

```json
{
  "visits": [
    {
      "job_id": "8b1e…",
      "request_id": "req-123",
      "client_id": "client-9",
      "client_name": "Pat Example",
      "pet_names": "Rex",
      "service_type": "WALK_20MIN",
      "visit_date": "2027-01-22",
      "window": {"id": "MIDDAY", "start": "10:30", "end": "15:30"},
      "status": "ASSIGNED",
      "execution": {
        "state": "IN_PROGRESS",
        "started_at": "2027-01-22T15:41:00Z",
        "start_timing": "ON_TIME",
        "completed_at": null,
        "completed_by": null,
        "visit_notes": null
      },
      "staff": {"worker_id": "sam@example.test", "worker_name": "Sam"},
      "parent": {
        "status": "CANCELLATION_REQUESTED",
        "cancellation_pending": true
      }
    }
  ],
  "next_cursor": "eyJQSyI6…",
  "page_size": 50
}
```

`execution.state` is derived, never stored: `NOT_STARTED` | `IN_PROGRESS` | `COMPLETED` | `CANCELLED` (same rules as `common/visit_execution.describe`). "In Progress" is shown without persisting a new status, per the B2 owner decision.

### 2.2 `GET /admin/visits/counts` (dashboard counts)

Returns exact counts for the tenant:

```json
{
  "as_of": "2027-01-22T16:00:00Z",
  "visits": {"not_started": 12, "in_progress": 1, "completed_today": 4, "cancelled_today": 0},
  "bookings": {"pending_review": 3, "cancellation_requested": 1}
}
```

Source-only implementation: one paginated `StatusIndex` query per counted status with `Select=COUNT`. This is exact. Cost grows with the number of records in each status, including completed history, so `completed_today`/`cancelled_today` must use a date filter and are bounded by the same 16-read cap; on reaching the cap the field returns `null` with `"partial": true` rather than a wrong number. See §5 (counter records) if this becomes too slow.

### 2.3 Pending cancellation queue

No new endpoint. `GET /admin/requests?status=CANCELLATION_REQUESTED` already queries `StatusIndex`. Add to each returned booking a compact visit summary (2.5) so the queue shows assigned or in-progress visits without per-booking calls. One booking read plus N visit reads per row, bounded by `limit`.

### 2.4 Staff schedule: `GET /staff/visits`

Staff see only their own visits.
- **Active:** `WorkerIndex` query on `worker_id = <caller email>`, filter tenant and `status IN (ASSIGNED)`, optional `from`/`to`.
- **History:** same index, `status IN (COMPLETED, CANCELLED)`.
- `WorkerIndex` sorts by `assigned_at`, so ordering is per page by visit date (as 2.1).
- A visit whose staff was cleared by Back to Approved leaves this index, which is correct for "active" but means a reset visit's earlier staff does not see it in history. Completed visits keep their staff identity and stay in history.

### 2.5 Booking visit summary (mixed outcomes) and per-visit history

Returned on booking detail and on 2.3 rows:

```json
{
  "visit_summary": {
    "total": 3,
    "not_started": 0, "in_progress": 0, "completed": 1, "cancelled": 2,
    "outcome": "PARTIALLY_COMPLETED_CANCELLED",
    "unverifiable": 0
  },
  "visits": [
    {"job_id": "a1…", "visit_date": "2027-01-20", "status": "COMPLETED",
     "execution": {"state": "COMPLETED", "started_at": "…", "completed_at": "…",
                   "completed_by": "sam@example.test", "visit_notes": "All good."},
     "staff": {"worker_id": "sam@example.test", "worker_name": "Sam"}},
    {"job_id": "a2…", "visit_date": "2027-01-21", "status": "CANCELLED", "execution": {"state": "CANCELLED"},
     "staff": null}
  ],
  "cancellation_history": [
    {"cycle_id": "3f2c…", "requested_at": "…", "decision": "DENY", "decided_at": "…", "decided_by_role": "owner"},
    {"cycle_id": "9a71…", "requested_at": "…", "decision": "APPROVE", "decided_at": "…", "decided_by_role": "owner"},
    {"direct_cancellation_id": "5d0e…", "at": "…", "by_role": "owner", "source": "DIRECT"}
  ]
}
```

- `visits` uses the `common/visit_links.py` contract, so the list matches what the guard, cascade and calendar cleanup act on.
- `outcome` values: `ALL_COMPLETED`, `PARTIALLY_COMPLETED_CANCELLED`, `ALL_CANCELLED`, `ACTIVE`, `NO_VISITS` (legacy parent-only), `UNVERIFIABLE` (a linked visit is missing or has an unresolved tenant).
- **C1 gap:** `cancellation_history` is built from the booking's `audit_log` entries (B1 C1 corrected: the audit log keeps both cycles). The current fields `cancellation_decision*` hold only the latest cycle. No new storage is needed; the API reads the existing audit entries. Staff emails are not exposed to clients.

### 2.6 Customer per-visit history: `GET /client/requests/{id}/visits`

Client sees only their own booking (existing `require_client_booking_access`), with a client projection: `visit_date`, `window`, `status`, `execution.state`, `completed_at`, `visit_notes` (if the product decision in §9 allows), staff first name only. No staff email, no internal ids beyond `job_id`.

The existing `GET /client/requests` stays a scan for the booking list (§5).

---

## 3. Compatibility rules

- **Legacy parent-only bookings** (no `job_ids`/`job_id`): `visits: []`, `outcome: NO_VISITS`; they never appear in `/admin/visits`.
- **Singular legacy `job_id`**: included via `visit_links`.
- **Untagged records**: visible only to the primary tenant (existing filter).
- **Existing customers**: no change to `/client/requests`; the visits endpoint is additive.
- **Current clients** (web #113, mobile builds): all endpoints are additive; nothing existing changes shape.

---

## 4. Acceptance criteria (mock-first for Antigravity)

1. `/admin/visits?status=ASSIGNED&view=in_progress` returns only started, not completed visits of the caller's tenant; a visit of another tenant never appears, even with the same `request_id` value.
2. A completed visit of a partially cancelled booking appears under `status=COMPLETED` with its `completed_at`, `completed_by` and notes, and its parent shows `outcome: PARTIALLY_COMPLETED_CANCELLED`.
3. An assigned visit of a booking in `CANCELLATION_REQUESTED` appears with `parent.cancellation_pending: true`.
4. Pagination: following `next_cursor` until null returns every matching visit exactly once; `limit` is respected; an invalid cursor returns 400; a tampered cursor never reveals another tenant's rows.
5. Within a page, visits are ordered by `visit_date`, then `window.start`, then `job_id`.
6. Staff calling `/staff/visits` see only their own visits; staff calling `/admin/visits` get 403.
7. `/admin/visits/counts` equals the number of rows the queue endpoint returns for the same filters (exact), or returns `null` with `partial: true` at the read cap.
8. A legacy parent-only booking returns `visits: []` and `outcome: NO_VISITS`.
9. `cancellation_history` lists every cycle in order, including a DENY followed by an APPROVE, and direct cancellations.
10. Client visit history never contains staff email, `company_id`, `audit_log` or Stripe fields.

Mock fixtures: Antigravity can build against the JSON examples above. I can add them under `shared/fixtures/` with the backend implementation.

---

## 5. Classification of changes

| # | Category | Change |
|---|---|---|
| 1 | **Application source only** | `/admin/visits`, `/admin/visits/counts` (`Select=COUNT`), `/staff/visits` (WorkerIndex), visit summary and cancellation history on booking detail, client visits endpoint, sanitized projections, shared fixtures and tests. Uses existing GSIs and the existing IAM `Query` grant on `index/*`. |
| 2 | **IAM** | None for the read contract (`dynamodb:Query` on the table and `index/*` is already granted). The only open IAM item is `dynamodb:ConditionCheckItem` for B2 start. |
| 3 | **Terraform / new infrastructure** | Only if true cross-page visit-date ordering or constant-cost counts are required: (a) a new GSI keyed by tenant and visit date (e.g. `TenantVisitDateIndex`: `company_id` + `visit_date#job_id`), which also needs a backfill of an attribute on existing visit records; or (b) counter records maintained transactionally on each status change. A GSI addition is a Terraform change on the live table (online, but separately approved). Not needed for the pilot volume. |
| 4 | **Product decisions** | See §9. |

---

## 6. Accidental completion correction (design only, not implemented)

**Goal:** undo a visit marked completed by mistake, without losing what happened.

- **Endpoint:** `POST /admin/job/correct-completion` with `job_id`, `request_id`, `expected_completed_at` (from the record the owner is looking at) and a required `reason` (1–500 chars).
- **Authorization:** `owner` only (open decision: also `admin`). Tenant validated on both the visit and its booking. Staff cannot call it.
- **Eligibility:** the visit is `COMPLETED` with `completed_at == expected_completed_at`; the booking is not `CANCELLED` or `CANCELLATION_REQUESTED`; the correction is within a window (decision: e.g. 7 days) and the booking has not been paid or invoiced for that visit (W3 payment state must be checked).
- **Write (one transaction):**
  - Visit: status back to the pre-completion status (`ASSIGNED`); move `completed_at`, `completed_by`, `visit_notes` into an append-only `completion_corrections` list entry (with `corrected_at`, `corrected_by`, `reason`); keep `started_at` (the start really happened) unless the decision says otherwise. Conditioned on the observed status, `completed_at`, tenant and staff.
  - Booking: decrement `completed_count` (conditioned on its observed value); if the booking had been rolled up to `COMPLETED`, return it to the status it had before the rollup.
  - An `AUDIT#` record `VISIT_COMPLETION_CORRECTED` with before/after values.
- **External effects:** none automatic. Completion notices already sent are not retracted; the response flags them so the owner can contact the client. The calendar event of a completed visit is kept (it was never deleted).
- **Idempotency:** a repeat with the same `expected_completed_at` finds the visit no longer completed and returns 409 `COMPLETION_ALREADY_CORRECTED`; no second audit.
- **Effort:** about 1–1.5 days with tests; source only (uses UpdateItem and PutItem in a transaction; no ConditionCheck).

---

## 7. Frontend dependencies ready now

- Response shapes in §2 and acceptance criteria in §4 can be mocked immediately.
- Display rules already in source and unchanged: derived "In Progress", business-local windows from `shared/constants/service-types.json`, start refusal codes from B2 (`shared/fixtures/visit-execution-ui-cases.json`).
- New PR #112 codes the UI should map: `BOOKING_VISIT_IN_PROGRESS`, `BOOKING_VISIT_STATE_UNKNOWN`, `BOOKING_TRANSITION_TOO_LARGE`, `BOOKING_STATE_CHANGED`, `BOOKING_CANCELLATION_PENDING`, `BOOKING_ALREADY_CANCELLED`, `BOOKING_ALREADY_APPROVED`, `BOOKING_TRANSITION_FAILED`; plus the B2 codes `CANCELLATION_VISIT_IN_PROGRESS`, `CANCELLATION_VISIT_STATE_UNKNOWN`.

## 8. Effort (backend)

Visit queue, counts, staff schedule, summary/history, client visits, fixtures and tests: about 3–4 days, source only, after #106/#112.

## 9. Decisions for Matthew

1. Is per-page chronological ordering acceptable for the pilot, or is true cross-page visit-date ordering required (needs a new GSI, Terraform)?
2. Should clients see staff names and completion notes in their visit history?
3. Accidental-completion correction: owner only, or owner and admin? Correction window? Keep `started_at`?
4. Should Back to Approved through review continue to send no customer email (current #112 behaviour) for all workflow types?
