# Run artifacts and known flakes

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when looking for a run's files, or when a Robot-backed
step fails on a fresh org.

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

## Resumable UI flakes on fresh orgs

These Robot-backed steps have failed on a freshly created `ent-sb0` org and then passed on `resume` with no change. The harness classed each failure `unknown`, so `run_summary.json` recommends `resume`. Resume once before investigating; if the same step fails again, open its Robot log and treat it as a real failure.

| Step | Robot task | Symptom in `scenario.log` | Seen |
|------|------------|---------------------------|------|
| 10 `prepare_docgen` | `enable_document_builder_toggle` | `Keyword '_EnsureToggleByLabel' failed after retrying`, the locator for the `Document Builder` switch not found; the suite's other tests pass | twice |
| 27 `prepare_pricing_discovery` | `configure_product_discovery_settings` | `Default Catalog "<catalog>" could not be set within 90s`, last error `page_not_ready` (combobox or its shadow elements not yet rendered) | once |

Exit 252 with `ParseError: not well-formed` after the tests passed is not a flake: two builds wrote the same `output.xml`. See [Run several builds at once](org-lifetime-and-parallel-runs.md#run-several-builds-at-once).
