# Recipe table mappings and context plans in this repo

> Sub-file of `skills/pricing-wiring/SKILL.md`, sections A and D. Read it before adding or changing a recipe-to-table
> mapping or a pricing context plan.
> Moved from there unchanged. Recipe concept, subtype and the Setup UI:
> [`../../pricing-setup/references/pricing-recipes.md`](../../pricing-setup/references/pricing-recipes.md).

## Recipe table mappings

Repo implementation pattern:

- Task: `tasks/rlm_configure_pricing_recipe_table_mappings.py`
- Data payloads:
  - `datasets/tooling/PricingRecipeTableMappings/core_ngp_default.json`
  - `datasets/tooling/PricingRecipeTableMappings/prm_ngp_default.json`
- Core task: `configure_core_pricing_recipe_table_mappings`
  - Runs in `prepare_expression_sets` before `deploy_expression_sets`
  - Ensures `NGPDefaultRecipe` is mapped to `RLM_CostBookEntries` as `ListPrice`
- Feature task: `configure_pricing_recipe_table_mappings`
  - Runs in `deploy_post_prm_pricing` behind `prm` + `prm_pricing`
  - Ensures PRM-specific table mappings, plus idempotent coverage for shared
    cost-book mapping when the PRM pricing flow is run directly
  - `RLM_PRM_DISTI_Pricing_Procedure` runs only through the procedure plan, so
    distributor pricing also needs `procedureplans_active: true`

Mapping tasks fail fast when a required `DecisionTable` is missing. Keep
`skip_missing_tables: false` for flow usage; use `skip_missing_tables: true`
only for explicit diagnostic/manual runs.

In this repo today: core mapping runs in `prepare_expression_sets` before core pricing procedure
deploy; feature mapping runs in `deploy_post_prm_pricing` before PRM pricing procedure deploy. Future
feature packs should mirror this split.

## Context definitions and context plans

Pricing depends on context attributes/tags being present in the target context
definition at runtime. A pricing procedure can deploy successfully but still
fail during quote save or pricing execution if required context keys are missing.

Repo implementation pattern:

- Context plan assets under `datasets/context_plans/`
- Context application task: `tasks/rlm_context_service.py` (`manage_context_definition`)
- Feature-specific context apply tasks (example): `apply_context_prm_pricing`

Contract:

- If a pricing feature introduces or requires new context attributes, include a
  context plan update and wire its apply task in the same feature flow.
- Context updates should run before end-to-end pricing validation and before
  declaring the feature deploy complete.
- To create a node-level `ContextAttributeMapping` without source-field
  hydration, add an SObject `mappingRules` entry with `sObject` but no
  `sObjectField`. This is intentional for transient/runtime attributes such as
  `RLM_Transient_Distributor_Discount_Percent__c`; do not add a source field
  unless the target org behavior confirms a `ContextAttrHydrationDetail` should
  exist.

The failure signal `Invalid tag attribute name key: [<name>]` and its causes are in
[`../../context-service/SKILL.md`](../../context-service/SKILL.md) (also
[`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md)).

## Practices

The layering guide is intentionally generic so future feature packs can reuse the same
pattern as PRM pricing without redesigning setup order each time.
The split between core and feature mapping avoids coupling and prevents cross-feature regressions.

When pricing adds or consumes context keys, capture them in `datasets/context_plans/<Feature>/`, wire the
apply task in the feature flow before pricing validation, verify the keys exist, and keep it idempotent.
Keep mapping payloads data-driven, setup additive; verify clean-org and rerun behavior. After
`cumulusci.yml` edits run `python scripts/ai/generate_cci_reference.py`.

See also:

- Dynamic UX assembly: `docs/features/dynamic-ux-assembly.md`; SFDMU matching constraints: [SFDX-Data-Move-Utility issue #781](https://github.com/forcedotcom/SFDX-Data-Move-Utility/issues/781)
