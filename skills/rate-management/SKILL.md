---
name: rate-management
description: >-
  Design, set up, and verify Revenue Cloud Rate Management for usage products: rate cards
  and rate card entries (base and tier), tier and volume rate adjustments, negotiated and
  commitment rates, rating procedures and rating discovery procedures, the decision
  tables they read, permissions, the rating waterfall, and the rating APIs. Use when
  choosing how a usage resource is priced, mapping a price book to rate cards, cloning
  or activating a rating procedure, or asking why a rate is missing or wrong. Use
  usage-consumption to build, rate and verify metered demos, and expression-sets for
  generic procedure authoring.
metadata:
  area: transactions
  title: "Rate Management"
  router: "Set up rate cards, tiers, rating and rating discovery procedures for usage products"
  version: "1.0.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Rate Management — Rates, Adjustments and Rating Procedures

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Rate Management defines what a usage resource costs and how that rate is adjusted. Rate
Management is one of five Usage Management capabilities (usage modeling, rate management,
usage selling, consumption management, wallets) [Help: ind.um_usage_management]. This
skill covers the design and setup decisions. Usage modeling is in
[`../usage-consumption/references/usage-setup.md`](../usage-consumption/references/usage-setup.md); building, rating and
verifying a metered demo is [`../usage-consumption/SKILL.md`](../usage-consumption/SKILL.md).

Labels: `[Help: id]` is a 264 Help article under `docs/salesforce/264/help/articles/`
(`ind.<id>.htm.md`); `[Repo: path]` is a repo plan note, and `live-verified` means the repo
measured it in a live org; `[inferred]` (or `[inferred from Help]`) is reasoning, not a
measurement. Other claims were not measured in a live org by this skill. A live 264 org
is ground truth over the docs.

## Quick Rules

1. **Rates live on rate card entries, not on products.** A rate card (type Base or Tier)
   holds entries; each entry names a usage resource, a sellable product, a selling model
   and a rate unit of measure [Help: ind.rm_create_a_base_rate_card_entry].
2. **A rate card does nothing until a price book points at it.** Create a Price Book
   Rate Card per card type [Help: ind.rm_create_price_book_rate_cards].
3. **Use Base for a flat per-unit rate; use Tier for range-based adjustments** on that
   rate [Help: ind.rm_create_a_rate_card].
4. **Entries start Draft; activate them.** Active entries accept only limited edits, so
   finish the entry while Draft [Help: ind.rm_create_a_base_rate_card_entry]; its tiers were
   locked once it was Active on this repo's 264 loads
   [Repo: datasets/sfdmu/qb/en-US/qb-rates/README.md].
5. **Start a rating procedure from a clone.** Clone the Default or the Negotiable template
   (Help also allows a custom build), simulate, then activate
   [Help: ind.rm_clone_the_default_rating_procedure].
6. **Rating Setting is always the first element** of a rating procedure
   [Help: ind.rm_element_rating_setting].
7. **Rating reads decision tables.** After any rate-data change, refresh them and wait until each
   one's later sync stamp is after the refresh started and `RefreshStatus` is `Completed` (a refresh
   only queues, and "not Stale" alone can pass too early). When to stop waiting:
   [the wait rule](../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing). See also the refresh section below.
8. **Avoid attribute-based rate cards for usage.** Help says they are not supported in
   Usage Selling and Consumption Management [Help: ind.rm_rate_mngmnt_limits].

## DO NOT

- **DO NOT** treat an activated rate as editable. An Active entry takes limited changes
  (status) [Help: ind.rm_create_a_base_rate_card_entry], and a tier under it is locked on
  this repo's 264 loads [Repo: datasets/sfdmu/qb/en-US/qb-rates/README.md].
  Correct a Draft, or deactivate first.
- **DO NOT** let tier ranges overlap. Bounds are inclusive and tiers cannot overlap
  [Help: ind.rm_create_a_tier_rate_card_entry].
- **DO NOT** mismatch a currency unit of measure code and the org currency ISO code. The
  Help warns a mismatch hides rate cards during selling with no error
  [Help: ind.um_create_units_of_measure].
- **DO NOT** skip the Negotiated Rate Card Entries element before a negotiated tier or volume
  element: the Negotiated Rate Card Entries output feeds that adjustment
  [Help: ind.rm_add_negotiated_tierbased_rate_adjustment].
- **DO NOT** use CSV-based decision tables or decision matrices for rating; Help says
  Rate Management does not support them [Help: ind.rm_rate_mngmnt_limits].
