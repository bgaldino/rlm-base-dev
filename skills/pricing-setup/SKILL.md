---
name: pricing-setup
description: >-
  Set up Salesforce Pricing in a Revenue Cloud org: enablement, permissions, price
  and cost books, price adjustment schedules, recipes, proration and selling models,
  price revision policies, pricing actions, data sync, and Help scenarios. Use
  pricing-procedures for elements, pricing-wiring for this repo's build order.
metadata:
  area: configuration
  title: "Pricing Setup"
  router: "Set up Salesforce Pricing in an org: enablement, permissions, price/cost books, adjustment schedules, recipes, proration, revision policies, pricing actions"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Pricing Setup — Records and Settings Pricing Procedures Read

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to **configure Salesforce Pricing in any org**, not only this repo's build:
what has to be enabled and assigned, and the records a pricing procedure reads (price
books, cost books, adjustment schedules, recipes, selling models, proration and revision
policies, pricing actions). It is grounded in the Release 264 Help snapshot and written
for SEs, partners and AI agents. Any agent can read it (Cursor, Claude Code, Copilot,
Codex, Windsurf, Aider).

The neighbouring skills own the rest:

| Concern | Owner |
|---|---|
| Pricing elements: Builder fields, parameters, ordering, Simulate, which procedure runs | [`../pricing-procedures/SKILL.md`](../pricing-procedures/SKILL.md) |
| This repo's build: recipe-table mapping tasks, plan overlays, flow order, CPI data load | [`../pricing-wiring/SKILL.md`](../pricing-wiring/SKILL.md) |
| Decision-table authoring, refresh, staleness | [`../decision-tables/SKILL.md`](../decision-tables/SKILL.md) |
| Expression Set CRUD, overlays, activation mechanics | [`../expression-sets/SKILL.md`](../expression-sets/SKILL.md) |
| Context definitions, tags, mappings | [`../context-service/SKILL.md`](../context-service/SKILL.md) |
| SFDMU plan keys and operations for pricing data | [`../sfdmu-data-plans/SKILL.md`](../sfdmu-data-plans/SKILL.md) |
| Contract pricing | [`contract-pricing.md`](references/contract-pricing.md) (bundles and activation refresh); the full guide is [`docs/guides/contract-pricing.md`](../../docs/guides/contract-pricing.md) |

> **Pinned to Release 264 / API v68.0.** Claims are tagged [Help] (the 264 Help
> snapshot, docs/salesforce/264/help/articles/ind.pricing_*), [Repo] (shipped data or
> metadata), [Platform behaviour, traced], [Dev guide], [Measured: date, release, org kind]
> for a live result, or [Open] for an unsettled claim with the check that would settle it. A live
> org of the target release beats every other source. Treat "inferred" claims and
> unconfirmed API names as hypotheses and describe the object before you rely on them.

## Quick Rules

