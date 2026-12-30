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
  org_needs: "none"
---

# Build Harness

<!-- BEGIN GENERATED: needs -->
**Needs:** To read, plan and run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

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
4. Add `--format json` to `run`, `resume` or `report` when another agent or script needs structured output.
5. Run focused harness tests after implementation changes: `.harness/tui-venv/bin/python -m pytest tests/build_harness/`.
6. For end-user org creation (TUI), default to shape `ent`, days `30`, alias auto-generated. Harness CLI scenarios take `days` from the scenario instead (`1`; `30` for the PDE profiles); see **Keep an org for a multi-day build**.
7. **Before creating the org, ask the user to confirm or override all three defaults** (shape, days, alias).
8. Cleanup semantics differ by entrypoint: harness CLI keeps failed orgs for resume; TUI auto-deletes on failure by default only if the org was created in the current run. Set `delete_org_on_failure: false` in `scripts/build_harness/tui/settings.local.json` to preserve failed TUI orgs.

## DO NOT

- **DO NOT** delete scratch orgs without clear user intent.
- **DO NOT** run destructive cleanup steps (`scratch_delete`) on ambiguous aliases.
- **DO NOT** attempt resume when scenario flags changed from checkpoint; re-run instead.
- **DO NOT** bypass the TUI/CLI materialized `cci_project` path when validating runtime flag overrides.
- **DO NOT** edit generated per-scenario `.harness/**/cci_project/cumulusci.yml` as source of truth; edit repo-root `cumulusci.yml` or scenario config instead.
- **DO NOT** set `options`, `ignore_failure` or `ui_options` on a step of `prepare_rlm_org` or `prepare_snapshot_org`: the harness and the TUI refuse it. Set them inside a wrapper flow, and `ignore_failure` only on its task steps: CumulusCI ignores it on a flow step.
- **DO NOT** start a harness or TUI build from a git worktree. CCI resolves past it to the enclosing checkout, or finds no project at all (see **Where to run a build**).
- **DO NOT** stop a run with `kill -9`; the running step then goes on alone, and goes on writing to the org (see **Stopping a run**).

---

## Harness Mental Model

The CLI harness profiles `prepare_rlm_org` by running scenarios from `scripts/build_harness/scenarios.json` against scratch orgs and writing structured artifacts under `.harness/runs/<run_id>/`.

Matrix, built by a `run` with no `--scenario`: `dev-default`, `ent-default`, `dev-lightweight`, `ent-lightweight`.

Profiles (`in_matrix: false`), built only when named: `ent-no-brand`, `ent-baseline`, `cdo-template`, `ent-badger`,
`pde` (on 264 stops at step 3) and `pde-dev-r1` (built with a script: see `pde-org-build`). `harness.py profiles` lists shape, flags and last tested build; `profiles --show <id>` prints the flags for `project.custom`.

`flag_overrides` merge into the `project.custom` defaults.

## Command Recipes

### Where to run a build

Start harness and TUI builds from the main checkout or from a regular `git clone`, never from a git
worktree: CumulusCI resolves past it to the enclosing checkout and builds that code, or finds no project.
`cci project info` looks normal there, so check that `test -d .git` succeeds in the folder you start from.

The harness checks this and the scenario's flags before it creates or resumes an org. **When a build
stops with target `project_root_flags` or `flag_rules`, read
[`build-location-and-preflight.md`](references/build-location-and-preflight.md)** for the cause and whether to retry.

### Run scenarios

```bash
python scripts/build_harness/harness.py run                                                    # every scenario in the matrix
python scripts/build_harness/harness.py run --scenario dev-default --scenario ent-default      # only these
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs                 # keep a successful org for debugging
```

### Keep an org for a multi-day build

- An org's lifetime is fixed when it is created. Harness CLI: the scenario's `days` (`1` in every shipped
  scenario except the PDE profiles, `30`). TUI: prefilled with `30`, editable in the wizard (1-30). `run` and `resume` have no `--days` option.
- For a longer-lived org, set a larger `days` in a copy of the scenarios file and pass `--scenarios-file <copy>`
  to `run` and to `resume`.
- `--keep-orgs` only skips the delete after a success; it does not lengthen the org's life. Pass it on `resume`
  too, or a successful resume deletes the org.
- Check an expired org with `sf org display --target-org rlm-base__<alias> --json`; `cci org info` recreates it unbuilt.