- **DO NOT** assume a fresh decision table after a rate change. Refresh and wait; a stale
  table prices with the old rate and does not error
  [Repo: datasets/sfdmu/qb/en-US/qb-rates/README.md]. See ../decision-tables/SKILL.md.
- **DO NOT** reload rate plans into an org with live usage assets without reading
  [`../usage-consumption/SKILL.md`](../usage-consumption/SKILL.md) DO NOT list.

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Pick base vs tier vs volume, negotiable or not | Yes | Decision guide below. |
| Create or map rate cards, entries, price book rate cards | Yes | Model below. |
| Clone, edit, simulate, activate a rating or discovery procedure | Yes | [rating-procedures.md](references/rating-procedures.md). |
| A rate is missing, zero or stale at quote or rating time | Yes | Verification below, then `usage-consumption`. |
| Enable Usage/Rate Management, permissions | Yes | Setup below. |
| Units of measure, usage resources, policies, grants | No | [`usage-setup.md`](../usage-consumption/references/usage-setup.md). |
| Record usage, orchestrate, drawdown, verify rated summaries | No | `usage-consumption`. |
| Generic expression-set CRUD or overlays | No | `expression-sets`. |
| Pricing procedure elements (non-usage pricing) | No | `pricing-procedures`. |
| Rate object fields and relationships | Partly | [`rates.md`](../revenue-cloud-data-model/references/domains/rates.md). |

## Model

```
PriceBook --PriceBookRateCard--> RateCard (Base | Tier)
RateCard --> RateCardEntry (usage resource + product + selling model + rate UoM)
RateCardEntry --> RateAdjustmentByTier (lower/upper bound, adjustment type + value)
```

| Concept | What it is | Source |
|---------|------------|--------|
| Rate card | Group of rules that rate usage resources granted with a sold product; type Base or Tier; date range. Help's create article lists only Base and Tier; its limits article says attribute-based cards are not supported in Usage Selling and Consumption Management; this repo loads one (see below) | [Help: ind.rm_create_a_rate_card, ind.rm_rate_mngmnt_limits], [Repo: datasets/sfdmu/qb/en-US/qb-rates/RateCard.csv] |
| Rate card entry | One rate (or tier set) for a resource, product and selling model; status Draft, Active, Inactive; negotiable flag; effective dates | [Help: ind.rm_rate_card_entries, ind.rm_create_a_base_rate_card_entry, ind.rm_create_a_tier_rate_card_entry] |
| Price book rate card | Maps a price book to a rate card, one per card type | [Help: ind.rm_create_price_book_rate_cards] |
| Tier adjustment | Lower and upper bound plus a Percentage, Amount or Override adjustment | [Help: ind.rm_create_a_tier_rate_card_entry] |
| Rate unit | The entry's unit is a currency or a token unit; the product's usage resource setting decides which is used when selling | [Help: ind.rm_rate_card_entries] |

Token pricing needs two entries: usage to tokens (rate unit is the token unit) and tokens
to currency (rate unit is the currency) [Help: ind.rm_rate_card_entries]. An entry
uses the default unit of measure of its usage resource [Help:
ind.rm_implementation_considerations]. Objects and fields:
[`rates.md`](../revenue-cloud-data-model/references/domains/rates.md).

### Limits worth knowing [Help: ind.rm_rate_mngmnt_limits]

| Item | Default |
|------|---------|
| Rate card entries | 1,200 |
| Adjustment records on tier entries | 3,000 |
| Rating elements per procedure | 70 (max 100) |
| Active decision tables, rating procedures | 50 |
| Active decision tables, rating discovery | 40 |
| Procedure / element run time | 10,000 ms / 5,000 ms |

Quotes and orders cap at 200 lines, 200 line item rate card entries and 800 line item
rate adjustments [Help: ind.um_usage_management_limits].

## Decision guide

Ask the customer, then choose. Each row is what Help says each option does; the choice
rule is `[inferred from Help]` unless noted.

| Question to ask | If yes | If no / other |
|-----------------|--------|---------------|
| Is one flat per-unit rate enough? | Base card, one entry per resource | Add a Tier card for ranges |
| Does the price per unit fall as consumption grows, in bands? | Tier adjustments: each band gets its own discount, applied to the units in that band | See volume |
| Does one discount apply to all units once a threshold is met? | Volume adjustment: a standard flat discount to all units | Use tiers for banded |
| Is the price a fixed amount off, or a replacement rate? | Tier type Amount (flat discount) or Override (replaces the net unit rate) | Percentage |
| Does each customer get their own rates? | Mark entries negotiable; use the Negotiable Rating Procedure | Non-negotiable, Default procedure |
| Is the rate tied to a commitment? | Commitment product plus Commitment Rate Adjustment | No commitment element |
| Are rates quoted in tokens? | Two entries: usage to token, token to currency | Currency entry only |
| Do rates differ by region or another custom condition? | Rate Adjustment Matrix element on its custom rate adjustment matrix [Help: ind.rm_element_rate_adjustment_matrix]; region is an example condition, and this is not the CSV decision matrix the DO NOT list rules out | Standard elements |
| Must you explain a rate months later? | Enable waterfall persistence | Leave it off; Help advises off for high-volume orgs that don't need step-level history, to avoid storage build-up [Help: ind.rm_enable_rating_waterfall_persistence] |

