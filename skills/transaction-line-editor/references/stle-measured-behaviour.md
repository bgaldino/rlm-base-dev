# STLE Measured Behaviour — Cells, Save, Quick Add, Groups, Columns, Recipes

> Sub-file of [`SKILL.md`](../SKILL.md). Read it before scripting, rehearsing or debugging the Sales
> Transaction Line Editor (STLE), or before promising a column, field or save behaviour to a customer.
> It extends [`runtime-behavior.md`](runtime-behavior.md) and [`page-configuration.md`](page-configuration.md);
> facts there are not repeated. Tags: `T15` = `[Measured: 2026-12-15, 264.15.x (USA1016), ent-r1 harness build]`,
> `T16` = `[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`. The editor is UI-only
> evidence: browser runs, with SOQL read-back. `T14` = `[Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]`. Behaviour on other builds is `[Open]` unless tagged.

## 1. Cells, Save and errors

- **When the Save bar appears.** Number cell: after Enter or Tab. Popup cell (picklist, Adjustment Type):
  after Tab or a click outside the popup; Enter with focus on the list reopens it. STLE Save commits a cell
  that is still open [T15]; the legacy TLE Save does not [Platform behaviour, traced], so press Enter or Tab first there.
- **Enter commits a cell.** There is no multi-line entry in a cell; the Rich cell is a plain textarea. A
  line's side panel is read-only, its edit icon opens the layout's edit form, and rich text shows as raw HTML there [T15].
- **Side panel layout.** A line's Details tab is one flat list with no sections. Its edit form is laid out by the page
  layout's sections and saves at once, without the Save bar; the grid shows the new value without a reload, but a
  Quantity change made there did not reprice the line, so click Reprice All after one. A group's panel does show its page layout's sections, has a pencil on
  each field, and saves through the editor's Save bar [T14].
- **Rows load expanded.** The STLE opens every bundle level and group expanded on each load, and no component property changes
  that. A row the rep collapses stays collapsed through Reprice All, then opens again on reload. The legacy TLE opened the
  same bundles collapsed [T14].
- **Deleting a line** asks for confirmation, and the line is removed only on Save [Measured: 2026-11-26, 264, ent-sb0 harness build].
- **Multi-line paste** into a cell blanks the focused cell, and the line then prices at zero [T15]. Grid
  copy is single-cell only [T15].
- **Failed save.** A rejected save (validation or pricing error on a row) shows the action-bar Error icon and
  a Resolve-error popover, writes no RTEL row, and the bar persists until fixed or cancelled. A failed
  request is different from a rejected save: no row error is attached. The action bar is runtime state
  (gone on reload); there is no sticky error toast, and success toasts last about 5 s [T15] [T16].
- **Edits to a custom field that is not in the context definition are dropped silently on save.** Custom
  cells are read-only on unsaved quick-add rows. A formula column needs no mapping [T15].
- **Dependent picklists** and `$Source.Product2Id` lookup filters work on saved rows [T15].
  A lookup such as Product can't be the controlling field: a controlling field must be a picklist or checkbox. To limit
  values by product, either have a flow set a controlling picklist on the line (its column can stay hidden), or use a
  lookup to an option object filtered on `$Source.Product2Id`; the lookup filter was also enforced on API writes [T15].
  A field the filter reads need not be a column on current 264 [Platform behaviour, traced].
  [Open: search a lookup whose filter reads a line field that is not a column, and check that only matching records show]
- **Header labels.** A column header shows the label only; the side-panel read view shows no field help, the
  edit form does. A merged-column header is the line field's label (STLE only) [T15].
  Renaming a standard line field (Setup > Rename Tabs and Labels) changed its column header and its entry in the
  Adjustment Type picker, for the whole org; the merged column's own header stayed "Adjustment Type" [T15].
- **Lookup columns.** `displayFields` refuse a raw lookup Id: use `<Object>.<Lookup>__r.Name[<Object>]`
  (the `X__r.Name[Object__c]` form). The column is headed with the lookup's label; a two-hop column shows an
  empty cell; the side-panel label carries a `[rel__r]` prefix (open defect, scheduled 268) [T15].
