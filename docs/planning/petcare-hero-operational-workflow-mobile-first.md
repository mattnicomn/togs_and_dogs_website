# PetCare Hero — Operational Workflow & Mobile-First Experience

**Status:** PLANNED (program/discovery definition only — no implementation has occurred)
**Owner:** Matthew
**Priority:** P1 — operational usability (Ryan's daily mobile field work)
**Created:** 2026-09-30
**Type:** DOCUMENTATION / PLANNING ONLY
**Program ID:** `PCH-OPS` (PetCare Hero Operational Workflow)
**Repository state at authoring:** branch `main`, HEAD `9cd693d179d2192c3a70d95686d71af9a99dc8c7`, clean working tree, in sync with `origin/main`, no stash.
**Prior disposition:** `PETCARE_HERO_OPERATIONAL_WORKFLOW_DISCOVERY_COMPLETE`

> This document preserves the read-only discovery/gap analysis performed for the
> PetCare Hero operational-workflow program. Creating it is planning, not a
> software release. No frontend, backend, mobile, infrastructure, tenant, Stripe,
> or production change has been made. Every phase below is
> PLANNED / APPROVAL-REQUIRED.

---

## 0. How this relates to existing work (read first)

`PCH-OPS` is the operational-usability companion to the broader
PetCare Hero program. It does **not** fork or re-specify existing engineering
tracks; it cross-references them:

- Brand / platform-experience master tracker — `docs/backlog/petcare-hero-brand-platform-experience.md` (`PCH-A..PCH-R`)
- SaaS maturity / multi-business readiness — `docs/backlog/saas-maturity-and-multi-business-owner-readiness.md`
- Platform Tenant Management Control Plane — `docs/planning/platform-tenant-management-control-plane.md` (PTM-0..PTM-13)
- Tenant access / client onboarding / mobile ops alignment — `docs/planning/tenant-access-client-onboarding-operational-workflow-alignment.md` (DOMAIN-1..7)
- Tenant-aware mobile presentation — `docs/planning/tenant-aware-mobile-presentation-architecture.md`
- Cross-platform design system — `docs/planning/phase-24a-cross-platform-design-system-and-mobile-workflow-alignment.md`
- Ryan cross-platform services/scheduling/workflow alignment — `docs/planning/ryan-cross-platform-services-scheduling-workflow-alignment.md`

Where a requirement is already tracked (PTM, DOMAIN, Phase 24A, Ryan slices, SaaS
backlog), `PCH-OPS` references it rather than creating a competing item.

---

## Program

**PetCare Hero Operational Workflow & Mobile-First Experience.**

Consolidates the mobile-usability and end-to-end workflow-correctness findings
into one first-class program whose acceptance model is
*backend + web + mobile + end-to-end business workflow*.

---

## Product objective

A pet-care owner or staff member (today: Ryan, Togs & Dogs) should be able to run
ordinary day-to-day pet-sitting operations from the **mobile application** without
needing the desktop web app. Mobile is a first-class execution surface, not a
read-only companion.

---

## Core domain model

```
Tenant
  └── Client
        └── Pets
              └── Service Request / Booking        (REQ#{request_id} / CLIENT#{client_id})
                    └── Visit / JOB                (JOB#{job_id} / REQ#{request_id})
                          └── Visit Updates / Completion
```

The existing **Request/Booking (`REQ#`) ↔ Visit/JOB (`JOB#`) separation is correct
and must be preserved** unless later evidence proves redesign is necessary.
`job_handler` already expands multi-day ranges, CHECK_IN visits/day, WALK_20
windows, and OVERNIGHT into deterministic child JOBs (uuid5) with per-child
calendar events; `cascade.py` propagates REQ→JOB one-directionally and preserves
`COMPLETED`. The recommended direction is to **enrich the Visit record**, not to
restructure the model.

Status authority: `src/backend/common/status.py`
(`RequestStatus`, `JobStatus`, `REQUEST_TRANSITIONS`, `JOB_TRANSITIONS`,
`is_valid_transition`, `determine_workflow_type`). Workflow types:
`CUSTOMER_INTAKE` and `VISIT_BOOKING`.

---

## Workflow 1 — New-client acquisition / onboarding

```
Prospect → application → review → approve/reject → invitation
         → onboarding / meet-and-greet → profile/pets → active client
```

Current reality (classification per step):

| Step | Web | Mobile | Backend | Classification |
|---|---|---|---|---|
| Discover provider / select Togs & Dogs tenant | — | — | — | **MISSING** |
| Prospect submits request to become a client | `IntakeForm` `/book` → `POST /requests` | `IntakeScreen` | `intake_handler` writes `REQ#` `PENDING_REVIEW`, `CUSTOMER_INTAKE` | **PARTIAL** (prospect = a `REQ#`, no distinct lead entity) |
| Provide contact + reason + preliminary pet info | ✅ | ✅ | ✅ | **WORKS** |
| Application appears on owner dashboard | admin queue + MasterScheduler intake queue | RequestList (Pending) | `GET /admin/requests` | **WEB_ONLY** (rich) / mobile PARTIAL |
| Owner reviews and accepts/rejects | approve/decline + M&G verify + create-profile | approve only | `review_handler` (current transition set) | **WEB_ONLY** |
| Approved → branded approval notification | `notify_event('CUSTOMER_APPROVED')` | (server) | Postmark template | **PARTIAL** (template hard-coded Togs & Dogs) |
| Meet-and-greet scheduling | `MG_SCHEDULED/MG_COMPLETED` + `VERIFY_MEET_GREET` | — | ✅ | **WEB_ONLY** (actual scheduling offline) |
| Account invitation → client identity | `onboardClient` / invite / link-cognito | — | Cognito endpoints | **WEB_ONLY** (not one-click conversion) |
| Tenant membership granted / auto-routed | `custom:company_id`; `/t/:slug/admin` | — | `get_current_company_id`, `resolve_expected_tenant` | **PARTIAL / NEEDS_REDESIGN** (route registry is a hardcoded stub) |
| Client completes profile + pets → Active | client mgmt + `PET#` on approval | MyPets read/edit (per builds) | `client_profile`, `pet_profile` | **PARTIAL** (profile auto-created `portal_enabled=False`) |
| Rejected → branded rejection message | decline reason/note only | — | **no rejection email template** | **MISSING** (email) / PARTIAL (status) |
| Rejected prospect archived / retained | ARCHIVE/PURGE via `performAdminAction` | — | terminal `DECLINED`/`ARCHIVED` | **WORKS** (web); not auto-archived |

Workflow 1 is the least mobile-critical for Ryan today and overlaps the PTM /
DOMAIN tenant-onboarding track.

---

## Workflow 2 — Existing-client operational booking

```
request → review → needs info / decline / approve → quote → client confirmation
        → assignment → visits → start → in progress → completion → client update/history
```

Current reality (classification per step):

| Step | Web | Mobile | Backend | Classification |
|---|---|---|---|---|
| Client signs in → routed to authorized tenant | Cognito + `/t/:slug` | Login | claim-based | **PARTIAL** (auto-routing stubbed) |
| Request service from home / My Pets | `IntakeForm` via `submitClientRequest` | `IntakeScreen` | `intake_handler` `VISIT_BOOKING` | **WORKS** |
| Request appears on owner dashboard/mobile | ✅ | ✅ (list) | `GET /admin/requests` | **WORKS** |
| Owner reviews client/pet/request from phone | CareCard | RequestDetail | `GET /admin/requests/{id}` | **WORKS** |
| Owner: approve | `reviewRequest('APPROVED')` | Approve | `review_handler` | **WORKS** |
| Owner: decline | decision modal | — | `review_handler('DECLINED')` | **WEB_ONLY** |
| Owner: request more info | — | — | — | **MISSING** (no `NEEDS_CLIENT_INFO`) |
| Owner: contact client | mailto/tel | tel/mail/maps deep links | — | **WORKS** |
| Set/confirm price (quote) | CareCard `quote_amount` + `payment_status` + `QUOTE_SENT` | — | statuses + fields | **WEB_ONLY** (core mobile gap) |
| Tentatively assign staff | assign before/after confirm | assign (APPROVED) | `assignment_handler` | **PARTIAL** (not gated on quote acceptance) |
| Client receives quote → accept/cancel | email + Stripe link; cancel in portal | — | `PAYMENT_LINK_EMAIL`; `requestCancellation` | **PARTIAL** (no in-portal "Accept Quote") |
| Final confirmation after client acceptance | implicit via payment | — | — | **NEEDS_REDESIGN** (no explicit confirmation gate) |
| Booking generates one/more Visits | — | — | `job_handler` child expansion | **WORKS** |
| Assign each Visit | inline staff select | staff picker | `assignment_handler` cascade | **WORKS** |
| Visit → in progress (Start) | — | Start (staff, per builds) | `job/start` | **PARTIAL** (no request `IN_PROGRESS`; E3B source-only) |
| Complete visit | — | Complete (staff) | `job/complete`, `review COMPLETED` | **PARTIAL** (strongest on mobile, not in current builds) |
| Client cancellation from history | `/my-bookings` cancel | — | `POST /client/cancel` | **WEB_ONLY** |

### Cancellation behavior (current, confirmed)

- Customer `POST /client/cancel` → `CANCELLATION_REQUESTED` (soft; 24h fee warning;
  full `audit_log` retained).
- Admin `PUT /admin/cancel/decision` (owner/admin only): `APPROVE` → `CANCELLED`,
  `DENY` → `CANCELLATION_DENIED`.
- On approve: de-duplicated Google Calendar event deletion across parent + child
  jobs, worker SNS alert, `notify_event('VISIT_CANCELLED')`.
- **B1B (2026-12-15, source only, not deployed)** — CP6 defects corrected in
  `cancellation_handler.py`:
  - Staff SMS is off unless `STAFF_SMS_ENABLED=true` (owner decision for the pilot):
    no SNS publish, no SMS warning, no message id; email is independent. No
    Terraform/IAM/env change.
  - Follow-up failures (responses, stored `sync_failures`, internal errors) carry only
    an allowlisted `type` + `code` and a fixed safe message
    (`common/followup_failures.py`); raw exception text, ARNs and account ids stay out
    of responses and storage and are redacted in logs. Admin/staff booking APIs
    sanitize legacy `sync_failures` on read (stored records unchanged); web
    `AdminDashboard.jsx` and Android `CancellationDecisionPanel.tsx` render only
    allowlisted labels and fixed messages.
  - An unsuccessful or partial `notify_event` result adds `NOTIFICATION_FAILED` /
    `NOTIFICATION_PARTIAL`; the cancellation stays committed and nothing is resent.
  - The cancellation cascade (`common/cascade.py`, `require_existing` mode used only by
    cancellation) changes a visit only when it verifiably belongs to the booking's tenant
    (exact tag; an absent tag counts only for the primary tenant, matching
    `tenant_read_scope`) and `JOB_TRANSITIONS` allows `CANCELLED` from its status
    (`JOB_CREATED`, legacy `APPROVED`, `ASSIGNED`). Completed visits (status `COMPLETED` or
    `completed_at` set), already-cancelled visits and visits with a missing, empty,
    unknown, `ARCHIVED` or `DELETED` status are not written (`JOB_NOT_CANCELLABLE` /
    `JOB_TENANT_MISMATCH` warnings). The write is conditioned on the observed status, no
    `completed_at` and the same ownership tag.
  - Calendar cleanup re-reads the visits after the cascade and removes only the events of
    visits confirmed `CANCELLED`. A completed visit's event and id are kept, even when the
    id is shared with the parent or another visit. A visit that failed to cancel, is
    missing, or has a missing/unknown status keeps its event, the parent's own event is
    kept too, and `CALENDAR_CLEANUP_SKIPPED` is reported. When a completed visit exists,
    the parent's event is kept unless it is a cancelled visit's own event. A child that
    is not verifiably the booking tenant's (same ownership rule) is never touched. A same-decision replay re-runs the cascade and
    cleanup, so events withheld after a failure are removed once the visits cancel.
  - `updated_at` is set on the request and decision writes; the approval audit records
    the actual pre-cancellation status.
  - Partial-cancellation presentation stays in B3: the client list already exposes
    `completed_count` and `total_occurrences`, and admin reads expose child jobs, so no
    new field or status is needed. Limitation for B3: the cancelled count is derived
    (`total_occurrences − completed_count`) and is inexact when a referenced visit
    record is missing (`JOB_MISSING`) or `total_occurrences` is absent on legacy
    records.
  - Remaining gap: failed or withheld email recipients are reported as a warning but
    there is no operator resend.
- **Soft cancel preserves business history.** Hard delete (`PURGE`) is a separate,
  typed-confirmation admin action — not the normal cancellation path.
- `cascade.py` maps `CANCELLATION_DENIED → ASSIGNED` (stays assigned) and preserves
  `COMPLETED` jobs.

### Calendar behavior (current, confirmed)

See the Calendar Principle section below.

---

## Workflow 3 — Pet-care business onboarding

```
business prospect → USMISSIONHERO review → onboarding → SaaS billing
                  → tenant provisioning/configuration → owner invitation → launch
```

Current reality (classification per step):

| Step | Web | Backend | Classification |
|---|---|---|---|
| Business owner visits "For Pet Businesses" | — | — | **MISSING** |
| Submit business application | — | — | **MISSING** (no self-serve intake) |
| USMISSIONHERO review | Platform Admin directory/detail | `platform_handler` GET/PATCH | **PARTIAL** (no application object) |
| Outreach / onboarding meeting | — | — | **MISSING** (manual/offline) |
| Tenant setup / provisioning | preview-only orchestrator | `platform_onboarding_handler` validate/preview | **PARTIAL** (no Apply/Create; Matthew-gated) |
| Subscription / payment setup | tier/status PATCH | subscription webhooks | **PARTIAL** (Stripe live EIN-blocked) |
| Owner invitation | Cognito onboarding (reused) | Cognito endpoints | **PARTIAL** (manual) |
| Services / branding / integrations config | — | per-tenant calendar binding exists | **PARTIAL / MISSING** (branding hard-coded) |
| Launch | — | tenant status `active` gate | **PARTIAL** (new tenants default `disabled`) |

Long-term, provisioning should be a **platform-control-plane capability** (the
"Keep" automation) rather than requiring manual tenant creation by ChatGPT/Kiro.
This workflow maps to the existing PTM-0..PTM-13 roadmap and remains on that
gated track; it is the least mobile-relevant.

---

## Critical mobile finding (proven root cause)

**The "assignment works on mobile but I can't process the rest of the request"
complaint is a mobile UI workflow-coverage gap — not a backend gap and not an
API-client wiring gap.**

Traced evidence:

- `mobile/src/api/client.ts` already wires `reviewRequest`, `assignWorker`,
  `completeJob`, and `startJob` to the correct endpoints.
- The existing backend and mobile API client already support **substantial
  portions of the current request lifecycle** — including review/status
  transitions through `POST /admin/review` (`review_handler`), assignment, Start,
  and Complete. This is **not** a claim that every desired future workflow action
  exists: the desired future business workflow contains additional states, actions,
  and UX (e.g. an explicit "request more info" state, an in-portal quote
  acceptance/confirmation gate, client-visible/internal note separation) that
  require OPS-0 design and later implementation. The precise per-capability status
  is in the capability matrix below.
- `RequestDetailScreen` / `RequestCard` only render actions for three request
  states: footer visibility is
  `showFooter = (role !== 'staff' && (isPending || isApproved || isAssigned)) || (role === 'staff' && isAssigned)`.
- Assignment "works" because it only needs the `APPROVED` / `ASSIGNED` states the
  mobile UI renders, and the staff-picker + `/admin/assign` chain is fully built.
- When a request needs an intermediate step (meet-and-greet completion or quote
  acceptance), the backend correctly rejects a premature `APPROVED` with HTTP 400,
  and mobile surfaces the raw error with **no in-app path to resolve it.**

**Current mobile action exposure:** Approve (`PENDING_REVIEW`, non-staff),
Assign Staff (`APPROVED`, non-staff), Change Staff (`ASSIGNED`, non-staff),
Start Visit (`ASSIGNED` + staff + exact job + not started), Complete Visit
(`ASSIGNED` + staff + started). Roughly **3 of ~10** actionable lifecycle steps.

**Missing mobile actions/states:** Decline; quote entry / set price / mark quote
sent; meet-and-greet verify/schedule; request-more-info; cancel-approval /
cancellation decision; visibility + actions for all intermediate statuses
(`MEET_GREET_REQUIRED`, `MG_SCHEDULED`, `MG_COMPLETED`, `QUOTE_NEEDED`,
`QUOTE_SENT`/`QUOTED`, `READY_FOR_APPROVAL`, `PROFILE_CREATED`,
`CANCELLATION_REQUESTED`); client-visible vs internal note separation; photo
capture on a visit; client-side cancellation parity.

**Secondary findings:**
- `RequestCard` (list) exposes Approve/Assign/Change with **no client-side role
  gating**, unlike `RequestDetailScreen` which gates by role — reconcile.
- Occurrence-safe Start/Complete (E3B / E3B.1) exists in source
  (`resolveActionJobId`, `occurrences` util) but per continuity docs is **not in
  the current internal builds** (iOS `1.0.0 (6)`, Android versionCode `4`).

**Limitation classification:** mobile UI not exposing already-existing backend
capability (**primary**); status-model clarity (no first-class `IN_PROGRESS`)
(**secondary/contributing**). Not a backend API gap for the capabilities already
present, not an API-client wiring gap for those, not an RBAC gap for Ryan (he has
owner/admin).

**To avoid overstating backend coverage, distinguish four distinct categories**
(do not treat all desired future workflow behavior as already supported):

1. **Already implemented in backend + API client, missing only from the mobile
   UI** — e.g. Decline, meet-and-greet verify, quote-sent transition, admin
   cancellation decision. These reuse existing deployed endpoints and are the core
   of Ryan's complaint.
2. **Partially implemented** — e.g. mobile Start/Complete (occurrence-safe code in
   source but not confirmed in the current build); quote fields exist but no
   client-facing acceptance flow; client-visible vs internal notes split exists on
   web by field/status but mobile has a single field.
3. **Absent from the desired future business workflow** — e.g. an explicit
   "request more info" / `NEEDS_CLIENT_INFO` state; an explicit in-portal client
   quote acceptance / confirmation gate before staff are committed; branded
   rejection email; visit photo capture. These require new design + build.
4. **Requiring status/domain redesign** — e.g. where physical visit execution
   (`IN_PROGRESS`) belongs (Request vs Visit/JOB); tenant auto-routing (hardcoded
   stub); per-tenant branded notifications. These are OPS-0 design questions and/or
   belong to the gated PTM/DOMAIN track.

The "roughly 3 of ~10 actionable steps" figure above describes the *current*
mobile exposure against the *current* request lifecycle; the *desired future*
workflow is larger still (categories 3 and 4), so mobile coverage must be measured
against the OPS-0 contract once defined, not assumed from today's statuses.

---

## Capability matrix (summary)

Classifications used: `WORKS`, `PARTIAL`, `WEB_ONLY`, `MOBILE_ONLY`, `MISSING`,
`DEFECTIVE`, `NEEDS_REDESIGN`, `UNKNOWN / NEEDS VALIDATION`.

| Capability | Classification |
|---|---|
| Public/portal intake (request submission) | **WORKS** |
| Request appears in admin queue (web + mobile list) | **WORKS** |
| Approve request | **WORKS** (web + mobile) |
| Decline request | **WEB_ONLY** |
| Meet-and-greet verify / schedule | **WEB_ONLY** |
| Quote entry / set price / mark quote sent | **WEB_ONLY** |
| Request more info | **MISSING** |
| Assign / reassign staff | **WORKS** (web + mobile) |
| Job/Visit generation + multi-visit expansion | **WORKS** |
| Start visit | **PARTIAL** (mobile source only, not in current build) |
| Complete visit + completion history | **PARTIAL** (mobile source only, not in current build) |
| Client cancellation from history | **WEB_ONLY** |
| Admin cancellation decision | **WEB_ONLY** |
| Client in-portal "Accept Quote" | **MISSING** |
| Client-visible vs internal visit notes | **PARTIAL** (field/status split on web; single field on mobile) |
| Photo capture on a visit | **MISSING** |
| Google Calendar sync / reassignment / cancellation cleanup | **WORKS** |
| Completed-event retention | **WORKS** |
| Branded approval email | **PARTIAL** (hard-coded Togs & Dogs) |
| Branded rejection email | **MISSING** |
| Push-notification delivery | **MISSING** (tokens registered, no delivery) |
| Tenant auto-routing (approved client → tenant) | **NEEDS_REDESIGN** (hardcoded stub) |
| Per-tenant branded notification templates | **MISSING / NEEDS_REDESIGN** |
| Configurable per-tenant customer payment methods | **MISSING** (Stripe card only) |
| SaaS subscription billing (business → platform) | **PARTIAL** (sandbox; EIN-blocked live) |
| Self-serve business-application intake (Workflow 3) | **MISSING** |
| Tenant Apply/Create provisioning | **PARTIAL** (preview-only, gated) |

---

## Recommended release structure

Phase names are a starting point; dependencies may refine them. Nothing here is
authorized to implement. Each phase is separately approval-gated.

- **OPS-0 — Workflow / State / Action Contract (FIRST IMPLEMENTATION GATE).**
  OPS-0 is the mandatory first gate and must precede OPS-1. It is **compact and
  implementation-oriented** — a concrete contract that the mobile/web/API work in
  OPS-1..OPS-6 builds against — **not** an extended architecture project, and it
  changes no runtime code. At minimum it must define:
  - **Authoritative Request/Booking states** (the `REQ#` lifecycle).
  - **Authoritative Visit/JOB states** (the `JOB#` lifecycle).
  - **Which state belongs to Request vs Visit** (clear ownership; booking/commercial
    state on the Request, physical-execution state on the Visit).
  - **Valid transitions** for each (reconciled against `REQUEST_TRANSITIONS` /
    `JOB_TRANSITIONS` in `src/backend/common/status.py`).
  - **Role allowed for each action** (owner / admin / staff / client), reconciled
    with backend enforcement in `review_handler` / `assignment_handler`.
  - **Mobile / web / API action mapping** — for each action, the API endpoint, the
    web control, and the mobile control (surfacing the "primary next action per
    state" model, reusing the semantics of web `web/src/utils/workflowActions.js`).
  - **Calendar side effect per transition** (create / update-in-place / delete /
    retain; PetCare Hero authoritative, calendar is a projection).
  - **Notification side effect per transition** (which `notify_event` fires, to
    whom; note the current absence of a rejection email).
  - **Client-visible vs internal data ownership** — the explicit data/privacy
    boundary between client-visible updates and internal staff notes on the Visit.
  - **Cancellation behavior** — soft-cancel / history retention, `CANCELLATION_
    REQUESTED` → decision → `CANCELLED` / `CANCELLATION_DENIED`, calendar cleanup.
  - **Quote / client-confirmation behavior** — quote entry/send and whether an
    explicit client acceptance / confirmation gate precedes staff commitment.

  **Design questions OPS-0 must resolve (but NOT implement):**
  - **`IN_PROGRESS` placement.** Do **not** automatically add `IN_PROGRESS` to
    `RequestStatus`. Assess whether it should be a **Visit/JOB** state instead,
    since physical visit execution is operationally distinct from the
    booking/request state. Current behavior represents "in progress" via a JOB
    `started_at`; OPS-0 should decide whether to formalize a JOB-level `IN_PROGRESS`
    rather than a request-level one.
  - **`NEEDS_CLIENT_INFO`.** Assess similarly before adding any new deployed status;
    confirm it is genuinely required by the OPS-2 "request more info" action and
    define its transitions/ownership before any implementation.
  - Record the `RequestCard` vs `RequestDetailScreen` role/action-gating discrepancy
    as an explicit OPS-0 validation item.

  OPS-0 produces documentation/contract artifacts only. No code, no status renames,
  no new deployed statuses in this gate.

  **OPS-0 contract (authored):** the full Workflow / State / Action Contract is in
  `docs/planning/petcare-hero-workflow-state-action-contract.md`. It contains the
  authoritative Request/Booking and Visit/JOB state tables, the action/role matrix
  (RBAC traced from backend), the Request-vs-Visit ownership decisions, the
  `IN_PROGRESS` recommendation (JOB-level, not `RequestStatus`), the
  `NEEDS_CLIENT_INFO` recommendation (flag-on-`PENDING_REVIEW` preferred),
  quote/confirmation and cancellation contracts, calendar and notification matrices,
  the client-visible/internal privacy contract, multi-visit rules, terminal/archive
  semantics, exact OPS-1/OPS-2 scope, and unresolved questions. Disposition:
  `PETCARE_HERO_OPS0_WORKFLOW_CONTRACT_READY_FOR_REVIEW`.

- **OPS-1 — Mobile Visit Operations MVP.**
  Today / Upcoming; visit detail (care/client/pet info); Start Visit; in-progress
  UX; Complete Visit; completion history; occurrence-safe multi-visit behavior.
  Brings E3B / E3B.1 (already in source) into a build. Reconcile `RequestCard`
  role gating. *Highest daily value, lowest new risk.*

  **OPS-1 readiness audit (2026-09-30, read-only).** The OPS-1 Visit-execution
  surface is **already implemented and tested in source** at `main`
  `31cc2cbb8b40638a440f957407387f8a5993396d`:
  - `mobile/src/screens/ScheduleScreen.tsx` — staff Today/Upcoming list that
    projects a Request into per-occurrence visits (`projectOccurrences`) and
    navigates to the exact occurrence.
  - `mobile/src/screens/RequestDetailScreen.tsx` — visit detail + Start/Complete,
    gated to the assigned staff worker, with occurrence-safe `resolveActionJobId`,
    a mutation lock, and stale-response guards. In-progress is derived from the
    JOB `started_at` (no new enum), per the OPS-0 contract.
  - Backend already serves the authoritative occurrence array via
    `GET /admin/requests/{id}` → `job_completion_summary.jobs[]`
    (`_build_job_occurrence_summary`), staff-scoped; `POST /admin/job/start` and
    `POST /admin/job/complete` enforce assigned-worker RBAC, idempotency, and
    parent auto-rollup only when all child JOBs are `COMPLETED`. **No backend
    change is required for OPS-1.**
  - Multi-visit safety gate: **PASS** (each occurrence starts/completes
    independently; wrong-JOB application is blocked by the resolver + backend
    conditional writes; parent rolls up only when all children complete).
  - Focused tests GREEN: `occurrences`, `ScheduleE3B1`, `RequestDetailE3B1`, plus a
    new `RequestDetailVisitPermissions` test (403 permission handling). Full mobile
    suite 152/152 and `tsc --noEmit` clean.
  - **Remaining OPS-1 gate is build inclusion, not source.** Per continuity docs,
    E3B/E3B.1 are not in the current internal builds (iOS Build 6 / Android
    versionCode 4 predate commit `33e5764`). Shipping them is an EAS build +
    distribution decision that is **approval-gated and out of scope** for this
    read-only/local turn — `UNKNOWN / NEEDS VALIDATION` resolves to "present in
    source, pending a build," not a code gap.
  - `RequestCard` vs `RequestDetailScreen` client-side gating discrepancy is
    **outside Visit execution** (`RequestCard` exposes approve/assign, not
    Start/Complete); tracked for **OPS-2**, not expanded here. Backend RBAC remains
    authoritative.

  **OPS-1 DEFECT (LOCALLY FIXED — awaiting review).** As of 2026-09-30 the bounded
  fix below is implemented locally in `handleStart` and validated by tests; it is not
  deployed or in a build. The description is retained for review context.
  **Authentication-error handling asymmetry on Start.**
  The mobile API client (`mobile/src/api/client.ts`) centrally normalizes an HTTP
  401 (and any `expired`/`unauthorized` message) to the single error
  `"Your session expired. Please sign in again."`; a 403 is surfaced with the
  backend's permission message verbatim. The screen then decides session recovery.
  `handleMarkCompleted`, `handleApprove`, and `handleConfirmAssignment` all log out
  on that normalized session message, but **`handleStart` has no logout branch** —
  on any error it attempts a `getAdminRequest` reconciliation and otherwise sets an
  inline `mutationError`. Result: for an equivalent **authentication (401)** failure,
  completing a visit recovers the session (logout → re-auth) while starting a visit
  shows an inline "session expired" message and leaves the user on a dead session.
  Classification: category-A (authentication) inconsistency, **not** an authorization
  (403) issue and **not** an intentional contract.
  - 403 behavior is correct and consistent on both Start and Complete (permission
    error shown, no logout) and is locked by the stable tests in
    `mobile/__tests__/RequestDetailVisitPermissions.test.tsx`.
  - The desired consistent 401 behavior for Start is captured as an
    intentionally-skipped acceptance test (`it.skip`) in that same file; it must be
    un-skipped only after the reviewed minimal source fix lands.
  - **Fix applied (local, bounded):** in `handleStart`'s inner `catch` (after the
    reconciliation `fetchOccurrence` attempt fails to confirm a started occurrence),
    the original `error.message` is checked for `unauthorized`/`expired` and
    `await logout()` is called in that case, otherwise the existing `setMutationError`
    fallback is used. This reuses the existing `useAuth().logout` contract and the
    identical message check already present three times in the same file. The
    reconciliation logic is unchanged; no backend/API/Terraform change. Validated by
    `mobile/__tests__/RequestDetailVisitPermissions.test.tsx` (Start-401 → logout;
    Start-403 → inline, no logout; Complete-401 → logout; Complete-403 → inline).
    Disposition: `PETCARE_HERO_OPS1_AUTH_ERROR_HANDLING_FIX_READY_FOR_REVIEW`
    (local only; not committed, not built, not deployed).

- **OPS-2 — Mobile Request Processing.**
  Status-driven guided actions. Transitions that already exist in the deployed
  backend (review/status transitions via `/admin/review`, assignment, decline,
  meet-and-greet verify, quote-sent, cancellation decision) can be surfaced on
  mobile **without new backend work** — this is category-1 work and the core of
  closing Ryan's complaint. Actions that do **not** yet exist in the desired future
  workflow (e.g. explicit "request more info" / `NEEDS_CLIENT_INFO`, in-portal
  quote confirmation gate) are category-3/4 and require OPS-0 design plus later
  backend + contract changes; they are **not** assumed to be already supported.
  Includes graceful gate-error resolution for backend 400s (M&G/quote gates).

- **OPS-3 — Client Booking / Quote Experience.**
  In-portal client quote review / accept / cancel; request history; completed-visit
  updates; explicit client-visible vs internal notes (web + mobile).

- **OPS-4 — Notification / Calendar Consistency.**
  Assignment synchronization; reassignment; cancellation; completed-event policy;
  tenant-safe notifications. Calendar remains a projection; PetCare Hero remains
  source of truth. (Per-tenant branded templates + push delivery are gated and
  cross-referenced to the PTM/brand track.)

- **OPS-5 — New Client Acquisition.**
  Public tenant prospect intake; approval / rejection (incl. branded rejection
  email); onboarding / invitation; active-client transition.

- **OPS-6 — Tenant / Business Onboarding.**
  Platform business application; operator review; subscription / onboarding;
  controlled provisioning; eventual "Keep" automation. Maps to PTM-0..PTM-13; stays
  on that gated track.

> These phase names are **not final**. If repository evidence suggests better
> dependencies (e.g., folding Ryan Slice E/E3 remainder into OPS-1/OPS-2), refine
> them at OPS-0.

---

## Proposed acceptance criteria per phase

- **OPS-0:** A reviewed Workflow / State / Action Contract document exists that
  defines authoritative Request/Booking states, authoritative Visit/JOB states,
  state ownership (Request vs Visit), valid transitions, per-action roles,
  mobile/web/API action mapping, calendar side effect per transition, notification
  side effect per transition, the client-visible vs internal data boundary,
  cancellation behavior, and quote/client-confirmation behavior. The contract
  records an explicit **recommendation** on where `IN_PROGRESS` belongs
  (Request vs Visit/JOB) and whether `NEEDS_CLIENT_INFO` is required, **without**
  implementing either, and logs the `RequestCard` vs `RequestDetailScreen` gating
  discrepancy as a validation item. No runtime code, no status renames.
- **OPS-1:** From a physical phone, a staff/owner opens an assigned visit, Starts
  it (→ started), records notes, Completes it (→ completed history retained);
  multi-day completes only the targeted occurrence; no duplicate/stale mutations;
  calendar event retained. Verified backend + mobile end-to-end on a device.
- **OPS-2:** From the phone, an owner can move a request through M&G → quote →
  approve and decline a request using transitions that already exist in the deployed
  backend (`/admin/review`); blocked transitions show an actionable in-app message
  and the resolving action; role gating consistent with backend. Any "request more
  info" behavior depends on the OPS-0 decision on `NEEDS_CLIENT_INFO` and is only in
  scope here if that state is defined and implemented — it is not assumed to already
  exist.
- **OPS-3:** A client-visible update and an internal note are entered on a visit;
  the client portal shows only the client-visible update; the internal note never
  appears to the client; web/mobile parity; client can accept a quote in-portal.
- **OPS-4:** Assignment/reassignment/cancellation reflect correctly on Google
  Calendar; completed events retained; notifications tenant-safe; calendar remains
  a projection of PetCare Hero state.
- **OPS-5:** Prospect intake → approve/reject → invitation → active-client
  transition works end-to-end; branded rejection email sent on decline.
- **OPS-6:** Operator can review a business application and provision a tenant
  through a controlled, approval-gated path (no manual Kiro/ChatGPT creation).

Global standard for OPS phases: **backend works + web works + mobile works +
end-to-end business workflow works**, verified on a physical device for
mobile-facing items.

---

## Product acceptance rule

For operational workflows, a capability is **not** complete merely because backend
+ web work. Completion ultimately requires:

```
Backend works  +  Web works  +  Mobile works  +  end-to-end business workflow works
```

For Ryan-style operational activity, mobile is a first-class execution surface.

---

## Priority principle

- Do **not** automatically prioritize backend technical debt ahead of real
  operational usability.
- Do **not** prioritize visual polish ahead of complete workflows.
- Ryan's daily mobile usability is a **first-class product requirement.**
- Recommended sequence: **OPS-0 (first implementation gate) → OPS-1 → OPS-2**
  (mobile-first, reusing existing deployed backend where capabilities already
  exist), then OPS-3, OPS-4, OPS-5/OPS-6. OPS-0 must precede OPS-1. The
  PTM/DOMAIN/brand track
  (tenant branding, push delivery, auto-routing, payment methods, self-serve
  onboarding) stays on its existing gated path and must not outrank Ryan's daily
  usability. Existing backend hardening remains intact.

---

## Status model review

Current authoritative statuses (`src/backend/common/status.py`, mirrored in
`shared/constants/request-statuses.json`):

`PENDING_REVIEW`, `MEET_GREET_REQUIRED`, `MG_SCHEDULED`, `MG_COMPLETED`,
`PROFILE_CREATED`, `READY_FOR_APPROVAL`, `QUOTE_NEEDED`, `QUOTE_SENT` (`QUOTED`),
`APPROVED` (`BOOKED`), `ASSIGNED` (`JOB_CREATED` / `SCHEDULED`), `DECLINED`,
`CANCELLATION_REQUESTED`, `CANCELLATION_DENIED`, `CANCELLED`, `COMPLETED`,
`ARCHIVED`, `DELETED`.
`JobStatus`: `JOB_CREATED`, `ASSIGNED`, `COMPLETED`, `CANCELLED`, `ARCHIVED`,
`DELETED`.

Least-disruptive mapping of the desired business-language lifecycle onto the
existing model (map, do **not** rename deployed statuses):

| Desired business state | Map to existing | Action |
|---|---|---|
| SUBMITTED | `PENDING_REVIEW` | none |
| UNDER_REVIEW | `PENDING_REVIEW` (+ optional owner "reviewing" sub-flag) | optional flag only |
| NEEDS_CLIENT_INFO | *(none today)* | **ASSESS adding later — genuinely missing** |
| APPROVED_PENDING_QUOTE | `QUOTE_NEEDED` | reuse |
| AWAITING_CLIENT_CONFIRMATION | `QUOTE_SENT` / `QUOTED` | reuse |
| CONFIRMED | `APPROVED` | reuse |
| SCHEDULED | `ASSIGNED` (synonym `SCHEDULED`) | reuse |
| IN_PROGRESS | JOB `started_at` today | **ASSESS adding first-class state later** |
| COMPLETED | `COMPLETED` | none |
| DECLINED / CANCELLED / ARCHIVED | same | none |

**Decisions deferred to OPS-0 (DESIGN QUESTIONS — do NOT implement now):**
- **`IN_PROGRESS` placement is an open design question, not an implemented
  decision.** Do **not** automatically add `IN_PROGRESS` to `RequestStatus`.
  Assess whether it belongs as a **Visit/JOB** state instead, since physical visit
  execution is operationally distinct from booking/request state. It is currently
  represented only by a JOB `started_at` (it appears as a heuristic string in
  `determine_workflow_type` and as a web scheduler filter option, but is **not** a
  `RequestStatus` enum member, not in `REQUEST_TRANSITIONS`, and not in the shared
  contract). Recommended leaning: a first-class **JOB-level** `IN_PROGRESS` rather
  than a request-level one — to be confirmed in OPS-0.
- **`NEEDS_CLIENT_INFO`** — assess similarly before adding any new deployed status;
  add only if the OPS-2 "request more info" action genuinely requires it, with
  transitions and state ownership defined first. The one genuinely missing state in
  the desired workflow, but still a design question, not an approved addition.

**Do not rename deployed statuses yet.** Any status addition must be
backward-compatible with existing production data, the transition table, and the
shared contract, and is separately approval-gated.

---

## Calendar principle

- **PetCare Hero (DynamoDB) is the source of truth. Google Calendar is a
  projection.**
- `sync_calendar_event` creates on first sync and updates in place when an event id
  is present, so reassignment updates the same event (worker name written into the
  description).
- Cancellation deletes and de-duplicates events across parent + child jobs and
  removes stored `google_event_id`s (404/410 treated as already-gone).
- **Completed visits should generally remain historical calendar events** unless a
  later design decision establishes otherwise.
- **Cancellation handling is separate** from completion.
- Per-tenant Google token binding is enforced via `TENANT#{id}`
  `calendar_secret_ref` with strict Secrets Manager ownership validation.
- Operational caveat: the primary Togs & Dogs Google connection is currently
  `VALIDATION_FAILED` / needs reconnect — a write-capable OAuth mutation that is
  **Matthew-gated** and out of scope here.

---

## Payment principle

Two distinct relationships, already separate in code:

- **A. PetCare Hero SaaS subscription billing — tenant business → USMISSIONHERO.**
  Tier limits (`tenant_catalog`), subscription-lifecycle webhooks updating
  `TENANT#` metadata, billing ledger.
- **B. Tenant customer payments — pet owner → Togs & Dogs / tenant.**
  `stripe_client.create_checkout_session` (payment mode, card only); webhook with
  `payment_type=booking` sets `payment_status=paid` on the `REQ#`; admin generates
  / sends the payment link from CareCard.

Gaps (assessment only): only Stripe card is supported — **no configurable
per-tenant payment methods** (PayPal / Venmo / Cash App / cash / check / external);
no in-portal client accept/pay affordance beyond the emailed link.

**Stripe live work is NOT authorized.** Stripe remains sandbox-only; live mode is
EIN-blocked.

---

## Approval gates (preserved)

The following remain gated and are **not** authorized by this planning document:

- No production deployment without Matthew approval.
- No new customer / additional tenant without approval.
- Do not change `TENANT_RESOLUTION_MODE` (strict `multi` is active).
- Stripe remains sandbox-only unless approved; no Stripe live-mode work; no real
  customer payment.
- No App Store / TestFlight / Google Play production or distribution changes.
- No Ryan tester-state changes; no EAS build.
- No production test-data creation or DynamoDB writes.
- No OAuth / Google Calendar reconnect / provider mutation (primary is
  `VALIDATION_FAILED`).
- No reading/exposing secrets, tokens, JWTs, or raw auth/session data.
- No enabling push-notification delivery to real devices.
- Targeted `git add <file>` only — never `git add .`. No commit/push without
  explicit approval.
- Preserve the saved Phase 1B.5C-A plan unless Matthew explicitly approves
  replacing it.

---

## Capabilities to reuse (not rebuild)

- `POST /admin/review` full transition engine (approve/decline/quote/M&G/complete
  + `VERIFY_MEET_GREET`).
- `POST /admin/assign` with staff eligibility validation and multi-day cascade.
- `POST /admin/job/start` and `/admin/job/complete` (+ occurrence-safe resolver
  `resolveActionJobId` / `occurrences` util in mobile source).
- `job_handler` deterministic multi-visit expansion + child calendar sync.
- `cancellation_handler` soft-cancel + calendar cleanup + worker SNS +
  `VISIT_CANCELLED`.
- `google_calendar` create/update/delete with per-tenant token binding and
  completed-event retention.
- `notify_event` dispatcher + Postmark + ledger + quota.
- Stripe payment-link generation / send-email / status handling (sandbox).
- Web `workflowActions.js` guided next-action resolver — a ready blueprint for the
  mobile guided-action model.
- Shared contracts (`shared/constants/*`) as the single source of truth for
  services, windows, statuses, pet fields.

---

## Blockers / contradictions found

- **No product-code blockers to planning.** The backend supports the lifecycle the
  mobile UI lacks; OPS-1/OPS-2 can reuse deployed endpoints.
- **Build-state caveat (updated 2026-10-01):** occurrence-safe Start/Complete is in
  source and was absent from the prior distributed builds. A Matthew-only Android
  preview build (EAS `9558ab2c-a159-45f1-bc58-0e3b0eed5385`, from `13e8178`) has
  since been produced and passed Tier A read-only validation on an Android
  emulator (see "OPS-1 Tier A validation record" below). The mutating Start/Complete
  path itself is not yet exercised (Tier B deferred pending a safe fixture), and no
  physical-device pass is claimed.
- **Runtime caveats taken from continuity (not exercised here):** live entitlement
  enforcement status and Google/OAuth runtime status (primary Google
  `VALIDATION_FAILED`).
- **No contradictions** between the discovery findings and the repository source
  were found.

---

## References

- Discovery source: previous Kiro session read-only discovery report
  (`PETCARE_HERO_OPERATIONAL_WORKFLOW_DISCOVERY_COMPLETE`), preserved in this
  document.
- Status authority: `src/backend/common/status.py`,
  `shared/constants/request-statuses.json`.
- Mobile surface: `mobile/src/screens/RequestDetailScreen.tsx`,
  `mobile/src/components/RequestCard.tsx`, `mobile/src/api/client.ts`.
- Web surface: `web/src/components/AdminDashboard.jsx`,
  `web/src/components/CareCard.jsx`, `web/src/utils/workflowActions.js`.
- Backend: `src/backend/handlers/{review,assignment,job,intake,cancellation}_handler.py`,
  `src/backend/common/{status,cascade,google_calendar,client_profile,pet_profile}.py`,
  `src/backend/common/notifications/`.

---

## OPS-1 Tier A validation record (Android preview build, Matthew-only)

**Date:** 2026-10-01. **Disposition:** `PETCARE_HERO_ANDROID_MATTHEW_TIER_A_VALIDATION_COMPLETE`.
Documentation-only record; no code, no test data, no Tier B, no production mutation.

### OPS-1 source state (confirmed implemented in source at `13e8178`)
- OPS-1 Visit-execution capability is implemented in source.
- Schedule / Today / Upcoming occurrence projection exists (`ScheduleScreen.tsx`,
  `utils/occurrences.ts` `projectOccurrences`).
- Exact Visit/JOB occurrence navigation exists (Schedule → `RequestDetail` with the
  exact `jobId`/`occurrence`).
- Occurrence-safe Start/Complete exists (`RequestDetailScreen.tsx` +
  `resolveActionJobId`).
- Active / In-Progress presentation derives from JOB `started_at` (no new enum).
- No `RequestStatus` `IN_PROGRESS` was introduced.
- Parent Request completion rolls up only when all applicable child JOBs complete
  (backend `/admin/job/complete` auto-rollup).
- Start 401/session-recovery behavior was corrected and committed
  (`13e8178 fix: align mobile visit auth error handling`).
- 403 permission failures remain inline (shown in-screen) without logout.
- No backend change was required for OPS-1.

### Build validation
- Android preview build ID: `9558ab2c-a159-45f1-bc58-0e3b0eed5385`.
- Built from source SHA: `13e8178bd56e0fc69cac5ab7c97f226e8ae81c8d`.
- Profile `preview`, internal distribution, standalone APK, v1.0.0 / versionCode 4.
- Tier A executed by Matthew on an **Android emulator**.
- No Google Play / TestFlight submission was involved.
- Ryan testing remained **paused** throughout.

### Tier A results — all nine items PASS
1. APK launch — PASS (clean launch to Sign In; no crash/blank/glitch).
2. Login — PASS (owner/admin; lands on Admin Dashboard; tab bar present).
3. Schedule availability — PASS ("Dispatch Schedule" opens cleanly).
4. Today empty state — PASS (no visits today; matches Today = 0).
5. Upcoming empty state — PASS (none upcoming; future `PROFILE_CREATED` correctly excluded).
6. Safe existing occurrence / detail resolution — PASS (single occurrence resolved
   with no identity-safety warning).
7. Client / pet / care field rendering — PASS (all fields render; correct
   "Not provided" / "None provided" conditionals; email tappable; Maps/phone
   suppressed when absent).
8. Existing state presentation — PASS (Assigned badge; no false Started indicator;
   Cancelled badge; Completed empty-state correct).
9. Mobile calendar-linkage observation — PASS (no calendar marker on mobile detail;
   expected — see calendar note below).

**Exact defects observed: NONE.** No crash, missing/incorrect field, navigation
defect, display defect, unexpected state, authentication problem, or
occurrence-selection problem.

Positive signal: role gating matched the OPS-1 contract — the `ASSIGNED` booking on
the owner/admin surface showed **Change Staff** and correctly did **not** show
Start/Complete (staff/assigned-worker actions).

### Fixture observations (existing data only; no data created)
- Assigned historical 1-Hour Drop-in: date 2026-08-22, status `ASSIGNED`, assigned
  to Ryan York. Booking detail resolved without any occurrence-safety warning.
- Future Overnight Care 2026-12-10 → 2026-12-11 remained `PROFILE_CREATED` and was
  correctly excluded from the dispatch Schedule.
- No completed-booking fixture existed.
- No today/upcoming active-visit fixture existed.

(Client contact values are intentionally omitted from this record.)

### Tier B status — DEFERRED — SAFE FIXTURE / PRODUCTION-MUTATION GATE
OPS-1 is **not** failed or blocked. Tier B would exercise Start Visit, In Progress,
Complete Visit, multi-visit rollup, 403 assigned-worker behavior, and
expired-session behavior **against the production API**. No approved existing safe
fixture currently exists for that validation. Creating production test data is **not
authorized**, and the historical August booking must **not** be repurposed/mutated
merely for testing. Tier B therefore remains deferred until either:
1. an appropriate existing safe fixture is identified and explicitly approved, or
2. a future non-production mobile validation environment provides safe data.

### Environment caveat
Tier A was completed on an **Android emulator**. This establishes Android
application behavior for the read-only workflow but does **not** claim a Matthew
physical-device pass or a Ryan physical-device pass. Ryan testing remains paused.

### Calendar note
The mobile Booking Details screen does not display the web-side Google Calendar
linkage marker. Classification: **informational web/mobile parity observation — NOT
an OPS-1 defect.** No OAuth/reconnect or calendar change was initiated.


---

## OPS-2 — Mobile Request Processing (audit + bounded OPS-2A implementation)

Status: **FINAL_CONTRACT_REVIEW_READY** — source implemented, RBAC allowlist
hardened, decline-reason visibility confirmed internal-only, fully verified
locally; **not committed, not pushed, not deployed.** No backend change, no new
RequestStatus, no `NEEDS_CLIENT_INFO` status, no production mutation.

Starting repository state: branch `main`, HEAD == `origin/main` ==
`971f20e5d0966a5d37a763485ea079db1cb27b95`, working tree clean before this task.

OPS-0 contract preserved: Request/Booking and Visit/JOB remain separate state
machines; no `IN_PROGRESS` RequestStatus; deployed statuses unchanged;
`NEEDS_CLIENT_INFO` remains a design decision, not an implemented status; backend
RBAC remains authoritative.

### Capability matrix (mobile admin request processing vs backend contract)
Categories: A IMPLEMENTED_END_TO_END · B BACKEND_API_READY_MOBILE_UI_MISSING ·
C PARTIAL · D MISSING · E NEEDS_DESIGN.

| Capability | Backend | Mobile (before OPS-2A) | Class |
|---|---|---|---|
| Approve booking (`/admin/review` → APPROVED) | owner/admin sensitive transition | RequestDetail + RequestCard | A |
| Decline booking (`/admin/review` → DECLINED) | owner/admin sensitive transition | **missing** | **B → A (this slice)** |
| Assign staff (`/admin/assign`) | owner/admin only | RequestDetail + RequestCard | A |
| Verify Meet & Greet (`VERIFY_MEET_GREET`) | supported | missing | B (deferred) |
| Full quote entry | no mobile client write path | missing | E (deferred) |
| Client quote acceptance | separate client flow | missing | E (OPS-3) |
| Request more info | no approved status | missing | E (deferred) |
| Admin cancellation decision (`/admin/cancel/decision`) | owner/admin only | no mobile client fn | B/E (deferred) |
| RequestCard role gating | RBAC authoritative | **not role-gated** | **C → A (this slice)** |

### Gating result (RequestDetail vs RequestCard, before this slice)
`RequestDetailScreen` already gated owner/admin actions on `role !== 'staff'`.
`RequestCard` did **not** role-gate its Approve / Assign / Change actions. This was
a latent robustness gap rather than an exploitable one: `AppNavigator` only exposes
the request list that renders `RequestCard` to owner/admin (staff see Schedule
only), so staff cannot currently reach it. The backend would reject the action
regardless. OPS-2A closes the client-side gap so the UI matches the backend
contract defensively.

**Final-QA correction (RBAC allowlist):** the initial OPS-2A slice used
`role !== 'staff'` for the manager gate on both surfaces. A final RBAC trace showed
the runtime role domain at these surfaces is `owner | staff | client | unknown |
null` (`AuthContext.role` is typed `string | null`; `getEffectiveRole` yields
`owner | staff | client | unknown`; `role` is `null` during bootstrap). For
`null`, `client`, and `unknown`, `role !== 'staff'` evaluates **true** — a
fail-open result. The negative gate was equivalent to owner/admin only because of a
separate `AppNavigator` fallback (client/unknown/null route to `ClientNavigator`,
which renders neither surface), not because of the gate itself. Relying on that is
fragile. Both surfaces now use an explicit fail-closed allowlist:
`const canManage = role === 'owner' || role === 'admin'`, applied consistently to
Approve, Decline, Assign, Change Staff, and the decline-reason input. Positive
staff-only gates (visit notes, Start/Complete Visit) are unchanged. Backend RBAC is
unchanged and remains authoritative.

### OPS-2A scope (implemented this slice — safe parity via existing contracts)
1. **Mobile Decline** on `RequestDetailScreen`, reusing the existing
   `reviewRequest(requestId, clientId, 'DECLINED', reason)` client call. Decline is
   exposed only for owner/admin (`canManage`) on a `PENDING_REVIEW` request,
   mirroring the backend's owner/admin-only sensitive transition. Optional internal
   decline reason (max 500 chars) is passed as the review reason. Error handling
   matches the other review handlers: 401/session-expiry → logout; 403/permission
   and 400 validation → inline error, no logout. Styled as an outlined danger button
   (secondary to the filled Approve action).
2. **RequestCard client-side role gating**:
   `const canManage = role === 'owner' || role === 'admin'` now gates the Approve /
   Assign / Change action blocks, matching `RequestDetailScreen` (fail-closed
   allowlist — see Final-QA correction above).

### OPS-2B / deferred (needs design or backend work — NOT in this slice)
- Verify Meet & Greet mobile action (adds new action/status handling).
- Full quote entry (no mobile client write path — NEEDS_DESIGN).
- Client quote acceptance (OPS-3).
- Admin cancellation decision (needs a new mobile API client fn; sensitive).
- Request-more-info (no approved status; NEEDS_DESIGN; `NEEDS_CLIENT_INFO` stays a
  design decision only).
- Decline/rejection email template (backend not present).

### Files changed (working tree only — not committed)
- `mobile/src/screens/RequestDetailScreen.tsx` — Decline state, handler, reason
  input, action button, confirmation modal, outlined-danger styles.
- `mobile/src/components/RequestCard.tsx` — `role` from `useAuth`, fail-closed
  `canManage` allowlist gate on the three action blocks.
- `mobile/__tests__/RequestCardRoleGating.test.tsx` (new — owner/admin see;
  staff/client/unknown/null fail-closed).
- `mobile/__tests__/RequestDetailDecline.test.tsx` (new — visibility/RBAC incl.
  client/unknown/null fail-closed + happy-path decline call).
- `mobile/__tests__/RequestDetailDeclineEmptyReason.test.tsx` (new).
- `mobile/__tests__/RequestDetailDecline403.test.tsx` (new).
- `mobile/__tests__/RequestDetailDecline401.test.tsx` (new).

### Verification (local, final contract QA)
- Full mobile Jest suite: **22 suites / 174 tests PASS** (includes the 5 OPS-2A
  suites, 22 tests, 7 of them new fail-closed role cases; no regression).
- `tsc --noEmit`: **clean** (zero errors).
- `git diff --check`: **clean** (only a benign LF→CRLF advisory on this doc).
- Confirmed no `IN_PROGRESS` and no `NEEDS_CLIENT_INFO` introduced in the changed
  source; no backend, Terraform, or infra change; `jest.setup.js` unchanged from
  HEAD.

### Test-harness note (jest-expo + React 19)
Under the jest-expo preset with React 19, a `setState` performed in the awaited
continuation of an async handler (e.g. after `await reviewRequest(...)`) is not
flushed to the rendered tree, and a single async-mutating render of
`RequestDetailScreen` leaves the shared renderer in a state that breaks the next
render in the same test file. The awaited continuation itself still executes, so
mock side effects (e.g. `logout` called / not called) remain observable. To work
within this constraint the Decline error-path and empty-reason tests each live in
their own file (one async-mutating render per file is the only reliable isolation
boundary), and the 403 case asserts the behavioral contract via side effects
(decline attempted, no logout) rather than the inline error text. No change was
made to `jest.setup.js` or the preset.


### Decline-reason visibility / privacy contract (final QA)
Traced the backend handling of the decline `reason` end to end
(`reviewRequest(..., 'DECLINED', reason)` → `POST /admin/review`):

- **Persisted:** yes — only inside the request record's `audit_log` array, as
  `audit_note.reason` (`src/backend/handlers/review_handler.py`). The separate
  structured `log_action` audit entry does **not** carry the reason.
- **Client-facing API:** `GET /client/requests` (`admin_handler.py`) runs every
  item through `sanitize_booking_for_role(item, 'client')`
  (`src/backend/common/auth.py`), which lists `audit_log` among `sensitive_fields`
  and nulls it for **both client and staff** reads. Owner/admin receive the full
  record. The reason is therefore **not** exposed to clients (or staff).
- **Email/notification:** the `DECLINED` branch of `handle_notifications` is a
  `pass` placeholder for both workflows; `get_rejection_email_body` is imported but
  **never invoked**. No decline email/notification is sent and the reason is never
  transmitted to the customer.
- **Classification:** the decline reason is **operator/internal-only** in current
  behavior. The mobile label "Why is this request being declined? (internal
  reason)" is therefore **accurate**; no mobile copy change was required.

