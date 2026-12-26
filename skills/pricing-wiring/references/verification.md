# Pricing wiring: org read-back in full

> Sub-file of `skills/pricing-wiring/SKILL.md`. Read it when a read-back comparison there is unclear: two mapping rows of one
> type, a plan version left active or inactive, or which field shows an active version. Moved from there unchanged.

- **Recipe table mappings** (`configure_core_pricing_recipe_table_mappings`,
  `configure_pricing_recipe_table_mappings`). Wait for: none (synchronous). Run
  `sf data query --use-tooling-api -q "SELECT Id, PricingRecipeId, PricingComponentType, LookupTableId FROM PricingRecipeTableMapping WHERE PricingRecipeId IN (SELECT Id FROM PricingRecipe WHERE DeveloperName = '<recipe>')" --target-org <sf_alias_or_username>`.
  Compare with the payload under `datasets/tooling/PricingRecipeTableMappings/`: exactly one row
  per payload entry (`pricingComponentType` equals `PricingComponentType`, `LookupTableId` is the
  Id of that `decisionTableDeveloperName`), and no second row for the same recipe and table
  (`LookupTableId`; the task's own `-o operation list` keys rows by recipe and table, so it collapses
  such a duplicate; read this query instead). Two rows of one type on different tables are not
  duplicates: activation maps the recipe's predefined tables, and a payload can add a second
  table of the same type. Rows for other
  mappings of the recipe are not extra.
- **Pricing procedure deploy** (`deploy_expression_sets`, `prepare_expression_sets`, the
  `sf project deploy` of an `ExpressionSetDefinition`). Wait for: none; the deploy is synchronous.
  Run `sf data query -q "SELECT Id, ApiName, VersionNumber, IsActive FROM ExpressionSetVersion WHERE ExpressionSet.ApiName = '<procedure>' ORDER BY VersionNumber" --target-org <sf_alias_or_username>`
  (the repo reads `IsActive`, not a Tooling `Status`). The version you meant to ship exists and the one
  meant to run has `IsActive` true. Its steps
  and parameters are not in this query: run
  `python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias_or_username> --developer-name <procedure> --params`
  and compare the step order and lookup parameters with the metadata you deployed.
- **Procedure plan overlay** (`apply_procedure_plan_overlay`). Wait for: none; the task reactivates
  the version in its `finally` block, so read after it exits. Query
  `SELECT Id, DeveloperName, IsActive FROM ProcedurePlanDefinitionVersion WHERE DeveloperName = '<version developer name>'`
  (the task picks the version by `DeveloperName`; the `developerName` option or the task's default), then
  `SELECT SubSectionType, Sequence FROM ProcedurePlanSection WHERE ProcedurePlanVersionId = '<version Id>' ORDER BY Sequence`
  and `SELECT Priority, ExpressionSetDefinitionId, ProcedurePlanSectionId FROM ProcedurePlanOption WHERE ProcedurePlanSectionId IN (<section ids>)`
  with `sf data query --target-org <sf_alias_or_username>`. Compare with the overlay JSON in
  `datasets/procedure_plan_overlays/`: one section per declared `subSectionType`, each placed
  directly after its anchor, one option per section and `priority` with the declared expression set,
  and `IsActive` equal to its state before the apply, unless you passed `-o activate_after_apply true`
  (the python default is true, but the `apply_procedure_plan_overlay` task in `cumulusci.yml` sets false), so
  record the state before the write. The task's own
  verify covers the same invariants; this repeats them independently.
- **Context plan applied for a pricing feature** (`apply_context_*`, `manage_context_definition`).
  Read it back as `context-service` prescribes: the required attributes and tags exist in the
  definition's active version.
- **Pricing data and currency loads** (`insert_qb_price_revision_data`, the CurrencyType and
  PricebookEntry reloads). Read the loaded rows back as `sfdmu-data-plans` → **Org read-back**
  prescribes. The decision tables that read them are a separate write: read the refresh back as
  `decision-tables` → **Org read-back** prescribes (`check_decision_table_freshness` alone is not
  enough). A price or renewal result is then read from a quote line with the queries in
  [`price-revision-cpi.md`](price-revision-cpi.md#verify).
