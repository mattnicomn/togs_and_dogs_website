# Workspace and Environment Guide

**Created:** 2026-12-17 (Operational Remediation Phase 1)
**Audience:** every agent (Kiro, Antigravity, Codex, ChatGPT-guided sessions) and Matthew
**Scope:** where PetCare Hero work happens on the workstation, which environment is which, and the
checks every session runs before acting. Documentation only. This guide authorizes nothing;
`docs/project-continuity/guardrails.md` remains the canonical policy.

---

## A. Workspace management

### Path placeholders

This public guide uses placeholders instead of workstation paths. The owner keeps the actual
mapping for each workstation in a private local record outside this repository; an agent that does
not have the mapping asks the owner before creating or using a worktree.

| Placeholder | Meaning |
|---|---|
| `<PETCARE_REPO_ROOT>` | The primary checkout of this repository (owns the git common dir) |
| `<WORKTREE_ROOT>` | The durable folder for externally registered worktrees (outside the primary checkout) |
| `<RELEASE_ARTIFACT_ROOT>` | The private folder for recovered or preserved local artifacts |
| `%USERPROFILE%`, `%TEMP%` | The Windows user profile and temporary folders |

### Authoritative repository

- **GitHub:** `mattnicomn/togs_and_dogs_website` (public). It is the only source of truth for
  PetCare Hero source and docs. Integration into `main` is PR-only.
- A folder is a PetCare Hero workspace only if `git remote get-url origin` resolves to that
  repository (credentials stripped) and `git rev-parse --git-common-dir` resolves to the primary
  checkout's `.git` (see below). Any other folder with the same name is not authoritative.

### Primary checkout vs linked worktrees

- **Primary checkout:** `<PETCARE_REPO_ROOT>`. It owns the git common dir
  (`<PETCARE_REPO_ROOT>\.git`). Keep it on local `main`, fast-forwarded to
  `origin/main`, with no tracked changes. Do not develop in it.
- **Linked worktrees:** every task branch gets its own worktree registered against the primary
  checkout's common dir (`git worktree add`). A linked worktree shares objects and refs with the
  primary checkout. Removing or pruning one is a separate, owner-approved action.

### Durable locations by agent

| Agent / use | Location | Notes |
|---|---|---|
| Kiro task branches (docs, backend, PR work) | `<PETCARE_REPO_ROOT>\.worktrees\<task>` | Ignored by the root `/.worktrees/` rule. One worktree per branch. |
| Antigravity (frontend/mobile investigation and implementation) | `<WORKTREE_ROOT>\<name>` | External registered worktree of the same common dir. Pin to an explicit SHA or branch. |
| Primary checkout | `<PETCARE_REPO_ROOT>` | `main` only; reference copy for `mobile\node_modules`. |
| Recovered or preserved local artifacts | `<RELEASE_ARTIFACT_ROOT>` | Outside OneDrive and outside any repo. Never committed. |

### Prohibited locations

- **No worktrees, clones or working copies under `%TEMP%`.**
  Temp cleanup has already removed the tracked files of many registered TEMP worktrees, leaving
  their commits intact but their working trees empty. `%TEMP%` is acceptable only for disposable
  command output files.
- **No PetCare Hero work under the Desktop or any OneDrive-synced folder**
  (`%USERPROFILE%\Desktop`, `%USERPROFILE%\OneDrive\...`). The Desktop folder is not the
  repository; a git repository initialized there has no remote and no commits and must not be
  treated as PetCare Hero.
- Do not move, delete or prune existing worktrees as part of normal work. Relocate a worktree only
  with `git worktree move` (no force), when it is clean, matches its pushed head and the destination
  is unused.

### Mutation testing isolation

