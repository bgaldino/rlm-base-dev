# `cumulusci.yml` in this project: orgs, common flags, anchors and task classes

Part of the `cci-orchestration` skill ([`SKILL.md`](../SKILL.md)). Read this to find a scratch org config, what a common flag does, an
anchor's name, or the task class that already does a job. The generated references list every task, flow and flag.

## Scratch org definitions

Scratch org configs in `orgs/` (organized into subfolders). Key orgs:
- `beta` / `dev` / `ent` — standard development (root)
- `orgs/internal/` — sandbox-derived shapes (dev-sb0, dev-r1, ent-sb0, etc.)
- `orgs/tfid/` — Trialforce-based orgs (tfid-cdo, tfid-cdo-rlm, tfid-pde, tfid-sdo, tfid-qb-tso, etc.)

## Common feature flags

47 boolean flags control which features are deployed. Common flags:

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

## Custom task classes

This project has 40 Python files in `tasks/` defining 49+ custom CCI task
classes. They fall into these categories:

| Category | Classes | Base Class |
|----------|---------|------------|
| SFDMU data ops | `LoadSFDMUData`, `ExtractSFDMUData`, `DeleteSFDMUData`, `TestSFDMUIdempotency` | `SFDXBaseTask` |
| REST/Connect API | `RefreshDecisionTable`, `ExtendStandardContext`, `ManageContextDefinition`, `ManageDecisionTables`, `ManageExpressionSets`, `ManageTransactionProcessingTypes` | `SFDXBaseTask`, `BaseTask` or `BaseSalesforceTask` |
| Tooling API | `ManageFlows` | `BaseSalesforceTask` |
| Metadata deploy | `AssembleAndDeployUX`, `StampGitCommit`, `CleanupSettingsForDev`, `FixDocumentTemplateBinaries`; `DeployWithFragments`, `DeployWithAwsAccountId` (deploy-zip transforms) | `SFDXBaseTask`; `Deploy` |
| Robot Framework | `RunE2ETests`, `ReorderAppLauncher`, `EnableAnalyticsReplication`, `ConfigureRevenueSettings`, `EnableDocumentBuilderToggle`, `EnableConstraintsSettings` | `BaseTask` |
| Local-only (no org) | `ValidateSetup` | `BaseTask` |
| Community/PRM | `DeployNetworkMetadata`, `DeployNetworkMetadataWithFragments` | yes |
| CML (Constraints) | `ExportCML`, `ImportCML`, `ValidateCML` | `SFDXBaseTask` |
