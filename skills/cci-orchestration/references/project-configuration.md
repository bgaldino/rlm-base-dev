# `cumulusci.yml` in this project: orgs, common flags, anchors, task names, groups and task classes

Part of the `cci-orchestration` skill ([`SKILL.md`](../SKILL.md)). Read this to find a scratch org config, what a common flag does, which
flags need each other, an anchor's name, how to name a task, which group it goes in, or the task class that already does a job. The generated references list every task, flow and flag.

## Scratch org definitions

Scratch org configs in `orgs/` (organized into subfolders). Key orgs:
- `beta` / `dev` / `ent` / `ent-mfg` — standard development (root)
- `orgs/internal/` — sandbox-derived shapes (dev-sb0, dev-r1, ent-sb0, etc.)
- `orgs/tfid/` — Trialforce-based orgs (tfid-cdo, tfid-cdo-rlm, tfid-pde, tfid-sdo, tfid-qb-tso, etc.)

## Common feature flags

Boolean flags control which features are deployed. The full list, with the current count, defaults and uses, is in the
generated [`feature-flags.md`](feature-flags.md). Common flags:

| Flag | Default | Purpose |
|------|---------|---------|
| `qb` | `true` | Include QuantumBit product data |
| `tso` | `false` | Trialforce Source Org mode |
| `billing` | `true` | Enable billing features |
| `rating` | `true` | Insert rating design-time data |
| `rates` | `true` | Insert rate cards |
| `ux` | `true` | Assemble/deploy dynamic UX |
| `dro` | `true` | Dynamic Revenue Orchestration |
| `constraints` | `true` | Constraint Builder |
| `prm` | `true` | Partner Relationship Management |
| `docgen` | `true` | Document Generation |
| `utils` | `true` | Optional demo and admin tools (`post_utils`) |

Flags are referenced in flow `when:` clauses:
```yaml
when: project_config.project__custom__billing
```

Compound conditions are supported:
```yaml
when: project_config.project__custom__billing and not project_config.project__custom__refresh
when: org_config.scratch and not project_config.project__custom__tso
```

## Flags that need each other

Some flags need each other. `config/flag_rules.yml` lists the combinations a build cannot finish
with (error), and some where a flag does nothing or only part of its work (warning), and `check_flag_rules` (`prepare_core` step 0, and the
harness before it creates an org) reads it. Run `cci task run check_flag_rules` after changing flags;
it needs no org. `flag_rules_allow` builds past an error rule, by id
([how](../../../docs/guides/build-harness.md#contradicting-flags)). When a new gate makes one flag need
another, fix the build first; if nobody needs the two apart, add a rule. `tests/metadata/test_flag_rules.py`
fails when a flag set that breaks no rule names a component it does not deploy.

## YAML anchors

The file uses YAML anchors (`&name`) extensively for:
- **Repo-owned permission set lists** (`&ps_quantumbit`, `&ps_docgen`, etc.). The platform's licenses,
  permission sets and groups are not anchors: they are the `sets` of `config/access_catalog.yml`, which a step
  names with `task: assign_org_access` and `options: {access_set: <name>}`
- **Decision table lists** (`&dt_rating_decision_tables`, etc.)
- **Context definition settings** (`&sales_transaction_context_name`, etc.)
- **Dataset paths** (`&quantumbit_product_dataset`, etc.)
- **Sleep durations** (`&sleep_default`)

These anchors are referenced with `*name` in task/flow options.

## Task names

Custom task definitions use this naming convention:
- `insert_qb_{plan}_data` / `insert_quantumbit_{plan}_data` — load a data plan
- `delete_qb_{plan}_data` / `delete_quantumbit_{plan}_data` — delete plan data
- `extract_qb_{plan}_data` — extract from org to CSV
- `test_qb_{plan}_idempotency` — idempotency test
- `activate_{thing}` — run Apex activation script
- `deploy_*` — deploy metadata bundles
- `refresh_dt_*` — refresh decision tables
- `manage_*` — comprehensive management tasks (list, query, activate, etc.)

## Groups and descriptions

`cci task list` and `cci flow list` show each task and flow under its `group:`. Use one of these, spelled the same way:

| Group | For |
|-------|-----|
| `Revenue Lifecycle Management` | The core tasks and flows; the default choice |
| `Data Maintenance` | Deleting or resetting a data plan's records; previewing or purging the org's Recycle Bin |
| `Data Management - Extract` | Extracting data from an org to CSV |
| `Data Management - Idempotency` | Idempotency tests |
| `Data Management - Currency` | Exchange rates and converted amounts in the data plans; exchange rates in a running org |
| `UX Personalization` | Assembling flexipages, layouts, profiles and applications; the App Launcher order |
| `E2E Testing` | Robot Framework UI tests |
| `RLM Administration` | Flows that stamp a build's provenance into the org |

A description says which objects the task changes. Do not list the objects it leaves out.

## Custom task classes

The Python files in `tasks/` define this project's custom CCI task classes. The table lists the main ones by category, with the
base class each `class` statement names. It is not complete: the **Class** line of each custom task in the generated
[`tasks-reference.md`](tasks-reference.md) names the class that task runs.

| Category | Classes | Base class |
|----------|---------|------------|
| SFDMU data ops | `LoadSFDMUData`, `ExtractSFDMUData`, `TestSFDMUIdempotency` | `SFDXBaseTask`, `BaseSalesforceTask` (both) |
| SFDMU data ops | `DeleteSFDMUData` | `BaseSalesforceTask` |
| REST/Connect API | `ExtendStandardContext`, `ManageContextDefinition` | `SFDXBaseTask`, `BaseSalesforceTask` (both) |
| REST/Connect API | `RefreshDecisionTable` | `SFDXBaseTask` |
| REST/Connect API | `ManageDecisionTables` | `BaseTask` |
| REST/Connect API | `ManageExpressionSets`, `ManageTransactionProcessingTypes` | `BaseSalesforceTask` |
| Tooling API | `ManageFlows` | `BaseSalesforceTask` |
| Metadata deploy | `AssembleAndDeployUX`, `StampGitCommit` | `SFDXBaseTask` |
| Metadata deploy | `CleanupSettingsForDev` | `BaseSalesforceTask` |
| Metadata deploy | `FixDocumentTemplateBinaries` | `BaseSalesforceApiTask` |
| Metadata deploy (deploy-zip transforms) | `DeployWithFragments`, `DeployWithAwsAccountId` | `Deploy` |
| Robot Framework | `RunE2ETests`, `ReorderAppLauncher`, `EnableAnalyticsReplication`, `ConfigureRevenueSettings`, `EnableConstraintsSettings`, `EnableDocumentBuilderToggle` (Playwright when installed) | `BaseSalesforceTask` |
| Local-only (no org) | `ValidateSetup` | `BaseTask` |
| Community/PRM | `DeployNetworkMetadata` | `Deploy` |
| Community/PRM | `DeployNetworkMetadataWithFragments` | `DeployWithFragments`, `DeployNetworkMetadata` (both) |
| CML (Constraints) | `ExportCML`, `ImportCML` | `CMLBaseTask` (in `tasks/rlm_cml.py`, a `BaseSalesforceTask`) |
| CML (Constraints) | `ValidateCML` | `BaseTask` |
