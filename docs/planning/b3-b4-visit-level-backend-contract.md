# B3/B4 Visit-Level Backend Contract

**Status:** contract revision 4 (2026-12-21: overdue unfinished visits and staff row categories;
revision 3 2026-12-21; revision 2 2026-12-20), updated with Matthew's product directions. The read
contract is implemented in source in the stacked Draft PR `feat/b3-visit-read-contract` (on #112,
which is on #106). Nothing is deployed.
**Mock fixtures:** [`shared/fixtures/b3-visit-reads.json`](../../shared/fixtures/b3-visit-reads.json)
(stable, sanitized; Antigravity can build against them before integration).

---

## 1. Terms (kept distinct everywhere)

| Term | Where it lives | Values |
|---|---|---|
| **Booking status** | `REQ#` record `status` | `PENDING_REVIEW` … `APPROVED`, `ASSIGNED`, `CANCELLATION_REQUESTED`, `CANCELLED`, `COMPLETED` |
| **Visit status** | `JOB#` record `status` | `JOB_CREATED` (legacy synonym `APPROVED`), `ASSIGNED`, `COMPLETED`, `CANCELLED` |
| **Execution state** | derived, never stored | `NOT_STARTED`, `IN_PROGRESS` (started, not completed), `COMPLETED`, `CANCELLED`, `UNKNOWN` |
| **Cancellation decision** | booking `cancellation_*` fields and `audit_log` | client request + owner `APPROVE` / `DENY`, per cycle (`cancellation_request_id`) |
| **Direct cancellation** | review / bulk `CANCELLED` (#112) | one `direct_cancellation_id` per cancellation |
| **Administrative correction** | not implemented (§7) | accidental-completion correction |
| **Follow-up recovery** | `sync_failures` + derived state | calendar cleanup / notification retry after a committed cancellation |

---

## 2. Routing (verified in `modules/api/main.tf`)

API Gateway defines explicit resources. `/admin/visits`, `/admin/visits/counts`, `/staff/visits` and
`/client/requests/{id}/visits` **do not exist**, and adding them is a Terraform change. The
implementation therefore serves the reads as views of routed paths (all integrate with the admin
Lambda):

| Read | Routed request (works without Terraform) | Canonical path (accepted, needs a route) |
|---|---|---|
| Owner/admin visit queue | `GET /admin/requests?view=visits&queue=…` | `GET /admin/visits` |
| Counts | `GET /admin/requests?view=visit_counts` | `GET /admin/visits/counts` |
| Outstanding cancellation requests (one row per decision) | `GET /admin/requests?view=cancellation_requests` | none yet |
| Staff schedule | `GET /admin/requests?view=visits&scope=…` (staff role) | `GET /staff/visits` |
| Booking summary + history + follow-ups | `GET /admin/requests/{requestId}?clientId=` (owner/admin) | same |
| Client visits | `GET /client/requests?view=visits&request_id=` | `GET /client/requests/{id}/visits` |

---

## 3. Queues and ordering

`queue`: `assigned` (not started), `in_progress`, `unassigned`, `completed`, `cancelled`,
`cancellation_pending` (active visits of bookings in `CANCELLATION_REQUESTED`),
`overdue_in_progress` (see below).
Parameters: `from`, `to` (business-local `YYYY-MM-DD`, at most 62 days; defaults: today to today+13,
today−2 to today+13 for `in_progress`, or today−29 to today for completed/cancelled), `limit` 1–100
(default 50), `cursor`.

**Overdue unfinished visits** (revision 4): a visit that was started and not completed, dated
**more than 2 days before today** (any age), is *overdue*. `queue=overdue_in_progress` lists all of
them, oldest first, ignoring `from`/`to` (`from: null`, `to` = today−3). It reads the same status
partitions as `in_progress` under the same work budget, so it is bounded and reports
`complete: false` rather than a partial list. `in_progress` (today−2 onward by default) and
`overdue_in_progress` never overlap and together cover every unfinished started visit.

**Ordering is global within the date range, across pages** (product direction C). No new index:
- Each request reads every visit of the tenant in the queue's visit statuses from `StatusIndex`
  (tenant and `JOB#` filters), keeps the range and execution-state matches, and sorts all of them by
  (visit date, scheduled start instant, job id, request id).
- The cursor holds only the sort key of the last returned row plus a fingerprint of the query
  (tenant, queue or staff identity, range). A tampered or reused cursor returns 400
  `INVALID_CURSOR`; it can only move within the caller's own result.
- **Request-level work budget** (one per HTTP request, shared by every list or count in it):
  at most 30 index query calls, 6,000 items evaluated by those queries (200 per call), 400 GetItem
  calls (row verification and booking hydration), 2,000 matches held in memory. Each status
  partition is read at most once per request, so dashboard counts that share a status (for
  example `assigned`, `in_progress`, `completed` all read `ASSIGNED`) do not repeat it. Every
  response includes `work: {query_calls, items_evaluated, get_items}`.
- If any bound is reached, the response is `complete: false`, `reason` `READ_LIMIT_REACHED` /
  `MATCH_LIMIT_REACHED` / `GET_LIMIT_REACHED`, **no rows** and no cursor; counts are `null`. The
  UI must show "too much data, narrow the range", never a partial list as if complete.
- Worst case per request: list = 30 queries + (page size + distinct parents) GetItems ≤ 30 + 200;
  counts = 30 queries + one strong GetItem per linked visit of each pending request (≤ 400);
  staff schedule = 30 queries + ≤ 200 GetItems; cancellation requests = 30 queries + (page size ×
  (1 + linked visits)) GetItems ≤ 400. Each query reads ≤ 1 MB.
- The cost is the whole status partition, not the date range (`StatusIndex` is keyed by
  `created_at`). History grows `COMPLETED`/`CANCELLED`; when they exceed the bounds those queues
  report incomplete. **Infrastructure dependency** (not implemented): a GSI keyed by tenant + visit
  date (e.g. `company_id` hash, `visit_date#start#job_id` range) with a backfill, which makes cost
  proportional to the range.
- Visits without `status` or `created_at` are not in `StatusIndex` and never appear (legacy data
  limitation; job creation writes both).

**Row verification:** every row a list returns is re-read from the base table with a strongly
consistent GetItem and must still match the list's filter (status, execution state, range) and
tenant; staff rows must still be assigned to the caller. A stale index entry (reassigned,
unassigned, decided, deleted, other tenant) is dropped, so internal notes never reach a previous
worker. Counts are computed from the index and are eventually consistent.

**Consistency:** `StatusIndex` is eventually consistent (`consistency: "EVENTUAL"` in every
response). After a mutation, use the mutation response for the changed row and refetch the list
after about 1–2 seconds. Pagination rules: a visit that leaves the queue between pages (e.g.
completed) disappears; visits that did not change are never skipped or duplicated.

### Visit row (owner/admin)

```json
{
  "job_id": "job-mock-0002", "request_id": "req-mock-0001", "client_id": "client-mock-01",
  "client_name": "Pat Example", "pet_names": "Rex", "service_type": "WALK_20MIN",
  "visit_date": "2027-01-21",
  "window": {"id": "MIDDAY", "kind": "window", "start_at": "2027-01-21T15:30:00Z",
             "end_at": "2027-01-21T20:30:00Z", "known": true},
  "status": "ASSIGNED",
  "execution": {"state": "NOT_STARTED", "started_at": null, "start_timing": null,
                "completed_at": null, "completed_by": null, "has_internal_notes": false,
                "visit_notes": null},
  "staff": {"worker_id": "staff-mock@example.test", "worker_name": "Sam Mock"},
  "parent": {"status": "CANCELLATION_REQUESTED", "cancellation_pending": true, "known": true}
}
```

Page: `{"queue", "from", "to", "consistency", "complete": true, "visits": [...], "next_cursor",
"page_size", "total_in_range"}`. `parent.known: false` means the booking could not be verified.

### Counts

`GET /admin/requests?view=visit_counts&from=&to=` uses the same collector and filters as each queue:

```json
{"counts": {"assigned": {"count": 4, "exact": true},
            "completed": {"count": null, "exact": false, "reason": "READ_LIMIT_REACHED"},
            "overdue_in_progress": {"count": 1, "exact": true},
            "cancellation_requests": {"count": 2, "exact": true},
            "cancellation_pending_visits": {"count": null, "exact": false, "reason": "UNVERIFIABLE_VISIT_LINKS"}}}
```

`in_progress` counts from today−2 unless `from` is given. `overdue_in_progress` is not
date-filtered and matches the `overdue_in_progress` queue.

`cancellation_requests` counts **owner decisions** (bookings in `CANCELLATION_REQUESTED`, not
date-filtered). `cancellation_pending_visits` counts **affected active visits** in the date range.
The `cancellation_pending` visit queue lists the affected visits.

A `null` count is unknown. **Never display it as 0.**

### Staff schedule (staff role only)

`scope`:
- `today`: the business date's visits (assigned or completed); **an overnight visit from yesterday
  that has not started and is still inside its window** (shown until its window end, matching the
  B2 start deadline); and **any started, not completed visit from the last 2 days**, so a visit
  started before midnight stays reachable until completed. Each row carries
  `actions: {can_start, can_complete, start_blocked_reason, start_deadline_at}` from the B2 rules
  (display only; the start and complete endpoints re-check). The `today` response also carries
  `overdue_in_progress: {count, exact}`: the caller's own overdue visits, each re-verified like a
  returned row; `count: null, exact: false, reason` when the budget runs out (never show 0).
- `overdue`: the caller's own started, not completed visits dated more than 2 days ago (any age),
  oldest first (`from: null`, `to` = today−3). Rows carry `actions`, so the visit can still be
  completed.
- `upcoming`: assigned, not started or in progress, tomorrow to +14 days by default. Never
  cancelled or completed rows.
- `history`: completed or cancelled visits whose **visit date or outcome date** is in the range
  (default last 30 days to today). The outcome date is the business date of `completed_at`, or of
  the visit's `updated_at` for a cancellation, so a future-dated visit cancelled today or completed
  early (legacy) is found. Ordered by visit date. Only visits whose `worker_id`
is the caller's email, in the caller's tenant. Rows omit `client_id` and show only the staff
member's own name. A visit reset by Back to Approved no longer carries a worker and leaves the
schedule.

Every staff row carries `category`, so the UI can separate the four kinds of rows:
`TODAY` (dated today, any state), `ONGOING` (earlier day, still active: last night's overnight
visit or a visit started in the last 2 days), `OVERDUE` (started, not completed, older than 2
days), `HISTORY` (completed or cancelled, earlier day), plus `UPCOMING` (future-dated).

### Outstanding cancellation requests (owner/admin)

`GET /admin/requests?view=cancellation_requests&limit=&cursor=` returns **one row per pending
decision** (booking in `CANCELLATION_REQUESTED`), oldest request first, never date-filtered and
never hidden because no active visit remains:

```json
{"complete": true, "total_outstanding": 2, "next_cursor": null, "consistency": "EVENTUAL",
 "requests": [
  {"request_id": "req-mock-0007", "client_name": "Pat Example", "status": "CANCELLATION_REQUESTED",
   "cancellation_request_id": "cyc-mock-7", "requested_at": "2027-01-18T15:00:00Z",
   "visit_summary": {"total": 1, "completed": 1, "outcome": "ALL_COMPLETED", "...": "..."},
   "affected_visits": [], "attention": ["NO_ACTIVE_VISITS_REMAIN"]}]}
```

`attention` values: `NO_ACTIVE_VISITS_REMAIN`, `NO_LINKED_VISITS` (legacy parent-only),
`VISIT_LINKS_UNVERIFIABLE`, `VISIT_IN_PROGRESS`. One request covering several visits is one row
with several `affected_visits`. A request decided since the index entry was written is dropped
after a strongly consistent re-read.

---

## 4. Booking detail extras (owner/admin)

Added to `GET /admin/requests/{id}?clientId=` from strongly consistent reads of the linked visits
(`common/visit_links.py`):

- `visit_summary`: `total`, `not_started`, `in_progress`, `completed`, `cancelled`,
  `unknown_state`, `unverifiable`, `excluded_other_tenant`, `outcome` (`ALL_COMPLETED`,
  `PARTIALLY_COMPLETED_CANCELLED`, `ALL_CANCELLED`, `ACTIVE`, `NO_VISITS`, `UNVERIFIABLE`).
- `visits`: rows as above (no `parent`).
- `cancellation_history` (see §5).
- `follow_ups` (see §6).

The existing detail route still refuses a booking with a visit of another tenant (403, unchanged).

---

## 5. Cancellation history: C1 is NOT closed

`cancellation_history` shows what the booking's `audit_log` contains and labels every relationship:

| Entry | Source | `correlation` |
|---|---|---|
| `REQUEST` | client request audit entry | `UNLINKED`: request entries never stored a cycle id |
| `DECISION` | owner APPROVE/DENY entry | `LINKED` when it stores `cancellation_request_id`, else `UNLINKED` (legacy) |
| `DIRECT_CANCELLATION` | review / bulk `CANCELLED` | `BOOKING_LEVEL_ONLY`: the id is stored on the booking, not in the entry |

`gaps` lists what cannot be established (`REQUEST_ENTRIES_HAVE_NO_CYCLE_ID`,
`LEGACY_DECISION_WITHOUT_CYCLE_ID`, `DIRECT_CANCELLATION_ID_STORED_ON_BOOKING_ONLY`,
`AUDIT_LOG_ABSENT`, `CURRENT_STATE_WITHOUT_HISTORY`); `complete` is true only with no gaps.
Requests are never paired with decisions by guessing. Actors and decision notes are not returned.
**Closing C1 needs a source change** (not done): write the cycle id on request entries and the direct
cancellation id on direct-cancellation entries going forward; historical entries stay ambiguous.

---

## 6. Follow-up recovery (owner-triggered)

`follow_ups`: `recorded_failures` (sanitized codes), `calendar_cleanup_pending`
(true when a cancelled visit still holds an event, or the parent's own event remains with no
completed visit; null when not cancelled), `notification_state`
(`FAILURE_RECORDED` / `NO_FAILURE_RECORDED`), `recovery_available`.

- `sync_failures` are append-only history; a later successful retry does not remove them. The
  pending state is derived from stored event ids; notification delivery after a retry is not
  derivable from the booking (claims live in separate records).
- **Recovery vs new cancellation:** recovery is offered only when the booking status is already
  `CANCELLED`. The UI labels it "Retry calendar and notification follow-ups" and sends the same
  `CANCELLED` action. The backend treats it as a repeat: no booking write, audit entry or new
  cancellation identity. The response is review `200` with `idempotent_replay: true`, or bulk
  `failures[].code = "ALREADY_CANCELLED"` plus any follow-up codes. It is safe to repeat. A new
  business cancellation is only possible from a non-cancelled booking.
- No scheduled worker (direction F).

---

## 7. Client visit history (direction D)

`GET /client/requests?view=visits&request_id=` returns the client's own booking only (resolved
client profile + tenant + client email; anything else is a non-disclosing 404), through a strict
allowlist:

```json
{"request_id": "req-mock-0001", "service_type": "WALK_20MIN", "pet_names": "Rex",
 "booking_status": "CANCELLED",
 "summary": {"total": 2, "not_started": 0, "in_progress": 0, "completed": 1, "cancelled": 1,
             "outcome": "PARTIALLY_COMPLETED_CANCELLED"},
 "visits": [
   {"visit_number": 1, "visit_date": "2027-01-12",
    "window": {"id": "MIDDAY", "start_at": "2027-01-12T15:30:00Z", "end_at": "2027-01-12T20:30:00Z"},
    "service_type": "WALK_20MIN", "outcome": "COMPLETED",
    "completed_at": "2027-01-12T17:00:00Z", "staff_first_name": "Sam"},
   {"visit_number": 2, "visit_date": "2027-01-16", "window": {"id": "MIDDAY", "start_at": "…", "end_at": "…"},
    "service_type": "WALK_20MIN", "outcome": "CANCELLED", "completed_at": null, "staff_first_name": null}
 ]}
```

Never returned: `visit_notes` (internal by default), staff emails or ids, job ids, contact details,
access instructions, audit actors, decision notes, tenant ids. `outcome` values: `SCHEDULED`,
`IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `UNAVAILABLE`.

**Future (not implemented):** an explicit `customer_visit_report` field on the visit, written by
staff through a separate "report to customer" input at completion (max 1,000 chars, plain text,
editable by owner/admin before it is shown), never derived from `visit_notes`.

---

## 8. Back to Approved and repeat APPROVED (directions A, B; implemented in #112)

- A reset clears the booking's and each reset visit's assignment; completed visits keep staff
  history; cancelled visits are untouched; in-progress refuses. No customer approval email and no
  job-creation call. The audit entry is kept.
- A repeat APPROVED on an approved booking is refused (`BOOKING_ALREADY_APPROVED`, review 409;
  bulk per-record) with no write, job, notice, calendar action or audit.

---

## 9. Accidental completion correction (design only, direction E)

- `POST /admin/job/correct-completion` (needs a new API Gateway route, Terraform) with `job_id`,
  `request_id`, `expected_completed_at`, `reason` (required, 1–500 chars).
- **Owner only.** Tenant validated on visit and booking. **24-hour window** from `completed_at`.
- Eligible only if the visit is `COMPLETED` with `completed_at == expected_completed_at`, the booking
  is not `CANCELLED`/`CANCELLATION_REQUESTED`, and no payment or settlement references the visit.
- One transaction (Update operands only): visit back to `ASSIGNED`; `started_at`/`start_timing`
  kept when it was legitimately started; `completed_at`, `completed_by`, `visit_notes` moved into an
  append-only `completion_corrections` entry with `corrected_at`, `corrected_by`, `reason`;
  conditions on observed status, `completed_at`, tenant and staff. Booking `completed_count`
  decremented (conditioned) and a `COMPLETED` rollup returned to its prior status. An audit record
  `VISIT_COMPLETION_CORRECTED`.
- External effects: none automatic; sent completion notices are not retracted (the response flags
  them); calendar events are unchanged.
- Repeat returns 409 `COMPLETION_ALREADY_CORRECTED` with no second audit.

---

## 10. Classification

| Category | Items |
|---|---|
| Application source only (implemented, stacked PR) | queues, counts, staff schedule, booking summary/history/follow-ups, client visits, served on routed paths |
| IAM | none for reads; `dynamodb:ConditionCheckItem` remains required for B2 start (#106) |
| Terraform / infrastructure (not done) | canonical API routes; correction route; tenant + visit-date GSI with backfill for unbounded history |
| Product decisions | customer visit report field wording and editing; future correction approvals beyond owner |

## 11. Acceptance criteria (tested in the source PR)

1. Global chronological order across pages, with duplicate dates, window ties, other tenants
   interleaved and empty filtered index pages.
2. Invalid, tampered and cross-query cursors return 400; no cross-tenant rows.
3. A visit changing status mid-pagination disappears; no other visit is skipped or duplicated.
4. Read or match bounds give `complete: false`, no rows, `null` counts.
5. Counts equal the queue totals for the same filters; each status partition is read once per request.
6. Pending-cancellation visits show `parent.cancellation_pending: true`.
7. Staff see only their own tenant's visits assigned to them; staff cannot read counts.
8. Mixed-outcome, legacy singular/plural, missing and malformed links give honest outcomes.
9. Cancellation history labels unlinked relationships and reports gaps.
10. Client responses contain only the allowlisted fields; other clients, tenants and malformed ids get 404.
11. Staff Today keeps overnight visits through their window across midnight and both DST changes, and
    started visits until completed; staff History finds future-dated outcomes.
12. Every outstanding cancellation request is listed once, including requests with no active visits,
    no linked visits or unverifiable links.
13. Request-level work bounds produce `complete: false` / `null` counts, never partial data or zero.
14. A stale index row (reassigned, unassigned, decided, deleted, other tenant) never returns data to
    the caller.
15. A visit started 3, 7 or 30 days earlier and not completed is listed by staff `scope=overdue`
    and the owner `overdue_in_progress` queue, counted on staff Today and in the dashboard counts,
    and never on today's schedule; visits started 1–2 days earlier stay on Today (`ONGOING`) and in
    the `in_progress` queue. Overdue reads stay inside the work budget and report unknown, not zero.
