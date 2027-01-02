# qb-pcm Data Plan

SFDMU data plan for QuantumBit (QB) Product Catalog Management (PCM). Creates the full product catalog including attribute definitions, picklists, product classifications, products, selling models, component groups, bundle relationships, catalogs, categories, qualifications, and attribute scopes.

> **Product images live here (todo 336).** `Product2.csv` carries each product's `DisplayUrl`. A separate qb-product-images plan used to set them after this one, so any reload of this plan alone blanked 155 images; it is retired and its URLs are in this CSV. 'QuantumBit - OmniRack DC42 Series' (`PROD-455868158`) now uses `/resource/powerswerve` (todo 409); an org built before that change keeps the missing `/resource/omniserver` until it gets the one-record `DisplayUrl` update in [product-catalog-modeling → Product images](../../../../../skills/product-catalog-modeling/references/selling-models-and-lifecycle.md#product-images).

> **A load that fails partway needs cleanup, not just a reload (todo 330).** When a parent row is rejected, SFDMU still inserts the children that look it up, with that lookup blank. Several lookups in this plan are create-only, so a reload can't set them: `ProductAttributeDefinition` and `ProductClassificationAttr` `AttributeCategoryId`, `ProductRelatedComponent` `ChildProductId` and `ParentSellingModelId`, and `ProductSellingModelOption` `ProrationPolicyId` (the full list is in the sfdmu-data-plans skill, [*Reloading a Plan Into a Live Org*](../../../../../skills/sfdmu-data-plans/references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org)). Fix the cause, delete the children that run inserted with the lookup blank where the CSV has a value, then reload. Check the result with `skills/sfdmu-data-plans/scripts/sfdmu_product_view.py`.

- **Unit-of-measure classes load Draft** (the platform creates a class only in Draft), and the declaration has `skipExistingRecords: true`. `activate_rating_records` (in `prepare_rating`) activates them; without the skip, a later reload of this plan sent `Status=Draft` and reverted the active classes (measured on qb/ja). The cost is that a correction to an existing class's other fields doesn't land on a reload of this plan; qb-rating's pass 2 corrects the classes it carries.

## CCI Integration

### Flow: `prepare_product_data`

This plan is executed as **step 2** of the `prepare_product_data` flow (when `qb=true`).

| Step | Task                                | Description                                |
|------|-------------------------------------|--------------------------------------------|
| 2    | `insert_quantumbit_pcm_data`        | Runs this SFDMU plan (single pass)         |

One pass is enough. An insert copies `AttributeNameOverride` and `IsRequired` (measured on another plan) and, by trace, `DefaultValue`, `Description` and `HelpText` from the attribute
definition onto a classification attribute, and every row here carries the definition's own value (or the definition sets none), so
nothing needs a second, update pass (`product-catalog-loading` -> `plan-loading.md`, fact (a)).
Measured on a fresh one-pass 264 ent-sb0 scratch build [Measured: 2026-11-23, 264]: 36 of 36 `ProductClassificationAttr` rows match
`ProductClassificationAttr.csv` (`python skills/product-catalog-loading/scripts/check_classification_attrs.py --target-org <sf_alias>`).
Rerun that check after changing `ProductClassificationAttr.csv` or `AttributeDefinition.csv`, and on a non-zero exit follow `product-catalog-loading` -> `plan-loading.md` step 5.

### Task Definition

```yaml
insert_quantumbit_pcm_data:
  class_path: tasks.rlm_sfdmu.LoadSFDMUData
  options:
    pathtoexportjson: "datasets/sfdmu/qb/en-US/qb-pcm"
    ignore_row_errors_for:
      ProrationPolicy: "duplicate value found"   # expected: create-only object, platform-seeded; see cumulusci.yml
    ignore_dropped_fields: ["AttributePicklist.Code"]   # enterprise scratch orgs lack it
```

## Data Plan Overview

The plan uses a **single SFDMU pass** with no Apex activation required. The `export.json` defines 28 object entries; 2 of them (ProductComponentGrpOverride and ProductRelComponentOverride) carry `"excluded": true` and are not processed by SFDMU, so 26 objects are inserted/upserted in dependency order within a single object set.

```
Single Pass (SFDMU)
─────────────────────────────────────────────
Upsert all 28 objects in dependency order
(attributes, classifications, products,
 selling models, bundles, catalogs)
```

### Objects

