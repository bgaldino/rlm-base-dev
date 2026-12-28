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
  version: "2.2.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "rate-management-license,usage-management-license,build-support"
---

# Rate Management — Rates, Adjustments and Rating Procedures

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Rate Management, one of five Usage Management capabilities [Help: ind.um_usage_management],
defines what a usage resource costs and how that rate is adjusted. This
skill covers the design and setup decisions. Usage modeling is in
[`usage-setup.md`](../usage-consumption/references/usage-setup.md); building, rating and
verifying a metered demo is [`usage-consumption`](../usage-consumption/SKILL.md).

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
4. **Entries start Draft; activate them.** Finish the entry while Draft
   [Help: ind.rm_create_a_base_rate_card_entry]. Once Active or Inactive, it takes only status
   changes, and an Active entry's tiers are locked
   ([measured](../sfdmu-data-plans/references/reload-and-status-objects.md)).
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

- **DO NOT** treat an activated rate as editable (rule 4). Correct a Draft, or create a new
  one ([measured](../sfdmu-data-plans/references/reload-and-status-objects.md)).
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
  [Repo: datasets/sfdmu/qb/en-US/qb-rates/README.md]. See `decision-tables`.
- **DO NOT** reload rate plans into an org with live usage assets without reading
  [`usage-consumption`](../usage-consumption/SKILL.md) DO NOT list.

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Pick base vs tier vs volume, negotiable or not | Yes | Decision guide below. |
| Create or map rate cards, entries, price book rate cards | Yes | Model below. |
| Clone, edit, simulate, activate a rating or discovery procedure | Yes | [rating-procedures.md](references/rating-procedures.md). |
| A rate is missing, zero or stale at quote or rating time | Yes | Verification below, then `usage-consumption`. |
| Enable Usage/Rate Management, permissions | Yes | [setup-and-limits.md](references/setup-and-limits.md). |
| Units of measure, usage resources, policies, grants | No | [`usage-setup.md`](../usage-consumption/references/usage-setup.md). |
| Record usage, orchestrate, drawdown, verify rated summaries | No | `usage-consumption`. |
| Generic expression-set CRUD or overlays | No | `expression-sets`. |
| Pricing procedure elements (non-usage pricing) | No | `pricing-procedures`. |
| Rate object fields and relationships | Partly | [`rates.md`](../revenue-cloud-data-model/references/domains/rates.md). |

## Sub-files

- [rating-procedures.md](references/rating-procedures.md): read when cloning, extending, simulating or debugging a rating
  or discovery procedure.
- [setup-and-limits.md](references/setup-and-limits.md): read when enabling the feature, assigning permissions, sizing
  against limits, or checking a rate by hand.
- [shipped-rating.md](references/shipped-rating.md): read before loading or reusing the repo's rate data, and for what a
  build refreshes.
- [verification.md](references/verification.md): read when an org read-back looks wrong.

## Model

```
PriceBook --PriceBookRateCard--> RateCard (Base | Tier)
RateCard --> RateCardEntry (usage resource + product + selling model + rate UoM)
RateCardEntry --> RateAdjustmentByTier (lower/upper bound, adjustment type + value)
```

| Concept | What it is | Source |
|---------|------------|--------|
| Rate card | Group of rules that rate usage resources granted with a sold product; type Base or Tier; date range. Attribute-based cards: Quick Rule 8 | [Help: ind.rm_create_a_rate_card] |
| Rate card entry | One rate (or tier set) for a resource, product and selling model; status Draft, Active, Inactive; negotiable flag; effective dates | [Help: ind.rm_rate_card_entries, ind.rm_create_a_base_rate_card_entry, ind.rm_create_a_tier_rate_card_entry] |
| Price book rate card | Maps a price book to a rate card, one per card type | [Help: ind.rm_create_price_book_rate_cards] |
| Tier adjustment | Lower and upper bound plus a Percentage, Amount or Override adjustment | [Help: ind.rm_create_a_tier_rate_card_entry] |
| Rate unit | The entry's unit is a currency or a token unit; the product's usage resource setting decides which is used when selling | [Help: ind.rm_rate_card_entries] |

