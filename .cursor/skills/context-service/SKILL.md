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
---

# Context Service — Context Definitions, Mappings & Lifecycle

Use this skill when reading, extending, applying, deploying, or debugging a
Salesforce Revenue Cloud **Context Definition** — the canonical data layer that
pricing, BRE/expression sets, the configurator, DocGen, billing, and DRO bind to
at runtime. A context definition declares **nodes** (an object hierarchy) and
**attributes**, then **maps** those attributes to SObject fields; engines
**hydrate** an instance via SOQL (honoring FLS) and read/write attributes by
**ContextTag**. Tags are the shared vocabulary between a context and the
expression-set steps that consume it. This skill is consumable by any AI agent
(Cursor, Claude Code, Copilot, Codex, Windsurf, Aider).

> **Pinned to Release 264 / API v68.0.** Enums, limits, and API behavior are
> grounded in `tasks/rlm_context_service.py`, `tasks/rlm_extend_stdctx.py`, the
> repo's context plans, `docs/references/context-service-utility.md`, Core UDD,
> the Connect OAS, and Salesforce Help — re-verify edge behavior on the target
> release at merge time. The detailed reference lives in three sub-files:
> **`data-model-and-api.md`** (object model, enums, endpoints, plan format,
> limits, MDAPI), **`authoring-and-lifecycle.md`** (definition types,
> activation, versioning, upgrade/Sync, standard contexts, gotchas), and
> **`runtime-and-persistence.md`** (the runtime instance lifecycle —
> hydrate → query → persist → delete, `contextId` scoping/TTL, the `data`
> payload shape, definition interfaces, and the runtime helper scripts).

## Quick Rules

1. **Route by task.** *Extend* a standard context → `extend_context_*` /
   `extend_standard_context`. *Apply an additive plan* → `apply_context_*` /
   `manage_context_definition`. *Inspect / validate* → the helper scripts in
   `scripts/context_service/` (Deliverable of this skill). See the routing table below.
2. **Extend, don't clone.** An *extended* definition (custom layer on a standard
   base) auto-upgrades via Sync and preserves the base's mandatory mappings; a
   *cloned/custom* definition does not. Only create-new when no standard base
   fits (e.g. `RLM_QuoteDocGenContext`). See `authoring-and-lifecycle.md`.
3. **`IsActive` lives on the version, not the definition.** A definition holds a
   version list; each version holds nodes + mappings; only one version is active
   at a time. `manage_context_definition` and `apply_context_*` update **in place
   by default** (`deactivate_before: false`, verified at
   `rlm_context_service.py:160-162`) — additive attribute/tag/mapping changes do
   not require a deactivate cycle. **Per-endpoint behavior on an active version
   is NOT uniform**: some mutations block with `RECORD_UPDATE_FAILED`, some
   succeed silently, and one (Connect PATCH `context-node-mappings`) is
   **silently destructive** (whole-body-replace wipes sibling
   `ContextAttributeMapping` rows not re-emitted). Before authoring any mutation
   path, read the full per-endpoint allow/block matrix in
   `authoring-and-lifecycle.md` → *Activation & deactivation*.
4. **Deactivation is blocked while an active consumer references the
   definition** (ExpressionSet, ContextRules, PricingActionParameters, decision
   table). Deactivating a definition a pricing procedure uses **breaks that
   procedure** — unlink consumers first.
5. **Connect API vs SObject REST split.** Connect covers
   definitions/nodes/attributes/tags and **basic SOBJECT/CONTEXT mappings**.
   **Relationship-traversal hydration, `MappedContextDefinition` (CONTEXT-type
   `mappedContextDefinitionName`), and `IsTransient`** require **SObject REST** —
   the Connect PATCH silently ignores or rejects them.
6. **Preflight before mutating.** `apply_context_*` default to
   execute + activate + verify — they are **not** inherently a dry run. Lint the
   plan offline first (`python scripts/context_service/definition/validate_context_plan.py`), then
   `manage_context_definition -o validate_only true` (or `-o dry_run true`), then
   run with `verify` on.
