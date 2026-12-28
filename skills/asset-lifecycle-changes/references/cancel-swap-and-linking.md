# Asset Lifecycle Changes — Cancellation, evergreen credits, swaps, linking

> Sub-file of `skills/asset-lifecycle-changes/SKILL.md`. Read it before promising a cancellation or swap
> number, or when a flow must link a renewal or amendment to an Opportunity, an open quote or a contract.

All [Measured: 2026-11-26, 264, fresh `ent-sb0` harness build] unless tagged otherwise. Dollar values are illustrative
(a 3,240 per year Term Defined product, quantity 2, term 2025-07-01 to 2028-06-30; an Evergreen product at 2,000
per month, swapped to one at 1,000 per month).

## Term Defined cancellation: the credit counts periods from the asset start

`initiateCancellation` on a Term Defined top-level asset, dated 2026-11-16, credited **-10,510.03**: periods
anchored on the **asset start**: 227/365 of the current period (2026-11-16 to 2027-06-30) plus the next whole year, not calendar years from 1 January (a
calendar-year count gave -10,518.95, which is wrong for a non-1-January start). The quote had one detail row at -2 x
3,240 for 2026-11-16 to 2028-06-30 and a null parent `UnitPrice`/`NetUnitPrice`; the billing schedule totalled
-10,510.03; the asset state period ended 2026-11-15. A +1 amendment on the same asset used the same anchor (5,255.01).
This settles the "Term Defined cancellation" item in [verification.md](verification.md) → Open.

## What a cancelled group still bills

After a cancellation, billing doesn't stop at the cancellation date, and it doesn't write a line every cycle either.
**One run whose target date reaches the original schedule's `BilledThroughPeriod` bills the whole remaining term** of the original and the
cancellation schedule. Once the invoice is posted, both read `CompletelyBilled`
[Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build], on 100-a-month Term Defined assets billed monthly in advance:

| Cancellation date | Lines in that run |
|---|---|
| Inside a period already billed (15 December) | The credit for the rest of that period (-54.84), and one zero line for the remaining term |
| On the next billing date | One zero line for the remaining term |
| Inside a period not yet billed (15 January) | Two lines, +900 for the remaining term and -854.84 from the cancellation date; the net of 45.16 is the charge for 1 to 14 January |

- The zero line has quantity 0, `HasMultipleItems` true and no `BillingScheduleId`; its two `BillingPeriodItem` rows, equal and
  opposite (+900 and -900 in the first case), name the schedules.
- **To put these lines on their own invoice**, call the Invoice Creation API for both schedule ids with `action` `Posted` and the target date equal to the
  original schedule's `BilledThroughPeriod`. For a cancellation inside a billed period the lines were the same, and a
  later run left both schedules out. The unbilled-period case was billed only by a scheduled run.
- A run with an earlier target date can credit only the periods it reaches: see the Cancel row in
  [backdated-asset-lifecycle.md](../../rlm-business-apis/references/backdated-asset-lifecycle.md).
- Other billing frequencies weren't run. Milestone plans differ: date-based items on or after the cancellation date are canceled
  [Help: ind.billing_milestone_amended_renewed_canceled_assets].

## Evergreen: the quote credit is not the invoice credit

| Change (Evergreen, 2,000 per month) | Quote | Invoice |
|---|---|---|
| Reduce 3 to 2 | -2,000 (one period) | **-1,000.00**, the month prorated by day (11-16 to 11-30) |
| Swap to a 1,000 per month product (outgoing 2,000 per month) | -2,000 / +1,000 | nets **0.00**: the outgoing line is credited by day, the incoming line bills a full month in advance from the swap date |

A Term Defined add or cancel invoiced by day too (135.00 for 11-16 to 11-30 on the +1). So **state the quote credit
and the invoice credit separately** in any plan; billing detail: `rlm-business-apis` → `backdated-asset-lifecycle.md`.

## Swaps