**Web/mobile parity note (documented, not actioned):** the web
`AdminDashboard` labels the same field "Custom Message to Customer (Optional)" with
a "Decline & Notify" button, implying the reason is delivered to the customer. That
label **overstates** current backend behavior (no decline notification is sent).
Reconciling the web copy — or implementing an actual decline notification that
would make the reason client-visible — is a separate **NEEDS_DESIGN / backlog**
item, outside OPS-2A. No notification behavior was built in this slice. If decline
notification is ever implemented, the mobile "internal" framing must be revisited.


---

## OPS-2B — Remaining Mobile Request-Processing Parity (audit + bounded M&G slice)

Status: **IMPLEMENTATION_READY_FOR_REVIEW** — one bounded slice (mobile Meet &
Greet verification) implemented and fully verified locally; **not committed, not
pushed, not deployed.** No backend change, no new RequestStatus, no
`NEEDS_CLIENT_INFO`, no notification/calendar behavior, no production mutation.

Starting repository state: branch `main`, HEAD == `origin/main` ==
`6ea80db3db088773e790dda020da0273625dd957`, working tree clean before this task.

OPS-0 preserved: Request/Booking and Visit/JOB remain separate; no `IN_PROGRESS`;
`NEEDS_CLIENT_INFO` remains a design decision only; backend RBAC authoritative.

