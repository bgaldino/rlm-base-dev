---
name: product-catalog-modeling
description: >-
  Turn commercial offerings into a Revenue Cloud Product Catalog Management (PCM)
  model: product vs attribute vs component, static vs configurable bundles, component
  groups and cardinality, classifications and attribute overrides, selling models and
  options, IsSoldOnlyWithOtherProds and IsAssetizable, catalogs, categories and Family.
  Use when designing or reviewing a catalog before it is built or loaded, or when a
  modeling choice explains a pricing, configurator or asset-lifecycle symptom. Use
  product-catalog-loading to load the model, edit it in an org, index or clone it, and
  revenue-cloud-data-model for raw schema.
metadata:
  area: configuration
  title: "Product Catalog Modeling"
  router: "Model a product catalog: product vs attribute vs component, bundles and cardinality, classifications, selling models, lifecycle flags, catalogs and categories"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Product Catalog Modeling — From Offer to PCM Model

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to decide **how** a set of things a business sells becomes PCM records:
which are products, attributes or bundle components, how
they are grouped and counted, sold over time, and organized for browsing. It guides no load, deploy or record edit: those, the search index and cloning are
[product-catalog-loading](../product-catalog-loading/SKILL.md). Browsing changes made in Setup, and their check: `discovery-and-clone.md`. Schema: `revenue-cloud-data-model`; configuration rules: `constraint-models`.

Every product claim carries its source: `[Help: <article>]`, `[Dev guide: <article>]`, `[Repo: <file>]`,
`[Measured: <date>, 264, <org>]`, `[Platform behaviour, traced]` (or `traced in part`) or `[inferred]`; `[Open: …]` names the
check that would settle a point. A result from an `existing org` or with `org kind not recorded` is not evidence about
fresh builds ([source-tags.md](references/source-tags.md)).

## Quick Rules

