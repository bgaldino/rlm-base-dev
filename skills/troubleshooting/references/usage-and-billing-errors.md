# Usage, Billing and Tax Errors

Moved from `SKILL.md`; text unchanged. Runtime usage and consumption failures and billing/tax failures (steps 12-13). Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

## Usage & Consumption Errors

Procedure and rules: `skills/usage-consumption/SKILL.md`. Object reference:
`skills/revenue-cloud-data-model/references/domains/usage.md`. Worked arithmetic:
`docs/guides/qb-consumption-demo-scenarios.md`.

### Rated usage reads ZERO and nothing reported an error

The most common usage failure — and it is **silent**. Three causes, all ordering:

1. **Usage was recorded after a run, by hand or daily, had closed the period.** A `UsageSummary` at
   `RatableSummaryComplete` / `LiableSummaryComplete` **never reopens**; journals
   arriving later stay `Pending` forever.
2. **An orchestration pass, the daily run included, closes every period that ended more than
   about three days ago, EMPTY if nothing was recorded yet** [Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
   One monthly period closed the same way: it ended on 26 December, took usage recorded after a
   run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30, 264,
   one Developer shape scratch org, one asset, the default period boundary].
3. **Usage was booked into the CURRENT period.** It stays `InProgress` with buckets
   untouched — which looks like "full discount, no drawdown".

**Fix:** record usage into a **PAST** period that ended more than three days ago,
*before* orchestrating it. One
run starts the whole chain, but it returns long before the jobs are done: **wait for the jobs**, and start
another run only if journals are still `Pending` when none is running. `qb_usage.py orchestrate` waits for them.

```bash
python skills/usage-consumption/scripts/qb_usage.py audit --target-org <sf_alias_or_username>          # what config/entitlements exist
python skills/usage-consumption/scripts/qb_usage.py orchestrate --target-org <sf_alias_or_username>    # start it and wait for its jobs
python skills/usage-consumption/scripts/qb_usage.py report --target-org <sf_alias_or_username>         # what actually rated
```

`qb_usage.py` assumes an org this repository built with the qb sample data and the optional tools bundle (`unpackaged/post_utils`): `orchestrate` calls that bundle's Apex class `RLM_UsageOrchestrationController`, which starts the flow `RLM_OrchestrateUsageManagement`, and `audit` and `report` read a fixed list of qb sample SKUs [Repo: skills/usage-consumption/scripts/qb_usage.py].

### The usage summary job fails with `USER_ERROR_ACCESS_MISSING`

`BatchJob.ErrorDescription`: "either the ... user who started the run isn't assigned the required permission
set or Data Pipelines isn't enabled". The journals stay `Pending`.

**Cause seen:** Data Pipelines was off (`sonicEnabled` in the Analytics settings), with the user's permissions in place.
Builds now turn it on with the `analytics` flag; an org built earlier without the QuantumBit brand does not have it.

**Fix:** `cci task run deploy_post_analytics_settings --org <cci_alias>`, then orchestrate again. The usage recorded
before was then rated [Measured: 2026-12-25, 264, Badger brand scratch org, built with `analytics` on]. On an org built with
`analytics` off the setting itself may be refused: an earlier build was. [Open: deploy it on such an org]

### Journals stay `Pending` on a commitment asset

**Cause:** usage was uploaded against the **commitment** asset. A commitment is a
rate modifier, not a consumption target.

**Fix:** record against the **anchor** asset. If the commitment is being ignored
entirely, check that a `UsageCmtAssetRelatedObj` row links them (`AssetId` =
commitment, `RelatedObjectId` = anchor) — without it the commitment is inert.

### `INVALID_INPUT: "This field must be empty when the product ... commitment usage model types"`

**Cause:** a `ProductUsageResourcePolicy` on a **Commit / CommitmentQuantity /
CommitmentSpend** product carries `RatingFrequencyPolicyId` or
`UsageAggregationPolicyId`.

**Fix:** commitment PURPs may carry **only** `UsageCommitmentPolicyId`. This is
platform-enforced, not a preference.

### A delete of usage records fails no matter what order you try

**Cause:** the usage graph has **circular** delete constraints — there is no valid
fixed order.

**Fix:** use a **convergent loop** (attempt every object each round, stop when a
round makes no progress) — `scripts/apex/clearUsageData.apex` org-wide, or
`RLM_AccountUtilities` per account.

⚠ **A savepoint hides your progress.** If the teardown runs inside a savepoint and
rolls back on failure, every successful delete is undone and only the
first-surfacing blocker is ever visible — you will "fix" it five times and see a
different error each run.

### A SOQL semi-join silently matches nothing

