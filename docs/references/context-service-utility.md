## Context Service Utility

This utility updates Context Definitions using the Context Service `connect` APIs. It supports creating attributes and tags, creating context mappings, and applying mapping rules (including context-to-context mappings) without deactivating the definition by default.

### Task

`manage_context_definition` in `tasks/rlm_context_service.py`

### Default Behavior

- Uses the **default CCI org** unless a `context_definition_id` is provided.
- **Does not deactivate** the context definition before updates unless explicitly requested.
- Applies SObject mappings before context-to-context mappings so IDs are available.

### Options

- `access_token` (optional): Access token for the org; defaults to the project's default org.
- `context_definition_id` (optional): ContextDefinitionId to modify.
- `developer_name` (optional): DeveloperName of the context definition.
- `plan_file` (required): Path to JSON plan file (single plan or manifest).
- `activate` (optional): Activate the context definition after updates.
- `dry_run` (optional): Log intended requests without executing.
- `deactivate_before` (optional): Deactivate definition before updates (default: false). This also makes the DPE
  definitions linked to it inactive, and activating it again does not bring them back: deploy each one again. The task names them in a warning.
- `validate_only` (optional): Validate plan without updating.
- `translate_plan` (optional): Translate `mappingRules` into update payloads (default: true).
- `verify` (optional): Log verification details after updates.

### Creating a New Context Definition

Set `"create": true` in the plan file to create a new context definition when it does not already exist. Required plan fields: `developerName`, `label`. If the definition already exists, the create flag is ignored and the standard update flow runs instead.

Additional plan fields for creation:
- `label` (required): Display name of the definition.
- `primaryDomainObject`: **Not currently passed through** — the context-definitions create endpoint returns `JSON_PARSER_ERROR` when this field is included, so `ManageContextDefinition` omits it. Use `createPayload` to override if/when the endpoint supports it. Note: `primaryObject` is likewise not a valid API field.
- `description` (optional): Description.
- `startDate` (optional): Effective start date.
- `contextTtl` (optional): Time-to-live.
- `baseReference` (optional): Standard context base reference for extension definitions.
- `createPayload` (optional): Object whose keys are merged directly into the creation POST body (for API fields not covered above).

Node hierarchy for new definitions uses `contextNodeDefinitions` (instead of `contextNodes`). Each entry supports `parentNodeName` to name its parent node, which can come later in the list or be in the definition already (an inherited one too). A parent that is in neither is refused before a node is written:

```json
"contextNodeDefinitions": [
  { "name": "Quote", "label": "Quote" },
  { "name": "QuoteLineItem", "label": "Quote Line Item", "parentNodeName": "Quote" }
]
```

The create flow runs in the correct order: nodes → mappings → re-fetch → attributes → mapping rules → tags → activate.

**Example — create dedicated DocGen context:**

```bash
cci task run apply_context_docgen
```

Or via `manage_context_definition`:

```bash
cci task run manage_context_definition \
  -o plan_file datasets/context_plans/DocGen/manifest.json \
  -o translate_plan true \
  -o activate true \
  -o verify true
```

### Plan File Structure

You can provide either:

1. A single plan JSON with `developerName` and payloads.
2. A manifest with a `contexts` list that points to plan files.

For multi-plan usage, each plan lives in its own folder:

```
datasets/context_plans/<PlanName>/
  manifest.json
  contexts/<plan>.json
```

#### Manifest Example

```json
{
  "contexts": [
    {
      "developerName": "RLM_SalesTransactionContext",
      "planFile": "contexts/constraint_engine_node_status.json"
    }
  ]
}
```

#### Plan Example (Core Fields)

```json
{
  "developerName": "RLM_SalesTransactionContext",
  "contextAttributesByName": [
    {
      "nodeName": "SalesTransactionItem",
      "name": "ConstraintEngineNodeStatus__c",
      "dataType": "STRING",
      "fieldType": "INPUTOUTPUT"
    }
  ],
  "contextTagsByName": [
    {
      "nodeName": "SalesTransactionItem",
      "attributeName": "ConstraintEngineNodeStatus__c",
      "name": "ConstraintEngineNodeStatus__c"
    }
  ],
  "mappingRules": [
    {
      "mappingName": "QuoteEntitiesMapping",
      "contextNode": "SalesTransactionItem",
      "contextAttribute": "ConstraintEngineNodeStatus__c",
      "mappingType": "SOBJECT",
      "sObject": "QuoteLineItem",
      "sObjectField": "RLM_ConstraintEngineNodeStatus__c"
    }
  ],
  "contextMappingUpdates": {
    "contextMappings": [
      {
        "name": "QuoteEntitiesMapping",
        "isDefault": true
      }
    ]
  },
  "activate": true
}
```

