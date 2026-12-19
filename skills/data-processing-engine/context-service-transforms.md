# DPE as a Context Service transform (DocGen totals, groups and hierarchies)

Parent: [SKILL.md](SKILL.md). Template side: `skills/document-generation/SKILL.md`. Context side:
`skills/context-service/SKILL.md`. Help: `docs/salesforce/264/help/articles/ind.sf_docgen_ctxtransform_*`
and `ind.dpe_integrate_context_service`, `ind.dpe_configure_ctx_datasources`, `ind.dpe_configure_ctx_json_writeback`.

## When to use it

DocGen with `TokenMappingMethodType=ContextService` fills `{{tokens}}` from a context's JSON. A
**transformation** (`DocumentTemplate.ContextTransformationName`) runs a DPE definition with
`processType: ContextService` between hydration and merge, so totals, counts, buckets and formatted text are
computed by the platform, not stamped by Apex. Use a **context filter** (`ContextFilterName`) when only
selecting rows is enough; a filter runs before the transformation. [Help: ind.sf_docgen_context_filters]

## Build order

1. Context definition with every node and attribute the report needs, mapped and active (depth ≤5, ≤30 nodes,
   ≤50 attributes per node). The context must have **Transform available** on.
2. DPE definition from the context's **Transform** tab (or deploy the XML): the Data Source (source type
   context, source object the definition, a **Context Instance Identifier** input variable) and one **Data
   Source Subtype** per context node are preconfigured. Select only the fields you need: only selected
   fields reach the JSON.
3. Transformation nodes (aggregate, join, formula) over the subtypes. Use a join to merge a computed value
   back to its rows; carry the id fields so the join keys match.
4. One **JSON writeback per subtype**: Simple (flat), Group (`Group By`), or Hierarchy (parent and record
   identifier fields, ≤5 levels).
5. A **Composite writeback** combining them, sequenced parent first, with the node field mapped to
   `ParentReference` and the parent field to the parent id. Several JSON writebacks save without one but cannot
   activate. A composite may only contain JSON writebacks, and only related nodes (not Quote with Account).
6. Activate, set `ContextTransformationName` on the template, generate with the root record id.

## JSON the template sees

Fixed names you cannot change: child rows sit under `relatedRecords`, nested hierarchy under `children`,
each row carries `ParentReference` and `IdPath`; a group adds its group-by value as a field of the group
object. Aliases are case-sensitive and must equal the token text. Child-level tokens are not `DT_` prefixed.
[Help: ind.sf_docgen_ctxtransform_limitations, ind.dpe_configure_ctx_json_writeback]

## Limits

- Not usable with Large token processing. Every context node must be covered by the transformation (a
  partial transformation is allowed).
- Ordering from a context filter is ignored; JSON writebacks have no ordering.
- No preview: the only test is generating a document with sample data.
- Configuring needs a DocGen Designer licence with the Admin persona; running does not.
- `businessObjectType` must be configured for Data True Up tokens or generation fails.

## Setup checklist (field reports, 2026-12)

- The DPE's `processType` must be `ContextService`, not `DataProcessingEngine`.
- Once a DPE is attached to the Context Definition, DocGen uses the **transformed** output only. The DPE must
  emit every nested group the template uses, or those tokens render blank. Pass untouched nodes through.
- Only Core contexts work; large contexts are not supported.
- The Context Definition needs `IsTransformationEnabled` ("Enable DocGen Transform"). It is createable and
  updatable: `sf data update record -s ContextDefinition -i <id> -v "IsTransformationEnabled=true"`; read it back.
- A Context Definition links to zero or more DPE definitions. Extending a definition re-links its DPEs,
  cloning clones them (shipped templates are not cloned), deleting removes them, packaging includes them.
- Context filtering does not combine with the new `getContextAsJSON` transform API (design note, Jan 2026).
- Neither the DPE nor Context Service formats currency. Use an Apex plug-in (next section).

## Apex transform plug-in (currency and other formatting)

