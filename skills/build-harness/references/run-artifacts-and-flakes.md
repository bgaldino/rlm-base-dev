# Run artifacts and known flakes

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when looking for a run's files, reading
`run_summary.json`, pruning old runs, removing a token that an older version left in a plan, or when a Robot-backed step fails on a fresh org.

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
- `.harness/runs/<run_id>/scenarios/<scenario_id>/robot_results/` - one `<suite>_<timestamp>/` folder per setup-suite run (local time, while the run and workspace stamps are UTC), retries included, each with Robot's `output.xml`, `log.html` and `report.html`

TUI runs, when `persistent_logging` is enabled:

- `.harness/tui-runs/<run_id>/run_manifest.json`
- `.harness/tui-runs/<run_id>/events.jsonl`
- `.harness/tui-runs/<run_id>/command-output.log`
- `.harness/tui-runs/<run_id>/run_summary.json`
- `.harness/tui-runs/tui-workspace-<UTC stamp>-<alias>-<suffix>/robot_results/` - Robot output of a failed or cancelled build, in the same per-run folders (kept whatever `persistent_logging` says)

## Stopping a run

An SFDMU load (`tasks/rlm_sfdmu.py`) runs in a temp copy of its plan, because SFDMU reads the org's access token from `export.json`. The load deletes the copy at its end, also when interrupted. A load that is killed leaves it in the system's temp folder as `sfdmu_load_*`, never in the checkout: delete it.