### Mapping Rules

`mappingRules` are translated into Context Service update payloads. The utility:

- Applies SObject mappings first.
- Applies context-to-context mappings after SObject mappings.
- Uses `context-mappings/{contextMappingId}/context-node-mappings` for node mapping updates.

#### SObject Mapping Rule

```json
{
  "mappingName": "OrderEntitiesMapping",
  "contextNode": "SalesTransactionItem",
  "contextAttribute": "ConstraintEngineNodeStatus__c",
  "mappingType": "SOBJECT",
  "sObject": "OrderItem",
  "sObjectField": "RLM_ConstraintEngineNodeStatus__c"
}
```

#### Context-to-Context Mapping Rule

```json
{
  "mappingName": "AssetToSalesTransactionMapping",
  "contextNode": "SalesTransactionItem",
  "contextAttribute": "ConstraintEngineNodeStatus__c",
  "mappingType": "CONTEXT",
  "sourceContextNode": "AssetActionSource",
  "sourceContextAttribute": "AssetConstraintEngineNodeStatus__c"
}
```

When `mappingType` is `CONTEXT`, the utility:

1. Sets `mappedContextNodeId` on the node mapping to point to the source context node.
2. Adds `contextAttrContextHydrationDetails` with the source attribute and parent mapping IDs.
3. Sets `MappedContextDefinition` on the `ContextNodeMapping` sObject record to the context definition's developer name (e.g. `RLM_SalesTransactionContext`). This makes the UI show **"Context Definition"** as the Mapping Source. The Connect write that creates the node mapping cannot carry it, so the task sets it afterwards with the sObject REST API (`PATCH /sobjects/ContextNodeMapping/{id}`), in the same run. It looks at each node mapping's stored value, sets only an empty one, and leaves one that names another definition as it is, with a warning.

### Bindings the Definition Read Does Not Show

The Connect read of a definition leaves out a stored field binding when the running user has no access to the field. The task reads the stored bindings with SOQL as well. It leaves such a row out of its update, so the binding stays, and names it in a warning. If it cannot read the stored bindings, or they do not account for what the definition read shows, it fails before it writes to those mappings. It also refuses a row in a plan's own `contextMappingUpdates` for an attribute that is already bound when the row carries no binding of its own, because the write would clear it, and a node mapping, attribute mapping or attribute id that the definition read does not show in the same form, because it cannot tell what that is bound to. For a new node mapping it checks the attribute ids, and the `contextNodeId` if there is one, against the version that the read returned. It refuses a row whose attribute id is not the one that its attribute mapping id maps as well. New node mappings need a `contextMappings` entry apart from existing ones. These checks come before the first of a plan's `contextMappingUpdates` is written; its `mappingRules` are written earlier. A row with a different binding is written, and a warning names a stored binding that it replaces and the read did not show.

It refuses in the same way a second entry for one existing node mapping, an attribute that is sent twice for one node mapping, an attribute of another node, and `hydrationDetails` that is not an object of lists. Mapping rules are held to the same: all rules for one existing node mapping must name the same `sObject`. For a new one, the platform refuses such rules [Measured: 2026-12-28, 264, scratch]. A section or entry in the wrong shape, such as a node, attribute, tag or context mapping without its `name` or `nodeName`, is refused before the first write.

A context mapping can hold two node mappings for one node, one for each object, as `DocExtrctPersistenceMapping` of `ContractsExtractionContext__stdctx` does for `ContractCache` [Measured: 2026-12-28, 264, scratch]. A rule then goes to the one for its `sObject`. A traversal rule stays where its binding is stored already, on either of the two, and `verify` reports a mismatch when that is the one for the other object. A rule that names no object, as most `CONTEXT` rules, goes to the one where the attribute is bound as the rule asks (for a `CONTEXT` rule: from a context), or else to the one where it is mapped, or else to the first. `mutate_context.py --add-mapping` does not choose: it asks for the field as `Object.Field` there, unless one of the two has the field bound already.

