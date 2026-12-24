---
name: cci-orchestration
description: >-
  CumulusCI tasks, flows and feature flags, CCI versus sf org aliases, and cleanup of
  expired or deleted scratch orgs. Use when editing cumulusci.yml, authoring a Python CCI task,
  sequencing build steps, working out why a flow step ran or was skipped, or clearing
  stale aliases and defaults, invalid auth and orphaned .sf/.sfdx state.
metadata:
  area: builds
  title: "CCI Orchestration"
  router: "Work with CCI tasks/flows/CLI, or clean expired orgs and stale SF auth; write a Python CCI task class (`cci-orchestration/references/custom-task-authoring.md`)"
  index_note: "Python tasks: `cci-orchestration/references/custom-task-authoring.md`"
  version: "1.0.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# CumulusCI Orchestration Skill

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when working with CumulusCI (CCI) — the automation engine for
this Salesforce project. It covers general CCI concepts, CLI usage, and this
project's specific configuration.

## Quick Rules

1. CCI alias `beta` ≠ SF CLI alias `rlm-base__beta`. Never mix them.
2. Every task needs `group:` and `description:`. Every flow needs `group:`.
3. After editing `cumulusci.yml`: `python scripts/ai/generate_cci_reference.py`
4. Use `when: project_config.project__custom__<flag>` to gate steps — on `task:`
   steps only. CCI discards a `when:` on a `flow:` step; gate the child steps.
5. In Python tasks: `self.org_config.username` for CLI, `.access_token` for REST only.
6. `prepare_rlm_org` has strict ordering — don't add steps out of dependency order.
7. For local org/auth cleanup, read `references/org-cleanup.md` first; preserve live orgs,
   Dev Hubs, reusable shapes, and any entry whose lifecycle is uncertain.
   `cci org remove` deletes a scratch org remotely; it is not a local cleanup.

## DO NOT

- **DO NOT** pass `access_token` to `sf` CLI commands — use `org_config.username`
- **DO NOT** skip `group:` on tasks or flows — required for `cci task/flow list`
- **DO NOT** use CCI alias with `sf` CLI (`sf data query --target-org beta` fails)
- **DO NOT** add steps to `prepare_rlm_org` before their dependencies are deployed
- **DO NOT** put `when:` on a `flow:` step — CCI silently discards it and the child
  flow runs unconditionally. `tests/test_cumulusci_when_guards.py` fails on this

---

## What is CumulusCI?

CumulusCI is a Python-based automation framework for Salesforce projects. It
provides:

- **Tasks** — single units of work (deploy metadata, load data, run Apex, etc.)
- **Flows** — ordered sequences of tasks and sub-flows
- **Orgs** — named org configurations (scratch orgs, sandboxes, persistent)
- **Feature flags** — boolean settings that gate task/flow execution via `when:`
  clauses

Configuration lives in `cumulusci.yml` at the project root.

---

## CLI Quick Reference

### Task commands

```bash
cci task list                           # list all tasks, grouped
cci task info <task_name>               # show task description, options, class
cci task run <task_name> --org <alias>   # run a single task against an org
cci task run <task_name> -o key value   # pass an option override
```

### Flow commands

```bash
cci flow list                           # list all flows, grouped
cci flow info <flow_name>               # show flow steps and conditions
cci flow run <flow_name> --org <alias>  # run a flow against an org
```

### Org commands

```bash
cci org list                            # list all configured orgs
cci org info <alias>                    # show org details (username, instance)
cci org scratch <config> <alias>        # create a scratch org
cci org connect <alias>                 # connect to a persistent org (sandbox/prod)
cci org default <alias>                 # set the default org
cci org scratch_delete <alias>          # delete a scratch org
cci org browser <alias>                 # open org in browser
```

### Useful flags

```bash
--org <alias>           # target org (overrides default)
-o <key> <value>        # override a task/flow option
--debug                 # verbose CCI debug logging
--no-prompt             # skip confirmation prompts
```

---

## Org Identity: CCI vs SF CLI

CCI and the `sf` CLI maintain **separate org registries** with different
alias formats. This is the most common source of "org not found" errors.

### How it works

When CCI creates a scratch org (`cci org scratch`) or connects a persistent
org (`cci org connect`), it registers the org with `sf` CLI using a
**prefixed alias**: `<project_name>__<cci_alias>`.

For this project (`rlm-base`):

| CCI Alias | SF CLI Alias | Username (example) |
|-----------|-------------|-------------------|
| `beta` | `rlm-base__beta` | `test-ngmbbmqzezhx@example.com` |
| `dev-sb0` | `rlm-base__dev-sb0` | `test-abc123def456@example.com` |
| `tfid-cdo` | `rlm-base__cdo_mar4` | `test-jfzdy5ykbhi1@example.com` |

