# The modeling decisions in full

Read when a row of the table in [SKILL.md](../SKILL.md#the-modeling-decisions) needs its trade-off, its downstream effect or its source, for the evidence behind Quick Rule 1 and two DO NOT rules, or for the full worked example. Moved from SKILL.md unchanged.

## The modeling decisions

Each row is a choice, its trade-off, and what it changes downstream. The sub-files carry
the detail and the sources.

| Choice | Pick A when… / B when… | Trade-off | Downstream effect |
|---|---|---|---|
| **Attribute vs product** | Attribute: a characteristic on one SKU, same price book entry. Product: needs its own SKU, price, selling model, asset or fulfillment line. | Attributes keep the catalog small; each product adds price book entries, options and category rows. | Attribute → no PBE of its own; priced through attribute-based adjustments (classification-bound) or a pricing element that reads attributes, such as a price adjustment matrix or a formula. Product → own PBE per selling model, own asset line. [Help: ind.product_catalog_plan_catalog.htm; ind.pricing_attribute_based_pricing_limits.htm; ind.pricing_add_the_price_adjustment_matrix_element.htm; ind.pricing_formula_based_pricing.htm] |
| **Simple vs bundle** (`Type`) | Bundle when the thing sold is a set of priced/fulfilled parts. | Treat as fixed (simple to Bundle works one way, bundle to simple is refused [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]). | Only bundles carry groups, components and bundle-based adjustments. [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_products.htm; ind.pricing_create_bundle_based_adjustments.htm] |
| **Static vs configurable** (`ConfigureDuringSale`) | Static: a fixed kit. Configurable: the buyer picks parts, quantities or attributes. | Static needs a default for every attribute and fixes children and quantities; configurable needs groups and cardinality. Convertible both ways, but configurable → static also requires no classification components. | Configurable: buyers add or remove children, change quantities and attributes at run time, and CML bundle rules apply. Static: buyers change none of that at run time. [Help: ind.product_catalog_create_bundled_products.htm; ind.product_catalog_change_a_configurable_bundle_product_to_a_static_bundle_product.htm] [Repo: constraint-models/SKILL.md] |
| **Component vs classification component** | One product per row vs "any product based on classification X". | Classification components grow with the catalog but cannot be required or default. | New products of that classification appear in the bundle without a PCM edit; CML sync does not pick up class membership changes. [Help: ind.product_catalog_creation_of_a_bundled_product_structure.htm; ind.product_catalog_local_cardinality.htm; ind.product_configurator_sync_cml_and_pcm.htm] |
| **Cardinality** (group min/max, component min/max/default, required, default) | See [`bundles-and-cardinality.md`](bundles-and-cardinality.md). | Tight cardinality blocks bad quotes but can make a bundle unconfigurable. | CML sync carries component cardinality and *required*; group changes do not sync. [Help: ind.product_configurator_sync_cml_and_pcm.htm] |
| **Where an attribute value is set** | Definition → classification attr → product attr → bundle override. | Lower levels are more specific but must be reviewed when a higher level changes. | Bundle overrides break attribute-based pricing. [Help: ind.product_catalog_attribute_fields.htm; ind.pricing_attribute_based_pricing_limits.htm] |
| **Selling model** | One Time / Term-Defined / Evergreen from the pricing basis. | Each extra model adds a PBE and an option per product. | Proration, renewal and the Subscription price element read it. [`selling-models-and-lifecycle.md`](selling-models-and-lifecycle.md) |
| **`IsAssetizable`** | True when the sale must leave something to amend, renew or cancel. | False keeps the asset table clean for consumables. | Root value overrides children. [Help: ind.product_catalog_create_bundled_products.htm] |
| **`IsSoldOnlyWithOtherProds`** | True for add-ons that must not be sold alone. | The platform refuses it in a category assignment, on flipping it to true on a categorised product, and on a Product Set; no refusal was found as a bundle component or at sale time [Platform behaviour, traced in part], so offer it as a bundle component. | Search hid it because it had no category, not because of the flag; a quote placed by API with it alone was accepted, ordered and activated. [`selling-models-and-lifecycle.md`](selling-models-and-lifecycle.md#issoldonlywithotherprods) [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] |
| **Catalog / category placement** | Catalogs by audience or business unit; categories for browsing. | More catalogs means more category rows to keep coded uniquely. | Drives Product Discovery browsing; categories, not catalogs, hold products. [`catalogs-and-loading.md`](catalogs-and-loading.md) |
| **Family** | A coarse product line other systems filter on. | A free picklist value becomes a contract. | Whatever keys on it (search facets, Apex, rules) breaks on a rename. [`catalogs-and-loading.md`](catalogs-and-loading.md#product-family-is-a-contract) |

## Worked example — QuantumBit Starter (illustration only; substitute your own)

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

## Downstream checks for an attribute choice

Attributes "reduce the number of individual products you need to build". [Help: ind.product_catalog_plan_catalog.htm]

Downstream checks for an attribute choice: if it changes price, it must
be active with `IsPriceImpacting` selected [Help: ind.pricing_define_price_impacting_attributes.htm],
belong directly to the classification the adjustment names, must not be a picklist over a
Boolean data type (use a Checkbox/Boolean attribute), and numeric values match in the `.0`
form. [Help: ind.pricing_attribute_based_pricing_limits.htm]
If a configuration rule must reason about it, CML needs it as an attribute variable; a
change to an attribute *under a product class* does not sync to CML. [Help: ind.product_configurator_sync_cml_and_pcm.htm]

## Evidence behind the rules

The full text of the Quick Rule and the DO NOT rules that `SKILL.md` gives in short.

- Sources in the schema: price book entries and attribute-based adjustments carry a `ProductSellingModelId`
  [Repo: scripts/ai/query_erd.py describe PricebookEntry, describe AttributeBasedAdjustment]; plans key `ProductCategory` on `Code`
  [Repo: datasets/sfdmu/qb/en-US/qb-pcm/export.json].
- Quick Rule 1. **Decide `Product2.Type` first: Help says it cannot be changed after the record is created.**
   Plan a wrong simple/bundle choice as a new product. One 264 article describes an exception: a
   simple product (blank `Type`) can be converted to Bundle, one way. A blank-to-Bundle API update was accepted [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] and
   Bundle-to-blank was refused [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] (see [Bundles and cardinality](bundles-and-cardinality.md)).
   Conversion can affect configuration, quotes, orders and assets. Static ↔ configurable *can* be converted later. [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_conversion_of_bundle_products.htm; ind.product_catalog_convert_simple_product_to_bundle_product.htm]
- **DO NOT** set a component selling model on a configurable bundle's components, or,
  under a new static bundle, a parent selling model other than None or any component selling
  model. [Help: ind.product_catalog_product_relationships.htm; ind.product_catalog_add_components_to_a_static_product_bundle.htm]
  An insert was rejected for the configurable case [Measured: 2026-11-10, 264, existing org]
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] and, under static test bundles, accepted when both models were set and both products had the
  selling model option (inactive on 2026-11-10; inactive and active on 2026-11-24)
  [Measured: 2026-11-10, 264, existing org] [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. The 2026-11-24 static test bundle priced each child at 0 inside the bundle price with no Place or `configure` message [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]; with `DoesBundlePriceIncludeChild` false the children priced at their price book entries [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] ([measured](selling-models-and-lifecycle.md#measured-component-selling-model-rules)).
- **DO NOT** expect a static kit's child to be quoted because its component row exists. With defaults, a static kit's Place added only children whose component row carries selling models; a row without models produced no child line, no message and a successful configure, so the child is not quoted [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. A configurable root placed both children on their own models [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
