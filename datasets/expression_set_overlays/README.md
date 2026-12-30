# Expression set overlays

Declarative JSON patches that add, remove, update or reorder steps and variables
in an existing **expression set** (pricing procedure) version, without rewriting
the whole definition. The overlay is merged into a live GET of the version and
sent back as one Connect full-graph PATCH. The build applies `approval_flags.json`
another way: merged into the metadata package that activates the procedure (below).

Not to be confused with `datasets/procedure_plan_overlays/`, which patches
procedure plans (a different object, applied by `apply_procedure_plan_overlay`).

## Overlays

| File | Target | What it adds | Runs |
|------|--------|--------------|------|
| `approval_flags.json` | `RLM_DefaultPricingProcedure_V1` | Per-line discount approval flags: resets every line to level 0 and a blank indicator, then sets level 1 Manager (15% to under 25%), 2 Director (25% to under 35%) or 3 VP (35% to under 100%) from `ItemDiscountPercentage`. Writes `RLM_Approval_Level_Calc__c` and `RLM_Approval__c` on QuoteLineItem, or on OrderItem when an Order is priced. 12 steps, 8 constants. | **In the build.** `activate_and_deploy_expression_sets` (`prepare_rlm_org` step 19) deploys the procedure with it, when the `approvals` flag is on. For an org already built: `apply_approval_flags_overlay`, in the `prepare_approvals_pricing` flow. |
| `discount_distribution.json` | `RLM_DefaultPricingProcedure_V1` | Header-discount block: amount-based and percentage-based header discount and header price override `ListGroup`s, then the `DiscountDistributionService` element that spreads the header discount to lines. 10 steps, 4 `Constant_DDS_*` constants. | **Manual only.** Worked example; its steps already ship in the `force-app` procedure. |
| `promotion_execution.json` | `RLM_DefaultPricingProcedure` | The Promotion Execution step in its list group, after a filter that leaves out contracted lines and lines priced at the last transaction price. 3 steps. Needs the promotions rule library `RLM_SalesTransactionPromotions` on the org. | **On demand, never in a build.** `add_promotion_execution_step`, in the `prepare_promotions_default` flow, applies it after its checks, and `remove_promotion_execution_step` takes the same three steps out. Do not add the step to the shipped procedure. |
| `map_line_item.json` | `RLM_DefaultPricingProcedure_V1` | The `MapLineItemtoDetailItem` step for Advanced Detail Line Pricing. 1 step. | **Manual only.** Worked example; the step already ships in the `force-app` procedure. |

Against the shipped procedure, a manual-only overlay just replays steps that
already exist (see *Existing steps* below). Its use is as a template for new
overlays, or on a clone that lacks those steps.

### When `approval_flags.json` runs

The context must carry the target fields before the steps that write them. In the
build (`prepare_rlm_org` steps 18, 19 and 21):

1. `apply_context_approvals` maps the approval fields into
   `RLM_SalesTransactionContext` (`datasets/context_plans/Approvals`). The
   fields themselves ship in `unpackaged/post_approvals`.
2. `activate_and_deploy_expression_sets` merges this overlay into the
   `RLM_DefaultPricingProcedure` it deploys, and activates it once. It supports
   `addSteps` and `addVariables` only, and refuses an overlay whose steps are
   already in the source file. It then compares the stored steps and variables
   with the package. Its `apply_overlay` option follows the `approvals` flag.
3. `prepare_procedureplans` runs afterwards.

On an org already built without the steps, turn the `approvals` flag on, run
`prepare_approvals` (the fields), then `cci flow run prepare_approvals_pricing`, which
adds them: the context plan, then `apply_approval_flags_overlay`, which deactivates
the procedure, applies this overlay through Connect and reactivates it. A rerun
ends with the same steps and variables.

The pricing engine writes both stored approval outputs on quote lines and order
products in system context, so repricing users need only read access.
`RLM_Approvals` and the partner community permission set grant them read-only:
a user who could edit the level could lower it before submitting and bypass
discount approval. Verified live on a fresh ent-sb0 build: a sales rep with
read-only access repriced the outputs up and down, and a direct API edit was
rejected.

