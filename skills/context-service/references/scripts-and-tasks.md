# Context Service — CCI Tasks & Helper Scripts

Read this before running a context task or a helper script whose effect, flags or guards you do not
know, or to choose between two of them. It holds the task table, the active plans, the full command for
each helper-script need in `SKILL.md` → *Entry Conditions*, what each script reads or changes, a command
index, an inspection and a runtime example, and how to read the output the *Org read-back* compares.

## Contents

- [CCI tasks](#cci-tasks)
- [Active plans](#active-plans)
- [Full commands by need](#full-commands-by-need)
- [Helper scripts](#helper-scripts)
- [Helper Script Command Index](#helper-script-command-index)
- [Inspect an org](#inspect-an-org)
- [Runtime round trip, with the skeleton and dry-run variants](#runtime-round-trip-with-the-skeleton-and-dry-run-variants)
- [Reading the check output](#reading-the-check-output)
- [Active-version edits to know](#active-version-edits-to-know)

## CCI tasks

CCI tasks (see `skills/cci-orchestration/references/tasks-reference.md` for the
generated list; all in group *Revenue Lifecycle Management*):

| Task | Class | Purpose |
|------|-------|---------|
| `extend_context_*` (sales_transaction, product_discovery, cart, billing, asset, fulfillment_asset, collection_plan_segment, rate_management, rating_discovery, contracts, contracts_extraction) | `rlm_extend_stdctx.ExtendStandardContext` | Extend the named standard context; `activate: true` by default |
| `extend_standard_context` | `rlm_extend_stdctx.ExtendStandardContext` | Generic extend: `name`, `baseReference`, `defaultMapping`, `startDate`, `contextTtl`, optional `plan_file` |
| `apply_context_approvals` / `_constraint_engine_node_status` / `_prm_pricing` / `_billing_order` / `_docgen` | `rlm_context_service.ManageContextDefinition` | Apply the named additive plan; `deactivate_before: false`, `activate: true` |
| `manage_context_definition` | `rlm_context_service.ManageContextDefinition` | Generic apply: `plan_file` (required), `developer_name`/`context_definition_id`, `activate`, `dry_run`, `deactivate_before`, `validate_only`, `verify` |

`deactivate_before: false` is the default in `rlm_context_service.py:160-162`. The `manage_context_definition`
option reference is `docs/references/context-service-utility.md`.

```bash
# Extend a standard context (adds a custom, auto-upgradable layer)
cci task run extend_context_sales_transaction --org beta
```

## Active plans

The 9 active plans under `datasets/context_plans/` (`Approvals`, `Billing`,
`ConstraintEngineNodeStatus`, `ContractPricing`, `DocGen`, `mfg`, `PartnerAccount`,
`PrmPricing`, `Promotions`) are known-good; `archive/` is legacy — do not apply it.

## Full commands by need

| I need to... | Do this |
|--------------|---------|
| Understand an org's mapping / hydration | `python scripts/context_service/definition/describe_context.py --target-org <sf_alias> --developer-name <name>` |
| Trace how an SObject field links to a tag/attribute (hydration) or back (persistence), or find unmapped attributes | `python scripts/context_service/definition/trace_context.py --target-org <sf_alias> --developer-name <name> --field <field> \| --tag <tag> \| --unmapped` |
| Compare a definition across orgs, or a plan vs an org (drift) | `python scripts/context_service/definition/diff_context.py` (org-vs-org or `--plan-file`) |
| Extract that drift into an applicable patch (plan JSON) | `python scripts/context_service/definition/patch_context.py` → lint → `manage_context_definition` |
| Snapshot a live definition into a repo plan | `python scripts/context_service/definition/export_context.py --target-org <sf_alias> --developer-name <name> --custom-only` |
| List all definitions in an org | `python scripts/context_service/definition/list_contexts.py --target-org <sf_alias>` |
| Validate a plan before applying | `python scripts/context_service/definition/validate_context_plan.py` (offline) |
| Apply a plan **without** CCI (sf-CLI, same plan logic as `manage_context_definition`) | `python scripts/context_service/definition/apply_context_plan.py --target-org <sf_alias> --plan-file <manifest> --dry-run` first; drop `--dry-run` to mutate. Prefer the CCI task for build work |
| Deactivate a definition, or hard-delete a definition / custom artifacts | `python scripts/context_service/definition/delete_context.py --target-org <sf_alias> --developer-name <name> --confirm` (deactivate is the default; without `--confirm` a preview); hard delete needs a delete mode (+ `--deactivate-first`, the script refuses it while active). Destructive |
| Make one granular in-place edit to an existing definition (flip `isTransient`, re-point the default mapping, add/remove a tag, bind an attribute to a field) | `python scripts/context_service/definition/mutate_context.py --target-org <sf_alias> --developer-name <name> --set-transient <Node.Attr> <bool> \| --set-default-mapping <name> \| --add-tag <Node.Attr> <tag__c> \| --add-mapping <Node.Attr> <mapping> <sObjectField> \| --remove-tag <tag>` — previews unless `--confirm`; modifies/deletes need `--deactivate-first --reactivate` (the pure inserts `--add-tag` / `--add-mapping` run on an active version). `--add-mapping` is the sibling-safe way to bind one attribute, on a root or a child node |
| Build the runtime **hydration payload** (the `data` object) for a definition | `python scripts/context_service/instance/build_hydration_data.py --target-org <sf_alias> --developer-name <name> [--mapping-name NAME] [--node NAME] --out records.json` — read-only skeleton; fill in ids (values optional, id-only hydrates from the org). Add `--from-record <id> [--node NAME]` for a ready-to-run **id-only** payload (parent + children hydrate server-side). `businessObjectType` is the **mapped SObject** name, resolved from the chosen mapping (default mapping unless `--mapping-name`) |
| Run the full **runtime** lifecycle (hydrate → query → persist) end-to-end | `python scripts/context_service/instance/context_session.py --target-org <sf_alias> --developer-name <name> --data-file records.json --query [--persist --target-mapping-name <m>]` — the script sequences the steps, each a separate `sf api request`, and selects SESSION scope when any of `--query`, `--persist`, `--update-attr`, `--write-tag`, `--keep` is given (a reused `--context-id` also works). SESSION is gated by `SessionScopeContext`, shipped with `ContextServicePilot`, on some orgs; where it is gated, use Apex (`SKILL.md` rule 10). See `runtime-and-persistence.md` |
| Create / query / persist / delete a runtime instance **individually** (reuse-on org or debugging) | `create_context_instance.py` (`--id-only`) → `query_context_instance.py --context-id <id>` → `persist_context_instance.py --context-id <id> --target-mapping-id <11j…>` → `delete_context_instance.py --context-id <id>` |
| Read hydrated attribute values by **tag** at runtime | `python scripts/context_service/instance/query_context_instance.py --target-org <sf_alias> --context-id <id> --tags <TAG …> [--leaner]` |
| Clear a mapping's cached **runtime schema** after changing it (without `--mapping-names`: the default mapping only) | `python scripts/context_service/instance/delete_context_instance.py --target-org <sf_alias> --clear-schema-cache --developer-name <name> --mapping-names <mapping>` |
| List context **definition interfaces** in an org | `python scripts/context_service/definition/list_context_interfaces.py --target-org <sf_alias> [--interface <name>]` |

## Helper scripts

Helper scripts (`scripts/context_service/`, split into `definition/` design-time and
`instance/` runtime subpackages — the first block below is offline/read-only, the
second **mutates/destroys** (live-proven, for one-off exploration & updates), and
the third is the **runtime instance** lifecycle (verify-live, gate caveats); see
`scripts/context_service/README.md` and `runtime-and-persistence.md`):

| Script | Org? | Purpose |
|--------|------|---------|
| `validate_context_plan.py` | No (offline) | Lint plan JSON: enums, required keys, limits, `__c` rule, `primaryDomainObject` / `primaryObject` (either key is an error), Quote/Order lens parity for custom attributes |
| `link_transformation.py` | Writes (metadata deploy) | Link a deployed DPE to a context definition (`contextDefinitionTfrms`), `--list`, `--dry-run`. A failed retrieve exits 1, also when the sign-in is missing. It has no unlink: that deletes the DPE. Saves the definition to `.metadata-backups/` first and reads the links back. At most 5 links. See [data-processing-engine](../../data-processing-engine/references/context-service-transforms.md) |
| `manage_context_filter.py` | Writes (Connect API) | List, get, create, update and delete saved filters from a JSON `--spec`; reads each write back; `--delete` previews without `--confirm`; `--dry-run`. See [context-filters.md](context-filters.md) |
| `list_contexts.py` | Read-only | One row per definition: name, active version, isActive, isUpgradeAvailable |
| `describe_context.py` | Read-only | Pretty-print one definition: version → nodes → attrs → mappings → hydration |
| `trace_context.py` | Read-only | Trace field↔tag↔attribute both directions (hydration/persistence, gated by intents + fieldType); `--field`/`--tag`/`--attribute`/`--unmapped` |
| `diff_context.py` | Read-only | Diff a definition org-vs-org or plan-vs-org (drift): added / removed / changed |
| `patch_context.py` | Read-only | Extract a diff into an applicable **plan-JSON patch** (adds & updates; never mutates the org) |
| `export_context.py` | Read-only | Serialize a live definition back into repo **plan JSON** (`--custom-only` for the authoring layer) |
| `apply_context_plan.py` | **Mutates** | Same plan logic as `manage_context_definition` on the sf CLI — apply an additive plan / create a definition without CCI. `--dry-run` previews. **Prefer the CCI task for build work**; never wire this into a flow |
| `delete_context.py` | **Destructive** | Deactivate (default) or hard-delete a definition / custom artifacts. Every mode previews without `--confirm`; hard delete needs a delete mode; three pre-flight guards (inheritance / active-state / dependents) refuse a bad delete. Orchestration in `_delete.py`. No production delete task exists |
| `mutate_context.py` | **Mutates** | One granular in-place edit to an existing definition: `--set-transient` / `--set-default-mapping` / `--add-tag` / `--add-mapping` / `--remove-tag`. Previews unless `--confirm`; op-specific inheritance + active-state guards (the pure inserts `--add-tag` / `--add-mapping` run on an active version). `--add-mapping` binds one attribute→field via SObject-REST POST (sibling-safe). Orchestration in `_mutate.py`. Prefer a plan via `manage_context_definition` for build work |

Runtime instance scripts (`scripts/context_service/instance/` — verify-live, gate
caveats; `context_session.py` sequences the lifecycle from one Python process, but
a runtime `contextId` is request-scoped; its steps are separate calls, so it selects SESSION
scope when a later step is requested (the standalone scripts need `--context-scope SESSION` or a reused `--context-id`), and
SESSION scope may be gated on some orgs; where it is gated, use Apex (`SKILL.md` rule 10).
Shared logic in `_runtime.py` / `_resolve.py` / `_runtime_cli.py`):

| Script | Org? | Purpose |
|--------|------|---------|
| `build_hydration_data.py` | Read-only | Build the nested `data` hydration payload (node-name keys + `businessObjectType` = **mapped SObject** name). Default: fillable **skeleton** (child arrays + typed placeholders); `--mapping-name` picks the mapping, `--node` restricts to a subtree. `--from-record <id> [--node NAME]`: ready-to-run **id-only** payload (parent + children hydrate server-side). Feed to create/session |
| `context_session.py` | **Mutates** | Single-process runtime driver — create (or `--context-id` reuse) → `--update-attr` → `--write-tag` → `--query` → `--persist` → auto-delete (unless `--keep`). Each step is still a separate REST call, so it selects SESSION when a later step is requested (SESSION scope may be gated on some orgs); REQUEST-scoped ids do not survive, and Apex/Flow is the one-request GA path (`SKILL.md` rule 10). Honors the dry-run contract |
| `create_context_instance.py` | **Mutates** | `POST /connect/contexts` — hydrate an instance from a mapping + records; output modes `default` / `--json` / `--id-only` |
| `query_context_instance.py` | Read-only | `query-record` (flattens the tree with `depth`, decodes stringified compound values) or `--tags … [--leaner]` → `query-tags[-leaner]`. Gated on some orgs (`API_DISABLED_FOR_ORG`, [Measured: date not recorded, 262, org kind not recorded]) |
| `persist_context_instance.py` | **Mutates** | `persist-records` — write attribute values back to a **target** mapping's SObjects; prints `referenceId`, emits the FK caveat |
| `delete_context_instance.py` | **Mutates** | Evict one instance (`--context-id`) XOR `--clear-schema-cache --developer-name <name>` (runtime cache of the default mapping, or of `--mapping-names` — NOT the definition; that is `delete_context.py`) |
| `list_context_interfaces.py` | Read-only | List context definition interfaces (or `--interface NAME` for one) |

## Helper Script Command Index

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
python scripts/context_service/definition/delete_context.py --target-org <sf-alias> --developer-name <name> --confirm   # deactivate; without --confirm, a preview
python scripts/context_service/definition/mutate_context.py --target-org <sf-alias> --developer-name <name> --add-tag <Node.Attr> <tag__c> --confirm

# Runtime instance lifecycle — verify-live; see runtime-and-persistence.md.
python scripts/context_service/instance/build_hydration_data.py --target-org <sf-alias> --developer-name <name> --out records.json
python scripts/context_service/instance/context_session.py --target-org <sf-alias> --developer-name <name> --data-file records.json --query --persist --target-mapping-name <mapping>
# Also: create_context_instance.py / query_context_instance.py / persist_context_instance.py / delete_context_instance.py
```

## Inspect an org

```bash
# Inspect an org (SF CLI alias — NOT the CCI alias)
python scripts/context_service/definition/describe_context.py --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext
```

## Runtime round trip, with the skeleton and dry-run variants

```bash
# Runtime round trip (verify-live; SESSION scope may be gated on some orgs — see `SKILL.md` rule 10):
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

## Reading the check output

- **`diff_context.py --plan-file`** prints `- <key> (only in plan)`,
  `+ <key> (only in org:<alias>)` and `~ <key>` (present in both, value differs). What each row means
  for a read-back is in `SKILL.md` → *Org read-back*.
- **`list_contexts.py --target-org <sf_alias_or_username>`** prints the same version as the
  `ContextDefinitionVersion` query, with its `isActive` flag and upgrade availability. A definition has
  exactly one version record ([Versioning](authoring-and-lifecycle.md#versioning)).
- **A live run, not a dry run alone:** a plan applying cleanly on one org's inherited base is the real test
  of a change to `tasks/rlm_context_service.py` or `tasks/rlm_extend_stdctx.py`.

## Active-version edits to know

On an **active** context version, adding a plain (non-key) attribute with its mapping applies in place by
metadata deploy. A `<key>true</key>` attribute fails with "Parent node should be transposable", and changing a
node's `transposable` fails with "isTransposable changed for node X"; settle key and transposable settings
before first activation. To link a DPE transformation to a definition, use `link_transformation.py`. Deactivating a
definition also makes its linked DPE transformations inactive, activating it again does not bring them back, and
deleting it deletes them
[Measured: 2026-12-27, 264, Enterprise scratch org].
