---
name: transaction-line-editor
description: >-
  Configure and use the Revenue Cloud Transaction Line Editor and Sales Transaction Line
  Editor (STLE) on quote and order record pages: display columns, the Adjustment Type
  column, line groups, header action buttons (Reprice All, Create Ramp Schedule, Manage
  Header Adjustment and the rest), Browse Catalogs, Instant Pricing, Transaction Summary auto-refresh,
  configuring a bundle from a line, and what amendment, renewal and cancellation lines show.
  Use when changing the line editor on a page in this repo (templates/flexipages and the UX
  assembler, never unpackaged/post_ux), preparing or debugging a demo in the line editor or
  configurator, or explaining why a line shows blank prices, reset attributes or a doubled
  header discount. Use ramped-quotes for group-ramp builds, pricing-procedures for pricing
  elements, and repo-integration for the assembler itself.
metadata:
  area: transactions
  title: "Transaction Line Editor"
  router: "Configure or use the quote/order **line editor** (columns, Adjustment Type, groups, action buttons, Instant Pricing, auto-refresh, configure from a line, amendment lines)"
  version: "1.0.0"
  writes_org: "true"
---

# Transaction Line Editor — Configure and Use the Quote and Order Line Editor

The line editor is the grid on a quote or order record page where reps add, configure,
group, discount and price lines. This skill covers how an admin configures it in Lightning
App Builder, how this repo ships that configuration through `templates/flexipages/`, and how
the editor and the configurator behave at run time on 264, including behaviour measured
on demo orgs that the Help does not describe. Any agent can read it; it assumes no org
access.

Two components exist. The **Sales Transaction Line Editor (STLE)** is the one Salesforce
recommends; the older **Transaction Line Editor (TLE)** "remains available" but is "no
longer being enhanced" [Help: ind.qocal_customize_transaction_line_editor]. Help uses
"line editor" for both; so does this skill unless a rule applies to only one.

**Source tags.** `[Help: <article>]` is the 264 Help snapshot,
`docs/salesforce/264/help/articles/<article>.htm.md`. `[Dev guide: <article>]` is the sibling `dev-guide/` snapshot.
`[Repo: <file>]` is this repository. `[Measured: <date>, 264, demo org]` is behaviour observed on a 264
demo org; `[Measured: <date>, 264, scratch]` is a scratch org whose build history was not recorded; `[Measured: <date>, 264, fresh ent-sb0 scratch org]` on a scratch org freshly built from
this repo with the `ent-sb0` shape; `[Measured: <date>, 264, ent-sb0 harness build]` on a scratch org built by the build harness on that shape. `[Platform behaviour, traced]` is a platform mechanism read in source, `[Platform behaviour, traced in part]` a mechanism read in source whose scope, path or consequence is not established, `[Core: <source>]` a mechanism read in core source or a Setup label read from an org, and `[Open: <the check that would settle it>]` a claim only a live org can settle.
Ground new claims with [`revenue-cloud-docs`](../revenue-cloud-docs/SKILL.md).

## Quick Rules

1. **Change the page in `templates/flexipages/`, then assemble.** The quote and order pages are
   `templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml` and
   `RLM_Order_Record_Page.flexipage-meta.xml`; `unpackaged/post_ux/` is generated output
   (AGENTS.md DO NOT 1) [Repo: .cursor/skills/repo-integration/ux-assembly-retrieve.md].
   For a feature-gated column use a patch in `templates/flexipages/patches/<feature>/`:
   `add_sales_txn_line_editor_field`, or the older `add_display_field`, which appends to the page's
   first `displayFields` list (see [`page-configuration.md`](page-configuration.md)).
2. **Use the STLE.** Group ramps and *Instant Pricing Active by Default* work only in the STLE
   [Help: ind.qocal_set_up_ramp_deals_for_groups, ind.qocal_turn_on_quote_and_order_capture].
   Both repo pages use the `runtime_rca:salesTxnLineTable` component [Repo: both page templates].
3. **Add every custom column field to the sales transaction context definition.** Without it,
   edits to that field in the editor are not saved [Help: ind.qocal_select_fields_for_the_line_editor].
   Use [`context-service`](../context-service/SKILL.md).
4. **Put only editable currency or percent fields in the Adjustment Type column.** A read-only or
   calculated field causes pricing errors; Start Date or End Date can reset ramped line dates
   [Help: ind.qocal_adjustment_type_column].
