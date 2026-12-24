---
name: product-catalog-loading
description: >-
  Load a product catalog into an org, edit it there, rebuild the catalog search index,
  set up browsing and qualification, and clone products (deep clone) in Revenue Cloud Product Catalog Management (PCM), and read
  each change back. Covers turning a catalog model into a data plan, load order, the
  classification attribute check and when a second pass is needed, attributes and picklist
  defaults changed on a live org, product images (DisplayUrl), searchable and filterable
  fields, Full and Partial index rebuilds, and guided selection. Use when Place says "Could
  not find product", a loaded product does not show in search, a load left attribute values
  wrong, or a category became its own parent. Use product-catalog-modeling to decide what
  the catalog should be, sfdmu-data-plans for export.json, externalIds and passes, and
  quote-negotiation-rounds to clone a quote.
metadata:
  area: configuration
  title: "Product Catalog Loading"
  router: "**Load a product catalog** and change it in an org: plan load and its checks, attribute and image edits, browsing and qualification set up in Setup, the search index and facets, product deep clone, reading each back"
  version: "1.0.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Product Catalog Loading — Load, Edit, Index and Clone

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when the model is decided and the records must get into an org, change there, be found by
search, or be copied. What to model is [product-catalog-modeling](../product-catalog-modeling/SKILL.md); the
mechanics of a plan file are [sfdmu-data-plans](../sfdmu-data-plans/SKILL.md).
Claims carry `[Help: …]`, `[Dev guide: …]`, `[Repo: …]`, `[Measured: <date>, <release>, <org>]`,
`[Platform behaviour, traced]` or `[inferred]`; `[Open: …]` names the check that would settle a point. What each tag
and org kind proves: [source-tags.md](../product-catalog-modeling/references/source-tags.md).

## Quick Rules

