# Asset Lifecycle Changes — Recipes from live rounds

Recipes and limits measured on harness-built 264 orgs. Each is a mechanism; substitute your own products, flows and
dates. Tags: `[Measured: <date>, <release>, <org shape>]`.

## Dates and start rules

- **Invocable date format.** `initiateAmendment` takes `amendStartDate` as `yyyy-MM-dd'T'HH:mm:ss`; a plain date is
  refused with `INVALID_DATE_FORMAT` [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Lifecycle invocables
  need the same format when the date is sent as a string; a Flow Date variable passed to the action was accepted [Measured: 2026-12-24, 264, entr1_1208 org].
- **A renewal with a new ramp schedule must start inside the asset lifecycle.** `initiateRenewal` with
  `rampOptionsDetails` and a start after the asset end is refused ("Select a renewal start date between the asset's
  lifecycle start and end date") [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Ramp options on renew are supported only for an early
  renewal (a known platform limitation); a plain renewal of an expired asset is documented
  [Help: ind.qocal_renew_expired_assets.htm], and a plain Connect `renew` of a ramped bundle with a one-time child,
  starting after the asset end, worked [Measured: 264, scratch, one org; date not recorded]
  ([bundle-children-lifecycle.md](../../ramped-quotes/references/bundle-children-lifecycle.md#runbook-group-ramped-bundle-with-a-one-time-or-evergreen-child)),
  so the restriction is not for every renewal.
- **Amendment dated before the asset start** is refused ("Specify an amendment date on or after the Lifecycle Start
  Date and before the Lifecycle End Date"); a backdated amendment inside the term splits the state periods at that
  date [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. A backdated amend after a future cancellation is
  refused ("already been canceled").
- **End-date amendment.** The amend API has no end-date input: edit the quote line's End Date, and the quote action
  must be `Type` Amend. Setting Subscription Term instead recalculated the End Date but left the line priced 0 and the
  order activated, extending the term for free [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **End-date amendment: limits and the MRR after it.** Not for ramp deals or usage-based products, and the new end can't be
  before the amendment's start. Help also makes it the last transaction before the asset expires, separate from other changes
  [Help: ind.qocal_amend_renew_end_date_important_considerations]. Extending a termed asset by a
  month left the state period's MRR too high (310.81 on a 270 asset), because the month's charge is spread over the whole
  remaining term. A one-month early renewal to the same end date cost the same and kept MRR at 270. With contract cotermination off, the asset
  ended after its contract [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. With it on, extend the contract first
  ([change-policy-mapping.md](change-policy-mapping.md)).
- **Start Date Adjustment** (`initiateAmendment` with `actionSubtype` `StartDateAdjustment` and `quantityChange` 0) moves an
  asset that hasn't started. Help allows it only while the original start is still ahead and the new date is after today, and never
  on rampable products [Help: ind.qocal_adjust_subscription_start_date_with_amendments]. A later and an earlier date both worked
  on a termed asset: start and end moved by the same amount, billing cancelled the old schedule at its start and added one from the new date
  with the same term total, and the schedule group kept its bill day and, on the later move, its old next billing date. No invoice was run [Measured: 2026-12-12, 264.15.2, ent-r0 harness
  build]. An amendment already scheduled on the asset blocks it [Platform behaviour, traced].
- **A price amendment through Place** needs the Quote record in the graph. A quantity-0 amendment with `UnitPrice`
  changed and pricing/configuration `Force` priced a credit at the old price and a charge at the new for the remainder
  of the term, and the asset got a new state period at the new MRR. With a volume schedule the band discount is applied
  to the entered price ([the measured case](prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment)). A discount-only amendment saved as Amend but did
  not reprice (both detail rows at the old price; state period and billing net to 0) although a new-sale control
  applied the discount; cause not traced [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **What a price amendment accepts.** Price amendments take Sales Price, Unit Price, Discount Amount, Discount Percent and
  custom fields; field amendments take Billing Frequency, Legal Entity, Uplift Percent and Uplift Policy. List price is on neither
  list, so amend the sales or unit price. Usage-based products can't take a new Sales Price or Unit Price
  [Help: ind.qocal_field_and_price_amend_important_considerations], and a ramp deal can't take a price-only amendment
  [Help: ind.qocal_considerations_ramp_deals]. The *Sales Price Amendments* setting must be on (off by default in existing orgs,
  on in new ones), and the pricing procedure needs a List Group, for lines whose pricing source is Last Transaction, that assigns the input
  unit price to the net unit price [Help: ind.qocal_set_up_price_amendments].
- **Billing schedules after a price-only amendment** change from the effective date, once its order is activated. On a
  yearly-priced term asset two schedules were added: quantity -1 at the old price and +1 at the new
  [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]. On monthly evergreen and term assets the old schedule got a cancellation
  date and a new one started at the new price [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]. Other billing
  frequencies weren't run, and neither run was invoiced. A later run was: a price raised from 1000 to 1030 from
  January, on a monthly evergreen asset, gave one posted invoice with December at 1000 and January at 1030
  [Measured: 2026-12-14, 264.15.3, ent-r1 harness build].
- **Don't stack price amendments out of date order.** On one monthly evergreen asset with a price change already booked for
  March, a second one dated January was accepted, ordered and activated. It replaced the March price on the asset, and the schedules then
  carried the price in force and the new one together from January to March. A quantity amendment dated before the booked change kept it. No
  invoice was run [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]. After any stacked price change read
  `SELECT Id, Category, Quantity, UnitPrice, BillingScheduleStartDate, BillingScheduleEndDate, CancellationDate FROM BillingSchedule WHERE BillingScheduleGroup.ReferenceEntityId = '<asset>'`
  and check that each period has one net price.

## Start time, end time and time zone

Quote and order lines have Start Time, End Time and Start End Time Zone fields; the asset state period stores the zone, and
later amend, renew and cancel lines reuse it. To use them, give field-level security on the three line fields and on the
state period's Start End Time Zone, add the columns to the line editor, and sync the context definition. Limits: every line in a
transaction, and every asset in one action, needs the same zone; proration uses the dates only; older assets stay in UTC
until they are reassetized or their state periods' zone is filled in [Help: ind.qocal_asset_lifecycle_date_time_precision].

## Raising prices on a schedule or by an index

For a fixed yearly uplift agreed at the sale, use a group ramp ([ramped-quotes](../../ramped-quotes/SKILL.md)). For an asset already sold, or an index,
no shipped job that raises prices mid-term was found on 264. The CPI uplift applies on renewal, to termed assets
([price revision and CPI](../../pricing-wiring/references/price-revision-cpi.md)). One Help page does describe automatic anniversary updates by CPI
[Help: ind.qocal_consumer_price_index_and_price_uplifts]; no such job was found [Open: take a termed asset with a CPI policy past its anniversary]. A scheduled Apex job built from the price amendment did it on a monthly
evergreen asset, through to the posted invoice (old price to the increase date, new price from it)
[Measured: 2026-12-14, 264.15.3, ent-r1 harness build]:

1. Select the assets due, and read the rate (for an index, the `IndexRate` row for the region and date).
2. Call `initiateAmendment` with `quantityChange` 0, dated on the increase. From Apex, pass `amendStartDate` as a string.
3. Set `UnitPrice` to the current price x (1 + rate) through Place with pricing and configuration `Force`. Configuration `Skip` saved
   the price but left the line No Change, and its order changed nothing.
4. Leave the quote as a draft for review, or run `createOrdersFromQuote` and activate the order in a later, delayed step: the orders
   appear asynchronously.

On a termed asset only the single price amendment is measured, not the job. Read
[Don't stack price amendments](#dates-and-start-rules) before running it on assets that already have a dated price change.

## Temporary price: two price amendments

The pattern was run on monthly evergreen and term assets [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]. Why this pattern, its limits and
the results: [commercial-patterns.md](../../product-catalog-modeling/references/commercial-patterns.md#temporary-price).

1. Amend now to the reduced price (a Price Amendment: delta 0, credit the old price and charge the new from the effective date). [Help: `ind.qocal_field_and_pricing_amendments`]
   Needs the Sales Price Amendments setting. [Help: same article] Estimated tax on quotes and orders was off in the measured run; with it on, a
   price-lowering amendment failed with `AmountNegative` on 264.7 ([ramped-quotes](../../ramped-quotes/references/verify-and-discover.md#status)).
2. Once activated, book a future-dated price amendment at the period end that restores the original price. [Help: `ind.qocal_future_dated_order_amendments`]
   Both sit on the asset's state periods, so billing follows each effective date. On a product with a volume schedule, read
   [how a price amendment is banded](prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment) first; this pattern wasn't measured with one.

If a later price amendment or an early renewal dated before the restore replaces it, book the restore again. Then read the schedules as
[Don't stack price amendments out of date order](#dates-and-start-rules) says.

## Repricing owned units at the band of the new total

An add-on prices only the added units; the units already owned keep their price. To move them to the volume band of the new total, activate
the add-on, then run a second amendment with `quantityChange` 0 and a changed `UnitPrice` under Force pricing. It credits each
earlier lot at its old net and charges the whole quantity at the band of the full quantity, from the effective date only
[Measured: 2026-12-13, 264.15.3, ent-r1 harness build]. The entered price must differ from the asset's, the band is applied on top of it, and one line can't
do both jobs: the numbers are in
[Price book and entry price on an amendment](prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment).

## Period boundary and billing day on amendments

- Amend lines copy `PeriodBoundary` and `PeriodBoundaryDay` from the initial-sale `AssetActionSource`; an Anniversary
  source becomes Day of Period with its start day.
- A different `PeriodBoundaryDay` typed on an amend line is accepted on quote and order but ignored by billing: the
  schedule joins the existing group, which keeps its `BillDayOfMonth`.
- Editing `BillDayOfMonth` on the schedule group is group-wide and moves the original and amend schedules together [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].

## Auto-activation on order creation

A platform-event-triggered flow on `QuoteToOrderCompletedEvent` that activates the order fired once
per order in both sync (`CreateSingleOrder`) and split (`CreateOrderByField`) modes. `CreateSingleOrder` creates no
`QuoteToOrderJob` tracker (split creates a parent tracker that references the quote, child trackers reference orders), so
key automation on the event, not a tracker lookup. A record-triggered flow on `AsyncOperationTracker` also fires. Activation
still needs the account's billing and shipping address and a bill-to contact; without them the order stays Draft with a
FAILED_ACTIVATION task [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. The flow ran as the user who called
the action [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. The event can report failure: activate only when
`HasErrors` is false and `OrderId` is set (null when the process failed)
[Dev guide: sforce_api_objects_quotetoordercompletedevent], and check the subscriber's running user in your own org rather than assuming it inherits the caller
[Open: event with `HasErrors` true; running user under a different publisher or async mode]. An order with no assetizable lines can end
Completed after a transient AssetizationFailed ([dro-plans](../../dro-plans/references/updates-and-runtime.md)).

## Guard flow for future-dated changes

To refuse an amendment, cancel or order dated before an existing future state period: one before-save flow on
`QuoteLineItem` and one on `OrderItem`, entered when `QuoteActionId` / `OrderActionId` is set, reading the source asset
from `QuoteAction.SourceAssetId` / `OrderAction.SourceAssetId`, that raises a custom validation error when a later state
period exists. Exclude ramp segments by filtering on `RampIdentifier` being null, or a mid-ramp change would match the
next ramp period. The flows refused quote and order output and `CreateSingleOrder`; a later-dated control passed. The
action ids were populated before save on every path tried [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. A guard that skips a line while the lookup is empty fails open: [change-policy-mapping.md](change-policy-mapping.md) records an amendment where create-only automation could not see `QuoteActionId`. Run the guard on create and update, and check that the lookup is visible before the write for each path it must block.

## True cancel versus amend to 0

Amending to end quantity 0 is not a cancel: the asset keeps a 0-quantity state period and its end date, the action is
"Change / Downsells", and the asset renews as a 0-quantity Renew line. Changing `QuoteAction.Type` to Cancel by record
update gave a true cancellation (the record update is measured; a flow doing it was not built) [Measured: 2026-12-15, 264.15.3, ent-r1
harness build].

## No revive; what rollback covers

- **A cancelled asset can't be brought back on 264.** Amend, renew and rollback were all refused on one
  [Measured: 2026-12-14, 264.15.3, ent-r1 harness build], and a future-dated evergreen
  cancellation refused amend, renew, cancel and rollback as soon as its order was activated [Measured: 2026-12-16, 264.15.4, ent-r1
  harness build]. One Help page names a *Revive Cancelled Asset* feature
  [Help: ind.qocal_asset_cancellation_example]; no such action was found. Sell the product again as a new asset. Before
  activation, discard the cancel quote or leave its order in Draft.
- **Rollback** (`initiateRollBackLastAction`) undoes the most recent amendment or renewal, only while it is future-dated and hasn't
  started. It excludes swaps [Help: ind.qocal_swap_upgrade_downgrade_important_considerations], initial sales, cancellations and transfers, ramps, usage products, anything through Dynamic
  Revenue Orchestrator, and assets created before Winter '26 [Help: ind.qocal_rollback_important_considerations]. Rolling back a
  future-dated amendment worked [Measured: 2026-12-14, 264.15.3, ent-r1 harness build], although
  another Help page says it can't [Help: ind.qocal_future_dated_order_amendments_important_considerations]. Help's page on backdated changes with Dynamic
  Revenue Orchestrator says rollback does work there
  [Help: ind.dro_considerations_for_backdated_changes_in_dynamic_revenue_orchestrator]; [Open: roll back an orchestrated amendment].
- **If a reversal is likely, amend to 0 instead of cancelling.** Before the change date, roll it back or add a counter-amendment
  on the same date; after it, amend back up. All three returned the full quantity. Check MRR afterwards: the 0 period kept the old
  MRR, and the restored period showed double after a counter-amendment or after amending back up; only the rollback left it right [Measured: 2026-12-14, 264.15.3, ent-r1 harness
  build].

## No asset pause: suspend billing instead

264 has no pause or resume action for an asset, and no asset action subtype for one [Dev guide: sforce_api_objects_assetaction]. Suspend billing on the account or the
schedule group instead ([billing-operations](../../billing-operations/references/invoicing.md#suspend-resume-and-catch-up)): the charges are
deferred, not waived, so credit them if the pause should be free, and the asset itself is not marked as paused. [Open: mark
the pause with a field amendment on a custom field mapped to the asset state period, and read the periods back.]

## Keeping a product out of renewals

No product setting that blocks renewal was found on 264. What worked is a checkbox on `Product2` and a validation rule on both `QuoteAction` and
`OrderAction`: `AND(ISPICKVAL(Type, "Renew"), SourceAsset.Product2.<Flag>__c)`. One flagged asset fails the
whole request, so leave flagged assets out of it; a copy of the repo's auto-renew flow dropped the flagged asset on its fault path and put the rest on a draft renewal order. The renewal
opportunity flow still counted the flagged asset, so filter it there too [Measured: 2026-12-13, 264.15.3, ent-r1 harness build].
[Open: a flagged bundle component; the rule would refuse its Renew action, and so the whole request.]

## Consolidating duplicate assets

264 has no action that merges two assets, and Asset Transfer moves quantity between accounts. Duplicates come from selling a
product again as a new sale, or from adding it from the catalog on an amendment instead of using Add Assets: each order line makes
its own asset. To consolidate assets A and B of one product on one account [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]:

1. Amend both in one `initiateAmendment` call with `quantityChange` 0.
2. In one Place request (Force, with the Quote record in the graph), set A's line to plus B's quantity and B's line to minus it.
3. If the terms differ, move A's `EndDate` to B's on the same line. That also charges A's existing units for the added months.
   Help says to keep an end-date change separate and last; the combination was accepted here, but a later amendment of A wasn't tried
   ([details](change-policy-mapping.md#changes-dated-at-or-after-the-term-end)).
4. Order and activate. After step 3, check A's MRR ([end-date amendment](#dates-and-start-rules)).

The units moved to A take A's price and terms, not B's. B is credited but not ended: it keeps a 0 state period and its own end date, comes back on renewal as a quantity-0 line, and its history stays
on it. Don't re-point asset action or state period rows to the surviving asset [inferred: unsupported]. Cancelling B instead ends it, but takes its own quote [inferred].

## One asset per unit

No product setting makes an order create one asset per unit: a quantity-3 line becomes one asset of quantity 3, and three
quantity-1 lines become three assets that amend and renew independently [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. To
split a line, use one Place request that sets it to 1 and adds the other quantity-1 lines; a line inserted by DML isn't priced. Three
quantity-1 lines of one bundle component gave three child assets too. `Asset.SerialNumber` can then be set per asset, and
cancelling one unit left the other assets and serials unchanged [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. Watch the limits:
1,000 lines per quote, 200 lines per bundle, root included, and 300 lines on an amend, renew or cancel quote made in the UI
[Help: ind.qocal_limits]. Quantity-1 lines can also miss a volume band that the whole quantity would reach [inferred].

## No Quote Actions list on the asset page

Asset doesn't support the Quote Action related list [Help: ind.qocal_limitations_for_using_quote_and_order_capture]. To show an
asset's open quotes, query `QuoteAction` by `SourceAssetId` and filter on `Quote.Status`, or put a Report Chart on the Asset page over a custom report type on Quote
Actions. Include the Source Asset **Id** column and filter the chart by it: the filter list offers only Id columns, so the
name column can't be used [Measured: 2026-12-14, 264.15.3, ent-r1 harness build].

## Attributes on amendment

An attribute changed on an amendment (Place PATCH with `AttributePicklistValueId`) activated into a split: the earlier
state period kept the old value and quantity, the later period took the new value and quantity, and the asset actions
were Initial Sale and Upsells [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].

## Renewal opportunity and uplift

The renewal opportunity creation flow carries the price revision uplift (the summary action applies it): a renewal line
priced above the control by the policy's uplift. With quote and order procedure plans active the action still returned
the full price, not zero. [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].

## Testing

- Apex run-as tests of the lifecycle invocables fail in pricing with `NotLoggedInException`, so they cannot tell a
  permission refusal from that error; test permission with real browser or API sessions as the user
  [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