The level is a snapshot of the last reprice, so a line edited afterwards (a
`Discount` changed through the API, say) keeps a stale level until the quote is
repriced. There is deliberately no staleness guard: it flagged every freshly
repriced quote as stale (the engine writes lines about a second after it stamps
`Quote.LastPricedDate`) and forced the VP level.

## Applying an overlay

```bash
cci task run apply_expression_set_overlay --org <cci_alias> \
    -o overlay_file datasets/expression_set_overlays/<file>.json
cci task run apply_expression_set_overlay --org <cci_alias> \
    -o overlay_file datasets/expression_set_overlays/<file>.json -o dry_run true
```

The standalone toolkit does the same without CCI:
`python3 skills/expression-sets/scripts/apply_expression_set_overlay.py --target-org <sf_alias> --overlay <file>`.

Normal CCI logs summarize automatically handled HTML-encoding and server-field
validation warnings once before PATCH. Step/variable transformation messages are
at DEBUG; actionable warnings and validation errors remain visible.
HTML-encoding warnings remain warnings when normalization is off.

The CCI task:

1. validates the overlay and the merged graph locally, **before** touching the org;
2. deactivates the version (and any referencing procedure plan versions, when
   `cascade_deactivate_procedure_plan` is true);
3. GETs the live definition, merges the overlay, PATCHes it, and verifies the
   stored graph against what was sent (`verify`);
4. restores the readable step labels (see *Step labels*) while deactivated;
5. reactivates the version (`activate_after_apply`, default true).

A failed PATCH leaves the version **deactivated** rather than reactivating a
possibly half-applied definition.

## Structure

```json
{
  "expressionSetApiName": "RLM_DefaultPricingProcedure",
  "versionApiName": "RLM_DefaultPricingProcedure_V1",
  "description": "What the overlay does and why.",
  "addVariables": [ { "name": "MyConstant", "type": "Constant", "dataType": "Text", "value": "..." } ],
  "addSteps": [
    { "name": "MyGroup", "label": "My Group", "stepType": "ListGroup",
      "placement": { "afterStep": "ExistingStepName" } },
    { "name": "MyFilter", "label": "My Filter", "stepType": "AdvancedListFilter",
      "parentStep": "MyGroup", "sequenceNumber": 1,
      "advancedCondition": {
        "conditionLogic": "1",
        "criteria": [ { "sequenceNumber": 1, "sourceFieldName": "ItemDiscountPercentage", "operator": "IsNotNull" } ]
      } },
    { "name": "MyAssignment", "label": "My Assignment", "stepType": "BusinessKnowledgeModel",
      "actionType": "AssignmentElement", "parentStep": "MyGroup", "sequenceNumber": 2,
      "customElement": { "parameters": [
        { "name": "sectionCount", "type": "Literal", "value": "1", "input": true, "output": false },
        { "name": "sectionJsonString1", "type": "Literal", "input": true, "output": false,
          "value": "{\"whereConditions\":[]}" },
        { "name": "sectionJsonString2", "type": "Literal", "input": true, "output": false,
          "value": "{\"whereConditions\":[{\"field\":{\"dataType\":\"Text\",\"name\":\"section-0-input1\",\"value\":\"MyConstant\",\"allowCompatibleDataTypes\":true},\"value\":{\"dataType\":\"Text\",\"name\":\"section-0-output\",\"value\":\"HeaderDiscountType\",\"allowCompatibleDataTypes\":true}}]}" },
        { "name": "section-0-input1", "type": "Parameter", "value": "MyConstant", "input": true, "output": false },
        { "name": "section-0-output", "type": "Parameter", "value": "HeaderDiscountType", "input": false, "output": true }
      ] } }
  ],
  "externalDependencies": {
    "customFields": ["Object.Field__c (why it is needed)"],
    "note": "What the target org must already have, and where it comes from."
  }
}
```

An org accepts this example as it stands once `ExistingStepName` names a top-level step of
the target. In a procedure with a Discount Distribution Service step, name one that stands before
that step: only aggregate and rounding steps may follow it. Two rules it shows: a list group needs one list filter as its first step and at least
one step after it, and an assignment writes to a context tag (here `HeaderDiscountType`).

