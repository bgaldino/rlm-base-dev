# Usage Management Domain

The 23 objects of the Usage Management domain — entitlements, grants, metering,
rating policies, and consumption tracking — plus `RatingFrequencyPolicy`, which the
ERD files under Rate Management but which is configured alongside these, and
`BindingObjUsageRsrcPlcy`, which it files under Transaction Management.

Verify this list with `python3 "<skill_dir>/scripts/_shared/query_erd.py" domain Usage`, where `<skill_dir>` is the folder of this skill's `SKILL.md`.

## Core Design-Time Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `UsageResource` | Defines a usage resource (API calls, storage, data, etc.) | Code (unique), UsageDefinitionProductId (→ Product2), TokenResourceId (self-ref), UnitOfMeasureClassId — `UsageResourceBillingPolicyId` was **removed in 264**; bind the accumulation policy via `ProductUsageResourcePolicy.UsageAggregationPolicyId` instead |
| `ProductUsageResource` (PUR) | Binds a Product to a UsageResource | ProductId, UsageResourceId, TokenResourceId |
| `ProductUsageResourcePolicy` (PURP) | Policy config for a PUR | ProductUsageResourceId, RatingFrequencyPolicyId, UsageAggregationPolicyId, UsageCommitmentPolicyId, UsageOveragePolicyId — but see the commitment restriction below |
| `ProductUsageGrant` (PUG) | Entitlement grant for a product/resource | ProductUsageResourceId, ProductSellingModelId, RenewalPolicyId, RolloverPolicyId, UnitOfMeasureClassId, UnitOfMeasureId, UsageDefinitionProductId, `DrawdownOrder` (picklist `ExpiringFirst` / `GrantedFirst` / `GrantedLast`; in 264 the design-time home of drawdown order, which `TransactionUsageEntitlement` lost). The product and resource lookups, `ProductId` and **`UsageRsrcId`** (not `UsageResourceId`), are read-only (neither createable nor updateable), so a load cannot set them; the shipped plans bind each grant through `ProductUsageResourceId` |
| `UsageResourceBillingPolicy` | Billing policy for usage resources | Code |

> ⛔ **A commitment product's PURP may carry ONLY a `UsageCommitmentPolicy` — platform-enforced.**
> When the PURP's product has `UsageModelType` ∈ **Commit / CommitmentQuantity /
> CommitmentSpend**, setting *either* period field fails with
> `INVALID_INPUT: "This field must be empty when the product associated with the
> product usage resource is one of the commitment usage model types.:
> [RatingFrequencyPolicyId]"` — and the identical message for
> `[UsageAggregationPolicyId]`. Commit-only is the *only* legal shape; it is not a
> data-quality preference. Live-verified 2026-07-24. The offline invariant
> `check_commitment_purp_has_no_periods` in `tests/test_qb_multicurrency_data.py`
> guards this.