Token pricing needs two entries: usage to tokens (rate unit is the token unit) and tokens
to currency (rate unit is the currency) [Help: ind.rm_rate_card_entries]. An entry
uses the default unit of measure of its usage resource [Help:
ind.rm_implementation_considerations]. Objects and fields:
[`rates.md`](../revenue-cloud-data-model/references/domains/rates.md).

## Decision guide

Ask the customer, then choose. Each row is what Help says each option does; the choice is `[inferred from Help]`
unless noted.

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

Read [setup-and-limits.md](references/setup-and-limits.md#worked-tier-and-volume-arithmetic) for the tier and volume
arithmetic to check a simulation against, and
[base against negotiated](references/setup-and-limits.md#base-rate-or-negotiated-rate-card) before choosing the Negotiable
procedure: choose it only when per-asset or per-binding-target rates are a requirement.

The rate after a commitment is used (bounded object rate vs lowest commitment rate) is a usage commitment policy choice:
[`usage-setup.md`](../usage-consumption/references/usage-setup.md) and
[`usage-consumption`](../usage-consumption/SKILL.md) (How Drawdown Actually Works).

## Setup

Order [Help: ind.rm_rate_management_setup]: enable Usage Management, then Rate Management; enable Rating Waterfall
(persistence is optional); create
price book rate cards, rate cards and entries; clone, simulate and activate a rating procedure; clone and configure a
rating discovery procedure; set up record sharing so runtime users can read the designers' data. Read
[setup-and-limits.md](references/setup-and-limits.md) for each step, the permission set licenses and who needs which, what
building or cloning a procedure needs beyond them, and the limits (entries, tiers, elements, active tables, run time,
lines per quote, no mobile support, no Data Cloud records).

## Rating and discovery procedures

See [rating-procedures.md](references/rating-procedures.md).

| Procedure | Job | Context definition |
|-----------|-----|--------------------|
| Rating procedure | Calculate the net rate of a usage resource; ordered rating elements | `RateManagementContext` (maps Usage Ratable Summary) |
| Rating discovery procedure | Fetch binding objects, rate cards, entries and adjustments for products and resources in a price book, for quoting | `RatingDiscoveryContext` |

Both are expression sets; authoring mechanics, overlays and activation:
[`expression-sets`](../expression-sets/SKILL.md). Revenue Settings holds the
default usage rating discovery procedure the rating API needs
(`docs/api/rate-management-apis-reference.md`).

## Decision tables and refresh

Rating elements call lookup tables (decision tables); negotiable rates and discovery use different ones. Help offers
real-time data as an alternative for six elements, trading performance for freshness. The tables per procedure, those
elements and what real-time does not support: [rating-procedures.md](references/rating-procedures.md#lookup-tables-in-short).

Edits to rate card setup data (cards, entries, tiers) have no runtime refresh: after one, use the
Decision Table Manager's stale-only refresh, and confirm it as in **Org read-back** below. Order activation queues a refresh of
only the asset and binding-object tables and `Commitment_based_Rate_Adjustment`, and `prepare_rating` itself refreshes none.
What a build refreshes, and the activation flow: [shipped-rating.md](references/shipped-rating.md#decision-table-refresh-in-this-repo). See
[`decision-tables`](../decision-tables/SKILL.md) (`RateCardEntry` feeds
several tables; refresh after adding a rate).

## APIs

| API | Path (v68.0) | Notes |
|-----|--------------|-------|
| Get rate plan | `GET /connect/core-rating/rate-plan` | One price book and one product; needs `contextId` and `procedureApiName`; runtime permission and a default discovery procedure in Revenue Settings |
| Get rating waterfall | `GET /connect/core-pricing/waterfall/{ref}/{executionId}?usageType=Rating` | Persisted waterfall; needs persistence enabled. What to pass as `ref`: [rating-procedures.md](references/rating-procedures.md#waterfall) |

Reference:
[`docs/api/rate-management-apis-reference.md`](../../docs/api/rate-management-apis-reference.md);
family index: [`rlm-business-apis`](../rlm-business-apis/SKILL.md).

## What this repo ships

Read [shipped-rating.md](references/shipped-rating.md) before loading or reusing the repo's rate data, procedures or
contexts: the data plans and tasks, the `prepare_rating` flow with its flags, and the attribute-based card `qb-rates` loads,
which you must not build on (Quick Rule 8).

## Examples

### Example 1 — "Customer wants volume discounts on API calls"

1. Ask: bands (each band its own discount) or one discount past a threshold?
2. Bands: a Tier card, one entry for the resource and product, tiers with inclusive,
   non-overlapping bounds and a Percentage adjustment. Threshold: Volume adjustment.
3. Map the price book with a Price Book Rate Card; activate the entry.
4. Refresh decision tables and wait as in rule 7; then simulate the rating procedure with a
   known quantity and compare with the
   [worked arithmetic](references/setup-and-limits.md#worked-tier-and-volume-arithmetic).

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

In full, with partial loads and leftover statuses: [verification.md](references/verification.md).

- **Rate cards, entries, tiers and price book mapping (Setup, or the `qb-rates` load):** synchronous. Before the write,
  record `SELECT COUNT() FROM RateCardEntry` (same for `RateAdjustmentByTier`, `RateCard`, `PriceBookRateCard`), run with
  `sf data query -q "<query>" --target-org <sf_alias_or_username>`. Each count must grow by exactly the plan keys (each
  object's `externalId` in the plan's `export.json`) the org lacked before the load, and a rerun must not change it. Then
  `SELECT Rate, Status, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCard.Name FROM RateCardEntry` and
  `SELECT LowerBound, UpperBound, AdjustmentType, AdjustmentValue, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCardEntry.RateCard.Name FROM RateAdjustmentByTier`.
  Join on the plan's full key (entry: SKU, rate card, usage resource, unit code; tier: those plus
  `LowerBound` and `UpperBound`), find every CSV key exactly once, and compare `Rate`, bounds, type and value to the CSV.
  Compare `Status` to Active after activation (the CSV holds Draft). An existing Active entry keeps its org values, so a
  changed CSV rate does not show; the load overwrites `Rate` on Draft entries.
- **Activation:** `SELECT COUNT() FROM RateCardEntry WHERE Status = 'Draft' AND Product.StockKeepingUnit IN (<the plan's SKUs>)`
  must be 0 after `activate_rates` (else a partial or failed activation).
- **Decision table refresh after a rate change:** asynchronous. Wait (up to about 10 minutes) until each refreshed
  rating table passes the `DecisionTable` query in `decision-tables` -> **Org read-back**: later sync stamp
  after the refresh started, `RefreshStatus` `Completed`. `Failed` or `CompletedWithWarnings` with a stamp after the refresh started is
  a stop (report its `RefreshFailureReason`), and so is any table without both at the limit. Then
  `cci task run check_decision_table_freshness --org <cci_alias>` must list no rating table Stale (Not comparable is no
  verdict: the stamp and `RefreshStatus` are then the whole read-back). Fresh proves a
  refresh ran, not that the stored rate equals the intended one, so simulate the rating procedure with a
  known quantity and compare with the hand-computed rate. A rating procedure clone or activation made in
  Setup has no query here: unverified, human must read back (Setup, Expression Set status).

## Related Skills

`usage-consumption`, `decision-tables`, `expression-sets`, `pricing-procedures`,
`pricing-setup`, `rlm-business-apis`, `revenue-cloud-data-model`, `revenue-cloud-docs`.
