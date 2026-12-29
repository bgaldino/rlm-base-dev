# Harness implementation notes

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this before changing `scripts/build_harness/` or `tui-cci`.

## Key modules

- `scripts/build_harness/harness.py` - CLI entrypoint
- `scripts/build_harness/harness/config.py` - CCI/scenario loading, flag composition, safe `when:` evaluation, scenario project materialization
- `scripts/build_harness/harness/scenario_runner.py` - scenario execution and checkpointing
- `scripts/build_harness/harness/execution.py` - subprocess execution and run ids
- `scripts/build_harness/harness/failure.py` - transient/deterministic failure signatures
- `scripts/build_harness/harness/provenance.py` - stamp parsing and provenance output
- `scripts/build_harness/harness/reporting.py` - reports and analysis artifacts
- `scripts/build_harness/harness/io.py` - JSON/JSONL/time/directory helpers
- `scripts/build_harness/tui/` - Textual RLM Build Manager TUI
- `scripts/build_harness/isolated/` - isolated capture, Docker probes and live builds. See the
  [isolated build guide](../../../docs/guides/isolated-docker-builds.md) and
  `tests/build_harness/isolated/`. A linked worktree can launch the harness or
  supply source. Isolated CCI runs in a disposable regular clone. The host creates each scratch org and keeps
  Dev Hub credentials. Workers receive a scratch login and adopt it through
  `host_adoption.py`, whose registration has no lazy-signup config file.

- `isolated/live.py` coordinates admissions, attempts, recovery and cleanup.
  `live_docker.py` owns pinned local workers, `live_auth.py` checks aliases, hub
  quotas and scratch identity, `readiness.py` verifies the actual table set and
  strict catalog status, and `telemetry.py` records safe progress events and resource
  samples. See the [live commands](../../../docs/guides/isolated-docker-builds.md)
  and `tests/build_harness/isolated/test_live*.py` and `test_telemetry.py`.

