# Asset Lifecycle Changes — Quote line groups through order, asset, amend and renew

> Sub-file of `.cursor/skills/asset-lifecycle-changes/SKILL.md`. Read it before promising that a quote's line groups
> survive into assets, amendments or renewals.

All [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]; one quote with two named groups, one line each, placed with `placeSalesTransaction`
([`ramped-quotes/build-sequence.md`](../ramped-quotes/build-sequence.md)), ordered with `createOrdersFromQuote`,
activated, then amended (+1) and renewed through the standard actions.

| Step | What the groups did |
|---|---|
| Quote | Two `QuoteLineGroup` rows; each line carried its group in `QuoteLineGroupId`. |
| Order | `createOrdersFromQuote` created one `OrderItemGroup` per group with the same `Name`; each `OrderItem` carried its `OrderItemGroupId`. |
| Asset | Each line became its own asset. `Asset` has no group field, so an asset records no group. |
| Amend quote | No `QuoteLineGroup` rows; every line had `QuoteLineGroupId` null. |
| Renewal quote | No `QuoteLineGroup` rows; every line had `QuoteLineGroupId` null. |

So grouping reaches the order and ends there: amendment and renewal quotes are flat, and the original grouping is
not recoverable from the asset. Ungrouped quotes gave null `OrderItemGroupId` on the order lines.

## Keeping the grouping

When a demo or process needs the group on the amend or renew quote, capture it from the source order before the
change: read each asset's origin `OrderItem` and its `OrderItemGroup.Name`, hold it in a custom field on the asset
or in a side table keyed by asset id, then recreate the `QuoteLineGroup` rows and set `QuoteLineGroupId` on the new
quote's lines. This is a pattern, not shipped by this repo, and was not run end to end.

An asset's `OrderItem` was not recovered through `AssetAction.AssetId` in this probe (no rows came back for these
assets), so the join from asset to order line needs measuring on the org first.