- Stop it with Ctrl-C, a plain `kill`, or `Stop Build` or `Exit` in the TUI, and wait until it ends. The running command gets 30 seconds to clean up, then it is killed.
- Never use `kill -9`: the step then runs on alone.
- After an interrupted run, look at `git status` before committing: other steps change tracked files too. A checkout
  that ran an older version can still hold a token: [find and remove it](#remove-a-token-that-an-older-version-left).

## The build stamp script

`scripts/build_stamp/` is what the `stamp_git_commit` task, the harness and the skills call to write, read back and parse
`RLM_Build_Info__mdt` records. Run it from the repository root, with an `sf` alias, not a CCI alias:

```bash
python -m scripts.build_stamp read  --target-org <sf_alias_or_username> [--record Latest|all|<name>] [--json]
python -m scripts.build_stamp write --target-org <sf_alias_or_username> --flow <name> [--flags-from cumulusci.yml] [--dry-run] [--out file.json] [--strict] [--history-only]
```

`read --json | jq -e '<expr>'` is the assertion (the exit code is the check). `write` reads back what it deployed:
exit 0 written and read back, 1 failed, 2 written but unverified (1 with `--strict`). The harness sets `RLM_BUILD_RUN_ID`,
`RLM_BUILD_SCENARIO`, the start time, start commit and known start dirty state to the build steps. Each
`stamp_git_commit` attempt gets its own `RLM_BUILD_STAMP_OUT` path, which the runner never creates.
The runner appends a `stamp_attempt` event before the task runs. The task queries the rows it wrote
after deployment. The runner reads the receipt once into the result event (a receipt that cannot be read,
or has no known `read_back` verdict: `match`, `mismatch`, `unverified` or `failed`, fails the step) and removes the file. Only the last attempt's receipt is kept: an
earlier attempt of a retried step may have written records, so read the org to know. Reports read events only, even if the org expires or `Latest` changes.
An attempt event with no result event after it is reported as interrupted. A task that failed
before any read-back (no org, a refused name, a missing type, a failed deploy) saves `read_back: failed` with
its `error`; a deploy that timed out or did not finish may still land, so read the org to know. A
missing receipt means `unverified`. A step its `when:` skipped, or one the run never reached, is not
an attempt and reads `not_attempted`. A snapshot repair writes history only and has no full-build
receipt. See [commit stamping](../../../docs/features/git-commit-stamping.md).

### Checking a stamp

For a manual task, set `export RLM_BUILD_RUN_ID=$(python -c 'import uuid; print(uuid.uuid4())')`
before **each** attempt. Set `RUN_ID=$RLM_BUILD_RUN_ID`, `COMMIT=$(git rev-parse HEAD)`,
`FLOW=manual` (or the supplied flow name), and `HISTORY_ONLY=true` if the task ran with
`history_only`, `false` otherwise. A fresh run ID distinguishes a refused write from an older success.

For a harness run, use `run_id` and `git_sha` from `run_manifest.json`, and check each record the
flow wrote:

| Run | Records per scenario | Check with |
|---|---|---|
| Full build, `ux` on | a history-only record from `prepare_ux`, then a history record and `Latest` | `FLOW=prepare_ux HISTORY_ONLY=true`, then `FLOW=prepare_rlm_org HISTORY_ONLY=false` |
| Full build, `ux` off | a history record and `Latest` | `FLOW=prepare_rlm_org HISTORY_ONLY=false` |
| Snapshot repair (`run --snapshot`) | a history-only record | `FLOW=prepare_snapshot_org HISTORY_ONLY=true` |

Set `TARGET` to the sf alias.

After the task, check the rows in the org. If resuming the same run, also match the history name
the stamp printed in its `RLM_BUILD_STAMP` line. `HISTORY` is per check: for a stamp that ran after
the resume point, use the name the current task printed; for one that ran before it (a `prepare_ux`
record from the first attempt), use the name in that earlier log. Leave `HISTORY` empty only for a
new run. A resume whose name for a check is unknown (refused before the verdict line, or a stamp
that never ran) is unverified, not a match: do not run that check with an empty `HISTORY`. Set `SCENARIO` to the scenario id; a matrix run stamps each scenario separately. A standalone manual
task run exports no scenario: leave `SCENARIO` empty and the check does not filter on it.

```bash
python -m scripts.build_stamp read --target-org "$TARGET" --record all --json |
  jq -e --arg r "$RUN_ID" --arg sc "$SCENARIO" --arg c "$COMMIT" --arg f "$FLOW" --arg h "${HISTORY:-}" --argjson only "$HISTORY_ONLY" '
    [.[] | select(.run.run_id == $r and ($sc == "" or .run.scenario == $sc) and .run.flow == $f and (.git.start_commit // .git.commit) == $c)] as $rows |
    [$rows[] | select(.record_name != "Latest" and ($h == "" or .record_name == $h))] as $history |
    ($history | length) == 1 and
      (if $only then ([$rows[] | select(.record_name == "Latest")] | length) == 0
       else any($rows[]; .record_name == "Latest" and .run.stamped_at == $history[0].run.stamped_at
                 and .git.commit == $history[0].git.commit) end)'
```

For a history-only write that runs alone (a manual task, `prepare_ux` run by itself, a snapshot repair) also compare `Latest` before and after; in a full build `prepare_rlm_org` rewrites it after `prepare_ux`. On a pre-v2 snapshot the repair
cannot write the new fields yet. Deploy `deploy_post_build_support` on the copy and run
`cci flow run stamp_snapshot_org --org <cci_alias>` with a fresh `RLM_BUILD_RUN_ID`. Check it with `FLOW=prepare_snapshot_org HISTORY_ONLY=true`.

## Before you file a log

The harness and the TUI write the `password` row of CumulusCI's org table as `<redacted>`. A log written before that change
still holds the generated password of the scratch org's administrator, and a search for access tokens does not find it.
Before you file or share a log, run this check. It must print 0; it counts rows, so it never shows a value:

```bash
grep -aE '(\[1m| )password([^ ]*\[0m)? {2,}' <log> | grep -avcE '[[<]redacted[]>]( |"|$)'
```

For a compressed log, unpack it into the same check:

```bash
gzip -dc <log>.gz | grep -aE '(\[1m| )password([^ ]*\[0m)? {2,}' | grep -avcE '[[<]redacted[]>]( |"|$)'
```

If it prints more, replace the value in the copy that you file. The check finds the row as printed on one line: a terminal
narrower than about 50 columns folds the table, so look at such a log by eye. A log also holds the org's username, id and address.

A redacted copy does not clean an earlier commit. If a log was already committed with the value, replace the value in a new
commit; rewrite history only when the repository's owner says so.

## The policy in `run_summary.json`

`run_summary.json` includes an agent-facing policy per scenario:

- `recommended_action`: `none`, `resume`, `rerun_full`, `manual_fix_required`
- `confidence`: `high`, `medium`, `low`
- `operator_message`: suggested next command

Failure classes are heuristic:

- `transient`: timeout, network, or platform availability patterns
- `deterministic`: configuration, schema, validation, or metadata patterns
- `unknown`: not clearly classified

## Prune old run artifacts (opt-in)

```bash
python scripts/build_harness/harness.py prune --prune-older-than 7d
python scripts/build_harness/harness.py run --prune-older-than 7d
python scripts/build_harness/harness.py report --run-id <run_id> --prune-older-than 7d
```

## Remove a token that an older version left

Data loads used to write the org's access token into the plan's tracked `export.json`, and a load that was killed left
it there (measured 2026-11-11). They now run in a temp copy, and the next load of a plan removes a token that is still in
it. To check every plan at once:

```bash
git grep -l accessToken -- datasets/sfdmu
```

It prints nothing on a clean tree. For a file you had not edited, run `git restore -- <file>`. For one you had, that would
discard your edits: set `"orgs": []` by hand, then review the whole diff, because the old load also rewrote the file's
formatting (trailing newline, non-ASCII escapes).

## Resumable UI flakes on fresh orgs

This Robot-backed step has failed on a freshly created `ent-sb0` org and then passed on `resume` with no change. The harness classed the failure `unknown`, so `run_summary.json` recommends `resume`. Resume once before investigating; if the same step fails again, open its Robot log and treat it as a real failure. `configure_product_discovery_settings` is not one of these: a build runs its Robot suite only with `index_and_search` on. When its error ends by saying that the Product Discovery settings changed or are unknown, or when the run was stopped or killed during this step, compare the settings with the ones it logged before its change, before you resume: the next run may find the catalog set and pass without comparing.

| Step | Robot task | Symptom in `scenario.log` | Seen |
|------|------------|---------------------------|------|
| 10 `prepare_docgen` | `enable_document_builder_toggle`, run with its Robot suite | `Keyword '_EnsureToggleByLabel' failed after retrying`, the locator for the `Document Builder` switch not found; the suite's other tests pass | twice |

`enable_document_builder_toggle` runs a Playwright script when `.venv-ui` is installed (the step's log says "(Playwright)"). A failure there isn't one of these flakes: read `result.json` in the step's `enable_document_builder_<timestamp>` folder under `robot_results/` before you resume ([how to read it](../../robot-testing/references/setup-ui-playwright.md#when-a-run-fails)). A harness workspace links the clone's `.venv-ui`, so install it once in the clone you build from.

Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two runs wrote the same `output.xml`. A setup task on current code cannot cause it. See [Run several builds at once](org-lifetime-and-parallel-runs.md#run-several-builds-at-once).
