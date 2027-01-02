# qb-rating Data Plan

SFDMU data plan for QuantumBit (QB) usage rating design-time configuration. Creates all objects required for usage-based rating on QB products: usage resources, units, policies, and the product-to-resource associations (ProductUsageResource). The policies and grants on each association (ProductUsageResourcePolicy, ProductUsageGrant) load from the sibling plan [`qb-rating-entitlements`](../qb-rating-entitlements/), which runs next. Activation is done by `activateRatingRecords.apex`.

> **SFDMU 5.6.4+ floor.** Nothing in this plan uses `Insert` + `deleteOldData` or a `deleteQuery`. Every object is `Upsert` (or `Update`/`Readonly`); objects with a `Status` (UnitOfMeasureClass, UsageResource, ProductUsageResource) also set `skipExistingRecords: true` in pass 1, so a reload never touches an existing row (see [Idempotency](#idempotency)). ProductUsageResource matches on its relationship-traversal key (`Product.StockKeepingUnit;UsageResource.Code`), which works on the 5.6.4+ floor. ProductUsageResourcePolicy and ProductUsageGrant moved to `qb-rating-entitlements` because SFDMU 5.8.0 cannot Upsert a child keyed on the parent's composite traversal key (upstream issue #1218: the child target query drops the `ProductUsageResource.` prefix, "Didn't understand relationship 'Product'"); that plan matches them on `ProductUsageResourceId`, which `LoadSFDMUData` resolves on the target org before SFDMU runs (todo 298).

## CCI Integration

### Flow: `prepare_rating`

This plan is executed as **step 1** of the `prepare_rating` flow (when `rating=true`, `qb=true`, and `refresh=false`). `qb-rating-entitlements` runs as step 2. There is no rating or rates cleanup step: the rating, entitlements and rates plans match existing rows and delete nothing, so a full flow run reloads in place (`delete_qb_rating_data` and `delete_qb_rates_data` remain as manual tasks for a full teardown).

| Step | Task                                  | Description                                        |
|------|---------------------------------------|----------------------------------------------------|
| 1    | `insert_qb_rating_data`               | Runs this SFDMU plan (2 passes)                    |
| 2    | `insert_qb_rating_entitlements_data`  | Runs the `qb-rating-entitlements` plan (PURP + PUG, 2 passes) |
| 5    | `insert_qb_rates_data`                | Runs the qb-rates plan (2 passes, nothing deleted) |
| 7    | `activate_rating_records`             | `refresh` off: runs `activateRatingRecords.apex` with `param1: strict` |
| 8    | `activate_rating_records`             | `refresh` on: the same without `strict`            |
| 9    | `activate_rates`                      | Activates Draft RateCardEntry records via the REST Composite API |

Steps 3, 4 and 6 load the matching q3 plans on top (they run only when `qb` and `q3` are both on). Steps 7 and 9 (8 and 9 on a refresh) activate the records of both.

### Task Definition

```yaml
insert_qb_rating_data:
  class_path: tasks.rlm_sfdmu.LoadSFDMUData
  options:
    pathtoexportjson: "datasets/sfdmu/qb/en-US/qb-rating"
```

```yaml
insert_qb_rating_entitlements_data:
  class_path: tasks.rlm_sfdmu.LoadSFDMUData
  options:
    pathtoexportjson: "datasets/sfdmu/qb/en-US/qb-rating-entitlements"
```

`insert_qb_rating_entitlements_data` resolves each parent ProductUsageResource Id on the target org (from `parent_id_lookups.json`) into a temp copy of the plan before SFDMU runs; the tracked CSVs keep only the portable SKU + resource-code columns.

`Product2.csv` also lists the five resource-definition products that `UsageResource` points at (and that the `ProductUsageGrant` rows in `qb-rating-entitlements` reference as `UsageDefinitionProduct`: QB-CPU-BLNG, QB-DATA-STORAGE-BLNG, QB-DATA-THPT-BLNG, QB-TOKEN-DEF, RES-USD-DEF), with their real
names. Without them SFDMU adds those lookup targets to the Product2 Update set with no `Name`, and the platform
rejects each one ("Required fields are missing: [Name]"). They're unchanged from qb-pcm.

## Data Plan Overview

The plan uses **2 SFDMU object sets** (Pass 1 + Pass 2), followed by the `qb-rating-entitlements` plan and then **Apex activation**:

```
Pass 1 (SFDMU)                    Pass 2 (SFDMU)              qb-rating-entitlements   Apex Activation
───────────────────────────────   ─────────────────────────   ──────────────────────   ─────────────────────────
Upsert everything; Status objects Update UoMClass, UsageResource,  PURP + PUG (Upsert,    activateRatingRecords.apex
use skipExistingRecords           PUR without Status             skip existing)           (all activation)
```

**PUR idempotency (Upsert + skipExistingRecords):** ProductUsageResource is `Upsert` on `Product.StockKeepingUnit;UsageResource.Code` with `skipExistingRecords: true`. Pass 1 inserts missing PURs as Draft and never touches an existing one, so a reload neither deletes anything nor sends `Status` to an Active record (the platform rejects Active -> Draft on PUR). Pass 2 then updates the other fields of existing PURs (without `Status`, and without `TokenResource`, which `activateRatingRecords.apex` manages). The plan uses no `Insert` + `deleteOldData` and no `deleteQuery`. Before the 5.6.4 floor, SFDMU v5 could not match records by relationship-traversal externalId and inserted duplicates on re-run; that is fixed on the floor.

**PURP and PUG** moved to the sibling plan `qb-rating-entitlements` (task `insert_qb_rating_entitlements_data`, `prepare_rating` step 2) because SFDMU 5.8.0 cannot Upsert a child keyed on the parent's composite traversal key (upstream issue #1218). That plan keys both on `ProductUsageResourceId`; `LoadSFDMUData` resolves it on the target org from the portable key columns (`ProductUsageResource.Product.StockKeepingUnit` + `ProductUsageResource.UsageResource.Code`) into a temp copy of the plan before SFDMU runs. Their CSVs live in that plan's directory.

### Pass 1 — Upsert; insert missing rows as Draft

New rows are created in `Draft` status. SFDMU resolves lookups across objects using composite external IDs.

| # | Object                       | Operation | External ID                                          | Records |
|---|------------------------------|-----------|------------------------------------------------------|---------|
| 1 | UnitOfMeasure                | Upsert    | `UnitCode`                                           | 18      |
| 2 | UnitOfMeasureClass           | Upsert¹   | `Code`                                               | 5       |
| 3 | UsageResourceBillingPolicy   | Upsert    | `Code`                                               | 5       |
| 4 | UsageResource                | Upsert¹   | `Code`                                               | 7       |
| 5 | Product2                     | Update    | `StockKeepingUnit`                                   | 15      |
| 6 | UsageGrantRenewalPolicy      | Upsert    | `Code`                                               | 1       |
| 7 | UsageGrantRolloverPolicy     | Upsert    | `Code`                                               | 1       |
| 8 | UsageOveragePolicy           | Upsert    | `Name`                                               | 2       |
| 9 | UsageCommitmentPolicy        | Upsert    | `Name`                                               | 2       |
| 10| ProductUsageResource         | Upsert¹   | `Product.StockKeepingUnit;UsageResource.Code`        | 25      |
| 11| UsagePrdGrantBindingPolicy   | Upsert    | `Name;Product2.StockKeepingUnit`                     | 4       |
| 12| RatingFrequencyPolicy        | Upsert    | `RatingPeriod`                                       | 2       |

¹ `skipExistingRecords: true`: missing rows are inserted as Draft and existing rows are never touched, so a reload never sends `Status=Draft` to an Active row. Corrections to the other fields land through pass 2. ProductUsageResourcePolicy and ProductUsageGrant are loaded by `qb-rating-entitlements` (see above).

**Currency units feed multicurrency rating (2026-07-24):** `UnitOfMeasure` carries **7 `CURRENCY`-class units** — `USD`, `GBP`, `EUR`, `AUD`, `CAD`, `CHF`, `JPY`. These are what denominate a rate: no rate object has a `CurrencyIsoCode`, so a `RateCardEntry` expresses its currency through its `RateUnitOfMeasure`, and a non-USD quote cannot rate without the matching unit here. Add a currency unit **before** expanding `qb-rates` — `scripts/expand_currency_rates_data.py` refuses to run if one is missing. `JPY` is the only unit with `RoundingMethod=Nearest` / `Scale=1` (whole-yen amounts); the other six are plain 2-decimal units. Note the units' own `CurrencyIsoCode` is `USD` throughout — that field is not the mechanism, `UnitCode` is. See the qb-rates README for the expansion rules.

**Reload behaviour (live-verified 2026-10-30 on a built org and a fresh org):** a reload of a built org deletes nothing, inserts nothing, never sends `Status`, and leaves all 25 PUR, 23 PURP and 12 PUG Active and unchanged. The earlier Draft-duplicate cycle and the `activateRatingRecords.apex` step 2.5 cleanup no longer happen on reload (step 2.5 stays as a safety net). Corrections to non-Status fields of existing rows land through pass 2 (verified: `UnitOfMeasureClass.Description`, `UsageResource.Description`, `ProductUsageGrant.Quantity`).

The platform rejects some changes on Active records, and the load then **fails** (it does not skip silently):

- `ProductUsageResource.IsOptional = true` is rejected unless the product is Token / Monetary Commitment usage model.
- Changing `ProductUsageResource.EffectiveEndDate` is rejected while its grant is Active ("Select a date and time later than the specified effective end date ... when the Product Usage Grant ... is active").
- `UsageResource` fields tied to active Rate Card Entries or grants are locked.

Changing a match key (SKU or Code) adds a new record and leaves the old one (nothing is deleted). `Status` is never changed by the plan.

**Pack add-on products (2026-07-24):** `QB-TOKENS-PACK` (QuantumBit Tokens Pack) and `QB-DAT-THPT` (Additional Data Throughput) are `UsageModelType=Pack` add-ons that top up an anchor product's usage bucket. Each carries a `ProductUsageResource` and a `ProductUsageGrant` (**5,000 tokens; 100 GB**), and QB-DAT-THPT also has a Base Rate Card entry (in `qb-rates`). QB-DAT-THPT's `UsageDefinitionProduct` is the dedicated `QB-DATA-THPT-BLNG` throughput definition (matching `UR-DATAXFR`), so throughput usage draws down the correct bucket.

> ⛔ **A Pack product cannot have a `ProductUsageResourcePolicy` — platform-enforced.** Inserting one fails with `INVALID_INPUT: "We can't save the pack usage model type record. Change the product usage model type from Pack to another valid option and try again."` (live-verified 2026-07-24 on a fresh build; the two Pack PURP rows this plan previously carried were silently dropped on every load, leaving PURP at 19/21). **The policy belongs on the non-Pack product that consumes the resource, not on the pack.** So the throughput policy (**Monthly** rating / **`dailytotal`** aggregation — see the period-ordering rule below; Daily rating with monthly accumulation would invert it and fail the Create Empty Summaries batch) now lives on the anchor **`QB-DB` + `UR-DATAXFR`** PURP, alongside QB-DB's existing UR-CPUTIME and UR-DATASTORAGE policies; QB-DB also gains the matching Base Rate Card entry. The token pack needs no PURP of its own — `QB-TOKEN` already has policies on the non-Pack products (`QB-DB-TOKEN`, `QB-CMT-TKN-*`).

⚠️ **Placeholder to confirm:** the throughput rate (**0.10 USD/GB**, used by both the QB-DB and QB-DAT-THPT Base entries). The `QB-DAT-THPT` wire-up was sold, consumed and rated live, bound to an account it shares with `QB-DB`: 150 GB less its 100 GB grant rated 50 GB at 0.10 [Measured: 2026-12-24, 264, Enterprise scratch]. `QB-TOKENS-PACK` was sold the same way in that run, but no usage was rated against it. QB-DB intentionally has **no** base `ProductUsageGrant` for `UR-DATAXFR` — the anchor includes 0 GB and the pack funds all throughput.

> ⛔ **A commitment product's `ProductUsageResourcePolicy` may carry ONLY a `UsageCommitmentPolicy` — platform-enforced.** Setting either period field on a PURP whose product is `UsageModelType` **Commit / CommitmentQuantity / CommitmentSpend** fails with `INVALID_INPUT: "This field must be empty when the product associated with the product usage resource is one of the commitment usage model types.: [RatingFrequencyPolicyId]"` — and the identical message for `[UsageAggregationPolicyId]`. Live-verified 2026-07-24 on `pr308` by inserting all 10 rows three ways: rating+agg+commit rejected, agg+commit rejected, **commit-only accepted 10/10**.
>
> **A commitment does not rate anything itself — it discounts the *anchor's* rating**, so rating frequency and accumulation belong on the anchor's resources (`QB-DB`, `QB-DB-TOKEN`). This is the same shape as the Pack rule above: the policy lives on the product that actually consumes.
>
> Ten commit PURP rows briefly shipped with `rating=Monthly` + accumulation and were **silently dropped on every load**, leaving the org with 10 of the 20 rows this plan declares — while the CSV, the validator and the plan-consistency check all looked clean. Guarded offline now by `tests/test_qb_multicurrency_data.py::check_commitment_purp_has_no_periods`.

### Pass 2 — Update existing rows, without Status

| # | Object             | Operation | External ID                                   | Records |
|---|--------------------|-----------|-----------------------------------------------|---------|
| 1 | UnitOfMeasure      | Readonly  | `UnitCode`                                    | 18      |
| 2 | Product2           | Readonly  | `StockKeepingUnit`                            | 15      |
| 3 | UnitOfMeasureClass | Update    | `Code`                                        | 5       |
| 4 | UsageResource      | Update    | `Code`                                        | 7       |
| 5 | ProductUsageResource | Update  | `Product.StockKeepingUnit;UsageResource.Code` | 25      |

The pass-2 CSVs in `objectset_source/object-set-2/` (UnitOfMeasureClass, UsageResource, ProductUsageResource) are each the root CSV minus `Status` (ProductUsageResource also minus `TokenResource.Code`, which `activateRatingRecords.apex` manages). UnitOfMeasure and Product2 are declared `Readonly` so the Update rows can resolve their lookups: a lookup whose parent object is not declared in the pass is sent as null, and without them pass 2 blanked `UnitOfMeasureClass.BaseUnitOfMeasure` / `DefaultUnitOfMeasure` on a built org (live-verified).

Pass 2 no longer activates anything. Activation of UnitOfMeasureClass, UsageResource, PUR and PUG is entirely `activateRatingRecords.apex` (`prepare_rating` step 7), which enforces a strict dependency order: Token PURs must be Active before non-Token usage PURs, and all PURs must be Active before PUGs.

## Schema: ProductUsageResource (PUR) and product relationship

Org describe confirms: on **ProductUsageResource**, `ProductId` has `relationshipName: Product` (not Product2). So in SOQL we use **Product.StockKeepingUnit** and **UsageResource.Code** on PUR, and **ProductUsageResource.Product.StockKeepingUnit** when traversing from PURP/PUG. UsagePrdGrantBindingPolicy uses **Product2**.StockKeepingUnit (it has Product2Id). **`RatingFrequencyPolicy.ProductId` and `.UsageResourceId` were removed in 264** (`#264-66`) — the object's query now selects only `Name`, `RatingDelayDuration`, `RatingPeriod`.

PUR uses `Upsert` with `skipExistingRecords: true` on its traversal key. PURP and PUG live in `qb-rating-entitlements` and use `externalId: ProductUsageResourceId` (direct FK, resolved on the target org at load time). Their CSVs have two separate traversal columns (`ProductUsageResource.Product.StockKeepingUnit` and `ProductUsageResource.UsageResource.Code`) used to resolve that Id; no `$$` composite column.

## Apex Activation Script

**File:** `scripts/apex/activateRatingRecords.apex`

PUR and PUG activation (and UoMClass / UsageResource activation) follows a strict dependency order. It runs as `prepare_rating` step 7, or step 8 on a refresh:

| Step | What                                      | Why                                                                |
|------|-------------------------------------------|--------------------------------------------------------------------|
| 1    | UnitOfMeasureClass -> Active              | Sole activation path (pass 2 never sends Status)                   |
| 2    | UsageResource -> Active                   | Sole activation path, including QB-TOKEN                           |
| 2.5  | Delete duplicate Draft PURs (and their Draft PUG/PURP) | Safety net — a reload of a built org no longer creates duplicates, so this normally finds nothing |
| 3    | Pre-populate TokenResourceId on Draft PURs| Ensures clear+activate works in Step 5 (see below)                 |
| 4    | Token PUR -> Active                       | Must precede Step 5; products with Token PURs require them Active before usage PURs can activate |
| 5    | ALL non-Token PUR -> clear+activate       | TokenResourceId=null + Status='Active' in single DML               |
| 6    | ProductUsageGrant -> Active               | Depends on parent PUR being active                                 |
| 7    | Count the PURs and PUGs still Draft       | A refused record is logged and the run goes on. With `param1` `strict`, one left Draft fails the step; without it the count is logged |

**Step 3 explained:** Some PURs (QB-DB;UR-\*, QB-QTY-CMT;UR-\*) don't get `TokenResourceId` auto-populated at SFDMU insert time. The clear+activate workaround in Step 5 only prevents auto-population when `TokenResourceId` changes from a non-null value to null -- a null-to-null assignment is a no-op that doesn't block auto-population. Step 3 pre-populates `TokenResourceId` from `UsageResource.TokenResourceId` on these Draft PURs so that Step 5's clear is a real change.

The script is **idempotent** (when it runs; `activate_rating_records` is gated on `rating and rates`, so with rates off a standalone reload leaves any newly inserted Draft rows unactivated) — all activation steps filter on `Status != 'Active'`. Step 2.5 is a safety net: a reload of a built org inserts no duplicates, so it finds nothing, as on a fresh build. Re-running on an already-activated org is a safe no-op.

**A Draft record left at the end** fails the script only with `param1` `strict`, which `prepare_rating` passes with `refresh` off. The whole run is then undone, so nothing it activated or deleted stays. On a refresh, or run by hand without `strict`, the script logs the count and passes, and what it activated stays Active: a refresh loads no rating data, so a Draft record there is the org's own. The script logs each refusal; the task shows the first 500 lines of its output and says how many it left out. Fix the cause and run the task again. It counts every Draft PUR and PUG in the org, not only this plan's. A refused Inactive grant or non-token PUR is logged and not counted. A refused token PUR, Inactive or Draft, stops the script at step 4, with or without `strict`.

## Products and Usage Model Types

`Product2.UsageModelType` values, taken from `qb-rates/Product2.csv`. The picklist is
**Anchor / Pack / Commit / CommitmentQuantity / CommitmentSpend** — nothing else is valid.

| Product SKU        | Usage Model Type   | Description                                       |
|--------------------|--------------------|---------------------------------------------------|
| QB-DB              | Anchor             | Anchor product — direct-currency rating           |
| QB-DB-TOKEN        | Anchor             | Anchor product — token two-step rating            |
| QB-DAT-THPT        | Pack               | Pack add-on — tops up an anchor's throughput      |
| QB-TOKENS-PACK     | Pack               | Pack add-on — tops up an anchor's token wallet    |
| QB-CMT-TKN-BND     | Commit             | Token commitment — flat 10%, discount STOPS at the commitment |
| QB-CMT-TKN-EACH    | Commit             | Token commitment — per-resource discount (5% / 4%) |
| QB-CMT-TKN-FLAT    | Commit             | Token commitment — flat 10%, discount SURVIVES overage |
| QB-CMT-TKN-TIER    | Commit             | Token commitment — tiered 10 / 20 / 30%           |
| QB-QTY-CMT         | CommitmentQuantity | Quantity commitment (CPU minutes + storage)       |
| QB-MTY-CMT         | CommitmentSpend    | Monetary commitment (UR-USD spend wallet)         |

## Usage Resources

| Code               | Category | UoM Class       | Default UoM | Billing Policy    |
|--------------------|----------|-----------------|-------------|-------------------|
| QB-TOKEN           | Token    | Token_UoM_Class | TOKEN-UOM   | — |
| UR-CPUTIME         | Usage    | TIME            | m (Minutes) | dailytotal |
| UR-DATASTORAGE     | Usage    | DATAVOL         | TB          | dailypeak |
| UR-DATAXFR         | Usage    | DATAVOL         | GB          | dailytotal |
| UR-USD             | Currency | CURRENCY        | USD         | — |
| UR-CPUTIME-TKN     | Usage    | TIME            | m (Minutes) | dailytotal |
| UR-DATASTORAGE-TKN | Usage    | DATAVOL         | TB          | dailypeak |

## ProductUsageResource (PUR) Mapping

25 records mapping products to their usage resources:

| Product          | Resource            | Notes                                       |
|------------------|---------------------|---------------------------------------------|
| QB-DB            | UR-DATASTORAGE      | Usage PUR (TokenResourceId auto-populated)  |
| QB-DB            | UR-CPUTIME          | Usage PUR (TokenResourceId auto-populated)  |
| QB-DB            | UR-DATAXFR          | Usage PUR — carries the throughput policy (see Pack note) |
| QB-DAT-THPT      | UR-DATAXFR          | Pack PUR — grant only, no policy (Pack cannot hold a PURP) |
| QB-TOKENS-PACK   | QB-TOKEN            | Token pack                                  |
| QB-DB-TOKEN      | QB-TOKEN            | Token PUR                                    |
| QB-DB-TOKEN      | UR-DATASTORAGE-TKN  | Usage PUR — dedicated token resource        |
| QB-DB-TOKEN      | UR-CPUTIME-TKN      | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-EACH  | QB-TOKEN            | Token PUR                                    |
| QB-CMT-TKN-EACH  | UR-DATASTORAGE-TKN  | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-EACH  | UR-CPUTIME-TKN      | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-FLAT  | QB-TOKEN            | Token PUR                                    |
| QB-CMT-TKN-FLAT  | UR-CPUTIME-TKN      | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-FLAT  | UR-DATASTORAGE-TKN  | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-BND   | QB-TOKEN            | Token PUR — Bounded Object Rate              |
| QB-CMT-TKN-BND   | UR-CPUTIME-TKN      | Usage PUR — Bounded Object Rate              |
| QB-CMT-TKN-BND   | UR-DATASTORAGE-TKN  | Usage PUR — Bounded Object Rate              |
| QB-CMT-TKN-TIER  | QB-TOKEN            | Token PUR                                    |
| QB-CMT-TKN-TIER  | UR-DATASTORAGE-TKN  | Usage PUR — dedicated token resource        |
| QB-CMT-TKN-TIER  | UR-CPUTIME-TKN      | Usage PUR — dedicated token resource        |
| QB-QTY-CMT       | UR-DATASTORAGE      | Commitment qty (no token allowed)           |
| QB-QTY-CMT       | UR-CPUTIME          | Commitment qty (no token allowed)           |
| QB-MTY-CMT       | UR-USD              | Monetary commitment (currency)              |
| QB-MTY-CMT       | UR-CPUTIME          | Usage PUR — the anchor's resource, discounted |
| QB-MTY-CMT       | UR-DATASTORAGE      | Usage PUR — the anchor's resource, discounted |

## ProductUsageGrant (PUG) Summary

12 grant records across 5 usage definition products (loaded by `qb-rating-entitlements`):

| Usage Definition Product | Type   | Resource                    | Quantity | Validity |
|--------------------------|--------|-----------------------------|----------|----------|
| QB-CPU-BLNG              | Grant  | QB-DB;UR-CPUTIME            |        0 | 1 Month  |
| QB-CPU-BLNG              | Commit | QB-QTY-CMT;UR-CPUTIME       |    5,000 | 1 Month  |
| QB-DATA-STORAGE-BLNG     | Grant  | QB-DB;UR-DATASTORAGE        |       10 | 1 Month  |
| QB-DATA-STORAGE-BLNG     | Commit | QB-QTY-CMT;UR-DATASTORAGE   |       50 | 1 Month  |
| QB-DATA-THPT-BLNG        | Grant  | QB-DAT-THPT;UR-DATAXFR      |      100 | 1 Month  |
| QB-TOKEN-DEF             | Commit | QB-CMT-TKN-BND;QB-TOKEN     |   25,000 | 1 Month  |
| QB-TOKEN-DEF             | Commit | QB-CMT-TKN-EACH;QB-TOKEN    |   25,000 | 1 Month  |
| QB-TOKEN-DEF             | Commit | QB-CMT-TKN-FLAT;QB-TOKEN    |   25,000 | 1 Month  |
| QB-TOKEN-DEF             | Commit | QB-CMT-TKN-TIER;QB-TOKEN    |   25,000 | 1 Month  |
| QB-TOKEN-DEF             | Grant  | QB-DB-TOKEN;QB-TOKEN        |   10,000 | 1 Month  |
| QB-TOKEN-DEF             | Grant  | QB-TOKENS-PACK;QB-TOKEN     |    5,000 | 1 Month  |
| RES-USD-DEF              | Commit | QB-MTY-CMT;UR-USD           |      500 | 1 Month  |

## API 260 Known Issues

### TokenResourceId Auto-Population

The platform auto-populates `TokenResourceId` on non-Token PURs during ANY DML (insert or update) when their `UsageResource` has a Token association (`UsageResource.TokenResourceId` is set). This is independent of QB-TOKEN's Status -- it is driven by the UsageResource relationship field. Affected resources: the token variants `UR-CPUTIME-TKN` / `UR-DATASTORAGE-TKN` (`TokenResource.Code = QB-TOKEN`); the base `UR-CPUTIME` / `UR-DATASTORAGE` resources carry no token association.

### Activation Conflict and Clear+Activate Workaround

When activating a PUR (`Status='Active'`), the platform auto-populates `TokenResourceId` during the same DML. This then fails because "TokenResourceId can't be edited when the PUR is Active." The workaround sets `TokenResourceId=null` AND `Status='Active'` in a single DML update, which prevents auto-population.

**Critical nuance:** The clear+activate only works when `TokenResourceId` changes from a **non-null** value to null. A null-to-null "clear" is a no-op and does NOT prevent auto-population. This is why Step 3 of the Apex script pre-populates `TokenResourceId` on Draft PURs where it is missing -- ensuring Step 4's clear is a real field change.

### Monetary Commitment Usage PURs — the anchor's own resources

The CommitmentSpend product (`QB-MTY-CMT`) carries Usage-category PURs alongside its Currency PUR (`QB-MTY-CMT;UR-USD`):

- `QB-MTY-CMT;UR-CPUTIME` — the anchor's compute resource, discounted 5%
- `QB-MTY-CMT;UR-DATASTORAGE` — the anchor's storage resource, discounted 10%

**A commitment must name the resources its anchor actually consumes.** Usage is only ever recorded against an anchor, so a discount attached to a resource no anchor holds can never match anything. `QB-QTY-CMT` has always reused `QB-DB`'s `UR-CPUTIME` / `UR-DATASTORAGE`; the spend commitment now does the same. What makes it a *spend* commitment is its wallet — the `UR-USD` Currency PUR holding the committed amount — not the resource it discounts.

> **History (2026-07-25).** This product previously carried dedicated `UR-CPUTIME-MTY` / `UR-DATASTORAGE-MTY` resources (`Category=Usage`, `TokenResource.Code = UR-USD`), mirroring how the `-TKN` variants are backed by `QB-TOKEN`. The token model works because a matching anchor exists — `QB-DB-TOKEN` carries the `-TKN` resources — but no anchor ever carried the `-MTY` ones, so QB-MTY-CMT's tier adjustments were valid, currency-complete data that no usage could reach. The two resources are retired (UsageResource 9 → 7) and 28 rate rows repointed. The original rationale — that reusing the `-TKN` variants would trigger a `TokenResourceId` activation conflict — still holds and is why the plain, token-free `UR-CPUTIME` / `UR-DATASTORAGE` are the right target rather than the `-TKN` pair.
>
> Guarded by `tests/test_qb_multicurrency_data.py::check_addon_usage_resources_exist_on_anchor`, whose allowlist is now empty: any commitment or pack resource that no anchor consumes fails the suite.
>
> ⚠️ Unverifiable end to end. Consumption Management doesn't process CommitmentSpend products (see below), so this repoint is correct by construction and can never be proven live.

### CommitmentQuantity / CommitmentSpend entitlements never leave PENDING

**Platform scope, not a defect.** Salesforce Help's Usage Management Limits says
"Consumption Management doesn't support processing of data from monetary and quantity
commitment products" ([264 snapshot](../../../../../docs/salesforce/264/help/articles/ind.um_usage_management_limits.htm.md)).
The two products still load, sell and assetize for Usage Selling, but they never rate.
On 264, the entitlements of both read as `PENDING` on 2026-08-14, and those of `QB-QTY-CMT` again on 2026-12-07,
with 0 buckets. No rate was read on 264.

Live-verified 2026-07-24 on `pr308`. A `UsageModelType=Commit` (token) commitment
assetizes cleanly — 3 `TransactionUsageEntitlement` rows all `PROCESSED`, its own
`UsageEntitlementAccount`, 6 `UsageEntitlementBucket` rows. Under identical
conditions (same selling model, same backdating, same `UsageCmtAssetRelatedObj`
junction to an anchor), `CommitmentQuantity` (QB-QTY-CMT) and `CommitmentSpend`
(QB-MTY-CMT) produce:

| | Commit (token) | CommitmentQuantity / CommitmentSpend |
|---|---|---|
| `EntitlementProcessingStatus` | PROCESSED | **PENDING** |
| commitment `UsageEntitlementAccount` | created | **none** |
| `UsageEntitlementBucket` | 6 | **0** |

Nothing errors — no `BatchJobPartFailedRecord`, no failed async job. Both
documented remediations return `isSuccess: true` and change nothing:
the `retriggerEntlCreaProc` invocable ("Retriggers entitlement creation process
for unprocessed assets") and `refreshUsageEntitlementBucket` (the action behind
the **Call Entitlement Refresh Service** flow that the help requires for
backdated assets). The order items are field-identical across all three; the only
difference is `Product2.UsageModelType`.

Only the token `Commit` products are demonstrable end to end. A token `Commit`
can't carry a quantity commitment instead: the platform requires a `Commit` product
to have a Token PUR, Usage resources backed by that token, and its Commit grant on
the Token PUR.

### Anchor Products Require Token PUR

Products with `UsageModelType='Anchor'` (e.g., QB-DB) require a Token PUR (`QB-DB;QB-TOKEN`) to be active before their non-Token PURs can be activated. This was not required in API 258.

### Currency PUR Dependency

CommitmentSpend products (QB-MTY-CMT) require their Currency-category PUR (`QB-MTY-CMT;UR-USD`) to be Active before any Usage-category PURs can be activated.

### Drawdown order and bases: commitment first (discounted), then grant (raw), then overage

Live-verified 2026-07-25 on `pr308`, reconciled to the last decimal. A spike month
of 3× the standard profile — 15,000 CPU min + 150 TB = **76,500 raw tokens** —
against a `QB-DB-TOKEN` anchor (10,000-token grant) with a linked
`QB-CMT-TKN-FLAT` commitment (25,000 tokens, flat 10%):

| | |
|---|---|
| commitment bucket | drawn in **discounted** tokens — 27,777.78 raw × 0.90 = exactly 25,000 |
| anchor grant | drawn in **raw** tokens — 8,500 compute + 1,500 storage = exactly 10,000 |
| overage | 75,000 − 36,277.78 = 38,722.22 raw, × 0.90 = **34,850** tokens @ 0.5 = **17,425 USD** |

Three rules fall out, and each one breaks a demo if assumed away:

1. **The commitment drains before the anchor grant.** The grant is the *last* line
   of defence, not the first — with a commitment in force and balance remaining, the
   grant is untouched (Infinitech: commitment −17,850, grant 10,000 intact).
2. **The two buckets use different bases.** The commitment decrements by the
   *discounted* quantity; the grant decrements by the *raw* quantity. A grant is an
   included allowance, not a discount — usage it absorbs is never discounted at all,
   which is why the storage line above shows `OverageUnits = 0` and no discount.
3. **`UsageCommitmentPolicy` decides whether the discount survives into overage.**
   Live A/B, same product and same 76,500-token spike, one field apart:

   | | `Lowest Commitment Rate` | `Bounded Object Rate` |
   |---|---|---|
   | debited to buckets | 36,277.78 | 36,277.78 *(identical)* |
   | overage tokens | **34,850** (38,722.22 × 0.90) | **38,722.22** (raw) |
   | billed @ 0.5 | **17,425 USD** | **19,361.11 USD** |

   The drawdown is unaffected — both exhaust the 25,000 commitment and the 10,000
   grant identically. Only the overage differs: `Lowest Commitment Rate` carries the
   discount past the commitment boundary, `Bounded Object Rate` stops it there and
   reverts to the standard anchor rate. Worth exactly 1,936.11 USD here, the 10% the
   customer forfeits. Every QB commit product ships with `'Lowest Rate'`; the
   `'Bounded Object Rate'` record exists but is referenced by nothing.

> ⚠️ **The commitment rate policy is a GLOBAL design-time switch, not a per-deal
> term.** No runtime object snapshots it — not `TransactionUsageEntitlement`,
> `UsageEntitlementAccount`, `UsageEntitlementBucket`, `UsageRatableSummary`, nor
> `AssetRateCardEntry`. It is read from `ProductUsageResourcePolicy` at rating time,
> so changing it alters every deal on that product, including anything that re-rates
> later, and **no record shows which policy produced a given result**. Completed
> periods are safe (their rated values are frozen), which is the only reason the A/B
> above is stable. Unlike `Product2.UsageModelType`, the policy *can* be swapped
> while the PUR is Active.
>
> **`QB-CMT-TKN-BND` exists for exactly this reason.** It is a byte-for-byte clone of
> `QB-CMT-TKN-FLAT` — same 25,000-token grant, same 10% discount on both token
> resources, same Term Annual selling model, same prices in all 7 currencies — except
> its three `ProductUsageResourcePolicy` rows carry `Bounded Object Rate`. Sell FLAT
> and BND side by side and the identical spike bills 17,425 vs 19,361.11 USD. Without
> a second product this is a "flip one field between demos" story that breaks the
> moment two people demo in the same org.
>
> Live-verified as a real catalog product (not a policy flip): sold through
> quote → order → asset, linked to a `QB-DB-TOKEN` anchor, and rated at
> **19,361.111111 USD** on the 76,500-token spike — matching the policy-flip result
> to the last decimal, with both buckets exhausted identically.
>
> ⚠️ The **total** overage is deterministic; the **per-resource split is not**. Two
> bounded runs of the same spike attributed the anchor grant differently — one
> debited storage's 1,500 and put 38,722.22 of compute into overage, the other gave
> compute the whole grant (25,000 ÷ 0.9 + 10,000 = 37,777.78) and pushed all 1,500 of
> storage to overage. Same 38,722.22 total, same bill. Do not write a demo script
> that asserts a particular per-resource debit.
>
> Both sit in the **Consumption** component group (`QB-PCG-USAGE`) of the QuantumBit
> Complete Solution bundle — FLAT at sequence 20, BND at 25.

Read `UsageSummary.ConsumptionUnits` / `DebitedUnits` / `OverageUnits` to decompose a
period; `UsageEntitlementBucket.ConsumedEntitlement` gives the per-bucket totals.
Note `UsageRatableSummary.OverageQuantity` mirrors `TierQuantity` on ordinary rows —
it means "quantity charged beyond the included allowance", not "beyond the
commitment", so it is not on its own evidence that a commitment was exceeded.

### The drawdown lands only when a period COMPLETES

The current billing period stays open, so a spike booked into it sits at
`InProgress` with buckets untouched and no final rating — it looks like a
full-discount, no-drawdown result. Book demo usage into a **past** period. Combined
with the rule below, each period already past its wait gets one attempt per account:
**build → consume into the target past period → orchestrate**, because an
orchestration pass closes every period that ended more than about three days ago, with or
without usage [Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
One monthly period closed the same way: it ended on 26 December, took usage recorded after
a run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30,
264, one Developer shape scratch org, one asset, the default period boundary].

### Record usage BEFORE orchestrating that period — a closed summary never reopens

Live-verified 2026-07-24 on `pr308`, and the single most common way a usage demo
silently produces zeroes.

`Create Empty Summaries` runs at assetization and seeds one `UsageSummary` per
resource per accumulation period in state `New`. A journal is absorbed only
while its period's summary is still open — `New` or `UsageSummaryInProgress`.
**Once the period reaches `RatableSummaryComplete` / `LiableSummaryComplete` it
never reopens**, and a journal that arrives afterwards stays `Pending`
*forever*: never aggregated, never rated, and nothing reports an error. The
rated summary just reads `TierQuantity = 0, TotalAmount = 0`.

The proof: six accounts were given identical June-15 usage. Five had already had
an orchestration pass close out June, and every one of their journals stranded
at `Pending` permanently. The sixth (`Helvetia Cloud`) had been built *after*
that pass, so its June summaries were still open — its journals aggregated and
rated correctly. Re-consuming the five inside the still-open July period then
worked for all of them, confirming the gate is period **completion**, not the
first orchestration pass.

**So the order is per period, and it matters:**

```
build asset  →  record usage  →  run orchestration   (repeat per period)
```

There is no supported way to reopen a closed period. The periods still
open, the current one and one inside its wait, take usage but can't settle yet. For a
settled result now, [reset the account](../../../../../docs/guides/usage-consumption-runbook.md#step-5--reset)
(admins only) and rebuild the asset, or use a fresh account. Note that
`refreshUsageEntitlementBucket` does *not* reopen a period: it refreshes entitlement buckets for
backdated assets, not summaries.

### Period Ordering: Billing >= Rating > Accumulation

The platform requires the three usage periods **in descending order**, and
*equal is not descending*. With all three set to `Monthly` the **Create Empty
Summaries** batch fails every `UsageEntitlementAccount`:

```
Summary Creation Exception: Specify values for the Billing Period, Rating Period
and Usage Accumulation Period parameters in descending order for the usage
resource related to the usage entitlement account ID: ...
```

That failure blocks the whole pipeline — no `UsageSummary`, so no rating, no
billing. The three periods come from three different places:

| Period | Source | QB value |
|--------|--------|----------|
| Billing | `UsageEntitlementAccount.BillingPeriodUnit/Term` (runtime) | Monthly |
| Rating | `RatingFrequencyPolicy.RatingPeriod` | Monthly |
| Accumulation | `ProductUsageResourcePolicy.UsageAggregationPolicy` → `UsageResourceBillingPolicy.UsageAccumulationPeriod` | **Daily** |

Accumulation must be **strictly shorter** than rating, which is why the
`dailytotal` / `dailypeak` policies exist and why every metered resource of `QB-DB`
and `QB-DB-TOKEN` is bound to one. The token and USD resources are not metered and
carry none. The `monthlytotal` / `monthlypeak` rows are retained as reference data
for a future model that bills quarterly or annually — binding a monthly-billed
resource to them reintroduces the failure.

**One reference as of 264.** Release 264 removed
`UsageResource.UsageResourceBillingPolicyId`, so the accumulation policy is named
in exactly one place: `ProductUsageResourcePolicy.UsageAggregationPolicy.Code`.
Through 262 it was named on both `UsageResource` and the PURP row and the two had
to agree — runtime read the `UsageResource` value, so a disagreeing PURP was
silently ignored while reading as though it applied. With the resource-level field
gone that alignment invariant no longer has two sides, so
`tests/test_qb_multicurrency_data.py::accumulation_refs_aligned` is retired and
`period_ordering_descending` checks the single remaining reference.

Existing entitlements cannot be repointed either way, so a design-time change
reaches runtime only via the policy record itself or a newly created asset. What
changed in 264 is *why*: through 262 `TransactionUsageEntitlement` carried
`UsageAggregationPolicyId` and it was simply **not writeable**; on 264 the field is
**gone from the object** — one of the four 264 removed from TUE, alongside
`ChargeForOverage`, `DrawdownOrder`, and `RatingFrequencyPolicyId`. So on 264 there is
no entitlement-level copy to repoint or to disagree with the PURP row, which is the
same "one reference" conclusion reached from the other direction. Do not write SOQL or
data plans against that field on 264 — see
`skills/revenue-cloud-data-model/references/domains/usage.md` for the verified TUE field
list.

## File Structure

```
qb-rating/
├── export.json                          # SFDMU data plan (2 passes)
├── README.md                            # This file
│
│  Source CSVs (Pass 1)
├── UnitOfMeasure.csv                    # 18 records
├── UnitOfMeasureClass.csv               # 5 records
├── UsageResourceBillingPolicy.csv       # 5 records
├── UsageResource.csv                    # 7 records
├── Product2.csv                         # 15 records (Update only)
├── UsageGrantRenewalPolicy.csv          # 1 record
├── UsageGrantRolloverPolicy.csv         # 1 record
├── UsageOveragePolicy.csv               # 2 records
├── UsageCommitmentPolicy.csv            # 2 records
├── ProductUsageResource.csv             # 25 records
├── UsagePrdGrantBindingPolicy.csv       # 4 records
├── RatingFrequencyPolicy.csv            # 2 records (Monthly, Daily)
│
│  Source CSVs (Pass 2 - Update without Status)
├── objectset_source/
│   └── object-set-2/
│       ├── UnitOfMeasureClass.csv       # 5 records (root CSV minus Status)
│       ├── UsageResource.csv            # 7 records (root CSV minus Status)
│       └── ProductUsageResource.csv     # 25 records (minus Status and TokenResource.Code)
│
│  SFDMU Runtime (gitignored)
├── source/                              # SFDMU-generated source snapshots
└── target/                              # SFDMU-generated target snapshots
```

The sibling plan `../qb-rating-entitlements/` (`prepare_rating` step 2) holds `export.json`, `parent_id_lookups.json` (parent PUR key to target Id resolution), and the PURP (23 records) and PUG (12 records) CSVs.

## Data Extraction

This plan supports **bidirectional** operation: in addition to importing data (CSV > org), it can extract data from any org into portable CSVs. `extract_qb_rating_data` covers this plan only; ProductUsageResourcePolicy and ProductUsageGrant extract via `extract_qb_rating_entitlements_data` (also step 2 of the `extract_rating` flow).

### Extraction via CCI

```bash
# These commands use the CCI default org. To target a specific org, add --org <org>.
cci task run extract_qb_rating_data

# PURP and PUG extract separately (qb-rating-entitlements)
cci task run extract_qb_rating_entitlements_data

# Or use the extract_rating flow to extract rating, rating entitlements and rates
cci flow run extract_rating

# Or run all QB extract tasks (includes rating and rating entitlements)
cci flow run run_qb_extracts
```

To run the idempotency test for this plan: `cci task run test_qb_rating_idempotency --org <org>`. To run all QB idempotency tests (rating entitlements included): `cci flow run run_qb_idempotency_tests --org <org>`. Tasks are in the **Data Management - Extract** and **Data Management - Idempotency** groups. The rating idempotency test uses **extraction roundtrip** — loads from source CSVs, extracts from the org, post-processes, and re-imports — and all counts stay flat on a built org (live-verified 2026-10-30). See [Idempotency](#idempotency) for prerequisites.

### Extraction via SFDMU Directly

```bash
sf sfdmu run --sourceusername <org-alias> --targetusername CSVFILE -p datasets/sfdmu/qb/en-US/qb-rating --noprompt --verbose
```

### Post-Processing Extracted CSVs

Raw SFDMU extraction output contains `Active` status values and may have different column ordering. Use the post-processor to convert:

```bash
# Diff only (compare extraction against current plan)
python3 scripts/post_process_extraction.py <extraction-dir> datasets/sfdmu/qb/en-US/qb-rating --diff-only

# Process and write import-ready CSVs
python3 scripts/post_process_extraction.py <extraction-dir> datasets/sfdmu/qb/en-US/qb-rating --output-dir <output-dir>

# Process and update the plan in place
python3 scripts/post_process_extraction.py <extraction-dir> datasets/sfdmu/qb/en-US/qb-rating --copy-to-plan
```

The post-processor:
- Rewrites `Status` fields from `Active`/`Inactive` to `Draft`
- Aligns column order to match the existing plan CSVs
- Aligns composite key columns (individual relationship fields preferred over legacy `$$` notation)
- Generates `objectset_source/` CSVs for Pass 2
- Produces a diff report comparing extraction against the current plan

### Dual-Purpose SOQL Queries

The SOQL queries in `export.json` include both raw ID fields (e.g., `ProductId`) and relationship traversal fields (e.g., `Product.StockKeepingUnit` for PUR records). During **import**, SFDMU uses the traversal fields for lookup resolution. During **extraction**, SFDMU populates these fields with human-readable values (names, codes, SKUs) instead of raw Salesforce IDs, producing portable CSVs.

## Idempotency

The plan is idempotent on both fresh and built orgs. It uses no `deleteOldData` and no `deleteQuery`: pass 1 is `Upsert` (with `skipExistingRecords: true` for the Status objects UnitOfMeasureClass, UsageResource and ProductUsageResource) and pass 2 is `Update` without `Status`.

- **Fresh org:** pass 1 inserts the rows as Draft, and `activate_rating_records` (`prepare_rating` step 7) activates them: PUR=25, PURP=23, PUG=12. A full flow run on a built org reloads in place; `prepare_rating` no longer deletes rating data first.
- **Reload on a built org (live-verified 2026-10-30):** deletes nothing, inserts nothing, never sends `Status`, and leaves all 25 PUR / 23 PURP / 12 PUG Active and unchanged. The Draft-duplicate cycle and the `activateRatingRecords.apex` step 2.5 cleanup no longer happen (step 2.5 stays as a safety net).
- **Corrections to existing rows:** non-Status fields of existing rows are corrected through pass 2 (verified: `UnitOfMeasureClass.Description`, `UsageResource.Description`, `ProductUsageGrant.Quantity`).
- **Platform rejections fail the load:** the platform rejects some changes on Active records, and the load then fails rather than skipping silently: `ProductUsageResource.IsOptional = true` unless the product is Token / Monetary Commitment usage model; a changed `ProductUsageResource.EffectiveEndDate` while its grant is Active; `UsageResource` fields tied to active Rate Card Entries or grants.
- **Changed match key:** changing a key (SKU or Code) adds a new record and leaves the old one; nothing is deleted. `Status` is never changed by the plan.

The idempotency test (`test_qb_rating_idempotency`) uses **extraction roundtrip** (`use_extraction_roundtrip: true`): loads from source CSVs → extracts from org → post-processes → re-imports from the processed dir, confirming no record count increase. It passes with all counts flat. Extraction output is persisted to `datasets/sfdmu/extractions/qb-rating/<timestamp>/`. The PURP/PUG side has its own `test_qb_rating_entitlements_idempotency` (requires qb-rating loaded).

To start the test from a known state, clean up first:

```bash
cci task run delete_qb_rates_data   # deactivate + delete rates (usual order, not required; see Dependencies)
cci task run delete_qb_rating_data  # deactivate + delete PUG → PURP → PUR and the usage policies via Apex
```

**qb-rates note**: `test_qb_rates_idempotency` uses `use_extraction_roundtrip: false` (load-twice without extraction). SFDMU v5 cannot extract 2-hop traversal fields used as components of RABT's composite externalId (`RateCardEntry.RateCard.Name`, `RateUnitOfMeasure.UnitCode`, `UsageResource.Code`) — extraction produces `#N/A` for those components, breaking FK resolution on re-import.

**Full reset and idempotency test (org already has qb-pcm and qb-billing loaded; uses CCI default org):**

```bash
# 1. Delete rates, then rating (usual order; rating does not need rates deleted first, see Dependencies)
cci task run delete_qb_rates_data
cci task run delete_qb_rating_data

# 2. Load rating + rates and activate
cci flow run prepare_rating   # ensure options rating=true, rates=true, qb=true match your project config

# 3. Optional: clear the Active records again to start the next test from a known state
cci task run delete_qb_rates_data
cci task run delete_qb_rating_data

# 4. Run idempotency tests
cci task run test_qb_rating_idempotency
cci task run test_qb_rating_entitlements_idempotency
cci task run test_qb_rates_idempotency
```

## Cleanup / Re-run

Two cleanup scripts are available:

```bash
# Full cleanup — deletes PUG, PURP, PUR, and policies in reverse dependency order (uses CCI default org)
# Named task (runs scripts/apex/deleteQbRatingData.apex)
cci task run delete_qb_rating_data

# Legacy cleanup — similar scope, different implementation (no named task)
cci task run execute_anon -o path scripts/apex/cleanupRatingRecords.apex
```

Both scripts delete PUG, PURP, PUR, binding policies, frequency policies, overage policies, and commitment policies in reverse dependency order. `deleteQbRatingData.apex` also deletes the grant renewal and rollover policies and UsageResourceBillingPolicy; `cleanupRatingRecords.apex` leaves those three. Neither deletes UoM, UoMClass or UsageResource, which this plan loads (qb-pcm also loads UoM and UoMClass).

## Dependencies

This plan depends on the following having been loaded first:

- **qb-pcm** — Product2 records (referenced by SKU). qb-pcm also loads UnitOfMeasure and UnitOfMeasureClass, which this plan upserts as well

UsageResourceBillingPolicy and UsageResource load from this plan, not from qb-billing, which loads neither.

This plan is a prerequisite for:

- **qb-rates** — RateCardEntry and RateAdjustmentByTier look up the UsageResource records created here. No rate object has a ProductUsageResource lookup in the 264 schema

**Org-wide:** both delete tasks remove every record of their types. With `q3` on that includes q3's, so reload the q3 plans too (`prepare_rating` loads both).

**Teardown order:** rates first is the usual order, but `delete_qb_rating_data` does not need it. Measured live on a 264 org (2026-11-24): `delete_qb_rating_data` succeeds with qb-rates data present and leaves every rate record in place. No rates record references anything `deleteQbRatingData.apex` deletes, since UsageResource stays in place.

## Schema Notes

Checked against the 264 org describe (`scripts/erd/schema_diff/264-schema.json`). Field existence, required fields and picklists are re-checked by `python scripts/audit_data_plans.py audit`; this section records only what that audit does not.

- **Polymorphic fields:** none other than the standard `OwnerId` (`Group`, `User`), which the plan does not load [Repo: scripts/erd/schema_diff/264-schema.json]. Every other reference field on the plan's objects is a single-target lookup.
- **Self-referencing field:** `UsageResource.TokenResourceId` (self-reference, in the query) [Repo: datasets/sfdmu/qb/en-US/qb-rating/export.json]. The plan relies on the token `UsageResource` records (QB-TOKEN) being inserted first with no parent reference, then the usage resources that reference QB-TOKEN [inferred] [Open: confirm the pass order in the SFDMU log of a fresh qb-rating load]. The Apex activation script does the `TokenResourceId` pre-population and the clear-then-activate sequence (see the API 260 Known Issues section above).
- **`UsageCommitmentPolicy.CommitmentRate`** (picklist) is loaded: the query is `SELECT Name, CommitmentRate` [Repo: datasets/sfdmu/qb/en-US/qb-rating/export.json].
- **Fields that exist in 264 but are not loaded:**
  - `RatingFrequencyPolicy.RatingDelayDurationUnit` (picklist): the query has `RatingDelayDuration` without its unit [Repo: scripts/erd/schema_diff/264-schema.json].
  - `ProductSellingModelId` on `ProductUsageGrant` and `ProductUsageResourcePolicy` (lookups to `ProductSellingModel`) [Repo: scripts/erd/schema_diff/264-schema.json]. This plan has no query for either object; they are queried in `qb-rating-entitlements` [Repo: datasets/sfdmu/qb/en-US/qb-rating-entitlements/export.json]. If they are ever loaded there, add a Readonly `ProductSellingModel` entry to that plan for lookup resolution.

### Cross-Object Dependencies

| Lookup Target              | Source         | Status     |
|----------------------------|----------------|------------|
| Product2                   | qb-pcm         | Update only (`UsageModelType`) |
| UnitOfMeasure              | qb-pcm/this    | Upsert     |
| UnitOfMeasureClass         | qb-pcm/this    | Upsert, then Update |
| UsageResourceBillingPolicy | This plan      | Upsert     |
| UsageResource              | This plan      | Upsert, then Update |
| UsageGrantRenewalPolicy    | This plan      | Upsert     |
| UsageGrantRolloverPolicy   | This plan      | Upsert     |
| UsageOveragePolicy         | This plan      | Upsert     |
| UsageCommitmentPolicy      | This plan      | Upsert     |
| UsagePrdGrantBindingPolicy | This plan      | Upsert     |
| RatingFrequencyPolicy      | This plan      | Upsert     |
| ProductUsageResource       | This plan      | Upsert, then Update |
| ProductSellingModel        | qb-pcm         | Not in plan |

## External ID / Composite Key Analysis (Confirmed via Org Describe)

### Schema-Enforced Unique Fields

| Object                     | Field  | isUnique | isIdLookup | Current ExternalId Uses It? |
|----------------------------|--------|----------|------------|------------------------------|
| UsageResource              | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| UsageResourceBillingPolicy | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| UsageGrantRenewalPolicy    | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| UsageGrantRolloverPolicy   | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| UnitOfMeasureClass         | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |

All schema-unique fields are already correctly used as externalIds.

### Fields NOT Schema-Unique but Used as ExternalId

| Object                  | Current ExternalId                  | Name AutoNum | isUnique | Risk |
|-------------------------|-------------------------------------|-------------|----------|------|
| UnitOfMeasure           | `UnitCode`                          | No*         | No*      | OK — likely platform-enforced when RLM enabled (verify) |
| UsageOveragePolicy      | `Name`                              | No          | No       | Low — 2 records |
| UsageCommitmentPolicy   | `Name`                              | No          | No       | Low — 1 record |
| UsagePrdGrantBindingPolicy | `Name;Product2.SKU`              | No          | No       | Low — 1 record |
| RatingFrequencyPolicy   | `RatingPeriod`                      | **Yes**     | No       | ⚠️ Picklist — only unique if 1 policy per period |

### Portability Concern: RatingFrequencyPolicy

`RatingFrequencyPolicy.RatingPeriod` is a **picklist** used as the sole externalId. This only works if there is exactly one policy per rating period value. Currently there are 2 records (RatingPeriod = `Monthly` and `Daily`, each period unique), so it works. But if multiple policies per period are needed in the future, a composite key would be required — **not** the `Product.StockKeepingUnit`/`UsageResource.Code` traversal columns previously suggested here, since both underlying lookups (`ProductId`, `UsageResourceId`) were removed in 264 (`#264-66`); a future tie-breaker would need a different field.

**Required `Name` (2026-07-23 fix):** `RatingFrequencyPolicy.Name` is a **required `Text(255)`** field (`nillable=false`, **not** auto-numbered — org describe confirmed). The CSV must supply it; the two rows are `Monthly Rating Frequency` and `Daily Rating Frequency` (the latter added for the QB-DAT-THPT throughput pack). Omitting `Name` makes the `RatingFrequencyPolicy` insert fail with *"Required fields are missing: [Name]"*, which then **silently cascades**: `ProductUsageResourcePolicy` (PURP) rows that reference `RatingFrequencyPolicy.RatingPeriod=Monthly` resolve to `#N/A`, and **Anchor** usage-model products (`QB-DB`, `QB-DB-TOKEN`) *require* `RatingFrequencyPolicyId` — so their PURP inserts are rejected with *"Complete this field when the product… is of Anchor usage model type."* Non-Anchor products (Commit/CommitmentSpend/CommitmentQuantity) leave RFP blank and are unaffected. `Name` is data-only; `RatingPeriod` remains the externalId.

### Auto-Numbered Name Fields

| Object                       | Name Field Type          | Current ExternalId                                     | Assessment |
|------------------------------|--------------------------|--------------------------------------------------------|------------|
| ProductUsageResource         | `ProductUsageResourceNum` (auto-num) | `Product.StockKeepingUnit;UsageResource.Code` (Upsert, `skipExistingRecords`) | ✅ Good |
| ProductUsageGrant (in `qb-rating-entitlements`) | `ProductUsageGrantNum` (auto-num) | `ProductUsageResourceId` (resolved on the target org at load time; Upsert, `skipExistingRecords`) — one grant per PUR in this dataset; the UoM triplet alone is not unique across PURs | ✅ Good |
| ProductUsageResourcePolicy (in `qb-rating-entitlements`) | `ProductUsageResourcePolicyNum` (auto-num) | `ProductUsageResourceId` (direct FK, 1:1 with PUR; Upsert, `skipExistingRecords`) | ✅ Good — SFDMU v5 safe pattern for all-multi-hop externalIds |
| RatingFrequencyPolicy        | Auto-num                 | `RatingPeriod`                                          | ⚠️ Picklist only (see above) |

### Composite Key Complexity

| Object                       | Key Fields | Complexity | Simplification? |
|------------------------------|-----------|------------|-----------------|
| UnitOfMeasure                | 1 (`UnitCode`) | Simple | No |
| UnitOfMeasureClass           | 1 (`Code`) | Simple | No — schema-unique |
| UsageResource                | 1 (`Code`) | Simple | No — schema-unique |
| ProductUsageResource         | 2 (Product.StockKeepingUnit + UsageResource.Code) | Low | No — junction natural key |
| UsagePrdGrantBindingPolicy   | 2 (Name + Product2.SKU) | Low | No |
| ProductUsageResourcePolicy (qb-rating-entitlements) | 1 (`ProductUsageResourceId`, resolved at load time) | Medium | No — SFDMU v5 requires direct field; `$$` composite caused SOQL injection; a parent traversal-key Upsert fails on 5.8.0 (upstream #1218) |
| ProductUsageGrant (qb-rating-entitlements) | 1 (`ProductUsageResourceId`, resolved at load time) | Medium | No — one grant per PUR; the UoM triplet alone is not unique across PURs |

## Optimization Opportunities

1. **Add `ProductSellingModelId` to PUG and PURP SOQL in `qb-rating-entitlements`**: lookup for selling-model-specific usage grants and policies (see Schema Notes; this plan has no query for these objects). Would require adding ProductSellingModel as Readonly in `qb-rating-entitlements`.
2. ~~**Add `CommitmentRate` to UsageCommitmentPolicy SOQL**~~: Resolved — `CommitmentRate` is now in the query
3. **Add `RatingDelayDurationUnit` to RatingFrequencyPolicy SOQL**: Completes the delay duration configuration
4. **Investigate RatingFrequencyPolicy externalId**: If more policies per period are expected, switch to a composite key
5. **Fix `excludeIdsFromCSVFiles`**: Currently set to `"false"` — change to `"true"` for portability (same concern as qb-tax)

## Known Limitations / Future Work

### TODO: Multi-Shape / Overlay Support

**Current limitation**: The plan deletes nothing, so it is not destructive to another shape, but it is not shape-owned either: a reload only adds missing rows and corrects fields of rows that match this plan's keys. Records of another shape with different keys are left alone, and records of this shape that were removed from the CSVs are not removed from the org (clear them with `delete_qb_rating_data`). Rows sharing a key with another shape would be updated by pass 2.

**Requirements to investigate**:
1. **Fresh build from scratch with multiple shapes** — support composing any number of data shapes on the same org without shapes overwriting each other. Each shape should be independently loadable and re-runnable without affecting sibling shapes.
2. **Drift capture per shape** — extract modifications made to an org and identify drift against the shape's baseline CSVs. Must work even when multiple shapes coexist.
3. **Test and approval workflow** — verify extracted drift (diff against baseline), present for review, then decide:
   - **Merge into base shape**: update the shape's source CSVs and commit.
   - **Configure as overlay in a downstream CCI project**: keep the base shape unchanged and add shape-specific overrides in a child project.
4. **Downstream CCI overlay pattern** — investigate how to configure shape variants as overlays (additional plans, post-load Apex, or plan extensions) in downstream CCI projects that inherit this base.

**Alternatives to investigate**:
- **Shape-owned cleanup**: Removing rows dropped from the CSVs would need a shape-scoped delete (SFDMU does not support a dynamic WHERE, so each shape would need its own plan or a wrapper task).
- **Shape-discriminated externalIds**: Tag each PUR/PUG with a shape identifier, and scope any cleanup to only that shape's records.
- **CCI project inheritance overlay**: Each shape defined as a separate plan in its own CCI project that extends this base, loaded in sequence after the base plan.
