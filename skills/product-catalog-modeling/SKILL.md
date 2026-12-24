---
name: product-catalog-modeling
description: >-
  Turn commercial offerings into a Revenue Cloud Product Catalog Management (PCM)
  model: product vs attribute vs component, static vs configurable bundles, component
  groups and cardinality, classifications and attribute overrides, selling models and
  options, IsSoldOnlyWithOtherProds and IsAssetizable, catalogs, categories and Family.
  Use when designing or reviewing a catalog before it is built or loaded, or when a
  modeling choice explains a pricing, configurator or asset-lifecycle symptom. Use
  sfdmu-data-plans to load the model and revenue-cloud-data-model for raw schema.
metadata:
  area: configuration
  title: "Product Catalog Modeling"
  router: "Model a product catalog: product vs attribute vs component, bundles and cardinality, classifications, selling models, lifecycle flags, catalogs and categories"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Product Catalog Modeling — From Offer to PCM Model

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to decide **how** a set of things a business sells becomes PCM records:
which concepts are products, which are attributes, which are bundle components, how
they are grouped and counted, how they are sold over time, and how they are organized
for browsing. It is plain markdown, usable by any agent. It covers the modeling
decisions; loading the result is `sfdmu-data-plans`, the field-level schema is
`revenue-cloud-data-model`, and configuration rules are `constraint-models`.

Every product claim carries its source: `[Help: <article>]` (the 264 Help snapshot under
`docs/salesforce/264/help/articles/`), `[Dev guide: <article>]` (`docs/salesforce/264/dev-guide/articles/`),
`[Repo: <file>]`, or `[Measured: <date>, 264]` (a live 264 build; `[Measured: <date>, 264, fresh ent-sb0 scratch org]`
names the org: a newly built scratch org of the repo's `ent-sb0` shape; `[Measured: <date>, 264, existing org]` is an org built earlier, not evidence about fresh builds; `[Measured: <date>, 264, scratch]` is a scratch org whose build history was not recorded; `[Measured: <date>, 264, ent-sb0 harness build]` is a scratch org built by the build harness on the same shape; `[Measured: <date>, <build>, ent-r1 harness build]` is the same for the `ent-r1` shape (the build number is the org's release, for example `264.15.6 (USA1016)`); `[Measured: <date>, 264, org kind not recorded]` is a 264 org whose kind was not noted, so it is not evidence about fresh builds), `[Platform behaviour, traced]` (a platform mechanism read in source), `[Platform behaviour, traced in part]` (mechanism read in source, but scope, path or consequence not established), or `[inferred]` (a conclusion drawn from the cited evidence that no source states and no measurement shows). A claim only a live
org could settle is marked `[Open: <the check that would settle it>]`. Tags dated 2026-11-29: "fresh scratch" is the org of the first group-ramp runs; "second fresh scratch" is a later fresh default build the same day. Help article ids below
drop the `.md` suffix of the snapshot file name.

## Quick Rules

1. **Decide `Product2.Type` first: Help says it cannot be changed after the record is created.**
   Plan a wrong simple/bundle choice as a new product. One 264 article describes an exception: a
   simple product (blank `Type`) can be converted to Bundle, one way. A blank-to-Bundle API update was accepted [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] and
   Bundle-to-blank was refused [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] (see [Bundles and cardinality](references/bundles-and-cardinality.md)).
   Conversion can affect configuration, quotes, orders and assets. Static ↔ configurable *can* be converted later. [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_conversion_of_bundle_products.htm; ind.product_catalog_convert_simple_product_to_bundle_product.htm]
