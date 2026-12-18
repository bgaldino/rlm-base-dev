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

## Live findings

[Open: not yet measured. Part of the experiment that built this skill runs a transform end to end on a dev
org; this section is filled with what that showed: whether a Campaign root with Opportunity child nodes
transforms, aggregate-then-join behaviour, the exact JSON shape, and the activation errors met.]
