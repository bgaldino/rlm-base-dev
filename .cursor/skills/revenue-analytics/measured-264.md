# Revenue Analytics — measured run

Chain 1 takes one asset through an upsell, a downsell and a renewal; chain 2 cancels a second
asset; chain 3 takes a third asset through a downsell then an upsell. Org: 264.15.6 (USA1016),
ent-r1 harness build, 2026-12-18. Product `QB-API-FLEX`, selling model Annual (Term Annual), unit price 450 a
year, quantity 4, account Infinitech. Records were created by `txn-data-harness` (initial sale) and
the `initiateAmendment`, `initiateRenewal` and `initiateCancellation` invocables with Order output
(request shapes: [backdated-asset-lifecycle.md](../rlm-business-apis/backdated-asset-lifecycle.md#api-path)). Each order was activated by
setting the order's billing and shipping address and bill-to contact, then `Status` Activated; an
order created from an invocable has none of them, and activation fails with `FAILED_ACTIVATION`
(shipping address) without them [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

## Chain 1: one asset

| Step | Order line (`OrderAction.Type`, qty, total) | Period created (start → end, qty, `Mrr`) | `AssetAction` (Type / Category, `QuantityChange`, `Amount`, `MrrChange`, `TotalMrr`, `TotalQuantity`) |
|---|---|---|---|
| New sale | Add, 4, 1,800 | 2026-12-18 → 2027-12-17, 4, 150 | Generate / Initial Sale, 4, 1,800, 150, 150, 4 |
| Amend +2 from 2027-03-01 | Amend, 2, 720 | 2027-03-01 → 2027-12-17, 6, 225 (first period ends 2027-02-28) | Change / Upsells, 2, 720, 75, 225, 6 |
| Amend −1 from 2027-06-01 | Amend, −1, −246.5753… | 2027-06-01 → 2027-12-17, 5, **225** (second period ends 2027-05-31) | Change / Downsells, −1, −246.5753…, **0**, 225, 5 |
| Renew 2027-12-18 → 2028-12-17 | Renew, 5, 2,250 | 2027-12-18 → 2028-12-17, 5, 187.5 | Change / Renewals, 0, 2,250, **−37.5**, 187.5, 5 |

- `Asset.CurrentMrr` 150 and `CurrentQuantity` 4 on 2026-12-18 after all four orders (periods in the
  future do not move them); `LifecycleEndDate` 2028-12-17.
- Every period's `Amount` was 0.
- `AssetAction.ActionDate` was the activation timestamp for all four actions (2026-12-18), not the
  amendment or renewal date.
- `AssetActionSource.ReferenceEntityItemId`: `OrderItem` ids for the Add and the +2 amendment;
  `OrderItemDetail` ids for the −1 amendment and for the renewal, which has two rows (quantities 4
  and 1, net unit price 450).
- The new-sale `QuoteLineItem` had `QuoteActionId` null, `SubscriptionTerm` 1, `PricingTerm` 1,
  `PricingTermUnit` Annual, `StartDate` 2026-12-18, `EndDate` 2027-12-17, `TotalLineAmount`,
  `NetTotalPrice` and `TotalPrice` all 1,800.

### Comparison with the formulas

| Formula | Computed | Stored | Match |
|---|---|---|---|
| Term months, new sale (display only): round(365 ÷ 30.44) | 12 | `SubscriptionTerm` 1 year | yes |
| ACV, new sale: 1,800 × 365 ÷ 365 | 1,800 | 12 × `Mrr` 150 = 1,800 | yes |
| Term months, +2 line (display only): round(292 ÷ 30.44) | 10 (9.59) | 292 days | n/a |
| ACV, +2 line by days formula: 720 × 365 ÷ 292 | 900 | 12 × `MrrChange` 75 = 900 (period `Mrr` is 225) | yes |
| ACV, renewal: 2,250 × 365 ÷ 366 | 2,243.9 | 12 × `Mrr` 187.5 = 2,250 | no, leap day (366-day line) |
| Corrected period `Mrr`: 5 × (150 ÷ 4), from the Initial Sale anchor | 187.5 | renewal period `Mrr` 187.5 | yes |
| Corrected downsell `MrrChange`: 187.5 − 225 | −37.5 | renewal `MrrChange` −37.5 (absorbs it) | yes |
| Corrected renewal `MrrChange`: 187.5 − 187.5 | 0 | n/a (stored −37.5) | n/a |
| Sum of corrected `MrrChange`: 150 + 75 − 37.5 + 0 | 187.5 | latest period `Mrr` 187.5 | yes |
| Sum of stored `MrrChange` | 150 + 75 + 0 − 37.5 = 187.5 | latest period `Mrr` 187.5 | yes |
| Current ARR 2027-07-01 from stored `Mrr` | 12 × 225 = 2,700 | corrected 12 × 5 × 37.5 = 2,250 | stored overstates by 450 |

The renewal's `MrrChange` of −37.5 is a renewal decrease by sign, though the price did not change
(5 units at 450 before and after); corrected, the change is 0.

## Chain 2: cancellation

A separate asset (4 units, 150 `Mrr`), cancelled from 2027-06-01 with `initiateCancellation`
(Order output):

| Order line | Period | `AssetAction` |
|---|---|---|
| Cancel, −4, −986.3013… | 2026-12-18 → **2027-05-31**, 4, 150 (end moved, no zero period) | Cancel / Cancellations, −4, −986.3013…, **−150**, 0, 0 |

`Asset.CurrentMrr` stayed 150 because the period covering the measurement date was the original;
`Asset.Status` was null. Cancellation records a true `MrrChange`; only the downsell is zero.

A cancelled asset's closed final period keeps its `Mrr`, so the sum of its `MrrChange` (0) differs
from that period's `Mrr` (150); the equality of the sum and the latest period holds for assets that
are not cancelled and not lapsed.

## Chain 3: upsell after a downsell

A third asset (4 units, `Mrr` 150, unit 37.5), −1 from 2027-06-01, then +1 from 2027-09-01
(`initiateAmendment`, Order output, 2026-12-18):

| Period (start → end, qty, `Mrr`) | `AssetAction` (Category, `QuantityChange`, `MrrChange`, `TotalMrr`, `TotalQuantity`) | Corrected `Mrr` |
|---|---|---|
| 2026-12-18 → 2027-05-31, 4, 150 | Initial Sale, 4, 150, 150, 4 | 150 |
| 2027-06-01 → 2027-08-31, 3, **150** | Downsells, −1, **0**, 150, 3 | 112.5 |
| 2027-09-01 → 2027-12-17, 4, **187.5** | Upsells, 1, 37.5, **187.5**, 4 | 150 |

The upsell computes its `Mrr` as the stale 150 plus 37.5 and its change against the stale base; the
stale value stays until a recompute. Stored `MrrChange` sums to 187.5 (the stale period `Mrr`);
corrected changes 150, −37.5, +37.5 sum to 150 (4 × 37.5). The asset was not renewed.

## Effective date and lapse

`AssetActionSource.StartDate` (a datetime) was the effective date for every action read: Initial
Sale 2026-12-18, Upsells 2027-03-01, Downsells 2027-06-01, Renewals 2027-12-18 (both source rows),
the cancellation 2027-06-01 (closed period `EndDate` 2027-05-31 plus 1 day), and chain 3's
2027-06-01 and 2027-09-01. Each equals the `StartDate` of the period the action created, except the
cancellation, which created none. The developer guide
[Dev guide: sforce_api_objects_assetaction.htm.md:514] says a cancellation's effective date is the
start date of an asset state period; no such period exists on this org.

Lapse, projected: on 2026-12-18 no `AssetStatePeriod` covered 2029-01-01 for the chain 1 asset
(`LifecycleEndDate` 2028-12-17, last period ending 2028-12-17), and the asset has only the four
actions listed above. It would lapse on 2028-12-18 if not renewed again; that date had not passed.

## Picklists and fields

`sf sobject describe` returned every field cited in the skill's formulas on this org: `AssetAction`
(`MrrChange`, `TotalMrr`, `TotalQuantity`, `QuantityChange`, `Amount`, `ActionDate`, `CategoryEnum`,
`Type`, `Subtype`), `AssetStatePeriod` (`Mrr`, `Quantity`, `Amount`, `StartDate`, `EndDate`,
`SegmentName`, `RampIdentifier`), `Asset` (`CurrentMrr`, `CurrentQuantity`, `LifecycleStartDate`,
`LifecycleEndDate`, `TotalLifecycleAmount`; `Asset.Quantity` was null on all three assets, read
2026-12-18), `AssetActionSource` (`ReferenceEntityItemId`),
`QuoteLineItem` and `OrderItem` line-amount fields; `OrderItem` has `ServiceDate`, `EndDate` and
`CurrencyIsoCode` but no `StartDate`, and `CurrencyIsoCode` is on `Asset`, `AssetStatePeriod` and
`AssetAction` (describe on the 264.15.6 probe scratch org, 2026-12-18, multicurrency enabled; not the org of the chains above). `OrderAction.Type` and `QuoteAction.Type` each
returned six values, all active: Add, Amend, Cancel, Renew, No Change, Transfer; the 264
developer-guide snapshot has no `OrderAction` article, so those values are measured only. The 264 developer
guide also lists `Association` for `QuoteAction.Type` (API 66.0 and later); the describe on this org,
API 68.0, does not return it. `AssetStatePeriod.StartDate` and `EndDate` are datetimes stored as
`00:00:00` on the first day and `23:59:59` on the last day of the period (all periods read on chains
1 and 3; a `T00:00:00Z` literal on date D in a range filter returned exactly the one period covering
2027-07-01). The API returned `+0000`; the org and user timezone settings were not varied.
`AssetAction.Subtype` values: StartDateAdjustment,
TransferFrom, TransferTo, Rollback, FieldAmendment, SwapIn, SwapOut, UpgradeFrom, UpgradeTo,
DowngradeFrom, DowngradeTo.

## Not measured

Ramped assets and bundles (`ramped-quotes`), usage and evergreen lines, multi-currency (every figure above is one currency), non-annual selling models and cadences, price amendments, swapped-in assets (no Initial Sale anchor), late renewals (zero-quantity gap periods), a downsell after a renewal, Cross-Sells,
Upgrades, Downgrades, Swaps and Transfers actions, and a downsell on a tiered or volume-banded line.
Two downsell shapes are also unmeasured, so the `QuantityChange` < 0 correction may miss them:
a decreased line total price with no change in quantity, which the developer guide also classes as a
Downsell (and an increased one as an Upsell)
[Dev guide: sforce_api_objects_assetaction.htm.md:521]; and a bundle-component downsell, where
`asset-lifecycle-changes` ([verification.md → Measured results (fresh 264 `ent-sb0` scratch orgs, 2026-11-11)](../asset-lifecycle-changes/verification.md#measured-results-fresh-264-ent-sb0-scratch-orgs-2026-11-11), [amendments-and-attributes.md → Rule 3](../asset-lifecycle-changes/amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets)) describes a
state period of quantity 0 from the amendment date without stating that period's `Mrr`. A
quantity-0 period that keeps a non-zero `Mrr` would show the same zero-change quirk on a component.

A renewal after chain 3's upsell, and any non-renewal action other than that upsell after a negative
amendment (cancellation, cross-sell, swap, transfer), were not measured. [Open: whether a renewal recomputes the
asset to 150 with a `MrrChange` of 0 against the corrected base.] A lapse is measured only as the
absence of a covering period on a future date; no asset was read after its end date passed.
