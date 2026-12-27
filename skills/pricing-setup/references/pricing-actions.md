# Pricing Actions

> Sub-file of `skills/pricing-setup/SKILL.md`. Release 264 / API v68.0. Sources:
> `ind.pricing_pricing_action_parameters.htm`, `ind.pricing_get_ready_to_create_pricing_actions.htm`,
> `ind.pricing_standard_pricing_actions.htm`, `ind.pricing_configure_pricing_action_parameters_for_standards_objects.htm`,
> `ind.pricing_configure_pricing_action_button_using_LWC.htm`, `ind.pricing_add_calculate_price_button.htm`,
> `ind.pricing_calculate_price_of_object.htm`, `ind.pricing_create_constant_resource.htm`; dev guide
> `meta-pricingactionparameters.md`, `sforce-api-objects-pricingactionparameters.md`;
> `unpackaged/post_quantumbit/pricingActionParameters/`. Mostly not live-verified; the New
> dialog was read on a used 264 Enterprise scratch build on 2026-12-24.

A pricing action is a Calculate Price button on a record page. Each action binds an object to a
context definition, a context mapping and a pricing procedure, so pricing results are stored on
the Salesforce object itself. [Help] It is a record-page pricing tool, not the quote/order pricing
path (see Limits).

## When you need it

- Price Opportunity, Case, Contract, Quote or Order records from their own page without a transaction flow.
- Test a procedure against real records with a button instead of Simulate.

## Set it up

Prerequisites ("get ready") [Help: ind.pricing_get_ready_to_create_pricing_actions.htm]:

1. An **extended** context definition with nodes, attributes, tags and a mapping to the target object.
   The base `SalesTransactionContext__stdctx` does not work directly; extend it. See
   [context-service](../../context-service/SKILL.md).
2. A pricing procedure on that context definition. See
   [procedure-anatomy-and-ordering.md](../../pricing-procedures/references/procedure-anatomy-and-ordering.md).
3. Pricing action parameters for the object (standard button only).

### Standard button (Quote, Order, Contract, Case, Opportunity)

1. Setup > Quick Find "Pricing Action Parameters" > New (permission: Salesforce Pricing Admin).
2. Pick the object and the extended context definition. Only then does the dialog show **Context Mapping** (required; pick the one matching the object) and **Pricing Procedure** (optional). The definition list also offers the base `__stdctx` definitions; don't pick those. [Measured: 2026-12-24, 264, used Enterprise scratch build]
3. Set Effective From (date and time); Effective To is optional. Save.
4. Setup > Object Manager > object > Page Layouts > layout > Buttons palette; drag **Calculate Price**
   into the Salesforce Mobile and Lightning Experience Actions section (permission: Customize Application). Save.
5. Users with Salesforce Pricing Admin or Salesforce Pricing Run Time User open a record and click Calculate Price.

### Custom button (Lightning component)

1. On any record page: Edit Page; drag the **Pricing Calculation** component onto the canvas.
2. Name the action; choose context definition, context mapping and pricing procedure on the component (no parameter record). Save.

Help is inconsistent on supported objects: the layout steps list five objects, the run article also
lists Sales Agreement and Work Order. The dev guide's `objectName` values include all seven. [Help,
Dev guide] The New dialog under Pricing Action Parameters (titled Create Pricing Parameter) offers five (Quote, Order, Contract, Case,
Opportunity), not Sales Agreement or Work Order; Work Order exists in the org and Sales Agreement
isn't enabled there. A describe of `PricingActionParameters.ObjectName` lists all seven [Measured:
2026-11-18, 264, scratch, one org]. [Open: why the dialog omits Work Order, and whether a Work
Order parameter created through the API works]

## Fields and rules

Object `PricingActionParameters` (metadata type and setup entity, API 60.0+) [Dev guide:
meta-pricingactionparameters.md, sforce-api-objects-pricingactionparameters.md]. The platform exposes
it in the Tooling family, so query it with the Tooling API. Create, edit and delete need Pricing
Design Time User, Pricing Manager or Pricing Admin. [Platform behaviour, traced]