A DocumentTemplate using the Context Service mapping method can name a Custom Class: an Apex class
implementing `ind_docgen_api.OpenInterface`. DocGen calls `invokeMethod('transformTokenData', in, out)`:

- Input: the token JSON as a **String** in `in['TokenData']`. Output: valid JSON as a **String** in
  `out['TokenData']`, or generation fails. No other parameters can be passed.
- It runs after the context filter and after any DPE transform.
- Return the WHOLE tree. The Help sample returns only the keys it formatted, which drops everything else.

A tested example that walks the tree at any depth and formats named keys as currency is in
`skills/document-generation/examples/RLM_DocGenCurrencyTransform.cls` (+ `...Test.cls`). It takes the
symbol from `ConnectApi.Organization.getSettings()` and falls back to the ISO code. It is listed in the
`document-generation` skill's `SKILL.md`. [Help: ind.sf_docgen_transform_plugin_requirements, ind.sf_docgen_transform_plugin_associate]

### The plug-in can also reshape and total (field walkthrough)

A second field write-up ("Salesforce Document Generation (Core) with Context Service", v2) uses the plug-in for
structure, not just formatting. What it adds beyond the Help contract:

- The plug-in input is keyed by **context node names** (`QuoteLineGroup` holding `QuoteLineItem` rows, each
  with `ParentReference`). The output is whatever shape the template needs, using the fixed names
  `relatedRecords` (rows of a section), `children` (nested rows) and `ParentReference`.
