# Catalogs, Categories and Family

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when organizing a model for
> browsing, coding it, or choosing `Family` values. Turning it into an SFDMU plan is
> [`product-catalog-loading`](../../product-catalog-loading/SKILL.md); plan
> mechanics are in [`../../sfdmu-data-plans/SKILL.md`](../../sfdmu-data-plans/SKILL.md). Source
> tags follow the parent skill's convention.

## Catalogs

A catalog is the top container; you need at least one. It can stand for a kind of product,
a service line, a sales territory or a business unit. [Help: ind.product_catalog_plan_catalog.htm; ind.product_catalog_catalogs.htm]
Products are placed in a catalog's **categories**, not in the catalog itself
(`ProductCategoryProduct` carries the category and catalog; `CatalogId` is read-only: inserting with it set fails with `Unable to create/update fields: CatalogId`, and a row inserted with only the product and category read back with `CatalogId` set to the category's catalog [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]). [Help: ind.product_catalog_assign_products_to_catalog_cat_and_subcategories.htm] [Repo: scripts/ai/query_erd.py describe ProductCategoryProduct]

| Choice | Trade-off | Downstream |
|---|---|---|
| One catalog | Simplest; one category tree | Every user browses the same tree |
| Catalogs by line or audience | Focused browsing | Each needs its own category tree; a product in two catalogs needs a row per category. Users switch catalogs, or you set a default. [Help: ind.product_catalog_set_default_catalog.htm] |
| Commercial vs technical catalog | Separates what buyers see from what fulfillment needs | Distinguished with product types and record types; the technical side is order orchestration (`dro-plans`). [Help: ind.product_catalog_plan_catalog.htm] |

## Categories

Categories nest (`ParentCategoryId`); a product can sit in several. Each category has a
name, a code, a sort order and *Show In Menu* (`IsNavigational`), which the Product
Discovery UI ignores but its APIs return. [Help: ind.product_catalog_create_catalog_categories_and_subcategories.htm]
Sort order at design time is the order Product Discovery shows. [Help: ind.product_catalog_catalogs.htm]

Categories organize browsing; **classifications** organize attributes. They are separate
trees and need not match. A category tree follows how buyers look for things; a
classification tree follows which products share attributes.
[Help: ind.product_catalog_plan_catalog.htm; ind.product_catalog_product_classifications.htm]

### Coding categories

Codes are what plans match on. The QuantumBit plan keys `ProductCategory` on `Code` alone
and resolves the parent through `ParentCategory.Code`. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/export.json, ProductCategory.csv]

Measured on a 264 build: **a generated category code that collided across levels made a
category its own parent.** [Measured: 2026-11, 264, org kind not recorded] With `Code` as the key, a subcategory
that reuses its parent's code matches the parent's row, and `ParentCategory.Code` then
points at itself.

Rules:

- Make every category code unique across the org, including codes loaded by other plans, compared case-insensitively.
  The same code was refused in the same catalog, a sibling root, another catalog and as a lower-case variant (`DUPLICATE_VALUE`); the describe shows the field unique and not case sensitive; an update to a colliding code was refused too [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
- Derive generated codes from the full path (`<catalog>-<parent>-<name>`), not the name.
  Name-as-code (`GPU`, `PCIe`) reads well but collides as soon as a subcategory shares a
  name with an ancestor.
- Keep code prefixes distinct between objects. QuantumBit uses `PC-` for both category and
  classification codes (`PC-QB-HW-CPU` is a category, `PC-QB-DB` a classification), which
  is legal (they are different objects) but easy to misread in a review. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/ProductCategory.csv, README.md]
- Before a load: no row's `ParentCategory.Code` equals its own `Code`, and no code repeats.

## Product family is a contract

`Product2.Family` is a standard picklist. The 264 Help snapshot documents no pricing or
approval behaviour driven by it; it matters because **your own** automation filters on it.
[Repo: a search of docs/salesforce/264/help/articles/ for Family finds no match; scripts/ai/query_erd.py describe Product2]
In this repo:

| Consumer | How it uses `Family` |
|---|---|
| Billing schedule UI | Lists active products with `Family = 'Software'` (`unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls`) |

Decision tables, approval conditions, flows, Apex and reports in an org can key on it the
same way, by literal value.

| Choice | Trade-off | Downstream |
|---|---|---|
| Family = a coarse product line (Hardware, Software, Services) | Few stable values | Safe to filter on; facets stay short |
| Family mirrors the category tree | Duplicates categories | Every category change becomes a Family change and breaks literal filters |
| Family left blank | No maintenance | Invisible to any family-based facet or rule |

Before renaming or retiring a value, find its consumers: `git grep -nw Family -- force-app unpackaged tasks datasets ':!*.csv' ':!**/staticresources/**'`
in the repo, and the org's decision table sources, approval criteria and flows. The
QuantumBit plan uses Hardware, Software, Services, Bundle and 3rd Party Software, and leaves
Family blank on 171 of 314 products, including the five usage, billing and
no-operating-system products that once carried a literal `None`.
[Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv]
A literal `None` is a value, not an absence: a filter for blank does not match it, so leave
Family blank on a product that has none.

**Add new Family and unit values to their picklists as part of the load, or map the
source's values onto existing ones.** The `Family` picklist is unrestricted, so a load stores any value
through the API, but a value that is not one of the org's picklist values is not offered in
the UI's Family picklist. [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]
`QuantityUnitOfMeasure` likewise stored units that are not among its picklist values (the UI
wasn't checked). [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] A clean load is therefore no check on these values;
compare the plan's distinct `Family` and `QuantityUnitOfMeasure` values with the org's
picklist values before loading. Add a new Family value to the `Product2Family`
standard value set (a metadata deploy) in the same change as the plan that uses it. In this
repo that file is `force-app/main/default/standardValueSets/Product2Family.standardValueSet-meta.xml`;
it lists the values the QuantumBit plan uses and no `None` value; the q3 and mfg PCM plans load values it does
not list. Deploying the set without `None` took it out of what the org offers: the value left
`Product2.Family`'s picklist values and a retrieve of the set no longer listed it, while a
product holding it kept the stored value `None`. Whether the value is deleted or only made
inactive was not checked. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] [Repo: that file; datasets/sfdmu/q3/en-US/q3-pcm/Product2.csv; datasets/sfdmu/mfg/en-US/mfg-pcm/Product2.csv]

## Loading the plan

From model to plan, the PCM load facts (264) and the checks before and after a load moved to
[`product-catalog-loading`](../../product-catalog-loading/SKILL.md) →
[`plan-loading.md`](../../product-catalog-loading/references/plan-loading.md); read it before you write or load the plan.
