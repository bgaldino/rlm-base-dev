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

A profile's `tested` field is filled in by hand, only after a build of it passed and was read back (date, commit, release). Until then it stays `null` and is listed as "not tested".

`flag_overrides` are merged with `project.custom` defaults from `cumulusci.yml`. The CLI materializes each scenario into `scenarios/<scenario_id>/cci_project/` with an override-aware `cumulusci.yml`, then runs CCI from that project root so nested `when:` checks see the scenario flags.

Key modules:

- `scripts/build_harness/harness.py` - CLI entrypoint
- `scripts/build_harness/harness/config.py` - CCI/scenario loading, flag composition, safe `when:` evaluation, scenario project materialization
- `scripts/build_harness/harness/scenario_runner.py` - scenario execution and checkpointing
- `scripts/build_harness/harness/execution.py` - subprocess execution and run ids
- `scripts/build_harness/harness/failure.py` - transient/deterministic failure signatures
- `scripts/build_harness/harness/provenance.py` - stamp parsing and provenance output
- `scripts/build_harness/harness/reporting.py` - reports and analysis artifacts
- `scripts/build_harness/harness/io.py` - JSON/JSONL/time/directory helpers
- `scripts/build_harness/tui/` - Textual CCI Build Manager TUI

## Command Recipes

### Where to run a build

Start harness and TUI builds from the main checkout or from a regular `git clone`. Do not start them from a git worktree.

