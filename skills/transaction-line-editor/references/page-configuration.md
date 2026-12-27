# Line Editor Page Configuration

> Sub-file of [`SKILL.md`](../SKILL.md). Read it when changing what the line editor shows or which
> actions it offers, in Lightning App Builder or in this repo's templates. Source tags are defined
> in the parent.

## 1. Where the editor lives on the page

Admin path: Setup > Lightning App Builder > the Quote (or Order) Record Page > Edit. Help's
steps [Help: ind.qocal_customize_transaction_line_editor]:

1. Add a tab (label **Lines**) to the Tabs component and drag the line editor into it. Put it on
   the **default** tab so it loads with the page rather than when the rep switches tabs.
2. Drag the **Transaction Line Progress Indicator** above the editor. The editor uses it to show
   progress of line changes and info and error messages, and to support Browse Catalogs.
3. Select the editor. Under **Display Columns**, click **Select...** and pick the columns. Optionally
   turn on **Show product quick add** and **Show side panel when users click a record link**, and
   pick side panel fields.
4. For the STLE with group ramps, pick the fields for the View Ramp Details and Edit Ramp Schedule
   window.
5. Save, activate, and pick a form factor. The STLE supports only the desktop (Large) form factor, so it can't go on a phone
   record page [Platform behaviour, traced].

The line editor can't be a step in a guided flow: a screen flow containing the quote and order line table, or the partner
portal's, was refused at deploy, while one containing the Product List Container deployed
[Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].

The editor shows as **Quote Line Items** on a quote and **Order Products** on an order. Users need a
Revenue Cloud permission set such as Assetize Order or Price and Tax Calculation for Quoting
[Help: ind.qocal_customize_transaction_line_editor]. To use it on a quote they need Manage Revenue
Cloud, the Create Orders from Quotes permission set and Price and Tax Calculation for Quoting
[Help: ind.qocal_view_and_edit_quotes]. On an order the profile also needs read access to
`OrderItem.ValidationResult`, `PriceWaterfallIdentifier`, `ParentOrderItemId`, `OrderActionId` and
`OrderItemRelationship.AssociatedOrderItemPricing`, `AssociatedQuantScaleMethod`
[Help: ind.qocal_configure_placement_of_action_buttons].

The side panel shows up to 200 product attributes per line, alphabetically by definition name, and
skips attributes marked hidden in Product Catalog Management [Help: ind.qocal_customize_transaction_line_editor]. The panel's Attributes tab is read-only (label and value text, no inputs); a change goes through the configurator or Place Sales Transaction [Help: ind.qocal_product_variation_use_in_transaction_management].

### In this repo

The pages are generated from templates; App Builder edits in an org are drift until written back.

| Concern | Where | Notes |
|---------|-------|-------|
| Always-on columns and properties | `templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml`, `RLM_Order_Record_Page.flexipage-meta.xml` | Edit the `runtime_rca:salesTxnLineTable` component's `componentInstanceProperties` [Repo] |
| Columns that need a feature flag | `templates/flexipages/patches/<feature>/RLM_{Quote,Order}_Record_Page.yml` | Patch type `add_sales_txn_line_editor_field`, or `add_display_field` (the approvals patch uses it) [Repo: docs/features/dynamic-ux-assembly.md] |
| Patch gate and order | `scripts/ux/_flags.py::FLEXIPAGE_PATCH_ORDER`, `UX_KNOWN_FLAGS` | A patch directory not listed in the order is never applied, and a gate flag missing from `UX_KNOWN_FLAGS` always reads as off [Repo] |
| Component identifier the patch targets | `scripts/ux/_flags.py::SALES_TXN_LINE_EDITOR_IDENTIFIER` (`runtime_rca_salesTxnLineTable`) | Override with `component_identifier:` in the patch [Repo: scripts/ux/_patch_ops.py] |
| Generated output | `unpackaged/post_ux/flexipages/` | Never hand-edit (AGENTS.md DO NOT 1) |
| Org edits back to templates | `ux_tool.py capture-drift`, then `apply-drift` | [Repo: skills/repo-integration/references/ux-assembly-retrieve.md] |

