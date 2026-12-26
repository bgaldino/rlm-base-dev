---
name: expression-sets
description: >-
  Inspect and author Revenue Cloud BRE Expression Sets through Connect or Metadata APIs,
  including step and variable overlays and activation lifecycle. Use for pricing,
  qualification, discovery, rating, or constraint procedures; use pricing-procedures
  for pricing element configuration and pricing-wiring for integration sequencing.
metadata:
  area: configuration
  title: "Expression Sets"
  router: "Author/CRUD Expression Sets (Connect/Metadata API) and build step overlays"
  version: "2.2.0"
  writes_org: "true"
  destructive: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "none"
---

# Expression Sets — Programmatic CRUD & Overlay Authoring

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to read or change a BRE **Expression Set** (a pricing, qualification,
discovery, rating or constraint procedure) through the **Connect API** (runtime CRUD) or
the **Metadata API** (source-controlled authoring), including declarative overlays that add,
remove or update steps and variables. Neighbouring work:
[Entry Conditions](#entry-conditions). Pinned to Release 264 / API v68.0: re-verify enums and
behavior on the target release at merge time.

## Quick Rules

1. **Choose the path by use case.** **Metadata API** (`expressionSetDefinition` XML +
   deploy) for git-tracked changes; **Connect API** (`tasks/rlm_expression_set_connect.py`
   or the toolkit) for runtime CRUD. Step, parameter and variable shapes are identical in both.
2. **HTML-unescape every Connect payload before sending** (`normalize_html_entities`,
   default on). Raw GET output is escaped (`&quot;`/`&#39;`) and the engine rejects the
   entities. The Metadata path needs no equivalent.
3. **Run the pre-flight validator on any payload before a Connect call**
   (`validate_expression_set`, or `python scripts/ai/validate_expression_set.py`).
4. **The step graph is flat.** One `steps[]` array; `parentStep` (a step **name**) encodes
   the hierarchy. Read `sequenceNumber` for execution order: GET returns top-level steps
   **alphabetically by name**, and `sequenceNumber` is **scoped per parent** (children
   restart at 1).
5. **Capture `addSteps` overlays from a live GET**, never hand-author them. Top-level and
   child steps are sliced differently (`references/authoring-and-overlays.md`).
6. **Capture a step's dependencies, not just the step.** Each referenced name has one of
   three scopes: version variable → `addVariables`; custom external dependency →
   `externalDependencies`; standard context → nothing.
7. **Mutations run deactivate → modify → reactivate** in a guarded `finally`, procedure-plan
   cascade included; the tools enforce it. They also restore step labels after a Connect
   PATCH (opt out: `--no-preserve-labels` in the toolkit, `-o preserve_labels false` in CCI).
   Give an overlay's new or updated steps a per-step `label` or a top-level `labels` map,
   or they show the spaceless `name`.
8. **Test Connect CRUD on a disposable clone** (POST-create a renamed copy), never the
   shipped procedure, except for an intentional, approved change.
9. **Step `name` ≠ `label`.** `name` is the spaceless API name (and the `parentStep` key);
   `label` is the UI text. **Connect has no `label` field and resets it to `name` on every
   full-graph PATCH**; labels live only in the Metadata XML `<label>` and the Tooling
   `Metadata`. Use `describe_expression_set.py --labels` / `relabel_expression_set.py`, and
   relabel **last**. See `references/metadata-vs-connect.md` → *Step names vs. labels*.

## <a name="expression-set-types"></a>Expression Set types (Revenue Cloud)

<a name="the-full-enum"></a>Revenue Cloud uses **six** `interfaceSourceType` values.
PricingProcedure, DiscoveryProcedure, RatingProcedure, RatingDiscoveryProcedure and
QualificationProcedure are step graphs (this skill). Constraint is **CML**: use [`constraint-models`](../constraint-models/SKILL.md); the
overlay tooling and activation rules here do not apply to it. Shipped examples, the
11-member enum and two rules that mislead for Constraint sets:
[`expression-set-types.md`](references/expression-set-types.md).

## DO NOT

- **DO NOT** set `normalize_html_entities: false` except to reproduce the parsing failure (Quick Rule 2).
- **DO NOT** keep the version-level `id` on a POST-create payload, and **DO NOT** drop it on
  a PATCH-replace (the tools handle both).
- **DO NOT** drop `contextDefinitions[].id` on a POST-create, or change
  `resourceInitializationType` on an existing set (immutable once set). See
  `references/metadata-vs-connect.md`.
- **DO NOT** experiment on a shipped or production Expression Set (Quick Rule 8).
- **DO NOT** take a `removeSteps` (or any PATCH) that reactivates as proof it is correct:
  validation is **structural, not functional**. Removing a producer can leave its
  consumers or filters orphaned and **silently misbehave**. See
  `references/authoring-and-overlays.md` → *Removing steps*.
- **DO NOT** clone a set by changing only the version `apiName`: the script finds
  create-vs-replace by the **top-level `apiName`**. Change all three: top-level `apiName`,
  top-level `name` and version `apiName`. Otherwise it runs a REPLACE and fails with "You
  can't modify the apiName of an expression set version."
- **DO NOT** ship an `addSteps` overlay without classifying **all three** scopes. The
  validator warns on an undeclared **custom** (`__c`/`__r`) reference: declare it, don't
  suppress the warning. `__std`/standard fields are not `externalDependencies`.
- **DO NOT** append a step to an existing version via a Tooling `Metadata` PATCH:
  use create-with-content or a Metadata API deploy.
- **DO NOT** send a `label` field to Connect, put spaces in a step `name` (`INVALID_INPUT`),
  relabel a version **before** a Connect import or overlay (it resets every `label`: relabel after,
  unless restored), or send a Tooling `Metadata` PATCH to an **active** version (deactivate, PATCH, reactivate).
  See `references/metadata-vs-connect.md` → *Step names vs. labels*.
- **DO NOT** run `delete_expression_set.py`, `import_expression_set.py` or `apply_expression_set_overlay.py`
  with `--confirm`, or the CCI task of the same name, without the user's yes for that org and set: no
  copy of what they delete or overwrite is kept. Export the set and read the preview first.
- **DO NOT** run an overlay apply, import or step-formula edit in a foreground call with a
  short timeout: they block for minutes on a large procedure and stop half way when the
  caller gives up. See `references/toolkit-quick-start-and-examples.md` → *Running the tools*.

## Entry Conditions

| Situation | Use |
|---|---|
| Export, create, replace, overlay or delete a set at runtime; inspect, trace or diff one without changing it | [Script routing](#script-routing) |
| Author a procedure in git, activate a version by deploy; Connect lifecycle, verb-specific field rules, GET gotchas | `references/metadata-vs-connect.md` |
| Copy a known-good element from one org to another; classify dependency scopes; remove a step safely | `references/authoring-and-overlays.md` |
| Configure a **pricing element** (Aggregate Price, Price Revision, discounts, DDS, …), element ordering, pricing operations and troubleshooting | `skills/pricing-procedures/SKILL.md` |
| <a name="compound-ramp-uplift"></a>Compound ramp uplift (`PriceRevision`) | [Prerequisites and math](../pricing-procedures/references/elements/price-revision-compound-uplift.md), [inspect commands](../pricing-procedures/references/elements/price-revision.md), [group-ramp quote](../ramped-quotes/SKILL.md) |
| Where this fits in the **pricing** setup order (recipes, recipe-table mappings, procedure plans, context definitions) | `skills/pricing-wiring/SKILL.md` |
| The **decision table** a `GetOutputsFromDecisionTable` step (`DecisionTable` parameter) consumes: inspect, author, lifecycle, async refresh | `skills/decision-tables/SKILL.md` |
| Object/ID model, schema enums, **every error + resolution** (an opaque Connect failure: **Known errors & conditions**), verification checklist | `docs/references/expression-set-connect-api-reference.md` |
| Writing the Python task class itself | `skills/cci-orchestration/references/custom-task-authoring.md` |

## <a name="script-routing"></a>Task + script routing

Use the toolkit to inspect or for one-off changes, the **CCI tasks** in build work.
Run a script as `python3 "<skill_dir>/scripts/<script>"`; `<skill_dir>` is this file's folder. Scripts marked
**W** write, but preview until you add `--confirm`. The CCI tasks in those rows write at once
(`-o dry_run true` previews); the delete task also needs `-o confirm true`. `--target-org` is the *SF CLI*
alias, never the CCI alias.

| I need to… | Script |
|---|---|
| List every set by type and active version | `list_expression_sets.py` |
| Print a procedure's steps in execution order | `describe_expression_set.py` |
| Export a definition to JSON (snapshot or `--for-import`) | `export_expression_set.py` |
| Trace who produces or consumes a variable, classify a step's scopes, find orphans, draw Mermaid | `trace_expression_set.py` |
| Diff org vs org, or org vs JSON | `diff_expression_set.py` |
| Slice steps into a validated overlay | `export_expression_set_overlay.py` |
| Create or replace a whole set from JSON | **W** `import_expression_set.py`; CCI `import_expression_set` |
| Apply a declarative overlay | **W** `apply_expression_set_overlay.py`; CCI `apply_expression_set_overlay` |
| Change one step's formula on one version | **W** `set_step_formula.py` (`--show` only reads) |
| Set readable step labels | **W** `relabel_expression_set.py` |
| Activate or deactivate a version; confirm a `--no-wait` submit (`--wait`, only reads) | **W** `activate_expression_set.py` |
| Delete a set or one version | **W** `delete_expression_set.py`; CCI `delete_expression_set` |
| Price lines through one procedure with no quote | `run_headless_pricing.py` |
| Pre-flight a JSON file offline | `scripts/ai/validate_expression_set.py` (clone) |

<a name="quick-start"></a>Full command lines, a worked sequence (export to label
check), the CCI task tables, run times, agent sandboxes, example overlays,
source files and doc links:
[`toolkit-quick-start-and-examples.md`](references/toolkit-quick-start-and-examples.md).

## Mutation lifecycle and overlays

Read `references/metadata-vs-connect.md` before any Connect mutation or source-controlled edit.
The Metadata path has no deactivate/reactivate cycle, but can't edit an Active version.

- **After a failed Connect PATCH** (not atomic) the version is **left deactivated** and the
  error raised: re-import a version that may be half-written before reactivating it. The
  cascaded procedure plans are reactivated once the version is confirmed off, because an
  inactive plan silently skips its procedures. They stay off under `activate_after=false`, or
  when the version can't be confirmed off (don't restore a plan over it). The run prints a
  restore command for each other record it left inactive.
- **Overlays** place steps by **anchor** (`afterStep`/`beforeStep`), not numeric sequence. Merge
  several for one procedure locally and import once: a second overlay on a procedure that
  already carried one failed and left the version inactive (measured on 264, cause not
  isolated). Recipe: `references/authoring-and-overlays.md`.

## <a name="multi-version-orgs"></a>Multi-version orgs

A set can hold several active versions; the runtime runs the **highest Rank** among enabled
versions whose date window covers the call. Edit the executing version
(`set_step_formula.py`), give a version a Rank before cycling it, and expect overlays,
whole-set imports and deploy read-backs to refuse the shapes that fail on the platform.
Measured rules, version-list query, zero-downtime cutover and open questions:
[`multi-version-orgs.md`](references/multi-version-orgs.md).

## Validation Checks

Run before any Connect mutation and any PR that touches overlays, the tasks or the validator:

```bash
# Pre-flight a payload offline (definition or overlay)
cci task run validate_expression_set -o file <path> -o kind overlay
python scripts/ai/validate_expression_set.py <path> --overlay   # CLI form

# Validator/schema unit tests (no pytest); expect: all pass
python tests/test_expression_set_schema.py

# Token for manual API checks
yes | sf org auth show-access-token --target-org <sf_alias_or_username>
```

- [ ] Payload HTML-unescaped (or `normalize_html_entities` left on).
- [ ] Validator reports 0 errors; warnings resolved or consciously accepted.
- [ ] `addSteps` account for all three scopes; custom (`__c`/`__r`) refs are in `externalDependencies`.
- [ ] Top-level steps carry `placement`; child steps carry `parentStep` + `sequenceNumber`.
- [ ] POST omits version `id` and keeps `contextDefinitions[].id`; PATCH keeps version `id`.
- [ ] `resourceInitializationType` matches the stored value (or is right at create).
- [ ] Applied and verified on a **disposable clone** first; a removal by a test run,
      not just "it reactivated."
- [ ] After `cumulusci.yml` task/option edits: `python scripts/ai/generate_cci_reference.py`;
      commit the result.

### Org read-back

A Connect mutation (import, overlay, formula change, activate, delete) is not done when the
tool returns. Use the SF CLI alias (`--target-org <sf_alias_or_username>`; a CCI task takes
`--org <cci_alias>`).

- **Import, overlay, formula change.** Wait for: the reactivation. The CCI tasks poll it themselves;
  a CLI run with `--no-wait` submits it (and reactivates the cascaded procedure plans at once) and
  returns, so finish it with
  `activate_expression_set.py --target-org <sf_alias_or_username> --expression-set <name> --version <apiName> --wait`,
  which polls until `IsActive=true` (exit 1 on timeout) and writes nothing. The overlay tools re-read
  the version and compare its step graph with the merged payload (missing, unexpected, duplicate or
  changed steps and sequence numbers fail); do not turn that off (`--no-verify` on the CLI,
  `-o verify False` on the CCI task). `relabel_expression_set.py` re-reads the labels it set (do not pass
  `--no-verify`). `set_step_formula.py` re-reads the stored formula only when it waited; after
  `--no-wait` and the wait command, read it with `--show`. An import (`import_expression_set`, `import_expression_set.py`) does not
  re-read, so diff the org against the file you imported:
  `diff_expression_set.py --developer-name <name> --target-org <sf_alias_or_username> --left-version <apiName> --right-file <imported.json>`
  (`--right-version <apiName>` is required when the file holds more than one version; without it the
  tool exits 1). It exits 0 whether or not they differ, so read the report and expect it to list no
  added, removed, changed or reordered steps and no added, removed or changed variables. The overlay and import checks do not cover step labels; none cover
  activation state or execution results. Then:
  `describe_expression_set.py --target-org <sf_alias_or_username> --developer-name <name> --labels`
  (labels missing or equal to the name are flagged), and
  `sf data query -q "SELECT ApiName, VersionNumber, IsActive, Rank FROM ExpressionSetVersion WHERE ExpressionSetId = '<9QL>'" --target-org <sf_alias_or_username>`:
  the version you edited is `IsActive=true`, and it is the executing (highest Rank) one
  (*Multi-version orgs*). For a formula or variable change, also price through the procedure
  (`run_headless_pricing.py`) and compare with the expected golden number.
- **Deploy or record update of a version** (a Metadata deploy of `expressionSetDefinition`, or an
  `ExpressionSetVersion` sObject update of `IsActive` or `Rank`). Wait for: none. A deploy and a record
  update are synchronous: reads made right after each returned showed the intended `IsActive` and `Rank`
  [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]; only the Connect reactivation above is asynchronous. After a refused deploy, confirm the current version is still active and no new version was added (a failed
  deploy left V1 `IsActive` true in every shape measured, [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]); after a success, confirm the new version
  exists: an Active cutover deploy reads `IsActive` true at the largest unique Rank, an Inactive N+1 deploy
  reads `IsActive` false at its own unique Rank with the current version still active, and a Draft version
  is not active and the set's executing version is unchanged. Then read
  `sf data query -q "SELECT ApiName, VersionNumber, IsActive, Rank FROM ExpressionSetVersion WHERE ExpressionSetId = '<9QL>'" --target-org <sf_alias_or_username>`
  and compare each version's `IsActive` and `Rank` with what you intended: after an Active cutover deploy the old and new
  versions are both active and the new Rank is the largest and unique; if you deactivated a plan version
  for the deploy, also query `ProcedurePlanDefinitionVersion.IsActive` and expect it back at the state you
  recorded before; after a refused deploy the existing
  version is unchanged. For a record update, read the one field you wrote. Procedure and message table:
  [`metadata-vs-connect.md`](references/metadata-vs-connect.md) → *Activating a new version by deploy*.
- **Delete** (`delete_expression_set`). Wait for: none (synchronous). `list_expression_sets.py` must
  no longer show the set, or that version, and no other set vanished
  (`list_expression_sets.py --target-org <sf_alias_or_username> --developer-name <name> --versions`, plus an unfiltered
  run for the other sets).

## Sub-files and related references

- [`authoring-and-overlays.md`](references/authoring-and-overlays.md): building, applying and merging
  overlays, dependency scopes, resetting a field before conditional assignments, step removal, UI builder notes.
- [`metadata-vs-connect.md`](references/metadata-vs-connect.md): the two paths, mutation lifecycle,
  field rules, GET gotchas, activation by deploy, create-with-content, step labels.
- The other three are linked in their sections above.
- [`toolkit-scripts.md`](references/toolkit-scripts.md): read before running a script that writes or changing one:
  options, safety model, known limits, the modules the CCI tasks share.
