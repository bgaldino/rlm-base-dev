# Browsing and Qualification Changes

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when changing how reps browse, or which products they may see, by deploy, in Setup or in a
> flow: a copy of the browse flow, Product Discovery Settings, a qualification procedure, or the product list on another object. What each choice
> does, and its measured results: [`discovery-and-clone.md`](../../product-catalog-modeling/references/discovery-and-clone.md). Source tags follow
> [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md).

## How each step is made

| Step | How |
|---|---|
| A copy of the browse flow, with its component properties | Deployable `Flow` metadata. **View Product Prices** is the input `displayPrice` on its `runtime_revenue_products:prdLstContainer` component. This repo's flow does not set it, so add it to the copy to turn prices off |
| **Run Qualification Procedure** on that component | An input in the same flow, `enableQualification`. Flow Builder shows it on by default, and this repo's flow does not set it |
| The selected flow, the selected procedure, qualification on or off | Deployable settings: [Select the flow and the procedure](#select-the-flow-and-the-procedure). Setup works too |
| Default Catalog | The `configure_product_discovery_settings` task. The settings field holds a record id, so a file with a fixed value does not carry over to another org; the task finds the id by the catalog's name, deploys that one field and reads the settings back. A name in that field also deploys, but leaves no default catalog |
| Price Book Filtering, Product Catalog Management Cache, List Price from Cache, Partial Search, Index and Search | The same task, one option each. A run turns on only those you ask for and never turns one off: use Setup for that, though Index and Search may not stay off [Repo: `datasets/search_index/README.md`]. `index_and_search` turns on Partial Search too. The org refuses Index and Search while it has no active index ("No Active Snapshot Present" [Measured: 2026-12-26, 264, scratch, one org]), so on such an org first run `rebuild_search_index`, then `wait_for_search_index`; a build does both itself. None of the five is a settings field: the retrieved settings were the same before and after each was turned on [Measured: 2026-12-28, 264, Enterprise default build]. The task checks that on each run that turns one on |

**Every run of that task also sets the Default Catalog**, to `QuantumBit Software` unless you pass `-o default_catalog "<your catalog>"`, even when you only want a toggle
[Repo: `cumulusci.yml`, `tasks/rlm_configure_product_discovery_settings.py`]. In an org with another default catalog, name yours or use Setup.

The two input names, the default and the catalog id were read on an org, and a flow copy with `displayPrice` false was deployed and used
[Measured: 2026-12-24, 264, Enterprise default build].

## Select the flow and the procedure

The build already selects this repo's flow and procedure. To select your own, deploy a settings file with only those fields. It changes the fields it
names; in the measured runs every other retrieved field, the Default Catalog and four of the five toggles above stayed as they were, and Index and Search
was not tried ([details](#after-any-of-these-changes)).

1. **Check that both exist and are active.** A deploy accepts a name that does not exist, with no error: the build's only settings deploy that
   names this repo's flow and procedure succeeded before either was created, and the org holds both names [Measured: 2026-12-24, 264, Enterprise default build]. The flow query must return one row, the
   procedure query at least one, and the third, on the row whose name is the procedure's API name, the context definition that
   Product Discovery Settings selects:

   ```bash
   sf data query --target-org <sf_alias_or_username> -q "SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = '<flow_api_name>' AND IsActive = true"
   sf data query --target-org <sf_alias_or_username> -q "SELECT ExpressionSet.ApiName, VersionNumber, Rank, StartDateTime, EndDateTime, CreatedDate FROM ExpressionSetVersion WHERE ExpressionSet.Name = '<procedure_label>' AND ExpressionSet.UsageType = 'ProductQualification' AND IsActive = true"
   sf data query --target-org <sf_alias_or_username> -q "SELECT ExpressionSetDefinition.DeveloperName, ContextDefinitionApiName FROM ExpressionSetDefinitionContextDefinition WHERE ExpressionSetDefinition.MasterLabel = '<procedure_label>'"
   ```

   The `UsageType` filter keeps out a pricing or category procedure with that label; only a Product Qualification procedure can be selected in Setup. With several
   active versions, the highest `Rank` among those whose dates cover now runs, or the earliest created when none has a `Rank` [Repo: `skills/expression-sets/references/toolkit-scripts.md`]; check that it is yours.
   The procedure must use the context definition selected on the settings page [Help: `ind.qocal_set_up_product_discovery`]: `prodDiscBrowseContextDefOrgValue` in the retrieve
   of step 2, `RLM_ProductDiscoveryContext` in this repo.
2. **Save the current values** with the retrieve under [What a command can read back](#after-any-of-these-changes), so you can put every field you change back by repeating steps 3 to 5 with its saved value. Use a different
   `<tmp>` folder for each retrieve, so the second does not replace the first. If no procedure was selected before, there is no value to deploy back, and clearing the
   procedure in Setup saves nothing: the way back is to turn qualification off, in Setup or with `<prodDiscQualEnabledOrgValue>false</prodDiscQualEnabledOrgValue>` in the file.
3. **Write two files** in a new folder outside the repo's package folders. The flow goes in by API name, the procedure by label.

   `<dir>/package.xml`:

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <Package xmlns="http://soap.sforce.com/2006/04/metadata">
       <types><members>ProductDiscovery</members><name>Settings</name></types>
       <version>68.0</version>
   </Package>
   ```

   `<dir>/settings/ProductDiscovery.settings`:

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <ProductDiscoverySettings xmlns="http://soap.sforce.com/2006/04/metadata">
       <discoverProductsFlowNameOrgValue>YOUR_FLOW_API_NAME</discoverProductsFlowNameOrgValue>
       <prodDiscQualificationOrgValue>YOUR PROCEDURE LABEL</prodDiscQualificationOrgValue>
   </ProductDiscoverySettings>
   ```

   Leave out a field you don't want to change. If qualification is off, add `<prodDiscQualEnabledOrgValue>true</prodDiscQualEnabledOrgValue>`.
4. **Deploy:** `sf project deploy start --metadata-dir <dir> --wait 10 --target-org <sf_alias_or_username>`.
5. **Read back:** retrieve again and compare each field in your file with it, and every other field with step 2, then open Browse Catalogs
   ([after any of these changes](#after-any-of-these-changes)). The toggles with no settings field are not in the file; check those in Setup.

**A rebuild step undoes it.** Rerunning `deploy_pre` (or `deploy_post_tso` on a template build) deploys this repo's own settings file, which names its flow and
procedure and turns qualification on, so your selections are replaced. Deploy your file again afterwards, or change the values in the repo's file (both files for a template build) in your own fork.
[Repo: `unpackaged/pre/2_settings/ProductDiscovery.settings-meta.xml`, `unpackaged/post_tso/settings/ProductDiscovery.settings-meta.xml`]

## After any of these changes

Each changes the org. Wait for: a decision table refresh when qualification rows changed (see **Data changes need a refresh** in
[Product qualification rules](../../product-catalog-modeling/references/discovery-and-clone.md#product-qualification-rules)).
After changing the selected flow, clear cached page data: prices came back after that when the original flow was restored, so do the same the other way [inferred].
Then open the setting again, open Browse Catalogs and compare what it lists and shows, prices included, with what you intended.

What a command can read back:

- **The selections:** `sf project retrieve start -m Settings:ProductDiscovery --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`, then
  open `<tmp>/unpackaged/unpackaged/settings/ProductDiscovery.settings` (`unpackaged` twice, and not the `.settings-meta.xml` name this repo uses) and
  compare `discoverProductsFlowNameOrgValue` (the custom flow), `prodDiscQualificationOrgValue` (the qualification procedure) and
  `prodDiscQualEnabledOrgValue` (qualification on or off) with what you selected [Dev guide: `meta-productdiscoverysettings`]. This repo's own values are in
  `unpackaged/pre/2_settings/ProductDiscovery.settings-meta.xml`: the flow by API name, the procedure by label.
  The three values matched the Setup page on an org that held the shipped selections; the page shows the flow's label, not its API name
  [Measured: 2026-12-24, 264, Enterprise default build]. Keep `--target-metadata-dir`: without it, the retrieve in a copy of
  this repo's folder layout was refused as a conflict with a local copy of that settings file (same day and org).
  - **After `configure_product_discovery_settings` failed or was stopped:** compare every field with the ones the task logged before its change, before you run it again.
    A rerun may find the catalog set and pass without comparing the other fields [Repo: `tasks/rlm_configure_product_discovery_settings.py`].
  - **After a change:** a different flow and a different procedure, each selected by deploy and then by hand in Setup, showed in the retrieve and on the page
    after a reload. The same deploy run again changed nothing, and a deploy that turned qualification off
    showed in both too. Browse Catalogs on a quote used the selected flow: prices were hidden with a copy that
    turns them off and shown with this repo's flow [Measured: 2026-12-24, 264, Enterprise default build]. [Open: select a procedure with different rules and compare which products Browse Catalogs lists]
  - **Read the flow from the retrieve, not the page.** With the standard flow (`revenue_products__DiscoverProducts`) stored while another active flow overrides it,
    the page showed an empty flow name (same org).
  - **Clearing a selection in Setup:** clearing the flow saves at once and stores the standard flow; with another flow overriding it, the page then shows no name, as above. Clearing the
    procedure saves nothing until you pick another; after a reload the old one is back (same org). To stop qualification, turn it off instead.
  - **A partial deploy** changes only the fields it names. With Price Book Filtering, Product Catalog Management Cache, List Price from Cache and Partial Search turned on,
    a file holding only the flow, and then this repo's own file, left all four on and the Default Catalog in place (same org). Index and Search was not turned
    on, so whether it survives is not measured.
- **The flow and the procedure are active:** run the first two queries in [step 1](#select-the-flow-and-the-procedure) again. The flow returns one row, and the procedure version
  that runs is the one you activated. `ExpressionSet.Name` holds the label that the settings file uses. Both returned one row for this repo's flow and procedure
  [Measured: 2026-12-24, 264, Enterprise default build].

What reps see is not in any of these. If nobody opens Browse Catalogs, report that part as "unverified: human must read back".

## Hide prices in Browse Catalogs

1. Save a copy of the shipped Discover Products flow (`RLM_DiscoverProducts` in this repo).
2. On the product list screen component, turn off **View Product Prices**. To hide the quote-line
   panel's amounts too, turn off **View Line Item Price** and **View Total Price**.
3. Remove the flow override link from the copy (one override per standard flow), activate it, and
   select it: [by deploy](#select-the-flow-and-the-procedure), or under Product Discovery Settings, Select a Custom Flow.

A copy with these properties off was selected and its effect measured [Measured: 2026-11-26, 264, scratch]. What the reps then see, and the trade-offs: [measured results](../../product-catalog-modeling/references/discovery-and-clone.md#browse-catalogs-prices-and-selling-model-choice).

## Add fields to a custom browse flow

Additional fields in a flow are a Text collection of `Product2.<field>` names passed to the
component. [Help: `ind.product_catalog_example_create_custom_flow_for_browsing_and_adding_products`]
Only one override per standard flow is allowed, so remove `overriddenFlow` when you copy a shipped
flow. [Measured: 2026-11-26, 264, scratch]

How the fields render: [Product Discovery component properties](../../product-catalog-modeling/references/discovery-and-clone.md#product-discovery-component-properties).

## Browse products on another object

On other objects, such as an opportunity, put the Product List Page in a custom component, subscribe to the `productDiscovery_notification` message
channel and write the records yourself. [Help: `ind.product_catalog_example_create_custom_flow_for_browsing_and_adding_products`]
Set its target object (**Add Products To**) to None, since it accepts only Quote, Order or None [Platform behaviour, traced], and give it a
**Custom Action Label**. [Help: `ind.product_catalog_product_discovery_component_properties`] [Open: run it on an opportunity page: do products list,
does the message carry product and price book entry ids; control: the same component on a quote]

## Run a qualification procedure

- **Build and test:** the criteria objects, context definition, decision tables and procedure are listed in
  [Product qualification rules](../../product-catalog-modeling/references/discovery-and-clone.md#product-qualification-rules); test with Simulate, then activate.
  [Help: `ind.product_catalog_qualification_rules`, `ind.product_catalog_simulate_and_activate_a_qualification_rule_procedure`]
- **Setup order:** select the procedure under Product Discovery Settings (org-wide, or [by deploy](#select-the-flow-and-the-procedure)) and keep **Run qualification
  procedure** on in the component ([how each step is made](#how-each-step-is-made)). Only Product Qualification procedures are listed there; Category Qualification procedures are not supported, so put category-level elements inside a Product Qualification procedure. [Help: `ind.qocal_set_up_product_discovery`] [Help: `ind.product_catalog_product_discovery_component_properties`]
- For rules that read a quote field, turn off **Show product quick add** [inferred]
  ([why](../../product-catalog-modeling/references/discovery-and-clone.md#product-qualification-rules)). [Open: a rule keyed on a quote field: compare Quick Add with Browse Catalogs]