7. **Plans live in `datasets/context_plans/<Name>/manifest.json`** →
   `contexts/<plan>.json`. The 9 active plans (`Approvals`, `Billing`,
   `ConstraintEngineNodeStatus`, `ContractPricing`, `DocGen`, `mfg`, `PartnerAccount`,
   `PrmPricing`, `Promotions`) are known-good; `archive/` is legacy — do not apply it.
8. **Hierarchical DocGen needs an explicit child FK mapping.** A child node
   creates `ParentReference`; map it to the child SObject's lookup to its parent
   (for example, `QuoteLineItem.QuoteId`). For a Context Service DGP, pass the
   root entity ID as plain `DocGenAdditionalInput` — never the runtime Context
   API's `inputData` JSON.
9. **Runtime = a separate lifecycle from design-time.** A Context *Definition*
   (rules 1–8) is design-time schema; a runtime *instance* is hydrated from
   records, queried, and persisted back. A runtime `contextId` is a
   **request-scoped** opaque cache handle (UUID/hex — never prefix-validate it)
   that (at the default REQUEST scope) does **not** survive across separate calls (REQUEST
   contexts are never stored; only SESSION ones are, and Place Sales Transaction takes one back
   as `contextDetails`; see `runtime-and-persistence.md`).
   The runtime helper scripts exist **to debug/validate runtime behavior**, not as
   a production runtime (engines like pricing/DocGen/BRE hydrate their own
   contexts). `context_session.py` sequences create→use→persist→delete from one
   Python process with a `data` payload from `build_hydration_data.py`. Each step is
   still a separate `sf api request`, so it selects SESSION scope when
   `--query`/`--persist`/`--update-attr`/`--write-tag`/`--keep` is given (REQUEST would expire
   between steps); SESSION scope may be gated on some orgs (rule 10). Full lifecycle, scoping, and
   TTL in `runtime-and-persistence.md`.
10. **Apex or one Flow is the portable runtime path; on some orgs SESSION REST also works.**
   Multi-call REST at REQUEST scope can't complete the lifecycle (the `contextId`
   doesn't survive between separate calls), and some orgs gate SESSION and
   `query-record`/`query-tags` (262 measurement; the 264 re-measure is in
   `runtime-and-persistence.md`). Keep hydrate → query → (update) → persist in **one request** via Apex
   `Context.IndustriesContext` or one Flow (GA `IndustriesContext` perm only). See
   `runtime-and-persistence.md` → *Start here* for the copy-paste snippet + the
   gate detail.
11. **Runtime hydration gotcha + tag namespace.** In the `data` payload,
    `businessObjectType` must be the **mapped SObject name** (e.g. `Quote`),
    **not** the context-node name (`SalesTransaction`) — a node-name value
    hydrates **zero** records silently (`isSuccess:true`).
    `build_hydration_data.py` emits the mapped name. Tag names are a **distinct
    namespace** from attribute names (attr `Quantity` → tag `LineItemQuantity`) —
    query by tag name, read off the definition. A pricing run that fails with
    `Invalid tag attribute name key: [<name>]` means a tag the procedure reads
    is not on the definition. Causes, in the order to check: (1) the context
    attribute or tag was never applied in the target org; (2) the feature's
    context plan was not wired into, or not run by, the build flow; (3) the
    plan points at the wrong definition or mapping; (4) an attribute name was
    used where the tag name is required.
12. **Persist is asynchronous → confirm via `AsyncOperationTracker`, not the
    `referenceId`.** The `referenceId` **IS the `AsyncOperationTracker.Id`**, so
    poll `SELECT Id,Status,Response FROM AsyncOperationTracker WHERE Id =
    '<referenceId>'` — a `Completed` row with populated `errorNodes` is still a
    **failure**. `context_session.py --persist` / `persist_context_instance.py`
    poll this automatically and exit non-zero on a confirmed failure. A dirty
    persist through the default `QuoteEntitiesMapping` fails atomically on
    non-updateable fields (a mapping limit, not a gate — affects Apex/Flow/REST
    alike). Full mechanism + `Response` shape in `runtime-and-persistence.md`.

