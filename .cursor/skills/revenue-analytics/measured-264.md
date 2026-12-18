# Revenue Analytics — measured run

One asset taken through every change type, then a second asset cancelled. Org: 264.15.6 (USA1016),
ent-r1 harness build, 2026-12-18. Product `QB-API-FLEX`, selling model Term Annual, unit price 450 a
year, quantity 4, account Infinitech. Records were created by `txn-data-harness` (initial sale) and
the `initiateAmendment`, `initiateRenewal` and `initiateCancellation` invocables with Order output
(request shapes: `rlm-business-apis` → `backdated-asset-lifecycle.md`). Each order was activated by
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

- A cancelled asset's closed final period keeps its `Mrr` (Chain 2), so the sum of its `MrrChange`
  (0) differs from that period's `Mrr` (150); the equality holds for assets that are not cancelled.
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
| Term months, new sale: round(365 ÷ 30.44) | 12 | `SubscriptionTerm` 1 year | yes |
| ACV, new sale: 1,800 × 12 ÷ 12 | 1,800 | 12 × `Mrr` 150 = 1,800 | yes |
| Term months, +2 line: round(292 ÷ 30.44) | 10 (9.59) | 292 days | n/a |
| ACV, +2 line by term formula: 720 × 12 ÷ 10 | 864 | 12 × `Mrr` 75 = 900 | no, rounding |
| ACV, renewal: 2,250 × 12 ÷ round(366 ÷ 30.44) | 2,250 | 12 × `Mrr` 187.5 = 2,250 | yes |
| Corrected period `Mrr`: 5 × (225 ÷ 6) | 187.5 | renewal period `Mrr` 187.5 | yes |
| Corrected downsell `MrrChange`: 187.5 − 225 | −37.5 | renewal `MrrChange` −37.5 (absorbs it) | yes |
| Corrected renewal `MrrChange`: 187.5 − 187.5 | 0 | none stored | n/a |
| Sum of corrected `MrrChange`: 150 + 75 − 37.5 + 0 | 187.5 | latest period `Mrr` 187.5 | yes |
| Sum of stored `MrrChange` | 150 + 75 + 0 − 37.5 = 187.5 | latest period `Mrr` 187.5 | yes |
| Current ARR 2027-07-01 | 12 × 225 = 2,700 | corrected 12 × 187.5 = 2,250 | stored overstates by 450 |

The renewal's `MrrChange` of −37.5 is a Renewal Decrease by sign, though the price did not change
(5 units at 450 before and after); corrected, the change is 0.

## Chain 2: cancellation

A separate asset (4 units, 150 `Mrr`), cancelled from 2027-06-01 with `initiateCancellation`
(Order output):

| Order line | Period | `AssetAction` |
|---|---|---|
| Cancel, −4, −986.3013… | 2026-12-18 → **2027-05-31**, 4, 150 (end moved, no zero period) | Cancel / Cancellations, −4, −986.3013…, **−150**, 0, 0 |

`Asset.CurrentMrr` stayed 150 because the period covering the measurement date was the original;
`Asset.Status` was null. Cancellation records a true `MrrChange`; only the downsell is zero.

## Picklists and fields

`sf sobject describe` returned every field cited in the skill on this org: `AssetAction`
(`MrrChange`, `TotalMrr`, `TotalQuantity`, `QuantityChange`, `Amount`, `ActionDate`, `CategoryEnum`,
`Type`, `Subtype`), `AssetStatePeriod` (`Mrr`, `Quantity`, `Amount`, `StartDate`, `EndDate`,
`SegmentName`, `RampIdentifier`), `Asset` (`CurrentMrr`, `CurrentQuantity`, `LifecycleStartDate`,
`LifecycleEndDate`, `TotalLifecycleAmount`), `AssetActionSource` (`ReferenceEntityItemId`),
`QuoteLineItem` and `OrderItem` line-amount fields. `OrderAction.Type` and `QuoteAction.Type` each
returned six values, all active: Add, Amend, Cancel, Renew, No Change, Transfer. The 264 developer
guide also lists `Association` for `QuoteAction.Type` (API 66.0 and later); the describe on this org,
API 68.0, does not return it. `AssetStatePeriod.StartDate` and `EndDate` are datetimes stored as
`00:00:00` on the first day and `23:59:59` on the last day of the period (all four chain 1 periods;
a midnight literal on date D in a range filter returned exactly the one period covering 2027-07-01).
`AssetAction.Subtype` values: StartDateAdjustment,
TransferFrom, TransferTo, Rollback, FieldAmendment, SwapIn, SwapOut, UpgradeFrom, UpgradeTo,
DowngradeFrom, DowngradeTo.

## Not measured

Ramped assets and bundles (`ramped-quotes`), usage and evergreen lines, multi-currency, Cross-Sells,
Upgrades, Downgrades, Swaps and Transfers actions, and a downsell on a tiered or volume-banded line.
Two downsell shapes are also unmeasured, so the `QuantityChange` < 0 correction may miss them:
a decreased line total price with no change in quantity, which the developer guide also classes as a
Downsell (and an increased one as an Upsell)
[Dev guide: sforce_api_objects_assetaction.htm.md:521]; and a bundle-component downsell, where
`asset-lifecycle-changes` (`verification.md:147`, `amendments-and-attributes.md:116`) describes a
state period of quantity 0 from the amendment date without stating that period's `Mrr`. A
quantity-0 period that keeps a non-zero `Mrr` would show the same zero-change quirk on a component.
