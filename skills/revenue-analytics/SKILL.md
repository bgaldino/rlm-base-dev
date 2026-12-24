---
name: revenue-analytics
description: >-
  Compute ARR, MRR, ACV and net-new movement from asset state periods, asset
  actions and quote or order lines, and correct the negative-amendment
  MrrChange of 0 that makes a downsell vanish and a renewal look like a
  decrease. Also classifies a change's motion (new, upsell, downsell, renewal,
  churn) and derives term months. Measured on 264. Use when building or
  checking an ARR, MRR, ACV or net-new report, a renewal or expansion measure,
  or a portfolio figure that must reconcile to stored values. Dashboards are a
  downstream add-on and out of scope. Amend, cancel and renew mechanics:
  asset-lifecycle-changes.
metadata:
  area: transactions
  title: "Revenue Analytics"
  router: "Compute **ARR, MRR, ACV and movement by motion** from asset, asset-action and line fields, and reconcile them to stored values"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Analytics — Motion, ARR, MRR and ACV

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when a number has to be derived from Revenue Cloud records: current ARR for an
account, ARR that moved in a period, the motion behind a change, or the annual contract value
of a line. It gives the field semantics and formulas, each checked against stored records. The
mechanics that create those records (amend, cancel, renew, activation) are in
[asset-lifecycle-changes](../asset-lifecycle-changes/SKILL.md); object and field schema is in
[revenue-cloud-data-model](../revenue-cloud-data-model/SKILL.md). The measured run behind every
number below is in [measured-264.md](measured-264.md). Claims are tagged
`[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]` or `[Dev guide: <file>:<line>]`
(264 developer guide under `docs/salesforce/264/dev-guide/articles/`).

## Quick Rules

