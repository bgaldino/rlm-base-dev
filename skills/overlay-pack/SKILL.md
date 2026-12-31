---
name: overlay-pack
description: >-
  Define and run an overlay pack: a private folder outside the public tree that
  holds one build's data plans, constraint models, procedure overlays and metadata,
  loaded onto a Foundations base build by a manifest (pack.yml) and a loader. Covers
  the manifest format and its step kinds (run, deploy, assign, check, fresh), how a
  loader stages the pack and runs Foundations' CCI tasks and sf deploys with explicit
  paths, the post-deploy component check, resume, dry run, rerun and idempotency
  checks, gate reruns, and what to do when a step fails. The repo ships no loader
  code; this documents the format and the behaviour a loader must have. Use when
  writing or extending a pack's manifest or loader, loading a pack onto a new org,
  or deciding why a pack step failed. Planning when a build repeats:
  implementation-planning. Data plans: sfdmu-data-plans. Aliases and flows:
  cci-orchestration.
metadata:
  area: builds
  title: "Overlay Pack"
  router: "Write or run an overlay pack (`pack.yml` manifest, loader, post-deploy component check) that loads a private build onto a base build"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "build-support"
---

# Overlay Pack — Manifest Format and Loader Behaviour

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

An overlay pack is how a finished customer build is loaded again onto a new org: a private folder that holds the
build's data plans, constraint models (CML), procedure overlays, context plans and metadata. A manifest, `pack.yml`,
lists the steps in build order. A loader runs each step onto an org that already has a Foundations base build.

**The repo ships no pack format and no loader code.** This skill documents the format and the behaviour a loader must
have, as one private build wrote and proved them [Measured: 2026-11-17, 264, harness scratch org]. Each build writes its
own loader against this contract.
[implementation-planning](../implementation-planning/SKILL.md) step 7 decides whether a
build repeats as a pack, a feature flag or a single task.

## Quick Rules

1. **The pack lives outside the public tree.** It is private customer content. Nothing
   from it is copied into this repo; promoting it to a public feature flag is a separate
   path (`implementation-planning` step 7, `repo-integration`).
2. **Load onto a base build.** Build the org with Foundations first (`build-harness`),
   then load the pack. Name the base scenario and release in the manifest.
3. **Run every step from a staged copy, never from the pack.** The copy has no `.git`,
   no SFDMU output and no source workbook, so a load never writes into the pack and no
   deploy reads from an ignored path.