| #  | Object                        | Operation | External ID                                                                                           | Records |
|----|-------------------------------|-----------|-------------------------------------------------------------------------------------------------------|---------|
| 1  | AttributePicklist             | Upsert    | `Name`                                                                                                | 25      |
| 2  | AttributePicklistValue        | Upsert    | `Code`                                                                                                | 87      |
| 3  | UnitOfMeasureClass            | Upsert    | `Code`                                                                                                | 5       |
| 4  | UnitOfMeasure                 | Upsert    | `UnitCode`                                                                                            | 12      |
| 5  | AttributeDefinition           | Upsert    | `Code`                                                                                                | 39      |
| 6  | AttributeCategory             | Upsert    | `Code`                                                                                                | 18      |
| 7  | AttributeCategoryAttribute    | Upsert    | `AttributeCategory.Code;AttributeDefinition.Code`                                                     | 34      |
| 8  | ProductClassification         | Upsert    | `Code`                                                                                                | 18      |
| 9  | ProductClassificationAttr     | Upsert    | `Name`¹                                                                                               | 36      |
| 10 | Product2                      | Upsert    | `StockKeepingUnit`                                                                                    | 314     |
| 11 | ProductAttributeDefinition    | Upsert    | `AttributeDefinition.Code;Product2.StockKeepingUnit`                                                  | 17      |
| 12 | ProductSellingModel           | Upsert    | `Name;SellingModelType`                                                                               | 10      |
| 13 | ProrationPolicy               | Upsert    | `Name`                                                                                                | 1       |
| 14 | ProductSellingModelOption     | Upsert    | `Product2.StockKeepingUnit;ProductSellingModel.Name;ProductSellingModel.SellingModelType`              | 268     |
| 15 | ProductRampSegment            | Upsert    | `Product.StockKeepingUnit;ProductSellingModel.SellingModelType;SegmentType`                            | 6       |
| 16 | ProductRelationshipType       | Upsert    | `Name`                                                                                                | 4       |
| 17 | ProductComponentGroup         | Upsert    | `Code`                                                                                                | 109     |
| 18 | ProductRelatedComponent       | Upsert    | `ChildProductClassification.Code;ChildProduct.StockKeepingUnit;ParentProduct.StockKeepingUnit;ProductComponentGroup.Code;ProductRelationshipType.Name` | 234 |
| 19 | ProductComponentGrpOverride   | Upsert    | `Name`                                                                                                | 0 (excluded) |
| 20 | ProductRelComponentOverride   | Upsert    | `ProductRelatedComponent.Name;OverrideContext.StockKeepingUnit`                                       | 0 (excluded) |
| 21 | ProductCatalog                | Upsert    | `Code`                                                                                                | 3       |
| 22 | ProductCategory               | Upsert    | `Code`                                                                                                | 18      |
| 23 | ProductCategoryProduct        | Upsert    | `ProductCategory.Code;Product.StockKeepingUnit`                                                       | 101      |
| 24 | ProductQualification          | (default) | `Name`                                                                                                | 0       |
| 25 | ProductDisqualification       | (default) | `Name`                                                                                                | 0       |
| 26 | ProductCategoryDisqual        | (default) | `Name`                                                                                                | 0       |
| 27 | ProductCategoryQualification  | (default) | `Name`                                                                                                | 0       |
| 28 | ProdtAttrScope                | (default) | `Name`                                                                                                | 3       |

¹ ProductClassificationAttr is keyed on `Name` alone, not on its three relationships (`ProductClassification`, `AttributeDefinition`, `AttributeCategory`). Keyed on those three, it would stop the load of its child `ProductAttributeDefinition`, which has no `ProductClassification` relationship: SFDMU stops a child that lacks one of the relationships its parent's key is made of, when that key holds only relationship fields (upstream issue [#1218](../../../../../skills/sfdmu-data-plans/references/v5-bugs.md#1218--a-composite-parent-key-of-relationship-fields-only)).

**Note:** Objects 19-20 and 24-27 have empty CSVs (0 data records) and serve as placeholders for future data. Objects 19-20 carry `"excluded": true` in `export.json`, so SFDMU does not process them (their CSVs are 0-byte). Objects 24-27 do not specify an `operation` in `export.json`, so SFDMU uses the default behavior.

## Key Object Groups

### Attributes (Objects 1-7)

Attribute infrastructure: picklists with values, definitions with data types, categories for grouping, and the junction object (`AttributeCategoryAttribute`) linking categories to definitions.

### Product Classifications (Objects 8-9)

Hierarchical product classification tree (`ParentProductClassificationId` self-reference) with classification-level attribute assignments (`ProductClassificationAttr`). Currently all 18 records are root-level (no parent set), but the schema supports nesting. Classifications include `PC-QB-DB` (QuantumBit Database) and `PC-QB-SERVICES` (Services) for product grouping.

