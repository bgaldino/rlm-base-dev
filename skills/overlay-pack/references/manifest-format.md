# `pack.yml`: keys, placeholders and an example

Part of the `overlay-pack` skill ([`SKILL.md`](../SKILL.md)). Read this before writing or changing a manifest. The table of
step kinds, with what makes each one pass or fail, is in `SKILL.md` → **Manifest (`pack.yml`)**.

## The pack's folders

One folder per build area, each with its own README: for example `catalog/` (an SFDMU
plan and its picklist metadata), `cml/`, `pricing/` (metadata, a context plan, a data
plan, a procedure overlay script), `billing/`, `approvals/`, `dro/`. Beside them:
`pack.yml`, the loader, a gate runner, and the build plan with its golden tests. The
pack's folders read Foundations through a `foundations` link next to the pack
(`<pack>/../foundations`), which the stage recreates.

## Keys and placeholders

Top-level keys:

| Key | Holds |
|-----|-------|
| `version`, `name` | Manifest format version and the pack's name. |
| `base` | The base build the pack expects: the harness scenarios file, the scenario name, the release. |
| `stage.exclude` | Paths and `**/<name>` patterns left out of the staged copy: `.git`, SFDMU `reports` and `target`, the source workbook, generated output, `__pycache__`. |
| `stage.metadata_copies` | `<name>: <pack path>`: a metadata folder copied again to `<stage>/meta/<name>`, for folders that hold more than the deploy should. |
| `stage.metadata_copy_drop` | `<name>: [files]` removed from that copy (a build script kept beside the metadata). |
| `layers` | Ordered list of `{id, phase, steps}`. `phase` names the plan phase and gate the layer serves. |

Each step has a unique `id` (across the manifest; the loader refuses duplicates), a
`kind`, and an optional `note` recording its side effects or a known wait. String
fields take placeholders: `{cci}` (the cci executable), `{py}` (a Python with PyYAML,
CCI's own), `{org}` (CCI alias), `{sf}` (sf alias), `{foundations}` (the Foundations
checkout), `{pack}` (the staged pack), `{meta}` (the staged metadata copies).

## The `fresh` step

A `fresh` step polls `check_decision_table_freshness` (every 30 seconds in the proved
loader), runs the `refresh_all_decision_tables` flow once if tables are still Stale
after 5 minutes, and fails after 15. "Not comparable" passes because the check declines
to guess on some tables ([`decision-tables`](../../decision-tables/SKILL.md) Quick Rule 6); a fulfillment fallout table
read that way on both measured orgs once its rules were loaded [Measured: 2026-11-17, 264].

## Illustrative manifest

Names are placeholders. Use your own pack's folders, models and permission sets.

```yaml
version: 1
name: mypack
base: {harness_scenarios: harness/scenarios.json, scenario: mypack-base, release: "264"}
stage:
  exclude: [".git", "**/reports", "**/target", "**/source", "**/__pycache__"]
  metadata_copies: {fulfillment: fulfillment/metadata}
  metadata_copy_drop: {fulfillment: [build_fulfillment.py]}
layers:
  - id: catalog
    phase: P3
    steps:
      - {id: catalog-meta, kind: deploy, dir: "{pack}/catalog/metadata"}
      - {id: catalog-pass1, kind: run, cmd: ["{cci}", task, run, load_sfdmu_data, -o, pathtoexportjson, "{pack}/catalog", --org, "{org}"]}
      - {id: catalog-check, kind: run, cmd: ["{py}", skills/product-catalog-loading/scripts/check_classification_attrs.py, --target-org, "{sf}", --plan, "{pack}/catalog"], note: "exit 0 continues; a non-zero exit stops the load and the operator follows product-catalog-loading plan-loading.md step 5 (it needs the first check's missing list, so copy this step's log before any resume overwrites it)"}
      - {id: cml-import, kind: run, cmd: ["{cci}", task, run, import_cml, --org, "{org}", -o, data_dir, "{pack}/cml"]}
      - {id: cml-cycle, kind: run, cmd: ["{cci}", task, run, manage_expression_sets, --org, "{org}", -o, operation, deactivate_versions, -o, version_full_names, MyModel_V1], note: "a reload's changed model reaches the solver only after a cycle; skipped when inactive (see rerun-and-idempotency.md)"}
      - {id: cml-activate, kind: run, cmd: ["{cci}", task, run, manage_expression_sets, --org, "{org}", -o, operation, activate_versions, -o, version_full_names, MyModel_V1]}
  - id: pricing
    phase: P4
    steps:
      - {id: pricing-meta, kind: deploy, dir: "{pack}/pricing/metadata", tests: [MyPackPricingTest]}
      - {id: pricing-permset, kind: assign, permset: MyPack_Pricing}
      - {id: pricing-context, kind: run, cmd: ["{cci}", task, run, manage_context_definition, --org, "{org}", -o, plan_file, "{pack}/pricing/context/manifest.json"]}
      - {id: pricing-data, kind: run, cmd: ["{cci}", task, run, load_sfdmu_data, -o, pathtoexportjson, "{pack}/pricing", --org, "{org}"]}
      - {id: pricing-overlay, kind: run, cmd: ["{py}", -u, "{pack}/pricing/build_overlay.py", --target-org, "{sf}", --apply]}
      - {id: refresh, kind: run, cmd: ["{cci}", flow, run, refresh_all_decision_tables, --org, "{org}"]}
      - {id: search-index, kind: run, cmd: ["{cci}", task, run, rebuild_search_index, --org, "{org}"]}
      - {id: pricing-fresh, kind: fresh}
  - id: fulfillment
    phase: P6
    steps:
      - id: setup-done
        kind: check
        soql: "SELECT Id FROM DecisionTable WHERE DeveloperName = '<Table>' AND Status = 'Active'"
        expect_rows: 1
        instructions: |
          Sign in (sf org open -o {sf}) and do the Setup steps in fulfillment/README.md.
          Then rerun the load with --from setup-done.
      - {id: fulfillment-meta, kind: deploy, dir: "{meta}/fulfillment", wait: 20}
```
