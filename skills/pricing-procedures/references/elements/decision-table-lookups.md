# Decision table and matrix lookups (`GetOutputsFromDecisionTable`, `GetOutputsFromDecisionMatrix`)

> Release 264 / API v68.0. Sources: `meta_expressionsetdefinition.htm` (actionType enum,
> `ExpressionSetDecisionTable`), `connect-requests-expression-set-version` (JSON
> example); `ind.pricing_configure_decision_tables.htm`. Shipped XML: none (no shipped
> procedure uses these actionTypes). Lookup parameter convention read in the platform's List Price parameter code [Platform behaviour, traced].

Generic lookup steps: read a decision table or decision matrix and return its output
columns into procedure variables. Not pricing-specific; no price waterfall entry.

## When to use it

- Use when you need a plain lookup (tax code, region, tier label, rate) that no dedicated element covers. [inferred]
- To read a value (here a discount rate) from a decision table over custom fields without changing the price,
  the shipped PRM distributor procedure uses a Price Adjustment Matrix with a zero adjustment instead of this
  step: see
  [price-adjustment-matrix.md](./price-adjustment-matrix.md#lookup-without-a-price-change)
  [Repo: `unpackaged/post_prm_pricing/expressionSetDefinition/RLM_PRM_DISTI_Pricing_Procedure.expressionSetDefinition-meta.xml`]
  [Repo: `datasets/sfdmu/qb/en-US/qb-prm-pricing/ChannelProgramMember.csv`].
- Per line or per header depends on the context node of the tags an element reads and writes, not on
  placement [Repo: `skills/pricing-procedures/references/procedure-anatomy-and-ordering.md`]. This step runs in
  the generic rules engine, outside the pricing module [Platform behaviour, traced] (see the lookup-step note below); whether the
  context-node rule holds for it is
  [Open: Simulate one line first to confirm the step's output variables populate at all; then place a 3-line
  quote whose input values differ, each matching a different table row, with the step inside a list group and
  then at top level, and check each line's `<LookupName>__<Column>` value in the Simulate output (or the line
  tag it is assigned to); control: the zero-adjustment matrix on the same quote].
- Do not use for base price: use [List Price](./list-price.md) (waterfall, currency, contract handling).
- Do not use for matrix-driven price adjustment: use the Price Adjustment Matrix element. [Help: ind.pricing_add_the_price_adjustment_matrix_element.htm]
- `DecisionTable` = Salesforce decision table (refreshable object); `DecisionMatrix` = Business Rules Engine decision matrix. Both enumerated as actionTypes and as variable `dataType`/`lookupType`. [Dev guide]

## Configuration

Unlike pricing elements, these steps use the step-level `lookupTable` object, not
`customElement` parameters. [Dev guide]

| Field | Where | Type | Required | Notes |
|---|---|---|---|---|
| Lookup name | `lookupTable.lookupTableName` | string | Yes | Table or matrix name (example `DM_for_test`) [Dev guide] |
| Lookup type | `lookupTable.type` | `DecisionMatrix` or `DecisionTable` | Yes | [Dev guide] |
| Input columns | procedure `variables[]` with `input=true`, `lookupName`, `lookupType` | Variable | Yes | Variable name is the column name (example `City`) |
| Output columns | `variables[]` with `output=true`, same `lookupName`/`lookupType` | Variable | Yes | Named `<LookupName>__<Column>` (example `DM_for_test__State`) [Dev guide] |

The step is `stepType: BusinessKnowledgeModel`, `actionType: GetOutputsFromDecisionMatrix`
or `GetOutputsFromDecisionTable`. Step `name` equalled the lookup name in the dev guide
example. Parameter shape beyond this is not shipped here. Note the repo skill mentions
a `DecisionTable` parameter on `GetOutputsFromDecisionTable`; the dev guide example
shows `lookupTable`. The platform has no pricing-specific parameter form for these actionTypes, so use the dev-guide `lookupTable` shape.

