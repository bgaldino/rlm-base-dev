# AI Agent Instructions — Revenue Cloud Base Foundations

> Canonical instructions for **any** AI coding agent working with this
> repository (Cursor, Claude Code, GitHub Copilot, Codex, Windsurf,
> Aider, or any future tool). Safety-critical rules that apply to every
> task. Detailed guidance lives in skill files (see Skill Index below).

## Agent Entry Points

1. Read this file for universal rules; use the **AI Agent Skill Index** below
   or [.cursor/skills/README.md](.cursor/skills/README.md) to select task guidance.
   Read a skill before using its tools, and follow its linked sub-files as needed.
2. `CLAUDE.md` is a symlink to this file; edit `AGENTS.md` only for the shared
   contract. `.github/copilot-instructions.md` is a separate pointer to it.
3. [`REVIEW.md`](REVIEW.md) governs how reviews are conducted; this file governs
   required behavior and the response protocol. Keep verification, class sweeps
   and push discipline aligned between them; do not duplicate other review detail.
4. [`CONTRIBUTING.md`](CONTRIBUTING.md) covers contribution conventions.
   Governance companions: `LICENSE.txt` (Apache-2.0), `CODE_OF_CONDUCT.md`, `SECURITY.md`.
5. [`.agents/README.md`](.agents/README.md) describes routing, model guidance and
   project context; its adapters do not override this contract. Native discovery
   links under `.agents/skills/` and `.claude/skills/` share `.cursor/skills/`
   content. [Discovery, no-clone installs](docs/guides/agent-skill-discovery.md);
   `setup-tiers` says what a setup can run.

## Project Overview

**Revenue Cloud Base Foundations** automates creation and configuration of
Salesforce environments for Revenue Lifecycle Management (RLM).

