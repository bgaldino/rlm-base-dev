# Transaction Management Domain

60 objects covering the core commercial lifecycle: accounts, quotes, orders, assets, contracts, and their detail/attribute records.

## Core Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `Account` | Customer account | Name, ParentId (self-ref hierarchy) |
| `Contact` | Person associated with an account | AccountId, Name |
| `Quote` | Sales quote | AccountId, ContactId, Pricebook2Id, Status, ExpirationDate |
| `QuoteLineItem` | Line item on a quote | QuoteId, Product2Id, PricebookEntryId, ProductSellingModelId, Quantity, UnitPrice, BindingInstanceTargetId |
| `Order` | Purchase order | AccountId, QuoteId, ContractId, Pricebook2Id, SalesTransactionTypeId, Status |
| `OrderItem` | Line item on an order | OrderId, Product2Id, PricebookEntryId, ProductSellingModelId, QuoteLineItemId, OriginalOrderItemId, BindingInstanceTargetId |
| `Contract` | Service contract | AccountId |
| `Asset` | Customer-owned asset (created from OrderItem) | AccountId, Product2Id, ContactId, ParentId (self-ref), RootAssetId, BindingInstanceTargetId |
| `SalesTransactionType` | Transaction type classification | — |

`BindingInstanceTargetId` names what a usage grant is bound to: an account, a contract, a
`BindingObjectCustomExt` record or an asset. A quote line can also name another quote line, and an
order item another order item [Repo: docs/erds/erd-data.json]. It is empty when the
grant is unbound (binding type `Self`) [Measured: 2026-12-24, 264, fresh Enterprise scratch]. See
[Grant binding](usage.md#grant-binding-join-on-the-target-not-the-asset).

## Asset Lifecycle Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `AssetStatePeriod` | Time-sliced state of an asset | AssetId, StartDate, EndDate, Quantity, Amount, BindingInstanceTargetId |
| `AssetAction` | Action performed on an asset; `CategoryEnum` gives its business category (initial sale, upsell, downsell, renewal, cancellation, ...) | AssetId, Type, Subtype, CategoryEnum |
| `AssetActionSource` | Source transaction for an asset action | AssetActionId, ReferenceEntityItemId (polymorphic: OrderItem, OrderItemDetail, WorkOrderLineItem) |
| `AssetActionSrcPriceAdjustment` | Asset-to-price-adjustment junction (API 66.0+); no update or delete; API create is an Open, see the note below | AssetId, AssetActionSourceId, PriceAdjustmentCauseId, AdjustmentValue, AppliedPriceAdjustmentDate |
| `AssetRelationship` | Relationship between assets | AssetId, RelatedAssetId |
| `AssetContractRelationship` | Links asset to contract; created automatically under the conditions in the note below, otherwise manually | AssetId |
| `AssetTokenEvent` | Token consumption events on an asset | — |

`AssetContractRelationship` is created automatically when the Create or Update Asset from Order or Order
Product API runs for an order linked to a contract that has a Revenue Cloud application usage assignment;
otherwise a user links the asset to the contract manually
[Help: ind.qocal_create_asset_contract_relationship].

`AssetActionSrcPriceAdjustment` is create-only: the supported calls are `create`, `query`, `retrieve`,
`describeLayout`, `describeSObjects`, `getDeleted` and `getUpdated`, with no `update` or `delete`
[Dev guide: sforce-api-objects-assetactionsrcpriceadjustment]; the 264 describe, captured on a fresh build,
has the object not updateable and not deletable [Repo: scripts/erd/schema_diff/264-schema.json]. The dev
guide gives Create on `AssetActionSourceId`, `PriceAdjustmentCauseId` and `AppliedPriceAdjustmentDate`, and
that describe has all three createable; `AssetId` is not createable in either, so setting it on insert
should be refused [inferred]. [Open: insert one record as a user with create access,
setting `AssetActionSourceId`, `PriceAdjustmentCauseId`, `AppliedPriceAdjustmentDate` and `AdjustmentValue`;
read which fields are refused; then retry with `AssetId` set].

## Quote Detail Objects

| Object | Purpose |
|--------|---------|
| `QuoteLineGroup` | Groups quote line items (bundles) |
| `QuoteLineDetail` | Extended detail for a quote line |
| `QuoteLineItemAttribute` | Attribute values on a quote line |
| `QuoteLineRateAdjustment` | Rate adjustments applied to a quote line |
| `QuoteLineRateCardEntry` | Rate card entries on a quote line |
| `QuotLineItmUsageRsrcPlcy` | Usage resource policy on a quote line |
| `QuotLineItmUseRsrcGrant` | Usage resource grant on a quote line |
| `QuoteLineItemRecipient` | Service recipient (address, serviceability result, recipient type) for a quote; see the note below |
| `QuoteAction` | Actions on a quote (sourced from assets) |

## Order Detail Objects

| Object | Purpose |
|--------|---------|
| `OrderItemGroup` | Groups order items (bundles) |
| `OrderItemDetail` | Extended detail for an order item |
| `OrderItemAttribute` | Attribute values on an order item |
| `OrderItemRateAdjustment` | Rate adjustments applied to an order item |
| `OrderItemRateCardEntry` | Rate card entries on an order item |
| `OrderItemUsageRsrcPlcy` | Usage resource policy on an order item |
| `OrderItemUsageRsrcGrant` | Usage resource grant on an order item |
| `OrderDeliveryMethod` | Delivery method for an order |

## Fulfillment Bridge

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `FulfillmentOrder` | Fulfillment order (from Order) | AccountId, OrderId |
| `FulfillmentOrderLineItem` | Line items being fulfilled | FulfillmentOrderId, OrderItemId, Product2Id |

## Recipient objects (service address)

`QuoteLineItemRecipient` and `OrderItemRecipient` hold a service address and its serviceability
result. `RecipientType` is a picklist (`Location`, `Subscriber`, `Site`); the address fields are
the `Service*` set (street, city, state, postal code, country, geocode, validation date,
message and result, `ServiceabilityData`, `ServiceabilityCheckDate`) plus a `ServiceAccountId`
lookup to Account. Despite the names, the required parent is the **header**, not a line:
`QuoteLineItemRecipient.QuoteId` points at Quote and `OrderItemRecipient.OrderId` at Order, and
neither object has a line-item or Location lookup on 264. Both are createable, updateable and
deletable.
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]