## DO NOT

- **DO NOT** include `primaryDomainObject` / `primaryObject` on a create payload
  — the create endpoint rejects it (`JSON_PARSER_ERROR`). The offline validator
  flags either key as an error.
- **DO NOT** expect a Connect `PATCH /context-mappings` to set
  `mappedContextDefinitionName` (silently ignored) or to accept a
  relationship traversal (rejected). Use **SObject REST** for both. And beware:
  a Connect PATCH re-run **wipes existing hydration** —
  `isDeleteExistingHydrationDetail` defaults **true**.
- **DO NOT** change `TransactionType` (or other inherited) mappings — they are
  inherited from the standard base and the task skips them.
- **DO NOT** edit a **Standard** definition (`__stdctx` suffix). Extend it.
- **DO NOT** name a custom artifact without a **`__c`** suffix on a
  standard/extended base; **DO NOT** reuse a decision table's label/API name as a
  context tag; **DO NOT** use spaces or special characters in a definition
  `name` (alphanumeric only; use a separate DisplayName).
- **DO NOT** assume a metadata deploy can activate/deactivate a definition or set
  the default mapping — those are manual/API steps
  (`ContextDefinition` is a single atomic MDAPI unit, `childXmlNames: []`).
- **DO NOT** run an `Override` upgrade/Sync expecting it to be safe — Override is
  **destructive** (deletes custom artifacts). Prefer `Sync`.
- **DO NOT** deploy the `.contextDefinition` files in
  `docs/references/context-definitions/`. They are reference-only, pre-264 snapshots, and because a
  definition deploys as one atomic unit, a deploy would delete attributes 264 added. Use plans + tasks.
- **DO NOT** assume a runtime `contextId` survives across separate `sf`/CLI
  invocations — it is request-scoped (rule 9). The standalone scripts default to REQUEST;
  `context_session.py` selects SESSION when a later step is requested. If a standalone
  `query`/`persist`/`delete` fails not-found, the REQUEST-scoped instance expired;
  re-create with `--context-scope SESSION` (may be gated on some orgs) / enable the org's
  Instance-Reuse setting, or run the whole lifecycle from Apex/one Flow (rule 10).
  And **DO NOT** confuse `delete_context_instance.py` (evicts a runtime instance
  / clears the runtime schema cache) with `delete_context.py` (deactivates /
  hard-deletes a Context **Definition**) — different scripts, different targets.

## Entry Conditions