4. **Use Foundations' own tasks with explicit paths.** `cci task run <task> --org <cci
   alias>` with pack paths as options, run from a Foundations checkout; `sf` commands
   take `--target-org <sf alias>`. Never put an access token on a command line.
5. **A deploy passes only when every component landed.** Each `package.xml` member must
   be in the deploy's `componentSuccesses` and on the org afterwards. Refuse wildcards
   and empty manifests.
6. **Stop at the first failing step and resume from it.** Log each step, record its
   exit, and print the step id to pass to `--from`.
7. **A second load changes nothing.** Prove it with a count of records each data plan
   owns, modified since the second load started, and with each script's own report of
   what it changed. Explain every nonzero count.
8. **A person's step is a `check`, not a comment.** Setup-only work the loader can't do
   is a step that queries for its result and stops with instructions when it's missing.

## DO NOT

- **DO NOT** commit pack content, customer names, prices, record IDs or org aliases to
  this repo, including in skills, examples or test fixtures.
- **DO NOT** deploy or load from the pack folder itself. A deploy from a path the
  project ignored (under a dot-folder) reported success with an empty package
  [Measured: 264, prior build, date not recorded]; SFDMU writes its reports and target files beside the plan.
- **DO NOT** use `operation: Insert` with `deleteOldData: true` in a pack's data plans.
  Plans use Upsert so a rerun matches instead of duplicating or deleting
  (`sfdmu-data-plans`; `AGENTS.md` → SFDMU v5 rules).
- **DO NOT** pass a CCI alias to `sf`, an sf alias to `cci`, or an access token to
  either (`cci-orchestration` → Org Identity: CCI vs SF CLI).
- **DO NOT** run the loader's CCI steps from a git worktree of Foundations. A worktree runs
  the enclosing checkout's code or none (`build-harness` → Where to run a build).
- **DO NOT** list `*` in a deployed `package.xml`. The check can't verify a wildcard.
- **DO NOT** edit `unpackaged/post_ux/` to carry a pack's page changes. Patch the org's
  page from a pack step that retrieves, patches, deploys and re-retrieves it.
- **DO NOT** stage per-org runtime state (result files, replay state) as pack content.
  A restaged pack that carried another org's state sent that org's account to the new
  org and failed with `INSUFFICIENT_ACCESS_ON_CROSS_REFERENCE_ENTITY` [Measured:
  2026-11-18, 264].

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Write or extend a pack's `pack.yml` or loader | Yes | Start from **Manifest** and **Loader behaviour**. |
| Load a pack onto a new or replacement org | Yes | Base build first, then **Running a load**. |
| A pack step failed, or a deploy "succeeded" with missing components | Yes | **When a step fails**. |
| Decide whether a build repeats as a pack or a feature flag | No | `implementation-planning` step 7. |
| Write or fix a data plan the pack loads | No | `sfdmu-data-plans`. |
| Build the base org | No | `build-harness`, `cci-orchestration`. |
| Add public content behind a feature flag | No | `repo-integration`, `cci-orchestration`. |

## Manifest (`pack.yml`)

`pack.yml` names the pack, the `base` build it expects, what the staged copy leaves out or copies again (`stage`), and
`layers`, the ordered list of `{id, phase, steps}`. Each step has an `id` unique across the manifest, a `kind`, and an
optional `note`. Placeholders: `{cci}` (the cci executable), `{py}` (CCI's Python), `{org}` (CCI
alias), `{sf}` (sf alias), `{foundations}` (the Foundations checkout), `{pack}` (the staged pack), `{meta}` (the staged
metadata copies).

| Kind | Fields | Passes when | On failure |
|------|--------|-------------|------------|
| `run` | `cmd` (argument list, no shell); `cwd`: `foundations` (default) or `pack`; `env` map | the command exits 0 | stops the load with the command's exit |
| `deploy` | `dir` (a Metadata API folder with `package.xml`); `wait` (minutes, default 30); `tests` (list: runs `RunSpecifiedTests`) | the deploy succeeded, and every `package.xml` member is in `componentSuccesses` and on the org | exit 1 with the component failures, or exit 4 naming each member not deployed or not on the org |
| `assign` | `permset` | the permission set is assigned; "already assigned" counts | stops the load |
| `check` | `soql` + `expect_rows`, optionally `soql2` + `expect_rows2`; `instructions` | each query returns the expected row count | prints the misses and `instructions`, exit 3 |
| `fresh` | none | no decision table is Stale in `check_decision_table_freshness` ("Not comparable" passes) | still Stale after 5 minutes: runs the `refresh_all_decision_tables` flow once; exit 1 after 15 |

Read [`manifest-format.md`](references/manifest-format.md) before laying out a pack or writing its `pack.yml`; it has an
illustrative manifest to copy.

## Loader behaviour

A loader **stages** the pack into a per-org work folder outside both repos, with a `foundations` link to a Foundations
checkout (a regular clone, not a worktree). It **runs** the steps in order, `run` commands from that checkout unless
`cwd: pack`. It **records** each step's log and exit, and on a nonzero exit prints the log's tail
and `resume with --from <id>`, then exits with the step's code. A load from the first step restages; a resume reuses the
stage. Read [`loader-behaviour.md`](references/loader-behaviour.md) before writing or changing a loader or gate runner.

| Option | Does |
|--------|------|
| `--org <cci alias>` | Target org; the sf alias is derived from it. |
| `--from <id>`, `--to <id>`, `--only <layer,...>` | Run a slice of the steps, or only these layers in it; an unknown step id is refused. |
| `--dry-run` | Print each resolved step and run nothing. |
| `--restage` | Restage before a `--from` resume, to pick up pack edits. |
| `verify` | The on-org half of the deploy check for every `deploy` step, without deploying. Exits 1 on a missing member. |
| `changed --since <ISO time>` | The idempotency count (see **Rerun and idempotency**). |

## Post-deploy component check

A deploy can report success without deploying what you meant (an ignored path, an empty `package.xml`). So a
`deploy` step:

1. Refuses a `*` member, and a `package.xml` with no members, before deploying.
2. Runs `sf project deploy start --metadata-dir <dir> --target-org <sf alias> --wait <wait> --json` (not CCI's `deploy`
   task: the step reads the JSON result) and fails if the command or the deploy status is not Succeeded.
3. Compares every member with the result's `componentSuccesses`, then with the org: `sf org list metadata`, or
   `sf project retrieve start` by name for a type the listing returns nothing for (`StandardValueSet`).
4. Names each `NOT DEPLOYED` and `NOT ON ORG` member, and exits 4 if any.

Name the target org on every `sf` call: without it the CLI falls back to its default org. Read
[`component-check.md`](references/component-check.md) before writing or changing this check, or when a type can't be
listed.

## Rerun and idempotency

Every step must be safe to run twice:

- **Data plans:** Upsert on stable externalIds; status objects take `skipExistingRecords: true`, or the second load
  sends `Status = Draft` to Active records and is refused (`sfdmu-data-plans`).
- **Catalog:** run `check_classification_attrs.py` of `product-catalog-loading` after the PCM load and follow `product-catalog-loading` → `plan-loading.md` step 5
  for any second pass; extract only after the check exits 0.
- **Procedure overlays:** skip the save when no step is new or changed.
- **CML:** `import_cml` re-creates the model's constraint records on every load: count that as designed. A changed model
  reaches the solver only when its version is deactivated, then activated, after the import, through
  `manage_expression_sets` (`constraint-models` Quick Rule 3).
- **Scripts that create records:** create what is missing and correct what differs on existing records.

To prove a rerun, note the time, load again, then run `changed --since <time>`, which counts the records of the
manifest's SFDMU plans with `SystemModstamp` at or after it. Expect 0, and write down the reason for each nonzero count.
Every other step that writes records must report what it changed in its own log: on a rerun, nothing, or only a designed
rewrite such as the CML import's.

Read [`rerun-and-idempotency.md`](references/rerun-and-idempotency.md) when a second load changes something, or before
writing the `changed` count or a CML cycle step.

## Gates

The load proves the build only when the gates' golden tests pass again on the new org.
A gate runner reruns them in build order, from the stage, never the pack. It starts each per-org runner from
empty state and waits for decision-table refreshes to complete before pricing gates
([the wait rule](../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)). Its
`summary` reads pass and fail per case. More in `loader-behaviour.md`.

## Running a load

Names and paths are the proved build's; use your own. A person can do Setup-only steps, which need only the base build, while the loader runs earlier layers.

```bash
# 1. Base build (from a Foundations checkout, not a worktree)
python scripts/build_harness/harness.py run --scenarios-file <pack>/harness/scenarios.json \
  --scenario <scenario> --run-id <run> --keep-orgs
