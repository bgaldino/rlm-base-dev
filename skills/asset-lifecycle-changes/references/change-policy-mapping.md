# Mapping a Change Policy

Read this when a source (a contract, a quoting workbook, a PRD) states how changes after
the sale work. Parent: [asset-lifecycle-changes](../SKILL.md).

| Source rule | Platform action | What decides the numbers | Verify |
|---|---|---|---|
| "New units end with the existing term and are charged for the time left" | Amendment (`initiateAmendment`, `quantityChange` > 0) on the top-level asset. The amendment keeps the subscription end date, so the new units end with the original term [Help: `ind.qocal_amend_assets`], unless you use the separate feature that changes termed assets' end dates [Help: `ind.qocal_amend_and_renew_with_new_end_date`] | Proration in the pricing procedure (`pricing-procedures` → `references/elements/proration-and-subscription.md`) | Value = qty × unit price (from the asset's `PricingSource`, below) × the term count. The Default Proration Policy that `qb-pcm` ships counted whole annual periods plus the partial one by days (an add with 275 days left in the current period: 2 + 275/365 with two whole periods left), so months remaining ÷ 12 matches only on an anniversary [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org] (day counts illustrative; the rule is what was measured). The partial period is its days over the days in that full period, so the fraction changes in a leap year ([Quick Rule 6](prices-renewals-credits.md#rule-6-credits-follow-the-selling-model)) [Platform behaviour, traced in part]; for evergreen, check what the quote counts |
| "Tiered pricing is re-evaluated on the combined quantity after a change" | Amendment | Volume and tier discount on the amendment line: does it see the new total or only the delta? | As shipped, no. On assets with `PricingSource` `LastTransaction`, added units took the asset's last net price and nothing re-banded: the last-transaction branch ran, with no volume-band step, and a manual `Discount` on the line was ignored. That was a procedure cloned from the shipped default, which has the same branch (`Calculateitemnettotalpriceforlineswithlasttransactionpricing`) and keeps `LastTransaction` lines out of its new-sale steps [Repo: `force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml`]. By design the last-transaction branch skips the volume and discount steps: a line takes it for a cancellation, for quantity ≤ 0 on an amendment or no change, or when the asset (or an ancestor) already carries that pricing source, so a plain positive add line takes it only if its asset does. That fits the manual `Discount` being ignored on these lines [Platform behaviour, traced in part]. One measured case fits neither the quantity ≤ 0 part nor banding on the delta: a quantity-0 price amendment was banded, on the full asset quantity ([the measured case](prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment)). The source is the asset's own `PricingSource`, else the nearest parent asset's that has one. If none has one, the added line takes the price book list price when no contract applies to the line (in the shipped template the volume and discount steps then run), and contract pricing when one does. Read the amended asset's `PricingSource` before predicting an add line; how assetization fills it wasn't traced [Platform behaviour, traced in part]. A procedure overlay re-banded the added units [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]: send a positive add on an existing asset (`LineItemQuantity` > 0 and `ItemStartQuantity` > 0) through the new-sale steps instead of the last-transaction steps, and band the volume step on `ItemEndQuantity`, the total after the change, rather than `LineItemQuantity`, the delta. Existing units kept their price on the asset, a reduction still credited last in, first out at prior prices, and a renewal stayed on per-lot last prices. The added units also pass the new-sale manual-discount steps. The volume step carries the org's own decision-table lookup id, so build the overlay from each org's export. Setting the asset's `PricingSource` to `PriceBookListPrice` instead would drop the renewal uplift (Questions to settle in the plan), and it isn't writable through Place. Overlay mechanics: `pricing-procedures` → `procedure-anatomy-and-ordering.md` and `references/elements/volume-and-tier-discount.md` |
| "Swap plan A for plan B" | Swap (`/revenue/transaction-management/assets/actions/swap`), or an amendment that removes A and adds B | Each side's price; constraints between them | Run with configuration rules on; a constraint may force an order between changes |
| "Move part of a bundle component to another plan" (for example, part of a component's quantity from one service level to another), or "change a component's price" | Amendment of the top-level asset ([Quick Rule 3](amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets)). A plan held as an attribute: an attribute amendment, processed as a cancel and reprice from the amendment date [Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`]. A price: a price amendment, delta quantity zero, a prorated credit for the old price and a charge for the new one; it works on bundles [Help: `ind.qocal_field_and_pricing_amendments`, `ind.qocal_field_and_price_amend_important_considerations`], and the repo turns Sales Price Amendments on [Repo: `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`]. Plans held as separate component products: remove one and add the other on the root's amendment (last row). A swap of the component asset is refused ("the asset is a bundle child"); swap the top-level asset [Measured: 2026-11-26, 264, ent-sb0 harness build] | Whether the component's line takes the change. Help's attribute amendment sets one new value on the line, and doesn't describe changing part of a line's quantity. The swap request takes a quantity per outgoing asset [Dev guide: `connect-requests-initiate-swap-input`], and Billing lists partial-quantity swaps [Help: `ind.billing_view_billing_sched_group`], and a swap request naming a component asset was refused [Measured: 2026-11-26, 264, ent-sb0 harness build] | A price: a new `UnitPrice` on the component line of a root amendment worked: Amend / FieldAmendment, delta 0, a credit row per earlier lot at the old price and a charge for the full quantity at the new one, a new state period MRR after activation [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. A price decrease fails while estimated tax is on [Repo: `unpackaged/post_quote_est_tax_settings/settings/IncludeEstTaxInQuoteCPQ.settings-meta.xml`]. A plan held as a root answer: changing the answer moved all of the component's units to the other plan. Part of the units (−n on one plan's line, a new +n line for the other): refused by the model's one-plan rule, and with rules off by a component group allowing one component, whose Warning-level validation log still blocked the order [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. A plan held as an attribute on the component's line: **Open**. A swap of the component asset is refused [Measured: 2026-11-26, 264, ent-sb0 harness build] |
| "A change must still satisfy the product's configuration rules" | Amendment or swap, with configuration rules on | CML constraints evaluated on the amendment | The rejection's own message |
| "Early cancellations and reductions earn a credit for the unused time" | Cancellation (`initiateCancellation`) on the top-level asset; a reduction is an amendment with `quantityChange` < 0, priced from prior sale prices, last in first out [Help: `ind.qocal_amend_assets`] | Selling model of each line, and billing | Cancellation on the quote: one-time = full price; evergreen = one period [Measured: 2026-11-05, 264]. A Term Defined reduction to 0 on a root amendment: −qty × net unit × the remaining term count, the partial period counted by days (row 1) [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. A standalone Evergreen reduction credited one period, in one last-in-first-out detail row and one monthly credit schedule per lot, through activation [Measured: 2026-11-12, 264, scratch, one org]. An Evergreen bundle component reduced across two lots did the same, one row per lot, through activation [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org]. A Term Defined `initiateCancellation` anchors its credit on the asset start, and an Evergreen swap invoices -1,000 out and +1,000 in [Measured: 2026-11-26, 264, ent-sb0 harness build] ([cancel-swap-and-linking.md](cancel-swap-and-linking.md)). Backdated Term Defined reductions and cancellations were measured at invoice level [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`]. Compare an evergreen line through its term count (Questions to settle in the plan) |
| "Renew for a new term at current net price plus N%" | Renewal (`initiateRenewal`); uplift through a price revision policy | Term Defined lines (a one-time line renews at quantity 0, [Quick Rule 5](prices-renewals-credits.md#rule-5-one-time-lines-have-no-term-to-renew-term-defined-bundles-renew-in-place)); the asset's `PricingSource` (below) | The renewal quote's value per line, read from the detail rows. A price revision policy and `UnitPriceUplift` set on the new-sale lines reached the asset and the renewal with no edit to the renewal lines. A new-sale line with `SubscriptionTerm` 3 Annual still gave the asset a `RenewalTerm` of 1 Annual, so a multi-year renewal needs `renewStartDate` and `renewEndDate` [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. At activation of a new sale the asset's renewal term is copied from the order line's pricing term (likely the selling model's term; not the quote line's `SubscriptionTerm`), and only when the order has no contract; amend, renew and cancel copy the asset's existing value. Where the line's pricing term is populated from wasn't confirmed [Platform behaviour, traced in part]. On the per-lot renewal path, renewal uplift is applied per prior lot, not to a combined price, and only inside the policy's validity window; the lot-by-lot and list-price renewal paths are in [Quick Rule 4](prices-renewals-credits.md#rule-4-where-the-price-lands). Measured on a bundle that grew by amendment: every lot, amendment lots and a re-banded lot included, renewed at its own net price plus the uplift; amendment lines inherited the policy and uplift from the asset, so only the new-sale lines need them [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org]. Read the value from `GrandTotal` or the detail rows: a line-level full-term roll-up reads 0 on per-lot lines ([Quick Rule 4](prices-renewals-credits.md#rule-4-where-the-price-lands)) |
| "Evergreen support carries on through the renewal" | Renewal (`initiateRenewal`) with the evergreen asset on it | Help covers only the edges: no renewal price uplift on evergreen assets [Help: `ind.qocal_consumer_price_index_and_uplifts_important_considerations`], no end-date change [Help: `ind.qocal_amend_and_renew_with_new_end_date`]; an evergreen asset has no lifecycle end date [Dev guide: `sforce_api_objects_asset`]; Billing treats a future-dated renewal of an evergreen product as an amendment [Help: `ind.billing_view_billing_sched_group`] | In a Term Defined bundle's renewal the evergreen component was a "No Change" line at quantity 0 and its asset was untouched [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org] ([Quick Rule 5](prices-renewals-credits.md#rule-5-one-time-lines-have-no-term-to-renew-term-defined-bundles-renew-in-place)). Standalone Evergreen assets on a renewal request came back the same way, "No Change" at quantity 0 with the assets untouched; uplift them with a price amendment dated on the renewal start, after the renewal is activated [Measured: 2026-11-12, 264, scratch, one org]. On Evergreen bundle components the same price amendment, a root amendment with the new `UnitPrice` sent with configuration `Force`, gave state periods at the new price; `Skip` saved the price but didn't price it [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org] ([Quick Rule 3](amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets)) |
| "Escalate N% each year" | Group ramp with uplift (`ramped-quotes`) | Segment uplift | Amending a ramped bundle with one-time or evergreen children fails when built by API |
| "Remove a component but keep the bundle" | Cancelling the component from its own asset is refused; an amendment of the top-level asset with the component's line at −n removes it, and one that cancels an optional Term Defined component ends that component's asset ([Quick Rule 3](amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets)) | Model choice; the credit follows the component's selling model | On a Term Defined component: the component asset keeps a 0 state period from the amendment date, a "Change / Downsells" action, and the credit in last-in-first-out detail rows [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. An evergreen component's removal to 0: **Open**; a partial reduction (one lot) is measured ([Quick Rule 6](prices-renewals-credits.md#rule-6-credits-follow-the-selling-model)) |

## Replay the source's changes in date order

A source's change examples (for example numbered contract changes and a renewal)
usually act on the same assets, so test them as one dated sequence on one build, not each
from a fresh asset. These Help rules constrain the order:

- You can renew an asset that already has a future-dated renewal scheduled
  [Help: `ind.qocal_future_dated_order_amendments_important_considerations`], if it is a termed asset or a regular bundle of them,
  not a ramped, usage-based or derived-price asset [Help: `release-notes.rn_transaction_management_renewal_stacking_of_termed_assets`].
  One 264 org refused it and a later one accepted it, so test the target org first
  ([Renewal stacking](cancel-swap-and-linking.md#linking-a-renewal-or-amendment)).
- A renewal before the scheduled renewal date overrides all future asset state periods,
  amendments and renewals, and a cancellation leaves the asset in a terminal state with no
  further amend, renew or cancel [Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`].

Help reads both ways on a change dated before one already scheduled. The amend and cancel
articles say that if an asset has a future-dated amend, renew or cancel transaction, you
can't initiate a transaction with an earlier start date [Help: `ind.qocal_amend_assets`,
`ind.qocal_cancel_assets`]. *Future-Dated Changes* says you can pick a date before an
existing future asset state period [Help: `ind.qocal_future_dated_order_amendments`], and
its examples add licenses on May 1 "even though you scheduled 5 more licenses for June 1"
[Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`]. On one 264 org, a price and a quantity
amendment dated before a booked price change were both accepted, ordered and activated [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]; the price one
left two prices together on the billing schedules, with no invoice run ([lifecycle-recipes.md](lifecycle-recipes.md)). Whether that holds on every org, and for a cancellation, is **Open**
([verification.md](verification.md) → Open).

Run the examples in effective-date order, each through activation and a decision-table
refresh that has completed before the next ([verification.md](verification.md) step 7); that
order is safe under either reading. Any example that can't run in that order (dated before
a change already applied, or after a cancellation or early renewal of the same asset)
becomes a decision for the plan: re-date it, give it its own asset, or drop it.

### Changes dated at or after the term end

What Help says about changes near a Term Defined asset's end date:

- An amendment keeps the subscription end date [Help: `ind.qocal_amend_assets`]. Changing
  the end date is its own term-change amendment: the last transaction before the asset
  expires, not combined with another amendment, renewal or cancellation [Help:
  `ind.qocal_amend_renew_end_date_important_considerations`]. The platform did accept the
  combination: one line that added 3 units and moved the end date was priced, ordered and
  activated, and the asset took both changes. The line also charged the 2 units already owned
  for the added months [Measured: 2026-12-14, 264.15.3, ent-r1 harness build].
- An expired asset can't be swapped [Help:
  `ind.qocal_swap_upgrade_downgrade_important_considerations`]. It renews with Override
  Renewal Term and a start date on or after its lifecycle end date; a gap gets a
  zero-quantity asset state period [Help: `ind.qocal_renew_expired_assets`]. Without a
  start date the renewal was refused [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`
  → Gotchas].
- A change in an asset's only or last state period is a regular amend, renew or cancel
  [Help: `ind.qocal_future_dated_order_amendments`].
- On a contract with cotermination, amendment and renewal line end dates follow the
  contract's end date, and Help says API validation prevents saving a line that doesn't
  [Help: `ind.qocal_coterminate_with_contract_end_date`]. In one run Place did accept and
  price a different end date on an amendment line; order activation then refused it because the
  order item end date didn't match the coterminated contract's. After the
  contract's term was extended to that date, the same order activated [Measured: 2026-12-15,
  264.15.3, ent-r1 harness build].
- An evergreen asset has no lifecycle end date [Dev guide: `sforce_api_objects_asset`], and
  its end date can't be changed [Help: `ind.qocal_amend_and_renew_with_new_end_date`].

What the repo records:

- The amend date window, measured on group-ramped bundles on one 264 org with Quote
  output: on or after the Lifecycle Start Date of every asset in the request, and before
  the Lifecycle End Date of each asset that has one. On a plain Term Annual asset on 264.15.6 the start was inclusive and a date at 00:00:00 the next day, one second after the 23:59:59 end, was refused, which is not a measurement on group-ramped bundles ([amend-contract-assets.md](amend-contract-assets.md#errors)). The upper bound for assets with no end
  date wasn't measured. An asset with a future ramped renewal refused an earlier amend, and
  an ordered plain renewal blocked it the same way [Repo:
  `ramped-quotes/references/bundle-children-lifecycle.md` → Amend date window].
- Ordering a ramped renewal of a term-only ramped asset extended the same asset and its
  state periods in place [Repo: `ramped-quotes/references/bundle-children-lifecycle.md` → Renewal].
- Amend ±1 and cancel dated one and two months into a term made by an earlier ramped
  renewal passed, and renewals of expired plain and ramped assets are in the same file's
  measured results [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`].

Measured outside group ramps, on a Term Defined bundle [Measured: 2026-11-11, 264, fresh
`ent-sb0` scratch org]:

- A plain renewal extended the same root and Term Defined component assets in place, as
  the ramped renewal above did ([Quick Rule 5](prices-renewals-credits.md#rule-5-one-time-lines-have-no-term-to-renew-term-defined-bundles-renew-in-place)).
- An amendment dated exactly on a renewal's start date was accepted after that renewal was
  ordered and activated. It was a price amendment on an evergreen component's line.
  The traced gate below is unconfirmed: a quote-stage check did not reproduce it (see after
  this list). No public setting name for the capability was found in
  the captured Help; reading it by trying a no-change dated before an unramped asset's latest
  renewal start (refused when off) follows from the trace, unmeasured `[inferred]`; a refusal
  would suggest off, but an acceptance did not settle it on the one org tried. The trace says that where the amend-before-amend capability is off, the platform refuses an amendment,
  cancellation or no-change dated before the asset's latest renewal start (or while a
  later state period exists), and allows one on or after that start; with it on,
  earlier-dated amendments are allowed, except that ramped assets still refuse (a separate
  ramp message). A limit setting sets how many pending operations are tolerated. For a
  ramped asset the date compared is the earliest line start. The ramp-extension gate was
  only skimmed. The `enableAsIsRenewals` setting
  never applies to a ramped asset or line, or a derived-price product; those renewals are
  repriced as ordinary lines [Platform behaviour, traced].
- An amendment dated the same day as an earlier, already activated amendment was accepted
  as a date (the quote was created); a configuration rule then refused that change, so it
  wasn't ordered.

No capability setting was found in the captured Help, or on one 264 scratch org in the
retrieved Revenue Management, Subscription Management (empty), Order, Quote, Billing and
Contract settings [Measured: 2026-11-13, 264, scratch, one org; retrieved settings
metadata], so the capability's state on that org is unknown. On that org [Measured:
2026-11-13, 264, scratch, one org], a standalone (not bundled), unramped Term Annual asset whose renewal was
ordered and activated accepted a Connect amend and a cancel dated before its renewal start,
and an amend dated on the start; the refusal the trace predicts for the capability off did
not appear at quote stage, which may only mean the capability is on there. The quotes were
not ordered, so a refusal at order or activation is untested for a booked renewal; before a booked price
change, earlier amendments activated (above). Treat the gate as unexplained,
not as a platform defect.

Measured confirmation of the traced gate with the capability on and off, whether the date
window holds outside group-ramped bundles, and its upper bound for assets with no end date,
are **Open** ([verification.md](verification.md) → Open).

### Co-termed add

A co-termed add joins three rules; each stays with its owner:

- Dates: an amendment keeps the subscription end date (table row 1); on a contract with
  cotermination, the bullet above applies (end dates follow the contract).
- Proration: the added line's partial period is priced by the proration policy
  ([proration-and-selling-models.md](../../pricing-setup/references/proration-and-selling-models.md),
  mid-term amendment or co-termed add note).
- Invoicing: [billing-setup](../../billing-setup/SKILL.md#amendments-cancellations-and-invoices)
  (Amendments, cancellations and invoices).

## Questions to settle in the plan

- Which lines are bundle components, and must any be changeable on their own?
- Does a growing count (locations, seats) live in the bundle root's quantity or in a root
  attribute that sizes the children? An amendment's `quantityChange` moves only the quantity;
  changing the answer on the amendment re-derives the children, and can reset the other
  answers ([Quick Rule 2](amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices), [Quick Rule 3](amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets)).
- Which selling model does each line use? That decides renewals and credits.
- Which contract are the change examples priced from: the original deal, or the latest
  renewal or amendment of it? The unit price, term and start date a change line uses follow
  that contract, so settle it before reading an example's numbers.
- Does the source state an evergreen line's values over a term (a total credit over the
  remaining term)? The quote counts an evergreen line for a pricing term count, not the
  term. Where the count comes from depends on the line. Salesforce Pricing Setup's Evergreen
  default is used only by a line that reaches the Proration step (in the shipped procedure, an
  Evergreen line with partial proration on and a transient end date) [Platform behaviour, traced; Repo]. The shipped default
  procedure assigns a constant count of 1 to an Evergreen line with no transient end date or with partial proration off [Repo:
  `force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml`].
  Priced headless at three values of the Evergreen field, a line that reached the Proration step took
  count 1 at field 1, count 3 at field 3, and its count from the dates when the field was blank; every
  other Evergreen line tried stayed at 1 [Measured: 2026-12-24, 264, second used Enterprise scratch build]
  ([where the count comes from](../../pricing-procedures/references/elements/proration-and-subscription.md#where-an-evergreen-lines-term-count-comes-from)).
  Which one gave the measured one-period credit wasn't traced; which lines reach the Proration step is in
  [proration and selling models](../../pricing-setup/references/proration-and-selling-models.md#how-pricing-uses-it). Before comparing, divide the
  source's total by its period count and multiply by the count the quote uses.
- Do changes run at the asset's last price, or at the current list price? The asset's
  `PricingSource` (`LastTransaction` or `PriceBookListPrice`) decides this when amending or
  renewing [Dev guide: `sforce_api_objects_asset`]. Two Help rules qualify it: a negative
  amendment is priced from prior sale prices, last in first out [Help: `ind.qocal_amend_assets`],
  and a list-price source drops the renewal uplift
  [Help: `ind.qocal_consumer_price_index_and_uplifts_important_considerations`]. Check which
  value the build's assets carry before comparing numbers. Every asset of the measured new
  sales read `LastTransaction`, so added units took the last net price with no re-band unless the
  procedure was changed (the volume-band row above) [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org].
- Does automation need the amendment line's link to its asset? An amendment quote carries no contract or related-quote link (called without `amendContractId`; see [amend-contract-assets.md](amend-contract-assets.md)) and no field with the contract start. Each line links to its asset through a quote action (`QuoteLineItem.QuoteActionId` → `QuoteAction.SourceAssetId`), created in the same request as the lines, and the line's start date is the amendment date, not the contract start. In the measured amendment the link wasn't visible to automation that ran only when a line was created, so use automation that also runs on line update, or read the link in a later step. The order the platform persists them in isn't established (the request orders the quote action before the line), so don't state a timing rule; whether this holds on other builds is **Open** [Platform behaviour, traced in part].
  - **Measured on a later build:** an after-save flow on `QuoteLineItem` create and update, entering when `QuoteActionId` is set and reading `QuoteAction.SourceAsset.LifecycleStartDate`, had stamped its quote header field by the time `initiateAmendment` returned, before any change. New-sale lines carry no quote action, so it left new-sale quotes alone [Measured: 2026-11-17, 264, scratch, two orgs].
  - **Don't key it on Amend lines.** After an amend with `quantityChange` 0 every line is No Change, so a condition on `QuoteAction.Type` Amend first fires on the save of the first change, after that change was priced. A full `Force` reprice afterwards didn't correct a reduction line priced on detail rows [Measured: 2026-11-17, 264, scratch, one org]. Have any value pricing reads on the quote before the first change ([../../pricing-setup/examples/full-term-value.md](../../pricing-setup/examples/full-term-value.md)).
- Are changes backdated? If so, also read `rlm-business-apis` → `backdated-asset-lifecycle.md`.