- **Columns.** The first column is always the product column: putting Quantity first or removing Product Name
  changes nothing, and a user's column freeze is lost on reload.
  Reps can't drag a header to reorder columns; the order comes from Display Columns [Platform behaviour, traced]. The editor needs a Product Name column for
  quick add. Column widths change between loads, so scripted runs resolve a cell from its header and open it
  with click then Enter, not by coordinates (`robot-testing/references/patterns.md`) [T15] [T16].
- **Grid height.** The grid fills from where the editor starts down to the window bottom, with a floor of
  305 px (about eight rows). Components above the editor push it down and shrink it to the floor, which an
  ordinary window can reach. Put the editor first on its tab; there is no line-count setting [T15] [T16].
  Longer quotes scroll inside the grid. If the height looks wrong, switch to another tab and back: that restored a
  height forced out of range in a test [T15].
- **Refresh.** Refresh Tab (and `refreshTab()`) reloads the STLE. An open STLE picks up server-side price
  changes without a reload; only the viewing user's own commits auto-refresh (section 6). Lines with a null
  group are hidden but counted in the totals; set the group id when writing lines through Place [T16].

## 2. Quick Add and Browse Catalogs

- **Quick Add.** Results sort by product name ascending, 12 per page (more only on scroll), one row per price
  book entry, in a 200 px popover. The input row is hidden once lines exist: use the row-end plus button.
  It is pinned right, sits on top-level lines only (not bundle components), and its search opens in the left-pinned column;
  the editor header has no Quick Add. An empty quote shows a search row
  automatically. Unsaved cells are locked. It finds only catalog-indexed products: after adding products,
  rebuild the PCM index and refresh the price book entry decision table before Quick Add or a clone sees
  them (a new entry gives `ProductDetailsNotFound` until then) [T15].
- **Row template.** A Quick Add row shows no product code; the catalog is its subtitle [T15].
- **Finding a product by code.** Typing a product code or SKU works only with **Use Indexed Data for Product Listing and
  Search** on, those fields searchable in the product index, and a full rebuild done; searchable fields and a rebuild alone
  returned nothing. With **Partial Search** also on, a contiguous part of the code matched. Press Enter to run the search [T14].
- **Browse Catalogs.** Add saves the quote. Save & Exit returns to the product list (the PLP) with only
  Close; there is no Add Items to Quote button; View Quote Lines is a preview. Only the large-transaction
  variant returns to the quote. A double Save & Exit duplicates lines. Configuring a product already on the
  quote adds a second line. PST lock is off by default [T15].
- **Segment dialog and checkboxes** in the Browse Catalogs flow: scripted JS clicks found but did not toggle
  the configurator checkbox; use a native click at the element after `scrollIntoView`, then read the state back (`robot-testing/references/patterns.md`) [T16].
- **Configurator quantity 0** on a new-sale option is rejected ("Enter a valid quantity"); type 1 straight
  away. If the error stays after another selection, Cancel and reopen [T15].

## 3. Groups and ordering

- **Move Selected Items** is in the overflow menu beside Ungroup on a grouped quote; the dialog lists Root and
  every group. Group Sort Order displays with blank last, and an inline Sort Order column reorders the grid.
  Clone Group copies SortOrder [T15].
- **Group Select button** is the default clone path; the card Clone appears only with Display Clone Option on;
  static groups never get Clone; a selection mixing static and dynamic groups is refused [T16].
- **Group objects are not renamable** (standard labels follow Rename Tabs and Labels only for listed objects)
  and custom group columns need the context definition (`page-configuration.md` section 8) [T15].
- **Line order through the API.** PST inserts lines in arbitrary order unless `SortOrder` is sent; the editor
  displays by SortOrder ascending, and a clone keeps the order only when the source had SortOrder [T15]
  (`../../rlm-business-apis/SKILL.md`). Cloning one line inside its quote copies its SortOrder, so the copy ties with its source [T14].