- `isolated/verification.py` validates named lists in `config/verification-profiles.yml`
  and required boolean inputs. Use `verification-profiles --format json` for discovery.
  Register probes in `core_checks.py` or `portal_checks.py`. YAML selects IDs only.
  Stage expectations before signup and limit reads to selected checks. Keep
  legacy receipt comparisons stable. For standalone read-back use
  `verify-org --target-org ALIAS --flags MANIFEST --verify-profile NAME --format json`.
  See [verification examples](../../../docs/guides/isolated-docker-builds.md#choose-what-to-verify).

## Add a read-only check

Use [check.py](../../../scripts/build_harness/isolated/check.py) for the contract
and [portal_checks.py](../../../scripts/build_harness/isolated/portal_checks.py)
for working examples. Register one `Check` in the appropriate module's `CHECKS`
dictionary. If introducing a new module, include its dictionary in the
`_catalog` call in `verification.py`. The CLI and TUI share that catalog.

```python
"billing_portal": Check(
    "Billing Portal",
    ("billing", "billing_portal", "billing_portal_deploy"),
    _expect_billing_portal,
    _verify_billing_portal,
),
```

1. Pick a stable lowercase ID using letters, digits and underscores. Declare
   all boolean inputs, including dependencies. The expectation function gets
   only those keys. Return a JSON-compatible mapping including the disabled
   case. Use `fields` for object-qualified field names to share describes.
2. Compare read-only results with that mapping. Use the provided host and alias.
   Return compact, non-sensitive evidence or raise `SalesforceError` on a
   mismatch or incomplete response. When a check cannot apply, record
   `status="skipped"` with a reason. For equality checks supply the optional
   `records(spec)` function. The harness stages and verifies those rows together.
3. Add tests for enabled, disabled, missing inputs and wrong results. Include
   the ID in any relevant named profiles. A check can also be custom-only.
   Exercise it with `verify-org` on a known target before relying on it.

## Scenarios and profiles

A profile's `tested` field is filled in by hand, only after a build of it passed and was read back. Until then it stays `null` and is listed as "not tested". It holds `release`, `date`, and what was built:

- `commit`, for a build of a commit on `main`.
- `branch_commit` and `pull_request`, for a build of a branch. A squash merge leaves the branch's commits out of `main`, but the pull request's head on GitHub still has them, unless the branch was rebased or amended after the build. Check with `git fetch origin pull/<number>/head`, then `git merge-base --is-ancestor <sha> FETCH_HEAD`. Don't put the squash commit in `commit` instead, unless `git rev-parse <sha>^{tree}` prints the same tree for both: otherwise it holds code that the build never ran.

There is no form for a commit that is only on a `release/*` or `preview/*` branch. `tests/build_harness/test_harness_cli.py` fails for a record without one of these forms, or whose `commit` is not on `main` (`upstream/main` or `origin/main` of the clone, so fetch first). In a clone that has neither, or a shallow one without that commit, the check for `main` is skipped; the required CI check has the full history. It can't check that the pull request holds the `branch_commit`.

The CLI materializes each scenario into `scenarios/<scenario_id>/cci_project/` with an override-aware `cumulusci.yml`, then runs CCI from that project root so nested `when:` checks see the scenario flags.

## Adoption, pause and isolated job evidence

For a pre-registered CCI scratch config, `run` accepts exactly one
`--scenario <id>`, `--keep-orgs` and `--adopt-scratch-id <Organization.Id>`.
The harness verifies the CCI `ScratchOrgConfig` and matching Salesforce alias
before build steps. It does not sign up or call `cci org info`. The adopted ID
stays in the signup marker and checkpoints; `resume` rechecks it and always
keeps the adopted org.

A stop is consumed when the harness writes a pause checkpoint. Resume clears it;
after a resumed failure, the next resume continues from that failed step without
replaying the old pause. The final top-level step cannot be a stop target. Local
harness exit code `4` means paused.

The isolated wrapper exports `RLM_BUILD_ATTEMPT` per harness invocation and writes
start/finish markers. A bounded monitor wait is
`isolated_build status <job> --wait-for terminal --timeout 300 --format table`.
In timeline data, `task_interval` / `observed` / `cci_log` / `elapsed_seconds` means
time measured between observed task markers. It is not a success or failure result;
without an authoritative result the task stays `unknown`.

Isolated exit code `40` means Hub capacity is full. Inspect the sanitized values
`active_remaining`, `daily_remaining`, `requested`, `pending` and `limiting`. Do
not retry automatically or delete unrelated orgs. Deletion may restore an active
slot after propagation but does not replenish the daily signup allowance. Normal
cleanup never deletes Salesforce orgs; explicit `delete-org` needs a matching
`--confirm-alias` after ownership checks.

### Decide what can be cleaned up

From the clone root, use `python -m scripts.build_harness.isolated status "$JOB" --format json`.
Read each job's `actions` and `disposed` fields. A successful status query alone
does not establish that a build passed. For a passed job, run `verify` against
that directory. A pending signup uses `cancel` only when offered. If the job
offers `recover`, reconcile it before considering another signup. For paused or
failed jobs, preserve resume unless explicitly asked to release the worker.

Use [cleanup and retention](../../../docs/guides/isolated-docker-builds.md#clean-up-an-isolated-build)
for the exact commands. Run `delete-org` in preview mode before removing local
evidence. Require explicit authorization for that specific org before confirming.
For `prune --format json`, report `result.eligible` and `result.skipped` first.
Forced pruning includes inactive paused and unresolved jobs, idle workers
and signup reservations. It can discard the only login and prevent recovery.
Preview with `prune --force --job "$JOB" --format json` and present the warning,
jobs and skips. After explicit approval for that selection, repeat the same
arguments with `--apply --confirm "$TOKEN"` using `result.confirmation`. Never
auto-confirm a new preview. Restore Docker access if inactivity is unknown.

After verified disposal, new committed builds keep `source.commit`, the source
digest, `effective_flags` and `build_inputs` in `job.json`. Use `verify` and
`timeline` even when the source tree was released. Jobs with local edits retain
their snapshot until pruned.

Compare `result.removed` with the preview. Never infer eligibility from age
or a quiet log.

## Current TUI fidelity behavior

The TUI now materializes a per-run `cci_project/` via
`prepare_scenario_project_root`, executes all `cci` subprocesses with `cwd`
set to that workspace, and cleans it up with
`cleanup_scenario_project_root` in `finally`. Step 3 overrides therefore affect
actual CCI `when:` behavior, not just TUI display logic.

## `when:` evaluation

`harness/config.py::evaluate_when` implements a safe AST evaluator for the small CCI `when:` grammar observed in `cumulusci.yml`:

- `project_config.project__custom__<flag>` references
- `org_config.scratch` and `org_config.name`
- `and`, `or`, `not`, parentheses
- `==` and `!=` against string/boolean literals

Unsupported expressions fail open (`True`) to avoid silently skipping steps, matching CCI's defensive behavior.

The harness evaluates only the top-level `prepare_rlm_org` step `when:` itself, with the scenario's effective flags (`scenario_runner.py`, `tui/runner.py`). Everything inside a flow step is evaluated by CumulusCI from the workspace's generated `cumulusci.yml`; `verify_project_flags` confirms CumulusCI loaded those flags (see [Where to run a build](build-location-and-preflight.md#where-to-run-a-build)).

## Step settings the runners refuse

`harness/config.py::load_prepare_steps` raises `ValueError` for a step that sets `options`, `ignore_failure` or `ui_options`, in any flow it loads, whatever the value (`ignore_failure: false` and an empty `options:` too): both runners start each top-level step as its own `cci` command, so CumulusCI would never see them. Dropped options go unnoticed, and a step meant to tolerate a failure stops the build. `harness.py` turns the error into exit `20`, and `tui/runner.py::run_build` into a failed run with code `20`; both load the steps before any org is created or contacted. Set such a value inside a wrapper flow, as `purge_recycle_bin` does; `ignore_failure` only on its task steps, because CumulusCI ignores it on a flow step. Passing `cci flow run -o <task>__<option>` instead isn't equivalent: `-o` also overrides an option the child flow's own step sets, and reaches nested flows.

## `tui-cci` wrapper behavior

`./tui-cci` creates a cache-backed venv at
`.harness/tui-venv` (repo-scoped), and supports
`--upgrade` to force dependency refresh. It sets `TERM=xterm-256color` only
for interactive TTY launches when `TERM` is missing or `dumb`, and always
`cd`s to repo root before launching `python -m scripts.build_harness.tui`.
Before launch it loads gitignored `.env.local` (dotenv: `KEY="value"`, `$VAR`
expansion, no command substitution) for any variable the shell has not already
set, so Chrome for Testing overrides apply even when the direnv hook never
exported them. `harness.py` applies the same rules itself at startup
(`tui/dotenv_local.py::apply_to_environ`), so a bare `harness.py run` also picks
up `CHROME_BINARY` and `CHROMEDRIVER_PATH` from `.env.local`; values already
exported win, and one invalid line rejects the whole file with a warning.

## Scenario workspaces

`prepare_scenario_project_root` creates a temporary `cci_project/` under a run-scoped directory (CLI scenario run dirs, or TUI workspace dirs under `.harness/tui-runs/`). It symlinks most repo entries, copies `scripts/` and `robot/`, and writes a generated `cumulusci.yml` with scenario/effective flags. The `robot/` copy leaves out the repo's `robot/rlm-base/results/` and links that path to `robot_results/` beside `cci_project/`, so Robot logs are private to the run and outlive `cci_project/` cleanup and the clean rebuild on resume. The CLI keeps `robot_results/` in the scenario run dir. The TUI (`tui/runner.py::_remove_workspace_dir`) discards it after a successful build; after a failed or cancelled build that wrote Robot output it keeps `.harness/tui-runs/tui-workspace-<UTC stamp>-<alias>-<suffix>/robot_results/`. Nothing prunes those folders. A Robot wrapper's error names `.../cci_project/robot/rlm-base/results/<suite>_<timestamp>/log.html`; the TUI deletes `cci_project/`, so open the same folder under the sibling `robot_results/` instead. The cleanup guard refuses to delete paths not named `cci_project`.

## Stopping a command

`run_command_stream` starts every command in a session, and so a process group, of its own. A Ctrl-C in the
terminal then reaches the harness alone, and `_stop_command` passes it on: one SIGINT to the whole group, up to
30 seconds for the command to end, 2 more for what it started, then SIGKILL to the group. Keep four things:

- **SIGINT, not SIGTERM.** Python runs a task's `finally` blocks on SIGINT only. An SFDMU load deletes
  the plan copy that holds the org's token in one.
- **One signal, to the group.** `cci` alone would leave `sf` and its workers running. A second SIGINT could cut
  the cleanup short, and one raised at the wrong moment could end the harness before the stop. So `run_command_stream` holds
  every stop signal for as long as the command runs (`interrupts_held`), and raises KeyboardInterrupt once the
  command is gone.
- **A thread that does nothing else watches for a stop.** The loop that reports the output cannot: a step can print
  faster than the log takes it, and a paused terminal takes nothing. After the stop, only the last
  `LINES_REPORTED_AFTER_STOP` waiting lines are reported, with a line that says how many were left out. The TUI has the
  same problem in `_drain_events`, which runs in the thread that handles keys: it works for a moment at a time, and
  shows no output lines while more than `MAX_LINES_BEHIND` events wait. Its log files get every line reported to them.
- **Every stop ends in `_stop_command`.** `raise_on_stop_signals` turns SIGTERM, SIGHUP and SIGQUIT into the
  KeyboardInterrupt that Ctrl-C raises, except a SIGHUP that `nohup` ignores. The TUI's build runs in a daemon
  thread that would end with the process, so `tui/__main__.py` stops it and waits, however the app ended.

`_stop_and_report` then looks at the result: whether the command had to be killed, whether it is still there, and,
if it was killed, which `sfdmu_*` folders of `tasks/rlm_sfdmu.py` in the temp folder hold a token. Its text goes to the log and to the exception's note,
and in the TUI, as a `STOP_WARNING` event, to the banner, the exit screen and the terminal.

`kill -9` of the harness cannot be handled: the command runs on.

## Isolated attempt and task timing

The isolated worker wrapper writes `.harness/attempt-<n>.started` and
`.harness/attempt-<n>.finished` around each harness invocation and exports
`RLM_BUILD_ATTEMPT=<n>`. The harness uses that attempt number for step and task
events. These marker timestamps describe the observed invocation interval; they
do not supply an outcome for a command with no recorded result.

Nested task events with `event: task_interval`, `source: cci_log` and
`status: observed` measure from the observed CCI task start marker to its next
observed end marker. This is elapsed observation time only. It does not prove
the nested task succeeded or failed. A task with no authoritative result remains
`unknown` and must be investigated before reporting the step as complete.

## Tests to extend

- `tests/build_harness/test_io.py` - JSON/JSONL/time/directory helpers
- `tests/build_harness/test_failure.py` - failure signature classification
- `tests/build_harness/test_config.py` - flags, aliases, safe `when:`, project materialization, cleanup guard
- `tests/build_harness/test_execution.py` - subprocess streaming, stopping a command and its process group, org existence checks, and the project-flag check
- `tests/build_harness/test_provenance.py` - stamp parsing and provenance extraction
- `tests/build_harness/test_reporting.py` - report composition and analysis artifact generation
- `tests/build_harness/test_scenario_runner.py` - policy recommendations and scenario orchestration behavior
- `tests/build_harness/test_tui_app.py` - TUI pure helpers, app-level behavior, and leaving the TUI during a build
- `tests/build_harness/test_tui_launcher.py` - `tui-cci` launcher behavior
- `tests/build_harness/test_tui_runner.py` - TUI build runner wiring and flag-group parser behavior
- `tests/build_harness/test_harness_cli.py` - run/resume/report/prune/profiles CLI guardrails and path safety
- `tests/build_harness/test_snapshot_runs.py` - `run --snapshot`, and what `prepare_snapshot_org` must repair
- `tests/build_harness/test_dotenv_local.py` - reading `.env.local`
- `tests/build_harness/test_pde_build_script.py` - `scripts/build_pde_dev_r1.sh`: options, stop signals, the revert, and the two PDE profiles

Use tests first for parser, evaluator, cleanup, and resume-safety changes. Mock subprocesses for TUI runner coverage instead of creating real orgs.

## Create the TUI venv

If the repo-scoped TUI venv is missing:

```bash
python -m venv .harness/tui-venv
.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt
.harness/tui-venv/bin/python -m pytest tests/build_harness/
```

## Known Follow-Ups

- Operational hygiene: keep `.harness/runs/` pruning opt-in; avoid automatic deletion without explicit operator intent.
- Open: the platform's maximum scratch-org duration is not recorded in this repo. `30` is the TUI's own cap and the `days` on every `cumulusci.yml` shape; whether a harness scenario with `days` above 30 is accepted has not been run.
- Larger refactors should stay separate: `tui/app.py` decomposition and replacing remaining CLI `print()` calls with structured logging if that becomes useful.