A row in `contextMappingUpdates` for an attribute that is mapped already is refused when it leaves out its `contextAttributeMappingId`, because the platform may add a second row for the attribute. The id belongs to one org, so in a plan for more than one org write the binding as a rule in `mappingRules`: a rule finds the attribute's row itself, so the same plan can run again, and another plan can name the same attribute. Two plans may bind one attribute of one mapping only to the same source: otherwise the order of the applies can decide which source stays, and a run can end with success all the same. `tests/skills/context-service/test_context_plan_validator.py` holds the mapping rules of the plans in `datasets/context_plans/` to this, without `archive/`. Two plans must also name the same object for one node mapping: a rule for another object, or such an entry in `contextMappingUpdates`, is refused before it is written. (A traversal rule for an attribute that is bound to a field already is not: it is treated as on any other node mapping.) The platform accepts both kinds: a field rule can change the object of the node mapping, and after a traversal rule every later field rule for the node mapping is refused (`INVALID_DEFINITION`) [Measured: 2026-12-28, 264, scratch].

### Refused Requests

The task fails, with a non-zero exit, on the first request the platform refuses, and names the request and the platform's message. (If only the list of definitions is refused, it looks the definition up by name instead.) An answer with HTTP 200 whose body says that the request failed counts as refused. Earlier requests of the run stay applied, and the message lists them (see [Undoing a failed run](#undoing-a-failed-run)). If the run had deactivated the definition (`deactivate_before`), the message names it, because it may still be inactive, and gives the query that shows whether it is; that holds for any other failure and for Ctrl-C too. A run that succeeds with `deactivate_before` and without `activate` ends with a warning that the definition is inactive.

A plan can be applied again as long as it uses the sections that look for what already exists: `contextNodeDefinitions`, `contextMappings`, `contextAttributesByName`, `mappingRules` and `contextTagsByName`. Sending `isDefault: true` again for the mapping that is already the default is accepted too. An entry of `contextMappingUpdates` can hold node mappings and fields of the mapping itself, such as `description`, together; on an active definition such an entry is refused before any of these updates is sent, unless the run deactivates it first. An edit of the default mapping is sent with `isDefault: true` unless the entry sets `isDefault` itself. `contextNodes`, `contextTags` and node mappings without a `contextNodeMappingId` inside `contextMappingUpdates` are posted every time, and the platform refuses a node, a tag or a node mapping that is already there (`DUPLICATE_VALUE`). A second run of such a plan fails, so use those sections once, or use the others instead.

### The Check After the Writes

A rule on a field that does not exist in the org is refused on a definition made from nothing, but accepted on one that extends a standard definition [Measured: 2026-12-28, 264, scratch], and a name in the plan that does not resolve is skipped with a warning. So after the last write, and before it activates, the task reads the definition again and fails when something that the plan names is not there: a node (under the parent that the plan names), context mapping, attribute or tag, the mapping of a rule, any binding for a rule that names a field or a source attribute, the field itself when the definition read hides the binding, or the `MappedContextDefinition` of a `CONTEXT` rule. A field that exists but that the running user has no access to does not fail the run. Where an attribute has two rows, a different binding on one does not answer for the other. The message lists each one. This happens with or without `verify`, but not in a dry run. `apply_context_plan.py` does the same.

It does not cover:

- A binding to something other than the plan asks for. `verify` reports another object or field. It does not report another source of a `CONTEXT` rule, which an apply leaves as it is, or a traversal that reaches the same field name over another relationship. For a traversal in the place of another field binding, the task warns and `apply_context_plan.py` fails; in the place of a mapping from a context, the platform refuses it, and both fail [Measured: 2026-12-28, 264, scratch].
- The properties of an attribute that exists already, such as its data type; `isTransient` is set.
- The raw sections `contextNodes`, `contextTags` and `contextMappingUpdates`.
- The default mapping.
- `mappingRules` when `translate_plan` is false, and rules for the attribute `TransactionType` that are not `CONTEXT` rules, which the task skips on purpose.

### Known Limitations

