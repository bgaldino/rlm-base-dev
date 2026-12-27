# Project Map — Revenue Cloud Base Foundations

## Repository Snapshot

- **Repository:** `rlm-base-dev`
- **CCI project:** `rlm-base`
- **Salesforce release and API version:** recorded in `.claude/skill-manifest.yml`
  (`salesforce_release_active`, `api_version_active`); not restated here.
- **Source format:** SFDX
- **Default branch:** `main` — the current line and the default PR base. Next-release work
  goes on `preview/<n>`; earlier lines are `release/<n>`. See
  [README → Branch Information](../../README.md#branch-information).

## Agent Memory Files

- `.agents/context/project-memory.json` — deterministic machine-readable project memory.
- `.agents/schemas/project-memory.schema.json` — JSON Schema for the memory file, enforced by
  `tests/test_project_memory_schema.py`.
- `.agents/context/project-map.md` — human-readable orientation map for agents.

## Ownership Map

| Path | Ownership / Purpose | Agent Notes |
| --- | --- | --- |
| `cumulusci.yml` | CCI project, task, flow, org, and feature-flag configuration | After edits, run `python scripts/ai/generate_cci_reference.py` and commit regenerated references. |
| `config/` | Scratch org definition configuration | Review org shape and feature changes against the active release's expectations. |
| `force-app/` | Core SFDX metadata | Keep profile and object safety constraints in mind. |
| `unpackaged/pre/` | Pre-deploy metadata | Deploys before core metadata/data. |
| `unpackaged/post_*/` | Feature-specific post-deploy metadata | Verify edition and feature guards when adding bundles. |
| `unpackaged/post_ux/` | Generated UX assembly output | Forbidden for manual edits; edit `templates/` instead. |
| `templates/` | Source of truth for generated UX | Run the UX assembler or drift flows to regenerate output. |
| `datasets/sfdmu/` | SFDMU v5 plans and CSVs | Validate with `python scripts/validate_sfdmu_v5_datasets.py`; keep v5 external ID rules. |
| `datasets/context_plans/` | Context definition plans | Keep context plan names aligned with CCI task options. |
| `datasets/constraints/` | Configurator constraint data | Coordinate data changes with validation/import tooling. |
| `datasets/tooling/` | Tooling API metadata exports | Treat as metadata snapshots. |
| `scripts/apex/` | Apex activation/deletion scripts | Keep scripts bulk-safe and avoid unsafe single-record loops. |
| `scripts/ai/` | Agent support utilities | Includes CCI reference generation and ERD/manifest helpers. |
| `scripts/erd/` | Schema and ERD tooling | Use for cross-release schema comparisons (260/262/264) and ERD generation. |
| `scripts/soql/` | Reusable SOQL queries | Prefer checked-in query files for repeatable analysis. |
| `tasks/` | Custom Python CCI tasks | Use `org_config.username` for `sf` CLI; reserve tokens for REST. |
| `tests/` | Offline Python test suites | `scripts/ai/pr_gate.py` runs the ones a change selects. |
| `robot/rlm-base/` | Robot Framework tests | Setup and E2E automation. |
| `orgs/` | Scratch org definitions | Review for accidental churn before merge. |
| `postman/` | RLM API collections | Manual/API testing artifacts. |
| `docs/` | Documentation | Use lower-kebab-case filenames under `docs/`. |

## High-Risk Safety Constraints

1. Never hand edit `unpackaged/post_ux/`; edit `templates/` and regenerate.
2. Do not add `layoutAssignment` or `applicationVisibilities` to `force-app/` profiles; use `templates/profiles/`.
3. Do not add object metadata with `actionOverrides` to `force-app/`; use `templates/objects/`.
4. Do not switch SFDMU `Upsert` plans to `Insert` plus `deleteOldData: true` without explicit user approval after explaining the applicable v5 bug and confirming no safer external ID exists.
5. Do not pass `access_token` to `sf` CLI commands; use usernames or aliases with `--target-org`.
6. Do not add `EmailTemplatePage` flexipages to `templates/flexipages/`.
7. Do not commit real emails in `rlm.network-meta.xml`; keep placeholders.
8. Do not commit or push directly to `main`, `preview/*` or `release/*` — feature branch plus PR, for docs and agent-instruction files as well as code. Never force-push any of them without explicit approval; PRs are routinely stacked on them.

## Generated References

Generated CCI references are sourced from `cumulusci.yml` and regenerated with:

```bash
python scripts/ai/generate_cci_reference.py
```

Tracked generated references currently recorded in project memory:

- `skills/cci-orchestration/references/tasks-reference.md`
- `skills/cci-orchestration/references/flows-reference.md`
- `skills/cci-orchestration/references/feature-flags.md`

## External Systems

- **CumulusCI (CCI):** task and flow orchestration. Use `cci ... --org <cci_alias>`.
- **SFDMU v5:** data import/export through `sf sfdmu run`; **v5.6.4+ is required** (5.6.4 fixed Upsert matching for relationship-traversal externalIds; enforced by `validate_setup`, the Docker build, and CI).
- **Salesforce CLI:** metadata/data/org commands. Use `sf ... --target-org <sf_alias_or_username>`.
- **Robot Framework:** setup and E2E test automation in `robot/rlm-base/`.
- **PMOS manifest:** cross-repo skill manifest at `.claude/skill-manifest.yml`; validate with `python scripts/ai/skill_manifest.py --check` when using PMOS integration.

## Recommended Agent Startup Checklist

1. Read `AGENTS.md` and any nested `AGENTS.md` files in paths you will edit.
2. Read `.agents/context/project-memory.json` for deterministic repo memory.
3. Validate memory edits against `.agents/schemas/project-memory.schema.json` with
   `python tests/test_project_memory_schema.py` (also run by `pr_gate.py`).
4. Inspect `git status --short` before and after changes.
5. Run the smallest relevant validation command for the files you touched.
6. Commit changes on the current branch and open a PR when code or documentation changes are made.
