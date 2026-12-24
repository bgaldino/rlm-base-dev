---
name: doc-consistency
description: >-
  Check that repository documentation matches code and configuration changes before a PR
  is ready. Use when task names, flow steps, feature flags, SFDMU plans, generated
  references, or skill indexes change and related docs need updating.
metadata:
  area: maintenance
  title: "Doc Consistency"
  router: "Review docs before merge"
  min_door: "workstation"
  full_doors: "build"
---

# Documentation Consistency — Pre-Merge Doc Review

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill **before marking a PR ready** to verify that all affected
documentation stays aligned with code changes. It replaces multi-round
review-loop fixes ("fix stale description", "update README task name",
"regenerate CCI reference") with a single lookup pass.

## Quick Rules

1. **If you changed `cumulusci.yml`** — run `python scripts/ai/generate_cci_reference.py` and commit the output. Verify `git diff` on `tasks-reference.md`, `flows-reference.md`, `feature-flags.md` shows only your intended changes.
2. **If you renamed or added a CCI task** — grep `README.md`, `AGENTS.md`, `docs/`, and `skills/` for the **old name**; update or remove every stale reference.
3. **If you changed an SFDMU plan** (`export.json`, CSVs, objects, operations) — update the plan's `README.md` in the **same commit**, then run `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>` to confirm the README's object table and `# N records` listings still match the plan (record counts, operations, externalIds, object presence) — `--strict` is required to also gate on operation/externalId mismatches and missing-object rows, which are WARN-level and pass by exit code without it. Also run `python scripts/validate_sfdmu_v5_datasets.py`.
4. **If you changed feature flags** (added, removed, renamed, changed default) — verify the generated `feature-flags.md` was regenerated (rule 1), and update affected setup or operations guidance in `docs/guides/`.
5. **If you changed a Python task class** (`tasks/*.py`) — check the task's `description` in `cumulusci.yml`, the generated CCI task reference, and any `docs/` guide that names it.
6. **If you changed Robot test suites or resources** — check `robot-testing/SKILL.md` tables (Setup tasks / E2E tasks) and `docs/guides/org-operations.md` troubleshooting.
7. **If you created a new skill or sub-file** — follow `skills/skill-authoring/SKILL.md` and run `python scripts/ai/generate_skill_manifest.py`, which adds a top-level skill to `AGENTS.md`, `skills/README.md` and `.claude/skill-manifest.yml`, and a sub-file to the manifest; register sub-files in the parent `SKILL.md`, their only hand-kept registry (the manifest's `sub_skills` lists are generated) — `AGENTS.md` carries no second-level index.
8. **Quick verification** — run `python scripts/ai/generate_cci_reference.py` and then `git diff` to confirm only intended changes appear. Run `python scripts/validate_sfdmu_v5_datasets.py` — expect **0 Critical, 0 High** on a clean tree (the `mfg/en-US/mfg-multicurrency` plan that used to fail this check was removed, pack 110) and treat any Critical or High as new.

## DO NOT

- **DO NOT** duplicate procedural content across `README.md`, `AGENTS.md`, and skill files — keep one source and add pointers.
- **DO NOT** re-add a hand-maintained task listing (e.g. the removed `docs/references/cci-task-reference.md`). The single source for project tasks is the generated `skills/cci-orchestration/references/tasks-reference.md` (run `python scripts/ai/generate_cci_reference.py`); for CumulusCI built-in tasks use `cci task list` / `cci task info <name>`.
- **DO NOT** edit `CLAUDE.md` — it is a symlink to `AGENTS.md`.
- **DO NOT** skip the plan README when changing SFDMU plan behavior.

---

## Change-Surface Map

The core lookup: **when X changes, verify Y**.

| What changed | Docs to verify or update |
| ------------ | ------------------------ |
| `cumulusci.yml` (tasks, flows, flags) | Generated refs (run script), affected `docs/guides/` workflows, `AGENTS.md` Common Workflows |
| `tasks/*.py` (class, options, description) | `cumulusci.yml` description, generated task reference, relevant `docs/` guide |
| `datasets/sfdmu/**/export.json` or CSVs | Plan `README.md` in same directory, then `check_plan_readme_consistency.py` (README ↔ plan) **and** the SFDMU v5 validator (plan compliance) |
| Feature flag add/rename/default change | Generated `feature-flags.md`, `AGENTS.md` edition flags, affected `docs/guides/` guidance |
| `robot/**` (new suite, renamed keyword) | `robot-testing/SKILL.md` task tables, `patterns.md`, `docs/guides/org-operations.md` troubleshooting |
| `templates/` or UX assembly logic | `ux-assembly-retrieve.md`, `docs/features/dynamic-ux-assembly.md` |
| A new `skills/` file; a skill's `min_door`, `full_doors`, `mcp_measured` or `org_needs`; `config/org_needs.json`, or a class, flow, permission set, object, field, data row or scratch feature that file names; `.claude-plugin/`, `.codex-plugin/` or `skills.sh.json`; `scripts/ai/build_skills_zip.py` or `.github/workflows/skills-zip.yml`; `scripts/ai/check_mirror_safety.py` or what it refuses | The matching row in [`change-map-skills-scripts-setup.md`](references/change-map-skills-scripts-setup.md) names them |
| How to get the skills, which setups exist, connecting an org, or installing the build toolchain | The one canonical page for each, listed in `change-map-skills-scripts-setup.md`. Every other doc gives a short pointer and a link, and does not restate the steps |
| `orgs/*.json` (scratch org definitions) | `docs/guides/org-operations.md` Quick Start if it names specific configs |
| `scripts/apex/*.apex` | `troubleshooting/SKILL.md` if it references the script |
| `.forceignore` | No doc update, but verify retrieve/deploy intent is consistent |
| `scripts/ai/*.py` | The skill that owns the script (see `skills/README.md` **Script Reference**). Only a brand-new script *directory* earns a row there |
| **New** `scripts/<dir>/` with a `README.md`, `scripts/*.py` (top level) or `scripts/apex/*.apex` | `change-map-skills-scripts-setup.md` says which index must list it, and when; `analyze_agent_tooling.py check` fails on a missing `scripts/<dir>/` row |
| **New** `docs/guides/*.md` | Guide tables in `docs/index.md` (linked from `README.md`) — an unindexed guide is invisible (gated: `scripts/ai/check_docs_entry_paths.py`, which also keeps a `git clone` command and the retired hosted-MCP product name to their allowed files) |
| `unpackaged/**/classes/*.cls` behavior change | `docs/references/revenue-cloud-permissions.md` if the class is permission-gated — especially when its **destructive scope** grows |
| A **product/SKU added** to any dataset | *Every* plan CSV that carries that SKU, and each of their READMEs — see below |
| `scripts/build_harness/harness/` or `harness.py` | `skills/build-harness/SKILL.md` and its `references/` (module and test lists: `implementation-notes.md`), `docs/guides/build-harness.md` |
| `scripts/build_harness/tui/` or `tui-cci` | `scripts/build_harness/tui/README.md`, `skills/build-harness/SKILL.md` and its `references/implementation-notes.md` and `references/tui-org-creation.md` |
| **API version bump** for a new release | Every doc carrying a `vNN.0` **except the frozen corpora** (*Excluded from the sweep*, below) — and see *An API bump must not rewrite a verified capture*: a verified capture is provenance, not a version to retarget |

### Excluded from the sweep ≠ never updated

`EXCLUDED_PREFIXES` in `scripts/ai/bump_api_version.py` keeps some paths out of the mechanical sweep, for two
reasons; read it there. **Frozen, never bump, in the sweep or by hand:** `docs/salesforce/**`
and `postman/`, which record a past release. **Excluded, with nothing to retarget:** `.agents/context/**` and
`.agents/artifacts/**`. In code, keep "verified on" or "observed at" on the same line as a capture's version, so
`PROVENANCE_LINE_RE` spares it.

### An API bump must not rewrite a verified capture

The docs are a **manual** pass: `bump_api_version.py` never touches `.md`. Retarget prose that answers "which endpoint do I
call now"; leave captures ("verified live", "live-tested", "verified against") alone, because the capture org's maximum API
version caps what could have been called at all. To publish a captured contract at the new release, keep the new path and
say in the banner which release and API the capture was taken at. In a new claim, name the version inline
("live-verified v67.0"), not in a document-wide header.

**Before a bump, read [`api-version-sweep.md`](references/api-version-sweep.md):** the search that finds every
capture wording, how to triage a hit, and the traps that make a sweep return a false zero.

### Adding one product touches many plans

A single new SKU fans out across every plan that carries it — catalog, pricing,
images, rating, rates, tax. Each of those plans has a README with record counts.
Missing one is silent until the consistency check runs, so **always run it repo-wide
rather than on the plan you were editing**:

```bash
python scripts/ai/check_plan_readme_consistency.py --strict   # no argument = all plans
```

⚠ The checker validates **object tables and file-tree listings only** — it does
**not** read counts written in prose or headings. Those you must update by hand.

---

## Doc Layers in This Repo

Generated: the CCI references in `skills/cci-orchestration/references/`, and the skill indexes and manifest (Quick Rule 7). Must
match the plan's `export.json` and CSVs: each SFDMU plan README. Single source: `AGENTS.md`. When unsure which doc is
the source or how it is kept current, read [`doc-layers.md`](references/doc-layers.md).

---

## Validation Checks

All checks are offline; this skill edits local docs and guides no org write, so it has no org read-back.

```bash
python scripts/ai/pr_gate.py --base origin/<base>          # all of the below, selected by your diff
                                                         # (<base>: the PR's base — main unless preview/* or release/*)
python scripts/ai/generate_cci_reference.py              # regenerate references
git diff skills/cci-orchestration/               # should show only intended changes
python scripts/validate_sfdmu_v5_datasets.py             # plan v5 compliance — should PASS (0 Critical, 0 High) on a clean tree
python scripts/ai/check_plan_readme_consistency.py --strict  # plan README ↔ export.json/CSVs — should PASS (0 errors, 0 warnings)
python tests/test_doc_build_steps.py                     # doc `N.M | <flow>` step numbers ↔ cumulusci.yml
python tests/test_erd_doc_counts.py                      # ERD object/field/domain counts in docs ↔ erd-data.json
```

`test_erd_doc_counts.py` covers the same shape of drift one level down: the headline ERD
triple is swept on every refresh, but the **per-domain** counts underneath it are not, and
15 of them described nothing measurable. It gates the domain counts and the derived figures
against `erd-data.json`, and the mermaid inventories against the `.mermaid` files —
**entity counts are not domain object counts**, so never read one off the other. Run it
after any ERD refresh; `schema-validation` owns where it sits in that procedure. Adding a
citation or a site will fail the pinned check count, which you then raise deliberately.

⭐ **Four rules that came out of it, and generalize to any check over hand-copied figures:**

1. **Enumerate against the data, not against the phrasings you know.** List every numeral
   the source can justify, subtract what a check covers, read what is left. The first sweep
   here closed at 15 of 32 instances; three review rounds then each found one more by
   reading, and the enumeration found the rest in a second.
2. **Assert per site, and pin the total count** — but pair the pin with checks that name
   what is absent. A count invariant is a good backstop and a bad explanation.
3. **Gate the figures your rationale quotes to justify itself.** They read as prose and so
   escape the count checks entirely.
4. **A qualitative claim about the data is a citation too**, and nothing can gate it. Prefer
   wording the data cannot contradict over a ratio or a "most" — a summary statistic in
   prose carries all the drift risk of a number and none of the gateability.

Full retrospective, including the three occasions this check had the defect it was written
to catch: [`erd-count-drift.md`](references/erd-count-drift.md).

`test_doc_build_steps.py` covers a class of drift that reading cannot catch.
Build-step numbers in docs are hand-maintained with no generator, so **inserting
or removing a single step silently invalidates every citation downstream of it**.
Eight rows in `docs/references/revenue-cloud-permissions.md` had gone off by one
that way, and the `prepare_agents` permission-set row was additionally wrong on
its *substep* because a step had been removed from that subflow. Two reviewers
flagged the substep; nobody caught the parents; and the first fix attempt
refuted a correct finding because it audited a stale checkout. The check reads
the flows and asserts, for every `| N.M |` cell on a line naming a subflow, that
`N` is that subflow's step in `prepare_rlm_org` and `M` exists inside it. Run it
whenever a step is added to or removed from a flow — not only when a doc changes,
since **the doc that goes stale is usually not in the same PR**.

It audits both citation forms — the `| N.M |` table coordinate and the prose
`` `flow` step N ``. Where prose also names the task (`` `prepare_agents` step 8 →
`activate_agents` ``, or `via`/`:`/`—` in place of the arrow) the task is checked
too, so the citation is pinned by identity rather than existence. **Where it does
not, only existence is checked, and that gap is load-bearing**: five citations in
the permissions reference named steps of `prepare_core` that all exist and all held
a different task, and the check passed over every one — so **write the task after
the step number** (`` `flow` step N → `task` ``), which is what moves a citation
from existence to identity. Putting the name *before* the number does not count;
the five corrections were first written that way and stayed unchecked until they
were reordered. The name must be one CumulusCI declares, so ordinary prose after a
step number ("step 4 — see `api_names`", "step 11 via `sf`") is not read as a claim.

Two forms remain existence-only by construction, and are worth knowing before
trusting a green run: a step whose target is itself a **subflow**, and a citation
naming a **standalone flow** (`run_qb_idempotency_tests`, `prepare_billing_portal`).
Both resolve for existence but have no task at that coordinate to compare against.

It also audits flows that are **not** part of `prepare_rlm_org`
(`run_qb_idempotency_tests`, `prepare_billing_portal`) by resolving each on its own
numbering, rather than dropping them for being unreachable from the root. A cited
name CumulusCI does not know at all is **reported by name and location** instead of
skipped, so renaming a flow surfaces its citations rather than quietly removing them
from the audit; it is a note, not a failure, because a doc here may legitimately
describe a flow defined on another branch (`prepare_manufacturing` is the current
example). An unreadable file is fatal. The check also self-tests over fixture docs:
without that, deleting the standalone-flow resolution or restoring the silent read
skip removed *coverage* while still reporting a full pass — the same defect class it
was written to find in the docs.

Run it from the repo root, with the CumulusCI venv's python. It resolves the flow
through CumulusCI rather than parsing `cumulusci.yml`, so it inherits CumulusCI's
own repo detection, which looks for a `.git` **directory** — and in a git worktree
`.git` is a file. So **the check cannot run inside a worktree**, which is worth
knowing because rebuilding a branch in a worktree is this repo's remedy for a
branch that has picked up foreign commits. It fails loudly either way and names
which of the two it hit (CumulusCI absent, versus CumulusCI present but no project
resolved) — it never reports a clean audit it did not perform.

If the diff shows unintended changes, investigate before committing. To commit the regenerated files:

```bash
python scripts/ai/generate_cci_reference.py
git add skills/cci-orchestration/references/tasks-reference.md \
       skills/cci-orchestration/references/flows-reference.md \
       skills/cci-orchestration/references/feature-flags.md
```

---

## Sub-Files

| File | Contains |
|---|---|
| [`change-map-skills-scripts-setup.md`](references/change-map-skills-scripts-setup.md) | The change-map rows for skill files, front matter and packaging, mirror safety, new scripts and the setup pages. |
| [`api-version-sweep.md`](references/api-version-sweep.md) | What an API version bump skips and why, the search for verified captures, and how to triage a hit. |
| [`doc-layers.md`](references/doc-layers.md) | Each documentation layer: where it is and how to keep it current. |
| [`erd-count-drift.md`](references/erd-count-drift.md) | Retrospective on the ERD count drift and the six review rounds that gated it: what 15 wrong per-domain counts cost, the three occasions the check carried the defect it was written to catch, the sweep declared closed at 15 of 32 instances, and the carry-outs for the next check over hand-copied figures. Read before writing or hardening such a check, or when a sweep of yours has just been reported closed. Does not restate the ERD refresh procedure — `schema-validation` owns that. |

## Related Skills

`skills/cci-orchestration/SKILL.md`, `skills/sfdmu-data-plans/SKILL.md`, `skills/repo-integration/SKILL.md`,
`skills/robot-testing/SKILL.md`, `skills/apex-authoring/SKILL.md`, `skills/lwc-authoring/SKILL.md`,
`skills/release-enablement/SKILL.md`, `skills/revenue-cloud-docs/SKILL.md`,
`skills/revenue-cloud-data-model/SKILL.md`, `skills/usage-consumption/SKILL.md`, `skills/troubleshooting/SKILL.md`