### Capability matrix (remaining capabilities)
A IMPLEMENTED_END_TO_END · B BACKEND_API_READY_MOBILE_UI_MISSING · C PARTIAL ·
D MISSING · E NEEDS_DESIGN.

| Capability | Backend | Mobile (before this slice) | Class |
|---|---|---|---|
| M&G requirement display | status + pet/client flags | status shown via StatusBadge (MEET_GREET_REQUIRED/MG_SCHEDULED/MG_COMPLETED labels) | A (via status) |
| M&G verification action | `/admin/review` VERIFY_MEET_GREET | **missing** | **B → A (this slice)** |
| M&G completed display | status MG_COMPLETED | shown via StatusBadge | A |
| Admin cancellation decision | `PUT /admin/cancel/decision` (owner/admin) | no mobile client fn / UI | B (deferred — see below) |
| Direct cancellation | `/admin/review` CANCELLED (owner/admin) | no mobile UI | B (deferred) |
| Client cancellation request handling | `POST /client/cancel` (client) | no mobile UI | D (out of OPS-2B admin scope) |
| Request more information | none | none | **E (NEEDS_DESIGN)** |
| Quote entry | no mobile write path | missing | E (deferred) |
| Quote editing | no mobile write path | missing | E (deferred) |
| Client quote acceptance | separate client flow | missing | E (OPS-3) |
| Decline notification | not sent today | n/a | E (NEEDS_DESIGN — see OPS-2A parity note) |

