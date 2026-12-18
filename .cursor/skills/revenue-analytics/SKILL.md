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
---

# Revenue Analytics — Motion, ARR, MRR and ACV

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

1. **Two ARR numbers, two sources.** Current ARR is a point-in-time stock: 12 × the sum of
   `AssetStatePeriod.Mrr` over periods covering the date. Movement ARR is a flow: 12 × the sum
   of `AssetAction.MrrChange` over the actions you count. Name which one a figure is. For an
   asset that is not cancelled, the sum of all its corrected `MrrChange`
   ([Quick Rule 5](#quick-rules)) equals the `Mrr` of its latest period. A cancelled asset sums to 0
   while its closed final period keeps its `Mrr`; read MRR on a date, not from the latest period
   [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
2. **`Mrr` and `Quantity` live on `AssetStatePeriod`.** `Asset.CurrentMrr` and
   `Asset.CurrentQuantity` are the period covering now; a period that starts in the future (a
   future-dated amendment) does not change them until its start date
   [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
3. **Bucket movement by effective date, not `ActionDate`.** `AssetAction.ActionDate` is when the
   change was activated; an amendment dated 2027-03-01 and activated on 2026-12-18 carries the
   2026-12-18 `ActionDate`. The effective date is the start of the state period the action created
   (`AssetStatePeriod.StartDate`) [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
4. **Classify by `AssetAction.CategoryEnum`, then by the sign of `MrrChange` where the category
   does not decide.** The motion names are a reporting convention, not platform values; the
   platform values are the picklists in [Motion](#motion).
5. **A negative amendment records `MrrChange = 0` and keeps the old `Mrr`.** Correct it before
   summing ([Negative-amendment quirk](#negative-amendment-quirk)). Without the correction,
   downsell ARR is missing and a later renewal looks like a decrease. Measured on 264.15.6 for a
   quantity reduction on one flat-priced line; other downsell shapes are in
   [Not measured](measured-264.md#not-measured).
6. **Use `Mrr × 12` as a recurring line's annual value; use term-month ACV only for quote lines
   that have no asset yet.** The term-month formula rounds, and a partial-term line misses by
   the rounding ([ACV and term months](#acv-and-term-months)).
7. **Check any field you add to a formula with a describe on the target org** (`sf sobject
   describe`); the fields cited here were all present on 264 [Measured: 2026-12-18, 264.15.6
   (USA1016), ent-r1 harness build].

## DO NOT

- **DO NOT** sum `MrrChange` over `ActionDate` buckets and call the result ARR by month for
  future-dated changes (Quick Rule 3).
- **DO NOT** read `Asset.Quantity`; Customer Asset Lifecycle Management does not set it
  [Dev guide: sforce_api_objects_asset.htm.md:1097] and it stayed blank on the measured assets
  (`rlm-business-apis` → `backdated-asset-lifecycle.md:154`). Use `Asset.CurrentQuantity` or the
  period's `Quantity`.
- **DO NOT** classify a renewal as an uplift or decrease from its stored `MrrChange` after a
  negative amendment on the same asset: the renewal's change absorbs the downsell
  (Quick Rule 5).
- **DO NOT** read the `Amount` of an `AssetStatePeriod` as revenue; Revenue Management does not
  set or use it [Dev guide: sforce_api_objects_assetstateperiod.htm.md:392], and it was 0 on every
  period measured. Use `Mrr`, or the `AssetAction.Amount` for the action's amount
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
each have the active values Add, Amend, Cancel, Renew, No Change, Transfer. The developer guide also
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

All five rows were measured; the other `CategoryEnum` values (Cross-Sells, Upgrades, Downgrades,
Swaps, Transfers, Other) exist in the picklist but were not produced in the run. Classify them by
the sign of the corrected `MrrChange`, and state that as your convention. The deal behind an action is `AssetAction` → `AssetActionSource`
→ `ReferenceEntityItemId` → the order line. For Add and a positive amendment that id is an
`OrderItem`; for a negative amendment and for a renewal it is an `OrderItemDetail` (a renewal
produced two source rows, quantities 4 and 1), so resolve both object types
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Current ARR, MRR and movement

```sql
-- Current ARR on 2027-07-01 (all periods covering that date)
SELECT SUM(Mrr) FROM AssetStatePeriod
WHERE StartDate <= 2027-07-01T00:00:00Z AND (EndDate = null OR EndDate >= 2027-07-01T00:00:00Z)
-- ARR = 12 x the sum. Add Asset.AccountId, Asset.Product2.Family etc. to filter or group.

-- StartDate and EndDate are datetimes: periods start at 00:00:00 and end at 23:59:59 of their last
-- day, so a midnight literal on the date D matches exactly the periods covering D.
-- Movement over actions (apply the negative-amendment correction first)
SELECT CategoryEnum, SUM(MrrChange) FROM AssetAction GROUP BY CategoryEnum
```

For one asset (4 units at 450 a year, +2 from 2027-03-01, −1 from 2027-06-01, renewed 2027-12-18),
the stored values reconcile as follows:

| Date | Periods covering it | Current ARR (12 × `Mrr`) |
|---|---|---|
| 2026-12-18 | 4 units, `Mrr` 150 | 1,800 |
| 2027-04-01 | 6 units, `Mrr` 225 | 2,700 |
| 2027-07-01 | 5 units, stored `Mrr` 225 (corrected 187.5) | 2,700 stored, 2,250 corrected |
| 2028-01-01 | 5 units, `Mrr` 187.5 | 2,250 |

Sum of stored `MrrChange` = 150 + 75 + 0 − 37.5 = 187.5, equal to the final period's `Mrr`; the
−37.5 on the renewal is the downsell recorded one action late. Sum of corrected `MrrChange` =
150 + 75 − 37.5 + 0 = 187.5, also equal, with the downsell on the action that caused it
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Negative-amendment quirk

A negative-quantity amendment creates a new period with the lower `Quantity` and the **previous
`Mrr`**, and its `AssetAction` has `MrrChange` 0 with `TotalMrr` equal to the old MRR. Measured:
quantity 6 → 5 left `Mrr` at 225 and `MrrChange` at 0 [Measured: 2026-12-18, 264.15.6 (USA1016),
ent-r1 harness build]. The order line is priced correctly (−1 × 450 prorated gives
−246.5753…); only the asset-side MRR is wrong, and the next action that recomputes MRR (a renewal)
absorbs the difference.

Two rules, applied in action order for each asset and both checked against the stored renewal:

1. Corrected `Mrr` after the action. For a negative amendment (`QuantityChange` < 0 with `MrrChange`
   0), `Mrr_corrected = TotalQuantity × (previous corrected Mrr ÷ previous TotalQuantity)`. For
   5 × (225 ÷ 6) = 187.5; the renewal's stored `Mrr` for the same 5 units is 187.5. For every other
   action the stored `TotalMrr` is the corrected `Mrr`.
2. Corrected `MrrChange` = corrected `Mrr` after the action − corrected `Mrr` before it. The
   downsell is 187.5 − 225 = −37.5, and the renewal, which stored −37.5, becomes 187.5 − 187.5 = 0.
   A rule that rewrites only the downsell leaves the renewal's −37.5 in place and counts the
   downsell twice.

The correction assumes a uniform unit price across the asset's quantity. Do not apply it to a
tiered or volume-banded line without checking that line's own unit MRR.
The cause is not traced in platform code; treat the correction as a reporting rule, not a fix.

## ACV and term months

For a quote or order line, annual contract value is the line's annualized recurring amount:

- `Term months = round((EndDate − StartDate + 1 day) ÷ 30.44)`. A 365-day line gives 12; counting
  calendar months inclusively gives 13 for the same line, so do not.
- `Annualized net ACV = NetTotalPrice × 12 ÷ term months`; list annual = `TotalLineAmount × 12 ÷
  term months`; discount impact = `TotalLineAmount − NetTotalPrice`.

Measured: a 365-day line (`TotalPrice` 1,800) gives term 12 and ACV 1,800 = `Mrr` 150 × 12. A
292-day amendment line (720) rounds to 10 months, giving 864 against the true annual value of
900 (`Mrr` 75 × 12). A 366-day renewal line (2,250) gives 12 and 2,250 = 187.5 × 12. When an asset
exists, use `Mrr × 12`; use the term formula only to size a quote before it is ordered, and accept
the rounding on partial terms [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Examples

**"Net new ARR this quarter."** Take the corrected `MrrChange` of actions whose period
`StartDate` (effective date) is in the quarter, times 12, grouped by the motion table. Check the
total against current ARR at quarter end minus current ARR at quarter start. On the measured asset,
Q2 2027 holds the downsell effective 2027-06-01: 12 × −37.5 = −450, and current ARR moves from 2,700
on 2027-03-31 to 2,250 on 2027-06-30 (−450). Q4 2027 holds the renewal effective 2027-12-18: corrected
change 0, and ARR is 2,250 on both 2027-09-30 and 2027-12-31. The stored changes put 0 in Q2 and
−450 in Q4, and match neither ARR difference.

**"Is this renewal an uplift?"** Compare the renewal period's `Mrr` with the prior period's
*corrected* `Mrr` (rule 2). In the measured asset the stored change read −37.5 (a decrease); the
renewal period's 187.5 against the prior corrected 187.5 is a change of 0 (flat).

## Validation Checks

- For each asset that is not cancelled, `SUM(AssetAction.MrrChange)` after correction equals its
  latest period's corrected `Mrr` (measured chain: 150 + 75 − 37.5 + 0 = 187.5). Per account, the sum
  over those assets equals current MRR (ARR ÷ 12) on a date after every dated period has begun. A
  cancelled asset sums to 0 and has no period covering a date after its end.
- Run the Examples against a test order chain from `asset-lifecycle-changes` and compare each figure
  with the stored value, as [measured-264.md](measured-264.md) does.
- `python scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

## Sub-files

- [measured-264.md](measured-264.md): the amend, downsell, renew and cancel run with stored values.