**Read [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md#keep-an-org-for-a-multi-day-build)
when `resume` is blocked with `org_missing`, `org_probe_timeout` or `org_probe_failed`.**

### Run several builds at once

Robot output and data loads are per run; the settings files under `unpackaged/pre/2_settings/`
and `unpackaged/post_ux/` are shared, so overlapping runs can collide there.
Give each run its own `--run-id` and each scenario its own `org_alias_prefix`, or none. **Two runs of one
scenario build the same org when, with every `run-` removed, the last 12 characters of their run ids match, ignoring case.**
**Before a second run, read [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md#run-several-builds-at-once)** (commands, naming rule).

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

A run interrupted in its first step has no checkpoint: start a new one.

Resume a run started with `--scenarios-file`, a `--snapshot` run included, with the same `--scenarios-file`:
otherwise resume reads the scenario from `scripts/build_harness/scenarios.json`. Add `--keep-orgs` to keep the org after a
successful resume.

### Render report

```bash
python scripts/build_harness/harness.py report --run-id <run_id>
```

### Prune old run artifacts (opt-in)

`harness.py prune --prune-older-than 7d`; `run` and `report` take the same option ([commands](references/run-artifacts-and-flakes.md#prune-old-run-artifacts-opt-in)).

### Run harness tests

Quick Rule 5 has the command. If the TUI venv is missing, [create it first](references/implementation-notes.md#create-the-tui-venv).

## Run Artifacts to Inspect

`.harness/runs/<run_id>/` holds a CLI run's `run_summary.json` and `report.md`; its `scenarios/<scenario_id>/` holds
`scenario.log`, `step_results.jsonl` and `robot_results/` (a folder per suite run). For the full list, the TUI's
files and the check before filing a log, see [`run-artifacts-and-flakes.md`](references/run-artifacts-and-flakes.md#run-artifacts-to-inspect).

## Script Reference

`scripts/build_stamp/*`: [the build stamp script](references/run-artifacts-and-flakes.md#the-build-stamp-script).

## Resume and Failure Policy

The harness executes top-level `prepare_rlm_org` steps in order. On success it writes `checkpoint.json` with
`last_successful_step`, `last_successful_target`, `org_alias` and `effective_flags`. On failure, it also records `failed_step` and failure metadata. `resume` starts from the failed step, but blocks if checkpoint prerequisites are missing or current scenario effective flags differ from checkpoint `effective_flags`; perform a full re-run after fixing blockers.

Exit codes: `0` success, `10` scenario/build failure, `20` harness configuration/validation error, `30` resume blocked.

`run_summary.json` gives each scenario a `recommended_action` (`none`, `resume`, `rerun_full` or
`manual_fix_required`), a `confidence` and an `operator_message` with the suggested next command. The failure
class behind it (`transient`, `deterministic`, `unknown`) is heuristic: [what each means](references/run-artifacts-and-flakes.md#the-policy-in-run_summaryjson).

### Resumable UI flakes on fresh orgs

**When a Robot-backed step fails on a fresh org, first compare its symptom with
[the known case](references/run-artifacts-and-flakes.md#resumable-ui-flakes-on-fresh-orgs).** For that one, resume once.
If the error says to check settings first, do that before you resume: the rerun may pass without checking them.
A second failure is real: open its Robot log.
Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two runs wrote the same `output.xml`.

---

## End-User Scratch Org Creation (Harness/TUI Path)

1. **Before opening the TUI, ask the user to confirm or override all three defaults** (Quick Rules 6 and 7), and share
   a generated alias before creation.
2. Launch it from the repo root with `./tui-cci`. If it exits unexpectedly, run `./tui-cci --debug-launch`.
3. In the wizard, choose the shape, set alias and days, review the flag overrides (they affect the build itself, not
   only the display), then monitor the build.

**Read [`tui-org-creation.md`](references/tui-org-creation.md) when** you write the question to the user, name an alias yourself, or
the wrapper does not start and you need the manual launch.

---

## Safety and Cleanup Behavior

- Scratch org deletion is destructive; confirm intent before manual delete actions.
- Harness CLI default: orgs of successful runs are deleted automatically, orgs of failed runs are kept for resume.
- TUI: see Quick Rule 8.

### Stopping a run

An SFDMU load (`tasks/rlm_sfdmu.py`) runs in a temp copy of its plan, because SFDMU reads the org's access token from `export.json`. The load deletes the copy at its end, also when interrupted. A load that is killed leaves it in the system's temp folder as `sfdmu_load_*`, never in the checkout: delete it.

- Stop it with Ctrl-C, a plain `kill`, or `Stop Build` or `Exit` in the TUI, and wait until it ends. The running command gets 30 seconds to clean up, then it is killed.
- Never use `kill -9`: the step then runs on alone.
- After an interrupted run, look at `git status` before committing: other steps change tracked files too. A checkout
  that ran an older version can still hold a token: [find and remove it](references/run-artifacts-and-flakes.md#remove-a-token-that-an-older-version-left).

## Sub-files

- [`build-location-and-preflight.md`](references/build-location-and-preflight.md): read when a run stops with target
  `project_root_flags` or `flag_rules`, or to see why a worktree build uses the wrong checkout.
- [`org-lifetime-and-parallel-runs.md`](references/org-lifetime-and-parallel-runs.md): read before running builds at the
  same time, when an org must outlive a day, or when `resume` says the org is missing or could not be probed.
- [`run-artifacts-and-flakes.md`](references/run-artifacts-and-flakes.md): read when looking for a run's files, reading or pruning
  them, removing a token an older version left in a plan, or when a Robot-backed step fails on a fresh org.
- [`snapshot-orgs.md`](references/snapshot-orgs.md): read before taking a scratch org snapshot, creating an org from one,
  or diagnosing one that fails.
- [`tui-org-creation.md`](references/tui-org-creation.md): read when creating an org for a person: the question to
  ask, manual launch, wizard steps, alias naming.
- [`implementation-notes.md`](references/implementation-notes.md): read before changing `scripts/build_harness/` or
  `tui-cci`: key modules, `when:` evaluation, scenario workspaces, profiles' `tested` field, which test covers what, known follow-ups.

## Validation Checks

Offline: run `.harness/tui-venv/bin/python -m pytest tests/build_harness/` (see **Run harness tests**)
after any change to `scripts/build_harness/`. After an interrupted run, check the checkout with
`git status` (see **Stopping a run**). For a changed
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
- **The stamp.** `python -m scripts.build_stamp read --target-org <sf_alias_or_username> --json | jq -e '.run.run_id == "<run_id>" and (.git.start_commit // .git.commit) == "<git_sha>"'` (`run_id` and `git_sha` in the run's `run_manifest.json`; the run id ties it to this run, so an older stamp on the same commit cannot pass). On a `--snapshot` run `Latest` names the source build, not this one.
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
- `skills/toolchain/references/sandboxed-agents.md` - verifying a harness-built org from a sandboxed agent