### Products and Selling Models (Objects 10-15)

Core product records (313 products) with product-level attribute overrides, 10 selling models (Evergreen, Term, One-Time variants), proration policy, selling model assignments per product, and ramp segments.

**Weekly and N-term billing example (todo 254).** `Term Weekly` (Term-Defined, 1, `PricingTermUnit` `Weekly`) is sold on one product, `TEST-SUB` (QuantumBit Subscription), beside its monthly and annual models; `qb-pricing` prices it at USD 7 a week. N-term billing has no catalog record: it is the quote line's or order product's `BillingTerm`, the number of billing periods one billing period item covers (default 1) [Help: `ind.billing_multiple_term_billing`]. To show both, quote `TEST-SUB` on Term Weekly with `BillingFrequency` `Weekly`, a `PeriodBoundary`, and a `BillingTerm`. Measured on a fresh 264 build with billing (2026-11-28, Place Sales Transaction, USD): a 12-week line priced at 84; after order activation each line had one billing schedule with `BillingTermUnit` `Week`, 7 a period with `BillingTerm` 1 and 28 with `BillingTerm` 4. Neither line needed a billing treatment of its own, since the frequency equals the pricing term (`billing-setup`, Quick Rule 3). A weekly line can't later change to or from another frequency [Help: `ind.billing_frequency_change_flow_impact`].

Known limitations: `skills/usage-consumption/scripts/build_quote_to_asset.py --billing-frequency` and the transaction harness's term units don't offer Weekly yet, so a weekly quote is placed through the API or the UI.

### Bundles and Components (Objects 16-18)

Product bundle structure: relationship types define roles (e.g., "Bundle to Bundle Component"), component groups organize child products within a parent, and `ProductRelatedComponent` maps the actual parent-child relationships with quantities, sequences, and pricing inclusion rules.

The deepest chain in this plan is the **QuantumBit - OmniRack DC42 Series**
bundle (`PROD-455868158`): `PROD-455868158` (OmniRack DC42 Series) →
`PROD-1008704562` (Network Fabric) → `PROD-356310368`
(Aggregation/Spine Switches) → `PROD-1472536093` (128x 100GbE Spine) →
`PROD-384361183` (Generic Component B) → `PROD-1956857281` (Kensington Lock
Anchor). The first five are `Type=Bundle` in `Product2.csv`; the last is a
plain leaf product, not itself a bundle. That is **5 bundle levels** — two
past the PCM `MaxBundleDepth` org value's default of 3, and exactly the
value every scratch shape here sets (see `orgs/README.md`). Every scratch org definition
with a `features` array (every `orgs/*.json` and `orgs/internal/*.json`,
plus `config/project-scratch-def.json` — **not** `orgs/tfid/*.json`, which
are template pointers with no `features` array; see below) sets
`MaxBundleDepth:5` so this bundle loads in full; see
`skills/troubleshooting/references/data-and-deploy-errors.md` → **SFDMU Data Loading Errors** for
the failure mode and live-verification evidence if it loads short on an org
not provisioned from this repo. A build from a `tso`/`pde` TFID template is
**not** covered by this mechanism — whether that template's source org
itself has `MaxBundleDepth` raised is unverified; if a TSO/PDE build hits
this error, that is the first thing to check. (`QB-QRack-750`, documented
above under **Self-Referencing Objects**, is a *flat* bundle — its depth is
2, not 5; its "2-level hierarchy" there refers to `ProductComponentGroup`
nesting, a separate concept from the `ProductRelatedComponent`
product-to-product nesting `MaxBundleDepth` governs.)

### Catalogs and Categories (Objects 21-23)

Product catalog structure with categories (supporting hierarchy via `ParentCategoryId`) and product-to-category assignments. One self-reference exists: "Network Adapter" (`ParentCategory.Code = PCIe`).

## Self-Referencing Objects (Hierarchy Concerns)

Three objects in this plan have self-referential parent lookups:

### ProductComponentGroup (`ParentGroupId` -> ProductComponentGroup)

The QB-QRack-750 bundle has a **2-level hierarchy** of component groups:

| Level 1 (root)            | Level 2 (children)                           |
|---------------------------|----------------------------------------------|
| Computing                 | Processor, Cooling                           |
| PCIe                      | GPUs, I/O, Networking                        |
| Storage                   | Hard Drives, Solid State Drives              |

All other products (QB-BDL-R750, QB-BDL-SRVC, QB-BDL-STND, QB-COMPLETE) have flat (1-level) component groups with no parent.