| I need to... | Do this |
|--------------|---------|
| Extend a standard context (add a custom layer) | `extend_context_*` task (or `extend_standard_context` with `name`/`baseReference`); see `authoring-and-lifecycle.md` → extend-vs-clone |
| Add a new custom attribute a procedure will read (field, attribute, Quote and Order rows, tag) | `authoring-and-lifecycle.md` → *Procedure: add a new custom attribute* |
| Apply an additive attribute/tag/mapping plan | `apply_context_*` task, or `manage_context_definition -o plan_file <manifest>`; preflight first (Quick Rule 6) |
| Back a DocGen template (`TokenMappingMethodType: ContextService`) | Plan + `apply_context_docgen`; template wiring and token rules in [document-generation](../document-generation/template-lifecycle-and-testing.md#authoring-a-context-service-template) (formatted STRING attributes, FLS, child `ParentReference`) |
| Create a brand-new custom definition | Plan with `"create": true` + `developerName`/`label` (e.g. DocGen); `manage_context_definition` |
| Understand an org's mapping / hydration | `python scripts/context_service/definition/describe_context.py --target-org <sf_alias> --developer-name <name>` |
| Trace how an SObject field links to a tag/attribute (hydration) or back (persistence), or find unmapped attributes | `python scripts/context_service/definition/trace_context.py --target-org <sf_alias> --developer-name <name> --field <field> \| --tag <tag> \| --unmapped` |
| Compare a definition across orgs, or a plan vs an org (drift) | `python scripts/context_service/definition/diff_context.py` (org-vs-org or `--plan-file`) |
| Extract that drift into an applicable patch (plan JSON) | `python scripts/context_service/definition/patch_context.py` → lint → `manage_context_definition` |
| Snapshot a live definition into a repo plan | `python scripts/context_service/definition/export_context.py --target-org <sf_alias> --developer-name <name> --custom-only` |
| List all definitions in an org | `python scripts/context_service/definition/list_contexts.py --target-org <sf_alias>` |
| Validate a plan before applying | `python scripts/context_service/definition/validate_context_plan.py` (offline) |
| Apply a plan **without** CCI (sf-CLI, same plan logic as `manage_context_definition`) | `python scripts/context_service/definition/apply_context_plan.py --target-org <sf_alias> --plan-file <manifest> --dry-run` first; drop `--dry-run` to mutate. Prefer the CCI task for build work |
| Deactivate a definition, or hard-delete a definition / custom artifacts | `python scripts/context_service/definition/delete_context.py --target-org <sf_alias> --developer-name <name>` (deactivate is the default); hard delete needs `--confirm-delete` (+ `--deactivate-first`, deletes are blocked while active). Destructive |
| Make one granular in-place edit to an existing definition (flip `isTransient`, re-point the default mapping, add/remove a tag, bind an attribute to a field) | `python scripts/context_service/definition/mutate_context.py --target-org <sf_alias> --developer-name <name> --set-transient <Node.Attr> <bool> \| --set-default-mapping <name> \| --add-tag <Node.Attr> <tag__c> \| --add-mapping <Node.Attr> <mapping> <sObjectField> \| --remove-tag <tag>` — previews unless `--confirm`; modifies/deletes need `--deactivate-first --reactivate` (the pure inserts `--add-tag` / `--add-mapping` run on an active version). `--add-mapping` is the sibling-safe way to bind one attribute — the only clean way to add a **root**-node binding (whole-body PATCH can't express it) |
| Upgrade after a release (Sync) | `authoring-and-lifecycle.md` → upgrade/Sync (`upgradeMode` Sync/Preview/Override) |
| Build the runtime **hydration payload** (the `data` object) for a definition | `python scripts/context_service/instance/build_hydration_data.py --target-org <sf_alias> --developer-name <name> [--mapping-name NAME] [--node NAME] --out records.json` — read-only skeleton; fill in ids (values optional, id-only hydrates from the org). Add `--from-record <id> [--node NAME]` for a ready-to-run **id-only** payload (parent + children hydrate server-side). `businessObjectType` is the **mapped SObject** name, resolved from the chosen mapping (default mapping unless `--mapping-name`) |
| Run the full **runtime** lifecycle (hydrate → query → persist) end-to-end | `python scripts/context_service/instance/context_session.py --target-org <sf_alias> --developer-name <name> --data-file records.json --query [--persist --target-mapping-name <m>]` — the script sequences the steps, each a separate `sf api request`, and selects SESSION scope when any of `--query`, `--persist`, `--update-attr`, `--write-tag`, `--keep` is given (a reused `--context-id` also works). SESSION is gated by `SessionScopeContext`, shipped with `ContextServicePilot`, on some orgs; where it is gated, use Apex (rule 10). See `runtime-and-persistence.md` |
| Create / query / persist / delete a runtime instance **individually** (reuse-on org or debugging) | `create_context_instance.py` (`--id-only`) → `query_context_instance.py --context-id <id>` → `persist_context_instance.py --context-id <id> --target-mapping-id <11j…>` → `delete_context_instance.py --context-id <id>` |
| Read hydrated attribute values by **tag** at runtime | `python scripts/context_service/instance/query_context_instance.py --target-org <sf_alias> --context-id <id> --tags <TAG …> [--leaner]` |
| Clear a definition's cached **runtime schema** (force re-read after a mapping change) | `python scripts/context_service/instance/delete_context_instance.py --target-org <sf_alias> --clear-schema-cache --developer-name <name>` |
| List context **definition interfaces** in an org | `python scripts/context_service/definition/list_context_interfaces.py --target-org <sf_alias> [--interface <name>]` |
| Understand the runtime lifecycle, `contextId` scoping/TTL, `data` payload shape, dry-run contract | `runtime-and-persistence.md` |
| Understand the object model, enums, endpoints, plan format, limits | `data-model-and-api.md` |
| Debug a Connect API error (JSON_PARSER, hydration wipe, blocked deactivate) | DO NOT list above + `authoring-and-lifecycle.md` → gotchas table |
| Author a pricing procedure / expression set that reads a context | `.cursor/skills/expression-sets/SKILL.md`, `.cursor/skills/pricing-wiring/SKILL.md` |

## Task + script routing

CCI tasks (see `.cursor/skills/cci-orchestration/tasks-reference.md` for the
generated list; all in group *Revenue Lifecycle Management*):

| Task | Class | Purpose |
|------|-------|---------|
| `extend_context_*` (sales_transaction, product_discovery, cart, billing, asset, fulfillment_asset, collection_plan_segment, rate_management, rating_discovery, contracts, contracts_extraction) | `rlm_extend_stdctx.ExtendStandardContext` | Extend the named standard context; `activate: true` by default |
| `extend_standard_context` | `rlm_extend_stdctx.ExtendStandardContext` | Generic extend: `name`, `baseReference`, `defaultMapping`, `startDate`, `contextTtl`, optional `plan_file` |
| `apply_context_approvals` / `_constraint_engine_node_status` / `_prm_pricing` / `_billing_order` / `_docgen` | `rlm_context_service.ManageContextDefinition` | Apply the named additive plan; `deactivate_before: false`, `activate: true` |
| `manage_context_definition` | `rlm_context_service.ManageContextDefinition` | Generic apply: `plan_file` (required), `developer_name`/`context_definition_id`, `activate`, `dry_run`, `deactivate_before`, `validate_only`, `verify` |

Helper scripts (`scripts/context_service/`, split into `definition/` design-time and
`instance/` runtime subpackages — the first block below is offline/read-only, the
second **mutates/destroys** (live-proven, for one-off exploration & updates), and
the third is the **runtime instance** lifecycle (verify-live, gate caveats); see
the directory `README.md` and `runtime-and-persistence.md`):

| Script | Org? | Purpose |
|--------|------|---------|
| `validate_context_plan.py` | No (offline) | Lint plan JSON: enums, required keys, limits, `__c` rule, `primaryDomainObject`, Quote/Order lens parity for custom attributes |
| `list_contexts.py` | Read-only | One row per definition: name, active version, isActive, isUpgradeAvailable |
| `describe_context.py` | Read-only | Pretty-print one definition: version → nodes → attrs → mappings → hydration |
| `trace_context.py` | Read-only | Trace field↔tag↔attribute both directions (hydration/persistence, gated by intents + fieldType); `--field`/`--tag`/`--attribute`/`--unmapped` |
| `diff_context.py` | Read-only | Diff a definition org-vs-org or plan-vs-org (drift): added / removed / changed |
| `patch_context.py` | Read-only | Extract a diff into an applicable **plan-JSON patch** (adds & updates; never mutates the org) |
| `export_context.py` | Read-only | Serialize a live definition back into repo **plan JSON** (`--custom-only` for the authoring layer) |
| `apply_context_plan.py` | **Mutates** | Same plan logic as `manage_context_definition` on the sf CLI — apply an additive plan / create a definition without CCI. `--dry-run` previews. **Prefer the CCI task for build work**; never wire this into a flow |
| `delete_context.py` | **Destructive** | Deactivate (default) or hard-delete a definition / custom artifacts. Hard delete is opt-in (`--confirm-delete`); three pre-flight guards (inheritance / active-state / dependents) refuse a bad delete. Orchestration in `_delete.py`. No production delete task exists |
| `mutate_context.py` | **Mutates** | One granular in-place edit to an existing definition: `--set-transient` / `--set-default-mapping` / `--add-tag` / `--add-mapping` / `--remove-tag`. Previews unless `--confirm`; op-specific inheritance + active-state guards (the pure inserts `--add-tag` / `--add-mapping` run on an active version). `--add-mapping` binds one attribute→field via SObject-REST POST (sibling-safe; the only clean root-node binding). Orchestration in `_mutate.py`. Prefer a plan via `manage_context_definition` for build work |

Runtime instance scripts (`scripts/context_service/instance/` — verify-live, gate
caveats; `context_session.py` sequences the lifecycle from one Python process, but
a runtime `contextId` is request-scoped; its steps are separate calls, so it selects SESSION
scope when a later step is requested (the standalone scripts need `--context-scope SESSION` or a reused `--context-id`), and
SESSION scope may be gated on some orgs; where it is gated, use Apex (rule 10).
Shared logic in `_runtime.py` / `_resolve.py` / `_runtime_cli.py`):

| Script | Org? | Purpose |
|--------|------|---------|
| `build_hydration_data.py` | Read-only | Build the nested `data` hydration payload (node-name keys + `businessObjectType` = **mapped SObject** name). Default: fillable **skeleton** (child arrays + typed placeholders); `--mapping-name` picks the mapping, `--node` restricts to a subtree. `--from-record <id> [--node NAME]`: ready-to-run **id-only** payload (parent + children hydrate server-side). Feed to create/session |
| `context_session.py` | **Mutates** | Single-process runtime driver — create (or `--context-id` reuse) → `--update-attr` → `--write-tag` → `--query` → `--persist` → auto-delete (unless `--keep`). Each step is still a separate REST call, so it selects SESSION when a later step is requested (SESSION scope may be gated on some orgs); REQUEST-scoped ids do not survive, and Apex/Flow is the one-request GA path (rule 10). Honors the dry-run contract |
| `create_context_instance.py` | **Mutates** | `POST /connect/contexts` — hydrate an instance from a mapping + records; output modes `default` / `--json` / `--id-only` |
| `query_context_instance.py` | Read-only | `query-record` (flattens the tree with `depth`, decodes stringified compound values) or `--tags … [--leaner]` → `query-tags[-leaner]`. Gated on some orgs (`API_DISABLED_FOR_ORG`, [Measured: date not recorded, 262, org kind not recorded]) |
| `persist_context_instance.py` | **Mutates** | `persist-records` — write attribute values back to a **target** mapping's SObjects; prints `referenceId`, emits the FK caveat |
| `delete_context_instance.py` | **Mutates** | Evict one instance (`--context-id`) XOR `--clear-schema-cache --developer-name <name>` (runtime cache — NOT the definition; that is `delete_context.py`) |
| `list_context_interfaces.py` | Read-only | List context definition interfaces (or `--interface NAME` for one) |

### Helper Script Command Index

```bash
# Read-only design-time (safe anytime)
python scripts/context_service/definition/validate_context_plan.py
python scripts/context_service/definition/list_contexts.py --target-org <sf-alias>
python scripts/context_service/definition/describe_context.py --target-org <sf-alias> --developer-name <name>
python scripts/context_service/definition/trace_context.py --target-org <sf-alias> --developer-name <name> --field <field>
python scripts/context_service/definition/diff_context.py --target-org <sf-alias> --plan-file <manifest>
python scripts/context_service/definition/patch_context.py --plan-file <manifest> --target-org <sf-alias> --out patch.json
python scripts/context_service/definition/export_context.py --target-org <sf-alias> --developer-name <name> --custom-only
python scripts/context_service/definition/list_context_interfaces.py --target-org <sf-alias>

# Design-time mutators — live-proven, for one-off exploration & updates.
# Org builds use: cci task run manage_context_definition
python scripts/context_service/definition/apply_context_plan.py --plan-file <manifest> --target-org <sf-alias> --dry-run
python scripts/context_service/definition/delete_context.py --target-org <sf-alias> --developer-name <name>
python scripts/context_service/definition/mutate_context.py --target-org <sf-alias> --developer-name <name> --add-tag <Node.Attr> <tag__c> --confirm

# Runtime instance lifecycle — verify-live; see runtime-and-persistence.md.
python scripts/context_service/instance/build_hydration_data.py --target-org <sf-alias> --developer-name <name> --out records.json
python scripts/context_service/instance/context_session.py --target-org <sf-alias> --developer-name <name> --data-file records.json --query --persist --target-mapping-name <mapping>
# Also: create_context_instance.py / query_context_instance.py / persist_context_instance.py / delete_context_instance.py
```

## Examples

```bash
# Apply the ConstraintEngineNodeStatus plan to the Sales Transaction context
cci task run apply_context_constraint_engine_node_status --org beta

# Preflight a plan before applying: offline lint, then dry-run, then verify
python scripts/context_service/definition/validate_context_plan.py \
  datasets/context_plans/PrmPricing/manifest.json
cci task run manage_context_definition --org beta \
  -o plan_file datasets/context_plans/PrmPricing/manifest.json \
  -o validate_only true
cci task run manage_context_definition --org beta \
  -o plan_file datasets/context_plans/PrmPricing/manifest.json -o verify true

# Extend a standard context (adds a custom, auto-upgradable layer)
cci task run extend_context_sales_transaction --org beta

# Inspect an org (SF CLI alias — NOT the CCI alias)
python scripts/context_service/definition/list_contexts.py --target-org rlm-base__beta
python scripts/context_service/definition/describe_context.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext

# Runtime round trip (verify-live; SESSION scope may be gated on some orgs — see rule 10):
# build the data payload, then hydrate → query → persist
# id-only payload for a real record — ready to hydrate as-is (parent + children, server-side)
python scripts/context_service/instance/build_hydration_data.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --from-record <quoteId> --node SalesTransaction --out /tmp/records.json
# (or omit --from-record for a fillable skeleton, then fill in each record's id + attribute values)
python scripts/context_service/instance/context_session.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json \
  --query --persist --target-mapping-name QuoteEntitiesMapping

# Dry-run create logs the mutation and skips dependent steps because no contextId is minted
python scripts/context_service/instance/context_session.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json --dry-run
```

## Validation Checks

- **Offline, always:** `python scripts/context_service/definition/validate_context_plan.py` — must
  report 0 errors on the 9 active plans before you apply any of them.
- **Before mutating an org:** `manage_context_definition -o validate_only true`
  (or `-o dry_run true`), then run with `-o verify true`.
- **After applying:** `describe_context.py --target-org <alias>
  --developer-name <name>` to confirm nodes/attrs/mappings/hydration landed as
  intended; `list_contexts.py` to confirm the active version and upgrade state.
- **Behavioral changes** to `tasks/rlm_context_service.py` /
  `tasks/rlm_extend_stdctx.py` must be run against a **live scratch org** — a
  plan applying cleanly on one org's inherited base is the real test, not a
  dry run alone.
- **After editing `cumulusci.yml`** context tasks: regenerate the CCI reference
  (`python scripts/ai/generate_cci_reference.py`) and update any docs that name
  the old task; if a plan's objects/counts change, update its plan README and run
  `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>`.

### Org read-back

The "After applying" check above is the start of this; the rest is the comparison. Use the sf alias
(`<sf_alias_or_username>`), never the CCI alias, with these scripts.

- **Plan apply** (`manage_context_definition`, `apply_context_*`, `extend_context_*`, the scripts under
  `definition/`). Wait for: none; the Connect calls are synchronous. Run
  `python scripts/context_service/definition/diff_context.py --target-org <sf_alias_or_username> --plan-file <manifest.json>`.
  `<manifest.json>` is `datasets/context_plans/<Name>/manifest.json`. The report prints `- <key> (only in plan)`,
  `+ <key> (only in org:<alias>)` and `~ <key>` (present in both, value differs). It must show no `-` rows
  and no unexplained `~` rows for nodes, attributes, mappings, hydration and tags: those are the plan not
  landed or landed with a wrong value. A `+` row is usually inherited from the parent definition;
  one the parent does not have is unexplained, so check it like a `~` row. It does not detect a changed
  CONTEXT-to-CONTEXT source (presence only): confirm those with `describe_context.py`.
- **Activation or version change.** Wait for: none known. A definition has exactly one version record;
  an edit or a deactivate/reactivate bumps its `VersionNumber` in place
  ([authoring-and-lifecycle.md](authoring-and-lifecycle.md) -> **Versioning**). Record `VersionNumber` first (a new definition has none), then run
  `SELECT VersionNumber, IsActive FROM ContextDefinitionVersion WHERE ContextDefinition.DeveloperName = '<definition>'`
  (the query [data-model-and-api.md](data-model-and-api.md) runs; standard `__stdctx` definitions return no rows)
  and expect one row whose `IsActive` is the state you set. After an edit or a full deactivate/reactivate
  cycle, `VersionNumber` must also be higher than the value you recorded; what a lone activation or
  deactivation does to it is not measured, so for those check `IsActive` only.
  `list_contexts.py --target-org <sf_alias_or_username>` prints the same version with its `isActive` flag and
  upgrade availability: expect the upgrade state you intended.
- **Runtime persist** (`context_session.py --persist`, `persist_context_instance.py`). Wait for: the
  persist is asynchronous, so poll `SELECT Id, Status, Response FROM AsyncOperationTracker WHERE Id = '<referenceId>'`
  until `Status` is a terminal value (`Completed`, `CompletedWithFailures` or `Failure`; `Submitted`
  and `InProgress` are not); still not terminal after about 5 minutes is a failure. A `Completed` persist can still carry `errorNodes`, so `Response.errorNodes`
  must be empty and `savedNodes` must list the records you meant. Then re-query the target SObject
  and compare each field with the value you put in the `data` payload; the tracker alone is not the
  read-back ([runtime-and-persistence.md](runtime-and-persistence.md)).

## Related Skills / references

- `.cursor/skills/document-generation/SKILL.md` — DocGen templates consume a
  definition via `TokenMappingMethodType: ContextService`; it owns the `.docx`,
  `DocumentTemplate` wiring and generation. The OmniDataTransform alternative is
  `.cursor/skills/odt-authoring/SKILL.md`.
- `data-model-and-api.md` — object model, canonical enums, Connect + SObject-REST
  endpoints, three mapping types, repo plan-file format, guardrail limits, MDAPI.
- `authoring-and-lifecycle.md` — three definition types, extend-vs-clone,
  activation/deactivation, versioning, upgrade/Sync, standard contexts, gotchas.
- `runtime-and-persistence.md` — the runtime instance lifecycle (hydrate → query →
  persist → delete), `contextId` request-scoping / TTL / reuse setting, the `data`
  payload shape + builder, stringified compound fields, persist FK caveat,
  definition interfaces, the dry-run contract, and the runtime helper scripts.
- `docs/references/context-service-utility.md` — `manage_context_definition`
  option reference.
- `docs/references/context-service-patch-shapes.md` — live-verified accept-shapes
  for the Connect and SObject REST mutation endpoints: the GET-vs-PATCH shape
  gap, per-endpoint required and response-only fields, hydration nesting, the
  active-version behavior matrix, and an error → resolution table. Read before
  authoring any mutation payload.
- `.cursor/skills/expression-sets/SKILL.md` — expression sets that consume a
  context via tags.
- `.cursor/skills/pricing-wiring/SKILL.md` — where context definitions fit in the
  pricing layering model.
- `.cursor/skills/revenue-cloud-data-model/SKILL.md` — the mapped SObjects.