## How pricing elements parameterize a lookup [Platform behaviour, traced]

Dedicated pricing elements (List Price, Price Adjustment Matrix, tiers, attribute-based) are the supported way to look up a table in a pricing procedure. They use `customElement` literals `LookUpName`, `LookUpApiName`, `LookUpId`. The table's **input columns** become the step's formal input parameters and its **output columns** the formal outputs, each bound to a procedure variable. The same convention covers tables and matrices [inferred]. If `LookUpApiName` is set and the id does not load, the platform resolves the id from the name.

Both `GetOutputsFromDecisionTable` and `GetOutputsFromDecisionMatrix` are allowed actions for the `DefaultPricing` process type, and the Builder lists them among its default business-knowledge-model steps [Platform behaviour, traced]. They also appear in the `PricingDiscovery` allowed-action list [Platform behaviour, traced], but discovery save validation accepts only six actionTypes and these are not among them (see [discovery procedures](../discovery-procedures.md)), so treat a lookup step in a discovery procedure as likely rejected until a live save shows otherwise. They run in the generic rules engine: the pricing module has no parameter-definition or runtime class for them [Platform behaviour, traced], so pricing line semantics (per-line looping, waterfall, line errors) are not theirs [inferred]. The enum has no `DecisionTableLookup` value [Dev guide]; do not use that name. Use a dedicated element when one fits. Use these steps only for a plain lookup no element covers, and Simulate to confirm the output variables populate before relying on them.

### Lookup errors [Platform behaviour, traced]

| Error | Cause |
|---|---|
| `DUPLICATE_VALUE_FOUND_IN_LOOKUP` ("Duplicate entries found while looking up {0}") | Several rows matched where one is expected (for example List Price without output resolution) |
| `UNEXPECTED_ERROR_DURING_LOOKUP` ("Unexpected error occurred while looking up {0}") | Any other failure during the lookup (where it fires was not traced) |
| `Exception in pricing element. Lookup API name: <name>, but LookUpId is null.` | `LookUpApiName` set, `LookUpId` does not load, and the name resolves to no table or matrix |
| No rows | Not an error for List Price: prior values are kept [Help]; other elements [inferred] |

The step shape above (Configuration) comes from the dev guide; how the generic step binds to line-level
context in a pricing run is the open check under When to use it.

## Placement and ordering

- After Pricing Setting; before any element that reads its output variables.
- Top-level or inside a ListGroup like other BKM steps [inferred]; see the open check under When to use it.
- No pricing-specific ordering rules documented. See [procedure anatomy and ordering](../procedure-anatomy-and-ordering.md).

## Rules and limits

- The table or matrix must exist and be Active/refreshed; stale tables return stale or no rows. Authoring, refresh and freshness: [decision-tables](../../../decision-tables/SKILL.md).
- Inputs map by column name; mismatched variable names return no match. [inferred]
- The validator treats both actionTypes as known values (`skills/expression-sets/scripts/expression_sets/_schema.py`). [Repo]
- Dedicated pricing elements (List Price, Price Adjustment Matrix) additionally require recipe table mappings; see [pricing-wiring](../../../pricing-wiring/SKILL.md). Whether generic lookups need one is unconfirmed.

## Metadata shape

Connect JSON (from the dev guide example; trimmed):

```json
{
  "name": "DM_for_test",
  "stepType": "BusinessKnowledgeModel",
  "actionType": "GetOutputsFromDecisionMatrix",
  "lookupTable": { "lookupTableName": "DM_for_test", "type": "DecisionMatrix" },
  "resultIncluded": true,
  "sequenceNumber": 2
}
```

Plus entries in the version's `variables` array:

```json
[
  { "name": "City", "dataType": "Text", "input": true, "output": false,
    "lookupName": "DM_for_test", "lookupType": "DecisionMatrix", "type": "Variable" },
  { "name": "DM_for_test__State", "dataType": "Text", "input": false, "output": true,
    "lookupName": "DM_for_test", "lookupType": "DecisionMatrix", "type": "Variable" }
]
```

