# Price Propagation (`PricingPropagation`)

> Release 264 / API v68.0. Sources: `ind.pricing_price_propagation.htm`,
> `ind.pricing_configure_the_price_propagation_element.htm`,
> `ind.pricing_price_propagation_limits.htm`, `ind.pricing_configure_pricing_procedure.htm`; shipped XML: none (the
> `IsPropagationEnabled=false` flag ships on `PricingSettings` steps); platform
> behaviour traced (including the metadata shape).

Computes hierarchical values in a nested transaction (group > subgroup > line):
horizontal formulas run in a strict sequence on one node, and ascending
propagation rolls child values up to parents through a table configured in the
Pricing Setting element.

## When to use it

- Multilevel group-to-group or group-to-item hierarchies (Help example: Building > Floor > Room > Panel line items) with sequential formulas and child-to-parent rollups. [Help: ind.pricing_price_propagation]
- Do not use as a substitute for [Formula](./formula-based-pricing.md) or [Aggregate Price](./aggregate-price.md): it is designed for specific rollup logic. [Help: ind.pricing_price_propagation_limits]
- Contrast with Aggregate Roll Up: Roll Up adds child line prices to one parent line via a parent reference tag, one SUM-type function per section; Propagation uses a node/join/merged-attribute table, ordered horizontal formulas, and works across group levels. [inferred] Help states that propagation supports group-to-group and group-to-item relationships. [Help: ind.pricing_price_propagation]

## Configuration

Most configuration lives in the Pricing Setting element, not the Propagation step.

| Builder field | Parameter / storage | Type | Required | Notes |
|---|---|---|---|---|
| Pricing Setting > Enable Propagation | `IsPropagationEnabled` on the `PricingSettings` step | Literal `true`/`false` | yes | Ships `false` (see Shipped). |
| Configure Propagation Rules (table) | Literal parameters on the `PricingSettings` step (JSON string values; see Metadata shape) | JSON | yes when enabled | Save the table before saving the procedure, or save can fail with `LookUpName isn't a valid variable name`. [Help: ind.pricing_configure_the_price_propagation_element] |
| Add Nodes | table | | | Data sources and attributes, e.g. `SalesTransactionItem`, `SalesTransactionGroup`. [Help: ind.pricing_configure_the_price_propagation_element] |
| Join Nodes | table | | | Mapping Type Parent-Child; Parent Key (e.g. `GroupSource`); Child Key (e.g. `SalesTransactionItemGroup`); Node Identifier. [Help: ind.pricing_configure_the_price_propagation_element] |
| Merge Attributes | table | | | Merged attribute name, merged condition (e.g. Not Null), attributes 1 and 2. [Help: ind.pricing_configure_the_price_propagation_element] |
| Edit Attributes: horizontal formula | table | | | Column, formula, Sequence. Sequence required, not negative, unique; not auto-adjusted. [Help: ind.pricing_configure_the_price_propagation_element] |
| Use Zero for Null Values | table | | | On: null inputs treated as 0. Off: any formula with a null argument is skipped. [Help: ind.pricing_configure_the_price_propagation_element] |
| Ascending propagation | table | | | Merged attribute, aggregation `Sum`, child field (e.g. `Sum(!Child.ItemTotalCost)`), up to 3 conditions (e.g. `SellingModelType = 'One Time'`), all must match; non-matching or null items are excluded. [Help: ind.pricing_configure_the_price_propagation_element] |
| Table template | Builder | | no | Help offers template "Map sales SalesTransactionItem to SalesTransactionGroup" (predefined Sales Transaction Context) instead of a new table. [Help: ind.pricing_configure_the_price_propagation_element] |
| Price Propagation element | `actionType=PricingPropagation` | | | The propagation table is in the Pricing Setting step; the step itself carries only three fixed Literals (see Metadata shape). [inferred] |

## Placement and ordering