`add_sales_txn_line_editor_field` takes `property` (default `displayFields`; any list property such
as `sidepanelDetailFields`, `viewRampDetailFields` or `adjustmentTypeFields`), an optional `after`
anchor, and `field` or `fields`. It skips values already present, so it is idempotent; if the
property list or the anchor is missing it logs a warning and adds nothing [Repo: scripts/ux/_patch_ops.py].
`add_display_field` takes one `field`, no `property` or `after`, and appends it to the first
`displayFields` list on the page, which on the quote page is the line editor's; it skips a value
already present and warns if there is no list [Repo: scripts/ux/_patch_ops.py]. The order page
sets no `displayFields`, so a `displayFields` patch of either type has no list to add to there:
add the list with `add_component_property` (`component_identifier`, `property`, `values`), which gives
a component a list property it does not have, or put it in the order template. There is no patch type
that removes a column or changes a scalar property; change the base template.

**Value syntax** in the templates [Repo: quote page template]:

| Kind | Example |
|------|---------|
| Line field | `QuoteLineItem.Quantity` |
| Related-record field | `QuoteLineItem.Product2.Name[Product2]` |
| Group field on the line | `QuoteLineItem.QuoteLineGroup.Name[QuoteLineGroup]` |
| Group ramp field (`groupRampFields`) | `QuoteLineGroup.RampUpliftType` |

### Register and check a feature-gated patch

To add a feature-gated custom column to the quote line editor, here a field `QuoteLineItem.RLM_Example__c` that
ships only with flag `example`, add it to the sales transaction
context definition ([`context-service`](../../context-service/SKILL.md)), then create or extend
`templates/flexipages/patches/example/RLM_Quote_Record_Page.yml`:

```yaml
feature: example
feature_flag: example
patches:
  - type: add_sales_txn_line_editor_field
    property: displayFields          # default; also sidepanelDetailFields, viewRampDetailFields, adjustmentTypeFields
    after: "QuoteLineItem.DiscountAmount"
    fields:
      - "QuoteLineItem.RLM_Example__c"
```

