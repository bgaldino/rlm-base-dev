# Line Editor Runtime Behaviour

> Sub-file of [`SKILL.md`](../SKILL.md). Read it before rehearsing or debugging a demo in the line
> editor or the configurator. Source tags are defined in the parent. Items tagged `[Measured]` were
> observed on 264 demo orgs in early November 2026, or on a fresh scratch org where the
> tag says so, and are not in the Help.

## 1. Adding products

[Help: ind.qocal_view_and_edit_quotes, ind.qocal_view_and_edit_orders, ind.qocal_discover_and_configure_products]

Three ways in: **Browse Catalogs**, the **Add Product** quick-add search, and **Add Assets** (existing
assets on an initial sale). The first add sets the price book; keep every product, children included,
on one price book. Added products are unsaved **transient lines** that can't be edited until the
quote or order is saved. Saving creates the lines and their attribute records.

Browse Catalogs flow: select a catalog > Next (skipped when a Default Catalog is set, below) > filter > set quantities > **Show buying options** for
products with selling models, **Configure** for configurable ones > **Add** or **Add Selection to
Quote** into the New Quote Line Items preview > **Add Items to Quote**. A configured product that is
saved is created even if it doesn't show in the preview. Derived-price products show list price 0 until
added. If the page has no line editor, save from the Browse Catalogs page. Using it needs Use Product
Discovery, Manage Revenue Cloud and Run Flows.

Child products appear in the editor only when **Quote Visibility** on the product-related component is
blank, Always or Transaction Line Editor (the dev guide's value label is *Transaction Line Editor Only*) [Help: ind.qocal_view_and_edit_quotes] [Dev guide:
product-catalog-management-fields-on-product-related-component].

Measured traps:

- **Where Browse Catalogs opens depends on the Default Catalog.** With a Default Catalog in Product
  Discovery Settings it skips the catalog picker and opens straight into that catalog. The build sets
  it to QuantumBit Software when `qb` is on, or to Badger Equipment when `mfg` is on and either `badger` is on or `qb` is off (`configure_product_discovery_settings`, in
  `prepare_pricing_discovery`) [Repo: cumulusci.yml, robot/rlm-base/resources/E2ECommon.robot
  Select Catalog By Name]. On one measured org, Browse Catalogs opened on a catalog that showed
  "No products to show" until the rep switched catalog [Measured: 2026-11, 264, demo org]; the org's
  Default Catalog setting wasn't recorded. Before a demo, check which catalog it opens on.
- **A top-level category whose products sit only in subcategories shows no products** until a
  subcategory is picked [Measured: 2026-11, 264, demo org].
- On a group ramp, Browse Catalogs from a segment row asked for the **catalog first**, then **Select
  Segments to Add Products** [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]; an earlier fresh
  build (2026-10-29) recorded the segment prompt first, and the cause of the difference isn't
  established. Check which prompt comes first before a demo. Ramp steps: `ramped-quotes/references/ui-group-ramp.md`
  [Repo: skills/ramped-quotes/references/ui-group-ramp.md].

## 2. Editing lines

[Help: ind.qocal_view_and_edit_quotes]