### Exact M&G contract (re-verified current source)
- `reviewRequest(requestId, clientId, 'VERIFY_MEET_GREET')` → `POST /admin/review`
  with `{request_id, client_id, status:'VERIFY_MEET_GREET'}`. The mobile client's
  existing `reviewRequest` already supports this (status is a free parameter) — **no
  new API client function** needed.
- Backend (`review_handler.py`): top role gate allows owner/admin/staff;
  VERIFY_MEET_GREET is **not** in the sensitive list, so the backend also permits
  staff. The branch runs **before** `is_valid_transition` (bypasses the state
  machine). It sets `CLIENT#METADATA.meet_and_greet_completed=true` (and PET if a
  `pet_id` is present) and, when `request_id` is supplied, transitions the request
  to `MG_COMPLETED` with an audit note. **No notification, no calendar side
  effect.** The response returns `{message, client_id, meet_and_greet_completed}`
  and does **not** echo the new request status.
- Idempotency: not guarded (bypasses transition validation); repeat calls re-set
  the already-true flags and append another `MG_COMPLETED` audit note. The mobile
  UI avoids repeats by hiding the action once the status is no longer
  MEET_GREET_REQUIRED / MG_SCHEDULED.
- Mobile data note: admin request reads return the raw REQ item (no pet/client M&G
  enrichment), so the only reliable M&G signal on mobile is the request **status**.