**Validated (2026-04-02):** SFDMU handles the self-referential hierarchy correctly using `ParentGroup.Code` as a simple field reference with `externalId: "Code"`. SFDMU detects the self-reference and runs multiple passes internally (Pass 1: insert all records, Pass 2+: update parent group assignments). See Bug 4 in the changelog below for details on the fix that was required.

### ProductClassification (`ParentProductClassificationId` -> ProductClassification)

Currently **all 18 records are root-level** (no `ParentProductClassification.Code` set). No multi-pass issue today, but adding child classifications in the future would create the same hierarchy concern.

### ProductCategory (`ParentCategoryId` -> ProductCategory)

One self-reference: "Network Adapter" has `ParentCategory.Code = PCIe`. Single-level nesting. SFDMU should handle this automatically.

## Polymorphic Fields

Two objects use **polymorphic lookups** via the `$ObjectType` syntax. The `OverrideContextId` field is polymorphic, meaning it can point to different Salesforce object types. SFDMU handles this by specifying the target type in the field name (e.g., `OverrideContextId$Product2`) and filtering with `WHERE OverrideContext.Type = 'Product2'`.

### Schema (confirmed via org describe)

| Object                        | Field               | Polymorphic Targets     |
|-------------------------------|---------------------|-------------------------|
| ProductComponentGrpOverride   | `OverrideContextId` | **Product2, Promotion** |
| ProductRelComponentOverride   | `OverrideContextId` | **Product2, Promotion** |

### Current Coverage

The plan currently only handles the **Product2** polymorphic type:

```json
// ProductComponentGrpOverride (Object 19)
"query": "SELECT ... OverrideContextId$Product2 FROM ProductComponentGrpOverride WHERE OverrideContext.Type = 'Product2'"
"externalId": "Name"

// ProductRelComponentOverride (Object 20)
"query": "SELECT ... OverrideContextId$Product2 FROM ProductRelComponentOverride WHERE OverrideContext.Type = 'Product2'"
"externalId": "ProductRelatedComponent.Name;OverrideContext.StockKeepingUnit"
```

Both CSVs are currently **empty (0 records)**.

### Missing Coverage: Promotion

The `Promotion` polymorphic type is **not covered** by this plan. To support Promotion-based overrides, additional object entries would be needed:

```json
// ProductComponentGrpOverride for Promotion context
{
  "query": "SELECT Id, IsExcluded, MaxBundleComponents, MinBundleComponents, Name, OverrideContextId$Promotion FROM ProductComponentGrpOverride WHERE OverrideContext.Type = 'Promotion'",
  "operation": "Upsert",
  "externalId": "Name"
}

// ProductRelComponentOverride for Promotion context
{
  "query": "SELECT DoesBundlePriceIncludeChild, Id, IsComponentRequired, IsDefaultComponent, IsExcluded, IsQuantityEditable, MaxQuantity, MinQuantity, Name, OverrideContextId$Promotion, ProductRelatedComponentId, Quantity, QuantityScaleMethod, UnitOfMeasureId FROM ProductRelComponentOverride WHERE OverrideContext.Type = 'Promotion'",
  "operation": "Upsert",
  "externalId": "ProductRelatedComponent.Name;OverrideContext.Name"
}
```

**Note:** The `externalId` for Promotion-context overrides would need to use `OverrideContext.Name` (Promotion Name) instead of `OverrideContext.StockKeepingUnit` (which is Product2-specific). The exact external ID strategy for Promotion overrides needs to be determined based on which Promotion fields provide a portable unique key.

### Plan for Full Polymorphic Support

To support all polymorphic variations of `OverrideContextId`, the plan needs:

1. **One SFDMU object entry per polymorphic type per object** — each with its own `$ObjectType` suffix, `WHERE` filter, and type-appropriate `externalId`
2. **Separate CSV files per type** — SFDMU's `useSeparatedCSVFiles` or manual file naming to keep Product2-based and Promotion-based overrides in separate CSVs
3. **Portable external IDs per type** — `OverrideContext.StockKeepingUnit` for Product2, `OverrideContext.Name` (or another portable field) for Promotion
4. **Extraction support** — the extraction queries must also include the polymorphic type filter to produce clean, type-specific CSVs

## Composite External IDs

Several objects use multi-field composite external IDs for idempotent matching:

