# Usage Consumption - Operating, Resetting and Reading Usage

Day-2 facts for people running a metered build: who may reset an account, what blocks a delete,
what the usage dashboard shows, and what is still unconfirmed. Build steps are in
[building-usage-assets.md](building-usage-assets.md); checks are in [verification.md](verification.md).
Tag meaning: Measured is a run on an org; Help is a captured article; Platform behaviour, traced is read
from platform source; Open is unconfirmed.

## Who may reset an account

The in-org reset (`RLM_AccountUtilities`, the Reset Account quick action) is for administrators
and demos, POCs and testing. A user without Modify All Data and View All Data is refused before
anything is read, with a message that nothing was changed [Repo: unpackaged/post_utils/classes/RLM_AccountUtilities.cls].
An admin lacking Customize Application completes the reset, but the decision-table refresh that
follows is not queued for that user [Measured: 2026-11-26, 264, scratch, one org]. Run the
freshness check afterwards (decision-tables skill).
The sales-rep persona does not carry `RLM_UtilitiesPermset` [Repo: cumulusci.yml]; the permission set is assigned to the running admin [Repo: unpackaged/post_utils/README.md].

## What blocks a delete

Each of these refuses the delete until the blocker is removed first:
- A `TransactionUsageEntitlement` whose order line is on another account's order blocks deleting
  that line and order [Measured: 2026-11-26, 264, scratch, one org].
- A `BindingObjectRateCardEntry` whose `SourceAssetId` is an asset blocks that asset's delete, even
  when the entry is bound to a contract that is kept [Measured: 2026-11-26, 264, scratch, one org].
- A `RecordAlert` on a `TransactionJournal` blocks the journal's delete; delete the alerts first
  [Measured: 2026-11-26, 264, scratch, one org].
- `UsageCmtAssetRelatedObj`, the commitment junction, blocks only the anchor asset's delete.
  Deleting the commitment asset succeeds and takes the junction with it [Measured: 2026-11-26, 264,
  scratch, one org].

Also:
- `UsageRatableSumCmtAssetRt` is deleted with its `UsageRatableSummary` [Measured: 2026-11-26, 264,
  scratch, one org].
- `BillingPeriodItem.RelatedUsageBillPeriodItemId` was judged non-blocking from the describe only
  [Open: not measured; no billing period item could be inserted].
- `UsageEntitlementEntry` deletion was not measured; an insert raised an internal platform error
  [Open: not measured].
- A junction is accepted only on commitment products the org has already set up; a junction on
  assets with no product raises an internal error [Measured: 2026-11-26, 264, scratch, one org].
- A delete list that holds the same Id twice fails both rows with "Duplicate id in list"
  [Measured: 2026-11-26, 264, scratch, one org].

## Reading usage in the UI

The Unified Usage Dashboard has Usage Details, Grants, Policies, Rates, Wallet, Related and Wallet
Statement tabs, and it is where wallet balances, overages and the winning rate are checked after
assetization and entitlement [Help: ind.um_track_usage_with_unified_dashboard]. Where the
dashboard is placed on a record page, and the overage field behind its display (reported as
`UsageSummary.OverageUnits` per contract), are [Open: placement not measured; field name from a
customer report, not confirmed]. The Consumption Traceabilities and Get Usage Details APIs are
the read route for per-asset detail [Open: Get Usage Details shape not verified here].

**Consumption Traceabilities.** `POST /revenue/usage-management/consumption/actions/trace` with
`liableSummaryIds` returns, per commitment source, `consumptionUnit`, `commitRate`, `targetRate`
and the commitment-rate row id; covered rows carry `netUnitRate` 0 and `overageAmt` 0
[Measured: 2026-12-16, 264 (USA1016), ent-r1 harness build].