> ⛔ **Only an Anchor product's PURP may carry a `UsageOveragePolicy`.** Attaching one to
> a **Pack** product's PURP fails with *"We can't save the pack usage model type record.
> Change the product usage model type from Pack to another valid option and try again."*,
> and a **Commit** product's PURP is rejected as well (per the commitment restriction
> above). So overage chargeability is an anchor-level setting in practice, whatever the
> field-level schema allows. Live-verified on a fresh 264 org 2026-08-14 by attempting
> both inserts.
>
> Consequence worth knowing, and the reason this is subtle: `ProductUsageResourcePolicy`
> is scoped to a product-**and**-resource pair, yet only Anchors may hold the overage
> policy — so a Pack or Commit entitlement's *own* product has no overage row to find.
> **Keying strictly on the pair therefore resolves nothing for exactly the products the
> Anchor rule excludes**, which is not a safe default but a silent blanking: measured on a
> fresh 264 org, 6 of 14 entitlements resolved under pair-only keying versus 13 of 14 once
> a resource-level fallback was allowed.
>
> The safe resolution is **product-preferred, then unambiguous resource, then nothing**:
> take the exact product+resource row when it exists; otherwise accept the resource-level
> policy *only* if every row for that resource agrees; otherwise resolve to `null`. The
> ambiguity guard is what makes the fallback safe — resources are shared widely (6 of 7 in
> the bundled QB data; `Quantum Tokens` by six products), so a wrong-product reading needs
> **two Anchor products sharing one resource** with disagreeing policies. The bundled data
> does not currently contain that, nothing prevents it, and the misread would be silent,
> so the guard withholds instead of returning whichever row was read last. Implemented as
> `RLM_UsageUploaderController.OverageLookup`.
>
> Filter the association to `ProductUsageResource.Status = 'Active'`. `ProductUsageResourcePolicy`
> has **no status of its own**, so the parent is the only gate. The shipped plans no longer
> create Draft PUR copies on reload, but a copy made by hand, or left by an older load, can carry PURP children that overlap the Active row until
> `scripts/apex/activateRatingRecords.apex` step 2.5a, kept as a safety net, clears them. Reading one is not merely
> stale: a disagreeing Draft row trips the ambiguity guard above and blanks the Active answer.
>
> ⚠ **`Status = 'Active'` narrows to one *effective* row, not to one row.** A PUR carries
> `EffectiveStartDate` / `EffectiveEndDate`, and `activateRatingRecords.apex` **deliberately
> keeps** multiple Active rows per product+resource when their periods do not overlap (it
> treats a non-overlapping row as starting a new period rather than as a duplicate). A policy
> that legitimately changes over time therefore presents two Active rows with different
> `OverageChargeable` values, the ambiguity guard reads them as a conflict, and the answer
> comes back blank for every entitlement — including the one whose period is unambiguous.
> **Not currently reachable with the bundled data** (measured on a fresh 264 org: 25 Active
> PURs across 25 distinct product+resource pairs, so zero multi-row pairs and zero
> disagreement), which is why it fails safe today rather than visibly. Resolving it properly
> means matching the PUR's effective period against each `TransactionUsageEntitlement`'s
> `EffectiveStartDateTime` / `EffectiveEndDateTime` — **not** restricting to the current date,
> because `getGrantsForAsset` returns every entitlement for the asset and renders each row's
> own period, so a current-only filter would blank historical and future rows by design.

> ⚠ `UsageAggregationPolicy` is a **relationship name only** — there is no SObject by
> that name. The object behind `UsageAggregationPolicyId` is `UsageResourceBillingPolicy`.
> `Schema.UsageAggregationPolicy` does not compile.

## Policy Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `RatingFrequencyPolicy` | How often to rate usage | RatingPeriod, RatingDelayDuration, RatingDelayDurationUnit — `ProductId` and `UsageResourceId` were **removed in 264**; the policy no longer knows its product or resource, and binds through `ProductUsageResourcePolicy.RatingFrequencyPolicyId` (or `UsageResourcePolicy` at resource level) |
| `UsageCommitmentPolicy` | Commitment/minimum usage rules | Name |
| `UsageOveragePolicy` | Overage handling rules | Name |
| `UsageGrantRenewalPolicy` | Grant renewal rules | Code, IsRenewalAllowed, RenewalFrequency, RenewalFrequencyUnit |
| `UsageGrantRolloverPolicy` | Unused grant rollover rules | Code |
| `UsagePrdGrantBindingPolicy` | Binding policy for grants; the platform allows one row per product [Measured: 2026-12-24, 264, fresh Enterprise scratch] | Name, Product2Id, `GrantBindingType` (`Self` / `Target`), `GrantBindingTargetType` (`Product` / `Account` / `Contract` / `Custom`; empty for `Self`) |
| `UsageResourcePolicy` | Aggregate policy binding | UsageAggregationPolicyId, UsageCommitmentPolicyId, UsageOveragePolicyId |