### Which identifier to use where

| Context | Use | Example |
|---------|-----|---------|
| `cci task run` / `cci flow run` | CCI alias (`--org`) | `cci task run insert_quantumbit_pricing_data --org beta` |
| `sf data query` / `sf apex run` | SF CLI alias or username (`--target-org`) | `sf data query -q "SELECT Id FROM Account" --target-org rlm-base__beta` |
| `sf org open` | SF CLI alias or username (`-o`) | `sf org open -o rlm-base__beta` |
| Python task `self.org_config` | Always use `.username` for CLI calls | `self.org_config.username` returns the full username |
| Python task REST API | Use `.access_token` + `.instance_url` | Never pass `access_token` to CLI commands |
| Robot Framework `ORG_ALIAS` | Username (passed by the Python wrapper) | The wrapper reads `self.org_config.username` |

### Finding the right identifier

```bash
# List CCI orgs (shows CCI aliases)
cci org list

# List SF CLI orgs (shows sf aliases with rlm-base__ prefix)
sf org list

# Get full details for a CCI org (shows username, instance URL, etc.)
cci org info beta

# Get SF CLI details
sf org display --target-org rlm-base__beta
```

### Critical rules for Python tasks

1. **Never pass `access_token` to `sf` CLI commands** — it fails auth
   and leaks secrets via logs/shell history
2. **Always use `org_config.username`** when building `sf` CLI commands
   (e.g., `sf apex run --target-org {username}`)
3. **Use `access_token` + `instance_url` only** for direct REST API calls
   via `requests`
4. **CCI org name != SF CLI alias** — `self.org_config.name` returns
   the CCI alias (e.g., `beta`), not the SF CLI alias
   (`rlm-base__beta`). For CLI commands, always prefer
   `self.org_config.username` (the actual Salesforce username)

### Connected (non-scratch) orgs

Orgs connected via `cci org connect <alias>` follow the same prefix
pattern. The username is typically the user's actual Salesforce login
(e.g., `user@company.com`), not a generated test address.

```bash
# Connect a sandbox
cci org connect my-sandbox

# CCI uses: --org my-sandbox
# SF CLI uses: --target-org rlm-base__my-sandbox
#   or: --target-org user@company.sandbox.com
```

---

## Project Configuration (`cumulusci.yml`)

This project's `cumulusci.yml` (~3275 lines) is organized into these sections:

### 1. Scratch Org Definitions (`orgs.scratch`)

Scratch org configs in `orgs/` (organized into subfolders). Key orgs:
- `beta` / `dev` / `ent` — standard development (root)
- `orgs/internal/` — sandbox-derived shapes (dev-sb0, dev-r1, ent-sb0, etc.)
- `orgs/tfid/` — Trialforce-based orgs (tfid-cdo, tfid-cdo-rlm, tfid-pde, tfid-sdo, tfid-qb-tso, etc.)

### 2. Project Settings (`project`)

```yaml
project:
  name: rlm-base
  package:
    name: rlm-base
    api_version: "68.0"    # Winter '27 (Release 264)
  source_format: sfdx
```

### 3. Feature Flags (`project.custom`)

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