1. **Derive a new plan from the QuantumBit one.** Copy `datasets/sfdmu/qb/en-US/qb-pcm/`, cut it to your
   objects and keep its externalIds unless you have a reason in `sfdmu-data-plans` terms ([From model to plan](references/plan-loading.md#from-model-to-plan)).
2. **After a PCM load, run `scripts/check_classification_attrs.py` and follow
   [`plan-loading.md`](references/plan-loading.md#from-model-to-plan) step 5.** On the measured plan, the first insert left
   classification attributes' `AttributeNameOverride` and `IsRequired` at the attribute definition's values rather than the
   plan's [Measured: 2026-11, 264, org kind not recorded]. Run a second pass only when step 5 says so.
3. **After a load that adds products, run the `refresh_all_decision_tables` flow and the `rebuild_search_index` task, then
   wait for both** with `wait_for_org_readiness`, before placing a quote. Until then Place answered "Could not find product
   with ID …" [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] and the catalog can't be browsed [Owner, 2026-11-29].
4. **Category codes are unique across the org, including codes loaded by other plans, compared case-insensitively.** In a
   plan keyed on `ProductCategory.Code`, a child that reuses its parent's code becomes its own parent [Measured: 2026-11, 264, org kind not recorded].
5. **The index configuration call replaces the whole list.** GET it, PUT the full intended list, GET it again, then run a
   Full rebuild and wait for that rebuild before judging a search
   ([search-index.md](references/search-index.md#indexed-search-and-guided-selection)).
6. **Deep clone copies one product per call** and accepts only a new `Name`; change the code, active flag and dates
   afterwards [Dev guide: `connect-resources-deep-clone`, `connect-requests-deep-clone-input`]
   ([deep-clone.md](references/deep-clone.md)).
7. **Read every write back** ([Org read-back](#org-read-back)): a plan's exit 0, a flow's success or one Place that
   works is not the check.

## DO NOT

- **DO NOT** extract an org before `check_classification_attrs.py` exits 0. The extract would bake the attribute definition's values
  into the CSVs.
- **DO NOT** insert a `ProductClassificationAttr` or `ProductAttributeDefinition` without its
  `AttributeCategoryId` if you want one. The field is create-only, so it cannot be added by
  update afterwards; delete and recreate the row. Create the category and its
  `AttributeCategoryAttribute` links first. See
  [adding attributes](references/editing-in-an-org.md#adding-attributes-to-an-existing-product).
- **DO NOT** send a partial list to `PUT /connect/pcm/index/configurations`: entries left out are removed
  [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
- **DO NOT** use `check_search_index_readiness` or `check_org_readiness` as the wait for a rebuild. Both count any build
  since the org was created, so an org that already had one passes at once.
- **DO NOT** start a second rebuild to hurry the first: starting one cancels any rebuild in progress
  [Help: `ind.product_catalog_index_the_product_catalog`].
- **DO NOT** reload a plan over edits made on the org without weighing the loss. A qb-pcm reload works, but its Upsert resets every qb-pcm
  record to the plan's values ([product images](references/editing-in-an-org.md#product-images)); one record is an edit, not a reload.
- **DO NOT** loop deep clone without a log per product. A loop is not atomic: a failure midway leaves the earlier clones
  [Dev guide: `connect-resources-deep-clone`] [Platform behaviour, traced] (the loop itself is `[inferred]`).
- **DO NOT** change a plan's `Upsert` to `Insert` with `deleteOldData: true` without explicit user approval (`AGENTS.md`).

## Entry Conditions

| Task | Use this skill? | Notes |
|---|---|---|
| Turn a decided model into a PCM plan and load it | Yes | [plan-loading.md](references/plan-loading.md), then `sfdmu-data-plans` for mechanics. |
| Explain a value, parent or lookup a PCM load left wrong or blank | Yes | [PCM load facts](references/plan-loading.md#pcm-load-facts-264). |
| Give attributes to a product, move a picklist default, set up variation parents or category disqualification, change an image in an org | Yes | [editing-in-an-org.md](references/editing-in-an-org.md). |
| Make a field searchable or filterable, rebuild the index, set up guided selection | Yes | [search-index.md](references/search-index.md). |
| Change how reps browse, or which qualification procedure runs | Yes | [browsing-setup.md](references/browsing-setup.md). |
| Copy a product | Yes | [deep-clone.md](references/deep-clone.md). |
| Copy a quote | No | `quote-negotiation-rounds`. |
| Decide product, attribute or component, cardinality, selling model, categories | No | `product-catalog-modeling`. |
| Decide how reps browse, or which products they may see | No | `product-catalog-modeling` → `discovery-and-clone.md`. |
| Write or fix `export.json`, externalIds, passes, `$$` columns | No | `sfdmu-data-plans`. |
| Load prices | No | `pricing-setup`. |
| A decision table is stale or won't refresh | No | `decision-tables`. |

## Workflow

### Load a catalog

1. Settle the model and run the modeling skill's
   [Validation Checks](../product-catalog-modeling/SKILL.md#validation-checks) on the CSVs.
2. Compare the plan's distinct `Family` and `QuantityUnitOfMeasure` values with the org's picklist values: a value outside
   the picklist loads without an error, and such a `Family` is not offered in the UI [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]
   ([new values](references/plan-loading.md#new-family-and-unit-values)).
3. Load and check as in [plan-loading.md](references/plan-loading.md#from-model-to-plan); load again only if its
   step 5 directs it; the commands follow step 6.
4. Refresh the tables, rebuild the index, wait for both.
5. Read back, then run **Validate Product Definition** and configure one bundle ([checks](#validation-checks)).

One pass is enough for the QuantumBit plan [Measured: 2026-11-23, 264, fresh ent-sb0 scratch org]. The eight PCM load facts, in short (b and c are
general SFDMU behaviour, seen on a PCM plan); read
[the full table](references/plan-loading.md#pcm-load-facts-264) before acting on one:

| Fact | What it is about |
|---|---|
| a | First insert leaves classification attribute values at the definition's |
| b | A `Readonly` anchor with no CSV, reached through a `$$` column, left lookups unresolved (one plan; cause open) |
| c | A repeated object needs `useSeparatedCSVFiles: true` to get its own pass 2 data |
| d | A category code that collides across levels makes a category its own parent |
| e | A configurator test must place the quote with configuration rules on |
| f | Place can't find a new product until the refresh and the index build finish |
| g | A `Family` value outside the picklist is stored but not offered |
| h | Component fields an insert can't set, and values it rejects |

Several PCM lookups are create-only, so a partial failure needs a delete before a reload.
[Repo: datasets/sfdmu/qb/en-US/qb-pcm/README.md]

### Change it in an org

Write the expected state first, make the edit, then compare. Many catalog changes need an index rebuild afterwards, some of them a Full one
[Help: `ind.product_catalog_index_products`]; the lists are in
[search-index.md](references/search-index.md#indexed-search-and-guided-selection). A `DisplayUrl` change on the record showed at once on Browse Catalogs cards
and in the configurator header with no rebuild [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org].

## Sub-files

- [`plan-loading.md`](references/plan-loading.md): read when writing, loading or checking a PCM plan: the seed plan and its object
  order, the bounded second-pass rule, the commands, load facts (a) to (h), new `Family` and unit values, what an insert does to attribute values.
- [`editing-in-an-org.md`](references/editing-in-an-org.md): read when giving attributes to a product that has none, moving a
  picklist default, replacing an attribute assignment, setting up a classification-based dynamic group, variation parents or category
  disqualification, or changing a product image or its host.
- [`search-index.md`](references/search-index.md): read when changing what search matches or filters, choosing Full or Partial,
  waiting for a rebuild, restoring a configuration, or setting up guided selection.
- [`browsing-setup.md`](references/browsing-setup.md): read when changing the browse flow, Product Discovery Settings or the
  qualification procedure, or listing products elsewhere.
- [`deep-clone.md`](references/deep-clone.md): read when copying products: the API and its limits, what can be customized, and how
  a product clone differs from a quote clone.

## Examples

- "Place says *Could not find product with ID* for a product I just loaded." → the decision-table
  refresh and the search index rebuild after the load: the catalog cannot be browsed until both finish [Owner, 2026-11-29]
  ([fact f](references/plan-loading.md#pcm-load-facts-264)); `cci task run wait_for_org_readiness` waits for both to finish.
  Which tables a new product needs before it can be placed, listed or configured:
  [catalog-measured-behavior.md](../product-catalog-modeling/references/catalog-measured-behavior.md#categories-and-products).
- "Child lookups load blank in my new PCM plan." → [facts (b)–(d)](references/plan-loading.md#pcm-load-facts-264), then
  `sfdmu-data-plans`.
- "Make a custom Product2 field filterable." → GET the index configuration, PUT the whole list with the new entry (a facet needs a
  non-null `facetDisplayRank` [Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]), GET and compare,
  Full rebuild, wait, search. Only Picklist and Boolean fields can be filterable
  [Help: `ind.product_catalog_configure_search_options`].
- "Copy this bundle ten times." → ten deep clone calls, each logged and read back; codes and dates updated later.

## Validation Checks

Before a load, offline:

```bash
python scripts/validate_sfdmu_v5_datasets.py               # expected result: AGENTS.md pre-merge checklist
python scripts/ai/check_sfdmu_layering.py                  # Bug 4 shapes in $$ lookups
python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>
```

After a load into an org: run `scripts/check_classification_attrs.py` and follow `plan-loading.md` step 5 for any second pass (fact a), then the `refresh_all_decision_tables` flow and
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
  `python scripts/sfdmu_product_view.py capture --target-org <sf_alias_or_username> --shape <qb|q3|mfg> --out <file>.json`,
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
  the response), not the PUT time. Compare the second GET with the
  full list you intended (entry count and every entry), and search for a product
  the new configuration should make findable or no longer findable. A search that ran before the rebuild
  finished proves nothing; otherwise label it "unverified: human must read back"
  ([`search-index.md`](references/search-index.md#indexed-search-and-guided-selection)).
- **A browsing or qualification change.** Wait for: the table refresh when qualification rows changed; after a flow change, clear cached
  page data [inferred]. Run `sf project retrieve start -m Settings:ProductDiscovery --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`
  (to `<tmp>/unpackaged/unpackaged/settings/ProductDiscovery.settings`) [Measured: 2026-12-24, 264, Enterprise default build, flow and on/off changed] and compare flow, procedure and qualification on or off with your intent; check both are active, and look at Browse Catalogs
  ([fields and queries](references/browsing-setup.md#after-any-of-these-changes)). What you can't check is "unverified: human must read back".
- **A product deep clone** (`POST /connect/pcm/deep-clone`, one product per call). Wait for: none.
  Query `SELECT Id, Name, StockKeepingUnit, IsActive FROM Product2 WHERE Name = '<clone name>'`:
  exactly one row per call you made (a looped batch that failed midway leaves earlier clones). Then
  compare `SELECT COUNT() FROM ProductRelatedComponent WHERE ParentProductId = '<id>'` for the
  source and the clone; the counts must be equal. Values the clone copies (attributes, selling
  model options) are read for both products with the queries in [`discovery-queries.md`](../product-catalog-modeling/references/discovery-queries.md)
  (`ProductClassificationAttr` for the attributes, `ProductSellingModelOption` for the selling model options).
