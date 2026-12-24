---
name: build-harness
description: Run, resume, report, test, or update the local build harness for prepare_rlm_org profiling and the CCI Build Manager TUI. Use when working with scripts/build_harness, .harness run artifacts, harness scenarios, checkpoint resume behavior, TUI scratch org creation, scratch orgs created from a snapshot, or build-harness tests.
metadata:
  area: builds
  title: "Build Harness"
  router: "Run build harness profiles/resume/report"
  writes_org: "true"
  min_door: "build"
  full_doors: "build"
---

# Build Harness

<!-- BEGIN GENERATED: needs -->
**Needs:** To read, plan and run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when working with the local build harness for:

- automated profiling/testing runs of `prepare_rlm_org`
- investigation of `.harness/runs/<run_id>/` artifacts
- implementation or test changes under `scripts/build_harness/`
- creating a scratch org for an end user through the harness/TUI path

## Trigger Conditions

Use this skill when the request includes any of the following:

- **any full org build**: `prepare_rlm_org`, or another flow that builds an org from scratch, including a build that only verifies a change. These always run through the harness, never a bare `cci flow run` (`AGENTS.md` DO NOT 10)
- run, resume, or report a build harness run
- profile `prepare_rlm_org` behavior across `dev`/`ent` scenarios
- investigate harness artifacts in `.harness/runs/<run_id>/`
- modify `scripts/build_harness/`, `scripts/build_harness/tui/`, or `tests/build_harness/`
- explain or change harness scenario flags, checkpointing, failure classification, or TUI behavior
- create a scratch org for a user using the harness TUI
- get a working org fast for a demo, a test run or an A/B comparison, from a snapshot of a built org

## Non-Trigger Conditions

Do **not** use this skill when:

- running a single CCI task, or a flow that changes an org already built, rather than a full org build
- editing SFDMU plans, Robot tests, or metadata not related to harness usage
- deploying metadata or managing scratch orgs outside the harness/TUI path

## Quick Rules

**Every full org build goes through the harness, never a bare `cci flow run prepare_rlm_org`:** only the harness records where a build is and can resume it. Check an org's state with `sf org display`, never `cci org info`, which creates a scratch org for a config that has none.

1. Use stable harness commands from repo root: `python scripts/build_harness/harness.py run|resume|report|profiles`. Run builds from the main checkout or a regular `git clone`, never a git worktree (see **Where to run a build**).
2. Prefer scenario-based runs from `scripts/build_harness/scenarios.json`.
3. For resume, keep scenario id and flags consistent with checkpoint.
4. Use JSON mode (`--format json`) when another agent or script needs structured output.
5. Run focused harness tests after implementation changes: `.harness/tui-venv/bin/python -m pytest tests/build_harness/`.
6. For end-user org creation (TUI), default to shape `ent`, days `30`, alias auto-generated. Harness CLI scenarios take `days` from the scenario instead (`1` today); see **Keep an org for a multi-day build**.
7. **Before creating the org, ask the user to confirm or override all three defaults** (shape, days, alias).
8. Cleanup semantics differ by entrypoint: harness CLI keeps failed orgs for resume; TUI auto-deletes on failure by default only if the org was created in the current run. Set `delete_org_on_failure: false` in `scripts/build_harness/tui/settings.local.json` to preserve failed TUI orgs.

## DO NOT

- **DO NOT** delete scratch orgs without clear user intent.
- **DO NOT** run destructive cleanup steps (`scratch_delete`) on ambiguous aliases.
- **DO NOT** attempt resume when scenario flags changed from checkpoint; re-run instead.
- **DO NOT** bypass the TUI/CLI materialized `cci_project` path when validating runtime flag overrides.
- **DO NOT** edit generated per-scenario `.harness/**/cci_project/cumulusci.yml` as source of truth; edit repo-root `cumulusci.yml` or scenario config instead.
- **DO NOT** start a harness or TUI build from a git worktree. CCI resolves past it to the enclosing checkout, or finds no project at all (see **Where to run a build**).
- **DO NOT** kill a run while an SFDMU load is in progress; it can leave the org's access token in a tracked `export.json` (see **Stopping a run**).

---

## Harness Mental Model

The CLI harness profiles `prepare_rlm_org` by running scenarios from `scripts/build_harness/scenarios.json` against scratch orgs and writing structured artifacts under `.harness/runs/<run_id>/`.

Current scenario matrix, built by a `run` with no `--scenario`:

- `dev-default`
- `ent-default`
- `dev-lightweight`
- `ent-lightweight`

Profiles (`in_matrix: false`), built only when named. `harness.py profiles` lists their shape, flags and last tested build; `profiles --show <id>` prints the flags for `project.custom`:

- `ent-no-brand`
- `ent-baseline`
- `cdo-template` (shape `tfid-cdo`)

`flag_overrides` are merged with `project.custom` defaults from `cumulusci.yml`.

## Command Recipes

### Where to run a build

Start harness and TUI builds from the main checkout or from a regular `git clone`, never from a git
worktree: CumulusCI resolves past it to the enclosing checkout and builds that code, or finds no project.
`cci project info` looks normal there, so check that `test -d .git` succeeds in the folder you start from.

Before any org is created or resumed, the harness checks this and the scenario's flags. **When a build
stops with target `project_root_flags` or `flag_rules`, read
[`build-location-and-preflight.md`](references/build-location-and-preflight.md)** for the cause and whether to retry.

### Run every scenario in the matrix

```bash
python scripts/build_harness/harness.py run
```

### Run selected scenarios

```bash
python scripts/build_harness/harness.py run --scenario dev-default --scenario ent-default
```

### Keep successful orgs for debugging

```bash
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

### Keep an org for a multi-day build

- An org's lifetime is fixed when it is created. Harness CLI: the scenario's `days` (`1` in every shipped
  scenario). TUI: prefilled with `30`, editable in the wizard (1-30). `run` and `resume` have no `--days` option.
- For a longer-lived org, set a larger `days` in a copy of the scenarios file and pass `--scenarios-file <copy>`
  to `run` and to `resume`.
- `--keep-orgs` only skips the delete after a success; it does not lengthen the org's life. Pass it on `resume`
  too, or a successful resume deletes the org.
- Never check an expired org with `cci org info`: it recreates a new, unbuilt org under the same alias. Use
  `sf org display --target-org rlm-base__<alias> --json`.

**Read [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md#keep-an-org-for-a-multi-day-build)
when `resume` is blocked with `org_missing`, `org_probe_timeout` or `org_probe_failed`.**

### Run several builds at once

Concurrent runs are supported for Robot output only. SFDMU loads, the settings files under
`unpackaged/pre/2_settings/` and `unpackaged/post_ux/` are still shared, so overlapping runs can collide there.
Give each run its own `--run-id` and each scenario its own `org_alias_prefix` (or none, so the default
`harness-<scenario_id>` applies). The alias ends in the last 12 characters of the run id (every `run-` removed,
lowercased), so two runs of one scenario whose ids match there, ignoring case, build the same org.
**Read [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md#run-several-builds-at-once)
before starting a second run**, for the commands and naming rules.

### Start an org from a snapshot

`run --snapshot <Name>` creates an org from a snapshot of a built org and runs `prepare_snapshot_org`
(repairs only) instead of `prepare_rlm_org`. **It is never evidence that a build works.** Confirm with the
user before taking a snapshot (a dev hub has few slots), and never take one of an org that was itself created
from a snapshot. **Read [`snapshot-orgs.md`](references/snapshot-orgs.md) before taking a snapshot or creating an org
from one**: it has the ordered steps, what a snapshot does not carry, and what to do when an org fails.

### Resume a failed scenario

```bash
python scripts/build_harness/harness.py resume --run-id <run_id> --scenario <scenario_id>
```

A run started with `--scenarios-file` resumes with the same `--scenarios-file`: resume reloads the
scenario from that file and otherwise reads `scripts/build_harness/scenarios.json`. A `--snapshot`
run built from a scenarios-file copy is no exception. Add `--keep-orgs` to keep the org after a
successful resume.

### Render report

```bash
python scripts/build_harness/harness.py report --run-id <run_id>
```

### Prune old run artifacts (opt-in)

```bash
python scripts/build_harness/harness.py prune --prune-older-than 7d
python scripts/build_harness/harness.py run --prune-older-than 7d
python scripts/build_harness/harness.py report --run-id <run_id> --prune-older-than 7d
```

### JSON mode for agent automation

```bash
python scripts/build_harness/harness.py run --format json
python scripts/build_harness/harness.py resume --run-id <run_id> --scenario <scenario_id> --format json
python scripts/build_harness/harness.py report --run-id <run_id> --format json
```

### Run harness tests

```bash
.harness/tui-venv/bin/python -m pytest tests/build_harness/
```

If the repo-scoped TUI venv is missing:

```bash
python -m venv .harness/tui-venv
.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt
.harness/tui-venv/bin/python -m pytest tests/build_harness/
```

## Run Artifacts to Inspect

`.harness/runs/<run_id>/` holds a CLI run's `run_summary.json` and `report.md`; its `scenarios/<scenario_id>/` holds
`scenario.log`, `step_results.jsonl` and `robot_results/` (the last Robot-backed step only). For the full list, and
the TUI's files, see [`run-artifacts-and-flakes.md`](references/run-artifacts-and-flakes.md#run-artifacts-to-inspect).

## Resume and Failure Policy

The harness executes top-level `prepare_rlm_org` steps in order. On success it writes `checkpoint.json` with:

- `last_successful_step`
- `last_successful_target`
- `org_alias`
- `effective_flags`

On failure, it also records `failed_step` and failure metadata. `resume` starts from the failed step, but blocks if current scenario effective flags differ from checkpoint `effective_flags`.

Exit codes:

- `0` - success
- `10` - scenario/build failure
- `20` - harness configuration/validation error
- `30` - resume blocked

`run_summary.json` includes an agent-facing policy per scenario:

- `recommended_action`: `none`, `resume`, `rerun_full`, `manual_fix_required`
- `confidence`: `high`, `medium`, `low`
- `operator_message`: suggested next command

Failure classes are heuristic:

- `transient`: timeout, network, or platform availability patterns
- `deterministic`: configuration, schema, validation, or metadata patterns
- `unknown`: not clearly classified

### Resumable UI flakes on fresh orgs

Two Robot-backed steps have failed on a freshly created `ent-sb0` org and then passed on `resume` with no change:
`enable_document_builder_toggle` and `configure_product_discovery_settings`. **When a Robot-backed step fails, first
compare its symptom with [the known cases](references/run-artifacts-and-flakes.md#resumable-ui-flakes-on-fresh-orgs).**
For those, resume once before investigating; if the same step fails again, open its Robot log and treat it as a real failure.
Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two builds wrote the same `output.xml`.

---

## End-User Scratch Org Creation (Harness/TUI Path)

Use this path when the user wants a guided scratch org create + build flow.

### Step 1: Confirm defaults and ask for overrides

Before opening the TUI, ask the user to confirm these defaults:

- org shape: `ent`
- days: `30`
- alias: auto-generated

Ask explicitly and allow override of **all three** before creation.

Suggested prompt:
"I can create this with shape `ent`, days `30`, and an auto-generated alias. Do you want to override shape, days, or alias before I start?"

### Step 2: Launch TUI

```bash
./tui-cci
```

If startup exits unexpectedly, run:

```bash
./tui-cci --debug-launch
```

Fallback manual launch:

```bash
python -m venv .harness/tui-venv
.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt
.harness/tui-venv/bin/python -m scripts.build_harness.tui
```

### Step 3: Apply values in wizard

- Step 1: choose org shape (default `ent`, unless user overrode)
- Step 2: set alias and days (default `30`; alias can be generated, then user-approved)
- Step 3: review runtime flag overrides
- Step 4: monitor build output and status

The wizard's flag overrides affect the build itself, not only the display.

### Alias auto-generation guidance

If user accepts auto-generated alias, generate a unique, readable alias (<= 60 chars) with short random suffix, for example:

- `ent-tui-a3f9`

Always share the generated alias with the user before creation.

---

## Safety and Cleanup Behavior

- Scratch org deletion is destructive; confirm intent before manual delete actions.
- Harness CLI default behavior:
  - successful run orgs are deleted automatically
  - failed run orgs are kept for resume
- TUI behavior:
  - failed runs trigger scratch delete only if the org was created in that same TUI run
  - `delete_org_on_failure` defaults to `true`; set it to `false` in `scripts/build_harness/tui/settings.local.json` to preserve the org for inspection
  - alias defaults use `<shape>-tui-<4char>` and retry on collisions
- Use `--keep-orgs` when you need to retain successful orgs for debugging. It prevents the delete only; the org still expires after its `days`, and a later `cci org info <alias>` recreates a new, unbuilt org under the alias (see **Keep an org for a multi-day build**).
- Resume is blocked when checkpoint prerequisites are missing or flags changed; perform a full re-run after fixing blockers.

### Stopping a run

An SFDMU load (`tasks/rlm_sfdmu.py`) writes the target org's access token into the plan's tracked `export.json` and restores the file when the load finishes. A process killed mid-load never restores it. Measured 2026-11-11: stopping a build during step 8 left the org's token in a tracked `datasets/sfdmu/**/export.json`.

- Don't stop a run while an SFDMU load is in progress. Let the step finish, or stop before it starts.
- After any interrupted run, check the checkout the build ran from, before committing anything:

  ```bash
  git grep -l accessToken -- datasets/sfdmu
  git diff --stat -- datasets/sfdmu
  ```

  Tracked plans hold no `accessToken`, so the first command prints nothing on a clean tree. For each file listed that you did not edit yourself, run `git restore -- <file>`. If you did edit it, `git restore` would discard your edits: set `"orgs": []` by hand instead, then review the whole diff, because the load also rewrote the file's formatting (trailing newline, non-ASCII escapes).

## Sub-files

- [`build-location-and-preflight.md`](references/build-location-and-preflight.md): read when a run stops with target
  `project_root_flags` or `flag_rules`, or to see why a worktree build uses the wrong checkout.
- [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md): read before running builds at the
  same time, when an org must outlive a day, or when `resume` says the org is missing or could not be probed.
- [`run-artifacts-and-flakes.md`](references/run-artifacts-and-flakes.md): read when looking for a run's files, or when a
  Robot-backed step fails on a fresh org.
- [`snapshot-orgs.md`](references/snapshot-orgs.md): read before taking a scratch org snapshot, creating an org from one,
  or diagnosing one that fails.
- [`implementation-notes.md`](references/implementation-notes.md): read before changing `scripts/build_harness/` or
  `tui-cci`: key modules, `when:` evaluation, scenario workspaces, profiles' `tested` field, which test covers what, known follow-ups.

## Validation Checks

Offline: run `.harness/tui-venv/bin/python -m pytest tests/build_harness/` (see **Run harness tests**)
after any change to `scripts/build_harness/`. After an interrupted run, check the checkout for a leaked
token with `git grep -l accessToken -- datasets/sfdmu` (see **Stopping a run**). For a changed
scenario file or flag set, read `.harness/runs/<run_id>/compatibility_summary.json` and
`dependency_summary.json` before a long build.

### Org read-back

A build is a write to the org. The run's exit code, `run_summary.json` and `report.md` are the
harness's own record, not the org's state, so read the org after a build or resume ends.

- **After a run or resume that exits 0.** Wait for: the decision table refreshes and the Product Catalog
  search index build that `prepare_rlm_org` queues. Its last step, `wait_for_org_readiness`, waits for
  both; confirm in `scenario.log` that it ran and passed. Without it (a resume that stopped earlier),
  poll
  `sf data query -q "SELECT DeveloperName, Status, RefreshStatus, RefreshFailureReason, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE DeveloperName IN ('<table1>','<table2>')" --target-org <sf_alias_or_username>`
  for the tables the `refresh_all_decision_tables` steps refresh under the build's flags (not every table in the org).
  A table is done when `Status` is `Active`, `RefreshStatus` is `Completed`, and the later of its two sync stamps is
  after the run's `started_at` (UTC, in `run_summary.json`). A blank `RefreshStatus` or a stamp before `started_at`
  means the build never refreshed it, which is a failure. (The readiness task counts a table as refreshed when its
  `LastSyncDate` is after the org's creation. On a reused org, or after an incremental-only refresh that follows an
  earlier full sync, its pass does not prove this build refreshed the table; use the poll above.) `CompletedWithWarnings` is finished but not a pass (report its `RefreshFailureReason`); `Failed` (or a
  non-empty `RefreshFailureReason`) is a failure; `Initiated`, `InProgress` or any other non-blank value is still running. Stop
  waiting after about 10 minutes and treat it as a failure. Then run
  `cci task run check_search_index_readiness --org <cci_alias>` for the search index. Do not run
  tasks or verification on the org before that. A kept org's sf alias is `rlm-base__<alias>`;
  `sf org display --target-org rlm-base__<alias>` must show it connected.
- **After a `run --snapshot`.** The same wait and poll apply, and `LastSyncDate` is the field to read:
  `RefreshStatus` alone proves nothing, because the snapshot copies it as `Completed`. Every table
  `prepare_snapshot_org` refreshes must have a `LastSyncDate` after the run's `started_at`. Then run
  `sf data query -q "SELECT CronJobDetail.Name, State, NextFireTime FROM CronTrigger WHERE CronJobDetail.Name LIKE 'RLM_%'" --target-org <sf_alias_or_username>`
  and expect one `WAITING` row each for `RLM_Auto_Renew` and `RLM_OrchestrateUsageManagement`
  (the name carries a `-<version>` suffix), with a future `NextFireTime`.
- **Resume.** The harness's `step_results.jsonl` and `checkpoint.json` (`last_successful_step`) record
  progress, not org state. After a resume that layered onto a half-applied step, query the objects
  that step owns with the owning skill's read-back (for example `sfdmu-data-plans`, `decision-tables`).
- **Per-step state** (data loads, deploys, activations the build performed) is read back with the
  owning skill's Org read-back, not here. A build that passes does not prove a plan's values.

## Related Docs

- `README.md` - human-facing quick entry point for the build harness and TUI
- `docs/guides/build-harness.md`
- `scripts/build_harness/tui/README.md`
- `skills/cci-orchestration/SKILL.md`
- `skills/toolchain/references/sandboxed-agents.md` - verifying on a harness-built org from a sandboxed agent: the `sf` recipe, metadata deploys and `DeployRequest` readback, browser checks (`scripts/ui_check/ui_check.py`)
