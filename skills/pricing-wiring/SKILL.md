---
name: pricing-wiring
description: >-
  Wire Revenue Cloud pricing recipes, recipe-table mappings, procedure plans, and
  feature overlays in dependency order in this repo's build (CCI tasks, flows, datasets).
  Use when pricing changes span these layers; use pricing-setup for pricing setup in any org,
  expression-sets for procedure authoring, pricing-procedures for element configuration,
  and decision-tables for lookup definition or refresh work.
metadata:
  area: configuration
  title: "Pricing Wiring"
  router: "Wire pricing recipes, recipe-table mappings, procedure plans and overlays in this repo's build order"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "build-support"
---

# Pricing Dependency and Layering Skill

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Use this skill when adding or changing pricing behavior **in this repo's build** that spans:

- pricing recipes and recipe table mappings
- pricing procedures (Expression Set Definitions), authored via Metadata API
  (source-controlled) or CRUD'd at runtime via the Connect API (section E)
- procedure plans and plan overlays
- layered feature patches on top of core pricing

Pricing setup that applies to any org (books, schedules, recipes as a concept, settings, multicurrency
rules) is [`pricing-setup`](../pricing-setup/SKILL.md).

## Quick Rules

1. Satisfy recipe-to-table prerequisites before deploying procedures that depend on them.
2. Split **core** prerequisites from **feature overlay** prerequisites.
3. Keep metadata org-agnostic (placeholders + transforms, never hardcoded record IDs).
4. Apply overlays with explicit sequencing (deactivate -> load -> verify -> restore the
   prior active state). The quote procedure plan is built **inactive** by default
   (`procedureplans_active: false`); see `datasets/sfdmu/procedure-plans/README.md` → *Activation*.
5. Validate on a clean org, then re-run for idempotency.
6. Prefer `LookUpApiName` for decision table references; add `LookUpId` only when
   a known org/runtime issue requires it.
7. Procedure authoring/CRUD: `expression-sets`; element configuration: `pricing-procedures`.
   Section E covers only where that work slots into the layering model.

## DO NOT

- **DO NOT** wire feature-specific prerequisites into core bootstrap unless they are true global dependencies.
- **DO NOT** deploy pricing procedures whose lookup/PAS placeholders cannot resolve in target org.
- **DO NOT** mutate active procedure-plan versions without a controlled deactivate/reactivate sequence.
- **DO NOT** assume decision table existence implies recipe compatibility (mapping can still be missing).
- **DO NOT** assume a pricing row created at runtime is visible to pricing. Decision
  tables are point-in-time snapshots of their source object, so a row written after the
  last refresh is invisible to lookups until that table re-syncs, with no error
  (*Runtime-created pricing rows*).
- **DO NOT** reorder `prepare_rlm_org` or subflow steps without dependency analysis.
- **DO NOT** insert a procedure-plan section into an occupied sequence before moving the existing section out of that sequence.
- **DO NOT** duplicate `LookUpId` parameters within a single expression-set step;
  this can produce a generic Metadata API "unexpected error" at deploy time.
- **DO NOT** mutate the shipped `RLM_DefaultPricingProcedure` to experiment; use a disposable clone.

## Reusable Layering Model

Use three explicit layers for any pricing customization:

1. **Core Layer**: global defaults needed by most orgs/features, for example the baseline
   recipe mapping for costbook list pricing.
2. **Feature Layer**: additive prerequisites and metadata for one feature pack, for example
   PRM-specific decision table mappings and procedures.
3. **Overlay Layer**: data/plan adjustments that alter behavior after metadata is deployed,
   for example procedure plan option/section overlays and context extensions.

Design goal: each layer can run independently where possible, and reruns should
be no-op safe.

## Dependency Contracts

### A) Pricing Recipe Table Mappings

A `ListPrice`/lookup-driven procedure step can fail even if the decision table
exists and is Active, if the recipe table mapping row is absent. Recipe concept,
subtype and the Setup UI: `skills/pricing-setup/references/pricing-recipes.md`.

Typical failure: `Ensure that the lookup table in the ListPrice step is valid and try again.`

The core task `configure_core_pricing_recipe_table_mappings` runs in `prepare_expression_sets` before
`deploy_expression_sets`; the feature task `configure_pricing_recipe_table_mappings` runs in `deploy_post_prm_pricing`
behind `prm` + `prm_pricing`. Both fail fast when a required `DecisionTable` is missing: keep
`skip_missing_tables: false` for flow usage, and use `true` only for explicit diagnostic/manual runs. Read
[`mappings-and-context-plans.md`](references/mappings-and-context-plans.md) before adding or changing a mapping: the task,
the payload files, what each mapping ensures, and what distributor pricing needs besides.