| Object                      | Composite Key                                                         | CSV `$$` Column |
|-----------------------------|-----------------------------------------------------------------------|-----------------|
| AttributeCategoryAttribute  | `AttributeCategory.Code;AttributeDefinition.Code`                     | Yes             |
| ProductClassificationAttr   | `Name`¹ (not composite)                                               | No              |
| ProductAttributeDefinition  | `AttributeDefinition.Code;Product2.StockKeepingUnit`                  | Yes             |
| ProductSellingModel         | `Name;SellingModelType`                                               | Yes             |
| ProductSellingModelOption   | `Product2.StockKeepingUnit;ProductSellingModel.Name;ProductSellingModel.SellingModelType` | Yes |
| ProductRampSegment          | `Product.StockKeepingUnit;ProductSellingModel.SellingModelType;SegmentType` | Yes        |
| ProductComponentGroup       | `Code`                                                                | No (simplified) |
| ProductRelatedComponent     | 5-field composite (Classification, Child, Parent, Group, RelType)     | Yes             |
| ProductCategoryProduct      | `ProductCategory.Code;Product.StockKeepingUnit`                       | Yes             |

Objects with composite external IDs include a `$$` column in their CSV for SFDMU matching (e.g., `$$AttributeCategory.Code$AttributeDefinition.Code`). Several CSVs also include nested `$$` columns for parent lookup resolution (e.g., `ProductSellingModel.$$Name$SellingModelType`).

## Portability

All external IDs use portable, human-readable fields:

- **Code** fields: `AttributePicklistValue.Code`, `UnitOfMeasure.UnitCode`, `AttributeDefinition.Code`, `AttributeCategory.Code`, `ProductClassification.Code`, `ProductCatalog.Code`, `ProductCategory.Code`, `ProductComponentGroup.Code`
- **StockKeepingUnit**: Used for all Product2 references
- **Name** fields: `AttributePicklist.Name`, `ProductSellingModel.Name`, `ProrationPolicy.Name`, `ProductRelationshipType.Name` — all human-readable (not auto-numbered)
- **DeveloperName**: `AttributeDefinition.DeveloperName` (human-readable)

No auto-numbered Name fields are used in this plan. All `Name`-based external IDs contain descriptive, stable values that are consistent across orgs.

## Dependencies

This plan has **no upstream dependencies** — it is the first plan loaded in the `prepare_rlm_org` flow.

This plan is a prerequisite for:

- **qb-pricing** — References Product2 (SKU), ProductSellingModel (Name;SellingModelType), ProrationPolicy, AttributeDefinition
- **qb-rating** — References Product2 (SKU), UnitOfMeasure, UnitOfMeasureClass
- **qb-rates** — References Product2 (SKU) created here
- **qb-tax** — Updates Product2 `TaxPolicyId` on records created here
- **qb-billing** — Updates Product2 `BillingPolicyId` on records created here
- **qb-dro** — Updates Product2 DRO fields on records created here

## File Structure

```
qb-pcm/
├── export.json                          # SFDMU data plan (single pass, 28 objects)
├── README.md                            # This file
│
│  Source CSVs — Attribute Infrastructure
├── AttributePicklist.csv                # 25 records
├── AttributePicklistValue.csv           # 87 records
├── AttributeDefinition.csv              # 39 records
├── AttributeCategory.csv                # 18 records
├── AttributeCategoryAttribute.csv       # 34 records
│
│  Source CSVs — Units of Measure
├── UnitOfMeasureClass.csv               # 5 records
├── UnitOfMeasure.csv                    # 12 records
│
│  Source CSVs — Classifications
├── ProductClassification.csv            # 18 records
├── ProductClassificationAttr.csv        # 36 records
│
│  Source CSVs — Products and Selling Models
├── Product2.csv                         # 314 records
├── ProductAttributeDefinition.csv       # 17 records
├── ProductSellingModel.csv              # 10 records
├── ProrationPolicy.csv                  # 1 record
├── ProductSellingModelOption.csv        # 268 records
├── ProductRampSegment.csv               # 6 records
│
│  Source CSVs — Bundles and Components
├── ProductRelationshipType.csv          # 4 records
├── ProductComponentGroup.csv            # 109 records
├── ProductRelatedComponent.csv          # 234 records
├── ProductComponentGrpOverride.csv      # 0 records (excluded in export.json)
├── ProductRelComponentOverride.csv      # 0 records (excluded in export.json)
│
│  Source CSVs — Catalogs and Categories
├── ProductCatalog.csv                   # 3 records
├── ProductCategory.csv                  # 18 records
├── ProductCategoryProduct.csv           # 101 records
│
│  Source CSVs — Qualifications (placeholders)
├── ProductQualification.csv             # 0 records (placeholder)
├── ProductDisqualification.csv          # 0 records (placeholder)
├── ProductCategoryDisqual.csv           # 0 records (placeholder)
├── ProductCategoryQualification.csv     # 0 records (placeholder)
│
│  Source CSVs — Attribute Scopes
├── ProdtAttrScope.csv                   # 3 records
│
│  SFDMU Runtime (gitignored)
├── source/                              # SFDMU-generated source snapshots
└── target/                              # SFDMU-generated target snapshots
```

