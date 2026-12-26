---
name: pricing-procedures
description: >-
  Configure and verify Revenue Cloud pricing procedure elements (Aggregate Price,
  discounts, Price Revision, DDS, Proration, and others), their ordering, element
  errors, discovery procedures, versions, activation and procedure plans. Use
  pricing-debug to find why a price is wrong or what a run did, expression-sets for
  generic CRUD and overlays, pricing-wiring for build sequencing.
metadata:
  area: configuration
  title: "Pricing Procedures"
  router: "Configure pricing elements (Aggregate Price, discounts, Price Revision, DDS, …), element ordering, versions, activation and procedure plans"
  version: "3.1.3"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Pricing Procedures — Element Configuration and Ongoing Management

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to **configure and maintain** a Revenue Cloud pricing procedure in any org: what each
element computes, its Builder fields **and** metadata/Connect parameters, where it has to sit, which
limits apply, and how to verify it. Any AI agent can read it. Neighbouring skills own the rest:

| Concern | Owner |
|---|---|
| Why a price is wrong, what a run did: symptoms, waterfall, logs, headless checks, runtime limits, Force/System/Skip | [`pricing-debug`](../pricing-debug/SKILL.md) |
| Export, import, overlay, activate, delete any Expression Set; Connect errors; labels; version-id rules | [`expression-sets`](../expression-sets/SKILL.md) |
| Where pricing slots into the build: recipe-table mappings, plan overlays, flow order, placeholders | [`pricing-wiring`](../pricing-wiring/SKILL.md) |
| Org setup the elements read: enablement, permissions, books, schedules, recipes, selling models, revision policies | [`pricing-setup`](../pricing-setup/SKILL.md) |
| Decision tables: definition, refresh, staleness | [`decision-tables`](../decision-tables/SKILL.md) |
| Context definitions, tags, mappings, persistence | [`context-service`](../context-service/SKILL.md) |
| Rating procedures: the `RatingProcedure` / `RatingDiscoveryProcedure` step graph; metered demos; rate cards and rating setup | [`expression-sets`](../expression-sets/SKILL.md), [`usage-consumption`](../usage-consumption/SKILL.md), [`rate-management`](../rate-management/SKILL.md) |
| Constraint (CML) procedures | [`constraint-models`](../constraint-models/SKILL.md) |
| Ramp quotes end to end | [`ramped-quotes`](../ramped-quotes/SKILL.md) |

> **Pinned to Release 264 / API v68.0.** Element files tag each claim with its source: [Help] (the 264
> snapshot under docs/salesforce/264/help/), [Dev guide], [Repo] (shipped XML), [Platform behaviour, traced],
> [Live] (seen on an org), or [Measured: date, release, org kind] (a recorded run). A qualifier narrows a
> tag: [Repo, measured] is a measurement recorded in a repo README, [Live, repo owner] has no recorded run.
> A live org of the target release beats every other source. Treat untagged or "inferred" claims as
> hypotheses until you have verified them.

## Quick Rules

1. **Find the procedure the org actually runs before touching anything.** It may not
   be `RLM_DefaultPricingProcedure`. See [Discovery](#discovery).
2. **Change a clone, then promote it.** Clone the procedure (or create a new version),
   configure it, Simulate, and only then activate it or point Revenue Settings at it.
3. **Follow the ordering rules.** Pricing Setting comes first, once. After DDS only
   Aggregate Price and Rounding Values may follow, so no `FormulaBasedPricing` step goes
   there. Aggregate Price comes after DDS in a procedure with a DDS, and after Derived
   Price (filtered to the contributing lines) in one with Derived Price; the two never
   share a procedure. Save rejects this and other combinations: see
   [`procedure-anatomy-and-ordering.md`](references/procedure-anatomy-and-ordering.md).
4. **Use a List Group to act on a subset of lines.** A top-level element runs for every
   line; a filter (`AdvancedListFilter`) narrows it to the lines it selects. Keep lanes
   mutually exclusive.
5. **Every reprice reloads written fields from the record.** Reset a conditionally
   written field on every line before the branches that set it. Don't read a value
   before the element that recalculates it.
6. **An element that reads a decision table needs its table active, refreshed and
   mapped in the procedure's pricing recipe.** A stale table prices wrongly **without
   an error**.
7. **Verify with Simulate JSON, not only the waterfall.** Aggregate Price and Price
   Tracking results are not in the waterfall [Help]; Stop Pricing is (it shows where
   pricing ended). Then check
   the persisted field on a real quote.
8. **Capture the element from a working org rather than typing it by hand.** The
   parameter encoding (`section-N-…`, `condition-N-…`) is undocumented and strict.
   Slice it with the expression-sets toolkit, then edit it.

## DO NOT

- **DO NOT** mutate an active, shipped or customer procedure to experiment. Use a
  disposable clone (expression-sets Quick Rule 8).
- **DO NOT** add a `FormulaBasedPricing` step after DDS (in a procedure that has one), and don't move
  the aggregates above DDS to make room for it. The error blames DDS, and moving the
  aggregates breaks `TotalAmount`.
- **DO NOT** list an element's output variable (for example `section-N-output` on
  Aggregate Price) in an overlay's `addVariables`. The platform creates it and the
  apply fails with `A context variable with the name … already exists`.