**Zero-overage summaries skip rating.** A summary whose usage is fully covered by a commitment
or grant is completed without rating: overage 0, `NetUnitRate` 0, `TotalAmount` 0, `RatingComplete`
[Measured: 2026-12-16, 264 (USA1016), ent-r1 harness build]. No value is stored for covered usage.
To derive it, read covered quantity from the traceabilities response or from the
`UsageEntitlementEntry` debits on the commitment bucket (linked by `UsageSummaryId`) and multiply by
the rate the commitment implies (for a token commitment, the anchor's token-to-currency rate). In the
measured setup the same rate times overage reproduced the engine's overage amount [Measured: same tag];
a Bounded Object Rate policy bills overage at the rate on the object bound to the line item
[Help: `ind.um_create_usage_commitment_policy`], which can differ, so reconcile against the rated
overage amount, not the commitment rate. Commitments on
a binding rate create no commitment-rate rows, so read the rate from the commitment asset
[Open: not measured].

## Reading Transaction Journals without View All

A non-admin sees `TransactionJournal` rows only with View All Records on the object, or through an
explicit `AccountShare` row on the journal's `AccountId` (Account default Private or
Public Read Only) [Platform behaviour, traced]. With Account default Public Read/Write the org has no `AccountShare` rows, so
the share path grants nothing (a manual share insert was refused) and an account owner sees no journals; View All raised a test user
from 0 to every journal [Measured: 2026-12-16, 264 (USA1016), ent-r1 harness build]. Journals
without an `AccountId` (accounting journals) are reachable only with View All. Billing finance
users get View All through the Accounts Receivable Admin set (documented). [Open: the positive
share-row case under a Private default.]

## Who may summarize usage

- The org needs Data Pipelines on. Without it the org refuses the usage summary jobs, even when the user has the permissions below:
  [the error and its fix](../../troubleshooting/references/usage-and-billing-errors.md#the-usage-summary-job-fails-with-user_error_access_missing).
  [Measured: 2026-12-25, 264, Badger brand scratch org]
- Summarization runs on Data Processing Engine: the **running user** needs Usage Management Run
  Time User and Data Pipelines Base User (for a non-admin, assign it directly, not inside a permission set group).
  The build's admin user held it only through groups, and the usage summary jobs completed
  [Measured: 2026-12-25, 264, Badger brand scratch org].
  A scheduled run executes as the user the schedule is owned by, not necessarily the Process
  Automation User.
- Starting the on-demand DPE as a non-admin was refused even with Data Pipelines Base User held; it
  also needs Modify All Data and Customize Application.
- The Generate Usage Summary flow's `CreateEmptySummaries` step faulted for a non-admin until Batch
  Management User was added; the doc's permission note omits it.
[Measured: 2026-12-16, 264 (USA1016), ent-r1 harness build]

## Units and late usage

Summarization, grants and rating do **not** convert units: the conversion factor on a unit of
measure is stored but not applied. Usage recorded in a non-default unit of the class is processed with
its journal keeping the unit, then summarized and rated as if it were in the default unit (10000 MB
against a GB grant gave an overage of 10000 gigabyte, silently relabeled) [Measured: 2026-12-16,
264 (USA1016), ent-r1 harness build]. Record journals in the usage resource's default unit, or
model each source unit as its own usage resource. A token two-entry rate chain multiplies quantity
but is not unit handling. One Help page may still claim conversion; trust the measurement.
How late usage for a period that is already billed
is rated and billed is [Open: not measured; rate on a disposable account before promising a
credit or a rebill].

## Grants on amendment

Quantity change and early cancellation recalculate grants
[Help: ind.qocal_amending_rates_and_grants_on_usage_based_products]. The bill-day gate on proration, any admin
policy for it, and whether pack grants are prorated are [Open: not in the 264 snapshot; measure on a build].
Per-line grant overrides on a quote go through the quote line usage resource grant record
(`QuotLineItmUseRsrcGrant`), which supports update and upsert and carries `ValidityPeriodTerm` and
`ValidityPeriodUnit` [Dev guide: sforce-api-objects-quotlineitmusersrcgrant]. The validity period term and
unit are set on the product usage grant [Help: ind.um_define_a_product_usage_grant]; the quote line grant
starts from them [inferred]. The line editor's usage resource side panel passes "edit not allowed" for
validity term, validity unit and rollover policy, so only the grant quantity follows the grant's negotiable
flag [Platform behaviour, traced]. [Open: edit the validity on the quote line grant record, reopen the line
editor, and check whether the panel shows the new validity or the product default; reprice and check the edit
survives; then place the order and read the order item grant.]
