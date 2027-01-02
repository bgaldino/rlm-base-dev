# Toolkit quick start, CCI tasks, timings and example overlays

Progressive-disclosure sub-file of `skills/expression-sets/SKILL.md`. The full command for each need, the worked command sequence, the CCI task tables, measured run times and the shipped overlay examples.

## <a name="running-the-tools"></a>Running the tools (agents, sandboxes, long procedures)

- **Run times.** Read tools take seconds. `import_expression_set.py`, `set_step_formula.py`
  and `apply_expression_set_overlay.py` take minutes on a large procedure (the overlay
  apply ran past two minutes on a 124-step clone and past 110 seconds on the 121-step
  default [Measured: 2026-11-26, 264, ent-sb0 harness build]). By default they block
  until the version is active again, so run them in the background with a timeout of 600
  seconds or more, then read the output.
- **Submit, then wait (for a foreground limit such as 120 s).** Add `--no-wait` to
  `import_expression_set.py`, `set_step_formula.py` or `apply_expression_set_overlay.py`.
  The run still waits for the deactivation (the write needs it), reactivates any cascaded
  procedure plans, submits the version's reactivation and exits 0 without polling it. It
  prints the exact `activate_expression_set.py ... --wait` command that confirms it. If
  the version already reads active at that point the run just carries on as usual and
  prints no follow-up. `--wait` is read-only: it polls `IsActive` (default `--timeout
  600`), and exits 1 with the state reached if the version is still off at the timeout
  (re-run it to keep waiting; no `--confirm`). While the version is unconfirmed, the
  overlay and import tools skip the step-label restore (they print a relabel command
  that reactivates the version). The overlay still runs its step-graph verification but
  skips its final `IsActive` report, and the formula tool skips its read-back, so
  repeat those after the wait:

  ```bash
  python3 "<skill_dir>/scripts/set_step_formula.py" --target-org <sf_alias> \
    --expression-set <Set> --step <Step> --formula '<expr>' --confirm --no-wait
  # prints: Wait for it with: python3 <path of>/activate_expression_set.py \
  #   --target-org <sf_alias> --expression-set <Set> --version <Set_V1> --wait --timeout 600
  python3 "<skill_dir>/scripts/activate_expression_set.py" --target-org <sf_alias> \
    --expression-set <Set> --version <Set_V1> --wait --timeout 100   # repeat until exit 0
  python3 "<skill_dir>/scripts/set_step_formula.py" --target-org <sf_alias> \
    --expression-set <Set> --step <Step> --show                      # read the formula back
  ```
- **Check the end state.** `apply_expression_set_overlay.py` reads the version back after
  `--confirm`, prints `Final ExpressionSetVersion ... IsActive=<bool>` and exits 1 when
  activation was requested and the version is off (`finalIsActive` in `--json`) [Repo:
  `skills/expression-sets/scripts/apply_expression_set_overlay.py`]. A structural rejection
  mid-PATCH leaves the version inactive; the tools advise a re-import before you reactivate
  it. A list group needs one list filter as its first step and a step after it, numbered from 1.
  The org rejects a group that is empty ("<group> can not be empty"), has no list filter or a
  step before it ("Select list filter as the first element in list group"), has only the filter
  ("A <step> can't be the last or the only step element in a <group>"), has a second one ("can
  not have more than 1 List Filter step inside it") or skips a number ("The number 2 is missing
  from the sequence") [Measured: 2026-12-26 and 2026-12-27, 264, scratch]. The overlay pre-check
  refuses all of them before any write, for a group the overlay adds and for one it changes.
  `validate_expression_set`, which does not read the target, only warns about an added group; so does
  `export_expression_set_overlay.py` for a group sliced without its steps, and then writes no file
  unless you pass `--allow-warnings`.
  `removeSteps` entries are objects (`{"name": "<step>"}`), not bare strings
  [Repo: `skills/expression-sets/scripts/expression_sets/_schema.py`].
  After any run, confirm with `list_expression_sets.py --versions`.
- **Previews.** Without `--confirm` every lifecycle line carries a `[preview]` prefix; none
  of them ran.
- **Sandboxed `sf`.** The scripts set `SF_DISABLE_LOG_FILE=true` for the `sf` child, so a
  read-only home no longer surfaces as an alias or auth error. The harmless
  `failed to copy trust settings` line goes to stderr; use `2>/dev/null` when you parse
  `sf ... --json` yourself.
- **Tool gaps.** `set_step_formula.py` changes formulas only: there is no tool that edits
  a list-group filter's criteria, so that change is a full re-import (or an overlay
  `updateSteps`). To label a clone, export with
  `export_expression_set.py --for-import --with-labels` (adds a top-level `labels` block read from
  the Tooling metadata), rename it, and import: the importer applies the block through Tooling
  after the create (119 labels on a clone of the default pricing procedure, version left
  active) [Measured: 2026-11-26, 264, ent-sb0 harness build; run time several minutes]. A
  replace layers the block onto the target version's captured labels. `--no-preserve-labels`
  skips it.

