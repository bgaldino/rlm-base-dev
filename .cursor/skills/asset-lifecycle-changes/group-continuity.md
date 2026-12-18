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
| Renewal quote (no `rampOptionsDetails`) | No `QuoteLineGroup` rows; every line had `QuoteLineGroupId` null. |
| Renewal quote with `rampOptionsDetails` | Creates new ramp groups (a `Ramp Schedule` parent with segment groups), not the original named groups [Repo: `rlm-business-apis/backdated-asset-lifecycle.md`]. |

So grouping reaches the order and ends there: amendment quotes and renewal quotes without `rampOptionsDetails` carry no
groups, and a ramped renewal builds its own ramp groups rather than restoring the originals. An asset records no
group, but the join from an asset to its order line recovers it: `AssetActionSource.ReferenceEntityItemId` on the
asset's `AssetAction`, then `OrderItem.OrderItemGroup.Name`. Ungrouped quotes gave null `OrderItemGroupId` on the
order lines.

```sql
SELECT AssetAction.AssetId, ReferenceEntityItemId FROM AssetActionSource
WHERE AssetAction.AssetId IN ('<asset>', '<asset>')
```

Each grouped asset returned one row, and `ReferenceEntityItemId` was the `OrderItem` that carried that group; the
`AssetAction` rows existed once the order showed Activated [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. This is the join in
[verification.md](verification.md).

## Keeping the grouping

To carry the group onto an amend quote, read it from the source order before the change and set it on the new
quote's lines. The run: for each line of the amend quote, `QuoteAction.SourceAssetId` gives the asset; the join above
gives its `OrderItem` and `OrderItemGroup.Name`; insert one `QuoteLineGroup` per name with `QuoteId` of the amend
quote; set `QuoteLineGroupId` on each line (Apex, one insert and one update). [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

Read-back, after the Apex ran:

```sql
SELECT Id, Name FROM QuoteLineGroup WHERE QuoteId = '<new quote>'
SELECT Id, QuoteLineGroupId, QuoteAction.SourceAssetId FROM QuoteLineItem WHERE QuoteId = '<new quote>'
```

The result was two groups with the original names, and each line pointed at the group its asset's order line had
carried. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] The amend quote was not repriced or ordered afterward, so whether the groups survive those steps is
[Open: not run].