- A swap acts as an add plus a negative amendment [Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`]; values
  co-term by day (a separate asset from the cancel example: quantity 1, 3,240 per year Term Defined, swapped to a
  45 per year product dated 2026-12-01 with 360 of 365 days of its term year left, so its period ended 2027-11-25;
  priced -3,195.62 / +44.38, which is each price x 360/365).
- **A swap of a bundle component asset is refused:** "We couldn't process the swap request because the asset is a
  bundle child. Provide the bundle's parent-level asset." Swap the top-level asset.
- **Swap lines share a replacement group.** A swap through `assets/actions/swap` (Quote output) gave a swap-out line
  (Amend, negative, source asset) and a swap-in line (Add), both dated the swap date, co-termed, and carrying the same
  `ReplacementGroupId`; the order items carried a shared one too. After activation the old asset had a "Change / Swaps"
  action and a state period at 0 from the swap date, and the new asset a "Generate / Swaps" action. The control
  amendment got "Upsells", no replacement group [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **A swap group can hold several assets each way.** Two for one, one for two and three for three were each quoted, ordered
  and activated through the API, with one replacement group per swap group. The group is the only link: no `AssetRelationship` rows were written, so use
  one group per business pairing [Measured: 2026-12-11, 264.15.2, ent-r0 harness build]. The same swap from the
  Managed Assets viewer was not run.
- **Pairing the old and new asset in a report.** Go from `AssetAction` (`CategoryEnum` `Swaps`, `Subtype` `SwapIn` or `SwapOut`) to
  `AssetActionSource` to the order line, and match on `OrderItem.ReplacementGroupId`. The SwapOut source is an `OrderItemDetail`, so take
  its `OrderItem`. The field is readable on `OrderItem` from API 66.0 and has no relationship name there, so select the id, not the group's name
  [Measured: 2026-12-11, 264.15.2, ent-r0 harness build]. [Open: pair the two assets of a transfer.]
- **Nothing limits which product can be swapped in.** A swap to an unrelated product was accepted, ordered and activated through the
  API. To restrict it, copy the flow for managing assets, check the old and new products against your own table (a custom metadata type, for example)
  between the product picker and the swap step, and name the copy in Revenue Settings. In the UI a disallowed Swap and a
  disallowed Upgrade then stopped with no quote, and an allowed Swap went through; Downgrade wasn't tried. A swap sent straight to the API skips the flow, so check
  the saved quote as well, by `ReplacementGroupId` and `QuoteAction.Subtype` [Measured: 2026-12-14, 264.15.3, ent-r1 harness build].
  [Open: does the product picker honor a constraint rule or a qualification procedure?]
- **Replacing a ramped asset.** A swap of one is refused ("You can't swap assets that are part of a group ramp deal."). Instead cancel the ramped asset
  from the change date and add the replacement in a new group ramp schedule on the same quote (*Multiple Ramp Schedules* on), then Force reprice. That
  ordered and activated, but there is no swap link and the segment terms are entered again. Amending to 0 is weaker: it changed only the current
  segment, and zeroing every segment left a live asset at 0 to its original end [Measured: 2026-12-14, 264.15.3, ent-r1 harness build;
  schedule built by API]. Cancel can fail on an API-built ramped bundle with a one-time child
  ([limitation](../../ramped-quotes/references/bundle-children-lifecycle.md#amend-and-cancel-limitation)). A ramp deal anywhere on the request also blocks the swap of a plain asset [Platform behaviour, traced].
- **On a whole-bundle swap, the Quantity Scale Method decides which children go.** Constant and Proportional children went to 0. Children with a blank
  method stayed No Change and their assets stayed active, and amending the root to 0 left them the same way. Cancelling the root ended every child. For new sales, set the
  method to Constant or Proportional; it is stored on the sold bundle, so existing assets keep what they were sold with, and a headless Place with
  configuration `Skip` doesn't copy it from the catalog (send `QuoteLineRelationship.AssociatedQuantScaleMethod`). The cost: a Constant child's quantity is fixed, and a
  Proportional child's can't be edited on amend, renew or cancel, so leave the method blank on a child that must change on its own
  [Help: ind.product_catalog_product_relationships], and on every component a CML rule sizes
  ([why](../../constraint-models/references/quantities-from-attributes.md#cardinality-vs-reading-quantity)). Only Proportional allows a partial transfer. A component row
  inserted by API stores the method only when its quantity isn't editable
  ([bundles](../../product-catalog-modeling/references/bundles-and-cardinality.md)). For assets already sold, set each blank child to its full negative quantity on the swap quote before ordering
  [Measured: 2026-12-14, 264.15.3, ent-r1 harness build; by API]. [Open: type a negative root quantity in the line editor on a bundle with a blank,
  a Constant and a Proportional child.] [Open: read the `QuoteAction` Type and Subtype on the incoming bundle's children.]
- **Same-product selling-model swap works** (no same-product refusal): swap the asset to the same product's entry on
  another selling model, setting the swap-in line `EndDate` and `BillingTreatmentId` (and `BillingFrequency`) on the
  request. Values matched day-prorated expectations; the new asset carries the new selling model and the old asset
  ends at quantity 0 on the swap date. A swap dated on the asset's last day books a one-day credit and a full new
  term as a Swaps amendment, not a renewal. Renewing the swapped-in asset prices off its own price. The new asset can
  appear after a lag: a manual `createOrUpdateAssetFromOrder` was refused ("another request ... is in progress") and
  the asset then appeared without a retry [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Usage-based assets cannot be swapped** ("You can't swap usage-based assets."), so a rule that needs a usage product
  cannot be exercised through a swap.
- **Constraints on a bundle-less swap quote are silent.** A rule "product A requires product B" did not message: it
  added the required line (B at its price, `configure` success, no message, no error log). The added line was dated
  today, not the swap date, and carried no `QuoteAction`; ordered and activated it became a new asset from today. Read
  every line's date and action after a swap with rules on.

## Cancelling a bundle root

A future-dated root cancel (quote only) credited each Term Defined child by day (12,000 x 165/365 = -5,424.66), the
One-Time child in full (-62,500) and the root 0. Default children had one-year terms under a three-year root, so read
each child's term rather than the root's.

## Attribute reset on amendment: not reproduced

On a current build the amendment line **inherits** `RLM_ConstraintEngineNodeStatus__c` from the asset, so a rules-on
quantity edit kept the attribute (Gov). Blanking the field on a new amendment line and repeating the edit reset it to
the default (Flex). So the reset follows a **missing node status**, which the repo's rule and trigger prevent
on quote output ([amendments-and-attributes.md](amendments-and-attributes.md), Quick Rule 2). Repeated on 2026-12-27 on two products with the
same result, through activation; an amendment with order output resets where the `OrderItem` trigger is missing
([Order output and saved answers](amendments-and-attributes.md#order-output-and-saved-answers)).
Also measured in the UI:
- **Restore:** on an amendment line reset to Flex, line editor, row action Configure: the configurator opens at Flex,
  the Summary marks "Type Gov to Flex" against the asset, and selecting Gov clears the marker; Save & Exit wrote Gov.
- **UI amend path:** Account, Managed Assets, Amend, Submit, inline quantity 0 to 1: the line kept Gov, with node
  status `User`. Headless restore: a Place PATCH of the `QuoteLineItemAttribute` with Force and rules on.
- **Test-data trap:** an asset created with "today" as the UTC date shows a Lifecycle Start the previous evening in a
  Pacific org, and Amend's default date is then refused ("Specify an amendment date on or after the Lifecycle Start
  Date"). Derive "today" in the org's time zone in headless scripts.

## Reprice after activation also zeroes a cancellation

Repricing an activated cancellation quote (pricing `Force`, configuration `Skip`) set the line and quote total to 0
(detail quantity 0); the amend-add and Evergreen-reduce quotes did not change; order and asset were unchanged.
Read quote values before activation for cancellations as well as renewals.

## Linking a renewal or amendment

[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]
- **Opportunity:** Generate Renewal Quote run on a template forecast record links the quote to that Opportunity and
  creates no new one (a run without the id gave an unlinked quote). `initiateAmendment` with `amendOpportunityId`
  returns a linked, priced quote in the same call. Sync drops `OpportunityLineItem.AssetId` on renewal forecast records.
- **Add to an open quote:** `initiateAmendment` accepts `amendRecordId` as an **input** (the dev guide lists it as
  output only) and then adds the selected assets to that quote, so a flow can do it with no Apex. The server refuses duplicates.
- **Renewal stacking:** a second renewal of an asset that already has one was refused live with "already renewed" in this
  run, though Help allows it for termed assets. On a later build it was accepted: with no dates passed the second renewal took the
  next period. With a start date passed that the first renewal already covered, it gave a second line for the same period,
  and that order activated, so two assets carried two renewals for one period [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. A release
  control gates stacking; whether that explains the difference wasn't established, so test the target org. Don't rely on the refusal: leave already renewed assets out of the request.
- **Renewal quantity:** editing a renewal line's quantity through Place (Skip, then Force) reprices at the prior net,
  with one positive detail row and no negative row. A flow that needs this pairs an apply-renewal-quantity invocable
  with an async after-commit flow on `CalculationStatus`.
- **Contract scope:** the contract viewer is scoped per contract; Amend from it sets `ContractId`; Add Assets is then
  contract-scoped. Asset-contract relationships are created automatically only for an order linked to an active
  contract with an `AppUsageAssignment`; on a contract-linked order, activation needs addresses and an active contract (an order with no contract, with billing and shipping addresses and a bill-to contact set, activated and made assets [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]).
- **Partial transfer of a bundle** needs every component on Proportional quantity scale; Constant or null components are
  refused with "Transfer the entire quantity of the bundle".

## Opt-in actions for renewal quantity and linking

A renewal proposes the asset's own quantity, and the standard Amend creates its own quote
with no choice of opportunity. The repo's opt-in `asset_lifecycle_actions` flag (needs `quantumbit` and `utils`) ships both as actions
([unpackaged/post_asset_lifecycle_actions/README.md](../../../unpackaged/post_asset_lifecycle_actions/README.md)):
a Renewal Quantity on the asset that is applied to the renewal quote's Renew lines once it is priced
(it stays on the asset until cleared, so it applies again at the next renewal),
Amend Assets on an opportunity (Initiate Amendment with `amendOpportunityId`), and Add Filtered Assets on
a quote (Initiate Amendment with `amendRecordId`, listing only assets that can still be amended)
[Measured: 2026-11-30, 264, ent-sb0 scratch build]. Amend Assets and Add Filtered Assets ask for a confirmation
when the start date is in the past [Measured: 2026-12-27, 264, scratch]. On a build without the flag, use the same
actions the flows call; they don't ask before a past date, and
[refuse one for usage-based products](../../rlm-business-apis/references/backdated-asset-lifecycle.md).

The same flag puts Amend, Renew and Cancel quick actions on the Asset page of a root asset (none on a component), each with an
optional opportunity. A past date, and a renewal that starts inside the current term, ask for a confirmation before the quote is
made [Measured: 2026-12-27, 264, scratch org]. The results per case are in the bundle README.

### Example: renew fewer seats, amend on an open deal

**"The customer will renew fewer seats than they have; quote the amendment on the deal we already opened."**
A renewal proposes the asset's own quantity, and the standard Amend creates its own quote with no choice of
opportunity. The repo's opt-in `asset_lifecycle_actions` flag (needs `quantumbit`, `utils`) ships actions for both: a Renewal Quantity on the asset (it
applies again at the next renewal until cleared), Amend Assets on an opportunity, and Add Filtered Assets on a quote
[Measured: 2026-11-30, 264, ent-sb0 scratch build] (what each does, and builds without the flag: above).

## A renewal keeps its selling model

A renewal stays on the asset's price book entry and selling model, and the request has no input to change them [Platform behaviour, traced]. To move a termed asset to
evergreen [Measured: 2026-12-13, 264.15.3, ent-r1 harness build]:

- **Before it ends:** swap it to the same product's evergreen entry, with no end date on the new line.
- **After it ends:** sell the evergreen entry new from the day after the end date, on its own quote or on the renewal quote after
  deleting the termed line.

Each way makes a new asset. After expiry nothing links it to the old one, and a start date in the past also backdates its billing schedule
[Measured: 2026-12-13, 264.15.3, ent-r1 harness build] [Open: run the catch-up invoices]. A ramped asset can't be swapped, so cancel or let it end and sell the evergreen entry new.

## Finding assets that are already renewed

The managed assets list on the Account page doesn't say that an asset already has a renewal, whether ordered or still on a draft quote
([what a person sees, and two queries for one asset](../../troubleshooting/references/feature-and-transaction-errors.md#the-managed-assets-list-renews-an-asset-a-second-time-without-a-remark)).

The stacking limits are under [Linking a renewal or amendment](#linking-a-renewal-or-amendment): a second renewal can be accepted, even for a
period already renewed, so build the list yourself. Query `AssetAction` rows with `CategoryEnum` `Renewals`, leave out any that another action
names in `RolledBackAssetActionId`, and leave out renewals that have already started (`AssetActionSource.StartDate` not after today), or an asset renewed last
year is never renewed again. Pass `initiateRenewal` only the assets with none left. The selector was run on accounts with renewed and
rolled-back assets, all future-dated, without the date condition [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. Help allows stacking for termed assets and regular bundles of them, not for ramped,
usage-based or derived-price assets [Help: release-notes.rn_transaction_management_renewal_stacking_of_termed_assets].

## Asset transfer

`initiateTransfer` doesn't move the asset. It reduces the source (action Amend, subtype TransferFrom) and creates a new asset on the target
account (Add, TransferTo), for the full quantity or part of it (a partial bundle transfer has its own limit, [above](#linking-a-renewal-or-amendment)). Create Order on the source quote alone made both orders. Activate the
source order first: the target first is refused ("Activate the source order before the target order"). The source's state period kept its
old MRR at the lower quantity, so check MRR reports after a transfer [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].

Before the first transfer, turn on *Advanced Order Creation From Quote* and name an active Create Orders From Quote flow in Revenue Settings. Until both orders are
assetized, other amend, renew and cancel actions on the assets are blocked [Help: ind.qocal_transfer_assets_to_new_account].

Limits: 50 lines per transaction; no ramped, usage-based or expired assets; no change of price book, bundle configuration or attributes; and a quantity changed on one
quote or order must be changed by hand on the other [Help: ind.qocal_asset_transfer_important_considerations].

## Managed Asset Viewer filters

In the Managed Asset Viewer (not the line editor), the column filter row and sorting appear only
for users with core CPQ access [Platform behaviour, traced]. A standard Revenue Cloud admin saw
neither on standard columns of the Account-page viewer
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build], so a custom column would not
filter either [inferred]. [Open: give a test user each Revenue Cloud license in
turn and check the Account viewer for a filter row]. A custom column added to the viewer's display fields did not
get sort or filter either: the header menu offered only "Freeze up to This Column", on standard columns too
[Measured: 2026-12-16, 264.15.x, ent-r1 harness build]. A custom lookup column on Asset is written `Asset.<Lookup>__r.Name[Asset]`; the plain `__c` form is
refused at deploy [Measured: 2026-12-16, 264.15.x, ent-r1 harness build]. The viewer's select-all covers only loaded rows (pages of 10); for a bulk change call the
lifecycle invocable once with every asset id rather than ticking rows [Help: `ind.qocal_view_and_manage_assets`].

## One renewal opportunity per account and end date

[Measured: 2026-11-28, 264, scratch org built from main]
- **What creates it:** `RLM_CreateUpdateRenewalOpportunities`, a flow triggered by the order-to-asset platform event
  (`CreateAssetOrderEvent`, last batch only), so it runs after activation, not in the activation transaction. Its
  only record reads were the order and the account, so it never looked for a renewal Opportunity an earlier order had
  made: each activation built its own, and two orders on one account with one end date gave two Opportunities with
  the same name and close date, one product line each. The sequence of activations, about 1 s or minutes apart, did
  not matter; it was a missing lookup, not a race.
- **Fix:** the flow reads the account's open renewal Opportunities (same type, contract, currency, name prefix),
  matches by price book and close date, adds the new lines to the oldest match, and creates an Opportunity
  only when none matches. Three orders on one account and end date gave one Opportunity with three lines; an order
  with a later end date got its own.
- **Starting from the stock template instead:** the repo flow is a customized copy of Help's *Create and Update Renewal Opportunities* template.
  Change the template before you activate it. The stock version sets both `UnitPrice` and `TotalPrice` on the opportunity product [Platform behaviour, traced], and an
  insert with both was refused [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. On a multicurrency org, add the currency
  assignment; for a contract-linked order, fill in the contract's Renewal Term and Renewal Term Unit before activation
  [Help: ind.qocal_flow_templates_automate_renewal_opportunity_creation_and_asset_renewal].
- **Matching rule** [Inferred from the flow, not measured with a closed or renamed Opportunity]: price book and close
  date, among the account's open Opportunities with the order's contract and currency and the renewal name prefix.
  The same rule decides whether to create and which Opportunity a line joins, so one renamed but still starting with
  `<Account> - Renewal - ` still matches, while renaming it otherwise, or renaming the account, makes the next
  activation create a new one; a closed one is never reused. When several match, the oldest takes every line. Orders with no contract matched an
  Opportunity with none [Measured].
- **Bulk activation** [Inferred from the flow, which has no locking]: orders delivered in the same platform-event
  batch can still each create an Opportunity.
- **Test-data traps:** an order placed with the Place Sales Transaction graph needs an `AppUsageAssignment`, shipping
  and billing addresses and a bill-to contact before activation; an order created by plain sObject inserts has no
  order action and creates no assets, so the flow never runs. A contract set directly on an order is not a substitute
  for one made from a quote: that order made assets and no renewal Opportunity, before and after the fix, so the
  contract-matching condition was not exercised live.
- **Checking a rerun:** `Verify Renewal Opportunity Includes Product` now requires the Opportunity line, not the
  Opportunity, to be newer than the order's activation, because a rerun on the same account reuses an earlier
  Opportunity.

A swap group uses `ReplacementGroupId` (QuoteLineItem, OrderItem), a group lookup that the 264 schema marks neither
createable nor updateable; measured under [Swaps](#swaps), and see
[amendments-and-attributes.md](amendments-and-attributes.md) → Swap shape. The viewer's buttons, flow and
permission gate are in the same file → Managed Asset Viewer: what an admin can change.

## Desk-researched, not measured here

[Open: each needs a live check before it is stated as fact]
- A renewal line's quantity is editable in standard Revenue Cloud (blocked only in Communications promotions orgs
  unless an edit-on-amend setting is on); the renew API takes no quantity.
- An inactive price book entry blocks cancel, amend and renew line inserts; a qualification rule is the end-of-sale lever
  in Browse Catalogs and Quick Add only, because a Place call still saves the product
  ([`discovery-and-clone.md`](../../product-catalog-modeling/references/discovery-and-clone.md)).
- Removing a one-time line on a renewal counts as a cancellation with full credit.
- An asset-contract relationship must start on or after the contract start. (Measured: asset and state period
  starts come from the order item start, not the activation date. Lines starting 2026-11-11 on an order activated a month
  later gave both that start. The relationship got it too, but so did the contract, so which of the two it follows
  wasn't separated [Measured: 2026-12-11, 264.15.2, ent-r0 harness build].)
- Usage grants on amendment (null versus stamped value comparison), temporary now-plus-future price patterns, and
  promotion commitment periods: wave 2 (usage and billing lines), not covered here.
