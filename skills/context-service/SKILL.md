---
name: context-service
description: >-
  Inspect, author, deploy, and debug Revenue Cloud Context Definitions, mappings, tags,
  and runtime instances. Use when extending or upgrading definitions, validating context
  plans, managing activation, or hydrating, querying, and persisting context data.
metadata:
  area: configuration
  title: "Context Service"
  router: "Read/extend/apply/deploy/upgrade Context Definitions; inspect/validate context plans"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Context Service — Context Definitions, Mappings & Lifecycle

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill for a Revenue Cloud **Context Definition**: the data layer that pricing, BRE/expression sets, the
configurator, DocGen, billing, and DRO bind to at runtime. It declares **nodes** (an object hierarchy) and
**attributes**, then **maps** those attributes to SObject fields; engines **hydrate** an instance via SOQL (honoring
FLS) and read/write attributes by **ContextTag**, the vocabulary a context shares with the expression-set steps.

> **Pinned to Release 264 / API v68.0** — re-verify edge behavior on the target release at merge time.

## Quick Rules

1. **Route by task.** *Extend* a standard context → `extend_context_*`; *apply an additive plan* → `apply_context_*` /
   `manage_context_definition`; *inspect / validate* → the helper scripts.
2. **Extend, don't clone.** An *extended* definition (custom layer on a standard base) auto-upgrades via Sync and
   preserves the base's mandatory mappings; a *cloned/custom* definition does not. Only create-new when no standard base
   fits (e.g. `RLM_QuoteDocGenContext`).
3. **`IsActive` lives on the version, not the definition**; only one version is active at a time.
   `manage_context_definition` and `apply_context_*` update **in place by default** (`deactivate_before: false`):
   additive attribute/tag/mapping changes need no deactivate cycle. **Per-endpoint behavior on an active version is NOT
   uniform**: some mutations block with `RECORD_UPDATE_FAILED` (deactivate first), others succeed. In a Connect PATCH of
   `context-node-mappings`, an attribute mapping sent without `hydrationDetails` **loses its field binding**, with HTTP
   200; omitted ones are kept [Measured: 2026-12-24, 264, scratch]. Read back after it. Before authoring any
   mutation path, read the per-endpoint matrix in `references/authoring-and-lifecycle.md` → *Activation & deactivation*.
4. **Deactivation is blocked while an active consumer references the definition** (ExpressionSet, ContextRules,
   PricingActionParameters, decision table). Deactivating a definition a pricing procedure uses **breaks that
   procedure** — unlink consumers first.
5. **Connect API vs SObject REST split.** Connect covers definitions/nodes/attributes/tags and **basic SOBJECT/CONTEXT
   mappings**. Use **SObject REST** for **`MappedContextDefinition`** (CONTEXT-type `mappedContextDefinitionName`),
   **`IsTransient`** and **relationship-traversal hydration** (one Connect PATCH can re-send an existing two-hop row:
   `references/data-model-and-api.md`).
6. **Preflight before mutating.** `apply_context_*` default to execute + activate + verify, **not** to a dry run. Lint
   the plan offline first (`validate_context_plan.py`), then `manage_context_definition -o validate_only true` (or
   `-o dry_run true`), then run with `verify` on.
