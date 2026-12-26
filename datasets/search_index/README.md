# PCM Search Index Configuration

Declarative JSON configuration files for the Product Catalog Management (PCM)
search index.  Each file specifies which fields should be searchable and/or
facetable.  The `configure_search_index` CCI task reads a file and applies it
to an org via the Connect API (`PUT /connect/pcm/index/configurations`).

## Directory Convention

One JSON file per feature or use-case:

| File | Feature | Flow Step |
|------|---------|-----------|
| `guidedselling.json` | Guided Selling Product2 fields | `prepare_guidedselling` step 5 |
| `mfg_guidedselling.json` | Manufacturing guided selling Product2 fields | `prepare_guidedselling` step 9, only when `mfg_guidedselling` is on |
| `productsearch.json` | Product Code and SKU searchable, for Partial Search | `prepare_pricing_discovery` step 4, only when `index_and_search` (and `qb` or `mfg`) is on |

To add index fields for a new feature, create a new JSON file here and wire
it into the appropriate flow step with `options: {path: datasets/search_index/<file>.json}`.

## JSON Schema

```json
{
  "mode": "additive",
  "indexConfigurations": [
    {
      "name": "FieldApiName",
      "isSearchable": true,
      "isFacetable": false,
      "facetDisplayRank": 1,
      "type": "Custom"
    }
  ]
}
```

### Top-level fields

| Field | Required | Default | Description |
|-------|----------|---------|-------------|
| `mode` | No | `additive` | `additive` merges into existing config. `replace` makes this file the full desired state (anything not listed is removed). |
| `indexConfigurations` | Yes | — | Array of field entries. |

### Entry fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Field API name (e.g., `Family`, `RLM_Timeline__c`). |
| `isSearchable` | No (default `true`) | Whether the field is full-text searchable. |
| `isFacetable` | No (default `false`) | Whether the field appears as a filter facet in product discovery. |
| `facetDisplayRank` | No | Integer display order for facets. Only meaningful when `isFacetable: true`. |
| `type` | No | Disambiguation hint when the same name exists in multiple object types. Omit unless needed. |

### Supported field types (auto-resolved from API metadata)

| Type | Source Object | ID Resolution |
|------|--------------|---------------|
| `Standard` | Product2 | None needed |
| `Custom` | Product2 | `attributeFieldId` resolved from metadata `customFieldId` |
| `ProductDynamicAttribute` | Product2 (dynamic attributes) | `attributeDefinitionId` resolved from metadata |
| `ProductAttributeDefinitionStandard` | ProductAttributeDefinition | None needed |
| `ProductAttributeDefinitionCustom` | ProductAttributeDefinition | `attributeFieldId` resolved from metadata |

Type and ID resolution is automatic — only `name` is required in the config.
Use the optional `type` field only to disambiguate when a field name exists
in both Product2 and ProductAttributeDefinition (e.g., `Name`).

## Usage

```bash
# Apply guided selling index config
cci task run configure_search_index -o path datasets/search_index/guidedselling.json --org beta

# Replace mode (config = full desired state)
cci task run configure_search_index -o path datasets/search_index/guidedselling.json -o mode replace --org beta
```

## Prerequisites

Target fields must be deployed to the org before running `configure_search_index`.
The task reads available fields from the API metadata response — fields that
don't exist yet will cause an error.

After configuring index fields, run `rebuild_search_index` to build the index
with the new fields included (this happens automatically in `prepare_rlm_org`
step 27, as the last step of `prepare_pricing_discovery`).

## Index and Search (`index_and_search` flag, off by default)

With `index_and_search: true` (and `qb` or `mfg`), a build indexes the catalog twice, because
the org refuses Index and Search while it has no active index:

1. `prepare_pricing_data` ends by starting a first index (`start_first_search_index`, step 5)
   and does not wait for it.
2. `prepare_pricing_discovery` starts by waiting until that index is active
   (`wait_for_search_index`, step 0), normally no wait at all. It gives up after 15 minutes
   (`timeout_seconds`), saying what it read and what to run.
3. The same flow turns on Index and Search and Partial Search in Setup (Robot, step 2 or 3),
   applies `productsearch.json` (step 4) and rebuilds the index (step 5), which Partial Search
   and the new searchable fields need.

A full rebuild soon after another can be refused with HTTP 412,
"Wait at least 5 minutes between full index updates". It happened twice, almost 9 minutes after
the request before it (2026-11-12); another time a rebuild 3 minutes after the last was accepted
(2026-12-26). You can meet it when you rebuild by hand soon after a build, when you resume a
build at step 27 soon after a rebuild by hand, or in a build with so few features on that steps
10 to 26 take only a few minutes (they took about 20 or more in the builds measured). Wait a few
minutes and run the rebuild, or resume the build, again.

A partial Product Code or SKU (for example `SUPP` or `CMT-TKN`) then finds products in
Product Discovery. What changes once Index and Search is on:

- Product Discovery lists and searches the index, so a product loaded after that
  rebuild doesn't appear until `rebuild_search_index` runs again and the build
  finishes (a few minutes; `check_search_index_readiness` reports it). A product
  edited after it stays listed, but search finds it only by its old values
  (a renamed product: 264, 2026-12-25).
- The List Products API (`connect/cpq/products`) sorts only by Name and accepts
  only `eq` and `in` filters; other sort fields and `contains` return no rows,
  and an `in` filter on Product Code is ignored without an error (it returns the
  whole catalog).
- Turning Index and Search back off in Setup may not stick.
