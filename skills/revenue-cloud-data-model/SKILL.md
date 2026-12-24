---
name: revenue-cloud-data-model
description: >-
  Revenue Cloud (RLM) data model reference covering 265 objects across 9 domains.
  Use when working with Revenue Cloud objects, understanding object relationships,
  writing SOQL queries, or answering questions about the RLM schema (for data
  plan authoring, use sfdmu-data-plans). Covers PCM, Pricing, Rates, Configurator, Transactions, DRO,
  Usage, Billing, and Approvals domains.
metadata:
  area: knowledge
  title: "Revenue Cloud Data Model"
  router: "Understand RLM objects/relationships"
  version: "1.0.3"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Cloud Data Model

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Revenue Cloud v68.0 (Winter '27 / Release 264) — **265 objects, 4,290 platform fields, 1,111 relationships** across 9 domains.
`tests/test_erd_doc_counts.py` holds these totals to `docs/erds/erd-data.json`.

The ERD reflects **canonical Revenue Cloud platform schema only**. Custom fields (any `__c` suffix, including project-deployed `RLM_*__c` and managed-package fields) are excluded by validation tooling so the schema stays platform-pure.

**Verified 2026-11-29 against** one fresh 264 default build, captured as the committed
`scripts/erd/schema_diff/264-schema.json` (256 objects / 3,958 fields).

**Verified 2026-08-15 against:**
- Two fresh `prepare_rlm_org` 264 scratch orgs — `<merged-org-alias>` and
  `<fresh-org-alias>` (Winter '27, API v68, `ent` shape). They agreed
  field-for-field (254 objects / 3,913 fields each); that capture has since been replaced.
- The committed 262 snapshot `scripts/erd/schema_diff/262-schema.json` as baseline —
  the same artifact the previous refresh was built from, and the same org shape, so
  that pass's delta was not confounded by shape differences. The committed diff now
  targets the 2026-11-29 tax-off build, so six of its removals are a feature artifact
  (see the tax caveat in `scripts/erd/schema_diff/262-vs-264-diff.md`).
- The platform schema definitions and the 127-entity orphan classification carried forward from the
  262 pass (`.agents/artifacts/topics/orphan-fields/`); not re-run for 264.

**262 → 264 delta:** counts are in the generated
`scripts/erd/schema_diff/262-vs-264-diff.md`. It reports 14 field removals; six are tax fields
a tax-off build does not describe, not retirements. The other 8 are in the usage domain, and
**7 of the 8** are one coherent
change rather than attrition — 264 moved the usage policy bindings off the definition
and runtime objects and onto `ProductUsageResourcePolicy`, the
**product-and-resource-specific** binding site. The 8th,
`TransactionUsageEntitlement.DrawdownOrder`, is a separate change and is the row most
often got wrong — see the table below.

⚠ **PURP is the new binding site, not the only one.** `UsageResourcePolicy` still
carries the same four lookups (`RatingFrequencyPolicyId`,
`UsageAggregationPolicyId`, `UsageCommitmentPolicyId`, `UsageOveragePolicyId`) in a
264 org, bound at **resource** level rather than product-and-resource. Verified on
`<merged-org-alias>` and `<fresh-org-alias>` (2026-08-15) and in the committed 2026-11-29
snapshot. When you need the policy that applies
to a specific product's use of a resource, read PURP; `UsageResourcePolicy` is the
resource-wide default.

| Removed in 264 | Where the binding lives now |
|---|---|
| `TransactionUsageEntitlement.ChargeForOverage`, `.RatingFrequencyPolicyId`, `.UsageAggregationPolicyId` | `ProductUsageResourcePolicy` → `UsageOveragePolicy` / `RatingFrequencyPolicy` / `UsageResourceBillingPolicy` |
| `TransactionUsageEntitlement.DrawdownOrder` | **Not on PURP** — PURP has no drawdown field. In 264 `DrawdownOrder` lives on `ProductUsageGrant` (design time) and on the per-transaction policy objects `QuotLineItmUsageRsrcPlcy`, `OrderItemUsageRsrcPlcy` and `BindingObjUsageRsrcPlcy` (runtime). The maintained rating plans already carry `ProductUsageGrant.DrawdownOrder`. |
| `UsageResource.UsageResourceBillingPolicyId` | `ProductUsageResourcePolicy.UsageAggregationPolicyId` |
| `RatingFrequencyPolicy.ProductId`, `.UsageResourceId` | `ProductUsageResourcePolicy.RatingFrequencyPolicyId` (the policy no longer knows its own product/resource) |
| `ProductUsageGrant.OverageChargeable` | `UsageOveragePolicy.OverageChargeable` via `ProductUsageResourcePolicy` |

Only **one** of the eight broke the 264 compile: `TransactionUsageEntitlement.ChargeForOverage`,
which `RLM_UsageUploaderController` read in two places, fixed in #365. #365 names the
other three `TransactionUsageEntitlement` removals alongside it and sources chargeability
from the replacement `UsageOveragePolicy.OverageChargeable`, so those were already known
there — what this diff adds for them is the schema record, not the discovery. Genuinely
first recorded here: `UsageResource.UsageResourceBillingPolicyId`, both
`RatingFrequencyPolicy` lookups, and the removal of `ProductUsageGrant.OverageChargeable`
(which #365 implied by reading from the policy instead, but never stated).
Both `RatingFrequencyPolicy` removals were selected by the `qb-rating` and
`q3-rating` export queries until pack 127 dropped them; the shipped plans now select
only `Name`, `RatingDelayDuration` and `RatingPeriod`. Full diff at
`scripts/erd/schema_diff/262-vs-264-diff.md`.

<details>
<summary>260 → 262 delta (previous refresh, kept for history)</summary>

**260 → 262 delta:** **Field-level additive** (45 fields added, 0 removed, 0 type changes, 2 polymorphic-reference targets expanded — e.g. `Invoice.ReferenceEntityId` now also accepts `Opportunity`/`Quote`) with **value-level picklist deltas** of 243 added and 62 removed. The 62 picklist removals are IANA TimeZone renames on datetime-zone fields plus cleanup of unused industry-specific `UsageType` values (`InsuranceRuleAction`, `StageManagement`) on fulfillment objects and a few miscellaneous values. Every removed value was cross-referenced against every CSV under `datasets/sfdmu/{qb,q3,mfg}/**` — **zero maintained-plan rows reference any removed value**. Nine objects with deltas appear in existing SFDMU plans per `scripts/erd/schema_diff/260-vs-262-diff.md` `--impact` output, but **no SFDMU remediation is required**: additive fields cannot break existing CSV imports, and the removed picklist values aren't in use. Full diff at `scripts/erd/schema_diff/260-vs-262-diff.md`.

</details>

**Common misconceptions resolved (DO NOT propagate):**
- The Revenue Cloud "PUG" entity is `ProductUsageGrant`, NOT `ProductUsageGroup` (which doesn't exist in the platform schema)
- `RateCard.Status` does not exist in any Salesforce release. The Status field is on `RateCardEntry` (slot=10, identical across 260, 262 and 264)
- The 262 `RateCardEntry` SOAP DML failure (#262-2) is a runtime platform regression, not a schema change
- The 262 PUR overlap validation enforcement (#262-4) is runtime-gated, not a schema/validator code change

## Quick Rules

1. Use `scripts/ai/query_erd.py` to query object details on demand.
2. Load per-domain files (e.g., `references/domains/pricing.md`) for detailed field/relationship info.
3. Cross-domain FKs are documented in `references/cross-domain-relationships.md`.
4. Product2 is the central object — most domains reference it.
5. Standard fields often have API names without `__c` suffix.
6. To validate ERD against an org or refresh from a new release, see `skills/schema-validation/SKILL.md`.
7. Custom fields are NOT in the ERD by design. To verify a `__c` field exists, query the org directly with `sf sobject describe`.

## Domain Overview

| Domain | Objects | Key Entities | Purpose |
|--------|---------|-------------|---------|
| **PCM** | 33 | Product2, ProductCategory, AttributeDefinition, ProductRelatedComponent | Product catalog: products, bundles, attributes, classifications, categories |
| **Pricing** | 27 | Pricebook2, PricebookEntry, PriceAdjustmentSchedule, ProductSellingModel | Price books, price entries, adjustments, selling models, proration |
| **Rate Management** | 11 | RateCard, RateCardEntry, RateAdjustmentByTier, PriceBookRateCard | Rate cards for usage-based pricing, tiered adjustments |
| **Configurator** | 4 | ProductConfigurationFlow, ProductConfigurationRule | Product configuration rules and flow assignments |
| **Transaction Mgmt** | 60 | Account, Quote, QuoteLineItem, Order, OrderItem, Asset, Contract | Core commercial objects: quote-to-cash lifecycle |
| **DRO** | 32 | FulfillmentPlan, FulfillmentStep, FulfillmentStepDefinition, ProductFulfillmentDecompRule | Dynamic Revenue Orchestration: fulfillment plans, decomposition, orchestration |
| **Usage Mgmt** | 23 | ProductUsageResource (PUR), ProductUsageResourcePolicy (PURP), ProductUsageGrant (PUG), UsageResource, UsageSummary | Usage entitlements, grants, rating, metering |
| **Billing** | 72 | BillingSchedule, Invoice, InvoiceLine, CreditMemo, Payment, TaxPolicy, LegalEntity | Invoicing, payments, tax, GL, collections |
| **Approvals** | 3 | ApprovalSubmission, ApprovalAlertContentDef, EmailTemplate | Approval workflow submissions and alert content |

Counts are every object in `erd-data.json` carrying that domain, **including** the
`(Core Object)` variants — the only reading under which they sum to the 265 above
(excluding those variants gives 239). `Advanced Approvals` folds into Approvals, as
it does in `DOMAIN_MAP` (`scripts/erd/build_erds.py`), which is what makes 9 domains
out of 14 raw labels. `python tests/test_erd_doc_counts.py` enforces both, here and
in every `references/domains/*.md`; these numbers had drifted to describe nothing measurable
before it existed, so refresh the data and rerun rather than editing a cell.

## Central Object: Product2

`Product2` is the hub of the entire Revenue Cloud data model. Nearly every domain connects back to it:

- **PCM**: ProductAttributeDefinition, ProductCategoryProduct, ProductRelatedComponent, ProductSellingModelOption all reference Product2
- **Pricing**: PricebookEntry, PriceAdjustmentTier, BundleBasedAdjustment link products to price books and adjustments
- **Rates**: RateCardEntry links Product2 to rate cards via UsageResource
- **Configurator**: ProductConfigFlowAssignment binds a flow to Product2 (or a classification); ExpressionSetConstraintObj binds an expression set to Product2, a classification, a component group (`ProductComponentGroup`) or a related component (`ProductRelatedComponent`) via a polymorphic `ReferenceObjectId`. ProductConfigurationFlow and ProductConfigurationRule carry no Product2 lookup
- **Transactions**: QuoteLineItem, OrderItem, Asset, FulfillmentOrderLineItem, InvoiceLine all carry Product2Id
- **Usage**: ProductUsageResource (PUR) binds Product2 to UsageResource; ProductUsageGrant (PUG) grants usage entitlements per product
- **Billing**: Product2 carries BillingPolicyId, TaxPolicyId — set by billing/tax data plans
- **DRO**: ProductFulfillmentDecompRule and ProductFulfillmentScenario reference Product2

## Critical Cross-Domain Relationships

```
Account ←── Quote, Order, Contract, Asset, BillingAccount, FulfillmentOrder, Invoice, CreditMemo, Payment
Product2 ←── PricebookEntry, QuoteLineItem, OrderItem, Asset, RateCardEntry, ProductUsageResource
Pricebook2 ←── PricebookEntry, Order, Quote, PriceBookRateCard
ProductSellingModel ←── PricebookEntry, QuoteLineItem, OrderItem, PriceAdjustmentTier, RateCardEntry, ProductUsageGrant
Order ←── OrderItem, FulfillmentOrder, BillingSchedule, Invoice (via ReferenceEntityId)
Quote ←── QuoteLineItem; Order.QuoteId links to originating Quote
OrderItem ←── FulfillmentOrderLineItem, AssetActionSource, OrderItemDetail, OrderItemAttribute
Asset ←── AssetAction, AssetStatePeriod, AssetRelationship, TransactionUsageEntitlement
UsageResource ←── ProductUsageResource, ProductUsageGrant (UsageRsrcId), RateCardEntry, TransactionJournal, UsageSummary
LegalEntity ←── TaxTreatment, BillingScheduleGroup, GeneralLedgerAccount, Invoice, CreditMemo
BillingSchedule ←── InvoiceLine, BillingPeriodItem, BillingMilestonePlanItem
```

## Quote-to-Cash Flow (Object Lifecycle)

```
Product2 + PricebookEntry
        ↓
    Quote → QuoteLineItem
        ↓ (Place Order)
    Order → OrderItem
        ↓ (Asset Creation)
    Asset → AssetStatePeriod, AssetAction → AssetActionSource
        ↓ (Fulfillment)
    FulfillmentOrder → FulfillmentOrderLineItem
    FulfillmentPlan → FulfillmentStep
        ↓ (Billing)
    BillingSchedule → BillingScheduleGroup
        ↓ (Invoice)
    Invoice → InvoiceLine → InvoiceLineTax
        ↓ (Payment)
    Payment → PaymentLineInvoice
```

## Key Abbreviations

| Abbreviation | Full Name | Domain |
|-------------|-----------|--------|
| PCM | Product Catalog Management | PCM |
| PSM | ProductSellingModel | Pricing |
| PSMO | ProductSellingModelOption | PCM/Pricing |
| PBE | PricebookEntry | Pricing |
| PAS | PriceAdjustmentSchedule | Pricing |
| PAT | PriceAdjustmentTier | Pricing |
| PUR | ProductUsageResource | Usage |
| PURP | ProductUsageResourcePolicy | Usage |
| PUG | ProductUsageGrant | Usage |
| DRO | Dynamic Revenue Orchestration | DRO |
| RABT | RateAdjustmentByTier | Rates |
| BSG | BillingScheduleGroup | Billing |
| CLM | Contract Lifecycle Management | Transactions |
| CML | Constraint Markup Language | Configurator |

## Per-Domain Reference Files

For detailed object lists, fields, and relationships within each domain, read the appropriate reference file:

- **PCM**: [domains/pcm.md](references/domains/pcm.md)
- **Pricing**: [domains/pricing.md](references/domains/pricing.md)
- **Rate Management**: [domains/rates.md](references/domains/rates.md)
- **Configurator**: [domains/configurator.md](references/domains/configurator.md)
- **Transaction Management**: [domains/transactions.md](references/domains/transactions.md)
- **DRO**: [domains/dro.md](references/domains/dro.md)
- **Usage Management**: [domains/usage.md](references/domains/usage.md)
- **Billing**: [domains/billing.md](references/domains/billing.md)
- **Approvals**: [domains/approvals.md](references/domains/approvals.md)

For cross-domain FK mappings: [cross-domain-relationships.md](references/cross-domain-relationships.md)

## Querying the Data Model

Use `scripts/ai/query_erd.py` for targeted lookups across the Revenue Cloud baseline and Contracts CLM extension:

```bash
python scripts/ai/query_erd.py describe Product2         # fields, relationships, domain
python scripts/ai/query_erd.py relationships Product2     # all objects linked to/from Product2
python scripts/ai/query_erd.py domain Billing             # all objects in a domain
python scripts/ai/query_erd.py path Product2 Invoice      # relationship path between two objects
python scripts/ai/query_erd.py search "usage"             # fuzzy object/field search
python scripts/ai/query_erd.py stats                      # domain counts summary
```

For live org introspection, use the Salesforce DX MCP `run_soql_query` tool.

## Measured Query and Report Gotchas

[Measured: 2026-12-15 to 2026-12-16, 264.15.3 and 264.15.4 (USA1016), ent-r1 harness build]; these are schema behaviours, not counts.

- **Attribute value filters read the text value only.** On `QuoteLineItemAttribute`, `OrderItemAttribute` and `AssetStatePeriodAttribute`, `AttributeValue = null` matches Number, Date, Checkbox and Picklist rows that have values (picklist rows store no text; filter them by `AttributePicklistValueId`). These objects expose no separate value column for Number, Date or Checkbox attributes on 264, so do not filter those types in a `WHERE`: narrow by `AttributeDefinitionId` and the parent line Ids, then compare the value after retrieval. A Text value cleared with a JSON null, or an empty Text row, filters correctly.
- **Parent-filtered attribute queries cap at 2,000 rows silently.** `WHERE OrderItem.OrderId = :id` over 2,105 attribute rows returned 2,000 with no error, in SOQL and Apex; `OrderItemId IN (...)` returned all 2,105. Filter on the line Ids, not through the parent. These are virtual entities: rows are inserted with `Database.insertImmediate` and read with SOQL for loops.
- **Depth rule.** A query that reaches a line-attribute entity at a third level (`Quote > QuoteLineItem > QuoteLineItemAttribute`) fails with `MALFORMED_QUERY` "External Objects not allowed in queries having more than 2 levels". Root the query at the line (`QuoteLineItem` with the attribute subquery, two levels), then group by quote in the consumer. A subquery over many parents can silently drop child rows: verify counts against a flat query.
- **Limits.** `AttributeValue` is 255 characters on these objects; the Text attribute design validator caps Maximum Character Count at 1-255, and a direct insert of 256 characters is refused (`DataTruncated`). `DefaultValue` on `AttributeDefinition` and `ProductClassificationAttr` is also 255.
- **Attribute definitions are rigid.** `AttributeDefinition.DataType` and `DeveloperName` cannot be updated once set; `AttributeDefinitionId` is createable but not updateable on `ProductClassificationAttr` and `ProductAttributeDefinition` (recreate the assignment), updateable on `AttributeAdjustmentCondition`. An active attribute picklist's `DataType` changes only in Draft, and Active returns only to Inactive.
- **History and change events.** No history entity exists for `QuoteLineItemAttribute`, `OrderItemAttribute`, `AssetStatePeriodAttribute`, `AssetAction`, `AssetActionSource` or `AssetStatePeriod`; no change event exists for the attribute objects. `QuoteLineItemHistory`, `OrderItemHistory`, `AssetActionSrcPriceAdjustmentHistory` and the `QuoteLineItem`/`OrderItem` change events do exist.
- **Custom report types.** `ProductSellingModelOption` can be a related object under `ProductSellingModel` but not the outermost table. `QuoteLineItem` is not offered as a primary object; use `QuoteLineItemHistory` as root, or `Quote > Quote Line Items > history`. `QuoteAction` can be root or sit under `Quote`; `QuoteAction > QuoteLineItems` fails ("No such relationship"), so use `Quote > Quote Line Items` with the line's QuoteAction lookup columns. On reports over attribute values, `contains` and `starts with` filters on `Value` fail with a missing-label error; `equals` works.
- **Quote app usage assignment.** A quote placed through PST carries a `RevenueLifecycleManagement` app usage assignment (AUA). Deleting it demotes the quote: RLM Create Order then refuses it ("Can't create an order from this type of quote."). Inserting the same `AppUsageAssignment(RevenueLifecycleManagement)` row again restores it (`txn-data-harness` rule 11 creates it for direct orders). A quote-derived order always gets an RLM AUA.

## Validation Checks

This skill is read-only reference; it writes nothing to an org.

- `python tests/test_erd_doc_counts.py` passes: the headline counts and every per-domain count in this
  skill and `references/domains/*.md` equal `docs/erds/erd-data.json`.
- A named object or field resolves: `python scripts/ai/query_erd.py describe <Object>` lists it. A custom
  `__c` field is never in the ERD; check it with `sf sobject describe --sobject <Object> --target-org <sf_alias_or_username>`.
- Before writing SOQL or a data plan from this skill, describe the object in the target org: the
  ERD is the platform schema of one release and a feature-gated object may be absent.
- A claim about a relationship cites the domain file or `references/cross-domain-relationships.md`, and a
  count quoted in prose matches `python scripts/ai/query_erd.py stats` for the same scope.

## Source Data

- `docs/erds/erd-data.json` — canonical machine-readable schema (265 objects, 4,290 fields, 1,111 relationships, custom fields excluded)
- `docs/erds/contracts-erd-data.json` — separately sourced Contracts CLM viewer extension; see its 264 schema provenance before treating feature-gated visibility as universal
- `docs/erds/*.mermaid` — per-domain ERD diagrams
- `docs/erds/revenue-cloud-erd.html` — interactive force-directed graph viewer
- `docs/erds/validation-report.md` — most recent ERD vs org schema gap analysis; records the
  **expected** feature-gated baseline (objects unfindable in a default RLM scratch profile,
  objects with field gaps, ERD-side fields absent from a stock org — the feature-gated /
  cross-cloud set carried forward from the 262 pass). Use this file as the diff target for new
  validation runs — a clean refresh produces zero NEW gaps vs this baseline, not zero gaps
  absolute. The gap counts fell from the 262 baseline because `--patch` added every field the
  org had and orphan-cleanup batches plus the fields 264 retired were removed deliberately;
  `--patch` only ever adds and cannot reduce the field gap. Trust the generated report over
  any count quoted in prose.
- `scripts/erd/schema_diff/{260,262,264}-schema.json` — fresh-org schema snapshots, **one committed per release**; 264 is the current one. Field metadata in these files is a **dict keyed by field name**, not a list — an accessor written for a list returns `None` for every field and any check built on it silently passes
- ⚠ **The second-org cross-validation is not a committed artifact.** The 2026-08-15 capture was dual-sourced, and its second extraction was not stored, so the repo does not carry two 2 MB snapshots per release. The committed 2026-11-29 capture is a single build with no second-org check. To cross-validate it, extract the ERD's own object list from a second org of the same release and diff:

  ```bash
  python scripts/erd/schema_diff/extract_schema.py --org <second-alias> \
      --output /tmp/crossval.json
  ```

  Pass **neither** `--objects` nor `--all-objects`: the default reads the object list
  straight from `erd-data.json`, which is what you want. `--all-objects` fails outright
  with `EXCEEDED_ID_LIMIT`, because `EntityDefinition` does not support `queryMore()`.
  Re-run on 2026-08-15 against `<fresh-org-alias>`: 254 objects / 3,913 fields,
  **0 field-set and 0 `referenceTo` differences** vs the capture then committed. The 9
  objects reported missing were the documented feature-gated set, not a discrepancy. The two
  Recipient objects joined the ERD on 2026-11-28, and the 2026-11-29 capture describes them.
  Full workflow in `skills/schema-validation/SKILL.md`
- `scripts/erd/schema_diff/262-vs-264-diff.md` — current verified release delta (262 → 264), including the SFDMU plan `--impact` cross-reference
- `scripts/erd/schema_diff/260-vs-262-diff.md` — previous release delta, kept for history

Internal-only (not committed; intentionally git-ignored):
- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.json` — per-entity ownership classification for 127 verified entities (used by the `orphan_batch_helper.py` workflow; not required to audit any claim in this skill).
- `docs/erds/orphan-candidates-after-batch*.md` — per-batch orphan classification reports produced by the cleanup workflow. The final outcome of the cleanup is already baked into `erd-data.json` and `validation-report.md`; the intermediate batch reports are local artifacts only.
