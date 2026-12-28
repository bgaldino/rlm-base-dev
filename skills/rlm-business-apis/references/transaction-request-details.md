# Transaction Requests: Measured Detail

Sub-file of [SKILL.md](../SKILL.md) → Transaction Lifecycle APIs, which keeps the rule for each topic (picklist
attributes and backdated changes are there only); this file has the full text:
the request shapes, the messages and the scope of each measurement. SKILL.md does not state the order address
requirement or the forecast-record renewal link; they are here. Read the matching section before you
build a Place Sales Transaction request (create or PATCH, quote or order) or an amend, renew or cancel request, when one is refused or saves something other than
what you sent, and when a renewal's price does not land where you expect it. More call shapes and limits:
[measured-api-recipes.md](measured-api-recipes.md).

## Place PATCH request shape

A graph with no `Quote` record is refused ("No quote found in the
record list"), so include the Quote record (a PATCH on it) alongside the line PATCHes. Sending
`executeConfigurationRules` inside `configurationPref` was rejected by the request parser
(a JSON parser error, nothing written); the requests were not kept, so the exact nesting is not
recorded (directly in `configurationPref` or under `configurationOptions`; the documented place
is under `configurationOptions`). Those PATCHes then ran with
`configurationMethod` only, so this says nothing about rules-on requests nested as documented
[Measured: 2026-11-12, 264, scratch].

## Line discounts in a Place PATCH

On scratch orgs whose pricing
procedures were customised [Measured: 2026-11-12, 264, scratch], with Place PATCHes on existing `QuoteLineItem`s (`pricingPref: Force`,
`configurationMethod: Skip`):

- `DiscountAmount` is **per unit**: on a line with a quantity above 1 it lowered `NetUnitPrice`
  by the amount sent, not the line total by it. The shipped default procedure's Manual Discount
  step is per unit as well [Platform behaviour, traced].
- A PATCH sending `DiscountAmount: 0` with `Discount: 5` was refused, both on a fresh line and on
  one that carried a `DiscountAmount` (`isSuccess` false, FIELD_INTEGRITY_EXCEPTION "You can't
  specify a discount both as a percentage and an amount...") and the line was unchanged. `0` counts as a value, and `Discount: 5`
  alone was refused the same way while the stored amount remained. Sending `DiscountAmount: null`
  with `Discount: 5` cleared the amount and the 5 % applied [Measured: 2026-11-12, 264, scratch].
  Check `isSuccess` in the response body: an unread refusal looks like a no-op.
- Send one discount field per line. To switch type, send the other as `null` in the same PATCH, then
  read the line back. A quote line with both fields non-null is refused at save [Platform
  behaviour, traced].

## Other Place results

### Dates without a term

- Place does not derive `SubscriptionTerm` from dates [Platform behaviour, traced]. The trace shows
  Place filling a missing term context tag with the selling model's pricing term when the line's
  selling model option is Term Defined, but not that fill reaching the saved line. In the measured
  requests (price book entry only, no `ProductSellingModelId` in the request; the saved line's selling model was Term Defined) the saved unit was
  `Annual` but `SubscriptionTerm` stayed null: a dates-only Term Defined Annual line
  (System pricing, configuration method Force, rules on) was priced from its dates alone (a whole-year term count) and came out higher by exactly the missing commitment-term step, because the term-keyed discount never ran. That step is one the measured org's customised pricing procedure adds when a header switch is on (it was on; not a shipped step). The result held both standalone and as a bundle component, against a line sent with `SubscriptionTerm` and unit `Annual` instead of an end date
  [Measured: 2026-11-11, 264, scratch]. Why the term was not filled was not established. Send the
  term explicitly.
- A second dates-only create (configuration method not recorded) matched it on the saved fields:
  the line had `SubscriptionTerm` null, the unit filled from the selling model, and the term count taken from
  the dates [Measured: 2026-11-12, 264, scratch]. A dates-only PATCH on an existing line (one
  measurement; configuration method Skip, System pricing, a Term Defined Annual line created
  with a term) left `SubscriptionTerm` at its old value (stale), while the pricing term count
  followed the new dates and the total repriced from them [Measured: 2026-11-12, 264, scratch].

### Milestone Plan on bundle components

Place with `configurationMethod: Force` and
configuration rules on left `BillingFrequency` blank on component service lines (`billing-setup` → M11). A second Place PATCH
with `configurationMethod: Skip` setting `BillingFrequency` Milestone Plan and the milestone
`BillingTreatmentId` on those lines kept both, moved no price, and both were on the order products
after `createOrdersFromQuote` [Measured: 2026-11-12, 264, scratch; one org]. Why the first Place drops it is not
established.

## Place failures and line dates

Tag for this paragraph: [Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]. When the only line of a Place Sales Transaction fails (for example on a validation rule), the
response reports `isSuccess` false at that line, but the quote or order header was still committed,
with no lines (in both measured cases: a validation-rule failure on a quote line and a platform
refusal on an order line). A direct order Place with a line starting before the order start is refused by the platform ("An
order product's Start Date can't be earlier than Order Start Date"). Whether a quote line can start before its quote was not
isolated [Open: with no validation rule, Place a quote line dated before its quote].

Not every refusal leaves a header [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]: through the in-process
`PlaceSalesTransactionExecutor`, a place refused with `INVALID_API_INPUT` (a line field the user cannot write) or a wrong id
type on the quote record left none, while `FIELD_INTEGRITY_EXCEPTION` and `INVALID_FIELD_FOR_INSERT_UPDATE` on a line left one
with an empty `salesTransactionId` in the response. A two-line graph with one failing line (`FIELD_INTEGRITY_EXCEPTION`)
committed neither line and still left the header ([measured-api-recipes.md](measured-api-recipes.md)). [Open: the same header and two-line outcomes
over REST]

## Amend, renew and cancel inputs beyond the dev guide

Tag for this paragraph: [Measured: 2026-11-26, 264, ent-sb0 harness build]. `initiateAmendment` accepts `amendOpportunityId` (returns a linked, priced quote in one call) and `amendRecordId` as an
**input** (adds the selected assets to an open quote; the dev guide lists it as output only, duplicates are refused);
Generate Renewal Quote on a forecast record links the quote to that Opportunity. A swap of a bundle child, or of a
usage-based asset, is refused. `initiateCancellation` on a Term Defined asset counts periods from the asset start.
Numbers, refusals and the stacked-renewal gate: `asset-lifecycle-changes` → `cancel-swap-and-linking.md`.

## Where an ARC line's price lives: as-is renewals

On a renewal, a cancel or a negative-quantity amendment the unit price is on the price rows (`QuoteLineDetail` on a quote,
`OrderItemDetail`, "Order Product Detail", on an order), and `UnitPrice` and `NetUnitPrice` are null on the parent line.

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT QuoteLineItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM QuoteLineDetail WHERE QuoteLineItem.QuoteId = '<quote>'"
sf data query --target-org <sf_alias_or_username> -q "SELECT OrderItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM OrderItemDetail WHERE OrderItem.OrderId = '<order>'"
```

- This repo keeps **as-is renewals on** (`enableAsIsRenewals=true` in
  `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`), so renewals behave this way
  too. Turning it off moves a plain renewal's price back to the parent, but leaves cancels and
  negative amendments unchanged (measured). Per-lot as-is pricing also needs a
  last-transaction pricing source on the renewal (a price book list price source does not qualify;
  which asset or line field supplies it for a renewal was not traced, so a blank `PricingSource`
  on the asset or line is not proof either way); no ramp; no derived-price product; no price or
  attribute change; and not an early renewal [Platform behaviour, traced]. Otherwise the line is not priced per lot. Early renewals get
  cancel-and-add detail rows [Platform behaviour, traced]; whether a renewal with a price or
  attribute change does is not settled [Platform behaviour, traced in part].

## OrderItem body for Place Sales Transaction

For `/connect/rev/sales-transaction/actions/place`, send an
`Order` with an `OrderAction` (`Type=Add`); an `OrderItem`'s `OrderActionId` is optional (below). Use
`ServiceDate`, not a quote-style start date. In the 264 schema snapshot (from describe) `OrderItem` has no
`SubscriptionTermUnit` and carries `BillingFrequency2`, where `QuoteLineItem` has `BillingFrequency`.
[Repo: skills/txn-data-harness/references/contracts-sales-txn-order.md, scripts/erd/schema_diff/264-schema.json]
A Place with `OrderAction` + `ServiceDate` + `BillingFrequency2` priced; `BillingFrequency2` is stored and
drives billing schedules after activation. `BillingFrequency` on an `OrderItem` is rejected
(`INVALID_FIELD`) and fails the whole Place. `OrderActionId` is optional: with an `OrderAction` in the graph,
lines without it are linked automatically; with none in the graph, lines get none and the RLM
AppUsageAssignment is refused ("OrderActionId is required for this Order"). `OrderItem.SubscriptionTerm`
counts in the selling model's unit (12 on a Term Annual model is 12 years).
[Measured: 2026-11-30, 264, fresh default scratch build]
An order with no address fields, on an account with no addresses or contacts, was refused ("Enter the
billing address, shipping address, and bill to contact associated with the account"); on an account that
has addresses and a contact, the same Place activated with only a shipping address on the order. Those
orders had no AppUsageAssignment and activated as plain orders, so this does not test the RLM activation
gate or billing schedules. [Measured: 2026-11-30, 264, fresh default scratch build]
The harness writes shipping only [Repo: skills/txn-data-harness/scripts/txn_data_harness/lifecycle.py], and its direct order, with
an AppUsageAssignment, reached a Posted invoice on 264
(`skills/txn-data-harness/references/contracts-sales-txn-order.md`). [Measured: 2026-11-25, 264, scratch org,
Line Level]