| Key | Purpose |
|-----|---------|
| `expressionSetApiName`, `versionApiName` | The set and version to patch. Override with the `expression_set_api_name` / `version_api_name` task options. |
| `addSteps` | New steps. A **top-level** step needs `placement` (`afterStep`, `beforeStep` or `sequenceNumber`) and no `sequenceNumber`. A **child** step carries `parentStep` and its own `sequenceNumber` (numbered per parent, from 1) and no `placement`. List a parent before its children. Anchors name steps by their spaceless `name`, not their label. |
| `label` (on an `addSteps` or `updateSteps` entry) | Readable name shown in the UI. Overlay-only: stripped before the Connect PATCH and written through the Tooling API afterwards. A top-level `labels` map (`{name: label}`) works too; the per-step value wins. |
| `removeSteps`, `updateSteps`, `reorderSteps`, `removeVariables` | Remove, edit, or move existing steps and variables. |
| `addVariables` | **Input** version variables the new steps consume (constants). Never the output of a step, new or already there: the platform creates that, and declaring it again fails with `A context variable with the name ... already exists`. |
| `externalDependencies` | Documentation of what the overlay does **not** create: custom fields, custom context nodes and fields the target must already have. Ignored by the apply; the validator uses it to silence its custom-reference warning. |

### Step labels

A step has a spaceless `name` (its API identifier and the `parentStep` key) and a
readable `label`. Connect has no `label` field, so every full-graph Connect PATCH
resets the labels on every version of the set to their names, not only the version
the overlay edits. Both the CCI task and the toolkit snapshot every version's labels
before the PATCH and restore them afterwards; the overlay's own labels go only to the
version it edits. CCI restores them
before reactivation; the standalone toolkit uses a second deactivate → Tooling
API PATCH → reactivate cycle. A new step gets the `label`
the overlay gives it; without one it shows its `name`. Turn restoring off with
`-o preserve_labels false` (CCI) or `--no-preserve-labels` (toolkit).

In CCI, a label read/write failure is logged as a warning and does not fail the
apply. Deactivation, reactivation, and procedure-plan restoration failures fail
the task.
To recover this overlay's labels, combine the base metadata labels with its
new step labels (which are absent from the base XML):

```bash
python -c 'import json; p=json.load(open("datasets/expression_set_overlays/approval_flags.json")); print(json.dumps({s["name"]:s["label"] for s in p["addSteps"] if s.get("label")}, ensure_ascii=False))' > /tmp/approval-step-labels.json
python3 skills/expression-sets/scripts/relabel_expression_set.py --target-org <sf_alias> --expression-set RLM_DefaultPricingProcedure --from-metadata force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml --labels-file /tmp/approval-step-labels.json --confirm
```

### Existing steps

Adding a step whose `name` already exists replays it: the apply accepts it only
if the stored step already matches, and otherwise fails **before** deactivating
anything. Use `updateSteps` to change an existing step, or `reorderSteps` to
move one. Details: [existing-step and verification rules](../../skills/expression-sets/references/toolkit-scripts.md#existing-steps-and-verification).

## Authoring a new overlay

Capture, don't hand-write: export the step from an org that already has it,
which also classifies its dependencies into `addVariables` and
`externalDependencies`:

```bash
python3 skills/expression-sets/scripts/export_expression_set_overlay.py --target-org <sf_alias> \
    --developer-name RLM_DefaultPricingProcedure --step "<step name>" \
    --after "<anchor step name>" --with-labels --out datasets/expression_set_overlays/<file>.json
```

Then validate it offline, and apply it to a disposable clone before a shipped
procedure:

```bash
python tests/test_expression_set_schema.py
```

That suite validates every `*.json` in this directory. Give a new overlay
a dedicated task in `cumulusci.yml` (copy `apply_approval_flags_overlay`), run it
after `activate_and_deploy_expression_sets` and before `prepare_procedureplans`, and
add it to the table above. `activate_and_deploy_expression_sets` takes one
`overlay_file`, which the approval flags use.

## Related

- Authoring rules (placement, dependency scopes, resets):
  `skills/expression-sets/references/authoring-and-overlays.md`; pricing element ordering
  constraints: `skills/pricing-procedures/references/procedure-anatomy-and-ordering.md`
- Skill entry point: `skills/expression-sets/SKILL.md`
- Toolkit guide: `skills/expression-sets/references/toolkit-scripts.md`
- Connect API reference: `docs/references/expression-set-connect-api-reference.md`