**Branches are named by role, never by release number.** `main` is the current line
and the base for every PR except next-release work (`preview/<n>`) and patches to an
earlier line (`release/<n>`). Which release each one carries is recorded in
[README → Branch Information](README.md#branch-information), and the active release and API
version in `.claude/skill-manifest.yml` (`salesforce_release_active`, `api_version_active`). Don't restate them in other instructions.

While a release is pre-GA its Help docs can still change, so **a live org of that
release is ground truth, not documentation**. Scratch orgs take the dev hub's
release. Distinguish a *fresh* org from one *upgraded* from the prior release: an
upgrade grandfathers settings and schema, so it is not evidence about fresh builds.

Key technology stack:
- **CumulusCI (CCI)** — orchestration engine for tasks and flows
- **SFDMU v5** — data import/export (`sf sfdmu run`). **v5.6.4+ required**
  (5.6.4 fixed upsert matching for relationship-traversal externalIds —
  older 5.x duplicates records on rerun for Upsert plans like qb-prm;
  enforced by `validate_setup`, the Docker image build, and CI)
- **Salesforce DX / `sf` CLI** — metadata deployment and org management
- **Python** — custom CCI task classes in `tasks/`
- **Apex** — post-load activation scripts in `scripts/apex/`

## Repository Layout

`cumulusci.yml` defines tasks/flows/flags; `tasks/` implements Python CCI tasks.
`force-app/` holds core metadata (step 5); `unpackaged/pre/` precedes it and
`unpackaged/post_*/` holds feature bundles. `templates/` is the UX source
(step 30); `unpackaged/post_ux/` is generated output.

Paths: `datasets/`, `scripts/`, `tests/`, `robot/rlm-base/`. `datasets/bre/` and
`datasets/dx/` are untracked runtime output. See the [repository map](docs/references/repository-layout.md),
[org definitions](orgs/README.md), [TFID guide](orgs/tfid/README.md), and **Script Reference**.

Skills cite paths relative to the repository root, the folder that contains this
file. In a plugin install that root is the install folder, a cache copy; in a skills-only
install those files are absent and are read at
`https://github.com/bgaldino/rlm-base-dev/tree/main/`. Scripts write with
`output_root` in `scripts/_output_root.py`: under `RLM_OUTPUT_ROOT` if set, else your
current folder if it is outside the repository root, else the repository root. A clone run
from its own root or a folder inside it writes where it always did; run from any other
folder, output goes to that folder. Run a
script from your own folder by its full path; from inside a plugin cache copy with
`RLM_OUTPUT_ROOT` unset, `output_root` stops with an error rather than write there (a plugin
copy is recognised by its `plugins/cache` path, checked for Claude Code only).

## DO NOT — Safety Guards

1. **DO NOT** edit files in `unpackaged/post_ux/` — edit `templates/` instead
2. **DO NOT** add `layoutAssignment` or `applicationVisibilities` to
   `force-app/` profiles — use `templates/profiles/`
3. **DO NOT** add object `.object-meta.xml` files with `actionOverrides`
   to `force-app/` — they belong in `templates/objects/`
4. **DO NOT** change `operation: Upsert` to `operation: Insert` +
   `deleteOldData: true` without explicit user approval (see SFDMU rules)
5. **DO NOT** pass `access_token` to `sf` CLI commands — use
   `org_config.username` as `--target-org`
6. **DO NOT** add `EmailTemplatePage` flexipages to `templates/flexipages/`
   — they cannot deploy via Metadata API
7. **DO NOT** commit real emails in `rlm.network-meta.xml` — use the
   placeholder; the deploy task puts the org's address in the package it sends
8. **DO NOT** commit or push directly to `main`, a `preview/*` or a `release/*`
   branch — all changes go through a feature branch and a pull request. This
   applies to docs and agent-instruction files, not just code. Never force-push
   any of them without explicit user approval: PRs are routinely stacked on them,
   so rewriting one invalidates every one of them.
9. **DO NOT** present a behavioral Robot Framework change as verified —
   or merge one — on the strength of `robot --dryrun`. Dryrun validates only
   syntax and keyword resolution; it never launches a browser or runs the
   `Execute JavaScript`/shadow-DOM logic, so it is **not** verification. Any
   behavioral change to a `robot/**/*.robot` suite (keywords, locators, JS,
   click targets, wait/assert flow) **or** the Python task wrapper that invokes
   a suite (`tasks/rlm_*.py`) must be run against a **live scratch org** before
   the PR merges. If you must commit such a change unverified, say so explicitly
   and keep the PR blocked (label `blocked: needs-live-verification`) until a
   live run passes. Exempt: comment/`[Documentation]`-only edits, and resource
   files with no behavioral change. See
   `.cursor/skills/robot-testing/SKILL.md` → **Verification**.
10. **DO NOT** run a full org build (`prepare_rlm_org`, or any flow that builds
   an org from scratch) with a bare `cci flow run`, verification builds
   included. Run it through the build harness
   (`python scripts/build_harness/harness.py run`, from the main checkout), which
   records each step under `.harness/runs/<run_id>/` and can `resume` a failed
   or interrupted build. Ask before it creates a scratch org. Check an org's
   state with `sf org display`, never `cci org info`: for a config with no live
   org, `cci org info` creates one. See `.cursor/skills/build-harness/SKILL.md`.

## Org Identity: CCI vs SF CLI

CCI and `sf` CLI use **different alias registries**:

| Context | Flag | Example |
|---------|------|---------|
| CCI task/flow | `--org <cci_alias>` | `cci task run insert_quantumbit_pricing_data --org beta` |
| SF CLI command | `--target-org <sf_alias_or_username>` | `sf data query -q "..." --target-org <sf_alias_or_username>` |

CCI alias `beta` maps to an SF CLI alias `rlm-base__beta`. Never mix them.

In Python tasks: use `self.org_config.username` for CLI calls,
`self.org_config.access_token` + `.instance_url` for REST API only.

## Writes to an Org

A write to an org is not done until it has been read back. This covers DML, `sf data`,
deploys, SFDMU loads, Connect API calls, anonymous Apex, and CCI tasks or flows that do any
of these. Wait for any asynchronous work the write starts (flows, queued jobs, decision
table refreshes, context persists), then query the stored values and compare them with what
you intended. The write's success response, and your own report of it, are not the check.
When the read-back is field values on records found by equality filters and you know the
values before the write, write them to an expected-state file first and, after the wait, run
`python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file>`
(from a plugin install, the script's full path, run from your own folder);
its exit code and receipt are the check (the receipt is under `.readback/` of the output
folder, the repository root when run inside a clone; the script prints its path). The script reads with
`sf data query` only. A read-back it cannot express (a Tooling API or `GET` read, a count across
related records, a value computed from a file) stays a query plus a written comparison of what
you intended against what it returned; that is still a read-back, not "unverified". If you
cannot read it back at all, say so and label the result "unverified: human must read back".
For a flow or batch of writes, one read-back of the end state after the last write is enough.
When the owner says to skip read-back for a run (a dev org where speed matters), skip it,
but report the result as "unverified: human must read back", never as done. There is no setting that turns the rule off.
A skill that guides writes must name the query, what to wait for and the comparison under
**Validation Checks → Org read-back** (see `skill-authoring`).

---

## SFDMU v5 — Critical Rules

All data plans **must** comply with these rules. SFDMU v5 has breaking
changes from v4.

### externalId Format
- Use `;` delimiters: `Field1;Field2` (NOT `$$Field1$Field2`)
- `$$` columns in CSVs are valid for Upsert target-record matching

### v5 Bugs — only Bug 4 is live on the 5.6.4 floor

On 5.6.4+, Upsert works: **do not** introduce `operation: Insert` + `deleteOldData: true`
citing the fixed Bugs 1/2/3/5. Plans still carrying that pattern migrate only through the
gated `sfdmu-v5-optimization` initiative (live verification + per-operation approval).

**Bug 4 (still present, 5.8.0):** a `$$` lookup column (e.g. `Pricebook2.$$Name$IsStandard`)
resolves only when its parts are exactly the parent's `externalId` in the same pass;
self-references and differently keyed parents fail. **Fix:** a single-field reference
(`ParentGroup.Code`), or key the parent on those parts. `scripts/ai/check_sfdmu_layering.py`
flags it. History and fixed versions: `.cursor/skills/sfdmu-data-plans/SKILL.md` → **v5 Bugs**.

### CRITICAL — Insert + deleteOldData requires explicit approval

**Never propose changing `Upsert` to `Insert` + `deleteOldData: true` without:**
1. Explaining *why* Upsert cannot work (on the 5.6.4+ floor Bugs 1/2/3/5 are
   fixed — cite a concrete, current reason, not those historical bugs)
2. Confirming no direct-field externalId alternative exists
3. Getting **explicit user approval**

`deleteOldData: true` is destructive — it deletes all existing records
before inserting. When in doubt, keep Upsert.

### deleteOldData Deletion Order
Objects delete in **reverse array order**. Always order parent → child
in the array; deletions run child → parent.

---

## Common Workflows

```bash
cci task run insert_quantumbit_pricing_data --org beta
cci task run delete_quantumbit_pricing_data --org beta     # manual full teardown; prepare_pricing_data reloads in place
cci task run extract_qb_pricing_data --org beta
cci task run test_qb_pricing_idempotency --org beta
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs   # full org build: always through the harness (DO NOT 10)
cci task run assemble_and_deploy_ux --org beta
cci task run assemble_and_deploy_ux -o deploy false                 # dry-run: local assembly only, no org needed
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>   # retrieve + diff
python scripts/ux/ux_tool.py apply-drift                            # writeback + verify + reassemble
python scripts/ux/ux_tool.py writeback                              # dry-run writeback
cci task run validate_setup                                          # no org needed
cci task run check_decision_table_freshness --org beta               # readiness: is any lookup stale? (-o param1 strict to fail the build)
python scripts/validate_sfdmu_v5_datasets.py
python scripts/ai/generate_cci_reference.py                         # after cumulusci.yml edits
```

---

## Pre-merge checklists for AI agents

Before opening or updating a PR, **run `python scripts/ai/pr_gate.py --base origin/<base>` first**
(`<base>`: `main`, or the `preview/*`/`release/*` branch it targets).
Every selected check gates; missing dependencies fail rather
than skip. Inspect every result, including skips. Run locally even though CI
runs the same gate. Detailed procedures, generator behavior and enforcement
history: [.cursor/skills/audit-review/merge-and-review-procedures.md](.cursor/skills/audit-review/merge-and-review-procedures.md).

### Blind review pass before every push

Before each push to a PR branch, the first push and every push of
review fixes included, run a **blind review pass**: a fresh agent with no history of the
work reads the diff against the base and the **whole of each changed file**. Fix what it
finds and repeat until a pass returns nothing but nits. A local commit made after a pass
needs another pass. **Documentation-only changes are not exempt**: also search the other
docs for every statement the change makes false, by the claim and not by its expected
wording. The gate must pass on the diff that is pushed: run it after the last pass, or again if a pass changed anything. Procedure:
[`REVIEW.md`](REVIEW.md) → **Blind pass before pushing**.

### Required CI check

`Mechanical checks` from the GitHub Actions app is required on `main`, `preview/*`
and `release/*`. Running or missing checks block landing. Do not path-filter
away the workflow, rename the published job, or introduce another job with
that same name. Skip directives in commit messages leave the required check
pending; even quoting one can suppress workflows. Name the directives without
writing their literal syntax in commit messages. An admin bypass is a deliberate
decision to record, not a workaround.

### SFDMU data plans (`datasets/sfdmu/**`, `export.json`, CSVs)

1. Run `python scripts/validate_sfdmu_v5_datasets.py`: expect **0 Critical,
   0 High**. Treat any such finding as new.
2. Keep `externalId` delimiters and CSV `$$` columns aligned with the SFDMU
   rules above; destructive operation changes require explicit approval.
3. Every tracked plan needs a README. Update it when behavior or objects change,
   including object tables, operations, externalIds and record counts. Run
   `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>`
   (omit the directory for repo-wide validation): require **0 errors, 0 warnings**.
   Regenerate marked tables with `python scripts/ai/generate_plan_readme.py <plan_dir>`
   after changes rather than editing generated rows; preserve handwritten narrative.

### `cumulusci.yml` and CCI tasks

1. After task/flow/option edits, run `python scripts/ai/generate_cci_reference.py`
   and commit the regenerated references.
2. After inserting or removing flow steps, run `python tests/test_doc_build_steps.py`
   to catch shifted documentation citations.
3. After renaming a task or changing its description, search `README.md` and
   `docs/` for the old name and repair stale references.
4. For Python tasks, follow `.cursor/skills/cci-orchestration/custom-task-authoring.md`;
   use `username` for CLI calls, never `access_token`.

### Documentation consistency

Follow `.cursor/skills/doc-consistency/SKILL.md` and its change-surface map.
Update task names, feature flags, plan READMEs, generated references and skill
indexes in the same change as their source.

### Mirror safety (every tracked file)

This repo is published to a public mirror. Do not cite internal sources by name in any file,
PR body or commit message: core paths, repo or branch names, internal classes, methods and
line numbers, gate names, GUS work items, chat links, internal tools. Keep the claim, tag it
with the bare `[Platform behaviour, traced]`, and describe an internal gate by its effect
(`.cursor/skills/skill-authoring/SKILL.md` → Source tags). The `mirror_safety` gate check
(`scripts/ai/check_mirror_safety.py`) enforces the structural patterns and, where the maintainer has the private denylist, internal repo and tool names; class and method names it cannot
tell from public ones remain your check; PR bodies and commit messages are not scanned.

### Merges and unintended diffs

1. Before merging, run `python scripts/ai/check_branch_scope.py --pr <n>`.
   Rebuild a `FOREIGN` branch from the base; do not revert on top of it.
   A `STACKED` branch must not merge before its parent. Pass `--pr` for both
   signals; see `.cursor/skills/audit-review/SKILL.md` → **Step −1**.
2. Before push, inspect the diff/stat against the PR's base (`origin/main` unless
   the PR targets a `preview/*` or `release/*` branch). Watch `orgs/`, `datasets/`, `unpackaged/post_ux/` and scratch
   data for unrelated changes inherited from another branch.
3. Changes under `unpackaged/post_ux/` must come from `assemble_and_deploy_ux`
   or the UX drift flows, never manual XML edits; see
   `.cursor/skills/repo-integration/ux-assembly-retrieve.md`.

---

## PR Review Focus Areas

1. **SFDMU v5 compliance** — externalId format, operation + deleteOldData
2. **Idempotency** — can the plan run twice without duplicates?
3. **Apex bulk safety** — no SOQL in loops, no single-record DML in loops
4. **cumulusci.yml** — task group, description accuracy, feature flag conditions
5. **CSV headers** — `$$` columns match externalId fields exactly
6. **UX templates** — edits in `templates/`, never `unpackaged/post_ux/`
7. **Profile/object rules** — force-app profiles stay classAccesses-only
8. **PRM Network email** — repo uses placeholder only; the deploy task substitutes in the package
9. **Edition flags** — `pde`, `trial` change PSL/PS assignments and feature
   availability; verify `when:` guards match the target edition. Developer Edition
   detection is now automatic via `org_config.org_type`

---

## Responding to Automated PR Reviews

Read [`REVIEW.md`](REVIEW.md) for review standards, severity and push discipline.
**Every agent, every PR: handle every comment to completion and finish every
review round with zero unresolved threads.**

1. Verify each finding against source; classify it **real**, **partial**, or
   **false positive**. Refute false positives with evidence instead of changing
   correct code.
2. For a real finding, fix **every instance of its class** across the change.
3. Batch the whole round, verify locally (the blind pass included), then **push once**; do not push while
   a review is running against the previous head.
4. Reply to each thread with the resolution and **commit SHA**, or an
   evidence-backed refutation. React 👍 to valid findings, then resolve threads
   once addressed. False positives still need replies and resolution.
5. Verify zero unresolved threads across **all pages**, not just the first 100.
   Only then request the next review.

Use `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`) or the `/pr-review <pr>`
command; options, manual REST/GraphQL and pagination are in the
[review procedures](.cursor/skills/audit-review/merge-and-review-procedures.md#responding-to-automated-pr-reviews).
Verification and class sweeps remain the agent's job.

---

## AI Agent Skill Index

Skills are plain-markdown guides, one `SKILL.md` per directory under `.cursor/skills/`, readable by any agent.
**Pick one by task in the router, [`.cursor/skills/README.md`](.cursor/skills/README.md)**
("I need to…" → skill), or by its `description`; read it before using its tools. Every
top-level skill, by area:

<!-- BEGIN GENERATED: skill index (scripts/ai/generate_skill_manifest.py; edit each skill's SKILL.md metadata) -->

- **Knowledge and APIs:** `revenue-cloud-data-model`, `revenue-cloud-docs`, `rlm-business-apis`, `salesforce-contracts`
- **Configuration and pricing:** `constraint-models`, `context-service`, `decision-tables`, `expression-sets`, `pricing-procedures`, `pricing-setup`, `pricing-wiring`, `product-catalog-modeling`, `promotions`
- **Transactions, usage and documents:** `advanced-approvals`, `asset-lifecycle-changes`, `billing-operations`, `billing-setup`, `collections`, `document-generation`, `dro-plans`, `odt-authoring`, `quote-negotiation-rounds`, `ramped-quotes`, `rate-management`, `renewal-asset-creation`, `transaction-line-editor`, `txn-data-harness`, `usage-consumption`
- **Builds, data and environment:** `apex-authoring`, `apex-security-hardening`, `build-harness`, `cci-orchestration` (Python tasks: `cci-orchestration/custom-task-authoring.md`), `headless-org-operations`, `lwc-authoring`, `mcp-integration`, `overlay-pack`, `pde-org-build`, `repo-integration` (UX drift: `repo-integration/ux-assembly-retrieve.md`), `robot-testing`, `schema-validation`, `setup-tiers`, `sfdmu-data-plans`, `toolchain` (containerized: `docker/README.md`), `troubleshooting`
- **Demos and enablement:** `df-workshop-setup`, `implementation-planning`, `qb-demo-script`, `release-enablement`
- **Repository maintenance:** `audit-review`, `doc-consistency`, `skill-authoring`
- **Maintainer integrations:** `pmos-integration`, `todo-tracker`

<!-- END GENERATED: skill index -->

Each skill needs **Quick Rules** and **Validation Checks**, with an **Org read-back** when
it guides writes to an org (and sets `writes_org: "true"` in its `metadata`); new ones
also need **DO NOT**, **Entry Conditions** and **Examples**, and `metadata` front matter
from which `python scripts/ai/generate_skill_manifest.py` writes this list, the router
and the manifest (see `skill-authoring`). Sub-files are listed only in their parent `SKILL.md`.

### Script Reference

Helper scripts are documented, with options and examples, in the skill that owns them.
Read it rather than guessing flags:

| Scripts | Owning skill |
|---------|--------------|
| `scripts/docgen/*` (install its `requirements.txt` first) | `document-generation` |
| `scripts/erd/*` | `schema-validation` |
| `scripts/context_service/*` | `context-service` |
| `scripts/expression_sets/*` | `expression-sets` |
| `tasks/rlm_cml.py`, `scripts/constraint_models/*` | `constraint-models` |
| `scripts/ux/*` | `repo-integration` |
| `scripts/renewal_assets/*` | `renewal-asset-creation` |
| `scripts/decision_tables/*` | `decision-tables` |
| `scripts/mcp/*` | `mcp-integration` |
| `scripts/txn_data_harness/*` | `txn-data-harness` |
| `scripts/recycle_bin/*` | `cci-orchestration` → `custom-task-authoring.md` |
| `scripts/run_as_probe.py` | `apex-security-hardening` |
| `scripts/verify_org_state.py` | `skill-authoring` (Org read-back) |
| `scripts/ai/build_skills_zip.py`, `check_skill_packaging.py` | `skill-authoring` |
| `.cursor/skills/setup-tiers/scripts/*` | `setup-tiers` |
| `scripts/ai/propose_skill_doors.py` | `skill-authoring` (Choosing doors) |
| `.cursor/skills/implementation-planning/scripts/*` | `implementation-planning` |
| `scripts/df_workshop/*` | `df-workshop-setup` |
| `scripts/ai/query_erd.py` | `revenue-cloud-data-model` |
| `scripts/doc_snapshot/*` | `revenue-cloud-docs` |
| `scripts/ai/skill_manifest.py`, `generate_skill_manifest.py` | `pmos-integration` |
| `scripts/ai/check_branch_scope.py` | `audit-review` → **Step −1** |
| `scripts/ai/pr_review.py` | **Responding to Automated PR Reviews**, above |
| `scripts/ai/pr_gate.py`, `generate_cci_reference.py`, `check_plan_readme_consistency.py`, `generate_plan_readme.py`; `scripts/validate_sfdmu_v5_datasets.py` | **Pre-merge checklists**, above |

Two Context Service rules are worth obeying without a second read (rationale in
the skill): **modifying or deleting** an existing node, attribute, or tag on an
*active* version is blocked (`RECORD_UPDATE_FAILED`) — deactivate first, though
pure *inserts* apply in place. And a runtime `contextId` is **request-scoped** —
an opaque handle that does not survive separate CLI calls, so chaining
create → query → persist needs Apex or a single Flow. Persist is **async**:
confirm via `AsyncOperationTracker`, not the returned `referenceId`.

Every agent obeys `.cursor/rules/analysis-artifacts.mdc`; the rule-to-skill table
is in `.cursor/skills/README.md`.

## Documentation Conventions

All `.md` files under `docs/` use **lower-kebab-case** filenames.
Placement:

| Directory | Content |
|-----------|---------|
| `docs/guides/` | How-to guides (constraints setup, docgen, build guides) |
| `docs/references/` | Reference material (CCI tasks, permissions, decision tables) |
| `docs/analysis/` | Technical analysis documents |
| `docs/features/` | Feature design docs (UX assembly, E2E framework, etc.) |
| `docs/api/` | API documentation and interactive viewers |
| `docs/enablement/` | Hands-on exercises: `master/` (living source), `{version}/` (release extracts), `_template/` |
| `docs/erds/` | ERD diagrams (Mermaid source + HTML viewer) |
| `docs/salesforce/{version}/` | Per-release feature indexes and Help portal snapshots |

---