1. **Decide `Product2.Type` first: Help says it cannot be changed after the record is created.**
   Plan a wrong simple/bundle choice as a new product. The one exception is a simple product (blank `Type`) to Bundle: a blank-to-Bundle
   API update was accepted and Bundle-to-blank refused [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
   Conversion can affect configuration, quotes, orders and assets. Static ↔ configurable *can* be converted later.
   [Help: ind.product_catalog_create_simple_products.htm; ind.product_catalog_convert_simple_product_to_bundle_product.htm]
2. **A choice is an attribute unless something downstream needs it as its own record**:
   its own SKU, price book entry, selling model, asset, fulfillment line or category
   placement. Then it is a product (a component, or a variation product). See
   [Product vs attribute vs component](#product-vs-attribute-vs-component).
3. **Configurable bundle components live under groups, never directly under the root**,
   and groups nest at most two levels. Component cardinality counts *quantity*. Group
   cardinality counts *distinct* components in Help, but counted **lines** at run time, so
   keep each component on one line ([both kinds](references/bundles-and-cardinality.md#two-kinds-of-cardinality)).
   [Help: ind.product_catalog_products.htm; ind.product_catalog_group_cardinality.htm] [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]
4. **Attributes reach a product only through a product classification.** Put an attribute
   that drives a price on the classification the adjustment names, not on its parent, and
   never override it in a bundle context. [Help: ind.product_catalog_product_classifications.htm; ind.pricing_attribute_based_pricing_limits.htm]
5. **Pick the selling model from how the charge recurs** (once, for a fixed term, until
   cancelled), then give the product one `ProductSellingModelOption` per model it can be
   sold on, with at most one `IsDefault`. Price book entries and attribute-based adjustments
   carry a `ProductSellingModelId`. [Help: ind.product_catalog_product_selling_model.htm] [Dev guide: sforce-api-objects-productsellingmodeloption.md]
6. **`IsAssetizable` on a bundle root governs every child**; it decides whether the sale
   leaves an asset that amend, renew and cancel can act on. [Help: ind.product_catalog_create_bundled_products.htm; ind.qocal_asset_lifecycle.htm]
7. **Category codes must be unique across the org, including codes loaded by other plans, compared case-insensitively.** A plan keyed on
   `ProductCategory.Code` resolves a parent by code, so a child that reuses its parent's
   code becomes its own parent. [Measured: 2026-11, 264, org kind not recorded]
8. **Load the finished model with `product-catalog-loading`**: it has the first-insert checks.

## DO NOT

- **DO NOT** model a simple product you may later need to bundle (or the reverse) on the
  assumption you can flip `Type` (Quick Rule 1).
- **DO NOT** put a configurable product (simple or bundle) under a **static** bundle, or
  leave a static bundle's child without *Include component by default*. [Help: ind.product_catalog_add_components_to_a_static_product_bundle.htm]
- **DO NOT** set *Require this component* or *Include component by default* on a
  **product classification** component. [Help: ind.product_catalog_local_cardinality.htm]
- **DO NOT** set a component selling model on a configurable bundle's components, or,
  under a new static bundle, a parent selling model other than None or any component selling
  model. [Help: ind.product_catalog_product_relationships.htm; ind.product_catalog_add_components_to_a_static_product_bundle.htm]
  The platform rejected the configurable case but accepted a static one with both models and both options set [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org],
  so don't rely on it to stop you ([measured rules](references/selling-models-and-lifecycle.md#measured-component-selling-model-rules)).
- **DO NOT** override a price-impacting attribute in a bundle context. The attribute-based
  adjustment stops applying. [Help: ind.pricing_attribute_based_pricing_limits.htm]
- **DO NOT** rename a `Family` value or a category/classification code that is already in
  use without first searching for consumers that match it as a literal. See
  [Family](references/catalogs-and-loading.md#product-family-is-a-contract).
- **DO NOT** test a bundle in the configurator, or headlessly, with configuration rules
  off. Place the quote with rules **on**; a result with rules off says nothing about the
  model. [Measured: 2026-11, 264, org kind not recorded]
- **DO NOT** expect a static kit's child to be quoted because its component row exists. With defaults, a component row without a selling
  model produced no child line, no message and a successful configure [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]
  ([detail](references/modeling-decisions.md#evidence-behind-the-rules)).
- **DO NOT** hardcode the QuantumBit names here as the model to build; they are an example. Discover your own instances first.
- **DO NOT** cite or copy content from the private `.agents/artifacts/` tree, and do not name a real
  customer or brand in a model, example or commit.

## Entry Conditions

| Task | Use this skill? | Notes |
|---|---|---|
| Design a catalog for a new offering, vertical or demo shape | Yes | Start at [Discovery](#discovery), then the decision table. |
| Decide whether an option is an attribute, a component or a separate product | Yes | [Product vs attribute vs component](#product-vs-attribute-vs-component). |
| Set group/component cardinality, defaults, required components | Yes | `bundles-and-cardinality.md`. |
| Choose selling models, proration policy, `IsAssetizable`, `IsSoldOnlyWithOtherProds` | Yes | `selling-models-and-lifecycle.md`; proration setup: `pricing-setup/references/proration-and-selling-models.md`. |
| Review a PCM plan's CSVs for modeling mistakes before a PR | Yes | Then `product-catalog-loading` for the load and `sfdmu-data-plans` for plan mechanics. |
| Load a plan, edit records in an org, rebuild the search index, clone a product | No | `product-catalog-loading`. |
| Write or fix `export.json`, externalIds, passes, `$$` columns | No | `sfdmu-data-plans`; the PCM-specific load facts are in `product-catalog-loading`. |
| Look up a PCM field, relationship or SOQL shape | No | `revenue-cloud-data-model` (`scripts/ai/query_erd.py`). |
| Write CML rules, ports, `.ffxblob` | No | `constraint-models`; what the catalog hands CML is here. |
| Configure pricing elements, adjustments, recipes; fulfillment decomposition | No | `pricing-procedures`, `pricing-setup`; `dro-plans`. |

## Discovery

Find what exists before you model on top of it. [`discovery-queries.md`](references/discovery-queries.md) has the
read-only queries (product shapes, classifications and attributes, one bundle, selling models, categories, `Family`) and what the repo ships offline.

## The modeling decisions

Trade-offs, full effects, sources and the `IsAssetizable` row: [`modeling-decisions.md`](references/modeling-decisions.md); read the
row before you choose.

| Choice | When | Downstream effect |
|---|---|---|
| **Attribute vs product** | See [the questions below](#product-vs-attribute-vs-component). | An attribute has no price book entry of its own; a product has one per selling model, and its own asset line. |
| **Simple vs bundle** (`Type`) | Bundle when the thing sold is a set of priced/fulfilled parts. | Only bundles carry groups, components and bundle-based adjustments. |
| **Static vs configurable** (`ConfigureDuringSale`) | Static: a fixed kit. Configurable: the buyer picks parts, quantities or attributes. | Static: buyers change none of that at run time. Configurable: CML bundle rules apply. |
| **Component vs classification component** | One product per row vs "any product based on classification X". | New products of the class appear without a PCM edit, but CML sync doesn't pick them up. |
| **Cardinality** | See [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md). | CML sync carries component cardinality and *required*; group changes do not sync. |
| **Where an attribute value is set** | Definition → classification attr → product attr → bundle override. | Bundle overrides break attribute-based pricing. |
| **Selling model** | One Time / Term-Defined / Evergreen from the pricing basis. | Proration, renewal and the Subscription price element read it. |
| **`IsSoldOnlyWithOtherProds`** | True for add-ons that must not be sold alone. | The platform refuses it in a category, so offer it as a bundle component. No refusal was found at sale time [Platform behaviour, traced in part]: an API quote with it alone was ordered and activated [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]. |
| **Catalog / category placement** | Catalogs by audience or business unit; categories for browsing. | Categories, not catalogs, hold products. |
| **Family** | A coarse product line other systems filter on. | Whatever keys on it (search facets, Apex, rules) breaks on a rename. |

### Product vs attribute vs component

Ask, in order, and stop at the first yes:

1. **Is it fulfilled, assetized, renewed or invoiced separately?** → its own product. A
   bundle **component** if it is sold inside something; a standalone product if not.
   Service components billed by milestone: [billing-setup](../billing-setup/references/measured-264.md), M11.
2. **Does it have its own price that is not a function of the parent's attributes, or its
   own selling model?** → its own product (a component if bought inside a bundle). PBEs
   are keyed by product and selling model. [Repo: pricing-setup/references/price-books.md]
3. **Does every combination need its own SKU for tracking, but buyers should pick from one
   screen?** → **variation products** under a variation parent (up to 5 attributes in a
   variation attribute set; the parent cannot be purchased; turning variants off after use
   can cause errors and data inconsistencies). [Help: ind.product_catalog_create_product_variants_in_revenue_cloud.htm; ind.product_catalog_turn_on_product_variants.htm]
4. **Otherwise** → an **attribute** on the product's classification. Size, colour,
   capacity, region of a single SKU. [Help: ind.product_catalog_plan_catalog.htm]

If the attribute changes price or a configuration rule must reason about it, check the conditions in
[modeling-decisions.md](references/modeling-decisions.md#downstream-checks-for-an-attribute-choice) first
(among them: `IsPriceImpacting`, no picklist over a Boolean, numeric values in the `.0` form, an attribute variable in CML).

## Sub-files

Read the one your decision needs:

- [`bundles-and-cardinality.md`](references/bundles-and-cardinality.md): read when designing a bundle: static, configurable or locked
  configurable, group nesting, both cardinalities, defaults, required components, quantity scaling, price-includes-child, validation.
- [`attributes-and-classifications.md`](references/attributes-and-classifications.md): read when placing attributes: picklists,
  classifications, the four levels where a value can be set, what pricing and CML need.
- [`selling-models-and-lifecycle.md`](references/selling-models-and-lifecycle.md): read when choosing selling models and options, component
  selling models, `IsAssetizable`, `IsSoldOnlyWithOtherProds`, or ramps.
- [`catalogs-and-loading.md`](references/catalogs-and-loading.md): read when organizing and coding catalogs and categories, or using `Family`.
- [`discovery-and-clone.md`](references/discovery-and-clone.md): read when deciding how reps find products: Product Discovery properties,
  Browse Catalogs prices, uncategorized products, qualification rules, recommendations.
- [`commercial-patterns.md`](references/commercial-patterns.md): read when a commercial rule has no single setting: tiers, temporary
  price, early-termination fee, one-time charges on renewal.
- [`modeling-decisions.md`](references/modeling-decisions.md): read for a decision's trade-off, evidence and sources.
- [`discovery-queries.md`](references/discovery-queries.md): read when querying an org's catalog.
- [`catalog-measured-behavior.md`](references/catalog-measured-behavior.md): read when a new product will not list, configure or place, or category
  listings omit products.
- [`attribute-measured-behavior.md`](references/attribute-measured-behavior.md): read when an attribute default is too long, Number values show
  `x.0`, picklist exclusions or display order misbehave, or labels differ between configurator and line editor.
- [`verified-behavior.md`](references/verified-behavior.md): read when searching, sorting or translating catalog data through the APIs, or testing a
  partner user's bundle configure.
- [`source-tags.md`](references/source-tags.md): read when you need to know what a tag or org kind proves.
- [`open-questions.md`](references/open-questions.md): read before promising mixed-model bundle renewals, static or locked kit invoices and
  amendments, sort rules or the `language` parameter, or relying on a result in the next release.

## Examples

### Worked example — QuantumBit Starter (illustration only; substitute your own)

`QB-BDL-STND`: a configurable bundle with two **pick exactly one** groups. Training is a **component**, not an attribute, because
each course is priced and fulfilled on its own; the pre-selected child is `IsDefaultComponent`, since `IsComponentRequired` would
forbid the alternative ([records and reasons](references/modeling-decisions.md#worked-example--quantumbit-starter-illustration-only-substitute-your-own)).

### Routing examples

- "Should storage size be a product or an attribute?" → if each size has its own price
  book entry or SKU, a product or variation product; if price varies by size on one SKU,
  a price-impacting attribute on the classification.
- "My attribute-based discount stopped applying inside a bundle." → a bundle-context
  override on that attribute; then `pricing-procedures`.
- "A group I set to pick one says its number of child products is out of range, but I
  picked one product." → check whether the product is on two lines: [a CML-sized default
  component splits](references/bundles-and-cardinality.md#cml-sized-default-components).
- "The configurator lets me pick two from a pick-one group." → check the group holds
  products, not child groups: only the lowest-level group's cardinality is enforced at run
  time ([both kinds](references/bundles-and-cardinality.md#two-kinds-of-cardinality)).
  Then check configuration rules were on and that the cardinality reached CML: group changes do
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
  ([quantity scaling](references/bundles-and-cardinality.md#quantity-scaling-and-lifecycle)).
- Every product has at most one `IsDefault` selling model option; term-defined and
  evergreen options carry a proration policy where proration is wanted.
- Category codes are unique across the org, case-insensitively; no row's `ParentCategory.Code` equals its own `Code`.
- Price-impacting attributes sit on the classification the adjustment names and are not overridden in a bundle.

After a load ([its checks](../product-catalog-loading/SKILL.md#validation-checks)): run **Validate Product Definition** on each changed bundle and configure one with rules on.
