# Verifying a Change End to End

Read this when testing an amendment, swap, cancellation or renewal. Parent:
[asset-lifecycle-changes](../SKILL.md).

## What the dated runs were done on

The 2026-11-05 runs were on QuantumBit builds. The 2026-11-11 runs were on fresh 264 `ent-sb0` scratch orgs, on a bundle
sized by CML root answers, priced by a procedure cloned from the shipped default with overlays, with configuration rules
on ([Measured results, 2026-11-11](#measured-results-fresh-264-ent-sb0-scratch-orgs-2026-11-11)). The 2026-11-17 runs replayed a dated
sequence of amendments and a renewal on one bundle contract, on a fresh 264 `ent-sb0` scratch org with the repo's
node-status rule and trigger ([Measured results, 2026-11-17](#measured-results-fresh-264-ent-sb0-scratch-org-2026-11-17)).

## The test

Compare money, `Mrr` included, to within half a unit of the currency's precision per line, since prices and the monthly
division round.

For each change, record the state after every step:

1. **Initiate** with the change's invocable action:
   `POST /services/data/v68.0/actions/standard/<action>` with `{"inputs":[{...}]}`, where
   the action is `initiateAmendment`, `initiateCancellation` or `initiateRenewal`. Use
   output type `Quote` to inspect before committing. The inputs are in
   `rlm-business-apis` → `backdated-asset-lifecycle.md` → API path. The 2026-11-11 runs
   amended through Connect instead (`POST /connect/revenue-management/assets/actions/amend`
   on the top-level asset, `quantityChange` 0, Quote output), then made the change with a
   Place request. Both routes made usable amendment quotes; the new quote's Id comes back
   as `amendmentRecordId` from the Connect amend and as `amendRecordId` from the invocable
   (`renewRecordId` from `initiateRenewal`) [Measured: 2026-11-17, 264, fresh `ent-sb0`
   scratch org].
2. **Make the change and read the quote.** Edit an amendment line or answer through Place
   with `configurationMethod: Force` (and `configurationPref.configurationOptions.executeConfigurationRules: true` for rules on), as in
   the measured runs. On a No Change line, `Skip` refused a non-zero quantity ("Specify 0 in
   Quantity...") and `Force` accepted it, turning the line's `QuoteAction.Type` to Amend, even
   at quantity 0 [Measured: 2026-11-12, 264, scratch; one standalone asset, single-line quotes,
   System pricing]. On an incomplete test bundle `Skip` plus a `QuoteAction` edit was ordered while `Force` was refused by a validation log ([Quick Rule 7](amendments-and-attributes.md#rule-7-constraints-apply-to-amendments-too)), so check rules and bundle validation separately when you use `Skip`. On a bundle amendment quote `Force` on one component also turned other lines to Amend (the root each time, the other component in one of two runs) [Measured: 2026-11-12, 264, scratch, one org]; `Skip` plus a `QuoteAction` Amend edit turned only the edited line; read every line's `QuoteAction.Type` back ([Quick Rule 7](amendments-and-attributes.md#rule-7-constraints-apply-to-amendments-too)). Then read:
    - each line's `Quantity`, `UnitPrice` and `TotalPrice`. On an amendment quote
      `Quantity` is the delta, and `StartQuantity` and `EndQuantity` the totals before and
      after. A line's source asset is on `QuoteAction.SourceAssetId`; `QuoteLineItem` has
      no `AssetId`. An amendment quote has no contract or related-quote link (called without `amendContractId`; see [amend-contract-assets.md](amend-contract-assets.md)), and its lines
      reach the asset only through the quote action (change-policy-mapping.md → Questions to
      settle in the plan);
    - its `QuoteLineDetail` rows (dated by `EffectiveFrom` and `EffectiveTo`);
    - `QuoteLineItemAttribute` for configured products. Find the root line by `QuoteId`
      first, then read its attribute rows by `QuoteLineItemId`. A query filtering
      `QuoteLineItem.QuoteId` together with `QuoteLineItem.Product2.*` returned rows from
      dozens of other quotes: the quote condition was dropped. `QuoteId` with an
      `AttributeDefinition.*` condition, or a `QuoteLineItemId IN (SELECT Id FROM
      QuoteLineItem WHERE QuoteId = ...)` semi-join, returned only the quote's rows
      [Measured: 2026-11-17, 264, scratch, two orgs]. `AssetStatePeriodAttribute` has the same trap: a filter on
      `AssetStatePeriod.Asset.Account.Name` together with `AssetStatePeriod.Quantity` returned other accounts' rows, so filter
      by `AssetStatePeriodId` [Measured: 2026-12-27, 264, scratch, one org]. An answer PATCH aimed at another
      quote's row failed with "Delta count 0 does not match with input size 1": the request
      held no change for its own quote, and nothing was written;
    - the header `Subtotal`, `Discount` and `TotalPrice`.
3. **Reprice before the order is activated** and read again: nothing should move. Pricing of
   a renewal, amendment or cancellation line reads the source asset's current state, and
   activating the order changes that state, so a reprice afterwards can return different
   prices (line and quote totals of 0 on a measured renewal, each lot a -lot/+lot pair; order
   and assets unchanged [Measured: 2026-11-12, 264, scratch, one org]). After
   activation, start a new lifecycle quote from the updated asset. Treat this as holding
   for a renewal or cancellation, and, until measured, for other amendment shapes and ramped quotes. An activated
   cancellation also went to 0, while an amend-add and an Evergreen-reduce amendment quote did not change
   [Measured: 2026-11-26, 264, ent-sb0 harness build]. A Force reprice touches every line [Platform behaviour, traced], so it
   shows the effect most `[inferred]`. Use Reprice All or a Place request with Force pricing; a
   System request with a line record may not reprice every line where Delta Pricing applies
   ([Delta pricing](../../pricing-debug/references/runtime-and-observability.md#delta-pricing)).
   A graph-style Place request that patches only the quote header isn't priced under System
   pricing: it is priced only when it carries at least one quote or order line (or line
   attribute) record, so a header-only PATCH leaves the lines untouched and "nothing moved"
   proves nothing. A request that carries a context id is priced whenever the transaction
   has lines (not measured; whether Delta Pricing applies to that path, and which lines it then
   moves, is not traced). Force
   always passes the request test [Platform behaviour, traced].
4. **Create the order** (`createOrdersFromQuote`), reprice it, and read `OrderItem`,
   `OrderItemDetail` and `OrderItemAttribute`. Read the order's `EffectiveDate` back: it is
   set to the earlier of the day the order is created and the earliest line start date on
   the quote, and nothing in the call sets it. A quote that starts in the future therefore
   gives an order dated today, and a past start gives an order dated at the earliest start.
   For a dated replay set the line start dates (in the past to backdate) before creating
   the order [Measured: 2026-11-12, 264, a start date after the run date gave an order dated the run
   date] [Platform behaviour, traced]. Lines with no start date are ignored. Writing the order's own `EffectiveDate` to a future date on the Draft order before activation was accepted, and the order activated with schedules starting on each line's start date [Measured: 2026-11-12, 264, scratch, one org]; whether billing differs without that write wasn't tested. This is the standard advanced quote-to-order path only; industry processors and time-zone conversion weren't checked (`quote-negotiation-rounds` has the order-creation detail). Whether each
   order of a split gets its own minimum, and where the order item's service date comes
   from on amendment lines, wasn't established: read each created order back [Platform
   behaviour, traced in part].
5. **Activate the order.** Fill its bill-to contact and addresses first: backdated-change
   orders were refused without them [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`
   → Activating the order]. Amendment and renewal quotes had `AccountId` null and `QuoteAccountId` set
   [Measured: 2026-11-11 (amendment) and 2026-11-12 (amendment and renewal), 264,
   scratch org]. They carry the account in `QuoteAccountId` when the org allows quotes without an
   opportunity [Platform behaviour, traced]; this repo's scratch org definitions enable it
   [Repo: `config/project-scratch-def.json`]. With that setting off, they get an opportunity
   and `AccountId` comes from it [Platform behaviour, traced; not measured], so a lookup that
   must work on both kinds of org reads `QuoteAccountId` and falls back to `AccountId`.
   Cancellation quotes weren't measured; the same code path builds them
   [Platform behaviour, traced].
6. **Read the asset:**
    - `AssetStatePeriod` (`StartDate`, `EndDate`, `Quantity`, `Mrr`). Its `Amount` is 0 on every period the
      platform makes [Measured: 2026-12-27, 264, default scratch build]: Revenue Management doesn't set it [Dev guide:
      sforce_api_objects_assetstateperiod]. The value sold or credited is the action's `Amount`, below;
    - `Asset.CurrentQuantity`: the quantity of the period that covers today. It changed together with that period in seven
      reductions effective the same day (standalone Evergreen and Term Annual, and an Evergreen bundle component; both
      amended on the asset's start date and two months in), and two reductions dated a month ahead left it unchanged,
      as they should until that date [Measured: 2026-12-27, 264, default scratch build]. One earlier run
      still read the old quantity on an Evergreen component after activation [Measured: 2026-11-12, 264, scratch, one org];
      it was not reproduced. If the two disagree, read both again, and take the period covering the date;
    - `Mrr` after a Term Defined reduction: check how the credit was priced. On assets of one lot (never amended up), priced as one negative row, the new
      period and the asset kept the old `Mrr` and the action's `MrrChange` was 0 (five reductions, two products: 5 units at 187.50 a month
      still read 187.50 at 3, then at 2). Priced as a cancel and a recharge (rows of -5 and +3), `Mrr` was right
      (6,250 to 3,750). Evergreen reductions were right both on a standalone asset and on a bundle component. [Measured: 2026-12-27, 264, default scratch build]
      Work out the MRR of such a lot as quantity x net unit price / months in the pricing term (3 x 450 / 12 = 112.50);
    - `AssetStatePeriodAttribute`: configured answers, one row per attribute per state period (measured on a root); there is no
      `AssetAttribute` object, and number answers read back as `40.0`, so compare as numbers
      [Measured: 2026-11-16, 264, scratch];
    - `AssetAction` (`Type`, `CategoryEnum`, `QuantityChange`, `Amount`), which links to
      the order lines through `AssetActionSource.ReferenceEntityItemId`: the order line's
      Id, or its `OrderItemDetail` Id when the line has detail rows ([Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices))
      [Platform behaviour, traced].
    - For a CML bundle that will be amended again, one of the root's asset action source
      rows must carry a node status that lists its attributes, the latest one where the org's trigger reads only the latest action ([Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices)). `AssetAction.ActionDate` is
      the activation time, so the latest action is the last one activated. The field is
      long text, so read it rather than filtering on it:
      `SELECT Id, ReferenceEntityItemId, RLM_ConstraintEngineNodeStatus__c, AssetAction.ActionDate FROM AssetActionSource WHERE AssetAction.AssetId = '<root asset>' ORDER BY AssetAction.ActionDate DESC`.
      `RLM_ConstraintEngineNodeStatus__c` is a field of this repository's constraints bundle
      (`unpackaged/post_constraints`, deployed only when the `constraints` flag is on). On an org without
      it the query is refused with *No such column 'RLM_ConstraintEngineNodeStatus__c' on entity
      'AssetActionSource'* [Measured: 2026-12-28, 264, Developer scratch org with the base feature alone].
      There, put the org's own node-status field in its place if it has one. Where it has none there is no
      status to read: restate every answer that differs from its default, in a second Place request after
      the reset ([Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices)).
7. **Refresh before the next change.** Lifecycle pricing reads the *Asset Action Source
   Entries V2* decision table, and each activation left it Stale. After a refresh it took up to
   about 3 minutes to read Fresh, so before you initiate the next change wait for the
   refresh to complete ([the wait rule](../../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)),
   then check the tables are not Stale; don't re-trigger the refresh
   [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org]. The wait rule's poll is plain SOQL and
   works on any org. Two things here are this repository's: the order-activation flow that queues the
   refresh [Repo: force-app/main/default/flows/RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info.flow-meta.xml],
   and the headless Stale check (`check_decision_table_freshness`), which calls an Apex class of the
   build-support bundle. On an org without that flow nothing has queued a refresh: refresh the table
   yourself (`decision-tables`) before the next change, and take the poll as the check.

## Reprice after activation: what was measured

Pricing of a renewal, amendment
or cancellation line reads the source asset's current state and activation changes it [Platform behaviour,
traced in part]. A full reprice (`Force`, configuration `Skip`) after activation set a renewal's lines and total
to 0 [Measured: 2026-11-12, 264, scratch, one org] and an activated cancellation's line and total to 0
[Measured: 2026-11-26, 264, ent-sb0 harness build] (see [cancel-swap-and-linking.md](cancel-swap-and-linking.md)); an
amend-add and an Evergreen-reduce amendment quote did not change [Measured: 2026-11-26, 264, ent-sb0 harness
build]. Other amendment shapes, and any ramped quote, are not measured: keep the caution there. Why the reprice
returned 0 is not traced. Read quote values before activation. A renewal quote that wasn't repriced still read its total after its order
activated [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org].

## Measured results (QuantumBit builds, release 264, 2026-11-05)

On a configured bundle (a device with a one-time selling model, an evergreen annual
service component and a one-time accessory). The assets' `PricingSource` was not recorded:

| Change | Quote | After reprice, order, order reprice, activation |
|---|---|---|
| Amend +1 (API `quantityChange: 1`) | +1 × net unit on the root; components at quantity 0 | Unchanged; new state period with quantity 2; asset action "Change / Upsells" for the net unit |
| Amend −1 (API) | −1 × net unit; parent `UnitPrice` null, detail row carries it | Unchanged; state period back to 1; "Change / Downsells" |
| Cancel the top-level asset | Every line −1; prices in detail rows | Unchanged; state periods end at the cancel date; "Cancel / Cancellations" |
| Cancel or renew a component alone | Refused: "the asset is a bundle component. Provide the top-level asset" | — |
| Renew | $0; quantity 0 on every line (no Term Defined line) | — |
| Amend in the UI, inline quantity edit, rules on | Total right; parent prices blank (details +2 and −1); **attributes reset to product defaults** (not reproduced on a current build with node status present; see [cancel-swap-and-linking.md](cancel-swap-and-linking.md#attribute-reset-on-amendment-not-reproduced)) | The asset's new state period carries the defaults |

The action history netted to zero over add, add, remove and cancel (+, +, −, −). The
attributes stayed unchanged after an `initiateAmendment` with `quantityChange`, a quantity change
with configuration rules off, a reprice with rules on and **no** quantity change, and a
cancellation. The attribute reset also reproduced on a product
outside any custom model: one attribute went from its chosen value to its default. That
points to platform or base-build behaviour rather than a particular catalog.

Cancellation credits on the quote, by selling model, at +1, +30, +180, +300 and +400 days:
- one-time: the full price every time;
- evergreen annual: one annual period every time;
- evergreen monthly: one monthly period every time.

The Standard price book gave the same results.

## Measured results (fresh 264 `ent-sb0` scratch orgs, 2026-11-11)

On a Term Defined bundle sized by CML root answers (locations, seats), with Term Defined, evergreen
monthly and one-time components, three annual periods, configuration rules on, and every
asset's `PricingSource` `LastTransaction`. The ordered changes ran in date order, each
through activation before the next; a reprice moved nothing at any step:

| Change | Quote | After order and activation |
|---|---|---|
| Root answer changed (more locations), mid-period | Each CML-sized child as a delta line at its price; other children 0; root a −1 / +1 detail pair at 0.00. Term Defined lines at 2 + 275/365 terms (day counts illustrative; the rule is what was measured) | New state periods from the amendment date; "Change / Upsells" per delta, amounts equal to the line totals |
| Second answer changed (more seats) on a later amendment | The first answer reset to its CML default and its children came back negative, until restated in a second Place request ([Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices)) | Ordered after the restatement; state periods carry both answers |
| Added units on a `LastTransaction` asset | A plain delta line at the asset's last net price; no volume-band step; existing units unchanged | State period at the new total, MRR at the last price |
| The same, with a re-band overlay on the procedure ([change-policy-mapping.md](change-policy-mapping.md) → volume-band row) | The added units at the band for the new total | MRR = existing units at their old price + added units at the new band |
| Term Defined component to 0 on an anniversary | −qty × net unit × 1 term, in two last-in-first-out detail rows | Component asset kept; state period 0 from the date; "Change / Downsells" for the credit |
| The same, with 275 days left in the current period (quote only) | Term count 1 + 275/366 (leap year), not 1.75 (day counts illustrative; the rule is what was measured) | Not ordered |
| Plan answer changed while an add-on required the old plan | The add-on removed and the plan's lines moved, with no message | Not ordered |
| Part of a component moved to another plan (−n, new +n line) | Refused by a CML rule; with rules off, a component-group (max one) Warning log; either log blocked `createOrdersFromQuote` | Not ordered |
| Renewal with `renewalStartDate` and `renewalEndDate` | Term Defined lines per lot with the uplift agreed at the sale; evergreen component and one-time lines "No Change" at 0 | Same assets extended; `LifecycleEndDate` moved; "Change / Renewals" |
| Price amendment on an evergreen component line, dated on the renewal's start | Amend / FieldAmendment; delta 0; credit per lot at the old price, charge at the new | New state period MRR at the new price; "Change / Upsells" for the difference |

Amendments on a CML bundle depend on the configurator's node status: on one of these orgs
(the answer reset reproduced on the other) `AssetActionSource.RLM_ConstraintEngineNodeStatus__c`
was empty after every activation while `OrderItem.RLM_ConstraintEngineNodeStatus__c` was
filled. That conflicts with the platform reading in [Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices), where item-sourced
rows take a mapped line value; the cause is **Open** (live check: which rows were blank). Copying the order lines' value onto the asset action sources before amending stopped
the reset. [Rule 2 in amendments-and-attributes.md](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices) has the measured fix (context rule and trigger) for quote output; why the rows were blank on that org is still Open.

## Measured results (fresh 264 `ent-sb0` scratch org, 2026-11-17)

One bundle contract like the 2026-11-11 one (CML root answers; Term Defined, Evergreen
monthly and one-time components; every asset `LastTransaction`), with the repo's node-status
rule and trigger. A price revision policy and `UnitPriceUplift` were set on the new-sale
Term Defined lines. The changes ran in date order, each through activation and the step 7
refresh before the next. Every quote was read before its order activated and never repriced
afterwards:

| Change | Quote | After order and activation |
|---|---|---|
| Root answer changed, mid-period | As on 2026-11-11: CML-sized children as delta lines, Term Defined lines at whole periods plus days | State periods from the date; the other answers kept |
| Second answer changed on an anniversary, with the re-band overlay | Added units at the band for the new total; earlier units keep their price | State period at the new total |
| Term Defined component to 0 on an anniversary (component quantity, `Force`) | Two last-in-first-out detail rows, term count 1 | 0 state period from the date |
| Answer change moving part of an Evergreen component to another, same date, after the reduction | One last-in-first-out credit row per lot (two), one period each; the other component +n | The other component a new asset; state periods from the date |
| Renewal of the root (`initiateRenewal`, `renewStartDate` and `renewEndDate`) | Each Term Defined lot on its own detail row at its net price plus the uplift, amendment lots included; one-time lines No Change at 0; the zero component a Renew line at 0 | Same assets extended, `LifecycleEndDate` moved (the zero component's too); MRR = sum of lot values ÷ 12 |
| Price amendment on two Evergreen components, dated on the renewal start, after the renewal activated | `Skip`: No Change, total 0. `Skip` + `QuoteAction` Amend: Amend, no detail rows, total 0. `Force`: per line a credit at the old price and a charge at the new; the zero component flipped to Amend with a 0.00 row | New state periods at the new price; the zero component's stays 0 |

For every change, each line's quantity and total, every detail row and the header total were
the same on the quote and its order. After each activation every root asset action source
row carried the node status. The renewal quote's quote-level full-term roll-up read 0, while
its `GrandTotal` equalled the order's ([Quick Rule 4](prices-renewals-credits.md#rule-4-where-the-price-lands)).

## Open: measure before promising

- **Measured 2026-11-26, now in [cancel-swap-and-linking.md](cancel-swap-and-linking.md):** the Term Defined top-level cancellation credit, swap values with constraints in force, the evergreen swap and invoice credits, and whether the configurator restores a reset attribute.
- **Invoice values** for a change: the quote and order values above aren't the
  invoice. The run covered one swap (Term Defined, billed monthly, dated 2026-12-01); amendments and
  cancellations were not invoiced with a future target date in it (later runs invoiced cancelled monthly assets,
  [What a cancelled group still bills](cancel-swap-and-linking.md#what-a-cancelled-group-still-bills), and a price
  amendment on a monthly evergreen asset, [lifecycle-recipes.md](lifecycle-recipes.md)). The future-dated swap had no period due: invoicing its schedules with a target date
  of today, before the change date, was refused ("Can't create invoices for these billing schedules
  because they don't meet the filter criteria for invoice creation. Check the billing schedule's RTEL
  log.") and wrote a "Core Invoice Generation Failure" error-log row on each schedule. With the
  target date on the change date a draft was created; a swap's outgoing credit came as one line for the whole
  remaining term while the incoming line billed one period. The original schedule was not in
  that request, so how its later periods net against the credit was not seen
  [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]. Until the netting is measured, check a
  future-dated change (any type) at schedule level (amount, period, start) [inferred]. Billing verification is in
  `rlm-business-apis` → `backdated-asset-lifecycle.md`.
- **Changing a bundle component's plan:** a plan held as an attribute on the component's
  line. A swap of the component asset is refused (measured 2026-11-26, [cancel-swap-and-linking.md](cancel-swap-and-linking.md)). A price amendment on a component's line, a plan
  held as a root answer, and a partial move under a one-plan group are measured (above;
  [change-policy-mapping.md](change-policy-mapping.md)).
- **Evergreen component removal to 0.** A partial Evergreen component reduction is
  measured through order and activation, by `Skip` plus a `QuoteAction` edit (2026-11-12)
  and by `Force` on a complete bundle (2026-11-17, above); removal of the whole quantity
  isn't.
- **An earlier-dated change against a future-dated one:** the traced gate in
  [change-policy-mapping.md](change-policy-mapping.md) is unconfirmed (an amend-before-amend capability
  decides; reading it by a dated try on an unramped asset is `[inferred]` from the trace: a refusal
  would suggest off, but an acceptance did not settle it on the one org tried). What stays open is a measured confirmation on an org with
  the capability on and off; the traced gate is not a measurement. A quote-stage check
  [Measured: 2026-11-13, 264, scratch, one org; standalone unramped asset, renewal ordered
  and activated; Connect amend and cancel quotes, not ordered] did not reproduce the
  refusal, with the capability's state on that org unknown; treat the traced gate as unexplained (see [change-policy-mapping.md](change-policy-mapping.md)). The amend and cancel
  articles say it's refused, while *Future-Dated Changes* and its examples allow it
  ([change-policy-mapping.md](change-policy-mapping.md) → Replay the source's changes in
  date order). The repo's group-ramp runs changed assets before a ramp segment's future
  state period, which comes from the ramp schedule rather than a future-dated transaction,
  so they don't settle it [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`]. In the
  group-ramped bundle runs, a future ramped renewal, or an ordered plain renewal, refused an
  earlier amend [Repo: `ramped-quotes/references/bundle-children-lifecycle.md` → Amend date window],
  which matches the amend article for that case. Before a booked future-dated price change, an
  earlier price and an earlier quantity amendment were accepted and activated
  [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]
  ([lifecycle-recipes.md](lifecycle-recipes.md)); an earlier cancellation wasn't tried.
- **Amendment dates at a term end:** the recorded amend date window was measured on
  group-ramped bundles. Whether it holds for other assets, and its upper bound for assets
  with no end date, are open; on a plain Term Annual asset, 264.15.6, the start was inclusive and a date at 00:00:00 the next day, one second after the 23:59:59 end, was refused ([amend-contract-assets.md](amend-contract-assets.md#errors)). An amendment dated exactly on a renewal's start date was
  accepted after the renewal was activated (above;
  [change-policy-mapping.md](change-policy-mapping.md) → Changes dated at or after the term
  end).

## An order refused because the asset changed meanwhile

An order whose lines were created before the asset's latest action is refused at activation ("We couldn't process your request because the
asset was updated by another process.") and stays Draft, with the untouched assets on it [Measured: 2026-12-13, 264.15.3, ent-r1
harness build]:

- **Recover** by creating a new order from the same quote and activating that. Both quantity changes then stacked.
- **An earlier date can still be refused.** This run used a usage-based product. When the quote's change was dated before the one that landed, the new
  order was refused too ("Enter an amendment date that's on or after the start date of a future amendment or renewal, and make sure the asset isn't a
  usage-based product."), and so was a fresh amendment with the earlier date. Moving the line's start date to the landed change's date, repricing and ordering
  again worked. On an asset that isn't usage-based, amendments dated before a booked price change were accepted
  ([above](#open-measure-before-promising)), but an earlier price
  change then left two prices on the billing schedules ([don't stack price amendments](lifecycle-recipes.md#dates-and-start-rules)).
- **Saving the stale quote gives no warning**, through Place or in the line editor (the editor on 2026-12-14, same build), so check for newer `AssetAction` rows on the source assets before
  ordering an old amendment quote. What a stale renewal or cancellation order does wasn't run.

## Testing code that reacts to platform events

`CreateAssetOrderEvent` supports only `describeSObjects()`
[Dev guide: `sforce_api_objects_createassetorderevent`], and `InvoiceProcessedEvent` the same
[Dev guide: `sforce-api-objects-invoiceprocessedevent`]. `CreateAssetOrderEvent` is internal-only for create
[Platform behaviour, traced]. So Apex likely cannot publish `CreateAssetOrderEvent`, even in a test, and an
Apex trigger on it cannot be covered by a unit test [inferred]; the same likely holds for
`InvoiceProcessedEvent` [inferred] [Open: call `EventBus.publish` with a `CreateAssetOrderEvent` and with an
`InvoiceProcessedEvent` in an Apex test and read each result; if a publish succeeds, check whether
`Test.getEventBus().deliver()` reaches an Apex trigger and a platform-event flow]. Put the logic in an
invocable method and call it from a platform-event-triggered flow; unit-test the invocable directly
[inferred]. If publish is refused, an end-to-end test needs a live order activation for
`CreateAssetOrderEvent` and a live invoice run for `InvoiceProcessedEvent` [inferred].