# 2. Load
<cci python> <pack>/tools/load.py --org <cci_alias> --dry-run
<cci python> <pack>/tools/load.py --org <cci_alias>
# 3. Prove it
<cci python> <pack>/tools/load.py --org <cci_alias> verify
python3 <pack>/tools/gate.py --org <cci_alias>
# 4. Rerun: note the time, load again, then
<cci python> <pack>/tools/load.py --org <cci_alias> changed --since <ISO time>
```

## When a step fails

| Exit or symptom | Do |
|-----------------|----|
| 3 (`check` missed) | Do the printed instructions, then `--from <id>`. |
| `verify` exits 1 | A member isn't on the org: redeploy its step with `--from <id> --to <id>`; if you fixed its folder or `package.xml` in the pack, add `--restage`. |
| 4 (deploy unverified) | Read the `NOT DEPLOYED` / `NOT ON ORG` lines. Fix the folder or `package.xml` in the pack, then `--from <id> --restage`. |
| 1 on a deploy | Read the component failures; fix the metadata or deploy its dependency first. |
| 1 on a `run` step | Read the step's log. For a data plan, follow `sfdmu-data-plans` (never switch to Insert + `deleteOldData`). |
| `fresh` timed out | Run `check_decision_table_freshness` and read which table is Stale and why (`decision-tables`). |
| Place says it can't find a newly loaded product | Wait for the search index after `rebuild_search_index` (`product-catalog-loading`, PCM load fact f). |
| A fix in the pack isn't picked up | The resume reused the stage: add `--restage`. |
| A CCI step runs the wrong code or finds no project | The Foundations path is a worktree; point it at a regular checkout. |

Fix the pack, not the stage: the stage is rebuilt from the pack. Resume from the failed
step rather than from the start, unless a fix changes an earlier step's output.

## Sub-files

- [`manifest-format.md`](references/manifest-format.md): a pack's folders, every key, why `fresh` passes "Not
  comparable", and a whole manifest with every step kind.
- [`loader-behaviour.md`](references/loader-behaviour.md): the work folder, how steps resolve, `state.json`, the gate runner.
- [`component-check.md`](references/component-check.md): full commands, member matching, results on wrong inputs, page patches.
- [`rerun-and-idempotency.md`](references/rerun-and-idempotency.md): what the proved build measured for each kind of step.

## Examples

**Add a metadata folder to a pack.** Put the source under `<area>/metadata/` with an
explicit `package.xml` (no `*`). Add a `deploy` step before the data step that needs it,
with `tests` if it carries Apex. Run `--dry-run`, then `--only <layer>`, then `verify`.

**Add a Setup-only step.** Find a query whose row count shows the step is done. Add a
`check` step with that query, `expect_rows` and the instructions, placed before the
first step that depends on it.

**Replace an expiring org.** Base-build a new org, load the pack from the first step,
run `verify` and the gate runner. The pack does not change; only the work folder and
aliases do.

## Validation Checks

Before calling a pack or loader change done:

- `--dry-run` resolves every step with no unfilled placeholder, and step ids are unique.
- Every `deploy` folder has a `package.xml` with explicit members; `verify` reports 0
  missing on a loaded org.
- A fresh-org load from the first step exits 0, and the gate runner's `summary` shows
  every golden passing.
- `changed --since <T1>` (the time recorded just before the second load) reports 0, or each nonzero count is designed and
  written down.
- No command passes an access token; every `cci` call takes `--org <cci alias>` and
  every `sf` call takes `--target-org <sf alias>`.
- For changes to this skill: `python scripts/ai/analyze_agent_tooling.py check` and
  `python scripts/ai/pr_gate.py --base origin/main`.

### Org read-back

A step's exit 0, a deploy's `Succeeded` and a `summary` of passing gates are not the read-back.
The loader's `verify` and `changed` and the `check` step are reads, and each covers part of
this; the rest is below. Record the load's start time `T0` (UTC) first. For a rerun check,
record a new time `T1` just before the second load; `changed --since` takes `T1`, never `T0`.

- **`deploy` steps.** Wait for: none (the deploy is synchronous). Run `verify`, or for one type
  `sf org list metadata --metadata-type <type> --target-org <sf_alias_or_username> --json`
  (a type it cannot list is retrieved by name, see *Post-deploy component check*). Compare each
  `package.xml` member with the org: every one present, none missing. This proves presence only,
  not content: for a component whose values matter (a page patch, a flow, a custom field), run
  `sf project retrieve start --metadata <type>:<member> --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`
  and diff the retrieved file with the pack's file, or label the values "unverified: human must
  read back".
- **Data plan `run` steps** (`load_sfdmu_data`, `insert_*`). Wait for: none; SFDMU is
  synchronous. Read each plan's rows back as `sfdmu-data-plans` -> **Org read-back** prescribes
  (query by the plan's `externalId` and compare with the CSV: missing, duplicate and wrong values).
  `changed --since <T1>` after a second load counts rewritten rows only; it shows none of the
  three on the first load.
- **`assign` steps.** Wait for: none. `sf data query -q "SELECT PermissionSet.Name, Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = '<permset>' AND Assignee.Username = '<user>'" --target-org <sf_alias_or_username>`
  must return exactly one row. `<user>` is the user the loader assigns (the step names only the
  permission set, so record that user from the loader's log or config; if it is not recorded,
  say "unverified: human must read back").
- **`fresh` and decision-table refreshes.** Wait for the queue to drain, up to the `fresh` step's limit (about 15 minutes) or about 10 minutes for a refresh you started yourself. A `Failed` or `CompletedWithWarnings` `RefreshStatus` (report its `RefreshFailureReason`), a table still Stale, or the limit reached is a failure. Then read as
  `decision-tables` -> **Org read-back** prescribes. The step's own pass means "no table Stale",
  which is not a stored-value comparison.
- **`check` steps.** The step compares a row count only. It cannot show a wrong value or a
  duplicate that keeps the count; compare the fields the golden tests rely on as the owning
  skill's read-back says.
- **Other `run` steps** (build scripts, procedure overlays, CML import, context plans). Each is a
  write with its own read-back in the owning skill (`pricing-wiring`, `constraint-models`,
  `context-service`). A step whose skill gives none stays "unverified: human must read back".
