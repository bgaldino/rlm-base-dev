# Doc layers in this repository

Part of the `doc-consistency` skill ([`SKILL.md`](../SKILL.md)). Read this when you are not sure which doc holds the truth, or how one
is kept current.

Understanding where truth lives prevents duplication drift.

| Layer | Location | How to keep current |
| ----- | -------- | ------------------- |
| Generated CCI refs | `skills/cci-orchestration/references/tasks-reference.md`, `skills/cci-orchestration/references/flows-reference.md`, `skills/cci-orchestration/references/feature-flags.md` | `python scripts/ai/generate_cci_reference.py` |
| SFDMU plan READMEs | `datasets/sfdmu/**/README.md` (e.g. `datasets/sfdmu/qb/en-US/*/README.md`, `datasets/sfdmu/mfg/README.md`, `datasets/sfdmu/procedure-plans/README.md`) | Must match the plan's `export.json` + CSVs — enforce with `python scripts/ai/check_plan_readme_consistency.py --strict` (counts, operations, externalIds, object presence) |
| Agent instructions | `AGENTS.md` (`CLAUDE.md` is a symlink) | Single source; edit `AGENTS.md` only |
| Human setup / reference | `README.md`, `docs/index.md`, `docs/guides/` | Manual — skills-first entry point, navigation, installation and operations; task/flow/flag tables remain generated |
| Skill files | `skills/*/SKILL.md` + sub-files | Manual — cross-references to task names, paths |
| Guides and features | `docs/guides/`, `docs/features/`, `docs/references/` | Manual prose; watch for stale task/flow names |
| Copilot instructions | `.github/copilot-instructions.md` | Pointer only — keep thin, link to `AGENTS.md` |