- The workspace links `.git` into `cci_project/`, and CumulusCI takes as its project root the first folder, from the working directory upward, whose `.git` is a **directory** (`BaseProjectConfig.repo_root`, `cumulusci/core/config/project_config.py`). In a git worktree `.git` is a file.
- From a worktree nested under a checkout (for example `<checkout>/.claude/worktrees/<name>`), the root resolves to that enclosing checkout. The build loads its `cumulusci.yml` instead of the scenario's generated one, imports its `tasks/`, runs its Robot suites, and writes into its `robot/rlm-base/results/` and `datasets/`. The run's own `robot_results/` stays empty, and the worktree's code is never exercised. Measured 2026-11-11: a worktree build's Robot step wrote the enclosing checkout's `robot/rlm-base/results/output.xml` at the same moment as a harness build there that predated per-run Robot output, and both failed with exit 252.
- From a worktree outside any checkout, no parent has a `.git` directory, so CCI finds no project.
- `cci project info` run from a worktree's root looks normal and does not reveal this. Check the folder you start from instead: `test -d .git` must succeed there.
- CCI's root override (`CUMULUSCI_AUTO_DETECT=1` with `CUMULUSCI_REPO_ROOT`, which `tests/test_doc_build_steps.py` uses to read flows from a worktree) is not a fix for builds. The root must be each run's own `cci_project/`; pointing it at the worktree skips the scenario's generated `cumulusci.yml` and the per-run Robot output.
- The harness now checks this before any org is created or resumed, with two checks (`execution.py::verify_project_flags`). First, the workspace's `.git` must be a directory (the workspace links the checkout's `.git`, so this is false exactly in a git worktree); this alone catches a worktree whose overrides happen to equal the enclosing checkout's defaults, where the flag comparison would pass while CumulusCI still used that checkout's `tasks/`. Second, it runs `cci project info` in the workspace (read-only, no org, about 0.6 seconds) and compares the boolean flags (the only values `when:` reads; the `rlm_*_api_names`, `ps_*` and `dt_*` lists are skipped) with what CumulusCI loaded, exactly (`True`/`False`). A mismatch, a boolean flag absent from the output, a missing `custom:` block (or one with no flags under it), or no boolean flag to check stops the scenario with target `project_root_flags`, phase `preflight` (`status: failed` on `run`, `resume_blocked` on `resume`; the failure is also recorded as a `preflight` row in `step_results.jsonl`; the TUI's `run_build` emits `run_failed` and returns 20, a value the TUI app does not use), and a message naming each flag and the value CumulusCI loaded. Only a `cci` timeout is `transient`. A `cci` that cannot run (missing or not executable), any non-zero exit (its text is not pattern-matched: `cci project info` reads local files with no org call, so a number or name that happens to contain `503` or `timeout` must not read as a passing condition), and a wrong or unreadable setup are `deterministic`; the message carries the chosen line of stderr, or of stdout when stderr is empty. No preflight failure is left `unknown`. On `resume`, only a `transient` failure keeps `can_resume` true (the checkpoint and org are untouched); any other class sets it false, because an `unknown` class would make the policy recommend `resume` on every attempt and an agent following it would loop on exit 30. Even a transient failure is retried only twice: the consecutive transient `project_root_flags` rows at the end of `step_results.jsonl` are counted into `retry_count`. Any later row ends the run, including a step row, another preflight row, or the `success` `project_root_flags` row written when a later attempt passes after an earlier failure; unparsable lines and bytes that are not UTF-8 are skipped. After the second retry the result's `failure_class` is `deterministic`, its signature says the `cci` command timed out on repeated attempts, `can_resume` is false and the policy is `manual_fix_required` (the log row keeps `transient`). The budget is per run directory (its `step_results.jsonl`): `resume` reuses the directory and sees it, while every `run` allocates a new run directory (an existing run id is refused) and starts over, where a single timeout stays `rerun_full`. The parser reads `key: value` and `key:` lines directly under `custom:`. CumulusCI prints a multi-line string value's continuation lines as they are, at column 0 or indented, so lines not shaped like `key: value` or `key:` are ignored, and a column-0 line ends the block only when it is shaped like a top-level key. Limit: a continuation that is itself shaped like `key: value` is read as a flag. If it repeats a real flag with a different value the name is reported as ambiguous and the preflight fails for that flag instead of guessing; a continuation line that is the only occurrence of a name is not detected. A column-0 continuation shaped like a top-level key ends the block early, so flags after it are reported absent (it fails safe). `tests/build_harness/fixtures/cci_project_info.txt` is a trimmed capture of real `cci project info` output, parsed in a test. Every `when:` in the flow, nested tasks included, reads that same `project.custom`, so a matching check means the nested checks see the overrides. Measured 2026-11-24 from a regular clone: with `inapp` and `mcp` overridden on, CumulusCI's flow steps for `deploy_post_inapp`, `load_inapp_dataset` and `deploy_post_mcp` all saw them true from the workspace, and a plain checkout of the same files reported both false.
- After that check the harness and the TUI check the flags against `config/flag_rules.yml` (`tasks/flag_rules.py`). A broken error rule stops the scenario with target `flag_rules`, before any org is created or resumed; a warning is printed. The override, `flag_rules_allow` in the scenario's `flag_overrides`, names single rules. See [Contradicting flags](../../docs/guides/build-harness.md#contradicting-flags). `prepare_core` step 0 repeats the check inside the build.
- Harness unit tests (`tests/build_harness/`) mock their subprocesses and run fine from a worktree. Only builds are affected.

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

An org's lifetime is the `--days` passed to `cci org scratch <shape> <alias> --days <n>` when the harness or TUI registers it (both then run `cci org info <alias>` to materialize it). No other harness or TUI code passes `--days` or changes an existing org's lifetime. The two entrypoints take `<n>` from different places:

| Entrypoint | Source of `days` | Current value |
|------------|------------------|---------------|
| Harness CLI `run` | the scenario's `days` in the scenarios file (`harness/scenario_runner.py`; `1` when absent) | `1` in every scenario in `scripts/build_harness/scenarios.json` |
| TUI | `orgs.scratch.<shape>.days` in `cumulusci.yml` (`tui/runner.py::load_tui_config`), prefilled when a shape is picked and editable in wizard step 2 | `30` on every shape |

- `run` and `resume` have no `--days` option. For a longer-lived harness org, give the scenario a larger `days` in a copy of the manifest and pass `--scenarios-file <copy>`; pass the same file to `resume`, which reloads the scenario from it. Editing `scripts/build_harness/scenarios.json` changes the shared matrix.
- `--keep-orgs` only skips the `cci org scratch_delete` that follows a successful `run` or `resume`; it does not lengthen the org's life. Pass it on `resume` too, or a successful resume deletes the org.
- A failed run keeps its org for `resume`. Before resuming, `execution.py::probe_org` runs `sf org display --target-org <project>__<alias> --json` (45-second timeout; measured 1-3 seconds on a present org, against 9-27 seconds for `cci org info` on the same org on 2026-11-23/24). When display finds a usable org it also runs one query as the org (`SELECT Id FROM Organization`, same timeout), because display reads the local authorization: after the CLI's OAuth grant on a scratch org was revoked, display still exited 0 and the query failed with "expired access/refresh token" [Measured: 2026-11-30, 264, Developer scratch org]. The query took about 4 seconds on a healthy org. A failed query gives `org_probe_failed` with a hint to log in to the org again; a timed-out one gives `org_probe_timeout`. The probe at the end of a failed run skips the query (`authenticate=False`), because there only `missing` matters and the query never gives it. It makes no CumulusCI call, so it cannot start CumulusCI's expired-org recreation. It reports one of four states, and resume blocks (`resume_blocked`, exit 30) on any but the first: `present`; `missing` (no authorization, or `sf` reports status Expired or Deleted or `isExpired`; `expirationDate` is never compared with the date, because it has no time zone and a live org must not be declared gone on its last day) gives target `org_missing`; a timeout gives `org_probe_timeout` and any other failure (no `sf`, unreadable output, a non-not-found error) gives `org_probe_failed`. The last two do not mean the org is gone: `can_resume` stays true and the policy recommends `resume`; re-run it, and if it repeats check `sf org list --all`. After a failed run, `can_resume` is false only when the probe says `missing`. Do not check an expired org by hand with `cci org info`: CumulusCI's `check_org_expired` (`cumulusci/cli/runtime.py`) recreates an expired scratch org under the same alias, with the same `days`, so you get a new, unbuilt org instead of an error. Use `sf org display --target-org rlm-base__<alias> --json` instead. When `sf org display` fails for another reason, the probe reads `sf org list --all --skip-connection-status --json`, matching the alias, any `aliases` entry or the username. That list is **not** network-free: `--skip-connection-status` skips only the per-org connection check of non-scratch orgs, while plugin-org's `processScratchOrgs` still queries `ScratchOrgInfo` on the dev hub for every scratch org (read from plugin-org 7.0.13, `lib/shared/orgListUtil.js`), which is where `status`, `isExpired` and `expirationDate` come from. If the hub cannot be queried, scratch orgs are dropped from the list. So only a record whose status is Expired or Deleted, or whose `isExpired` is true, gives `missing`; an alias absent from the list, or an unreadable list, stays `org_probe_failed`. Worst case is two 45-second waits per probe, at resume and again at the end of a failed run (**inferred** from the two timeouts; not measured). Measured 2026-11-24: `sf org display` on a deleted scratch org exits 2 with `DomainNotFoundError` (not `NamedOrgNotFoundError`), and the list marks it `status: Deleted`, `isExpired: true`.
- The TUI rejects days outside 1–30 (`tui/app.py::_validate_alias_and_days`); the harness CLI applies no range check to a scenario's `days`.

### Run several builds at once

Concurrent harness runs are supported for Robot output only. Give each `run` its own `--run-id` (`run` refuses an existing run directory). The org alias is the scenario's `org_alias_prefix` (default `harness-<scenario_id>`) plus the **last 12 characters** of the run id after every `run-` is removed and the rest lowercased (`config.py::alias_for_scenario`). Two runs of the same scenario therefore need ids whose tails differ ignoring case, or both build the same scratch org. Starting two runs without `--run-id` in the same second can pick the same generated id.

Each workspace copies `robot/` and links `robot/rlm-base/results` to that run's own `robot_results/` folder, so Robot-backed steps no longer share `output.xml`. Before this, overlapping runs corrupted it and passing steps failed with exit 252 (`ParseError: not well-formed`), seen on `enable_document_builder_toggle` and `reorder_app_launcher`. Measured 2026-11-11 from a regular clone: two concurrent `ent-sb0` builds both completed all `prepare_rlm_org` steps while their Robot steps overlapped. The same failure now means two writers still shared a checkout's `robot/rlm-base/results/`: builds started from git worktrees under it (see **Where to run a build**), a plain `cci` run in it, or a harness build on code from before this isolation.

To build several orgs at once, put every scenario in one copy of the scenarios file, each with its own `org_alias_prefix` (or none, so the default `harness-<scenario_id>` applies), and start one `run` per scenario with a run id derived from its scenario id:

```bash
python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_a> --run-id <scenario_a>-r1 --keep-orgs
python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_b> --run-id <scenario_b>-r1 --keep-orgs
```

Distinct prefixes keep the aliases apart even when two run ids share their last 12 characters. Each run gets a predictable alias and run folder, and `resume` takes the same `--scenarios-file`, `--scenario` and `--run-id`, plus `--keep-orgs`. A rebuild after a failed run needs a new id, such as `<scenario_id>-r2`.

Other build steps still write into folders the workspace links to the shared repo, so overlapping runs can still collide there. Not isolated yet: SFDMU loads (`tasks/rlm_sfdmu.py` rewrites the plan's `export.json` with the target org and restores it), the settings files `tasks/rlm_cleanup_settings.py` trims under `unpackaged/pre/2_settings/`, and UX assembly output in `unpackaged/post_ux/` (`tasks/rlm_ux_assembly.py`).

### Start an org from a snapshot

A scratch org snapshot is a point-in-time copy of a built org. `run --snapshot` creates an org from
one and runs `prepare_snapshot_org` (repairs only) instead of `prepare_rlm_org`. Use it for demos,
test runs and A/B comparisons. **It is never evidence that a build works**: no data or metadata load
runs except the repairs. The org's data and most of its metadata are what the snapshot's commit built,
but what the repair steps deploy (agents, two scheduled flows, Large Transaction settings) comes from
the current checkout.
When that mix matters, as in an A/B comparison, run from the snapshot's commit.

1. Take the snapshot once, from a kept, finished build on the same dev hub. Confirm with the user
   first: a dev hub has few snapshot slots (check `ActiveOrgSnapshots` and `DailyOrgSnapshots` with
   `sf org list limits --target-org <dev hub>`). Whatever the source, check the snapshot with one org
   before relying on it. On the one dev hub measured, only snapshots of sources on an org shape that
   sets `instance`, such as `ent-r0`, worked, and every snapshot of a source on an instance the dev hub
   chose failed, whatever the source's release (see **When an org from a snapshot fails**). Where the
   dev hub can target an instance, a pinned source is therefore the option to try first [Open: confirm
   on a second dev hub or release]. Instance targeting is not available on every dev hub
   [owner, 2026-12-18].
   In `scripts/build_harness/scenarios.json` only the `cdo-template` profile uses a shape that sets
   `instance`, and a snapshot of an org on that shape has not been tried (`ent-default` uses `ent`).
   For another one that does, add it to a copy of that file and pass `--scenarios-file <copy>` (see
   **Keep an org for a multi-day build**):

   ```json
   {"scenario_id": "ent-r0-snap", "org_shape": "ent-r0", "org_alias_prefix": "harness-ent-r0-snap",
    "days": 1, "flag_overrides": {}}
   ```

   Never take the snapshot of an org that was itself created from a snapshot (see **When an org
   from a snapshot fails**).

   ```bash
   sf org create snapshot --source-org rlm-base__<alias> --name <Name> --description "commit <sha>, release <n>"
   sf org get snapshot --snapshot <Name>    # usable once Status is Active
   ```

2. Create an org from it. Pass the same scenarios file and scenario the source was built with, so the
   org shape and flags match (drop `--scenarios-file` for a scenario in `scenarios.json`):

   ```bash
   python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_id> --snapshot <Name> --keep-orgs
   ```

The run takes 11 to 12 minutes: 5 or 6 to create the org and 5 to 7 to repair it, more than half of
that waiting for the index build [Measured: 2026-12-17, 264, two runs on the `ent` shape from a snapshot of a full `ent-r0` build].
Those runs, and the table below, used the `ent` shape on an `ent-r0` source. Step 2 recommends the
source's own shape, and here that makes no difference: the snapshot definition keeps only the shape's
`orgName`, `adminEmail` and `settings`, and `ent` and `ent-r0` differ only in `instance`, which it drops
[Repo: `orgs/ent.json`, `orgs/internal/ent-r0.json`, `harness/config.py::snapshot_scratch_definition`].

`resume` needs no `--snapshot`: it reads it from the run's `run_manifest.json`. It does need the
run's `--scenarios-file`, because it reloads the scenario from that file (default
`scripts/build_harness/scenarios.json`), and `--keep-orgs`, or a successful resume deletes the org:

```bash
python scripts/build_harness/harness.py resume --scenarios-file <copy> --scenario <scenario_id> --run-id <run_id> --keep-orgs
```

The TUI has no snapshot option. How long the org lasts still comes from the scenario's `days`.

What a snapshot does not carry, and what restores it [Measured: 2026-12-17, 264, orgs on the `ent` shape from a snapshot of a full `ent-r0` build]:

| Lost | Symptom | Restored by |
|------|---------|-------------|
| Decision table contents | Place fails with "Could not find product with ID", though every table still reads `Completed` with the source org's sync date | `refresh_all_decision_tables`, `refresh_dt_qualification` |
| Product Catalog search index | "No active snapshot has an index build on record" | `rebuild_search_index` |
| Einstein platform, Agent platform, Copilot and ExperienceBundle metadata settings | Agents unavailable | the shape's `settings`, sent with the snapshot definition, and `prepare_agents` |
| Scheduled jobs of schedule-triggered flows | the flows are Active but never run | `deploy_scheduled_flows` |

The settings row holds for shapes whose definition has a `settings` block (the `tfid-*` shapes have
none, so nothing sends theirs again). The shape's `settings` are sent as a block, so a setting the build changed after org creation
goes back to the shape's value. The repo has one such case, Large Transaction, and
`prepare_snapshot_org` turns it on again when `large_stx` is on [Measured: 2026-12-18, 264, a snapshot of a full `ent-r0` build with `large_stx` on: `enableLargeTransaction` read back true]. A setting changed by hand in the
source org is not protected. A few settings no step restores came back different: guest access to the
GraphQL API on, `enableNameFieldsUserPIIEnabled` on, the default forecast categories, and
`enableLightningPreviewPref` off (the build's `deploy_quantumbit` turns that one on). Change them in
Setup if they matter.

Record Ids all change; settings that hold a record Id (billing defaults, the default catalog) are
remapped by the platform. Named and external credential definitions are copied, but whether their
stored secrets work was not tested. The org keeps the snapshot's release, even when the dev hub has
moved to a newer one. `RLM_Build_Info__mdt` still names the source build's commit, on purpose.
Snapshots expire after 90 days (`ExpirationDate`).

The flow's last step, the readiness wait, runs whatever the flags and reads a class in
`unpackaged/post_build_support`. A snapshot of an org built with `quantumbit` and `tso` both off, before
that bundle existed, lacks the class: run `cci task run deploy_post_build_support` on the new org, then
the wait again [Repo: `cumulusci.yml` → `prepare_snapshot_org`, `prepare_utils`].

#### When an org from a snapshot fails

Everything in this subsection comes from one dev hub, on release 266, with sources on 264 and 266.
None of it is confirmed on another dev hub or release, and neither `T-0005` nor how soon a new snapshot
can be used is documented. Read the causes and fixes as what that dev hub showed, not as general
rules: on another dev hub, treat the table as where to start, and confirm each snapshot with one org.

A snapshot can read `Active` and still refuse every org. Read the dev hub's record of each request:

```bash
sf data query -q "SELECT CreatedDate, Status, ErrorCode, SignupInstance FROM ScratchOrgInfo WHERE Snapshot = '<Name>' ORDER BY CreatedDate DESC LIMIT 5" --target-org <dev hub>
```

| What you see | Cause | Do |
|--------------|-------|----|
| `sf org create snapshot` returns `FIELD_INTEGRITY_EXCEPTION` "You can't create a snapshot from a scratch org that was generated using a snapshot" | the source org came from a snapshot | take the snapshot of a full build |
| The org request fails within seconds, with no `ScratchOrgInfo` row and "We couldn't create the snapshot INVALID_ACCESS_LEVEL" | the snapshot only just went `Active` [inferred: one refusal, retried 4 minutes later] | wait a few minutes and run again |
| `Status` `Error`, `ErrorCode` `T-0005`, `SignupInstance` blank, within seconds | not documented: `T-0005` is not in the public scratch org error codes | retrying, re-taking the snapshot from the same source, and a new unpinned source on the repo's release do not help. On a dev hub that can target an instance, try a source on a shape that sets `instance` [Open: whether this works on another dev hub or release; a fix without instance targeting is not known] |

[Measured: 2026-12-17/18, one dev hub on release 266] Every request from three snapshots of `ent`
builds, each on an instance the dev hub chose, failed with `T-0005`. Two of the snapshots came from a
266 build: four requests, 7 seconds to 12 minutes after `Active`, one with a definition of only
`orgName` and `snapshot`. One came from a 264 build made with `release: previous`: two requests,
about 4.5 and 5 minutes after `Active`. Every request from two snapshots of 264 builds on `ent-r0`,
which sets `instance`, created an org, apart from one `INVALID_ACCESS_LEVEL` refusal seconds after
`Active`, which worked when retried 4 minutes later. So the source's release made no difference. A
pinned instance was the only difference found between the sources that failed and those that worked
(`large_stx` was on and off in both groups). Whether the pinning matters, or the instance itself
(`USA1000`), was not tested. Orgs from the working snapshots landed on several different instances:
the snapshot definition drops `instance`, and a snapshot does not tie its orgs to the source's
instance.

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

CLI harness runs:

- `.harness/runs/<run_id>/run_manifest.json`
- `.harness/runs/<run_id>/run_summary.json`
- `.harness/runs/<run_id>/report.md`
- `.harness/runs/<run_id>/agent_summary.md`
- `.harness/runs/<run_id>/compatibility_summary.json`
- `.harness/runs/<run_id>/dependency_summary.json`
- `.harness/runs/<run_id>/optimization_recommendations.json`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/scenario_manifest.json`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/step_results.jsonl`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/checkpoint.json`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/build_provenance.json`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/scenario.log`
- `.harness/runs/<run_id>/scenarios/<scenario_id>/robot_results/` - Robot `output.xml`, `log.html` and `report.html` of the scenario's last Robot-backed step

TUI runs, when `persistent_logging` is enabled:

- `.harness/tui-runs/<run_id>/run_manifest.json`
- `.harness/tui-runs/<run_id>/events.jsonl`
- `.harness/tui-runs/<run_id>/command-output.log`
- `.harness/tui-runs/<run_id>/run_summary.json`
- `.harness/tui-runs/tui-workspace-<UTC stamp>-<alias>-<suffix>/robot_results/` - Robot output of a failed or cancelled build (kept whatever `persistent_logging` says)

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

These Robot-backed steps have failed on a freshly created `ent-sb0` org and then passed on `resume` with no change. The harness classed each failure `unknown`, so `run_summary.json` recommends `resume`. Resume once before investigating; if the same step fails again, open its Robot log and treat it as a real failure.

| Step | Robot task | Symptom in `scenario.log` | Seen |
|------|------------|---------------------------|------|
| 10 `prepare_docgen` | `enable_document_builder_toggle` | `Keyword '_EnsureToggleByLabel' failed after retrying`, the locator for the `Document Builder` switch not found; the suite's other tests pass | twice |
| 27 `prepare_pricing_discovery` | `configure_product_discovery_settings` | `Default Catalog "<catalog>" could not be set within 90s`, last error `page_not_ready` (combobox or its shadow elements not yet rendered) | once |

Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two builds wrote the same `output.xml`. See **Run several builds at once**.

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

### Current TUI fidelity behavior

The TUI now materializes a per-run `cci_project/` via
`prepare_scenario_project_root`, executes all `cci` subprocesses with `cwd`
set to that workspace, and cleans it up with
`cleanup_scenario_project_root` in `finally`. Step 3 overrides therefore affect
actual CCI `when:` behavior, not just TUI display logic.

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

## Implementation Notes

### `when:` evaluation

`harness/config.py::evaluate_when` implements a safe AST evaluator for the small CCI `when:` grammar observed in `cumulusci.yml`:

- `project_config.project__custom__<flag>` references
- `org_config.scratch` and `org_config.name`
- `and`, `or`, `not`, parentheses
- `==` and `!=` against string/boolean literals

Unsupported expressions fail open (`True`) to avoid silently skipping steps, matching CCI's defensive behavior.

The harness evaluates only the top-level `prepare_rlm_org` step `when:` itself, with the scenario's effective flags (`scenario_runner.py`, `tui/runner.py`). Everything inside a flow step is evaluated by CumulusCI from the workspace's generated `cumulusci.yml`; `verify_project_flags` confirms CumulusCI loaded those flags (see **Where to run a build**).

### `tui-cci` wrapper behavior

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

### Scenario workspaces

`prepare_scenario_project_root` creates a temporary `cci_project/` under a run-scoped directory (CLI scenario run dirs, or TUI workspace dirs under `.harness/tui-runs/`). It symlinks most repo entries, copies `scripts/` and `robot/`, and writes a generated `cumulusci.yml` with scenario/effective flags. The `robot/` copy leaves out the repo's `robot/rlm-base/results/` and links that path to `robot_results/` beside `cci_project/`, so Robot logs are private to the run and outlive `cci_project/` cleanup and the clean rebuild on resume. The CLI keeps `robot_results/` in the scenario run dir. The TUI (`tui/runner.py::_remove_workspace_dir`) discards it after a successful build; after a failed or cancelled build that wrote Robot output it keeps `.harness/tui-runs/tui-workspace-<UTC stamp>-<alias>-<suffix>/robot_results/`. Nothing prunes those folders. A Robot wrapper's error names `.../cci_project/robot/rlm-base/results/log.html`; the TUI deletes `cci_project/`, so open the sibling `robot_results/log.html` instead. The cleanup guard refuses to delete paths not named `cci_project`.

### Tests to extend

- `tests/build_harness/test_io.py` - JSON/JSONL/time/directory helpers
- `tests/build_harness/test_failure.py` - failure signature classification
- `tests/build_harness/test_config.py` - flags, aliases, safe `when:`, project materialization, cleanup guard
- `tests/build_harness/test_execution.py` - subprocess streaming, cancellation, org existence checks, and the project-flag check
- `tests/build_harness/test_provenance.py` - stamp parsing and provenance extraction
- `tests/build_harness/test_reporting.py` - report composition and analysis artifact generation
- `tests/build_harness/test_scenario_runner.py` - policy recommendations and scenario orchestration behavior
- `tests/build_harness/test_tui_app.py` - TUI pure helpers and app-level behavior
- `tests/build_harness/test_tui_launcher.py` - `tui-cci` launcher behavior
- `tests/build_harness/test_tui_runner.py` - TUI build runner wiring and flag-group parser behavior
- `tests/build_harness/test_harness_cli.py` - run/resume/report/prune/profiles CLI guardrails and path safety

Use tests first for parser, evaluator, cleanup, and resume-safety changes. Mock subprocesses for TUI runner coverage instead of creating real orgs.

## Known Follow-Ups

- Operational hygiene: keep `.harness/runs/` pruning opt-in; avoid automatic deletion without explicit operator intent.
- Open: the platform's maximum scratch-org duration is not recorded in this repo. `30` is the TUI's own cap and the `days` on every `cumulusci.yml` shape; whether a harness scenario with `days` above 30 is accepted has not been run.
- Larger refactors should stay separate: `tui/app.py` decomposition and replacing remaining CLI `print()` calls with structured logging if that becomes useful.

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
- `skills/toolchain/sandboxed-agents.md` - verifying on a harness-built org from a sandboxed agent: the `sf` recipe, metadata deploys and `DeployRequest` readback, browser checks (`scripts/ui_check/ui_check.py`)
