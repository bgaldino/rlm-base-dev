---
name: cci-orchestration
description: >-
  CumulusCI tasks, flows and feature flags, CCI versus sf org aliases, and cleanup of
  expired or deleted scratch orgs. Use when editing cumulusci.yml, authoring a Python CCI task,
  sequencing build steps, working out why a flow step ran or was skipped, clearing
  stale aliases and defaults, invalid auth and orphaned .sf/.sfdx state, or previewing or
  emptying an org's Recycle Bin.
metadata:
  area: builds
  title: "CCI Orchestration"
  router: "Work with CCI tasks/flows/CLI, or clean expired orgs and stale SF auth; preview or empty an org's Recycle Bin (`cci-orchestration/references/recycle-bin.md`); write a Python CCI task class (`cci-orchestration/references/custom-task-authoring.md`)"
  index_note: "Python tasks: `cci-orchestration/references/custom-task-authoring.md`"
  version: "2.3.1"
  writes_org: "true"
  destructive: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "none"
---

# CumulusCI Orchestration Skill

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

CumulusCI (CCI) is the automation engine for this Salesforce project. This skill covers general CCI
concepts, CLI usage, and this project's specific configuration.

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
- **DO NOT** purge a Recycle Bin (`empty_recycle_bin.py` or its task with `execute`, or the flow `purge_recycle_bin`
  outside a build) without the user's yes for that org: nothing restores a purged record. Preview first, read its list.
  The yes must name the read-back too: it is a second purge. Without it, report "unverified: human must read back".
  `--exclude` and `--objects` do not protect all that you leave out: read `references/recycle-bin.md` first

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
sf org display --target-org <sf_alias_or_username>  # org details (never cci org info: see below)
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

When CCI creates a scratch org, it registers the org with `sf` CLI using a
**prefixed alias**: `<project_name>__<cci_alias>`. `cci org connect` does not.

For this project (`rlm-base`):

| CCI Alias | SF CLI Alias | Username (example) |
|-----------|-------------|-------------------|
| `beta` | `rlm-base__beta` | `test-fed654cba321@example.com` |
| `dev-sb0` | `rlm-base__dev-sb0` | `test-abc123def456@example.com` |
| `tfid-cdo` | `rlm-base__tfid-cdo` | `test-def456abc123@example.com` |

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