**Cause:** the filtered field is **polymorphic** (e.g. `BindingObjectId`, which can
point at Account / Asset / Contract / BindingObjectCustomExt). A semi-join against a
polymorphic lookup can fail to resolve — it matches nothing **and reports success**. Not every such lookup does:
`AssetActionSource.ReferenceEntityItemId IN (SELECT Id FROM OrderItem ...)` returned its rows [Measured: 2026-12-27, 264, default scratch build]. Test yours on a record you know.

**Fix:** materialise the ids into a `Set<Id>` and bind that:

```apex
// BROKEN — silently matches nothing
[SELECT Id FROM X WHERE BindingObjectId IN (SELECT Id FROM Asset WHERE ...)]
// WORKS
Set<Id> assetIds = new Map<Id, Asset>([SELECT Id FROM Asset WHERE ...]).keySet();
[SELECT Id FROM X WHERE BindingObjectId IN :assetIds]
```

### Async rating/entitlement batch failed — find out why

Batch failures do not surface in the flow result. Query the forensic objects:

```bash
# Per-record failures inside a batch job part. NOTE the field names:
# ErrorDescription (not ErrorMessage) and Record (not RecordId).
sf data query -q "SELECT Id, ErrorDescription, Record, RecordName, Status FROM BatchJobPartFailedRecord ORDER BY CreatedDate DESC LIMIT 20" --target-org <alias>

# Entitlements that never finished processing.
# TransactionUsageEntitlement has NO Status field — EntitlementProcessingStatus
# is the only status, and its values are PENDING / PROCESSED.
sf data query -q "SELECT Id, Name, UsageModelType, EntitlementProcessingStatus FROM TransactionUsageEntitlement WHERE EntitlementProcessingStatus = 'PENDING'" --target-org <alias>
```

⚠ Entitlements for `CommitmentQuantity` / `CommitmentSpend` products **always stay
`PENDING`**. This is platform scope, not a data defect or a bug to wait out: Help's Usage
Management Limits says Consumption Management doesn't process monetary or quantity
commitment products ([264 snapshot](../../../docs/salesforce/264/help/articles/ind.um_usage_management_limits.htm.md)).
`QB-QTY-CMT` and `QB-MTY-CMT` stay `PENDING` while `Anchor` and `Commit` assets reach
`PROCESSED` (on 264: both read as `PENDING` on 2026-08-14, `QB-QTY-CMT` again on 2026-12-07). Use a token `Commit` model type
(e.g. `QB-CMT-TKN-FLAT`) instead; it processes correctly.

---

## Billing & Tax Errors

### Active billing records can't be deleted

**Cause:** Platform constraint — Active `BillingTreatment` and
`BillingTreatmentItem` records can never be deleted.

**Fix:** `deleteDraftBillingRecords.apex` only deletes Draft records. Active
billing records must be deactivated before deletion (if the platform allows),
or the org must be recreated.

### Account Reset keeps posted invoices, debit memos or payments

**Cause:** Delete Billing deletes invoices that are not Draft or Canceled only
for a user with **Delete Invoice and Invoice Lines** (`BillingInvoiceSuperUser`,
from `RLM_DeleteInvoices` in the `RLM_RCB` group). Payments are never deleted:
Salesforce refuses to delete a processed payment. Posted and void debit memos
are never deleted either: Salesforce refuses to delete them, even with that
permission, and a posted one can be voided but not canceled.

**Fix:** The reset's result screen lists what it kept and why. For invoices,
assign `RLM_DeleteInvoices` to the user running the reset and run it again;
invoices that are still processing need another run once they finish. Kept
payments and posted or void debit memos are expected, not a failure.

### BillingTreatment missing BillingPolicyId

**Cause:** The billing data was loaded into an org whose billing policies were
already Active, with a `qb-billing` plan older than its fourth pass. That
plan looked only at Draft policies, left the new treatments without one, cleared the
policy of Draft treatments that had one, and still succeeded. A policy that is missing from the org has the same effect.

**Fix:** List the treatments without a policy (the task fails and names them):
```bash
cci task run validate_billing_structure --org beta
```
- **Draft treatments:** run `insert_billing_data` again (`insert_mfg_billing_data` in an org with only the manufacturing data), then
  `activate_ledger_rule_filters` (the load sets the filtered ledger rules Inactive).
- **Active treatments, and any the data plans do not create, whatever their status:** a load does not change them. Set `BillingPolicyId` by hand;
  the platform accepts it on an Active treatment (264, 2026-12-25).

Then run the validation again: it passes when none is left. If it stopped `prepare_billing`
(step 9), its later steps have not run, and the load has set the filtered ledger rules
Inactive: resume a full build with the build harness, or run the flow again if you ran it alone.