### Exact cancellation contract (re-verified; deferred this slice)
Three distinct actions — not interchangeable:
1. **Customer cancellation request** — `POST /client/cancel` (client role): sets
   `CANCELLATION_REQUESTED` + reason; no calendar/notification side effects.
2. **Admin cancellation decision** — `PUT /admin/cancel/decision` (**owner/admin
   only**): `APPROVE → CANCELLED` or `DENY → CANCELLATION_DENIED`. On APPROVE it
   cascades to JOB, **deletes Google Calendar events** (parent + child jobs), sends
   a **worker SMS via SNS**, and fires a **customer `VISIT_CANCELLED` notification**.
3. **Direct administrative cancellation** — `/admin/review` `CANCELLED` sensitive
   transition (owner/admin), which also deletes calendar + notifies.
Mobile `generatedContracts.ts` already defines `admin.cancelDecision` and
`client.requestCancellation` paths and the CANCELLATION_* status labels, but the
mobile API client has **no** cancellation function and there is no mobile UI.
**Deferred** because the admin decision has high, customer/worker-visible blast
radius (calendar deletion + SMS + VISIT_CANCELLED) and depends on a pre-existing
client-initiated `CANCELLATION_REQUESTED` state — not the smallest safe first slice.

### Request-more-information finding
No existing backend endpoint writes an internal/admin note or a client-visible
message on a request, and no flag or action provides "request more information".
`internal_notes`/`admin_notes` appear only in the `sanitize_booking_for_role`
redaction list (no writer). A safe mechanism cannot exist without either a new
RequestStatus (`NEEDS_CLIENT_INFO`, explicitly disallowed by OPS-0) or a new
backend write path plus client-visible delivery. Classification: **E — NEEDS_DESIGN**.
No new status introduced.