- Build order: Pricing Setting (tick Enable Propagation, map common variables), configure and save the table, add the Propagation element, save and activate. Permission: Salesforce Pricing Design Time User. [Help: ind.pricing_configure_the_price_propagation_element]
- Prerequisite: a context definition with the nested group hierarchy (e.g. Sales Transaction Context) and the mappings that link the procedure to it. [Help: ind.pricing_configure_the_price_propagation_element] See `../../../context-service/SKILL.md`.
- Top-level only; not supported inside a ListGroup. [Help: ind.pricing_price_propagation_limits]
- Price Propagation can't use local list variables. [Help: ind.pricing_configure_pricing_procedure]
- Help does not state an absolute position. Both start-of-procedure and end-of-procedure placements occur in the platform's own test procedures [Platform behaviour, traced]; in a procedure that has a Discount Distribution Service step the end placement is rejected (see Measured below). Cross-element rules and the save-time errors: [../procedure-anatomy-and-ordering.md](../procedure-anatomy-and-ordering.md#save-time-procedure-rules-the-platform-enforces).
- With delta pricing enabled, copy `NetUnitPrice` into a separate tag before the element and use that tag in the table and formulas. [Help: ind.pricing_price_propagation_limits]

## Rules and limits

| Rule | Source |
|---|---|
| One Price Propagation element per procedure. Save error: `Only one Pricing Propagation element is allowed in the pricing procedure. The presence of any other Pricing Propagation element is not Allowed.` | [Platform behaviour, traced] |
| Not allowed inside a List Group (List Container). Save error: `Pricing Propagation element is not allowed in List Container element in the pricing procedure.` | [Platform behaviour, traced] |
| Must stay in sync with Pricing Setting > Enable Propagation, in both directions. Enabled with no element: `You must add Pricing Propagation element when propagation is enabled in the Pricing Settings element.` Element present, not enabled: `You must select Enable Propagation in the Pricing Settings element when the Pricing Propagation element is added.` | [Platform behaviour, traced] |
| Help names Derived Pricing, Map Line Item and Promotions elements as incompatible in the same procedure. | [Help: ind.pricing_price_propagation_limits] |
| Map Line Item is `BreakdownLineMapping`, which the repo default ships [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml]. The save check covers `PromotionExecution`, not `GPMPromotionExecution`; `AdvancedPromotionExecution` only for the Communications subtype. Save error: `Pricing Propagation element is not allowed with incompatible elements in the pricing procedure.` | [Platform behaviour, traced] |
| A procedure containing Price Propagation runs sequentially: the platform marks the element not eligible for parallel execution, and one ineligible element makes the whole procedure sequential (see [../../../pricing-debug/references/runtime-and-observability.md](../../../pricing-debug/references/runtime-and-observability.md)). | [Platform behaviour, traced] |
| Do not use in amend, renew or cancel pricing procedures (inaccurate pricing). | [Help: ind.pricing_price_propagation_limits] |
| Existing procedure must not already contain propagation, derived price or promotion elements before enabling. | [Help: ind.pricing_configure_the_price_propagation_element] |
| Deselecting Enable Propagation keeps the configuration in the Pricing Setting step; to reset, remove and re-add the Pricing Setting element. | [Help: ind.pricing_price_propagation_limits] |
| `PricingPropagation` is available from API v65.0 (Release 258). | [Dev guide: meta_expressionsetdefinition] |

## Metadata shape

Shape source: a Tooling-API representation of a procedure with one `PricingSettings` step and one `PricingPropagation` step (264). [Platform behaviour, traced]

- The `PricingPropagation` step is `stepType` `BusinessKnowledgeModel` with a `customElement` of three Literal parameters: `sectionCount=0`, `selectedFunction=Get`, `IsRealTime=false`. It carries nothing else. [Platform behaviour, traced]
- The propagation table is not on that step. It sits in the `PricingSettings` step's `customElement` as extra Literal parameters, whose values are JSON strings (XML-escape them in metadata). [Platform behaviour, traced]