2. **A choice is an attribute unless something downstream needs it as its own record**:
   its own SKU, price book entry, selling model, asset, fulfillment line or category
   placement. Then it is a product (a component, or a variation product). See
   [Product vs attribute vs component](#product-vs-attribute-vs-component).
3. **Configurable bundle components live under groups, never directly under the root**,
   and groups nest at most two levels. Component cardinality counts *quantity*. Group
   cardinality counts *distinct* components in Help, but counted **lines** at run time, so
   keep each component on one line ([`bundles-and-cardinality.md`](references/bundles-and-cardinality.md#two-kinds-of-cardinality)).
   [Help: ind.product_catalog_products.htm; ind.product_catalog_group_cardinality.htm] [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]
4. **Attributes reach a product only through a product classification.** Put an attribute
   that drives a price on the classification the adjustment names, not on its parent, and
   never override it in a bundle context. [Help: ind.product_catalog_product_classifications.htm; ind.pricing_attribute_based_pricing_limits.htm]
5. **Pick the selling model from how the charge recurs** (once, for a fixed term, until
   cancelled), then give the product one `ProductSellingModelOption` per model it can be
   sold on, with at most one `IsDefault`. Price book entries and attribute-based adjustments
   carry a `ProductSellingModelId`. [Help: ind.product_catalog_product_selling_model.htm] [Dev guide: sforce-api-objects-productsellingmodeloption.md] [Repo: scripts/ai/query_erd.py describe PricebookEntry, describe AttributeBasedAdjustment]
6. **`IsAssetizable` on a bundle root governs every child**; it decides whether the sale
   leaves an asset that amend, renew and cancel can act on. [Help: ind.product_catalog_create_bundled_products.htm; ind.qocal_asset_lifecycle.htm]
7. **Category codes must be unique across the org, including codes loaded by other plans, compared case-insensitively.** A plan keyed on
   `ProductCategory.Code` resolves a parent by code, so a child that reuses its parent's
   code becomes its own parent. [Measured: 2026-11, 264, org kind not recorded] [Repo: datasets/sfdmu/qb/en-US/qb-pcm/export.json]
8. **Load a PCM plan, run `scripts/check_classification_attrs.py` and follow `references/catalogs-and-loading.md` step 5 (a second pass only when it says so; extract only after exit 0)**: on the measured plan, the first insert left classification attributes'
   `AttributeNameOverride` and `IsRequired` at the attribute definition's values rather than the plan's. [Measured: 2026-11, 264, org kind not recorded] See [Loading the model](#loading-the-model).

## DO NOT

- **DO NOT** model a simple product you may later need to bundle (or the reverse) on the
  assumption you can flip `Type`. Help says you cannot; the one exception is simple to Bundle,
  which works one way (bundle to simple is refused) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
  [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_convert_simple_product_to_bundle_product.htm]
- **DO NOT** put a configurable product (simple or bundle) under a **static** bundle, or
  leave a static bundle's child without *Include component by default*. [Help: ind.product_catalog_add_components_to_a_static_product_bundle.htm]
- **DO NOT** set *Require this component* or *Include component by default* on a
  **product classification** component. [Help: ind.product_catalog_local_cardinality.htm]
- **DO NOT** set a component selling model on a configurable bundle's components, or,
  under a new static bundle, a parent selling model other than None or any component selling
  model. [Help: ind.product_catalog_product_relationships.htm; ind.product_catalog_add_components_to_a_static_product_bundle.htm]
  An insert was rejected for the configurable case [Measured: 2026-11-10, 264, existing org]
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] and, under static test bundles, accepted when both models were set and both products had the
  selling model option (inactive on 2026-11-10; inactive and active on 2026-11-24)
  [Measured: 2026-11-10, 264, existing org] [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. The 2026-11-24 static test bundle priced each child at 0 inside the bundle price with no Place or `configure` message [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]; with `DoesBundlePriceIncludeChild` false the children priced at their price book entries [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] ([measured](references/selling-models-and-lifecycle.md#measured-component-selling-model-rules)).
- **DO NOT** override a price-impacting attribute in a bundle context. The attribute-based
  adjustment stops applying. [Help: ind.pricing_attribute_based_pricing_limits.htm]
- **DO NOT** insert a `ProductClassificationAttr` or `ProductAttributeDefinition` without its
  `AttributeCategoryId` if you want one. The field is create-only, so it cannot be added by
  update afterwards; delete and recreate the row. Create the category and its
  `AttributeCategoryAttribute` links first. See
  [adding attributes](references/attributes-and-classifications.md#adding-attributes-to-an-existing-product).
- **DO NOT** rename a `Family` value or a category/classification code that is already in
  use without first searching for consumers that match it as a literal. See
  [Family](references/catalogs-and-loading.md#product-family-is-a-contract).
- **DO NOT** test a bundle in the configurator, or headlessly, with configuration rules
  off. Place the quote with rules **on**; a result with rules off says nothing about the
  model. [Measured: 2026-11, 264, org kind not recorded]
- **DO NOT** expect a static kit's child to be quoted because its component row exists. With defaults, a static kit's Place added only children whose component row carries selling models; a row without models produced no child line, no message and a successful configure, so the child is not quoted [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. A configurable root placed both children on their own models [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
- **DO NOT** hardcode the QuantumBit names in this skill as the model to build. They are
  a labelled worked example; discover your own instances first.
- **DO NOT** cite or copy content from the private `.agents/artifacts/` tree, and do not name a real
  customer or brand in a model, example or commit.

## Entry Conditions

| Task | Use this skill? | Notes |
|---|---|---|
| Design a catalog for a new offering, vertical or demo shape | Yes | Start at [Discovery](#discovery), then the decision table. |
| Decide whether an option is an attribute, a component or a separate product | Yes | [Product vs attribute vs component](#product-vs-attribute-vs-component). |
| Set group/component cardinality, defaults, required components | Yes | [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md). |
| Choose selling models, proration policy, `IsAssetizable`, `IsSoldOnlyWithOtherProds` | Yes | [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md); proration setup itself is `pricing-setup/references/proration-and-selling-models.md`. |
| Review a PCM plan's CSVs for modeling mistakes before a PR | Yes | Then `sfdmu-data-plans` for plan mechanics. |
| Write or fix `export.json`, externalIds, passes, `$$` columns | No | `sfdmu-data-plans`. This skill only names the PCM-specific load facts. |
| Look up a PCM field, relationship or SOQL shape | No | `revenue-cloud-data-model` (`scripts/ai/query_erd.py`). |
| Write CML rules, ports, `.ffxblob` | No | `constraint-models`. This skill covers what the catalog hands CML. |
| Configure pricing elements, adjustments, recipes | No | `pricing-procedures`, `pricing-setup`. |
| Fulfillment decomposition of a product | No | `dro-plans`. |

## Discovery

Find what exists before you model on top of it. Use `--target-org <sf_alias_or_username>`
(an `sf` alias, not a CCI alias; see `AGENTS.md`).

```bash
# Products by modeling shape: Type x ConfigureDuringSale, with lifecycle flags
sf data query --target-org <sf_alias> -q "SELECT Type, ConfigureDuringSale, IsAssetizable, IsSoldOnlyWithOtherProds, COUNT(Id) n FROM Product2 WHERE IsActive = true GROUP BY Type, ConfigureDuringSale, IsAssetizable, IsSoldOnlyWithOtherProds"
# Classification tree and the attributes each level carries
sf data query --target-org <sf_alias> -q "SELECT Code, Name, Status, ParentProductClassification.Code FROM ProductClassification ORDER BY Code"
sf data query --target-org <sf_alias> -q "SELECT ProductClassification.Code, AttributeDefinition.Code, AttributeNameOverride, IsRequired, IsPriceImpacting, DefaultValue FROM ProductClassificationAttr ORDER BY ProductClassification.Code"
# One bundle's groups and components (replace <SKU>)
sf data query --target-org <sf_alias> -q "SELECT Code, Name, MinBundleComponents, MaxBundleComponents, ParentGroup.Code FROM ProductComponentGroup WHERE ParentProduct.StockKeepingUnit = '<SKU>'"
sf data query --target-org <sf_alias> -q "SELECT ProductComponentGroup.Code, ChildProduct.StockKeepingUnit, ChildProductClassification.Code, IsComponentRequired, IsDefaultComponent, IsQuantityEditable, Quantity, MinQuantity, MaxQuantity, QuantityScaleMethod, DoesBundlePriceIncludeChild FROM ProductRelatedComponent WHERE ParentProduct.StockKeepingUnit = '<SKU>'"
# Selling models, and which ones each product can be sold on
sf data query --target-org <sf_alias> -q "SELECT Name, SellingModelType, PricingTerm, PricingTermUnit, Status FROM ProductSellingModel"
sf data query --target-org <sf_alias> -q "SELECT Product2.StockKeepingUnit, ProductSellingModel.Name, IsDefault, ProrationPolicy.Name FROM ProductSellingModelOption WHERE Product2.StockKeepingUnit = '<SKU>'"
# Catalogs, category tree, Family values in use
sf data query --target-org <sf_alias> -q "SELECT Catalog.Code, Code, Name, ParentCategory.Code FROM ProductCategory ORDER BY Catalog.Code, Code"
sf data query --target-org <sf_alias> -q "SELECT Family, COUNT(Id) n FROM Product2 GROUP BY Family"
```

What the repo ships, offline: the PCM plans `datasets/sfdmu/qb/en-US/qb-pcm/`,
`datasets/sfdmu/q3/en-US/q3-pcm/` and `datasets/sfdmu/mfg/en-US/mfg-pcm/`, each with a
README that lists its objects, keys and counts. `python scripts/ai/query_erd.py describe <Object>`
gives fields offline. `python scripts/sfdmu_product_view.py capture` reads what the
configurator sees for a built org (see `sfdmu-data-plans`); outside the qb and q3 PCM plans,
pass `--sku` for your products.

## The modeling decisions

Each row is a choice, its trade-off, and what it changes downstream. The sub-files carry
the detail and the sources.

| Choice | Pick A when… / B when… | Trade-off | Downstream effect |
|---|---|---|---|
| **Attribute vs product** | Attribute: a characteristic on one SKU, same price book entry. Product: needs its own SKU, price, selling model, asset or fulfillment line. | Attributes keep the catalog small; each product adds price book entries, options and category rows. | Attribute → no PBE of its own; priced through attribute-based adjustments (classification-bound) or a pricing element that reads attributes, such as a price adjustment matrix or a formula. Product → own PBE per selling model, own asset line. [Help: ind.product_catalog_plan_catalog.htm; ind.pricing_attribute_based_pricing_limits.htm; ind.pricing_add_the_price_adjustment_matrix_element.htm; ind.pricing_formula_based_pricing.htm] |
| **Simple vs bundle** (`Type`) | Bundle when the thing sold is a set of priced/fulfilled parts. | Treat as fixed (simple to Bundle works one way, bundle to simple is refused [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]). | Only bundles carry groups, components and bundle-based adjustments. [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_products.htm; ind.pricing_create_bundle_based_adjustments.htm] |
| **Static vs configurable** (`ConfigureDuringSale`) | Static: a fixed kit. Configurable: the buyer picks parts, quantities or attributes. | Static needs a default for every attribute and fixes children and quantities; configurable needs groups and cardinality. Convertible both ways, but configurable → static also requires no classification components. | Configurable: buyers add or remove children, change quantities and attributes at run time, and CML bundle rules apply. Static: buyers change none of that at run time. [Help: ind.product_catalog_create_bundled_products.htm; ind.product_catalog_change_a_configurable_bundle_product_to_a_static_bundle_product.htm] [Repo: constraint-models/SKILL.md] |
| **Component vs classification component** | One product per row vs "any product based on classification X". | Classification components grow with the catalog but cannot be required or default. | New products of that classification appear in the bundle without a PCM edit; CML sync does not pick up class membership changes. [Help: ind.product_catalog_creation_of_a_bundled_product_structure.htm; ind.product_catalog_local_cardinality.htm; ind.product_configurator_sync_cml_and_pcm.htm] |
| **Cardinality** (group min/max, component min/max/default, required, default) | See [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md). | Tight cardinality blocks bad quotes but can make a bundle unconfigurable. | CML sync carries component cardinality and *required*; group changes do not sync. [Help: ind.product_configurator_sync_cml_and_pcm.htm] |
| **Where an attribute value is set** | Definition → classification attr → product attr → bundle override. | Lower levels are more specific but must be reviewed when a higher level changes. | Bundle overrides break attribute-based pricing. [Help: ind.product_catalog_attribute_fields.htm; ind.pricing_attribute_based_pricing_limits.htm] |
| **Selling model** | One Time / Term-Defined / Evergreen from the pricing basis. | Each extra model adds a PBE and an option per product. | Proration, renewal and the Subscription price element read it. [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md) |
| **`IsAssetizable`** | True when the sale must leave something to amend, renew or cancel. | False keeps the asset table clean for consumables. | Root value overrides children. [Help: ind.product_catalog_create_bundled_products.htm] |
| **`IsSoldOnlyWithOtherProds`** | True for add-ons that must not be sold alone. | The platform refuses it in a category assignment, on flipping it to true on a categorised product, and on a Product Set; no refusal was found as a bundle component or at sale time [Platform behaviour, traced in part], so offer it as a bundle component. | Search hid it because it had no category, not because of the flag; a quote placed by API with it alone was accepted, ordered and activated. [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md#issoldonlywithotherprods) [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] |
| **Catalog / category placement** | Catalogs by audience or business unit; categories for browsing. | More catalogs means more category rows to keep coded uniquely. | Drives Product Discovery browsing; categories, not catalogs, hold products. [`catalogs-and-loading.md`](references/catalogs-and-loading.md) |
| **Family** | A coarse product line other systems filter on. | A free picklist value becomes a contract. | Whatever keys on it (search facets, Apex, rules) breaks on a rename. [`catalogs-and-loading.md`](references/catalogs-and-loading.md#product-family-is-a-contract) |

### Product vs attribute vs component

Ask, in order, and stop at the first yes:

1. **Is it fulfilled, assetized, renewed or invoiced separately?** → its own product. A
   bundle **component** if it is sold inside something; a standalone product if not.
   Service components billed by milestone: [billing-setup](../billing-setup/references/measured-264.md), M11.
2. **Does it have its own price that is not a function of the parent's attributes, or its
   own selling model?** → its own product (a component if bought inside a bundle). PBEs
   are keyed by product and selling model. [Repo: pricing-setup/references/price-books.md; scripts/ai/query_erd.py describe PricebookEntry]
3. **Does every combination need its own SKU for tracking, but buyers should pick from one
   screen?** → **variation products** under a variation parent (up to 5 attributes in a
   variation attribute set; the parent cannot be purchased; turning variants off after use
   can cause errors and data inconsistencies). [Help: ind.product_catalog_create_product_variants_in_revenue_cloud.htm; ind.product_catalog_turn_on_product_variants.htm]
4. **Otherwise** → an **attribute** on the product's classification. Size, colour,
   capacity, region of a single SKU. Attributes "reduce the number of individual products
   you need to build". [Help: ind.product_catalog_plan_catalog.htm]

Downstream checks for an attribute choice: if it changes price, it must
be active with `IsPriceImpacting` selected [Help: ind.pricing_define_price_impacting_attributes.htm],
belong directly to the classification the adjustment names, must not be a picklist over a
Boolean data type (use a Checkbox/Boolean attribute), and numeric values match in the `.0`
form. [Help: ind.pricing_attribute_based_pricing_limits.htm]
If a configuration rule must reason about it, CML needs it as an attribute variable; a
change to an attribute *under a product class* does not sync to CML. [Help: ind.product_configurator_sync_cml_and_pcm.htm]

## Loading the model

Loading is `sfdmu-data-plans`; derive a new plan from the QuantumBit one rather than from
scratch: copy `datasets/sfdmu/qb/en-US/qb-pcm/` (its `export.json` already orders
attributes → classifications → products → selling models → bundles → catalogs, and its
README documents each key), cut it to your objects, and keep its externalIds unless you
have a reason in that skill's terms. Load facts measured on 264 PCM builds (b and c are
general SFDMU behaviour, seen on a PCM plan):

| # | Fact | What to do |
|---|---|---|
| a | On the measured PCM plan (the QuantumBit plan does not need it; see below), after the **first** SFDMU insert on a fresh org, classification attributes' `AttributeNameOverride` and `IsRequired` held the attribute definition's values rather than the plan's; a second, update pass applied the plan's values. [Measured: 2026-11, 264, org kind not recorded] Traced: an insert copies these from the attribute definition, an update does not. [Platform behaviour, traced] | Run the plan, run `scripts/check_classification_attrs.py` and follow `references/catalogs-and-loading.md` step 5 (one pass is enough for QuantumBit [Measured: 2026-11-23, 264, org kind not recorded]). Never extract an org before that check exits 0; the extract would bake the definition's values into the CSVs. |
| b | A `Readonly` anchor reached through a `$$` composite lookup column, with no CSV for the anchor, left those lookups unresolved. [Measured: 2026-11, 264, org kind not recorded] Whether the lookup shape is the cause is open. Owned by [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) -> *Where a plan's CSVs live*, with the open check; not restated here. | Keep that CSV with the `$$` column the children's lookup columns name. |
| c | Repeating an object across object sets does not give pass 2 its own data unless the plan sets `useSeparatedCSVFiles: true`. [Measured: 2026-11, 264, org kind not recorded] Owned by [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) -> *Where a plan's CSVs live*. | For fact (a)'s second pass, run the whole plan again: that is the measured fix. |
| d | A generated category code that collided across levels made a category its own parent. [Measured: 2026-11, 264, org kind not recorded] | Generate codes from the full path, and check uniqueness across every level and catalog the plan loads. |
| e | A configurator test of a bundle must place the quote with configuration rules on. [Measured: 2026-11, 264, org kind not recorded] | See `constraint-models`. |

In this repo, `prepare_product_data` runs `insert_quantumbit_pcm_data` once. The
`test_qb_pcm_idempotency` task loads the plan once, extracts the org, and reloads the
extraction, so its second load replays the one-pass org state, not the CSVs: it is not
fact (a)'s second pass. [Repo: cumulusci.yml; tasks/rlm_sfdmu.py TestSFDMUIdempotency] One pass is enough for QuantumBit: on a fresh one-pass build, all 36
classification attribute rows match `ProductClassificationAttr.csv` (0 missing, 0 differences; a query of the rows' `CreatedDate` and `LastModifiedDate` showed none modified after
creation), run with `python scripts/check_classification_attrs.py --target-org <sf_alias>`. [Measured: 2026-11-23, 264, fresh ent-sb0 scratch org] Why: every QuantumBit
`AttributeNameOverride` and `IsRequired` equals its definition's, and `DefaultValue`, `Description` and `HelpText` match wherever the definition sets one, so the
copy an insert makes already equals the CSV. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/ProductClassificationAttr.csv] [Dev guide: sforce-api-objects-productclassificationattr.md]

After a load of new products, run the `refresh_all_decision_tables` flow and the
`rebuild_search_index` task before placing a quote. That and two more load facts (a `Family`
value missing from the picklist, component fields an insert can't set or values it rejects) are facts (f)–(h) in
[`catalogs-and-loading.md`](references/catalogs-and-loading.md#pcm-load-facts-264).

Two more load constraints that shape the model, from the QB plan: bundle depth is capped by
the org value `MaxBundleDepth` (default 3; the repo's scratch shapes set 5, the highest value used here; the platform ceiling was not traced), and
several PCM lookups are create-only, so a partial failure needs a delete before a reload.
[Repo: datasets/sfdmu/qb/en-US/qb-pcm/README.md; orgs/README.md; sfdmu-data-plans/SKILL.md]

## Sub-files

Read the one your decision needs:

- [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md) — read when designing a
  bundle: static vs configurable rules (and a locked configurable bundle when a fixed kit's
  children recur), group nesting, group vs local cardinality,
  defaults and required components, quantity scaling, price-includes-child, validation.
- [`attributes-and-classifications.md`](references/attributes-and-classifications.md) — read when
  placing attributes: picklists, classifications and subclassifications, the four levels
  where a value can be set, and what pricing and CML need from them.
- [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md) — read when choosing
  selling models and options, component selling models, `IsAssetizable`,
  `IsSoldOnlyWithOtherProds`, ramps and their lifecycle effects, and product images
  (`DisplayUrl`).
- [`catalog-measured-behavior.md`](references/catalog-measured-behavior.md) — read when a new product will not list, configure or place, category listings omit products, search facets or index types misbehave, or you set up variation parents, category disqualification or deep clone.
- [`attribute-measured-behavior.md`](references/attribute-measured-behavior.md) — read when an attribute default is too long, Number values show `x.0`, picklist exclusions or display order do not behave, or labels differ between configurator and line editor.
- [`verified-behavior.md`](references/verified-behavior.md) — read when searching, sorting or translating catalog data through the APIs, or testing a partner user's bundle configure.
- [`catalogs-and-loading.md`](references/catalogs-and-loading.md) — read when organizing catalogs and
  categories, coding them, using `Family`, or turning the model into a plan.
- [`discovery-and-clone.md`](references/discovery-and-clone.md) — read when deciding how reps find products:
  Product Discovery properties, Browse Catalogs prices and selling-model choice, uncategorized products,
  indexed search and guided selection, qualification rules, recommendations, product deep clone.
- [`commercial-patterns.md`](references/commercial-patterns.md) — read when a commercial rule has no single
  setting: tier as attribute or products, temporary price, early-termination fee, one-time charges on renewal.

## Examples

### Worked example — QuantumBit Starter (illustration only; substitute your own)

The repo's fictional QuantumBit catalog models an entry offer as a **configurable bundle**
`QB-BDL-STND` (`Type=Bundle`, `ConfigureDuringSale=Allowed`, `Family=Bundle`,
`IsAssetizable=true`, One-Time default option) with two root groups, each **pick exactly
one** (`MinBundleComponents=1`, `MaxBundleComponents=1`) and each with one default child:

| Group | Children (default first) | Child selling model |
|---|---|---|
| Training | Essentials Training (default), Fundamentals Training | One-Time |
| Maintenance | Silver Hardware Maintenance (default), a second maintenance tier | Silver: Term Annual with the Default Proration Policy |

[Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv, ProductComponentGroup.csv, ProductRelatedComponent.csv, ProductSellingModelOption.csv]

Why this shape: the training choice is a **component**, not an attribute, because each
course is priced and fulfilled on its own. "Exactly one" is a group rule, so it lives in
group cardinality; the pre-selected choice is `IsDefaultComponent` on one child, not
`IsComponentRequired` (which would forbid the alternative). The bundle root is
assetizable, so every child is assetizable whatever its own flag says. [Help: ind.product_catalog_create_bundled_products.htm]

### Routing examples

- "Should storage size be a product or an attribute?" → if each size has its own price
  book entry or SKU, a product or variation product; if price varies by size on one SKU,
  a price-impacting attribute on the classification. This skill.
- "My attribute-based discount stopped applying inside a bundle." → a bundle-context
  override on that attribute. This skill, then `pricing-procedures`.
- "Child lookups load blank in my new PCM plan." → facts (b)–(d) above, then
  `sfdmu-data-plans`.
- "Place says *Could not find product with ID* for a product I just loaded." → the decision-table
  refresh and the search index rebuild after the load: the catalog cannot be browsed until both finish [Owner, 2026-11-29] (fact f in [`catalogs-and-loading.md`](references/catalogs-and-loading.md#pcm-load-facts-264)); `cci task run wait_for_org_readiness` waits for both to finish.
- "A group I set to pick one says its number of child products is out of range, but I
  picked one product." → check whether the product is on two lines (a CML-sized default
  component splits); see
  [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md#cml-sized-default-components).
- "The configurator lets me pick two from a pick-one group." → check the group holds
  products, not child groups: only the lowest-level group's cardinality is enforced at run
  time ([`bundles-and-cardinality.md`](references/bundles-and-cardinality.md#two-kinds-of-cardinality)).
  Then check rules were on (fact e) and that the cardinality reached CML: group changes do
  not sync. `constraint-models`.

## Validation Checks

Before committing a model (CSV changes) or a review of one:

```bash
python scripts/validate_sfdmu_v5_datasets.py               # expected result: AGENTS.md pre-merge checklist
python scripts/ai/check_sfdmu_layering.py                  # Bug 4 shapes in $$ lookups
python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>
```

Review the CSVs for these, each a rule above:

- Every `Type=Bundle` + `ConfigureDuringSale=Allowed` product has all components under a
  group, and no group mixes products with a classification.
- No static bundle has a configurable child, a child without *Include component by default*,
  or an editable quantity.
- No classification component is required or default.
- Every group's `MinBundleComponents` ≤ distinct children, and required children ≤ `MaxBundleComponents`.
- Every `Family` value is a value of the org's `Family` picklist, or the same change adds it
  to the `Product2Family` standard value set.
- No `ProductCategoryProduct` row names a product with `IsSoldOnlyWithOtherProds` true; the
  platform refuses that assignment (and refuses setting the flag true on a product that already has one).
- No `QuantityScaleMethod` is the literal `None`; the 264 picklist rejects it
  ([`bundles-and-cardinality.md`](references/bundles-and-cardinality.md#quantity-scaling-and-lifecycle)).
- Every product has at most one `IsDefault` selling model option; term-defined and
  evergreen options carry a proration policy where proration is wanted.
- Category codes are unique across the org, case-insensitively; no row's `ParentCategory.Code` equals its own `Code`.
- Price-impacting attributes sit on the classification the adjustment names and are not overridden in a bundle.

After a load into an org: run `scripts/check_classification_attrs.py` and follow `references/catalogs-and-loading.md` step 5 for any second pass (fact a), then the `refresh_all_decision_tables` flow and
the `rebuild_search_index` task, run **Validate Product
Definition** on each changed bundle in PCM [Help: ind.product_catalog_bundled_product_validations.htm], and
configure one bundle in the configurator with rules on.

### Org read-back

A plan's exit 0, a flow's success and a Place that works on one product are not the check. Record
the time `T0` (UTC) before the write.

- **A PCM plan load** (`load_sfdmu_data`, `insert_quantumbit_pcm_data`). Wait for: none; SFDMU is
  synchronous. Read the plan's objects back as `sfdmu-data-plans` -> **Org read-back** prescribes:
  query by each object's `externalId` and compare with its CSV (missing rows, duplicates, wrong
  values). For a catalog, capture before the load and after it:
  `python scripts/sfdmu_product_view.py capture --target-org <sf_alias_or_username> --shape <qb|q3> --out <file>.json`,
  then `compare <baseline>.json <candidate>.json` (exit 1 on any difference), shows what the configurator sees.
- **Classification attribute values.** `python scripts/check_classification_attrs.py --target-org <sf_alias_or_username> --plan <plan_dir>`
  (read-only; `--plan` defaults to `datasets/sfdmu/qb/en-US/qb-pcm`, so pass it for any other plan) exits
  0 only when every CSV row exists and its `AttributeNameOverride`, `IsRequired`, `DefaultValue`,
  `Description` and `HelpText` match. It also compares 13 other fields and `UnitOfMeasure.UnitCode`, but a
  difference there prints as INFO and still exits 0, so read the output, not just the exit code. It does
  not list org rows the CSV lacks (it counts them as org-only); use the plan read-back above for those.
- **Decision-table refresh and search index** after the load. Wait for
  `cci task run wait_for_org_readiness --org <cci_alias>` to exit 0: it waits until the tables
  the flow's `refresh_dt_*` steps name are built with none Stale or Failed and the newest search index build is
  complete on the active snapshot. It counts a table as built when it last synced after the org was
  created (`build-harness` -> **Org read-back**) and skips missing or inactive tables (the task's
  description in `cumulusci.yml`), so it does not prove this load's refresh ran. Then read the tables as `decision-tables` -> **Org read-back**
  prescribes. That a given product now appears in catalog search is not covered by a query here:
  "unverified: human must read back" (Place says "Could not find product" until then).
- **A hand edit of a record** (for example `DisplayUrl` on one product). Wait for: none. Before
  the edit, write the expected state to a file, for example
  `{"checks": [{"sobject": "Product2", "match": {"StockKeepingUnit": "<SKU>"}, "fields": {"DisplayUrl": "<value>"}}]}`;
  after it, run
  `python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file>`
  (from a plugin install, the script's full path, run from your own folder).
  Exit 0 is verified (exactly one product with that SKU holds the value); report 1 as the
  mismatch it prints and 2 as "unverified: human must read back". That no other product
  changed is not in the check; review the edit itself for that.
- **A picklist default move** (`IsDefault` on `AttributePicklistValue`). Wait for: none. Query
  `SELECT Id, IsDefault FROM AttributePicklistValue WHERE PicklistId='<id>'`: exactly one row has
  `IsDefault = true`, and it is the intended Id. `ProductClassificationAttr.DefaultValue` is
  not part of this check; read it separately.
- **The index configuration** (`PUT /connect/pcm/index/configurations`, then a Full rebuild). Wait for:
  none for the PUT (a second GET read right after showed it), then the rebuild, which is asynchronous:
  run `cci task run wait_for_org_readiness --org <cci_alias>` (it counts only builds finished after
  `rebuild_search_index`'s saved request time; `check_search_index_readiness` is not the wait, since a built
  org already reads Ready). It also waits on the flow's decision tables
  (through `RLM_DecisionTableManagerController`, which every build deploys), fails when
  none of them is Active, and can hold or fail on an unrelated stale table after an index-only PUT; its request time
  lives in the CCI org config, so it works on CCI orgs only [Repo: `tasks/rlm_wait_for_org_readiness.py`].
  Off CCI, or without that controller, poll the index build logs (the ones `check_search_index_readiness` reads)
  until no build is running and the newest build finished after the time you started the rebuild is COMPLETED on
  the ACTIVE snapshot. That time is the rebuild request's server time (for an API rebuild, the `Date` header of
  the response), not the PUT time. `check_org_readiness` is not that wait: it counts any build since the org was created. Compare the second GET with the
  full list you intended (entry count and every entry; the PUT replaces the list), and search for a product
  the new configuration should make findable or no longer findable. A search that ran before the rebuild
  finished proves nothing; otherwise label it "unverified: human must read back"
  ([`discovery-and-clone.md`](references/discovery-and-clone.md) -> Indexed search and guided selection).
- **A product deep clone** (`POST /connect/pcm/deep-clone`, one product per call). Wait for: none.
  Query `SELECT Id, Name, StockKeepingUnit, IsActive FROM Product2 WHERE Name = '<clone name>'`:
  exactly one row per call you made (a looped batch that failed midway leaves earlier clones). Then
  compare `SELECT COUNT() FROM ProductRelatedComponent WHERE ParentProductId = '<id>'` for the
  source and the clone; the counts must be equal. Values the clone copies (attributes, selling
  model options) are read for both products with the queries in **Discovery** above
  (`ProductClassificationAttr` for the attributes, `ProductSellingModelOption` for the selling model options).

## Open questions

The main open items marked `[Open: ...]` in this skill and its sub-files; each sub-file keeps the full list of its own:

- **Mixed-model bundles.** Co-termination and renewal beyond the measured shapes. The mixed shapes (One-Time or Evergreen root, Term roots whose One-Time or Evergreen children mixed a blank (editable) row with Constant and Proportional rows, nested bundles) were built as UI group ramps and taken through amend and cancel: unstamped, repeated per segment [Measured: 2026-11-29, 264, fresh scratch]. On a second org some bundle shapes were stamped, a model-referenced one among them, and others were not [Measured: 2026-11-29, 264, second fresh scratch]; which shapes, what they settle and what is open are in [`../ramped-quotes/references/ui-group-ramp.md`](../ramped-quotes/references/ui-group-ramp.md#steps), step 4. A ramped early renewal of the One-Time and Evergreen root shapes is refused by the platform [Help: ind.qocal_early_renewal_of_ramped_assets.htm] [Measured: 2026-11-29, 264, second fresh scratch]; a plain early renewal of one segment's root went through (renewal quote created, not ordered) [Measured: 2026-11-29, 264, second fresh scratch].
  See [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md#selling-model-of-the-bundle-root).
- **Static kits and locked configurable bundles.** Invoices of each child of an Evergreen-root or One-Time-root static kit (only a Term Annual root was invoiced), how a locked bundle's children
  amend and whether the lock holds on its renewal, and which `bundlevalidation` messages block an order beyond a
  hand-edited locked child quantity. See
  [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md#static-kit-or-locked-configurable-bundle-when-children-recur).
- **Selling-model message on mixed bundles.** Whether the traced mismatch message blocks save or Place when it does
  show, whether the step runs on the Place path, and whether the shipped `CERT007` rows price, order and renew
  correctly. See [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md).
- **The next release.** Re-run the measured results before relying on them there [Open: re-run the measured results on a scratch org of the next release and compare each].
- **A `Readonly` anchor behind a `$$` lookup.** The open check and its owner are in [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) ->
  *Where a plan's CSVs live*; until it runs, keep the CSV.
- **Sort rules and the `language` parameter** with the gate or data translation on, and the Sort Settings tab
  location: see
  [`verified-behavior.md`](references/verified-behavior.md#1-searching-and-sorting-products-through-the-api).
