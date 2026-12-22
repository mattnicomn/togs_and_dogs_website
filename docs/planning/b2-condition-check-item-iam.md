# B2 IAM: `dynamodb:ConditionCheckItem` for visit Start (source only)

**Status:** source-only Draft proposal (2026-12-21). Nothing planned, applied or deployed. No AWS access
was used to prepare it. Terraform plan and apply are separate, owner-approved gates (below).

## Why

B2 (Draft PR #106, `common/visit_execution.start_visit_transaction`) starts a visit with ONE
`TransactWriteItems` call: an `Update` on the visit plus a `ConditionCheck` on the parent booking (it must
exist, have the same tenant tag and not be `CANCELLATION_REQUESTED`). DynamoDB authorizes each
operand separately: the `Update` needs `dynamodb:UpdateItem` (granted) and the `ConditionCheck` needs
`dynamodb:ConditionCheckItem`, which the shared Lambda policy does not grant. Without it every
visit Start fails with `AccessDeniedException` (fail closed: nothing is written). #112 and #116 do not use
`ConditionCheck`.

## Exact change (`modules/iam/main.tf`, `aws_iam_policy.dynamodb_access`)

The existing statement is unchanged. One statement is added:

```hcl
{
  Action   = ["dynamodb:ConditionCheckItem"]
  Effect   = "Allow"
  Resource = [var.data_table_arn]
}
```

- Data table ARN only (`var.data_table_arn`, wired from `module.data.table_arn` in `infra/prod/main.tf`).
  No `/index/*` resource: a `ConditionCheck` targets a table item by primary key, never an index.
- No other action, resource or principal changes.

## EnclosingOperation restriction: checked against AWS documentation

The earlier proposal added `Condition = { "ForAnyValue:StringEquals" = { "dynamodb:EnclosingOperation" =
["TransactWriteItems"] } }`. The official sources disagree:

| Source | What it says |
|---|---|
| DynamoDB Developer Guide, *Using IAM with DynamoDB transactions*, Example 2 ("Allow only transactional operations") — https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis-iam.html | Uses `dynamodb:ConditionCheckItem` together with `ForAnyValue:StringEquals` on `dynamodb:EnclosingOperation` = `TransactWriteItems`, `TransactGetItems`. |
| Service Authorization Reference, Amazon DynamoDB — https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazondynamodb.html | Lists for `ConditionCheckItem` only the condition keys `aws:ResourceTag/${TagKey}`, `dynamodb:Attributes`, `dynamodb:LeadingKeys`, `dynamodb:ReturnConsumedCapacity`, `dynamodb:ReturnValues`. `dynamodb:EnclosingOperation` is listed for other actions (for example `DeleteItem`, `GetItem`, PartiQL actions) but **not** for `ConditionCheckItem`. |

Assessment:
- `ConditionCheckItem` has **no standalone API**; a condition check exists only as a `ConditionCheck`
  operand inside `TransactWriteItems`. The restriction therefore removes no reachable capability.
- If the key is not present in the authorization context, a `ForAnyValue:` condition evaluates to false,
  the Allow does not apply and visit Start is denied. The reference table makes that a real risk that
  cannot be ruled out offline.

**This PR therefore omits the condition** (lowest-risk minimum grant). Keeping it instead is an owner
decision; if chosen, the targeted plan stage cannot prove it works, so acceptance must include a real
visit Start in the release acceptance (owner-gated production action).

## Shared execution role exposure

All 13 Lambdas in `infra/prod/main.tf` use the one role `module.iam.lambda_role_arn`
(`${name_prefix}-lambda-exec`): intake, admin, review, assign, job, google-auth, pet, cancellation,
device, ses-feedback, postmark-webhook, stripe-webhook, platform. Every one of them gains
`ConditionCheckItem` on the data table. Impact is small: it is a read-level check inside a transaction
the role can already issue (`TransactWriteItems`, `UpdateItem`, `GetItem` are already granted on the same
table), and it returns no item data. Splitting per-function roles is a separate, later hardening item.

## Gates (each separately approved)

1. **Source:** this Draft PR (review, CI, merge authorization).
2. **Plan:** a targeted plan `-target=module.iam.aws_iam_policy.dynamodb_access` in `infra/prod`, reviewed
   to show exactly one in-place policy document change (one added statement) and nothing else.
   Never an untargeted plan or apply (`W3C2_UNTARGETED_APPLY_ACTIVATES_W1=YES`).
3. **Apply:** the reviewed saved plan only, separately approved. Then targeted Lambda deploys of the B2
   functions under their own release approval.

## Rollback

- Updating `aws_iam_policy` creates a new default policy version; AWS keeps at most 5 versions per managed
  policy (the provider removes the oldest non-default version when the limit is reached).
- Before apply, record the **current** default version id and document at apply time (do not assume a
  version number).
- Rollback options, each owner-approved: revert this source change and run a targeted apply of the same
  resource, or set the recorded previous version as default. Removing the permission makes visit Start
  fail closed again (`AccessDeniedException`, nothing written); no data migration is involved.

## Migration reconciliation

The destination (dormant) production configuration lives in a separate local migration repository and does
not grant `ConditionCheckItem` either. It must be added during the cutover reconciliation against the
legacy production baseline. No change is made to the migration or foundation repositories here.
