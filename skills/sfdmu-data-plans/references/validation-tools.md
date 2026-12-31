# Validating a plan: the commands

Part of the `sfdmu-data-plans` skill ([`SKILL.md`](../SKILL.md)). Read this for the one-plan and live-org forms of each check, or to
check a plan kept outside the repository. What must pass before a change is done is in `SKILL.md` → **Validation Checks**.

```bash
python scripts/validate_sfdmu_v5_datasets.py                           # validate all shipped plans (skips test/, *.bak, and the gitignored extractions/ and reconcile/ output)
python scripts/validate_sfdmu_v5_datasets.py --dataset datasets/sfdmu/qb/en-US/qb-pricing  # one plan
python scripts/validate_sfdmu_v5_datasets.py --fix-all --dry-run       # preview fixes
python scripts/validate_sfdmu_v5_datasets.py --fix-all                 # apply fixes
```

After a layered or partly failed load, check the product view as well (read-only; see
[*Reloading a Plan Into a Live Org*](reload-and-status-objects.md#reloading-a-plan-into-a-live-org)):

```bash
python3 "<skill_dir>/scripts/sfdmu_product_view.py" capture --target-org <sf_alias> --shape q3 --out q3-view.json
python3 "<skill_dir>/scripts/sfdmu_product_view.py" compare baseline.json q3-view.json   # exit 1 on any difference
```

The validator checks the **plan** (export.json/CSV v5 compliance). To check that the
plan's **README** still matches the plan after you edit objects/CSVs (record counts,
operations, externalIds, phantom/missing objects), run the consistency checker — it
fails (exit 1) on drift, so it doubles as a pre-merge gate. Use `--strict` (what
`pr_gate.py` actually runs) — without it, operation/externalId mismatches and
missing-object rows are WARN-level and exit 0:

```bash
python scripts/ai/check_plan_readme_consistency.py --strict                                  # all plans
python scripts/ai/check_plan_readme_consistency.py --strict datasets/sfdmu/qb/en-US/qb-pricing  # one plan
```

A plan outside the repo is skipped (`skip … — outside the repo`), and the run can still pass with
zero plans checked: read the "Checked N" count, not the result. To check a plan kept elsewhere (an
overlay pack), copy it without `source/`, `target/` and `reports/` under the gitignored `datasets/sfdmu/test/`,
check the copy by passing its path (a run with no path skips `test/`) and delete it. [Repo: `scripts/ai/check_plan_readme_consistency.py`]

A load leaves SFDMU's `reports/`, `source/` and `target/` beside the plan. Under this repo's `datasets/` all three are gitignored. [Repo: `tasks/rlm_sfdmu.py`, `.gitignore`]

To check a plan against the **release** (fields it selects that the release doesn't have, values a
restricted picklist won't take, required fields it leaves out), run the release audit. `pr_gate`
runs it offline against the committed describe snapshot; at the start of a release, capture a new
snapshot and triage (runbook: `skills/schema-validation/references/release-data-plan-audit.md`):

```bash
python scripts/audit_data_plans.py audit                              # committed snapshot, all plans
python scripts/audit_data_plans.py audit --target-org <sf_alias> --plans qb/en-US   # live describe
```

To check for a populated `$$` lookup column that cannot resolve (Bug 4), for a parent key that stops its child's load
([#1218](v5-bugs.md#1218--a-composite-parent-key-of-relationship-fields-only)), and for plans that write different values to the
same record, run the layering check (no org needed; exit 1 on a finding its known lists don't hold, or a listed one that is gone):

```bash
python scripts/ai/check_sfdmu_layering.py            # check
python scripts/ai/check_sfdmu_layering.py --list     # every shared and intra-shape conflict, known or not, and where a create-only plan yields
```