Mutation testing rewrites source files. In December 2026 an interrupted local run left mutation
fragments in an uncommitted file of an active PR worktree (`.worktrees\b2-visit`, PR #106): a tenant
pin was removed and a link pin was replaced by `if False:`. Nothing was committed or pushed; the
file was restored from the committed head and the damaged copy is preserved under the recovery
location above. Rules:

- Never run mutation testing in an active feature, integration or release worktree, or in the
  primary checkout.
- Use one dedicated, disposable, detached checkout per session
  (`.worktrees\mutation-<session>` at an explicit SHA), removed after the session.
- One mutation session at a time. A lock file records the session; a second session is rejected
  while it exists, and the process list is checked before any relaunch.
- Record SHA-256 of every source file the session may touch before it starts, and compare after it
  ends. Do not rely on a `finally` block alone: after any interruption, compare hashes and
  `git status --porcelain` against the committed head before using or reporting results.
- Report results only after restoration is confirmed (hashes match and the checkout is clean).
- Before committing in any worktree, `git status` and `git diff` must show only the intended files.

### Generated files that must never be committed

- Root `.gitignore` ignores `/.worktrees/` and generated Terraform plan-output captures
  (`infra/**/*plan_out*.txt`, `infra/**/*plan-output*.txt`) in addition to the existing `*.tfplan`,
  `tfplan`, `*.tfstate` and `*.tfvars` rules. Terraform source (`*.tf`, `*.tf.json`, lock files)
  stays tracked.
- A machine-local plan output that predates these rules may also be excluded through
  `.git/info/exclude`. Never read, move or delete such a file without owner approval.

---

## B. Environment mapping

Logical environment names only. Account IDs, credentials and profile secrets are intentionally not
recorded in this public repository.

- **Authoritative registry:** the USMISSIONHERO AWS foundation repository
  (`usmissionhero-aws-foundation`, `docs/registry/usmh-registry.yaml`) is the authoritative record of
  accounts, their roles and their migration state. Where this guide and the registry differ, the
  registry wins.
- **Legacy live production (current pilot environment):** the legacy-organization AWS account named
  **`usmissionhero-pet-sitting-app-dev`**.
  - **Warning:** despite `-dev` in its name, this account is **LIVE PRODUCTION**. It serves
    `toganddogs.usmissionhero.com`, the production API, the 13 `togs-and-dogs-prod-*` Lambdas, the
    production DynamoDB table and the Terraform `prod` state. Every action against it is a
    production action under the guardrails.
- **No PetCare Hero development AWS account exists.** Local tests, moto, mocked browser tests and
  CI are the only non-production environments. Never assume a "dev" account exists because of a
  name or a profile.
- **Destination production (new organization):** the account named
  `usmissionhero-pet-sitting-app-prd`. State: **deployed, dormant, pending cutover**. It does not
  serve traffic. Its configuration lives in a separate local migration repository, not in this one.
- **Migration status:** **paused** pending the foundation migration-pause checkpoint. No cutover,
  DNS change or data move is authorized.
- **Destination baseline is stale:** the destination was built from a baseline that predates the
  B1A/B1B releases now live in legacy production. Before any cutover, application code and
  configuration must be reconciled against the legacy production baseline at that time.
- **B2 IAM dependency:** B2 (Draft PR #106) starts a visit with `TransactWriteItems` plus a
  `ConditionCheck`, which needs `dynamodb:ConditionCheckItem`. The legacy production role does not
  grant it, and the destination configuration does not either. Any IAM change is a separate,
  owner-approved Terraform action in each environment, and the later migration reconciliation must
  carry it.

---

## C. Session startup checklist (run before any action)

Record each answer in the session before acting. Stop and report if any check fails.

1. **Repository identity:** `git remote get-url origin` resolves to
   `mattnicomn/togs_and_dogs_website` (report it with credentials stripped).
2. **Common dir:** `git rev-parse --path-format=absolute --git-common-dir` equals
   `<PETCARE_REPO_ROOT>/.git` as given in the owner's private workstation mapping, and
   `git worktree list` run there lists the current folder.
3. **Worktree path and branch:** `git rev-parse --show-toplevel`, `git branch --show-current` (or
   detached HEAD SHA). The path must be the primary checkout, a `.worktrees\<task>` folder under it,
   or a registered external worktree under `<WORKTREE_ROOT>`. It must not be under `%TEMP%`,
   `%USERPROFILE%\Desktop` or any OneDrive folder.
4. **Upstream and tree state:** `git fetch`; upstream branch and ahead/behind against it;
   `origin/main` SHA; `git status --porcelain` (tracked and untracked); stash list.
5. **Agent scope:** which role this session plays (see
   `docs/project-continuity/agent-operating-model.md`) and the exact scope of the owner's latest
   approval. Infer nothing beyond it.
6. **Intended environment:** name it as one of: local/offline, CI, legacy live production, or
   destination dormant production. Any AWS action needs owner approval and a verified identity.
   - Never infer the environment from a nickname or account name (`-dev` is live production).
   - Never infer the AWS identity from the existence of a profile. Verify the caller identity at run
     time and compare it with the foundation registry before any AWS read or write.

---

## Related documents

| Document | Purpose |
|---|---|
| [guardrails.md](../project-continuity/guardrails.md) | Canonical governance policy |
| [agent-operating-model.md](../project-continuity/agent-operating-model.md) | Roles and handoff protocol |
| [current-state.md](../project-continuity/current-state.md) | Live state, blockers and gates |
| [december-11-delivery-checkpoint.md](../project-continuity/december-11-delivery-checkpoint.md) | Active task board and resume block |
