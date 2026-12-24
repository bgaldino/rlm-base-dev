# Discovery, qualification and deep clone

Read this when a catalog is built and you need to decide how reps find products, who may see
which product, how prices show while browsing, and how to copy a product. It covers the
Product Discovery component, indexed search, guided selection, Browse Catalogs, product
qualification rules, and product deep clone. Modeling the catalog itself is in
[`SKILL.md`](../SKILL.md) and [`catalogs-and-loading.md`](catalogs-and-loading.md).

Tags follow [`SKILL.md`](../SKILL.md) and the canonical set in [skill-authoring](../../skill-authoring/SKILL.md). `[Platform behaviour, traced]` marks traced platform behaviour, and `[Open: ...]` names the check that settles a claim.

## Which surface does what

| Surface | Reads | Controlled by |
|---|---|---|
| Browse Catalogs (quick action on a quote or order) | Product list for a catalog and category | The flow named in Product Discovery Settings (custom flow) [Help: `ind.qocal_set_up_product_discovery`] |
| Product Discovery component on a record page or in a flow | Same list APIs | Component properties (below) [Help: `ind.product_catalog_product_discovery_component_properties`] |
| Line editor Quick Add search | Product search | On or off with **Show product quick add** [Help: `ind.qocal_customize_transaction_line_editor`]; what it searches is not documented in Help for 264 [Open: see "Uncategorized priced products"] |
| Guide Me (guided selection) | Indexed search plus an assessment form | Index configuration and an assessment OmniScript [Help: `ind.product_catalog_guided_product_selection`] |
| Product list, search and guided-selection APIs | Same engine | `catalogId` is optional on the input [Dev guide: `connect-requests-product-list-input`, `connect-requests-search-products-input`] |

## Product Discovery component properties

[Help: `ind.product_catalog_product_discovery_component_properties`] is the property table.
Availability differs per host: Lightning App Builder, the Product List Container flow
component, and the Product List Page flow component. Properties a partner usually needs:

- **Display Fields** shows up to 3 additional standard or custom Product2 fields. Three is the
  documented cap for 264. [Help: same article]
- **Tile View Type**: basic tile shows image, name and description; detailed tile adds pricing,
  configuration options, product selling model and the additional fields. [Help: same article]
- **Run qualification procedure** and **Run pricing procedure** run the procedures selected in
  Product Discovery Settings for that component. [Help: same article]
- **Recommended Products** adds a tab of products recommended by the Configuration Rules on the
  current transaction. [Help: same article]
- **Show guided product selection** adds the Guide Me button. [Help: same article]
- **Hide Add for Configurable Products** and **Hide Add for Static Products** remove the Add button for those
  products. **Configure Action Display Type** shows the Configure icon as a labelled button, and **Configure
  Label** sets its text (default Configure). All but the label default to False. [Help: same article]
- **No property hides the search box.** The property table lists none, and the product list page always shows the
  box [Platform behaviour, traced]. The line editor's Quick Add can be hidden (**Show product quick add**).
  [Help: `ind.qocal_customize_transaction_line_editor`]

**"Configuration required".** `ConfigureDuringSale` has only Allowed and NotAllowed, and no property opens the
configurator when a product is added. The closest setup is **Hide Add for Configurable Products** with a labelled
Configure button, so the rep has to go through Configure. It covers the product list only, not Quick Add or API lines. [inferred]