### B) Pricing Procedures (Expression Sets)

Keep procedure metadata deploy-safe with placeholders and runtime transforms in
`cumulusci.yml`:

- lookup placeholders (e.g., `__LOOKUPID_*`)
- PAS placeholders (e.g., `__ATTRIBUTEPasID__`)

Lookup reference strategy:

- Default to `LookUpApiName` when the target `DecisionTable.DeveloperName` is
  stable and verified in setup/flows.
- Add `LookUpId` placeholders only when needed; do not add both casually. If both
  are present in a step, verify there is exactly one `LookUpId` parameter block per step.
- Keep source metadata org-agnostic: never commit real record IDs.

When altering calculation logic, prefer minimal additive deltas on top of stable
baseline structure.

### C) Procedure Plans and Overlays

Plan overlays are JSON-driven, and the JSON is the behavioral contract. The overlay task runs
deactivate, create/patch sections, resequence through a collision-safe range, create/patch options and
criteria, verify, and reactivate in a guarded `finally`. Placement is declared by anchor
(`placement.afterSubSectionType`), not by a hard-coded sequence. Contract, verification rules, ordering
between independent overlays, how to test your own Quote plan, and why an Order plan can fail every
Place order: [`procedure-plans-and-overlays.md`](references/procedure-plans-and-overlays.md).

### D) Context Definitions and Context Plans

Pricing depends on context attributes/tags being present in the target context
definition at runtime. A pricing procedure can deploy successfully but still
fail during quote save or pricing execution if required context keys are missing.

- If a pricing feature introduces or requires new context attributes, include a context plan update
  (`datasets/context_plans/<Feature>/`), wire its apply task in the same feature flow, and keep it idempotent.
- Context updates should run before end-to-end pricing validation and before
  declaring the feature deploy complete.
- An entry for a transient/runtime attribute has `sObject` and no `sObjectField` on purpose: do not add a source field
  unless the target org behavior confirms a `ContextAttrHydrationDetail` should exist.