- **What sets the displayed order.** The sort field is fixed: `SortOrder` for quote lines and groups, `LineNumber` for order
  products, with no admin setting [Platform behaviour, traced]. Lines with no SortOrder show in creation order, and bundle
  children stay under their root whatever their own value. A before-save flow that set SortOrder on line create changed the
  displayed order without making the quote stale, and Create Order copied the values to `OrderItem.LineNumber` [T14]. Sorting by a
  column header changes only the view, not SortOrder [Platform behaviour, traced].

## 4. Custom fields on lines (survive save, Place and copy to order)

- A custom QuoteLineItem field survived STLE save and Place with: a context attribute, a tag, Quote and
  Order mappings (`QuoteEntitiesMapping`, `OrderEntitiesMapping`), hydration rows, and an `OrderItem` field.
  The Quote binding is presumably what a quote-only save needs [inferred]; the Order mapping with an `sObjectField` and the
  `OrderItem` field are what carry the value into an order (a shipped Order mapping with no
  `sObjectField` makes the attribute resolvable but leaves its value empty on Order output; see
  [context-service](../../context-service/SKILL.md)). [Open: whether a quote-only save works without the Order
  half was not isolated.]
  Unmapped line fields are silently dropped by PST and not copied quote-to-order; a value set by DML survives
  [T15] (`../../context-service/SKILL.md`). One unmapped Quote header field was kept by a Place PATCH
  (`../../rlm-business-apis/references/measured-api-recipes.md`).
- A QuoteLineItem validation rule that reads the account must use `Quote.QuoteAccount` (`Quote.Account` does not
  compile). Help says a formula can't span a derived lookup, and names `Quote.AccountId` and
  `QuoteLineItem.ParentQuoteLineItemId` [Help: ind.qocal_view_and_edit_quotes]. Measured: a formula that spans `ParentQuoteLineItem` fails to
  deploy ([`full-term-value.md`](../../pricing-setup/examples/full-term-value.md)), and a validation rule couldn't read the parent line's Id to tell
  a bundle child from a standalone line ([`selling-models-and-lifecycle.md`](../../product-catalog-modeling/references/selling-models-and-lifecycle.md)).
  A span through `QuoteAccount` works: the
  approvals bundle ships `QuoteAccount.Name` [Repo: unpackaged/post_approvals/objects/Quote/fields/RLM_Account_Name__c.field-meta.xml].
  One failing line fails the whole Place call and, for the validation-rule failure measured, leaves a header with no lines [T15]; which refusals leave a header is in `../../rlm-business-apis/references/measured-api-recipes.md` and, for validation-rule failures, `../../rlm-business-apis/SKILL.md` (Place failures and line dates).
- **Attribute as a column.** The prehook (primary) or an async flow copies an attribute to a custom line field
  that the Display Column shows. An async flow write flags the quote `TransactionIncomplete`, which blocks
  Create Order until a reprice; Refresh clears the flag [T15] [T16].
- **Header-to-line dates.** A before-save Flow on QuoteLineItem create may overwrite line dates; guard with
  "start within one day of today" because the configurator stamps UTC-offset dates. Reprice All is needed when
  the term length changes. Direct writes mark the quote incomplete; the in-save Flow does not show the banner.
  With PST, send Force pricing with `EndDate` null and the term; a rejected PST sets the quote to
  `PriceCalculationFailed` [T15] [T16].

## 5. Row actions, filters, badges, import

- **Filters.** The filter field list lacks Quote Action. `Quantity > 0` hides standalone one-time renewal
  lines but not bundle children [T15].
- **ARC badges** (Amend, Cancel, Add only; no Renew badge) appear on amendment lines only; Hide Badges is
  per view; the first column clips them. A `QuoteAction` formula column shows the action for other lines [T15] [T16].
- **Row menu.** Cancel Line Item is gated on Communications; the non-Comms row menu lacks it. 266 adds admin custom
  actions (stories closed in 266)
  [Open: whether a line-level custom action fills the row-menu slot on a 266 org].
- **Bulk edit** is columns only (no attribute columns). Add Assets does not create covered-asset lines on an
  initial-sale quote [T16].
