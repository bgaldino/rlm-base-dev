# Asset Lifecycle Changes — Loading an installed base

> Sub-file of `skills/asset-lifecycle-changes/SKILL.md`. Read it when a customer's existing subscriptions must become
> assets that can be amended, renewed and cancelled. For demo renewal data use
> [`renewal-asset-creation`](../../renewal-asset-creation/SKILL.md) instead.

Help gives two methods and recommends the first; it keeps the second for cases where the order history can't be recreated
[Help: [asset data migration](https://help.salesforce.com/s/articleView?id=ind.rev_asset_migration.htm&type=5), live page read 2026-12-23, not in the snapshot].

| | 1. Historical orders | 2. Direct creation |
|---|---|---|
| What you load | Initial-sale orders with their original dates, then activate them | `Asset`, `AssetAction`, `AssetActionSource` and `AssetStatePeriod` rows |
| Access | Order activation | The *Access Lifecycle-Managed Assets* user permission, on an org that allows it [Platform behaviour, traced]; if Setup doesn't offer it, ask Salesforce Support [inferred] |
| Order history | Yes | None |
| Billing schedules | Created, ready to invoice | None |

## Method 1: historical orders

[Measured: 2026-12-13, 264.15.3, ent-r1 harness build; termed product, not ramped or usage-based]

- A sale dated in the past became an asset that was already expired, with the original start and end. With a contract on the order it also got its asset contract
  relationship.
- A historical amendment worked: it split the state period at its own date.
- `AssetAction.ActionDate` is the activation time, not the historical date. Report on the state period dates.
- **Decide how to stop catch-up invoicing before you activate.** Billing schedules were created `ReadyForInvoicing` over the past period, with the next billing date at
  the historical start. For periods the old system already billed, see
  [catch-up bill run](../../billing-operations/references/invoicing.md#suspend-resume-and-catch-up).
- Renewing an expired asset without dates was refused; with both `renewStartDate` and `renewEndDate` it worked. An asset from a contract-linked order
  has blank renewal term fields, and a dated renewal is refused until both are set
  ([renewal term](../../renewal-asset-creation/SKILL.md)).
- [Open: replay a historical renewal as an activated order.]

## Method 2: direct creation

- **Test one asset of each kind first.** Help says amend, renew and cancel work only on assets created through order activation, and that migrated assets may lack
  the relationships they need [Help: ind.qocal_manage_assets_in_revenue_lifecycle_management].
- Two assets inserted in one Apex transaction did amend and renew like a control built through an order: the same amendment price, ordered and activated, and the same renewal quote
  price. Their action sources carried the price book entry, selling model, proration policy and period boundary. They had no order behind them and
  no billing schedule [Measured: 2026-12-13, 264.15.3, ent-r1 harness build].
- [Open: cancel such an asset, and load the rows through Bulk API 2.0 or Composite.]
- The generate asset API calls are not a third way: they returned `FUNCTIONALITY_NOT_ENABLED` on a Revenue Cloud org
  [Measured: 2026-12-13, 264.15.3, ent-r1 harness build]; they need Subscription Management [Platform behaviour, traced].

## Read back

After activation or insert finishes (assets from an order appear asynchronously), compare each asset with the source row:

- `sf data query -q "SELECT Id, Name, CurrentQuantity, LifecycleStartDate, LifecycleEndDate, RenewalTerm, RenewalTermUnit FROM Asset WHERE AccountId = '<account>'" --target-org <sf_alias_or_username>`:
  one asset per source line, with its start and end. `CurrentQuantity` is 0 when no state period is current [Dev guide: sforce_api_objects_asset], as on an
  expired asset, so compare quantities on the state periods. Before a dated renewal, fill both renewal fields in the
  selling model's unit: 1 and Annual on a yearly model, not 12 and Months.
- `sf data query -q "SELECT AssetId, StartDate, EndDate, Quantity, Mrr FROM AssetStatePeriod WHERE Asset.AccountId = '<account>' ORDER BY AssetId, StartDate" --target-org <sf_alias_or_username>`:
  periods with no gap or overlap, and the quantity after each historical change.
- Then amend one loaded asset on a draft quote and compare its price with what the customer pays now.
