# The Catalog Search Index

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when changing what search finds or filters on,
> deciding between a Full and a Partial rebuild, waiting for a rebuild, sorting results, or setting up guided
> selection. Source tags follow
> [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md); `[M]` =
> `[Measured: 2026-12-15 to 2026-12-16, 264.15.x, ent-r1 harness build]`.
> How reps browse, and which products they may see: [`discovery-and-clone.md`](../../product-catalog-modeling/references/discovery-and-clone.md).

## Indexed search and guided selection

- Guided selection requires indexed search. [Help: `ind.product_catalog_search_options_for_product_catalog_management`]
- Index and Search Configuration, Manage Fields & Attributes: mark fields **Searchable**; only Picklist, multi-select
  picklist and Boolean fields can be **Filterable** [Help: `ind.product_catalog_faceted_search`]. The Help
  article on search options still lists only Picklist and Boolean
  [Help: `ind.product_catalog_configure_search_options`], but a multi-select one worked in Browse Catalogs [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Standard or custom Product2 fields work, as do fields common to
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
  left 3 on the next GET; PUT of the original body restored the 4, identical to the first GET
  [Measured: 2026-12-18, 264.15.6, ent-r1 harness build].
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
  none of them is Active, and can hold or fail on an unrelated stale table: if no data was loaded, use `wait_for_search_index`. The request time
  lives in the CCI org config, so it works on CCI orgs only [Repo: `tasks/rlm_wait_for_org_readiness.py`].
  Off CCI, poll the index build logs (the ones `check_search_index_readiness` reads)
  until no build is running and the newest build finished after the time you started the rebuild is COMPLETED on
  the ACTIVE snapshot. That time is the rebuild request's server time (for an API rebuild, the `Date` header of
  the response), not the PUT time. `check_org_readiness` is not that wait: it counts any build since the org was created. Read back by searching for a product the new configuration should make
  findable (or no longer findable), and compare the result with what you intended; a result from before the
  rebuild finished proves nothing.
- Up to 25 index languages; a full rebuild applies a language change. [Help: `ind.product_catalog_index_settings`]
- Populate the field values before the rebuild. An answer may contain spaces: each of 36 answers, most of them with
  spaces, found exactly the products whose field held it. When no product fits every answer, the result is not empty:
  it lists products that match any of the words, so two answers that share no product return many. Overlapping API
  calls returned another call's products in 2 of 184 calls, so test one at a time. [Measured: 2026-12-26, Release 264, scratch org]
- **Display gap:** the standard Guide Me result page does not show Display Fields; those apply to the Browse
  list. Show custom fields by editing the assessment OmniScript (the data mapper output and result layout), or
  by a custom flow or component that calls the Search Products with Guided Selection invocable, which accepts
  `additionalFields` and returns them per product. [Dev guide: `actions-obj-search-products-with-guided-selection`]
  [Platform behaviour, traced]
- [Open: run Guide Me with a standard-field tag as a control, and with a custom picklist also marked filterable
  (custom multi-select fields marked searchable work). Then call the invocable with `additionalFields` and
  confirm the custom field returns per product.]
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

## Product search index and facets

- Facets need a non-null `facetDisplayRank` plus a full index rebuild; a null rank returns no
  facets. The facet panel starts collapsed; Expand All is under Filter Options. [M]
- Index metadata types: Number is searchable but not facetable (`PCM_INDEX_CONFIGURATION_011`); Date
  is not indexable (`_006`); multi-select picklists and Boolean are facetable. An unfiltered list
  returns Product2 facets only. Criteria on unindexed fields are silently ignored; do not treat
  `gte`/`lte` as a range route. [M]
- A `ProductDynamicAttribute` index entry must be turned off (`isFacetable` and `isSearchable`
  false), not omitted, when restoring a configuration. [M]
- Removing a language from the index setting was rejected once (`PCM_INDEX_SETTING_50061`). [M] The request was not
  recorded, so the language may not be the cause: a PATCH without `settingId` returned the same code with status 500,
  "Setting already exists", once the setting existed [Measured: 2026-12-24, 264, one fresh Enterprise scratch build].
  [Open: on an org with a second active language, remove it with the `settingId` sent]
- Only a language that is active on the org can be added: with `en_US` alone active, adding `fr` returned 400
  `PCM_INDEX_SETTING_4004`, "Supported language must be org language only"
  [Measured: 2026-12-25, 264, one Enterprise scratch org, one language].
- The Product Discovery default component-group window may not use the PCM index for code or SKU
  search (Browse Catalogs does). `[Open: check on the target org]`

