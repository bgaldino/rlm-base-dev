# Asset Lifecycle Changes — Quote line groups through order, asset, amend and renew

> Sub-file of `skills/asset-lifecycle-changes/SKILL.md`. Read it before promising that a quote's line groups
> survive into assets, amendments or renewals.

All [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] unless tagged otherwise; one quote with two named groups, one line each, placed with `placeSalesTransaction`
([`ramped-quotes/references/build-sequence.md`](../../ramped-quotes/references/build-sequence.md)), ordered with `createOrdersFromQuote`,
activated, then amended (+1) and renewed through the standard actions.

| Step | What the groups did |
|---|---|
| Quote | Two `QuoteLineGroup` rows; each line carried its group in `QuoteLineGroupId`. |
| Order | `createOrdersFromQuote` created one `OrderItemGroup` per group with the same `Name`; each `OrderItem` carried its `OrderItemGroupId`. |
| Asset | Each line became its own asset. `Asset` has no group field, so an asset records no group. |
| Amend quote (non-ramped named groups) | No `QuoteLineGroup` rows; every line had `QuoteLineGroupId` null. |
| Amend quote after the groups are put back by hand | They survive the reprice, and the order gets them (last section). [Measured: 2026-12-27, 264, default scratch build] |
| Renewal quote (no `rampOptionsDetails`) | No `QuoteLineGroup` rows; every line had `QuoteLineGroupId` null. |
| Renewal quote with `rampOptionsDetails` | Creates new ramp groups (a `Ramp Schedule` parent with segment groups), not the original named groups [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`]. |

Amendments of group-ramped assets are a different case: their quotes show a Ramp Schedule and segments
[Repo: [`segment-editing-and-recipes.md`](../../ramped-quotes/references/segment-editing-and-recipes.md)]; the rows above were measured on
non-ramped named groups only.

So named grouping reaches the order and ends there: amendment quotes of non-ramped assets and renewal quotes without
`rampOptionsDetails` carry no groups, and a ramped renewal builds its own ramp groups rather than restoring the
originals. An asset records no group, but the asset's order line does, and the join below finds it. Ungrouped quotes
gave null `OrderItemGroupId` on the order lines [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, a separate ungrouped harness quote].

## Finding an asset's group

`AssetActionSource.ReferenceEntityItemId` is the order line's Id, or its `OrderItemDetail` Id when the line has detail
rows [Platform behaviour, traced]; see
[verification.md](verification.md) and [amendments-and-attributes.md](amendments-and-attributes.md). Use the asset's
Initial Sale row, since an amend order's lines carry a group only if someone put it back on the amend quote (last section):

```sql
SELECT AssetAction.AssetId, ReferenceEntityItemId FROM AssetActionSource
WHERE AssetAction.AssetId IN ('<asset>', '<asset>') AND AssetAction.CategoryEnum = 'Initial Sale'
```

Then the second hop, by what the reference is. For an order line:
`SELECT Id, OrderItemGroup.Name FROM OrderItem WHERE Id IN ('<reference ids>')`. For a detail row:
`SELECT Id, OrderItem.OrderItemGroup.Name FROM OrderItemDetail WHERE Id IN ('<reference ids>')`. Where an asset has more
history, take the Initial Sale row, or the latest row whose order line has a group.

On two assets with no ordered amendment, the first query returned one row each (`CategoryEnum` Initial Sale), whose
reference was the `OrderItem` carrying that asset's group, and the `AssetAction` rows existed once the order showed
Activated. The first query and the `OrderItem` hop ran as written; the `OrderItemDetail` form ran, returned no rows, and
was not tried on an asset with detail rows. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

## Keeping the grouping

To carry the group onto an amend quote, read it from the source order before the change and set it on the new
quote's lines. The run: for each line of the amend quote, `QuoteAction.SourceAssetId` gives the asset; the join above
gives its `OrderItem` and `OrderItemGroup.Name`; insert one `QuoteLineGroup` per name with `QuoteId` of the amend
quote; set `QuoteLineGroupId` on each line (Apex, one insert and one update). [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

Read-back, after the Apex ran. The expected group for each line comes from a join through `AssetActionSource`, and the new group ids exist only after the write, so `verify_org_state.py`'s equality-filter form cannot state the expectation beforehand; this stays a query plus a written comparison.

```sql
SELECT Id, Name FROM QuoteLineGroup WHERE QuoteId = '<new quote>'
SELECT Id, QuoteLineGroupId, QuoteAction.SourceAssetId FROM QuoteLineItem WHERE QuoteId = '<new quote>'
```

The result was two groups with the original names, and each line pointed at the group its asset's order line had
carried. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] Direct DML on quote lines marks the quote Transaction Incomplete and needs a reprice before ordering
[Help: ind.qocal_limitations_for_using_quote_and_order_capture;
[`transaction-line-editor/references/import-lines-and-refresh.md`](../../transaction-line-editor/references/import-lines-and-refresh.md)].

**The groups survive reprice, order and activation.** On two amend quotes with two groups put back this way,
`ValidationResult` read `TransactionIncomplete` after the direct DML. A Place request with `pricingPref: Force` that
carried only the quote cleared it and left both groups, every line's group and the totals as they were. Use Force
(or Reprice All): a header-only System request also cleared the mark on the other quote, but a header-only System
request doesn't price the lines ([verification.md](verification.md)). `createOrdersFromQuote` then made one `OrderItemGroup` per group
with the same name, each `OrderItem` in the right one, and the order activated. [Measured: 2026-12-27, 264, default scratch build]