- **Export.** There is none. Use a quote-lines report: a custom report type (Quotes with Quote Line Items),
  parent and group formula fields, an all-time date filter, and a Quote button passing `fv0` = the quote Id.
  `QuoteLinePriceAdjustment` cannot be joined to a line in a custom report type and `TotalAdjustmentAmount`
  is not a reportable line column; a Quote to Quote Line Items type works for custom formula-output fields [T16].
- **Import Lines.** Reachable by URL `/flow/transactionManagement/ImpQuotLineItm`; maps SalesPrice and
  Discount; adds lines only; comma-only CSV; root-only (child rows become separate lines); a silent fallback
  on 264; rules may not fire after import. A non-admin sees errors and `ProductName` keying matters;
  `doesGenAllFailedRecords` stays false in the repo DPE [T15] [T16] (`import-lines-and-refresh.md`).
- **Header adjustment.** The banner is unconditional; four Quote and Order fields hold it; exclusivity is
  platform-enforced; the action also sits in the page actions menu; saving the record does not reprice [T16].
- **Net Unit Price popover.** A blank Net Unit Price on a detail-priced line can still open a truncated
  popover; a line with no own reference opens nothing [T16].
- **Re-validate** a quote: a header-only Place, or a no-op line write plus the banner's Refresh. Run Config
  Rules does not save; Apex wrote no error log. Account edits raise no banner [T16].
- **View Options picker.** Stacked dropdowns; unavailable options grey at 0.5 opacity but stay clickable and
  the picker silently switches to the closest variant with no message. An inactive price book entry does not
  remove a variation from the picker [T16].
- **Cost exposure.** The STLE hover shows "Get unit cost from cost book" (unit cost) to rep-profile users; check
  field and object access if cost or margin must stay hidden [T16].
- **Formula columns.** `IMAGE()` renders in the grid but shows raw markup in the Transaction Summary; text
  formulas are parsed as HTML [T16].

## 6. Auto-refresh and commit user

The summary and grid auto-refresh only for changes committed by the viewing user. A PE-triggered flow commits
as Automated Process and does not refresh. The rule filters on the commit user and uses event allocation. In the measured run a rep with Read and
Edit on Quote and no View All got no refresh, and the same rep refreshed once View All on Quote (which
needs View All on Opportunity) was added; that grant bypasses record sharing, so add it only for users who
need the refresh, and the setup guide lists no such requirement [Open: whether sharing-based access suffices]. To refresh from automation, call PST from an Apex invocable (the standard flow action is for Agentforce quoting flows only) in the viewing user's context, or use Refresh. A change-data-capture logger shows the commit user [T15] [T16]
(`page-configuration.md` section 7).

## 7. Configurator flow per product

- **Per-product flow** (a runbook): clone the configurator flow through a Tooling `Flow` create, activate it,
  register a `ProductConfigurationFlow`, assign with `ProductConfigFlowAssignment` (`PrimaryConfiguratorFlow`).
  A nested bundle uses the root's flow; the root's flow wins on drill-in [T15] [T16].
- **Instant Pricing default** is the Data Manager property `isInstantPricingEnabled`; the out-of-box default is
  off (Help calls it `instantPricing`) [T15].
- **Flow properties** (`areMessagesFixed`, `layoutMode`, header slot and the rest): see
  `../../constraint-models/references/configurator-ui-and-flows.md` → Flow properties. A Product Header component has no
  field-list property; root context fields need a custom LWC (`../../lwc-authoring/SKILL.md`) [T16].
- **SKU swap** through `PlaceSalesTransactionExecutor`: DELETE plus POST. Every line needs `PeriodBoundary` or
  the call fails with `INVALID_PERIOD_BOUNDARY`. A Place PATCH needs the Quote record in the graph. A quote
  placed before the decision tables refreshed prices the root 0 [T16].
- **Line identity.** Re-adding a deleted child through the API with the original line Id keeps the Id,
  discount and manual fields [T15] (`../../constraint-models/SKILL.md`).