## Sorting results: sort rules and `orderBy`

`[S]` = `[Measured: 2027-01-01, 264, harness build]`: one 264 scratch org, the two index-configuration GETs, a
settings and object check, and three product searches, all below. Sort rules (admin-defined sort options
for product lists) were refused on that org [S]. Expect the same refusal on a 264 org [inferred], and run
the first GET below on yours before you plan on sort rules. Sort one response with `orderBy`.

- `GET /connect/pcm/index/configurations?includeSortRules=true` returned HTTP 403 with `statusCode`
  `FORBIDDEN` and, in `errors[0]`, `errorCode` `PCM_RUNTIME_040092`, `messageTitle` "Sort rules not
  enabled", `messageDetail` "Sort rules feature is not enabled for this org. Contact your Salesforce
  admin."; the top-level `indexConfigurations` list was empty. The same GET with `includeSortRules=false`
  returned the org's 4 configurations [S].
- None of the four settings retrieved (Product Catalog Management, Product Discovery, Product, Revenue
  Management) has a sort-rule field, and no sObject or Tooling sObject name contains "sort" [S].
  An earlier 264 org showed the same: no Sort Settings tab on Index and Search Configuration, a `FORBIDDEN`
  sort-rule call, and only a name ascending or descending toggle in Browse Catalogs
  [Measured: 2026-11-26, 264, ent-sb0 harness build].
- The check behind the refusal reads a platform switch, not an org setting, permission or metadata, and a
  PUT that carries a non-empty `sortRules` list meets the same check; an empty or absent list skips it
  [Platform behaviour, traced]. Whether any 264 org has the switch on was not checked. The message's advice
  to contact an admin is not expected to help [inferred].
- **A client that gets the refusal must not write from that response.** The refused GET lists no
  configurations [S]. A PUT of that empty `indexConfigurations` list was not tested. The sort-rule check would
  not stop it (an empty or absent `sortRules` list skips it, above), so expect it to clear every
  configuration, since a PUT replaces the whole list [inferred]. To read before a PUT, send
  `includeSortRules=false`; that GET returned the full list [S].
- **Use `orderBy` instead** (syntax and the custom-field case:
  [`verified-behavior.md`](../../product-catalog-modeling/references/verified-behavior.md#1-searching-and-sorting-products-through-the-api)).
  To check the sort, send `POST /services/data/v68.0/connect/cpq/products/search` with this body, putting
  your `ProductCatalog` Id in `catalogId` and your own search term in `searchTerm`:

  ```json
  {"catalogId": "<ProductCatalog Id>", "searchTerm": "Quantum", "limit": 8,
   "enablePricing": false, "enableQualification": false, "orderBy": ["ProductCode:asc"]}
  ```

  With no `orderBy`, `["ProductCode:asc"]` and `["ProductCode:desc"]`, it returned these product codes in
  order [S]:

  | No `orderBy` | `ProductCode:asc` | `ProductCode:desc` |
  |---|---|---|
  | QB-BDL-CRTL | QB-BDL-CRTL | TEST-SUB |
  | QB-CS | QB-BDL-ENTR | QB-TRN-FUND |
  | QB-COMPLETE | QB-BDL-STND | QB-TRN-ESSNTLS |
  | QB-DB | QB-CMT-TKN-BND | QB-QTY-CMT |
  | QB-MTY-CMT | QB-CMT-TKN-EACH | QB-MTY-CMT |
  | QB-QTY-CMT | QB-CMT-TKN-FLAT | QB-GEN-AI-LIC |
  | QB-DB-TOKEN | QB-CMT-TKN-TIER | QB-DB-TOKEN |
  | QB-CMT-TKN-BND | QB-COMPLETE | QB-DB |

  `total` was 8, equal to `limit`, in all three responses, though the three pages hold 17 distinct
  products [S]: `total` counted the page, not the matches [inferred], so don't use it to decide whether to
  page. Both sorted pages hold products the unsorted page does not [S], so the sort was applied before
  `limit`, over more than the unsorted first page [inferred].

  `orderBy` orders the one response it is sent with. It does not turn sort rules on, change the refused GET,
  or give Browse Catalogs admin-defined sort options or a default sort [inferred]. The probe turns off
  qualification and pricing and sends no context, so it checks the sort only, not what a rep would see:
  don't call it from a screen reps use. To show reps another order on a custom screen, add `orderBy` to the
  contextual search it already sends, keeping its qualification, pricing and filters [inferred].