### Web/mobile parity findings
- Preserved the OPS-2A decline-notification parity note (web labels the decline
  reason "Custom Message to Customer" / "Decline & Notify" but the backend sends no
  DECLINED notification and redacts the reason from clients/staff). Unchanged this
  task; remains a separate NEEDS_DESIGN/backlog item. No notification work done.
- M&G: web verifies via `reviewRequest(..., 'VERIFY_MEET_GREET')` (owner/admin,
  labels "Mark M&G Complete"). Mobile now mirrors this with "Verify Meet & Greet",
  owner/admin-only.

### Selected OPS-2B slice — mobile Meet & Greet verification (why it is safe)
- Reuses the existing `/admin/review` VERIFY_MEET_GREET contract via the existing
  `reviewRequest` client — **no backend change, no new API client function, no new
  status**.
- **No external side effects** (no calendar, no notification, no SMS) — unlike the
  cancellation decision.
- **Owner/admin-only** on mobile via the explicit fail-closed allowlist
  (`role === 'owner' || role === 'admin'`), even though the backend also permits
  staff — the UI intentionally does not broaden permissions (OPS-0).
- Visibility gated on the request **status** (MEET_GREET_REQUIRED / MG_SCHEDULED);
  the action hides once MG_COMPLETED (prevents duplicate verification), and is
  reachable on mobile via the "All Active" filter → RequestDetail.
- Confirmation modal before the call; 401/session → logout; 403/400 → inline error,
  no logout. On success the screen reflects `MG_COMPLETED` locally.

### Deferred capabilities (not implemented this slice)
Admin/direct cancellation (B, blast radius), client cancellation request (D),
request-more-information (E/NEEDS_DESIGN), quote entry/editing (E), client quote
acceptance (E/OPS-3), customer payment / Stripe (out of scope), decline
notification (E/NEEDS_DESIGN).

### Files changed (working tree only — not committed)
- `mobile/src/screens/RequestDetailScreen.tsx` — M&G verify state, handler,
  footer action, confirmation modal, `isMeetGreetPending` gate, outlined-info
  styles. (M&G state itself already displays via the existing StatusBadge.)
- `mobile/__tests__/RequestDetailVerifyMeetGreet.test.tsx` (new — visibility/RBAC
  incl. staff/client/unknown/null fail-closed + state suppression + happy-path call).
- `mobile/__tests__/RequestDetailVerifyMeetGreet403.test.tsx` (new).
- `mobile/__tests__/RequestDetailVerifyMeetGreet401.test.tsx` (new).

### Verification (local, this task)
- Focused Verify-M&G: **3 suites / 13 tests PASS**.
- Full mobile Jest suite: **25 suites / 187 tests PASS** (no regression; prior
  baseline 22/174).
- `tsc --noEmit`: **clean**.
- `git diff --check`: **clean**.
- No `IN_PROGRESS`, no `NEEDS_CLIENT_INFO`, no backend/Terraform/infra change;
  `jest.setup.js` unchanged.


---

## OPS-3 — Client Booking / Quote Experience (audit-first)

Status: **PLAN_READY_FOR_REVIEW** — audit complete; **no implementation this task.**
No safe non-payment slice qualifies as "backend-ready, mobile-UI-missing" without
backend work, so OPS-3 stops at the plan. No commit, no push, no deployment, no
Stripe, no backend change.

> **OPS-3A quote contract — CONTRACT APPROVED (Matthew, 2026-10-03).** The follow-on
> commercial quote contract (canonical REQUEST/BOOKING ownership, QuoteStatus/
> PaymentStatus enums, client-safe projection, client acceptance authority with
> mandatory `expected_revision`/409 concurrency, revision/migration strategy,
> proposed API, and implementation slices) is specified in
> [petcare-hero-quote-contract.md](./petcare-hero-quote-contract.md). The
> product-contract approval gate is **CLEARED**; the document is contract-approved and
> **ready for bounded OPS-3A implementation planning/execution** under the project's
> normal release discipline (reviewed RC, tests, plan/apply separation, per-release
> Matthew approval). **Recommended next phase: OPS-3A.1** — backend quote contract +
> client-safe read (backend-only, no Stripe, no new RequestStatus, no production
> migration, Request/Visit separation preserved). OPS-3B (payment/Stripe) remains
> separately gated. No runtime implementation accompanied this contract-approval
> documentation turn. The mobile-first operational workflow above (OPS-0/1/2A/2B) is
> unchanged.

Starting repository state: branch `main`, HEAD == `origin/main` ==
`c03ae39742048322763d9e79bb57141c60e9f379`, working tree clean before this task.

