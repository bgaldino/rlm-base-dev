# Browsing and Qualification Changes Made in Setup

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when a person changes how reps browse, or which products they may see, in Setup or in a
> flow: a copy of the browse flow, Product Discovery Settings, a qualification procedure, or the product list on another object. What each choice
> does, and its measured results: [`discovery-and-clone.md`](../../product-catalog-modeling/references/discovery-and-clone.md). Source tags follow
> [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md). The steps below moved from `product-catalog-modeling`.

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
  - **After a change:** the retrieve returned the new values after a deploy that changed the flow and turned qualification off, and after a flow picked by hand
    in Setup [Measured: 2026-12-24, 264, Enterprise default build]. [Open: select a different qualification procedure, retrieve again and compare]
  - **Read the flow from the retrieve, not the page.** With the standard flow (`revenue_products__DiscoverProducts`) stored while another active flow overrides it,
    the page showed an empty flow name (same run). What an empty flow selection stores is not measured.
  - **A partial deploy:** a settings file holding only the flow and the qualification on/off field left every other retrieved field unchanged, the Default Catalog
    included (same run). The Index and Search, Price Book Filtering, PCM Cache and List Price from Cache toggles were off, so whether they survive one when on is not measured.
- **The flow is active:** `SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = '<flow>'` returns one row with `IsActive` true.
- **The procedure is active:** `SELECT VersionNumber, IsActive FROM ExpressionSetVersion WHERE ExpressionSet.ApiName = '<procedure>'` shows `IsActive` true on
  the version you activated. The settings file holds the procedure's label, so look the API name up first:
  `SELECT ApiName, Name FROM ExpressionSet WHERE Name = '<label>'` (`Name` equalled the label).

Each of the three queries returned one row, with the flow and version 1 of the procedure active [Measured: 2026-12-24, 264, Enterprise default build,
selections unchanged].

What reps see is not in any of these. If nobody opens Browse Catalogs, report that part as "unverified: human must read back".

## Hide prices in Browse Catalogs

1. Save a copy of the shipped Discover Products flow (`RLM_DiscoverProducts` in this repo).
2. On the product list screen component, turn off **View Product Prices**. To hide the quote-line
   panel's amounts too, turn off **View Line Item Price** and **View Total Price**.
3. Remove the flow override link from the copy (one override per standard flow), activate it, and
   select it under Product Discovery Settings, Select a Custom Flow.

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
- **Setup order:** select the procedure under Product Discovery Settings (org-wide) and enable **Run qualification
  procedure** on the component. Only Product Qualification procedures are listed there; Category Qualification procedures are not supported, so put category-level elements inside a Product Qualification procedure. [Help: `ind.qocal_set_up_product_discovery`] [Help: `ind.product_catalog_product_discovery_component_properties`]
- For rules that read a quote field, turn off **Show product quick add** [inferred]
  ([why](../../product-catalog-modeling/references/discovery-and-clone.md#product-qualification-rules)). [Open: a rule keyed on a quote field: compare Quick Add with Browse Catalogs]