If `patches/example/` is a new directory, register it with its gate in
`scripts/ux/_flags.py::FLEXIPAGE_PATCH_ORDER`; the assembler applies only listed directories and
never reads the YAML's `feature_flag:` key. If `example` is also a new flag, add it to
`project.custom` in `cumulusci.yml` and to `scripts/ux/_flags.py::UX_KNOWN_FLAGS` (the assembler
treats any other flag as off, and `ux_tool.py` rejects it in `--flag`). Then check both flag
states into a scratch directory, which leaves `unpackaged/post_ux/` alone:
`python scripts/ux/ux_tool.py assemble --flag example=true --output-path <scratch_dir>` (the field is
in the quote page) and the same with `example=false` (it isn't). Finish with
`cci task run assemble_and_deploy_ux -o deploy false` at the committed default flags
[Repo: scripts/ux/_patch_ops.py, scripts/ux/_flags.py, scripts/ux/ux_tool.py].

### What the two pages ship

What this repo ships today (snapshot, 2026-12-26) [Repo: the two page templates]:

| Page | Line editor tab | Components in the tab | Line editor properties set |
|------|-----------------|-----------------------|----------------------------|
| Quote | `Quote Lines` (active tab) | Progress Indicator, STLE, Transaction Summary | `displayFields` (14 in the template), `adjustmentTypeFields` (Discount Amount, Discount), `sidepanelDetailFields`, `viewRampDetailFields`, `groupRampFields`, `enableQuickAdd`, `enableSidepanel` |
| Order | `Standard.Tab.transactionLines` | STLE, Transaction Summary (Progress Indicator is in the header region) | `enableQuickAdd`, `enableSidepanel` only; columns are the component defaults |

Neither page sets the line editor's header action buttons, so both use the default layout. Two
patches touch the line editor. `patches/approvals/RLM_Quote_Record_Page.yml` adds
`QuoteLineItem.RLM_Approval__c` with `add_display_field`, gated on `approvals`
(on by default), so a default build deploys 15 quote columns. `patches/mfg_core/RLM_Quote_Record_Page.yml`,
gated on `mfg_core` (off by default), adds unit cost, total cost, margin and the covered asset to
`sidepanelDetailFields` and changes no column. The record-page highlights panel (`force_highlightsPanel`
`actionNames`), a separate component, carries `BrowseCatalog` on both pages and
`CreateRampSchedule` and `QuoteAdjustment` on the quote page.

## 2. Display columns

[Help: ind.qocal_select_fields_for_the_line_editor]

- **Line fields** (Quantity, Description, Total Price) are columns.
- **Group fields** ([Quote Line Group] Subtotal) appear only when the transaction has groups.
- **Related-record fields** ([Account] Name) are columns; if the related record doesn't exist the
  cells are empty and not editable.
- **Custom fields** must also be in the sales transaction context definition, or edits to them are
  not saved.
- For product and group names in the STLE, add **[Product] Product Name** (recommended as the first
  column) and **[Quote Line Group] Quote Line Group Name** or **[Order Line Group] Order Line Group Name**.
  The repo's quote page does both [Repo: quote page template].
- **TLE only:** select both Discount (Percentage) and Discount (Amount); the TLE merges them into one
  Discount column. The STLE uses the Adjustment Type column instead.
- **STLE merged columns:** when a group field and its matching line field are both selected, the STLE
  shows one column headed with the line field's name, at the position of the first one selected,
  showing the group value on group rows and the line value on line rows. Standard fields only.
  Default pairs (QuoteLineItem / QuoteLineGroup): `Product.Name`/`Name`, `NetTotalPrice`/`SummarySubtotal`,
  `SortOrder`, `Description`, `StartDate`, `EndDate`, `SegmentType`, `TotalLineAmount`/`SummaryTotalAmount`,
  `TotalCost`, `TotalAdjustment`, `TotalAdjustmentAmount`, `TotalMargin`, `TotalMarginAmount`,
  `QuoteLineGroup`/`ParentQuoteLineGroup`. On orders, `ServiceDate` replaces `StartDate` and
  `OrderItemGroup` / `ParentOrderItemGroup` replace the group lookups.
- If a field qualifies for both a group/line merge and the Adjustment Type column, the Adjustment
  Type column wins.
- Swap, upgrade and downgrade amendments need the **Type** and **Subtype** columns
  [Help: ind.qocal_swap_upgrade_downgrade_amendments].
- Unit Price Uplift belongs in the quote line editor columns when price revision policies are used
  [Help: ind.qocal_consumer_price_index_and_price_uplifts] [Repo: skills/pricing-setup/references/price-revision-policies.md].
- Advanced filters can only use fields that are columns, from the line or one relationship away
  [Help: ind.qocal_filter_line_items_with_standard_and_advanced_filters].

## 3. Adjustment Type column (STLE)

[Help: ind.qocal_adjustment_type_column]

One column that merges several adjustment fields; the rep picks the type and enters a value.

- To include a field, add it to Display Columns **and** select it in **Select Fields to Group and
  Display in the Adjustment Type column**. In the repo that is the `adjustmentTypeFields` property;
  the quote page has `QuoteLineItem.DiscountAmount` and `QuoteLineItem.Discount` [Repo: quote page template].
  Or leave the list unset; with all five defaults in Display Columns, all five are grouped (see
  Override behavior below).
- Supported: editable currency and percent fields on quote and order lines and their groups.
  Defaults: Discount Amount, Discount (Percentage), Margin Amount, Margin (Percentage), Unit Cost.
- Custom currency or percent fields are allowed if editable.
- Never add read-only, calculated or formula fields (Total Adjustment): pricing tries to set them and
  fails. Remove them if pricing errors start after a change.
- Never add Start Date or End Date: editing an adjustment can reset dates on ramped lines.

Override behavior [Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build], on five test
copies of the quote page, in the UI [Open: repeat on the order page]:

- A field must be in Display Columns to be grouped [Help: ind.qocal_adjustment_type_column]. With
  none of the five defaults in Display Columns, there is no Adjustment Type column.
- With the list **unset** and all five defaults in Display Columns, one Adjustment Type column
  replaces all five default columns, and its picklist offers all five fields. An unset list with only
  some of the defaults in Display Columns was not run [Open: unset list with two of the five in
  Display Columns; read the columns].
- A list you set **replaces** the defaults, standard fields included. With Discount Amount and
  Discount in the list, the picklist offers only those two, and Unit Cost, Margin and Margin Amount
  (if in Display Columns) are their own columns.
- A list of **one** field builds no Adjustment Type column: every field is its own column (measured
  with Discount; undocumented, may change). Use this to show all adjustment fields separately.
- An **empty** list can't be saved; it is stored as unset, so the defaults return.
- A Unit Cost typed in its own column saved, but the next pricing run refilled it from the cost book
  (Instant Pricing on, the repo's shipped procedure) [Open: remove or bypass the cost-book lookup in
  a copy of the procedure, type a Unit Cost, reprice, and read QuoteLineItem.UnitCost].

## 4. Header action buttons

[Help: ind.qocal_configure_placement_of_action_buttons, ind.qocal_action_button_group_important_considerations]

Prerequisites: **Enable Groups** on for group actions; **Header Adjustments** on for the quote or
order adjustment action. Permission to configure: Customize Application and the Manage Revenue
Management system permission.

The Add Assets modal itself can't be configured. Its card fields are fixed (name, current quantity,
start and end dates, total amount, product description), with a search box and a sort button
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]; its query is hard-coded in the
component and lists only the account's lifecycle-managed assets that are not the `RelatedAssetId`
of an `AssetRelationship` (top-level), and beyond the name search its one built-in narrowing is
by contract [Platform behaviour, traced]. With the quote's Contract set, it lists only assets linked
to that contract by an Asset Contract Relationship
[Help: ind.qocal_add_assets_considerations_for_amendment_and_renewal_quotes_orders] (see
[cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#linking-a-renewal-or-amendment)).
A fully cancelled asset is listed with a zero amount and a disabled checkbox; an asset already on
the quote is listed disabled [Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build].

To choose fields or filters, use a screen flow instead of the modal. A flow that does this was run
and added the asset as a No Change line (quantity 0); a rerun added nothing
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]; launching it as a quote-page
action is not measured. The
flow queried the account's assets (`HasLifecycleManagement` true, `CurrentQuantity` > 0, `ParentId`
null, and not already a `QuoteAction.SourceAssetId` on the quote); every asset in the run was
standalone, so whether `ParentId` null keeps bundle components out is not measured (the modal's
top-level rule above is the safer filter) [inferred]. It called the `initiateAmendment` invocable with
`amendAssetIds` = the selection, `amendStartDate` = the quote's start date, `quantityChange` 0 and
`amendRecordId` = the quote. No Apex was needed. `amendRecordId` as an input is undocumented (see
[cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#linking-a-renewal-or-amendment)),
so it may change. The documented alternative is Connect
`POST /connect/revenue-management/assets/actions/amend` with `outputRecordId` set to the quote
[Dev guide: connect-requests-amend-input]. Called directly, it gave the same line
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]; calling it from a flow needs a Named
Credential, plus Apex or an HTTP Callout action [inferred]. [Open: add the flow as a quote-page
action and run it; whether the editor shows flow-added lines without a reload; run the flow on an
account with a bundle and check that no component is listed; the renew and cancel variants; the
permissions a non-admin sales user needs to run the flow or the Connect route]

Supported actions (API names are case-sensitive):

| Display label | API name | What it does |
|---------------|----------|--------------|
| Add Assets | `AddAssets` | Add assets to the editor (modal limits above) |
| Add Group | `AddGroup` | Create a group of lines |
| Ungroup | `Ungroup` | Remove grouping from selected lines |
| Move Selected Lines | `MoveSelectedLines` | Move selected lines |
| Reprice All | `RepriceAll` | Recalculate prices for all lines |
| Bulk Delete | `BulkDelete` | Delete selected lines |
| Estimate Taxes | `EstimateTaxes` | Tax estimate for the transaction |
| Import Lines | `ImportQuoteLineItems` | Upload lines from an external source |
| Create Ramp Schedule | `CreateRampSchedule` | Create a group ramp schedule |
| Manage Header Adjustment | Help's *Action API Name* column lists `ManageHeaderAdjustment`; the STLE component names the action `HeaderAdjustment`, with `QuoteAdjustment` and `OrderAdjustment` as aliases of it [Platform behaviour, traced]. `ManageHeaderAdjustment` is silently dropped on 264 (measured, below); use `QuoteAdjustment` | Header discount or override |

The table has two API-name columns (*Action API Name* and *API Name*); they differ only for Manage
Header Adjustment. Help also names `ExpandAllGroups` and `CollapseAllGroups` in a syntax example.
Browse Catalogs is not in the list or the 264 picker (measured, below).

**Button groups** (Help, both articles above). Up to 10 groups of up to 10 actions; an action belongs to one group;
only built-in actions are in the picker. Help states the run-time cap three ways (first 10 actions, 10 visible
slots, 10 groups); in the STLE component the cap is global, 10 inline actions across all groups combined, the rest
under a More menu, and below a width breakpoint only 2 inline [Platform behaviour, traced]. The measured bullets
below are what the 264 editor does.

**Header actions, measured.**

- **Which UI:** on both RLM Quote and RLM Order record pages, selecting the line editor in Lightning App Builder
  shows the visual **Header Actions Configuration** editor (Add Button Group; each group has Desktop Action
  Buttons Count and Add Action, which opens a dual-list Display Actions picker). There is no text box. An
  action can sit in only one group; once used it leaves the picker [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
- **What it writes:** the property `displayActions` on `runtime_rca:salesTxnLineTable`, a value list with one
  JSON string per group, for example `{"actionList":["QuoteAdjustment"],"visibleActions":1}`. A page without
  `displayActions` renders the default set [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The picker lists 14 entries (label, stored name): Manage Header
  Adjustment `QuoteAdjustment`, Add Assets `AddAssets`, Import Lines `ImportQuoteLineItems`, Move Selected
  Items `MoveSelectedLines`, Generate Clauses `GenerateClauses`, Estimate Taxes `EstimateTaxes`, Reprice All
  `RepriceAll`, Add Group `AddGroup`, Ungroup `Ungroup`, Bulk Delete `BulkDelete`, Collapse All
  `CollapseAllGroups`, Expand All `ExpandAllGroups`, a second Reprice All `InsuranceRepriceAll`, and Create
  Ramp Schedule `CreateRampSchedule` [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
- **Header adjustment name:** deploying `QuoteAdjustment` and `HeaderAdjustment` each rendered Manage Header
  Adjustment and opened the same action. `ManageHeaderAdjustment` (the Help table's name) and an invented name
  deployed without error and were silently dropped: no button, no message. Use `QuoteAdjustment` (quote) as
  the repo does [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
- **Hiding a button, or showing it to some users only:** once a custom layout is saved the editor uses it instead of the default
  [Help: ind.qocal_action_button_group_important_considerations], so leave out an action such as Add Assets to remove its
  button [inferred]. That removes the button only, not the API route. The layout editor described above has no field for a
  per-user or per-record rule [inferred]; the header itself hides only
  actions the rep has no access to or that don't apply to the record's state
  [Help: release-notes.rn_transaction_management_stle_enhance_button_groups]. For different buttons by persona, assign different record
  pages by app, record type or profile [inferred]. [Open: leave Add Assets out on a page assigned to one profile; check that the
  button is gone there, the other actions stay, and another profile still sees it]
- **Browse Catalogs** is not in the picker [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The repo's placement on the record-page highlights panel stands.
- **Limits:** App Builder clamps a group's count to the number of actions in it (11 typed in a 6-action group
  became 6) and saved two groups with 14 visible slots without a warning [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. At run time only actions that apply
  render: 6 inline with no groups, 8 in group-edit mode; Expand All and Collapse All render as links under
  the title, not as header buttons; Import Lines, Generate Clauses, Estimate Taxes and the insurance Reprice
  All never rendered on that build [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. At window width 1033 px or more all applicable actions were inline; at
  1025 px or less only the first group's first two stayed inline and the rest moved into menus [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
  [Open: not runnable on the repo builds checked; see item 1 in `ui-checks.md`]
- **Cache trap:** after deploying a changed page, Lightning served the old layout even after a hard reload;
  the new layout showed only after clearing the org origin's IndexedDB and local storage [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Clear it before
  concluding a deployed change did nothing. A builder save also added `isAutoAdvanceToNextWorkItem=false` to
  the Work Guide component [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]: diff a builder save before committing it to a template.

**In this repo** neither page template sets `displayActions`, so both editors
show the default layout [Repo: both page templates]. Don't confuse it with the record page's
highlights panel (`force_highlightsPanel` `actionNames`), which lists `BrowseCatalog` on both pages
and `CreateRampSchedule` and `QuoteAdjustment` on the quote page; those are page-header actions,
configured separately. Create Ramp Schedule appears as a header button and Browse
Catalogs as a ramp-segment row action on a measured 264 org [Repo: skills/ramped-quotes/references/ui-group-ramp.md].
Before writing an action layout into a template, configure it once in App Builder on a scratch org
and capture the property with `ux_tool.py capture-drift`, so the template matches what the org writes.

## 5. Transaction Summary

[Help: ind.qocal_customize_transaction_summary]

- Place it in the **same tab** as the line editor; Help says it always renders at the bottom of
  the page in the live view, wherever it is dropped in App Builder.
- Pick footer and body fields; **Expanded by Default** shows the details on load. Address fields
  (Ship To, Bill To) are not supported.
- On orders, users need read access to `Order.TotalRoundedLineAmount`, `DiscountPercent` and
  `TotalAmount`.
- The repo's quote and order pages set `defaultState` false and `displayTotalPriceBreakdown` true
  [Repo: both page templates]. With `mfg_core` on, the quote page also sets `footerFields`: subtotal, total
  cost, discount, margin and grand total, through `add_component_property`
  [Repo: templates/flexipages/patches/mfg_core/RLM_Quote_Record_Page.yml].

## 6. Revenue Settings the editor depends on

| Setting | Effect on the editor | Repo build |
|---------|----------------------|------------|
| Enable Groups | Group actions and group columns | `groupsEnabled` true [Repo: unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml] |
| Ramp deals for groups | Create Ramp Schedule, ramp columns; STLE only | `enableGroupRampPref`, `enableGroupRampMultiSchedulePref`, `enableGroupRampTrialSegmentPref` true [Repo: same file] |
| Instant Pricing | Reprices price-impacting edits immediately | Toggled by `configure_revenue_settings` (Robot), flow `prepare_revenue_settings` [Repo: cumulusci.yml] |
| Instant Pricing Active by Default | Starts each quote with Instant Pricing on; STLE only [Help: ind.qocal_turn_on_quote_and_order_capture] | `enableRevInstPricingDefaultPref` true; the Setup label for this preference is *Instant Pricing Active by Default* [Platform behaviour, traced] |
| Delta Pricing | Help: click Reprice All after a header adjustment [Help: ind.qocal_header_adjustments_use]; the action itself runs a full reprice (quote action [Platform behaviour, traced]; order variant not traced); for header edits made by other means, use Force or Reprice All: a graph-style System request with only the header doesn't price [Platform behaviour, traced]; a System request with a line record may not reprice every line where Delta Pricing applies (header-change case not measured), and whether Delta Pricing applies to the context-id path is not traced (runtime-behavior.md section 4); UI edits aren't established | `enableDeltaPricing` true [Repo] |
| Header Adjustments | Manage Header Adjustment action; setup needs a Discount Distribution Service element in the pricing procedure [Help: ind.qocal_header_adjustments_overview] | `enableRevenueAdjustment` true; its Setup label is *Header Adjustments* [Platform behaviour, traced] [Repo: unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml]; `RLM_DefaultPricingProcedure` has the DDS step [Repo: skills/pricing-procedures/references/elements/discount-distribution-service.md] |
| Sales Price Amendments | Credit and charge detail lines on amended prices | `enableSalesPriceAmendments` true [Repo] |
| Exclude Default and STT Pricing Procedures (`skipOrgSttPricing`) | With an active procedure plan: on, a header discount is distributed twice; off, the Revenue Settings procedure re-runs after the plan and a price revision doubles (section in `runtime-behavior.md`) [Repo: datasets/sfdmu/procedure-plans/README.md] | false [Repo] |

The configurator the editor opens is the product's assigned Product Configuration Flow, or the org's
default flow for products and classifications without one
[Help: ind.product_configurator_create_a_product_configuration_flow]. The build
registers `RLM_Product_Configurator_Flow` (non-blocking, instant pricing on) as the org default through
`insert_default_configurator_flow` [Repo: cumulusci.yml].

### On Experience Cloud LWR sites

For users with the Customer Community Plus license, Help lists
[Help: [tasks supported on LWR sites](https://help.salesforce.com/s/articleView?id=ind.rev_cloud_setup_transaction_management_tasks_supported_on_lwr_sites.htm&type=5), live page read 2026-12-23, not in the snapshot]:

| Status | Tasks |
|---|---|
| Available | The line editor and its progress indicator, grouping, qualification rules, taxes, the Transaction Summary |
| Available with extra setup | Create quotes and orders, orders from quotes, quote PDF, opportunity sync (each through a quick action or a flow); catalog browsing (the prebuilt Discover Products flow works by default; a custom flow needs its own page and a quick action) |
| Not available | Configure products, line discounts, partner discounts, instant pricing, the line side panel, Add Assets, the Managed Asset Viewer and its side panel, the Asset State Period Chart, the Asset Summary, and amend, renew or cancel from the assets page |

[Open: a custom page that calls the lifecycle actions as a portal user.]

## 7. Auto-refresh (STLE and Transaction Summary)

[Help: ind.qocal_auto_refresh_stle_transaction_summary_help, ind.qocal_auto_refresh_stle_transaction_summary_considerations]

- **Setup:** Setup > Change Data Capture > select **Quote** and **Order**. Don't select child
  objects; the parents cover lines, groups, line details and line attributes. Selecting only one
  object limits auto-refresh to that object. Help lists no extra permission, but a measured rep with Read and Edit on Quote
  got no refresh until View All on Quote was added; read the caution about that grant in
  [`stle-measured-behaviour.md`](stle-measured-behaviour.md) section 6 first.
- **In this repo** the `enable_change_data_capture` task does this, adding only what is missing and
  warning instead of failing if the org's CDC allocation is used up; it is step 17 of `prepare_core`
  [Repo: cumulusci.yml].
- **Scope:** only the user whose action (flow, Apex trigger, Agentforce action, record-page edit)
  changed the record sees the refresh. Edits by another user need **Refresh** from the editor's
  dropdown.
- **Unsaved edits:** the STLE asks Save, Discard or Cancel before refreshing; with no unsaved edits it
  refetches after a short loading state. It holds changes while a save is running. The Transaction
  Summary is read-only and refreshes without a prompt.

## 8. Custom Quote Line Group fields as STLE columns

Steps to show and edit a custom field of Quote Line Group (or Order Line Group) in the STLE. The Help article says
group fields are selectable Display Columns and a custom field needs a context mapping
[Help: ind.qocal_select_fields_for_the_line_editor].

1. Create the field on Quote Line Group and give the editing profile or permission set field-level security
   (edit, for an editable cell). Don't reuse a line field's API name on the group: the editor can fail to detect
   Save when the group and the line share a custom field name [Open: untested risk; to settle it, give a group field and a line field the same API name, add both as columns, and see whether they render as one column and whether Save is detected].
2. Map the field in the sales transaction context definition (`context-service`). On an active version this is an
   insert-only addition: it applied in place [Measured: 2026-11-26, 264, ent-sb0 harness build]. A describe diff confirmed the mapping [Measured: 2026-11-26, 264, ent-sb0 harness build].
   On throwaway definitions, not the sales transaction one, a custom attribute mapping could also be deleted on an
   active version, or rebound through the Connect `context-node-mappings` PATCH. That PATCH refused an inherited
   mapping, active or not. A custom mapping re-sent through it without `hydrationDetails` lost its field binding with
   HTTP 200, so read it back. Changing the node attribute's `IsTransient`, or deleting the attribute, needed the
   version deactivated first [Measured: 2026-12-24, 264, scratch].
3. In Lightning App Builder (or the page template) add `[Quote Line Group] <Field Label>` to Display Columns
   (template value syntax `QuoteLineItem.QuoteLineGroup.<Field>[QuoteLineGroup]`, section 1). Without it,
   edits to the field in the editor aren't saved [Help: ind.qocal_select_fields_for_the_line_editor].
4. Open a quote that has groups. Group-level custom columns show only when groups exist.

Measured result of this recipe, text and picklist group fields:

- Both rendered as columns after the standard ones and as Editable cells on group rows [Measured: 2026-11-26, 264, ent-sb0 harness build].
- A text edit (double-click the cell, type, Enter) and a picklist edit (Enter opens the options) were saved with
  Save and read back by SOQL [Measured: 2026-11-26, 264, ent-sb0 harness build]. Renaming a group on the same grid was a working positive control [Measured: 2026-11-26, 264, ent-sb0 harness build].
- Clearing the text and choosing None on the picklist both saved as null [Measured: 2026-11-26, 264, ent-sb0 harness build].
- A Place Sales Transaction patch of a group with both fields also persisted them [Measured: 2026-11-26, 264, ent-sb0 harness build].
- The legacy editor and the side panel were not tested [Open: add the custom group fields to the legacy editor and the side panel, edit a group, and read the result].

A line Quantity edit used as a positive control fails on Save when the line's product is not set up for product
discovery; use a group name edit instead [Measured: 2026-11-26, 264, ent-sb0 harness build].

To drive the grid from Selenium or Robot (cell addressing, edits, Save and Cancel, errors), and to reach a test copy of
the page without changing the org default, see `robot-testing/references/patterns.md` (STLE grid section) and
`robot-testing/references/live-ui-checks.md`.
