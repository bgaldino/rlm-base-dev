# Context Service — PATCH payload shapes

> Live-verified accept-shapes for the Context Service Connect and SObject REST
> mutation endpoints. Endpoints target **Release 264 / API v68.0**. The shapes
> were live-verified on Release 262 / API v67.0; a statement tagged
> `[Measured: 2026-12-24, 264, scratch]` was measured again, or for the first time,
> on one 264 scratch org with throwaway definitions. An untagged one has not been
> re-verified on 264. Each rule is grounded in an observed platform error and
> its resolution — re-verify edge behavior on the target release at merge time.
>
> **Audience:** authors of `scripts/context_service/*`, the production
> `manage_context_definition` task, and anyone hand-crafting Context Service
> API payloads. This file complements [context-service-utility.md](./context-service-utility.md)
> (which documents the plan-file surface) and
> [expression-set-connect-api-reference.md](./expression-set-connect-api-reference.md)
> (companion for Expression Sets).
>
> **Not authoritative for GET / read shapes** — see the platform GET response
> directly; this doc covers only what the *mutation* endpoints accept.

## Table of contents

- [The GET vs PATCH shape gap](#the-get-vs-patch-shape-gap)
- [Endpoint accept-shapes](#endpoint-accept-shapes)
  - [Connect PATCH `context-mappings/{id}/context-node-mappings`](#connect-patch-context-mappingsidcontext-node-mappings)
  - [Connect PATCH `context-definitions/{id}/context-mappings`](#connect-patch-context-definitionsidcontext-mappings)
  - [Connect POST / PATCH `context-node-mappings/{id}/context-attribute-mappings`](#connect-post--patch-context-node-mappingsidcontext-attribute-mappings)
  - [SObject REST PATCH `sobjects/ContextAttribute/{id}`](#sobject-rest-patch-sobjectscontextattributeid)
  - [SObject REST PATCH `sobjects/ContextNodeMapping/{id}`](#sobject-rest-patch-sobjectscontextnodemappingid)
  - [SObject REST POST `sobjects/ContextAttributeMapping` / `ContextAttrHydrationDetail`](#sobject-rest-post-sobjectscontextattributemapping--contextattrhydrationdetail)
  - [SObject REST PATCH `sobjects/ContextAttrHydrationDetail/{id}`](#sobject-rest-patch-sobjectscontextattrhydrationdetailid)
- [Active-version per-endpoint behavior matrix](#active-version-per-endpoint-behavior-matrix)
- [Common rejections and how to resolve them](#common-rejections-and-how-to-resolve-them)
- [Where the fixes live in code](#where-the-fixes-live-in-code)

---

## The GET vs PATCH shape gap

The Context Service Connect API is **not shape-symmetric**: the JSON a GET
returns is **not** the JSON the same URL's PATCH accepts. Concretely:

- **GET response** carries *response-only* fields the PATCH rejects
  (`baseReference`, `contextAttributeName`, `parentNodeMappingId`, `dataType`,
  `sourceObject`, `mappedContextTag`, …).
- **GET response** flattens hydration into top-level lists
  (`contextAttrHydrationDetailList`, `contextAttrContextHydrationDetailList`);
  the PATCH expects them **nested** under `hydrationDetails` with a different
  key name (`contextAttrHydrationDetails`, `contextAttrContextHydrationDetails`).
- **GET response** exposes SObject-REST-style fields (`mappedField`) even on
  the Connect surface; the Connect PATCH rejects them.

Rebroadcasting a GET row unchanged as the PATCH body will fail with
`JSON_PARSER_ERROR: Unrecognized field "<name>"` on the first response-only
field the parser encounters.

**The GET also leaves out stored state**, so a row that looks unbound may not be:

- A **field binding** is missing (`contextAttrHydrationDetailList: []`, or a chain
  without its last hop) when the running user has no access to a field it names. One
  binding was also left out for an administrator and shown later, unchanged [Measured: 2026-12-24, 264, scratch].
- A node mapping's **`MappedContextDefinition`** comes back once per *context mapping*, as
  `mappedContextDefinitionName`, as soon as any of its node mappings has one. It does not
  say which [Measured: 2026-12-24, 264, scratch].

Read both with SOQL before a write that depends on them. A direct list of
`ContextAttrHydrationDetail` returns no rows; the child records do come back:

```sql
SELECT Id, (SELECT Id, ObjectName, QueryAttribute, ParentHydrationDetailId
            FROM ContextAttrHydrationDetails)
FROM ContextAttributeMapping WHERE ContextNodeMappingId = '<id>'

SELECT Id, MappedContextDefinition FROM ContextNodeMapping WHERE Id = '<id>'
```

The first query pages at the size of a full definition, so follow `nextRecordsUrl`.

**Implication for callers doing a read-modify-write:** you must **project**
the GET row down to the PATCH accept-shape before re-emitting it. See
[`_project_attribute_mapping_for_patch`](../../scripts/context_service/_apply.py)
for the reference implementation.

---

## Endpoint accept-shapes

### Connect PATCH `context-mappings/{id}/context-node-mappings`

The primary "update node mapping" surface. It is not blocked on an active
version, and it returns success for a body that clears a binding, so read back
after every call.

**What a partial body does** `[Measured: 2026-12-24, 264, scratch]`, the same on an
active and an inactive version:

| Sent in `contextAttributeMappings` | Result |
|---|---|
| Some of the existing rows, or only a new one | HTTP 200. The omitted rows are kept, custom and inherited, `SOBJECT` and `CONTEXT` hydration alike; a new row is added |
| No `attributeMappings` key, or an empty list | HTTP 200, no change |
| An existing row **without `hydrationDetails`** | HTTP 200, and **that row loses its own field binding** |
| An existing row with other hydration | HTTP 200, the row is re-bound under a new hydration id |
| An existing two-hop row with **only its first hop** | Success, and **the second hop is gone**. Send `childDetails` too, or leave the row out |

An existing row must carry its `contextAttributeMappingId`. On an active and on an
inactive version, a body without it failed with `INVALID_DEFINITION`: `"One-to-many
mapping isn't allowed…"` when it named another field, `"Invalid mapping for given
context"` when it named the same one. Two such bodies were accepted and added a second
row for the attribute: one without `hydrationDetails`, and one that named the same field
where the GET did not show the stored binding [Measured: 2026-12-24, 264, scratch].

> **Earlier record, not reproduced.** On Release 262 / API v67.0 this endpoint was
> recorded as deleting every sibling row the body left out, on an active version,
> while still returning `isSuccess: true`. On 264 no omitted row was lost, with a
> v68.0, v67.0 or v62.0 URL. No 262 org was available, so the record was neither
> reproduced nor disproved [Measured: 2026-12-24, 264, scratch].

> **Two-layer guard in `_apply.py`.** (1) `_merge_existing_attribute_mappings`
> folds every existing bound, non-inherited sibling back into the body, whether or
> not the platform deletes omitted rows. A sibling whose stored binding the GET does
> not show is left out and named in a warning: sent as the GET shows it, it would lose
> that binding. When the stored rows cannot be read, or do not account for what the GET
> shows, the apply fails before it writes to those mappings. `_refuse_unsafe_rows` runs
> before the first of these writes. It refuses a plan's own row for a mapped attribute
> that carries no binding in `hydrationDetails` while a binding is stored, and any node
> mapping, row or attribute id that the GET does not show in the same form (for a mapped
> attribute, the id under `attributeMappings`). A row whose attribute id is not
> the one its row id maps and a list that mixes node mappings with and without
> `contextNodeMappingId` are refused too, as are a second entry for one node mapping, an
> attribute sent twice or of another node, and `hydrationDetails` that is not an object of
> lists. A missing `contextAttributeMappingId` is not
> by itself a reason to refuse: if such a row for a mapped attribute passes the checks above,
> the apply sends it, with a warning that names the id of the stored row. A plan's
> `mappingRules` are written before its `contextMappingUpdates` are checked.
> (2) The accept-shape pre-flight (`validate_node_mapping_patch_shape`)
> **blocks a PATCH** whose body fails validation, raising `ContextClientError`
> before the wire. A **POST** stays log-only (the platform rejects a bad POST
> loudly). The CCI task (`tasks/rlm_context_service.py`,
> `manage_context_definition` and the `apply_context_*` tasks) imports the
> same merge helpers for layer (1), so plans sharing a node mapping (Approvals,
> PrmPricing and ConstraintEngineNodeStatus on `SalesTransactionItem`) keep
> each other's rows; it does not run the layer (2) pre-flight.

**Body:**

```json
{
  "contextNodeMappings": [
    {
      "contextNodeId":         "11o…",
      "contextNodeMappingId":  "11b…",
      "sObjectName":           "QuoteLineItem",
      "mappedContextNodeId":   "11o…",
      "attributeMappings": {
        "contextAttributeMappings": [
          {
            "contextAttributeId":          "11n…",
            "contextInputAttributeName":   "MyAttr__c",
            "contextAttributeMappingId":   "11R…",   /* existing row; omit for a new one */
            "mappedContextAttributeName":  null,
            "mappedContextTagName":        null,
            "isKey":                       false,
            "isValue":                     true,
            "sequence":                    1,
            "hydrationDetails": {
              "contextAttrHydrationDetails": [
                { "sObjectDomain": "QuoteLineItem", "queryAttribute": "Description" }
              ]
            }
          }
        ]
      }
    }
  ]
}
```

**Node-mapping shell fields:** send `contextNodeId`, `contextNodeMappingId`
(for PATCH) and `sObjectName` on every node mapping. Omitting a
genuinely-required field raises
`INVALID_DEFINITION: "Invalid mapping for given context"` (a generic message
that *does not name the missing field*). The platform does not need `sObjectName`
in one case: a PATCH of `CONTEXT` rows without it succeeded on an active version
[Measured: 2026-12-24, 264, scratch]. The script's pre-flight still asks for it there.

The fourth, `mappedContextNodeId`, was recorded on v67.0 as required for a child
node mapping. On 264 a PATCH of an existing node mapping succeeded without it: on a
root node mapping, including one that added a new row, on a child node mapping, and
on a `CONTEXT`-type one, whose node link was kept [Measured: 2026-12-24, 264, scratch].

> **Root nodes.** A **root** node mapping legitimately carries
> `mappedContextNodeId: null` (seen on the `SalesTransaction` root of
> `RLM_SalesTransactionContext`, 2026-07-08). The pre-flight shape validator
> (`validate_node_mapping_patch_shape`) therefore treats `mappedContextNodeId`
> as required only for nodes the caller identifies as non-root (via
> `root_node_ids`, from `_payload.collect_root_node_ids`), so a PATCH that adds a
> row to a root node mapping passes it.

**Attribute-mapping accept-list** (fields the endpoint accepts; every other
key raises `JSON_PARSER_ERROR: Unrecognized field`):

- `contextAttributeMappingId` — required for an existing row; omit it for a new row, on PATCH or POST
- `contextAttributeId`
- `contextInputAttributeName` (writable form; **not** `contextAttributeName`)
- `mappedContextAttributeName`
- `mappedContextTagName`
- `isKey`, `isValue`, `sequence`
- `hydrationDetails` (nested — see below). Send it for **every** existing row in the
  body: a row without it loses its binding

**Response-only fields (never emit these back):** `baseReference`,
`contextAttributeName`, `parentNodeMappingId`, `dataType`, `sourceObject`,
`mappedContextTag`, `contextAttrHydrationDetailList` (flat),
`contextAttrContextHydrationDetailList` (flat), `mappedField`.

**Hydration nesting:** the GET returns hydration as *flat* top-level lists;
the PATCH expects them *nested* under `hydrationDetails` with different keys:

| GET (response) shape                                | PATCH (accept) shape                                          |
|-----------------------------------------------------|----------------------------------------------------------------|
| `contextAttrHydrationDetailList: [{...}]`           | `hydrationDetails.contextAttrHydrationDetails: [{...}]`        |
| `contextAttrContextHydrationDetailList: [{...}]`    | `hydrationDetails.contextAttrContextHydrationDetails: [{...}]` |
| `childDetails: [{...}]` (in an SObject entry)       | `childDetails: {"contextAttrHydrationDetails": [{...}]}`       |

Per-hydration-entry accept-list:

- SObject-domain entries (`contextAttrHydrationDetails`): `sObjectDomain`,
  `queryAttribute`, and `childDetails` for a second hop (below).
- Context-source entries (`contextAttrContextHydrationDetails`):
  `queryAttribute` (source `ContextAttribute` id), `parentAttributeMappingId`
  (source `ContextAttributeMapping` id) only. An existing row re-sent with
  `queryAttribute` alone kept its source [Measured: 2026-12-24, 264, scratch].

All other entry keys (`baseReference`, `contextAttrHydrationDetailId`,
`mappedAttributeDataTypeInfo`, …) are response-only. (The granular endpoint below parses
`contextAttrHydrationDetailId`, but it does not help to re-point a row.)

**Relationship traversal (two hops).** This endpoint accepts both hops of an
existing two-hop attribute mapping, when `childDetails` wraps its list the way
`hydrationDetails` does. This is the body as measured; see the note on the parent
`queryAttribute` below it:

```json
"hydrationDetails": {
  "contextAttrHydrationDetails": [
    {
      "sObjectDomain":  "Quote",
      "queryAttribute": "OpportunityId",
      "childDetails": {
        "contextAttrHydrationDetails": [
          { "sObjectDomain": "Opportunity", "queryAttribute": "Name" }
        ]
      }
    }
  ]
}
```

This was the same on an active and an inactive version. The GET returns `childDetails`
as a plain list; sent back as a plain list, or as one object, it was refused with
`JSON_PARSER_ERROR` (tried on an active version). Every accepted call re-sent a row that
already had both hops. Not tried in the wrapped form: adding a second hop to a row
that has one, more than two hops, or a new attribute mapping. The
`context-definitions/{id}/context-mappings` PATCH was not tried with a traversal
[Measured: 2026-12-24, 264, scratch]. The binding was stored and read back; a runtime
hydration through it was not tested. For the parent `queryAttribute`,
`skills/context-service/references/authoring-and-lifecycle.md` records the relationship
name (`Account`, not `AccountId`).

**One kind of hydration per context mapping.** A context mapping cannot hold both
SObject and `CONTEXT` hydration. Adding an SObject-hydrated row to a mapping that has
`CONTEXT` ones is refused by the granular Connect POST, and by the SObject REST POST of the
`ContextAttrHydrationDetail` (the `ContextAttributeMapping` POST before it succeeds, and
leaves a row with no field): `INVALID_INPUT: "Context Mapping … cannot have both SObject
and Context hydration infos"`. The
error names the whole context mapping, not one node mapping
[Measured: 2026-12-24, 264, scratch].

**Inherited-row rule:** GET rows with `baseReference` containing `__stdctx/`
are inherited from the standard base. Re-emitting them raises
`INVALID_INPUT: "An Inherited mapping for ContextAttribute: <name> already
exists…"` [Measured: 2026-12-24, 264, scratch]. Filter them out before the merge.
See `_is_inherited_row`.

**Verb rule:** the endpoint accepts both `POST` (new node mappings) and
`PATCH` (existing ones). The primary caller inspects each node mapping —
if *any* has a `contextNodeMappingId` the write becomes a `PATCH`; otherwise
a `POST`.

**Many-to-one plan constraint (not a payload-shape issue but a common
follow-on error):** binding a custom attr to a `QuoteLineItem` field that is
already bound by a standard inherited attribute raises
`INVALID_DEFINITION: "Many-to-one mapping isn't allowed"`. Pick a field the
inherited base doesn't already map.

---

### Connect PATCH `context-definitions/{id}/context-mappings`

Used for mapping-level metadata (`description`, `isDefault`, etc.) — **not**
for attribute-mapping edits. The typical fields:

```json
{
  "contextMappings": [
    {
      "contextMappingId": "11j…",
      "isDefault":        true,
      "description":      "…"
    }
  ]
}
```

Active-version behavior: **a change is BLOCKED**. Changing `description`, or moving
`isDefault` to another mapping, on an active version fails with
`RECORD_UPDATE_FAILED: "Cannot modify/delete an active context definition"`.
Deactivate first. Sending `isDefault: true` again for the mapping that is already the
default succeeds on an active version and changes nothing
[Measured: 2026-12-24, 264, scratch]. The CCI task sends it, so a plan that sets it can
be applied twice. The script's active-version guard refuses every such PATCH before
sending it, unless it is told to deactivate first (`--deactivate-first`).

**Send `isDefault` on every PATCH of the default mapping.** On an inactive version, a
body that left it out returned HTTP 200 and cleared the default; activating the
version then failed with `DATA_MAPPING_NOT_FOUND` [Measured: 2026-12-24, 264, scratch].

---

### Connect POST / PATCH `context-node-mappings/{id}/context-attribute-mappings`

The granular surface: rows of one node mapping, in a `contextAttributeMappings` list
of the same entry shape as above. `{id}` is the **node mapping** id. All of this was
measured on SObject-hydrated rows, one row per call, and was the same on an active and an
inactive version; a `CONTEXT`-hydrated row was not tried
[Measured: 2026-12-24, 264, scratch].

- **POST** adds a row, with its hydration. Siblings are kept.
- **PATCH** can change `contextInputAttributeName`, and can add hydration to a row
  that has none. A row sent without `hydrationDetails` **keeps** its binding here,
  unlike on the `context-node-mappings` PATCH. An empty hydration list changes nothing.
- **PATCH cannot re-point a row that is already bound**: `INVALID_INPUT: "The context
  mapping can only have one ContextSObjectHydrationInfo object…"`, with or without the
  hydration detail id. Sending the field the row already has, without that id, got the
  same error. `isDeleteExistingHydrationDetail` is an unrecognized field.
- The item path (`…/context-attribute-mappings/{id}`) has GET and DELETE; a PATCH of it
  returns 405.

To re-point a bound row, see
[SObject REST PATCH `sobjects/ContextAttrHydrationDetail/{id}`](#sobject-rest-patch-sobjectscontextattrhydrationdetailid).

---

### SObject REST PATCH `sobjects/ContextAttribute/{id}`

Used to flip `IsTransient` on an existing `ContextAttribute`:

```json
{ "IsTransient": true }
```

Active-version behavior: **BLOCKED** — same
`RECORD_UPDATE_FAILED` error as the Connect mapping PATCH. Deactivate first
[Measured: 2026-12-24, 264, scratch].

---

### SObject REST PATCH `sobjects/ContextNodeMapping/{id}`

Used to set/clear `MappedContextDefinition` on a node mapping. A Connect POST that adds a
node mapping to an existing context mapping refuses the property (`JSON_PARSER_ERROR`) and
leaves the field empty, so it takes this second call [Measured: 2026-12-24, 264, scratch]:

```json
{ "MappedContextDefinition": "AssetContext__stdctx" }   /* a developer name; null clears it */
```

Active-version behavior: **ALLOWED** (silent success on null→value,
value→value, value→null) [Measured: 2026-12-24, 264, scratch].

---

### SObject REST POST `sobjects/ContextAttributeMapping` / `ContextAttrHydrationDetail`

Used by the traversal-hydration flow (`_apply_traversal_hydration`). Body is
the standard SObject REST create shape:

```json
{
  "ContextNodeMappingId":  "11b…",
  "ContextAttributeId":    "11n…",
  "MappedField":           "Account.Name",
  "IsKey":                 false,
  "IsValue":               true
}
```

Note the **SObject REST uses `MappedField`** (SObject-REST-style) — this is
the same-domain concept the Connect PATCH expresses via nested
`hydrationDetails.contextAttrHydrationDetails[].queryAttribute`. **Do not
confuse the two.** Emitting `mappedField` on the Connect endpoint raises
`JSON_PARSER_ERROR`.

On 264 this was the body that bound a two-hop traversal: a `ContextAttributeMapping`
with `ContextNodeMappingId`, `ContextAttributeId` and `ContextInputAttributeName`,
then two `ContextAttrHydrationDetail` rows with `ContextAttributeMappingId`,
`ObjectName` and `QueryAttribute`, the second also with `ParentHydrationDetailId`
[Measured: 2026-12-24, 264, scratch].

Active-version behavior: **ALLOWED** (POST of new artifacts is on the
active-version allow-list) [Measured: 2026-12-24, 264, scratch].

---

### SObject REST PATCH `sobjects/ContextAttrHydrationDetail/{id}`

The smallest way to re-point one existing `SOBJECT` binding at another field of the same
object. A `CONTEXT` row keeps its source in a different record, and a direct PATCH of that
one was not tried: re-send the row with its new source on the `context-node-mappings` PATCH.

```json
{ "QueryAttribute": "BillingPostalCode" }
```

The attribute mapping id and the hydration detail id are both kept. Two other ways also
work: the `context-node-mappings` PATCH with that one row and its full hydration (new
hydration id), or a DELETE of the `ContextAttributeMapping` row and then the granular
POST (new ids). All three were read back on an active and an inactive version
[Measured: 2026-12-24, 264, scratch].

After a re-point, clear the mapping's cached runtime schema; until then a new context can still read the
old field ([how](../../skills/context-service/references/runtime-and-persistence.md#clearing-the-runtime-schema-cache)).

**Finding the id.** Do not list this object with SOQL: an unfiltered query, and one
filtered on `ContextAttributeMappingId` or `Id`, returned no rows for rows that exist.
Take the id from the child subquery on `ContextAttributeMapping`
([shown above](#the-get-vs-patch-shape-gap)) or from the Connect GET, which leaves some
bindings out. `COUNT(Id)` tests that a row exists, and
`sobjects/ContextAttrHydrationDetail/{id}` reads one [Measured: 2026-12-24, 264, scratch].

---

## Active-version per-endpoint behavior matrix

Every row was measured on an active version [Measured: 2026-12-24, 264, scratch].

| Endpoint | On active | Notes |
|---|---|---|
| Connect `PATCH context-mappings/{id}/context-node-mappings` | ALLOWED | Omitted rows are kept; a row re-sent without `hydrationDetails` loses its binding. Recorded on v67.0 as deleting omitted rows ([details](#connect-patch-context-mappingsidcontext-node-mappings)). |
| Connect `PATCH context-node-mappings/{id}/context-attribute-mappings` | ALLOWED | Input name, or hydration on a row that has none. Cannot re-point a row bound to an SObject field. |
| Connect `PATCH context-definitions/{id}/context-mappings` (mapping metadata) | BLOCKED for a change | `RECORD_UPDATE_FAILED`. Deactivate first, and send `isDefault`. Re-sending `isDefault: true` for the current default is accepted. |
| SObject REST `PATCH sobjects/ContextAttribute/{id}` (`IsTransient`) | BLOCKED | `RECORD_UPDATE_FAILED`. Deactivate first. |
| SObject REST `PATCH` of a tag's `Title` or a mapping's `Description` | BLOCKED | `RECORD_UPDATE_FAILED`. Deactivate first. |
| SObject REST `PATCH sobjects/ContextNodeMapping/{id}` (`MappedContextDefinition`) | ALLOWED | Silent success. |
| SObject REST `PATCH sobjects/ContextAttributeMapping/{id}` (`Description`) | ALLOWED | |
| SObject REST `PATCH sobjects/ContextAttrHydrationDetail/{id}` (`QueryAttribute`) | ALLOWED | Re-points one binding; then [clear the runtime schema cache](../../skills/context-service/references/runtime-and-persistence.md#clearing-the-runtime-schema-cache). |
| Connect `POST context-definitions/{id}/context-nodes`, `…/context-tags`, `…/context-mappings` | ALLOWED | INSERT of a new artifact. |
| Connect `POST context-nodes/{id}/context-attributes` | ALLOWED | INSERT of a new artifact. |
| Connect `POST context-mappings/{id}/context-node-mappings` (new shell) | ALLOWED | INSERT of a new artifact. |
| Connect `POST context-node-mappings/{id}/context-attribute-mappings` | ALLOWED | INSERT of a new artifact. |
| SObject REST `POST sobjects/ContextAttributeMapping`, `sobjects/ContextAttrHydrationDetail` | ALLOWED | INSERT of a new artifact. |
| Connect or SObject REST `DELETE` of an attribute mapping or a node mapping | ALLOWED | An SObject REST delete of a node mapping removed its attribute mapping too. |
| SObject REST `DELETE sobjects/ContextAttrHydrationDetail/{id}` | ALLOWED | Clears the binding; the attribute mapping stays. |
| Connect or SObject REST `DELETE` of a node, attribute, tag or context mapping | BLOCKED | `RECORD_UPDATE_FAILED`. Deactivate first. |
| Connect `DELETE context-definitions/{id}` | BLOCKED | `DEPENDENCY_EXISTS`. Deactivate first. |

**Rule of thumb:** the platform lets you **INSERT** new artifacts on an
active version (POST of nodes, attributes, mappings, tags, hydration-detail
leaves), but many calls that **MODIFY / DELETE** an existing one are blocked:
nodes, attributes, tags, context mappings and the definition itself are protected,
node mappings and attribute mappings are not (deletes and edits measured on custom
rows).

**To add one attribute→field binding, prefer the granular op, not the PATCH.**
`scripts/context_service/definition/mutate_context.py --add-mapping
NODE.ATTR MAPPING SOBJECT_FIELD` posts a `ContextAttributeMapping` +
`ContextAttrHydrationDetail` pair via SObject REST — both on the
active-version INSERT allow-list, and it never touches sibling rows. This
is the sanctioned way to bind an attribute on an **active** definition, on a
root or a child node. It is not the only one: the `context-node-mappings` PATCH
also added a row to a root node mapping, with `mappedContextNodeId` left out
[Measured: 2026-12-24, 264, scratch].

**Partial-failure repair.** The two POSTs are not atomic: a CAM can land while
its `ContextAttrHydrationDetail` POST fails, leaving an *orphan CAM with no
source field* (the binding exists structurally but hydrates nothing). Re-running
`--add-mapping` for the same attribute detects this — it **reuses the existing
CAM** and POSTs only the missing hydration detail (never a second CAM). A
complete binding is reported as a no-op; a genuinely incomplete one is reported
as a *repair*. Note that many standard CAMs are **legitimately** hydration-less
(identity / translation mappings carry no source field by design), so the
classifier only ever acts on the one attribute you name — it never mass-repairs
a definition. See `_existing_attr_binding` / `plan_add_mapping` in `_mutate.py`.

---

## Common rejections and how to resolve them

Every error below was observed live against the mutation endpoints. `<field>` /
`<name>` are placeholders for the platform's actual token.

| Symptom                                                                 | Root cause                                                        | Resolution |
|-------------------------------------------------------------------------|-------------------------------------------------------------------|-------------|
| `JSON_PARSER_ERROR: Unrecognized field "baseReference"`                 | Response-only field re-emitted on PATCH                           | Project the row down via `_project_attribute_mapping_for_patch`; strip all response-only fields |
| `JSON_PARSER_ERROR: Unrecognized field "contextAttributeName"`          | Response-only mirror of `contextInputAttributeName`               | Use `contextInputAttributeName` on writes |
| `JSON_PARSER_ERROR: Unrecognized field "mappedField"`                   | SObject REST field emitted on Connect PATCH                       | Use nested `hydrationDetails.contextAttrHydrationDetails[{sObjectDomain,queryAttribute}]` on Connect |
| `JSON_PARSER_ERROR: Unrecognized field "contextNodeName"`               | Response-only field on node-mapping shell                         | Use `contextNodeId` + `sObjectName` |
| `INVALID_DEFINITION: "Invalid mapping for given context"`               | Node-mapping shell missing a required id, an existing row sent without its `contextAttributeMappingId`, or the payload references an artifact the definition doesn't know about | Always include the three structural fields — `contextNodeId`, `contextNodeMappingId`, `sObjectName`. A **root** node-mapping's `mappedContextNodeId` is legitimately null, so omit it there. If the message goes on to say the `sObjectName` and `sObjectDomain` must match, send `sObjectDomain` on the hydration entry (seen on the granular `context-attribute-mappings` PATCH) [Measured: 2026-12-24, 264, scratch]. Verify ids against a fresh `fetch_detail`. |
| `INVALID_INPUT: "An Inherited mapping for ContextAttribute: <name> already exists…"` | Re-emitted an inherited (`baseReference` contains `__stdctx/`) attribute mapping row | Filter inherited rows via `_is_inherited_row` before the merge |
| `INVALID_DEFINITION: "Many-to-one mapping isn't allowed"`               | Two attributes binding to the same SObject field                  | Plan-authoring issue, not a payload issue — pick a different `sObjectField` or repurpose the existing binding |
| `RECORD_UPDATE_FAILED: "Cannot modify/delete an active context definition"` | Modify/delete of an existing artifact on an active version    | Deactivate first (see A2 shared lifecycle guard); reactivate after |
| `MAX_LIMIT_EXCEEDED: "Version already exists for this Context Definition"` | Attempted to insert a second `ContextDefinitionVersion`         | The version is a 1:1 singleton — deactivate/reactivate bumps `VersionNumber` in place; do not create a second version |
| A `context-node-mappings` PATCH returns 200 but a row it sent has no field binding | The row was sent without `hydrationDetails` [Measured: 2026-12-24, 264, scratch] | Re-send the row with its full `hydrationDetails`, or leave it out of the body |
| `INVALID_INPUT: "The context mapping can only have one ContextSObjectHydrationInfo object…"` | A granular `context-attribute-mappings` PATCH sent hydration for a row already bound to an SObject field, whether a new field or the same one [Measured: 2026-12-24, 264, scratch] | Same field: leave `hydrationDetails` out. New field: SObject REST PATCH of the row's `ContextAttrHydrationDetail` (`QueryAttribute`), then [clear the runtime schema cache](../../skills/context-service/references/runtime-and-persistence.md#clearing-the-runtime-schema-cache) |
| `INVALID_INPUT: "Context Mapping … cannot have both SObject and Context hydration infos"` | Both kinds of hydration in one context mapping [Measured: 2026-12-24, 264, scratch] | Put them in separate context mappings |
| `DATA_MAPPING_NOT_FOUND` on activation after a mapping edit | A `context-mappings` PATCH left out `isDefault` and cleared the default [Measured: 2026-12-24, 264, scratch] | PATCH the mapping with `isDefault` before activating |
| PATCH returns `isSuccess: true` but siblings vanish | Recorded on 262 / v67.0 for the `context-node-mappings` PATCH; not reproduced on 264 [Measured: 2026-12-24, 264, scratch] | Re-emit every existing custom row with its hydration, or add a single binding with `mutate_context.py --add-mapping` (SObject REST POST pair, never touches siblings) |

---

## Where the fixes live in code

- **Read-shape → write-shape projection:** `_project_attribute_mapping_for_patch`
  in `scripts/context_service/_apply.py` — the read side of the P2 fix.
  Emits the accept-shape (allow-listed keys + nested hydration).
- **Field allow-lists:** `_ATTR_MAPPING_PATCH_FIELDS`,
  `_SOBJECT_HYDRATION_ENTRY_FIELDS`, `_CONTEXT_HYDRATION_ENTRY_FIELDS` in
  `_apply.py`. What the endpoint itself accepts is in the
  [Attribute-mapping accept-list](#connect-patch-context-mappingsidcontext-node-mappings)
  section above.
- **Inherited-row detection:** `_is_inherited_row` in `_apply.py`.
- **Sibling merge:** `_merge_existing_attribute_mappings` in `_apply.py` —
  the write side of the P2 fix. Given a plan payload with `contextMappings`
  and a `detail` snapshot, folds every existing bound, non-inherited sibling back
  into the PATCH.
- **What the GET leaves out:** `with_stored_bindings` and `mapped_definitions` in
  `scripts/context_service/_stored.py`, used by the scripts and by the CCI task.
- **Primary builder (write-shape source of truth):**
  `_payload.translate_mapping_rules` — the plan→PATCH translator, whose
  emitted shape is what this doc describes. Any change to accept-shape rules
  must be reflected in both `translate_mapping_rules` and the projection
  helpers.
- **Active-version guard:** `_guard_active_for_patch` in `_apply.py` — covers
  two PATCH surfaces where an active version refuses a change: `IsTransient` on
  `ContextAttribute` (SObject REST) and `context-mappings` (Connect). On an active
  version it deactivates first when `deactivate_before=True` was passed to
  `apply_plan`, and otherwise raises. It does not cover the
  `context-node-mappings` PATCH, which is allowed on an active version.
- **Shape-violation block:** in `_apply_mapping_updates` (`_apply.py`), a
  non-empty shape-check `violations` list on `verb == "PATCH"` raises
  `ContextClientError` before `self.t.request(verb, …)` — refusing to fire a
  post-merge body the platform would reject. POST-verb violations remain
  log-only.

---

## Runtime instance mutation shapes

These are the **runtime** (context-instance) mutation bodies, distinct from the
design-time definition-management PATCHes above. All are flat (no wrapper object).

### `PATCH /connect/contexts/attributes` — update attribute values

```json
{
  "contextId": "<opaque-hex-contextId>",
  "nodePathAndAttributes": [
    {
      "nodePath": {"dataPath": ["<recordId>"]},
      "attributes": [
        {"attributeName": "SalesTransactionName", "attributeValue": "New Value"},
        {"attributeName": "Status", "attributeValue": "InReview"}
      ]
    }
  ]
}
```

- `dataPath` contains **record IDs** from root to target, NOT node names.
  `["<quoteId>"]` = root record; `["<quoteId>", "<qliId>"]` = child.
  An empty `[]` or node-name-based dataPath silently no-ops (returns
  `isSuccess:true` but no value changes). Live-verified: both REST and Apex
  confirm **only record IDs mutate values** (262 / v67.0, pilot + non-pilot).
- Uses **attribute names** (not tag names).
- **NOT** wrapped in `updateContextAttributesInput` — the wrapper is rejected:
  `JSON_PARSER_ERROR: Unrecognized field "updateContextAttributesInput"`.
- **REST and Apex use the SAME key and shape**: `nodePathAndAttributes`
  (parsed JSON for REST; native `List<Map<String,Object>>` for Apex). The
  stringified `nodePathAndUpdatedValues` key ALWAYS throws
  `UnexpectedException` in direct Apex — it is only for the Flow invocable
  adapter (which deserializes it internally and uses tag names, not attribute
  names).

### `PATCH /connect/contexts/write-through-tags` — write values by tag

```json
{
  "contextId": "<opaque-hex-contextId>",
  "nodePathAndTagValues": [
    {
      "nodePath": {"dataPath": []},
      "tagValues": [
        {"tagName": "SalesTransactionName", "tagValue": "Written via Tag"}
      ]
    }
  ]
}
```

- Uses **tag names** (distinct namespace from attribute names).

### `POST /connect/contexts/persist-records` — persist to mapped SObjects

```json
{"contextId": "<opaque-hex-contextId>", "targetMappingId": "11j…"}
```

- Flat — **NOT** wrapped in `contextPersistInput`.
- Returns `{"referenceId": "16P…"}` (async). **The `referenceId` IS the
  `AsyncOperationTracker.Id`** (exact equality) — poll
  `SELECT Id,Status,Response FROM AsyncOperationTracker WHERE Id = '<referenceId>'`.
  A dirty persist returns `Status='Completed'` **with** a populated `errorNodes`,
  so "Completed" alone is not success. `persist_context_instance.py` /
  `context_session.py --persist` poll this automatically and exit non-zero on a
  confirmed failure (see `runtime-and-persistence.md` → Persistence).

### `POST /connect/contexts` — create (hydrate)

```json
{
  "metadata": {
    "contextDefinitionId": "11O…",
    "mappingId": "11j…",
    "contextScope": "SESSION"
  },
  "data": "<stringified JSON payload>"
}
```

- `contextScope` is optional (omit → `REQUEST` default, request-local ~15 s).
- `SESSION` survives across separate calls. It was gated by `ContextServicePilot` on some
  262 orgs; a 264 scratch org did not gate it [Measured: 2026-12-24, 264, scratch].
- `data` is a **JSON string** (not a nested object).

---

## Related references

- [`context-service-utility.md`](./context-service-utility.md) — plan-file
  surface (`manage_context_definition` task options, plan JSON shape).
- [`expression-set-connect-api-reference.md`](./expression-set-connect-api-reference.md)
  — sister doc for Expression Sets, same style.
- `skills/context-service/references/data-model-and-api.md` — Connect vs
  SObject REST endpoint split at the model level.
- `skills/context-service/references/runtime-and-persistence.md` — runtime
  context-instance API (separate surface; not the design-time PATCH shapes).
