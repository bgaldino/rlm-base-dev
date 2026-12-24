# Catalog and discovery: measured behavior (264)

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

The unit of measure needs its Type and its scale set (the scale is required). Both Designtime and Runtime pricing
permission sets are needed; PST prices the unrounded entry. A quantity in (0,1) is promoted to 1 in
the configurator solver (see constraint-models). [M]

## Records you create or deploy

Classification-based dynamic groups, variation parents and category disqualification moved to `product-catalog-loading`:
[`editing-in-an-org.md`](../../product-catalog-loading/references/editing-in-an-org.md#classification-based-dynamic-group).

## Search index, facets and deep clone

Moved to `product-catalog-loading`: [`search-index.md`](../../product-catalog-loading/references/search-index.md#product-search-index-and-facets) and
[`deep-clone.md`](../../product-catalog-loading/references/deep-clone.md#two-clone-routes).
