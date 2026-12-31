# Context Service helper scripts

Tooling for Salesforce Revenue Cloud **Context Service**, covering both halves of
the lifecycle: **design-time** Context *Definitions* (author / inspect / validate /
apply / delete) **and** the **runtime** context *instance* (hydrate from records →
query/inspect → persist back to SObjects). These complement the CCI tasks
(`apply_context_*`, `extend_context_*`, `manage_context_definition`) with the read/inspect/validate and runtime-execution
work that does not fit the "apply-a-plan-to-an-org" task mold.

Full guidance lives in the **context-service skill**:
[SKILL.md](../SKILL.md) (+ [data-model-and-api.md](data-model-and-api.md),
[authoring-and-lifecycle.md](authoring-and-lifecycle.md), [runtime-and-persistence.md](runtime-and-persistence.md)).

In the commands below, `<skill_dir>` is the absolute path of the folder that holds that `SKILL.md`
(`skills/context-service/` in a clone). Every other path is relative to the repository root.

## Contents

- [`validate_context_plan.py` — offline plan linter](#validate_context_planpy--offline-plan-linter)
- [`list_contexts.py` / `describe_context.py` — read-only inspectors](#list_contextspy--describe_contextpy--read-only-inspectors)
- [`trace_context.py` — field↔tag↔attribute tracer (read-only)](#trace_contextpy--fieldtagattribute-tracer-read-only)
- [`diff_context.py` — drift diff (read-only)](#diff_contextpy--drift-diff-read-only)
- [`patch_context.py` — extract a diff into an applicable patch (read-only)](#patch_contextpy--extract-a-diff-into-an-applicable-patch-read-only)
- [`export_context.py` — serialize a live definition to plan JSON (read-only)](#export_contextpy--serialize-a-live-definition-to-plan-json-read-only)
- [`delete_context.py` — deactivate / hard-delete (destructive)](#delete_contextpy--deactivate--hard-delete-destructive)
- [`mutate_context.py` — granular in-place edit](#mutate_contextpy--granular-in-place-edit)
- [Runtime instance scripts (verify-live, gate caveats)](#runtime-instance-scripts-verify-live-gate-caveats)

**How these fit the lifecycle** (what to reach for, and when):

| Lifecycle stage | Production path | These helpers |
|-----------------|-----------------|---------------|
| **Author / apply / deploy** a definition | CCI tasks (`manage_context_definition`, `extend_context_*`) | `apply_context_plan.py`, `mutate_context.py`, `delete_context.py` — live-proven, for one-off exploration & updates outside the build |
| **Inspect / validate / diff / export** a definition | — | the read-only design-time scripts below (safe anytime) |
| **Run** a context *instance* (hydrate → query → persist) | — (no build task; runtime is not part of org setup) | the runtime scripts below — verify-live (gate caveats), for debugging & validating hydration |

So: the CCI tasks own the build; the **read-only** scripts are always safe; the
design-time **mutators** (`apply`/`mutate`/`delete`) are live-proven for one-off
exploration and updates outside the build; the **runtime** scripts are
verify-live (gate caveats — see below), for exploration/validation rather than
the setup path.

**Design-time (Context Definitions):**

| Script | Org? | Purpose |
|--------|------|---------|
| `validate_context_plan.py` | No (offline) | Lint this repo's context **plan JSON** (`datasets/context_plans/`). |
| `list_contexts.py` | Read-only | List context definitions in an org. |
| `describe_context.py` | Read-only | Pretty-print one definition: version → nodes → attrs → mappings → hydration. |
| `trace_context.py` | Read-only | Trace how SObject fields link to tags/attributes (hydration) and back (persistence); find unmapped attributes. |
| `diff_context.py` | Read-only | Diff a definition org-vs-org or plan-vs-org (drift): added / removed / changed. |
| `patch_context.py` | Read-only | Extract a diff into an applicable **plan-JSON patch** (adds & updates; never mutates). |
| `export_context.py` | Read-only | Serialize a live definition back into repo **plan JSON** (round-trips with the validator). |
| `apply_context_plan.py` | **Mutates** | Apply an additive plan (or create a new definition) — same plan logic as `manage_context_definition`, for one-off updates. |
| `delete_context.py` | **Destructive** | Deactivate (default) or hard-delete a definition / custom artifacts — previews without `--confirm`, a deactivation too. |
| `mutate_context.py` | **Mutates** | One granular in-place edit (`--set-transient` / `--set-default-mapping` / `--add-tag` / `--add-mapping` / `--remove-tag`) — `--confirm` required. |
| `link_transformation.py` | **Mutates** | Link a DPE definition to a context definition by metadata deploy; `--list`, `--dry-run`. |
| `manage_context_filter.py` | **Mutates** | List, read, create, update and delete saved filters; a delete needs `--confirm`. |

**Runtime (context instances — verify-live, gate caveats; see
`runtime-and-persistence.md`):**

| Script | Org? | Purpose |
|--------|------|---------|
| `build_hydration_data.py` | Read-only | Build the nested `data` hydration payload for a definition — fillable **skeleton**, or `--from-record <id>` for a ready-to-run **id-only** payload (parent + children hydrate server-side). |
| `context_session.py` | **Mutates** | The single-process runtime driver — create → update-attr/write-tag → query → persist → delete. Each step is still a separate REST call; a later step (`--query`, `--persist`, `--update-attr`, `--write-tag`, `--keep`) selects SESSION scope by default; SESSION may be gated on some orgs (see runtime-and-persistence.md), and Apex `Context.IndustriesContext` is the one-request GA runtime path (see caveats below). |
| `create_context_instance.py` | **Mutates** | `POST /connect/contexts` — hydrate an instance; returns the Context Info (`--id-only` for `$(...)` capture). |
| `query_context_instance.py` | Read-only | `query-record` (flatten + decode compound) / `query-tags[-leaner]` against a live `contextId`. |
| `persist_context_instance.py` | **Mutates** | `persist-records` — write attribute values back to a target mapping's SObjects (FK caveat). |
| `delete_context_instance.py` | **Mutates** | Evict one instance, or `--clear-schema-cache` for a definition's default mapping, or for `--mapping-names` (runtime cache, not the definition). |
| `list_context_interfaces.py` | Read-only | List (or GET one) context **definition interface** — not tied to a specific definition. |

**Exit codes** (`--help` of each command has its own list): 0 done, nothing to do, or previewed; 1 the check or the work
failed, also a plan file that can be read but is not a valid plan (for
`diff_context.py` and `patch_context.py` also a `contexts` entry that is not an object); 2 wrong options, an input file that cannot be read,
no `sf` CLI, or no connection or sign-in to the org. Once a write was sent, a lost connection gives 1. Where the
write is the first call to the org, `create_context_instance.py`, `persist_context_instance.py`,
`delete_context_instance.py` and `context_session.py` also give 1 for no `sf` CLI, connection or sign-in. A read that
fails with no answer body, an empty server error too, gives 2 (before, 1). `delete_context.py` and `mutate_context.py`
give 1 (before, 2) when a value cannot be read after a write. In
`link_transformation.py`, a failed metadata retrieve exits 1, also when the sign-in is missing. With both
`--skip-lint` and `--validate-only`, `apply_context_plan.py` exits 2: nothing would be left to do.
A command that calls an org prints `Org: <alias>` on stderr before its first call.

**Shared modules (in `<skill_dir>/scripts/context_service/`; imported, not run directly):**

| Module | Purpose |
|--------|---------|
| `_client.py` | Shared `sf api request rest` wrapper. |
| `_model.py` | GET/plan → comparable-model normalizer + `model_to_plan` serializer. |
| `_resolve.py` | Neutral read-only definition/mapping resolution (developerName → id, default/named mapping) — shared by the runtime path. |
| `_runtime.py` | Runtime client, `RuntimeSession`, pure body-builders + query-result shaping + hydration-skeleton builder. |
| `_runtime_cli.py` | Shared argparse / data-parsing / mapping-resolution helpers for the runtime CLIs. |
| `_apply.py` / `_payload.py` / `_endpoints.py` / `_delete.py` / `_mutate.py` | Shared apply/delete/mutate orchestration, pure payload lib, REST paths. |

## `validate_context_plan.py` — offline plan linter

Static check of the plan JSON consumed by `manage_context_definition` /
`ExtendStandardContext`. **No org, no network.** Modeled on
`scripts/validate_sfdmu_v5_datasets.py`.

```bash
# canonical: validate the 9 active (non-archive) plans
python3 "<skill_dir>/scripts/validate_context_plan.py"

# explicit paths
python3 "<skill_dir>/scripts/validate_context_plan.py" \
  datasets/context_plans/DocGen/manifest.json

# include the archive/ plans; treat warnings as failures
python3 "<skill_dir>/scripts/validate_context_plan.py" --include-archive --strict
```

Discovery skips `datasets/context_plans/archive/` unless `--include-archive` is
passed. Exit code is 1 if any **ERROR** is found (or any warning under
`--strict`), 2 if a manifest or a plan file that it names cannot be read. The 9 active plans are known-good (0 errors, 0 warnings).

Checks: JSON well-formedness; manifest → plan-file resolution; canonical
`dataType`/`fieldType` enums (platform schema, v67.0); required keys on
attrs/nodes/rules/tags; `mappingType ∈ {SOBJECT, CONTEXT}` with matching keys;
guardrail limits (nodes ≤30, attrs/node ≤50, total attrs ≤250, depth ≤5, and
distinct referenced context definitions ≤2 — all ERROR); tag↔attribute
alignment; `primaryDomainObject`/`primaryObject` → error; all-traversal rules →
info. Tags per node has a recommended guideline (≤10) surfaced as **INFO only**
— a shipped plan (DocGen) exceeds it and works, so it never fails the build.

### `__c`-suffix rule (scoped, to avoid false positives)

The `__c` convention only distinguishes **custom artifacts added to a
standard/extended base** from inherited standard names. So the suffix check is
an **ERROR** only when the plan targets a standard/extended base (no
`create: true`), and it is **skipped entirely for create-new custom
definitions** (`create: true`), whose names are wholly author-chosen and collide
with nothing inherited (e.g. `RLM_QuoteDocGenContext`'s `AccountName`,
`GrandTotal`). Definition `developerName`s are always exempt — those are
legitimately `RLM_*Context`, not `__c`.

## `list_contexts.py` / `describe_context.py` — read-only inspectors

```bash
python3 "<skill_dir>/scripts/list_contexts.py" --target-org rlm-base__beta
python3 "<skill_dir>/scripts/list_contexts.py" --target-org rlm-base__beta --json

python3 "<skill_dir>/scripts/describe_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext
python3 "<skill_dir>/scripts/describe_context.py" --target-org rlm-base__beta \
  --id 11Og... --json
```

## `trace_context.py` — field↔tag↔attribute tracer (read-only)

Answers the two questions `describe_context.py` can't: **how does a specific
SObject field get *hydrated* into the context** (field → attribute/tag), and **how
does a context attribute/tag get *persisted* back to a field** (the same binding,
run backward). Context Service has **no separate persistence structure** —
`ContextAttrHydrationDetail` (`sObjectDomain` + `queryAttribute`) is the single
binding used for both read and write; direction is gated by the mapping's
`intents` (`HYDRATION`/`PERSISTENCE`) and the attribute's `fieldType`
(`INPUT` read-only / `OUTPUT` write-only / `INPUTOUTPUT` both / `AGGREGATE`
computed; `isTransient` skips persist). The trace is a pure join on
`contextAttributeId`, so the same abstract attribute resolves to a *different*
field per mapping (the reuse-lens: `Quote.AccountId` in `QuoteEntitiesMapping`,
`Order.AccountId` in `OrderEntitiesMapping`).

```bash
# everything that touches a field, across all lenses (hydration + persistence)
python3 "<skill_dir>/scripts/trace_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --field RLM_ConstraintEngineNodeStatus__c

# every field a tag reads/writes; scope to one lens with --mapping
python3 "<skill_dir>/scripts/trace_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --tag ConstraintEngineNodeStatus__c \
  --mapping QuoteEntitiesMapping

# one attribute (node.attr or bare name)
python3 "<skill_dir>/scripts/trace_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --attribute SalesTransactionItem.ConstraintEngineNodeStatus__c

# gaps: tagged-but-unbound (never populated), bound-but-untagged (unreachable by
# an ES), inert (neither). Drop --mapping for the never-anywhere signal.
python3 "<skill_dir>/scripts/trace_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --unmapped

# no selector → per-mapping (lens) binding summary; --json on any mode
python3 "<skill_dir>/scripts/trace_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext
```

Direction symbols read field-relative: `->` the field hydrates the context, `<-`
the context persists the field, `<->` both (an `INPUTOUTPUT` attribute in a
mapping carrying both intents), `(agg)` computed, `(x)` no active direction.
`--unmapped` scoped to one `--mapping` reports *per that lens* (an attribute bound
in another lens shows as "not populated by this lens" — expected, not a defect);
unscoped it is the true never-populated-anywhere signal.

**Relationship traversals show the full chain.** When an attribute hydrates
across a lookup (the GET nests the hop under `childDetails`), the trace renders
the whole path — `QuoteLineItem.Product2 -> Product2.ProductCode` — so you see
both the intermediate lookup and the **terminal source field**. `--field` matches
on *any* hop, so `--field ProductCode` finds a traversal whose terminal field is
`Product2.ProductCode`, and `--field Product2` finds the same via the lookup hop.
Context-sourced attributes (from `contextAttrContextHydrationDetailList`, another
context rather than an SObject field) render as `context:<attr>` so they are not
mislabeled unbound.

### The three selectors match on different axes (not interchangeable)

The selectors are *not* three spellings of one lookup — each keys on a different
thing, so the same string can return different result sets:

| Selector | Matches on | Match rule | Answers |
|----------|-----------|-----------|---------|
| `--field X` | **SObject field** names, at *any* traversal hop | case-insensitive substring of `Object.field` | reverse: "given a field, which attributes/tags read/write it" |
| `--tag X` | **tag** names | case-insensitive **substring** | forward: "which tagged attributes (and their field bindings) carry this tag" |
| `--attribute X` | **attribute** name | `node.attr` or bare `attr`, **exact** (ci) | forward, keyed on the attribute itself (its tag is incidental) |

The consequence to expect: `--field ProductCode` and `--tag ProductCode` overlap
but are **not** equal. `--field` returns only field-bound rows named `ProductCode`
(e.g. `... -> Product2.ProductCode`). `--tag`, being a *substring* over tag names,
also matches `ItemProductCode`, `FulfillmentItemProductCode__std`, and
`RootItemProductCode` — and surfaces lenses where the attribute carries the tag
but binds **no field** (`(no field bound)`), including transient/computed
attributes that never read a `ProductCode` field at all. For the exact forward
mirror of a `--field` result, prefer `--attribute Node.Attr` (exact) over the
fuzzy `--tag`. The substring behavior on `--tag`/`--field` is deliberate — it lets
`--tag Account` find every account tag — so it is kept, not "fixed."

A binding marked `(stored; not shown by the Connect GET)` exists, but the definition read
leaves it out, usually because you have no access to the field. `describe_context.py` marks
it the same way (`--json`: the key `bindingNotShown`), and `diff_context.py` and the export
compare it as bound. If the stored rows cannot be read, or the definition is a standard one,
which has none, the tool says so on stderr and goes by the GET.

## `diff_context.py` — drift diff (read-only)

Compares one definition (or all) between two orgs, or a repo plan against an
org, and reports **added / removed / changed** nodes, attributes, mappings,
hydration, and tags. Both sides normalize through `_model.py` to a common shape.

The **target org is always the examined (right) side**; the baseline is the
source org or the plan on the left.

```bash
# org-vs-org (same developerName on both orgs)
python3 "<skill_dir>/scripts/diff_context.py" \
  --source-org rlm-base__A --target-org rlm-base__B \
  --developer-name RLM_SalesTransactionContext

# org-vs-org with differently-named defs across the two orgs
python3 "<skill_dir>/scripts/diff_context.py" \
  --source-org rlm-base__A --source-dev-name RLM_FooContext \
  --target-org rlm-base__B --target-dev-name RLM_BarContext

# plan-vs-org drift (directional — see caveat)
python3 "<skill_dir>/scripts/diff_context.py" \
  --target-org rlm-base__beta \
  --plan-file datasets/context_plans/Approvals/manifest.json

python3 "<skill_dir>/scripts/diff_context.py" ... --json   # structured output
```

**plan-vs-org is directional.** Repo plans are *additive* (they declare only
what they add onto a standard/extended base), so `+ (only in org)` items are
usually **inherited** base artifacts, not drift; `- (only in plan)` items are
the real signal that the plan is unapplied. **CONTEXT-to-CONTEXT sources** are
compared on their SObject + hydration hop only; the CONTEXT reference itself
(`mappedContextDefinitionId`, an `11O…` ID org-side vs a usually-empty
developerName plan-side) is **excluded from equality** — including it flagged
every CONTEXT mapping as perpetually `~ changed`. It is kept for display on a row
that changed for a real reason. *Limitation:* a *changed* CONTEXT source is not
detected, only its presence/absence — confirm CONTEXT sources with
`describe_context.py`.

## `patch_context.py` — extract a diff into an applicable patch (read-only)

> **Repo tooling, not a Salesforce-native feature.** Salesforce has no
> diff/patch primitive for Context Definitions and no context *import* format.
> This is our logic on top of standard platform APIs (it *reads* via Connect /
> SObject REST; a patch *applies* through our CCI task). A patch is only as
> correct as our normalizer + serializer — there is no platform round-trip
> guarantee — which is why the workflow lints every patch before applying and
> flags (rather than silently emits) CONTEXT-to-CONTEXT / traversal reversals.
> The only platform-native reconciliation is `upgradeMode: Preview`, and that
> only reconciles an *extended* definition against its *standard base* — not two
> orgs or an org vs a repo plan.

Computes the same diff, then serializes the **delta** as repo **plan JSON** —
the additive format `manage_context_definition` consumes and
`validate_context_plan.py` lints. It **never mutates an org**; it writes/prints a
patch for you to review, lint, then apply yourself.

Why plan JSON (not a Connect payload or MDAPI `.contextDefinition`)? Connect /
SObject REST is the *runtime apply* path, but that write orchestration lives in
the CCI task (idempotency, dry-run, traversal hydration, verification) and needs
`access_token` handling the repo forbids on the `sf` CLI — so the patch targets
the task's *input*, not the wire protocol. MDAPI deploys a definition as one
atomic unit (no per-artifact granularity, can't set activation) — so a plan-JSON
delta is the granular, applicable-anywhere artifact. A patch therefore
round-trips: `patch_context.py` → `validate_context_plan.py` →
`cci task run manage_context_definition`.

```bash
# plan is truth → patch brings the org up to the plan (default --apply-to org)
python3 "<skill_dir>/scripts/patch_context.py" \
  --plan-file datasets/context_plans/Approvals/manifest.json \
  --target-org rlm-base__beta --out /tmp/approvals_patch.json

# source org is truth → patch makes the target org match it
python3 "<skill_dir>/scripts/patch_context.py" \
  --source-org rlm-base__A --target-org rlm-base__B \
  --developer-name RLM_SalesTransactionContext --out /tmp/patch.json

# org is truth → fold the org's *custom* (__c) state back into the repo plan
python3 "<skill_dir>/scripts/patch_context.py" \
  --plan-file datasets/context_plans/Approvals/manifest.json \
  --target-org rlm-base__beta --apply-to plan > /tmp/plan.json
#   add --include-inherited to also emit inherited (non-__c) artifacts
```

**v1 scope — adds & updates only.** The plan format and the CCI task are
additive (no per-artifact delete directive), so artifacts present in the
*target* but absent from the *source* (candidate deletions) are **reported, not
emitted** — removing them is a manual unlink/deactivate step (a documented
followup). CONTEXT-to-CONTEXT and multi-hop traversal reversals are best-effort
and flagged as `_caveats` / `_todo` in the output (both `_`-prefixed keys are
ignored by the task and the validator, so the patch stays consumable). Always
lint an emitted patch before applying.

## `export_context.py` — serialize a live definition to plan JSON (read-only)

Fetches one definition and emits it as repo **plan JSON** — the inverse of
applying a plan. Snapshot an org's config into source control, or seed a new
plan from a hand-configured org. Same "repo tooling, not a Salesforce-native
export" caveat as `patch_context.py`: correctness rests on our normalizer +
serializer, so **lint the output** and verify flagged reversals.

```bash
# Whole definition (a snapshot — includes inherited standard artifacts)
python3 "<skill_dir>/scripts/export_context.py" \
  --target-org rlm-base__beta --developer-name RLM_SalesTransactionContext \
  --out /tmp/export.json

# Just the custom (__c) layer — the repo-authoring plan for an extended base
python3 "<skill_dir>/scripts/export_context.py" \
  --target-org rlm-base__beta --developer-name RLM_SalesTransactionContext \
  --custom-only --out /tmp/plan.json
```

**Use `--custom-only` when seeding a repo plan.** A *full* export of a
standard/extended base includes every inherited standard artifact, and the
validator's `__c` rule (correctly) errors on those — a full export is a
*snapshot*, not an apply-ready extend plan. `--custom-only` drops the inherited
layer, leaving the custom artifacts a repo plan should own; that output lints
clean and round-trips. CONTEXT-to-CONTEXT and multi-hop traversal reversals are
flagged as `_caveats` / `_todo` (both `_`-prefixed, ignored by the task and
validator), not fabricated.

## `delete_context.py` — deactivate / hard-delete (destructive)

> **No production delete task exists.** The supported lifecycle verb is
> *deactivation* (soft-disable), which this script does **by default**. Every
> mode, deactivation included, only previews without `--confirm`. A hard delete
> cannot be undone. Not wired into any CCI flow. Orchestration lives in `_delete.py`
> (`ContextDeleter`, reverse-order sequencer).

```bash
# deactivate only (reversible, except for linked DPE definitions); without --confirm, a preview
python3 "<skill_dir>/scripts/delete_context.py" --target-org rlm-base__beta \
  --developer-name RLM_QuoteDocGenContext --confirm

# preview a custom teardown (no mutation — without --confirm a delete mode
# only prints the ordered plan)
python3 "<skill_dir>/scripts/delete_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --custom-teardown

# strip every custom (__c) artifact, deactivating first (the script refuses it while active)
python3 "<skill_dir>/scripts/delete_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --custom-teardown \
  --deactivate-first --confirm

# one custom attribute + its dependent tag/attr-mapping
python3 "<skill_dir>/scripts/delete_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --delete-artifact attribute SalesTransactionItem.<CustomAttr>__c \
  --cascade --deactivate-first --confirm

# whole definition (platform cascade)
python3 "<skill_dir>/scripts/delete_context.py" --target-org rlm-base__beta \
  --developer-name RLM_QuoteDocGenContext --delete-definition --confirm
```

Before it deactivates or deletes, and in a preview, the script names the DPE definitions linked to the context: a
deactivation makes them inactive until you deploy each one again, a delete removes them. When the org does not list
them, it stops and changes nothing. `mutate_context.py --deactivate-first` and `apply_context_plan.py --deactivate-before`
do the same. When one of the three fails, or is stopped with Ctrl-C, after it deactivated the context, it says that the
context was deactivated. `mutate_context.py --deactivate-first --reactivate` then tries to activate it again itself.

Three pre-flight guards refuse a bad delete up front (instead of surfacing an
opaque platform error mid-teardown), all **live-verified** on v67.0:

- **`baseReference` (inheritance) guard** — an inherited standard-base artifact
  (`baseReference` set) cannot be deleted; only custom (`baseReference: None`,
  the `__c` layer) artifacts are removable. The script refuses the target *and*
  refuses a cascade that would touch an inherited dependent.
- **Active-state guard** — the script refuses **every** delete while the version is
  active. The platform blocks most of them. On 264, deleting a node, attribute,
  tag or mapping returned `RECORD_UPDATE_FAILED` ("Cannot modify/delete an active
  context definition"), and deleting the whole definition returned
  `DEPENDENCY_EXISTS`. Deleting a node mapping or an attribute mapping was allowed
  [Measured: 2026-12-24, 264, scratch].
  Confirmed live: a custom leaf-tag DELETE was blocked while active and
  succeeded once deactivated. `--deactivate-first` deactivates then deletes in
  one run; otherwise an active definition is refused. (Note the asymmetry:
  *adds* apply in-place on an active version, but most *deletes* do not.)
- **Dependents guard** — `--delete-artifact` refuses a target that still has
  custom dependents unless `--cascade` is given (then they delete first, in
  child→parent order).

Reverse-order teardown mirrors `_endpoints`: `attribute-mappings → node-mappings
→ mappings`, then `tags → attributes → nodes`; the whole-definition delete is a
single DELETE that the platform cascades. (`_client.py` note: `sf api request
rest` rejects a bodiless mutating verb — DELETE included — so the transport
pipes an empty `-b -` body on every non-GET/HEAD request.)

## `mutate_context.py` — granular in-place edit

> **Prefer a plan for build work.** The production path for context changes is a
> plan applied by `manage_context_definition` / `apply_context_plan.py`. This is
> a *granular* companion for a one-off edit to an **existing** definition, not a
> build step; orchestration lives in `_mutate.py` (`ContextMutator`).

Five mutually-exclusive ops; previews unless `--confirm`:

```bash
# flip a custom attribute's IsTransient (a modify → deactivate first, reactivate after)
python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --set-transient SalesTransactionItem.<CustomAttr>__c true \
  --deactivate-first --reactivate --confirm

# re-designate the default context mapping (a modify → deactivate first)
python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
  --developer-name RLM_QuoteDocGenContext \
  --set-default-mapping QuoteEntitiesMapping --deactivate-first --reactivate --confirm

# add a custom tag alias to an attribute (an insert → runs on the active version)
python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --add-tag SalesTransactionItem.ConstraintEngineNodeStatus__c NodeStatusAlias__c --confirm

# bind an attribute to an SObject field on an existing node mapping
# (a granular, sibling-safe insert → runs on the active version). This is the
# sanctioned way to add a single mapping, on a root or a child node.
python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --add-mapping SalesTransaction.TotalCost__c QuoteEntitiesMapping RLM_TotalCost__c \
  --confirm

# remove a custom tag (a delete → deactivate first)
python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --remove-tag NodeStatusAlias__c --deactivate-first --reactivate --confirm
```

Two op-specific guards, both **live-verified** on v67.0:

- **Inheritance guard (per-op).** `--set-transient` and `--remove-tag` refuse an
  inherited (standard-base) artifact — the platform blocks editing/deleting a
  base artifact in place. `--set-default-mapping`, `--add-tag`, and
  `--add-mapping` **do** target inherited artifacts legitimately (the standard
  default mapping is inherited; a custom `__c` tag or a new field binding attaches
  fine to an inherited attribute/node mapping).
- **Active-state guard (per-op) — the insert-vs-modify/delete asymmetry.** The
  platform allows **inserting a new artifact** on an active version but blocks
  many **edits and deletes of an existing one**, the three below included (`RECORD_UPDATE_FAILED` "Cannot
  modify/delete an active context definition"). So the pure inserts — `--add-tag`
  and `--add-mapping` — run on an active version, while `--set-transient`,
  `--set-default-mapping`, and `--remove-tag` require `--deactivate-first` (pair
  with `--reactivate` to restore active state after, also when the edit fails). No-op edits (a binding or
  value that already holds) are detected and skipped, without a deactivation.

## Runtime instance scripts (verify-live, gate caveats)

> **The runtime half of Context Service.** Where the scripts above operate on a
> Context **Definition** (design-time schema), these operate on a runtime context
> **instance**: hydrate one from records, query/inspect the hydrated values,
> update them, read/write tags, and persist them back to the mapped SObjects.
>
> **Purpose: debugging, understanding, and validating runtime behavior** — *does
> this definition actually hydrate the fields it claims? does persist write them
> back? does a tag read resolve?* They are a diagnostic/inspection lens on the
> runtime, **not** a production runtime or a build step. In real usage the
> consuming engines (pricing, DocGen, BRE, the configurator) hydrate their own
> contexts; you reach for these to reproduce and verify what those engines see.
>
> All are **verify-live (262 / v67.0, gate caveats below)** and not wired into
> any CCI flow; the schema cache clear was run live on 264. Endpoint paths and the create/query-record/persist/query-tags-leaner body
> shapes are confirmed against the public REST references; the two PATCH bodies
> (`attributes`, `write-through-tags`) are best-effort — re-verify
> on a live org. Full narrative in
> [runtime-and-persistence.md](runtime-and-persistence.md).
>
> `assets/contextServiceLifecycle.apex` is a standalone, fill-in-the-placeholders
> Apex script exercising the same lifecycle via `Context.IndustriesContext` — the
> portable runtime path where SESSION is gated (measured on 262). Run by hand with
> `sf apex run --file`; not wired into any CCI task/flow.

The mechanism (request-scope, the gates, the Apex/Flow path, the dirty-persist
`errorNodes` limit) is documented once in
[runtime-and-persistence.md](runtime-and-persistence.md) — read it before using
these scripts. What's script-specific:

- **Request-scope → `context_session.py` is the entry point.** A `contextId` is
  request-scoped, so it can't be reused across separate `sf api request` calls
  unless SESSION scope is on (it may be gated on some orgs, and *Runtime Context Instance Reuse* is a separate setting);
  `context_session.py` does create→use→persist→delete in one process and selects
  SESSION when `--query/--persist/--update-attr/--write-tag/--keep` is given. The
  standalone scripts accept `--context-id` (reuse/debugging) and print a scope
  warning. **Where SESSION is gated (measured on 262), validate hydration via Apex** (`runtime-and-persistence.md`
  → *Start here*) — the stateless REST scripts can't complete the lifecycle.
- **Dry-run contract.** Under `--dry-run`, mutations (create, `persist-records`,
  the two PATCHes, both DELETEs) only **log**; read-shaped POSTs (`query-record`,
  `query-tags[-leaner]`) and interface/schema reads still **execute**. A dry-run
  session mints **no** `contextId` and skips the steps that need one — no
  fabricated id.
- **Persist confirmation.** `persist_context_instance.py` / `context_session.py --persist`
  **poll `AsyncOperationTracker` for you** (by `Id` == the returned `referenceId`)
  and print `persist outcome: OK`/`FAILED`, **exiting non-zero on a confirmed
  failure** (failure = `Status ∈ {CompletedWithFailures, Failure}` **or**
  `errorNodes` non-empty **or** a `Response` that says `isSuccess: false`, `success: false` or an
  `errorCode` — a `Completed` row with one of these is still a failure).
  Tune with `--persist-poll-seconds`/`--poll-seconds` (default 30); opt
  out with `--no-confirm-persist`/`--no-confirm`. Read the tracker by hand:

  ```bash
  sf data query --query "SELECT Id,Status,Response FROM AsyncOperationTracker WHERE Id = '16P…referenceId…'" --target-org <sf-alias>
  ```

### `build_hydration_data.py` — hydration payload (read-only)

Emits the nested `data` payload shape that create/session expect — each array
**keyed by the context-node name**, `businessObjectType` = the node's **mapped
SObject**. Fetches the definition (one Connect GET), resolves the mapping's
node→SObject lookup, walks its active-version node tree. Two modes:

- **skeleton** (default) — each record carries `id`, `businessObjectType`, typed
  attribute placeholders, and child nodes as nested arrays. Fillable, for
  hand-authoring a payload (including what-if attribute *overrides*).
  `--mapping-name NAME` picks the mapping (default = the definition's default);
  `--node NAME` (repeatable) restricts to a subtree.
- **`--from-record ROOT_ID`** — the minimal **id-only** payload
  `{nodeName: [{"id": ROOT_ID, "businessObjectType": <mapped SObject>}]}`, ready
  to hydrate as-is. An id-only record hydrates the mapped SObject **and its child
  nodes** server-side (the runtime walks the mapping tree and queries children
  itself — live-verified: one root Quote id → parent + all child QuoteLineItems).
  Pass `--node NAME` to pick the root node when the definition has more than one
  top-level node.

> **`businessObjectType` = mapped SObject name (live-verified, the #1 gotcha).**
> The emitted `businessObjectType` is the node's **mapped SObject** (e.g.
> `SalesTransaction` node → `Quote` under `QuoteEntitiesMapping`), **not** the
> node name. A node-name `businessObjectType` hydrates **zero** records (silent
> empty result, `isSuccess: true`). The array *key* stays the node name — only
> `businessObjectType` is the SObject. Leave both as emitted. An id-only record
> hydrates live org data; inline attribute values override the org's.

```bash
# skeleton to hand-fill (values optional — id-only hydrates from the org)
python3 "<skill_dir>/scripts/build_hydration_data.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --node SalesTransactionItem \
  --out /tmp/records.json

# id-only payload for a real record — ready to hydrate (parent + children)
python3 "<skill_dir>/scripts/build_hydration_data.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext \
  --from-record <quoteId> --node SalesTransaction --out /tmp/records.json
# then feed either to create/session via --data-file
```

### `context_session.py` — full runtime round trip (single-process driver)

One process: create (or reuse `--context-id`) → `--update-attr NODEPATH NAME
VALUE` (repeatable) → `--write-tag NODEPATH TAG VALUE` (repeatable) → `--query` →
`--persist` (`--target-mapping-id`/`--target-mapping-name`) → auto-delete (unless
`--keep` or reusing an id). `NODEPATH` is a dot-joined node path from the root
(`-` or `""` = the root node).

```bash
python3 "<skill_dir>/scripts/context_session.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json \
  --query --persist --target-mapping-name QuoteEntitiesMapping
```

### `create_context_instance.py` / `query_context_instance.py` / `persist_context_instance.py` / `delete_context_instance.py`

The individual verbs, for the reuse-setting-on org or step-by-step debugging.
Data input (create) is mutually-exclusive `--data-file` / `--data '<json>'` /
`--data -` (stdin) — parsed and validated before the call (bad JSON → exit 2).
Mapping resolution is `--mapping-id`/`--target-mapping-id` directly, else
`--developer-name`/`--context-definition-id` [+ `--mapping-name`/`--target-mapping-name`]
→ default (or named) mapping.

```bash
# reuse-enabled org: create → capture id → query → persist → evict
CID=$(python3 "<skill_dir>/scripts/create_context_instance.py" --target-org rlm-base__beta \
  --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json --id-only)
python3 "<skill_dir>/scripts/query_context_instance.py" --target-org rlm-base__beta --context-id "$CID"
python3 "<skill_dir>/scripts/persist_context_instance.py" --target-org rlm-base__beta \
  --context-id "$CID" --target-mapping-id 11j...
python3 "<skill_dir>/scripts/delete_context_instance.py" --target-org rlm-base__beta --context-id "$CID"

# clear a definition's cached runtime schema (not the definition); without --mapping-names,
# its default mapping only
python3 "<skill_dir>/scripts/delete_context_instance.py" --target-org rlm-base__beta \
  --clear-schema-cache --developer-name RLM_SalesTransactionContext
```

`query_context_instance.py` flattens the recursive `queryRecords` tree (with a
`depth`) and best-effort **decodes stringified compound values** (e.g. Address) in
the human view (`--json` leaves them raw). `--tags TAG …` switches to
`query-tags` (`--leaner` → `query-tags-leaner`). `persist_context_instance.py` prints the
returned `referenceId`, **polls `AsyncOperationTracker` by that id for the async
outcome** (`--no-confirm` / `--poll-seconds` to control), reports `OK`/`FAILED`,
exits non-zero on a confirmed failure or when the query for that outcome fails, has no row or a cut-off response, or finds
the job still running when the poll ends, and emits the **FK caveat** (reference/lookup
writes are not reliably saved by persist). `delete_context_instance.py` is the
**runtime** delete — distinct from `delete_context.py`, which deactivates /
hard-deletes a Context Definition.

### `list_context_interfaces.py` — definition interfaces (read-only)

A **design-time** read (unlike the runtime scripts
above it is a plain Connect GET — **not** gated). It is documented here only
because it is interface-level rather than definition-level:
`GET /connect/context-definition-interfaces` (or `--interface NAME` for one).
Interfaces are not tied to a specific definition, so no `--developer-name` is
required — which is why this is a separate script from `describe_context.py`.

```bash
python3 "<skill_dir>/scripts/list_context_interfaces.py" --target-org rlm-base__beta
```

### Auth — delegated to the `sf` CLI

These scripts **do not handle access tokens**. They shell out to
`sf api request rest '<path>' --target-org <alias>`, which authenticates with
the CLI's stored credentials — the same pattern as `scripts/erd/*`. Consequences:

- `--target-org` is always the **SF CLI alias/username** (e.g. `rlm-base__beta`),
  **never** the CCI alias (e.g. `beta`). CCI `beta` → SF CLI `rlm-base__beta`.
- Authenticate first with `sf org login web --alias <alias>` if a call fails.
- `sf api request rest` does not resolve a bare `connect/...` path (it 404s with
  "URL No Longer Exists"); `_client.py` always sends the fully versioned
  `/services/data/v68.0/…` path. Override the version with `--api-version`.

The GET response shapes are parsed the same way as
`tasks/rlm_context_service.py` and were captured on **Release 262 / API v67.0**;
they have not been re-verified on 264 — re-verify against a live org if the
platform response shape changes.