| UI label | API name | Rules |
|---|---|---|
| Object | `objectName` | `Case`, `Contract`, `Opportunity`, `Order`, `Quote`, `SalesAgreement`, `WorkOrder` [Dev guide]. The dev guide's sample and the repo's parameters write the value uppercase (`ORDER`, `QUOTE`) [Dev guide][Repo]. Help's setup list omits the last two; the Setup dialog omits Work Order too (see above) |
| Context definition | `contextDefinition` | Required. Must be extended, with nodes, attributes, tags [Help] |
| Context mapping | `contextMapping` | Required. Must match the target object type or pricing errors [Help] |
| Pricing procedure | `pricingProcedure` | Text (name or id), not a lookup; optional. Blank: see below [Platform behaviour, traced] |
| Effective From / To | `effectiveFrom` / `effectiveTo` | From required, To optional. Two parameters for the same object may not overlap; save rejects it [Platform behaviour, traced] |
| Name | `developerName`, `masterLabel` | Required on deploy, but save overwrites both with `<Object>_<timestamp>` [Platform behaviour, traced] |

[Repo] `unpackaged/post_quantumbit/pricingActionParameters/` holds Quote and Order parameters
(`RLM_SalesTransactionContext`, `QuoteEntitiesMapping` / `OrderEntitiesMapping`,
`RLM_DefaultPricingProcedure`), but `.forceignore` excludes that folder, so a source deploy skips them.

## How pricing uses it

The click runs the chosen procedure over the context hydrated through the mapping; outputs are
written back through the same mapping. The procedure for quotes and orders is a different setting
(Revenue Settings), see [operations-and-troubleshooting.md](../../pricing-procedures/references/operations-and-troubleshooting.md#1-which-procedure-does-the-org-run).
The standard button needs exactly one parameter for the object whose window covers now: zero or
two-plus matches show a "record missing" error and pricing never runs. With one match and a blank
procedure, the server uses the active Revenue Cloud pricing recipe's Default Pricing Procedure, or
fails with `PRICING_PROCEDURE_NOT_FOUND` if none is set. [Platform behaviour, traced] The custom component uses its own
property.

Limits [Help]: the button only prices Salesforce objects, has no custom data hydration, and does
not replace Transaction Management pricing of bundles and derived products (those need a
custom-built button acting on persisted data).

## Constant resources

Constants hold fixed values for variables that lack context tags (for example the resolution
strategy text for output resolution). [Help: ind.pricing_create_constant_resource.htm]

1. Open the procedure in the builder; click the resource icon > Resource Manager > Add Resource.
2. Set type (Constant is the only supported type), name, data type, default value; save.
3. Use unique names; avoid reserved words such as Currency, Number, Text.

Used in [lowest price](../examples/lowest-price-across-price-books.md) and
[sequential discounts](../examples/sequential-discounts.md); element side in
[list-price.md](../../pricing-procedures/references/elements/list-price.md).

## Data and automation

Parameters are records; bulk paths in [import-export-and-bulk-data.md](import-export-and-bulk-data.md).
Query them with `sf data query --use-tooling-api -q "SELECT DeveloperName, ObjectName,
PricingProcedure, EffectiveFrom, EffectiveTo FROM PricingActionParameters"` (fields per the platform).
The Tooling API accepted `SELECT Id, DeveloperName, ObjectName FROM PricingActionParameters` and
returned no rows on a freshly built org [Measured: 2026-11-13, 264, scratch, one org]. [Open: run
the full query on an org that has a parameter record] An active parameter blocks deactivating
its context definition
([`../../context-service/references/authoring-and-lifecycle.md`](../../context-service/references/authoring-and-lifecycle.md)). [Repo]

## Verify

1. Open a record, click Calculate Price; confirm no error.
2. Confirm which procedure ran via the waterfall/logs
   ([runtime-and-observability.md](../../pricing-debug/references/runtime-and-observability.md)).
3. To prove the binding, point the parameter at a procedure with a distinguishing output (for
   example a constant-assigned value) and confirm it appears after the click (inferred technique).
4. Confirm the parameter is inside its effective window and the layout carries the button.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| No Calculate Price button | Not on page layout | Add via Page Layouts > Buttons |
| Button errors or nothing computed | No effective parameter for the object, or mapping mismatch | Check Effective From/To; select the mapping for that object |
| "Record missing" error with a parameter present | Outside its window, or not exactly one effective row | Fix the dates so exactly one row covers now [Platform behaviour, traced] |
| `PRICING_PROCEDURE_NOT_FOUND` | Blank procedure and no Default Pricing Procedure on the active recipe ([what "active" means](pricing-recipes.md#set-it-up)) | Set the parameter's procedure [Platform behaviour, traced] |
| Base context not usable | Base context cannot be used directly | Extend it first |
| Bundle or derived prices wrong | Standard button lacks custom hydration | Use transaction pricing or a custom button |
| Context cannot be deactivated | A parameter references it | Unlink the parameter first |

## Open questions

- The full Tooling query above has not been run on a live org; only `Id`, `DeveloperName` and
  `ObjectName` were (see Data and automation).
