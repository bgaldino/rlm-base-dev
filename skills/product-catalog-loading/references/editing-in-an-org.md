# Editing Catalog Records in an Org

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when giving attributes to a product that has none, moving a picklist default,
> replacing an attribute assignment, setting up a dynamic group,
> variation parents or category disqualification, or changing a product image. Source tags follow [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md); `[M]` =
> `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.
> [Org read-back](../SKILL.md#org-read-back) has a check for a picklist default move and for a hand edit of a record. For the other edits here, wait for the
> refresh the recipe names and, where qualification tables or the rows they read are involved, follow
> [`qualification-table-refresh.md`](../../decision-tables/references/qualification-table-refresh.md) for the table that reads the object you
> edited (`ProductCategoryDisqual` for a category disqualification row). Then query the records you created, changed or deleted and compare them with what you intended; what you
> can't read back is "unverified: human must read back".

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
attribute's default are separate edits that do not follow it (see **Changes do not cascade** in [`attributes-and-classifications.md`](../../product-catalog-modeling/references/attributes-and-classifications.md)), and
a CML `@(defaultValue)` is separate again (`constraint-models` -> `measured-cml-behavior.md`).
[Open: whether the configurator's runtime default follows the picklist `IsDefault`, the
classification `DefaultValue`, or both; not measured.]

## Replace and migrate

An attribute assignment's `AttributeDefinitionId` cannot be repointed (delete and recreate to change which attribute it carries) [M]. `AttributeCategoryId` is create-only too; a classification attribute's overrides such as `AttributeNameOverride` and `IsRequired` update in place (both in [`plan-loading.md`](plan-loading.md#loading-attributes)). Conditions can be repointed, `Code` is the stable key, and a
picklist's `DataType` is editable only in Draft. [M]

**Read back.** Query the recreated `ProductClassificationAttr` row (`AttributeDefinitionId`, `AttributeCategoryId`, `AttributeNameOverride`, `IsRequired`, `Status`) and confirm no row for the old definition remains on the classification; compare with what you meant to set.

## Classification-based dynamic group

Use relationship type "Bundle to Product Classification Component", set `Product2.BasedOnId`, and add
the catalog, category and category-product rows. Refresh the price book entry and qualification
decision tables before the configurator opens. 1..1 groups shift the Add button. [M]

**Read back.** Query `Product2.BasedOnId` for the product, the group's component row and the product's `ProductCategoryProduct` row. Then poll `DecisionTable` for each table you refreshed ([Wait for fresh tables before pricing](../../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)) until its later sync stamp is after the refresh start and `RefreshStatus` is `Completed`, with the same stamp on two polls about 30 seconds apart, and run `check_decision_table_freshness`: none of them may read Stale, and Fresh alone is not the test. Only then open the configurator.

## Variation parents

`ProductClass` is not writable; create parents with New Variation Parent. Deploy the attribute
fields and a permission set before the `ProductAttributeSet`; the set's item field is the bare field
name. Parents (not only variations) need a price book entry and a selling model option, plus the
refreshed price book entry, product qualification and category qualification tables, before Browse
Catalogs lists them with pricing on. Attribute values carry no image, Product Variants has display
limits (use a custom widget for more), and the header has no image input. [M]

**Read back.** For each parent (not only its variations), query its `PricebookEntry` and selling model option rows. Then poll `DecisionTable` for each table you refreshed ([Wait for fresh tables before pricing](../../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)) until its later sync stamp is after the refresh start and `RefreshStatus` is `Completed`, with the same stamp on two polls about 30 seconds apart, and run `check_decision_table_freshness`: none of them may read Stale, and Fresh alone is not the test. Only then look at Browse Catalogs.

## Category disqualification

Needs a `ProductCategoryDisqual` row, a decision table of usage `ProductCategoryQualification` and an
`EvaluateCategoryDisqualification` element (the shipped procedure lacks it). Rows go on every leaf
category (no parent cascade) and effective dates are required. Get Categories
`qualificationProcedureName` takes the procedure label. Qualification table rules:
[decision-tables](../../decision-tables/references/qualification-table-refresh.md#qualification-rule-behavior). [M]

**Read back.** Query `ProductCategoryDisqual` and compare its rows with the leaf categories you meant to disqualify (one row each, with effective dates). Then poll `DecisionTable` for each table you refreshed ([the recipe](../../decision-tables/references/qualification-table-refresh.md)) until its later sync stamp is after the refresh start and `RefreshStatus` is `Completed`, with the same stamp on two polls about 30 seconds apart, and run `check_decision_table_freshness`: none of them may read Stale, and Fresh alone is not the test. Only then read Get Categories.

## Product images

`Product2.DisplayUrl` holds the image shown for a product, and Connect product responses return it
as `displayUrl`. [Dev guide: connect-responses-recommended-products-output.md,
connect-responses-guided-selection-output.md, connect-responses-configurator-product-catalog-output.md]
In this repo:

- **QuantumBit uses static-resource paths.** The qb plan stores `/resource/<name>`,
  with the files shipped as static resources in two places: most in
  `unpackaged/post_qb_images/staticresources/`, and six (`powersupply`, `liquidcooler`,
  `nvexpand`, `RAIDController`, `cacheboost`, `cpuheatsink`) in
  `force-app/main/default/staticresources/`. A product with no art of its own points at one
  shared logo, and most do. Every path names a resource that ships in one of the two places;
  point a product at an existing image rather than at a name that does not ship
  (`PROD-455868158` reuses `powerswerve`). [Repo:
  datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv; unpackaged/post_qb_images/staticresources/;
  force-app/main/default/staticresources/] An org built with `qb` on before that fix
  keeps `/resource/omniserver`, which does not resolve, on `PROD-455868158`. Fix that one record:
  `sf data update record --sobject Product2 --where "StockKeepingUnit='PROD-455868158'" --values "DisplayUrl=/resource/powerswerve" --target-org <sf_alias>`
  [Measured: 2026-11-25, 264, existing org]. No follow-up step is needed: a `DisplayUrl` change
  made this way, with no search-index rebuild, showed at once on Browse Catalogs cards and in the
  configurator header (`PROD-455868158` on a qb org; `LLMCERT001` and `CERT007` on a q3 org)
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. Reloading qb-pcm also works, but its Upsert resets
  every qb-pcm record to the plan's values, overwriting edits made on the org; after a reload, run
  [`plan-loading.md`](plan-loading.md#from-model-to-plan) step 6 (the `refresh_all_decision_tables`
  flow, then `rebuild_search_index`).
- **Keep `DisplayUrl` in the product plan's own `Product2.csv`.** An image-only plan that ran
  after the product plan blanked the images whenever the product plan was reloaded alone; the
  URLs now live in the product CSV. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/README.md]
- **Deploy the resource before the plan that points at it.** `prepare_rlm_org` deploys
  `force-app` (`deploy_full`, step 5) and then the qb images
  (`deploy_post_qb_images`) before the product plan (`prepare_product_data`, step 8), so the paths resolve when the first quote
  opens. The images and the plan both follow `qb`, whatever `quantumbit` says; the manufacturing ones (`deploy_post_mfg_images`) both follow `mfg`. A new image is two
  changes in one PR: the resource, and the CSV row. [Repo: cumulusci.yml, prepare_rlm_org steps 5
  and 8; tests/metadata/test_brand_independence.py checks that every path ships]
- **Decide the fallback on purpose.** Choose a shared placeholder for products without art,
  or accept a blank; do not leave the choice to whichever rows were filled in.
- **The q3 plan uses one shipped placeholder for every product.** All 78 rows of
  `datasets/sfdmu/q3/en-US/q3-pcm/Product2.csv` point at `/resource/RLM_product_placeholder`, a
  neutral image in `force-app/main/default/staticresources/`, so q3 follows the rule above: one
  deliberate fallback, not a split by whichever rows happened to have an address. Half of them
  used to hotlink third-party hosts, which break without notice and which the repo has no license
  to use; do not reintroduce such addresses. The dev guide's example responses still show
  external `https` addresses. An org built with `quantumbit` on before that change (most qb
  builds too) keeps the 16 `img-src` trusted sites added for those hosts until they are removed
  in Setup → Trusted URLs; the list is in `datasets/sfdmu/q3/en-US/q3-pcm/README.md`. Remove
  them only after that org's q3 `DisplayUrl` values point at the placeholder: removed first, the
  q3 images that still use those hosts disappear without an error (the fallback below). An org
  where the q3-pcm plan was never loaded can delete the 16 sites at once.
- **An external `https` address loads only from an allowed host.** In Lightning, the page's
  `img-src` policy is the org's `img-src` CSP Trusted Sites plus Salesforce's built-in list
  (`*.ctfassets.net`, `*.cloudinary.com`, `*.salesforce.com`, `*.force.com` and others), with no
  `https:` wildcard; a host in neither is blocked by the browser. Method: the policy was read off
  a Lightning Product2 record page in Chrome, and each address was loaded in that page as a test
  image (`new Image()` with a `securitypolicyviolation` listener): `images.ctfassets.net` loaded
  with no trusted site, a `gstatic` host loaded through its trusted site (deployed by the build
  of that day; the repo no longer ships it, so a fresh build has none), and hosts in neither list
  were blocked. A record page does not render the product image itself; its Details tab
  shows `DisplayUrl` as text. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] So ship
  images as static resources rather than adding a trusted site per host.
- **Catalog cards and the configurator header follow the same rule, and fail silently.** Browse
  Catalogs product cards and the configurator header render `DisplayUrl`; an allowed host
  (`images.ctfassets.net` with no trusted site) and a static resource (`/resource/powerswerve`,
  `/resource/RLM_product_placeholder`) both render. A host outside `img-src` shows no error: the
  card falls back to Salesforce's own `/img/industriesCpq/plp-image-placeholder.svg`, the image a
  blank `DisplayUrl` gets, and the configurator leaves the image block out. Seen on test quotes in
  Chrome. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] So a bad or disallowed external `DisplayUrl` goes
  unnoticed in a demo until someone looks for the picture.

In the qb plan, all but one of the 314 products carry a `DisplayUrl`, in 53 distinct values,
and one logo covers 220 of them. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv]