5. **Reprice after anything that changed lines outside the editor.** API, Process Builder, trigger
   and manual field updates invalidate the pricing status and need Reprice All [Help:
   ind.qocal_limitations_for_using_quote_and_order_capture]. A header-only Place PATCH under System pricing, even of a
   field pricing reads, left the line prices unchanged until Reprice All [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]; a header-only PATCH with `pricingPref` `Force` did reprice (`runtime-behavior.md` section 4) [Measured: 2026-11-29, 264, fresh scratch]. Under System pricing, a graph-style Place request is priced
   only if it includes a line (or line attribute) record; a request carrying a context id is priced
   whenever lines exist (not measured). Reprice All uses Force pricing [Platform behaviour, traced].
   Reprice All re-runs pricing only; Refresh Prices also re-runs configuration and taxes [Help:
   ind.qocal_reprice_all_quotes_and_orders, ind.qocal_view_and_edit_quotes]. Don't reprice a
   lifecycle quote after its order is activated: renewal, amendment and cancellation lines are
   priced from the source asset's current state, and activation changes it [Platform behaviour,
   traced in part]. Measured once on a renewal quote: a full reprice (every line, pricing `Force`,
   configuration `Skip`; Reprice All sends the same pricing mode) after the order was activated set
   the renewal lines' totals and the quote total to 0 [Measured: 2026-11-12, 264, scratch]: each
   lot became a -lot/+lot pair netting 0, and the order and assets were unchanged. An activated cancellation quote
   also repriced to 0, and two amendment quotes did not change [Measured: 2026-11-26, 264, ent-sb0 harness build].
   Not measured on other amendment shapes, any ramped quote, or through the button; why the reprice
   returned 0 is not traced.
