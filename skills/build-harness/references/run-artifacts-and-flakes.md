# Run artifacts and known flakes

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when looking for a run's files, reading
`run_summary.json`, pruning old runs, removing a token an interrupted load left behind, or when a Robot-backed step fails on a fresh org.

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

## Remove a leaked token from a file you edited

Measured 2026-11-11: stopping a build during step 8 left the org's token in a tracked
`datasets/sfdmu/**/export.json`. After such a stop, `git restore` on an `export.json` you had edited would discard your edits.
Set `"orgs": []` by hand instead, then review the whole diff, because the load also rewrote the file's
formatting (trailing newline, non-ASCII escapes).

## Resumable UI flakes on fresh orgs

These Robot-backed steps have failed on a freshly created `ent-sb0` org and then passed on `resume` with no change. The harness classed each failure `unknown`, so `run_summary.json` recommends `resume`. Resume once before investigating; if the same step fails again, open its Robot log and treat it as a real failure. Do not resume `configure_product_discovery_settings` yet when its error ends by saying that the discover-products flow is lost or unknown: read the flow and restore it first, because the next run takes the flow it finds as the one to keep.

| Step | Robot task | Symptom in `scenario.log` | Seen |
|------|------------|---------------------------|------|
| 10 `prepare_docgen` | `enable_document_builder_toggle`, run with its Robot suite | `Keyword '_EnsureToggleByLabel' failed after retrying`, the locator for the `Document Builder` switch not found; the suite's other tests pass | twice |
| 27 `prepare_pricing_discovery` | `configure_product_discovery_settings` | `Default Catalog "<catalog>" could not be set within 90s`, last error `page_not_ready` (combobox or its shadow elements not yet rendered) | once |

`enable_document_builder_toggle` runs a Playwright script when `.venv-ui` is installed (the step's log says "(Playwright)"). A failure there isn't one of these flakes: read `result.json` in the step's `enable_document_builder_<timestamp>` folder under `robot_results/` before you resume ([how to read it](../../robot-testing/references/setup-ui-playwright.md#when-a-run-fails)). A harness workspace links the clone's `.venv-ui`, so install it once in the clone you build from.

Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two runs wrote the same `output.xml`. A setup task on current code cannot cause it. See [Run several builds at once](org-lifetime-and-parallel-runs.md#run-several-builds-at-once).
