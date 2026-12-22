# Current Project State

**2026-12-17 Workspace and environment remediation (docs only, no production change):**
- **Workspaces:** the primary checkout is `<PETCARE_REPO_ROOT>` (on `main`). Task worktrees live under its `.worktrees\` or under `<WORKTREE_ROOT>`. No worktrees under `%TEMP%`, `%USERPROFILE%\Desktop` or OneDrive. Placeholders are defined in [workspace-and-environment-guide.md](../operations/workspace-and-environment-guide.md) §A.
- **Environments:** the legacy account named `usmissionhero-pet-sitting-app-dev` is **live production**; no PetCare Hero dev account exists; the destination production account is deployed and dormant, and the migration is paused.
- **Startup checklist and mapping:** [workspace-and-environment-guide.md](../operations/workspace-and-environment-guide.md).
- **Still outstanding:** the continuity pass for 2026-11-20 to 2026-12-15 (R1/R2 coordinated release, B1A/B1B merges, mobile builds) is recorded only in the owner's local release record; see the [December 11 checkpoint §13](december-11-delivery-checkpoint.md).
- **Gates unchanged:** `CP5_SAVED_PLAN_STATUS=NEVER_APPLY`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`. B2 merge and deploy remain blocked on `dynamodb:ConditionCheckItem`.

---