| Parameter on the `PricingSettings` step | Value |
|---|---|
| `IsPropagationEnabled` | Literal `true` |
| `nodes` | JSON array of `{name, dataPath, waterfallIdentifier}`, e.g. `SalesTransactionItem` (`SalesTransaction/SalesTransactionItem`, identifier `LineItem`) and `SalesTransactionGroup` (identifier `GroupSource`) |
| `columnNames`, `tags` | JSON arrays of the table's column names (`$Tag`) and the tag names |
| `join` | JSON object: `{type: parentChildRelationship, parentAttributeName, parentNodeName, childNodes: [{childAttributeName, childNodeName}, ...]}` |
| one parameter per column, named `$<Tag>` | JSON object `{name, dataType, dataPath, fieldType (INPUT or INPUTOUTPUT), parentNode, horizontalFormula, verticalBTFormula, verticalTBFormula}`; each formula field is an array of `{formulaExpression, tagsUsedInFormula}` objects |
| merged column | `{name, dataType, mergedFields: [<item tag>, <group tag>], merged: true, mergeCondition: not_null, verticalBTFormula: [{formulaExpression: "Sum ( ! Child )"}]}`; a top-to-bottom column uses `verticalTBFormula: [{formulaExpression: "Copy ( ! Parent )"}]` |

The test procedure's table rolls item net totals up to the group (merged `NetPrice`, `TotalPrice`), copies group margin down to items (merged `Margin`), and recomputes item and group totals with horizontal formulas. [Platform behaviour, traced]

The traced test procedure names the steps `PricingSetting` and `PricingPropagation`, with Pricing Setting first. [Platform behaviour, traced]

```xml
<steps>
  <actionType>PricingPropagation</actionType>
  <customElement><!-- three Literal parameters: sectionCount, selectedFunction, IsRealTime --></customElement>
  <name>__STEP_NAME__</name>
  <stepType>BusinessKnowledgeModel</stepType>
</steps>
```

## Shipped in this repo (snapshot)

No `PricingPropagation` step in any procedure under `force-app`, `post_procedureplans` or `post_prm_pricing`. `IsPropagationEnabled=false` (seq 1 Pricing Settings step, Literal) ships in `RLM_DefaultPricingProcedure` and `RLM_ProductDiscoveryPricingProcedure` [Repo: force-app/main/default/expressionSetDefinition], `RLM_Revenue_Management_Recalc_Procedure` and `RLM_Price_Distribution_Procedure` [Repo: unpackaged/post_procedureplans/expressionSetDefinition], and `RLM_PRM_DISTI_Pricing_Procedure` [Repo: unpackaged/post_prm_pricing/expressionSetDefinition]. The Pricing Setting step is named `Mapcontexttagstocommonpricingvariables` in `RLM_DefaultPricingProcedure`, `RLM_PRM_DISTI_Pricing_Procedure` and `RLM_Revenue_Management_Recalc_Procedure`, and `PricingSetting` in `RLM_Price_Distribution_Procedure` and `RLM_ProductDiscoveryPricingProcedure`. No other procedure carries it. Snapshot only. Discover live:
`python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> --developer-name <name> --params`

## Verify

1. Simulate in Builder; propagation results are inspected in line-item logs and the JSON output (the logs component has a propagation-specific view). [Platform behaviour, traced]
2. Check a parent group total equals the sum of its qualifying children; check the sequence by confirming a later formula sees an earlier one's result.

## Troubleshooting

