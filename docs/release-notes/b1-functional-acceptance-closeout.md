# B1 Functional Acceptance Closeout (Togs & Dogs, 2026-12-16)

**Status:** `B1_FUNCTIONAL_ACCEPTANCE_CLOSED_WITH_DOCUMENTED_EXCEPTIONS` (owner-approved closeout).
**Pilot acceptance:** BLOCKED. **Ryan testing:** paused. **Rollback:** not requested.
**Source under test:** `main` `47d7046042ae33beb78604a075b73f84e2698f4b` (B1A #104 + B1B #105).
**Type:** documentation only. This record makes no code, infrastructure or production change.

Raw evidence (identifiers, timestamps per record, masked recipients, verifier output) stays in the
owner's local release record outside this public repository. This note keeps results, findings and
requirements only. No customer data, mailbox address or production identifier is recorded here.

## 1. What was tested

One synthetic two-visit booking (`WALK_20MIN`, Midday, consecutive future dates) in `tog_and_dogs`,
run through the B1 run sheet steps A1-A15 on web, Android (emulator, 1.0.0 (5)) and iPhone
(TestFlight internal, 1.0.0 (7)) with designated test personas. Each state change ran on one
platform; the others only refreshed and looked. A read-only verifier (18-19 checks) ran after the
state-changing steps. The customer mailbox was not accessed (privacy).

## 2. Results A1-A15

| Step | Result | Classification |
|---|---|---|
| A1 Customer submits booking | Pass (finding: no admin email for an existing-customer visit booking) | Passed |
| A2 Owner creates and sends quote | Pass (finding: quote send sends no customer email) | Passed |
| A3 Customer accepts quote | Pass | Passed |
| A4 Approve and assign staff | Pass via **web** approval; mobile approval blocked | Passed through workaround |
| A5 Duplicate approval | UI prevention observed; no duplicate sends verified; backend replay not executed | Partial (replay not executed) |
| A6 Staff starts and completes visit 1 with a note | Completion passed; note not submitted, so note persistence unverified; mandatory retest | Documented exception |
| A7 Customer requests cancellation | Pass | Passed |
| A8 Owner denies on iPhone | Pass (iOS navigation failure after the decision) | Passed |
| A9 Customer requests again (new cycle) | Pass | Passed |
| A10 Owner approves on web | Pass: remaining visit cancelled, its calendar event deleted, completed visit and event kept, one cancellation email each to customer, staff and admin | Passed |
| A11 Duplicate approval | UI prevention observed; no duplicate effects verified; backend replay not executed | Partial (replay not executed) |
| A12 History views | Backend data verified; presentation and history-visibility defects; mobile customer views not checked | Partial pass |
| A13 Inboxes | Provider delivery 6 of 6; inbox receipt 2 of 6 (staff and admin cancellation); full headers unverified; customer mailbox not accessed | Partial pass |
| A14 Tenant isolation | Pass: no cross-tenant references; other tenants unchanged in the run window | Passed |
| A15 Health | Pass: 0 Lambda errors across all 13 functions for the whole run window; no SMS or SNS alerts; no duplicate sends | Passed |

**Blocked:** mobile approval at the quote-sent stage (A4 path); pilot acceptance.
**Not executed or unverified:** backend approval replay (A5, A11); completion-note persistence (A6);
mobile customer views (A12); full email headers, customer mailbox and staff assignment inbox
placement (A13, N1).

## 3. Backend behavior verified

- Approval, assignment, exact-visit start/complete, cancellation request, deny, new request cycle and
  partial approval kept per-visit state correct: completed visit preserved with its timestamps and
  calendar event; remaining visit cancelled and only its event removed.
- Notifications: one ledger row per recipient and event, no duplicates, separate cancellation messages
  per role, all claims finalized, provider delivery confirmed for all six messages.
- Both cancellation cycles and both decisions are retained in the booking's embedded audit history.
- Tenant isolation held; 0 Lambda errors; staff SMS off.

## 4. Findings and required behavior (P1 unless stated)

Recorded under existing workstreams; no new tracker. Owners follow the
[delivery role assignment](../project-continuity/agent-operating-model.md).

### 4.1 Mobile approval and visit execution (B4, backlog item 14)
- **Mobile approval defect:** Approve is hidden at the quote-sent stage on Android and iPhone.
  Retest of mobile approval is mandatory.
- **Completion note (A6 exception):** the optional notes field sits outside the completion step.
  Make notes discoverable within completion; show pet, exact date and window; keep unsaved notes across
  background/resume. Mandatory completion-note retest before pilot acceptance.
- **Accidental completion correction:** investigate current support; recommend an owner/admin
  correction with reason, confirmation, audit history, tenant isolation and exact-occurrence
  protection; staff can request a correction; other visits, notes and calendar stay intact.
- **Exact-visit warning:** "An exact visit could not be identified safely" persists on valid
  multi-visit bookings, including after a cancellation denial and app restart. Keep exact-visit
  safety; remove the false warning.

### 4.2 Mobile lifecycle and navigation (B4) — pilot blocker
- iOS: back navigation fails after lock/unlock on a Care Card and after a cancellation decision;
  force-close is the only recovery. Android lock/unlock not yet validated.
- Regression coverage: iOS back button and swipe-back; Android back button and gesture; lock/unlock and
  background/foreground; navigation after approval, assignment, cancellation decisions, start and
  completion; owner, staff and customer; no internal route names (such as `AdminTabs`) shown; recovery
  without force-close; no duplicate mutations on resume. Android emulator lock/unlock testing in B4.
- **Bottom navigation safe-area** defects across roles (backlog item 19).
- **Version/build visibility** in the mobile app.

### 4.3 Web workflow (B3, backlog item 17)
- Quote save/send needs a refresh; approval leaves "Initializing" until refresh; Actions dropdown
  overlaps neighbouring rows; sidebar/queue counts disagree and drop to zero when switching views;
  no dedicated pending-cancellation queue; raw UTC timestamps in cancellation dialogs; native browser
  alerts in the customer cancellation flow.
- Customer cancellation: in-app confirmation, customer-safe reference, pet/service/remaining dates,
  clear statement that completed visits are preserved, tenant-configurable reviewer name, and
  promises that match implemented notifications.

### 4.4 Cross-platform operational parity, queues and history (B3 item 17, B4 items 14/18/19)
- Web, Android and iOS provide equivalent features, stages, filters and actions per authorized role;
  the owner can run daily operations from Android alone. Role permissions, tenant isolation and backend
  authority are preserved. One canonical capability matrix is completed in B3/B4 planning, before
  pilot acceptance.
- Queues: mobile and web filters use the parent booking status, so a partially completed booking never
  appears under Completed and leaves Assigned while a visit is still assigned. Required: visit-level
  states distinct from booking-level states; completed and cancelled visits independently discoverable;
  pending cancellation requests separate from cancelled history; counts computed independently of the
  selected queue, never a misleading zero while loading, and equal to destination results; no
  double-counting of bookings and visits.
- Mixed outcomes shown per date, e.g. "Partially Completed — Remaining Visit Cancelled" with each date's
  outcome, on owner, staff and customer views.
- Staff history: Today, Upcoming, Completed, Cancelled and All Visits (or equivalent), role-scoped.
  Customer views in chronological order.
- History preserves date, pet, service, window, staff, completion times and authorized notes, for later
  reporting and reconciliation (no compensation feature now).
- Mobile labels: pet name ("this booking" shown), visit window ("Anytime" shown for Midday) and payment
  ("Unpaid / Not Set" shown for no-payment bookings). Stored data is correct; these are display defects.
- Business-local readable dates and times; consistent terminology; platform-native navigation kept.
- Cross-platform regression tests for every lifecycle transition and queue count.

### 4.5 Notifications (existing notification workstream)
- **N2 (P1):** cancellation emails to staff and admin list all booking dates as cancelled, including the
  completed date, and use customer-oriented wording. The content is built from the booking's dates, not
  the cancelled visits. Required: content from the actual cancelled occurrences; completed and cancelled
  dates distinguished; recipient-appropriate templates and portal links; friendly service names
  ("20-Minute Walk"); isolation, tenant, idempotency and privacy controls kept; tests for partial and
  full cancellations.
- **N1:** staff assignment email delivered by the provider but inbox placement unconfirmed. Provider
  delivery portion closed.
- Quote-available email missing (quote send has no notification). Existing-customer booking sends no
  admin email.
- Customer email on a denied cancellation: product decision pending.
- Future email validation uses controlled test mailboxes; private mailboxes are not required.

### 4.6 Cancellation history (C1)
- The booking's top-level cancellation fields describe only the current cycle; a new request clears some
  decision fields and leaves the previous decision's time, actor and note in place. Request entries in
  the audit history carry no request id; separate audit records exist only for decisions; a cancelled
  visit's own history has no cancellation entry. The embedded audit history does retain both cycles.

### 4.7 Calendar (B4)
- B4-CAL-1 mobile calendar management (P1). B4-CAL-2 verification timestamps (P1; backend deploy
  separately gated). Remaining calendar items stay P2.

## 5. Verification debt

- Read-only verifier: its claim check reported 0 claims while 3 existed; fix after B1 and check claims
  directly until then. Its completion check includes the note requirement.
- Backend approval replay (retrying a decision against the API) not executed.
- Recipient privacy: full header inspection and controlled-mailbox validation for customer messages.

## 6. Deferred and unchanged

- Full visual redesign / design system: deferred P2. Operational parity stays P1.
- AI Daily Operations Briefing: backlog item 21, Draft PR #108, unchanged.
- Gates unchanged: `CP5_SAVED_PLAN_STATUS=NEVER_APPLY`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`;
  `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`. Every build, deploy, merge, production write and Ryan
  contact still needs explicit owner approval.

Task board and B2 readiness: [December 11 checkpoint §20](../project-continuity/december-11-delivery-checkpoint.md#20-b1-functional-acceptance-closeout-and-b2-readiness-2026-12-16).