Tier arithmetic per Help [Help: ind.rm_element_tier_based_rate_discount]: at a unit
rate of 0.50, no discount for the first 10 units, 10% for the next 50 and 20% for the
last 40 gives 5.00 + 22.50 + 16.00 = 43.50. Volume: a 25% discount on 150 units once
100 or more are consumed over the grant [Help: ind.rm_element_volume_based_rate_discount].

Base rate vs negotiated rate card: Help's Negotiable procedure uses asset-level lookup
tables to check whether a rate was negotiated, and falls back to the base rate when not
[Help: ind.rm_element_negotiated_base_rate]. Choose Negotiable only when per-asset or
per-binding-target rates are a requirement; the Negotiable procedure needs more lookup
tables and Transaction Management
[Help: ind.rm_prereqs_to_build_rating_procedures]. How the negotiated rate
is captured at quote time is not measured here.

Commitment rate behavior after the commitment is used (bounded object rate vs lowest
commitment rate) is a usage commitment policy choice, covered in
[`usage-setup.md`](../usage-consumption/references/usage-setup.md) and
[`usage-consumption`](../usage-consumption/SKILL.md) (How Drawdown Actually Works).

## Setup

Order [Help: ind.rm_rate_management_setup]:

1. Enable Usage Management, then Rate Management (Setup, Usage Management Settings;
   needs Customize Application) [Help: ind.rm_enable_rate_management,
   ind.um_enable_usage_management].
2. Enable Rating Waterfall; optionally enable waterfall persistence (Rate Management
   Admin) [Help: ind.rm_enable_rating_waterfall_persistence].
3. Create price book rate cards, rate cards and entries.
4. Clone a rating procedure; simulate; activate.
5. Clone and configure a rating discovery procedure.
6. Set up record sharing so runtime users can read the designers' data
   [Help: ind.rm_rate_management_setup].

Permissions [Help: ind.rm_rate_management_psls, ind.rm_key_roles_in_rate_management]:

| Permission set license | Gives | Personas |
|------------------------|-------|----------|
| Rate Management Design Time | CRUD on design-time objects | Admin, Design Time User |
| Rate Management Run Time | Read runtime data, call the APIs | Manager, Run Time User |

Building rating procedures also needs context definition and decision table access, and
cloning a discovery procedure needs Pricing Discovery as well
[Help: ind.rm_prereqs_to_build_rating_procedures,
ind.rm_clone_the_default_rating_discovery_procedure]. Rate Management is not supported
on mobile, and Rate Management objects can't create records in Data Cloud
[Help: ind.rm_rate_mngmnt_limits]. Repo permission sets:
`docs/references/revenue-cloud-permissions.md`.

## Rating and discovery procedures

Detail in [rating-procedures.md](references/rating-procedures.md). Summary:

| Procedure | Job | Context definition |
|-----------|-----|--------------------|
| Rating procedure | Calculate the net rate of a usage resource; ordered rating elements | `RateManagementContext` (maps Usage Ratable Summary) |
| Rating discovery procedure | Fetch binding objects, rate cards, entries and adjustments for products and resources in a price book, for quoting | `RatingDiscoveryContext` |

Both are expression sets; authoring mechanics, overlays and activation are in
[`../expression-sets/SKILL.md`](../expression-sets/SKILL.md). Revenue Settings holds the
default usage rating discovery procedure the rating API needs
(`docs/api/rate-management-apis-reference.md`).

## Decision tables and refresh

Rating elements call lookup tables (decision tables): Rate Card Entries 2, Rate
Adjustment by Volume/Tier/Attribute Entries 2 for non-negotiable rates. Negotiable rates
drop the Attribute table and add the asset, binding object, by-Rate-Card-Entry-ID and
Commitment-based tables
[Help: ind.rm_prereqs_to_build_rating_procedures]. Discovery uses its own lookup tables,
mostly resolution tables [Help: ind.rm_rating_discovery_procedures]. Help offers
real-time data as an alternative to decision tables for six elements (listed in
rating-procedures.md), trading performance for freshness; real-time does not support
"not matches" or "contains" [Help: ind.rm_implementation_considerations].

