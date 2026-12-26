# SFDMU Composite Key Optimizations (QB)

> **SFDMU v5 Required** — This project requires SFDMU v5.6.4+. The `validate_setup`
> task enforces this and will auto-update if needed. Run `cci task run validate_setup`
> to check your environment.

## SFDMU v5 Migration

SFDMU v5 introduced breaking changes that affect how composite `externalId` definitions
interact with data plans. The following adjustments document historical migration
work. They do not guarantee that every shipped plan is safe to rerun in every org;
read the per-plan README and the [live-org reloading guidance](../../skills/sfdmu-data-plans/references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org)
before reloading existing data.

> **Historical record of pre-floor operation choices, not current authoring guidance.**
> Both the behavioral-change table and the per-dataset adjustments below describe
> pre-floor SFDMU behavior; the specific version each was fixed in is noted inline.
> The `deleteOldData: true`
> adjustments below were **pre-5.6.4 workarounds** for the relationship-traversal
> Upsert bugs (Bugs 2/3/5), which are **fixed on the enforced 5.6.4+ floor** — Upsert
> now matches on traversal externalIds. These objects still carry the workaround in the
> shipped plans; migrating them back to Upsert is the separate, gated
> `sfdmu-v5-optimization` initiative (needs live verification + approval). Do **not**
> apply the patterns below when authoring *new* plans on 5.6.4+; author them as `Upsert`.
> Two kinds of simplification remain live guidance: for Bug 4 (a `$$` lookup reference that's self-referential, or doesn't match the parent's `externalId`),
> and for upstream issue #1218 (a parent with a composite key of relationship fields only, one of which its child lacks, such as `ProductClassificationAttr`;
> [details](../../skills/sfdmu-data-plans/references/v5-bugs.md#1218--a-composite-parent-key-of-relationship-fields-only)).

### Key v5 behavioral changes

| v4 Behavior | v5 Change | Impact |
|-------------|-----------|--------|
| Nested relationship paths in parent `externalId` (e.g. `Pricebook2.Name`) resolved correctly when a child references that parent | pre-5.6.3: v5 flattened the parent's externalId fields into the child's SOQL query, causing `Didn't understand relationship` errors when the field path is not valid on the child object — **the SOQL-flattening error was fixed in 5.6.3** (a related extract-side residue remains; see Bug 2) | pre-5.6.3 the parent externalIds were simplified to fields valid on the parent itself; on the 5.6.4+ floor this is needed only when the parent's composite key has only relationship fields and the child lacks one of them: 5.8.0 still stops with that error (upstream #1218) |
| `$$` composite key columns in CSVs used for source-to-target record matching | pre-5.6.4: v5 could not reliably match target records when `externalId` contained only relationship paths (e.g. `Parent.Name;OtherParent.Code`) — **fixed in the 5.6.4 release (commit `50be987`)** | pre-5.6.4 these objects used `deleteOldData: true`; on the 5.6.4+ floor use `Upsert` (matching works). Shipped plans still carry the old operation pending the gated migration |
| `$$` notation in `externalId` definitions (e.g. `$$Field1$Field2`) recognized as composite keys | v5 does not recognize `$$` in externalId definitions; requires `;`-delimited format | All `externalId` definitions use `Field1;Field2` format |

### Changes by dataset

#### qb-pcm
- **ProductClassificationAttr**: externalId simplified to `Name` (was composite with nested relationship `ProductClassification.Code;AttributeDefinition.Code;AttributeCategory.Code`)
- **ProductRelComponentOverride**, **ProductComponentGrpOverride**: excluded (0 records)
- `$$` columns removed from `ProductClassificationAttr.csv`; child CSV references updated
- **ProductComponentGroup** (Bug 4 fix): externalId simplified to `Code` (was `Code;ParentProduct.StockKeepingUnit`). Self-referential `ParentGroup.$$Code$ParentProduct.StockKeepingUnit` replaced with `ParentGroup.Code`. Primary `$$Code$ParentProduct.StockKeepingUnit` column removed from CSV. SOQL updated to include `ParentGroup.Code` and `ParentGroup.ParentProduct.StockKeepingUnit` traversal fields for extraction.

#### qb-pricing
- **PriceAdjustmentSchedule**: externalId simplified to `Name` (was a composite including `Pricebook2.Name` — single pricebook in dataset; `CurrencyIsoCode` is not part of the key)
- **PricebookEntry**: externalId simplified to `Product2.StockKeepingUnit;ProductSellingModel.Name;CurrencyIsoCode` (removed `Pricebook2.Name`)
- **PricebookEntryDerivedPrice**: excluded at the time of the migration (2 records; problematic nested references); the current plan loads it as an `Upsert` on an all-traversal key
- CSV headers and values updated to match simplified externalIds

#### qb-billing
- **BillingTreatment**: externalId simplified to `Name` (was `Name;BillingPolicy.Name;LegalEntity.Name`)
- **BillingTreatmentItem**: externalId simplified to `Name;BillingTreatment.Name`
- **PaymentTermItem**: externalId updated from legacy `$$PaymentTerm.Name$Type` to v5 format `PaymentTerm.Name;Type`
- **GeneralLedgerAcctAsgntRule**: externalId is `Name` (names are unique in this dataset; composite key caused duplicate inserts)
- CSV references updated; `BillingPolicy.DefaultBillingTreatment` reference simplified
- **Pass 3 objectset_source fix**: BillingPolicy and BillingTreatment CSVs updated to use simplified externalId formats
- **LegalEntity**: changed to `Readonly` — qb-tax (`prepare_tax`, step 12 of `prepare_rlm_org`, runs before `prepare_billing`, step 13) is now the authoritative source for LegalEntity data; qb-billing only resolves IDs
- **SequencePolicy + SeqPolicySelectionCondition**: created via Connect API (`/connect/sequences/policy`) by `create_sequence_policies` task. The dev guide documents creating both objects through the sObject API from API 67.0; this repo has not tried that on 67.0 or later. Data sourced from `SequencePolicies.json` (policies with selection conditions inline); LegalEntity names are resolved to org IDs at task runtime. Not in SFDMU export.json.
- **BillingTreatments expanded**: Advance/Arrears pairs per legal entity region, plus a Milestone treatment (15 treatments in the current CSV)
- **LegalEntities expanded**: 7 entities in the current qb-tax CSV (US, Canada, EU, UK, Australia, Switzerland, Japan) with corresponding LegalEntyAccountingPeriod coverage (588 rows)

#### qb-tax
- **TaxTreatment**: externalId simplified to `Name` (was `Name;LegalEntity.Name;TaxPolicy.Name`)
- CSV references updated
- **LegalEntity**: now the authoritative source (was shared with qb-billing); owns all 7 entities (US, Canada, EU, UK, Australia, Switzerland, Japan) with full address data; qb-billing defers to qb-tax via Readonly

#### qb-clm
- **ObjectStateActionDefinition**: externalId simplified to `Name` (was `Name;ReferenceObject.Name`); duplicate `Name` column removed from CSV
- CSV references updated
- **ObjectStateValue / ObjectStateTransition / ObjectStateTransitionAction** (pack 193): externalId **made composite** `Name;ObjectStateDefinition.Name` (was `Name`) — the opposite direction from the simplifications above, and required: the same state/transition name recurs under different `ObjectStateDefinition` parents (e.g. `Activated` under both `Contract LifeCycle Management` and `Legal`), so a single-field `Name` Upsert silently collapsed distinct records and the plan was non-idempotent. Added the `$$Name$ObjectStateDefinition.Name` column to each CSV and the `ObjectStateDefinition.Name` traversal to each query. `ObjectStateDefinition`/`ObjectStateActionDefinition` keep single-field `Name` (already unique). The `FromState`/`ToState`/`ObjectStateTransition` lookups stay **single-field references** (Bug-4-safe); SFDMU resolves them across passes via the in-run source→target map — live-verified on df-ws-ent (ent-sb0): idempotent re-run, 24/47 records = CSV rows (no collapse), all From/To states resolve to their own definition.

#### qb-dro
- **ProductFulfillmentDecompRule**: externalId simplified to `Name`; `$$` column removed from CSV; 1 duplicate-Name pair disambiguated with SKU suffix
- **FulfillmentStepDefinition**: externalId simplified to `Name`; `$$` column removed; 2 duplicate-Name pairs disambiguated with group-name suffix
- **FulfillmentStepDependencyDef**: externalId simplified to `Name`; `$$` column removed; parent references updated to use renamed FSD Names
- **ProductFulfillmentScenario**: externalId simplified to `Name`; `$$` column removed
- **FulfillmentWorkspaceItem**: the `$$FulfillmentWorkspace.Name$FulfillmentStepDefinitionGroup.Name` column is back (todo 326), for Upsert matching on its composite key. Its pre-5.6.4 `deleteOldData: true` (auto-number Names make direct-field matching impossible) was dropped on the 5.6.4+ floor (todo 326): the all-traversal key matches
- **ProductDecompEnrichmentRule**: excluded (0 records)
- **Single plan for scratch and TSO:** The qb-dro plan uses the placeholder `__DRO_ASSIGNED_TO_USER__` in `FulfillmentStepDefinition.csv` (AssignedTo.Name), `User.csv`, and `UserAndGroup.csv` (Name). The task `insert_qb_dro_data` runs with `dynamic_assigned_to_user: true`, which queries the target org for the default user's Name and replaces the placeholder before running SFDMU.

#### qb-rates
- **PriceBookRateCard**: `deleteOldData: true` added — pre-5.6.4 record; fixed on floor (auto-number Name, all-relationship externalId `PriceBook.Name;RateCard.Name;RateCardType`)
- **RateCardEntry**: `deleteOldData: true` added — pre-5.6.4 record; fixed on floor (auto-number Name, all-relationship externalId)
- **RateAdjustmentByTier**: `deleteOldData: true` added — pre-5.6.4 record; fixed on floor (auto-number Name, all-relationship externalId)

#### qb-tax
- **TaxPolicy (Pass 2)**: queries `DefaultTaxTreatmentId` with a single-field `DefaultTaxTreatment.Name` lookup (verified live on 264, 2026-10-30), so the default treatment is set in the same update that activates the policy. The earlier failure was Bug 4: the CSV's `$$` lookup didn't match how the plan keyed the treatment. Before the fix, the query omitted the field and `activateTaxRecords.apex` set it afterwards. The script still backfills it for any policy left without one; no tracked plan relies on that since q3-tax became a product mapping (todo 210).
- **NamedCredential**: read as a `Readonly` object (`RLM_MockTax`) so `TaxEngine.MerchantCredential.DeveloperName` resolves.

#### qb-rating
- **Historical migration:** ProductUsageResourcePolicy and ProductUsageGrant were initially excluded because of traversal-key issues.
- **Current plan (todo 298):** nothing is deleted. ProductUsageResource is `Upsert` on `Product.StockKeepingUnit;UsageResource.Code`, two passes (insert missing rows as Draft with `skipExistingRecords`, then update without Status). ProductUsageResourcePolicy and ProductUsageGrant moved to the sibling plan [`qb-rating-entitlements`](../../datasets/sfdmu/qb/en-US/qb-rating-entitlements/README.md), keyed on `ProductUsageResourceId`, which `LoadSFDMUData` resolves on the target org before the load, because Upsert on the parent's composite traversal key fails on 5.8.0 (upstream #1218).

### Idempotency

The historical Release 260 verification recorded zero record-count changes across
47 objects in 10 QB data tasks on a fresh scratch org. That result does not certify
the current plans against an org with live transactional data. Since todo 298 the qb
pricing, rates and rating plans match existing rows and delete nothing, so they reload a
built org without duplicates. Live records can still lock fields: an Active or Inactive rate card entry
accepts only Status changes [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. Use the per-plan instructions and the live-org guidance linked above.

Current examples below are classified by object, because a plan can mix operations.
Consult each plan's `export.json` and README for its full object list and load sequence.

| Strategy | Objects |
|----------|---------|
| Upsert without `deleteOldData` (keys vary) | Examples: UnitOfMeasure (`UnitCode`), UsageResource (`Code`) and ProductUsageResource (`Product.StockKeepingUnit;UsageResource.Code`) in qb-rating; ProductUsageResourcePolicy and ProductUsageGrant (`ProductUsageResourceId`, resolved per org) in qb-rating-entitlements; FulfillmentWorkspace (`Name`) and FulfillmentWorkspaceItem (`FulfillmentWorkspace.Name;FulfillmentStepDefinitionGroup.Name`) in qb-dro; every qb-pricing adjustment, entry and cost object; PriceBookRateCard, RateCardEntry and RateAdjustmentByTier in qb-rates |
| Upsert with `deleteOldData: true` (deletes before loading) | None in the qb plans, nor in mfg-dro (todo 111) |

### Known limitations (v5)

The observations below are from the historical migration run, not a current
failure report or excluded-object inventory. In particular, the rating policy
and grant objects are now included as described above. Check the current plan
and its README before deciding which objects need separate handling.

- **FulfillmentStepDefinition**: 9/17 records fail to insert due to unresolved polymorphic `AssignedTo` references (`User`/`Group`) and missing `IntegrationProviderDef` records. These are data dependency issues, not SFDMU bugs.
- **FulfillmentStepDependencyDef**: 10/13 records depend on the missing FSD records above.
- **ObjectStateActionDefinition**: `legalS2` failed to insert (missing `SalesforceContractsCustomAction` reference target). 10/11 records succeeded. The plan no longer ships `legalS2` (todo 346).
- **Objects excluded in that historical run:** PricebookEntryDerivedPrice, ProductUsageResourcePolicy, ProductUsageGrant, ProductDecompEnrichmentRule, ProductComponentGrpOverride, ProductRelComponentOverride.

### Bug 5 — Composite `externalId` with traversal fields failed for upsert matching (discovered 2026-04-02; FIXED in 5.6.4)

> **Fixed on the enforced 5.6.4+ floor** (the 5.6.4 release, commit `50be987`, `_getNestedRecordFieldValue`; source-verified). Upsert now matches on all-traversal composite externalIds. The section below is the **pre-5.6.4 behavior** and the workaround the shipped plans still carry until the gated `sfdmu-v5-optimization` migration. **For new plans on 5.6.4+, use `Upsert` — do not add `deleteOldData: true` for this reason.**

**Problem (pre-5.6.4):** When `externalId` used `;`-delimited traversal fields (e.g. `FulfillmentWorkspace.Name;FulfillmentStepDefinitionGroup.Name`), SFDMU could not match source CSV rows to existing target records for upsert. Each run inserted new records instead of updating existing ones, even when:
- The traversal fields were included in the SOQL query
- A `$` composite key column was present in the CSV with matching values
- The target org had records with identical parent lookup values

**Discovered on:** `FulfillmentWorkspaceItem` — externalId `FulfillmentWorkspace.Name;FulfillmentStepDefinitionGroup.Name`. Pre-5.6.4 SFDMU inserted 7 new records on every run instead of matching the 7 existing (record count grew 7 → 14 → 21 → 28 across runs).

**Root cause (pre-5.6.4):** SFDMU's upsert matching engine could not resolve composite keys composed entirely of relationship-traversal fields against target org data. 5.6.4's `_getNestedRecordFieldValue` fix (commit `50be987`) resolves this.

**Historical workaround:** `deleteOldData: true` bypassed matching for objects
whose logical key used parent lookups. No qb plan carries it any more: qb-rating and qb-rates
dropped it in todo 298, and qb-dro's `FulfillmentWorkspaceItem` in todo 326. mfg-dro dropped its
copy in todo 111.

**Current rule (5.6.4+):** Use `Upsert` for all-traversal composite externalIds — matching works. Reserve `deleteOldData: true` for a concrete *current* reason + explicit approval, not this (now-fixed) bug.

### Bug 4 — a `$$` lookup reference column that doesn't match its parent's key (discovered 2026-04-02, narrowed 2026-11-03)

**Problem:** `$$` composite key notation works for primary record matching (externalId ↔ `$$` CSV column). As a lookup reference column it resolves only when its parts are exactly the parent object's `externalId` in the same pass. It fails when the reference is self-referential, or when the parent is keyed differently.

**Discovered on:** `ProductComponentGroup.ParentGroup.$$Code$ParentProduct.StockKeepingUnit` (self-referential) — SFDMU ran 3 passes but left all `ParentGroupId` fields null. MissingParentRecordsReport showed anonymized hashes instead of resolved records.

**Fix applied:** Replaced composite `ParentGroup.$$Code$ParentProduct.StockKeepingUnit` with simple `ParentGroup.Code`, changed externalId from `Code;ParentProduct.StockKeepingUnit` to `Code` (unique in this dataset). After fix, all 7 nested parent group assignments resolved correctly.

**Rule:** For a self-reference, use a simple single-field reference. For a cross-object reference, either do the same or key the parent on exactly the `$$` parts, declared in the same pass.

**Narrowed 2026-11-03 (todo 325).** This section used to say cross-object `$$` lookups fail too. That was inferred from the self-referential case, not observed. On built orgs, a cross-object `$$` lookup whose parts are exactly the parent's `externalId` loads correctly: qb-pricing's `Pricebook2.$$Name$IsStandard` and `ProductSellingModel.$$Name$SellingModelType`, qb-rates' `RateCardEntry.$$…` (128 RABT, none with a null entry) and qb-billing's `AccountingPeriod.$$Name$FinancialYear` (588 rows, none null). What fails is a self-reference, or a `$$` lookup whose parts don't match how the plan keys the parent (the TaxPolicy case below). `scripts/ai/check_sfdmu_layering.py` flags both.

### Validation and Fixing Tools

The project includes `scripts/validate_sfdmu_v5_datasets.py` for validating and fixing SFDMU v5 compliance issues:

**Validation Only:**

```bash
python scripts/validate_sfdmu_v5_datasets.py
python scripts/validate_sfdmu_v5_datasets.py --dataset datasets/sfdmu/qb/en-US/qb-billing
```

**Automatic Fixes:**

```bash
# Fix empty CSV headers
python scripts/validate_sfdmu_v5_datasets.py --fix-headers

# Fix missing composite key columns
python scripts/validate_sfdmu_v5_datasets.py --fix-composite-keys

# Fix all issues
python scripts/validate_sfdmu_v5_datasets.py --fix-all

# Dry-run to preview changes
python scripts/validate_sfdmu_v5_datasets.py --fix-all --dry-run
```

**Recent Fixes Applied:**

- **qb-billing/export.json**: PaymentTermItem externalId updated from legacy `$$PaymentTerm.Name$Type` to v5 format `PaymentTerm.Name;Type`
- **qb-billing/GeneralLedgerAcctAsgntRule.csv**: externalId reverted to `Name` — composite key `Name;LegalEntity.Name` broke SFDMU upsert matching and caused duplicate inserts
- **qb-billing/objectset_source/object-set-3/**: Updated Pass 3 CSVs to use simplified BillingTreatment externalId (`Name` only, not composite)
- **Empty CSV headers added**: GeneralLedgerJrnlEntryRule, ProductQualification, ProductDisqualification, ProductCategoryQualification, ProductCategoryDisqualification, CostBook, CostBookEntry

## Original composite key optimizations

### qb-pcm
- **ProductSellingModelOption** externalId includes `ProductSellingModel.SellingModelType`.
- Query includes `Product2.StockKeepingUnit`, `ProductSellingModel.Name`, and `ProductSellingModel.SellingModelType`.

### qb-pricing
- **PriceAdjustmentTier** externalId uses full composite key with `;` delimiters.
- **AttributeBasedAdjustment**, **BundleBasedAdjustment**: composite keys include all distinguishing fields.

### qb-billing
- **AccountingPeriod** externalId uses `Name;FinancialYear`.
- **LegalEntyAccountingPeriod** externalId uses `Name`.
- **PaymentTermItem** externalId uses `PaymentTerm.Name;Type` (v5 format); matching `$$PaymentTerm.Name$Type` column remains in the CSV.

### qb-rates
- **RateCard** externalId uses `Name;Type` with `$$Name$Type` in CSV.
- **RateCardEntry** externalId uses full composite key with matching `$$` column in CSV.
- **RateAdjustmentByTier** externalId includes `LowerBound;UpperBound` for uniqueness.

## Notes
- These updates focus on QB datasets referenced by `cumulusci.yml`.
- Decision tables and expression sets: SFDMU data plans for activating/deactivating them have been removed; use CCI tasks `manage_decision_tables` and `manage_expression_sets` instead.
- The separate **qb-dro_scratch** data plan has been removed; use the single **qb-dro** plan with dynamic AssignedTo user.
- If you want similar composite key hardening for non-QB datasets (q3, multicurrency, accounting, etc.), call that out and the same approach can be extended.

## Export → Re-import (roundtrip) without post-process?

**Use the processed folder for re-import.** Raw SFDMU extraction writes one CSV per object with the columns from the SOQL query (including relationship traversals like `Product2.StockKeepingUnit`, `ProductSellingModel.Name`) but **does not** write the `$$` composite key column (e.g. `$$Product2.StockKeepingUnit$ProductSellingModel.Name$ProductSellingModel.SellingModelType`). In v5, Upsert uses that `$$` column to match existing records; without it, re-import creates duplicates. The post-process script builds the `$$` columns from the extracted relationship columns and aligns headers (including fixing BOM/quoted headers from extraction). So:

- **Re-import as a new data plan:** Use the **processed** output (e.g. `extractions/qb-pcm/<timestamp>/processed/`), not the raw extraction folder. Point SFDMU at the processed directory (and its copy of `export.json`) as the plan path.
- **Standard SFDMU only (no post-process):** There is no supported way in SFDMU v5 to get a roundtrip-safe export that can be re-imported as-is when the plan uses composite `externalId`s. Options are: (1) run post-process after extract (recommended), (2) change the plan to single-field externalIds where possible (loses composite uniqueness), or (3) use `deleteOldData: true` for that object so each run deletes and reinserts (no matching, not idempotent for record identity). SFDMU does not currently add the `$$` column during export.

## Data Management tasks and flows

Extract and idempotency tasks are grouped in CumulusCI for convenience:

- **Data Management - Extract:** Tasks `extract_qb_*_data` (qb-pcm, qb-pricing, …). Each task runs the post-processor by default so output in `<timestamp>/processed/` is re-import-ready. The extract task and post-process script are **plan-agnostic**: each task uses its `pathtoexportjson` from `cumulusci.yml` (e.g. qb-rating → `datasets/sfdmu/qb/en-US/qb-rating`), and the standard shape/locale/plan layout writes to `datasets/sfdmu/extractions/<plan_name>/<timestamp>/`. Other plan depths need an explicit `extractions_base_dir` (or full `output_dir`); see the [data-plan directory guidance](../guides/data-plans.md#data-plan-directory-structure). Single-pass (flat `objects`) and multi-pass (`objectSets`) export.json formats are supported. Other data shapes (e.g. mfg) use the same pattern: place plans under `datasets/sfdmu/<shape>/<locale>/<plan-name>/` (e.g. `mfg/en-US/mfg-pcm`) and add matching anchors and tasks; the same tooling applies. List with `cci task list --group "Data Management - Extract"`.
- **Data Management - Idempotency:** Tasks `test_qb_*_idempotency` for the same plans. Each loads the plan twice and asserts no record count increase. Options: `use_extraction_roundtrip` (when true, second run uses extract → post-process → load from processed); `persist_extraction_output` (when true with roundtrip, write extraction to `extractions/<plan>/<timestamp>` instead of temp). qb-pcm idempotency uses both by default. List with `cci task list --group "Data Management - Idempotency"`.

**Flows:** `cci flow run run_qb_extracts --org <org>` runs all extract tasks; `cci flow run run_qb_idempotency_tests --org <org>` runs all idempotency tests. See the generated [task reference](../../skills/cci-orchestration/references/tasks-reference.md) and [flow reference](../../skills/cci-orchestration/references/flows-reference.md) for data management commands.