Some flags need each other. `config/flag_rules.yml` lists the combinations a build cannot finish
with (error), and some where a flag does nothing or only part of its work (warning), and `check_flag_rules` (`prepare_core` step 0, and the
harness before it creates an org) reads it. Run `cci task run check_flag_rules` after changing flags;
it needs no org. `flag_rules_allow` builds past an error rule, by id
([how](../../docs/guides/build-harness.md#contradicting-flags)). When a new gate makes one flag need
another, fix the build first; if nobody needs the two apart, add a rule. `tests/test_flag_rules.py`
fails when a flag set that breaks no rule names a component it does not deploy.

> For the complete list of flags, defaults, and every `when:` clause referencing
> them, read `skills/cci-orchestration/references/feature-flags.md`.

### 4. YAML Anchors (`project.custom`)

The file uses YAML anchors (`&name`) extensively for:
- **Repo-owned permission set lists** (`&ps_quantumbit`, `&ps_docgen`, etc.). The platform's licenses,
  permission sets and groups are not anchors: they are the `sets` of `config/access_catalog.yml`, which a step
  names with `task: assign_org_access` and `options: {access_set: <name>}`
- **Decision table lists** (`&dt_rating_decision_tables`, etc.)
- **Context definition settings** (`&sales_transaction_context_name`, etc.)
- **Dataset paths** (`&quantumbit_product_dataset`, etc.)
- **Sleep durations** (`&sleep_default`)

These anchors are referenced with `*name` in task/flow options.

### 5. Tasks (`tasks`)

~197 custom task definitions using this naming convention:
- `insert_qb_{plan}_data` / `insert_quantumbit_{plan}_data` — load a data plan
- `delete_qb_{plan}_data` / `delete_quantumbit_{plan}_data` — delete plan data
- `extract_qb_{plan}_data` — extract from org to CSV
- `test_qb_{plan}_idempotency` — idempotency test
- `activate_{thing}` — run Apex activation script
- `deploy_*` — deploy metadata bundles
- `refresh_dt_*` — refresh decision tables
- `manage_*` — comprehensive management tasks (list, query, activate, etc.)

Every task must have a `group` and `description`. The `class_path` points to
either a built-in CCI class or a custom class in `tasks/`.

> For the complete task listing by group with descriptions and options, read
> `skills/cci-orchestration/references/tasks-reference.md`.

### 6. Flows (`flows`)

Flows are organized as a hierarchy. The main entry point is `prepare_rlm_org`
(36 steps, numbered 1-38; there is no step 31 or 34), which calls sub-flows:

```
prepare_rlm_org
├── 1. prepare_core (flag check, PSLs, PSGs, context defs, deploy_pre)
├── 2. prepare_decision_tables
├── 3. prepare_expression_sets
├── 4. prepare_payments
├── 5. deploy_full (force-app/main/default)
├── 6. prepare_price_adjustment_schedules
├── 7. prepare_quantumbit (build support, tools [utils], approvals, QB metadata)
├── 8. prepare_product_data (qb product images, PCM with their URLs, Q3, org-default configurator flow)
├── 9. prepare_pricing_data (pricing reload in place, CPI price revision data)
├── 10. prepare_docgen
├── 11. prepare_dro
├── 12. prepare_tax
├── 13. prepare_billing
├── 14. prepare_collections [child steps gated on collections]
├── 15. prepare_analytics
├── 16. prepare_clm
├── 17. prepare_rating (reload in place + activate for rating+rates)
├── 18. apply_context_approvals [approvals]
├── 19. activate_and_deploy_expression_sets (with the approval steps when approvals is on)
├── 20. prepare_tso (TSO-specific PSGs, permission sets, deploy)
├── 21. prepare_procedureplans
├── 22. prepare_prm
├── 23. prepare_agents
├── 24. prepare_constraints
├── 25. prepare_guidedselling
├── 26. prepare_revenue_settings
├── 27. prepare_pricing_discovery (last step starts the PCM catalog search index build, async)
├── 28. prepare_large_stx [child steps gated on large_stx]
├── 29. prepare_personas [child steps gated on personas]
├── 30. prepare_ux [child steps gated on ux]
├── 32. prepare_scratch (scratch-only Account, Contact, BillingAccount data)
├── 33. refresh_all_decision_tables
├── 35. empty_recycle_bin (scratch orgs only)
├── 36. prepare_mcp [child steps gated on mcp; custom server on mcp_custom_server]
├── 37. stamp_git_commit
└── 38. wait_for_org_readiness (waits for the async work of steps 27 and 33)
```

`[child steps gated on <flag>]` means the flag turns that sub-flow's work off, but
the gate lives on the sub-flow's own `task:` steps. The `prepare_rlm_org` step that
calls it carries no `when:` — CCI would discard one there.

> For the complete flow listing with all steps and `when:` conditions, read
> `skills/cci-orchestration/references/flows-reference.md`.

---

## `when:` Clause Reference

⚠ **`when:` is read on `task:` steps only.** `FlowCoordinator._visit_step` copies the
guard into the `StepSpec` inside its `if "task" in step_config:` branch; the `if "flow"`
branch expands the child steps and never reads it. A `when:` on a `flow:` step is
therefore **discarded**, and the child flow runs unconditionally — silently, with nothing
logged. To gate a sub-flow, put the guard on each of its child `task:` steps.
`tests/test_cumulusci_when_guards.py` rejects any new occurrence.

CCI evaluates `when:` as a Python expression at runtime. Available variables:

| Variable | Type | Description |
|----------|------|-------------|
| `project_config.project__custom__<flag>` | varies | Feature flag from `project.custom` |
| `org_config.scratch` | bool | `True` if the target org is a scratch org |

Operators: `and`, `or`, `not`, parentheses for grouping.

Examples:
```yaml
when: project_config.project__custom__billing
when: project_config.project__custom__dro and project_config.project__custom__qb
when: org_config.scratch and not project_config.project__custom__tso
when: "project_config.project__custom__quantumbit or project_config.project__custom__tso"
when: "not (project_config.project__custom__quantumbit or project_config.project__custom__tso)"
```

---

## Custom Task Classes (`tasks/`)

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

> For detailed task authoring guidance (base class selection, option patterns,
> `_run_task` conventions), read `skills/cci-orchestration/references/custom-task-authoring.md`.

---

## Self-Updating Reference Files

Three files in `skills/cci-orchestration/` are **auto-generated** from `cumulusci.yml`:

- `references/tasks-reference.md` — all tasks by group
- `references/flows-reference.md` — all flows with step trees
- `references/feature-flags.md` — feature flags with usage index

**To regenerate after editing `cumulusci.yml`:**

```bash
python scripts/ai/generate_cci_reference.py
```

Subset generation:
```bash
python scripts/ai/generate_cci_reference.py --tasks-only
python scripts/ai/generate_cci_reference.py --flows-only
python scripts/ai/generate_cci_reference.py --flags-only
python scripts/ai/generate_cci_reference.py --dry-run
```

---

## Common Workflows

<a name="common-workflows"></a>

Moved to [`common-workflows.md`](references/common-workflows.md#common-workflows): command recipes for the usual CCI tasks and flows.

---

## Validation Checks

Offline, no org:

- `python scripts/ai/generate_cci_reference.py` after any `cumulusci.yml` edit, then `git diff` the three
  generated references (`references/tasks-reference.md`, `references/flows-reference.md`, `references/feature-flags.md`).
- `python tests/test_doc_build_steps.py` after inserting or removing flow steps.
- `cci task run validate_setup` (no org) for the local toolchain.
- Tests for the rules above: `tests/test_cumulusci_when_guards.py` (no `when:` on a `flow:` step),
  `tests/test_cci_task_org_option.py` (a task that reads `org_config` accepts `--org`), and
  `tests/test_generate_cci_reference.py`.
- Every task you add or change has `group:` and `description:` (some older tasks lack them, so do not
  gate on all tasks); check the diff, for example `git diff origin/main -- cumulusci.yml`, for each task
  block. A renamed task has no stale name left in `README.md` or `docs/`
  (`rg -n --hidden '<old_name>'`).
- Org cleanup has its own checks in [org-cleanup.md](references/org-cleanup.md#validation-checks).

### Org read-back

A task or flow that exits 0 has not been read back. The read-back belongs to the skill that owns what
the task writes (`sfdmu-data-plans` for a load, `decision-tables` for a refresh, `context-service`,
`constraint-models`, `document-generation`, `expression-sets`); use CCI aliases only with `cci`
and `<sf_alias_or_username>` with `sf`. Two writes belong here:

- **`stamp_git_commit`** (also a step of `prepare_rlm_org`, which runs the `stamp_git_commit` flow). Wait for: none (synchronous). The
  task is non-fatal and logs a deploy failure as a warning, so the exit code proves nothing. Run
  `sf data query -q "SELECT DeveloperName, RLM_Commit_Hash__c, RLM_Full_Commit_Hash__c, RLM_Branch__c, RLM_CCI_Flow__c, RLM_Dirty_Tree__c FROM RLM_Build_Info__mdt" --target-org <sf_alias_or_username>`
  and compare with the checkout the task ran from: one row `Latest`, `RLM_Full_Commit_Hash__c` equal to
  `git rev-parse HEAD`, `RLM_Branch__c` the branch (a detached HEAD resolves differently), and `RLM_CCI_Flow__c`
  the flow name you passed (`manual` by default; `prepare_rlm_org` when the build's `stamp_git_commit` flow ran it). No row, or an older hash, means the stamp did not land.
- **A full build** is run through the harness and read back as in the `build-harness` skill's
  Org read-back, not from the flow's exit code.

## Sub-Files

- `references/org-cleanup.md` — read before cleaning CCI/SF org registries, invalid auth,
  aliases/defaults, or residual `.sf`/`.sfdx` files. Drives `scripts/ai/org_cleanup.py`.
- `references/custom-task-authoring.md` — read before writing Python CCI tasks.
- `references/common-workflows.md` — command recipes for the usual tasks and flows.
- `references/tasks-reference.md`, `references/flows-reference.md`, `references/feature-flags.md` — generated
  task, flow, and feature-flag references; regenerate after configuration edits.

## Related Skills

- **SFDMU Data Plans** — `skills/sfdmu-data-plans/SKILL.md`
- **Build Harness** — `skills/build-harness/SKILL.md`
- **Revenue Cloud Data Model** — `skills/revenue-cloud-data-model/SKILL.md`
- **Repository Integration** — `skills/repo-integration/SKILL.md`
- **Troubleshooting** — `skills/troubleshooting/SKILL.md`; `sf` from a sandboxed agent (`cci` cannot run there): `skills/toolchain/references/sandboxed-agents.md`