## Runtime Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `UsageSummary` | Aggregated usage per resource | UsageResourceId, ParentUsageSummaryId (self-ref for hierarchy), AssetId, `GrantBindingTargetId`, `Status` |
| `TransactionJournal` | Individual usage event/transaction | UsageResourceId, `Status` (`Pending` until a summary absorbs it) |
| `UsageEntitlementBucket` | Entitlement balance tracking | BucketBalanceUomId, ParentId (→ `UsageEntitlementAccount` or another bucket; see [Entitlement bucket tree](#entitlement-bucket-tree)) |
| `UsageEntitlementEntry` | Individual entries against buckets | ParentEntitlementBucketId, TransactionUsageEntitlementId, TransactionalBucketId |
| `UsageEntitlementAccount` | The entitlement account of one grant binding target; balances are on its buckets. Help's "wallet" is not this record but a top bucket under it, one for each target and usage resource [Help: ind.qocal_grant_binding, ind.um_track_usage_with_unified_dashboard]. An unbound Anchor asset has its own [Measured: 2026-12-24, 264, fresh Enterprise scratch] | AccountId, `GrantBindingTargetId` |
| `TransactionUsageEntitlement` (TUE) | Entitlement context for transactions. **Transactional** — the platform writes it during order activation / assetization, and `ProductId` is `createable: false` | AssetId, `GrantBindingTargetId`, ProductId, UsageResourceId, OrderItemId, EntitlementUomId, UsageGrantRefreshPolicyId, UsageGrantRolloverPolicyId, EffectiveStartDateTime / EffectiveEndDateTime, `EntitlementProcessingStatus` (**no `Status` field** — values `PENDING` / `PROCESSED`). **TUE carries no commitment or overage policy lookup** — see the note below |
| `UsageBillingPeriodItem` | Usage billing period tracking | AssetId, `GrantBindingTargetId`, UsageEntitlementAccountId |
| `UsageRatableSummary` | Ratable usage summary | `GrantBindingTargetId`, AssetId (**empty** when the asset is bound to an account, contract or custom object), `TierQuantity`, `OverageQuantity` — see caveat below |
| `UsageCmtAssetRelatedObj` | **Commitment → anchor junction.** `AssetId` = the *commitment* asset, `RelatedObjectId` = the *anchor* asset. Without this row the commitment is inert. | AssetId, RelatedObjectId, EffectiveStartDateTime / EffectiveEndDateTime |
| `UsageRatableSumCmtAssetRt` | Ratable summary commitment | UsageRatableSummaryId, CommitmentAssetId, NetUnitRate |
| `BindingObjUsageRsrcPlcy` | The usage policies in force for one binding object and resource, written by the platform at order activation | BindingObjectId (the target, or the asset itself when unbound), UsageResourceId, RatingFrequencyPolicyId, UsageAggregationPolicyId, UsageOveragePolicyId, UsageCommitmentPolicyId, `DrawdownOrder`. On an Anchor product the commitment policy was empty [Measured: 2026-12-24, 264, fresh Enterprise scratch]. [Open: read this field on the row of an activated commitment product] |

### Grant binding: join on the target, not the asset

A grant feeds the wallet of its **binding target**: an account, a contract, a
`BindingObjectCustomExt` record or an asset. The sale names it in `BindingInstanceTargetId` on
`QuoteLineItem`, and `OrderItem`, `Asset` and `AssetStatePeriod` carry the same field (empty when
unbound). A quote line can also name another quote line, and an order item another order item. The
usage objects carry the result in `GrantBindingTargetId`, which is **never empty in the rows
measured**: it holds the target's id, or the asset's own id when the asset is unbound
[Measured: 2026-12-24, 264, fresh Enterprise scratch].

| Object | `AssetId` when bound to an account, contract or custom object |
|--------|---------------------------------------------------------------|
| `TransactionUsageEntitlement`, `UsageSummary`, `UsageBillingPeriodItem` | Set |
| `UsageRatableSummary` | **Empty**. The row belongs to the target; two assets on one account shared it [Measured: 2026-12-24, 264, fresh Enterprise scratch]. [Open: bind two assets to one contract, and two to one custom object, then rate both] |
| `UsageEntitlementAccount` | No such field |

So **join rated rows on `GrantBindingTargetId`**. A join on `AssetId` silently misses the
`UsageRatableSummary` rows of an asset bound to an account, contract or custom object
[Measured: 2026-12-24, 264, fresh Enterprise scratch]. [Open: bind an asset to another asset, rate
it, and read `AssetId` and `GrantBindingTargetId` on its rated rows]

`GrantBindingTargetId` is polymorphic, so collect the ids first and filter on them;
[a semi-join on a polymorphic lookup can match nothing](../../../troubleshooting/references/usage-and-billing-errors.md#a-soql-semi-join-silently-matches-nothing).

What can be a target, how a shared wallet rates and bills, and which rate rows a bound asset gets:
[`binding-targets.md`](../../../usage-consumption/references/binding-targets.md).

> ⚠ **`TransactionUsageEntitlement` has never carried `UsageCommitmentPolicyId` or
> `UsageOveragePolicyId` — on 262 *or* 264.** This table listed both until 2026-08-14; that was
> an authoring error, **not** a 264 removal, so do not "restore" them and do not describe them
> as removed in 264. Verified by describing TUE on a true 262 org and a fresh 264 org: **40
> fields → 36, exactly four removed** (`ChargeForOverage`, `DrawdownOrder`,
> `RatingFrequencyPolicyId`, `UsageAggregationPolicyId`), none added, and both policy lookups
> absent on **both** releases. The only policy lookups TUE has ever had are
> `UsageGrantRefreshPolicyId` and `UsageGrantRolloverPolicyId`.
>
> Commitment and overage bind at the **policy** objects instead —
> `ProductUsageResourcePolicy` and `UsageResourcePolicy` each carry all four
> (`RatingFrequencyPolicyId`, `UsageAggregationPolicyId`, `UsageCommitmentPolicyId`,
> `UsageOveragePolicyId`), which is why 264 re-sources overage chargeability from
> `UsageOveragePolicy.OverageChargeable` **via `ProductUsageResourcePolicy`**. That join is
> scoped to a *product-and-resource* pair, so code resolving an entitlement's overage should
> match the exact pair first and treat a resource-only match as authoritative **only when it
> is unambiguous** — resources are shared across products, so a resource with two disagreeing
> policy rows must resolve to nothing rather than to whichever row was read last.

> ⚠ **`UsageRatableSummary.OverageQuantity` mirrors `TierQuantity` on ordinary rows.**
> It means "charged beyond the *included allowance*", **not** "beyond the
> commitment". Do not read a non-zero `OverageQuantity` as commitment exhaustion.

## Unit of Measure Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `UnitOfMeasure` | Individual unit (Each, GB, Hour, etc.) | UnitCode (unique) |
| `UnitOfMeasureClass` | Groups related units (Data, Time, etc.) | Code (unique), BaseUnitOfMeasureId, DefaultUnitOfMeasureId |

## Key Relationships

```
UsageResource ← ProductUsageResource (UsageResourceId)
Product2 ← ProductUsageResource (ProductId)
ProductUsageResource ← ProductUsageResourcePolicy (ProductUsageResourceId)
ProductUsageResource ← ProductUsageGrant (ProductUsageResourceId)
UsageResource ← ProductUsageGrant (UsageRsrcId, read-only)
Product2 ← ProductUsageGrant (UsageDefinitionProductId)
ProductSellingModel ← ProductUsageGrant (ProductSellingModelId)
RatingFrequencyPolicy ← ProductUsageResourcePolicy (RatingFrequencyPolicyId)
UsageGrantRenewalPolicy ← ProductUsageGrant (RenewalPolicyId)
UsageGrantRolloverPolicy ← ProductUsageGrant (RolloverPolicyId)
UnitOfMeasureClass ← ProductUsageGrant (UnitOfMeasureClassId)
UnitOfMeasureClass ← UsageResource (UnitOfMeasureClassId)
UsageResource ← UsageResource (TokenResourceId, self-ref)
UsageResource ← TransactionJournal (UsageResourceId)
UsageResource ← UsageSummary (UsageResourceId)
UsageSummary ← UsageSummary (ParentUsageSummaryId, self-ref)
Product2 ← UsagePrdGrantBindingPolicy (Product2Id)
UsageEntitlementAccount ← UsageEntitlementBucket (ParentId, top buckets)
UsageEntitlementBucket ← UsageEntitlementBucket (ParentId, child buckets)
Account | Asset | Contract | BindingObjectCustomExt
    ← TransactionUsageEntitlement, UsageEntitlementAccount, UsageSummary,
      UsageRatableSummary, UsageBillingPeriodItem (GrantBindingTargetId)
    ← BindingObjUsageRsrcPlcy (BindingObjectId)
UsageResourceBillingPolicy ← ProductUsageResourcePolicy (UsageAggregationPolicyId)
    (through 262 also: UsageResourceBillingPolicy ← UsageResource
     (UsageResourceBillingPolicyId) — that field was removed in 264)
UnitOfMeasure ← UnitOfMeasureClass (BaseUnitOfMeasureId, DefaultUnitOfMeasureId)
```

## Runtime: Recording and Rating Usage

This section is the **object-level** reference. For the procedure — building assets,
recording, orchestrating, verifying, resetting — use
`skills/usage-consumption/SKILL.md`. Worked arithmetic:
`docs/guides/qb-consumption-demo-scenarios.md`. End-user runbook:
`docs/guides/usage-consumption-runbook.md`.

These rules came from **live verification**, not the doc snapshots: the dev guide
gives object/field shape, and Help says which grant is used first (the one that expires
first, by default: `ind.um_buckets_and_drawdowns`), but neither documents how a commitment
and a grant interact.

### Usage is always recorded against the ANCHOR

A commitment is a **rate modifier**, not a consumption target. Journals uploaded
against a commitment asset stay `Pending` forever and are never rated. Record usage
on the anchor asset; the commitment applies itself through the junction.

### Selling a commitment takes three steps

1. Sell the **anchor** asset.
2. Sell the **commitment** asset (a separate sale — it is its own product).
3. Link them with a `UsageCmtAssetRelatedObj` row
   (`AssetId` = commitment, `RelatedObjectId` = anchor).

Skipping step 3 leaves a commitment that exists, activates, and does nothing.

### Drawdown order and bases

Consumption settles **commitment first, then grant, then overage**:

| Consumer | Decrements by | Note |
|----------|---------------|------|
| commitment bucket | the **discounted** quantity | e.g. 27,777.78 raw × 0.90 = exactly 25,000 |
| anchor grant | the **raw** quantity | a grant is an included *allowance*, not a discount — what it absorbs is never discounted |
| overage | rated per `UsageCommitmentPolicy.CommitmentRate` | see below |

### `UsageCommitmentPolicy.CommitmentRate` decides overage pricing

| Value | Behaviour past the commitment boundary |
|-------|----------------------------------------|
| `Lowest Commitment Rate` | the commitment discount **survives** into overage |
| `Bounded Object Rate` | reverts to the **standard anchor rate** |

Both behave identically up to the boundary. This is a **design-time global switch —
no runtime object snapshots it**, so you cannot tell from runtime data which
behaviour applied; you must read the policy.

### ⛔ Three ways to silently get zeros

Each item below is a **mistake**, not an instruction. All three fail with **no
error** — the rated summary simply reads zero:

1. **Recording usage AFTER a run, by hand or daily, has closed that period.** A `UsageSummary` that
   has reached `RatableSummaryComplete` / `LiableSummaryComplete` **never reopens**,
   so journals arriving afterwards stay `Pending` forever.
   → *Record usage BEFORE orchestrating the period.*
2. **Orchestrating an account for the first time before consuming.** The first pass
   closes every period that ended more than about three days ago with whatever was recorded
   by then, which here is nothing, and each of those periods gets one attempt per account
   [Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
   One monthly period closed the same way: it ended on 26 December, took usage recorded after a
   run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30, 264,
   one Developer shape scratch org, one asset, the default period boundary].
   → *Consume first, then orchestrate.*
3. **Booking into the CURRENT period.** It stays open indefinitely, so the usage
   sits at `InProgress` with buckets untouched — which reads as "full discount, no
   drawdown" and is not a real result.
   → *Book into a period that ended more than three days ago.*

A fourth, less severe: one orchestration run starts the whole chain, but it returns long
**before the jobs are done**, and reading the result too early looks like zero. Wait for the jobs, and
start another run only if journals are still `Pending` when none is running.

The corresponding *rules* (stated positively, with worked arithmetic) are in
`docs/guides/qb-consumption-demo-scenarios.md`.

### ⛔ Two more silent-zero traps (established live 2026-07-26)

4. **A usage clear does NOT reopen a closed period.** `clearUsageData.apex` drains
   the summaries, but the period state on `UsageEntitlementAccount` / the buckets
   survives, and a closed period never reopens. Re-recording into the **same**
   period after a clear therefore reproduces trap 1 exactly: the journals strand
   (`"stranded behind a period that already closed"`), `UsageSummary` /
   `UsageRatableSummary` / `UsageBillingPeriodItem` all read 0, and
   `TransactionJournal` holds what you recorded.
   → *Re-testing one period needs a full account reset and an asset rebuild, not a
   usage clear. A clear only frees you to use a period that NO run, by hand or daily, has closed yet: the current
   one, or one still inside its wait. Neither can settle yet.*
5. **A commitment sold after the org was built can rate at the undiscounted anchor
   rate.** Selling a commitment creates its `AssetRateAdjustment` rows, and the
   commitment rate is looked up through the `Commitment_based_Rate_Adjustment`
   decision table. That table was missing from the `CreateAssetOrderEvent` refresh
   chain (`RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info`) —
   every sibling rate table on the same source objects was in it, so only the
   commitment lookup went stale. Fixed by adding it to the chain; it now refreshes
   on order activation, measured at ~6s after the rows are created. The flow ran as the
   activating user, and its refreshes ran when a non-admin activated an order [Measured:
   2026-11-18, 264, scratch, one org] (decision-tables skill, rule 1).
   → *On an org built BEFORE that fix, refresh by hand before recording usage, and
   confirm `DecisionTable.LastSyncDate` is later than the newest
   `AssetRateAdjustment.CreatedDate`.*

### Entitlement bucket tree

**NO bucket has a null `ParentId`**: the field is required
[Dev guide: sforce-api-objects-usageentitlementbucket]. A top bucket's `ParentId` is a
`UsageEntitlementAccount` (`1Gv` prefix), and any other bucket's is another bucket. No bucket
points at the binding target: `ParentId` allows only those two objects [Repo: docs/erds/erd-data.json].
The `UsageEntitlementAccount`'s `GrantBindingTargetId` names it. Load every bucket of the entitlement
account, not one asset's, then identify children by **set membership**, never by `ParentId == null`.

Activating an order created **two bucket levels**: under each `UsageEntitlementAccount` one top bucket
per usage resource, and a child bucket under it for each asset [Measured: 2026-12-24, 264, fresh
Enterprise scratch, an Anchor and a Pack]. Don't hardcode that depth: a third level can be inserted
[Repo: unpackaged/post_utils/classes/RLM_AccountUtilitiesTest.cls], so walk down until a level is empty.

A second `QB-DB` asset bound to the same **account** added only child buckets, one per resource, under
the top buckets already there [Measured: 2026-12-24, 264, fresh Enterprise scratch, and 2026-12-25, 264,
Developer scratch]. A `QB-DAT-THPT` Pack bound to that account added one child bucket, under the top
bucket of its one resource [Measured: 2026-12-24, 264, fresh Enterprise scratch]. Not run: two assets on
one contract or custom object, or a second asset with a resource the first one lacks.

### ⛔ The usage graph has CIRCULAR delete constraints

There is no valid fixed teardown order — `UsageSummary` ↔ `UsageRatableSummary` can
each hold the other, entries and journals hold summaries, and buckets self-nest. The
only correct algorithm is a **convergent loop**: attempt every object each round and
stop when a full round makes no progress. See `scripts/apex/clearUsageData.apex`
(org-wide) and `RLM_AccountUtilities.delAccountRelatedObjects` (per account).

## Activation Order

UnitOfMeasureClass, UsageResource, PUR and PUG load as Draft and are activated afterwards, in
dependency order. The
`prepare_rating` flow runs, in this order (the qb plans; with `q3` on too, it runs
`q3-rating` and `q3-rating-entitlements` after step 3, and `q3-rates` after step 4):

1. **`qb-rating`** (`insert_qb_rating_data`), pass 1 — `Upsert` the units, usage
   resources, policy records and ProductUsageResource (PUR). The objects that activation later sets
   Active (UnitOfMeasureClass, UsageResource, PUR) set `skipExistingRecords`: a missing row is
   inserted as Draft and an existing row is never touched.
2. **`qb-rating`**, pass 2 — `Update` UnitOfMeasureClass, UsageResource and PUR
   **without** `Status`, so field corrections land on existing rows. Pass 2 activates
   nothing.
3. **`qb-rating-entitlements`** (`insert_qb_rating_entitlements_data`) —
   ProductUsageResourcePolicy (PURP) and ProductUsageGrant (PUG): pass 1 `Upsert` +
   `skipExistingRecords` (a new PUG is inserted as Draft), pass 2 `Update` without `Status`.
4. **`qb-rates`** (`insert_qb_rates_data`) — rate cards; see `rates.md`.
5. **`activateRatingRecords.apex`** (`activate_rating_records`) — UnitOfMeasureClass →
   UsageResource → Token PURs → every other PUR → PUG. Token PURs must be Active before the
   usage PURs of the same product can activate, and every PUR before its grants. PURP has
   no `Status` of its own.
6. **`activate_rates`** — activates the Draft rate card entries; see `rates.md`.

## SFDMU Data Plans: `qb-rating` and `qb-rating-entitlements`

The usage design-time records load from two plans, `qb-rating` then
`qb-rating-entitlements`. Upstream: `qb-pcm` (Product2, UnitOfMeasure,
UnitOfMeasureClass). Neither plan uses `Insert` + `deleteOldData` or a `deleteQuery`;
nothing is deleted.

| Plan | Loads | Match key | Passes |
|------|-------|-----------|--------|
| `qb-rating` | 12 objects: UnitOfMeasure, UnitOfMeasureClass, UsageResourceBillingPolicy, UsageResource, Product2 (`Update` only), UsageGrantRenewalPolicy, UsageGrantRolloverPolicy, UsageOveragePolicy, UsageCommitmentPolicy, PUR, UsagePrdGrantBindingPolicy, RatingFrequencyPolicy | PUR: `Product.StockKeepingUnit;UsageResource.Code` (a relationship-traversal key, which matches on the 5.6.4+ floor) | 1: `Upsert`, with `skipExistingRecords` on UnitOfMeasureClass, UsageResource and PUR. 2: `Update` without `Status` |
| `qb-rating-entitlements` | PURP and PUG; the policy, unit and product objects and PUR are `Readonly` | `ProductUsageResourceId` for both, resolved on the target org at load time | 1: `Upsert` + `skipExistingRecords`. 2: `Update` without `Status` |

**Why PURP and PUG are a separate plan.** SFDMU 5.8.0 cannot `Upsert` a child keyed on
its parent's composite traversal key: the target query drops the `ProductUsageResource.`
prefix ("Didn't understand relationship 'Product'", upstream issue #1218). So both
children key on the direct lookup `ProductUsageResourceId` (at most one PURP and one PUG
per PUR in this dataset). The tracked CSVs carry no Ids, only the parent's portable key
(`ProductUsageResource.Product.StockKeepingUnit` + `ProductUsageResource.UsageResource.Code`);
`LoadSFDMUData` reads `parent_id_lookups.json`, queries the target org's PURs, and writes
the Ids into a temp copy of the plan before SFDMU runs. A key that matches no PUR fails the
load; when several match, the Active one wins, then Draft, and only a remaining tie fails. Details: `datasets/sfdmu/qb/en-US/qb-rating-entitlements/README.md`.

**Reloading a built org changes nothing** (live-verified 2026-10-30): the 25 PUR and 12 PUG
stay Active, the 23 PURP and 12 PUG report "Same data", and nothing is deleted or demoted. A corrected
non-`Status` value in a CSV lands through pass 2. Two limits:

- The platform rejects some changes on Active records, and the load then **fails** with
  its message rather than skipping the row — for example `ProductUsageResource.EffectiveEndDate`
  while the PUR's grant is Active, or `UsageResource` fields tied to active rate card
  entries or grants. The list is in `datasets/sfdmu/qb/en-US/qb-rating/README.md`.
- Changing a match key (a SKU or Code), or moving a grant or policy to a different PUR,
  adds a new record and leaves the old one, because nothing is deleted. Remove the old
  record by hand.

The pattern behind both plans is in [`skills/sfdmu-data-plans/references/reload-and-status-objects.md`](../../../sfdmu-data-plans/references/reload-and-status-objects.md#reload-safe-status-objects-and-child-lookups-qb-rating-pattern) →
*Reload-Safe Status Objects and Child Lookups (qb-rating pattern)*.

## Tooling

These work on an org and belong to the `usage-consumption` skill, which says when and how to run each. Read it first.

| Tool | Purpose |
|------|---------|
| `python "<skill_dir>/../../skills/usage-consumption/scripts/qb_usage.py" audit \| report \| orchestrate` | Inspect usage config, report rated results, drive orchestration passes |
| `scripts/apex/consumeUsageProfile.apex` | Record the declared QB monthly profile against every anchor (`MULTIPLIER`, `USAGE_DATE`, `ONLY_ACCOUNTS`) |
| `scripts/apex/validateRatedUsage.apex` | Assert `amount = qty × rate` and commitment-drains-before-grant |
| `scripts/apex/clearUsageData.apex` | Convergent org-wide usage teardown |
| `cci task run validate_multicurrency_rates` | Design-time + runtime multicurrency rating checks (offline equivalent: `python "<skill_dir>/../../tests/test_qb_multicurrency_data.py"`) |