### Quote / payment data model (source-verified)
- **PET metadata** (`PK=PET#{pet_id}`, `SK=CLIENT#{client_id}`) holds the quote:
  `quote_amount` (Decimal), `deposit_required`, `deposit_paid`, `payment_status`,
  `quote_sent_date`, `quote_accepted_date`, `quote_notes`, `internal_pricing_notes`.
  Written via `pet_handler` `editable_fields` on `PUT /admin/pets/{petId}`
  (owner/admin/staff — staff is stripped of `quote_amount`, `deposit_required`,
  `internal_pricing_notes`, `meet_and_greet_notes`).
- **REQ record** (`PK=REQ#{request_id}`, `SK=CLIENT#{client_id}`) holds the
  payment/Stripe fields: `payment_status`, `stripe_checkout_session_id`,
  `stripe_payment_url`, `stripe_payment_intent_id`, `stripe_customer_id`,
  `payment_amount_cents`, `payment_requested_at/by`, `payment_email_sent_at`,
  `payment_completed_at`. Written by the admin payment-session endpoint and the
  Stripe webhook.
- **Ambiguity (documented, not changed):** `payment_status` exists on **both** the
  PET (`Not Quoted`/`Quote Sent`/`Payment Pending`/`Accepted`/`Deposit Paid`/
  `Partially Paid`/`Paid in Full`/`Refunded`/`Waived`) and the REQ
  (`unpaid`/`payment_link_sent`/`paid`), with different vocabularies. Quote
  acceptance and payment are **conflated** in the PET `payment_status` field.
- **Client visibility:** `GET /client/pets` → `sanitize_pet_for_client` returns only
  non-commercial pet fields (no `quote_amount`/`payment_status`). `GET
  /client/requests` → `sanitize_booking_for_role(item,'client')` redacts pricing
  notes, and quote fields live on the PET, not the REQ, so they are absent anyway.
  **Clients cannot read the quote amount today.**

### Current approval gate (review_handler, exact)
For `APPROVED`/`BOOKED`, the handler reads the PET metadata. M&G block is skipped
when `current_status ∈ {QUOTED, QUOTE_SENT, MG_COMPLETED, QUOTE_NEEDED}`. Quote
block: `quote_amount = float(pet_metadata.quote_amount or 0)`;
`payment_status = pet_metadata.payment_status or 'Not Quoted'`; if
`quote_amount > 0 AND payment_status ∉ {Accepted, Deposit Paid, Paid in Full}` → 400
"Quote must be accepted and payment status updated...". So **"a quote exists"** =
PET `quote_amount > 0`; **acceptance states** = {Accepted, Deposit Paid, Paid in
Full}. **`APPROVED` means the tenant approved** (gated on the quote-accepted
precondition); it does **not** represent customer self-service acceptance — today
acceptance is recorded by an owner/admin editing the PET `payment_status`, not by
the client. Acceptance and payment are not cleanly separated.

### Owner/admin quote workflow (web — all IMPLEMENTED_END_TO_END)
On `CareCard.jsx`: edit `quote_amount`, set `payment_status` (incl. "Accepted"),
edit `quote_notes`/`deposit_paid` → `updatePet` (`PUT /admin/pets/{petId}`); send /
revise quote via `reviewRequest` `QUOTED`/`QUOTE_SENT` + re-edit; generate payment
link → `createPaymentSession` (Stripe); send payment email → `sendPaymentEmail`;
approve after acceptance → `reviewRequest APPROVED` (gated).

### Client quote experience (web + mobile)
No client-facing quote visibility, acceptance, decline, change-request, or payment
exists on **any** platform. Mobile `BookingsScreen`/`MyPetsScreen` contain no
quote/price/payment UI. The client pet-update endpoint (`PUT /client/pets/{petId}`)
enforces a strict field allowlist and **rejects** any quote/payment field, so there
is **no backend path for a client to accept a quote** today.

### Stripe boundary (sandbox-only; untouched)
`common/stripe_client.create_checkout_session` calls the real Stripe API
(`/v1/checkout/sessions`, mode `payment`) using `STRIPE_SECRET_KEY`; sandbox vs live
is a function of the configured key/env (`STRIPE_ENV`/`STRIPE_ENVIRONMENT`, default
`sandbox`). Admin payment-session → REQ `payment_status='payment_link_sent'`;
webhook `checkout.session.completed` (payment_type=booking) → REQ
`payment_status='paid'`. **Any payment-session work calls Stripe**, so a safe
non-payment slice must avoid that path entirely. OPS-3 can only progress
independently of Stripe for non-payment concerns.

### Request vs Visit/JOB boundary
Quote/payment state lives entirely on the REQ record (+ PET metadata) and never on
JOB records. Child JOBs are created by the async Job-creation Lambda triggered by
`review_handler` **only** on `new_status == 'APPROVED'` — i.e. at tenant approval
(which is gated behind quote-acceptance when a quote exists), after acceptance /
payment, before assignment. Boundary is clean; commercial state must not move into
Visit/JOB.

### Notification contract (actual sends)
Real templates: `REQUEST_RECEIVED`, `CUSTOMER_APPROVED` (client approval
confirmation, fired via `notify_event('CUSTOMER_APPROVED')` on APPROVED),
`VISIT_SCHEDULED`, `STAFF_ASSIGNED`, `VISIT_CANCELLED`, `VISIT_TIME_CHANGED`,
`WELCOME_INVITE_*`, `PAYMENT_LINK_EMAIL` (payment link, carries a Stripe sandbox
banner). There is **no** quote-ready, quote-revision, quote-accepted, or distinct
booking-confirmed template; `CUSTOMER_APPROVED` is the closest "confirmed" message.
Consistent with the OPS-2 finding that UI copy can overstate actual backend
notification behavior.

#### Delivery, ledger and duplicate-prevention contract (B1A, 2026-12-15)
Defects found in the CP3/CP6 `tog_and_dogs` acceptance (deployed cancellation
Lambda `861IQw…`): `VISIT_CANCELLED` went out as ONE Postmark message with the
customer, staff and admin addresses together in `To`; the ledger (PK
`NOTIF#<provider message id>`) therefore kept one row for three recipients; and the
duplicate check (and the payment-link rate limit) put `created_at`, the
`StatusIndex` range key, in a `FilterExpression`, which DynamoDB rejects, so every
check failed open.

Contract after B1A (`common/notifications/service.py`, `postmark_client.py`,
`ses_client.py`):
- One independently addressed message per intended recipient. The Postmark and SES
  adapters refuse any message with more than one recipient; no Cc/Bcc. Both the intended
  recipient and the actual destination (including `NOTIFICATION_TEST_RECIPIENT_OVERRIDE`)
  must be exactly one valid mailbox (`common/notifications/address.py`): bare address or
  display-name form; embedded lists (`,` `;` group syntax), malformed addresses and any
  control character (CR/LF header injection) are refused. Per-role
  preference flags, suppression, provider selection and the test-recipient override
  are unchanged (with the override, each message goes to the override address and the
  ledger keeps the intended recipient).
- One ledger row per recipient per attempt. Delivered rows keep PK
  `NOTIF#<provider message id>` (webhook correlation unchanged); other rows get a new
  uuid; a repeated provider id is never reused as a key.
- Window dedup (`STAFF_ASSIGNED`, `VISIT_SCHEDULED`, and `VISIT_CANCELLED` without a
  cycle id) queries `StatusIndex` with `created_at` in the key condition, paginates,
  and is scoped by tenant, request, event and recipient.
- `VISIT_CANCELLED` with a `cancellation_request_id` uses a per-recipient send claim
  (`NOTIFCLAIM#…`, conditional put, `expires_at` TTL). A retry of the same cycle sends
  only to recipients whose earlier attempt did not deliver; a concurrent attempt skips
  a recipient whose send is in flight; a new cycle id sends normally. If the claim
  cannot be written (storage or unexpected error) that recipient's email is withheld
  (ledger `failed`, `CLAIM_UNAVAILABLE`) and the others proceed. Each claim carries a
  unique owner token; finishing (`sent`/`released`) is conditioned on that owner and
  `pending`, so an expired execution cannot overwrite or release a newer one's claim.
  This is at-most-once per recipient and cycle in normal operation, not proven
  exactly-once: a crash after the provider accepts a message but before the claim is
  marked sent allows one resend after 10 minutes.
- Partial delivery returns `success: false` with "Email sent to N of M recipients."
  Messages are sanitized (no exception text).
- Recovery gap (not addressed in B1A): `cancellation_handler.py` ignores the
  `notify_event` result (only exceptions become warnings) and its replay/reconcile path
  does not resend notifications, so a withheld or failed recipient is visible only in the
  ledger; there is no operator retry. B1B now surfaces a sanitized
  `NOTIFICATION_FAILED`/`NOTIFICATION_PARTIAL` warning; an operator resend is still
  not available.

Validation: `tests/backend/test_b1a_notification_recipient_isolation.py` (moto table
with the deployed key schema plus a proxy that applies DynamoDB's key-attribute
filter rule, real Postmark payload builder, fake HTTP). Against unchanged `main`
`7ac66a0`: 15 failed, 2 passed (strict-proxy self-test and the single-recipient
regression). Review corrections (mailbox validation, claim-failure withholding, claim
ownership): 48 added cases; against the first B1A commit `d9e0a0c` the file gives
45 failed, 20 passed (the 17 original cases and 3 already-valid mailbox formats).
After the corrections: 65 passed; existing notification, ledger, webhook, quota and
payment-email suites pass. Not covered offline: real Postmark delivery and inbox
receipt; it needs a deployed acceptance run.

### Capability matrix
A IMPLEMENTED_END_TO_END · B BACKEND_API_READY_MOBILE_UI_MISSING · C PARTIAL ·
D MISSING · E NEEDS_DESIGN.

| Capability | Class | Notes |
|---|---|---|
| Owner enters quote | A | web `updatePet` |
| Owner edits quote | A | web `updatePet` |
| Owner sends quote | A | status `QUOTED`/`QUOTE_SENT` + edit |
| Client sees quote | **D** | redacted on all client reads |
| Client accepts quote | **E** | no backend path (client PUT allowlist blocks) |
| Client declines quote | **E** | no mechanism |
| Client requests quote change | **E** | no mechanism (same family as request-more-info) |
| Payment / deposit setup | A | web, Stripe sandbox |
| Payment status synchronization | A | Stripe webhook → REQ `payment_status` |
| Tenant final approval | A | `reviewRequest APPROVED` (gated) |
| Booking confirmation | C | `CUSTOMER_APPROVED` email; no distinct confirmed state |
| JOB generation after confirmation | A | review_handler Lambda on APPROVED |
| Mobile owner/admin quote display | D | `quote_amount` not on mobile REQ payload; only REQ-level `payment_status` badge is shown |

### Why there is no safe OPS-3A implementation slice this task
Every candidate requires backend work or Stripe, so none meets the implementation
gate (bounded, existing-backend, non-payment, no redesign, no new state, no
unresolved customer-facing semantics):
- **Client quote visibility** — the quote is redacted from every client read; a
  new/changed backend projection would be required. Not UI-only.
- **Client quote acceptance** — no backend endpoint accepts it (client PUT
  allowlist); needs a new backend write path and resolves the acceptance-vs-payment
  conflation (customer-facing semantics). Not UI-only.