Read [`mappings-and-context-plans.md`](references/mappings-and-context-plans.md#context-definitions-and-context-plans) for the
tasks and how to map a transient attribute. The failure signal
`Invalid tag attribute name key: [<name>]` and its causes are in
[`context-service`](../context-service/SKILL.md) (also
[`operations-and-troubleshooting.md`](../pricing-procedures/references/operations-and-troubleshooting.md)).

### E) Programmatic Procedure CRUD (Expression Sets)

A pricing procedure **is** an Expression Set; CRUD, overlays, dependency capture and the error register
are in [`expression-sets`](../expression-sets/SKILL.md), element configuration in
[`pricing-procedures`](../pricing-procedures/SKILL.md). Pricing facts kept here:

- **`usageType: DefaultPricing`** (vs `Bre`); a wrong value hides the procedure from pricing UIs.
- **Plan cascade.** An ES version referenced by an active `ProcedurePlanDefinitionVersion` cannot be
  deactivated until the plan version is (section C).
- **Placeholders** (B) resolve via `find_replace` at deploy; **recipe mappings and context definitions** (A, D) are
  prerequisites the ES engine does not know about.

Shipped overlays: `datasets/expression_set_overlays/`; environment-specific:
`docs/references/expression-set-overlay-examples/`. Test CRUD against a **disposable clone**.

## Where to Wire in Flows

Use this generic sequencing rule:

1. activate/refresh lookup artifacts (decision tables, schedules)
2. ensure **core** recipe mappings
3. deploy core pricing procedures
4. ensure **feature** recipe mappings
5. deploy feature pricing procedures
6. apply context-definition updates required by pricing features
7. apply procedure-plan/data overlays
8. run verification tasks

Future feature packs should mirror this repo's core and feature mapping split (section A).

## Runtime-created pricing rows

A decision table goes stale the moment its source object gains or changes a row, and pricing silently uses the table as
last refreshed. The rows that bite are the ones normal selling writes after the build, above all `ContractItemPrice` and
`ContractItemPriceAdjTier`. `RLM_Contract_Activation_Refresh_Pricing_Tables` refreshes the three `Contract_Pricing_*`
tables when a contract becomes **Activated**, not when it is created; a bulk load of contract prices needs
`cci task run refresh_dt_default_pricing` by hand. Which sync date to read, the two failure shapes of
`refreshDecisionTable`, the staleness query:
[`build-refresh-tasks.md`](../decision-tables/references/build-refresh-tasks.md#runtime-created-pricing-rows).

## Pattern for New Pricing Patch Packs

When introducing a new pricing patch/feature:

1. Create a feature payload under `datasets/tooling/PricingRecipeTableMappings/`, and name each
   mapped table in the list of a `refresh_dt_*` step that the same flags run: `wait_for_org_readiness`
   does not wait on a table only `sync_pricing_data` refreshes (`tests/cci_tasks/test_wait_for_org_readiness.py` checks this).
2. Add a dedicated `configure_*_pricing_recipe_table_mappings` task in `cumulusci.yml`.
3. Wire the task in the feature subflow before the feature's expression set deploy.
4. Keep core mapping task unchanged unless the prerequisite is universally required.
5. Add verification task(s) for overlay semantics and mapping presence.

## Validation Checks

Offline, before touching an org:

```bash
python scripts/ai/generate_cci_reference.py      # after cumulusci.yml edits; commit the result
python tests/test_qb_multicurrency_data.py       # after a currency or qb pricing-data change
python scripts/validate_sfdmu_v5_datasets.py     # after a pricing data plan change
```

Review: each new mapping payload under `datasets/tooling/PricingRecipeTableMappings/` has a
`configure_*` task wired before the feature's procedure deploy (*Where to Wire in Flows*).

On an org, use these checks after wiring changes:

```bash
# Core path
cci flow run prepare_expression_sets --org <cci_alias>

# Verify core mapping prerequisites (Tooling API)
sf data query --use-tooling-api -q "SELECT Id, PricingComponentType FROM PricingRecipeTableMapping WHERE PricingRecipeId IN (SELECT Id FROM PricingRecipe WHERE DeveloperName = 'NGPDefaultRecipe') AND LookupTableId IN (SELECT Id FROM DecisionTable WHERE DeveloperName = 'RLM_CostBookEntries')" --target-org rlm-base__<cci_alias>

# Feature path
cci flow run prepare_prm_pricing --org <cci_alias>

# Idempotency rerun
cci flow run prepare_expression_sets --org <cci_alias>

# Deploy check that saves nothing (raw `sf project deploy` rejects the __LOOKUPID_*__ tokens)
cci task run deploy_expression_sets --org <cci_alias> -o check_only True
```

Expected idempotency: the mapping task reports `No change` for existing rows, and the procedure
deploy path remains successful on rerun.

### Org read-back

A task or flow reporting success, `No change` or exit 0 is not the check. Query what each write
stored. The first three writes, and the queries below, are synchronous: there is nothing to wait for
except as noted. Why each comparison is made this way: [`verification.md`](references/verification.md).

- **Recipe table mappings** (`configure_core_pricing_recipe_table_mappings`,
  `configure_pricing_recipe_table_mappings`). Run
  `sf data query --use-tooling-api -q "SELECT Id, PricingRecipeId, PricingComponentType, LookupTableId FROM PricingRecipeTableMapping WHERE PricingRecipeId IN (SELECT Id FROM PricingRecipe WHERE DeveloperName = '<recipe>')" --target-org <sf_alias_or_username>`.
  Compare with the payload under `datasets/tooling/PricingRecipeTableMappings/`: exactly one row
  per payload entry (`pricingComponentType` equals `PricingComponentType`, `LookupTableId` is the
  Id of that `decisionTableDeveloperName`), and no second row for the same recipe and table. Rows for other
  mappings of the recipe are not extra.
- **Pricing procedure deploy** (`deploy_expression_sets`, `prepare_expression_sets`, the
  `sf project deploy` of an `ExpressionSetDefinition`). Run
  `sf data query -q "SELECT Id, ApiName, VersionNumber, IsActive FROM ExpressionSetVersion WHERE ExpressionSet.ApiName = '<procedure>' ORDER BY VersionNumber" --target-org <sf_alias_or_username>`.
  The version you meant to ship exists and the one meant to run has `IsActive` true. Then run
  `python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias_or_username> --developer-name <procedure> --params`
  and compare the step order and lookup parameters with the metadata you deployed.
- **Procedure plan overlay** (`apply_procedure_plan_overlay`). Record the version's `IsActive` before the write. The task
  reactivates the version in its `finally` block, so read after it exits. Query
  `SELECT Id, DeveloperName, IsActive FROM ProcedurePlanDefinitionVersion WHERE DeveloperName = '<version developer name>'`, then
  `SELECT SubSectionType, Sequence FROM ProcedurePlanSection WHERE ProcedurePlanVersionId = '<version Id>' ORDER BY Sequence`
  and `SELECT Priority, ExpressionSetDefinitionId, ProcedurePlanSectionId FROM ProcedurePlanOption WHERE ProcedurePlanSectionId IN (<section ids>)`
  with `sf data query --target-org <sf_alias_or_username>`. Compare with the overlay JSON in
  `datasets/procedure_plan_overlays/`: one section per declared `subSectionType`, each placed
  directly after its anchor, one option per section and `priority` with the declared expression set,
  and `IsActive` equal to its state before the apply, unless you passed `-o activate_after_apply true`.
- **Context plan applied for a pricing feature** (`apply_context_*`, `manage_context_definition`).
  Read it back as `context-service` prescribes: the required attributes and tags exist in the
  definition's active version.
- **Pricing data and currency loads** (`insert_qb_price_revision_data`, the CurrencyType and
  PricebookEntry reloads). Read the loaded rows back as `sfdmu-data-plans` → **Org read-back**
  prescribes, and the refresh of the decision tables that read them, a separate write, as
  `decision-tables` → **Org read-back** prescribes (`check_decision_table_freshness` alone is not
  enough). A price or renewal result is then read from a quote line with the queries in
  [`price-revision-cpi.md`](references/price-revision-cpi.md#verify).

## Troubleshooting Decision Tree

The ordered checks behind each row: [`troubleshooting.md`](references/troubleshooting.md).

| Symptom | First check |
|---|---|
| `lookup table ... ListPrice ... valid` | Placeholders resolved, the decision table exists, and the recipe has a mapping row with the right component type (section A) |
| Wrong-currency price returned (multicurrency orgs) | A lookup step that does not pass `CurrencyIsoCode` |
| Active version update failures | Two gates before the deploy: `deactivate_expression_sets` ran, **and** any active `ProcedurePlanDefinitionVersion` referencing the set is deactivated too |
| Connect API mutation errors (`Error processing JSON`, `resourceInitializationType`, version-id) | Not layering: the error register in [`expression-sets`](../expression-sets/SKILL.md) |
| `ExpressionSetDefinition ... unexpected error occurred` | An active plan version locks the expression set; then duplicate `LookUpId` parameters |
| Expression sets fail deploy via raw `sf project deploy` | `__LOOKUPID_*__` tokens are not record IDs: use `cci task run deploy_expression_sets` |
| Procedure-plan overlay succeeds only on rerun | Fixed sequences or manual move steps instead of `placement.afterSubSectionType` |
| Every Place order fails once a custom Order plan is active | *An Order plan* in [`procedure-plans-and-overlays.md`](references/procedure-plans-and-overlays.md) |

## Sub-files

- [`procedure-plans-and-overlays.md`](references/procedure-plans-and-overlays.md): the overlay task contract and
  verification, how to test your own Quote plan, and the Order-plan hydration rule. Read it when
  adding or changing a plan overlay.
- [`mappings-and-context-plans.md`](references/mappings-and-context-plans.md): read it before adding or changing a mapping
  or context plan.
- [`troubleshooting.md`](references/troubleshooting.md): read it when a pricing deploy, overlay or lookup fails.
- [`verification.md`](references/verification.md): the org read-back in full. Read it when a comparison is unclear.
- [`multicurrency-build.md`](references/multicurrency-build.md): the repo's currency inheritance flows and the
  exchange-rate refresh across the data plans. Read it when adding a currency to a plan.
- [`price-revision-cpi.md`](references/price-revision-cpi.md): this repo's CPI (Price Index) data load, how to
  run and verify a renewal revision, and the build gotchas. Read it when setting up or checking a
  price revision on a renewal or ramp.

## Related References

- Skills (`skills/`): `expression-sets`, `pricing-procedures`, `pricing-setup`, `cci-orchestration`, `repo-integration`, `sfdmu-data-plans`.
- Expression Set reference: `docs/references/expression-set-connect-api-reference.md`; Connect CRUD
  tasks `tasks/rlm_expression_set_connect.py`.