1. **Two ARR numbers, two sources.** Current ARR is a point-in-time stock: 12 × the sum of the
   corrected `Mrr` ([Negative-amendment quirk](#negative-amendment-quirk), rule 1) of the
   `AssetStatePeriod` rows covering the date; stored `Mrr` is wrong for periods after a negative
   amendment until a renewal. Movement ARR is a flow: 12 × the sum of corrected
   `AssetAction.MrrChange` over the actions you count. Name which one a figure is. For an asset that
   is not cancelled and not lapsed (lapsed = end date passed with no renewal), the sum of all its corrected `MrrChange` equals the corrected
   `Mrr` of its latest period. A cancelled asset sums to 0 while its closed final period keeps its
   `Mrr`, and a lapsed asset has no covering period; read MRR on a date, not from the latest period
   [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. Every sum in this skill is
   single-currency: the measured run used one currency, so filter or group by `CurrencyIsoCode`
   (present on `Asset`, `AssetStatePeriod`, `AssetAction` and `OrderItem` where multicurrency is
   enabled; describe on a 264.15.6 probe org, 2026-12-18) and never add figures across currencies
   without a conversion policy you state ([Open: multi-currency totals were not measured]).
2. **`Mrr` and `Quantity` live on `AssetStatePeriod`; read the period covering the date.**
   `Asset.CurrentMrr` and `Asset.CurrentQuantity` held the covering period's values and ignored a
   period that starts in the future until its start date
   [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]; `CurrentQuantity` has also read the old quantity
   after activation on another org (an Evergreen bundle-component reduction; [backdated-asset-lifecycle.md → API path](../rlm-business-apis/backdated-asset-lifecycle.md#api-path)), so do
   not use either as the source of a figure.
3. **Bucket movement by effective date, not `ActionDate`.** `AssetAction.ActionDate` is when the
   change was activated; an amendment dated 2027-03-01 and activated on 2026-12-18 carries the
   2026-12-18 `ActionDate`. The effective date of every action is `AssetActionSource.StartDate`
   (join `AssetActionSource.AssetActionId` to the action; a renewal has two source rows with the
   same date, so take one). It equals the `StartDate` of the period the action created, and for a
   cancellation, which creates no period, the calendar day after the closed period's `EndDate` (periods end at `23:59:59`)
   [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. The developer guide describes a cancellation's effective date as the start date of an
   asset state period [Dev guide: sforce_api_objects_assetaction.htm.md:514]; the measured cancel
   shows no such period.
4. **Classify by `AssetAction.CategoryEnum`, then by the sign of the corrected `MrrChange`
   ([Negative-amendment quirk](#negative-amendment-quirk), rule 2) where the category does not
   decide; never by the stored value, which reads a flat renewal after a downsell as a decrease.** The motion names are a reporting convention, not platform values; the
   platform values are the picklists in [Motion](#motion).
5. **A negative amendment records `MrrChange = 0` and keeps the old `Mrr`.** Correct it before
   summing ([Negative-amendment quirk](#negative-amendment-quirk)). Without the correction,
   downsell ARR is missing and a later renewal looks like a decrease. Measured on 264.15.6 for a
   quantity reduction on one flat-priced line; other downsell shapes are in
   [Not measured](measured-264.md#not-measured).
6. **Use corrected `Mrr` × 12 as a recurring asset's annual value, and corrected `MrrChange` × 12
   as an activated amendment's incremental annual value; use the days-based ACV only for quote or
   order lines that have no asset yet.** Stored `Mrr` × 12 equals the corrected value only for
   periods before any negative amendment and for the period a renewal creates up to the next
   negative amendment (a downsell after a renewal was not measured). The days-based formula
   annualizes on 365 and was measured on an Annual selling model only: a line spanning a leap day
   misses by that day, and other pricing cadences are not exact
   ([ACV and term months](#acv-and-term-months)).
7. **Check any field you add to a formula with a describe on the target org** (`sf sobject
   describe`); the fields cited here were all present on 264 [Measured: 2026-12-18, 264.15.6
   (USA1016), ent-r1 harness build].

## DO NOT

- **DO NOT** sum `MrrChange` over `ActionDate` buckets and call the result ARR by month for
  future-dated changes (Quick Rule 3).
- **DO NOT** read `Asset.Quantity`; Customer Asset Lifecycle Management does not set it
  [Dev guide: sforce_api_objects_asset.htm.md:1097] and it was null on all three measured assets
  ([measured-264.md](measured-264.md#picklists-and-fields); [backdated-asset-lifecycle.md → API path](../rlm-business-apis/backdated-asset-lifecycle.md#api-path)). Use the `Quantity` of the
  `AssetStatePeriod` covering the date; `Asset.CurrentQuantity` has lagged after activation on one
  org (same section).
- **DO NOT** classify a renewal as an uplift or decrease from its stored `MrrChange` after a
  negative amendment on the same asset: the renewal's change absorbs the downsell
  (Quick Rule 5).
- **DO NOT** read the `Amount` of an `AssetStatePeriod` as revenue; Revenue Management does not
  set or use it [Dev guide: sforce_api_objects_assetstateperiod.htm.md:392], and it was 0 on every
  platform-created period measured. A period the `renewal-asset-creation` augment script wrote
  derives its `Amount` from the Initial Sale period's, so it is 0 too where that one is 0
  (`scripts/renewal_assets/augment_asset_lifecycle.apex:224-225, 276`, code read). Use `Mrr`, or the `AssetAction.Amount` for the action's amount
  [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
- **DO NOT** reprice or write to assets to "fix" an ARR figure. Derive the corrected number in the
  query or report.

## Entry Conditions

| Situation | Use |
|---|---|
| Derive ARR, MRR, ACV or a motion from standard records | This skill |
| Create the amendments, cancels and renewals to measure | `asset-lifecycle-changes`; API calls: `rlm-business-apis` → `backdated-asset-lifecycle.md` |
| Test orders and assets in bulk | `txn-data-harness` |
| Ramped quotes and per-segment periods | `ramped-quotes` |
| Invoice, credit and tax figures | `billing-operations`; billing frequency: `billing-setup` |
| Object and field schema | `revenue-cloud-data-model` |

## Motion

`AssetAction.Type` and `CategoryEnum` (describe values, 264.15.6) are:

- `Type`: Generate, Change, Cancel, Convert.
- `CategoryEnum`: Initial Sale, Upsells, Downsells, Cross-Sells, Cancellations, Transfers, Terms And
  Conditions Changes, Renewals, Upgrades, Downgrades, Swaps, Other.

The order and quote line carry the request. On this org `OrderAction.Type` and `QuoteAction.Type`
each have the active values Add, Amend, Cancel, Renew, No Change, Transfer. The `OrderAction.Type`
values are measured only: the 264 developer-guide snapshot has no `OrderAction` article. The developer guide also
lists `Association` for `QuoteAction.Type` from API 66.0
[Dev guide: sforce_api_objects_quoteaction.htm.md:226]; the 264.15.6 describe does not return it
(see [measured-264.md](measured-264.md#picklists-and-fields)). A new-sale line's quote line has no `QuoteAction`
(`QuoteActionId` null) while its order line has `OrderAction.Type` Add, so treat a null quote
action as Add [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

| Change made | `AssetAction` `Type` / `CategoryEnum` | `MrrChange` (as stored) | Motion convention |
|---|---|---|---|
| First sale (order line Add) | Generate / Initial Sale | + new MRR | New |
| Amendment, quantity up | Change / Upsells | + added MRR | Upsell |
| Amendment, quantity down | Change / Downsells | 0 (quirk) | Downsell |
| Renewal | Change / Renewals | new period `Mrr` − prior period `Mrr` | Renewal: uplift, flat or decrease by sign |
| Cancellation | Cancel / Cancellations | − current MRR | Churn |
| Lapse (the last term has ended with no renewal and no cancellation) | none; no `AssetAction` is created | none | Churn of −(corrected `Mrr` of the last period) on `LifecycleEndDate` + 1 day, once that date has passed; derived from the asset |

The first five rows were measured; the lapse row is derived. A lapsed asset has no `Cancellations`
action, its last period ends on `Asset.LifecycleEndDate`, and the effective date
(`LifecycleEndDate` + 1 day) is on or before the report date. The last period of an active termed
asset ends on its `LifecycleEndDate` (chain 1, renewed, 2028-12-17; chain 3, not renewed, 2027-12-17
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]), so without the passed-date condition a report for the current
or a future period counts every asset ending in it as churned. Projected, not measured as a lapse:
the chain 1 asset was renewed and its renewal term ends on 2028-12-17, so it would lapse on
2028-12-18 if not renewed again; on 2026-12-18 no period covers 2029-01-01 and it has only its four
actions, none after the renewal [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. Its churn is not in `AssetAction`, so flow reports that
read only actions miss it. Add it for each asset that meets those conditions, in the reporting period
that contains `LifecycleEndDate` + 1 day, and in no other. An asset whose `LifecycleEndDate` is a
period's last day has its effective date in the next period; it is still in that period's closing ARR
when ARR is read at the midnight literal of the last day. This lapse derivation assumes no late
renewal: renewing an expired asset moves `LifecycleEndDate` and gives the gap a zero-quantity
period ([change-policy-mapping.md → Changes dated at or after the term end](../asset-lifecycle-changes/change-policy-mapping.md#changes-dated-at-or-after-the-term-end)),
so the latest end date alone drops the earlier lapse when a past period is rerun. Apply the
lapse rows only to histories without a late renewal; for others detect the gap from the period
history (consecutive periods with a gap or a zero-quantity period, excluding cancellation-closed
ones) [Open: late-renewal gaps were not measured]. The other `CategoryEnum` values (Cross-Sells, Upgrades, Downgrades,
Swaps, Transfers, Other) exist in the picklist but were not produced in the run. Classify them by
the sign of the corrected `MrrChange`, and state that as your convention. A swapped-in asset starts
with a `Generate / Swaps` action rather than an Initial Sale
([cancel-swap-and-linking.md → Swaps](../asset-lifecycle-changes/cancel-swap-and-linking.md#swaps)),
so it has no anchor for the correction: treat its histories as unsupported by the correction and
read stored values with that stated ([Open: whether `TotalMrr` ÷ `TotalQuantity` of a
`Generate / Swaps` action can serve as the anchor]). The deal behind an action is `AssetAction` → `AssetActionSource`
→ `ReferenceEntityItemId` → the order line. For Add and a positive amendment that id is an
`OrderItem`; for a negative amendment and for a renewal it is an `OrderItemDetail` (a renewal
produced two source rows, quantities 4 and 1), so resolve both object types
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Current ARR, MRR and movement

```sql
-- Periods covering 2027-07-01 (stored Mrr; correct it as below before summing)
SELECT AssetId, Quantity, Mrr FROM AssetStatePeriod
WHERE StartDate <= 2027-07-01T00:00:00Z AND (EndDate = null OR EndDate >= 2027-07-01T00:00:00Z)
-- Add Asset.AccountId, Asset.Product2.Family etc. to filter or group.

-- Anchors: the unit MRR after each Initial Sale or Renewals action, with its effective date
-- (one row per action source: a renewal returns two, de-duplicate by AssetActionId; skip actions
-- with TotalQuantity = 0, a quantity-0 renewal has no unit MRR and is unsupported)
-- (a swapped-in asset starts with Generate / Swaps and has none: unsupported, see Motion)
SELECT AssetActionId, AssetAction.AssetId, AssetAction.TotalMrr, AssetAction.TotalQuantity, StartDate
FROM AssetActionSource WHERE AssetAction.CategoryEnum IN ('Initial Sale', 'Renewals')

-- Effective date of every action (one source row per action; a renewal has two with the same date)
SELECT AssetActionId, MIN(StartDate) FROM AssetActionSource GROUP BY AssetActionId
```

Corrected current ARR on D is 12 × Σ over the covering periods of the corrected `Mrr`
([Negative-amendment quirk](#negative-amendment-quirk), rule 1; it equals stored `Mrr` before a
negative amendment and from a renewal on, and applies to uniform-price lines on platform-created
history; a period after a later negative amendment is corrected again, see below). For movement, take the corrected `MrrChange` of the actions (quirk rule 2) and group by
`CategoryEnum`.

`StartDate` and `EndDate` are datetimes. Every period read on this org started at `00:00:00` and
ended at `23:59:59` of its last day, and a `T00:00:00Z` literal on date D returned exactly the one
period covering 2027-07-01, as the API returns and filters them in UTC (`+0000`); the org's and the
running user's timezone setting was not varied, so confirm with one covering-period query before
relying on the boundary where those differ [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
For one asset (4 units at 450 a year, +2 from 2027-03-01, −1 from 2027-06-01, renewed 2027-12-18),
the stored values reconcile as follows:

| Date | Periods covering it | Stored 12 × `Mrr` | Corrected current ARR (12 × `Quantity` × 37.5) |
|---|---|---|---|
| 2026-12-18 | 4 units, `Mrr` 150 | 1,800 | 1,800 |
| 2027-04-01 | 6 units, `Mrr` 225 | 2,700 | 2,700 |
| 2027-07-01 | 5 units, stored `Mrr` 225 | 2,700 | 2,250 |
| 2028-01-01 | 5 units, `Mrr` 187.5 | 2,250 | 2,250 |

Sum of stored `MrrChange` = 150 + 75 + 0 − 37.5 = 187.5, equal to the final period's `Mrr`; the
−37.5 on the renewal is the downsell recorded one action late. Sum of corrected `MrrChange` =
150 + 75 − 37.5 + 0 = 187.5, also equal, with the downsell on the action that caused it
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Negative-amendment quirk

A negative-quantity amendment creates a new period with the lower `Quantity` and the **previous
`Mrr`**, and its `AssetAction` has `MrrChange` 0 with `TotalMrr` equal to the old MRR. Measured:
quantity 6 → 5 left `Mrr` at 225 and `MrrChange` at 0 [Measured: 2026-12-18, 264.15.6 (USA1016),
ent-r1 harness build]. The order line is priced correctly (−1 × 450 prorated gives
−246.5753…); only the asset-side MRR is wrong. A renewal recomputes MRR from price and absorbs the
difference (chain 1). An upsell after the downsell does not: on the chain 3 asset (4 units, −1 from
2027-06-01, +1 from 2027-09-01) the upsell period holds 4 units at stored `Mrr` 187.5 against a true
150, because it adds its 37.5 to the stale 150 `Mrr`, and its `MrrChange` 37.5 is measured against
the stale base; the stale `Mrr` carries until a recompute
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. What a renewal does to the chain 3 asset was not measured.

Two rules, applied in action order for each asset and both checked against the stored values:

1. Corrected `Mrr` of a period = `Quantity × unit MRR`, where unit MRR is `TotalMrr ÷
   TotalQuantity` of the latest Initial Sale or Renewals action whose `AssetActionSource.StartDate`
   (the effective date, Quick Rule 3) is on or before the period's `StartDate` (both compute from
   price).
   Chain 1: 5 × 37.5 = 187.5, and the renewal's stored `Mrr` for the same 5 units is 187.5. Chain 3:
   3 × 37.5 = 112.5 after the downsell and 4 × 37.5 = 150 after the upsell. A period that
   precedes any negative amendment keeps its stored `Mrr`, as does the period a renewal creates
   up to the next negative amendment; a period created by a negative amendment after a renewal
   was not measured, so apply the formula to it rather than the stored value
   ([Open: a downsell after a renewal]). The formula holds only while the unit price is
   unchanged since the anchor: a price amendment writes a new period at the new `Mrr`
   ([lifecycle-recipes.md → Dates and start rules](../asset-lifecycle-changes/lifecycle-recipes.md#dates-and-start-rules)),
   after which the anchor's unit MRR is stale. Histories with a price amendment since the anchor are
   unsupported unless you validate a replacement unit MRR from source pricing.
2. Corrected `MrrChange` = corrected `Mrr` after the action − corrected `Mrr` before it (after a cancellation the corrected `Mrr` is 0, so the change is −(corrected `Mrr` before);
   measured only on an asset with no earlier downsell, see [Not measured](measured-264.md#not-measured)). Chain 1:
   the downsell is 187.5 − 225 = −37.5, and the renewal, which stored −37.5, becomes
   187.5 − 187.5 = 0. A rule that rewrites only the downsell leaves the renewal's −37.5 in place and
   counts the downsell twice. Chain 3: 150, −37.5 (stored 0) and +37.5 (stored 37.5) sum to
   150, the true MRR; the stored changes sum to 187.5, which equals the stale period `Mrr` and
   overstates by 37.5.

The correction is for platform-created history only. The renewal-asset-creation augment script inserts
`AssetAction` rows without `TotalMrr` or `TotalQuantity` and writes `MrrChange = delta × per-unit MRR`
for every delta (code read, `augment_asset_lifecycle.apex:266-270`), so the anchor rule and the
zero-change quirk do not describe augmented assets, which were not measured. The correction assumes a
uniform unit price across the asset's quantity and no price amendment since the anchor. Do not apply it to a
tiered or volume-banded line without checking that line's own unit MRR.
The cause is not traced in platform code; treat the correction as a reporting rule, not a fix.

## ACV and term months

For a quote or order line, annual contract value is the line's annualized recurring amount:

- `Line days = EndDate − start date + 1 day`, where the start date is `QuoteLineItem.StartDate`
  or, on an order line, `OrderItem.ServiceDate` (`OrderItem` has `ServiceDate` and `EndDate` but no
  `StartDate`; describe on 264.15.6). The measured day counts below come from the asset period
  dates; `OrderItem.ServiceDate` was not read. Annualize on days, not on rounded months, so a line of
  1 to 15 days does not round to 0 months and divide by zero.
- `Annualized net ACV = NetTotalPrice × 365 ÷ line days`; list annual = `TotalLineAmount × 365 ÷
  line days`; discount impact = `TotalLineAmount − NetTotalPrice`.
- `Term months = round(line days ÷ 30.44)` is for display only (a 365-day line gives 12; counting
  calendar months inclusively gives 13 for the same line, so do not). Never divide by it.

The formula is exact only for a line priced on the Annual selling model measured here (one price
per 365-day year). A monthly-priced line is not exact: a full March at 100 a month annualizes to
1,177.42, not 1,200. For other cadences use corrected `Mrr` × 12 once an asset exists; sizing a
quote line from the selling model's term and proration count was not measured
([Open: days-based ACV for non-annual selling models]).

Measured: a 365-day line (`NetTotalPrice` 1,800) gives ACV 1,800 = `Mrr` 150 × 12 (term 12). A
292-day amendment line (order-line `TotalPrice` 720, used as `NetTotalPrice` because no discount was
applied) gives 720 × 365 ÷ 292 = 900 = `MrrChange` 75 × 12, the amendment's increment (the
period's `Mrr` is 225; term 10 for display). Before activation, annualize the proposed amendment
line the same way; after activation use corrected `MrrChange` × 12. A 366-day renewal line
(`TotalPrice` 2,250, same basis) gives 2,243.9 against 2,250 = 187.5 × 12: a 366-day line spans a leap
day and the formula annualizes on 365. When an asset exists, use corrected `Mrr` × 12 (an amendment: corrected `MrrChange` × 12); use the days
formula only to size a quote before it is ordered, and accept the leap-day difference [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Examples

**"Net new ARR this quarter."** Take the corrected `MrrChange` of actions whose effective date
(`AssetActionSource.StartDate`) is in the quarter, times 12, grouped by the motion table, and add
lapses (assets with no `Cancellations` action whose last period ends on `LifecycleEndDate`, whose
`LifecycleEndDate` + 1 day falls inside the quarter and is on or before the report date: −12 × the
corrected `Mrr` of that period; an earlier lapse is not counted again, and an asset whose
`LifecycleEndDate` is the quarter's last day lands in the next quarter). For the chain 1 asset,
projected: if it is not renewed again it lapses on 2028-12-18, −12 × 187.5 = −2,250 in Q4 2028, a
figure that exists only in a report run after that date. Check the total against corrected current ARR on the quarter's last day (the report date for a
quarter still in progress, because lapses stop there) minus corrected
current ARR on the prior quarter's last day (midnight literals, so a change effective on the
quarter's first day is counted in the movement, not in the opening figure). On the measured asset, Q2 2027 holds the downsell effective
2027-06-01: 12 × −37.5 = −450, and corrected ARR moves from 2,700 on 2027-03-31 to 2,250 on
2027-06-30 (−450). Q4 2027 holds the renewal effective 2027-12-18: corrected change 0, and corrected
ARR is 2,250 on both 2027-09-30 and 2027-12-31. The stored changes put 0 in Q2 and −450 in Q4, and
match the stored `Mrr` differences (2,700 to 2,700 and 2,700 to 2,250), which are timed one action
late. On the cancelled asset, Q2 2027 holds the cancellation effective 2027-06-01 (its source
`StartDate`): 12 × −150 = −1,800, and ARR is 1,800 on 2027-03-31 and 0 on 2027-06-30.

**"Is this renewal an uplift?"** Compare the renewal period's `Mrr` with the prior period's
*corrected* `Mrr` ([Negative-amendment quirk](#negative-amendment-quirk), rule 1). In the measured asset the stored change read −37.5 (a decrease); the
renewal period's 187.5 against the prior corrected 187.5 is a change of 0 (flat).

## Validation Checks

- For each asset that is not cancelled and not lapsed (lapsed = end date passed with no renewal), `SUM(AssetAction.MrrChange)` after
  correction equals its latest period's corrected `Mrr` (chain 1: 150 + 75 − 37.5 + 0 = 187.5;
  chain 3: 150 − 37.5 + 37.5 = 150). Per account, the sum over those assets equals corrected
  current MRR (ARR ÷ 12) on a date after every dated period has begun and before any lifecycle end.
  A cancelled asset sums to 0, and a cancelled asset, or a lapsed one whose end date has passed, has
  no period covering a date after its end, so its current MRR is 0 while a lapsed asset's `MrrChange` sum stays positive.
- Run the Examples against a test order chain from `asset-lifecycle-changes` and compare each figure
  with the stored value, as [measured-264.md](measured-264.md) does.
- `python scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

## Sub-files

- [measured-264.md](measured-264.md): three chains with stored values: amend, downsell, renew
  (chain 1); cancel (chain 2); upsell after a downsell (chain 3); plus effective dates and lapse.
