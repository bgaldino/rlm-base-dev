# Saved context filters

Read this when a document (or another consumer of a context) must see only some rows. Parent: [SKILL.md](../SKILL.md).
**Measured** here means: 2026-12-27, 264, Enterprise scratch org.

A saved filter belongs to a context definition and holds, for each node, conditions, a sort and a limit. A document
template names one (`ContextFilterName`). DocGen applies it when it generates, before any transformation or plug-in, and
not when someone edits a document [Help: ind.sf_docgen_context_filter_apply].

- **Use a filter to select, sort or limit.** To calculate, group or reshape, use a DPE transformation
  ([data-processing-engine](../../data-processing-engine/SKILL.md)). A transformation sees only the rows that the
  filter left, so its totals shrink too (Measured), and it loses the filter's sort
  [Help: ind.sf_docgen_ctxtransform_limitations].
- **Do not put a condition on the root node** unless it should decide whether there is any content: a root record that
  does not match gives a document with every token empty and status `Success` (Measured).

## Limits

Five conditions, joined by AND; a sort on one attribute, which needs a limit; one filter for each template, not chosen
at run time; every attribute must be mapped, or generation fails [Help: ind.sf_docgen_context_filters_limits].

The API stores more than that: OR, nested groups and six conditions were accepted, and a nested AND and OR selected the
right rows in a document (Measured). Help does not support it, so keep to the limits for anything you hand over.

## Write one

`scripts/context_service/definition/manage_context_filter.py` takes a small JSON spec, builds the request and reads the
filter back. The definition needs an active version.

```json
{"QuoteLine": {
  "filter": {"all": [
    {"attribute": "ProductType", "operator": "EQUALS", "value": "Recurring"},
    {"attribute": "Amount", "operator": "GT_EQ", "value": 100, "type": "CURRENCY"}]},
  "sort": [{"attribute": "Amount", "ascending": false}],
  "limit": 10}}
```

```bash
python scripts/context_service/definition/manage_context_filter.py --target-org <sf_alias_or_username> \
  --context <DeveloperName> --create <FilterApiName> --spec spec.json --label "<display name>"
python scripts/docgen/docgen_template_manage.py update <template> --org <sf_alias_or_username> \
  --context-filter <FilterApiName> --reactivate
```

- **Operators** that the API takes: `EQUALS`, `NOT_EQUALS`, `IN`, `GT`, `GT_EQ`, `LT`, `LT_EQ`. `CONTAINS` and `NOT_IN`
  are refused with `UNKNOWN_EXCEPTION`, which names no cause (Measured). To exclude values, use several `NOT_EQUALS`.
- **`type`** is the attribute's data type. `STRING` on a currency attribute gives "Invalid Filters per Node condition"
  (Measured).
- **`--update`** replaces the conditions and keeps the display name and description. **`--delete`** previews until you
  add `--confirm-delete`.
- **Write filters one at a time.** After writes at the same moment, the list left out two filters that were stored,
  until the next write; a read by id returned them (Measured).

## The resource

`/connect/context-definitions/{id}/context-filters`: GET and POST, and by filter id GET, PATCH and DELETE.
`filtersPerNode` is a JSON string, and a GET returns it HTML-escaped (Measured). Filters are part of the
`ContextDefinition` metadata (`contextDefinitionFilters`), so deploy a definition from a fresh retrieve, or the deploy
can drop them.