7. **Plans live in `datasets/context_plans/<Name>/manifest.json`** → `contexts/<plan>.json`. The 9 active plans ([listed
   here](references/scripts-and-tasks.md#active-plans)) are known-good; `archive/` is legacy — do not apply it.
8. **Hierarchical DocGen needs an explicit child FK mapping.** Map the `ParentReference` a child node creates to the
   child SObject's lookup to its parent (e.g. `QuoteLineItem.QuoteId`). For a Context Service DGP, pass the root entity
   ID as plain `DocGenAdditionalInput` — never the runtime Context API's `inputData` JSON.
9. **Runtime = a separate lifecycle from design-time.** A runtime *instance* of a definition is hydrated from records,
   queried, and persisted back. Its `contextId` is a **request-scoped** opaque cache handle (UUID/hex — never
   prefix-validate it) that, at the default REQUEST scope, does **not** survive across separate calls; only SESSION
   contexts are stored. The runtime helper scripts are **for debugging and validation**, not a production runtime
   (engines hydrate their own contexts). `context_session.py` makes a separate call per step, so it selects SESSION
   scope when a later step or `--keep` is given. Scoping, TTL, and handing a SESSION context to Place Sales Transaction:
   `references/runtime-and-persistence.md`.
10. **Apex or one Flow is the portable runtime path; on some orgs SESSION REST also works.** Multi-call REST at REQUEST
    scope can't complete the lifecycle, and some orgs gate SESSION and `query-record`/`query-tags` (measured on 262).
    Keep hydrate → query → (update) → persist in **one request** via Apex `Context.IndustriesContext` or one Flow (GA
    `IndustriesContext` perm only). Snippet, gate detail and the 264 re-measure: `references/runtime-and-persistence.md`
    → *Start here*.
11. **Runtime hydration gotcha + tag namespace.** In the `data` payload, `businessObjectType` must be the **mapped
    SObject name** (e.g. `Quote`), **not** the context-node name (`SalesTransaction`) — a node-name value hydrates
    **zero** records silently (`isSuccess:true`). `build_hydration_data.py` emits the mapped name. Tag names are a
    **distinct namespace** from attribute names (attr `Quantity` → tag `LineItemQuantity`) — query by tag name, read off
    the definition. A pricing run that fails with `Invalid tag attribute name key: [<name>]` means a tag the procedure
    reads is not on the definition. Check in order: (1) the attribute or tag was never applied in the target org; (2)
    the feature's context plan was not wired into, or not run by, the build flow; (3) the plan points at the wrong
    definition or mapping; (4) an attribute name was used where the tag name is required.
12. **Persist is asynchronous → confirm via `AsyncOperationTracker`, not the `referenceId`.** The `referenceId` **IS the
    `AsyncOperationTracker.Id`**, so poll that row (query in *Org read-back*) — `Completed` with populated `errorNodes`
    is still a **failure**. `context_session.py --persist` / `persist_context_instance.py` poll it automatically and
    exit non-zero on a confirmed failure. A dirty persist through the default `QuoteEntitiesMapping` fails atomically on
    non-updateable fields, on any path (`references/runtime-and-persistence.md` → *Persistence*).

## DO NOT

- **DO NOT** include `primaryDomainObject` / `primaryObject` on a create payload: the endpoint rejects it
  (`JSON_PARSER_ERROR`).
- **DO NOT** expect a Connect `PATCH /context-mappings` to set `mappedContextDefinitionName` (silently ignored): use
  **SObject REST**. And **DO NOT** leave `isDefault` out of that PATCH on the default mapping: it clears the default,
  and activation then fails [Measured: 2026-12-24, 264, scratch]. Read back after it.
- **DO NOT** change `TransactionType` (or other inherited) mappings — the task skips them.
- **DO NOT** edit a **Standard** definition (`__stdctx` suffix). Extend it.
- **DO NOT** name a custom artifact without a **`__c`** suffix on a standard/extended base; **DO NOT** reuse a decision
  table's label/API name as a context tag; **DO NOT** use spaces or special characters in a definition `name`
  (alphanumeric only; use a separate DisplayName).
- **DO NOT** assume a metadata deploy can activate/deactivate a definition or set the default mapping: those are
  manual/API steps.
- **DO NOT** run an `Override` upgrade/Sync expecting it to be safe — Override is **destructive** (deletes custom
  artifacts). Prefer `Sync`.
- **DO NOT** deploy the `.contextDefinition` files in `docs/references/context-definitions/`. They are pre-264,
  reference-only snapshots; a deploy would delete attributes 264 added. Use plans + tasks.
- **DO NOT** assume a runtime `contextId` survives across separate `sf`/CLI invocations (rule 9). On a not-found
  failure, re-create with `--context-scope SESSION` (may be gated on some orgs) / enable the org's Instance-Reuse
  setting, or run the whole lifecycle from Apex/one Flow (rule 10).
- **DO NOT** confuse `delete_context_instance.py` (evicts a runtime instance / clears the runtime schema cache) with
  `delete_context.py` (deactivates / hard-deletes a Context **Definition**).

## Entry Conditions

Script paths are under `scripts/context_service/`. All but `validate_context_plan.py` (offline) need
`--target-org <sf_alias_or_username>`, and most `--developer-name <name>`.

| I need to | Do this |
|---|---|
| Extend a standard context | `extend_context_*` task (or `extend_standard_context` with `name`/`baseReference`); `references/authoring-and-lifecycle.md` → extend-vs-clone |
| Add a custom attribute a procedure will read (field, attribute, Quote and Order rows, tag) | `references/authoring-and-lifecycle.md` → *Procedure: add a new custom attribute* |
| Validate, then apply an additive attribute/tag/mapping plan | `definition/validate_context_plan.py`; `apply_context_*` task, or `manage_context_definition -o plan_file <manifest>`; preflight first (Quick Rule 6) |
| Create a brand-new custom definition | Plan with `"create": true` + `developerName`/`label` (e.g. DocGen); `manage_context_definition` |
| List an org's definitions or **definition interfaces**; understand one definition's mapping / hydration | `definition/list_contexts.py` or `list_context_interfaces.py`; `definition/describe_context.py` |
| Trace a field to its tag/attribute (hydration) or back (persistence), or find unmapped attributes | `definition/trace_context.py --field <field> \| --tag <tag> \| --unmapped` |
| Compare a definition across orgs, or a plan vs an org (drift); turn the drift into a plan-JSON patch | `definition/diff_context.py` (org-vs-org or `--plan-file`); `definition/patch_context.py` → lint → `manage_context_definition` |
| Snapshot a live definition into a repo plan | `definition/export_context.py --custom-only` |
| Apply a plan **without** CCI (same plan logic) | `definition/apply_context_plan.py --plan-file <manifest> --dry-run` first; drop `--dry-run` to mutate |
| Deactivate a definition, or hard-delete it / custom artifacts | `definition/delete_context.py` (deactivate is the default); hard delete needs `--confirm-delete` (+ `--deactivate-first`, the script refuses it while active). Destructive |
| Make one granular in-place edit (flip `isTransient`, re-point the default mapping, add/remove a tag, bind an attribute to a field) | `definition/mutate_context.py`: previews unless `--confirm`; modifies/deletes need `--deactivate-first --reactivate` (the pure inserts `--add-tag` / `--add-mapping` run on an active version). `--add-mapping` is the sibling-safe way to bind one attribute, on a root or a child node |
| Upgrade after a release (Sync) | `references/authoring-and-lifecycle.md` → upgrade/Sync (`upgradeMode` Sync/Preview/Override) |
| Build the runtime **hydration payload** (`data`) | `instance/build_hydration_data.py` (a skeleton to fill in, or with `--from-record <id>` a ready-to-run id-only payload) |
| Run the full **runtime** lifecycle (hydrate → query → persist), or one step of it (reuse-on org or debugging) | `instance/context_session.py` (where SESSION is gated, use Apex: rule 10); one step: `create_` (REQUEST by default), `query_` (`--tags` reads by tag), `persist_` or `delete_context_instance.py` |
| Clear a definition's cached **runtime schema** (force re-read after a mapping change) | `instance/delete_context_instance.py --clear-schema-cache` |
| Debug a Connect API error (JSON_PARSER, lost hydration, blocked deactivate) | DO NOT list above + `references/authoring-and-lifecycle.md` → gotchas table |
| Author a pricing procedure / expression set that reads a context | `skills/expression-sets/SKILL.md`, `skills/pricing-wiring/SKILL.md` (the pricing layering model) |

## Task + script routing

[scripts-and-tasks.md](references/scripts-and-tasks.md): each CCI task (class, options, defaults) and helper script
(reads, mutates or destroys; guards; caveats), with full commands, a longer runtime example and how
to read check output. Read it before running one you do not know. The design-time mutators (`apply_context_plan.py`,
`mutate_context.py`, `delete_context.py`) are for one-off exploration & updates: org builds use
`manage_context_definition`, and never wire `apply_context_plan.py` into a flow.

## Examples

```bash
# Extend a standard context, then apply a plan
cci task run extend_context_sales_transaction --org beta
cci task run apply_context_constraint_engine_node_status --org beta

# Preflight a plan, then apply it
python scripts/context_service/definition/validate_context_plan.py datasets/context_plans/PrmPricing/manifest.json
PLAN=datasets/context_plans/PrmPricing/manifest.json
cci task run manage_context_definition --org beta -o plan_file $PLAN -o validate_only true
cci task run manage_context_definition --org beta -o plan_file $PLAN -o verify true

# Inspect an org (SF CLI alias — NOT the CCI alias)
python scripts/context_service/definition/describe_context.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext

# Runtime round trip (verify-live; SESSION may be gated, rule 10): id-only payload for a real record, then
# hydrate → query → persist. context_session.py --dry-run only logs the create and skips the later steps.
python scripts/context_service/instance/build_hydration_data.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --from-record <quoteId> --node SalesTransaction --out /tmp/records.json
python scripts/context_service/instance/context_session.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json \
  --query --persist --target-mapping-name QuoteEntitiesMapping
```

## Validation Checks

- **Before applying any plan:** `validate_context_plan.py` must report 0 errors on the 9 active plans; then the dry run
  and `-o verify true` of Quick Rule 6.
- **After applying:** `describe_context.py` (nodes/attrs/mappings/hydration landed as intended), `list_contexts.py`
  (active version, upgrade state), then *Org read-back*.
- **Behavioral changes** to `tasks/rlm_context_service.py` / `tasks/rlm_extend_stdctx.py` must be run against a **live
  scratch org**, not a dry run alone: applying cleanly on an inherited base is the test.
- **After editing `cumulusci.yml`** context tasks: run `python scripts/ai/generate_cci_reference.py` and update any docs
  that name the old task; if a plan's objects/counts change, update its README and run
  `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>`.

### Org read-back

Use the sf alias (`<sf_alias_or_username>`), never the CCI alias, with these scripts.

- **Plan apply** (`manage_context_definition`, `apply_context_*`, `extend_context_*`, the scripts under `definition/`).
  Wait for: none; the Connect calls are synchronous. Run
  `python scripts/context_service/definition/diff_context.py --target-org <sf_alias_or_username> --plan-file <manifest.json>`.
  It must show no `-` rows (only in plan) and no unexplained `~` rows (value differs) for nodes, attributes, mappings,
  hydration and tags: those are the plan not landed or landed with a wrong value. A `+` row (only in org) is usually
  inherited from the parent definition; one the parent does not have is unexplained, so check it like a `~` row. It does
  not detect a changed CONTEXT-to-CONTEXT source (presence only): confirm those with `describe_context.py`.
- **Activation or version change.** Wait for: none known. Activating or deactivating bumps the one version record's
  `VersionNumber` in place. Record `VersionNumber` first (a new definition has none), then run
  `SELECT VersionNumber, IsActive FROM ContextDefinitionVersion WHERE ContextDefinition.DeveloperName = '<definition>'`
  (standard `__stdctx` definitions return no rows) and expect one row whose `IsActive` is the state you set and whose
  `VersionNumber` is higher than the value you recorded. An edit alone does not change it: compare the edited values
  [Measured: 2026-12-24, 264, scratch]. `list_contexts.py` also prints upgrade availability: expect the state you
  intended.
- **Runtime persist** (`context_session.py --persist`, `persist_context_instance.py`). Wait for: the persist is
  asynchronous, so poll `SELECT Id, Status, Response FROM AsyncOperationTracker WHERE Id = '<referenceId>'` until
  `Status` is terminal (`Completed`, `CompletedWithFailures` or `Failure`); not terminal after about 5 minutes is a
  failure. Even on `Completed`, `Response.errorNodes` must be empty, and `savedNodes` must list the records you meant.
  Then re-query the target SObject and compare each field with the value you put in the `data` payload; the tracker
  alone is not the read-back.

## Related Skills / references

- `references/data-model-and-api.md` — object model, canonical enums, Connect + SObject-REST endpoints, mapping
  types, repo plan-file format, guardrail limits, MDAPI. Read before writing a plan.
- `references/authoring-and-lifecycle.md` — definition types, extend-vs-clone, activation/deactivation,
  versioning, upgrade/Sync, standard contexts, gotchas.
- `references/runtime-and-persistence.md` — runtime lifecycle (hydrate → query → persist → delete),
  `contextId` request-scoping / TTL / reuse setting, `data` payload shape + builder, stringified compound fields,
  persist FK caveat, definition interfaces, dry-run contract, runtime helper scripts.
- `docs/references/context-service-utility.md` — `manage_context_definition` options.
- `docs/references/context-service-patch-shapes.md` — live-verified accept-shapes for Connect and SObject REST
  mutations: GET-vs-PATCH shape gap, required and response-only fields, hydration nesting,
  active-version matrix, error → resolution table. Read before authoring any mutation payload.
- `skills/revenue-cloud-data-model/SKILL.md` — the mapped SObjects.