- Click a cell, edit, save. **Bulk edit:** select several lines, edit the cell on one, save; the value
  goes to all selected lines. The STLE bulk-edits groups too; its bulk actions include editing fields,
  updating discounts and deleting selected lines or groups [Help: ind.qocal_view_and_edit_orders,
  ind.qocal_customize_transaction_line_editor]. Those articles and `ind.qocal_limits` give no cap on
  the selection, and they don't say whether bundle child lines can be selected.
  **Measured in the STLE: bundle children can be selected and bulk edited.** Each child row has its
  own checkbox; with four children of one bundle ticked (root unticked), an Adjustment Type edit on one
  of them went to all four, with no "apply to selected" prompt, and Save stored it on each child (repo
  quote page, Instant Pricing on; off wasn't measured) [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]. Move Selected Items on child lines refuses them, and moves a bundle from its root, in the STLE and the
  legacy TLE alike (see [`ui-checks.md`](ui-checks.md)) [Measured: 2026-11-29, 264, fresh scratch]. For automation: a pointer click on the checkbox ticked it; a click on
  the element reference didn't.
  **Bulk Delete** can't be used on a quote or order with a group ramp schedule
  [Help: ind.qocal_ramp_deal_for_groups_manage].
- Unsaved edits are lost on page reload or session expiry.
- Decimal quantities only for products with a unit of measure; the grid shows two decimals and stores
  the unit of measure's scale.
- The **Adjustment Type** cell editor is a value box plus a type picklist; on the repo's quote page it
  offers **Discount (Percentage)** and **Discount (Amount)**, the two fields the page selects for that
  column [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] [Repo: templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml, adjustmentTypeFields].
- If the editor won't switch a line between Discount (Percentage) and Discount (Amount), clear the value
  on the line record, then enter the new type in the editor.
- Hover **Net Unit Price** for the price waterfall (bundle, tier, attribute, derived and contract
  adjustments); hover **Total Price** for bundle parent price, sum of lines and bundle subtotal.
- **Freeze up to this Column** pins columns; the filter row searches columns. Help says column filtering covers
  parent lines only: with bundles on the quote, "the editor excludes child items from the filter
  results" [Help: ind.qocal_view_and_edit_quotes]; the order article says the same
  [Help: ind.qocal_view_and_edit_orders]. Measured: a column search (Expand Search, Equals) on a bundle child's
  product name returned the whole bundle in its group, root and every child; on a top-level line's name, only that
  line [Measured: 2026-11-29, 264, fresh scratch]. STLE Advanced Filters on a child-only value did the same
  [Measured: 2026-11-29, 264, fresh scratch].
- **STLE filters:** predefined All Lines, Errored Lines, Ramped Lines, Unconfigured Lines; advanced
  filters take up to 5 conditions with AND/OR, scoped to all or selected groups. The most recently
  applied of a column filter and a predefined or advanced filter wins
  [Help: ind.qocal_filter_line_items_with_standard_and_advanced_filters]. Choosing Errored Lines with unsaved
  edits first asked to discard them [Measured: 2026-11-29, 264, fresh scratch]; the other predefined filters were not tried.
  **Bulk edit after filtering:** ticking the header checkbox on a filtered grid, editing one cell and saving changed only the rows shown. Those rows
  include the whole of each matching bundle and the group row, so the group's own field changed too [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **Variation products:** quick add lists variations, not their parents. Row action **Change** replaces
  the line with a new one and drops its discounts and adjustments [Help: ind.qocal_product_variation_use_in_transaction_management].
- **Size limits, standard transaction:** 1,000 lines, 3,000 line attributes and 5,000 total records (lines and their related records together) per quote
  [Help: ind.qocal_limits]. With **Increased Attribute Limits** on, Salesforce Support can raise attributes to 10,000
  [Help: ind.qocal_manage_transaction_processing_and_attribute_handling].
- **Size limits, large transaction** (**Large Transaction Processing** in Revenue Settings, plus the Large Transaction
  permission [Help: release-notes.rn_large_txn_recover_faster_from_quote_and_order_calculation_errors]; this repo's `large_stx`
  flag, off by default, turns the setting on, but its permission set doesn't include that permission, so check that users have it
  [Repo: unpackaged/post_large_stx_settings, unpackaged/post_large_stx]): up to 15,000 lines for pricing,
  configuration rules, opportunity sync (which also needs **Asynchronous Opportunity Sync** on
  [Help: release-notes.rn_large_txn_sync_large_quotes_to_opportunities]) and CLM Document Generation
  [Help: release-notes.rn_large_txn].
  **Large-deal pricing fails with this repo's default pricing procedure**: `SF-Pricing-00010` rejects its Map Line Item element
  (`BreakdownLineMapping`), and a copy without that element fails too. A ListPrice-only procedure could price the same deal. The
  `LargeTransactionPilot` feature didn't change which steps work
  [Measured: 2026-12-24, 264, scratch builds with and without the feature, 10 lines at quantity 1]. What works, what fails, which
  price fields the order steps need and how billing behaves is in the [build guide](../../../docs/guides/prepare-rlm-org-build-guide.md) (Large deals with and without the
  `LargeTransactionPilot` feature). The attribute ceiling is 45,000 by default and
  60,000 at most [Platform behaviour, traced]. Large transactions need the Product Catalog Management cache, so the org can't use data
  translation, field-level and record-level security aren't supported in them, and the pricing procedure may use only Advanced decision
  tables [Help: ind.product_catalog_product_catalog_management_limits].
  On a Large Deal quote the Favorite run ends Accepted, which means only that the platform took the save; the run row is not
  updated after that, so the outcome is the quote's calculation status and line count. On a standard quote it ends Completed
  when the platform call returns without error. Either run ends Failed, with the reason, when it fails before or during the call. A
  Running or Accepted row holds the quote's lock for 30 minutes, whether the background save succeeded, failed or is still going,
  so the next Favorite on a large deal is refused until then; an administrator can delete the row to clear it sooner. A row's
  owner, the user who first ran a Favorite on that quote, reads its status and reason if they hold `RLM_LargeSalesTransaction`;
  View All Data opens every row, but those two fields only to a holder of that set. A second user who runs a Favorite on the same
  quote takes the row over without owning it, so they cannot read their own run's status or reason; the owner can. Not handled:
  a large save still going after 30 minutes (the next run checks the line limit against a growing count); a queued run that starts
  after 30 minutes (both runs' lines can land); another save on the quote still pending (not checked: the platform decides, and a
  refusal ends Failed with the general message); a job stopped before it starts, by lost edit access, a deleted quote or an abort
  (the row stays Running for 30 minutes); in a multi-currency org, a quote in another currency than the recipe's (refused; a recipe certifies one currency)
  [Repo: unpackaged/post_large_stx]. `RLM_LargeSalesTransaction` adds to a
  seller's Revenue Cloud access (this build assigns it with the Sales Representative persona) and cannot replace it: a user
  holding only that set cannot read `TransactionProcessingType`, `ProductRelatedComponent`, `PricebookEntry.IsDerived` or
  `Quote.CalculationStatus` [Measured: 2026-12-26, 264, scratch build, Apex tests run as a Minimum Access user]. With the shipped default pricing
  procedure a large-deal Favorite cannot price: the platform's background pricing fails with `SF-Pricing-00010` and the quote
  keeps no lines, while the run row says Accepted and holds the quote for 30 minutes [Measured: 2026-12-26, 264, scratch build, Favorite runs of 1,001 and 2,000 lines on Large Deal quotes]. What
  to change is the same as for any large deal above: removing that element alone isn't enough; a ListPrice-only procedure could
  price.
  [Open: start a renewal from an asset sold on a large transaction and record whether large-transaction processing is refused]

## 3. Line groups

[Help: ind.qocal_view_and_edit_quotes, ind.qocal_view_and_edit_orders]

- Needs **Enable Groups** in Revenue Settings (on in this repo). Once a transaction is grouped, every
  line must be in a group.
- **Add Group** the first time moves all existing lines into one group; click again for more. Name
  each group. **Move Selected Items** reassigns lines or groups; **load more** reveals more groups. Group order follows Sort Order on the Quote Line Groups related list; there is no drag-and-drop [Help: ind.qocal_view_and_edit_quotes].
- Up to five levels of nested groups and lines in one table, with subtotals per level.
- **Group By** on a groupable column groups automatically (Help's example is Location), in the
  **TLE only**; not in the STLE, and not on formula fields. Help doesn't list which columns are
  groupable or say how Group By places bundle child lines. Measured in the legacy TLE: it is in a column's header
  menu (of the default columns, only Billing Frequency offered it); on an ungrouped quote it made a group per value
  ("Billing Frequency: <value>"), saved as group records, with the bundle's children kept under their root in the
  root's group; on an already grouped quote it changed nothing visible [Measured: 2026-11-29, 264, fresh scratch].
- Sort Order on the Quote Line Groups related list sets group order; blank ones go last, by creation date.
- **Ungroup** returns to a flat list. Groups carry over from quote to order.
- **A new group gets no dates from the quote.** A group created through Place on a quote with a Start Date had null dates. A
  before-save flow on QuoteLineGroup create filled them for groups made through Place and DML; let it run only when the group's Start Date
  is blank, `IsRamped` is false and `Type` is not `RampScheduleGroup`, so ramp segments keep their own dates, and take the end from a custom end date field, or from the start plus a custom term field, because the quote has neither as standard.
  On a group that is not ramped the dates are informational: moving a line into it left the line's dates alone [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
  [Open: click Add Group in the editor with such a flow active and read the group's dates]
- Lines created through the Place Sales Transaction API should carry a group ID when the STLE will be
  used on that quote afterwards [Dev guide: connect-resources-place-sales-transaction].
- Group ramps (Create Ramp Schedule, segments, uplift) are covered in
  [`ramped-quotes`](../../ramped-quotes/SKILL.md); the legacy TLE doesn't support them.

### One discount on one product line inside a bundle

A rep may want one discount on every line of one product line, for example all the components of
one family inside a suite bundle. None of the line editor articles cited here describes a feature
for this. Help rules out the column filter route; selecting the lines by hand is measured to work in the
STLE, the filter routes were measured to return a child's whole bundle, and neither the filter nor the group route is
expected to single out one product line [inferred]:

- **Column filter, then bulk edit:** Help says the column filter leaves bundle children out
  [Help: ind.qocal_view_and_edit_quotes]; measured, a child-name search returns the whole bundle in its group, so
  it still can't narrow the grid to one product line inside a bundle [Measured: 2026-11-29, 264, fresh scratch].
- **STLE advanced filter, then bulk edit:** advanced filters take up to 5 conditions on line fields or
  fields one relationship away [Help: ind.qocal_filter_line_items_with_standard_and_advanced_filters];
  that article doesn't say whether bundle child lines are included. Measured, a child-only value returns the whole
  bundle in its group, as the column search does [Measured: 2026-11-29, 264, fresh scratch]; filtering on a
  product-line field was not tried, so that it can't narrow the grid to one product line is [inferred].
- **Group By that column, then discount the group:** automatic grouping is TLE only
  [Help: ind.qocal_view_and_edit_quotes], and the STLE is the editor Help recommends
  [Help: ind.qocal_customize_transaction_line_editor]. A group row takes an Adjustment Type field
  only when that field is in Display Columns and selected for the Adjustment Type column
  [Help: ind.qocal_adjustment_type_column]; the repo's quote page selects only
  `QuoteLineItem.DiscountAmount` and `QuoteLineItem.Discount` there, and none of its display columns is
  a group discount field [Repo: templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml]. The group-ramp articles
  show a rep entering a discount on a group [Help: ind.qocal_basic_example_ramp_deals_for_groups,
  ind.qocal_ramp_deals_for_groups_transition, ind.qocal_ramp_schedule_with_trial_and_proration_segments],
  and the STLE overview lists updating discounts among its bulk actions on lines or groups
  [Help: ind.qocal_customize_transaction_line_editor].
  Measured: the TLE's Group By on Billing Frequency (the only default column that offered it) kept a bundle's children
  under their root, and an STLE group Discount edit went to every line of the group, root and children alike ([`ui-checks.md`](ui-checks.md),
  items 5 and 6) [Measured: 2026-11-29, 264, fresh scratch]. Grouping by a product-line column was not
  tried, so that this route can't single out one product line inside a bundle is [inferred].
  On the pricing side, the Propagation element applies discounts from groups to line items
  [Help: ind.pricing_essentials]; this repo ships it off (`IsPropagationEnabled` false) in the
  procedures that carry it [Repo: skills/pricing-procedures/references/elements/price-propagation.md].
- **Select the lines by hand and bulk edit (works in the STLE):** tick that product line's child rows,
  edit the Adjustment Type cell on one of them (for example Discount (Percentage) 10), Save. The value
  went to every selected child and priced each one; the other children and the root were untouched,
  and no error log was written. The result matched the same discount set on those lines through the
  Place API [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]. With many children the rep ticks
  each one by hand.

Move Selected Items refuses selected bundle children (an error toast; select the root and the bundle moves whole), the STLE column search and
Advanced Filters return a child's whole bundle, Group By on Billing Frequency kept children with their root, and a group discount reached every line of
the group (at creation through the Place API, or by an STLE edit under the conditions in [`ui-checks.md`](ui-checks.md), item 6). No measured UI route put a bundle's
children in a different group from their root. So the measured route is
select-by-hand; don't promise a filter- or group-based one-step discount in a demo until one is
measured. Whether a hand-applied discount survives a clone and reprice wasn't measured.
A discount that must apply on every quote, not by a rep's hand, is a pricing question; see
[`pricing-procedures`](../../pricing-procedures/SKILL.md).

## 4. Pricing actions

| Action | What it does | Source |
|--------|--------------|--------|
| **Save** | Prices inline edits | [Help: ind.qocal_view_and_edit_quotes] |
| **Instant Pricing** | Reprices each price-impacting change at once; turns off on page reload or session expiry. *Instant Pricing Active by Default* (STLE only) turns it on by default | [Help: ind.qocal_view_and_edit_quotes, ind.qocal_turn_on_quote_and_order_capture] |
| **Reprice All** | Full repricing of every line, even with no changes and even where Delta Pricing is on; sends Force pricing with configuration skipped (traced request shape) [Platform behaviour, traced] | [Help: ind.qocal_reprice_all_quotes_and_orders] |
| **Refresh Prices** | Pricing, configuration and taxes | [Help: ind.qocal_view_and_edit_quotes] |
| **Estimate Taxes** | Tax estimate; needs the Revenue Setting *Add Estimated Taxes to Quotes and Orders* | [Help: ind.qocal_reprice_all_quotes_and_orders, ind.qocal_turn_on_quote_and_order_capture] |

Use Reprice All when pricing was skipped at commit, validation errors stopped a run, discounts or
adjustments need a refresh, or usage resource grants on a quote line were deleted (it rebuilds them)
[Help: ind.qocal_reprice_all_quotes_and_orders]. The same article also lists bundle configurations
needing a refresh, though it says Reprice All skips configuration; for configuration use Refresh
Prices (Help's action name, measured only as the banner's Refresh link; see [`ui-checks.md`](ui-checks.md), item 2). Any update to an order or its products outside the
line editor, including Description, sets the validation result to Transaction Incomplete, and the order
must be repriced before activation; the same applies to quote lines
[Help: ind.qocal_limitations_for_using_quote_and_order_capture]. Measured exception: an order built through Place Sales
Transaction did not get the flag ([`import-lines-and-refresh.md`](import-lines-and-refresh.md), section 2).

Measured: **Reprice All on a quote whose lines are already priced changed nothing** and showed "The prices
were refreshed and the configuration was validated." [Measured: 2026-11, 264, demo org]. The message's
mention of configuration is unexplained: Reprice All sends Force pricing with configuration skipped (traced
request shape) [Platform behaviour, traced], and a bundle saved in violation of a constraint rule got no line message and no error log from Reprice All, while the banner's Refresh link on an identical quote did run the rules [Measured: 2026-11-29, 264, fresh scratch]. In that case Reprice All did not validate configuration despite the toast (one rules-off bundle, one constraint rule), nor did it on the same kind of bundle on a fresh quote with no outside edit [Measured: 2026-11-29, 264, fresh scratch]; other kinds of rule are unmeasured. Use Refresh, or the configurator with Product Validation on, to validate (section 6) [inferred].

Measured: **a header-only Place PATCH under System pricing doesn't reprice the lines.** A Place PATCH that changed only a quote
header field, one the pricing procedure reads through the sales transaction context, saved the field
and left every line's price as it was; a header-only PATCH with no field change didn't reprice either
(each line's `PriceWaterfallIdentifier` stayed the same). **Reprice All** applied the new header value to the lines
[Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]. A header-only Place PATCH with `pricingPref` `Force` did reprice: the child line's price picked up the new header value (26,250 against 25,000) [Measured: 2026-11-29, 264, fresh scratch]. The rule behind the System case: under System
pricing a graph-style Place request is priced only when it includes at least one quote or order
line record, or line attribute record (a create, update or unchanged-value PATCH counts; a
request that only deletes lines is priced only if the transaction still has lines). A
graph-style request with only the header record is not priced, whichever header field changed.
Force pricing (Reprice All) passes the request test unconditionally [Platform behaviour, traced].
A request that carries a context id is priced whenever the transaction has lines, so a
header-only change through that path would reprice; which path a given client request takes was
not determined, and the context-id case was not measured. After changing a header field that
pricing reads, use Force pricing or click Reprice All. A line record in the same request makes
the request priced, but where Delta Pricing applies it may not reprice every line
([Delta pricing](../../pricing-debug/references/runtime-and-observability.md#delta-pricing); its
always-run steps, such as compound uplift, still move untouched lines, as in the measured ramp
case below); the header-change case was not measured. Whether Delta Pricing applies to a
context-id request, and which lines it then moves, is not traced. Pricing can
also be skipped by an org-level platform setting that has no documented name [Platform
behaviour, traced].
A line PATCH on the graph-style Place path reprices the transaction, but on a Compound group ramp a partial line edit can re-apply the
uplift to lines you didn't touch. Delta pricing (on in every Foundations-built org
[Repo: unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml]) is defined once in
[pricing-debug](../../pricing-debug/references/runtime-and-observability.md#delta-pricing);
when it doesn't apply, every line reprices, and a non-idempotent uplift step re-applies.
Help adds that a Compound Uplift Price Revision step reprices every line in the ramp group on each
run regardless of delta pricing [Help:
ind.pricing_use_the_price_revision_element_in_a_pricing_procedure]; that fits the re-uplift of
untouched ramp lines [inferred]. Which relations count as a dependency isn't traced.
Delta Pricing was probably on in the 2026-11-11 measurement but wasn't read there; on a second org with it read on, a
System PATCH of one ramp line with no field change (configuration Skip) left every line's waterfall id unchanged, yet re-applied the compound uplift to every uplifted line's `NetUnitPrice`, unrounded, with totals unchanged [Measured: 2026-11-12, 264, scratch]. Help's rule fits which lines moved, but not the unchanged waterfalls or the uplift compounding on the stored net; that path is not traced (`ramped-quotes` SKILL.md → DO NOT). A header edit in the record UI wasn't measured. For quotes,
Help's Reprice All requirement names updates to Quote Line Items outside the line editors, not the
Quote header (for orders it covers Order records too)
[Help: ind.qocal_limitations_for_using_quote_and_order_capture].

## 5. Header adjustments

[Help: ind.qocal_header_adjustments_use, ind.qocal_header_adjustments_overview]

**Manage Header Adjustment** > type (**Amount**, **Percentage**, **Amount Override**) > value >
distribution (**Equal**, or **Proportionate** to each line's list price × quantity). Where Delta
Pricing is on (Help: `ind.qocal_use_delta_pricing_for_quotes_and_orders`; every repo build enables
it, and it applies only when all its conditions hold, see [runtime and
observability](../../pricing-debug/references/runtime-and-observability.md#delta-pricing)), Help says to
click **Reprice All** afterwards. The quote action itself saves the header values and then runs
a full (Force) reprice [Platform behaviour, traced]. After a header field is edited by other
means, use Reprice All or Force pricing: a graph-style System request with only the header
doesn't price [Platform behaviour, traced];
a System request with a line record may not reprice every line where Delta Pricing applies
(the header-change case was not measured), and whether Delta Pricing applies to the context-id
path is not traced (section 4). A header edit in the record UI was not measured. The Order
variant of the action was not traced. The
waterfall shows each line's share. Users need Salesforce Pricing Run Time User.

**The setup is in the pricing procedure, not the editor.** Manage Header Adjustment takes the type,
value and distribution logic [Help: ind.qocal_header_adjustments_use], and Help's setup uses the
Discount Distribution Service (DDS) element in the pricing procedure to support it
[Help: ind.qocal_header_adjustments_overview]. So the setup is:

- **Header Adjustments** on in Revenue Settings.
- A pricing procedure with a DDS element, fed by list groups that read the header discount type
  (Amount, Percentage, Override) [Help: ind.qocal_header_adjustments_overview]. Help disagrees on
  what may follow DDS: the limits article says it must be the last element
  [Help: ind.pricing_discount_distribution_service_limits], the element article allows only Rounding
  Values and Aggregate Price after it [Help: ind.pricing_use_the_discount_spread_service_element];
  the repo's default procedure follows it with aggregates. DDS can be used once per procedure
  [Help: ind.pricing_discount_distribution_service_limits], and it can't share a procedure with Derived Price. When derived pricing is needed, put DDS in its own
  procedure and run both through a procedure plan with Procedure Plan Orchestration for Pricing on
  [Help: ind.qocal_header_adjustments_overview]. Element detail:
  `pricing-procedures/references/elements/discount-distribution-service.md`.

In this repo, `RLM_DefaultPricingProcedure` has the header-discount list groups (seq 36–38) and a DDS
step (seq 39), followed by the aggregates. That is the Revenue Settings procedure, so header adjustments
work with the procedure plan inactive (a header discount worked on a fresh 264 build with the plan inactive [Repo: datasets/sfdmu/procedure-plans/README.md]). `RLM_Price_Distribution_Procedure` (`unpackaged/post_procedureplans`)
has a second DDS, and the plan's Header Distribution section runs it after the default procedure
[Repo: skills/pricing-procedures/references/elements/discount-distribution-service.md,
datasets/sfdmu/procedure-plans/README.md].

Measured: **a 10% header discount was applied twice (19% total)** with an active pricing procedure plan
and `skipOrgSttPricing` on; line discounts on the same quote were exact [Measured: 2026-11, 264, demo org].
Both DDS steps ran, the default procedure's and then the plan's distribution procedure's. The repo's own
measurement agrees: 10% on 5,240 gave 4,244.40, not 4,716 [Repo: datasets/sfdmu/procedure-plans/README.md].
The repo builds the plan inactive and `skipOrgSttPricing` false, so a default build runs one DDS.
If the plan must be active, follow `pricing-procedures/references/operations-and-troubleshooting.md` section 3:
with `skipOrgSttPricing` off the Revenue Settings default procedure re-runs after the plan (a price
revision doubles) [Repo: datasets/sfdmu/procedure-plans/README.md], so the fix is not only a
question of where DDS sits.

## 6. Configuring a bundle from a line

[Help: ind.product_configurator_configure_bundled_products, ind.product_configurator_get_latest_pricing]

- On the quote's line tab or the order's Lines tab, open the line's quick action menu > **Configure**.
- The record's **Transaction Type** selects which rules engine runs configuration rules.
- In the configurator: Compact Mode, **Load Configuration** for a saved one, add products to a component
  group, **Clone** an option card (needs the flow's Display Clone Option attribute; quantity isn't
  cloned). **Instant Pricing** in the configurator updates the summary on each change; otherwise click
  **Update Price**. **Save and Exit** returns to the editor.
- The configurator keeps no state: deselect then reselect a child and it comes back as a new line with
  defaults.
- Help notes that amending and cancelling a child product doesn't update the line quantity.

Measured:

- **`ConfigureDuringSale` Allowed alone does not identify bundles.** In the ent-r1 harness build's org 89 active products
  are `Type` Bundle with `ConfigureDuringSale` Allowed, and 138 more have `Type` null with Allowed (the shipped
  `qb-pcm/Product2.csv` gives 87 and 137 [Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv]; the org also holds probe products from other tests). Of
  those 138, 17 have `ProductAttributeDefinition` rows (for example `QB-API` and the `QB-HD` products) and 121 have none;
  attributes inherited from a classification were not checked. Whether a non-bundle product with configurable attributes opens the
  configurator was not run; a launcher gate of Type Bundle or has configurable attributes is [inferred] from the
  counts, since `ConfigureDuringSale` Allowed alone also matches the Type-null products [Open: open Configure on a Type-null product with attributes, such as `QB-API`, and read
  the result]. These are counts of the data: they do not measure what the platform's own Configure action
  offers [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
- **The configurator flow takes one Apex-typed input.** `RLM_Product_Configurator_Flow` declares the input variable
  `configuratorContext` with data type Apex and class `ProductConfig__ConfiguratorContext`; it is the only variable with
  `isInput` true [Repo: force-app/main/default/flows/RLM_Product_Configurator_Flow.flow-meta.xml].
- **A line placed by API with configuration rules off can open in the configurator with a different
  configuration than the one saved.** Lines placed with rules on opened correctly
  [Measured: 2026-11, 264, demo org]. Place demo lines with rules on, or check each one in the configurator
  before the demo. Rule behaviour itself is in [`constraint-models`](../../constraint-models/SKILL.md).
- **The configurator, with Product Validation on, flagged a saved bundle on open.** A bundle placed with rules off in violation of a constraint
  rule opened in Configure with "Errors (1)", the rule's message and Save & Exit disabled; Reprice All on the same
  kind of quote ran no rules. Cancel left the quote unchanged and wrote no error log [Measured: 2026-11-29, 264,
  fresh scratch]. Help says that with the toggle on the rules run on every change in the product selection, and that Validate runs them
  manually [Help: ind.product_configurator_product_validation_enable].

## 7. Amendment, renewal and cancellation lines

What Help says:

- Amendment and renewal quotes and orders copy asset attribute values to the line attributes
  [Help: ind.qocal_amend_assets, ind.qocal_renew_assets]; the cancellation article doesn't say.
- A negative delta quantity on an amendment or cancellation is priced from prior sale prices, last in,
  first out [Help: ind.qocal_amend_assets, ind.qocal_cancel_assets].
- With derived pricing on amendments, the derived product's Net Unit Price isn't shown; the line total
  is accurate [Help: ind.qocal_amend_assets].
- A price amendment has delta quantity zero, action Amend, and a total that is a prorated credit for the
  old price plus a charge for the new one [Help: ind.qocal_field_and_pricing_amendments]. The repo
  turns on Sales Price Amendments [Repo: unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml].
- Swaps, upgrades and downgrades show their action in the **Type** column and SwapIn/SwapOut,
  UpgradeFrom/UpgradeTo, DowngradeFrom/DowngradeTo in **Subtype** [Help: ind.qocal_swap_upgrade_downgrade_amendments].

Amendment-line behaviour [Measured: 2026-11-05, 264, demo org]:

- **After a UI quantity edit, Sales Price and Net Unit Price are blank on the parent line.** The price
  moves to detail rows (for example +2 and −1 at the unit price) and the line total is right. The API's
  `quantityChange` keeps the price on the parent line, so UI and API amendments look different in the
  editor.
- **A UI quantity edit with configuration rules on reset the line's attributes to the product
  defaults** on the 2026-11-05 build, and activation wrote those defaults to the asset
  [Measured: 2026-11-05, 264, demo org]. Reopening such a line in the configurator shows the diff against the asset. A
  current build with the configurator node status present kept the attribute
  [Measured: 2026-11-26, 264, ent-sb0 harness build] (see [cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#attribute-reset-on-amendment-not-reproduced)). Check the build before demoing an inline quantity
  edit on a configured product; where it resets, change the quantity in the configurator, or demo a product without
  attributes.

Renewal and cancellation lines in the STLE [Measured: 2026-11-29, 264, fresh scratch]: each showed one line and no detail rows. The renewal line showed quantity 1, the renewal term's dates and the list price, with Sales Price and Net Unit Price blank (the parent line's unit prices are null; the price is on `QuoteLineDetail`). The cancellation line showed quantity -1, the cancellation date to the asset end, the list price and blank unit prices, with the prorated credit as a negative Net Total and Total. Read unit prices from `QuoteLineDetail` [inferred]. Full text: [`ui-checks.md`](ui-checks.md), item 3.

### Repricing a lifecycle quote after its order is activated

Don't reprice a lifecycle quote after its order is activated: renewal, amendment and cancellation lines are
priced from the source asset's current state, and activation changes it [Platform behaviour,
traced in part]. Measured once on a renewal quote: a full reprice (every line, pricing `Force`,
configuration `Skip`; Reprice All sends the same pricing mode) after the order was activated set
the renewal lines' totals and the quote total to 0 [Measured: 2026-11-12, 264, scratch]: each
lot became a -lot/+lot pair netting 0, and the order and assets were unchanged. An activated cancellation quote
also repriced to 0, and two amendment quotes did not change [Measured: 2026-11-26, 264, ent-sb0 harness build].
Not measured on other amendment shapes, any ramped quote, or through the button; why the reprice
returned 0 is not traced.

## 8. Demo checklist

1. Quote page: line editor on the default tab, Progress Indicator above it, Transaction Summary in the
   same tab (repo quote page does this).
2. Change Data Capture on Quote and Order, if the demo runs a flow or agent action against the open
   quote (`enable_change_data_capture`).
3. Browse Catalogs: check which catalog it opens on (the Default Catalog, if set), switch to the demo
   catalog if needed, and pick a leaf subcategory before adding.
4. Demo lines placed with configuration rules on; open each configurable line once in the configurator.
5. Procedure plan inactive before any header-discount demo.
6. Amendment demo: check the build before an inline quantity edit on configured products (it reset attributes on the
   2026-11-05 build; a 2026-11-26 build kept them, see the amendment-line bullets above); explain blank parent prices as
   detail-row pricing if they appear.
7. Don't count on Reprice All producing a visible change: on an already-priced quote with nothing
   changed since, a measured run showed none, and a click sent while the grid still reads "Quote Line Items (0)" (loading) does nothing: wait for the line count first [Measured: 2026-11-29, 264, fresh scratch]. After changing a header field that pricing reads, do click it:
   a header-only Place PATCH under System pricing left the lines' prices alone, while a Force PATCH repriced them (section 4). After changing prices or the
   catalog, refresh the decision tables first [Help: ind.qocal_limitations_for_using_quote_and_order_capture]; Reprice All alone
   may not show the new price.
