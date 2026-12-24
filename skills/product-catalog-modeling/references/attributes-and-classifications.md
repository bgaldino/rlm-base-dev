# Attributes and Classifications

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when deciding where an attribute
> lives and where its values are set. Source tags follow the parent skill's convention.

## The chain

```
AttributePicklist ─< AttributePicklistValue
        │ (PicklistId)
AttributeDefinition ─< AttributeCategoryAttribute >─ AttributeCategory
        │
ProductClassificationAttr  (classification level; parent → subclassification inherit)
        │  Product2.BasedOnId → ProductClassification
ProductAttributeDefinition (product level; OverrideContextId set = bundle-context override)
```

[Repo: revenue-cloud-data-model/references/domains/pcm.md; scripts/ai/query_erd.py describe Product2] [Dev guide: sforce-api-objects-productattributedefinition.md]

- **Picklists come first.** An attribute of type picklist needs its picklist to exist; a
  picklist can be reused by several attributes. Picklist value types: Boolean, Date,
  Datetime, Number, Text, Currency, Percent. [Help: ind.product_catalog_picklists.htm]
- **Classifications are the only way to give a product attributes.** A product is based on
  one classification (`Product2.BasedOnId`, a single lookup), which must be Active when you
  select it. [Help: ind.product_catalog_product_classifications.htm; ind.product_catalog_create_bundled_products.htm] [Repo: ERD]
- **Subclassifications** inherit every parent attribute and may add their own: up to three
  levels, up to five children per node. [Help: ind.product_catalog_product_classifications.htm]
- **Attribute categories** group attributes for assignment. Assigning, to a classification
  with no attributes yet, several categories that share attributes fails. Assign the one
  category you prefer for the shared attributes, or, if the preferred category differs per
  attribute, assign the shared attributes individually first and the rest through categories. [Help: ind.product_catalog_considerations_while_assigning_attributes_to_product_classifications.htm]

## Designing the classification tree

| Choice | Trade-off | Downstream |
|---|---|---|
| Put an attribute on the **parent** classification | Defined once, inherited by every subclassification | An attribute-based adjustment cannot use an inherited attribute; selecting one fails validation on save. [Help: ind.pricing_attribute_based_pricing_limits.htm] |
| Put it on the **leaf** classification | Repeated across siblings | Usable by attribute-based pricing for that classification |
| One classification per product line | Simple, few rows | Every product of the line shares one attribute set; per-product differences need product-level configuration |
| Classification as a bundle **classification component** | The bundle offers "any product of this class" | Group, not the class, limits how many; class membership changes do not reach CML. [Help: ind.product_configurator_sync_cml_and_pcm.htm] |

**Rule of thumb:** a **price-impacting** attribute belongs directly on the classification
or subclassification the adjustment names, not on a parent it inherits from. Put purely descriptive or shared
configuration attributes higher. [Help: ind.pricing_attribute_based_pricing_limits.htm]

## Four places a value can be set

| Level | Object | Typical use |
|---|---|---|
| Attribute definition | `AttributeDefinition` (`DefaultValue`, `IsRequired`) | The attribute's global defaults |
| Classification attribute | `ProductClassificationAttr` | Defaults, required, hidden, read-only, excluded picklist values for every product of the class |
| Product attribute | `ProductAttributeDefinition` (no `OverrideContextId`) | One product's configuration of an inherited attribute |
| Bundle-context override | `ProductAttributeDefinition` with `OverrideContextId` = root bundle | The product's attribute inside one bundle only |

[Help: ind.product_catalog_configure_product_attributes.htm; ind.product_catalog_override_product_component_attributes_in_bundles.htm] [Dev guide: sforce-api-objects-productattributedefinition.md, sforce-api-objects-productclassificationattr.md]

Shared fields at the classification, product and override levels: `AttributeNameOverride`
(display name, e.g. Colour shown as "Laptop Colour"), `DefaultValue`, `IsRequired`,
`IsHidden`, `IsReadOnly`, `IsPriceImpacting`, `DisplayType`, min/max value and character
count, `StepValue`, `Sequence`, `Status`. Booleans default `false`; `Status` defaults to
`Draft`. The definition level carries only `DefaultValue` and `IsRequired` of these.
[Help: ind.product_catalog_attribute_fields.htm] [Dev guide: sforce-api-objects-productclassificationattr.md, sforce-api-objects-attributedefinition.md]

**Changes do not cascade for you.** After changing a definition, review the classification
attributes; after changing a classification attribute, review the product attributes; after
changing a product attribute, review its bundle overrides. [Help: ind.product_catalog_attribute_fields.htm]

**Picklist narrowing.** Every picklist value is included by default at classification
level; exclude values there, at the product, or in a bundle override
(`ExcludedPicklistValues` on the classification attribute). [Help: ind.product_catalog_include_or_exclude_picklist_values_in_a_product_classification_attribute.htm; ind.product_catalog_products.htm; ind.product_catalog_create_bundled_products.htm] [Dev guide: sforce-api-objects-productclassificationattr.md]

### Bundle-context overrides: use sparingly

- An override applies to **every instance** of that product in the bundle. [Help: ind.product_catalog_override_product_component_attributes_in_bundles.htm]
- The pricing engine **does not** apply attribute-based adjustments to an attribute with an
  overridden bundle context. Define a price-impacting attribute once; do not override it.
  [Help: ind.pricing_attribute_based_pricing_limits.htm]
- A static bundle needs a default for every attribute of every component. [Help: ind.product_catalog_change_a_configurable_bundle_product_to_a_static_bundle_product.htm]

## Run-time settings