- Its sample builds the quote-line bundle hierarchy in two passes (index rows by id, then attach each row to
  its parent's `children`), adds a derived `TotalPrice`, and wraps each group's rows in `relatedRecords`.
  Anything a plug-in does not copy across is dropped, so copy every field the template reads.
- A plug-in can therefore compute totals and counts in Apex when a DPE is not workable; the cost is no
  declarative graph and Apex limits on very large trees.
- Context filters (optional) are created on the Context Definition's Filters tab and named on the template
  (Context Filter Name); activate the template afterwards.
- Generation can be driven from a Screen Flow with a Get Records element and the out-of-the-box Generate
  Document action on a record page.
- Dynamic watermark: a text box containing `{{watermark_text}}` (no fill, no outline, large light-grey font,
  rotated, Wrap Text "Behind Text"); the PDF keeps the font style, size and opacity.
- The sample class is `public`, not `global`, and still works; `implements ind_docgen_api.OpenInterface` is
  what matters.

## Live findings

Measured on a dev org (2026-12-17):

- A Context datasource needs `<executionPlatformType>CORE</executionPlatformType>` and
  `<definitionRunMode>OnDemand</definitionRunMode>`. Without them the validator says only SObject and
  Analytics sources are supported (CRMA/Batch is the default).
- **Shape (from a definition the UI generated off a Context Definition, then retrieved):** the root is one
  `<datasources>` with `<type>Context</type>`, `<sourceName>` = the Context Definition name,
  `<fileSource>ContextInstance</fileSource>` and `<fileIdentifier>{!contextinstanceid}</fileIdentifier>`. Each
  **Data Source Subtype** is another `<datasources>` with `<type>Context</type>`, `<subtype>ContextNode</subtype>`,
  `<parentDataSource>` = the root name, `<sourceName>` = the node name and one `<fields>` per attribute
  (`alias`, `dataType`, `name`). The input variable is `<parameters>` with
  `<dataType>ContextInstanceIdentifier</dataType>` and name `contextinstanceid`. Header: `definitionType`
  Calcservice, `processType` ContextService, CORE, OnDemand. Without `<subtype>` a second Context datasource is
  rejected ("Only one context data source node is supported"). Easiest start: create the transform from the
  Context Definition's Transform tab, retrieve it, then add writebacks.
- **Running one standalone:** a context DPE takes `{!contextinstanceid}`, a runtime context instance that does
  not survive separate CLI calls, so `run_dpe.py` cannot execute it by itself; it runs only inside a DocGen
  generation (or Apex/Flow holding the instance). Verify by generating a document.
- **Linking:** `scripts/context_service/definition/link_transformation.py --target-org <sf_alias> --context <Name> --dpe <DpeName>`.
- **JSON writebacks:** `<writebacks>` with `<storageType>JSON</storageType>`, `<jsonStructureType>Simple</jsonStructureType>`,
  `<sourceName>` = the subtype node, `<targetObjectName>` = node name, one `<fields>` per output key. Two or more
  need a composite or activation fails: "A Composite Writeback node is required because the definition contains
  multiple JSON type Writeback Object nodes."
- **Composite:** `<atomicWritebacks>` with one `<writebackObjectRelationships>` row per parent-to-child link. Every
  row must name `parentWritebackObjectName`, `childWritebackObjectName`, `parentWritebackObjectField` and
  `childWritebackObjectField` (here `Event_JSON`/`Deal_JSON`, `EventId`/`ParentReference`). Do not add a
  root-only row: a row with no child deploys, activates, and then **crashes the builder UI** (`childWbName is
  null` in `CalcBuilderController.loadCalcJob`), and a row naming the same node as parent and child is rejected
  as circular. Always open a hand-authored definition in the builder once to confirm it loads.
- A definition with this shape deployed Active, read back Active (`scripts/dpe/list_dpe.py`) and opened in the builder. A working copy is
  `examples/Sample_Context_Transform.batchCalcJobDefinition`.
- **The composite joins on field values, so the parent needs an Id-valued attribute.** A child's
  `ParentReference` hydrates to the parent record Id (here `CampaignId`). Joining it to a name attribute
  (`EventName`) generates successfully but emits `"relatedRecords":[]`: no error, empty section. Add an
  `EventId` attribute (mapped to `Campaign.Id`) to the parent node, put it in the parent JSON writeback, and use it
  as `parentWritebackObjectField`. Adding a plain attribute applies in place on an active context version;
  marking it `key=true` instead forces `transposable=true` on the parent, which is refused on an active version.
- **Linking a DPE to a context definition** is the `contextDefinitionTfrms` element (`sourceTransformation` = DPE
  name, `type` dpe) in the `ContextDefinition` metadata, not a record or a Connect POST. A template that names an
  unlinked DPE fails: "DPE transformation [X] is not associated with this context definition." The Connect
  `GET /connect/context-definitions/{id}/context-transformations` lists the links for read-back. Several DPEs can
  be linked; each template selects one filter and one transformation.
- **Measured through a real document** (server-side generate, Context Service mapping, DPE only): the output JSON is
  `{"EventId","EventName","Budget","relatedRecords":[{"ParentReference","DealName","Amount","Stage"}...]}`, numbers
  raw (`1250000`, `6000`), and `{{#relatedRecords}}...{{/relatedRecords}}` as a table row section renders one row per
  deal. Section names `children`, `Deal` or `Event` rendered nothing. Row order is not the query order.
- A template's context fields are read-only while it is active: deactivate, edit, reactivate. A bad
  `CustomClassName` (class missing) is accepted silently and generation still succeeds without it. A plug-in must
  return `Boolean` from `invokeMethod`. To see the JSON a transform produced, temporarily set a plug-in that returns
  `{"EventName": <TokenData as text>}` and render `{{EventName}}`.
- **Filter, aggregate and join measured (2026-12-17):** a `filters` node (Stage Equals `Closed Won`) feeding an
  `aggregates` node grouped by `ParentReference` (`Sum` of Amount, `Count` and `Unique` of the deal name), then a
  `joins` node (Event primary, aggregate secondary, key `EventId` = `ParentReference`, Inner) whose output feeds
  the Event JSON writeback, rendered the scalars `{{WonTotal}}` 6000, `{{WonCount}}` 3, `{{WonNames}}` 3. All three
  matched a SOQL `SUM`/`COUNT` over the same records, and the `{{#relatedRecords}}` rows still rendered. An Inner
  join drops an event with no won deals, so its scalars would vanish; use `LeftOuter` (see the full-report entry below).
- **Group JSON writeback measured (2026-12-17):** set `<jsonStructureType>Group</jsonStructureType>` and the
  writeback's own `<groupBy>Stage</groupBy>` (it is required: "Group By is required for Group structure"; the
  field is not a `fieldType` on a mapping). The parent then carries one entry per distinct value, each
  `{"Stage": "...", "relatedRecords": [deal rows]}`, rendered by nesting
  `{{#relatedRecords}}{{Stage}}{{#relatedRecords}}{{DealName}}{{/relatedRecords}}{{/relatedRecords}}`. Group order
  is not the query order and not alphabetical; sort in the template's data if order matters.
