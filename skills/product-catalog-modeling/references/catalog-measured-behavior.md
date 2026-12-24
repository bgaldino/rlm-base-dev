# Catalog, loading and discovery: measured behavior (264)

> Sub-file of [`SKILL.md`](../SKILL.md). `[M]` = `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.
> Extends [`catalogs-and-loading.md`](catalogs-and-loading.md) and
> [`discovery-and-clone.md`](discovery-and-clone.md).

## Categories and products

- Category listings do not include subcategory products on 264. Assign a product to each ancestor
  category as well (the QB Hardware tree does this). An optional flow can maintain the ancestor
  rows. [M]
- Browse Catalogs and Quick Add list inactive price book entries, and Save then fails. Search
  responses carry `pricingModel` for each price. [M]
- A new product is not placeable until its price book entry decision table
  (`Price_Book_Entry_Decision_Table_v2`) is refreshed. A category is not needed to place it: a
  product with no category placed by API was accepted [Measured: 2026-11-11, 264, scratch]
  ([`discovery-and-clone.md`](discovery-and-clone.md)). It is not listable or configurable until the product and category qualification
  tables are refreshed too, plus an incremental index build for search. Include all of that in any
  new-product scaffold. [M]
- `IsHidden` changes reach the line editor side panel on the next load with no decision-table
  refresh. [M]
- Browse Catalogs and Quick Add search only on Enter (Quick Add needs 3 or more characters).
  `findProducts` from Apex took about 66 ms. [M]
- With no `orderBy`, indexed product search returns a ranked order, not exact-match-first. [M]

## Triggers and field limits

- `PricebookEntry` and `ProductRelatedComponent` accept neither flows nor Apex triggers; use a CDC
  trigger. Line attribute objects take no custom fields or triggers. [M]
- Static parents require `IsDefaultComponent = true`; an omitted value stores false. [M]
- `Product2.UnitOfMeasureId` is create-only. [M]
- A `ProductRelatedComponent` with non-editable Constant quantity scaling shows null Min and Max. [M]
- A `ProductRelatedComponent` `MinQuantity` of 0 is rejected. [M]

## Decimal quantities

Set the unit of measure Type, and set its scale (required). Both Designtime and Runtime pricing
permission sets are needed; PST prices the unrounded entry. A quantity in (0,1) is promoted to 1 in
the configurator solver (see constraint-models). [M]

## Product search index and facets

- Facets need a non-null `facetDisplayRank` plus a full index rebuild; a null rank returns no
  facets. The facet panel starts collapsed; Expand All is under Filter Options. [M]
- Index metadata types: Number is searchable but not facetable (`PCM_INDEX_CONFIGURATION_011`); Date
  is not indexable (`_006`); multi-select picklists and Boolean are facetable. An unfiltered list
  returns Product2 facets only. Criteria on unindexed fields are silently ignored; do not treat
  `gte`/`lte` as a range route. [M]
- A `ProductDynamicAttribute` index entry must be turned off (`isFacetable` and `isSearchable`
  false), not omitted, when restoring a configuration. [M]
- Removing a language from the index setting was rejected (`PCM_INDEX_SETTING_50061`). [M]
- The Product Discovery default component-group window may not use the PCM index for code or SKU
  search (Browse Catalogs does). `[Open: check on the target org]`

## Classification-based dynamic group

Use relationship type "Bundle to Product Classification Component", set `Product2.BasedOnId`, and add
the catalog, category and category-product rows. Refresh the price book entry and qualification
decision tables before the configurator opens. 1..1 groups shift the Add button. [M]

## Variation parents

`ProductClass` is not writable; create parents with New Variation Parent. Deploy the attribute
fields and a permission set before the `ProductAttributeSet`; the set's item field is the bare field
name. Parents (not only variations) need a price book entry and a selling model option, plus the
refreshed price book entry, product qualification and category qualification tables, before Browse
Catalogs lists them with pricing on. Attribute values carry no image, Product Variants has display
limits (use a custom widget for more), and the header has no image input. [M]

## Category disqualification

Needs a `ProductCategoryDisqual` row, a decision table of usage `ProductCategoryQualification` and an
`EvaluateCategoryDisqualification` element (the shipped procedure lacks it). Rows go on every leaf
category (no parent cascade) and effective dates are required. Get Categories
`qualificationProcedureName` takes the procedure label. Qualification table rules:
[decision-tables](../../decision-tables/references/qualification-table-refresh.md#qualification-rule-behavior). [M]

## Deep clone

Two routes; do not apply one's prerequisites to the other.

- **Product clone.** `/connect/pcm/deep-clone` is documented [Dev guide: `connect-resources-deep-clone`]
  and worked; no standard invocable route is documented. Same-org OAuth for it needs PKCE plus an
  Auth Provider secret. [M]
- **Quote clone** ([quote-negotiation-rounds](../../quote-negotiation-rounds/references/deep-clone.md)). An
  inactive entry fails the clone and leaves an empty Copy header; new entries give a missing-label
  `ProductDetailsNotFound` until the price book entry decision table is refreshed. [M]