## <a name="command-for-each-need"></a>Command for each need

Two independent surfaces cover Expression Set CRUD: the **CCI tasks** (build
work) and the standalone **`skills/expression-sets/scripts/` toolkit** (inspection +
one-off lifecycle, `sf`-CLI transport, no access token). They share the
deactivate → mutate → recover engine (`skills/expression-sets/scripts/expression_sets/_engine.py`) and the
version guards (`_guards.py`), and the build's deploy task uses two more of the toolkit's modules.
Which modules those are, and full toolkit detail: `toolkit-scripts.md`.

| I need to… | Use |
|---|---|
| List every ES in an org by type / active version | `python3 "<skill_dir>/scripts/list_expression_sets.py" --target-org <sf_alias_or_username>` (read-only) |
| Pretty-print one procedure's steps in execution order | `python3 "<skill_dir>/scripts/describe_expression_set.py" --target-org <sf_alias_or_username> --developer-name <name>` (read-only) |
| Export a definition to JSON (snapshot, or `--for-import`) | `python3 "<skill_dir>/scripts/export_expression_set.py" --target-org <sf_alias_or_username> --developer-name <name> --out <path>` (read-only) |
| **Trace** who produces/consumes a variable; classify a step's dependency scopes; find orphans | `python3 "<skill_dir>/scripts/trace_expression_set.py" --target-org <sf_alias_or_username> --developer-name <name> --variable <v> \| --step <s> \| --field <f> \| --orphans` (read-only) |
| **Visualize** a procedure as a Mermaid diagram — data-dependency (nodes shaped & colored by kind: step / version constant / version variable / custom / `__std` field / context tag) or execution-flow (top-down; ListGroups drawn as subgraph boxes containing their children in sequence order); `--labels` titles steps with their readable Tooling label | `python3 "<skill_dir>/scripts/trace_expression_set.py" --target-org <sf_alias_or_username> --developer-name <name> --mermaid deps\|flow [--step <s>] [--labels] [--out <path.mmd>]` (read-only) |
| Diff a procedure org-vs-org or org-vs-JSON | `python3 "<skill_dir>/scripts/diff_expression_set.py" --target-org <sf_alias_or_username> --developer-name <name> --right-org <sf_alias2> \| --right-file <path>` (read-only) |
| Slice step(s) into a validated overlay with scoped deps | `python3 "<skill_dir>/scripts/export_expression_set_overlay.py" --target-org <sf_alias_or_username> --developer-name <name> --step <s> --out <path>` (read-only; writes a local file) |
| Create/replace a whole ES from JSON | `import_expression_set` (CCI, build) **or** `python3 "<skill_dir>/scripts/import_expression_set.py" --target-org <sf_alias_or_username> --input-file <path>` (preview; `--confirm` to write) |
| Apply a declarative overlay | `apply_expression_set_overlay` (CCI, build) **or** `python3 "<skill_dir>/scripts/apply_expression_set_overlay.py" --target-org <sf_alias_or_username> --expression-set <name> --overlay <path>` (preview; `--confirm`) |
| Change one step's formula on one version (the executing one by default), with read-back | `python3 "<skill_dir>/scripts/set_step_formula.py" --target-org <sf_alias_or_username> --expression-set <name> --step <s> \| --parent-step <p> --formula '<text>'` (preview; `--confirm`; `--show` reads only) — see [`multi-version-orgs.md`](multi-version-orgs.md) |
| Set readable step labels (last, after all Connect work) | `python3 "<skill_dir>/scripts/relabel_expression_set.py" --target-org <sf_alias_or_username> --expression-set <name> --auto \| --from-metadata <xml> \| --labels-file <path> \| --set NAME=LABEL` (preview; `--confirm`) |
| Activate / deactivate a version (+ procedure-plan cascade) | `python3 "<skill_dir>/scripts/activate_expression_set.py" --target-org <sf_alias_or_username> --expression-set <name> --activate \| --deactivate` (preview; `--confirm`). `--wait [--timeout <s>]` confirms a `--no-wait` submit from the import, formula and overlay tools |
| Delete a whole ES or one version | `delete_expression_set` (CCI) **or** `python3 "<skill_dir>/scripts/delete_expression_set.py" --target-org <sf_alias_or_username> --expression-set <name> [--version <v>] --confirm` (destructive) |
| Price lines through one procedure with no quote (headless; golden numbers for a clone) | `python3 "<skill_dir>/scripts/run_headless_pricing.py" --target-org <sf_alias_or_username> --procedure <name> --request <file> --pricebook <id>` (read-only; adds the Pricebook, currency, selling model and end-date inputs pricing needs; it looks up the context definition `RLM_SalesTransactionContext` and its quote mapping unless you pass `--context-definition-id` and `--context-mapping-id`; see [`../../pricing-debug/references/runtime-and-observability.md`](../../pricing-debug/references/runtime-and-observability.md)) |
| Pre-flight a JSON file offline (no org) | `python scripts/ai/validate_expression_set.py <path> [--definition\|--overlay]` |