- **A context definition holds at most 5 linked transformations** ("Specify a maximum of 5 transformation
  definitions"), and a link cannot be removed from an **active** version ("Transformation with source : X is
  deleted"). Link only what you will use. To reuse a linked slot, deploy the DPE under the same name with
  `<status>Inactive</status>`, then again as Active (a plain redeploy of an active definition is refused).
- Not yet measured: group-by on a Date, and a context filter (a DPE filter node covers the per-bucket cases).
- The Apex plug-in example deployed with tests passing (2/2) and ran in a real generation; its currency symbol is
  null in some orgs (`ConnectApi` `currencySymbol`), so the example now falls back to the ISO code.
- **Full report measured (2026-12-17):** a 16-deal event report generated end to end and matched SOQL on every
  total, count and row (dashboard: Won 130500 / 8 deals, Lost 57500 / 3, Open 83000 / 5, variance and percent to
  budget from a transform). Shape that worked:
  - Per-bucket `filters` (Equals / NotEquals chained with AND for "open"), one `aggregates` per bucket grouped by
    the parent reference, then **chained `LeftOuter` joins** (Event -> Won -> Lost -> Open) so an event with an empty
    bucket keeps its row. Alias each joined aggregate (`xRaw`) to avoid clashes, then finish with one `transforms`
    Expression node (`BLANKVALUE(x, 0)`, `ROUND`, `IF`) that computes the final scalars and derived metrics
    (variance, percent). That keeps the whole dashboard within the 25-node on-demand limit.
  - Detail rows use a Group writeback on the child node (`groupBy` Category), rendered with a paragraph-level
    `{{#relatedRecords}}` ... `{{/relatedRecords}}` that wraps a table; the table row holds an inner
    `{{#relatedRecords}}`. Section-spanning paragraph markers around a table work. Group order is not sorted.
  - A null numeric (no sq ft) renders as `0` after the transform's null handling, not blank.
  - Needed supporting schema: a text formula field for traversals (`Account.Name`), and a permission set with FLS
    for every field the context maps. A formula field cannot carry `<length>`; a new ContextDefinition deploy needs
    `startDate`.
  - Still unmeasured: per-group subtotals inside a group (see the second-child entry below), a context filter, and
    Date group-by (`groupBy` takes `Second`...`Year` for a Date field per the metadata reference).
- **Second child writeback measured (2026-12-18): it does not work as a sibling.** A context with Event plus two
  child nodes (`Deal`, and `CatSummary` fed by an aggregate grouped by `ParentReference` and `Category`; `groupBy`
  repeats for a multi-field group) deployed, linked and generated "Success" with both writebacks in one composite
  (two relationships to the same parent). The output carried only the Deal group; the `CatSummary` rows were
  silently dropped (no error, `{{#CatSummary}}` empty). Run alone, `CatSummary` rendered correctly (Sponsorship
  145000, Advertising 18500, Exhibitor 98000, Other 9500, all matching SOQL), again under `{{#relatedRecords}}`.
  So a parent has **one** `relatedRecords` array: the child writebacks compete for it and one wins silently.
  Corollaries: (1) a subtotal/summary section needs its own level, so test a Hierarchy writeback
  (summary node as child of Event, Deal as child of the summary) rather than siblings;
  (2) never treat "Success" as proof; read the output. Other findings: two nodes cannot map to the same SObject
  ("Many-to-One mapping not allowed"), but an output-only node with no mapping deploys fine; a node that is only a
  writeback target needs no datasource (a datasource nothing references fails: "nodes aren't referenced");
  XML elements of one type must be contiguous (sort by type before writing the file).
  Writeback order does not decide the winner: with `writebackSequence` Event 1 / Deal 2 / Cat 3 and composite
  relationship numbers Deal 1 / Cat 2, then reversed (Cat 2 / Deal 3, relationships Cat 1 / Deal 2), the Deal groups
  won both times. The relationship elements stayed in the same file order in both runs, so file order is untested.
- **Chained levels measured (2026-12-18): this gives per-group subtotals plus detail.** Instead of siblings, chain
  the writebacks: `Event_JSON` (Simple) -> `Cat_JSON` (Simple, from an aggregate grouped by `ParentReference` and
  `Category`) -> `Deal_JSON` (Simple, no groupBy). The composite holds two relationships, Event.`EventId` ->
  Cat.`ParentReference` and Cat.`Category` -> Deal.`Category` (the child field need not be named
  `ParentReference`; any field both sides carry works as the key). Output rendered, matching SOQL per category:
  `{{#relatedRecords}}{{Category}} {{CatTotal}} {{CatCount}} {{#relatedRecords}}{{DealName}}{{/relatedRecords}}{{/relatedRecords}}`
  (Exhibitor 98000 / 6 deals, Sponsorship 145000 / 4, Advertising 18500 / 3, Other 9500 / 3, every deal under its
  category). A nested level is `relatedRecords` again; `{{#children}}` rendered empty here (it is the token for
  self-referencing Hierarchy JSON, which this did not use). Did not need a context-definition parent link.
  This replaces the Group writeback when the group header needs its own values.
- **No Data Preview for context transforms (2026-12-18):** the Builder's Generate Data Preview has no documented API and does not support Context data source, subtype or composite writeback nodes. Verify by generating a document, or with the debug plug-in above.
- **Chained shape applied to the full report (2026-12-18):** the real event report was switched from a Group
  writeback to Event -> Cat -> Deal. Each category header rendered its own count, sq ft and total
  (Exhibitor 6 / 950 / 98000, Sponsorship 4 / 0 / 145000, Advertising 3 / 0 / 18500, Other 3 / 0 / 9500), every
  deal under its category, and the dashboard unchanged. Adding the output-only `CatSummary` node to an
  already-active context worked in place by redeploying the ContextDefinition, but the redeploy must carry the
  existing `contextDefinitionTfrms` link inside `contextDefinitionVersions` (omitting it fails with
  "Transformation with source : <DPE> is deleted"); retrieve the definition first and edit that file.

## Context filters (live-verified 2026-12-18, API v68.0)

A saved filter is a **context-definition** object (`POST/GET /connect/context-definitions/{id}/context-filters`),
attached to a template by name (`ContextFilterName`, `docgen_template_manage.py create --context-filter <ApiName>`).
It can be created on the **active** context version.

- **Runs before the DPE.** A `Stage = Closed Won` filter on the Deal node left the transform only won deals, so
  the lost and open buckets and every aggregate shrank to match. A filter cannot replace the DPE's bucketing; it
  changes what the DPE sees. Use it to scope, not to split.
- **Body.** `filtersPerNode` is a JSON *string* keyed by node name. Per node: `filterCondition`,
  optional `orderByConditions` (`orderByAttribute`, `ascending`, `nullsFirst`) and `limit` (string or number).
  One filter can carry several nodes.
- **Single condition:** `{attribute, operator, operands:[{value, type}]}`.
- **Several conditions (AND):** `{composite:true, logicalOperator:"AND", underlyingConditions:[ ...single conditions ]}`.
  The shape was read back from a filter saved in the Setup UI; the same shape created through the API worked.
  Guessed shapes (`composite:true` with `operator`/`operands`) fail with a generic `UNKNOWN_EXCEPTION`.
- **Operators accepted:** `EQUALS`, `NOT_EQUALS`, `IN` (string attributes), `GT`, `GT_EQ`, `LT` (numbers).
  `GREATER_THAN`, `CONTAINS`, `LIKE`, `STARTS_WITH` and similar names are rejected. The remaining names
  (`LT_EQ`, `NOT_IN`) were not probed.
- **Operand `type` is the attribute's data type**, and a number is sent as a JSON number
  (`{"value":5000,"type":"CURRENCY"}`), not a string. A `NUMBER`/`STRING` type on a currency attribute fails
  with `Invalid Filters per Node condition`.
- **Sort and limit work.** `Stage = Closed Won AND Amount > 5000`, sorted by Amount descending, limit 3 returned
  exactly the three SOQL rows (50000, 24000, 20000) and the DPE totals followed (94000, 3 deals).
- **A filter on the root node excludes the whole context.** A condition on the Event node that no record met
  (Budget < 10000) gave an empty document: no event name, no budget, and no deals. Do not put a condition on the
  root unless you want it to gate the document.
- **Errors are opaque.** Most bad bodies return `UNKNOWN_EXCEPTION` naming only the filter; build the first
  filter in the Setup UI (Context Definition, Filters tab) and read it back with GET to learn the exact shape.

Not yet verified here (reported by others, treat as leads): up to 10 saved filters per definition; the
`filterIdOrDeveloperName` option on the Connect build-context call and on the definition-specific Build Context
action (the generic invocable is said to ignore saved filters and take only ad-hoc `filterCriteria`, which wins
when both are given); the Setup UI cap of 5 condition rows plus 2 sort rows versus no backend cap; whether
OR / custom logic per node exists in this release (the UI offered only AND here). Pricing conditions belong in
the pricing procedure, not a filter.

### Context filters, round 2 (live-verified 2026-12-18)

- **Backend accepts more than the UI.** Created through the API on one definition: `logicalOperator: "OR"`,
  nested composites (`AND` containing an `OR`), 6 conditions in one node, an `IN` with two operands, and `LT_EQ`.
  `NOT_IN` was rejected (generic error; the right name is unknown). No cap on saved filters was reached
  (22 created); the "10 per definition" claim did not hold on this org. The UI's 5-row cap is a UI limit.
- **By-id resource:** `GET`, `PATCH` (send the full body incl. `contextDefinitionVersionId`, `filterApiName`,
  `filterName`, `filtersPerNode`; `description` optional) and `DELETE` work on
  `.../context-filters/{1Tl... id}`. `GET` returns `filtersPerNode` HTML-escaped (`&quot;`): unescape before parsing.
- **Runtime, Connect:** `POST /connect/contexts` accepts `metadata.filterIdOrDeveloperName` and validates it
  (`No filter found with id or developer name <x> in context definition` for a bad name). `metadata.filterCriteria`
  is not a field there (`JSON_PARSER_ERROR`). Whether the filter trims hydrated data was not observable: the
  generic create hydrated only the root, not the Deal node.

- **Nested AND/OR works at generation time.** A template with filter `Won AND (Category = Other OR Category = Exhibitor)`
  returned 4 deals (Exhibitor 3 / 45000, Other 1 / 3000; total 48000), matching a SOQL check. A composite with sort
  (`Amount` desc) and `limit: 3` returned exactly the SOQL top 3.
- **Tooling:** `scripts/context_service/definition/manage_context_filter.py` lists, reads, creates, updates and
  deletes filters from a small JSON spec (`all`/`any` groups, typed operands, sort, limit), unescapes `GET`, and reads
  every write back. Build the first filter of a new shape in the UI and `--get` it if the API answers `UNKNOWN_EXCEPTION`.
- **No "not in" operator.** The UI offers none and the API rejects `NOT_IN`. To exclude values, use `NOT_EQUALS`
  conditions inside an `all` group, or `IN` on the values to keep.
- **Not probed (low value for DocGen):** whether Connect `filterIdOrDeveloperName` trims hydrated child nodes, and
  whether the Apex Build Context invocable honors saved filters (reported as ignoring them; unverified here).

### Edge cases: empty and one-sided data (live-verified 2026-12-19)

Generated the chained-writeback report (`LeftOuter` joins + one Expression transform) for two degenerate roots:

- **Root with no child records at all:** generation succeeds; every total, count and sum renders `0` (not blank, no
  error), derived values compute from the zeros (variance = -budget, percent = 0), and the repeating group section
  renders its heading with no rows. This is what the `LeftOuter` + `Expression` default pattern buys: an inner join
  would drop the root row and blank the whole document.
- **Root with only "lost" children:** won totals `0`, lost total and count correct, the by-category group lists the
  rows. Group sections list every child the node holds; if a section should show only some rows, filter in the DPE
  (or with a context filter), not in the template.
- **Fetching a generated file:** `sf api request rest .../sobjects/ContentVersion/<id>/VersionData --stream-to-file out.docx`.
  Redirecting stdout corrupts the binary ("Bad magic number for central directory").
- **Saved filters travel with the `ContextDefinition` metadata (2026-12-19).** A retrieve returns each filter as
  `<contextDefinitionFilters>` (`filterApiName`, `filterName`, `filtersPerNode` HTML-escaped) inside
  `<contextDefinitionVersions>`, next to `<contextDefinitionTfrms>`, so filters can be kept in source control and
  redeployed with the definition. A redeploy that carries them leaves them intact (deployed over the active version
  with filters and the DPE link present, no loss). Retrieve with
  `sf project retrieve start -m ContextDefinition:<Name> --target-metadata-dir <dir> --unzip`.
- **Adding attributes to an active context in place (2026-12-19):** a retrieve, edit, `sf project deploy start
  --metadata-dir` cycle added a `date` attribute (`CloseDate`, mapped to `Opportunity.CloseDate`) and an output-only
  `string` attribute to a node on the active version; filters and the DPE link survived. Add the
  `contextAttributes` block (title, tag, `dataType`, `fieldType: inputoutput`) and, for a hydrated attribute, a
  `contextAttributeMappings` entry before the node's `<contextNode>` line.

### Dates, expressions and the update cycle (live-verified 2026-12-18, API v68.0)

- **Updating a live definition.** An active definition cannot be edited, and a formula or datasource
  error is reported only when the file is deployed **Active**. Use `scripts/dpe/deploy_dpe.py`
  (backup, deploy Inactive, deploy Active, restore on failure, read back `IsActive`). A context links
  to its DPE by name, so the link survives the cycle.
- **Date round trip.** A `date` context attribute (mapped to e.g. `Opportunity.CloseDate`) can be a
  datasource field in the DPE, pass through a Simple JSON writeback and land on a `date` attribute.
  DocGen renders it as `1/16/27 12:00 AM` with no DocGen date transform; a day-only display needs the
  DocGen date transform or a text field built in the DPE.
- **Expression functions.** A DPE Expression uses the DPE formula set (ADDDAYS, DATEDIFF, SUBSTR, TEXT,
  BLANKVALUE, IF, ROUND and so on). `FORMATDATETIME` is a DocGen-transform function and is rejected in a
  DPE ("no viable alternative at input 'FORMATDATETIME'").
- **Text expression fields take no `<decimalPlaces>`** ("Decimals are only supported in Numeric type
  formula fields").
- **`SUBSTR` is zero-based.** `SUBSTR(TEXT({CloseDate}),0,7)` gives `2027-01`; `(…,1,7)` gave `027-01-`.
  This contradicts the Help example, so trust the measurement.
- **Adding an output attribute to a live context.** Retrieve the `ContextDefinition`, add the attribute
  and mapping on the active version, deploy; filters and the DPE link survive (see the in-place
  attribute recipe above).