- **DO NOT** read a tag in a way that writes back into its own input, for example
  `NetUnitPrice → aggregate → InputUnitPrice → NetUnitPrice`. That is a pricing loop.
- **DO NOT** assume `SUM`-only, line-scope-only or rounding-free behavior is a platform
  limit because the shipped procedure looks that way. It describes what ships.
- **DO NOT** activate a procedure right after changing its decision tables. Make a
  small edit, save, then activate it [Help].
- **DO NOT** claim an element change works because the procedure saved or reactivated.
  Validation is structural, not functional. Simulate and re-price a real quote.

## Entry Conditions

| Situation | Read |
|---|---|
| Configure or fix one element (fields, parameters, limits, errors) | Its file in [Element catalog](#element-catalog) |
| Add, move or remove elements; any ordering error; stale or lagging values | [`procedure-anatomy-and-ordering.md`](references/procedure-anatomy-and-ordering.md) |
| Which procedure is configured, Simulate/activate, versions, after a deploy, procedure plans, output resolution, tag mapping | [`operations-and-troubleshooting.md`](references/operations-and-troubleshooting.md) |
| A price is wrong, missing or stale; which procedure actually executed; headless pricing, waterfall, logs, Apex hooks, limits | [`../pricing-debug/SKILL.md`](../pricing-debug/SKILL.md) |
| Prices shown while browsing products (Product Discovery) | [`discovery-procedures.md`](references/discovery-procedures.md) |

## <a name="discovery"></a>Discovery

Before you plan a change:

```bash
# Every pricing procedure; --versions marks the [ACTIVE] one
python3 skills/expression-sets/scripts/list_expression_sets.py --target-org <sf_alias> \
    --type PricingProcedure --versions

# The step tree in execution order. Add --params only to read parameters (about 5x the output)
python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> \
    --developer-name <PRICING_PROCEDURE>

# Who writes and who reads a tag
python3 skills/expression-sets/scripts/trace_expression_set.py --target-org <sf_alias> \
    --developer-name <PRICING_PROCEDURE> --variable <Tag>
```

Then confirm which procedure Revenue Settings uses and whether a procedure plan calls it
([operations](references/operations-and-troubleshooting.md), sections 1 and 3).
To copy a known-good element between orgs, slice it into an overlay with
`export_expression_set_overlay.py` (expression-sets → script routing).

## <a name="element-catalog"></a>Element catalog

Which of these the shipped procedures use is a dated snapshot in
[`procedure-anatomy-and-ordering.md`](references/procedure-anatomy-and-ordering.md#which-elements-are-shipped-snapshot).

| Builder element (its file) | `actionType` |
|---|---|
| [Pricing Setting](references/elements/pricing-setting.md) | `PricingSettings` |
| [Map Line Item](references/elements/map-line-item.md) | `BreakdownLineMapping` |
| [List Price](references/elements/list-price.md) (incl. contract pricing) | `ListPrice` |
| [Derived Price](references/elements/derived-price.md) | `DerivedPricing` |
| [Decision table / matrix lookup](references/elements/decision-table-lookups.md) | `GetOutputsFromDecisionTable`, `GetOutputsFromDecisionMatrix` |
| [Volume Discount, Tier Discount](references/elements/volume-and-tier-discount.md) | `VolumeDiscount`, `VolumeTierDiscount` |
| [Manual Discount](references/elements/manual-discount.md) | `ManualDiscount` |
| [Attribute-Based Price](references/elements/attribute-based-price.md) | `AttributeDiscount` |
| [Bundle-Based Price](references/elements/bundle-based-price.md) | `BundleDiscount` |
| [Price Adjustment Matrix](references/elements/price-adjustment-matrix.md) | `PriceAdjustmentMatrix` |
| [Attribute Adjustment Price](references/elements/attribute-adjustment-matrix.md) (undocumented in Help) | `AttributeAdjustmentMatrix` |
| [Formula-Based Pricing](references/elements/formula-based-pricing.md) | `FormulaBasedPricing` |
| [List Group / List Operation](references/elements/list-group-and-list-operation.md) | `ListGroup` / `AdvancedListFilter` (step types) |
| [Assignment](references/elements/assignment.md) | `AssignmentElement` |
| [Aggregate Price](references/elements/aggregate-price.md) | `GroupingAndAggregatePricing` |
| [Price Propagation](references/elements/price-propagation.md) | `PricingPropagation` |
| [Discount Distribution Service](references/elements/discount-distribution-service.md) | `DiscountDistributionService` |
| [Price Revision](references/elements/price-revision.md) | `PriceRevision` |
| [Proration, Subscription Price](references/elements/proration-and-subscription.md) | `Proration`, `SubscriptionPricing` |
| [Rounding Values](references/elements/rounding-values.md) | `RoundingValues` |
| [Stop Pricing](references/elements/stop-pricing.md) | `StopPricing` |
| [Price Tracking](references/elements/price-tracking.md) | `MinimumPrice` |
| [Promotion Execution](references/elements/promotion-execution.md) | `PromotionExecution` for Revenue Cloud procedures (other variants: see the file) |

Discovery-only elements are in [`discovery-procedures.md`](references/discovery-procedures.md). Elements
with no file yet are named under the snapshot table.

## How a custom element is encoded

Repeating parts are counted and indexed differently per element, and a gap can drop a part silently. Copy
the element file's shape and keep counts and indexes consistent:
[`custom-element-encoding.md`](references/custom-element-encoding.md).

## Change workflow

1. **Discover** the active procedure and its plan ([Discovery](#discovery)).
2. **Clone** it, or create a new version. In the UI use *Save As*. With the API, follow
   expression-sets → disposable clone: change the top-level `apiName`, `name` and the
   version `apiName`.
3. **Configure** the element in Pricing Procedure Builder, or as metadata/overlay using
   the element file's *Metadata shape*. Map new tags in the context definition first
   (context-service).
4. **Check prerequisites**: the decision table is active and refreshed, the recipe
   mapping exists (pricing-wiring §A), and the context tags exist (pricing-wiring §D).
5. **Simulate** with representative lines and read the JSON output for the element's
   output tags.
6. **Activate** the version, or point Revenue Settings at the clone (that changes pricing
   for every transaction in the org; note the old value to roll back). Don't activate the procedure plan as part of this: an active plan re-runs pricing (doubled
   price revision or header discount) and truncates the waterfall [Repo]; see
   [operations](references/operations-and-troubleshooting.md) section 3.
7. **Re-price a real quote** and query the persisted fields. Keep the clone and the quote.

## Examples

- **"Aggregate Price does not work."** Check context levels, position, Where conditions and Write Back, then the
  Simulate JSON.
- **"Add a header margin percent."** Use a record formula field, not a trailing formula step.

Both worked, with quantity bands, a long-term discount and a flat compound uplift:
[`worked-examples.md`](references/worked-examples.md).

## Validation Checks

Before calling a change done, or opening a PR:

```bash
# Offline pre-flight of a definition or overlay JSON
python scripts/ai/validate_expression_set.py <path> --overlay   # or --definition

# For skill edits: the full PR gate
python scripts/ai/pr_gate.py --base origin/main
```

The pre-flight checks none of the ordering rules, and it rejects some procedures the platform saves:
[what it covers](references/operations-and-troubleshooting.md#what-the-offline-pre-flight-covers).

A change to the tracked `force-app` procedure XML is checked by a deploy to a disposable or freshly
built org, never a working one:
[operations](references/operations-and-troubleshooting.md#checking-a-change-to-the-tracked-procedure-xml).

Checklist:

- [ ] The active procedure was discovered, not assumed.
- [ ] The change was made on a clone or new version, Simulated, then activated.
- [ ] The ordering rules hold (Quick Rule 3).
- [ ] Decision tables used by the changed element are refreshed and mapped in the recipe.
- [ ] New output tags are mapped in the context definition if they must persist.
- [ ] A real quote re-priced as expected, checked by querying the persisted fields.

### Org read-back

A save, deploy or activation that returns success, and a Simulate result, are not the
read-back. Simulate reads the procedure; only a priced record proves what was stored.

- **Procedure or version created, cloned, overlaid, deployed or activated** (Builder,
  `deploy_expression_sets`, `activate_and_deploy_expression_sets`, an overlay). Wait for: none for a
  deploy or a record update [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build], and none for a
  Builder clone [inferred]; an overlay's or import's Connect reactivation is asynchronous, so use
  `expression-sets` -> **Org read-back**. Run
  `python3 skills/expression-sets/scripts/list_expression_sets.py --target-org <sf_alias_or_username> --developer-name <procedure> --versions`
  and `python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias_or_username> --developer-name <procedure> --params`.
  The version you meant exists and the one meant to run is Active, and its step order and
  lookup parameters equal the clone, overlay or metadata you applied. A version you meant to run that
  deployed but is not the executing one is a failure; an Inactive N+1 deploy or a Draft version is not
  meant to execute yet, so expect it inactive and the current version still active.
- **Decision matrix rows** (`CalculationMatrixRow` inserts, then `CalculationMatrixVersion.IsEnabled = true`).
  Wait for: none; the DML is synchronous. Query
  `SELECT Id, IsEnabled, Rank FROM CalculationMatrixVersion WHERE CalculationMatrixId IN (SELECT Id FROM CalculationMatrix WHERE UniqueName = '<matrix>')`
  and `SELECT Name, InputData, OutputData FROM CalculationMatrixRow WHERE CalculationMatrixVersionId = '<id>'`
  with `sf data query --target-org <sf_alias_or_username>`: the intended version is enabled at the intended
  Rank and the rows equal what you wrote, value by value
  ([`elements/decision-table-lookups.md`](references/elements/decision-table-lookups.md#writing-decision-matrix-rows)).
- **Revenue Settings default procedure** (the Setup pill, `configure_revenue_settings`).
  Wait for: none. No headless query reads this value (*Operations* section 1), so read the
  Setup pill, or price one line and confirm the new step in its waterfall; otherwise label it
  "unverified: human must read back".
- **Procedure plan version cycled** (activate or deactivate). Wait for: none. Query
  `SELECT Id, IsActive, Rank, ProcedurePlanDefinition.DeveloperName FROM ProcedurePlanDefinitionVersion WHERE ProcedurePlanDefinition.DeveloperName = '<plan>'`
  with `sf data query --target-org <sf_alias_or_username>`; `IsActive` must equal what you
  intended (this repo leaves the plan inactive).
- **A reprice after the change.** Refresh the decision tables the procedure reads first and
  wait for them to settle (`decision-tables` -> **Org read-back**), then reprice a real quote
  (pricing itself is synchronous). Query the persisted fields, for example
  `SELECT Product2.StockKeepingUnit, UnitPrice, NetUnitPrice, TotalPrice FROM QuoteLineItem WHERE QuoteId = '<quote>'`
  (for an order reprice, the same fields from `OrderItem WHERE OrderId = '<order>'`),
  plus the element's own fields from its file in `references/elements/`, and compare each with the
  Simulate output and a hand-computed value. Check every line you meant to change and one
  you did not.

## Sub-files

- [`procedure-anatomy-and-ordering.md`](references/procedure-anatomy-and-ordering.md): phase order of the
  shipped default, save-time and ordering rules, pricing loops. Read it before adding, moving or removing any element.
- [`operations-and-troubleshooting.md`](references/operations-and-troubleshooting.md): default procedure,
  Simulate/activate/versions, after a deploy, plans, output resolution, tag mapping.
- [`discovery-procedures.md`](references/discovery-procedures.md): Product Discovery pricing procedures.
- [`custom-element-encoding.md`](references/custom-element-encoding.md): read it before editing element JSON or XML.
- [`worked-examples.md`](references/worked-examples.md): [Examples](#examples) worked, and what each pattern file covers.
- `references/elements/*.md`: one file per element, plus three patterns:
  [`commitment-term-discount.md`](references/elements/commitment-term-discount.md) (a discount by
  subscription term), [`root-answer-child-price.md`](references/elements/root-answer-child-price.md) (a child
  price driven by an answer on the bundle root) and
  [`price-revision-compound-uplift.md`](references/elements/price-revision-compound-uplift.md) (compound ramp uplift).