# Get an org's username, instance URL, etc. Never cci org info: if the
# scratch org is expired or not created yet, it creates one
sf org display --target-org rlm-base__beta
```

In a Python task: [org identity](references/custom-task-authoring.md#org-identity-in-python-tasks). To connect a sandbox or
another org that is not a scratch org: [both logins](references/common-workflows.md#connected-non-scratch-orgs).

---

## Project Configuration (`cumulusci.yml`)

`cumulusci.yml` has these sections:

### 1. Scratch Org Definitions (`orgs.scratch`)

Scratch org configs in `orgs/`: `beta` / `dev` / `ent` / `ent-mfg` at the root, sandbox-derived shapes in `orgs/internal/`, and
Trialforce-based orgs in `orgs/tfid/`.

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

Boolean flags control which features are deployed. For what the common ones do, read
[`project-configuration.md`](references/project-configuration.md#common-feature-flags). A task step names a flag in its `when:`
clause, alone or in a compound condition (**`when:` Clause Reference** below).

Some flags need each other: run `cci task run check_flag_rules` (no org) after changing flags. How the rules in
`config/flag_rules.yml` work, and when to add one: [`project-configuration.md`](references/project-configuration.md#flags-that-need-each-other).

> For the complete list of flags, defaults, and every `when:` clause referencing
> them, read `skills/cci-orchestration/references/feature-flags.md`.

### 4. YAML Anchors (`project.custom`)

YAML anchors (`&name`, used as `*name` in task and flow options) hold repo-owned permission set lists, decision table lists,
context definition settings, dataset paths and sleep durations. The platform's licenses, permission sets and groups are not
anchors: they are the `sets` of `config/access_catalog.yml`, which a step names with `task: assign_org_access` and
`options: {access_set: <name>}`. Anchor names: [`project-configuration.md`](references/project-configuration.md#yaml-anchors).

### 5. Tasks (`tasks`)

Name a new task by its job, such as `insert_`, `delete_`, `extract_`, `activate_` or `refresh_dt_`: see the
[naming convention](references/project-configuration.md#task-names).

Every task must have a `group` and `description`. The `class_path` points to
either a built-in CCI class or a custom class in `tasks/`.

> For the complete task listing by group with descriptions and options, read
> `skills/cci-orchestration/references/tasks-reference.md`.

### 6. Flows (`flows`)

Flows are organized as a hierarchy. The main entry point is `prepare_rlm_org`
(37 steps, numbered 1-38, no 34), which calls sub-flows:

```
prepare_rlm_org
├── 1. prepare_core (flag check, PSLs, PSGs, context defs, deploy_pre)
├── 2. prepare_decision_tables
├── 3. prepare_expression_sets
├── 4. prepare_payments
├── 5. deploy_full (force-app/main/default)
├── 6. prepare_price_adjustment_schedules
├── 7. prepare_quantumbit (build support, tools [utils], approvals, brand, integrations)
├── 8. prepare_product_data (qb product images, PCM with their URLs, Q3, org-default configurator flow, then mfg images and PCM [mfg])
├── 9. prepare_pricing_data (pricing reload in place, CPI price revision data, mfg pricing [mfg]; first search index [index_and_search])
├── 10. prepare_docgen
├── 11. prepare_dro
├── 12. prepare_tax
├── 13. prepare_billing
├── 14. prepare_collections [gated on collections]
├── 15. prepare_analytics
├── 16. prepare_clm
├── 17. prepare_rating (reload in place + activate for rating+rates)
├── 18. apply_context_approvals [approvals]
├── 19. activate_and_deploy_expression_sets (with the approval steps when approvals is on)
├── 20. prepare_tso (tso; template org permission sets on every build)
├── 21. prepare_procedureplans
├── 22. prepare_prm
├── 23. prepare_agents
├── 24. prepare_constraints
├── 25. prepare_guidedselling [QuantumBit scripts and data on qb; manufacturing scripts, fields and data on mfg_guidedselling]
├── 26. prepare_revenue_settings
├── 27. prepare_pricing_discovery (last step starts the PCM catalog search index build, async)
├── 28. prepare_large_stx [gated on large_stx]
├── 29. prepare_personas [gated on personas]
├── 30. prepare_manufacturing [gated on mfg_core; mfg context plan and fulfillment data on mfg; document templates on mfg_docgen; account forecasting on mfg_aaf; rebates on mfg_rebates]
├── 31. prepare_ux [gated on ux]
├── 32. prepare_scratch [gated on sample_data] (any org type)
├── 33. refresh_all_decision_tables
├── 35. purge_recycle_bin (scratch orgs only)
├── 36. prepare_mcp [gated on mcp; custom server on mcp_custom_server]
├── 37. stamp_git_commit
└── 38. wait_for_org_readiness (waits for the async work of steps 27 and 33)
```

`[gated on <flag>]` means the flag turns that sub-flow's work off, but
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

The Python files in `tasks/` define custom CCI task classes: SFDMU data operations, REST, Connect and Tooling API calls,
metadata deploys, Robot Framework wrappers, PRM and CML. To find the class that already does a job, and its base class, read
[`project-configuration.md`](references/project-configuration.md#custom-task-classes).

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

To write one or preview: [flags](references/common-workflows.md#write-one-reference).

---

## Common Workflows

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
and `<sf_alias_or_username>` with `sf`. Three writes belong here:

- **`stamp_git_commit`** (also a step of `prepare_rlm_org`; `prepare_ux` ends with it and `prepare_snapshot_org` runs it as `stamp_snapshot_org` just before its readiness wait, both writing history only). Wait for: none (synchronous). The
  task is non-fatal and logs a failed write as a warning, so the exit code proves nothing. Read it back:
  `python -m scripts.build_stamp read --target-org <sf_alias_or_username> --record all --json`
  (from the repository root). Note the time before running the task (`START=$(date -u +%Y-%m-%dT%H:%M:%SZ)`), then assert the
  newest record is this write, not an older one on the same commit and flow:
  `jq -e --arg s "$START" '.[0].run.stamped_at >= $s and .[0].git.commit == "'"$(git rev-parse HEAD)"'" and .[0].run.flow == "<flow>"'`
  (`manual` unless you passed `flow_name`), plus a `Latest` entry (`.[] | select(.record_name == "Latest")`) for a full build.
  A refused write leaves the earlier record in place, so a stamp time before `$START` means the stamp did not land.
  `python -m scripts.build_stamp write` does this read-back itself (exit 0). The type comes with the build-support bundle (`deploy_post_build_support`): on an org without it the stamp cannot land.
  Format and fields: `docs/features/git-commit-stamping.md`.
- **A Recycle Bin purge**: [its read-back](references/recycle-bin.md#read-back), which is itself a purge run.
- **A full build** is run through the harness and read back as in the `build-harness` skill's
  Org read-back, not from the flow's exit code.

## Sub-Files

- `references/org-cleanup.md` — read before cleaning CCI/SF org registries, invalid auth,
  aliases/defaults, or residual `.sf`/`.sfdx` files. Drives `scripts/ai/org_cleanup.py`.
- `references/custom-task-authoring.md` — read before writing Python CCI tasks.
- [`project-configuration.md`](references/project-configuration.md) — this project's scratch org configs, common flags and the
  rules between them, YAML anchors, task names and custom task classes by category.
- `references/common-workflows.md` — command recipes for the usual tasks and flows; connecting an org that is not a scratch org.
- `references/recycle-bin.md` — read before previewing or purging an org's Recycle Bin. Drives
  `python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias>`, a preview without `--execute`. `<skill_dir>` is
  the folder this `SKILL.md` is in. It needs the Python package `requests`.
- `references/tasks-reference.md`, `references/flows-reference.md`, `references/feature-flags.md` — generated
  task, flow, and feature-flag references; regenerate after configuration edits.

## Related Skills

- **SFDMU Data Plans** — `skills/sfdmu-data-plans/SKILL.md`
- **Build Harness** — `skills/build-harness/SKILL.md`
- **Revenue Cloud Data Model** — `skills/revenue-cloud-data-model/SKILL.md`
- **Repository Integration** — `skills/repo-integration/SKILL.md`
- **Troubleshooting** — `skills/troubleshooting/SKILL.md`; `sf` from a sandboxed agent (`cci` cannot run there): `skills/toolchain/references/sandboxed-agents.md`