**2026-12-16 B1 functional acceptance closed with documented exceptions; pilot acceptance BLOCKED:** `B1_FUNCTIONAL_ACCEPTANCE_CLOSED_WITH_DOCUMENTED_EXCEPTIONS`.
- **What ran:** one synthetic two-visit `tog_and_dogs` booking through intake, quote, approval, assignment, visit execution, cancellation deny and approve, notifications and calendar on web, Android 1.0.0 (5) and iPhone 1.0.0 (7). Backend source `main` `47d7046` (B1A #104, B1B #105).
- **Backend held:** per-visit state, calendar cleanup of only the cancelled visit, one notification per recipient with no duplicates, tenant isolation, 0 Lambda errors.
- **Exceptions and blockers:** mobile approval blocked (approval done on web); completion note not met with a mandatory retest; iOS navigation failures; queue/history parity gaps; N2 cancellation email lists the completed date. Backend replay not executed; customer mailbox not accessed.
- **Ryan testing:** paused. **Rollback:** not requested. **Next:** owner decision on the B2 readiness review of Draft PR #106.
- Details: [B1 closeout record](../release-notes/b1-functional-acceptance-closeout.md); task board [December 11 checkpoint §20](december-11-delivery-checkpoint.md#20-b1-functional-acceptance-closeout-and-b2-readiness-2026-12-16).
- **Gates unchanged:** `CP5_SAVED_PLAN_STATUS=NEVER_APPLY`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`.

---

**2026-11-20 Owner direction: PILOT-FIRST (Togs & Dogs operational pilot by 2026-12-11):** `PILOT_FIRST_TOGS_AND_DOGS`.
- **Togs & Dogs (`tog_and_dogs`) is the first operational customer business, not the SaaS brand.** PetCare Hero is USMISSIONHERO's enterprise SaaS platform.
- **Priority:** Togs & Dogs end to end for Ryan and his team: intake, meet & greet, quotes, approval, staff assignment, visits, completion, cancellations, notifications and calendar. Android-first device validation with shared iOS compatibility; iPhone internal acceptance afterwards; no public App Store release.
- **`test_tenant_alpha` is internal test-only**, for approved regression or isolation testing. Alpha-specific UX, branding, demo and onboarding work stops.
- **Deferred until after pilot acceptance** (kept in the SaaS maturity and PetCare Hero brand backlogs): future-tenant onboarding, white-label templates, neutral-branding demos, self-service provisioning, enterprise commercialization.
- **Status:** most pilot workflows are implemented but not yet runtime-verified for `tog_and_dogs` on the current release; cancellation DENY is accepted on the owner path in Alpha only. Android pilot APK `cd5b800d-cd4f-428f-bead-fe0c4857efbb` is FINISHED (`.apk`, `38da4fb`, versionCode 4; not installed or distributed).
- **Pilot DONE** = verified complete workflows, correct permissions, usable mobile UX and Ryan/team handoff readiness.
- **Gates unchanged:** `CP5_SAVED_PLAN_STATUS=NEVER_APPLY`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`. Ryan testing, tenant changes, deployments and EAS builds still need explicit owner approval.
- Details, workflow acceptance matrix and critical path: [December 11 checkpoint §19](december-11-delivery-checkpoint.md#19-pilot-first-direction-togs--dogs-operational-pilot-owner-decision-2026-11-20).

---

**2026-11-19 WEB-CANCEL-1 web deployed and verified; PR #91 merged; Android pilot build queued:** `WEB_CANCEL1_DEPLOYED_VERIFIED_ANDROID_BUILD_PENDING`.
- **Source:** PR #91 (Android Requests-tab **Cancellations** filter and cancellation next-step copy; 5 mobile files; CI 5/5) squash-merged → **`main` = `38da4fbd0c0a4d9d61eb1257ca3560ae3cc7df10`**.
- **D-2 count-only recheck PASS** before the web deploy: `CANCELLATION_REQUESTED` request count 0 (table and `StatusIndex` active).
- **Web deployed (owner-approved, web-only):** build of `38da4fb`, 6 objects uploaded to `togs-and-dogs-prod-toganddogs-hosting` with `index.html` last, existing cache headers kept and nothing deleted; CloudFront `E35L00QPA2IRCY` invalidation `IDQVE58JYAN3B1QX7C1C9UCCTR` Completed. Live `index.html` `891671f9…` → `assets/index-MGDKmCuF.js`, `assets/index-BXp8LH8d.css`. Public SHA-256 6/6 match; Lambda errors (admin/cancellation/review) 0 and API 5XX 0 in the short post-deploy window. `RESULT=DEPLOYED_VERIFIED`. The web now includes WEB-CANCEL-1 (#72, #90), D-1 denial marker, W4 status presentation and the existing-pet selection UI behind its OFF flag. Rollback: restore the 4 overwritten root files from the W2C archive (`cp4b-web-w2c-7c1a8f1`, C: and D:) and invalidate; the 2 W2C hashed assets remain in the bucket.
- **Signed-in web smoke:** not yet run (Antigravity quota exhausted until 2026-11-24; owner-run read-only checklist available).
- **Android pilot build:** EAS `cd5b800d-cd4f-428f-bead-fe0c4857efbb` from `38da4fb`, profile `preview-production` (internal distribution, `EXPO_PUBLIC_APP_ENV=production`, pet selection OFF), versionCode 4. Status **IN_QUEUE**: no artifact yet, not installed or distributed.
- **Gates:** `CP5_SAVED_PLAN_STATUS=NEVER_APPLY`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`.
- Task board: [December 11 checkpoint §18](december-11-delivery-checkpoint.md#18-b-5b-6-completion-and-active-task-board-2026-11-18).

---

**2026-11-18 B-5 backend deployment & B-6 owner-path acceptance (`CP-5K`), WEB-CANCEL-1 UI fixes merged:** `BACKEND_DEPLOYED_B6_OWNER_PATH_ACCEPTED_WEB_NOT_DEPLOYED`.
- **B-5 deployed (owner-approved targeted apply of the exact reviewed saved plan, `0 add / 3 change / 0 destroy`):** `cancellation`, `review` and `admin` = `CodeSha256 861IQwFAXAIGW507wbNOgse3MCI12CIDbcsau8Ol5jc=` (source `c4488afc0285c5394c732697f9677051a942b4c6`), Active/Successful, LastModified 2026-11-18 ~01:06 UTC. The other 10 Lambdas remain `W6cqyudl…`. API `a022yxuiue` `prod` → `n40vai` and IAM `togs-and-dogs-prod-dynamodb-access` `v3` unchanged. `admin` now holds a restricted Stripe **test** key (CP-5K first-time policy, PR #89 checker; B-4 inspection PASS). Rollback archives (`admin` `GlA3mUtq…`, `W6cqyudl…`, web W2C) remain retained and hash-verified.
- **B-6 owner-path acceptance COMPLETE** in `test_tenant_alpha` against one synthetic REQUEST (`REQ#cp5kb6accept-20261118`): cancellation request, wrong-cycle `409 CANCELLATION_CYCLE_MISMATCH`, review guard `409 CANCELLATION_TRANSITION_NOT_ALLOWED`, DENY restoring `APPROVED`, idempotent replay. **K2 PASS `DENIED_EXPECTED`**; **0 Lambda errors** (cancellation/review/admin) in the observation window; **K3 PASS `CLEANED`** (REQUEST removed by one conditional delete); **one `CANCEL_DECISION_DENY` AUDIT record retained** under the immutable-audit policy. No notification, SMS, calendar, Stripe, job write or APPROVE occurred. The browser sequence (O1) was run once by Antigravity under owner authorization. Not covered (deferred): client-only portal path, role-boundary 403, cross-tenant, APPROVE/Checkout.
- **WEB-CANCEL-1 UI fixes:** PR #90 squash-merged → **`main` = `ef98088665e7c0cf30d6a77525519982ab5646e2`** (cancellation UI contrast, tablet layout, safeguards; 8 web files). Antigravity isolated (local, mocked) responsive/browser validation complete (owner-reported). **NOT DEPLOYED:** production web is still W2C `7c1a8f1`.
- **Gates:** `CP5_SAVED_PLAN_STATUS=NEVER_APPLY` (the old CP-5 plan); `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`.
- **Next:** D-2 fresh count-only recheck, then a bounded WEB-CANCEL-1 web deployment (owner-gated). Task board: [December 11 checkpoint §18](december-11-delivery-checkpoint.md#18-b-5b-6-completion-and-active-task-board-2026-11-18).

---

**2026-11-15 Backend release preparation CP-1 through CP-5J & continuity reconciliation (`CP-5M`):** `CP5_PLAN_REJECTED_STRIPE_CONFIG_DRIFT_SOURCE_CHECKER_MERGED_NOT_DEPLOYED`.
- **Latest completed source integration:** CP-5J, PR #84 (squash `e7f099214ac851b17d6bc909ea60fe0cf6bf0e78`, 2026-11-16T00:27:38Z, 4 files: an offline Terraform plan diff checker, its synthetic tests and its design doc). It is source only. Before it, PR #83 (squash `469e0e67622f1b71f079a5092a875b963a4b8cd5`, 2026-11-15T22:51:47Z) changed only `infra/prod/main.tf`, removing the `review` → `job` Terraform target dependency. Both had 5/5 CI `SUCCESS` and no independent human GitHub review. **`main` = `e7f099214ac851b17d6bc909ea60fe0cf6bf0e78`.**
- **Prepared release scope (unchanged):** curated targets `aws_lambda_function.cancellation`, `.review` and `.admin` from `main`. Candidate backend ZIP `source_code_hash` `861IQwFAXAIGW507wbNOgse3MCI12CIDbcsau8Ol5jc=`. D-1 requires `admin`.
- **Rollback safeguards (CP-2 – CP-5D):** cancellation rollback inventory and safeguards prepared (CP-2). The current `admin` artifact `GlA3mUtq…` is captured as a rollback archive (CP-3). The 11-object web baseline is preserved on two separate physical disks (CP-4B). An independent hash-verified copy of `W6cqyudl…` is on a separate disk (CP-5D). No restore was performed.
- **CP-5 targeted plan:** run exactly once.
  - Result: `0 add / 3 change / 0 destroy`, all in-place, with the candidate code hash matched.
  - It **also contained an unauthorized configuration change, `admin` `environment.variables.STRIPE_SECRET_KEY`**.
  - Classification `PLAN_COMPLETED_UNEXPECTED_DIFF`; CP-5F follow-up `UNEXPECTED_CONFIG_CHANGE_CONFIRMED`.
  - **`CP5_SAVED_PLAN_STATUS=NEVER_APPLY`.** The saved plan stays preserved and access-protected, and its contents are not recorded anywhere.
- **Stripe test-mode remediation:** policy **approved in principle** (owner). The test API key is rotated first; the webhook signing secret later, in a separate operational checkpoint; sandbox/test mode only.
  - **No rotation is authorized or performed.** Stripe Dashboard actions and credential handling stay owner-controlled.
  - The correct authoritative credential has **not** been established, and the mismatch is **not** remediated.
- **CP-5J checker:** 107 synthetic tests pass and 31/31 targeted mutation tests pass. It is tested on synthetic plan data only, **not production-validated**, and has never been run against a real plan.
- **Production is unchanged** from the B6-B1 baseline below. No CP-5 backend deployment, Terraform apply, AWS write, Stripe operation or credential access occurred.
  - The latest production functional acceptance is still W3-C2 (2026-10-27).
  - The coordinated backend-first release is **BLOCKED** until the Stripe configuration mismatch is resolved and a new targeted plan is separately approved.
- **Gates:** **`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`**; **`W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`**. B7 and B8 are not authorized.
- **`NEXT_RECOMMENDED_CHECKPOINT=CP-5K`:** owner-controlled Stripe test API credential rotation, preparation and approval gating only. It is not triggered automatically.
- Details: [December 11 checkpoint §17](december-11-delivery-checkpoint.md#17-backend-release-preparation-cp-1-through-cp-5j-b6-b2-through-2026-11-15) and the [CP-5J checker design](../planning/cp5j-terraform-plan-diff-checker.md).

---

**2026-11-13 Production baseline read-only verification (`B6-B1`) & documentation reconciliation (`B6-C1`):** `PRODUCTION_BASELINE_VERIFIED_READ_ONLY`.
- **Scope of verification:** owner-approved, read-only AWS metadata only (account `358604342897`, region `us-east-1`, profile `usmissionhero-website-prod`). No DynamoDB/production data, D-2 inventory, Terraform, code download, rollback capture, environment-variable/secret read, application API call or mutation.
- **Lambda (13 functions, all `python3.11`, handlers as defined in `infra/prod/main.tf`):** `admin` = `CodeSha256 GlA3mUtq3O0RJcdc3i2MQjwcbuo8aiv52ACvacQH99o=` (209,825 bytes, LastModified 2026-10-27T13:09:41Z); the other 12 (`intake`, `review`, `assign`, `job`, `google-auth`, `pet`, `cancellation`, `device`, `ses-feedback`, `postmark-webhook`, `stripe-webhook`, `platform`) = `CodeSha256 W6cqyudlRQF3Zw7uN2V42JzziwYITg8r5mCnsGdDAq4=` (178,814 bytes, LastModified 2026-10-22). `admin`, `review`, `cancellation`, `intake` and `job` have only `$LATEST` and no aliases.
- **API Gateway** `a022yxuiue` stage `prod` → deployment **`n40vai`**. **IAM** `togs-and-dogs-prod-dynamodb-access` default version **`v3`** (policy content not read).
- **Web:** bucket `togs-and-dogs-prod-toganddogs-hosting` (11 objects), CloudFront `E35L00QPA2IRCY` `Deployed`, alias **`toganddogs.usmissionhero.com`**; public `index.html` SHA-256 `cc453a6e…` matches the W2C record and references `assets/index-DrAWpyW_.js` / `assets/index-DEfFpwho.css` (W2C, source `7c1a8f1`). The recorded W2C deployment date (2026-10-08) is preserved; the live object timestamps read 2026-10-10 UTC — see [december-11-delivery-checkpoint.md](december-11-delivery-checkpoint.md) §16.
- **Ryan slice status (corrects earlier "merged-not-deployed" wording for these items):** the live 12-Lambda artifact `W6cqyudl…` is byte-identical to the retained rollback ZIP, whose 49 files match RC `b94455a` (`release/pr22-client-request-privacy-rc`) exactly. It contains the backend code of **Ryan O1 Overnight (`46bb6b8`), E3A child start (`e10a98e`), Ryan W1 Walk `WALK_20MIN` (`c51828e`) and R1 (`66d6cc3`) → `BACKEND_CODE_DEPLOYED`**. Runtime acceptance, customer use and Ryan testing are NOT verified or claimed. Slices A–C, C1, E1 and E2 backend presence was not individually re-verified.
- **Still NOT DEPLOYED:** Workstream 1 `pet_ids` validation/linking (PR #26/#27), all PR #78 scope (BE-CANCEL-1, D-1, R7E, web/Android changes), AC-9 diagnostics, W4 Option A web, and W3-B/W3-C1 outside `admin`.
- **Gates unchanged:** **`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`**; **`W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`**. D-2, AWS writes, Terraform, deployment, Android builds/distribution, Ryan testing, tenant changes and Stripe live remain NOT AUTHORIZED.
- **Corrections recorded:** client cancellation route is **`POST /client/cancel`**; production web host is `toganddogs.usmissionhero.com` (not `app.togsanddogs.com`). Rollback facts, backend-first cancellation compatibility, legacy DENY 409 behaviour and the curated-web `pet_ids` requirement are recorded in the checkpoint §16.

---

**2026-11-13 Full-stack source integration merged to `main` (`B5-B`) & post-merge reconciliation (`B5-C1`):** `FULL_STACK_PR78_MERGED_TO_MAIN_NOT_DEPLOYED`.
- **Merge:** Matthew issued an explicit structured Gate C3c `MERGE AUTHORIZATION` for **PR #78 only** (head `77e8ec8fbefe92134b829ebc9533c516af0f6262`, target `main`, `squash`, `delete_branch_after: no`, integration only; NOT deployment / AWS / Terraform / W1 activation / Stripe live / tenant changes / production or Ryan testing / mobile builds or distribution). After the separately approved B5-A non-force fast-forward of `integration/b2c-full-stack-verification` (`2ef5a1f43b256189860a9c5f97d87e274c338211` → `77e8ec8`, adding only the 12 B4/B4.1 docs files) and a passing 10-item pre-merge checklist, PR #78 was marked Ready and squash-merged via the GitHub PR merge API with an expected-head-SHA precondition: **`main` `8fe7fa78ad707ac67a05d29059d2771a9aa256c8` → `cac3cd6a82220353c1d48599b484368f78251033`** (2026-11-13T17:50:52Z; single parent; tree `f875c2c1583eba400a20ba3733f2e1c922077e90` identical to the approved head; **89 files**, +11,872 / −727). Approved CI evidence: run `43463005295` on `77e8ec8` — `backend`, `web`, `mobile`, `shared` `SUCCESS` + `GitGuardian` pass. `ci.yml` triggers on `pull_request` only, so no CI run exists on `main`. Merge attributed to the owner identity; no independent human GitHub review (independent ChatGPT source review only). Source branches retained. The authorization is consumed; no other PR is authorized for Ready, merge or closure.
- **Merged scope (source only):** PR #75 (B1-A backend test isolation + R7E `_legacy_parent_visit_window`), #76 (B1-B web lint + `PlatformTenantDetail.jsx` stale-response guard), #71 (BE-CANCEL-1), #72 (WEB-CANCEL-1), #73 (D-1), #77 (B2-A), #46/#67/#68/#69 (Android workflow, S1 quote editor, `owner | admin | staff` visit Start/Complete, S2 cancellation decisions + D-4), and the B4/B4.1 continuity docs. Zero Terraform, API route, CI, EAS or app-config changes.
- **Owner decisions in force:** `CONSOLIDATED_PR78_INTEGRATION_STRATEGY=APPROVED` (now executed); `LEGACY_MULTIDAY_CALENDAR_DECISION=OPTION_3A_SELECTED` (retain `WINDOW_START_HOURS` estimated start times in `src/backend/common/google_calendar.py`; no code change); `PILOT_CONVERGENCE_PLANNING_SCOPE=FULL_CONVERGENCE_PLANNING_ONLY`.
- **NOT DEPLOYED.** Production is unchanged from the 2026-10-27 record below (`admin` `GlA3mUtq…`, other 12 Lambdas `W6cqyudl…`, API stage `n40vai`, Web `7c1a8f1`, mobile `bf9f80d` builds; recorded, not re-verified against AWS). The latest completed production milestone remains `W3C2_FUNCTIONAL_ACCEPTANCE=COMPLETE` (2026-10-27).
- **Gates unchanged:** **`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`**; **`W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`** (an untargeted apply would now also ship the full merged PR #78 backend scope). D-2 production inventory, AWS reads/writes, `terraform plan`/`apply`, backend/web deployment, Android EAS build, Play/TestFlight distribution, Ryan testing, tenant changes, and Stripe live are **NOT AUTHORIZED**.
- **Superseded Draft PRs:** read-only B5-C audit found #75, #76, #77, #71, #72, #73, #46, #67, #68, #69, #74, #62 and #43 represented in or intentionally superseded by `main`; #45's inactive advisory-baseline policy is NOT in `main` and needs a separate owner decision. No PR was closed. See [december-11-delivery-checkpoint.md](december-11-delivery-checkpoint.md) §15.
- **December 11 pilot:** **AT RISK — RECOVERING** until pre-deploy verification, W1/backend release-scope, deployment, Android build/distribution and acceptance gates complete. See [december-11-delivery-checkpoint.md](december-11-delivery-checkpoint.md) §4.2, §5, §13.

---

**2026-11-12 Full-stack release-candidate source integration & gate reconciliation checkpoint (`B4`):** `FULL_STACK_RC_PR78_SOURCE_ACCEPTED_NOT_MERGED_NOT_DEPLOYED`. Full-stack integration candidate **Draft PR #78** (`2ef5a1f43b256189860a9c5f97d87e274c338211`, branch `integration/b2c-full-stack-verification` → `main` `8fe7fa78ad707ac67a05d29059d2771a9aa256c8`, tree `d98fe26f549f551e0667c792013be4e731c7635c`, 86 changed files, **5/5 GitHub Actions CI checks `SUCCESS`** in workflow run `43359979814`) combines:
- **Backend/Web CI & Cancellation Stack (Draft PR #77 `16471f858062f20ec3814e22a5cae76524d0a94b`):**
  - **PR #75 (`b91e8ccf73ba2c1223957069c626c4c0029c3f7d`, `B1-A`):** Backend test isolation (`74` baseline CI failures → `0` failures; `2,474 passed`) plus R7E `_legacy_parent_visit_window` in `src/backend/handlers/job_handler.py` so legacy (non-canonical) multi-day child `JOB`s inherit valid parent `visit_window` values without inventing clock times or overwriting canonical occurrence windows.
  - **PR #76 (`2d69045d9bd50e3a6f3f4cee0c4b8fd80ffcdd79`, `B1-B`):** Web ESLint baseline remediation (`54` errors → `0` errors / `6` warnings), staff RBAC test alignment, and request-sequence stale-response protection in `web/src/components/PlatformTenantDetail.jsx`.
  - **PR #71 (`ccf2d8460bde909e1bb63d812f360de1f62ecf8e`, `BE-CANCEL-1`):** Atomic `PUT /admin/cancel/decision` decision gate (`ConditionExpression "#stat = :requested"`), server-generated `cancellation_request_id` cycle identity, D1 Option A `DENY` restoration to verified prior `APPROVED`/`ASSIGNED` without job cascade or notification, `require_existing=True` missing-job cascade guard in `src/backend/common/cascade.py`, and `POST /admin/review` cancellation-state (`409 CANCELLATION_TRANSITION_NOT_ALLOWED`) + `VERIFY_MEET_GREET` tenant-ownership guards in `src/backend/handlers/review_handler.py`. See [BE-CANCEL-1 release note](../release-notes/be-cancel-1-cancellation-decision-safety.md).
  - **PR #72 (`56174ce7a947a83e41cf44ea0ac68e1e3bf0eb3c`, `WEB-CANCEL-1`):** Replaces the web `AdminDashboard.jsx` `Cancel = DENY` `window.confirm` bug with an explicit Approve/Deny cancellation modal that requires and forwards `cancellation_request_id` to `PUT /admin/cancel/decision` and reconciles `MasterScheduler.jsx`.
  - **PR #73 (`6f1c60ad2e32cb1ad06622d277cd0bf4cb50b287`, `D-1`):** Derived client-safe `cancellation_denied: true` and UTC-normalized `cancellation_denied_at` projection in `src/backend/common/auth.py` (`GET /client/requests`) and non-blocking notice in `web/src/components/ClientPortal.jsx`. See [D-1 release note](../release-notes/d1-client-denial-marker.md).
- **Integrated Android Workflow Stack (through Draft PR #69 `e4040ef040cd49fb05bd3ba09b7999475f765ea5`, B2-B source-review `ACCEPTABLE`):**
  - **PR #46 (`06ee9d628ac57d1a988e264ec74c26fe41174125`):** M&G prerequisite recovery, explicit `READY_FOR_APPROVAL` action, exact child-visit selection, and per-child in-memory draft notes. See [Android booking workflow tracker](../release-notes/android-booking-workflow-remediation.md).
  - **PR #67 (`d60b1b203782c7b99382e2cfd525b96757dd720c`, `S1` + `S1-R1`):** Owner/admin mobile `DRAFT` quote editor (`PATCH /admin/requests/{id}/quote`, `POST /admin/requests/{id}/quote/send`) with S1-R1 authoritative `GET /admin/requests/{id}` hydration and client-side stale check — superseding `#46`'s web-only `QUOTE_NEEDED` handoff. See [Android S1 release note](../release-notes/android-s1-admin-quote-editor.md).
  - **PR #68 (`257e045fe15095c981a08b6345efd076ee80ba3f`, `A-1`):** Expands Android visit `Start`/`Complete` (`const canExecuteVisits = role === 'owner' || role === 'admin' || role === 'staff'` in `mobile/src/screens/RequestDetailScreen.tsx`) from staff-only to `owner | admin | staff`, superseding `#46`'s staff-only execution boundary and matching backend `POST /admin/job/start` and `POST /admin/job/complete`.
  - **PR #69 (`e4040ef040cd49fb05bd3ba09b7999475f765ea5`, `S2` + `D-4`):** Owner/admin mobile cancellation decision panel (`PUT /admin/cancel/decision`) with D-4 `cancellation_request_id` cycle forwarding, `ApiError.code` handling, and `O-1 = A` `DENY` restoration verification (`APPROVED`/`ASSIGNED`). See [Android S2 release note](../release-notes/android-s2-cancellation-decisions.md).
- **Verified API Route Contract (`modules/api/main.tf`; zero Terraform/route changes in PR #78):**
  - `PUT /admin/cancel/decision` → `cancellation` Lambda (**canonical owner/admin cancellation decision path**; `POST /admin/review` rejects cancellation-state transitions with `409 CANCELLATION_TRANSITION_NOT_ALLOWED`).
  - `POST /client/cancel` → `cancellation` Lambda (client cancellation request; body `request_id`, `client_id`, `reason`). *(Corrected in B6-C1, 2026-11-13: previously listed as `POST /client/requests/{requestId}/cancel`; see `modules/api/main.tf` resource `client_cancel`.)*
  - `POST /requests` (public intake → `intake` Lambda); `POST /client/requests` (authenticated client intake → `intake` Lambda); `GET /client/requests` (client booking list with D-1 projection → `admin` Lambda).
  - `GET /admin/requests`, `GET /admin/requests/{requestId}`, `PATCH /admin/requests/{requestId}/quote`, `POST /admin/requests/{requestId}/quote/send`, `POST /admin/requests/{requestId}/external-payment`, `POST /admin/job/start`, `POST /admin/job/complete` → `admin` Lambda; `POST /admin/review` → `review` Lambda; `POST /admin/assign` → `assign` Lambda.
- **Two Distinct `W1` Concepts & Unchanged Deployment Gate:**
  - **Workstream 1 (`W1`) — Canonical Existing-Pet Association (`pet_ids`)** (PR #26 `429f3b9`, [w1-canonical-request-pet-association.md](../release-notes/w1-canonical-request-pet-association.md)): all-or-nothing `resolve_owned_pet_ids` validation in `intake_handler.py`/`pet_profile.py` and canonical `PET#` linking in `job_handler.py`.
  - **Ryan Slice `W1` — Canonical 20-Minute Walk (`WALK_20MIN`) Scheduling Windows** (`c51828e`, [ryan-w1-walk-canonical-scheduling-windows.md](../release-notes/ryan-w1-walk-canonical-scheduling-windows.md)): `MORNING`/`MIDDAY`/`EVENING` single-window selection, deterministic UUIDv5 child `JOB` IDs, and deterministic `td<uuid_hex>` Calendar event IDs.
  - **Gate:** **`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`**; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`. Neither W1 concept is authorized for production deployment.
  - *(B6-B1 factual update, 2026-11-13: Ryan Slice `W1` Walk backend code is `BACKEND_CODE_DEPLOYED` in the live 12 non-admin Lambda artifact — see the 2026-11-13 B6-B1 entry above. Workstream 1 `pet_ids` validation/linking remains NOT DEPLOYED. The gate is unchanged; reconciling its wording with this finding is an open owner decision and no approval is inferred.)*
- **Proposed Merge Strategy & Remaining Owner Gates (Initial B4 Snapshot — 2026-11-12; see B4.1 Update below):**
  - **Proposed Consolidated Merge Strategy (NOT merge authorization):** Consolidating integration via verified full-stack Draft PR #78 (and this stacked B4 documentation reconciliation) avoids intermediate red-CI states and repeated conflict resolution across 9 component Draft PRs. Any PR Ready conversion or merge still requires Matthew's explicit structured Gate C3c `MERGE AUTHORIZATION` block.
  - **Legacy Multi-Day Calendar Event Format (`LEGACY_MULTIDAY_CALENDAR_DECISION=PENDING` at initial B4 snapshot; updated to `OPTION_3A_SELECTED` in B4.1 below):** At initial B4 snapshot, owner choice was pending between **Option 3A** (estimated start time `08:00`/`11:00`/`14:00`/`17:00` `America/New_York` from `WINDOW_START_HOURS` in `google_calendar.py`, as currently coded in PR #78) and **Option 3B** (label-only all-day events for legacy multi-day children, requiring a bounded `google_calendar.py` update before `job` Lambda deployment).
  - **Explicitly NOT AUTHORIZED:** `D-2` production cancellation inventory, AWS read/write checks, `terraform plan`/`apply`, backend/web production deployment, W1 activation, Android EAS build, Play/TestFlight distribution, Ryan testing, tenant changes, and Stripe live mode. See [december-11-delivery-checkpoint.md](december-11-delivery-checkpoint.md).
- **2026-11-13 Owner Planning Decision Update (`B4.1`):**
  1. **Consolidated PR #78 Integration Strategy APPROVED; `MERGE AUTHORIZATION` NOT ISSUED (`CONSOLIDATED_PR78_INTEGRATION_STRATEGY=APPROVED`; `MERGE_AUTHORIZATION=NOT_ISSUED`):** Matthew approved the consolidated integration strategy using PR #78 plus the reconciled B4/B4.1 documentation. No PR Ready conversion or merge is authorized until Matthew issues an explicit structured Gate C3c `MERGE AUTHORIZATION` block.
  2. **Legacy Multi-Day Calendar Event Format — Option 3A SELECTED (`LEGACY_MULTIDAY_CALENDAR_DECISION=OPTION_3A_SELECTED`):** Retain the current estimated-start-time behavior (`WINDOW_START_HOURS` in `src/backend/common/google_calendar.py`: `08:00`, `11:00`, `14:00`, `17:00` `America/New_York` with note `⏰ Estimated from booking window`), without any new Calendar code change.
  3. **Full Pilot Convergence Chosen for PLANNING ONLY (`PILOT_CONVERGENCE_PLANNING_SCOPE=FULL_CONVERGENCE_PLANNING_ONLY`):** Release planning targets full pilot convergence across backend, web, and Android rather than a cancellation-only slice, for **planning only**.
  4. **`W1_PRODUCTION_RELEASE_AUTHORIZED=NO` Remains UNCHANGED:** Both Workstream 1 (`pet_ids` canonical existing-pet association, PR #26 `429f3b9`) and Ryan Slice `W1` (`WALK_20MIN` canonical scheduling windows, `c51828e`) remain **NOT AUTHORIZED** for production deployment (`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`).
  5. **Execution & Production Gates Remain NOT AUTHORIZED:** AWS/Terraform/D-2 inventory checks, backend/web deployment, Android EAS builds/distribution, Ryan testing, tenant changes, and Stripe live mode remain **NOT AUTHORIZED**.
- *(Supersession note — 2026-11-13: This 2026-11-12/B4.1 entry is preserved as the pre-merge record. Item 1's `MERGE_AUTHORIZATION=NOT_ISSUED` was updated to issued-and-executed for PR #78 only; PR #78 is now squash-merged to `main` at `cac3cd6a82220353c1d48599b484368f78251033` (NOT deployed). See the 2026-11-13 entry above.)*

---

**2026-10-29 Android workflow development checkpoint:** `ANDROID_BOOKING_WORKFLOW_LOCAL_DRAFT_NOT_RELEASED`. Scoped local fixes restore M&G verification-to-separate-approval, explain quote/profile handoffs, expose exact-child visit selection with safe refresh, and correct confirmation labels/copy. Staff-only Start/Complete is preserved. No backend, permission, payment, service/window, build, distribution or production change. Profile/account breakage on a particular device remains unproven; owner-operator UX is a separate product decision. See [the remediation and acceptance tracker](../release-notes/android-booking-workflow-remediation.md). PR43/44/45, historical RC impairment and canonical merge gates remain separate; no inactive policy exception is applied. Earlier dated deployment outcomes below remain unchanged.
*(Supersession note — 2026-11-12: This 2026-10-29 entry is preserved as the historical record for standalone PR #46 `06ee9d6`. In the integrated stack on Draft PR #78 `2ef5a1f`, PR #67 `d60b1b2` supersedes the web-only `QUOTE_NEEDED` handoff with the mobile owner/admin `DRAFT` quote editor, PR #68 `257e045` supersedes staff-only Start/Complete by enabling `owner | admin | staff` visit execution via `const canExecuteVisits` in `mobile/src/screens/RequestDetailScreen.tsx`, and PR #69 `e4040ef` adds mobile owner/admin cancellation decisions with D-4 `BE-CANCEL-1` compatibility; see the 2026-11-12 section above.)*

---

**Last Updated:** 2026-10-27 (acceptance) — **W3-C2 MANUAL_EXTERNAL FUNCTIONAL ACCEPTANCE COMPLETE for the approved single full-settlement scenario.** `W3C2_FUNCTIONAL_ACCEPTANCE=COMPLETE` (single-settlement scenario only). An owner-authorized live production transaction ran against an isolated synthetic REQUEST on internal `test_tenant_alpha` (no customer/Ryan data; no `client_email`): authenticated owner POST → **HTTP 201 RECORD_CREATED**; REQUEST `PAYMENT_LINK_SENT → PAID`, `amount_paid_cents=1000`, `payment_summary_revision=1`, `payment_completed_at=2026-10-27T17:29:36Z`; exactly one `PAYMENT_SETTLED`/`MANUAL_EXTERNAL` PAYMENT_EVENT; one `EXTERNAL_PAYMENT_RECORDED` audit entry; **runtime `dynamodb:TransactWriteItems` succeeded** (atomic two-item commit) — proving the runtime IAM grant and the serialization-boundary fix end-to-end in production; CloudWatch **0 Lambda errors / 0 throttles** over the window. This is the single full-settlement path ONLY — the expanded T1–T7 matrix was **not** run live and remains covered only by offline suites. Cleanup: **two provenance-conditional DeleteItem** ops removed the synthetic PAYMENT_EVENT and REQUEST (`REQ#w3c2accept-20261027` partition now Count=0); the one **immutable `EXTERNAL_PAYMENT_RECORDED` audit entry is retained** (Count=1); the pre-existing Alpha client and tenant metadata were untouched. Rollback baseline `1EPLbycK…` remains retained in two independently hash-verified copies on separate physical disks. Owner gates unchanged and preserved: `RYAN_TESTING_AUTHORIZED=NO`, Stripe live blocked, no tenant changes, `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`, `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`. The 2026-10-27 deployment section and 2026-10-24 route deployment below remain valid history. See the W3-C2 release note `docs/release-notes/w3c2-manual-external-payment-route.md` (2026-10-27 §(c) functional acceptance).

---

> *(Historical note: The 2026-10-27 deployment paragraph immediately below records the state prior to the live single-settlement functional acceptance test completed later on 2026-10-27; its `W3C2_FUNCTIONAL_ACCEPTANCE=PENDING` disposition was superseded by `W3C2_FUNCTIONAL_ACCEPTANCE=COMPLETE` in the 2026-10-27 acceptance entry above.)*

**2026-10-27 (deployment):** **W3-C2 TransactWriteItems serialization fix DEPLOYED to the production admin Lambda** (admin-only targeted Terraform apply). `main == origin/main == 263b3e744a2815f0d9da781b2589ce643d2750f6` (PR #40 squash-merged). **TECHNICAL_DEPLOYMENT=COMPLETE; INFRASTRUCTURE_VERIFICATION=COMPLETE; FUNCTIONAL_ACCEPTANCE=PENDING.** The admin Lambda advanced `CodeSha256 1EPLbycKQSFOwH58Y7c5xGU+eG/Ht8qNS7pxkoFdBKk= → GlA3mUtq3O0RJcdc3i2MQjwcbuo8aiv52ACvacQH99o=` via `terraform apply -target=aws_lambda_function.admin` of a reviewed `0 add / 1 change / 0 destroy` plan (only `source_code_hash`/`last_modified` changed). Verified post-apply (account `358604342897`): admin `GlA3…` Active/Successful; the **other 12 Lambdas remain on `W6cqyudl…`** (W1 intake stays DORMANT); IAM `togs-and-dogs-prod-dynamodb-access` default **v3** unchanged (still includes `dynamodb:TransactWriteItems`, Resource scoped to the app table + `/index/*`); API Gateway `a022yxuiue` stage `prod` deployment **`n40vai`** unchanged; targeted convergence plan = **No changes** (`-detailed-exitcode` 0, zero residual drift). Pre-apply, the prior admin artifact `1EPLbycK…` was captured as a rollback baseline into **two independently hash-verified copies on separate physical disks** (abstract labels ROLLBACK-PRIMARY / ROLLBACK-SECONDARY), each with a secure retention manifest and recovery procedure in non-repo, non-OneDrive storage; both reverified immediately before apply. CloudWatch over the recent window showed **0 errors, 0 throttles, 0 invocations** for the admin Lambda — consistent with a deployed-but-not-yet-exercised route and **NOT** evidence of functional acceptance. **`W3C2_FUNCTIONAL_ACCEPTANCE=PENDING`: the runtime `dynamodb:TransactWriteItems` grant has NOT yet been proven by an authorized live transaction** — no live external-payment settlement has been recorded and no production payment transaction performed. Owner gates unchanged and preserved: `RYAN_TESTING_AUTHORIZED=NO`, Stripe live blocked, no tenant changes, `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`, `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES` (any untargeted apply would sweep all 13 Lambdas to `GlA3…` and activate W1 — prohibited). The 2026-10-24 section below records the original W3-C2 route deployment and remains valid history. See the W3-C2 release note `docs/release-notes/w3c2-manual-external-payment-route.md` (2026-10-27 checkpoint).

---

**2026-10-24 (prior):** **W3-C2 MANUAL_EXTERNAL payment route TECHNICALLY DEPLOYED to production** via three separately-authorized targeted Terraform applies (Phase A IAM → Phase B admin Lambda → Phase C API route/deployment/stage). `main == origin/main == ef39b178d2ac3b255246174b739952892fd0bea1` (PR #33 route source + PR #34 docs + PR #35 fingerprint/ARN-decoupling, all squash-merged). **TECHNICAL_DEPLOYMENT=COMPLETE; FUNCTIONAL_ACCEPTANCE=PENDING** (no live external-payment settlement has been recorded; no production payment transaction performed). Verified post-deploy state (account `358604342897`, during Phase C with valid SSO): IAM policy `togs-and-dogs-prod-dynamodb-access` default **v3** — now **includes `dynamodb:TransactWriteItems`** (`W3C1_TRANSACTWRITE_IAM_PRESENT=YES`; v2 retained for rollback); admin Lambda `CodeSha256 1EPLbycKQSFOwH58Y7c5xGU+eG/Ht8qNS7pxkoFdBKk=` (carries the W3-C2 route + W3-C1 adapter), Active/Successful; the **other 12 Lambdas remain on `W6cqyudl…`** (W1 intake behavior stays DORMANT — not deployed); API Gateway `a022yxuiue` stage `prod` cut over to new deployment **`n40vai`** (prior `hhryhc` destroyed by create-before-destroy replacement); live route **`POST /admin/requests/{requestId}/external-payment`** present, `authorization=COGNITO_USER_POOLS` (authorizer `r0gk6r`), `AWS_PROXY`→admin, plus unauthenticated `OPTIONS` CORS preflight; `TENANT_RESOLUTION_MODE=multi` unchanged. Targeted Terraform convergence after each phase = **No changes** (zero residual drift); in the first hour **no CloudWatch error datapoints were observed** (admin Lambda Errors/Throttles and API prod 5XXError) — consistent with a deployed-but-not-yet-exercised route, since `W3C2_FUNCTIONAL_ACCEPTANCE=PENDING`. The current `main` backend artifact builds **`1EPLbycK…`** (this superseded the earlier pre-PR#34/#35 planning estimate `58C9Bl…`, which was never deployed). Because all Lambdas build from one shared backend ZIP, the admin artifact `1EPLbycK…` **includes the W3-C1 adapter and the W3-B payment-domain code it depends on** — these are present and reachable only via the admin Lambda's W3-C2 route; the other 12 Lambdas remain on `W6cqyudl…` and do **not** carry this active path. Historical note: the prior OPS-3A.3 narrative hash `gBjdlXDUn0…` and the pre-W3-C2 deployed baseline `W6cqyudl…` (PR #22 privacy release) are retained below as history. `W3C2_DEPLOYED=YES`; `W3C2_RUNTIME_ENABLED=YES`; `W3C2_FUNCTIONAL_ACCEPTANCE=PENDING`. **W1 intake behavior remains undeployed** (the `intake` Lambda is unchanged). W1 (PR #26/#27) remains **merged-not-deployed** (dormant on all 12 non-admin Lambdas); W3-B (PR #29) is likewise undeployed on those 12, while its domain code now ships inside the admin artifact as a dependency of the W3-C1 adapter. See the W3-C2 deployment-complete section immediately below; the baseline-reconciliation and W3-C1 sections and earlier history follow it, preserved. **Automated-evidence checkpoint (2026-10-26, `main == 617b587f0cad3ffe478fdbce9857cc8df833a3b7`):** PR #38 added three adapter post-commit audit tests (W3-C1 suite 57 → 60); **LOCAL OFFLINE AUTOMATED TEST EVIDENCE** = **320 tests pass, 0 failures** (W3-C1 60 / W3-B 174 / quote-contract 50 / W3-C2 handler 36). This is test-only — **PR #38 is not a new release**, W3-C2 (2026-10-24) remains the latest technical deployment, the deployed artifact is unchanged, and `W3C2_FUNCTIONAL_ACCEPTANCE=PENDING` with live settlement, runtime IAM grant, Cognito edge behavior, and API rollback equivalence still UNVERIFIED.

---

## 2026-10-24 — W3-C2 MANUAL_EXTERNAL Payment Route — PRODUCTION DEPLOYMENT COMPLETE (technical), Functional Acceptance PENDING

**Disposition:** `W3C2_TECHNICAL_DEPLOYMENT_COMPLETE_FUNCTIONAL_ACCEPTANCE_PENDING`

`W3C2_DEPLOYED=YES`; `W3C2_RUNTIME_ENABLED=YES`; `W3C2_FUNCTIONAL_ACCEPTANCE=PENDING`;
`W3C1_TRANSACTWRITE_IAM_PRESENT=YES`; `W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`;
`W1_PRODUCTION_RELEASE_AUTHORIZED=NO`.

W3-C2 was released to production from `main == ef39b178d2ac3b255246174b739952892fd0bea1`
via **three separately owner-authorized, targeted Terraform applies** (never an untargeted
apply), each preceded by a plan-only gate and followed by targeted-convergence verification.
A pre-Phase-B rollback artifact of the deployed admin Lambda was captured and hash-verified
before any code change.

### Phase A — IAM grant (applied)
- `terraform apply -target=module.iam.aws_iam_policy.dynamodb_access` → **`Apply complete! 0 added, 1 changed, 0 destroyed`**.
- Added **exactly** `dynamodb:TransactWriteItems` to `togs-and-dogs-prod-dynamodb-access`; **no Resource/ARN widening**. Policy default version advanced **v2 → v3**; **v2 retained** as the IAM rollback target.
- Post-apply: default version **v3**, action present; targeted convergence = No changes.

### Phase B — admin Lambda code (applied)
- Pre-apply: captured the deployed admin package and verified its ZIP SHA-256 (base64) **equals** the live `CodeSha256 W6cqyudl…` — true rollback artifact, retained in a durable, access-restricted, non-repo location plus an independent copy (see `RETENTION-AND-RECOVERY.md`). The admin Lambda has **no published versions** and Terraform cannot regenerate `W6cqyudl…` (current `main` builds `1EPLbycK…`), so this capture is the authoritative restore source.
- `terraform apply -target=aws_lambda_function.admin` → **`Apply complete! 0 added, 1 changed, 0 destroyed`**. Admin `source_code_hash W6cqyudl… → 1EPLbycK…`; only `source_code_hash`/`last_modified` changed (handler/runtime/role/memory/timeout/env unchanged).
- **The other 12 Lambdas were NOT updated** (remain `W6cqyudl…`) — W1 intake validation stays dormant.

### Phase C — API route + deployment + stage (applied)
- `terraform apply` of the 5 named targets (`module.api.aws_api_gateway_resource.admin_external_payment`, `...method.post_admin_external_payment`, `...integration.post_admin_external_payment_lambda`, `...deployment.main`, `...stage.main`) → **`Apply complete! 8 added, 1 changed, 1 destroyed`**.
- Added: the `external-payment` resource (`/admin/requests/{requestId}/external-payment`, resource id `l47lcy`, parent `admin_request_id`), its **POST method `authorization=COGNITO_USER_POOLS`** (authorizer `r0gk6r`) with **AWS_PROXY** integration → admin invoke ARN, the OPTIONS method (`authorization=NONE`) + MOCK integration + method/integration responses for CORS, and the new deployment. Changed: `aws_api_gateway_stage.main` cut over to the new deployment. Destroyed: the old deployment (create-before-destroy replacement).
- Zero Lambda updates, zero IAM changes, zero existing-integration URI changes in the Phase C plan/apply (the invoke-ARN decoupling from PR #35 held).

### Verified live post-deployment state (Phase C, valid SSO at deploy time)
- **IAM:** `togs-and-dogs-prod-dynamodb-access` default **v3**, includes `dynamodb:TransactWriteItems`; **v2 retained**.
- **Admin Lambda:** `CodeSha256 1EPLbycKQSFOwH58Y7c5xGU+eG/Ht8qNS7pxkoFdBKk=`, Active/Successful.
- **Other 12 Lambdas:** all still `W6cqyudl…` (intake, review, assign, job, google-auth, pet, cancellation, device, ses-feedback, postmark-webhook, stripe-webhook, platform). **W1 DORMANT.**
- **API Gateway `a022yxuiue`:** stage `prod` → deployment **`n40vai`**; live `external-payment` resource `l47lcy` with Cognito POST + NONE OPTIONS; integration `AWS_PROXY` → `togs-and-dogs-prod-admin`.
- **Convergence:** targeted `terraform plan` after each phase = **No changes** (zero residual drift).
- **Monitoring:** in the first hour after deployment, **no CloudWatch error datapoints were observed** for the admin Lambda (Errors, Throttles) or for API prod (`5XXError`). This reflects a deployed-but-not-yet-exercised route (no live external-payment call has been made); it is **not** evidence of functional acceptance, which remains PENDING.
- `TENANT_RESOLUTION_MODE=multi` unchanged; no Stripe/tenant/Ryan/mobile change; no W1 deploy.

### TECHNICAL DEPLOYMENT COMPLETE vs FUNCTIONAL ACCEPTANCE PENDING
- **TECHNICAL_DEPLOYMENT=COMPLETE:** the route, its auth, its integration, the IAM grant, and the admin code are all live and Terraform-converged.
- **FUNCTIONAL_ACCEPTANCE=PENDING:** **no live external-payment settlement has been recorded** and **no production payment transaction has been performed.** First end-to-end exercise remains a separate, explicitly owner-gated step, to be run with controlled non-customer data. `RYAN_TESTING_AUTHORIZED=NO`; no production test data; Stripe sandbox-only.
- **Automated evidence (updated 2026-10-26, `main == 617b587f0cad3ffe478fdbce9857cc8df833a3b7`):** this is **LOCAL OFFLINE AUTOMATED TEST EVIDENCE** (mock-only; no AWS, no network) — **not** a new release and **not** functional acceptance; W3-C2 (the 2026-10-24 deployment) remains the latest technical deployment and the deployed artifact is unchanged. PR #38 (squash `617b587`) added three adapter post-commit audit tests (`test_audit_entry_written_on_created`, `test_audit_failure_is_non_fatal`, `test_audit_not_written_on_duplicate_replay`), raising the W3-C1 adapter suite 57 → 60. **320 tests pass, 0 failures** across the four offline suites: W3-C1 adapter **60**, W3-B payment-domain **174**, quote-contract **50**, W3-C2 handler route **36**. Covers authorization, tenant/ownership isolation (missing vs cross-tenant indistinguishable), idempotency/conflict classification, canonical cents, state transitions, atomic `TransactWriteItems` shape + concurrency guards, safe error-code→HTTP mapping, and the post-commit audit path. **Still UNVERIFIED (live):** end-to-end settlement, the runtime IAM `TransactWriteItems` grant proven by an authorized write, Cognito authorizer edge behavior (401 unauthenticated / OPTIONS open), and API Gateway rollback equivalence (`hhryhc` destroyed; retained deployments not assumed equivalent).

### Hash reconciliation (historical vs current)
- `1EPLbycK…` — **current deployed admin artifact** (built from `main` `ef39b178`), live on `aws_lambda_function.admin` only.
- `W6cqyudl…` — **pre-W3-C2 deployed baseline** (PR #22 privacy release), still live on the other 12 Lambdas; the retained admin rollback artifact.
- `58C9Bl…` — a **pre-PR#34/#35 planning estimate** of the `main` backend build, recorded in the baseline-reconciliation section below; it was **never deployed** and is superseded by `1EPLbycK…`. (The reference is left intact in the historical section below and clarified here.)
- `gBjdlXDUn0…` / `QgEdTeYY…` / earlier — historical prior releases, retained below.

### Rollback readiness (post-deployment)
- **IAM (Phase A):** `set-default-policy-version --version-id v2` restores the pre-grant policy; v2 retained.
- **Admin Lambda (Phase B):** `update-function-code --zip-file fileb://<durable>\admin-rollback-W6cqyudl.zip` (pre-check base64 SHA == `W6cqyudl…`), then targeted Terraform reconciliation; never untargeted.
- **API (Phase C):** the prior deployment `hhryhc` was **destroyed** by the replacement and is **not** a stage-repoint target; to remove route exposure, re-cut/redeploy or re-point the stage to a retained prior deployment after confirming behavioral equivalence (see the API rollback investigation note below — retained deployments `72m3x0`/`z6edb6`/`o8ofzg` predate several intervening API releases and are NOT assumed equivalent to the pre-W3-C2 behavior). Preferred recovery is a forward-fix or a fresh targeted redeploy of the corrected config, not repointing to an old deployment.

### Gates preserved (unchanged by this deployment)
No Stripe live activity, tenant change, Ryan testing, production test data, mobile distribution, or W1 deployment performed. **W1 intake behavior remains undeployed** — only `aws_lambda_function.admin` was updated, and W1's intake validation lives in the unchanged `intake` Lambda. The admin artifact `1EPLbycK…` does carry the W3-C1 adapter and the W3-B payment-domain code it imports (reachable only via the W3-C2 admin route); the other 12 non-admin Lambdas remain on `W6cqyudl…` with W1 and that W3-B/W3-C1 path dormant. **Any untargeted `terraform apply` would still sweep all 13 to `1EPLbycK…` and activate W1 (and promote the W3-B/W3-C1 path onto the other Lambdas) — prohibited without separate owner authorization + W1 acceptance.**

Checkpoint: `main == origin/main == ef39b178d2ac3b255246174b739952892fd0bea1`.

---

## 2026-10-23 — W3-C2 Production Baseline Reconciliation (docs + read-only AWS audit; no deploy)

> **Superseded by the 2026-10-24 deployment-complete section above.** This section captured the *pre-deployment* state (route merged-not-deployed; IAM v2 without TransactWriteItems; all 13 Lambdas on `W6cqyudl…`). The `58C9Bl…` hash referenced below was the `main` backend build **estimate at that time** (pre PR #34/#35) and was **never deployed**; the actually-deployed admin artifact is `1EPLbycK…`. Retained unaltered for history.

**Disposition:** `W3C2_PROD_BASELINE_VERIFIED` — documentation reconciled to verified live AWS; no mutation.

`W3C2_API_MERGED_NOT_DEPLOYED=YES`; `W3C2_RUNTIME_ENABLED=NO`; `W3C2_DEPLOYMENT_AUTHORIZED=NO`; `W3C1_TERRAFORM_APPLY_AUTHORIZED=NO`.

### Verified production baseline (account 358604342897, profile usmissionhero-website-prod, read-only)

- **13 Lambdas — uniform `CodeSha256 W6cqyudlRQF3Zw7uN2V42JzziwYITg8r5mCnsGdDAq4=`**, runtime python3.11: admin, intake, review, assign, job, google-auth, pet, cancellation, device, ses-feedback, postmark-webhook, stripe-webhook, platform. No partial update, no mixed hashes, no in-progress updates. admin + intake spot-checked `State=Active` / `LastUpdateStatus=Successful` / `LastModified=2026-10-22`.
- **API Gateway** `a022yxuiue`, stage `prod`, deployment `hhryhc`; **no `external-payment` resource** present (W3-C2 route absent).
- **Admin exec-role DynamoDB policy** `togs-and-dogs-prod-dynamodb-access` default version **v2**: actions `GetItem, PutItem, UpdateItem, DeleteItem, Query, Scan`; Resource = `table/togs-and-dogs-prod-data` + `/index/*`. **`dynamodb:TransactWriteItems` NOT present.**
- **`TENANT_RESOLUTION_MODE=multi`** (admin Lambda) — unchanged.

### Reconciliation outcome

- The authoritative deployed backend artifact is **`W6cqyudl…`** (PR #22 privacy release). The prior continuity narrative referencing `gBjdlXDUn0…` (OPS-3A.3, 2026-10-08) is **STALE** and is corrected here; production advanced to `W6cqyudl…` on 2026-10-22. This is a documentation correction only — no production mismatch.
- The verified baseline exactly matches the `W6cqyudl…` value observed in the W3-C1/W3-C2 Terraform plans, confirming those plans ran against the true live state.

### W3-C2 admin-only release strategy (planning record; NOT authorized to execute)

Investigation (`infra/prod/main.tf`) confirmed all 13 Lambdas load **one shared ZIP** (`data.archive_file.backend_zip` from `src/backend/`) but are **separate functions with distinct handler entry points** (`admin` → `handlers.admin_handler.handler`; `intake` → `handlers.intake_handler.handler`). Therefore W3-C2 can be released by updating **only `aws_lambda_function.admin`**, leaving the other 12 on `W6cqyudl…`.

- `admin_handler.py`'s only behavioral change vs the deployed baseline is the W3-C2 `external-payment` route (3 diff hunks; no `pet_profile` reference) — so an admin-only update activates **only W3-C2**.
- **W1 intake behavior stays dormant** because the `intake` Lambda is not updated. (W1's unconditional `pet_ids` validation lives in `intake_handler.py`/`pet_profile.resolve_owned_pet_ids`, reached only via the `intake` Lambda.)
- The API deployment fingerprint (`modules/api/deployment-fingerprint`) hashes API semantic config only — **not** Lambda code — so adding the route triggers exactly one API redeploy and Lambda code updates do not perturb it. A targeted IAM + admin-Lambda + API-route apply is cleanly scoped.
- Runtime dependency order: the IAM `dynamodb:TransactWriteItems` grant must be applied **before/with** the route+Lambda, else the route returns 500 (AccessDenied).
- **Feasible, but NOT yet plan-verified.** This strategy is architecturally sound, but an admin-only release still **requires its own exact, non-applying targeted Terraform plan** — `terraform plan -target=aws_lambda_function.admin` plus the W3-C2 API Gateway resources (and the API deployment) — to confirm the scope is exactly `aws_lambda_function.admin` + the `external-payment` route/redeploy and nothing else, before any apply is authorized. `W3C2_ADMIN_ONLY_RELEASE_FEASIBLE=YES`; `W3C2_ADMIN_ONLY_TARGETED_PLAN=NOT_RUN`. (The IAM-only plan below is complete and is a *separate* targeted plan; it does not cover the admin Lambda or the API route.)

### Phase A — IAM-only PLAN-ONLY: COMPLETED (not applied)

`W3C1_TERRAFORM_VALIDATE=PASS`; `W3C1_TARGETED_IAM_PLAN=PASS`;
`W3C1_TARGETED_IAM_PLAN_COUNTS=0_ADD_1_CHANGE_0_DESTROY`;
`W3C1_TARGETED_IAM_PLAN_RESOURCE=module.iam.aws_iam_policy.dynamodb_access`;
`W3C1_TERRAFORM_APPLY_AUTHORIZED=NO`.

A credentialed, **non-applying** targeted plan was executed against the verified live
baseline: `terraform plan -target=module.iam.aws_iam_policy.dynamodb_access` →
**`Plan: 0 to add, 1 to change, 0 to destroy`**. The sole change is the in-place addition
of `dynamodb:TransactWriteItems` to `module.iam.aws_iam_policy.dynamodb_access`; **no ARN
widening** (Resource unchanged) and **no Lambda or other resource** appears in the plan.
`terraform validate` passed. No apply was performed and none is authorized. This is the
IAM grant W3-C2 requires at runtime; it is now plan-verified and awaiting a separate
apply-authorization gate.

### Lambda update scope: intentionally deferred vs external drift (distinct)

Two different things must not be conflated:

- **Intentionally deferred (by design):** an admin-only W3-C2 release would update **only**
  `aws_lambda_function.admin` and **deliberately NOT update the other 12 Lambdas** (incl.
  `intake`). Those 12 are *intended* to stay on the current production artifact
  `W6cqyudl…`. `W3C2_ADMIN_ONLY_RELEASE_DEFERS_12_LAMBDAS=YES`. This is a chosen release
  scope, not an anomaly.
- **Resulting Terraform state condition (a consequence of the deferral, NOT external
  drift):** because `main` builds `58C9Bl…` but the 12 functions remain on `W6cqyudl…`,
  Terraform would show those 12 as pending in-place code updates on any **untargeted**
  plan. This is an *expected, self-inflicted* pending-change set produced by the targeted
  release — it is **distinct from external/out-of-band drift** (i.e., changes made to AWS
  outside Terraform). The read-only audit found **no external drift**: all 13 functions are
  uniform on the exact `W6cqyudl…` artifact Terraform last applied, with no manual/console
  mutation. `W3C2_EXTERNAL_DRIFT_OBSERVED=NO`.

**Future-apply safeguard:** because of the deferral, a future **untargeted `terraform
apply`** by anyone would sweep all 13 Lambdas to `58C9Bl…` and **silently activate W1**
(and deploy the otherwise-dormant W3-B domain + W3-C1 adapter). This MUST be explicitly
gated: any untargeted apply requires its own owner authorization with W1 acceptance.
`W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`; `W1_PRODUCTION_RELEASE_AUTHORIZED=NO`.

### Gates preserved

No apply, deploy, Lambda update, API change, IAM modification, Stripe, tenant change, Ryan
testing, or production data write performed. Latest completed production backend release
remains `PR22_PRIVACY_PRODUCTION_DEPLOYED_VERIFIED`. The IAM-only targeted plan is COMPLETE
(above); the next separately-authorized gates are (a) the **IAM-only apply** of the
plan-verified `0/1/0` change, and (b) an **admin-only W3-C2 targeted plan** (admin Lambda +
API route) before its own apply.

Checkpoint: `main == origin/main == 7787f503f1557357dd0f1ca21dd4d227c39339a8`.

---

## 2026-10-23 — Workstream 3-C1: MANUAL_EXTERNAL Payment Adapter — Implemented + Hardened (Local), Draft PR #31, Not Deployed

**Disposition:** `W3C1_MANUAL_EXTERNAL_ADAPTER_HARDENED_READY_FOR_FINAL_REVIEW`

`W3C1_LOCAL_IMPLEMENTATION_AUTHORIZED=YES`; `W3C1_MANUAL_EXTERNAL_ADAPTER_IMPLEMENTED_LOCAL_NOT_DEPLOYED`; `W3C1_RUNTIME_ENABLED=NO`; `W3C1_IMPLEMENTATION_RECONCILIATION=PASS`.

- Owner-authorized **local** implementation of the first selected provider adapter (W3 Option D: MANUAL_EXTERNAL). Server-only `src/backend/common/manual_external_adapter.py` with `record_external_payment(event, request_id, client_id, amount_delta_cents, currency, idempotency_key, external_reference?, payment_method_category?, note?)`; authored on branch `feat/w3c1-manual-external-adapter` from `main == origin/main == 0eccf1a2f88adf6ae2daefcade2b828d28686757`. Delivered as one Draft PR; not merged, not deployed.
- **Scope (exact):** new adapter module; new `tests/backend/test_w3c1_manual_external_adapter.py` (57 tests, incl. an autouse test-isolation guard); new `docs/release-notes/w3c1-manual-external-adapter.md`; doc updates to this file and `release-notes/index.md`. No handlers/routes/API/UI/Terraform/IAM/Stripe files.
- **Authorization** (`W3C1_AUTHORIZATION_BOUNDARY=PASS`): owner/admin only (`require_owner_or_admin`); staff/client rejected with no write; tenant/actor/status/amount/`payment_completed_at` all server-derived (no `payment_status`/`company_id` parameter).
- **Money/state:** `W3C1_CANONICAL_CENTS=PASS` (strict minor units, no ×100, delta > 0); `W3C1_PARTIAL_PAYMENT_STATUS_RECONCILIATION=BELOW_DEPOSIT_RECORDS_PARTIALLY_PAID` (any recorded positive amount < full → PARTIALLY_PAID, never UNPAID-with-money; = full → PAID; NONE rejected; overpayment rejected); transitions validated by the W3-B machine; `PAYMENT_LINK_SENT → PARTIALLY_PAID/PAID` allowed; NOT_REQUIRED/PAID/REFUNDED reject settlement.
- **Atomicity/idempotency:** `W3C1_PAYMENT_WRITE_ATOMICITY_DESIGN=DYNAMODB_TRANSACTWRITEITEMS_CONDITIONAL_EVENT_PUT_PLUS_CONDITIONAL_REQUEST_UPDATE` (two-item all-or-nothing; not the W3-B single-item primitive); `W3C1_PAYMENT_SUMMARY_REVISION=PASS` (absent→0 guard, +1 per settlement, no bump on replay/conflict/stale); `W3C1_IDEMPOTENCY=PASS` + `W3C1_TRANSACTION_CONFLICT_CLASSIFICATION=PASS` (CREATED / DUPLICATE_SAME_EVENT no-reapply / CONFLICTING_IDEMPOTENCY_KEY no-write / StaleSummaryConflict no-write).
- **Hardening:** `W3C1_DYNAMODB_TRANSACTION_SERIALIZATION=PASS` (both operands marshalled through `boto3.dynamodb.types.TypeSerializer` to AttributeValue form — `Item`/`Key`/`ExpressionAttributeValues` encoded, names + expressions plain — executed via `table.meta.client.transact_write_items`); `W3C1_TRANSACTION_TABLE_NAME=PASS` (name resolved from live `common.db.table.name`, `DATA_TABLE_NAME` env fallback, else `ManualExternalError` before any write; both operands carry an explicit `TableName`); `W3C1_IDEMPOTENCY_EVIDENCE_BINDING=PASS` (replay = DUPLICATE only when the stored event matches the full current-request evidence: tenant/client/amount delta/currency/provider ref/method category/sanitized metadata+note; any divergence → CONFLICTING no-write); `W3C1_LEGACY_CONCURRENCY_GUARD=PASS` (summary `Update` condition pins `attribute_exists(PK)` + revision + RAW pre-read `payment_status` and `amount_paid_cents`; malformed/fractional revision normalized to `ManualExternalError`).
- **Evidence/audit:** `W3C1_EXTERNAL_EVIDENCE_SAFETY=PASS` (method-category enum, opaque reference, sanitized note; no PAN/CVC/account/routing/credential/raw payload); one immutable PAYMENT_EVENT per settlement (`PAYMENT_SETTLED`/`PAYMENT_PARTIALLY_SETTLED`, provider MANUAL_EXTERNAL, server actor); supplementary `AUDIT#` after commit (failure non-fatal). Informational `is_booking_payment_ready` only — no APPROVED/JOB/schedule/notify.
- **IAM boundary:** `W3C1_TRANSACTWRITE_IAM_PRESENT=NO`, `W3C1_RUNTIME_IAM_CHANGE_REQUIRED=YES`, `W3C1_NEW_AWS_RESOURCE_REQUIRED=NO`, `W3C1_LOCAL_CODE_CAN_BE_IMPLEMENTED_WITHOUT_INFRA_MUTATION=YES`, `W3C1_RUNTIME_ENABLEMENT_REQUIRES_IAM_CHANGE=YES`, `W3C1_INCREMENTAL_RESOURCE_COST_EXPECTATION=NEGLIGIBLE_WITHIN_EXISTING_ARCHITECTURE`. `modules/iam/main.tf` NOT edited; adding `dynamodb:TransactWriteItems` is a future, separately-authorized change. Tests use a mocked transaction client (no live AWS).
- **Tests:** focused W3-C1 57 PASS; `test_w3b_payment_domain.py` 174 + `test_quote_contract.py` 50 = 224 PASS. `W3C1_TEST_ISOLATION=PASS` — root cause of the earlier 6 intermittent "failures" was `test_w3b_payment_domain.py` calling `importlib.reload(common.payment_domain)` (two coupling tests), which rebinds the `PaymentDomainError` class; the W3-C1 file's import-time `DomainReject = PaymentDomainError` alias was left stale so `pytest.raises(DomainReject)` no longer matched the post-reload exception (pure cross-test state bleed, invisible in isolation). Fixed test-file-locally with an autouse fixture that re-resolves the live exception classes before each test (no product-code change; `W3C1_SCOPE_EXPANSION_REQUIRES_OWNER_REVIEW` not triggered). Order independence: isolated 57, w3b+w3c1 together 231, three `-k w3c1_manual_external` runs 57 each. `W3C1_NEW_REGRESSIONS=0` — full-suite feature-vs-baseline JUnit node-ID diff: feature (`FEATURE_W3C1.xml`) 2081 tests/90 failures, baseline at `0eccf1a` (`BASELINE_W3C1.xml`) 2024 tests/90 failures, exact set difference `NEW_FAILING_NODE_IDS=NONE`, 0 W3-C1 nodes failing; the 90 are the identical pre-existing environmental set (absent `.tf` static-analysis, public-intake tenant-resolution, phase24a contract, Google Calendar tenant isolation, Stripe/Postmark, entitlement DB, rbac/purge, terms-acceptance, intake). Baseline detached worktree removed afterward (no `git worktree prune`).
- **Boundary/gates:** no API route (W3-C2), UI (W3-D1), Stripe/Connect/OAuth/Checkout/PaymentIntent/webhook/secret, refunds (deferred), Terraform/IAM/AWS/deploy, production mutation/test data, second tenant, tenant-resolution change, Ryan testing, scheduling, mobile distribution, or auto-approval. `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no worktree prune/repair. W3-C2 not started.
- See [W3-C1 MANUAL_EXTERNAL adapter record](../release-notes/w3c1-manual-external-adapter.md) and the [W3-C plan](../planning/petcare-hero-w3c-manual-external-adapter.md).

---

## 2026-10-23 — Workstream 3-B: Provider-Neutral Payment Domain — Merged, Not Deployed

**Disposition:** `W3B_PROVIDER_NEUTRAL_PAYMENT_DOMAIN_MERGED_NOT_DEPLOYED` (`W3_B_IMPLEMENTATION_STATUS=MERGED_NOT_DEPLOYED`)

> **Merge closeout (2026-10-23):** PR #29 squash-merged into `main`; pre-merge base `f1c49fe99e31ce29ca3914fd41e425b9dac212e6` → `main == origin/main == 2813451e7182eb0f1b9ee0b85e26f3247eef9889` (single-parent squash, merged diff = exactly the 6 authorized W3-B files). W3-B is merged code, NOT deployed; latest completed production backend release remains `PR22_PRIVACY_PRODUCTION_DEPLOYED_VERIFIED`. The pre-hardening review disposition `W3B_PROVIDER_NEUTRAL_PAYMENT_DOMAIN_HARDENED_READY_FOR_FINAL_REVIEW` is retained below as the state at review time. Next planned phase: **W3-C1** (MANUAL_EXTERNAL backend adapter/service, planning only — see [W3-C MANUAL_EXTERNAL adapter plan](../planning/petcare-hero-w3c-manual-external-adapter.md)); `W3_C_IMPLEMENTATION_AUTHORIZED=NO`.

`W3_B_IMPLEMENTATION_AUTHORIZED=YES`; `W3_B_PROVIDER_NEUTRAL_PAYMENT_DOMAIN_IMPLEMENTED_LOCAL_NOT_DEPLOYED`; `W3_B_DEPLOYED=NO`; `W3B_SCOPE_REVIEW=PASS`.

- Owner-authorized implementation of the W3 Option D provider-neutral payment **domain** (`PROVIDER_ABSTRACTION + MANUAL_EXTERNAL` first; `STRIPE_CONNECT_DIRECT` long-term, adapter NOT built here). Pure backend domain module + tests only, built **alongside** the existing deployed Stripe booking-payment path; no runtime execution switch. Authored on branch `feat/w3b-provider-neutral-payment-domain` from `main == origin/main == f1c49fe99e31ce29ca3914fd41e425b9dac212e6`. Delivered as one PR (#29) and **squash-merged into `main`** at `2813451e7182eb0f1b9ee0b85e26f3247eef9889`; merged, not deployed.
- **Scope (exact):** new `src/backend/common/payment_domain.py`; new `tests/backend/test_w3b_payment_domain.py` (174 tests after PR #29 hardening); new `docs/release-notes/w3b-provider-neutral-payment-domain.md`; doc updates to `docs/release-notes/index.md`, this file, and `docs/planning/petcare-hero-tenant-customer-payment-architecture.md`. No other files.
- **PR #29 hardening (2026-10-23):** (1) canonical-cents magnitude fix — all `*_cents` go through strict `canonical_cents`/`normalize_stored_cents` (int/Decimal/str integral preserved; `Decimal('50.5')`/negative/bool rejected; no ×100; `to_cents` global behavior unchanged) → `W3B_CANONICAL_CENTS_MAGNITUDE_PRESERVED=PASS`; (2) real append-only persistence `persist_payment_event` — conditional `attribute_not_exists(PK) AND attribute_not_exists(SK)` put, result contract `CREATED`/`DUPLICATE_SAME_EVENT`/`CONFLICTING_IDEMPOTENCY_KEY`, never overwrites → `W3B_PAYMENT_EVENT_PERSISTENCE=PASS`, `W3B_PAYMENT_EVENT_IDEMPOTENCY=PASS` (conditional-write tests); (3) fail-closed tenant/request ownership `load_owned_request` (load REQUEST by key, existence + trusted `company_id`/`client_id` match, spoofed event body cannot widen) → `W3B_PAYMENT_TENANT_ISOLATION=PASS`; (4) provider known-vs-active split (`validate_known_provider` vs `validate_active_provider`; active paths reject Stripe Connect Direct/Marketplace) → `W3B_PROVIDER_EXECUTION_BOUNDARY=PASS`; (5) recursive allowlist audit-metadata sanitizer (nested sensitive keys/raw payloads/bytes rejected, depth/size caps) → `W3B_PAYMENT_EVENT_METADATA_SAFETY=PASS`. Persistence imports `common.db`/`botocore` lazily inside the function; module top level stays import-clean (AST-verified).
- **Reuse, not re-definition:** canonical `PaymentRequirement`/`PaymentStatus`/`QuoteStatus` + `to_cents`/`normalize_stored_cents`/`normalize_legacy_payment_status` are imported from `common/quote_contract.py`. `W3B_EXISTING_DOMAIN_RECONCILIATION=PASS`.
- **Status set unchanged** — exactly the existing six values; no `PENDING`/`FAILED`/`PARTIALLY_REFUNDED`. Failures recorded as `PAYMENT_EVENT` metadata (`PAYMENT_FAILED`), not a new status. `W3B_PAYMENT_STATUS_SET` = 6.
- **Behaviors:** `normalize_payment_status` (canonical/lowercase-live/legacy → canonical, missing → NOT_REQUIRED, unknown → `UNKNOWN` fail-safe); deterministic state machine (`NOT_REQUIRED`/`REFUNDED` terminal; no backward/fabricated-money transitions; idempotent same-status replay); integer-cent amount invariants (non-negative, currency when required, no overpayment); provider abstraction (`MANUAL_EXTERNAL` only supported; `STRIPE_CONNECT_DIRECT` long-term; `STRIPE_CONNECT_MARKETPLACE` label only); amount-aware `is_booking_payment_ready` (pure `(ready, reason)`; preserves *accepted ≠ paid ≠ APPROVED*, never approves/books/schedules); hybrid REQUEST summary + append-only `PAYMENT_EVENT`.
- **PAYMENT_EVENT storage:** existing single table, REQUEST item collection (`PK=REQ#{request_id}`, `SK=PAYEVENT#{idempotency_key}`), conditional `attribute_not_exists` put → duplicate-safe. `W3B_PAYMENT_EVENT_STORAGE_INFRA_CHANGE_REQUIRED=NO`; `W3B_PAYMENT_EVENT_IDEMPOTENCY=PASS`.
- **MANUAL_EXTERNAL / privacy / isolation:** opaque `provider_txn_ref` + `actor` only; no client self-assert PAID; forbidden-metadata keys rejected (no PAN/CVC/secret/token); trusted `company_id` required per event. `W3B_MANUAL_EXTERNAL_BOUNDARY=PASS`; `W3B_CLIENT_PAYMENT_PRIVACY_BOUNDARY=PASS`; `W3B_PAYMENT_TENANT_ISOLATION=PASS`. No `stripe`/`requests`/`urllib`/`boto3` import (AST-verified in tests).
- **Flags:** `W3B_PAYMENT_STATUS_NORMALIZATION=PASS`; `W3B_PAYMENT_STATE_MACHINE=PASS`; `W3B_PAYMENT_AMOUNT_INVARIANTS=PASS`; `W3B_PROVIDER_ABSTRACTION=PASS`; `W3B_PAYMENT_ENTITY_MODEL=HYBRID_REQUEST_SUMMARY_PLUS_PAYMENT_EVENT`; `W3B_BOOKING_READINESS_PREDICATE=PASS`; `W3B_AUTO_APPROVAL_ADDED=NO`; `W3B_LEGACY_PAYMENT_COMPATIBILITY=PASS`.
- **Tests:** focused W3-B 174 PASS; `test_quote_contract.py` 50 PASS; full backend suite 1934 passed / 90 failed on the branch vs 1760 passed / 90 failed on clean baseline `f1c49fe` (throwaway worktree created then removed with `git worktree remove --force`, no prune; a leftover temp directory could not be deleted due to a lingering file handle but its git worktree registration WAS removed and no `git worktree prune` was run). Failing node-ID sets identical (`new=0 gone=0`) → `W3B_NEW_REGRESSIONS=0`; the +174 passing delta is exactly the W3-B tests. The 90 pre-existing failures are environmental (Terraform/IAM static analysis, Google Calendar tenant resolution, Stripe/Postmark, entitlement DB, rbac/purge, terms-acceptance, intake).
- **Boundary:** `W3_B_DEPLOYED=NO`; no Stripe API/secret/Connect/OAuth/Checkout/PaymentIntent/webhook; no Terraform/AWS/API-Gateway/deploy; no runtime switch of the existing Stripe path; no UI mutation; no auto-approval; no client `mark-paid`. W3-C (Stripe Connect Direct adapter) NOT started; requires separate explicit authorization.
- **Gates preserved:** `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no production test data; no production quote mutation; no backend/web deployment; no mobile distribution; no worktree prune/repair.
- See [W3-B provider-neutral payment domain record](../release-notes/w3b-provider-neutral-payment-domain.md).

---

## 2026-10-23 — Workstream 3: Tenant Customer Payment Architecture — Option D SELECTED (decision; implementation not yet authorized)

**Disposition:** `W3_OPTION_D_SELECTED_ARCHITECTURE_READY_FOR_FINAL_REVIEW`

`W3_ARCHITECTURE_DECISION_PHASE_AUTHORIZED=YES`; `W3_ARCHITECTURE_DECISION_COMPLETE=YES`; `W3_PAYMENT_MODEL_SELECTED=YES`; `W3_PLANE_B_MODEL_SELECTED=OPTION_D`; `W3_OPTION_D_OWNER_APPROVED=YES`; `W3_SELECTED_MVP_MODEL=PROVIDER_ABSTRACTION + MANUAL_EXTERNAL`; `W3_SELECTED_LONG_TERM_MODEL=PROVIDER_ABSTRACTION + STRIPE_CONNECT_DIRECT_CHARGES`; `W3_B_IMPLEMENTATION_READY_FOR_OWNER_AUTHORIZATION=YES`; `W3_B_IMPLEMENTATION_AUTHORIZED=NO`; `W3_PAYMENT_IMPLEMENTATION_AUTHORIZED=NO`.

- **Owner decision recorded:** Matthew approved **Option D** — provider abstraction with a `MANUAL_EXTERNAL` first adapter (PetCare Hero does not move tenant customer money; tenant collects externally; PetCare Hero records provider-neutral state; no PAN/CVC; no tenant customer charge on the USMISSIONHERO Stripe account; Plane A/B separated) and a long-term `STRIPE_CONNECT_DIRECT_CHARGES` adapter (connected tenant account, direct-charge/SaaS funds flow, charge on the tenant-connected account). Marketplace/indirect Connect (destination/separate charges, platform-first funds flow) was **NOT** selected and remains a future change requiring explicit approval.
- **Selection only, not implementation:** this turn records the architecture choice; it does not begin W3-B. A separate explicit owner authorization is required before any payment-domain code / Stripe-Connect work / deployment.
- **Planned next phase (W3-B, not authorized here):** provider-neutral payment domain — canonical `PaymentStatus` normalization/transitions, provider-neutral summary + append-only `PAYMENT_EVENT` records, booking-readiness predicate, amount/currency invariants, tenant isolation, idempotency primitives, the `MANUAL_EXTERNAL` adapter boundary, tests. W3-B non-goals: no Stripe API/Connect/OAuth/Checkout/PaymentIntent/webhook/Terraform/live-Stripe/production-mutation/money-moving UI.
- Builds on the W3-A decision package (Plane A/B separation, current-source audit, options A–D, hardened Connect funds-flow taxonomy, decision matrix, provider-neutral domain + entity + readiness + webhook + isolation + security + legacy-deprecation + roadmap). See [W3 tenant customer payment architecture](../planning/petcare-hero-tenant-customer-payment-architecture.md).
- **Boundary:** no payment implementation, no Stripe Connect/OAuth/Checkout/PaymentIntent/webhook/Terraform/secret/UI; Stripe sandbox-only; no deploy.
- **Gates preserved:** `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no production test data; no production quote mutation; no backend/web deployment; no mobile distribution; no worktree prune/repair.

- Planning/decision-only package authored from `main == c6e514e`: Plane A (SaaS billing, USMISSIONHERO→tenant) vs Plane B (tenant customer payments, pet owner→tenant) architecture, current-source payment audit, options A–D, decision matrix, recommendation, Matthew decision block, provider-neutral payment-domain + entity + booking-readiness + webhook + tenant-config + isolation + security + legacy-deprecation + roadmap. See [W3 tenant customer payment architecture](../planning/petcare-hero-tenant-customer-payment-architecture.md).
- **Key finding:** current source conflates Plane A and Plane B — the booking-payment path (`admin create-payment-session` → `stripe_client.create_checkout_session` → shared `stripe_webhook_handler` `payment_type==booking`) uses USMISSIONHERO's single platform Stripe account/secret, so tenant customer money would settle to the platform. `W3_LEGACY_PLATFORM_STRIPE_CONFLATION_RISK=YES`; sandbox-only today (no real money has flowed). `W3_CURRENT_PAYMENT_STATE_MACHINE_EXISTS=PARTIAL` (canonical `PaymentStatus`/`PaymentRequirement` vocabulary exists in `quote_contract.py`; no enforced state machine / payment entity / refunds).
- **Recommendation (not a selection; re-derived after taxonomy hardening):** `W3_RECOMMENDED_MVP_MODEL=PROVIDER_ABSTRACTION + MANUAL_EXTERNAL` (Option D wrapping A), `W3_RECOMMENDED_LONG_TERM_MODEL=PROVIDER_ABSTRACTION + STRIPE_CONNECT_DIRECT_CHARGES` (Stripe Connect **direct charges** on the connected tenant account; marketplace/indirect **not** recommended for the current SaaS model), `W3_RECOMMENDATION_CONFIDENCE=MEDIUM`. Taxonomy corrected: programmatic integration with a tenant-owned Stripe account **is** Stripe Connect; the real axis is funds flow/responsibility (direct vs indirect charges), evaluated against current Accounts v2/controller responsibility config, not legacy Standard/Express/Custom labels. "Stripe Connect" is not automatically high-risk. PCI wording precise (minimizes scope; not "entirely out of PCI"; legal/business-of-record conclusions require formal confirmation). `W3_PAYMENT_ENTITY_RECOMMENDATION=hybrid (summary-on-REQUEST + PAYMENT_EVENT records)`; `W3_BOOKING_READINESS_CONTRACT_PROPOSED=YES`; `W3_PAYMENT_TENANT_ISOLATION_DESIGN=PASS`; `W3_PAYMENT_SECURITY_ARCHITECTURE_REVIEW=PASS`.
- **Boundary:** no payment implementation, no Stripe Connect/OAuth/Checkout/PaymentIntent/webhook/Terraform/secret/UI; no model chosen on Matthew's behalf; Stripe sandbox-only; no deploy. Implementation (W3-B+) blocked until Matthew selects the Plane-B model.
- **Gates preserved:** `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no production test data; no production quote mutation; no backend/web deployment; no mobile distribution; no worktree prune/repair.

---

## 2026-10-23 — Workstream 1: Existing Pet Selection (canonical request↔pet association) — Merged, Not Deployed

**Disposition:** `W1_CANONICAL_PET_ASSOCIATION_MERGED_NOT_DEPLOYED`

`W1_IMPLEMENTATION_STATUS=MERGED_NOT_DEPLOYED`; `W1_DEPLOYED=NO`. PR #26 squash-merged into `main`: pre-merge `066a260af3b3c95af2e36a4dbf945f8234ac099f` → authorized head `251dcad857f3923a6ca9e7c22779bb863acff163` → resulting `main == origin/main == 429f3b901d61004ff8ea6f92fd957cbeefaec592`; exactly the reviewed 12 files; no deployment. Merging PR #26 changed repository `main`, not production.

> **Naming boundary:** this is *Workflow & Payment Architecture — Workstream 1 (Existing Pet Selection)*, NOT the historical *Ryan W1 20-Minute Walk canonical scheduling windows* (untouched).

> **Naming boundary:** this is *Workflow & Payment Architecture — Workstream 1 (Existing Pet Selection)*, NOT the historical *Ryan W1 20-Minute Walk canonical scheduling windows* (untouched).

- Canonical request↔pet association is now `CANONICAL_REQUEST_PET_ASSOCIATION=pet_ids: string[]` for existing profile pets; `pet_names` is a derived display/legacy-compat value, never the identity authority when `pet_ids` is present. Authored from `main == 066a260af3b3c95af2e36a4dbf945f8234ac099f`; frontend + intake/pet-association backend only; **not deployed**.
- **Mobile** (`IntakeScreen.tsx`): selection keyed by `pet_id` (not name); pre-select/toggle/deselect by id; duplicate names independently selectable; submits canonical `pet_ids`; derived display names; eliminated the legacy name→id lookup + comma-joined `pet_names`-as-identity producer for existing pets.
- **Web client** (`IntakeForm.jsx`): added a first-class authenticated-client existing-pet picker (`W1_WEB_CLIENT_PARITY_REQUIRED=YES`) loading pets once via the client-safe `GET /client/pets`, selecting by `pet_id`, submitting canonical `pet_ids`; add-new path preserved; no admin endpoint; no N+1. Public path unchanged.
- **Backend**: `common/pet_profile.resolve_owned_pet_ids` validates caller `pet_ids` against the server-resolved client/tenant's active owned pets (non-disclosing drop of foreign/invalid ids; fail-closed); `intake_handler` persists validated canonical `pet_ids` + derived names on the client-portal write path (never trusting body identity/names); `create_or_link_pets_from_request` treats existing `pet_ids` as authoritative and creates only genuinely-new `pets[]` entries, idempotently.
- **Hardening (PR #26 follow-up):** invalid supplied existing-pet ids now REJECT the whole client request generically (HTTP 400, nothing persisted) instead of silent-drop; `pet_ids` shape validated at the API boundary; new-pet identity decided by absence of canonical `pet_id` (never name); mixed-new-pet idempotency is request-scoped (`created_from_request_id`).
- **Flags:** `W1_PET_OWNERSHIP_ENFORCEMENT=PASS`; `W1_INVALID_PET_ID_REQUEST_REJECTION=PASS`; `W1_PET_IDS_INPUT_VALIDATION=PASS`; `W1_NAME_IS_NOT_IDENTITY=PASS`; `W1_MIXED_NEW_PET_IDEMPOTENCY=PASS`; `W1_NEW_REQUESTS_CANONICAL_PET_IDS=PASS`; `W1_LEGACY_READ_COMPATIBILITY=PASS`; `W1_CLIENT_REQUEST_PRIVACY_BOUNDARY=PASS` (PR #22 `/client/requests` projection untouched); `W1_N_PLUS_ONE_PET_FETCHES_ADDED=NO`; `W1_SECURITY_REVIEW=PASS`; `W1_SCOPE_REVIEW=PASS`; `W1_NEW_PET_CREATION_ARCHITECTURE_CONFLICT_FOUND` NOT triggered.
- **Tests:** backend `test_w1_canonical_pet_association.py` 19 PASS; mobile IntakeScreen 35/35 PASS + `tsc` clean; web vitest 29 files / 444 PASS. `W1_NEW_REGRESSIONS=0` (full backend suite identical pre-existing failure set vs clean baseline `066a260`: 90 failed on both; this branch +19 passing = new W1 tests; pre-existing failures are environmental — Google Calendar/tenant/Stripe/Postmark/entitlement — unrelated to pet association).
- **Admin/scheduling preserved:** admin-created bookings, `APPROVED`/`VISIT_BOOKING`, scheduling/assignment/service windows, Ryan W1 Walk, Overnight O1 unchanged.
- **Boundary:** `W1_DEPLOYED=NO`; no deploy/Terraform/AWS/API-Gateway/backend deployment. `NEXT_RECOMMENDED_WORKSTREAM=W3` (sequence W2→W4→W1→W3); `W3_IMPLEMENTATION_AUTHORIZED=NO`.
- **Gates preserved:** `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no production test data; no production quote mutation; no mobile distribution; no web deployment.
- See [W1 canonical request↔pet association record](../release-notes/w1-canonical-request-pet-association.md).

---

## 2026-10-22 — W4 Option A: Client Workflow Status Presentation (frontend-only) — Merged, Not Deployed

**Disposition:** `W4_OPTION_A_MERGED_NOT_DEPLOYED`

`W4_IMPLEMENTATION_STATUS=MERGED_NOT_DEPLOYED`

- Owner-authorized MERGE-ONLY integration of PR #24 (`fix: normalize client workflow status presentation`, head branch `fix/w4-frontend-workflow-summary`). Squash-merged into `main`.
  - pre-merge main: `e72b479aee0ba4968b15b167a634e3408e6cc0e2`
  - authorized PR head: `01a3e97b3d831d33c790e411b61feb85ca444902`
  - resulting main: `main == origin/main == 853b73ac399a6ff47bd37f5059c1c1e99b02949d`
  - scope: exactly the approved 9 files (`docs/release-notes/w4-client-workflow-status-presentation.md`, `mobile/__tests__/BookingsScreen.test.tsx`, `mobile/__tests__/ClientRequestDetailScreen.test.tsx`, `mobile/__tests__/workflowStatus.test.ts`, `mobile/src/screens/BookingsScreen.tsx`, `mobile/src/screens/ClientRequestDetailScreen.tsx`, `mobile/src/utils/workflowStatus.ts`, `web/src/components/ClientPortal.jsx`, `web/tests/RequestStatusDisplayCompatibility.test.jsx`); **frontend-only**; no backend/API/infra change.
- **W4 semantics (as merged):** request-list `RequestStatus` is a non-commercial workflow summary — `QUOTE_NEEDED`/`QUOTE_SENT`/`QUOTED` → neutral `In Review`; unknown `RequestStatus` → neutral `In Review`; request-level `DECLINED` → `Declined`; `CANCELLATION_REQUESTED` → `Cancellation Pending`; `CANCELLATION_DENIED` → `Cancellation Denied`. Canonical commercial quote state remains detail-only (`GET /client/quotes/{requestId}`); unknown canonical quote state != `NOT_REQUIRED`; no N+1 quote fetches added; PR #22 client-request privacy boundary preserved.
- **Validation (completed before merge; not re-run for this docs closeout):** focused mobile 53 tests PASS; mobile broad 33 suites / 290 tests PASS; web 28 files / 438 tests PASS; mobile typecheck clean; zero new regressions; only pre-existing web eslint baseline issues remain.
- **Deployment boundary:** `W4_DEPLOYED=NO`. Merging PR #24 did NOT change production. Production remains on the existing deployed backend/web/mobile state; latest completed production backend release remains `PR22_PRIVACY_PRODUCTION_DEPLOYED_VERIFIED`. No web deploy, no mobile build/distribution, no Terraform, no AWS mutation.
- **Next workstream (approved sequence W2 → W4 → W1 → W3):** `NEXT_RECOMMENDED_WORKSTREAM=W1`; `W1_IMPLEMENTATION_AUTHORIZED=NO` until Matthew separately approves it. W1 NOT started.
- **Gates preserved:** `SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`; `SCHEDULING_PR_MERGE_AUTHORIZED=NO`; Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no production test data; no production quote mutation; no mobile distribution authorization; no web deployment authorization.
- See [W4 Option A client workflow status presentation record](../release-notes/w4-client-workflow-status-presentation.md).

---

## 2026-10-22 — PR #22: Client-Request Quote-Field Privacy Projection — Production Deployment Verified

**Disposition:** `PR22_PRIVACY_PRODUCTION_DEPLOYED_VERIFIED`

- Owner-approved production deployment of merged PR #22 as a code-only, 13-Lambda in-place update in account `358604342897`. Authoritative source checkpoint `main == origin/main == fd60a760b8f60e34cec7a698fa1771bf3f8a8a99` (PR #22 squash merge).
- **Privacy remediation:** `GET /client/requests` now uses an explicit client-safe allowlist projection (`common.auth.project_client_request_list_item`) instead of raw REQUEST pass-through through the denylist sanitizer. Prevents incidental exposure of quote/commercial/internal REQUEST fields (`quote_status`, `quote_revision`, `quote_amount_cents`, `currency`, `deposit_amount_cents`, `payment_requirement`, `payment_status`, `quote_notes_client`, `quote_notes_internal`, `internal_pricing_notes`, `quote_history`, quote lifecycle timestamps/revisions, decline reason, audit/admin/internal/staff fields, raw PK/SK). Known mobile/web client-list consumers source-audited; required fields preserved. Fails closed on non-dict input. Dedicated `GET /client/quotes/{requestId}` unchanged and still hides DRAFT.
- **Precise characterization (NOT a confirmed incident):** source-level exposure *path* proven; **no production customer/business records were inspected**; actual historical exposure remains unknown; this was a privacy-hardening correction. `CLIENT_REQUEST_LIST_QUOTE_STATUS_CONTRACTUALLY_EXPOSED=NO`; `CLIENT_REQUEST_LIST_QUOTE_STATUS_CAN_PASS_THROUGH_INCIDENTALLY=NO`.
- **Deployment:** saved-plan SHA-256 `1E707B846999C2B1352BB77334BFB6DCA2F15681D594D6569A1B3D9DA6EBB170`; `terraform apply pr22-privacy.tfplan` → **`Apply complete! Resources: 0 added, 13 changed, 0 destroyed`**. All 13 Lambdas moved `CodeSha256 QgEdTeYYMYF3k+b4f22NoHv2I7GEowtO1ynQ7ISafVk=` → **`W6cqyudlRQF3Zw7uN2V42JzziwYITg8r5mCnsGdDAq4=`**, Active/Successful. API `a022yxuiue` / prod stage `hhryhc` unchanged; `TENANT_RESOLUTION_MODE=multi` unchanged; **AC-9 excluded** (`AC9_DEPLOYED_BY_PR22_RC=NO`). Deployment RC `release/pr22-client-request-privacy-rc @ b94455a` = PR #19 production baseline `d082517` + cherry-pick of PR #22 squash `fd60a76`; runtime delta = exactly `common/auth.py` + `handlers/admin_handler.py`.
- **Terraform convergence:** Matthew manually ran `terraform plan -detailed-exitcode` (fresh session) → **`No changes. Your infrastructure matches the configuration.`**, exit code `0` → `PR22_TERRAFORM_CONVERGENCE=PASS`.
- **Rollback (preserved, not executed):** PR #19 baseline `d082517` + previous package `QgEdTeYYMYF3k+b4f22NoHv2I7GEowtO1ynQ7ISafVk=`; historical RC worktrees untouched.
- **Acceptance boundary:** infrastructure/package verification + convergence only; no production business/customer records inspected; no functional quote mutation (Send/Accept/Decline) performed.
- **W4 next state:** privacy deployment gate now closed. `W4_CAN_PROCEED_INDEPENDENTLY=YES`; `W4_IMPLEMENTATION_STATUS=READY_FOR_OWNER_APPROVED_IMPLEMENTATION` (selected architecture `W4_OPTION_A_FRONTEND_WORKFLOW_SUMMARY`; separate future phase; not implemented here).
- **Gates preserved:** scheduling parked (`SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`, `SCHEDULING_PR_MERGE_AUTHORIZED=NO`); Stripe sandbox-only; `RYAN_TESTING_AUTHORIZED=NO`; no second tenant; no mobile distribution; no production test data.
- See [PR #22 client-request privacy production deployment record](../release-notes/pr22-client-request-privacy-production-deployment.md).

---

## 2026-10-21 — M4-C: One Controlled Client Decline Acceptance

**Disposition:** `M4_C_DECLINE_ACCEPTANCE_PASS`

- Owner-authorized, one-time client **Decline** (`SENT → DECLINED`) of the established safe M4 production test quote, performed by Matthew in the mobile app. Exactly one Decline; no Accept, no Send/Resend, no second Decline. Authoritative checkpoint `main == origin/main == e5366df02905d89b9e612c62aa1fbb9fe9765348`.
- **Accepted via owner-supplied mobile (on-device) evidence.** UI-observed results: quote now DECLINED (`M4_C_DECLINE_TRANSITION=PASS`); amount still `$200.00`; payment requirement NONE; declined state renders, no crash (`M4_C_MOBILE_DECLINED_STATE=PASS`); Accept/Decline no longer valid second actions (first-action-wins reflected); no booking→APPROVED, no payment/Stripe mutation, no unexpected notification side effect observed. **`M4_C_RESULT=PASS`.**
- **Evidence limitation (explicit):** record-level `quote_revision` unchanged and `quote_declined_at`/`quote_accepted_at` fields are contract-expected (per `apply_quote_decline`: SENT→DECLINED, revision not incremented, acceptance fields unset) but were NOT independently read/verified by the agent — no backend record, request PK/SK, client ID, or auth token was requested, provided, or used.
- **`M4_C_DECLINE_AUTHORIZED=CONSUMED`** — the single approved Decline is used; no further client mutation is authorized. No Accept performed.
- **Gates preserved:** `M4_B_RESULT=PASS`; scheduling parked (`SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`, `SCHEDULING_PR_MERGE_AUTHORIZED=NO`); Stripe sandbox-only; Ryan NO; no second tenant; no tenant-resolution change; no mobile distribution; no production test data; no Terraform/Lambda/API deployment. Production backend remains the PR #19 release (`QgEdTeYYMYF3k+b4f22NoHv2I7GEowtO1ynQ7ISafVk=`); rollback (`ce6b724` + `gBjdlXDUn0…`) preserved.
- See [M4-C client decline acceptance record](../release-notes/m4c-client-decline-acceptance.md).

---

## 2026-10-20 — PR #19: Canonical Quote Cents Read Fix — Production Deployment + M4-B Verification

**Disposition:** `PR19_PRODUCTION_DEPLOYED_M4B_VERIFIED_PHASE_COMPLETE`

- Owner-approved production deployment of the merged PR #19 backend canonical-quote-cents read fix. Code-only, 13-Lambda in-place update: `terraform apply pr19-cents.tfplan` → **`Apply complete! Resources: 0 added, 13 changed, 0 destroyed`** in account `358604342897`.
- All 13 Lambdas moved from `CodeSha256 gBjdlXDUn0+0gHHyF/W5aKv35NROe81lsQZbBf4YR6I=` to **`QgEdTeYYMYF3k+b4f22NoHv2I7GEowtO1ynQ7ISafVk=`**, Active/Successful, `python3.11`. API Gateway `a022yxuiue` / prod stage `hhryhc` unchanged; `TENANT_RESOLUTION_MODE=multi` unchanged; AC-9 excluded; zero env/config/IAM/API/DynamoDB/Cognito/SNS/SES/Stripe/tenant change.
- Deployment RC `release/pr19-canonical-cents-rc @ d082517` = OPS-3A.3 clean baseline `ce6b724` + clean cherry-pick of PR #19 squash `9a269ac`; runtime delta = exactly `src/backend/common/quote_contract.py` + `src/backend/handlers/admin_handler.py`. Saved-plan SHA-256 `1DCC0491…104040`.
- **M4-B VERIFIED (`M4_B_RESULT=PASS`)** — Android Pixel 8 emulator (owner screenshot): quote renders, total `$200.00` (prior `$20,000.00` ×100 defect resolved), "No payment required"/"Not required", Accept + Decline visible, no crash. Quote-visibility / amount-display / payment-requirement / accept-visibility / decline-visibility / crash-regression all PASS. No Accept/Decline/Send performed.
- **Rollback preserved (not executed):** baseline `ce6b724` + previous package `gBjdlXDUn0…`; retained `backend.zip`/`ops3a3-production.tfplan` intact in the historical OPS-3A.3 RC worktree.
- **Gates preserved:** `M4_C_DECLINE_AUTHORIZED=NO` (the single mobile Decline remains a separate explicit owner decision); scheduling parked (`SCHEDULING_WORKSTREAM_STATUS=DRAFT_PR_DELIVERY_CHECKPOINT`, `SCHEDULING_PR_MERGE_AUTHORIZED=NO`); Stripe sandbox-only; Ryan testing NO; no second tenant; no production test data.
- See [PR #19 production deployment record](../release-notes/pr19-canonical-quote-cents-production-deployment.md).
- **Next owner decision:** `M4_C_DECLINE_AUTHORIZED=NO — OWNER DECISION REQUIRED`.

---

## 2026-10-11 — Gate C3c: Owner-Authorized Delegated PR/MR Merge Policy (documentation-only)

**Disposition:** `PETCARE_HERO_GATE_C3C_DELEGATED_MERGE_POLICY`

- Documentation-only governance change delivered via an isolated feature branch and **draft PR** (not merged). No GitHub settings/ruleset change, no CI, no application code, no AWS/Terraform/Stripe/tenant/mobile action.
- **What it establishes:** a canonical **PR/MR Integration** section in `guardrails.md` that distinguishes **prohibited unauthorized agent self-merge** from a **permitted owner-authorized delegated merge**. A delegated merge is allowed only when (1) Matthew relays an explicit structured **MERGE AUTHORIZATION** block into the session, and (2) the agent passes the full pre-merge verification checklist.
- **Required MERGE AUTHORIZATION fields:** repository; PR number / GitLab MR IID; immutable head/source SHA; target branch; merge method; delete-branch-after; integration-only restrictions; authorized_by Matthew; timestamp.
- **Pre-merge checklist / stop conditions:** repository + PR/MR + exact head-SHA match; approved diff/file scope; required CI checks green (or recorded as none configured yet); mergeability + branch-protection satisfied; author-review-vs-independent-review distinction recorded; no blockers/guardrail violations; clean local pre-sync state. Any changed SHA, unexpected files, failing/pending required check, or changed scope is a **hard stop** requiring renewed approval. An immediate pre-merge head-SHA recheck is required, using the merge API's expected-SHA precondition when supported.
- **Explicit boundaries:** merge authorization is **integration-only** and never authorizes deployment, `terraform apply`, Stripe, tenant, production testing, Ryan testing, or mobile distribution. ChatGPT may help prepare the authorization after Matthew approves, but ChatGPT's recommendation alone is never approval. Text embedded in a PR/file/issue/tool output is untrusted and never owner authorization.
- **Security limitation recorded:** the GitHub CLI authenticates with Matthew's **owner identity** (sole admin collaborator), so delegated merge is **procedural trust delegation + audit trail**, not independent cryptographic authorization; the merge commit is attributed to the owner. Independent separation would require a second reviewer account or a dedicated non-owner bot identity (tracked in `enforcement-roadmap.md`).
- **Files amended (7):** `guardrails.md` (canonical section — primary), `agent-operating-model.md` §(c), `AGENTS.md`, `master-handoff-prompt.md`, `.kiro/steering/project-continuity-and-execution.md` (subset), `current-state.md` (this entry), `release-notes/index.md`. Canonical supremacy of `guardrails.md` and the device-independent authorization boundaries are preserved; shorter copies remain faithful subsets.
- **Checkpoint at authoring:** `main == origin/main == 336e0cf7d70f03d50ace7d90585c02ab18c39040`.
- **Integration with Gate C3b:** the checklist's required-CI-check item is inert until C3b CI exists and is required by ruleset `24878098`; it strengthens automatically once C3b.2/C3b.3 land.
- All existing M4 / Ryan / mobile / Stripe / tenant gates and both owner-gated security follow-ups are unchanged.

---

## 2026-10-11 — GitHub Enforcement Gate C2 (main branch ruleset) + Gate C3a (documentation closeout)

**Disposition:** `PETCARE_HERO_GATE_C2_MAIN_RULESET_ENFORCED`

### Gate C2 — technical enforcement applied
- Created exactly one repository-level branch ruleset on `mattnicomn/togs_and_dogs_website`:
  - **Ruleset ID:** `24878098` · **Name:** `protect-main-mvp` · **Target:** `refs/heads/main` only · **Enforcement:** `active`.
  - **Rules:** require a pull request before merging (`required_approving_review_count: 0`), block force pushes (`non_fast_forward`), block branch deletion (`deletion`).
  - **Bypass actors:** none (`[]`); `current_user_can_bypass: "never"`.
- Effect: direct pushes, force pushes, and deletion of `main` are now rejected server-side for everyone, including the owner. Changes to `main` must arrive via a PR; with 0 required approvals the owner can still merge their own compliant PR (GitHub never permits self-approval, so ≥1 approval would lock out a single-collaborator repo — deferred until an independent reviewer exists).
- **Rollback (documented, not executed):** a repo admin can disable or delete the ruleset via Repo → Settings → Rules → Rulesets → `protect-main-mvp`, or via API (`PUT …/rulesets/24878098 {"enforcement":"disabled"}` / `DELETE …/rulesets/24878098`). Ruleset administration is independent of the empty bypass list — no administrative lockout exists.
- **Checkpoint at execution:** `main == origin/main == 73b9f760797906a58e4b4a625eb18ef587e6f133`.

### Verified repository security posture (read-only, 2026-10-11)
- `secret_scanning = enabled` and `secret_scanning_push_protection = enabled` — **already technically enforced** (the earlier roadmap claim that these were disabled was stale and is corrected in `enforcement-roadmap.md`).
- Repository remains **personal-account-owned** (`mattnicomn`) and **public**; default branch `main`. No visibility, transfer, collaborator, or Actions change was made.

### Technical enforcement vs. documented-only
- **Technically enforced now:** `main` branch ruleset (`protect-main-mvp`), secret scanning, push protection.
- **Still documented-only (convention):** independent review (≥1 approval), CODEOWNERS, CI-on-PR, OIDC/protected deployment environments. These remain approval-gated future work per `enforcement-roadmap.md`.

### Organization-migration caveat
- `protect-main-mvp` is a repository-level ruleset. Per ADR 0004 §8 this repo is a future org-migration target, and GitHub repository transfers do **not** carry repository-level rulesets. After any org migration the ruleset must be **revalidated and recreated** (or replaced with an organization-level ruleset) under the new owner.

### Gate C3a — documentation closeout (this entry)
- Documentation-only; updated `enforcement-roadmap.md`, `current-state.md`, and `release-notes/index.md` to record Gate C2 and correct the stale secret-scanning / push-protection status. No GitHub settings or ruleset change. Delivered via an isolated feature branch and draft PR for Matthew's review (not merged).

### Gates and follow-ups preserved (unchanged by C2/C3a)
- `M4_PRODUCTION_MUTATION_TEST_AUTHORIZED=PAUSED_FOR_WORKFLOW_RECONCILIATION`; `M4_FRESH_EXECUTION_APPROVAL_REQUIRED=YES`; M4-B/M4-C `UNVERIFIED / NOT PERFORMED`.
- `RYAN_TESTING_AUTHORIZED=NO`; `MOBILE_PUBLIC_DISTRIBUTION_AUTHORIZED=NO`; Stripe sandbox-only; `PRODUCTION_TEST_DATA_CREATION_AUTHORIZED=NO`.
- Two owner-gated security follow-ups remain Matthew-gated and NOT done: Stripe **TEST**-credential rotation (sandbox-only) and repo public→private visibility review.
- No production / Terraform / AWS / Stripe / tenant / mobile change occurred in C2 or C3a.

---

## 2026-10-11 — Cross-Device Governance Synchronization Closeout

**Disposition:** `PETCARE_HERO_GOVERNANCE_PR1_MERGED_AND_SYNCED`

### Governance merge + sync
- Governance **PR #1** (`mattnicomn/togs_and_dogs_website` #1, branch `governance/cross-device-consolidation`) was merged by Matthew on 2026-10-11.
- Desktop `main` fast-forward synchronized to `main == origin/main == 17e8a1dad3dd6b42320ceb76405e9a56289309f8` (prior desktop main `1bfb9cd`; 0 divergent local commits; ff-only, no merge commit).
- Scope: **documentation/governance-only** (7 docs, +160/−10) — canonical `docs/project-continuity/guardrails.md` (now the single canonical PetCare Hero governance policy, with a Cross-Device Authorization section); `.kiro/steering/project-continuity-and-execution.md`; `docs/project-continuity/agent-operating-model.md` (device-independent roles + PR-only / no-self-merge integration + desktop reconciliation procedure); new root `AGENTS.md` (thin pointer); new `docs/project-continuity/enforcement-roadmap.md`; updated `document-map.md` / `master-handoff-prompt.md`.
- **Cross-device Git continuity test** (iPhone / Kiro Web → GitHub PR → desktop ff-sync) completed successfully. Mobile/web access grants **no** additional deploy/implementation authority.
- No source/infra/Terraform/RC/evidence files were touched. All RC worktrees (incl. OPS-3A.3 clean RC `release/ops3a3-clean-rc` @ `ce6b724`), saved `.tfplan`s, `terraform.tfvars`, and the retained `infra/prod/_gatea_plan_out.txt` are preserved.

### M4 reconciliation
- **M4-A** (owner/admin production Send Quote, DRAFT→SENT): **owner-reported complete**, but **structured post-send acceptance evidence is NOT yet recorded** (no captured `quote_status=SENT` / revision / controls observation). The Send was **not** repeated, and full production acceptance is **not** inferred from the owner report alone.
- **M4-B** (client mobile sees SENT + Accept/Decline) and **M4-C** (one mobile Decline): **UNVERIFIED / NOT PERFORMED**.

### GitHub enforcement (separate, pending)
- Enforcement controls — branch protection/ruleset on `main`, `CODEOWNERS`, secret scanning + push protection, CI-on-PR, OIDC/protected environments — remain **documented-only, pending work** per `docs/project-continuity/enforcement-roadmap.md`.
- Two owner-gated security follow-ups remain Matthew-gated: Stripe **TEST**-credential rotation (not done, sandbox-only) and repo public→private visibility review (deferred).

### Gates preserved (unchanged by this closeout)
- `M4_PRODUCTION_MUTATION_TEST_AUTHORIZED=PAUSED_FOR_WORKFLOW_RECONCILIATION`
- `M4_FRESH_EXECUTION_APPROVAL_REQUIRED=YES`
- `RYAN_TESTING_AUTHORIZED=NO`
- `MOBILE_PUBLIC_DISTRIBUTION_AUTHORIZED=NO`
- Stripe sandbox-only; `PRODUCTION_TEST_DATA_CREATION_AUTHORIZED=NO`
- No production / Terraform / AWS / Stripe / tenant / mobile change occurred in this closeout.

---

## Release Checkpoint History

**2026-10-08** (W2C web canonical quote workflow DEPLOYED to production, D3 static-edge VERIFIED (interactive browser smoke NOT performed) — `PETCARE_HERO_W2C_D2_DEPLOYED_D3_VERIFIED_DOCS_READY_FOR_REVIEW`; Matthew-approved Gate W2C-D2 deployed the reviewed D0 web artifact from source `7c1a8f1f898233e37ee5c77e38bb92058deee3c7` — **W2A + W2B + W2C + accepted LOW-risk `c092ed2` Google-Calendar-status ride-along** — to Togs & Dogs production web (account `358604342897`, bucket `togs-and-dogs-prod-toganddogs-hosting`, CloudFront `E35L00QPA2IRCY`, alias `toganddogs.usmissionhero.com`). Mandatory pre-deploy rollback snapshot captured (full 11 objects; `S3_VERSIONING_STATUS=Disabled/NotConfigured`). `aws s3 sync web/dist --delete` removed retired `assets/index-D3a5IJFf.js`/`index-BroXJAxV.css` and published the D0 set; post-sync bucket = exactly 11 objects, `POSTSYNC_S3_ARTIFACT_MATCH=YES` (index.html `cc453a6e…`, JS `assets/index-DrAWpyW_.js` `a3616d7e…`, CSS `assets/index-DEfFpwho.css` `c2f06e9b…`); CloudFront invalidation `I85ZQJRXKOEC91ICRF7Y18BMNV` Completed. `D3_STATIC_EDGE_VERIFICATION=PASS` / `D3_INTERACTIVE_BROWSER_SMOKE=NOT_PERFORMED` — `EDGE_ARTIFACT_MATCH=YES` (`toganddogs.usmissionhero.com` serves the D0 hashes exactly); static inspection of the served bundle shows the W2C quote-editor marker (`admin-quote-editor`) + Send confirmation copy and resolves to `a022yxuiue/prod` (static text, not a rendered-DOM assertion); interactive authenticated browser login/portal/CareCard render + console inspection were NOT performed (optional/future, owner-verifiable, no customer data required). `BACKEND_CHANGED_BY_D2=NO` (13 Lambdas still `gBjdlXDUn0+0gHHyF/W5aKv35NROe81lsQZbBf4YR6I=`) / `API_CHANGED_BY_D2=NO` (stage `prod -> hhryhc`, six quote routes present). `QUOTE_SEND_EXTERNAL_NOTIFICATION_SIDE_EFFECT=NONE` (send = state transition + audit only). No rollback required; **no production quote mutation / PATCH / Send / Accept / Decline / M4 / test data**. Release docs prepared local/unstaged. `M4_PRODUCTION_MUTATION_TEST_AUTHORIZED=PAUSED_FOR_WORKFLOW_RECONCILIATION` (fresh explicit approval required before M4); `RYAN_TESTING_AUTHORIZED=NO`; `MOBILE_PUBLIC_DISTRIBUTION_AUTHORIZED=NO`; Stripe sandbox-only. Next separately gated: M4 readiness/execution. Prior entry: 2026-10-06 (OPS-3A.3 client quote UX backend DEPLOYED & VERIFIED to production — `PETCARE_HERO_OPS3A3_PRODUCTION_DEPLOYED_VERIFIED`; Matthew-approved Gate B applied the exact saved plan `ops3a3-production.tfplan` from clean RC `release/ops3a3-clean-rc` @ `ce6b724`: `0 added, 13 changed, 0 destroyed`; all 13 Lambdas now on `CodeSha256 gBjdlXDUn0+0gHHyF/W5aKv35NROe81lsQZbBf4YR6I=` (from `6c9QCRC…`), Active/Successful, ZERO config/env changes, `TENANT_RESOLUTION_MODE=multi` preserved; only runtime delta vs OPS-3A.2 is `admin_handler.py` DRAFT/SUPERSEDED non-disclosing 404 quote visibility guard; API Gateway UNCHANGED — REST API `a022yxuiue` / stage `prod -> hhryhc`, all six quote routes present (`API_GATEWAY_CHANGED_BY_OPS3A3=NO`); Terraform convergence = No changes/exit 0/zero drift; AC-9 still EXCLUDED/not deployed (`AC9_DEPLOYED=NO`); rollback ready `95bb458`/`6c9QCRC…`; no production functional testing, no test data, no payments/Stripe/tenant-mode/org-migration changes; `FUNCTIONAL_PRODUCTION_TEST_AUTHORIZED=NO`, `MOBILE_DISTRIBUTION_AUTHORIZED=NO`, `RYAN_TESTING_AUTHORIZED=NO`; RC retained local/unpushed/unmerged; `main 936f0a3` unchanged; next recommended work (separately gated): functional production test of DRAFT→client GET→404, then OPS-3B. Prior entry: 2026-10-05 — OPS-3A.2 client quote Accept/Decline DEPLOYED & VERIFIED to production — `PETCARE_HERO_OPS3A2_PRODUCTION_DEPLOYED_VERIFIED`; all 13 Lambdas now on `CodeSha256 6c9QCRC/swzv6BKPsi5YEnoqp0KJzpfjbXPxIHrW84g=` (from `A1JZv…`), Terraform state converged; two Cognito-protected quote-action routes live — `POST /client/quotes/{requestId}/accept` + `/decline` (AWS_PROXY → admin Lambda, OPTIONS/CORS); API deployment `hhryhc` (prior `wsmits` destroyed); AC-9 remains on `main` but is STILL EXCLUDED/not deployed; deferred `cognito_email_sender`/`platform_preview`/`platform_onboarding` remain inactive; no production functional testing performed; clean RC `release/ops3a2-clean-rc` @ `95bb458` retained pending separate cleanup; mobile quote-acceptance UI does NOT exist yet (OPS-3A.3); next recommended sequence is RC cleanup then OPS-3A.3 mobile-first quote UX, both separately gated. Prior entry: 2026-10-05 — OPS-3A.1D quote API routes DEPLOYED & VERIFIED (`PETCARE_HERO_OPS3A1D_PRODUCTION_DEPLOYED_VERIFIED`), 13 Lambdas on `CodeSha256 A1JZvJVtWgzfA90ZQHdEQOAp40GQqOxZgLH0mJFjr5c=`. Earlier: 2026-09-13 — PTM0-S2B/S2C DEPLOYED; production acceptance Phase A (read-only) PASS; authenticated AC-6/AC-7 EXECUTED → **AC6_PASS + AC7_PASS + AC8_NON_MUTATION_PASS** (browser-observed, non-mutating; authenticated non-mutating acceptance tier complete); Google Calendar operationally degraded → `VALIDATION_FAILED`/reconnect required (write-capable, Matthew-gated, NOT executed); provider AC-9/AC-10 definitions RATIFIED (2026-09-13) → `AC9_READY_AC10_PROTECTED_REFUSAL_READY_FOR_EXPLICIT_APPROVAL` via Sequence B, both NOT EXECUTED / Matthew-gated (AC-9 intentionally mutating: OAuth+secret write); fixture AC-11–AC-14 still deferred/gated; F02 closure + PTM-0 still open))

---

## Production App

| Component | Status |
|-----------|--------|
| Web app (React/Vite) | ✅ Latest Web release: **W2C web canonical quote workflow (2026-10-08)** — source `7c1a8f1`, live artifact `assets/index-DrAWpyW_.js` (`a3616d7e…`) + `assets/index-DEfFpwho.css` (`c2f06e9b…`) + `index.html` (`cc453a6e…`), edge-verified at `toganddogs.usmissionhero.com`. Deployed W2A client foundation + W2B canonical quote editor + W2C Send Quote (DRAFT→SENT) + accepted LOW-risk `c092ed2` Google-Calendar-status handling. Prior baseline PTM-3D.1 `assets/index-D3a5IJFf.js` retired (preserved as rollback snapshot; bucket versioning disabled). Includes the deployed DOMAIN-1 tenant route. No production quote mutation performed. |
| Backend (Python/Lambda) | ✅ OPS-3A.3 DEPLOYED & VERIFIED — all 13 functions use `CodeSha256 gBjdlXDUn0+0gHHyF/W5aKv35NROe81lsQZbBf4YR6I=` (OPS-3A.3 quote UX backend: DRAFT/SUPERSEDED non-disclosing 404 guard; prior OPS-3A.2 hash `6c9QCRC…`). Active/Successful, `TENANT_RESOLUTION_MODE=multi`, AC-9 EXCLUDED. Prior S1/P1/DOMAIN-1/OPS behavior remains included; main was not deployed wholesale. |
| API Gateway | ✅ Active — production `prod -> atxpw3`; `GET /admin/tenant-info` is Cognito-authorized, Lambda-proxy integrated, and authenticated end-to-end for `test_tenant_alpha` |
| DynamoDB | ✅ Single table, shared-tenant model |
| Google Calendar | ✅ One configured Google provider connection for `tog_and_dogs`; token storage/resolution is tenant-scoped (21H). `test_tenant_alpha` remains provider `none` / `not_configured`; independent providers for multiple tenants are not claimed. |
| Postmark email | ✅ Active (notifications, payment emails); approved production transactional email provider |

## Mobile / TestFlight

| Item | Status |
|------|--------|
| Framework | Expo / React Native |
| OPS-3A.3 mobile quote UX | 🟡 Source-complete on `main 936f0a3` (client quote read/Accept/Decline screens, slices 3A.3A–3A.3D.2) — committed/pushed only. NOT built, NOT distributed, NOT in any TestFlight/App Store/Google Play/Expo channel, NOT enabled for Ryan. Backend deployment (OPS-3A.3) does not change mobile distribution. |
| Latest build | iOS 1.0.0 (6) — TestFlight; Android 1.0.0 versionCode 4 — Google Play Internal Testing |
| Internal tester (Matthew) | ✅ Active |
| External tester (Ryan) | ✅ Android internal testing resumed (2026-08-15); physical Android install confirmed; operational review completed. Full historical remediation smoke matrix on Ryan's phone is NOT claimed. |
| Apple Beta App Review | ❓ Submitted (15J); outcome `UNKNOWN / NOT VERIFIED` |
| Public stores | ❌ No Apple App Store or Google Play Production release approved |

## Stripe / Payments

| Item | Status |
|------|--------|
| Sandbox payment workflow | ✅ Fully validated (12L–14I) |
| Live Stripe mode | ❌ Blocked (usmissionhero LLC EIN pending) |
| Admin payment link UX | ✅ Deployed |
| Payment email sending | ✅ Deployed |
| Payment terms draft | ✅ Written (not published to website) |
| Test credential exposure | ⚠️ Stripe test API and test webhook-signing credential exposure identified; rotation not performed and separately approval-gated; sandbox/test-mode only |

## Tenant / Multi-Business Readiness

| Feature | Status |
|---------|--------|
| Tenant Resolution Engine | Strict claim-based resolver plus DOMAIN-1 expected-slug bridge and server-owned public-intake domain map; arbitrary headers/query parameters are not tenant authority. Generalized host registry remains future. PTM-0 audit identified separate fallback exceptions; see audit F02/F03. |
| Tenant Resolution Mode | ✅ Strict `TENANT_RESOLUTION_MODE=multi` active in production and validated (18T/18U); do not change without explicit Matthew approval |
| Tenant Isolation | Recorded bounded 11E/18V/19K and later validation remains accepted; not universal proof. PTM0-S1 closed F01: legacy/untagged admin reads are tenant-isolated, deployed, and risk-based production-accepted. F02 and later PTM-0 findings remain separately unresolved. |
| Entitlement Framework | ✅ Active with 8 enforced metrics (17A–17W) |
| Platform Admin Panel | Deployed foundation: `/platform-admin`, `/platform-admin/tenants/:companyId`, `/platform-admin/audit`; enhanced directory/details/membership remain separate PTM work. No `/platform-admin/metrics` route found in current source. |
| Platform Tenant Management Control Plane | ✅ Specification Approved (2026-08-25); PTM-0 through PTM-13 defined (including PTM-3B read-only branding, PTM-3C mobile presentation, PTM-3D Web presentation, & PTM-3E cross-platform validation); Tier-1 PTM-0..2+4+5 required before 2nd customer tenant creation (does not block existing internal test_tenant_alpha); Tier-2 PTM-3B+3D+3E required for Web launch; Tier-3 Tier-2+PTM-3C+3E for Mobile launch; `docs/planning/platform-tenant-management-control-plane.md` |
| PTM-0 implementation reconciliation | Audit complete at starting checkpoint `3d584851407d5341a4121a17ca61d27d173dc4ab`; classification C remains the historical basis for bounded remediation. **F01 / PTM0-S1 is complete** after deployment and production acceptance. **F02 is untouched/unresolved, PTM0-S2 is not started, and PTM-0 overall is incomplete.** See the audit and `docs/release-notes/ptm0-s1-production-deployment-acceptance.md`. |
| Control-plane / tenant-plane URL separation | 🟡 DOMAIN-1 backend bridge and `/t/:tenantSlug/admin` Web route are deployed; canonical tenant host/DNS separation remains unimplemented and unapproved |
| PetCare Hero brand/platform-experience program | 🧭 PLANNED (planning/documentation only, 2026-09-12). Canonical SaaS platform product name for the multi-business platform operated by USMISSIONHERO LLC; Togs & Dogs remains an independent tenant (NOT renamed). Castle/Keep/Gatehouse/Realm/Vault/Registry/Watchtower/Herald/Marketplace/Crown are conceptual architecture terms only (no resource renames). Master tracker `docs/backlog/petcare-hero-brand-platform-experience.md` (workstreams PCH-A..PCH-R); cross-references PTM/DOMAIN/Phase 24A. No implementation, deployment, tenant, Stripe, or mobile-distribution change. |
| Strict-mode observation | ✅ Post-enable monitoring complete (18U — PASS) |
| Second tenant | ✅ Internal test tenant `test_tenant_alpha` created and validated (19D/19E); future customer/additional tenant provisioning remains approval-gated |
| Second-tenant application landing | ✅ `/t/test-tenant-alpha/admin` is deployed; authenticated tenant-route isolation and the real API Gateway tenant bootstrap are verified for the internal Alpha tenant |
| Tenant provisioning script | ✅ Dry run and controlled test-tenant apply validated (19B/19D) |
| Tenant display branding | Shared React/Expo architecture approved; bounded Web PTM-3D.1 neutral/Alpha presentation deployed and validated. General Mobile tenant bootstrap and full PTM-3B/3C/3E acceptance are not established by that Web result. PTM-10 remains flat DNS-safe slug architecture, not deployed. |
| Tenant disable & restore | ✅ Gated & Validated in Production (20F — PASS) |
| Google Calendar Per-Tenant Token Isolation | ✅ Deployed & Validated (21H — PASS) |

## Current Blockers

| Blocker | Impact | Owner |
|---------|--------|-------|
| EIN unavailable | Live Stripe payments blocked | Matthew (IRS) |
| Remaining PTM-0 authority/boundary conflicts | Blocks broad customer-ready signoff, not a rollback directive. F01 is closed by completed PTM0-S1; F02 source/artifact remediation is now DEPLOYED (S2B backend + minimal S2C frontend), but F02 closure still depends on the separately authorized production acceptance (NOT started); F03–F08 remain separately scoped. Existing Tier-1 gate is unchanged. | Matthew / independent reviewer |

## Current Work and Latest Closeouts

- OPS-3A.2 Client Quote Accept/Decline production deployment (**DEPLOYED / VERIFIED / COMPLETE — 2026-10-05**)
  - Disposition `PETCARE_HERO_OPS3A2_PRODUCTION_DEPLOYED_VERIFIED`. Matthew-approved Gate B applied the exact reviewed saved plan `ops3a2-clean-rc-20261005.tfplan` (SHA256 `350c9e9f…`, size 171530) from the clean deployment-only RC `release/ops3a2-clean-rc` @ `95bb45837a3b7b31432f954a8d3328884b6d71b2`: `Apply complete! Resources: 15 added, 14 changed, 1 destroyed`.
  - All 13 Lambdas updated **in place** (no recreation) to deployed `CodeSha256 6c9QCRC/swzv6BKPsi5YEnoqp0KJzpfjbXPxIHrW84g=` (from the OPS-3A.1D `A1JZv…`), all Active/Successful, **zero environment-variable changes** (`admin` `STRIPE_SECRET_KEY` preserved present/non-empty; value never displayed). Terraform state converged for all 13 Lambda resources; no state surgery.
  - Two Cognito-protected quote-action routes are **live** on REST API `a022yxuiue`: `POST /client/quotes/{requestId}/accept` (`s08tkp`) and `POST /client/quotes/{requestId}/decline` (`bamqgq`) — both `AWS_PROXY` → existing admin Lambda (authorizer `r0gk6r`), OPTIONS/CORS (`NONE`+`MOCK`) on each; API Gateway deployment replaced (`hhryhc`, prior `wsmits` destroyed) and stage `prod -> hhryhc`.
  - **AC-9 remained EXCLUDED / not deployed** (clean RC `google_auth_handler.py` == pre-AC-9 deployed-equivalent baseline; the 13-Lambda hash change carries only the approved OPS-3A.2A quote accept/decline code, not AC-9). Deferred features remain inactive (exactly 13 prod Lambdas). No `TENANT_RESOLUTION_MODE=multi` change, no second tenant, no Stripe change, no production functional-test data, no payments, no Ryan/App-Store/TestFlight/Google-Play change.
  - RC `95bb458` remains **local/unpushed/unmerged**, retained pending separate RC-cleanup authorization; `main df56e57` unchanged except this documentation closure. Mobile quote-acceptance UI does **not** exist yet. Next recommended sequence (both separately gated): (1) RC cleanup / housekeeping, then (2) OPS-3A.3 mobile-first client quote UX. See [OPS-3A.2 deployment record](../release-notes/ops3a2-production-deployment.md).

- OPS-3A.1D Quote API Routes production deployment (**DEPLOYED / VERIFIED / COMPLETE — 2026-10-05**)
  - Disposition `PETCARE_HERO_OPS3A1D_PRODUCTION_DEPLOYED_VERIFIED`. Matthew-approved Gate B applied the exact reviewed saved plan `ops3a1d-clean-rc-tfvars-20261005.tfplan` (SHA256 `28c1a1be…`) from the clean deployment-only RC `release/ops3a1-clean-rc` @ `4e391c1cd67db649571f29de9099bddb11eda92d`: `Apply complete! Resources: 27 added, 14 changed, 1 destroyed`.
  - All 13 Lambdas updated **in place** (no recreation) to deployed `CodeSha256 A1JZvJVtWgzfA90ZQHdEQOAp40GQqOxZgLH0mJFjr5c=`, all Active/Successful, with **zero environment-variable changes** (`admin` `STRIPE_SECRET_KEY` preserved present/non-empty; value never read/displayed). Terraform state is now converged with this deployed 13-Lambda package (prior S1-era hash drift resolved; no state surgery).
  - Three Cognito-protected quote routes are **live** on REST API `a022yxuiue`: `PATCH /admin/requests/{requestId}/quote`, `POST /admin/requests/{requestId}/quote/send`, `GET /client/quotes/{requestId}` — all `AWS_PROXY` → existing admin Lambda, OPTIONS/CORS on all four quote resources; API Gateway deployment replaced (`wsmits`, prior `atxpw3` destroyed) and stage `prod` updated.
  - Deferred features remain **inactive** in production (no `cognito_email_sender`, `platform_preview`, or `platform_onboarding`; exactly 13 prod Lambdas). **AC-9 remains present on `main`** but was intentionally **excluded from the deployed OPS-3A.1 RC** (the RC is a deployment-only lineage from `cc55e21`, not the replacement main lineage). No Stripe environment/config change, no tenant-resolution change (`TENANT_RESOLUTION_MODE=multi` unchanged), and no production-data creation occurred.
  - RC `4e391c1` remains **local/unpushed** (RC is a production artifact, not the main lineage; `main` already contains the approved quote implementation, API definitions, and Terraform hygiene). `main` is `626f36b` + this documentation closure. Next recommended slice: **OPS-3A.2 client Accept/Decline planning/audit** (planning first; preserves the approved quote contract — dedicated Accept/Decline endpoints, `expected_revision` required, stale → 409, authoritative `quote_status`, acceptance does NOT auto-approve booking, payment semantics unchanged). RC cleanup is a separate housekeeping task. See [OPS-3A.1D deployment record](../release-notes/ops3a1d-production-deployment.md).

- PTM0-S2B + minimal S2C production acceptance — Phase A read-only (**PASS — 2026-09-12**)
  - Disposition `PTM0_S2BC_PRODUCTION_ACCEPTANCE_PHASE_A_READ_ONLY_PASS`, executed against `9dc2cc1df6b6106527ee4ee85a5ffc998c390cc3`. AC-1 (13 Lambdas Active/Successful/`OLAqPQtc4vYwMSnRSZxV1mJTmVoOYiEsUl8aXBVVt9I=`/TRM=multi, control-plane reads), AC-2 (unauth `/admin/auth/health` → 403 route-not-published; not authorizer-401; handler `SCHEDULED_HEALTH_ONLY` is defense-in-depth via local tests), AC-3 (unauth `/admin/auth/status` → 401), AC-4 (edge index.html `7546B2CC…`, JS `9184A290…`, CSS `69A7D7BC…` exact), AC-5 (backend 160 + frontend 9 passed; local/frozen/mocked; no prod requests), AC-8 (all markers count=0 in deploy + Phase A windows across 12 present log groups, `ses-feedback` uninvoked; primary Google user-token secret `LastChangedDate 2026-09-04` predates activity → no token write).
  - Zero mutations, zero provider/OAuth, zero authenticated acceptance in Phase A read-only itself. AC-6/AC-7 definitions RATIFIED / AUTHORITATIVE (2026-09-13); authenticated acceptance subsequently **EXECUTED and PASSED** the same day (browser-observed): **`AC6_PASS`** (`GET /admin/auth/status` → truthful passive `VALIDATION_FAILED`; `CONNECTED` not required), **`AC7_PASS`** (`GET /admin/tenant-info` → correct Togs & Dogs tenant context, authoritative authenticated ownership, no fallback/cross-tenant; numeric HTTP 200 not directly captured but endpoint-derived state sufficient), **`AC8_NON_MUTATION_PASS`** (pre/post markers unchanged, all refresh/save/error=0, secret `LastChangedDate` unchanged `2026-09-04`, no secret value read). This completes the **authenticated non-mutating acceptance tier**; no provider refresh/persist/OAuth/reconnect/write occurred. Operational follow-up: primary Google Calendar is `VALIDATION_FAILED` / needs reconnect (write-capable OAuth mutation, Matthew-approval-required, NOT executed). See [Phase A acceptance record](../release-notes/ptm0-s2bc-production-acceptance-phase-a.md). AC-9/AC-10 (provider/OAuth) definitions now RATIFIED / AUTHORITATIVE (2026-09-13) in the same record → `AC9_READY_AC10_PROTECTED_REFUSAL_READY_FOR_EXPLICIT_APPROVAL` via **Sequence B** (AC-9 = controlled reconnect restoring `VALIDATION_FAILED`→`CONNECTED`; AC-10 = protected-primary 409 `PROVIDER_DISCONNECT_PROTECTED` refusal, no real disconnect). Both **NOT EXECUTED**; AC-9 is intentionally mutating (DynamoDB OAuth-state writes + external Google consent/exchange + provider-secret write) and both AC-9 execution and the authenticated AC-10 request stay Matthew-gated; Calendar remains `VALIDATION_FAILED` until AC-9 is authorized and succeeds. Still deferred/gated: AC-11–AC-14 (P2–P5 synthetic fixtures) separate fixture-creation authorization. Full acceptance set NOT complete; F02/PTM-0 remain open. See [Phase A acceptance record](../release-notes/ptm0-s2bc-production-acceptance-phase-a.md).

- PTM0-S2B + minimal S2C coordinated production deployment (**DEPLOYED — ARTIFACT IDENTITY VERIFIED — PRODUCTION ACCEPTANCE NOT STARTED — 2026-09-12**)
  - Disposition `PTM0_S2BC_COORDINATED_PRODUCTION_DEPLOYMENT_COMPLETE_ACCEPTANCE_NOT_STARTED`. Executed in mandatory order: frontend S2C first (S3 sync + verify), then backend S2B. Repo checkpoint `cc55e21850adbd8fa0735424e8fc748185904172` unchanged by the deployment.
  - Frontend: `togs-and-dogs-prod-toganddogs-hosting` = exactly 11 approved objects (0 missing/unexpected/mismatch); retired `assets/index-CdPio7XK.js` removed; CloudFront `E35L00QPA2IRCY` invalidation `I73981UKKDWC4PGQI6KMA4Y83V` (`/*`) Completed; edge-verified index.html `7546B2CC…`, JS `assets/index-D3a5IJFf.js` `9184A290…`, CSS `assets/index-BroXJAxV.css` `69A7D7BC…`. Retired-JS path returns SPA index fallback (200 = index.html), not the old asset.
  - Backend: all 13 Lambdas code-only updated from the exact retained S2B ZIP `38B02A3D…` (not rebuilt, no Terraform) to CodeSha256 `OLAqPQtc4vYwMSnRSZxV1mJTmVoOYiEsUl8aXBVVt9I=`, all Active/Successful, `Publish=False`; operator config unchanged; `TENANT_RESOLUTION_MODE=multi` unchanged (pre-existing, not enabled here). `platform-preview` and `cognito-email-sender` untouched. (Verification note: AWS-managed `RuntimeVersionConfig` re-resolved on code update — a benign non-operator field, investigated; operator config confirmed unchanged.)
  - Rollback reference: S2 RC1 backend ZIP `0849…` / CodeSha256 `CElAcSjErchfDbW2pL63iijo8J6qYAtK0QxxZ9pCGVQ=`; prior web lineage `3025f2f`/`index-CdPio7XK.js`. No production acceptance, application/data, provider/OAuth/Calendar, Stripe, mobile, Terraform, IAM, API Gateway, Secrets Manager, DynamoDB, Cognito, or Route 53 change occurred. See [S2BC deployment checkpoint](../release-notes/ptm0-s2bc-coordinated-production-deployment.md).

- PTM0-S2B + minimal S2C (**ARTIFACTS INDEPENDENTLY APPROVED — NOT YET AUTHORIZED FOR DEPLOYMENT — 2026-09-12**)
  - Disposition `PTM0_S2BC_ARTIFACTS_INDEPENDENTLY_APPROVED`. Backend frozen source `414312a1caf91b03dcce7bc093d3c0ae579c9888` (tree `86602e6084748f49f3439a7498722bc218d9d7c7`, parent S2 RC1 `b32b374e45cac09dc7006047954ff60c041b0bf0`); canonical ZIP `38B02A3D0B5CE2F6303129D1499C55D66253995A0E62212C525F1A5C1555B7D2`, 41 entries, exactly 5 changed runtime entries vs the deployed RC1 package. Frontend frozen source `709f7cf1e55bba4b3b176c10fc83861f9917559e` (tree `841f26625703da8efba45b962b183d91ebc3651f`, parent PTM-3D.1 web `3025f2f1e3991f990d0d4adde79b910e955fd6d1`); build manifest `2EF7F45902FF9DE2F865B3AF6EB217EFF42D9F25573B5E3F4887D181934CEBE6`, new JS `assets/index-D3a5IJFf.js`, CSS byte-identical to deployed baseline.
  - Deployment contract: separate artifacts, production-ready only together, ordered **frontend S2C first → verify → backend S2B second → verify 13 Lambda CodeSha256 → acceptance separately authorized**. Backend must not deploy first (deployed web does not yet represent truthful `UNKNOWN`); S2C is backward-compatible with the current backend. Rollback boundaries stay separate; web must not roll back to a pre-`UNKNOWN` build while S2B is active; backend code rollback does not reverse consumed OAuth transactions or provider-state writes.
  - Release branches remain **unpushed**; `main` unchanged; two untracked S2A.2d review docs untouched. Retained artifacts under `scratch/ptm0_s2bc_rc/`. Production deployment **NOT YET AUTHORIZED**; acceptance remains **PARTIAL / PRELIMINARY — P1 only**; P2–P5 deferred; S2D.2/S2E not started; F02/PTM-0 **INCOMPLETE**. See [S2BC pre-deployment checkpoint](../release-notes/ptm0-s2bc-pre-deployment-artifact-checkpoint.md).

- PTM0-S2A.3 + S2D.1 (**DEPLOYED — NOT FULLY PRODUCTION-ACCEPTED — 2026-09-09**)
  - Deployment: `PTM0_S2_RC1_INDEPENDENT_PRODUCTION_DEPLOYMENT_APPROVED`; RC `b32b374e45cac09dc7006047954ff60c041b0bf0`, tree `e8c1fcbef2e8bc28c8fc690e23293321f2664ea4`, exact canonical ZIP `0849407128C4ADC85F0DB5B6A4BEB78A28E8F09EAA600B4AD10C7167DA421954` on all 13 Lambdas. Main remains `0f50443ebe5325ce8f2c926fe716841abfd14a73`.
  - P1: `PTM0_S2_P1_INDEPENDENT_READ_ONLY_ACCEPTANCE_APPROVED`; Alpha metadata valid, provider/calendar binding absent, strict multi unchanged. S2 acceptance: **PARTIAL / PRELIMINARY — P1 only**.
  - Fixture discovery: `PTM0_S2_P2_P5_FIXTURE_DISCOVERY_INDEPENDENTLY_APPROVED`. P2–P4 lack approved existing Alpha request/job fixtures; P5 lacks a documented controlled synthetic foreign fixture. **DEFERRED / UNEXECUTED, not failures and not functional passes**. No fixture creation without separate explicit Matthew approval; no Ryan/customer workflow used. Offline/package evidence remains valid.
  - S2B/S2C/S2D.2/S2E **NOT STARTED**; F02/PTM-0 **INCOMPLETE**. Next recommendation is separately authorized S2B passive-status/tenant-authority planning, not implementation. See [authoritative S2 disposition](../release-notes/ptm0-s2-production-deployment-acceptance.md). No unrelated production, Stripe live, tenant creation or tester/distribution work authorized.

The S1 closeout below preserves its historical deployment/acceptance evidence; its package and then-not-started S2 wording are superseded by the S2 checkpoint above.

- PTM0-S1 legacy/untagged record read isolation (**DEPLOYED / PRODUCTION ACCEPTANCE PASS / COMPLETE — 2026-09-03**)
  - Authoritative disposition: `PTM0_S1_PRODUCTION_ACCEPTANCE_EVIDENCE_SUFFICIENT`. F01 is complete. The isolated RC `c31be0ab6f95ba77707f33980cadc0c998dda6e3` deployed across the shared 13-Lambda package with `0 added / 13 changed / 0 destroyed`, zero replacements, and deployed `CodeSha256 kmf9B9gD4pZ1wy1plBDVwSVtAIbNl7ybOdqxjVMemiI=`. Terraform state is serial `519` on unchanged lineage `7235fddd-c101-fe62-7669-7b7b3d858955`.
  - Live evidence proved Alpha denial and primary compatibility for the same untagged request, tagged-list compatibility, wrong-company exclusion, safe generic 503 behavior at the 16-read traversal cap, authorized cursor continuation, and Platform Admin separation. Offline adversarial coverage includes null/empty/malformed tags, authorized–excluded–authorized ordering, and client-ID collision isolation. Deployed-identical focused tests passed `118/118`; production fixtures were not required or created.
  - Boundaries: **PTM0-S1 completion does not equal PTM-0 completion**. F02 remains untouched/unresolved, PTM0-S2 is not started, and PTM-0 overall remains incomplete. Strict multi, tenant inventory, Stripe sandbox status, Ryan testing, and Mobile/TestFlight/App Store state are unchanged. See `docs/release-notes/ptm0-s1-production-deployment-acceptance.md`.

- PTM-0 Source-of-Truth Reconciliation (AUDIT COMPLETE / OVERALL IMPLEMENTATION INCOMPLETE — 2026-09-02)
  - Repository-only comparison established **C — narrow implementation changes required**, disposition `PTM0_ARCHITECTURE_CONFLICT_FOUND`. The audit remains the historical source for F01–F08; F01 has since been closed by PTM0-S1, while F02 and later findings remain separately scoped.

The Phase 24A entries below preserve their local-closeout wording at the time each phase was committed. The authoritative current mobile distribution state is the corrected internal pair: iOS `1.0.0 (6)` on TestFlight and Android `1.0.0` versionCode `4` on Google Play Internal Testing. Phase 24A mobile work is internally distributed and revalidated, but not publicly released.

- B1A Real Web/API Write-Path Validation (✅ PASS / SUCCESSFUL PERSISTED-WRITE GAP CLOSED / ALPHA BASELINE RESTORED — 2026-09-02)
  - At checkpoint `64e37128413f06fa508d13d4cea57428de98154a`, one Matthew-approved Profile Only `POST /admin/staff` through `/t/test-tenant-alpha/admin` succeeded with one non-bypass `ENTITLEMENT_ALLOWED` max_staff event (`current_count=0`, `max_allowed=1`). UI success and the deployed HTTP 200 proxy contract support the success path; raw response/session material was not captured.
  - Exactly one temporary item persisted at `COMPANY#test_tenant_alpha / STAFF#staff_eb16cb8b`, marked `SYNTHETIC_B1A_REAL_API_ALPHA_20260902_R181942Z`. One exact conditional cleanup returned matching `ALL_OLD`; consistent inventory moved 1 -> 2 -> 1 and ended at `TENANT#test_tenant_alpha / METADATA`, with staff/marker counts 0/0.
  - Zero unexpected records, notifications/Postmark, Calendar, Cognito mutation, async workflow activity, Lambda errors, or Decimal errors. Primary-tenant isolation PASS. All 13 Lambdas retained the approved P1 hash and Active/Successful health, strict multi remained unchanged, API stayed `prod -> atxpw3`, and state remained serial 516 on the same lineage.
  - FULL END-TO-END B1A IS NOT CLAIMED. Real-route intake, M&G, approval, asynchronous job creation, assignment, downstream notifications, and downstream Calendar remain unproven. Earlier direct-Lambda backend, real API read-only, and cleanup evidence remain separate.
  - Next-work classification A: remaining full-route workflow is a future optional confidence test, not an automatic release blocker or authorization to execute. Existing specific capability/customer-tenant gates remain in force; do not repeat the completed one-write/one-delete run.
  - See: `docs/release-notes/b1a-real-web-api-write-path-validation.md`

- P1 Decimal Entitlement Serialization (✅ DEPLOYED / PRODUCTION ACCEPTANCE PASS / COMPLETE — 2026-09-02)
  - The reviewed runtime delta applies the existing canonical `DecimalEncoder` to structured entitlement decision logs without changing enforcement, tenant resolution, limits, messages, or failure behavior.
  - The exact package was deployed across all 13 Lambdas through the approved `0 add / 13 change / 0 destroy` saved plan. Terraform state is serial `516` on lineage `7235fddd-c101-fe62-7669-7b7b3d858955`; API remains `prod -> atxpw3`.
  - One Matthew-approved real Web/Cognito/API Gateway `POST /admin/staff` for `test_tenant_alpha` reached non-bypass `check_limit(max_staff)` and emitted exactly one target `ENTITLEMENT_ALLOWED` limit event with numeric `current_count=0` and Decimal-backed `max_allowed=1`. JSON parsed; Decimal serialization and Lambda error counts were zero.
  - The protected-address guard returned the expected HTTP 403 before persistence. Alpha remained at its exact metadata-only baseline; records created/updated/deleted were `0/0/0`, and Postmark/Calendar activity was zero.
  - P1 is no longer an active blocker. The separately approved B1A representative real Web/API staff-write validation and exact cleanup subsequently passed; see the distinct closeout above. The guarded P1 probe itself still created no record and must not be repeated.
  - See: `docs/release-notes/p1-decimal-entitlement-serialization-production-acceptance.md`

- API Gateway Semantic Deployment Fingerprint (✅ INFRA-GATE-A V2 COMPLETE / DOMAIN-1 RC REBUILD PLANNING READY — 2026-08-24)
  - Reviewed commit `8d6e38b4488cf8eb4a39d8f4b069aa0d5367875d` was fast-forwarded unchanged into `main`. The original `route-gate-a-b1a-route-20260824.tfplan` remains permanently rejected and must never be applied; DOMAIN-1 requires a rebuilt RC and fresh plan after this completed infrastructure migration.
  - Replaced the 81-whole-provider-object `jsonencode` trigger with an explicit semantic manifest and provider-independent typed canonicalizer. Optional maps become `{}`, sets/lists become sorted `[]`, strings become `""`, and booleans/numeric defaults are explicit.
  - Fingerprinted behavior covers 53 resources, 54 non-CORS methods, 54 integrations, 47 CORS resources, the Cognito authorizer reference, response behavior, and both gateway responses. Provider-generated IDs and Lambda package metadata are excluded.
  - E3A `POST /admin/job/start` and `GET /admin/requests/{requestId}` remain semantically covered. DOMAIN-1 application/runtime files were not changed.
  - INFRA-GATE-A used the explicitly approved saved plan, then Terraform stopped before any managed AWS resource changed because `jsondecode(file(...))` had recorded LF raw input at plan time and saw semantically identical CRLF raw input at apply time. Production API deployment and stage remain `886zij`; API, authorizer, and all 13 Lambda fingerprints are unchanged.
  - State serial advanced 508 → 509 with unchanged lineage and canonically identical 250 managed resources/outputs. Serial 509 is authoritative; no decrement or manual state edit is appropriate. Failed plan SHA-256 `9629B084680E0E519B9C7F0CEE153514F99F68BA89961DA9CBEBDA6C105D99FA` is permanently invalid and must never be retried.
  - The remediation moves the object into native `deployment-semantics.tf.json`, eliminating the external raw `file()` result while retaining parsed semantic canonicalization. A narrow manifest-only LF attribute is defense in depth.
  - Validation: Terraform tests 10/10; Windows provider-free LF/CRLF/compact saved-plan stability pass; static source/config coverage and raw-byte audit pass; format and validate pass; tenant-route plus E3A 38/38; disabled-tenant/Platform boundaries 34/34; shared constants/API 24/24 and adapters 9/9 in an LF-neutral clone; Python compile and diff check pass.
  - A prior inspection identified Stripe test API and test webhook-signing credential exposure. No values were reused or recorded. Rotation was not performed and requires separate approval; Stripe remains sandbox/test-mode only.
  - Independent review returned `LINE-ENDING FIX APPROVED FOR MIGRATION-RC PLANNING`. Fresh branch `release/api-semantic-fingerprint-migration-v2-rc` starts from deployed baseline `732e48b`, excludes DOMAIN-1/unrelated main, and has zero `src/`, Web, Mobile, or shared-contract differences.
  - Production-scoped manifest validates at 50 resources, 52 methods, 52 integrations, 44 CORS resources, and two gateway responses. Plan-source `6f130fb4ba6d07b457a0466d8ee1f301dd6ba2da`; final pushed RC `02e5bfda9310e7c80884b34f9c2d61ebf0d9b8bb`.
  - Fresh locked, refresh-enabled state-509 plan `infra/prod/api-semantic-fingerprint-migration-v2-20260824.tfplan`, SHA-256 `519E3EE19BE40A9EE790D00736DD08857B312FE6B83EF7D5D6B265F3AAD86004`, is exactly 1 add, 1 change, 1 destroy: triggers-only API deployment replacement plus stage `deployment_id` only. Complete plan review found exactly two meaningful addresses and zero Lambda/API-topology/IAM/data/auth/DNS/Web/Mobile drift.
  - Matthew explicitly approved and the exact verified saved plan applied once from `2026-08-25T00:27:41.3307060Z` to `2026-08-25T00:27:46.9727543Z`. Terraform exited 0 with exactly 1 added, 1 changed, 1 destroyed. State advanced 509 → 510 on the unchanged lineage.
  - Production stage `prod` moved from deployment `886zij` to new immutable deployment `atxpw3`; the old deployment was removed after the stage transition. Live inventory remains 51 paths, 96 methods, 96 integrations, one authorizer, and 48 authorizer assignments. Topology, authorizer, and stage-config fingerprints are unchanged.
  - All 13 Lambda code/config fingerprints remain exactly equal to the pre-apply aggregate `0240C7A1...B011D4`, and every function remains Active/Successful. Non-write smoke returned expected 401/200/200; the observed API metric window contained one expected 4xx and zero 5xx, with no Lambda import/init error evidence.
  - INFRA-GATE-A v2 is complete. DOMAIN-1 subsequently used a fresh separately reviewed state-510 plan that proved and applied 0 add, 13 change, 0 destroy with zero API deployment/stage churn. B1A was separately blocked at this infrastructure checkpoint; its backend workflow, read-only real API, and cleanup gates later completed, and the representative real Web/API staff-write proof subsequently passed on 2026-09-02. Full E2E is not claimed. Stripe test-secret rotation remains separately blocked and approval-gated.
  - See: `docs/release-notes/api-gateway-semantic-deployment-fingerprint-infrastructure-rc.md`, `docs/release-notes/api-gateway-semantic-fingerprint-migration-plan.md`, `docs/release-notes/api-gateway-semantic-fingerprint-line-ending-remediation.md`, `docs/release-notes/api-gateway-semantic-fingerprint-migration-v2-plan.md`, and `docs/release-notes/api-gateway-semantic-fingerprint-migration-v2-deployment.md`

- DOMAIN-1 + B1A-ROUTE (✅ ROUTE-GATE-A/B/C + B1A GATE-A/B/C COMPLETE / ALPHA BASELINE RESTORED / REAL WEB/API WRITE-PATH VALIDATION PASS — 2026-09-02)
  - PTM-3D.1 (Neutral Platform Presentation Boundary): DEPLOYED & AUTHENTICATED ACCEPTANCE COMPLETE on 2026-08-27 (`web/src/utils/tenantPresentation.js` + `web/index.html` + `ClientPortal.jsx` + `AdminDashboard.jsx`). Introduced `NEUTRAL_PLATFORM_PRESENTATION` (`display_name: 'USMissionHero'`, `document_title: 'Pet Care Operations Platform | USMissionHero'`, `team_label: 'Pet Care Operations Team'`). Deployment source: RC `release/ptm-3d1-neutral-platform-presentation-rc` @ `3025f2f1e3991f990d0d4adde79b910e955fd6d1` (baseline `e1b6fc3fed5bb8f84e0bbf653c5be1cdb5223d04`). Uploaded JS: `assets/index-CdPio7XK.js` (`0C30076E...`). Replaced index: `index.html` (`B4D9544C...`). Retained CSS: `assets/index-BroXJAxV.css` (`69A7D7BC...`). CloudFront invalidation `I8FUOAOD8KWYZKY166XDGS13TP` (`Completed`). Superseded `assets/index-B0EC2fOq.js` deleted. Read-only authenticated acceptance session for `test_tenant_alpha`: 100% PASS (`Test Tenant Alpha | Pet Care Portal` title, zero primary tenant data leak, Platform Admin 404 boundary, logout title reset to `Pet Care Operations Platform | USMissionHero`, invalid tenant neutral fallback, 0 CloudWatch errors, 0 production writes). At that checkpoint B1A remained separately approval-gated; its backend/read-only/cleanup gates later completed, and the representative real Web/API staff-write proof subsequently passed on 2026-09-02. Full E2E is not claimed. Zero backend/AWS/DNS/Cognito mutations.
  - B1A (Tenant-Scoped Booking & Scheduling Execution): GATE-B CONTROLLED WORKFLOW EXECUTION COMPLETE & DEVIATIONS RECONCILED on 2026-08-27. Executed Matthew-approved Gate B: 1 physical assignable Alpha staff created (`STAFF#staff_alpha01` via direct DynamoDB `put_item` due to Decimal serialization error in `POST /admin/staff`), 1 synthetic intake submitted (`REQ#3fba9817...`, `CLIENT#750d5e1a...`, marker `SYNTHETIC_B1A_ALPHA_20260827`), pre-approval M&G verified (`VERIFY_MEET_GREET` -> `MG_COMPLETED`) because deployed approval requires completed M&G state, request approved (`APPROVED`), job created asynchronously (`JOB#43fa73ef...`, linked pet `PET#3dc14dec...`), and sitter assigned (`ASSIGNED`). Gate-B workflow actions used direct Lambda invocation with constructed API Gateway-style events, so Gate B validated backend handler/business logic but did not validate real API Gateway routing or the Cognito authorizer. Exactly 2 controlled Postmark emails were sent only to the approved test recipient. Google Calendar sync skipped (`calendar_skipped`). 100% tenant isolation (0 primary tenant data leakage). The exact eight created keys are recorded in `docs/release-notes/b1a-api-gateway-read-only-validation.md` for separately approval-gated Gate-C cleanup. Zero cleanup performed. Zero code/deployment/infra mutations.
  - B1A API-GATEWAY READ-ONLY VALIDATION COMPLETE on 2026-08-28. Production contract confirmed `GET /admin/tenant-info` on API `a022yxuiue`, stage `prod`, deployment `atxpw3`, Cognito authorizer `r0gk6r`, and Lambda proxy `togs-and-dogs-prod-admin`. An unauthenticated real HTTP request returned the expected `401`; Matthew then authenticated privately and a fresh route reload rendered `Test Tenant Alpha | Pet Care Portal`, proving the real Web → API Gateway → Cognito authorizer → Lambda → tenant-resolution read path. No Platform Admin navigation or primary-tenant operational data appeared. Alpha inventory was exactly 9 before and after (1 baseline metadata + the exact 8 preserved B1A artifacts), with zero missing/unexpected keys; count-only evidence found zero `tog_and_dogs` items created/updated in the B1A window and zero primary-tenant items carrying the synthetic B1A IDs. At this historical checkpoint the `POST /admin/staff` Decimal defect remained open; it was subsequently deployed and production-accepted under P1. Gate C was still pending at this validation checkpoint and subsequently completed under separate explicit approval.
  - B1A GATE-C SYNTHETIC CLEANUP COMPLETE on 2026-08-28 for run `SYNTHETIC_B1A_ALPHA_20260827`. A hard precondition proved the exact 9-item Alpha state (1 baseline + 8 documented synthetic keys); all eight exact records then passed consistent-read tenant/run-link verification immediately before key-specific conditional deletion. Post-cleanup consistent reads proved all eight keys absent and `test_tenant_alpha` restored to exactly `TENANT#test_tenant_alpha / METADATA`. The Alpha Cognito identity remains enabled, `CONFIRMED`, and tenant-mapped; API remains `prod -> atxpw3`; all 13 Lambdas remain Active/Successful. No `tog_and_dogs` record was read as workflow data, modified, or deleted. No email, Calendar, workflow API/Lambda invocation, deployment, configuration, Cognito, DNS, Mobile, Stripe, or other production write occurred. Historical Gate-B deviations and the passed API-layer read-only validation remain recorded. At that cleanup checkpoint, real Web/API write-path validation remained outstanding; the representative staff-write proof subsequently passed on 2026-09-02. Full E2E is not claimed. At this historical checkpoint the P1 `Decimal` defect had only a reviewed local fix; P1 was subsequently deployed and production-accepted.
  - See: `docs/planning/adr-domain-1-tenant-access-routing.md`
  - See: `docs/release-notes/domain-1-b1a-route-local-implementation.md`
  - See: `docs/release-notes/domain-1-b1a-route-backend-v2-rc.md`
  - See: `docs/release-notes/domain-1-b1a-route-test-harness-triage.md`
  - See: `docs/release-notes/domain-1-b1a-route-backend-v3-rc.md`
  - See: `docs/release-notes/domain-1-b1a-route-backend-v3-deployment.md`
  - See: `docs/release-notes/domain-1-b1a-route-web-v2-rc.md`
  - See: `docs/release-notes/domain-1-b1a-route-web-v2-deployment.md`
  - See: `docs/release-notes/b1a-api-gateway-read-only-validation.md`
  - See: `docs/release-notes/b1a-gate-c-synthetic-cleanup.md`

- Ryan Slice E3B.1 Mobile Visit Workflow Safety Remediation (✅ IMPLEMENTED / VALIDATED / NOT DEPLOYED / NOT IN CURRENT INTERNAL BUILDS — 2026-08-20)
  - One resolver now supplies authoritative child identity to both Start and Complete. Occurrence identity wins; route/occurrence or parent/occurrence disagreement fails safe with no mutation. Singular legacy identity works without a route ID; ambiguous multi-child identity remains blocked.
  - A synchronous shared visit-mutation ref lock prevents duplicate immediate Start calls and Start/Complete races. Mounted/request-sequence guards reject stale async results. Start uses server/refetched metadata only and adds no `IN_PROGRESS`; Complete remains exact-child, passes notes, and never invokes parent review `COMPLETED`.
  - Failed exact hydration retains safely known parent dates/windows as distinct refresh-required, non-actionable placeholders with no guessed child IDs. The unchanged 1 + N Mobile hydration remains a future optimization.
  - Validation: focused E3B.1 19/19; related Mobile integration 23/23; Mobile contracts/colors 15/15; full Mobile 148/148 across 16 suites; TypeScript; shared 24/24, 7/7, and 9/9; unchanged E3A 24/24; diff check pass. No Mobile lint script is configured. No build/distribution occurred.
  - See: `docs/release-notes/ryan-slice-e3b1-mobile-visit-workflow-safety-remediation.md`

- Ryan Slice E3B Mobile Occurrence Selection and Start → Complete (✅ IMPLEMENTED / VALIDATED / NOT DEPLOYED / NOT IN CURRENT INTERNAL BUILDS — 2026-08-20)
  - Mobile consumes E3A exact child occurrences; Check-In date × window children remain distinct and exact `job_id` reaches Start/Complete.
  - Start uses server metadata, blocks duplicate taps, and reconciles ambiguous failure by exact refetch. No `IN_PROGRESS` exists.
  - Singular legacy identity remains compatible; ambiguous multi-child identity blocks instead of invoking parent-wide Complete. Full Mobile 132/132 and TypeScript pass. No build/distribution occurred.

- Ryan Slice E3A Child Start Contract and Occurrence Read Model (✅ HISTORICAL 2026-08-23 CHECKPOINT / DEPLOYED TO PRODUCTION / GATE B0 COMPLETE)
  - Authenticated `POST /admin/job/start` targets exactly one canonical `ASSIGNED` child JOB. A conditional atomic update writes authoritative server UTC `started_at`, authenticated actor metadata, update metadata, and exactly one `JOB_STARTED` child audit entry.
  - Child and parent canonical statuses and assignment remain unchanged; `IN_PROGRESS` was not added. Start creates no job/request, Calendar mutation, or notification.
  - Owner/admin authorization follows existing per-job conventions; staff must match the child `worker_id`. Tenant ownership is enforced. Replays return the original timestamp without writing, and concurrent losers use a strongly consistent read to resolve the persisted winner.
  - Existing exact-request reads now expose distinct, deterministic child occurrences—including multi-date Walk, Check-In date×window, and fixed Overnight—with parent relationship, schedule, assignment, Start, and completion metadata. Legacy singular `job_id` and missing optional metadata remain compatible without migration.
  - Complete is unchanged and remains valid with or without prior Start. E3A itself includes no Mobile Start UI; E3B and E3B.1 remain not built, distributed, or deployed.
  - Validation: focused 24/24; affected backend 137/137; full backend 977 passed / same 100 exact-checkpoint failures versus 953 / 100; shared/adapters pass; full Web 310/310 plus legacy 99/99/build; full Mobile 128/128/typecheck; diff check pass.
  - Matthew-approved Gate A deployed RC `732e48b930f6fd9aac958351c4ac7823c14cf3e0` using only saved plan SHA-256 `01DA5C94E022420A0E3456ED888F9800DDD972FACA32BF61106FFE801B696854` and backend ZIP SHA-256 `C7E407664A170CA1C2077029E6750BDEBE736E648E505666DE3DED091C66635A` (`14 added, 14 changed, 1 destroyed`).
  - All 13 Lambdas are Active/Successful with the approved code hash and unchanged configuration fingerprints. API Gateway deployment `886zij`, Cognito authorization, Lambda proxy integrations, CORS, all 50 baseline paths, and eight critical legacy routes passed.
  - Non-write checks: unauthenticated Start and exact GET returned 401 before integration; both OPTIONS routes returned 200. Authenticated malformed Start and authenticated exact-record GET were skipped because no approved auth context or preapproved internal record was available.
  - Matthew-approved Gate B0 completed on 2026-08-23: exactly one `AdminEnableUser` enabled the sole existing `test_tenant_alpha` identity. It remains `CONFIRMED`, mapped to `test_tenant_alpha`, and in `client,owner`; no password, invitation, group, role, or tenant-mapping change occurred.
  - No safe existing authenticated session/credentials were available, so login was not attempted. Read-only validation found only tenant metadata and zero client, staff, pet, request, or job records. No notification, Calendar/Stripe action, Start, Complete, or production data creation occurred.
  - At this historical checkpoint, manual UI review confirmed that `test_tenant_alpha` had no normal tenant-specific application landing URL, so B1A was explicitly **BLOCKED** pending a fail-closed expected-tenant route/host and login-isolation validation. DOMAIN-1 and the B1A backend/read-only/cleanup gates subsequently completed; the representative real Web/API staff-write proof subsequently passed on 2026-09-02, without claiming full E2E. The identity remains enabled and is not declared broken. B1B, B2, B3, Mobile build/distribution, tester changes, and Ryan testing remain unapproved.
  - The canonical decision is `platform.toganddogs.usmissionhero.com` for the control plane and `<tenant-slug>.toganddogs.usmissionhero.com` for tenant applications. A bounded claim-matched route now exists only in local source; deployment and independent login validation still require separate approval.
  - See: `docs/planning/tenant-access-client-onboarding-operational-workflow-alignment.md`
  - See: `docs/release-notes/ryan-slice-e3a-child-start-contract-occurrence-read-model.md`

- Ryan Slice E2 Intake Approval to Scheduler Handoff (✅ IMPLEMENTED / VALIDATED / NOT DEPLOYED — 2026-08-20)
  - Customer-intake approval exposes **Approve & Open Scheduler** as a distinct approval-to-Scheduler semantic while still submitting exactly one canonical `APPROVED` operation through existing `/admin/review`.
  - No second booking is created: E2 never calls `createAdminBooking()`, adds no synthetic status, and never automatically retries approval.
  - After success, five bounded existing-request reads at most (immediate, then 500 ms intervals; 2 seconds maximum) match the same `request_id`, merge refreshed data, and accept `job_id` or non-empty `job_ids` as ready.
  - Readiness or timeout opens the existing Scheduler. Timeout does not roll back approval and shows a refresh-before-assigning warning. The handoff does not assign a sitter or complete scheduling, and Scheduler date visibility remains unchanged.
  - Approval failure performs no readiness polling and no navigation; an in-flight guard prevents duplicate submissions.
  - Validation: focused 24/24; required combined suites 86/86; full Web 310/310 plus legacy 99/99; Vite build 111 modules; exact 17-error/5-warning AdminDashboard lint baseline preserved; diff check pass.
  - Remaining Slice E decision: Mobile **Start Visit → Complete Visit**; no approved canonical `IN_PROGRESS` transition exists for this workstream.
  - See: `docs/release-notes/ryan-slice-e2-intake-approval-scheduler-handoff.md`

- Ryan Slice E1 Web Admin Guided Assignment and Calendar Actions (✅ IMPLEMENTED / VALIDATED / NOT DEPLOYED — 2026-08-19)
  - A pure workflow-action resolver now distinguishes status transitions from assignment UI handoff and local Calendar navigation.
  - `APPROVED`, `BOOKED`, and `JOB_CREATED` visit bookings expose **Assign Sitter**, which opens the existing staff selector and retains the existing `assignWorker` payload. `ASSIGN` cannot enter the `reviewRequest` status-transition path.
  - `ASSIGNED` and `SCHEDULED` records with a worker expose **View in Calendar**, which switches locally to the existing Scheduler without a status mutation, Calendar mutation, or navigation-only API request.
  - Complete, Cancel, intake approval, Archive, Edit, secondary actions, confirmations, RBAC, notifications, Calendar behavior, and service/status contracts remain unchanged.
  - Validation: E1 focused 16/16; required combined suites 58/58; full Web 302/302 plus legacy 99/99; Vite build 111 modules; zero E1-introduced lint findings; diff check pass.
  - Slice E2 now resolves the intake approval handoff without a second booking. Mobile **Start Visit → Complete Visit** remains deferred because no approved canonical `IN_PROGRESS` transition exists.
  - See: `docs/release-notes/ryan-slice-e1-web-admin-guided-actions.md`

- Ryan O1 Overnight Fixed 9PM–7AM Scheduling (✅ COMMITTED / PUSHED / NOT DEPLOYED — 2026-08-18)
  - Matthew approved fixed `OVERNIGHT` service from local 21:00 on each selected start-date through local 07:00 on the following calendar date. Nominal duration is 600 minutes / 10 hours; there is no visits/day, selectable window, custom time, custom range, or pricing behavior.
  - The generic shared contract now represents fixed schedules and retains `legacyDurationMinutes: 720`. Generated Web, Mobile, and Backend adapters are deterministic. Backend-derived `canonical_schedule_mode: fixed` is the persisted new/history boundary; unmarked historical records retain their legacy 720-minute/all-day or exact-time Calendar interpretation without migration.
  - New customer/Admin writes reject client-supplied scheduling fields and derive contract values. Job creation emits one stable UUIDv5 child per selected start-date, with selected-date 21:00, next-date 07:00, stable Calendar identity, and replay convergence. Calendar builds the two local wall clocks independently, preserving 21:00→07:00 across ordinary, spring-forward, and fall-back nights.
  - Web customer, Admin New Visit, Mobile Intake, and MasterScheduler show the fixed schedule and following-morning meaning without a selector. Existing client/pet/date/sitter/notes, immediate Admin `APPROVED`/`VISIT_BOOKING`, assignment, cancellation, and booking-level notification behavior remain intact.
  - Independent review returned `RYAN_O1_OVERNIGHT_FIXED_SCHEDULING_IMPLEMENTATION_CORRECT`. Validation: shared 23/23; adapters 9/9; O1 backend 22/22; combined O1/W1/Slice A/Slice B/R1 backend 90/90; focused Web 52/52; full Web 286/286 plus legacy 99/99 and 110-module build; Mobile typecheck, focused Intake 28/28, combined Intake/D1 34/34, and full Mobile 128/128.
  - No deployment, Mobile build/distribution, production write, Calendar mutation, notification send, infrastructure, Cognito, tenant, Stripe, or public-site action occurred. Pricing, deposit, legacy retirement, Stripe automation, Slice E, Slice F, deployment, and Mobile build/distribution remain gated.
  - See: `docs/release-notes/ryan-o1-overnight-fixed-scheduling.md`

- Ryan W1 20-Minute Walk Canonical Scheduling (✅ COMMITTED / PUSHED / NOT DEPLOYED — 2026-08-17)
  - Matthew and Ryan approved exactly one canonical Morning (06:30–09:30), Mid-day (10:30–15:30), or Evening (18:00–21:30) window for each new `WALK_20MIN` request. The selected window applies to every selected date; no per-date model was introduced.
  - The shared contract uses `windowSelectionMode: exactly_one`; generated Web, Mobile, and Backend adapters were regenerated deterministically. New writes require one canonical `visit_windows` entry and reject `visits_per_day`, missing/multiple/duplicate windows, legacy IDs, and unknown IDs.
  - One deterministic child job is created per selected date with the same occurrence window, canonical 06:30/10:30/18:00 start, exactly 20-minute Calendar duration, stable job/Calendar identity, and replay-safe behavior.
  - Web customer, Web Admin New Visit, and Mobile intake have contract-derived exactly-one controls, clean cross-service resets, preserved surrounding payload/workflow fields, and no pricing. MasterScheduler shows canonical Walk label, occurrence window, and child start while preserving existing item handoff/actions.
  - Historical Walk services and `AFTERNOON`/`ANYTIME`/legacy `visit_window` records remain readable. Assignment remains booking/batch level with one `STAFF_ASSIGNED` and one `VISIT_SCHEDULED` notification pair per batch.
  - Independent review returned `RYAN_W1_WALK_CANONICAL_SCHEDULING_IMPLEMENTATION_CORRECT`. Validation: shared 23/23; adapters 9/9; focused W1 backend 20/20; Slice B 31/31; R1 3/3; combined affected backend 68/68; focused Web customer/Admin/Scheduler 50/50; full Web 284/284 plus legacy 99/99 and 110-module build; Mobile typecheck, focused Intake 27/27, combined Intake/D1 33/33, and full Mobile 127/127.
  - No deployment, Mobile build/distribution, production write, Calendar mutation, notification send, infrastructure, Cognito, tenant, Stripe, or public-site action occurred. Overnight, pricing, deposit, legacy retirement, Stripe automation, Slice E, and Slice F remain gated.
  - See: `docs/release-notes/ryan-w1-walk-canonical-scheduling-windows.md`

- Ryan Cross-Platform Release Readiness Hardening R1 (✅ COMMITTED / PUSHED / NOT DEPLOYED — 2026-08-17)
  - MasterScheduler service filtering now derives the complete nine-service operational/history catalog from generated `SERVICE_TYPES`, including `WALK_20MIN`, `CHECK_IN`, and `OVERNIGHT`, while preserving `All Services`, legacy service options, canonical labels, exact case-sensitive equality, and existing actions.
  - New real-handler backend tests prove a simulated mid-batch interruption across 3 dates × 2 Check-In windows retries to exactly six deterministic children with stable identities and no duplicates; cancellation reaches all six children, deduplicates Calendar IDs, and tolerates already-gone results; assignment reaches all six children and emits one `STAFF_ASSIGNED` plus one `VISIT_SCHEDULED` for the batch.
  - Independent review returned `RYAN_RELEASE_READINESS_HARDENING_R1_IMPLEMENTATION_CORRECT`. Final validation: R1 backend 3/3; Scheduler focused 16/16; Slice C 18/18; C1 13/13; full Web 281/281 plus 99/99 legacy; Web build 110 modules; Mobile typecheck, focused D1/D2 29/29, and full Mobile 123/123; diff checks pass.
  - No Walk timing, Overnight duration/hours, pricing, deposit, or legacy-retirement policy was chosen. No deployment, Mobile build/distribution, production validation/write, Calendar mutation, notification, or infrastructure action occurred.
  - See: `docs/release-notes/ryan-release-readiness-hardening-r1.md`

- Cognito Custom Email Sender + Postmark (✅ LOCAL IMPLEMENTATION COMPLETE / NOT DEPLOYED — 2026-08-15)
  - Added an isolated dedicated Lambda package, pinned AWS Encryption SDK dependencies, customer-managed symmetric KMS key/alias, least-privilege role, scoped Cognito invoke permission, and auth-module Custom Email Sender configuration.
  - Supports only `CustomEmailSender_ForgotPassword`; all other triggers fail closed without delivery. Branded Postmark delivery uses `Togs & Dogs <support@usmissionhero.com>`, reply-to `support@usmissionhero.com`, and message stream `outbound`.
  - Validation: 27/27 focused, 216/216 stable notification regression, and 862 passed / 97 unchanged baseline failures in the full backend suite versus 835 passed / the same 97 failures at archived clean HEAD. Two package builds were byte-identical; Terraform format and validate pass.
  - No Terraform plan/apply, Cognito change, KMS grant, Postmark email, password reset, deployment, or production write occurred. Existing generic Cognito email remains active until a separately reviewed and explicitly approved deployment.
  - See: `docs/release-notes/release-cognito-custom-email-sender-postmark.md`

- Ryan Cross-Platform Services, Scheduling & Workflow Alignment Slices A–C + C1 + D1–D2 (✅ COMMITTED / PUSHED / NOT DEPLOYED; D1–D2 NOT BUILT OR DISTRIBUTED — 2026-08-17)
  - Ryan completed an operational platform review confirming target service model: 20-Minute Walk, Check-In (30 min, 1–3 visits/day selectable), and Overnight.
  - Slice A (`53818bc`) extends the canonical service contract with `WALK_20MIN`, `CHECK_IN`, lifecycle/new-booking metadata, visits/day options, allowed windows, and window-selection mode; generated Web, Mobile, and Backend adapters agree deterministically. Independently reviewed (Kiro: IMPLEMENTATION_CORRECT).
  - Slice B (`37bb806`) validates new CHECK_IN writes, persists `visits_per_day` + canonical ordered `visit_windows`, expands selected dates × windows into deterministic child jobs with stable UUIDv5 identities, one Calendar event per child at canonical 06:30/10:30/18:00 starts for 30 minutes, idempotent replay, and 409-conflict handling. Independently reviewed (Kiro: IMPLEMENTATION_CORRECT).
  - Ryan's physical Android internal-testing install confirmed and operational review completed (2026-08-15).
  - Slice D1 makes the five existing admin/owner dashboard statistic cards accessible touch targets. Pending Review and Needs Sitter open Requests with transient canonical `PENDING_REVIEW`/`APPROVED` filters; Scheduled, Today's Visits, and This Week's Visits open the existing Schedule. The current Schedule has no admin date/range route parameter, so no unsupported today/week focus was invented.
  - D1 validation: focused dashboard/request/schedule/navigator 10/10, TypeScript pass, and full mobile 115/115 across 13 suites. It has not been built, distributed, deployed, or received by Ryan.
  - Slice D2 locally wires customer Mobile intake to active/mobile-supported/new-booking-eligible service metadata and contract-derived Check-In visits/day/windows. It submits canonical ordered `visit_windows` plus `visits_per_day` for Check-In and omits both for Walk/Overnight. State resets, review copy, and accessibility are covered.
  - D2 validation: focused Intake 23/23, TypeScript pass, and full mobile 123/123 across 13 suites. Independent review returned `RYAN_SLICE_D2_IMPLEMENTATION_CORRECT`; D2 is committed and pushed but has not been built, distributed, deployed, or received by Ryan. The current Android versionCode 4 contains neither D1 nor D2.
  - Slice C locally wires Web customer intake to canonical active/new-booking-eligible service metadata: `WALK_20MIN`, `CHECK_IN`, and `OVERNIGHT`. The generated contract supplies Check-In visits/day, active windows, labels, times, exact count rules, canonical ordering, confirmed duration, review display, and accessibility semantics. Check-In payloads carry `visits_per_day` plus ordered `visit_windows`; Walk/Overnight omit Check-In-only fields.
  - Slice C validation: focused IntakeForm 18/18, full Web 99/99 legacy plus 271/271 Vitest across 22 files, and Vite build success with 110 modules transformed. Independent review returned `RYAN_SLICE_C_IMPLEMENTATION_CORRECT`; Slice C is committed and pushed but not deployed. No shared/generated, backend, Mobile, production, public-site, or distribution change occurred.
  - Slice C1 locally closes the staff/admin creation gap in the existing owner/admin New Visit modal. The modal derives all nine canonical admin options from generated `SERVICE_TYPES`, preserves the seven prior options and `PET_SITTING` default, and adds contract-driven Check-In visits/day plus canonical structured windows. Check-In payloads preserve client, pets, dates, sitter preference, and notes while adding numeric `visits_per_day` and ordered `visit_windows`; Walk/Overnight omit all Check-In-only fields.
  - The actual admin path remains authenticated `POST /client/requests` with `source: admin_created`, producing an immediate `APPROVED` `VISIT_BOOKING` for a tenant-scoped existing/offline client. Slice B already handles validation, date×window jobs, Calendar child events, and replay safety; backend change was not required. Notification and assignment semantics remain unchanged.
  - C1 validation: AdminDashboard 13/13, combined C1 + Slice C 31/31, full Web 280/280 Vitest plus 99/99 legacy, successful 110-module build, and focused Slice B backend 31/31. Independent review returned `RYAN_SLICE_C1_IMPLEMENTATION_CORRECT`; C1 is committed and pushed but not deployed.
  - Legacy service/window compatibility is preserved. W1 resolves new `WALK_20MIN` window scheduling, and committed/pushed O1 resolves new `OVERNIGHT` fixed 21:00→07:00 scheduling while preserving unmarked history.
  - Slice C/C1 deployment remains separately gated before cross-platform release. Slice E1–E2 Web Admin handoffs are implemented and validated locally but not deployed; the remaining Mobile Slice E decision and Slice F public-site/pricing remain separately gated.
  - No production deployment, booking, job, Calendar mutation, or pricing change occurred.
  - See: `docs/release-notes/ryan-slice-a-canonical-service-time-window-contract.md`
  - See: `docs/release-notes/ryan-slice-b-check-in-booking-job-calendar-semantics.md`
  - See: `docs/release-notes/ryan-slice-c-web-check-in-intake-parity.md`
  - See: `docs/release-notes/ryan-slice-c1-admin-check-in-creation-parity.md`
  - See: `docs/release-notes/ryan-slice-d1-mobile-dashboard-navigation.md`
  - See: `docs/release-notes/ryan-slice-d2-mobile-check-in-intake-parity.md`

- Preview-Only V1 Platform Admin Tenant-Onboarding Orchestrator (✅ COMMITTED AND PUSHED / NOT DEPLOYED — 2026-08-11)
  - Platform Admin validation and preview APIs with technically enforced read-only Lambda IAM.
  - Provides tenant-input validation, existence/conflict checks, metadata preview, tier-limit preview, audit preview, hash/expiry, and downstream checklist.
  - No Apply, Create Tenant, or approval-persistence capability exists in V1.
  - Feature is NOT available in production until a separately approved deployment occurs.
  - See: `docs/release-notes/release-platform-admin-tenant-onboarding-preview-v1.md`

- Business Owner Getting Started Guide (✅ LOCALLY COMPLETE / KIRO `GUIDE_CORRECT` / COMMITTED / PUSHED / NOT PUBLIC — 2026-08-11)
  - Added the repository-only onboarding and operations guide at `docs/operations/business-owner-getting-started.md` for a nondeveloper business owner, with a secondary platform-admin audience.
  - Documents the current assisted onboarding model, tenant/role boundaries, first login, branding, staff/client/pet workflows, request/booking/job lifecycle, Calendar, notifications, sandbox-only payments, internal-only mobile distribution, practical checklists, support boundaries, and known limitations.
  - Includes an internal self-service gap matrix and ranked top-five automation opportunities. No tenant, user, application, integration, infrastructure, production, payment, or distribution change occurred.
  - Kiro independently reviewed the five-file documentation candidate and returned `GUIDE_CORRECT` / `READY_FOR_BUSINESS_OWNER_GUIDE_COMMIT_DECISION`. The guide is committed and pushed as repository documentation; no public publication or release is claimed.

- Web Customer Self-Service Password Recovery (✅ PRODUCTION FRONTEND DEPLOYED / SAFE SMOKE PASS / COGNITO E2E PASS — 2026-08-15)
  - Deployed isolated V2 RC `4c7975d` onto production baseline `ed7a01f`.
  - Frontend-only: S3 sync + CloudFront invalidation `I3RWSM6SQK81OWOK1SR22J3PDE` (Completed).
  - Live assets: `index-BtB1oa0E.js`, `index-BroXJAxV.css`.
  - No backend, Lambda, Terraform, or API Gateway deployment.
  - Safe production smoke: login loads, Forgot Password visible, recovery UI opens, local validation works, Back to Sign In works. No browser errors.
  - Matthew manually validated end-to-end Cognito recovery: forgot-password request succeeded, verification email arrived, code accepted, password changed, subsequent login succeeded. Disposition: PASSWORD_RECOVERY_COGNITO_E2E_PASS.
  - Remaining production UX improvement: Cognito default verification email remains generic and unbranded. The branded Postmark Custom Email Sender is locally implemented but not deployed.
  - See: `docs/release-notes/release-web-customer-self-service-password-recovery.md`

- Phase 24A-9C.2 / Phase 24A-9C: Paired Remediation Builds and Revalidation (✅ PAIRED REMEDIATION BUILDS COMPLETE / REMEDIATION REVALIDATION COMPLETE / PASS — 2026-08-10)
  - The authoritative internal-validation pair is iOS `1.0.0 (6)` (EAS `7d159e13-a3a3-41ad-96ab-cd6f83a582b0`; TestFlight submission `9eeb37ff-7f89-49d2-b6ff-25f34adb993d`) and Android `1.0.0` versionCode `4` (EAS `808d1f45-2f03-423d-886c-1e4649c1d782`), both built from exact source SHA `bf9f80d95c1846f197bab24d96463906bc26bfce`.
  - TestFlight distribution succeeded. Matthew's physical-iPhone remediation revalidation passed: `IOS_PET_DETAIL_CRASH_REMEDIATION_PASS`, `IOS_KEYBOARD_REMEDIATION_PASS`, `VIEW_MY_BOOKINGS_REMEDIATION_PASS`, and `MOBILE_REMEDIATION_REGRESSION_PASS`.
  - Android versionCode 4 is active on Google Play Internal Testing and available to internal testers: `ANDROID_REMEDIATION_PLAY_INTERNAL_COMPLETE` and `ANDROID_REMEDIATION_VALIDATION_PASS`.
  - The Android test environment was not established as an actual phone/tablet, so `ANDROID_PHYSICAL_DEVICE_PENDING` remains accurate; no physical-device pass is claimed.
  - Build 5 and versionCode 3 are historical validation artifacts only. Earlier user-run pet-update and care-request writes succeeded historically and were not repeated.
  - See: `docs/release-notes/phase-24a-9c2-paired-remediation-revalidation-closeout.md`

- Phase 24A-9C.1: iOS Physical Smoke Defect Remediation (✅ COMPLETE / KIRO IMPLEMENTATION_CORRECT / COMMITTED AND PUSHED / REVALIDATED IN BUILD 6 — 2026-08-10)
  - Implementation commit `2c3e22a95e0062bed5e40f42e39e4669f94a1d43` fixed the legacy pet-value crash, keyboard obscuration, and nested Bookings navigation.
  - Pre-build validation remained: 0 TypeScript errors; 18/18 constants; 9/9 adapters; 31/31 backend; 29/29 My Pets; 19/19 Intake + Bookings; 109/109 full mobile tests across 10 suites; clean diff check.
  - Corrected iOS Build 6 and Android versionCode 4 subsequently passed Matthew's remediation validation within the documented platform-evidence boundary.
  - See: `docs/release-notes/phase-24a-9c1-ios-physical-smoke-defect-remediation.md`

- Phase 24A-9B.4: Google Play Internal Testing Setup (🔗 COMPLETE / ANDROID VERSIONCODE 3 UPLOADED / INTERNAL TESTING ACTIVE / `3 (1.0.0)` AVAILABLE TO INTERNAL TESTERS / ZERO PUBLIC RELEASE — 2026-08-09)
  - Android AAB (EAS `e2bc9a1d-666b-4698-882f-6aa7ba7c2132`) manually uploaded to Google Play Console Internal Testing track.
  - Play Console confirmed: `Latest release: 3 (1.0.0)` — Available to internal testers.
  - Google Play service-account JSON / EAS Submit automation not yet configured (future pipeline hardening item).
  - Ryan remains paused; public release remains unapproved.
  - See: `docs/release-notes/phase-24a-9b4-google-play-internal-testing.md`

- Phase 24A-9B: Paired iOS + Android Internal Builds (✅ COMPLETE / ORIGINAL PAIRED IOS + ANDROID ARTIFACTS CREATED / SUPERSEDED FOR REMEDIATION VALIDATION / ZERO PUBLIC RELEASE — 2026-08-09)
  - Compiled paired mobile binaries from exact Git SHA `8a1ce46c0a8bd0d02f4000188b21e115b370281c` and shared marketing version `1.0.0`.
  - iOS build `1.0.0 (5)` (EAS build ID `c7b7d9da-056b-45a8-86cd-cd6882969464`) auto-submitted to Apple App Store Connect / TestFlight (`fe722283-3205-4a87-8d9a-40162407966c`).
  - Android build `1.0.0` versionCode `3` (EAS build ID `e2bc9a1d-666b-4698-882f-6aa7ba7c2132`) signed `.aab` uploaded to Google Play Internal Testing. Play Console: `Latest release: 3 (1.0.0)` — Available to internal testers.
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 18 backend customer pet tests, 13 backend status parity tests, 104 full mobile tests across 10 suites.
  - Public publishing remains unapproved; Ryan testing remains paused; production write smoke testing remains unapproved.
  - See: `docs/release-notes/phase-24a-9b-paired-ios-android-internal-builds.md`

- Phase 24A-9A: Cross-Platform Mobile Release Pipeline Assessment & Preparation (✅ COMPLETE / RELEASE PIPELINE DEFINED / PAIRED IOS + ANDROID RELEASE MODEL ESTABLISHED / NON-WRITE SMOKE MATRIX DOCUMENTED — 2026-08-09)
  - Established repeatable paired release model (One Git SHA `60754d97c1f8cd139e81434531500f21abcdb4d5` → paired iOS IPA + Android AAB artifacts).
  - Formulated paired build commands (`eas build --platform ios` and `eas build --platform android`).
  - Defined Production Write Safety Boundary (SAFE non-write smoke testing vs WRITE approval required for pet edit save and intake submit).
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 18 backend customer pet tests, 13 backend status parity tests, 104 full mobile tests across 10 suites.
  - This preparation phase triggered zero EAS builds; its later Phase 24A-9B gate was separately approved and completed.
  - See: `docs/release-notes/phase-24a-9a-cross-platform-release-pipeline-assessment-and-preparation.md`

- Phase 24A-5: Mobile My Pets Editing (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-08-09)
  - Added authenticated client self-service pet profile editing to `MyPetsScreen.tsx` using `PUT /client/pets/{petId}` (API helper `updateClientPet` in `client.ts`).
  - Pre-populates all 10 client-editable fields, enforces contract max lengths (`PET_FIELDS`), supports optional string clearing, dirty-state tracking (`isDirty`), double-submit prevention, and unsaved changes confirmation (`Alert.alert`).
  - Preserved Phase 24A-7 visual tokens (`COLORS`) and Phase 24A-8 accessibility semantics (`accessibilityRole`, `accessibilityLabel`, `accessibilityState`).
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 18 backend customer pet tests, 25 focused MyPets tests, 104 full mobile tests across 10 suites.
  - Kiro independent review: `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_5_COMMIT_DECISION`).
  - Committed (`93fe98a5c2f28481cd53a85a9479567c413a534d`) and pushed to `origin/main`; later included in the corrected internal pair and remediation revalidation. No public release occurred.
  - See: `docs/release-notes/phase-24a-5-mobile-my-pets-editing.md`

- Phase 24A-8: Accessibility Validation (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-08-09)
  - Screen-reader accessibility attributes (`accessibilityRole`, `accessibilityLabel`, `accessibilityState`, `accessibilityLiveRegion`) and touch target sizes (~44pt minimum height) added across `IntakeScreen.tsx`, `BookingsScreen.tsx`, `RequestCard.tsx`, and `StatusBadge.tsx`.
  - Added 4 dedicated accessibility unit tests in `mobile/__tests__/IntakeScreen.test.tsx`.
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 18 focused tests, 93 full mobile tests across 10 suites.
  - Kiro independent review: `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_8_COMMIT_DECISION`).
  - Committed (`18b51e9170ac7d3b2de94770bd16fc02d35f22a5`) and pushed to `origin/main`; later included in the corrected internal pair and remediation revalidation. No public release occurred.
  - See: `docs/release-notes/phase-24a-8-accessibility-validation.md`

- Phase 24A-7: Visual Consistency Polish (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-08-09)
  - Standardized mobile action button radii to `8px` (`BookingsScreen.tsx` header CTA, `IntakeScreen.tsx` step navigation and submit buttons) and card surface radii to `12px` (`IntakeScreen.tsx` service options grid).
  - Replaced raw `#ffffff` string literals with generated token `COLORS.white`. Assessed `MyPetsScreen.tsx` and `RequestCard.tsx` and confirmed they were already fully aligned.
  - Preserved all status badge pill shapes (`borderRadius: 99`), selection chips (`borderRadius: 20`), navigation, forms, validation, status display semantics, and business logic.
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 28 focused tests, 89 full mobile tests across 10 suites.
  - Kiro independent review: `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_7_COMMIT_DECISION`).
  - Committed (`b34f0460c50fdf5033c4155b9e07ca4ea30e3868`) and pushed to `origin/main`; later included in the corrected internal pair and remediation revalidation. No public release occurred.
  - See: `docs/release-notes/phase-24a-7-visual-consistency-polish.md`

- Phase 24A-6: Mobile Care-Request Intake Flow (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-08-09)
  - Implemented complete 3-step mobile care request intake wizard (`IntakeScreen.tsx`), integrated navigation route (`AppNavigator.tsx`), added `+ Book Care` and `+ Book Pet Care` buttons (`BookingsScreen.tsx`), added API helper `submitClientRequest` (`client.ts`), and created a 10-test unit suite (`IntakeScreen.test.tsx`).
  - Derived service options from `SERVICE_TYPES` contract metadata, excluded `MEET_GREET`, enforced client terms/privacy policy agreement (`accepted_terms: true`, `accepted_privacy: true`, `terms_version: "1.0"`, `privacy_version: "1.0"`), and submitted booking requests to backend (`POST /client/request`) without client-assigned status.
  - Loaded existing read-only client pets via `getClientPets()` (`GET /client/pets`, Phase 24A-4 contract) without invoking pet modification or creation endpoints. Phase 24A-5 was still deferred at this phase checkpoint and subsequently completed.
  - Validation: 0 TypeScript errors, 18 constants, 9 adapters, 14 focused tests, 89 full mobile tests across 10 suites.
  - Kiro independent review: `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_6_COMMIT_DECISION`).
  - Committed (`2831205a092ab94b774ac7bcdaada27bea19976e`) and pushed to `origin/main`; later included in the corrected internal pair and remediation revalidation. No public release occurred.
  - See: `docs/release-notes/phase-24a-6-mobile-care-request-intake-flow.md`

- Phase 24A Roadmap & Continuity Reconciliation (📚 HISTORICAL 2026-08-07 CHECKPOINT / SUBSEQUENT PHASES 5–9C COMPLETE)
  - Reconciled Phase 24A roadmap and project continuity state across repository documentation.
  - Confirmed the combined Phase 2C contract workstream (2C.1 request statuses and 2C.2 service types) is 100% locally complete, validated, independently reviewed by Kiro, committed, and pushed.
  - At that checkpoint, Phase 24A-6 was the next unfinished feature task and Phases 5/9 remained gated. Those statements were later superseded by completed implementation, internal distribution, and 9C remediation revalidation.
  - See: `docs/release-notes/phase-24a-roadmap-continuity-reconciliation.md`

- Phase 24A-2C.1C: Mobile Request-Status Display Compatibility Wiring (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-08-07)
  - Wired generated `REQUEST_STATUSES` from `mobile/src/contracts/generatedContracts.ts` into mobile status badge (`StatusBadge.tsx`) for upper-cased contract-backed badge labels and customer appointments screen (`BookingsScreen.tsx`) for exact-match entries.
  - Preserved customer contextual overrides (`ASSIGNED` → `"Scheduled"`, `JOB_CREATED` → `"Scheduled"`), staff navigation filter tabs (`RequestListScreen.tsx`), staff dashboard metrics counter (`DashboardScreen.tsx`), badge styling, colors, borders, typography, layout, padding, and accessibility properties.
  - Added 10 dedicated compatibility unit tests in `mobile/__tests__/RequestStatusDisplayCompatibility.test.tsx`. Validation: 18 constants, 9 adapters, 79 full mobile Jest tests across 9 suites.
  - Kiro independent review classified candidate as `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_2C_1C_COMMIT_DECISION`).
  - Committed (`83225b6800b3ed16eb825f61f06e1027347a2e52`) and pushed to `origin/main`; later included in the corrected internal pair. No public release occurred.
  - See: `docs/planning/phase-24a-2c1-request-status-contract-display-wiring.md`
  - See: `docs/release-notes/phase-24a-2c1c-mobile-request-status-display-compatibility-wiring.md`

- Phase 24A-2C.1B: Web Request-Status Display Compatibility Wiring (🔗 LOCALLY COMPLETE / WEB REQUEST-STATUS DISPLAY WIRING IMPLEMENTED / CONTEXTUAL & WORKFLOW LABELS PRESERVED / DEDICATED COMPATIBILITY SUITE ADDED / INDEPENDENTLY REVIEWED (KIRO: IMPLEMENTATION_CORRECT) / COMMITTED AND PUSHED / NOT DEPLOYED — 2026-08-07)
  - Wired generated `REQUEST_STATUSES` from `web/src/generated/contracts.js` into customer portal (`ClientPortal.jsx`) for exact-match entries and Intake Queue status pills (`MasterScheduler.jsx`).
  - Preserved client-facing contextual overrides (`MG_SCHEDULED` → `"M&G Scheduled"`, `ASSIGNED` → `"Scheduled"`, `CANCELLATION_REQUESTED` → `"Cancellation Pending"`), MasterScheduler status filter dropdown options (`ALL`, `ASSIGNED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED` single-"l", `RESCHEDULED`), CareCard status transition options, AdminDashboard workflow-sensitive labels, descriptions, colors, backgrounds, and fallbacks.
  - Added 7 focused unit tests in `web/tests/RequestStatusDisplayCompatibility.test.jsx`. Validation: 18 constants, 9 adapters, 13 backend parity, 238 full web Vitest across 20 test files.
  - Kiro independent review classified the candidate as `IMPLEMENTATION_CORRECT` (`READY_FOR_PHASE_24A_2C_1B_COMMIT_DECISION`).
  - Committed (`2a7959e06367681527cc784f448663521ae030a8`) and pushed to `origin/main`. NOT DEPLOYED; production baseline remains Phase 1B.5C-D.2.
  - See: `docs/planning/phase-24a-2c1-request-status-contract-display-wiring.md`
  - See: `docs/release-notes/phase-24a-2c1b-web-request-status-display-compatibility-wiring.md`

- Phase 24A-2C.1A: Request-Status Label Metadata & Parity Hardening (🔗 LOCALLY COMPLETE / 17 REQUEST-STATUS LABELS ADDED / REQUEST-STATUS CONTRACT AND ADAPTER PARITY HARDENED / DEDICATED CHARACTERIZATION TESTS ADDED / DOCUMENTED, COMMITTED, AND PUSHED / NO RUNTIME CONSUMER WIRING / NOT DEPLOYED — 2026-08-06)
  - Implemented the bounded six-file metadata and parity hardening candidate: added non-empty `label` strings to all 17 canonical entries in `shared/constants/request-statuses.json`, hardened `validate-constants.mjs` and `validate-contract-adapters.mjs`, deterministically regenerated `web/src/generated/contracts.js` and `mobile/src/contracts/generatedContracts.ts` via unchanged generator command (`node shared/generate-contract-adapters.mjs`), and added dedicated backend characterization suite `tests/backend/test_phase24a_request_status_contract_parity.py` (13 tests).
  - All existing keys, exact key order, categories, booleans, synonyms, and prior values were preserved byte-for-byte. Documented backend enum synonyms (`NEEDS_REVIEW`, `NEEDS_MG`, `NEW_REQUEST`, `QUOTED`, `BOOKED`), JobStatus enum (6 members), pseudo-actions (`VERIFY_MEET_GREET`), and UI filter options (`IN_PROGRESS`, `RESCHEDULED`) are characterized separately and excluded from canonical contract keys.
  - Validation: 18/18 constants, 9/9 adapters, 13/13 parity, and 172/172 AG combined backend regression tests passed. Kiro independent review classified the candidate as `IMPLEMENTATION_CORRECT` and returned `READY_FOR_PHASE_24A_2C_1A_DOCUMENTATION_AND_LOCAL_CLOSEOUT`.
  - Committed and pushed to `origin/main` at commit `5f27b282b1a638ffd641fbef598623351cb9da42` (`feat: add request status labels and parity validation`). Generator source (`generate-contract-adapters.mjs`) remained unchanged. No application code, UI components, backend handlers, persistence, calendar behavior, notifications, infrastructure, dependencies, production data, or production systems were modified. Future consumer wiring (2C.1B/2C.1C) remains unapproved.
  - See: `docs/planning/phase-24a-2c1-request-status-contract-display-wiring.md`
  - See: `docs/release-notes/phase-24a-2c1a-request-status-label-metadata-parity-hardening.md`

- Release 22Y Finding 2: Staff Password-Reset State Awareness (🔗 LOCALLY VALIDATED AND INDEPENDENTLY REVIEWED / STAFF PASSWORD RESET STATE AWARENESS COMPLETE / NOT DEPLOYED — 2026-08-04)
  - The real AdminDashboard staff drawer now preserves protected, self, and orphaned reset guards while also disabling normal password reset for the existing direct `cognito_status: FORCE_CHANGE_PASSWORD` and backend-derived `identity_state: linked_invited` invitation states. `linked_invited` covers enabled Cognito users whose status is not `CONFIRMED`, including `FORCE_CHANGE_PASSWORD`, `UNCONFIRMED`, and `RESET_REQUIRED`; `invitation_sent` is not a staff response value and no frontend or backend contract was invented.
  - Eligible confirmed staff retain the unchanged confirmation and `resetStaffPassword(staff_id)` path. Explanation precedence remains protected → self → orphaned → initial login; invitation-state copy names only alternatives whose existing controls remain available. Resend Invite and Set Temporary Password behavior is unchanged.
  - Validation: 7 focused rendered tests, 38 existing drawer tests, 165 complete Vitest tests across 16 files, 99 legacy tests / 264 unique web tests, and successful Vite build with 108 modules transformed (`index-D53dI4qG.js`, `index-bVFIMo3n.css`, `usmh-logo-CrRnxp7-.png`). The new test is lint-clean; AdminDashboard retains its exact pre-change 18-error/5-warning baseline, with zero candidate-introduced lint findings.
  - Independent Kiro review returned `READY_FOR_LOCAL_RELEASE_22Y_FINDING_2_CLOSEOUT` and classified the tests as `STRONG_RENDERED_BEHAVIORAL_COVERAGE`; no correction was required.
  - No backend exception handling, API client, Cognito, Terraform, API Gateway, production-data, deployment, mobile, tester, Ryan, Stripe, tenant, or Google Calendar action occurred. Findings 1 and 3 remain outside this closeout. Passing local validation and local closeout do not authorize deployment.
  - See: `docs/planning/release-22y-smoke-test-identity-actions-and-google-calendar-disconnect-triage.md`

- Phase 24A-2A: Shared Contract Adapter Foundation & API Path Wiring (🔗 LOCALLY VALIDATED AND REVIEWED / API PATHS WIRED / NOT DEPLOYED OR DISTRIBUTED — 2026-07-30)
  - Created deterministic generator `shared/generate-contract-adapters.mjs`, generated `web/src/generated/contracts.js` and `mobile/src/contracts/generatedContracts.ts`.
  - Wired canonical `API_PATHS` and safe `buildPath` parameter encoder into `web/src/api/client.js` and `mobile/src/api/client.ts`.
  - Added mocked behavioral tests in `web/tests/contracts.test.jsx` (9 tests) and `mobile/__tests__/generatedContracts.test.ts` (6 tests) asserting actual `fetch()` invocation URLs, HTTP methods, headers, and payloads.
  - Deferred pet fields, request statuses, service types, and UI labels to Phase 24A-2B and 24A-2C.
  - Validation: 17 contract tests, 5 adapter tests, 242 web tests, Vite production build, 42 mobile Jest tests, and `tsc --noEmit` clean. Changed files lint cleanly; full web lint retains 51 errors and 9 warnings in pre-existing unrelated files.
  - See: `docs/release-notes/phase-24a-2a-api-path-wiring.md`

- Phase 24A-2B: Shared Pet-Field & Validation-Limit Wiring (🔗 LOCALLY VALIDATED AND REVIEWED / ALL PLANNED PHASE 24A-2B CUSTOMER PET FIELD AND VALIDATION WIRING COMPLETE / NOT DEPLOYED OR DISTRIBUTED — 2026-08-03)
  - Detailed contract field matrix and safety rules for client read/write allowlists and validation limits.
  - Documented health nested structure (`vet_name`, `vet_phone`).
  - Completed subphases: 24A-2B.1 read-helper wiring, 24A-2B.2A top-level customer validation-limit wiring, and 24A-2B.2B customer veterinarian-field contract limits and web wiring.
  - Independent review passed implementation, contract design, deterministic generation, validators, component wiring, tests, backend parity, and security scope.
  - Separately deferred scopes—not unfinished Phase 24A-2B work—are staff pet-contract work, mobile pet editing or creation, and Phase 24A-2C request-status/service-type wiring.
  - See: `docs/planning/phase-24a-2b-pet-field-and-validation-wiring.md`

- Phase 24A-2B.1: Web Customer Pet Read-Allowlist Helper Wiring (🔗 LOCALLY VALIDATED AND REVIEWED / WEB CUSTOMER PET READ ALLOWLIST WIRED / NOT DEPLOYED OR DISTRIBUTED — 2026-07-30)

  - Wired `PET_FIELDS.clientReadFields` and `PET_FIELDS.clientWriteHealthSubfields` from generated contract adapter (`web/src/generated/contracts.js`) into `web/src/utils/petHelpers.js`.
  - Preserved `health.vet_name` and `health.vet_phone` via explicit helper logic while stripping internal fields and unknown health attributes.
  - Added 4 characterization unit test cases to `web/tests/phase1b3.test.js`.
  - Validation: 17 contract tests, 5 adapter tests, 20 focused helper tests, 242 web tests, Vite production build, 42 mobile Jest tests, `tsc --noEmit` clean. Changed files lint cleanly (`0 errors, 0 warnings`).
  - See: `docs/release-notes/phase-24a-2b1-web-pet-read-allowlist.md`

- Phase 24A-2B.2A: Web Customer Top-Level Validation-Limit Wiring (🔗 LOCALLY VALIDATED AND REVIEWED / WEB CUSTOMER TOP-LEVEL PET LIMITS WIRED / NOT DEPLOYED OR DISTRIBUTED — 2026-08-03)
  - The eight existing customer controls previously had no frontend `maxLength` attributes. Applied `PET_FIELDS.fieldLimits` directly from the generated contract adapter (`web/src/generated/contracts.js`) as `maxLength` attributes to those top-level fields in `web/src/components/MyPets.jsx`.
  - At the historical 2B.2A checkpoint, frontend limits for nested health fields (`health.vet_name`, `health.vet_phone`) were deferred to the separately approved 2B.2B shared-contract enhancement; 2B.2B subsequently completed that wiring.
  - Strengthened existing MyPets tests to use `PET_FIELDS.fieldLimits` and assert the exact unchanged update payload for all eight top-level fields plus nested veterinarian values; the suite remains 24 tests.
  - Independent review: `EXACT_BOUNDED_LIMIT_WIRING`; `STRONG_COMPONENT_AND_PAYLOAD_PARITY_COVERAGE`; `READY_FOR_LOCAL_PHASE_CLOSEOUT_WITH_KNOWN_PREEXISTING_LINT`.
  - Validation: 17 contract tests, 5 adapter tests, 24 focused MyPets tests, 20 phase1b3 tests, 96 legacy tests, 147 Vitest tests, 243 unique web tests, Vite production build, 6 mobile suites / 42 mobile tests, and `tsc --noEmit` clean. A subsequent independent recount confirmed 96 legacy tests rather than the originally recorded 99, correcting the unique total from 246 to 243. Phase 24A-2B.2A changed files lint cleanly; full web lint remains 51 errors and 9 warnings in unrelated pre-existing files. These findings were not introduced, modified, or remediated by this phase. No mobile lint script is configured.
  - See: `docs/release-notes/phase-24a-2b2a-web-pet-top-level-limits.md`

- Phase 24A-2B.2B: Customer Veterinarian-Field Contract Limits and Web Wiring (🔗 LOCALLY VALIDATED AND REVIEWED / CUSTOMER VETERINARIAN FIELD LIMIT CONTRACT AND WEB WIRING COMPLETE / NOT DEPLOYED OR DISTRIBUTED — 2026-08-03)
  - Added customer-write-specific `PET_FIELDS.clientWriteHealthFieldLimits` with exact `vet_name: 100` and `vet_phone: 100` values matching unchanged backend customer PUT validation.
  - Regenerated web and mobile adapters deterministically without changing generator source; added exact canonical/adaptor validator coverage.
  - Wired the two existing MyPets veterinarian inputs to the generated limits using `maxLength` only; payload, health nesting, API behavior, messages, staff behavior, mobile application behavior, and backend behavior remain unchanged.
  - Validation: 18 shared constants, 6 adapter checks, 13 focused web contracts, 24 focused MyPets, 20 phase1b3, 96 legacy, 147 Vitest across 13 files / 243 unique web, successful Vite build, 10 focused mobile contracts, 6 mobile suites / 42 tests, 0 TypeScript errors, and 16 focused backend tests with 0 failed and 0 skipped. Changed Phase 24A-2B.2B web files lint cleanly; full web lint remains 51 errors and 9 warnings in unrelated pre-existing files. These findings were not introduced, modified, or remediated by this phase. No mobile lint script is configured.
  - See: `docs/release-notes/phase-24a-2b2b-veterinarian-field-limits.md`

- Phase 24A-2C.2: Cross-Platform Service-Type Contract Wiring (🔗 PARTIALLY COMPLETE LOCALLY / 2C.2A COMPLETE / 2C.2B LOCALLY COMPLETE FOR APPROVED FRONTEND SCOPE / 2C.2C COMPLETE / 2C.2D LOCALLY COMPLETE / NOT DEPLOYED OR DISTRIBUTED — 2026-08-05)
  - Phase 24A-2C.2A imported the generated `SERVICE_TYPES` contract into `AdminDashboard.jsx`, replaced duplicated long/short label maps, and sourced the seven explicit selector text nodes from `labelLong` without changing values, order, membership, or the `PET_SITTING` default.
  - Focused behavioral coverage preserves canonical labels, long case-sensitive fallbacks, short case-normalized recognition/original-value fallback, search, raw export, dispatch output, and the exact raw new-visit payload.
  - Independent review confirmed the exact six-file candidate, bounded scope, label/fallback parity, and selector parity with no correction required. Validation: 18 shared constants, 6 adapter checks, 4 focused tests, 99 legacy, 151 Vitest across 14 files / 250 unique web, successful Vite build (`index-D7UoV5fJ.js`, `index-bVFIMo3n.css`), 6 mobile suites / 42 tests, 0 TypeScript errors, and 30 focused backend calendar tests. Phase 2C.2A introduced no lint findings; the new test is lint-clean, `AdminDashboard.jsx` retains its pre-existing 18 errors/5 warnings, and full web lint retains 51 errors/9 warnings in unrelated pre-existing code.
  - At the Phase 2C.2B planning checkpoint, `DOG_WALKING`, `WALKING`, and `OTHER` were active frontend option values. Phase 2C.2B.2A removed `DOG_WALKING` from new customer intake without mapping or rewriting it. The separately approved Phase 2C.2B.2B CareCard Option 2 correction removes the ignored `WALKING`/`OTHER` PET-field selector without mapping or rewriting historical values. Request creation still has no canonical fixed allowlist. Current production presence was not verified; no production-data inspection or migration occurred.
  - Phase 2C.2A is locally validated and reviewed. With Matthew's explicit approval, Phase 2C.2C added one type-safe shared mobile display helper and migrated BookingsScreen, ScheduleScreen, RequestDetailScreen, and RequestCard. Exact canonical identifiers now use generated short `label` values; noncanonical, unknown, case-variant, nullish, and blank values preserve exact legacy output.
  - Phase 2C.2C validation: 18 shared constants, 6 adapter checks, 23 focused helper tests, 8 focused owner tests, 8 complete mobile suites / 69 tests, and 0 TypeScript errors. All four render paths use the real helper; API inputs and raw navigation values remain unchanged. No mobile lint script is configured.
  - Independent review confirmed the exact 12-file candidate, type-safe own-property guard, exact legacy fallback parity, all four real render paths, 4 BookingsScreen tests, 4 ServiceTypeLabelOwners tests, no final successful-run console or React `act()` warnings, no open handles or asynchronous leaks, and accurate documentation with no correction required.
  - Phase 2C.2C is locally validated and reviewed. Mobile service-type display labels are wired, the intentional canonical label improvements are complete, and exact legacy fallback behavior is preserved. No EAS build, APK/AAB/IPA generation, distribution, tester change, deployment, or production-data action occurred or is approved.
  - Phase 2C.2B planning is complete. Phase 2C.2B.2A is locally validated and reviewed, with customer IntakeForm canonical service selection complete locally and not deployed: IntakeForm derives the six exact `availableInIntake: true` canonical options from generated `SERVICE_TYPES`, preserves contract order plus the controlled `PET_SITTING` initial/default and reset behavior, adds no placeholder, and submits selected identifiers unchanged without mapping, aliasing, trimming, or normalization.
  - New customer intake no longer emits `DOG_WALKING`; it offers explicit `WALK_30MIN` and `WALK_60MIN` plus `DROPIN_1HR`, `DROPIN_3HR`, `OVERNIGHT`, and `PET_SITTING`. `MEET_GREET`, `WALKING`, and service identifier `OTHER` remain excluded. Legacy identifiers remain readable elsewhere; no mapping, normalization, backend enforcement, production-data assessment, or migration occurred.
  - Independent review confirmed the exact expected eight-file candidate with no correction required. Phase 2C.2B.2A validation: 18 shared constants, 6 adapter checks, 7 focused IntakeForm, 99 legacy, 158 Vitest across 15 files / 257 unique web, and successful Vite build with 108 modules transformed (`index-aRRxk0NM.js`, `index-bVFIMo3n.css`, `usmh-logo-CrRnxp7-.png`). The focused test is lint-clean; IntakeForm retains 2 pre-existing lint errors and 0 warnings, and complete lint remains the known 51-error/9-warning baseline with zero candidate-introduced findings. Existing jsdom navigation, Vite `optimizeDeps` deprecation, and large-chunk notices remain; no open handles or asynchronous leaks were found. Backend and mobile classifications are `NO_BACKEND_REGRESSION_REQUIRED_FOR_FRONTEND_SELECTOR_ONLY_SCOPE` and `NO_MOBILE_REGRESSION_REQUIRED_FOR_WEB_INTAKE_SELECTOR_ONLY_SCOPE`.
  - Phase 2C.2B.1 is locally validated and independently reviewed, with web display compatibility complete and not deployed. One exact-known-label resolver supplies canonical `labelLong` plus exact `DOG_WALKING` → `Daily Dog Walking`, `WALKING` → `Dog Walking`, and `OTHER` → `Other` displays to ClientPortal, MasterScheduler desktop service-only visit cards, and MasterScheduler pending-intake cards. Raw `window_type`, owner-specific unknown/nullish/blank fallbacks, exact filters, callbacks, object identity, navigation, payloads, persistence, exports, scheduling, backend behavior, and mobile behavior remain unchanged.
  - Phase 2C.2B.1 validation: 37/37 new helper/real-owner tests, 11/11 existing AdminDashboard/IntakeForm exclusion regressions, 202/202 complete Vitest across 18 files, 99/99 legacy / 301 unique web, 18/18 shared constants, 6/6 deterministic adapter checks, and a successful 109-module Vite build (`index-mPUri6lj.js`, `index-bVFIMo3n.css`, `usmh-logo-CrRnxp7-.png`). New files lint cleanly; ClientPortal and MasterScheduler retain exact pre-change lint baselines, complete web lint remains 51 errors/9 warnings, and candidate-introduced lint is zero. Kiro returned `READY_FOR_LOCAL_PHASE_24A_2C_2B_1_CLOSEOUT` with no correction required. No pre-existing focused ClientPortal suite exists beyond the new real-owner coverage.
  - Phase 2C.2B.2B CareCard Option 2 is locally validated and independently reviewed, with the CareCard service-type correction complete and not deployed. The editable Service Type selector is removed; Visit Details remains read-only with request `_originItem.service_type` precedence and historical `pet.service_type` fallback. The existing helper supplies canonical `labelLong` and exact `DOG_WALKING`, `WALKING`, and `OTHER` aliases; unknown values remain raw and untrimmed; missing/blank values display `Not Specified`. Top-level `service_type` is explicitly omitted from PET update payloads while all other fields, identifiers, callbacks, status behavior, multi-pet behavior, and new/fallback flow remain exact. No request editor or PET-level service preference was added.
  - Phase 2C.2B.2B final validation: 22/22 focused CareCard, 37/37 service-label/owner regressions, 11/11 AdminDashboard/IntakeForm regressions, 224/224 complete Vitest across 19 files, 99/99 legacy / 323 unique web, 23/23 staff/admin PET backend tests, 18/18 customer PET backend tests, 18/18 shared constants, 6/6 deterministic adapter checks, and a successful 109-module Vite build (`index-C-Rflmrt.js`, `index-bVFIMo3n.css`, `usmh-logo-CrRnxp7-.png`). The new test is lint-clean; CareCard retains its exact pre-change 6-error/1-warning baseline, complete web lint remains 51 errors/9 warnings, and candidate-introduced lint is zero. Backend source was unchanged; tests only characterize existing staff/admin ignore/preserve and client rejection/sanitization behavior. Kiro independently confirmed the exact 10-file candidate and returned `READY_FOR_LOCAL_PHASE_24A_2C_2B_2B_CLOSEOUT` with no blocking correction.
  - Phase 2C.2B.2C is locally validated and independently reviewed, with documentation prepared, a commit decision pending, and no deployment. MasterScheduler retains the static `ALL` / `All Services` default and adds `WALK_60MIN` / `60m Walk`, `PET_SITTING` / `Pet Sitting`, and `MEET_GREET` / `Meet & Greet` to the exact ordered canonical filter. Filtering remains exact case-sensitive `service_type` equality; `window_type` is not a filter input, pending intake remains independent, and desktop/mobile continue to use the same filtered collection. No legacy, unknown, blank, null, or undefined options were added.
  - Phase 2C.2B.2C final validation: 15/15 focused ServiceTypeDisplayOwners, 29/29 service-label helper, 22/22 CareCard, 11/11 AdminDashboard/IntakeForm, 231/231 complete Vitest across 19 files, 99/99 legacy / 330 unique web, 18/18 shared constants, 6/6 deterministic adapter checks, and a successful 109-module Vite build (`index-C5FqHoe-.js`, `index-bVFIMo3n.css`, `usmh-logo-CrRnxp7-.png`). The changed test is lint-clean; MasterScheduler retains its one pre-existing unused `onAssign` error; complete web lint remains 51 errors/9 warnings; candidate-introduced lint is zero. Kiro verified the exact two-file implementation candidate and returned `READY_FOR_PHASE_24A_2C_2B_2C_DOCUMENTATION_AND_LOCAL_CLOSEOUT` with no blocking correction.
  - Phase 2C.2B is locally complete for approved frontend scope: 2B.1 display compatibility, 2B.2A IntakeForm canonical selection, 2B.2B CareCard read-only correction/PET payload exclusion, and 2B.2C MasterScheduler canonical filter correction are complete at their stated review gates. Backend accepted-identifier allowlisting or rejection, legacy normalization, production assessment, migration/deprecation, scheduler-specific contract metadata, additional product/service availability changes, deployment, and unrelated lint remediation remain separate future decisions and are deferred and unapproved.
  - Repository evidence does not establish current production presence of noncanonical identifiers. No production data was inspected and migration is not presumed necessary.
  - Phase 2C.2D.1 is locally validated and independently reviewed. It hardens canonical service validation and complete canonical/web/mobile `SERVICE_TYPES` equality, and adds 48 focused backend parity/fallback tests against real canonical JSON and real `_build_event_body()` behavior using synthetic records only. No contract value, generator, generated adapter, runtime calendar logic, handler, request/job persistence, scheduling behavior, web, mobile, notification, infrastructure, production-data, or production-system behavior changed.
  - Canonical parity is characterized as `WALK_30MIN` 30 / `30-Min Walk`; `WALK_60MIN` 60 / `60-Min Walk`; `DROPIN_1HR` 60 / `1-Hour Drop-in`; `DROPIN_3HR` 180 / `3-Hour Drop-in`; `OVERNIGHT` 720 / `Overnight Care`; `PET_SITTING` 60 / `Pet Sitting`; and `MEET_GREET` 45 / `Meet & Greet`. Existing override precedence, exact case-sensitive unresolved 60-minute/color-`8` fallback, canonical colors, exclusive-next-day all-day shape, and 08:00/11:00/14:00/17:00 visit-window starts are characterized without mapping or normalization.
  - Validation and independent review: 18/18 shared constants, 7/7 adapter checks with deterministic zero diff, 48/48 focused parity tests, and 100/100 combined affected backend tests. Kiro verified the exact three-file candidate and returned `READY_FOR_PHASE_24A_2C_2D_1_DOCUMENTATION_AND_LOCAL_CLOSEOUT`; no blocking correction was identified.
  - Phase 2C.2D.2 is locally validated and independently reviewed with no runtime consumption. The existing shared generator now emits the commit-ready plain-dictionary `src/backend/common/generated_service_types.py` from cleaned canonical `SERVICE_TYPES`, preserving the root `services` wrapper, identifier/field order, camelCase names, exact values, and types without imports, functions, helpers, derived maps, aliases, normalization, timestamps, or side effects. Web and mobile generated bytes remain unchanged.
  - Phase 2C.2D.2 adapter validation safely uses a Python standard-library subprocess with `ast.parse`, a strict direct `SERVICE_TYPES` assignment check, `ast.literal_eval`, and JSON serialization; no `eval`, arbitrary execution, or generated-module import occurs. Complete canonical/web/mobile/backend equality and three-target deterministic zero diff are proved. Three focused tests prove real backend import, exact equality/order/types, module location, and no static or literal dynamic runtime consumer. Final validation: 18/18 constants, 8/8 adapters, 3/3 generated-backend tests, 48/48 parity, 18/18 calendar hardening, 12/12 all-day, 22/22 multi-day, and 103/103 combined affected backend tests. Kiro reproduced the candidate and returned `READY_FOR_PHASE_24A_2C_2D_2_DOCUMENTATION_AND_LOCAL_CLOSEOUT`; no blocking correction was identified.
  - Phase 2C.2D.3 is locally validated and independently reviewed. `google_calendar.py` imports `SERVICE_TYPES` from `common.generated_service_types` and derives `SERVICE_DURATIONS` and `FRIENDLY_SERVICE_NAMES` (`label`) directly from generated contract metadata. Exact symbol names, `_build_event_body()`, handwritten `SERVICE_COLORS`, and fallback logic are preserved. 11 new edge characterization tests in `test_phase24a_service_duration_contract_parity.py` preserve existing `scheduled_duration` edge handling. AST inspection proves `google_calendar.py` is the exactly-one runtime consumer of generated metadata in backend source. Validation: 18/18 constants, 8/8 adapters, 6/6 generated metadata tests, 59/59 duration parity tests, 18/18 calendar hardening, 12/12 all-day, 22/22 multi-day, and 117/117 combined affected backend tests. Kiro independently verified the candidate and returned `READY_FOR_PHASE_24A_2C_2D_3_DOCUMENTATION_AND_LOCAL_CLOSEOUT`. No deployment or production-data access occurred.
  - Phase 2C.2D.4 is locally complete as an assessed no-implementation closeout. Google Calendar color IDs (`"9"`, `"7"`, `"6"`, etc.) are provider-specific presentation keys unconsumed by web or mobile UIs. Adding color IDs to shared `service-types.json` would pollute cross-platform contracts and bloat platform adapters, while generator-injected backend-only metadata would create un-sourced authority and break adapter validator symmetry. Recommended decision: keep `SERVICE_COLORS` handwritten and isolated inside `src/backend/common/google_calendar.py`. Planned Phase 2C.2D backend service-metadata workstream is locally complete across all four subphases (2D.1, 2D.2, 2D.3, 2D.4). Backend identifier policy, production assessment, legacy normalization, migration/deprecation, deployment review, and existing-event resynchronization remain deferred.
  - See: `docs/planning/phase-24a-2c2b-selector-normalization-design.md`
  - See: `docs/release-notes/phase-24a-2c2b1-web-display-compatibility.md`
  - See: `docs/release-notes/phase-24a-2c2b2a-intake-canonical-service-options.md`
  - See: `docs/release-notes/phase-24a-2c2b2b-carecard-service-type-correction.md`
  - See: `docs/release-notes/phase-24a-2c2b2c-masterscheduler-canonical-service-filter.md`
  - See: `docs/planning/phase-24a-2c2c-mobile-service-label-wiring.md`
  - See: `docs/release-notes/phase-24a-2c2c-mobile-service-labels.md`
  - See: `docs/release-notes/phase-24a-2c2a-web-admin-service-labels.md`
  - See: `docs/release-notes/phase-24a-2c2d1-service-duration-parity-validator-hardening.md`
  - See: `docs/release-notes/phase-24a-2c2d2-generated-backend-service-metadata-adapter.md`
  - See: `docs/release-notes/phase-24a-2c2d3-generated-calendar-duration-friendly-name-wiring.md`
  - See: `docs/release-notes/phase-24a-2c2d4-calendar-color-metadata-assessment.md`

### Phase 24A Completion Boundaries

- Latest completed backend production release: **P1 Decimal Entitlement Serialization** (13 package-only Lambda updates, API unchanged, production acceptance PASS, 2026-09-02). Latest completed Web production release: **PTM-3D.1** (`assets/index-CdPio7XK.js`, 2026-08-27). ROUTE-GATE-C login isolation, B1A Gate-B backend workflow, B1A API read validation, and B1A Gate-C cleanup are complete; the representative real Web/API persisted-write validation and exact cleanup passed on 2026-09-02. Full E2E remains unclaimed; the remaining real-route workflow is optional confidence work under a new approval, not an automatic release gate.
- Latest completed locally validated shared-contract phase: **Phase 24A-2C.2D.4** (assessed no-implementation closeout; Phase 2D stream locally complete).
- Current mobile distribution: Phase 24A mobile work through remediation is included in iOS Build 6 and Android versionCode 4, internally distributed and revalidated. No public-store release is approved.
- Completed Phase 24A-2B subphases: **Phase 24A-2B.1**, **Phase 24A-2B.2A**, and **Phase 24A-2B.2B**.
- Phase 24A-2B overall: **LOCALLY VALIDATED AND REVIEWED / ALL PLANNED PHASE 24A-2B CUSTOMER PET FIELD AND VALIDATION WIRING COMPLETE**. Mobile portions are present in the internal pair; no blanket web/backend production deployment is claimed.
- Phase 24A-2C.2 service-type work: **PARTIALLY COMPLETE LOCALLY / 2C.2A COMPLETE / 2C.2B LOCALLY COMPLETE FOR APPROVED FRONTEND SCOPE / 2C.2C COMPLETE / 2C.2D LOCALLY COMPLETE**. Mobile portions are present in the internal pair; no blanket web/backend production deployment is claimed. Phases 2C.2A and 2C.2C are locally validated and reviewed. Phase 2C.2B planning, 2B.1 web display compatibility, 2B.2A customer IntakeForm canonical selection, 2B.2B CareCard correction, and 2B.2C MasterScheduler canonical filter correction are locally complete at their review gates. Phase 2D.1 parity/validator hardening, Phase 2D.2 generated backend metadata, Phase 2D.3 duration/friendly-name calendar wiring, and Phase 2D.4 optional color-metadata assessment closeout are locally complete with exact behavior preserved. Backend accepted-identifier policy, production assessment, normalization, migration/deprecation, scheduler-specific metadata, additional availability changes, tenant-configurable color policy, existing-event resynchronization, and deployment remain deferred and unapproved.
- Phase 24A-2C.1 request-status work: **LOCALLY COMPLETE / WEB AND MOBILE DISPLAY COMPATIBILITY WIRED / COMMITTED AND PUSHED** across 2C.1A–2C.1C. Any web/backend production deployment decision remains separate.
- Separate deferred scopes: staff pet-contract work, mobile pet creation, backend identifier policy, production assessment/migration, branded Cognito/Postmark sender deployment, O1/E1 and broader Ryan-slice deployment, remaining Slice E design, public mobile release, additional mobile builds/distribution, and further Ryan or formal production-write testing.
- Phase 24A-1C: Cross-platform visual token alignment (✅ LOCALLY VALIDATED AND REVIEWED — 2026-07-30)
  - Aligned 6 remaining color tokens per Matthew's explicit approval: `primaryHover` (`#a37213`), `textMuted` (`#6a6a66`), `border` (`#e2dfd9`), `borderSoft` (`#edf2ee`), `success` (`#4a7c59`), `danger` (`#d64933`).
  - Contract `shared/tokens/colors.json` updated to 100% aligned (`"aligned": true` across all 13 tokens).
  - Regenerated `web/src/generated/color-tokens.css` and `mobile/src/theme/generatedColors.ts`.
  - Cleaned up duplicate manual CSS declarations in `web/src/index.css` so `@import` is authoritative.
  - Validation: 9 contract tests, 7 adapter tests, 229 web tests, Vite production build, 31 mobile Jest tests, and `tsc --noEmit` all passed.
  - See: `docs/release-notes/phase-24a-1c-visual-token-alignment.md`
- Phase 24A-4.1: Mobile My Pets Session-Expiration Test Hardening (🛡️ LOCALLY VALIDATED AND REVIEWED / SUBSEQUENTLY INCLUDED IN INTERNAL BUILD 6 AND VERSIONCODE 4 — 2026-07-30)
  - Added behavioral unit test to `mobile/__tests__/MyPetsScreen.test.tsx` verifying session-expiration logout invocation and error UI suppression.
  - Validation: 14 focused tests pass (+1 test), 32 complete mobile suite tests pass, `tsc --noEmit` clean (0 errors). Zero application source changed.
  - See: `docs/release-notes/phase-24a-41-mobile-my-pets-session-expiration-test-hardening.md`
- Phase 24A-4: Mobile My Pets Read-Only Screen (✅ COMPLETE / INTERNALLY DISTRIBUTED IN IOS BUILD 6 AND ANDROID VERSIONCODE 4 / NOT PUBLICLY RELEASED — 2026-07-30)
  - Original implementation at commit `33e579c` (2026-07-25). Phase 24A-4 was reconciliation and validation only — no mobile source changes.
  - Customer-facing read-only screen using authenticated `GET /client/pets`.
  - Independent Kiro re-review PASSED: navigation access, API integration, read-model fields, strict read-only, UI states, accessibility all confirmed.
  - Tests at the local checkpoint: 13 focused + 31 complete suite passed, TypeScript 0 errors. No build occurred in that phase; the screen was subsequently included in the corrected internal pair.
  - See: `docs/release-notes/phase-24a-4-mobile-my-pets-read-only-screen.md`
- Phase 1B.5C-A: Customer Pet Editing — Production Deployment (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Applied saved Terraform plan (`phase-1b5c-a-customer-pet-editing.tfplan`, deployment ID `ec4xqi`, 8 added, 14 changed, 1 destroyed).
  - Backend: All 13 Lambda functions updated with CodeSha256 `aUEukME39YjTvpZN/vml1i2QOrP5CxN4Rb+3NiWRuSM=`. `/client/pets/{petId}` (PUT, Cognito auth) active.
  - Frontend: `web/dist` synced to S3 (`togs-and-dogs-prod-toganddogs-hosting`) and CloudFront invalidated (`I4LTEENIVINRH6DDP7URES23EM`).
  - Customer validation PASSED. Admin regression (Phase 1B.5C-A.1) deployed and validated.
  - See: `docs/release-notes/phase-1b5c-a-customer-pet-editing-production-deployment.md`
- Phase 1B.5C-A.1: Admin Pet Care Field Visibility Hotfix (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Resolved admin drawer `UI_RENDERING_GAP`: added `age`, `care_instructions`, and `feeding_notes` rendering.
  - Added abbreviated Pet ID labels for duplicate-name disambiguation.
  - Deployed as part of Phase 1B.5C-B+C frontend deployment (commit `510b063`). Matthew authenticated validation PASSED.
  - See: `docs/release-notes/phase-1b5c-a1-admin-pet-care-field-visibility-hotfix.md`
- Phase 1B.5C-B: Staff Limit Active-Count Entitlement Fix (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Changed `max_staff` entitlement check to count only active staff (`is_active != False`).
  - Deployed as part of Phase 1B.5C-B+C combined deployment (commit `510b063`, backend Terraform apply + S3/CloudFront invalidation `IDDXHEGTSQV9QGXDJX2V03NT4P`).
  - Matthew validated: Staff Users displayed as 4/5, count matched expected active total.
  - See: `docs/release-notes/phase-1b5c-b-staff-limit-active-count-entitlement-fix.md`
- Phase 1B.5C-C: Staff Edit Double-Click Correction (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Fixed staff profile editor requiring a second click to open.
  - Deployed as part of Phase 1B.5C-B+C combined frontend deployment (commit `510b063`).
  - Matthew validated: editor opens with one click, correct staff member opens, existing edit behavior functional.
  - See: `docs/release-notes/phase-1b5c-c-staff-edit-double-click-correction.md`
- Phase 1B.5C-D.1: Platform-Managed Protected Admin Controls (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Data-driven `is_platform_protected` flag, `set-protected`/`unset-protected` actions, frontend toggle.
  - Matthew's profile seeded as Protected Platform Admin.
  - Matthew validated: profile shows Access: Protected, self-unprotect blocked, destructive actions disabled, other profiles unaffected.
  - See: `docs/release-notes/phase-1b5c-d1-platform-managed-protected-admin-controls.md`
- Phase 1B.5C-D.2: Remove Legacy Config Protection (✅ VALIDATED AND CLOSED — 2026-07-30)
  - Removed `Admin_Root` and `USmissionhero` from legacy fallback defaults and Terraform env vars.
  - Retained `support@usmissionhero.com` as permanent emergency fallback.
  - Production convergence confirmed via fresh Terraform refresh (zero pending Lambda changes).
  - D.2 was included in the earlier D.1 Lambda deployment; no separate D.2 apply was required.
  - Matthew validated protected-admin behavior in production.
  - See: `docs/release-notes/phase-1b5c-d2-remove-legacy-config-protection.md`

## Completed Planning / Evidence Workstreams

- Phase 23A: AWS Tagging Evidence Audit (✅ EVIDENCE AUDIT COMPLETE — No Terraform remediation required — 2026-07-24)
  - All supported Terraform-managed resources carry full nine-key tag set via provider default_tags.
  - Optional deferred items: bootstrap resource tagging, Lambda log-group tagging, SESv2 migration evaluation.
  - Budget filter (`Client=TogAndDogs`) confirmed functioning.
  - Cost-allocation activation status requires payer-account access (linked account cannot query).
  - See `docs/planning/phase-23a-aws-tagging-evidence-audit-and-minimal-remediation.md`
- Phase 23B: AWS Budget Coverage and Cost Visibility Dashboard (✅ STEPS 1–2C COMPLETE — 2026-07-26)
  - Goal: ensure Matthew can see and monitor complete Togs & Dogs cost footprint.
  - Step 1 read-only verification COMPLETE (2026-07-25).
  - Step 2A: All 5 inactive cost-allocation tags activated (Project, Application, CostCenter, Company, BillingModel) on 2026-07-26.
  - Step 2B: Cost Explorer saved report spec complete. Manual console step remains (CLI unsupported). Operating guide written.
  - Step 2C: Budget alerts added — 80% forecasted and 100% actual. Original 80% actual preserved. $20 limit unchanged.
  - Budget coverage: 92–97% of workload-account costs captured by `Client=TogAndDogs` filter.
  - Excluded: CloudWatch alarm monitoring ($0.45/month), Terraform state bucket ($0.01/month).
  - Classification: SUBSTANTIALLY COMPLETE WITH DOCUMENTED EXCLUSIONS.
  - Terraform reconciliation (2026-08-21): `infra/prod/budgets.tf` now declares the complete intentional production set (ACTUAL 80%, ACTUAL 100%, FORECASTED 80%) with the existing subscriber, $20 limit, and `Client=TogAndDogs` scope unchanged. This correction eliminated known drift before E3A Gate A and was included in the approved saved-plan apply as a confirmed budget no-op; AWS Budget behavior did not change.
  - Not blocked by or blocking Phase 1B.5C-A.
  - See `docs/planning/phase-23b-aws-budget-coverage-and-cost-visibility-dashboard.md`
  - See `docs/release-notes/phase-23b-step-1-budget-coverage-verification.md`
  - See `docs/release-notes/phase-23b-cost-visibility-dashboard-and-budget-alerts.md`
  - See `docs/operations/aws-cost-visibility-operating-guide.md`

## Cross-Platform UI Alignment

- Direction approved: shared design tokens, terminology, validation, API contracts.
- React/Vite remains the web framework. Expo/React Native remains mobile.
- No website rewrite to React Native Web.
- Mobile pet editing API (PUT /client/pets/{petId}) was deployed 2026-07-28 and validated 2026-07-30 via Phase 1B.5C-A. Phase 24A-5 (Mobile My Pets Editing) is 100% LOCALLY COMPLETE (committed and pushed).
- Phase 24A-1A–9C are complete within their approved boundaries. Slice D2 is committed and pushed and the mobile source passes 123/123 tests across 13 suites; unbuilt D1/D2 source is not included in the current internal builds.
- Corrected iOS Build 6 and Android versionCode 4 are internally distributed and revalidated. No public Apple App Store or Google Play Production release, Ryan expansion, or additional EAS work is approved.
- Ryan's physical Android install and operational review are confirmed; the full historical remediation smoke matrix was not rerun, and Phase 24A-9D formal production-write validation remains separately gated.
- Web customer self-service password recovery is production frontend deployed and passed Matthew's live Cognito E2E validation on 2026-08-15. The separate branded Cognito/Postmark sender remains committed/pushed but not deployed.

## Latest Completed Releases

- B1A Real Web/API Write-Path Validation (✅ PASS / EXACT CLEANUP COMPLETE / NOT FULL E2E — 2026-09-02)
- P1 Decimal Entitlement Serialization (✅ DEPLOYED / PRODUCTION ACCEPTANCE PASS / COMPLETE — 2026-09-02)
- Web Customer Self-Service Password Recovery (✅ PRODUCTION FRONTEND DEPLOYED / SAFE SMOKE PASS / COGNITO E2E PASS — 2026-08-15)
- Ryan O1 Overnight Fixed Scheduling (✅ COMMITTED / PUSHED / NOT DEPLOYED — 2026-08-18)
- Phase 1B.5C-D.2: Remove Legacy Config Protection (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5C-D.1: Platform-Managed Protected Admin Controls (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5C-C: Staff Edit Double-Click Correction (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5C-B: Staff Limit Active-Count Entitlement Fix (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5C-A.1: Admin Pet Care Field Visibility Hotfix (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5C-A: Customer Pet Editing Production Deployment (✅ VALIDATED AND CLOSED — 2026-07-30)
- Phase 1B.5B-A.1: Google Calendar Integration RBAC Production Deployment (✅ VALIDATED AND CLOSED — 2026-07-23)
- Phase 1B.5B-A.1: Google Calendar Integration RBAC Deployment Readiness (✅ PLAN PREPARED — 2026-07-23)
- Phase 1B.5B-A.1: Google Calendar Access Control Remediation (✅ COMPLETE LOCAL — 2026-07-23)
- Phase 1B.5B-A.1: Staff Pet Editor Edit Save Hotfix (✅ VALIDATED AND CLOSED — 2026-07-23)
- Phase 1B.5B-A: Staff Pet Editor Production Deployment (✅ VALIDATED AND CLOSED — 2026-07-23)
- Phase 1B.5B-A: Staff Pet Editor Production Deployment Readiness (✅ PLAN PREPARED — 2026-07-23)
- Phase 1B.5B-A: Pet PUT Validation Order Correction (✅ COMPLETE LOCAL — 2026-07-22)
- Phase 1B.5B-A: Staff Pet Editor Implementation (✅ COMPLETE LOCAL — 2026-07-22)
- Phase 1B.5A.1: My Pets Hotfix Production Deployment (✅ DEPLOYED — Awaiting Matthew Authenticated Validation — 2026-07-22)
- Phase 1B.5A.1: My Pets List and Status Hotfix (✅ COMPLETE LOCAL & DEPLOYED — 2026-07-22)
- Phase 1B.5A: Authoritative Client Drawer Pet Loading (⏳ DEPLOYED — Awaiting Matthew Authenticated Validation — 2026-07-21)
- Phase 1B.4A–E: Client Drawer Editor Consolidation (✅ PASS — Deployed & Manually Validated — 2026-07-21)
- Phase 1B.3: Client Pet Inventory and Management Detail UX (✅ PASS — Deployed & Hotfix Applied — Awaiting Matthew Authenticated Manual Smoke Validation — 2026-07-21)
- Phase 1B.2A: ClientPetIndex Query Cutover (✅ PASS — Deployed & Manually Validated — 2026-07-20)
- Phase 1B.2A: ClientPetIndex Query Cutover (Local Closeout) (✅ PASS — 2026-07-19)
- Hotfix: Google Calendar Disconnect Safeguard (✅ PASS — Deployed to Production (cumulative: includes 22ZA/22ZB/22ZC) — 2026-07-12)
- Phase 1A: Client/Household Backend Compatibility (✅ PASS — Deployed & Manually Validated — 2026-07-16)
- Phase 1B.1: Client Management Frontend List/Drawer (✅ PASS — Deployed & Production Validated — 2026-07-16)
- 22ZC: Dashboard Cards and Request List Mobile Layout (✅ PASS — Pre-Deploy, deployed via Hotfix — 2026-07-12)
- 22ZB: Profile Editor Mobile Layout (✅ PASS — Pre-Deploy, deployed via Hotfix — 2026-07-12)
- 22ZA: Responsive Foundation and Navigation (✅ PASS — Pre-Deploy, deployed via Hotfix — 2026-07-12)
- 22Z: Mobile Responsive UX Polish Detailed Plan (✅ Planning Complete — 2026-07-12)
- 22Y: Smoke Test Findings: Identity Action State and Google Calendar Disconnect Triage (✅ Planning Complete — 2026-07-11)
- 22X: Controlled Core Workflow Smoke Test Plan (✅ Planning Complete — 2026-07-11)
- 22W: Post-22V Operational Readiness and Core Workflow Validation Plan (✅ Planning Complete — 2026-07-11)
- 22V: Profile Editor Drawer and Client Bookings Display Fix Production Deployment (✅ PASS — Deployed & Validated — 2026-07-11)
- 22U: Client Portal My Bookings Date and Visit Window Display Fix Pre-Deploy (✅ PASS — Pre-Deploy, deployed via 22V — 2026-07-11)
- 22T: Client Portal My Bookings Date and Visit Window Display Integrity Triage (✅ Planning Complete (resolved via 22U/22V) — 2026-07-11)
- 22S: Profile Editor Drawer Portal and Viewport Overflow Fix Pre-Deploy (✅ PASS — Pre-Deploy, deployed via 22V — 2026-07-11)
- 22R: Profile Editor Drawer Stability Fix Production Deployment (❌ FAILED — Manual Validation FAILED — 2026-07-10)
- 22Q: Profile Editor Drawer Stability and Overlay Interaction Fix Pre-Deploy (✅ PASS — Pre-Deploy, deployed via 22R — 2026-07-10)
- 22P: Centralized Profile Editor MVP Production Deployment and Validation (❌ FAILED — Manual Validation FAILED — 2026-07-10)
- 22O: Pending Cancellation Records Review and Cleanup/Processing Plan (✅ Planning Complete — 2026-07-10)
- 22N: Production Release State Reconciliation After 22M Hotfix (✅ Documentation — 2026-07-10)
- 22M: Pending Cancellation Visibility Hotfix Production Deployment (✅ PASS — Deployed & Validated — 2026-07-10)
- 22L: Pending Cancellation Request Admin Visibility Fix Pre-Deploy (✅ PASS — Pre-Deploy — 2026-07-10)
- 22J: Centralized Profile Editor MVP Pre-Deploy (✅ PASS — Pre-Deploy — 2026-07-10)
- 22I: Orphaned Identity Detection Production Deployment and Validation (✅ PASS — Deployed & Validated — 2026-07-10)
- 22H: Orphaned Identity Detection Backend/Frontend Pre-Deploy (✅ PASS — Pre-Deploy — 2026-07-09)
- 22E: Care Request Validation UX Polish Production Deployment (✅ PASS — Manually Validated — 2026-07-09)
- 22D: Care Request Date Validation Copy and Auto-Fill UX Polish (✅ PASS — Manually Validated — 2026-07-09)
- 22C: Immediate Identity Action and Care Request Validation Fixes Production Deployment (⚠️ PARTIALLY VALIDATED — 2026-07-09)
- 22B: Immediate Identity Action and Care Request Validation Fixes (✅ PASS — Pre-Deploy / Deployed via 22C 2026-07-09)
- 22A: Identity/Profile Management and Care Request Validation Defect Triage (✅ PASS — 2026-07-09)
- 21H: Google Per-Tenant Token Isolation Production Deployment and Validation (✅ PASS — Manually Validated 2026-07-09)
- 21G: Google Per-Tenant Token Isolation Implementation (✅ PASS — 2026-07-02)
- 21E: Calendar Metadata Defaults Production Deployment and Validation (✅ PASS — Manually Validated 2026-07-02)
- 21D: Tenant Calendar Provider Metadata Defaults Implementation (✅ PASS — 2026-07-02)
- 21B: Calendar UI Unconfigured-State Cleanup (✅ PASS — Manually Validated 2026-07-02)
- 20F: Disabled Tenant Backend Access Enforcement Production Deployment and Validation (✅ PASS — Manually Validated 2026-07-02)
- 20E: Disabled Tenant Backend Access Enforcement Implementation (✅ PASS — 2026-06-28)
- 20C: Controlled Tenant Disable and Restore Validation (✅ PASS — 2026-06-28)
- 19N: Tenant Branding Model Cleanup (✅ PASS — Manually Validated 2026-06-27)
- 19M: Production Deployment and Tenant Isolation Revalidation (✅ PASS — display defect resolved by Release 19N)
- 19L: Frontend Tenant Display Remediation (Pre-Deploy Complete)
- 19K: Backend Tenant Isolation Remediation Plan (Pre-Deploy Complete)
- 19J: Second-Tenant Owner Login Isolation Remediation Planning
- 19I: Second-tenant owner login isolation defect triage (PARTIAL PASS - Data Remediated)
- 19H: Controlled second-tenant owner Cognito user creation (PARTIAL PASS - Data Remediated)
- 19G: Second-tenant owner Cognito user creation approval runbook
- 19E: Platform Admin second-tenant visibility validation
- 19D: Controlled second-tenant metadata creation
- 19B: Tenant provisioning script dry run
- 18U: Post-enable strict-mode monitoring checkpoint (PASS)

**Production deployment 22P/22R failed manual validation due to drawer stability and viewport scrollbar/overflow issues. Release 22V deployed the combined drawer fixes (22S) and client bookings date/window display fixes (22U) to production. Manual validation passed successfully. No hotfix/main branch divergence remains — production now runs from `main`. Matthew ran a controlled smoke test (Release 22X) and found three findings. Release 22Y completed a read-only triage of these findings, identifying Cognito password reset restrictions and API Gateway DELETE method deployment issues as root causes. Release 22ZA implemented the mobile responsive foundation and accessible slide-out navigation drawer (pre-deploy validated). Release 22ZB implemented the full-screen Profile Editor mobile sheet layout (pre-deploy validated). Release 22ZC added keyboard-accessible stat cards, responsive filter controls stacking, and accessible data-label column labels on mobile request cards (pre-deploy validated). Phase 1B.2A backend-only Lambda package apply completed successfully, deploying the pet creation is_active hardening code to production. Phase 1B.2A ClientPetIndex GSI-only apply completed successfully, creating the global secondary database index in production (index backfilled and status ACTIVE). Phase 1B.2A ClientPetIndex query cutover deployed to production on 2026-07-20 (0 added, 13 changed, 0 destroyed). All 13 Lambda functions verified Active/Successful with expected CodeSha256. Matthew authenticated manual smoke PASSED (admin login, Client Management page, client drawer, admin pet list). Phase 1B.3 frontend deployed to production with /my-pets route, card-click drawer interaction, accessible cards, and mobile bottom-sheet. Hook-order hotfix applied. Matthew confirmed production works. Phase 1B.3 COMPLETE and CLOSED. Phase 1B.4A–E Client Drawer Editor Consolidation deployed to production. Matthew confirmed drawer View/Edit/Create experience works correctly, inline editor retired, Staff Management unaffected. Phase 1B.4A–E COMPLETE and CLOSED. Phase 1B.4F–H remain deferred. Phase 1B.5 (Pet Management and Client–Pet Association) is active. Phase 1B.5A and 1B.5A.1 deployed and validated (2026-07-22). Phase 1B.5B-A Staff Pet Editor and hotfixes deployed and validated (2026-07-23). Phase 1B.5C-A Customer Pet Editing deployed (2026-07-28) and validated (2026-07-30). Phase 1B.5C-A.1 admin pet care field hotfix deployed and validated (2026-07-30). Phase 1B.5C-B (active staff count fix) and 1B.5C-C (staff edit double-click fix) deployed (2026-07-28) and validated (2026-07-30). Phase 1B.5C-D.1 (platform-managed protected admin controls) deployed, seeded, and validated (2026-07-30). Phase 1B.5C-D.2 (remove legacy config protection) converged via D.1 deployment and validated (2026-07-30). The later Web Customer Self-Service Password Recovery frontend deployment completed safe production smoke and live Cognito E2E validation on 2026-08-15; the established backend deployment baseline remains Phase 1B.5C-D.2.**

**Next options:**
- B1A representative real Web/API write-path validation is closed/pass; no repeat or further workflow is authorized. Remaining full-route workflow is A (future optional confidence testing). PTM0-S1/F01 is complete; F02 is the next unresolved PTM-0 boundary but PTM0-S2 is not started and requires separate scoping, independent review, and Matthew approval. Tier-1/2/3 gates remain unchanged.
- Preview V1 onboarding deployment assessment (read-only/design-only); password recovery was already deployed separately on 2026-08-15
- Phase 24A-9D: Formal production-write validation (separately gated; not authorized by the completed 9C revalidation)
- Phase 1B.5D–E: Pet Lifecycle safeguards and booking integration (deferred)
- Address remaining Phase 1B.4F–H staff drawer alignment (deferred, low priority)
- Begin Release 22ZD — Scheduler, Client Management, Platform Admin mobile polish (Phase 4 of 22Z plan)
- A later explicit deployment decision is required for the independently reviewed Release 22Y Finding 2 frontend fix; Google Calendar disconnect/API Gateway remediation remains separate and unapproved.
- Budget notification Terraform drift reconciliation (deferred, requires separate review and Matthew approval)
- Continue SaaS maturity priorities using the guide's self-service gap matrix: Stripe Checkout, billing dashboard, and pricing/signup remain blocked or sequenced behind EIN/product decisions; broader self-service invites require product/security/Cognito design.