In this repo the lists are `dt_rating_decision_tables` and
`dt_rating_discovery_decision_tables` in `cumulusci.yml`. Edits to rate card setup data
(cards, entries, tiers) have no runtime refresh. Order activation queues a refresh of only
the tables named in `RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info`: the
asset and binding-object tables and `Commitment_based_Rate_Adjustment` (see
[usage-consumption](../usage-consumption/SKILL.md) DO NOT). The flow's start element sets
`flowRunAsUser` TriggeringUser [Repo]. It ran as the activating user, and its refreshes ran for a
non-admin [Measured: 2026-11-18, 264, scratch, one org] ([decision-tables](../decision-tables/SKILL.md) rule 1). At build
time the `refresh_all_decision_tables` flow (run by
`prepare_rlm_org`) refreshes the listed tables via `refresh_dt_rating` and
`refresh_dt_rating_discovery` when the `rating` flag is on (the flow runs
`refresh_dt_asset` first, but all eight of that task's tables are also in the rating list);
`prepare_rating` itself does not. After that, use the
Decision Table Manager's stale-only refresh, and confirm it as in **Org read-back** below. See
[`../decision-tables/SKILL.md`](../decision-tables/SKILL.md) (`RateCardEntry` feeds
several tables; refresh after adding a rate).

## APIs

| API | Path (v68.0) | Notes |
|-----|--------------|-------|
| Get rate plan | `GET /connect/core-rating/rate-plan` | One price book and one product; needs `contextId` and `procedureApiName`; runtime permission and a default discovery procedure in Revenue Settings |
| Get rating waterfall | `GET /connect/core-pricing/waterfall/{ref}/{executionId}?usageType=Rating` | Persisted waterfall; needs persistence enabled. For pricing, `ref` is the `PriceWaterfallIdentifier` part before its last colon, and a Place-created line's record id fails (`pricing-procedures` → runtime-and-observability.md) [Open: the same for rating; control: the pricing waterfall call] |

Reference:
[`docs/api/rate-management-apis-reference.md`](../../docs/api/rate-management-apis-reference.md);
family index: [`../rlm-business-apis/SKILL.md`](../rlm-business-apis/SKILL.md).

## What this repo ships

Snapshot; discover with `rg -n -i "rate.?card|rating" cumulusci.yml` and `ls datasets/sfdmu`.

| Piece | Where |
|-------|-------|
| Rate card, entry, tier, price book rate card data | `datasets/sfdmu/qb/en-US/qb-rates`, `datasets/sfdmu/q3/en-US/q3-rates` (`insert_qb_rates_data`, `insert_q3_rates_data`) |
| Attribute rate card | `qb-rates` also loads an Attribute-type card with no price book rate card [Repo: datasets/sfdmu/qb/en-US/qb-rates/RateCard.csv, PriceBookRateCard.csv]. Help says Usage Selling and Consumption Management does not support attribute-based rate cards (Quick Rule 8); do not build on it |
| Usage resources and PURs, policies and grants | `qb-rating`, `qb-rating-entitlements` (and `q3-` equivalents) |
| Flow | `prepare_rating`: load, `activate_rating_records`, `activate_rates` (REST; the Apex DML path failed on Release 262 [Repo: tasks/rlm_activate_rates.py]). Every step needs `rating`; the rates load and both activations also need `rates`; loads need `refresh` off and `qb` on; the q3 loads need `q3` too and run after the qb ones [Repo: cumulusci.yml] |
| Procedures | `RLM_DefaultRatingProcedure`, `Negotiable_Rating_Procedure`, `RLM_DefaultRatingDiscoveryProcedure` (see `expression-sets`) |
| Revenue Settings | `configure_revenue_settings` sets the usage rating discovery procedure |
| Extended context | `extend_context_rate_management` and `extend_context_rating_discovery`, both only when `rating` is on |

## Examples

### Example 1 — "Customer wants volume discounts on API calls"

1. Ask: bands (each band its own discount) or one discount past a threshold?
2. Bands: a Tier card, one entry for the resource and product, tiers with inclusive,
   non-overlapping bounds and a Percentage adjustment. Threshold: Volume adjustment.
3. Map the price book with a Price Book Rate Card; activate the entry.
4. Refresh decision tables and wait as in rule 7; then simulate the rating procedure with a
   known quantity and compare with the arithmetic above.

### Example 2 — "Rated amount ignores the new rate"

1. Is the entry Active and in its date range, on a card mapped to the price book?
2. `check_decision_table_freshness`: is a rating table Stale? Refresh and wait (rule 7).
3. Simulate and read the waterfall to find the step that picked the old rate.
4. Still wrong: follow `usage-consumption` Example 1 (ordering) before blaming rates.

### Example 3 — "Per-customer negotiated rates"

1. Confirm entries are marked negotiable; use the Negotiable procedure clone.
2. Order elements: Rating Setting first, Negotiated Rate Card Entries before any
   negotiated tier or volume element.
3. Confirm Transaction Management is on, since asset-based tables need it.

## Validation Checks

- Every active entry has a price book rate card path; tiers do not overlap.
- The rating procedure simulates to the hand-computed rate, and the Waterfall shows
  each step [Help: ind.rm_simulate_activate_rating_procedure].
- `cci task run check_decision_table_freshness --org <cci_alias>` shows no Stale rating
  table after the last rate change.
- Usage product validator passes on the product [Help: ind.um_run_validator].
- Live rating of recorded usage: `usage-consumption` verification.
- Repo checks: `python scripts/ai/skill_manifest.py --check` and
  `python scripts/ai/analyze_agent_tooling.py check`.

### Org read-back

- **Rate cards, entries, tiers and price book mapping (Setup, or the `qb-rates` load):** synchronous. Count
  with `sf data query -q "SELECT COUNT() FROM RateCardEntry" --target-org <sf_alias_or_username>` (same for
  `RateAdjustmentByTier`, `RateCard`, `PriceBookRateCard`) and record the count before the write. The
  `qb-rates` plan upserts (existing `RateCardEntry` rows are skipped, then updated by pass 2; see below), so a key
  the org already holds adds no row: each count must grow by exactly the
  plan keys (each object's `externalId` in the plan's `export.json`) the org lacked before the load. On an org with none of them that is the CSV rows in
  `datasets/sfdmu/qb/en-US/qb-rates` (126, 128, 3, 2 at the time of writing); after a partial load it is only
  the missing keys. A rerun must not change them (duplicates show as growth), and the key join below must
  find every CSV key exactly once. Then `SELECT Rate, Status, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCard.Name FROM RateCardEntry` and
  `SELECT LowerBound, UpperBound, AdjustmentType, AdjustmentValue, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCardEntry.RateCard.Name FROM RateAdjustmentByTier`.
  Join on the plan's full key (entry: SKU, rate card, usage resource, unit code; tier: those plus
  `LowerBound` and `UpperBound`) and compare `Rate`, bounds, type and value to the CSV.
  `Status` differs by design: the CSV holds Draft and
  `activate_rates` sets Active, so compare Status to Active after activation. Order both queries by the key and diff row by row (one rate card can hold many entries with different
  `Rate`). An existing Active entry keeps its org values, so a changed CSV rate does not show on it; the
  pass-2 `Update` does overwrite `Rate` on Draft entries. SOQL returns at most 50,000
  rows, so a count above that needs a split query.