- An edit of a mapping's own fields in `contextMappingUpdates`, such as `description`, is sent but not compared with what the org stored.
- A new node mapping in `contextMappingUpdates` without a `contextNodeId` is not refused before the first write.
- The `mappedContextNodeId` of a new node mapping is not checked.
- The `extend_context_*` tasks read `UNKNOWN_EXCEPTION` as an absent base, and `DUPLICATE_VALUE` as an existing definition, also when the answer holds other error codes.
- `diff_context.py` can report no differences between two orgs when a list of definitions has no `contextDefinitionId`, or when both orgs refuse to return a definition.
- `manage_context_filter.py --delete` takes any `isSuccess: false` answer to its read-back as proof that the filter is gone.
- An empty attribute row beside a row with an unrelated binding fails the check after the writes when neither has the binding asked for. After a repair, `verify` can still report the other row.
- A 15-character `contextMappingId` in a plan does not match the 18-character one of the read, so `isDefault: true` is not added to an edit of the default mapping.
- When the list of definitions holds two ids for one developer name, the first is used.
- For an existing node mapping in `contextMappingUpdates`, the `contextNodeId` and the `contextMappingId` beside its `contextNodeMappingId` are not checked against it.
- When the definition read returns no version, a new node mapping can be written before the run fails for that reason.
- On an active definition, if node mappings and a mapping edit are in separate entries of the same `contextMappingUpdates` list, the node mappings can be stored before the edit is refused, in either entry order.

### Undoing a Failed Run

Usually nothing has to be undone. Correct the cause and apply the plan again: that adds only what is missing, and writes the bindings of field rules once more with the same values. An apply does not move a node, and it does not replace the binding of an attribute with a traversal or with another source of a `CONTEXT` rule. So if you corrected one of these in the plan, delete the node or the attribute mapping first; otherwise the old state stays, and the task can end with success. The name for `delete_context.py --delete-artifact attr-mapping` has the form `Mapping/Node.Attribute`. Where two rows have that name, the script lists their ids; give the id instead. To go back instead, work from the list of writes in the message and from the plan, in this order. The scripts are in `skills/context-service/scripts/`; each previews without its confirm option.

| Listed write | How to undo it |
|--------------|----------------|
| `POST connect/context-definitions` | The run created the definition: `delete_context.py --delete-definition` takes it away with all that is in it |
| `POST` of nodes, attributes, tags or context mappings | `delete_context.py --delete-artifact` for each one that the plan names and that was not there before |
| `PATCH` or `POST` of `context-node-mappings`, `ContextAttributeMapping` or `ContextAttrHydrationDetail` | An attribute that was not mapped before: `delete_context.py --delete-artifact attr-mapping`, or `node-mapping` for a node that was not. A binding that was replaced: apply a rule with the old field, which only an export or a snapshot from before the run shows. If the old binding was a traversal, delete the attribute mapping first, because an apply does not put a traversal in the place of another binding |
| `PATCH sobjects/ContextNodeMapping` | It set `MappedContextDefinition`. On a node mapping that the run created, delete the node mapping. On an older one, apply `contextMappingUpdates` with the old `mappedContextDefinitionName`; no script here empties the value |
| `PATCH` of `ContextAttribute` or of the default mapping | `mutate_context.py --set-transient` or `--set-default-mapping` with the old value |

Then activate the definition if the run had deactivated it, and compare it with the state before the run (`diff_context.py`). Where a context mapping has two node mappings for one node, that script compares only the last one.

### Verification Mode

Set `verify` to log the key changes after updates:

- Mapping rule rows found (mapping, node, sObject, attribute, hydration detail presence), and those with no binding. A binding that is stored but not shown by the definition read is reported as bound, and named.
- Rows bound to something other than what the plan asks for.
- Node mappings of applied `CONTEXT` rules without `MappedContextDefinition`, or with another definition's.
- Attributes created by `contextAttributesByName`.
- Tags created by `contextTagsByName`, on an attribute or on a node.

### Examples

Run with the default CCI org:

```bash
cci task run manage_context_definition \
  -o plan_file datasets/context_plans/ConstraintEngineNodeStatus/manifest.json \
  -o developer_name RLM_SalesTransactionContext \
  -o translate_plan true \
  -o activate true \
  -o deactivate_before false \
  -o verify true
```

Validate only:

```bash
cci task run manage_context_definition \
  -o plan_file datasets/context_plans/ConstraintEngineNodeStatus/manifest.json \
  -o developer_name RLM_SalesTransactionContext \
  -o validate_only true
```

### Archive

Legacy plans are archived under `datasets/context_plans/archive` and are not referenced by flows.

### Notes

- The task skips updates for `TransactionType` because those mappings are inherited.
- Tag names for custom artifacts must end with `__c` in extended definitions.
- For `CONTEXT`-type mapping rules, the task sets `MappedContextDefinition` on the `ContextNodeMapping` sObject directly (via the REST API) because the Connect write cannot carry it. A node mapping that an earlier version of the task left without it is repaired by running the same plan again (for the shipped plan: `cci task run apply_context_constraint_engine_node_status --org <cci_alias>`). A run that finds nothing empty writes none.