**Objects other than quote and order.** Browse Catalogs works on quotes and orders, and an account page has **View
Catalogs**. [Help: `ind.qocal_discover_and_configure_products`] On other objects, such as an opportunity, put the Product List Page in a custom component, subscribe to the `productDiscovery_notification` message
channel and write the records yourself. [Help: `ind.product_catalog_example_create_custom_flow_for_browsing_and_adding_products`]
Set its target object (**Add Products To**) to None, since it accepts only Quote, Order or None [Platform behaviour, traced], and give it a
**Custom Action Label**. [Help: `ind.product_catalog_product_discovery_component_properties`] [Open: run it on an opportunity page: do products list,
does the message carry product and price book entry ids; control: the same component on a quote]
For an opportunity, adding the products on a quote and syncing is the supported route
([quote-negotiation-rounds](../../quote-negotiation-rounds/SKILL.md#final-round-to-order)).

**Transaction preview** (View Quote Line Items on the browse page) shows up to the 50 most recently added items, and only
the main product of a bundle. Help lists the Product Catalog Management Designer permission for it.
[Help: `ind.product_catalog_preview_transactions_while_browsing_the_catalog`]

How additional fields render:

- **List view** shows the value only. The label appears only as a hover title, and all fields sit
  in one inline block, so they run together after the price. [Platform behaviour, traced]
- **Detailed tile view** shows one block per field as "name: value", but the name is the field API
  name, not its label. [Platform behaviour, traced]
- Neither view has a label or layout property. The component passes the field names (without the
  `Product2.` prefix) to the product list API as `additionalFields`. [Platform behaviour, traced]
  [Dev guide: `connect-requests-product-list-input`]
- To get readable labels, use a Text formula field that embeds the label (for example
  `"Material: " & Material__c`) as the additional field in list view. Do not combine it with tile
  view, which would print the API name and the embedded label. [inferred]
  [Open: configure three additional fields, one a Text formula embedding a label, view list and
  detailed tile, and record whether the API accepts the formula field and how tiles stack; control:
  a plain custom text field in the same slot]
- A fully labeled, stacked layout needs a custom component that calls the product list API. [inferred]

### Add fields to a custom browse flow

Additional fields in a flow are a Text collection of `Product2.<field>` names passed to the
component. [Help: `ind.product_catalog_example_create_custom_flow_for_browsing_and_adding_products`]
Only one override per standard flow is allowed, so remove `overriddenFlow` when you copy a shipped
flow. [Measured: 2026-11-26, 264, scratch]

## Browse Catalogs: prices and selling-model choice

**Hide prices in Browse Catalogs.** The Browse Catalogs quick action runs the screen flow named in
Product Discovery Settings. App Builder page properties do not reach it. [Measured: 2026-11-26, 264, scratch]
[Platform behaviour, traced]

1. Save a copy of the shipped Discover Products flow (`RLM_DiscoverProducts` in this repo).
2. On the product list screen component, turn off **View Product Prices**. To hide the quote-line
   panel's amounts too, turn off **View Line Item Price** and **View Total Price**.
3. Remove the flow override link from the copy (one override per standard flow), activate it, and
   select it under Product Discovery Settings, Select a Custom Flow.

Measured results [Measured: 2026-11-26, 264, scratch]:

- With the copy selected, list prices disappeared on every product card (all categories, bundles
  and simple products) and the buying-options control disappeared with them. With all three
  toggles off, the quote-line panel also showed no amounts.
- A product added from the price-hidden list still priced correctly on the quote line.
- The Configure action from the price-hidden list still opened the configurator **with** prices.
  The configurator has its own `showPrices` setting. [Help: `ind.product_configurator_flow_header`]
- Restoring the original flow selection restored prices, after clearing cached page data.
- Trade-offs: the setting is org-wide. With prices hidden the buying-options control is gone, so a
  product with several selling models lands on its default model; a line's selling model can't be
  changed after it is added, so to use another model delete the line and add the product again from a
  surface that shows buying options. [Help: `ind.qocal_discover_and_configure_products`] The copied flow
  must be kept in step with the shipped one. [inferred]
- [Open: product details and variations views with the toggle off, in a flow layout that opens them;
  search results; per-audience hiding by branching the copied flow on a custom permission]

**Choose a selling model before adding.** Browse Catalogs has a buying options
control per product that sets the line's product selling model and list price. [Help: `ind.qocal_discover_and_configure_products`]
[Measured: 2026-11-26, 264, scratch]

- A product with four selling-model options showed four radio options labelled by selling-model type
  and term unit (for example "USD 1200 for TermDefined Annual"), the default preselected. Choosing
  another option and adding produced a line on that selling model and price; the default path
  produced the default model.
- The label is the type plus the term unit, not the selling model name, and is not configurable.
  Creating a second selling model with the same type and unit on a product was refused, so labels on
  one product are always distinct.
- **Quick Add in the line editor shows name, catalog and price only.** Two options at the same price
  look identical, so use Browse Catalogs when a product has several
  same-price selling models. [Measured: 2026-11-26, 264, scratch]
- [Open: the detailed tile (Tile View Type) on a quote via a saved copy of the Discover Products
  flow: does it show the selling model name?]

## Uncategorized priced products: can reps find them?

The Place Sales Transaction API accepts an active, priced product with no category; it ordered and
activated. [Measured: 2026-11-11, 264, scratch] [Repo: `selling-models-and-lifecycle.md`] The
rep-facing surfaces are catalog-based: Browse Catalogs starts from a catalog. [Help: `ind.qocal_discover_and_configure_products`]
The same measurement found Product Discovery search and Quick Add returned "Not found" for such a
product, but that product also had **Sell only with other products** set, so that run left category absence
and the flag confounded. [Repo: `selling-models-and-lifecycle.md`] Later runs separated them: an unflagged product
with no category was hidden the same way, so a missing category link alone is enough. [Measured: 2026-11-26, 264, scratch]
The API runs below confirmed it. [Measured: 2026-11-28, 264, scratch] Separately, the Sell-only
flag blocks category assignment itself (refusal message in `selling-models-and-lifecycle.md`). [Measured: 2026-11-11, 264, scratch]

- The list and search APIs only add a catalog filter when `catalogId` is passed [Platform behaviour, traced].
  Whether a product with no category link is then listed was not traced.
- Price Book Filtering (264) narrows listing, search and guided selection to the transaction's price
  book, but still lists from catalogs. [Help: `ind.product_catalog_turn_on_price_book_filtering`]
- To give reps "any active product on this price book", put every product in a catch-all category and
  turn on Price Book Filtering. [inferred] Products flagged **Sell only with other products** cannot be
  assigned to a category, so this route does not reach them. [Measured: 2026-11-11, 264, scratch]

- With **Sell only with other products** off, an active product with a standard price book entry and no
  category link was not returned by `POST /connect/cpq/products/search` (searched by shared prefix and by
  its full name, with and without `catalogId`) or by `POST /connect/cpq/products` scoped to the catalog.
  A categorized control product on the same price book was returned by every call, confirming that the
  Not found result does not depend on the Sell only flag. [Measured: 2026-11-28, 264, scratch]
- Search with `priceBookId` set to the standard price book returned no products, the categorized control
  included; the cause was not traced. [Measured: 2026-11-28, 264, scratch]
- Placing the product on a quote line through Place Sales Transaction works regardless of category.
  [Measured: 2026-11-11, 264, scratch]

[Open: in the UI, search the uncategorized product in Quick Add and Browse Catalogs with Price Book
Filtering off and on; then assign it to a catch-all category, rebuild the index if indexed search is on, and
repeat the API search to confirm the category link makes it findable.]

## Indexed search and guided selection

- Guided selection requires indexed search. [Help: `ind.product_catalog_search_options_for_product_catalog_management`]
- Index and Search Configuration, Manage Fields & Attributes: mark fields **Searchable**; only Picklist and
  Boolean fields can be **Filterable**. Standard or custom Product2 fields work, as do fields common to
  Product Attribute Definition and Product Classification Attribute. Combined searchable and filterable
  fields and attributes are capped at 87. **Rebuild the index** after any change. [Help: `ind.product_catalog_configure_search_options`]
- **Matching rules.** Prefix matching is on by default: a term of 3 or more characters matches the start of the
  Product Name, Code or SKU. [Help: `ind.product_catalog_search_considerations`] **Partial Search** (Index Settings
  tab, then a Full rebuild) also matches any part of the Code or SKU, not the name, and ignores hyphens, underscores, spaces,
  periods and slashes; use 3 or more characters. [Help: `ind.product_catalog_partial_search`,
  `ind.product_catalog_configure_partial_search`] Both work only on fields marked Searchable. In Quick Add, a code or SKU
  search also needed **Use Indexed Data for Product Listing and Search** on:
  [`stle-measured-behaviour.md`](../../transaction-line-editor/references/stle-measured-behaviour.md).
- `PUT /connect/pcm/index/configurations` replaces the whole list. A PUT of 3 of the 4 configured entries
  left 3 on the next GET; PUT of the original body restored the 4, identical to the first GET [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
  GET first, then PUT the full intended list: append an entry to add one, and omit it to remove one. Read
  back with a second GET and compare it with the full list you intended (entry count and every entry), then
  run a Full rebuild (`rebuild_search_index`, see *Full or Partial rebuild* below) so the index reflects the
  new configuration. Wait for: the rebuild is asynchronous and starts only when you ask for it; the PUT does not index
  anything. `rebuild_search_index` returns without waiting [Repo: `tasks/rlm_rebuild_search_index.py`], and search keeps
  using the old index while a rebuild runs. `check_search_index_readiness` is not the wait: it reports Ready
  once any build completed after the org was created, which a built org already satisfies. Wait on this
  rebuild with `cci task run wait_for_org_readiness --org <cci_alias>`, which counts only builds finished
  after `rebuild_search_index`'s saved request time, before searching. It also waits on the flow's decision tables
  (through `RLM_DecisionTableManagerController`, which every build deploys), fails when
  none of them is Active, and can hold or fail on an unrelated stale table after an index-only PUT; its request time
  lives in the CCI org config, so it works on CCI orgs only [Repo: `tasks/rlm_wait_for_org_readiness.py`].
  Off CCI, or without that controller, poll the index build logs (the ones `check_search_index_readiness` reads)
  until no build is running and the newest build finished after the time you started the rebuild is COMPLETED on
  the ACTIVE snapshot. That time is the rebuild request's server time (for an API rebuild, the `Date` header of
  the response), not the PUT time. `check_org_readiness` is not that wait: it counts any build since the org was created. Read back by searching for a product the new configuration should make
  findable (or no longer findable), and compare the result with what you intended; a result from before the
  rebuild finished proves nothing.
- Up to 25 index languages; a full rebuild applies a language change. [Help: `ind.product_catalog_index_settings`]
- Fuzzy matching tolerates typos, so extra results come back for values with spaces; assessment answers
  tagged to custom-field values should use exact values without spaces, and values must be populated
  before the rebuild. [inferred]
- **Display gap:** the standard Guide Me result page does not show Display Fields; those apply to the Browse
  list. Show custom fields by editing the assessment OmniScript (the data mapper output and result layout), or
  by a custom flow or component that calls the Search Products with Guided Selection invocable, which accepts
  `additionalFields` and returns them per product. [Dev guide: `actions-obj-search-products-with-guided-selection`]
  [Platform behaviour, traced]
- [Open: add a custom Product2 picklist, make it searchable and filterable, populate it, rebuild, map an
  assessment answer tag to a value and run Guide Me; control: a standard-field tag. Then call the invocable
  with `additionalFields` and confirm the custom field returns per product.]
- **Full or Partial rebuild:** a Full rebuild is needed for search configuration changes (Manage Fields &
  Attributes, Index Settings, Data Translation settings), product specification type or record type
  changes, attribute definition picklist value changes, and deleting a price book entry. Product field
  values, attribute value overrides, category assignments, product data translations, and a product's first
  entry in a price book take either. More entries in a price book the product already has, and updates to
  entries (including marking one inactive), need no rebuild. By default a Full rebuild indexes up to
  1,000,000 products and a Partial up to 2,000. Help allows up to 60 rebuilds an hour, recommends at least 5
  minutes between Full rebuilds, and says rebuilding too quickly results in an error.
  [Help: `ind.product_catalog_index_products`] Search keeps using the active index while a rebuild runs and
  after one fails. Starting a rebuild cancels any rebuild in progress.
  [Help: `ind.product_catalog_index_the_product_catalog`] This repo's `rebuild_search_index` task defaults
  to a Full rebuild and passes its `build_type` option to the API as `buildType`
  [Repo: `tasks/rlm_rebuild_search_index.py`]. The API's INCREMENTAL is probably Help's Partial [inferred], so
  a reload that touched only product fields or categories, on at most 2,000 products, could pass
  `build_type` INCREMENTAL [inferred].
- **Automatic rebuild:** Help documents manual rebuilds. [Help: `ind.product_catalog_index_the_product_catalog`]
  The dev guide documents the API: the Snapshot Deployment API rebuilds programmatically (`buildType` FULL or INCREMENTAL). [Dev guide: `connect-resources-snapshot-deploy`]
  A Rebuild Automatically setting is not in the 264 snapshot. [Open: look for a Rebuild Automatically toggle
  under Index and Search Configuration on the target org before relying on it]

## Product qualification rules

Qualification rules decide which products and categories a transaction may see; the default is qualified.
[Help: `ind.product_catalog_qualification_rules`]

- **Components:** criteria objects (the shipped qualification and disqualification objects or your own),
  a context definition, decision tables (usage Product Qualification and Product Category Qualification) [Help: `ind.product_catalog_create_dt_for_product`],
  and a qualification procedure; test with Simulate, then activate. [Help: same article, `ind.product_catalog_simulate_and_activate_a_qualification_rule_procedure`]
- **Default and precedence:** no rule means qualified; qualification beats disqualification on categories. [Help: same article]
  IsQualified counts as qualified when True or Null and disqualified when False, so a product with no
  row at all stays qualified. [Help: `ind.product_catalog_attribute_mapping_in_qualification_rule_procedures`] A product that has qualification rows but
  matches none of them is disqualified, so qualification rows can restrict by region
  ([rule behavior](../../decision-tables/references/qualification-table-refresh.md#qualification-rule-behavior)).
- **Where it applies:** disqualified products do not appear in Browse Catalogs and, per Help, cannot be added. [Help: `ind.product_catalog_qualification_rules`]
  Measured, Place Sales Transaction does not enforce the rule: with the shipped procedure, Quick Add and Browse Catalogs both hid products
  that had a product or category **qualification** row but did not match it, but a Place call saved them, with catalog validation and configuration rules off and on.
  (Category **disqualification** rows need an element the shipped procedure lacks: [`catalog-measured-behavior.md`](catalog-measured-behavior.md#category-disqualification).)
  Where it must hold for API or imported lines, add your own check on save. [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]
  Quick Add's search request carried the account, price book and currency but no transaction id (same run), so a rule that
  reads a quote field is expected to let every product through there. [inferred] For such rules turn off **Show product
  quick add**. [Open: a rule keyed on a quote field: compare Quick Add with Browse Catalogs]
  The configurator evaluates qualification from a user context passed by the Data Manager and returns
  `qualificationContext` per product. [Help: `ind.product_configurator_flow_data_manager`, `ind.product_configurator_data_types_for_configurator_user_interface`] Qualification does
  not apply within product details when the configurator calls product discovery for them. [Help: `ind.product_catalog_product_catalog_management_limits`]
- **Setup order:** select the procedure under Product Discovery Settings (org-wide) and enable **Run qualification
  procedure** on the component. Only Product Qualification procedures are listed there; Category Qualification procedures are not supported, so put category-level elements inside a Product Qualification procedure. [Help: `ind.qocal_set_up_product_discovery`] [Help: `ind.product_catalog_product_discovery_component_properties`]
- **Needs an account** on the transaction; without one qualification is probably skipped. [inferred]
- **Data changes need a refresh:** the procedure reads decision tables, which must be refreshed after rows change
  ([decision-tables](../../decision-tables/references/lifecycle-and-refresh.md)). Rows are explicit per product and region, which is
  the main upkeep cost; category-level rows reduce it. [inferred]
- The procedure type is `QualificationProcedure`, and this repo's qualification procedure is
  `RLM_ProductDiscoveryQualificationProcedure`. [Repo: `skills/expression-sets/references/expression-set-types.md`]
  The decision tables it reads are `RLM_ProductQualification` and `RLM_ProductCategoryQualification`. [Repo: `cumulusci.yml`]
- A CML hide rule is the model-based alternative; the mapping then lives in the model. [Help: `ind.product_configurator_visual_builder_hide_disable_rule`]
- [Open: point Product Discovery Settings at a procedure that reads a disqualification table keyed on product and
  region (region mapped from the account). Quote two accounts in different regions; confirm Browse Catalogs and the
  configurator show only allowed components; control: a component with no rule; negative: a quote with no account;
  change a row, refresh, recheck. Restore the setting afterwards.]

## Recommendations

- The **Recommended Products** property shows a tab of products recommended by the Configuration Rules (CML recommend
  rules) on the current transaction. [Help: `ind.product_catalog_product_discovery_component_properties`]
  A CML recommend rule is meant to display suggestions in the Product Configurator, but the engine alone does not apply
  them to the UI; the page points to Run Config Rules in a Flow to surface them. [Dev guide: `cml-recommendation-rule`]
- Get Product Recommendations (Apex and Flow invocable) and the product recommendations Connect API return product
  details for display. [Dev guide: `actions-obj-get-recommendation-products`, `connect-resources-product-recommendations`]
- [Open: whether relation-scope (bundle option) recommendations appear in the Recommended Products tab; recommend a
  type on a virtual quote type and a bundle option and browse a transaction that triggers each]

## Product deep clone

Deep clone copies a product with its attributes, child components and selling models into an independent product.
[Help: `ind.product_catalog_deep_clone_a_product`]

- **UI:** Product Catalog Management, Products list, quick action Deep Clone, name, Deep Clone. The summary lists
  record counts per object. [Help: same article]
- **API:** `POST /connect/pcm/deep-clone`, v63.0 and later, one `mainRecordId` per call, `mainObjectApiName` must be
  `Product2`, and `mainRecordFieldValues` accepts the `Name` field only. [Dev guide: `connect-resources-deep-clone`, `connect-requests-deep-clone-input`]
  Any other object is refused. [Platform behaviour, traced]
- **One product per call.** There is no multi-product or bulk call, no invocable action and no ConnectApi Apex method for
  product deep clone in the 264 dev guide; loop the single-product call from a script or an Apex callout through a Named
  Credential. A loop is not atomic: a mid-batch failure leaves earlier clones, so log per product and retry. [Dev guide: `connect-resources-deep-clone`]
  [Platform behaviour, traced] The loop itself is [inferred].
- **MCP:** a hosted catalog MCP server exposes a `deepClone` tool wrapping the same single-record API. [Platform behaviour, traced]
  This repo does not activate that server (`mcp-integration` and `tasks/rlm_mcp.py` list no catalog server). [Repo: `skills/mcp-integration/SKILL.md`]
  [Open: how the catalog server is enabled on 264]
- **Customizing what is copied:** Setup, Deep Clone Product Settings selects a context definition (only
  `ProductDeepCloneContext` or one extended from it) and an expression set. Extend the context definition to carry
  custom fields or related objects, map them to SObject fields, define context tags on relationship nodes (not canonical
  nodes), and use expression set rules to transform values (for example a date set to today plus ten days). [Help: `ind.product_catalog_set_up_product_deep_clone`]
- **Limits:** whether a record-count limit applies (including nested bundles) is not stated in the 264 Help or dev
  guide. [Open: clone a bundle with many components, including a nested bundle, and record whether it is refused, at what size and with what message]
- **Other changes after cloning** (product code, active flag, dates) need a follow-up update, since only `Name` is overridable. [Dev guide: `connect-requests-deep-clone-input`]
- Not the same as quote cloning; see [quote-negotiation-rounds](../../quote-negotiation-rounds/SKILL.md) for sales transactions.
- [Open: loop `POST /connect/pcm/deep-clone` over several products, including a bundle with components and attributes,
  from a script; confirm each clone is complete (summary counts match the source), a forced failure on one product
  leaves the others intact, and compare with a single-call control]