- **Activation:** `SELECT COUNT() FROM RateCardEntry WHERE Status = 'Draft' AND Product.StockKeepingUnit IN (<the plan's SKUs>)`
  must be 0 after `activate_rates` (nonzero is a partial or failed activation). An org-wide count also
  includes unrelated Draft entries; use it only if it matches the Draft count recorded before the write.
- **Decision table refresh after a rate change:** asynchronous; the flow or `refresh_all_decision_tables` /
  `manage_decision_tables` triggers it, not the check. Wait (up to about 10 minutes) until each refreshed
  rating table passes the `DecisionTable` query in `decision-tables` -> **Org read-back**: later sync stamp
  after the refresh started, `RefreshStatus` `Completed`. `Failed` or `CompletedWithWarnings` with a stamp after the refresh started is
  a stop (report its `RefreshFailureReason`), and so is any table without both at the limit; with an older
  stamp, the status can be left over from an earlier refresh. Then
  `cci task run check_decision_table_freshness --org <cci_alias>` must list no rating table Stale; a table
  reading Not comparable has no verdict, so the stamp and `RefreshStatus` are its whole read-back. Fresh proves a
  refresh ran, not that the stored rate equals the intended one. Then simulate the rating procedure with a
  known quantity and compare with the hand-computed rate. A rating procedure clone or activation made in
  Setup has no query here: unverified, human must read back (Setup, Expression Set status).

## Related Skills

`usage-consumption`, `decision-tables`, `expression-sets`, `pricing-procedures`,
`pricing-setup`, `rlm-business-apis`, `revenue-cloud-data-model`, `revenue-cloud-docs`.