## Extraction

```bash
cci task run extract_qb_pcm_data --org <your-org>
```

This task is in the **Data Management - Extract** group. To run all QB extract tasks: `cci flow run run_qb_extracts --org <org>`. To run all idempotency tests (including qb-pcm): `cci flow run run_qb_idempotency_tests --org <org>`.

Extracted CSVs are written to a timestamped directory under `datasets/sfdmu/extractions/qb-pcm/`. **The extract task runs the post-processor by default**, so re-import-ready CSVs (with `$$` composite key columns) are in `<timestamp>/processed/`. To re-process an existing extraction manually:

```bash
python3 scripts/post_process_extraction.py <extraction-dir> datasets/sfdmu/qb/en-US/qb-pcm --output-dir <output-dir>
```

To get only raw SFDMU output (no post-process), run the task with `-o run_post_process false`.

The idempotency task uses this flow (load → extract → post-process → load from processed) when `use_extraction_roundtrip` is true (the default for `test_qb_pcm_idempotency`; from CLI use `-o use_extraction_roundtrip true`). With `persist_extraction_output: true` (default for qb-pcm), extraction and processed output are kept in `datasets/sfdmu/extractions/qb-pcm/<timestamp>/` when the roundtrip ends. To validate that extracted data can be re-imported without creating duplicates, run the idempotency task as-is.

## Idempotency

This plan should be idempotent via SFDMU's Upsert operation with composite external IDs. Re-running on an org that already has the data should match all existing records and leave them untouched (zero new inserts).

**SFDMU v5 composite key notation:** Objects with multi-component `externalId` (e.g. `Name;SellingModelType`) require a `$$` column in the CSV for idempotent matching: column name uses `$` between components (e.g. `$$Name$SellingModelType`), values use `;` (e.g. `Evergreen Monthly;Evergreen`). The qb-pcm source CSVs include these columns. To verify idempotency, run:

```bash
cci task run test_qb_pcm_idempotency --org <your-org>
```

That task runs the load twice and fails if any object's record count increases on the second run. By default it uses **extraction roundtrip**: the second run loads from post-processed extracted data (extract → post-process → load), validating that extracted data is v5 re-import ready. To test idempotency from source only (no extraction), run with `use_extraction_roundtrip: false` (e.g. `-o use_extraction_roundtrip false`).

**Validated (2026-04-02)** — idempotency confirmed against rlmtrialtest (260 org). All 26 processed objects pass with zero record count increase on second run (the 2 excluded objects, ProductComponentGrpOverride and ProductRelComponentOverride, are not processed).

## Schema Validation Notes

- **Configured API Version**: `68.0` (Release 264)
- **Last live validation (2026-04-02)**: against rlmtrialtest org (Release 260); 264 re-validation pending (no 264 run yet)
- Self-referencing objects: ProductComponentGroup hierarchy validated — SFDMU handles multi-pass automatically with simple `ParentGroup.Code` reference
- ProductCategory self-reference (Network Adapter → PCIe) validated
- ProductClassification: all 18 records are root-level (no hierarchy yet)
- `AttributePicklist.Code` is kept: TSO builds require it, and it holds the picklist's name.
  Default builds don't have the field (no B2B Commerce), and SFDMU skips the column there.
- Not carried (todo 345): the fields 264 derives and never lets a load write:
  `ProductCategoryProduct.CatalogId` and `ProductRelatedComponent.ChildProductRole`,
  `ParentProductRole` and `UnitOfMeasureId`.
- `Product2.CanRamp` is kept although 264 doesn't let a load write it. On one 264 qb build the
  products with `CanRamp` true were exactly those with a `ProductRampSegment` row (the four the CSV
  marks true); how the platform sets it was not verified, so the column stays as the plan's intent.

## External ID / Composite Key Analysis (Confirmed via Org Describe)

### Schema-Enforced Unique Fields

The following fields have `isUnique=true` in the 260 schema — the platform guarantees no duplicates:

