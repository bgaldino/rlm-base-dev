# Constraints Setup and Deployment Order

This document describes the `prepare_constraints` flow, its dependencies, and how constraint model data is loaded. For full details on the CML constraint utility, see the [Constraints Utility Guide](../../datasets/constraints/README.md).

## Flow Order (prepare_constraints)

The `prepare_constraints` flow runs 15 steps grouped into two phases. The
[generated flow reference](../../skills/cci-orchestration/references/flows-reference.md#prepare_constraints)
provides the current ordering, task options, and guards.

### Phase 1: Metadata Setup (steps 1-4)

These steps run when the `constraints` flag is `true`; step 2 also runs when only `constraints_data` is, a case [the flag check stops](#constraints_data-needs-constraints), because step 5 picks one of its records:

| Step | Task | Condition | Purpose |
|------|------|-----------|---------|
| 1 | `deploy_post_constraints` | `constraints` | Deploy constraint-related metadata, with the settings that turn the Advanced Configurator on |
| 2 | `insert_qb_transactionprocessingtypes_data` | `constraints` or `constraints_data` | Load TransactionProcessingType SFDMU records |
| 3 | `assign_permission_sets` | `constraints` | Assign constraint permission sets |
| 4 | `apply_context_constraint_engine_node_status` | `constraints` | Apply context attribute mappings |

### Phase 2: Constraint Data Loading (steps 5-15)

Step 5 runs with `constraints_data`; steps 6-10 also require `qb`, and steps 11-15 also require `mfg`.

| Step | Task | Purpose |
|---|---|---|
| 5 | `enable_constraints_settings` | Configure the engine through Robot |
| 6 | `validate_cml` | Validate qb's two model blobs against their own ESC rows |
| 7 | `import_cml` (Server2) | Import the hardware model |
| 8 | `import_cml` (QuantumBitBundle) | Import the software bundle and cart rules |
| 9 | `manage_expression_sets` (deactivate) | Deactivate Bundle and Server2 versions |
| 10 | `manage_expression_sets` (activate) | Activate both versions to rebuild their runtimes |
| 11 | `validate_cml` | Validate the two manufacturing model blobs the same way |
| 12 | `import_cml` (RLM_MFG_GeneratorSet) | Import the generator set and switchgear model |
| 13 | `import_cml` (RLM_MFG_Fuel_Cell) | Import the fuel cell model |
| 14 | `manage_expression_sets` (deactivate) | Deactivate the RLM_MFG_GeneratorSet and RLM_MFG_Fuel_Cell versions |
| 15 | `manage_expression_sets` (activate) | Activate both versions |

The CML utility imports the models directly. Every version is cycled on rerun:
importing into an active version stores the blob without rebuilding its runtime.
`manage_expression_sets` cycles constraint models through the constraint-version
resource, which deploys them to the solver; an `ExpressionSetVersion.IsActive` update
alone does not.
There are no operations for retired models.

The models' products must exist first. A build loads them at step 8 of `prepare_rlm_org`
(`insert_quantumbit_pcm_data`, `insert_mfg_pcm_data`); on an org without them the import fails.
The manufacturing models do not need the manufacturing core (`mfg_core`, step 30).

## Feature Flags

| Flag | Default | Purpose |
|------|---------|---------|
| `constraints` | `true` | Enable constraint metadata deployment (steps 1-4) |
| `constraints_data` | `true` | Enable constraint data loading and activation (steps 5-15, and step 2); needs `constraints` |
| `qb` | `true` | QuantumBit dataset family gate (steps 6-10) |
| `mfg` | `false` | Manufacturing dataset family gate (steps 11-15) |

Constraint data loads by default (`constraints_data` is `true` in `project.custom` in `cumulusci.yml`; the CML imports also need `qb` or `mfg`). Set `constraints_data: false` to skip it; `constraints` separately gates the constraint metadata and setup. To run constraint setup on its own, run:

```bash
cci flow run prepare_constraints --org <cci_alias>
```

### `constraints_data` needs `constraints`

Both are on by default, so to build without constraints turn off both. With only `constraints` off, the
flag check stops the build at its start (rule `constraints-data-needs-constraints`): step 1 is skipped, so
before step 2 nothing turns on the setting that gives the transaction processing types their rule engine field.

Do not use `flag_rules_allow` for this rule on a new org. The build then runs until step 24 of
`prepare_rlm_org`, this flow, and stops at `insert_qb_transactionprocessingtypes_data`, which reports the
missing `RuleEngine` field. That load passes only on an org where the setting is already on, such as one
built earlier with `constraints` on. This flow run on its own has no flag check, and stops at the same load.

## Constraint Model Data Plans

Constraint model data is stored in `datasets/constraints/qb/` and `datasets/constraints/mfg/`, with one directory per model:

```
datasets/constraints/
├── qb/
│   ├── Server2/              # 81 ESC records (41 Type + 40 Port), hardware
│   └── QuantumBitBundle/     # 61 ESC records (33 Type + 28 Port), software and cart rules
└── mfg/
    ├── genSet/               # 467 ESC records (236 Type + 231 Port), generator set and switchgear
    └── fuelCell/             # 29 ESC records (15 Type + 14 Port), fuel cell
```

Each directory contains:
- CSV files for ExpressionSet, ExpressionSetDefinitionVersion, ExpressionSetDefinitionContextDefinition, ExpressionSetConstraintObj, Product2, ProductClassification, ProductRelatedComponent
- A `blobs/` subdirectory with the ConstraintModel blob — **plain-text CML**, uploaded verbatim (not compiled)

For detailed information on the data plan format, export/import workflows, and polymorphic resolution, see the [Constraints Utility Guide](../../datasets/constraints/README.md).

## TransactionProcessingType Data Plan

The data plan for Transaction Processing Types is located at:

- `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes`

It is loaded by `insert_qb_transactionprocessingtypes_data` (step 2), after `deploy_post_constraints`. `TransactionProcessingType.RuleEngine` is on the object only once that deploy has turned `enableAdvancedConfigurator` on; without it the load fails, because it could not set the field.

If you need to manage TransactionProcessingType records directly (outside the SFDMU plan), use:

```bash
cci task run manage_transaction_processing_types -o operation list
```

## post_constraints Metadata

The `unpackaged/post_constraints` bundle contains metadata that must deploy **after** the constraint fields exist. This includes:

- `RLM_QuoteItemTrigger` and `RLM_OrderItemTrigger`: give each new amendment, renewal or cancellation line the asset's saved
  `RLM_ConstraintEngineNodeStatus__c`, so the next solve keeps the customer's answers
  ([what was measured](../../skills/asset-lifecycle-changes/references/amendments-and-attributes.md#order-output-and-saved-answers)). Help lists
  both as a setup step. They share `RLM_ConstraintNodeStatusHandler`; the test classes are in `classes/`
- `RLM_AssetActionSourceTrigger`, and its test class `RLM_AssetActionSourceTriggerTest`: fills a
  blank `RLM_ConstraintEngineNodeStatus__c` on each new asset action source from its order product
  (directly, or through the order product detail), so the next amendment keeps the configurator's answers.
  On an org with the manufacturing licenses a test can't insert these rows, so no test covers this trigger there: check it by
  activating an order, and expect a deploy that enforces trigger coverage to report it
- `RLM_ConstraintEngineNodeStatus__c` fields on AssetActionSource, OrderItem, and QuoteLineItem
- `RLM_Constraints.permissionset-meta.xml`
- IndustriesConstraints and ProductDiscovery settings
- The `ExpressionSet` criteria sharing rule `RLM_Constraint_Models_Read`, which shares
  constraint-model Expression Sets (`UsageType = Constraint`) Read with all internal users.
  A non-admin's first configuration-rules run on a cold solver (any template-spun org) redeploys
  the models as that user and must be able to read those records.

Constraint UX layouts and pages are assembled from `templates/` by the UX task.

This ordering avoids missing field errors during `deploy_full`.

## Context Updates

The `apply_context_constraint_engine_node_status` task (step 4) applies context attribute additions, mappings, and tags for `RLM_SalesTransactionContext`. This includes:

- **SObject attribute mappings** -- standard field-to-context mappings
- **Context-to-context mappings** (`mappingType: CONTEXT`) -- these link the `ConstraintEngineNodeStatus` attribute to another context definition. For CONTEXT-type rules, the task sets `MappedContextDefinition` on the `ContextNodeMapping` sObject directly via the REST API, because the Connect write that creates the node mapping cannot carry it. This ensures the UI correctly shows **"Context Definition"** as the Mapping Source. It is set in the run that creates the node mapping. An org where an earlier version left it empty is repaired by running this task again.

For full plan structure, verification output details, and the sObject API workaround, see:

- [Context Service Utility docs](../references/context-service-utility.md)

## Setup Page Automation

Before constraint data can be imported, three Revenue Settings must be configured. The first two cannot be set via Metadata API. The third is on once step 1 has run, so step 5 only checks it [Measured: 2026-12-27, 264, scratch]:

1. **Default Transaction Type** must be set to "Advanced Configurator"
2. **Set Up Asset Context for Product Configurator** must be set (default: `RLM_AssetContext`)
3. **Set Up Configuration Rules and Constraints with Constraints Engine** toggle must be enabled

The `enable_constraints_settings` task (step 5) handles all three using Robot Framework browser automation, following the same pattern as `enable_timeline`. It requires the same Robot Framework / SeleniumLibrary / webdriver-manager dependencies (see [Prerequisites](local-installation.md#setup-for-headless-robot-runs)).

The Asset Context field uses the same combobox-recipe LWC pattern as the Pricing and Usage Rating fields — a `div.container-combobox-recipe` inside its own `<li>` setup-assistant step. All XPath selectors are scoped to the Asset Context `<li>` element to prevent cross-section interference. The automation clears any previously set value (pill) before selecting the target, and `configure_revenue_settings` (inside `prepare_revenue_settings`, called at `prepare_rlm_org` step 26) does **not** touch this field, preventing accidental clearing of the value set during the constraints phase.

All values are configurable via `cumulusci.yml` task options:

```yaml
enable_constraints_settings:
  options:
    default_transaction_type: Advanced Configurator
    asset_context: RLM_AssetContext
```

To run manually:
```bash
cci task run enable_constraints_settings --org <org>
```

## Revenue Settings Automation

In addition to the constraints-specific settings above, the `prepare_rlm_org` flow includes two Revenue Cloud configuration steps that run after the core data/metadata is deployed (and before the feature-extension, UX, and decision-table-refresh steps):

### configure_revenue_settings (step 26 of prepare_rlm_org)

Runs inside `prepare_revenue_settings` and automates general Revenue Settings page configuration via Robot Framework:

- **Pricing Procedure** -- set to `RLM Revenue Management Default Pricing Procedure` (combobox-recipe, `<li>`-scoped); a different procedure already selected there is kept, with a warning, unless the `pricing_procedure` option is passed
- **Usage Rating Procedure** -- set to `RLM Default Rating Discovery Procedure` (combobox-recipe, `<li>`-scoped; page reload between Pricing and Usage Rating ensures clean dropdown state)
- **Instant Pricing** toggle -- enabled (shadow DOM toggle via JavaScript)
- **Create Orders Flow** -- set to `RLM_CreateOrdersFromQuote` (text input)
- **Create Contracts Flow** -- optionally set to `RLM_CreateContractFromQuote` (text input, when `utils` is on)
- **Manage Assets Flow** -- optionally set to `RLM_ARC_Assets` (text input, when `utils` is on)

All values are configurable via `cumulusci.yml` task options. All procedure field selectors are scoped to their parent `<li>` setup-assistant step, making it impossible to accidentally interact with the Asset Context field. The Asset Context field is **not** configured in this step; it is handled exclusively by `enable_constraints_settings`.

### reconfigure_pricing_discovery (step 27 of prepare_rlm_org)

Runs inside `prepare_pricing_discovery`. In some scratch orgs, Salesforce autoproc creates `Salesforce_Default_Pricing_Discovery_Procedure` with an incorrect context definition. Where it exists, this Python CCI task performs the deactivate-reconfigure-reactivate cycle below via REST API; where it does not, the task activates `RLM_DefaultPricingDiscoveryProcedure` instead:

1. Deactivates the expression set version
2. Updates the `ExpressionSetDefinitionContextDefinition` junction to point at `RLM_SalesTransactionContext`
3. Sets Rank to `1` and StartDateTime to `2020-01-01T00:00:00.000Z`
4. Reactivates the version

The task is idempotent -- if the context definition is already correct, it skips the update. The repo's metadata version (`Salesforce_Pricing_Discovery_Procedure.expressionSetDefinition-meta.xml`) is in `.forceignore` to avoid deployment conflicts with the autoproc version.

```bash
cci task run reconfigure_pricing_discovery --org <org>
```

## Deprecated Plans

The following historical SFDMU constraint data plans were removed and are not
checked in. Their names are listed for migration context, not as available paths:

- `qb-constraints-product`
- `qb-constraints-component`
- `qb-constraints-consolidated`
- `qb-constraints-prc-aisummit`
- `mfg-constraints-p`
- `mfg-constraints-prc`

The qb plans were early attempts at loading constraint data via SFDMU that could not handle the polymorphic `ReferenceObjectId` field on `ExpressionSetConstraintObj`. The two manufacturing plans held part of the `RLM_MFG_GeneratorSet` model, and no build loaded them. All have been replaced by the [CML utility and current plans](../../datasets/constraints/README.md); the build imports the manufacturing models from `datasets/constraints/mfg/`.