| Symptom / error | Cause | Fix |
|---|---|---|
| `LookUpName isn't a valid variable name` on save | Propagation enabled but table not configured | Configure and save the table first [Help: ind.pricing_configure_the_price_propagation_element] |
| Formula skipped | Null argument and Use Zero for Null off | Enable it or populate input [Help: ind.pricing_configure_the_price_propagation_element] |
| Wrong formula order | Duplicate/empty/stale sequence numbers | Renumber all formulas manually [Help: ind.pricing_configure_the_price_propagation_element] |
| Incorrect amend/renew totals | Unsupported transaction types | Use another procedure for those [Help: ind.pricing_price_propagation_limits] |
| Net unit price wrong under delta pricing | Propagation reads the delta value | Copy to a separate tag first [Help: ind.pricing_price_propagation_limits] |
| `MISSING_UNIQUE_IDENTIFIER_ERROR`, `UNIQUE_IDENTIFIER_NULL_ERROR` | A propagation node has no unique-identifier attribute, or its value is null | Tag a non-null unique id on each propagation node [Platform behaviour, traced] |
| `DUPLICATE_PROPAGATION_ITEMS_ERROR` | Two items on a node share a unique id | Make ids unique per node [Platform behaviour, traced] |
| Save error `Pricing Propagation element is not allowed with incompatible elements...` | Derived Price, Promotion Execution or Map Line Item (`BreakdownLineMapping`) in the same procedure | Remove the other element, or do not use propagation [Platform behaviour, traced] |
| Save error `You must select Enable Propagation...` / `You must add Pricing Propagation element...` | Pricing Setting flag and the element disagree | Align them [Platform behaviour, traced] |
| `LINE_ITEM_DELETED_IN_CONTEXT` | A changed item was deleted from the context mid-run | Item is reported as an error on its step detail; rerun [Platform behaviour, traced] |

## Runtime behavior

- The step reads changed items from the context change list and builds change sets for propagation items. Only changed tags whose column in the propagation table is Number, Percent or Currency are eligible. [Platform behaviour, traced]
- When the procedure setting that ignores the change set is off and the context has no change list, the run fails with `IGNORE_CHANGE_SET_ERROR`. With that setting on, the run takes a sequential path. [Platform behaviour, traced] `ignoreChangeSet` is a field in the Pricing Setting step's waterfall output, set from that procedure setting; it is not a request flag. [inferred]

## Measured

Procedure with Propagation on: a copy of the default procedure with `IsPropagationEnabled=true`, a small table (item and group nodes, parent-child join, one merged top-to-bottom column) and a `PricingPropagation` step placed right after the Pricing Setting step, created through the Connect expression-set POST (`skills/expression-sets/scripts/import_expression_set.py`). The merged column was `Discount`, merging `ItemDiscountPercentage` and `GroupDiscount__std`, with a top-to-bottom `Copy ( ! Parent )` formula; its variable was a Constant, not mapped to a pricing tag.