## <a name="quick-start"></a>Quick Start

Export → trace → slice a validated overlay → apply to a **disposable clone** —
using the standalone toolkit (`--target-org` is the *SF CLI* alias, never the CCI
alias):

```bash
ORG=rlm-base__beta

# 1. What's in the org, grouped by Revenue Cloud type.
python3 "<skill_dir>/scripts/list_expression_sets.py" --target-org $ORG

# 2. Export a procedure (import-ready: stripped + HTML-unescaped).
python3 "<skill_dir>/scripts/export_expression_set.py" --target-org $ORG \
    --developer-name RLM_DefaultPricingProcedure --for-import --out /tmp/pp.json

# 3. Trace a variable: who produces it, who consumes it (safe-removal view).
python3 "<skill_dir>/scripts/trace_expression_set.py" --target-org $ORG \
    --developer-name RLM_DefaultPricingProcedure --variable NetUnitPrice

# 3b. Or draw it — a kind-shaped Mermaid dependency graph (or --mermaid flow).
#     --labels titles step nodes with their readable Tooling label (Connect has none).
python3 "<skill_dir>/scripts/trace_expression_set.py" --target-org $ORG \
    --developer-name RLM_DefaultPricingProcedure --mermaid deps --labels --out /tmp/pp.deps.mmd

# 4. Slice a step into a validated overlay (three scopes pre-classified).
python3 "<skill_dir>/scripts/export_expression_set_overlay.py" --target-org $ORG \
    --developer-name RLM_DefaultPricingProcedure --step "Apply Discount" \
    --out /tmp/apply_discount.overlay.json

# 5. Preview applying it to a clone (no --confirm = no write), then apply.
python3 "<skill_dir>/scripts/apply_expression_set_overlay.py" --target-org $ORG \
    --expression-set RLM_MyClone --overlay /tmp/apply_discount.overlay.json

# 6. Apply for real. Wait for "Successfully applied overlay" message — label
#    restoration runs a second cycle, taking 30-60s for large procedures.
python3 "<skill_dir>/scripts/apply_expression_set_overlay.py" --target-org $ORG \
    --expression-set RLM_MyClone --overlay /tmp/apply_discount.overlay.json --confirm

# 7. Verify labels were preserved
python3 "<skill_dir>/scripts/describe_expression_set.py" --target-org $ORG \
    --developer-name RLM_MyClone --labels
```