Metadata API equivalent: `<decisionTable>` child of `<steps>` ("Represents a decision
matrix or decision table step"), type `ExpressionSetDecisionTable`: `decisionTableName`
(required), `type` (required, decision table or decision matrix) and `mappings` (an
`ExpressionSetElementParameter` array, API 59.0+). [Dev guide]

## Writing decision matrix rows

A `DecisionMatrix` lookup reads a `CalculationMatrixVersion`, whose rows are `CalculationMatrixRow` records
with JSON `InputData` and `OutputData`. Rows can be written only while the version is disabled [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]:

- Inserting a row into an enabled version fails with `INVALID_INPUT, Row cannot be created/updated/deleted
  when the associated decision matrix version is enabled.`
- Enabling a version with no rows fails with `Can't enable a Decision Matrix version with no rows.`
- Insert the rows (Apex DML works), then set `IsEnabled = true`. Disabling the version reopens it for row
  changes. Disabling a version a procedure is using takes the lookup out of service until it is enabled
  again [inferred; whether a referenced version can be disabled was not tested].
- Wait for: none; the row inserts and the enable are synchronous DML, so read back right after the last
  write. Read back, as the collections skill does:
  `SELECT Id, IsEnabled, Rank FROM CalculationMatrixVersion WHERE CalculationMatrixId IN (SELECT Id FROM CalculationMatrix WHERE UniqueName = '<matrix>')`
  must show the intended version enabled at the intended Rank, and
  `SELECT Name, InputData, OutputData FROM CalculationMatrixRow WHERE CalculationMatrixVersionId = '<id>'`
  must return the rows you intended, compared value by value
  ([collections](../../../collections/SKILL.md) → **Org read-back**).

## Shipped in this repo (snapshot)

None. Pricing lookups ship as `ListPrice`, `PriceAdjustmentMatrix`, `AttributeDiscount`
and similar. Discover with
`python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> --developer-name <name> --params`

## Verify

- Simulate with known input values; confirm the `<LookupName>__<Column>` output variables are populated in the JSON output.
- Query the table's source or check decision table Fresh status.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Output variables null | No matching row, stale table, or input variable unset | Refresh table; check inputs |
| Step rejected on save | Wrong `lookupTable.type`, or lookup name not found | Match name and type |
| Works in one org only | Org-specific lookup record | Reference by name, not id |

## Plan cache after a deploy

After deploying a procedure: deactivate the plan version, run `deactivate_expression_sets` (the expression-set version gate), deploy
with `activate_and_deploy_expression_sets` (it substitutes the `__LOOKUPID_*__` placeholders and flips the Draft versions to Active;
`deploy_expression_sets` keeps them Draft, which leaves the procedure inactive; both cover `force-app` only, so deploy and activate a
feature-bundle procedure with that bundle's own task; with the `approvals` flag on it also adds the approval steps, so run
`apply_context_approvals` first or pass `-o apply_overlay false`), then reactivate the plan version
[Repo: skills/pricing-wiring/SKILL.md] [Repo: cumulusci.yml]; then refresh the decision tables. Whether a plan cache also
exists is the Open in the recipe below. The full recipe is in
[`../operations-and-troubleshooting.md`](../operations-and-troubleshooting.md#after-a-deploy-cycle-the-plan-version-then-refresh-the-tables).
Wiring order: [`../../../pricing-wiring/SKILL.md`](../../../pricing-wiring/SKILL.md).

## Open questions

- How a Builder save fills `<decisionTable>` `mappings` (the dev guide lists the fields only) needs a live sample.
- Whether these steps appear in the price waterfall, and whether they need recipe mappings, is unverified (the pricing runtime handling of these actionTypes was not found in the platform).