1. **Enable and assign before you build.** Salesforce Pricing on, Design Time for
   builders, Run Time for anyone (or any integration user) who prices. See
   [`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md).
2. **Sharing is a UI concern, permission sets an API concern.** A runtime user who prices
   through the API but sees no rows in the UI is missing sharing, not a permission set.
3. **Table-backed pricing records reach the engine through a decision table.** After
   creating or editing price book entries, adjustment records, cost entries or index
   rates, refresh the tables that read them before you Simulate. Proration policies,
   selling-model options and revision-policy fields arrive through context tags instead
   (per the repo's context bindings; inferred for proration). A stale table prices
   wrongly without an error. See
   [`references/import-export-and-bulk-data.md` → After-load refresh rule](references/import-export-and-bulk-data.md#after-load-refresh-rule).
4. **A table an element cannot see is a recipe problem.** Element lookups list only tables
   mapped in the default recipe of the procedure's subtype. See
   [`pricing-recipes.md`](references/pricing-recipes.md).
5. **Product Selling Model on a price book entry is permanent.** To change it, deactivate
   the entry and create another. List-price tables key on it.
6. **Cost books are tracking data in Help.** Using them in pricing (as this repo does
   through a decision table read by List Price) is custom wiring. See
   [`cost-books.md`](references/cost-books.md).
7. **Check Help arithmetic before you copy a worked example.** Some Help proration and
   scenario examples do not add up; the sub-files call those out.

## DO NOT

- **DO NOT** bulk-load pricing records with a scheduled sync flow active. Deactivate it,
  load, then sync manually [Help].
- **DO NOT** assume a template procedure prices. A template is not executable; clone it
  and point the org at the clone (pricing-procedures → operations).
- **DO NOT** invent API names for objects Help names only by label (pricing action
  parameters, recipe subtype). Describe the object in the target org first.
- **DO NOT** copy repo build steps (CCI tasks, SFDMU plans) into a customer org's setup
  instructions. Point to [`../pricing-wiring/SKILL.md`](../pricing-wiring/SKILL.md) and
  the plan READMEs instead.
- **DO NOT** treat a saved record as working pricing. Refresh, Simulate, then re-price a
  real quote.

## Entry Conditions

| Situation | Read |
|---|---|
| New org; pricing pages missing; who needs which permission set; sharing | [`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md) |
| Price books, entries, currency, validity, selling model on an entry | [`price-books.md`](references/price-books.md) |
| Product cost, margin inputs, cost-based List Price | [`cost-books.md`](references/cost-books.md) |
| A full-term (commitment) value, cost or margin next to the quote total | [`examples/full-term-value.md`](examples/full-term-value.md) |
| Volume, tier, attribute or bundle adjustments; tiers; schedule migration | [`price-adjustment-schedules.md`](references/price-adjustment-schedules.md) |
| Viewing, syncing, exporting/importing or bulk-loading pricing data | [`import-export-and-bulk-data.md`](references/import-export-and-bulk-data.md) |
| Recipes: which tables a procedure may read; subtype; sync | [`pricing-recipes.md`](references/pricing-recipes.md) |
| One-time / term / evergreen selling models; proration settings and policies | [`proration-and-selling-models.md`](references/proration-and-selling-models.md) |
| Uplift and CPI: revision policies, index rates, regions, renewal math | [`price-revision-policies.md`](references/price-revision-policies.md) |
| A Calculate Price button; action parameters; constant resources | [`pricing-actions.md`](references/pricing-actions.md) |
| A second currency: what to enable, which records need a row per currency, rules and wrong-currency prices | [`references/import-export-and-bulk-data.md` → Adding a currency](references/import-export-and-bulk-data.md#adding-a-currency), [`multicurrency.md`](references/multicurrency.md) |
| Reps without field access to a pricing input; Elevated Data Access | [`elevated-data-access.md`](references/elevated-data-access.md) |
| Contract prices on bundles; contract activation refresh | [`contract-pricing.md`](references/contract-pricing.md) |
| An end-to-end Help example to follow | [`examples/README.md`](examples/README.md) |
| An element's fields, ordering, errors | [`../pricing-procedures/SKILL.md`](../pricing-procedures/SKILL.md) |
| How this repo builds recipes, plans and pricing data | [`../pricing-wiring/SKILL.md`](../pricing-wiring/SKILL.md) |

## <a name="discovery"></a>Discovery

Find out what the org already has before you create anything:

```bash
# Settings: Salesforce Pricing on, waterfall, logs, parallel execution
sf project retrieve start --target-org <sf_alias> -m Settings:IndustriesPricing

# Who holds the pricing permission sets
sf data query --target-org <sf_alias> -q "SELECT PermissionSet.Name, Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name LIKE 'CorePricing%'"

# Price books and entry counts
sf data query --target-org <sf_alias> -q "SELECT Pricebook2.Name, COUNT(Id) FROM PricebookEntry GROUP BY Pricebook2.Name"

# Adjustment schedules
sf data query --target-org <sf_alias> -q "SELECT Name, ScheduleType, IsActive, EffectiveFrom, EffectiveTo FROM PriceAdjustmentSchedule"

# Decision-table freshness (repo task; any org it can authenticate to)
cci task run check_decision_table_freshness --org <cci_alias>
```

Then find the procedure the org runs with
[`../pricing-procedures/SKILL.md` → Discovery](../pricing-procedures/SKILL.md#discovery).

## Setup order

The Help basic setup, with the owner of each step:

1. Turn on Salesforce Pricing; assign licenses and permission sets
   ([`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md)).
2. Selling models, price books and entries; cost books if used
   ([`proration-and-selling-models.md`](references/proration-and-selling-models.md),
   [`price-books.md`](references/price-books.md), [`cost-books.md`](references/cost-books.md)).
3. Adjustment schedules and revision policies as needed
   ([`price-adjustment-schedules.md`](references/price-adjustment-schedules.md),
   [`price-revision-policies.md`](references/price-revision-policies.md)).
4. Decision tables active and refreshed ([`../decision-tables/SKILL.md`](../decision-tables/SKILL.md)),
   mapped in the recipe ([`pricing-recipes.md`](references/pricing-recipes.md)).
5. Context definition and tags ([`../context-service/SKILL.md`](../context-service/SKILL.md)).
6. Clone a procedure, configure its elements, Simulate, activate, point Revenue Settings at
   it ([`../pricing-procedures/SKILL.md`](../pricing-procedures/SKILL.md)).
7. Waterfall, price logs, page layouts, sharing, pricing actions
   ([`../pricing-procedures/references/runtime-and-observability.md`](../pricing-procedures/references/runtime-and-observability.md),
   [`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md),
   [`pricing-actions.md`](references/pricing-actions.md)).

## Examples

**Runtime user prices nothing in the UI.** Check the Run Time permission set, then the
org-wide defaults for Price Book, Expression Set and Price Adjustment Schedule
([`references/org-enablement-and-permissions.md` → Record sharing](references/org-enablement-and-permissions.md#record-sharing)).

**New volume discount is ignored.** Confirm the tiers are in date (an inactive schedule still prices on 264)
([`price-adjustment-schedules.md`](references/price-adjustment-schedules.md)), refresh the adjustment
tier table, then check the Volume Discount element
([`../pricing-procedures/references/elements/volume-and-tier-discount.md`](../pricing-procedures/references/elements/volume-and-tier-discount.md)).

**Price Propagation is off in the shipped procedures, on purpose.** Every pricing procedure the repo ships sets
`IsPropagationEnabled` false on its Pricing Setting step, and the owner decided to keep it off (todo 506). Before
turning it on in a copy, read
[`../pricing-procedures/references/elements/price-propagation.md`](../pricing-procedures/references/elements/price-propagation.md):
what the element computes, its placement rules next to Discount Distribution Service, and what was measured.

**A custom decision table is not offered in the Builder.** Map it in the recipe for the
procedure's subtype and sync ([`pricing-recipes.md`](references/pricing-recipes.md)).

**Renewal uplift by CPI.** Create the index rates and revision policy
([`price-revision-policies.md`](references/price-revision-policies.md)), then configure the Price
Revision element ([`../pricing-procedures/references/elements/price-revision.md`](../pricing-procedures/references/elements/price-revision.md)).
This repo's CPI data load is in [`../pricing-wiring/references/price-revision-cpi.md`](../pricing-wiring/references/price-revision-cpi.md).

## Validation Checks

Before calling a setup change done:

- [ ] Salesforce Pricing is on and the right users hold Design Time / Run Time.
- [ ] The records you created are active and within their validity dates.
- [ ] Every decision table that reads them was refreshed after the change.
- [ ] The tables the procedure needs are mapped in the default recipe of its subtype.
- [ ] Simulate returns the expected values, and a real quote re-prices to them.

For edits to this skill, run with the gate interpreter (`.venv`, Python 3.13 to match CI; see
`docs/guides/local-installation.md`). Activate it first, or call `.venv/bin/python` (in a
worktree, `.venv` lives in the main checkout):

```bash
.venv/bin/python scripts/ai/analyze_agent_tooling.py check
.venv/bin/python scripts/ai/skill_manifest.py --check
```

### Org read-back

A save, a load or a task that returns success is not the read-back. Each sub-file's **Verify**
section holds the full queries; the bullets name the query and the comparison. Wait for: none
unless a bullet says otherwise (the writes are synchronous), but the decision-table refresh that
follows any of them is asynchronous and has its own read-back (`decision-tables`).

- **Enablement and permissions** (Salesforce Pricing on, permission set and license assignment).
  Query `PermissionSetAssignment` and `PermissionSetLicenseAssign` as in
  [`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md#verify), and retrieve
  `Settings:IndustriesPricing`. Expect one row per intended user and set, and
  `enableSalesforcePricing` true. A user missing from the result is not assigned.
- **Price books, cost books and entries** (Setup, bulk edit or load). Query `PricebookEntry`
  (`CurrencyIsoCode` only in a multicurrency org) or `CostBookEntry` as in
  [`price-books.md`](references/price-books.md) and [`cost-books.md`](references/cost-books.md). Compare with the source
  rows: one row per product, selling model and currency, none duplicated, `UnitPrice` or `Cost`,
  `IsActive` and the effective dates equal to the source. A `COUNT(Id)` alone does not show a
  wrong price.
- **Adjustment schedules, tiers and revision policies.** Query `PriceAdjustmentSchedule`,
  `PriceAdjustmentTier`, `PriceRevisionPolicy` and `IndexRate` as in
  [`price-adjustment-schedules.md`](references/price-adjustment-schedules.md#verify) and
  [`price-revision-policies.md`](references/price-revision-policies.md). Compare `IsActive`, the effective
  dates, bounds, `TierValue` and `Rate` with the source, one row per tier, none overlapping.
- **Selling models and proration policies.** Query `ProductSellingModel`, `ProrationPolicy` and
  `ProductSellingModelOption` as in [`proration-and-selling-models.md`](references/proration-and-selling-models.md);
  the term, unit and policy equal what you set and the option row ties the product to its model.
- **Recipe mapping and sync.** Query `PricingRecipe` and `PricingRecipeTableMapping` with
  `--use-tooling-api` as in [`pricing-recipes.md`](references/pricing-recipes.md#verify): exactly one mapping
  per needed component type. A Sync or schedule is asynchronous: wait for the table's
  later sync stamp (the later of `LastSyncDate` and `LastIncrementalSyncDate`) to pass the time of the write and `RefreshStatus` to read `Completed`, up to about 10 minutes, as `decision-tables` -> **Org read-back** says. A `Failed` refresh, or one still running at the limit, is a failure; `CompletedWithWarnings` is not a pass (report its `RefreshFailureReason`).
- **Attribute-based adjustments** (`AttributeBasedAdjustment` writes; sign and posted-value behavior in
  [`price-adjustment-schedules.md`](references/price-adjustment-schedules.md)). Wait for: none; the DML is
  synchronous, but the decision-table refresh that follows is not (`decision-tables`). Query
  `SELECT Id, AdjustmentType, AdjustmentValue FROM AttributeBasedAdjustment WHERE Id = '<adjustment>'` and
  compare the type and the signed value with what you intended (a positive Percentage is a discount, a
  negative one a markup) [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. Then price a line
  (Place POST, then read `QuoteLineItem.UnitPrice`, `NetUnitPrice` and `Discount`) and compare it with the hand-computed value.
- **Pricing actions.** Query `PricingActionParameters` (Tooling) as in
  [`pricing-actions.md`](references/pricing-actions.md#data-and-automation); the procedure and effective
  dates equal what you set. Whether a button or LWC placement works is read by a person on the
  record page: "unverified: human must read back".
- **End to end.** Price one line (Simulate, then a real quote reprice) and compare it with the
  source price; this is the only check that a stale table or a wrong mapping shows up in.

## Sub-files

- [`org-enablement-and-permissions.md`](references/org-enablement-and-permissions.md) — turn on
  Salesforce Pricing, basic and advanced setup, settings, page layouts, permission sets and
  personas, record sharing, Einstein tag suggestions, a pre-build checklist.
- [`price-books.md`](references/price-books.md) — price books and entries: selling model, currency,
  validity, and how List Price reads them.
- [`cost-books.md`](references/cost-books.md) — cost books and entries, and the Help-vs-repo note on
  cost-based pricing.
- [`price-adjustment-schedules.md`](references/price-adjustment-schedules.md) — volume, tier,
  attribute and bundle adjustment schedules, tiers, and migration.
- [`attribute-adjustment-bulk-load.md`](references/attribute-adjustment-bulk-load.md) — runbook for bulk-creating
  attribute-based adjustments: load order, one batch per rule, hash mismatch repair.
- [`import-export-and-bulk-data.md`](references/import-export-and-bulk-data.md) — viewing and syncing
  pricing data, the after-load refresh rule, packaged export/import, bulk loads and edits.
- [`pricing-recipes.md`](references/pricing-recipes.md) — recipe concept, the active recipe, subtype,
  table mappings, sync paths, scheduled refresh flows.
- [`proration-and-selling-models.md`](references/proration-and-selling-models.md) — selling models,
  term settings, proration policies, worked period examples.
- [`price-revision-policies.md`](references/price-revision-policies.md) — flat and price-index
  policies, index rates, regions, overlap rules, renewal math.
- [`pricing-actions.md`](references/pricing-actions.md) — Calculate Price actions, action parameters,
  button or LWC placement, constant resources, how an action picks its procedure.
- [`multicurrency.md`](references/multicurrency.md) — currency rules, lookup `CurrencyIsoCode`, wrong-currency
  symptoms; this repo's currency flows are in `../pricing-wiring/references/multicurrency-build.md`.
- [`elevated-data-access.md`](references/elevated-data-access.md) — pricing for reps without FLS on an input,
  the setting, measured behavior and how to test with a no-FLS rep.
- [`contract-pricing.md`](references/contract-pricing.md) — what a contract price does to a bundle root and its children, and when its
  decision tables refresh.
- [`examples/README.md`](examples/README.md) — index of Help end-to-end walkthroughs:
  - [`examples/simple-pricing-procedure.md`](examples/simple-pricing-procedure.md) — list
    price, volume and manual discount, aggregate.
  - [`examples/lowest-price-across-price-books.md`](examples/lowest-price-across-price-books.md)
    — minimum list price with output resolution.
  - [`examples/sequential-discounts.md`](examples/sequential-discounts.md) — discounts
    applied one after another.
  - [`examples/pricing-action-button.md`](examples/pricing-action-button.md) — Calculate
    Price on an Opportunity.
  - [`examples/cost-and-margin.md`](examples/cost-and-margin.md) — unit cost, line
    cost and margin, and a quote total cost, from cost book entries (repo wiring; Help has only an
    illustrative custom-field example); term-line cost × `PricingTermCount`; `Margin` in percent units.
  - [`examples/full-term-value.md`](examples/full-term-value.md) — a full-term value,
    cost and margin next to the platform's one-period total: per-line fields written by the
    procedure, quote roll-ups and formulas, a fee on a product subset; the months left on
    an amendment and the segment's months in a group ramp.