- The Connect create accepted the table in the Metadata shape above. [Measured: 2026-11-27, 264, scratch org built from main]
- The save error `Pricing Propagation element is not allowed with incompatible elements` came from the default's `BreakdownLineMapping` step; the copy saved once that step was removed. [Measured: 2026-11-27, 264, scratch org built from main]
- With the Propagation step placed second, after the Pricing Setting step, the copy saved. With it last, the save failed with `You can add the Discount Distribution Service element only before the Rounding Rules and Aggregate elements...`, the Discount Distribution ordering rule in [../procedure-anatomy-and-ordering.md](../procedure-anatomy-and-ordering.md) (Rule 1). [Measured: 2026-11-27, 264, scratch org built from main]
- Variables for merged columns that are not context tags were accepted as Constants in the `variables` list. [Measured: 2026-11-27, 264, scratch org built from main]
- The create was accepted after the request builder renumbered the top-level `sequenceNumber`s contiguously from 1 before the POST. [Measured: 2026-11-27, 264, scratch org built from main]
- On this scratch org, a metadata deploy of a new `ExpressionSetDefinition` (dry run, real deploy, and an unmodified clone of the default) failed with `couldn't find a record with the ID`, followed by a record id; the Connect POST of the same procedure worked. This does not show that deploying procedures fails elsewhere. [Measured: 2026-11-27, 264, scratch org built from main]
- Activating that procedure version with `skills/expression-sets/scripts/activate_expression_set.py --activate --no-cascade --confirm` succeeded and touched only the expression-set version (no procedure-plan changes). [Measured: 2026-11-27, 264, scratch org built from main]
- A headless pricing request against the activated copy returned Completed with no errors, and net prices equalled the default's. [Measured: 2026-11-28, 264, scratch org built from main]
- A headless request needs the header `Pricebook` and `CurrencyIsoCode`; without them `ListPrice` comes back empty and net is 0. [Measured: 2026-11-28, 264, scratch org built from main]
- A headless request showed `ignoreChangeSet` true and no change list, and its waterfall had no `PricingPropagation` entry. [Measured: 2026-11-28, 264, scratch org built from main]
- On a real quote with a group Discount of 10 and two lines, the default procedure priced each line at the list price less 10 percent (list 3899, `NetUnitPrice` 3509.1, line Discount 10). [Measured: 2026-11-28, 264, scratch org built from main] Later finding: in the measured Place API cases a group discount was copied into lines only when they were created into the group (not the Propagation element [inferred]); a later change to the group's Discount through the Place API changed no line, while an STLE edit of an existing group's Discount copied it into every line of the group, bundle root and children included, under the conditions stated in [`transaction-line-editor/references/ui-checks.md`](../../../transaction-line-editor/references/ui-checks.md) item 6 [Measured: 2026-11-29, 264, fresh scratch].
- After switching the Revenue Settings pricing procedure to the copy and a Force reprice, the same lines priced at 3509.1 again, and the waterfall contained a `PricingPropagation` step whose output was `propagationId` only; `ignoreChangeSet` was also true there. [Measured: 2026-11-28, 264, scratch org built from main]
- The table's merged `Discount` column was not mapped to a pricing tag, so net prices were unchanged and nothing follows about whether propagation duplicates the default's group discount. [Measured: 2026-11-28, 264, scratch org built from main]
- With `ignoreChangeSet` true the error path does not apply. A quote reprice logged a `PricingPropagation` step, and a headless request did not. [Measured: 2026-11-28, 264, scratch org built from main]
- One way to switch the Revenue Settings pricing procedure is `cci task run configure_revenue_settings -o pricing_procedure "<copy's label>"`; the suite matches the label exactly. [Repo: tasks/rlm_configure_revenue_settings.py] [Repo: robot/rlm-base/tests/setup/configure_revenue_settings.robot]
- One `configure_revenue_settings` run failed (`ElementClickInterceptedException`, a spinner over the combobox); right after it, Place refused every quote with "We couldn't find the default pricing procedure." A rerun fixed it [Measured: 2026-11-29, 264, fresh scratch; one observation]. A failed run may leave the setting unresolvable, so rerun it before testing anything [inferred]. With an org default promotions library set, saving this repo's default pricing procedure was refused and left the org with none: [check and recover](../../../promotions/references/promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings) [Measured: 2026-12-25, 264, one fresh Enterprise scratch build].

## Open questions

- Whether any table makes a propagated group discount change line net prices beyond the default behavior. [Open: reprice a quote under a copy whose propagated column is mapped to a pricing tag, and compare line `NetUnitPrice` with the default]
- Whether dropping `BreakdownLineMapping` changes breakdown lines on orders. [Open: place an order from a quote priced by the copy and one priced by the default and compare `OrderItemDetail` rows; the copy also has propagation on, so repeat with a copy that only drops `BreakdownLineMapping`]
- Why only the quote reprice logs the step. [Open: compare a headless request and a quote reprice under the copy to find why only the reprice logs the step]
- Why the metadata deploy failed on that scratch org, and whether it repeats on another. [Open: deploy an unmodified clone of the default with --dry-run on a second fresh scratch org and read the error]
- Whether the test procedure's tags and nodes (`SalesTransactionGroup`, `GroupSource`, `ParentSalesTransactionItemGroup__std`, the `Group*__std` columns) resolve against this repo's sales transaction context. [Open: describe the repo context definition for those tags and nodes]
- Whether other placements between the Pricing Setting step and Discount Distribution save and price the same. [Open: create variants with the Propagation step at other positions before Discount Distribution and reprice]