## The CCI tasks

`tasks/rlm_expression_set_connect.py` wraps
`/connect/business-rules/expression-set` and handles the activation lifecycle,
HTML-entity normalization, version-id rules, and the procedure-plan cascade.

| Task | Verb | Use |
|---|---|---|
| `export_expression_set` | GET | Export a definition to JSON (`-o expression_set_api_name <DevName> -o output_file <path>`). |
| `import_expression_set` | POST create / PATCH replace | Create a new ES or replace an existing one whole (`-o input_file <path>`). Auto-detects create vs replace from whether the ES already exists. |
| `apply_expression_set_overlay` | declarative PATCH | Add/remove/update/reorder steps & variables without rewriting the whole definition (`-o overlay_file <path>`). |
| `delete_expression_set` | DELETE | Destructive; requires `-o confirm true`. Whole ES, or one version via `-o version_api_name`. |
| `validate_expression_set` | — (org-less) | Pre-flight a JSON file offline: `-o file <path> -o kind definition\|overlay`. CLI form: `python scripts/ai/validate_expression_set.py <file> [--definition\|--overlay]`. |

Common options on the mutation tasks: `dry_run` (log without mutating),
`skip_validation` (bypass the pre-flight — avoid), `normalize_html_entities`
(default true — leave on), `activate_after_import`/`activate_after_apply`,
`cascade_deactivate_procedure_plan`, `max_wait_seconds`/`poll_interval_seconds`.

### Other CCI tasks that write to expression sets

Except for the operations of `manage_expression_sets` that only read, these write as soon as they run.
`apply_approval_flags_overlay` and `import_cml` take `dry_run`, and the deploy tasks take CumulusCI's
`check_only`, which validates without saving. The others have no preview.

| Task | What it writes |
|---|---|
| `manage_expression_sets` | Lists by default (`operation: list`; `query` and `list_versions` also only read). With `-o operation activate_version`, `deactivate_version`, `activate_versions` or `deactivate_versions` it changes versions. The two bulk operations take every version in `metadata_path` when `version_full_names` is not set. A version the org lacks fails `activate_versions`, after the others were tried, unless it was discovered in a file `.forceignore` lists; `deactivate_versions` skips it. |
| `activate_expression_sets`, `deactivate_expression_sets` | Activate or deactivate the versions in `force-app/main/default/expressionSetDefinition`. |
| `activate_prm_expression_sets`, `deactivate_prm_expression_sets` | The same for `unpackaged/post_prm_pricing/expressionSetDefinition`. |
| `activate_procedure_plan_expression_sets` | Activates `RLM_Price_Distribution_Procedure_V1`. |
| `deploy_expression_sets` | Deploys the definitions in `force-app/main/default/expressionSetDefinition`. |
| `activate_and_deploy_expression_sets` | Deploys the same definitions with `Draft` changed to `Active`, adds the approval steps to `RLM_DefaultPricingProcedure` when the `approvals` flag is on, then reads the versions back. |
| `deploy_post_prm_pricing_expression_sets` | Deploys the PRM pricing definitions. |
| `deploy_post_procedureplans`, `deploy_full` | Deploy a whole folder that includes expression set definitions. |
| `reconfigure_pricing_discovery` | Sets the context definition, rank and start date of `Salesforce_Default_Pricing_Discovery_Procedure`, deactivating an active version and reactivating it after. Where that set does not exist, activates `RLM_DefaultPricingDiscoveryProcedure` instead. |
| `apply_approval_flags_overlay` | `apply_expression_set_overlay` with the approval-flags overlay, on `RLM_DefaultPricingProcedure`. For an org that is already built. |
| `import_cml` | Creates or updates the expression set of a constraint model, with its context definition link, constraints and model text, from `data_dir`. See [`expression-set-types.md`](expression-set-types.md) and the `constraint-models` skill. |

