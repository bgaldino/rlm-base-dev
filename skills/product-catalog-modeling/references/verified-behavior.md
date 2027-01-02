# Verified behavior: product search, sort rules, the `language` parameter and partner configuring

Read this when searching, sorting or translating catalog data through the PCM and Connect APIs, or when
testing a partner user's bundle configure. Results of runs on sale, order, asset and renewal behavior sit next to
their rules in the other sub-files. Tag meanings and org kinds are defined in [`source-tags.md`](source-tags.md).

## 1. Searching and sorting products through the API

- `POST /connect/cpq/products/search` with `orderBy` on the standard field `ProductCode` ordered the results [Measured: 2026-11-27, 264, org kind not recorded].
  An invalid field name in `orderBy` returned `UnknownError` [Measured: 2026-11-27, 264, org kind not recorded].
  `orderBy` on a custom numeric product field ordered the results on an org without sort rules (see the next
  bullet) [Measured: 2026-11-26, 264, ent-sb0 harness build]. The `orderBy` string is
  `property[:direction]`; direction defaults to ascending and a bad direction is skipped
  [Platform behaviour, traced].
- **Sort rules** (admin-defined product-list sort options) are not available in 264
  [Platform behaviour, traced in part] (basis and measured checks:
  [`search-index.md`](../../product-catalog-loading/references/search-index.md#sorting-results-sort-rules-and-orderby)).
  On the org tested there was no Sort Settings tab on Index and Search Configuration
  [Measured: 2026-11-26, 264, ent-sb0 harness build], the sort-rule API returned `FORBIDDEN`
  [Measured: 2026-11-26, 264, ent-sb0 harness build], and Browse Catalogs offered only a name
  ascending or descending toggle [Measured: 2026-11-26, 264, ent-sb0 harness build]. Where sort rules are
  available, the validator accepts a Product2-based rule on a custom field [Platform behaviour, traced]. The
  product-list request takes `sortRuleIds` (only the first id is honored) and `includeSortRules`
  [Platform behaviour, traced].
  Neither check below can run on 264. Where the Sort Settings tab sits is [Open: on an org where sort rules
  are available, open Index and Search Configuration and confirm the Sort Settings tab]. Everything else about
  sort rules, including whether a rule can be the default on load and whether a rule applies per category, is
  [Open: on an org where sort rules are available, create a rule on a numeric custom field, refresh the index,
  open Browse Catalogs and compare the sort dropdown with and without a category
  selected]. On 264, use `orderBy` in a custom browse screen, or the name toggle.
  The refusal a caller sees and a measured `orderBy` example:
  [`search-index.md`](../../product-catalog-loading/references/search-index.md#sorting-results-sort-rules-and-orderby).

## 2. The `language` parameter of the PCM Connect APIs

- The PCM resources (catalog, category and product detail and lists under `/connect/pcm/`) take `language` for
  translated data [Dev guide: connect-resources-get-category-by-id.md].
- On an org without the data translation object, `es` and `fr_CA` were accepted and returned localized status
  text [Measured: 2026-11-27, 264, org kind not recorded]. `spanish` and an invented value were also accepted, but returned English status text [Measured: 2026-11-27, 264, org kind not recorded]. No value
  returned an error [Measured: 2026-11-27, 264, org kind not recorded].
- With data translation on, the platform check accepts only the platform's language enum names (for example
  `spanish`), case-insensitive, not ISO codes; an ISO code returns an "Invalid language for translation" error
  [Platform behaviour, traced]. [Open: re-run with data translation on and a translated record; check whether fr_CA
  has an enum name]. A client that holds ISO codes should map them to the enum names before calling.

## 3. Partner users configuring a bundle

- A Partner Community user can open a quote and Browse Catalogs without the Product Catalog Management Partner
  Community User license (PSL), but configuring a bundle worked only once the license and its standard permission
  set were assigned. The partner profile and the custom partner set already list `ProductDiscoveryUser`; which
  permission of the standard set matters was not isolated [Measured: 2026-11-30, 264, TSO-shaped scratch build]
  [Repo: `unpackaged/post_prm/README.md`].
- Without the license and set, configuring a bundle fails with a generic server error and a product-discovery
  service failure in the Aura reply, with no configurator event in the debug trace. The failure was identical cold
  or warm, and with or without a sharing grant on constraint expression sets [Measured: same].
- With the license and set assigned, the partner configured and saved a bundle with priced children [Measured: same].
- Treat the license and set as prerequisites when testing any partner configurator or quote flow.
- [Open: with the license assigned, the cold-solver case for a partner (first configure on an org whose constraint
  models were just deployed) is not yet observed through the partner UI; rerun with the partner going first]
