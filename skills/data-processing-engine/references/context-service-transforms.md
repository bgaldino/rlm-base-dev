# Context transformations: totals and groups for a document

Read this when a document needs values that its records do not hold. Parent: [SKILL.md](../SKILL.md). Tagged
**Measured** here means: 2026-12-27, 264, Enterprise scratch org, by generating a document and comparing it with the
records. The [sample](../examples/README.md) is a working set.

## What runs when

A document template that uses Context Service fills its `{{tokens}}` from a context's JSON. Three optional steps
change that JSON, in this order (Measured; Help states only that filters run first
[Help: ind.sf_docgen_transform_plugin_requirements]):

1. A **saved filter** (`ContextFilterName`) selects, sorts and limits rows. If that is all you need, stop here:
   [context-filters.md](../../context-service/references/context-filters.md).
2. A **transformation** (`ContextTransformationName`) is a DPE definition with `processType` `ContextService`. It
   computes and restructures. It sees only the rows that the filter left.
3. An **Apex plug-in** (`CustomClassName`) formats the result, for example as currency:
   [document-generation](../../document-generation/SKILL.md).

The document gets only what the transformation writes, so pass through every node and field that the template uses. A
context node that the definition leaves out is simply absent (Measured). Help tells you to define and transform every
context node, also one that the output does not use, and adds that a partial transformation is possible
[Help: ind.sf_docgen_ctxtransform_limitations].

## Build one

1. The context definition is active, has a mapping, and has **Is Transform Available** on (`IsTransformationEnabled`).
2. In its **Transform** tab, create the definition; the source nodes are made for you
   [Help: ind.dpe_configure_ctx_datasources]. Or start from the sample's XML.
3. Add the nodes, one JSON writeback for each level, and a composite writeback that nests them.
4. Deploy it active: `python3 "<skill_dir>/scripts/deploy_dpe.py" --target-org <sf_alias_or_username> --file <Name>.batchCalcJobDefinition`.
5. **Link it to the context definition**, which must be active, from the repository root:
   `python scripts/context_service/definition/link_transformation.py --target-org <sf_alias_or_username> --context <Context> --dpe <Name>`.
6. Name it on the template, generate a document, and read the document.

Configuring needs the DocGen Designer license and an admin [Help: ind.sf_docgen_ctxtransform_limitations].

## The XML

- **Header**: `processType` `ContextService`, `definitionRunMode` `OnDemand`, `executionPlatformType` `CORE`, and a
  `parameters` entry named `contextinstanceid` with `dataType` `ContextInstanceIdentifier`.
- **Root source**: a `datasources` node with `type` `Context`, `sourceName` the context definition, `fileSource`
  `ContextInstance` and `fileIdentifier` `{!contextinstanceid}`.
- **One source per context node**: `type` `Context`, `subtype` `ContextNode`, `parentDataSource` the root source,
  `sourceName` the context node.
- **JSON writeback**: `storageType` `Json`, `targetObjectName` the context node, `jsonStructureType` `Simple`, `Group`
  or `Hierarchy`. `Group` needs the writeback's own `groupBy`.
- **Composite**: an `atomicWritebacks` node with one `writebackObjectRelationships` entry for each parent and child. Do
  not add an entry for the root alone. Several JSON writebacks cannot be activated without a composite (Measured).
- A writeback may target a context node that has no mapping, which is where a computed level goes (Measured).

## The JSON, and how to render it

Child rows are always under `relatedRecords`, whatever the node is called, and a self-referencing hierarchy is under
`children` [Help: ind.sf_docgen_ctxtransform_limitations]. Tokens are the writeback's `targetFieldName` values, and
case counts.

| Structure | Template |
|---|---|
| `Simple` parent with child rows | `{{RecurringTotal}}`, then `{{#relatedRecords}}{{ProductName}}{{/relatedRecords}}` |
| `Group` child, by `ProductType` | `{{#relatedRecords}}{{ProductType}}{{#relatedRecords}}{{ProductName}}{{/relatedRecords}}{{/relatedRecords}}` |
| Levels chained by the composite | The same nesting; each level has its own fields |

- **Join on the record id.** A child's `ParentReference` holds the parent's id. Give the parent node an attribute for
  its own `Id`, write it, and use it as `parentWritebackObjectField`. Joined on the name instead, the document is
  generated with an empty section and no error (Measured).
- **One child writeback per parent.** With two children of one parent, only one set of rows appears, and nothing
  reports the other (Measured). For a subtotal with its detail, chain them: parent, then a computed level (an aggregate
  by `ParentReference` and the group field), then the rows, joined to that level on the group field (Measured).
- **Keep a parent without rows.** Filter, aggregate by `ParentReference`, then join with `LeftOuter` from the parent and
  apply `BLANKVALUE(x, 0)`. An empty group then shows `0`; without `BLANKVALUE` it is blank (Measured).
- **Rows come in no fixed order**, and a filter's sort is lost: JSON writebacks have none
  [Help: ind.sf_docgen_ctxtransform_limitations].

## Links

- A template that names a definition without a link fails: "DPE transformation [X] is not associated with this context
  definition" (Measured).
- A context definition holds at most five links (Measured). To replace a transformation, deploy the new graph under
  the same name: the link is by name.
- **Taking a link out deletes the definition.** The link is `contextDefinitionTfrms` in the `ContextDefinition`
  metadata. A deploy that leaves out an existing link is refused on an active version ("Transformation with source : X
  is deleted"), and on a deactivated one it deletes the DPE definition itself. That was measured in four deploys, each
  on a context with one link. Two deploys that took one of five links out had not ended after 5 and 6 minutes and were
  canceled, for a cause not found, so what several links do is open. Either way: retrieve, edit and deploy the
  retrieved file, never an older copy, and save the DPE first if you mean to drop one. Deleting the context definition
  deletes the linked definitions too (Measured, with one link and with five).
- Deactivating a context definition makes its linked definitions inactive, and activating it again leaves them so
  (Measured). Their metadata still says `Active`, so a plain deploy is refused; `deploy_dpe.py` deactivates and
  deploys each one again.

## Limits

No Large token processing; Data True Up tokens need a `businessObjectType`; no preview
[Help: ind.sf_docgen_ctxtransform_limitations]. The on-demand limits apply, 25 nodes among them:
[execution-platforms.md](execution-platforms.md).

## When the document is wrong

| You see | Look at |
|---|---|
| "not associated with this context definition" | The link |
| An empty section, status `Success` | The composite's join fields; a second child writeback; the section name (`relatedRecords`) |
| An empty document | A saved filter with a condition on the root node |
| A blank total | A missing `BLANKVALUE`, or an `Inner` join |
| "isnt a valid custom class name" | The plug-in class: it is missing or lacks `ind_docgen_api.OpenInterface` |

To see the JSON itself, set a throwaway plug-in on a test template that returns `TokenData` as the text of one token.