## Performance Expectations

For reference, a 93-step pricing procedure (live-tested 2026-07-08):
- **Read operations** (list, describe, export, trace, Mermaid): 3-5 seconds
- **Import (CREATE):** ~45 seconds
- **Overlay application (with label preservation):** ~60 seconds
- **Overlay application (--no-preserve-labels):** ~30 seconds

The bulk of time is spent in version activation polling and large payload
transmission (129KB+ JSON for 93 steps). Use `--no-preserve-labels` if speed is
critical, then run a manual `relabel_expression_set.py` batch later.

## Examples

Shipped overlays in `datasets/expression_set_overlays/` are generally
applicable examples. Environment-specific examples live under
`docs/references/expression-set-overlay-examples/` so they remain available for
study without looking like safe default overlays. Capture each from a live GET,
HTML-unescape, validate, cross-check, then apply to a **disposable clone** before
any real target.

| Overlay | Shape | Dependency scopes demonstrated |
|---|---|---|
| `map_line_item.json` | flat, single step (`actionType: BreakdownLineMapping`; maps `SalesTransactionItem` → `SalesTransactionItemDetail`, 18 `sectionJsonStringN` field-mappings) | standard context only — no `addVariables`, no `externalDependencies` |
| `discount_distribution.json` | **nested** — 3 `ListGroup` parents (each with an `AdvancedListFilter` + `AssignmentElement` child) feeding a `DiscountDistributionService` element | ships 4 `Constant_DDS_*` constants in `addVariables`; rest standard context (incl. `__std` discount fields) → no `externalDependencies` |
| `docs/references/expression-set-overlay-examples/facility-quantity.overlay.example.json` | **Environment-specific reference** — 2 `ListGroup` blocks, incl. a `FormulaBasedPricing` child computing `SalesTransaction_Hospitals__c - ItemStartQuantity` | **all three scopes**: `HospitalPrice` in `addVariables`; the custom field `SalesTransaction_Hospitals__c` (mapped into `RLM_SalesTransactionContext`) in `externalDependencies`; `ItemProductCode`/`ItemStartQuantity`/etc. standard context |

The facility-quantity example is intentionally not in
`datasets/expression_set_overlays/`: it depends on an org-specific custom field,
context mapping, and procedure-shape anchor. It also shows that a custom field
can be referenced inside a `Formula` string, not just a `Parameter`, so the
dependency scan must tokenize formula text, which the validator does.

### Map Line Item — special case

How to configure the Map Line Item element (`BreakdownLineMapping`), where it sits and its
`sectionJsonStringN` encoding is in
[`../../pricing-procedures/references/elements/map-line-item.md`](../../pricing-procedures/references/elements/map-line-item.md).
For the overlay mechanics here: author the `sectionJsonStringN` values **unescaped**, or
deploy the same shape as an `expressionSetDefinition` `<steps>` block.

## Source files and links

- Connect CRUD tasks: `tasks/rlm_expression_set_connect.py`; pre-flight validator
  `skills/expression-sets/scripts/expression_sets/_schema.py`; tests `tests/test_expression_set_schema.py`.
- External doc link index:
  `docs/salesforce/262/dev-guide/expression-set-business-apis-links.md` (262 capture; not in the
  264 snapshot).