- **Owner/admin mobile quote entry** — `quote_amount` is not on the mobile REQ
  payload (it is PET metadata, not enriched into admin request reads), and mobile
  has no admin pet-write client function; it would introduce commercial write
  semantics that touch the approval-gate precondition. Not clearly bounded/safe.
- **Payment / deposit / Stripe** — explicitly OPS-3B and Stripe-coupled; out of
  scope.

### Proposed OPS-3A (future — requires backend; NOT this task)
Non-payment quote visibility + acceptance parity, requiring backend work:
1. Expose a **read-only** quote projection to the client (quote amount, service,
   dates, quote status) via a client-safe read — a deliberate, reviewed change to
   `sanitize_*`/a new client read, since pricing is currently redacted.
2. A **client quote-acceptance endpoint** with a strict allowlist that records
   acceptance **without** conflating it with payment, writing a dedicated
   acceptance field/status rather than overloading PET `payment_status`.
3. Resolve the acceptance-vs-payment conflation as an explicit design decision
   (no `NEEDS_CLIENT_INFO`-style speculative status; align with existing
   `QUOTE_SENT`/acceptance semantics).
Then a mobile/web client UI can display and accept. This is a design + backend
effort, not a bounded mobile-only parity slice.

### Deferred OPS-3B (future — payment/Stripe)
Deposit/payment setup, payment-link generation, payment status sync, and any
client payment UI. Requires Stripe (sandbox→live is a separate approval) and is
explicitly out of scope here.

### This task
Audit and plan only. No files changed other than this planning document. No
backend/Terraform/mobile source change, no tests added, no Stripe interaction, no
production mutation.

## B2 visit execution rules (2026-12-16, source only)

Backend `common/visit_execution.py` is the single authority; `admin_handler` start/complete
call it with the server clock (UTC) and the business timezone `America/New_York`.

- Schedule per visit = business-local `occurrence_date` + window from
  `shared/constants/service-types.json` (MORNING 06:30-09:30, MIDDAY 10:30-15:30,
  EVENING 18:00-21:30). OVERNIGHT = 21:00 to 07:00 next day. No window, legacy, ANYTIME or
  AFTERNOON = the whole business day. DST is handled by the timezone rules.
- Start: refused before the window start (409 `VISIT_NOT_YET_STARTABLE`); during the window =
  `ON_TIME`; at or after the window end = allowed as `LATE` with a warning. `start_timing` is
  stored on the JOB and in the audit entry.
- Complete: needs ASSIGNED and a recorded `started_at` (409 `VISIT_NOT_STARTED`), including
  legacy single-visit bookings. Conditional write; a concurrent duplicate is an idempotent
  replay. Appends a `JOB_COMPLETED` audit entry. `started_at` / `completed_at` are tz-aware UTC
  and never overwritten.
- Refused: completed (`VISIT_ALREADY_COMPLETED`), cancelled (`VISIT_CANCELLED`), not assigned
  (`VISIT_NOT_ASSIGNED`), unreadable schedule (`VISIT_SCHEDULE_UNKNOWN`). Previously 400.
- Exact JOB selection, role and tenant checks are unchanged. No minimum duration, no overrides.
- Reads add `execution` (UTC instants + business-local labels) and `start_timing` per visit.
  Web `VisitExecutionPanel` and Android `RequestDetailScreen` read only these server values
  (`visitExecution.js/.ts`, shared case table `shared/fixtures/visit-execution-ui-cases.json`);
  device timezone is never used. The server re-checks every action.
- Open decisions (not implemented): whole-day rule for legacy/ANYTIME services; any cutoff
  for late starts (none applied); starting on a later date after a missed visit (allowed as
  LATE today); parent booking status wording while a visit is started.
  *(2026-12-17: the list above is preserved as written on 2026-12-16; the owner's decisions follow.)*
- Adopted owner decisions (2026-12-17), to be implemented in source on this PR:
  - Cancellation pending: a new start is refused (409 `VISIT_CANCELLATION_PENDING`); an
    already-started visit can still be completed. Cancellation APPROVE is refused while a visit
    is in progress (409 `CANCELLATION_VISIT_IN_PROGRESS`); DENY is unaffected.
  - ANYTIME and legacy: the whole business-local date, with the existing exact-visit identity
    rules for ambiguous legacy records.
  - Late starts: allowed and recorded (`LATE`, visible as "Late start") only through the
    scheduled business-local date. A service window that crosses midnight (fixed OVERNIGHT) may
    start until its configured end time on the following day (from the visit or the service
    configuration; not hardcoded). Later starts are refused (409 `VISIT_START_DATE_PASSED`); no
    automatic rollover and no bypass. Missed visits wait for the B4 correction workflow.
  - Terminology: a started visit shows as "In Progress" (display only; no stored status change).
  - Known limit: the parent cancellation check and the visit write are not one transaction (an
    atomic check needs `dynamodb:ConditionCheckItem`, not granted to the Lambda role); the APPROVE
    in-progress guard keeps a racing start from being cancelled mid-visit.

### B2 independent review round (2026-12-17, source only)

The "Known limit" bullet above is superseded: the read-based check was not equivalent to atomicity.

- **Start atomicity (review finding 1, OPEN until deployed with IAM):** Start is now one
  `TransactWriteItems` call: the conditional visit update plus a `ConditionCheck` on the parent
  booking (exists, same tenant tag, not `CANCELLATION_REQUESTED`, not `CANCELLED`). Nothing else is
  written. Offline (moto) tests cover both orderings: a request landing before the start's write
  aborts it with no partial write; a start that committed first blocks approval until the visit
  completes. **Dependency:** DynamoDB authorizes a `ConditionCheck` operand only with
  `dynamodb:ConditionCheckItem` (AWS "Using IAM with DynamoDB transactions"); the
  `dynamodb:TransactWriteItems` entry in `modules/iam/main.tf` grants nothing by itself. Smallest
  change: add `dynamodb:ConditionCheckItem` to the existing `dynamodb_access` statement (data table
  ARN only), applied as a separately approved IAM-only targeted change BEFORE any B2 admin deploy.
  Without it every Start fails with AccessDenied, so it blocks B2 merge/deploy readiness.
- **In-progress cancellation (finding 2):** APPROVE is refused before any booking write, calendar
  cleanup or notification while a linked visit is started and not completed
  (`CANCELLATION_VISIT_IN_PROGRESS`); an unreadable or malformed linked visit fails safe
  (`CANCELLATION_VISIT_STATE_UNKNOWN`). Visits come from the booking's `job_ids` (the same set the
  cascade uses); reads use the cascade's read path (eventually consistent). Completing the last visit
  while a cancellation is pending no longer rolls the booking up to COMPLETED, and the rollup status
  write is conditioned on the status it read, so a concurrent decision wins.
- **Start deadline (finding 3):** exclusive, at the later of the next business-local midnight and a
  cross-midnight window's configured end (America/New_York); tested 1 s before, at and 1 s after,
  including both 2026 DST changes and an overnight across the March change. A started visit may
  complete after midnight.
- **Malformed schedules (finding 4):** an unrecognized window id, a non-string window, a windowed
  service (`selectable_windows`) without its window, a window the service does not offer, or a fixed
  service with unreadable times is `VISIT_SCHEDULE_UNKNOWN`, never a whole day. Legacy services,
  ANYTIME/AFTERNOON and unknown historical services without a window keep the whole business date.
- **Midday window mismatch (finding 5, not changed):** `shared/constants/service-types.json` MIDDAY
  is 10:30-15:30 (also MORNING 06:30-09:30, EVENING 18:00-21:30). Booking forms (web `IntakeForm`,
  Android `IntakeScreen`), job `start_time` and canonical calendar timing use these values, and so
  does B2. The web owner dashboard (`AdminDashboard.jsx`, two label maps) and the web customer portal
  (`ClientPortal.jsx`) still show legacy labels: Morning 7-10 AM, Midday 10 AM-2 PM, Afternoon
  2-5 PM, Evening 5-8 PM. Non-canonical legacy calendar timing uses `WINDOW_START_HOURS` (Midday
  11:00). Android detail showed "Anytime" for a Midday visit (B1 A12). Effect at Eastern times on a
  MIDDAY visit date: 10:00 refused (not yet), 10:30 on time, 14:00 on time, 15:30 allowed with Late
  start. Owner decision needed on the customer-facing commitment before B3/B4 label fixes.
- **Other cancel/reset paths (not changed here, P1):** see the B2 cascade-path findings in the
  December 11 checkpoint §20.6.

### B2 cancellation read corrections (Codex review of `_visits_in_progress`, 2026-12-17, source only)

Supersedes the read-path and "missing visit" wording of finding 2 above.
- Each linked visit is read with a strongly consistent read. The linked set is `job_ids` plus a
  singular legacy `job_id` not already in it. A booking with neither (or an empty `job_ids`) is a
  genuine parent-only legacy booking and stays approvable.
- `CANCELLATION_VISIT_STATE_UNKNOWN` (409, before any write, audit, SMS, notification or calendar
  call) when: the booking has no verifiable owner; `job_ids` is not a list/set; an id is not a
  non-empty token (`[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}`, so no whitespace or key delimiter); a read
  fails; a read returns no item; or a visit's tenant tag is NULL, empty or malformed.
- A visit verifiably owned by another tenant is a confirmed unrelated record: it never blocks, and
  the cascade and calendar cleanup never change it. Client-facing messages name no tenant.
- The APPROVE decision write is additionally conditioned on the `job_ids` / `job_id` values the
  guard checked (or their absence), so a link added after the guard read is reconciled as
  `CANCELLATION_STATE_CHANGED` with nothing applied.
- Ordering: a start cannot commit while the booking is `CANCELLATION_REQUESTED` (the start
  transaction's parent `ConditionCheck`), and any start that committed before the request is seen by
  the strongly consistent read. Remaining races are listed in the PR #106 report; the default-mode
  cascade paths stay P1 (§20.6).
- **One linked-visit contract (final integrity review):** `common/visit_links.py` resolves a
  booking's visits as `job_ids` (stored order, duplicates removed) plus a distinct legacy `job_id`,
  the same set the job handler's idempotency guard uses. The APPROVE guard, the cancellation cascade
  (`require_existing`) and calendar cleanup all use it; previously the cascade and calendar cleanup
  ignored a `job_id` that was not in `job_ids`, so such a visit stayed open and a completed legacy
  single visit could lose its calendar event. Unverifiable links make the cascade write nothing and
  calendar cleanup keep every event. Default-mode cascade callers are unchanged.
- **Booking tenant pinned:** both decision writes are conditioned on the observed `company_id`
  (still the same value, or still absent for a legacy primary-tenant booking), so a concurrent
  retag applies nothing and no ownership is assigned to an untagged record.

### Android parity corrections (CP4/CP5 evidence)
- Verified on Android: owner cancellation denial (CP5), cancellation-pending visibility,
  staff Start/Complete (CP4), accepted-quote visibility.
- Not verified on Android: cancellation approval, cancellation submission, quote acceptance.
- B4 validation planning: evaluate native Android UI automation (Maestro or Espresso against
  the local SDK emulator) as part of B4; no framework installed yet. B3/B4 scope unchanged.
