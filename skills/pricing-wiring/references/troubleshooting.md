# Pricing wiring: troubleshooting decision tree

> Sub-file of `skills/pricing-wiring/SKILL.md`. Read it when a pricing deploy, overlay or lookup fails or returns the wrong
> price and the table there has pointed you to a cause. Moved from there unchanged; section letters are that file's.

## `lookup table ... ListPrice ... valid`

Check in order:

1. placeholder resolution applied in deploy transforms
2. decision table exists
3. recipe-to-table mapping row exists for target recipe
4. mapping component type is correct

## Wrong-currency price returned (multicurrency orgs)

Cause (a lookup step that does not pass `CurrencyIsoCode`), symptoms and the fix:
[`../../pricing-setup/references/multicurrency.md`](../../pricing-setup/references/multicurrency.md). This repo's currency
inheritance flows and the exchange-rate refresh: [`multicurrency-build.md`](multicurrency-build.md).

## Active version update failures

Confirm the deactivate step runs before deploy and targets the correct versions. There are two
distinct deactivation gates:

1. **ExpressionSetVersion**: the `deactivate_expression_sets` task handles this.
2. **ProcedurePlanDefinitionVersion**: if the expression set is referenced by an active plan
   version, that plan version must also be deactivated before deploy. The plan version lock
   produces a generic "unexpected error" distinct from the expression set version lock.

## Connect API mutation errors (`Error processing JSON`, `resourceInitializationType`, version-id)

These are Expression Set CRUD mechanics, not layering issues; the error register is in
[`../../expression-sets/SKILL.md`](../../expression-sets/SKILL.md) and the reference's *Known errors &
conditions* table.

## `ExpressionSetDefinition ... unexpected error occurred`

When the deploy error is generic and points at a single expression set:

1. check whether an active `ProcedurePlanDefinitionVersion` references the expression set — an
   active plan version locks the expression set from metadata API updates. Deactivate the plan
   version first, deploy, then reactivate.
2. run `cci task run deploy_expression_sets --org <cci_alias> -o check_only True`: it resolves the
   `__LOOKUPID_*__` tokens and saves nothing. It checks every expression set in the folder, so read the
   result for this one (not tried while an active plan version locks the set).
   A raw `sf project deploy` of the file is rejected (next section)
3. diff against last known-good version
4. inspect changed steps for duplicate parameter names (especially `LookUpId`)
5. confirm lookup strategy is coherent (`LookUpApiName` baseline, `LookUpId` only when intentional)

## Expression sets fail deploy via raw `sf project deploy`

Expression sets containing `__LOOKUPID_*__` placeholder tokens cannot deploy via
`sf project deploy start`: the placeholders are not valid record IDs and the metadata API rejects
them. Use `cci task run deploy_expression_sets` (or `activate_and_deploy_expression_sets`, which with
the `approvals` flag on also adds the approval steps, so run `apply_context_approvals` before it), which
applies `find_replace` transforms from `cumulusci.yml` to resolve placeholders to real DecisionTable
IDs via SOQL before deploying.

## Procedure-plan overlay succeeds only on rerun

The overlay still uses fixed sequences or manual move steps; use `placement.afterSubSectionType` so the
task owns sequencing (see `procedure-plans-and-overlays.md`).

## Every Place order fails once a custom Order plan is active

See *An Order plan* in [`procedure-plans-and-overlays.md`](procedure-plans-and-overlays.md).
