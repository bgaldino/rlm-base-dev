# Asset Lifecycle Changes — Recipes from live rounds

Recipes and limits measured on harness-built 264 orgs. Each is a mechanism; substitute your own products, flows and
dates. Tags: `[Measured: <date>, <release>, <org shape>]`.

## Dates and start rules

- **Invocable date format.** `initiateAmendment` takes `amendStartDate` as `yyyy-MM-dd'T'HH:mm:ss`; a plain date is
  refused with `INVALID_DATE_FORMAT` [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Lifecycle invocables
  need the same format.
- **A renewal with a new ramp schedule must start inside the asset lifecycle.** `initiateRenewal` with
  `rampOptionsDetails` and a start after the asset end is refused ("Select a renewal start date between the asset's
  lifecycle start and end date") [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Ramp options on renew are supported only for an early
  renewal (a known platform limitation); a plain renewal of an expired asset is documented
  [Help: ind.qocal_renew_expired_assets.htm], and a plain Connect `renew` of a ramped bundle with a one-time child,
  starting after the asset end, worked [Measured: 264, scratch, one org; date not recorded]
  ([bundle-children-lifecycle.md](../ramped-quotes/bundle-children-lifecycle.md#runbook-group-ramped-bundle-with-a-one-time-or-evergreen-child)),
  so the restriction is not for every renewal.
- **Amendment dated before the asset start** is refused ("Specify an amendment date on or after the Lifecycle Start
  Date and before the Lifecycle End Date"); a backdated amendment inside the term splits the state periods at that
  date [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. A backdated amend after a future cancellation is
  refused ("already been canceled").
- **End-date amendment.** The amend API has no end-date input: edit the quote line's End Date, and the quote action
  must be `Type` Amend. Setting Subscription Term instead recalculated the End Date but left the line priced 0 and the
  order activated, extending the term for free [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **A price amendment through Place** needs the Quote record in the graph. A quantity-0 amendment with `UnitPrice`
  changed and pricing/configuration `Force` priced a credit at the old price and a charge at the new for the remainder
  of the term, and the asset got a new state period at the new MRR. With a volume schedule the band discount is applied
  to the entered price ([the measured case](prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment)). A discount-only amendment saved as Amend but did
  not reprice (both detail rows at the old price; state period and billing net to 0) although a new-sale control
  applied the discount; cause not traced [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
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
Completed after a transient AssetizationFailed ([dro-plans](../dro-plans/updates-and-runtime.md)).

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
- A per-unit lifecycle needs one order line per unit: a quantity-3 line becomes one asset of quantity 3, three
  quantity-1 lines become three assets that amend and renew independently [Measured: 2026-12-15, 264.15.3, ent-r1
  harness build].
