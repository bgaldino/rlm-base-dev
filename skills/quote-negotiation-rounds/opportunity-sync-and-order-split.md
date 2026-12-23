# Opportunity Sync Fields and Splitting a Quote into Orders

Read this when a synced opportunity product must carry more than the standard fields, when a change on
one side of the sync does not reach the other, or when one quote must become several orders (by group,
by field or by site). Parent: [quote-negotiation-rounds](SKILL.md); the order of sync and Create Order
is in its [Final round to order](SKILL.md#final-round-to-order).

`[M13]` = `[Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]`;
`[M14]` = `[Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]`.

## What the sync copies to the opportunity product

- **The line field list is fixed:** Quantity, UnitPrice, Description, ServiceDate, SortOrder,
  PricebookEntry, Product2 and TotalPrice, plus currency and Discount where they are available
  [Platform behaviour, traced]. Help and the settings describe no field mapping
  [Help: `ind.qocal_considerations_syncing_quotes_and_opportunities_in_revenue_cloud`].
- **Custom fields are not copied.** A custom quote line field stayed empty on the opportunity product with
  Asynchronous Opportunity Sync off and on [M13].
- **What is locked on a synced opportunity product:** a UnitPrice edit was refused ("You can't update the
  Sales Price field on the Opportunity Product because the Opportunity is already synchronized with the
  Quote."), and a custom field edit was accepted, both with async off [M13]. TotalPrice, Discount and
  Quantity are locked too [Platform behaviour, traced]. Help says custom automation can't update synced
  fields because they lock (same article); the measured lock did not cover custom fields.
- **Changes in the other direction:** with async off, saving an opportunity product still runs an
  opportunity-to-quote sync, so a change made by automation can write back to the quote line. With async on
  that step is skipped for the whole org, standard quotes included [Platform behaviour, traced].
  [Open: with async on, change a synced opportunity product by automation and confirm the quote line does not move; control: the same change with async off]

## Carry custom fields across

The way to pair a quote line with its opportunity product depends on the async setting:

| Asynchronous Opportunity Sync | `QuoteLineItem.OpportunityLineItemId` | Pair the records by |
|---|---|---|
| Off | Set, already when the opportunity product is inserted [M13] | That lookup |
| On | Null on every line [M13] | A Text formula field on the opportunity product, `CASESAFEID(QuoteLineItemId)`. The field it reads is hidden from describe and SOQL; the formula exposes it [M13] |

- **Async off:** two triggers. One on the opportunity product (after insert) copies the values on the first
  sync; one on the quote line copies later edits, because an edit to a custom field alone does not make the
  sync write the opportunity product [M13]. The copy saves the opportunity product, so check that prices on
  the quote do not move [inferred from the write-back above].
- **Async on:** a platform-event flow on `QuoteToOpportunitySyncEvent`
  [Dev guide: `sforce-api-objects-quotetoopportunitysyncevent`], gated on `HasErrors` = false, calls an Apex action that
  matches on the formula and copies the fields. On an eight-line quote, three lines of one product and a
  bundle included, every line paired correctly [M13]. Later quote edits, custom fields included, reach the
  opportunity only at the next sync [M13].
- Do not pair on product and sort order: SortOrder was null on every line and opportunity product of the
  measured async quote [M13].

## Split one quote into several orders

**Set up** [Help: `ind.qocal_split_quote_into_multiple_orders`]: in Revenue Settings turn on **Advanced
Order Creation From Quote** (Help allows about 10 minutes, then log out and in); save the **Create Orders From
Quote** flow template as a new flow, customize and activate it; enter its API name in **Set Up Flow for
Creating Orders from Quotes**. Users need the Create Orders from Quotes permission.

| Method | Result |
|---|---|
| Create Single Order | One order |
| Create Order by Group | One order per quote line group |
| Create Order by Field | One order per value of a quote line field; `splitFieldName` on `createOrdersFromQuote` [Dev guide: `actions-obj-create-orders-from-quote`] |

This repo's flow offers five split fields (`Product2Id`, `QuoteActionId`, `StartDate`, `EndDate`,
`ServiceDate`). To split by a custom field from the UI, add it to `availableSplitFields`
[Repo: `force-app/main/default/flows/RLM_CreateOrdersFromQuote.flow-meta.xml`] [inferred; the measured custom splits called the action].

**Limits** [Help: `ind.qocal_split_quote_to_orders_important_considerations`]:

- Bundle components, lines with pricing dependencies and ramp groups can't be split.
- At most 200 orders per quote through the API, 100 from a flow.
- Each order is priced on its own. Header adjustments carry over without being re-applied; a later reprice
  applies them again and can over-discount, so don't reprice split orders.
- With several orders the headers are created synchronously and the lines asynchronously. Automation on
  order insert finds no lines yet; put it on the order product [inferred].

## One quote for several sites

The Add Locations experience and site picker need the multi-recipient permission of an industry add-on
[Platform behaviour, traced]. Without it, this pattern ran end to end [M14]:

1. Add a custom Site lookup (Account), and a delivery date if needed, to `QuoteLineItem`, with fields of the
   same API names on `OrderItem`.
2. Map both in the sales transaction context, for the quote and for the order. Without the mapping, Place
   Sales Transaction dropped the values without an error, and a split by a field filled through DML worked but
   left the order product fields empty.
3. Add one line per product and site, then create the orders by the Site field. A two-site quote gave one
   order per site with that site's lines and dates.
4. Before activation, stamp each order's `ShippingAddress` from the site and `EffectiveDate` from its earliest
   line start. The split orders had the customer's address and the run date. In a separate run, the billing
   schedule group followed the order header's address: an order activated unstamped shipped to the quote's
   address, a stamped one to the site [M13].

Activation also asked for a Bill To contact on these orders [M13] [M14]. Volume pricing is per line: two
lines of 8 for two sites each priced in the band for 8, not for 16 [M13].

To carry a site address without custom fields, link lines to recipient records:
[Recipient objects](../revenue-cloud-data-model/domains/transactions.md#recipient-objects-service-address).
The recipient lookup itself is refused as a split field.

## Read back

- **Sync:** wait until the opportunity's last sync time is not earlier than the quote's last modified time (async
  on), then for the copy automation. Run `sf data query -q "SELECT Id, Product2.Name, Quantity, UnitPrice, <Custom_Field__c> FROM OpportunityLineItem WHERE OpportunityId = '<Id>'" --target-org <sf_alias_or_username>`
  and compare each row with its quote line, custom field included.
- **Split:** wait until the order products exist (several orders fill asynchronously). Run
  `sf data query -q "SELECT Order.OrderNumber, Order.EffectiveDate, Order.ShippingStreet, Product2.Name, Quantity, TotalPrice, <Site__c> FROM OrderItem WHERE Order.QuoteId = '<Id>'" --target-org <sf_alias_or_username>`.
  The order products must number the same as the quote's lines, each order must hold one value of the split field, and after
  stamping each header must show its site's address.