The link runs the other way: `QuoteLineItem.QuoteLineItemRecipientId`, `QuoteLineItem.QuoteRecipientGroupId` and
`OrderItem.OrderItemRecipientId` are standard, createable and updateable lookups, so a line can name its recipient. On an org with no
industry add-on, recipients and line lookups written through Place Sales Transaction carried to the order, but the
shipped line editor showed no recipient column [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]; the
editor's recipient UI needs the multi-recipient permission [Platform behaviour, traced]. A single order got an `OrderItemRecipient`
for each line that named a recipient, with its account and address; a line without one got none (same date and build).

Help names recipients among the fields a quote can be split into orders by [Help: ind.qocal_split_quote_into_multiple_orders],
but Create Orders From Quote refused both quote lookups as the split field. Splitting by group, with one group per recipient, worked,
and so did splitting by a custom lookup [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Bundle components and
ramp groups can't be split [Help: ind.qocal_split_quote_to_orders_important_considerations]. Split orders keep the quote's
shipping address on the header, and the billing schedule group follows it
[Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build], so stamp the site address before activation:
[one quote for several sites](../../../quote-negotiation-rounds/references/opportunity-sync-and-order-split.md#one-quote-for-several-sites).

The 264 developer-guide snapshot (`docs/salesforce/264/dev-guide/`) has no article for either
object, so these fields come from a describe, not the guide. [Open: confirm the org gate that
exposes them; the describe worked on a full ent build, and which feature or edition setting
turns them on was not isolated.]

## Key Relationships

```
Account ← Quote, Order, Contract, Asset, Contact, FulfillmentOrder (AccountId)
Account ← Account (ParentId, self-ref)
Quote ← QuoteLineItem (QuoteId, master-detail)
Quote ← QuoteLineItemRecipient (QuoteId); Order ← OrderItemRecipient (OrderId); Account ← both (ServiceAccountId)
Order ← OrderItem (OrderId, master-detail)
Product2 ← QuoteLineItem, OrderItem, Asset, FulfillmentOrderLineItem (Product2Id)
PricebookEntry ← QuoteLineItem, OrderItem (PricebookEntryId)
ProductSellingModel ← QuoteLineItem, OrderItem (ProductSellingModelId)
Quote ← Order (QuoteId)
Contract ← Order (ContractId)
QuoteLineItem ← OrderItem (QuoteLineItemId)
OrderItem ← OrderItem (OriginalOrderItemId, self-ref for amendments)
Asset ← AssetAction (AssetId)
AssetAction ← AssetActionSource (AssetActionId)
OrderItem ← AssetActionSource (ReferenceEntityItemId, polymorphic)
Asset ← AssetStatePeriod (AssetId)
Asset ← Asset (ParentId, RootAssetId — bundle hierarchy)
Order ← FulfillmentOrder (OrderId)
FulfillmentOrder ← FulfillmentOrderLineItem (FulfillmentOrderId, master-detail)
OrderItem ← FulfillmentOrderLineItem (OrderItemId)
```

## Contract Lifecycle Management

Salesforce Contracts (CLM) adds clause-library and contract-lifecycle objects
to the core `Contract` record. The 264 Contracts deployment guide lists
`ClauseCatgConfiguration` → `DocumentClauseSet` → `DocumentClause` as the
clause migration dependency order. State behavior is represented by
`ObjectStateDefinition`, `ObjectStateValue`, `ObjectStateTransition`, and
their action records. See the [Salesforce Contracts skill](../../../salesforce-contracts/SKILL.md)
for query recipes and the release-specific Help and developer-guide snapshots.

The standard ERD is not a complete Salesforce Contracts schema reference.
Discover the target org's objects and fields with `sf sobject describe` before
writing SOQL; CLM licensing and release differences affect what is available.

## Reading and formula gotchas

- `Quote` has no `TotalAmount` field; read `TotalPrice` (what the sales transaction context's `TotalAmount`
  attribute hydrates from); `GrandTotal` adds tax and shipping [Measured: 2026-11-16, 264, scratch].
- Formula fields can't reference `QuoteLineItem` `SellingModelType`, `PricingTermUnit` or `SubscriptionTermUnit`
  though describe lists them, and a roll-up over such a formula is refused
  ([`advanced-approvals/references/matrix-modeling.md`](../../../advanced-approvals/references/matrix-modeling.md)).
- Filter `QuoteLineItemAttribute` by `QuoteLineItemId IN (SELECT Id FROM QuoteLineItem WHERE QuoteId = …)`: a
  `QuoteLineItem.QuoteId` relationship filter was refused in one run and dropped beside `QuoteLineItem.Product2.*` in
  another ([`asset-lifecycle-changes/references/verification.md`](../../../asset-lifecycle-changes/references/verification.md),
  [`root-answer-child-price.md`](../../../pricing-procedures/references/elements/root-answer-child-price.md)).
- A sold root's configured answers are on `AssetStatePeriodAttribute` (`asset-lifecycle-changes/references/verification.md` step 6); there is no
  `AssetAttribute` object.

## SFDMU Data Plans

- `scratch_data` — base Account and Contact records
- `qb-clm` — Contract lifecycle objects (ObjectStateDefinition, transitions, etc.)
- Transaction records (Quote, Order, Asset) are created at runtime via business APIs, not data plans