6. **Check the build before demoing an inline quantity edit on an amendment of a configured product.** With
   configuration rules on it reset the line's attributes to product defaults, and activation kept them on the asset
   [Measured: 2026-11-05, 264, demo org]; on a current build with the configurator node status present the attribute was
   kept [Measured: 2026-11-26, 264, ent-sb0 harness build] (see [cancel-swap-and-linking.md](../asset-lifecycle-changes/cancel-swap-and-linking.md#attribute-reset-on-amendment-not-reproduced)). Where it resets, change the quantity in the
   configurator.
7. **Header adjustments depend on the Discount Distribution Service (DDS) element; make sure only
   one DDS runs per pricing pass.** Help's setup puts a DDS element in the pricing procedure;
   the rep picks the type, value and distribution in Manage Header Adjustment, and pricing spreads
   it across the lines [Help: ind.qocal_header_adjustments_overview, ind.qocal_header_adjustments_use].
   Help allows one DDS per pricing procedure [Help: ind.pricing_discount_distribution_service_limits];
   the one-per-pass rule is this skill's conclusion from the doubling below. The repo's `RLM_DefaultPricingProcedure` has a DDS step, and so does `RLM_Price_Distribution_Procedure`,
   which the procedure plan runs. With the plan active and `skipOrgSttPricing` on, both ran and a 10%
   header discount came out at 19% [Measured: 2026-11, 264, demo org] [Repo: datasets/sfdmu/procedure-plans/README.md].
   Keep the plan inactive (the repo default) for header-adjustment demos.

## DO NOT

- **DO NOT** edit `unpackaged/post_ux/flexipages/RLM_Quote_Record_Page.flexipage-meta.xml` or the
  order page by hand; edit the template and run the assembler (AGENTS.md DO NOT 1).
- **DO NOT** reference a feature-gated custom field in the base page template's line editor
  columns. Base output deploys on every build and breaks deploy where the field doesn't exist;
  use that feature's patch file [Repo: .cursor/skills/repo-integration/ux-assembly-retrieve.md].
- **DO NOT** add read-only, formula or calculated fields (for example Total Adjustment) to the
  Adjustment Type column [Help: ind.qocal_adjustment_type_column].
- **DO NOT** edit Net Unit Price, Net Total Price, Total Adjustment Amount or Pricing Term Count
  in the editor when Salesforce Pricing is active [Help: ind.qocal_view_and_edit_quotes].
- **DO NOT** add or edit lines with the standard Quote Line Items or Order Products related-list
  buttons; Revenue Cloud doesn't support them [Help: ind.qocal_discover_and_configure_products].
- **DO NOT** expect admin-created custom actions in the header action picker; only built-in
  actions are available [Help: ind.qocal_action_button_group_important_considerations].
- **DO NOT** update `Calculation Status` by hand to unstick a transaction left in *Saving* while
  another recovery exists; retry with the Place Sales Transaction API. Help recommends a manual
  update only as a last resort, with the Edit Calculation Status on Quote and Order permission
  [Help: ind.qocal_differences_between_calculation_status_field_and_validation_result_field].
- **DO NOT** read a blank Sales Price or Net Unit Price on an amended parent line as a pricing
  failure until you check its detail rows and the line total (see [`runtime-behavior.md`](runtime-behavior.md)).

## Entry Conditions

| Task | Use this skill? | Instead / also |
|------|-----------------|----------------|
| Add, remove or reorder line editor columns, side panel or ramp-detail fields | Yes | [`page-configuration.md`](page-configuration.md); assembler mechanics in [`repo-integration`](../repo-integration/SKILL.md) |
| Arrange header action buttons or button groups | Yes | [`page-configuration.md`](page-configuration.md) |
| Turn on STLE and Transaction Summary auto-refresh | Yes | [`page-configuration.md`](page-configuration.md) |
| Rehearse or debug a demo in the editor or configurator | Yes | [`runtime-behavior.md`](runtime-behavior.md); click paths in [`qb-demo-script`](../qb-demo-script/SKILL.md) |
| Explain amendment, renewal or cancellation line display | Yes | [`runtime-behavior.md`](runtime-behavior.md); asset data in [`renewal-asset-creation`](../renewal-asset-creation/SKILL.md) |
| Build a group ramp (API or UI) and check uplift | No | [`ramped-quotes`](../ramped-quotes/SKILL.md), `ramped-quotes/ui-group-ramp.md` |
| Fix a wrong price, DDS or header-distribution procedure | No | [`pricing-procedures`](../pricing-procedures/SKILL.md), [`pricing-setup`](../pricing-setup/SKILL.md) |
| Change bundle rules or why the configurator rejects a choice | No | [`constraint-models`](../constraint-models/SKILL.md) |
| Write or fix a Robot keyword that drives the editor | Partly | [`robot-testing`](../robot-testing/SKILL.md); live verification is required (AGENTS.md DO NOT 9) |
| Capture page edits made in an org back into templates | No | `repo-integration/ux-assembly-retrieve.md` (`ux_tool.py capture-drift`, `apply-drift`) |

## Discovery

Find what a page and an org use before changing anything; the repo snapshot below will age.

```bash
# Line editor components and their properties in the templates
grep -n "salesTxnLineTable\|progressIndicator\|transactionSummary" templates/flexipages/base/RLM_*_Record_Page.flexipage-meta.xml
# Patch files that touch the quote or order page, per feature flag
ls templates/flexipages/patches/*/RLM_{Quote,Order}_Record_Page.yml
# Revenue Settings the build deploys (groups, delta pricing, instant pricing default, skipOrgSttPricing)
cat unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml
# What the org has now: retrieve and diff against the templates
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>
```

**What this repo ships today** (snapshot, 2026-11-10) [Repo: the two page templates]:

| Page | Line editor tab | Components in the tab | Line editor properties set |
|------|-----------------|-----------------------|----------------------------|
| Quote | `Quote Lines` (active tab) | Progress Indicator, STLE, Transaction Summary | `displayFields` (14 in the template), `adjustmentTypeFields` (Discount Amount, Discount), `sidepanelDetailFields`, `viewRampDetailFields`, `groupRampFields`, `enableQuickAdd`, `enableSidepanel` |
| Order | `Standard.Tab.transactionLines` | STLE, Transaction Summary (Progress Indicator is in the header region) | `enableQuickAdd`, `enableSidepanel` only; columns are the component defaults |

Neither page sets the line editor's header action buttons, so both use the default layout. One
patch touches the line editor: `patches/approvals/RLM_Quote_Record_Page.yml` adds
`QuoteLineItem.RLM_Approval__c` with `add_display_field`, gated on `quantumbit` and `approvals`
(both on by default), so a default build deploys 15 quote columns. The record-page highlights panel (`force_highlightsPanel`
`actionNames`), a separate component, carries `BrowseCatalog` on both pages and
`CreateRampSchedule` and `QuoteAdjustment` on the quote page.

## Sub-files

| File | Read when |
|------|-----------|
| [`page-configuration.md`](page-configuration.md) | Changing columns, custom group-field columns, the Adjustment Type column, side panel or ramp fields, action buttons, the Transaction Summary, the settings the editor depends on, or auto-refresh, in Lightning App Builder or in this repo's templates |
| [`import-lines-and-refresh.md`](import-lines-and-refresh.md) | Lines arrive outside the editor's save: Import Lines (what it skips), the refresh banner and Hide Price Refresh Notification, defaulting header dates or term to lines, read-only side-panel attributes, summary totals |
| [`runtime-behavior.md`](runtime-behavior.md) | Using the editor: Browse Catalogs, groups, Instant Pricing, Reprice All, header adjustments, configuring a bundle from a line, amendment, renewal and cancellation lines, filters, bulk edit, a product-line discount inside a bundle, and the measured demo traps |
| [`stle-measured-behaviour.md`](stle-measured-behaviour.md) | Scripting or debugging the STLE at run time: when Save appears, save errors, Quick Add and Browse Catalogs facts, groups and ordering, custom line fields that must survive Place, row actions, filters, badges, export and import limits, commit-user auto-refresh, per-product configurator flows |
| [`quoting-agent.md`](quoting-agent.md) | The Agentforce Revenue Quote Management agent: its actions (lifecycle quotes sit in a separate `QuoteLifecycleManagement` subagent), the 10-line request cap, one currency per quote, and a custom action over `PlaceSalesTransactionExecutor` |

## Open items (UI checks)

Each check below runs in the quote UI. Items 2 to 6 were run on 2026-11-29 and now carry a measurement, the legacy TLE readings (item 1's header and the halves of items 4 and 5) on a test copy of the quote page with the STLE swapped for the TLE at its component defaults (`runtime_revenue_foundation:transactionLineTable`, the name App Builder's palette gives it; reach the copy as in `robot-testing/live-ui-checks.md`); item 1 cannot run on the repo builds checked.

1. The run-time action cap (10 actions, 10 slots or 10 groups): the App Builder UI, stored names and
   header adjustment name are measured in `page-configuration.md` section 4. Import Lines appears only with Import Quote Line Items on in Revenue Settings [Help: ind.qocal_set_up_quote_line_item_import]. A repo build can show at most 10 applicable actions (8 measured, plus Estimate Taxes and Import Lines), so it cannot reach the cap [inferred]. Not runnable on the repo builds checked: none rendered Generate Clauses or the insurance Reprice All, so the check needs an org where either applies [Measured: 2026-11-29, 264, fresh scratch; the build's header showed the same applicable set in the STLE; the legacy TLE showed it less Create Ramp Schedule, with Expand All and Collapse All in More Options]. [Open: on such an org, turn on every applicable action, set each group's count to its action count, open group-edit mode and count the rendered buttons, Expand All and Collapse All excluded; more than 10 means no cap at 10]
2. Whether Reprice All validates configuration on 264: it did not in the measured cases (one rules-off bundle, one constraint rule).
   Measured on a bundle saved with rules off in violation of a constraint rule, then made stale by an API line
   edit: Reprice All repriced the lines, cleared the banner and `ValidationResult`, and showed the toast
   "The prices were refreshed and the configuration was validated.", but ran no rules: no line message and no error
   log. The banner's Refresh link on an identical quote showed the same toast and did run the rules: the root line
   got the rule's message (warning marker, "Your attention, please.") and an error-log row was written ("Invalid
   Configuration. Please see Configurator ErrorMessage for details."). Neither changed quantities or attributes
   [Measured: 2026-11-29, 264, fresh scratch]. The same kind of bundle, on a fresh quote with no outside edit (no banner): Reprice All re-saved the lines and showed the same toast, again with no line message, no error log and `ValidationResult` null [Measured: 2026-11-29, 264, fresh scratch]. [Open: place a bundle that breaks another kind of configuration rule with rules off, run Reprice All, and read for a line message and an error log]
   Reprice All's request shape is Force pricing with configuration skipped [Platform behaviour, traced]. The configurator validated with its Product Validation toggle on (as in the measured run): Configure on the same kind of bundle opened with "Errors (1)", the rule's message, and Save & Exit disabled; Cancel changed nothing and wrote no error log [Measured: 2026-11-29, 264, fresh scratch]. To validate, use the banner's Refresh or the configurator with Product Validation on (Help: with it on, the rules run on every change in the product selection; Validate runs them manually [Help: ind.product_configurator_product_validation_enable]).
3. How renewal and cancellation lines display in the STLE. Measured on a renewal and a cancellation quote built from one-line Term Annual assets: each showed one line and no
   detail rows; the renewal line had no expand control. The renewal line showed quantity 1, the renewal term's dates, the list price and
   the net and total from its detail; Sales Price and Net Unit Price were blank, because the parent line's unit
   prices are null and the price sits on `QuoteLineDetail`. The cancellation line showed quantity -1, the cancellation
   date to the asset end, the list price, blank Sales and Net Unit Price, and the prorated credit as a negative Net
   Total and Total. The renewal's summary showed the difference between list and the carried net price as a
   Discount percentage [Measured: 2026-11-29, 264, fresh scratch]. Read unit prices for these quotes from
   `QuoteLineDetail`, not from the grid's Net Unit Price column [inferred]. Amendment lines were measured earlier (`runtime-behavior.md` section 7).
4. Whether bundle child lines can be moved with **Move Selected Items**.
   Measured in the STLE: Move Selected Items (in the overflow menu beside Ungroup on a grouped quote) refuses a selected bundle
   child: "Child lines cannot be selected when moving lines." Selecting the bundle root opens "Move Items to Group";
   after Move Items and Save, the root and all its children landed in the chosen group, and the source group was left
   empty [Measured: 2026-11-29, 264, fresh scratch]. A bundle therefore moves as a whole, from its root [inferred].
   Selecting children and bulk editing them in the STLE was measured earlier: an Adjustment Type edit went to every selected child [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] (see `runtime-behavior.md` section 2).
   The legacy TLE behaved the same: a ticked child line got "Child lines cannot be selected when moving lines.", and a ticked root moved with all its children after Move Items and Save. Its Move Items to Group picker listed only the groups [Measured: 2026-11-29, 264, fresh scratch].
5. How filters and Group By treat bundle child lines.
   Measured: the STLE column search (Expand Search, Equals) on a bundle child's product name returned the whole bundle in its
   group: the root and every child, the non-matching children included. The same search on a top-level line's name
   returned only that line [Measured: 2026-11-29, 264, fresh scratch]. Child lines are therefore reachable by the column
   filter, through their bundle, not individually, unlike Help's statement that filtering excludes child items [inferred].
   STLE Advanced Filters did the same: `[Product ID] Product Name` equals a child-only product, or `List Price` equals a child-only price, showed the group, the root and every child; `List Price` equals a top-level line's price showed only that line [Measured: 2026-11-29, 264, fresh scratch].
   Predefined filters: with a child carrying a saved warning (`ValidationResult` Warning set by API, marker on the row), Errored Lines showed no rows. With an unsaved child row error (a 150% discount), choosing Errored Lines first asked to discard unsaved changes, so the filter never saw the error [Measured: 2026-11-29, 264, fresh scratch]. [Open: save an error on a child line only, choose Errored Lines, and read which rows show]
   Group By (legacy TLE): of the component's default columns, only Billing Frequency's header menu offered Group By. On a quote that already had groups it changed nothing visible. On an ungrouped quote it made one group per value, named "Billing Frequency: <value>", saved as Quote Line Group records on Save; the bundle's children stayed under their root in the root's group (blank), including a child whose own value was Annual [Measured: 2026-11-29, 264, fresh scratch].
6. Whether a discount entered on a group row reaches bundle child lines in that group.
   Measured: a group created with Discount 10 in the same Place request as its lines copied 10 into every line's own Discount, bundle children
   and root included, and each line priced 10% off like the non-bundle control. A later Place PATCH of the group's
   Discount (Force or System pricing) saved on the group and changed no line, bundle or not [Measured: 2026-11-29,
   264, fresh scratch]. Through the Place API the group value is therefore a default copied at line creation, not a discount the pricing
   procedure applies [inferred].
   The earlier API check (3899 to 3509.1 on a non-bundle line [Measured: 2026-11-28, 264, scratch org built from main], [`../pricing-procedures/elements/price-propagation.md`](../pricing-procedures/elements/price-propagation.md)) did not record whether the group carried the discount at line creation or got it by a later PATCH; the 2026-11-29 results suggest the former [inferred].
   An STLE edit does copy it to existing lines. With `QuoteLineItem.QuoteLineGroup.Discount[QuoteLineGroup]` added to Display Columns and to `adjustmentTypeFields` on a test page, a group row's Adjustment Type cell offered one type, Discount. Entering 10 on a group holding a bundle and a non-bundle line put 10% on every line of that group at once (root, children and the non-bundle line, with Instant Pricing on; off was not measured), and Save stored `Discount` 10 on the group and on each of those lines, priced 10% off; the other group's line was unchanged [Measured: 2026-11-29, 264, fresh scratch]. No line carried its own discount before the edit. [Open: set a discount on one line of a group, then edit the group's Discount in the STLE, save, and read that line's Discount]

## Examples

**Add a feature-gated custom column to the quote line editor.** The field
`QuoteLineItem.RLM_Example__c` ships only with flag `example`. Add it to the sales transaction
context definition (`context-service`), then create or extend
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

**A rep says the amendment line lost its price.** After a UI quantity edit on an amendment line,
Sales Price and Net Unit Price are blank on the parent and the price sits on detail rows (for
example +2 and −1 at the unit price) while the line total is right [Measured: 2026-11, 264, demo org].
Check the detail rows and the total before treating it as a pricing fault.

**Prepare a header-discount demo.** Confirm Header Adjustments is on, the active pricing procedure has
one DDS step (the repo's default procedure does), and the quote procedure plan is inactive (repo
default). Apply the discount from Manage Header Adjustment, then click Reprice All,
which Help requires where Delta Pricing is on (Help:
`ind.qocal_use_delta_pricing_for_quotes_and_orders`; every repo build enables it, and it applies
only when all its conditions hold, see [runtime and
observability](../pricing-procedures/runtime-and-observability.md#delta-pricing))
[Help: ind.qocal_header_adjustments_use] [Repo: unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml].

## Validation Checks

For a page change:

```bash
cci task run assemble_and_deploy_ux -o deploy false        # assembly succeeds locally
git diff --stat -- templates/flexipages unpackaged/post_ux # only the pages you meant to change
python -m pytest tests/test_ux_tool.py -q                  # assembler and patch-op tests
python scripts/ai/pr_gate.py --base origin/main
```

Also check:

- `unpackaged/post_ux/` was regenerated by the assembler, at the committed default flags, not
  edited (`assembly_manifest.json` `feature_flags`).
- Every new custom column is in the sales transaction context definition.
- No gated field appears in a base template (`grep` the field name across `templates/flexipages/base/`).
- After deploying to a scratch org, open a quote and an order and confirm the columns, buttons and
  Transaction Summary render; a Robot change that depends on them needs a live run.

For this skill: `python scripts/ai/analyze_agent_tooling.py check` and
`python scripts/ai/skill_manifest.py --check`.

### Org read-back

- **Page deploy** (`assemble_and_deploy_ux` with deploy on, `ux_tool.py deploy`). Wait for: none
  (the deploy is synchronous; Lightning may still serve the old layout from its cache, see
  `page-configuration.md` Cache trap). Retrieve into a scratch directory so the assembled output
  is not overwritten:
  `python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias_or_username> --output-path <scratch_dir> --fail-on-drift`.
  Copy the deploy's `assembly_manifest.json` (from its output path, default `unpackaged/post_ux/`) into
  `<scratch_dir>` first, or pass the same `--flag NAME=VALUE`s: the tool reads the flags only from
  `<output-path>/assembly_manifest.json`, and without it uses the defaults, so a non-default build
  reports false drift or a false pass. It compares each page's `flexiPageRegions` with its template
  assembled at those flags, and a page on only one side is drift. Exit 0 means no drift, 1 drift, 2 an
  error; `<scratch_dir>/drift_report.json` names each page and region as added, removed, changed or
  moved. Expect none on the pages you changed. A builder save adds properties such as
  `isAutoAdvanceToNextWorkItem`, which show as a changed region. A column or button that is in the XML but does not render is not covered: open a quote and
  an order.
- **Context mapping for a group column** (insert-only, `page-configuration.md` section 8). Wait for:
  none. Run `python scripts/context_service/definition/describe_context.py --target-org <sf_alias_or_username> --developer-name <definition>`
  and expect the new mapping present and every existing mapping unchanged.
- **Place PATCH or record edits** made while debugging (`runtime-behavior.md`). Wait for: pricing and
  save settle after the response, so poll `Quote.CalculationStatus` as `rlm-business-apis` -> **Org
  read-back** (Place) prescribes, with its stop values. Under System pricing a header-only graph PATCH
  does not reprice the lines until Reprice All, so a stale price after one is not a failed write. A
  request that carries a line or line attribute record is priced, but where Delta Pricing applies which
  lines it moves is not traced (a measured ramp PATCH of one line re-applied the uplift to every line),
  so reprice with `Force` or Reprice All before judging a price on a line you did not send. Query
  `SELECT Id, Quantity, NetUnitPrice FROM QuoteLineItem WHERE QuoteId = '<id>'` and compare with the
  request body: the line count unchanged, and each PATCHed field equal to the value sent.