| Object                  | Field  | isUnique | isIdLookup | Current ExternalId Uses It? |
|-------------------------|--------|----------|------------|------------------------------|
| AttributePicklistValue  | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| UnitOfMeasureClass      | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| AttributeDefinition     | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| AttributeCategory       | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| ProductClassification   | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| ProductComponentGroup   | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`) — simplified from composite |
| ProductCatalog          | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |
| ProductCategory         | `Code` | **Yes**  | Yes        | ✅ Yes (`Code`)              |

### ProductComponentGroup — Simplified (2026-04-02)

`ProductComponentGroup.Code` is **schema-enforced unique**. The externalId was simplified from `Code;ParentProduct.StockKeepingUnit` to just `Code`. This also resolved Bug 4 (see Changelog) — the self-referential `ParentGroup` lookup could not use `$$` composite notation.

### Fields NOT Schema-Unique but Used as ExternalId

| Object                  | Current ExternalId      | isUnique | isIdLookup | Risk    |
|-------------------------|-------------------------|----------|------------|---------|
| Product2                | `StockKeepingUnit`      | No*      | No*        | OK — see note |
| AttributePicklist       | `Name`                  | No       | Yes        | Low — manually managed |
| ProductRelationshipType | `Name`                  | No       | Yes        | Low — 4 records |
| ProrationPolicy         | `Name`                  | No       | Yes        | Low — 1 record |
| ProdtAttrScope          | `Name`                  | No       | Yes        | Low — 3 records |

**Note on `Product2.StockKeepingUnit`:** The schema describe does not report `isUnique=true` or `isIdLookup=true` for SKU. However, Salesforce enforces uniqueness at the application level when Industries CPQ / RLM features are enabled. SKU is historically considered unique in RLM contexts and is the standard portable product identifier across all plans. Will validate via testing.

### Auto-Numbered Name Fields (Portability Assessment)

Objects with `Name autoNum=true` cannot use Name as a portable externalId. Assessment of current handling:

| Object                       | Name Auto-Num | Current ExternalId                     | Assessment |
|------------------------------|---------------|----------------------------------------|------------|
| AttributeCategoryAttribute   | **Yes**       | `AttributeCategory.Code;AttributeDefinition.Code` | ✅ Good — both parents have unique Code |
| ProductSellingModelOption    | **Yes**       | `Product2.SKU;PSM.Name;PSM.SellingModelType` | ✅ Good — composite from parents |
| ProductRampSegment           | **Yes**       | `Product.SKU;PSM.SellingModelType;SegmentType` | ✅ Good — composite from parents |
| ProductRelatedComponent      | **Yes**       | 5-field composite from parents         | ✅ Good — comprehensive composite |
| ProductCategoryProduct       | **Yes**       | `ProductCategory.Code;Product.SKU`     | ✅ Good — Code is unique, SKU by convention |
| ProductComponentGrpOverride  | **Yes**       | `Name`                                 | **PROBLEM** — auto-num Name (0 records) |
| ProductRelComponentOverride  | **Yes**       | `ProductRelatedComponent.Name;OverrideContext.SKU` | **PROBLEM** — refs auto-num parent Name |
| ProductQualification         | **Yes**       | `Name`                                 | **PROBLEM** — auto-num Name (0 records) |
| ProductDisqualification      | **Yes**       | `Name`                                 | **PROBLEM** — auto-num Name (0 records) |
| ProductCategoryDisqual       | **Yes**       | `Name`                                 | **PROBLEM** — auto-num Name (0 records) |
| ProductCategoryQualification | **Yes**       | `Name`                                 | **PROBLEM** — auto-num Name (0 records) |

### Portability Fixes Needed (Before Data is Added)

**Objects 19-20 (Overrides) — must fix before Promotion data is added:**
- `ProductComponentGrpOverride`: Replace `Name` with a composite key from parent fields (e.g., `ProductComponentGroup.Code;OverrideContext.StockKeepingUnit` or `OverrideContext.Name` for Promotion context)
- `ProductRelComponentOverride`: Replace `ProductRelatedComponent.Name` reference — the parent PRC has auto-num Name. Need a composite key from PRC's parent fields instead.

**Objects 24-27 (Qualification/Disqualification) — must fix before data is added:**
- All four objects use auto-num `Name` as externalId. Need to identify composite keys from their parent lookup fields for portable matching.

### Additional Discovery: ProductAttributeDefinition.OverrideContextId

Schema describe revealed that `ProductAttributeDefinition` has a **polymorphic** `OverrideContextId` field targeting **Product2** and **Promotion** — same pattern as the Override objects. Currently not used in the SOQL query (only `AttributeDefinition.Code;Product2.StockKeepingUnit` is selected). If override-context PAD records are needed, this polymorphic field will need the same `$ObjectType` handling.

## Optimization Opportunities

1. ~~**Simplify ProductComponentGroup externalId**~~: Done (2026-04-02) — simplified to `Code`
2. **Fix override object externalIds**: Replace auto-num `Name` on ProductComponentGrpOverride and ProductRelComponentOverride with composite parent-based keys before Promotion data is added
3. **Fix qualification/disqualification externalIds**: Replace auto-num `Name` on all 4 qualification objects with composite parent-based keys before data is added
4. ~~**Validate self-referencing objects**~~: Done (2026-04-02) — confirmed SFDMU handles hierarchy via multi-pass with simple `ParentGroup.Code` reference
5. **Add Promotion polymorphic support**: `OverrideContextId` targets both Product2 and Promotion — see "Polymorphic Fields" section
6. **Handle ProductAttributeDefinition polymorphic**: `OverrideContextId` also targets Product2 and Promotion on PAD
7. **Verify empty-object behavior**: Confirm SFDMU handles objects 19-20 and 24-27 correctly when CSVs have no data rows
8. **Add explicit operations**: Objects 24-28 should have explicit `operation` fields in `export.json` for clarity
9. **Consider `excludeIdsFromCSVFiles`**: Already set to `"true"` — good for portability

## TODO

- **Rename Q-Rack 750 PCG Code fields**: The component groups for QB-QRack-750 use short names (`Computing`, `PCIe`, `Storage`, `Cooling`, `GPUs`, `Hard Drives`, `I/O`, `Memory`, `Networking`, `Power Supply`, `Processor`, `Solid State Drives`) instead of the `PCG-` prefixed convention used by all other bundles (`PCG-QB-ADDONS`, `PCG-QB-SOFTWARE`, etc.). These should be renamed to follow the convention (e.g., `PCG-QB-COMPUTING`, `PCG-QB-PCIE`, `PCG-QB-STORAGE`). This requires updating both ProductComponentGroup.csv and ProductRelatedComponent.csv (which references the group codes).

## Changelog

### 2026-04-02 — Reconciliation and Bug Fixes

**Data changes:**
- Added 2 ProductClassifications: `PC-QB-DB` (QuantumBit Database), `PC-QB-SERVICES` (Services)
- Removed 2 Products: `QB-AEH-BILL` (Finance Service), `QB-AEH-OR` (Order Processing)
- Assigned 7 database products to `PC-QB-DB` classification (QB-CMT-TKN-EACH/FLAT/TIER, QB-DB, QB-DB-TOKEN, QB-MTY-CMT, QB-QTY-CMT)
- Assigned 4 services products to `PC-QB-SERVICES` classification (QB-SRV-OG-PSH, QB-SRV-SOW, QB-TRN-ESSNTLS, QB-TRN-FUND)
- QB-DB-TOKEN: CanRamp changed to true
- Record counts updated: Product2 178→162, ProductClassification 16→18, ProductComponentGroup 26→27, ProductRelatedComponent 78→84

**ProductComponentGroup — Bug 4 fix (self-referential `$$` composite key):**
- ExternalId simplified from `Code;ParentProduct.StockKeepingUnit` to `Code` (schema-enforced unique)
- CSV self-reference changed from `ParentGroup.$$Code$ParentProduct.StockKeepingUnit` to `ParentGroup.Code`
- Removed `$$Code$ParentProduct.StockKeepingUnit` primary key column from CSV
- SOQL updated to include `ParentGroup.Code` and `ParentGroup.ParentProduct.StockKeepingUnit` traversal fields
- **Root cause:** SFDMU cannot resolve `$$` composite notation in lookup reference columns — only works for primary record matching. Self-referential `ParentGroup.$$Code$ParentProduct.StockKeepingUnit` produced MissingParentRecords on every import, leaving all parent group assignments null.

**ProductRelatedComponent — Composite key correction:**
- `ChildProductClassification.Code` was incorrectly populated in the `$$` composite key column (had SKU value in classification slot). All 84 records now correctly show empty first component since no nested classifications are in use.

**ProductRampSegment — Auto-number Name removed:**
- Removed `Name` from SOQL query and CSV (auto-number field, not portable across orgs)

**Post-processor fixes (scripts/post_process_extraction.py):**
- `normalize_na_values`: Only strips SFDMU `#N/A` markers, not `N/A` business values. Collapses all-empty composite keys to empty string instead of `;`.
- `apply_field_defaults`: New function — defaults `AttributePicklist.Code` from `Name` when Code is empty/not queryable (Commerce-dependent field).
- `write_csv`: Fixed line endings from CRLF to LF to match `.gitattributes` convention.
- `resolve_id_text_fields`: New function — resolves raw Salesforce IDs in text fields (e.g., `SourceIdentifier` on ProductFulfillmentDecompRule) to portable traversal values.