| `IsRequired` | `IsHidden` | `IsReadOnly` | Effect |
|---|---|---|---|
| on | off | on | Visible, has a default, cannot be edited |
| on | off | off | Visible, must have a value, editable |
| off | on | any | Not shown |
| off | off | on | Visible, optional, not editable |

Sliders: Currency/Number/Percent with `DisplayType = Slider`; step > 0, and (max − min) must
divide exactly by the step; default, min and max are all required. [Help: ind.product_catalog_attribute_fields.htm; ind.product_catalog_configure_product_attributes.htm]

## What pricing and configuration rules need

**Attribute-based pricing** (Help: `ind.pricing_attribute_based_pricing_limits.htm`):

- Only active attributes with Is Price Impacting selected. (Help: `ind.pricing_define_price_impacting_attributes.htm`)
- Only attributes assigned directly to the selected classification or subclassification.
- No picklist over a Boolean data type; use a Checkbox/Boolean attribute.
- Numeric values match in the `.0` form (10 is stored as 10.0).
- No bundle-context override on the attribute.

**Configuration rules (CML)** see attributes as variables. Sync carries attribute deletion,
deactivation, value add/remove and default changes, but **not** attributes under a product
class, or newly added attributes. [Help: ind.product_configurator_sync_cml_and_pcm.htm]
Adding an attribute a rule must read is therefore a CML change too (`constraint-models`).

## Adding attributes to an existing product

A product with `BasedOnId` null has no classification, so it cannot carry attributes. Order
for giving such a product picklist attributes (sf CLI `data create record` or any API):

1. `AttributePicklist` as `Draft`. **`Code` is required.**
2. `AttributePicklistValue` rows (`Name`, `Code`, `DisplayValue`, `Value`, `Sequence`, `IsDefault`, `Status = Active`, `PicklistId`).
3. Activate the picklist (`Status = Active`).
4. `AttributeDefinition` with `DataType = Picklist` and `PicklistId`.
5. `ProductClassification` (`Name`, `Code`), then activate it.
6. Optional grouping: `AttributeCategory` (`Name`, `Code`), plus one `AttributeCategoryAttribute`
   per attribute definition linking it to the category.
7. `ProductClassificationAttr` per attribute. **`Name` is required.** Set `AttributeCategoryId`
   **at insert** (it is create-only; to add it later, delete and recreate the row), `DefaultValue`
   to the default picklist value's `Value`, `IsPriceImpacting`, `Sequence` and `Status = Active`.
8. Set `Product2.BasedOnId` to the classification.

Setting `BasedOnId` on a product created no `ProductAttributeDefinition` rows (count 0), yet a quote placed
on it carried a `QuoteLineItemAttribute` for the classification's attribute at its default value
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

Use a Number picklist for numeric choices. No `ProductAttributeDefinition` row is needed: the
product inherits from its classification, so add one only to override a value for that product.

Moving the default of a picklist is an `IsDefault` change on two `AttributePicklistValue` rows
(Wait for: none; the write is synchronous). In
Apex, setting one value false and another true in one DML raised `UNKNOWN_EXCEPTION`, and so did
setting a second value true while the first stayed true; two separate updates (unset, then set)
worked. One REST `composite/sobjects` PATCH worked when it listed the value to unset first and the
value to set second, with `allOrNone` true. Read it back with
`SELECT Id, IsDefault FROM AttributePicklistValue WHERE PicklistId='<id>'` and expect exactly one
`IsDefault = true`, on the intended Id. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
This moves only the picklist rows. `ProductClassificationAttr.DefaultValue` (step 7) and a product
attribute's default are separate edits that do not follow it (see **Changes do not cascade**), and
a CML `@(defaultValue)` is separate again (`constraint-models` -> `measured-cml-behavior.md`).
[Open: whether the configurator's runtime default follows the picklist `IsDefault`, the
classification `DefaultValue`, or both; not measured.]

## Loading attributes

Measured on a 264 build of one PCM plan (the QuantumBit plan does not need a second pass; see [`SKILL.md`](../SKILL.md#loading-the-model)): after the **first** SFDMU insert on a fresh org,
classification attributes' `AttributeNameOverride` and `IsRequired` held the attribute definition's values rather than the plan's;
a second, update pass applied the plan's values. [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] Run `scripts/check_classification_attrs.py` after the load and follow `catalogs-and-loading.md` step 5; one pass is enough for QuantumBit [Measured: 2026-11-23, 264, org kind not recorded]. Traced explanation: on **insert** of a classification attribute the platform copies the attribute definition's `IsRequired`, `DefaultValue`, descriptions, help text and name (`AttributeNameOverride`) into the new row (overwriting a supplied value when the definition's is valid), except for a row that overrides an inherited attribute; an **update** copies nothing, so the stored values stay and a later pass does not reset them. No equivalent copy was found for `ProductAttributeDefinition`. [Platform behaviour, traced] `IsComponentRequired` and `MinBundleComponents` take no value from a definition: no defaulting was found in their save checks (entity defaults not read) (see [`bundles-and-cardinality.md`](bundles-and-cardinality.md#two-kinds-of-cardinality)). A first insert with values that differed from the definition's stored the definition's values in all five fields
(`AttributeNameOverride`, `DefaultValue`, `Description`, `HelpText`, `IsRequired`) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org], and `ProductAttributeDefinition` was not copied [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Number attributes with a min and max and a blank default were refused (the default must be between min and max) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]; give them a default.

`ProductAttributeDefinition.AttributeCategoryId` and `ProductClassificationAttr.AttributeCategoryId`
are create-only: a row first inserted without its category keeps it blank on reload.
[Repo: [sfdmu-data-plans/references/reload-and-status-objects.md](../../sfdmu-data-plans/references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org) → *Reloading a Plan Into a Live Org*]
