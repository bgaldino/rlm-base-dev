# Context Service — Authoring & Lifecycle

Read this when deciding **extend vs clone**, reasoning about **activation /
deactivation**, understanding **versioning** and **upgrade/Sync** across a
release, or debugging a lifecycle gotcha.

> **Provenance / pin.** Sourced from `tasks/rlm_context_service.py`,
> `tasks/rlm_extend_stdctx.py`, `docs/references/context-service-utility.md`,
> the `datasets/context_plans/` examples, the platform schema, the Connect OAS, and
> Salesforce Help. **Pinned to Release 264 / API v68.0.** Behaviors below are
> live-confirmed on 262 / v67.0 unless marked *(verify live)* (inferred from
> code/docs, not yet confirmed against a live org) or tagged with a later measurement.

## The three definition types

| Type | Origin | Suffix / marker | Upgradable via Sync? | Edit? |
|------|--------|-----------------|----------------------|-------|
| **Standard** | Ships OOTB, file-based | `__stdctx` | n/a (is the base) | **No** — extend it |
| **Extended** | Custom layer on a standard base | `inheritedFrom` set | **Yes** — auto-upgrades, preserves mandatory mappings | Yes (additive) |
| **Custom / Cloned** | From scratch (`create: true`) or `clonedFrom` | neither | **No** | Yes |

**Extend, don't clone** (documented best practice): extending preserves the
base's mandatory mappings and keeps **Sync** working across releases; a clone
freezes at its point-in-time copy and must be re-reconciled by hand. Only
create-new when no standard base fits — e.g. `RLM_QuoteDocGenContext`
(`datasets/context_plans/DocGen/`, `"create": true`), which models a Quote →
Line hierarchy that no standard context provides.

## Node vs. attribute vs. tag vs. mapping — the authoring decision

The four building blocks map onto data-model concepts. Grounding in the
**Sales Transaction context** (`SalesTransactionContext__stdctx` → extended
`RLM_SalesTransactionContext`) — the most-used context in Revenue Cloud, and the
one nearly every additive plan in this repo targets:

| Block | Data-model analogue | In Sales Transaction |
|-------|---------------------|----------------------|
| **Node** | an **entity / record level** in a hierarchy | `SalesTransaction` (the header) → `SalesTransactionItem` (the line) → `SalesTransactionItemDetail` → `SalesTrxnItemRateCardEntry` — a real **4-level**, 44-node tree |
| **Attribute** | a **value on that entity** | `SalesTransactionItem` carries **144 attributes** (132 `INPUTOUTPUT`, 9 `INPUT`, 3 `OUTPUT`) |
| **Tag** | the **name a consumer binds by** | every attribute a pricing procedure reads/writes is tagged; the tag name is the seam, not the SObject field |
| **Mapping (rule)** | the **binding to one SObject/field, per lens** | the `SalesTransaction` node binds to **6 different SObjects** across mappings — `Quote` (`QuoteEntitiesMapping`), `Order` (`OrderEntitiesMapping`), `SalesAgreement` (`SalesAgreementEntitiesMapping`), etc. |

### Which do I add?

- **New value on an entity that is already a node → add an *attribute* (+ tag +
  mapping).** This is the overwhelmingly common case. Example: the former
  **RampMode** plan (removed with the custom Ramp Builder in #291; kept here as the
  illustration) added `RampMode__c` to the *existing* `SalesTransactionItem` node —
  **no new node**. You almost never add a node to Sales Transaction; its entity hierarchy
  already models the whole quote/order/agreement/asset/contract surface.
- **New entity / hierarchy level not yet modeled → add a *node*** (nested via
  `parentNodeName` for a child), **then** its attributes + tags + node/attribute
  mappings. This is the create-new path — e.g. DocGen's `Line` under `Quote`.
  Nodes must be created **parent-first**; depth is capped at **5** (Sales
  Transaction uses 4).
- **Make an existing attribute referenceable by an engine → add a *tag*** on it.
  An untagged attribute is invisible to expression sets / docgen.
- **Populate an attribute from org data → add a *mapping rule*** — **one per lens
  (mapping) you want it hydrated in.** The RampMode plan added `RampMode__c` twice: to
  `QuoteEntitiesMapping` → `QuoteLineItem.RLM_RampMode__c` **and** to
  `OrderEntitiesMapping` → `OrderItem.RLM_RampMode__c`. Same attribute, two
  lenses, because a quote line and an order line are different SObjects.
  **Skipping the Order lens breaks Order-output lifecycle actions**: amend, cancel
  and renew with `outputRecordType: Order` price on `OrderEntitiesMapping`, and a
  custom attribute the pricing procedure reads that is mapped only on
  `QuoteEntitiesMapping` fails with the generic UNKNOWN_EXCEPTION "We couldn't
  fetch the data for RLM_SalesTransactionContext context definition" (Quote output
  still works). The Order lens also matters outside lifecycle actions: a plain reprice of an existing order
  (Place on the Order with `pricingPref` System or Force, even a header-only PATCH) failed with the same message,
  while `createOrdersFromQuote` had priced that order and Skip succeeded [Measured: 2026-11-12, 264, scratch, one
  org]; the cause there was not the custom attributes (see below). A second cause, found by bisection on one org and not traced to a mechanism:
  a tag the procedure declares that has an attribute row on the Quote lens but none on the Order
  lens; a field-less Order-lens row for that tag cleared the error, and a
  declared tag with no row on either lens passed [Measured: 2026-11-12, 264, scratch, one org], so don't add rows for every tag
  ([rlm-business-apis → backdated-asset-lifecycle.md](../../rlm-business-apis/references/backdated-asset-lifecycle.md)).
  Map every custom attribute on both lenses; `validate_context_plan.py`
  errors on a `__c` attribute mapped on Quote only. The ContractPricing,
  PartnerAccount, PrmPricing and mfg plans map their Order lens to `Order`/`OrderItem`
  with no `sObjectField`, because those objects have no matching custom field. That
  makes the attribute resolvable but leaves it empty on Order-output actions, so a
  procedure that depends on its value prices differently there; add an `OrderItem`
  field and map it if that matters.

### Procedure: add a new custom attribute that a procedure or Flow will read

One plan applies all four pieces in place on an active definition (inserts are allowed
on an active version). Order inside the plan does not matter; the tool resolves ids.

1. **Field first.** Create the custom field on `QuoteLineItem` and `OrderItem` (or the
   other mapped SObjects). A mapping row may omit `sObjectField` (attribute resolvable,
   empty), but a value that must persist needs the field.
2. **Attribute** in `contextAttributesByName`: `nodeName`, `name` (ends `__c`),
   `dataType`, `fieldType` (`INPUTOUTPUT` for a value a procedure writes and persists).
3. **Mapping rows** in `mappingRules`: one on `QuoteEntitiesMapping` and one on
   `OrderEntitiesMapping` (see the Order-lens rule above; the lint refuses a Quote-only
   `__c` attribute).
4. **Tag** in `contextTagsByName`: `{"nodeName", "attributeName", "name"}`. A pricing
   procedure or expression set references the attribute **by tag name**, never by
   attribute name, so an attribute without its own tag cannot be used. The expression-set
   deploy otherwise fails "Specify a valid data type for the condition-0-input /
   section-0-output variable" [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]
   on the first deploy of a procedure that read a new attribute before its tag existed.
5. **Run** `validate_context_plan.py`, then `apply_context_plan.py --dry-run`, then
   `--verify` (or `manage_context_definition -o plan_file`). `--verify` re-reads the
   attributes, mapping rows and tags; it printed `Verification: OK` for a new `STRING`
   `INPUTOUTPUT` attribute with its tag and both lens rows added to the active Sales
   Transaction definition, which stayed active [Measured: 2026-11-27, 264, scratch build, one org].
6. Expression-set side: see [expression-sets](../../expression-sets/SKILL.md) and
   [pricing-wiring](../../pricing-wiring/SKILL.md). Changing or removing the attribute or tag
   later needs a deactivate first.

**Promotions eligibility nodes.** The promotions engine finds eligibility data through a
top-level node whose name and tags match the promotions standard context, or through a
mapped top-level tag; `CampaignMember` hydration needs the Campaign license
[Open: desk research against the 264 snapshot, not measured on an org].

### Combinations — what yields *working* functionality

The blocks are independent, so a partial combo is the usual reason a change
"doesn't do anything":

| What you declared | Result |
|-------------------|--------|
| Attribute only | Inert — declared, but never hydrated and not referenceable |
| Attribute + mapping, **no tag** | Hydrated into the cache but **unreachable** by the expression set (no name to bind) |
| Attribute + tag, **no mapping** | Referenceable but **never populated** from data (runtime-input only) |
| **Attribute + tag + mapping (× each lens)** | ✅ Working recipe for *"surface a new field to pricing / docgen"* — what the former **RampMode** plan did |
| **Node + its attributes + tags + node-mapping + attribute-mappings** | ✅ Working recipe for *"model a new (child) entity"* — what **DocGen's `Line`** does |

**On the parent-child linkage:** the node **hierarchy** itself lives in Layer 1
(`parentNodeId` / `childNodes`). At the binding layer, traversal from a parent
record to its children is carried by **relationship-typed attributes** (e.g.
`SalesTransactionItemParent` on the item node, whose `parentNodeMappingId` points
back at the parent node mapping) — not by a field on the node-mapping shell. You
do not hand-author those on the standard base; they come with it. When you add a
plain value attribute, you are **not** creating a relationship — just a field
binding.

Standard RC contexts this repo extends (see the `extend_context_*` tasks):
Sales Transaction, Product Discovery, Cart, Billing, Fulfillment Asset,
Collection Plan Segment, Rate Management, Rating Discovery, Contracts, Contracts
Extraction, Asset. **Availability varies by edition** — the foundational ones
(Sales Transaction, Product Discovery) are always present; **Cart** is the one
most likely to be absent on a lean edition and skip. **Plain Contracts**
(non-extraction) depends on an org setting, not the edition: its base,
`ContractsContextDefinition__stdctx`, exists only while Setup > Contract Lifecycle
Management > General Settings > **Context Service for Salesforce Contracts** is on,
and that setting is off on a fresh org. With `clm` on, step 1 of
`extend_context_definitions` (`enable_clm_context_service`, a Robot step) turns it
on, so the Contracts extension is created and activated. Run alone on an org where
the setting is off, `extend_context_contracts` still logs `UNKNOWN_EXCEPTION` and
skips. Details: [salesforce-contracts → setup-and-diagnostics](../../salesforce-contracts/references/setup-and-diagnostics.md#context-service-for-salesforce-contracts). Confirm what a
given org actually provisioned with `list_contexts.py` before assuming a base exists.

Only an absent base with `allow_skip_if_unavailable` is a skip. Once the definition
exists, the task **fails** (it does not log and pass) when it cannot read the
definition, finds no version, or finds no mapping named `defaultMapping` (the message
names the mappings it found), and when a write fails, including a 2xx whose body says
`isSuccess: false`: the default-mapping PATCH, the activation PATCH, a plan node,
mapping, mapping-update or tag write, or a plan tag name that does not resolve. A failed
write's message names the step and the cause (HTTP status, no response, or the
`isSuccess: false` errors); it leaves the definition partly extended, so re-run once the
cause is fixed. A `plan_file` that cannot be read, is not a JSON object, or whose
`contextTagsByName` is present and not a list is refused before any request. A reachable mapping
that the version read already shows as default is not PATCHed again. On a rerun
(`DUPLICATE_VALUE`) the task re-sends the activation PATCH when `activate` is true, which
an active definition accepts [Measured: 2026-11-26, 264, scratch:
extend_context_definitions rerun on a built org, no plan_file]; a set `plan_file` is
applied again on every rerun, and no shipped `extend_context_*` task sets one.

**Edition-optional vs. always-present (`allow_skip_if_unavailable`).** Most
`extend_context_*` tasks set `allow_skip_if_unavailable: true` so they no-op
gracefully when the standard base context is not provisioned on the target
edition (or, for Contracts, while the CLM Context Service setting is off; see
above): Cart, Billing, Fulfillment Asset, Collection Plan Segment, Rate
Management, Rating Discovery, Contracts, Contracts Extraction. Three do **not**
set the flag and will hard-fail if their base is missing:
`extend_context_sales_transaction` and `extend_context_product_discovery` (both
foundational — always present, so the flag is unnecessary) and
`extend_context_asset`. The Asset omission is an
**asymmetry**: Asset availability varies by edition, so if an Asset extend fails
on a lean edition, that is the likely cause — add `allow_skip_if_unavailable:
true` there to match the others, or gate the task with a `when:` edition guard.
This bites only on lean editions that lack an Asset context — on editions where
Asset is provisioned the omission is harmless.

## Task sequence (extend → apply)

The typical order when standing up context configuration on an org:

1. **`extend_context_*`** (live, Connect/SObject REST) — establish the extended
   layer on each standard base first. Run via the **`extend_context_definitions`**
   flow.
2. **`apply_context_*` / `manage_context_definition`** (live) — apply this repo's
   additive plans (attributes, mappings, tags, traversal hydration) onto those
   bases. `prepare_rlm_org` runs `apply_context_approvals` itself (step 18); the feature flows run them where a plan belongs to that feature
   (`prepare_docgen`, `prepare_billing`, `prepare_prm`, `deploy_post_prm_pricing`,
   `prepare_approvals_pricing`, `prepare_constraints`); they also run standalone.
3. **No MDAPI path.** The `deploy_context_definitions` task was retired on 2026-10-28.
   Its files were pre-264 snapshots that would delete attributes 264 added if deployed
   (a definition deploys as one atomic unit); they now live, reference-only, in
   `docs/references/context-definitions/`. Activation state and
   default-mapping designation aren't packageable anyway, so an MDAPI deploy would
   still need a follow-up activation step.

## Activation & deactivation

- **`IsActive` is version-level.** One version active at a time; a version needs
  a **default mapping** to activate. Each extended definition exposes exactly one
  active `ContextDefinitionVersion`.
- **In-place by default — but the "insert vs modify/delete" split is per-endpoint,
  not universal.** `manage_context_definition` and `apply_context_*` run with
  `deactivate_before: false` (`rlm_context_service.py`); the broad rule holds —
  `RECORD_UPDATE_FAILED` "Cannot modify/delete an active context definition" fires
  on many modify/delete paths — but the actual per-URL behavior on an active
  version is more nuanced [Measured: 2026-12-24, 264, scratch]:

  | Op | Endpoint | On active |
  |---|---|---|
  | Insert new node/attr/tag/mapping-shell/node-mapping-shell | Connect POST children of definition | **Allowed** |
  | `IsTransient` PATCH | SObject REST PATCH `ContextAttribute` | **Blocked** — `RECORD_UPDATE_FAILED` |
  | `isDefault` / mapping metadata PATCH | Connect PATCH `context-definitions/{id}/context-mappings` | **Blocked** — `RECORD_UPDATE_FAILED`, except that sending `isDefault: true` again for the mapping that is the default already is accepted. On an inactive version, send `isDefault` every time: a PATCH of the default mapping without it clears the default |
  | Node-mappings PATCH (with partial children) | Connect PATCH `context-mappings/{id}/context-node-mappings` | **Allowed**; sibling rows left out of `contextAttributeMappings` are kept, on an active and an inactive version. ⚠ A row sent **without `hydrationDetails`** loses its own field binding, with HTTP 200 |
  | One attribute mapping, POST | Connect POST `context-node-mappings/{id}/context-attribute-mappings` | **Allowed**; siblings kept |
  | One attribute mapping, PATCH | Connect PATCH `context-node-mappings/{id}/context-attribute-mappings` | **Allowed** for the input name, or to add hydration to a row that has none (a row sent without `hydrationDetails` keeps its binding here). Cannot re-point a row bound to an SObject field: `INVALID_INPUT`; `isDeleteExistingHydrationDetail` is refused as an unrecognized field |
  | Re-point one SObject binding | SObject REST PATCH `ContextAttrHydrationDetail/{id}` (`QueryAttribute`) | **Allowed**; both ids kept. Then [clear the runtime schema cache](runtime-and-persistence.md#clearing-the-runtime-schema-cache) |
  | `MappedContextDefinition` PATCH | SObject REST PATCH `ContextNodeMapping` | **Allowed** (any direction) |
  | Traversal-hydration POST (`ContextAttributeMapping` + `ContextAttrHydrationDetail`) | SObject REST POST | **Allowed** |
  | Add tag POST | Connect POST `context-tags` | **Allowed** |
  | DELETE an attribute mapping or a node mapping | Connect, or SObject REST DELETE `ContextAttributeMapping/{id}`, `ContextNodeMapping/{id}` | **Allowed**; an SObject REST delete of a node mapping took its attribute mapping too |
  | Clear one binding | SObject REST DELETE `ContextAttrHydrationDetail/{id}` | **Allowed**; the attribute mapping stays, with no field |
  | DELETE a node, attribute, tag or context mapping | Connect or SObject REST | **Blocked** — `RECORD_UPDATE_FAILED` |
  | DELETE the definition | Connect DELETE `context-definitions/{id}` | **Blocked** — `DEPENDENCY_EXISTS` |

  Release 262 / API v67.0 was recorded as deleting the sibling rows that a
  node-mappings PATCH left out. 264 did not do that; no 262 org was available to
  repeat it. Payloads and errors: `docs/references/context-service-patch-shapes.md`.

  Practical rule: an *additive* plan (nodes/attrs/tags/mapping shells/traversal
  hydration/`MappedContextDefinition`) applies **in place on active** — this is
  what the build path relies on. A plan that flips `IsTransient` or re-points the
  default mapping needs deactivate-first (`deactivate_before: true` on the task,
  or `mutate_context.py --deactivate-first`). In a hand-written node-mappings PATCH,
  give every existing row you send its full `hydrationDetails`, or leave the row out.
  To add **one** attribute→field binding,
  `mutate_context.py --add-mapping <Node.Attr> <mapping> <sObjectField>` posts the
  `ContextAttributeMapping` + `ContextAttrHydrationDetail` pair via SObject REST
  (runs on active, never touches siblings), on a root or a child node. A
  node-mappings PATCH with one new row also bound a **root**-node attribute, with
  `mappedContextNodeId` left out [Measured: 2026-12-24, 264, scratch].
- **Deactivation takes the linked DPE definitions down with it.** Definitions linked for document transformations
  (`contextDefinitionTfrms`) become inactive, and activating the context again does not bring them back: deploy each one
  again. Deleting the context deletes them [Measured: 2026-12-27, 264, scratch]. `delete_context.py`, `mutate_context.py
  --deactivate-first`, `apply_context_plan.py --deactivate-before` and the CCI task name them first, in a preview too,
  and stop when the org does not list them. See
  [context-service-transforms.md](../../data-processing-engine/references/context-service-transforms.md#links).
- **Deactivation is blocked while an active consumer references the definition**
  — ExpressionSet, ContextRules, PricingActionParameters, or a decision table.
  The deactivate PATCH fails with **`RECORD_UPDATE_FAILED`**; a definition with
  no active consumer deactivates cleanly. **Only *active* consumers block** —
  deactivating (or unlinking) the consumer first unblocks the definition. The
  platform error never names the blocking record, but the **ExpressionSet** link
  *is* queryable (see *Debugging a blocked deactivation* below); the other
  consumer types have no enumerating query, so trace those by type.
  Deactivating a definition a **pricing procedure** uses **breaks that
  procedure** — unlink/deactivate consumers first, in dependency order.
- **Activation requires a default mapping.** A version will not flip active
  unless one `ContextMapping` is flagged `isDefault:true`; otherwise the
  `isActive:"true"` PATCH fails with **`DATA_MAPPING_NOT_FOUND`**. Set it with a
  `PATCH .../context-mappings {"contextMappings":[{"contextMappingId":…,
  "isDefault":"true","name":…}]}` **before** activating — this is what
  `ExtendStandardContext._update_context_mappings` does, and what the standalone
  `apply_context_plan.py --default-mapping <name>` / `_ensure_default_mapping`
  do in the create + activate flow. The designation is **not packageable** (must
  be set via API/UI after an MDAPI deploy).

### Debugging a blocked deactivation

When a deactivate fails, an active consumer still references the definition.
To find it, look at each consumer type (deep SOQL is out of scope here — start
with the likely one for your change):

- **ExpressionSet / pricing procedure** — the most common blocker, **and the one
  consumer link you can enumerate directly.** The join object
  `ExpressionSetDefinitionContextDefinition` (queryable on the **regular data
  API** — the Tooling API rejects it with `sObject type … is not supported`)
  lists every ES wired to a definition:

  ```bash
  sf data query --query "SELECT Id, ExpressionSetDefinitionId, ContextDefinitionId, ExecutableContextDefinition \
    FROM ExpressionSetDefinitionContextDefinition WHERE ContextDefinitionId='<11O…>'" --target-org <alias>
  ```

  A core definition like `RLM_SalesTransactionContext` is typically wired to
  **many** ES (≈9 on a built org — every pricing/DocGen procedure), so this is
  the usual reason a whole-definition deactivate is refused. See
  `skills/pricing-wiring/SKILL.md` and
  `skills/expression-sets/SKILL.md` for the procedure side.
- **ContextRules / decision table** — a decision table whose input maps to a
  context node, or ContextRules referencing it. No enumerating query — trace by
  type.
- **PricingActionParameters** — pricing actions that name the context. No
  enumerating query. What a pricing action is and where it is set up:
  `skills/pricing-setup/references/pricing-actions.md`.

Fix order: unlink/deactivate consumers in dependency order (consumer → context),
then deactivate the definition. Reactivate the definition before re-linking.

**Reversible ES detach/reattach recipe (live-verified v67.0).** When only an
`isTransient`/`remove-tag`/default-mapping edit needs a brief deactivation on a
core definition, detaching the ES links is faster and less disruptive than
deactivating each pricing procedure. The junction is `createable`/`deletable`
with two meaningful writable fields (`ExpressionSetDefinitionId`,
`ContextDefinitionId`; `ExecutableContextDefinition` is usually null), so the
round-trip fully restores the wiring:

1. **Back up** the links to a file: the query above with `--json > links.json`.
2. **Detach** — `sf data delete record --sobject ExpressionSetDefinitionContextDefinition --record-id <Id>`
   for each (count drops to 0 → definition is now deactivatable).
3. **Edit** — run `mutate_context.py --deactivate-first --reactivate --confirm`
   (or `delete_context.py … --confirm`); it now succeeds.
4. **Reattach** — `sf data create record --sobject ExpressionSetDefinitionContextDefinition
   --values "ExpressionSetDefinitionId=<9QA…> ContextDefinitionId=<11O…>"` for each backed-up link.
5. **Verify** — the reattached rows get **new junction Ids** (non-semantic; the
   ES↔context *mapping* is what matters), so verify by comparing the sorted set
   of `ExpressionSetDefinitionId`s against the backup, not the junction Ids.

**Test-target caveat:** for a round-trip that needs deactivation to undo (e.g. an
`--add-tag` you plan to `--remove-tag`), **don't pick a wired core definition**
like `RLM_SalesTransactionContext` — the remove will strand mid-cycle behind the
ES block. Use an unwired/clone definition, or plan the detach/reattach up front.

## Versioning

**The platform enforces exactly one `ContextDefinitionVersion` per
`ContextDefinition` — a 1:1 singleton, not 1:N.**  Attempting to insert a
second version via SObject REST returns `MAX_LIMIT_EXCEEDED: "Version already
exists for this Context Definition"`. *(Live-verified v67.0.)*

The MDAPI type *appears* 1-to-many (`ContextDefinitionVersions` child
relationship, `ContextDefinitionVersion[]` in the type definition), and
`IsActive` + `StartDate`/`EndDate` fields suggest multi-version history was
designed — but the platform **runtime constraint blocks it**. There is **no
`IsLatest` and no `Status` field**, so do not assert one.

**What mutations do:** activating or deactivating a definition **raises
`VersionNumber` by one, in place on the single version record**; it does *not* mint a
new version row. An edit that does not touch `isActive` leaves the number unchanged. A
plan run that ends by activating raised it by one, also on a version that was already
active [Measured: 2026-12-24, 264, scratch]. The record's `CreatedDate` precedes its `LastModifiedDate`;
the ID is stable across deactivate/reactivate/edit. Standard `__stdctx`
definitions expose **no queryable `ContextDefinitionVersion` rows** — only the
extended `RLM_*` layer does.

**Implication for code:** `contextDefinitionVersionList[0]` and an
`isActive`-preferring lookup always resolve to the same (only) version. Both
patterns are safe; the defensive `active_version()` helper exists for
forward-compatibility if the platform ever relaxes the singleton constraint,
but today they are equivalent.

There is **no "save as new version" verb** in the Connect API (public REST
reference lists only create/clone/extend, PATCH-by-id, and Upgrade); the only
version-crossing operation is Upgrade/Sync (below).

## Upgrade / Sync (across a release)

- `PATCH /services/data/v68.0/connect/context-definitions/upgrades` with
  `upgradeMode` ∈ **`Sync`** (merge platform changes, preserve custom artifacts),
  **`Preview`** (report only), **`Override`** (**destructive** — deletes custom
  artifacts, resets to the standard base). One definition at a time.
- **Prefer `Sync`.** Use `Preview` to see the delta first. Never run `Override`
  expecting it to be non-destructive.
- **262 upgrade note:** a **BillingContext duplicate-mapping cleanup** is
  required before Sync succeeds on the Billing context — resolve the duplicate
  mapping, then Sync.
- Sandbox → prod: validate the upgrade in a sandbox (Preview, then Sync), confirm
  consumers still resolve, then repeat in prod.

## Hydration, persistence & the mapping intents

A context definition is a **schema**; at runtime an engine (Pricing/BRE/DRO/
Billing) creates a **context instance** and moves data between the mapped
SObjects and the instance's attribute cache. Which direction the data flows is
governed by the mapping's **`intents`** (Connect `contextMappings[].intents`, a
`List<String>`; MDAPI `contextMappingIntents[].mappingIntent`, since v61) **and**
each attribute's **`fieldType`**:

| Intent | Direction | Meaning |
|--------|-----------|---------|
| **HYDRATION** | source → cache (read) | Run SOQL against the mapped SObject/field (honoring FLS) to **load** attribute values into the instance ("load cache from a data source"). |
| **PERSISTENCE** | cache → sink (write-back) | **Write** computed attribute values back out to the mapped SObject ("load the *sink objects* from cache"). The persist API takes a `targetMappingId` — the **same** mapping used for hydration — and commits the record tree via the **Composite Graph API** (`ALL_OR_NONE`). |
| **ASSOCIATION** | link | Link records/definitions **without** validating a DB relationship and **without hydrating** (the consuming service supplies hydration). The *most permissive* shape — the only intent that allows many-node→one-SObject and cross-node mappings. This is the intent on **cross-context / definition-to-definition** links (`SalesTransactionToAssetMapping`, `ContractToSalesTxnMapping`), which carry **zero node mappings**. |
| **TRANSLATION** | transform | Re-express a hydrated context through **another target mapping** (context→context / SObject-graph reshaping). Invoked via a `translate(contextId, mappingId)` operation, analogous to persist; runs in the SObject-graph persistence subsystem; SObject-mapping-only (not DMOs). |

**One binding record, two directions — there is NO separate persistence
structure.** `ContextAttrHydrationDetail` (`sObjectDomain` + `queryAttribute`) is
the **single** object that describes an attribute↔SObject.field binding, used for
**both** read and write. There is no `ContextAttrPersistenceDetail` /
`persistenceDetailList` — confirmed against the MDAPI `ContextDefinition` type and
the live GET (only `contextAttrHydrationDetailList` +
`contextAttrContextHydrationDetailList`, nothing persistence-specific). Persist
reuses the same bindings, run backward.

**Direction is gated by intent AND `fieldType`:**

| `fieldType` | On HYDRATION | On PERSISTENCE |
|-------------|--------------|----------------|
| `INPUT` | read into cache | — (never written) |
| `INPUTOUTPUT` | read into cache | written back |
| `OUTPUT` | — | written back (computed) |
| `AGGREGATE` | — | computed/rollup (not a plain field write) |

`isTransient: true` is **skipped on persist** regardless of `fieldType` (the
explicit per-attribute opt-out of write-back). `trace_context.py` classifies each
binding using exactly this table — `->` hydrate, `<-` persist, `<->` both.

- **The intent is a *gate*, not a config payload.** Adding/removing an intent
  enables/disables that operation for the mapping (a read-only context ships
  `intents:["HYDRATION"]`; adding `"PERSISTENCE"` is what enables the persist
  API). Multiple intents coexist — the 8 entity mappings on Sales Transaction
  carry all four; the 6 link mappings carry `["ASSOCIATION"]` only. The intent
  also gates which mapping *shapes* are legal at design time (ASSOCIATION allows
  many:1 / cross-node; PERSISTENCE and TRANSLATION are one-to-one only).
- **`writeThroughTags` is a *runtime* API, not a definition/mapping field**
  (`PATCH /connect/contexts/write-through-tags`, and an Apex
  `context.writeThroughTags(...)`). It writes attribute values **by tag name**
  into a live context instance. A context is read-only because its mapping
  **lacks the PERSISTENCE intent** — not because a `writeThroughTags` field is
  empty.
- **`ContextAttrHydrationDetail`** is the hydration query hop (≤1 per attribute
  mapping). Simple SOBJECT hydration is one detail (`sObjectDomain` +
  `queryAttribute`); a **relationship traversal** chains a parent detail → child
  detail (`parentDetailId`/`childDetails`). Plans build it via **SObject REST**; the
  `context-node-mappings` PATCH also took both hops of an existing two-hop row, with
  `childDetails` wrapped (see *Gotchas*).
- **Note — `mappedField` is empty on inherited/standard definitions.** The real
  source field on an attribute mapping lives in
  `contextAttrHydrationDetailList[].queryAttribute` (+ `sObjectDomain`), **not**
  in a `mappedField` column (which is blank on everything inherited from a
  standard base). Any field↔tag tooling must read the hydration detail; a join on
  `mappedField` returns zero rows. This is what `trace_context.py` and `_model.py`
  read.
- **A mapping to an SObject field that does not exist can look written** — the
  big gotcha. On a definition that extends a standard one, the inline Connect
  node-mapping PATCH returns success when the target `sObjectField` does not
  exist on the org. On 264 the hydration row is then stored and names the field,
  but the GET leaves it out; on v67.0, and once on 264, nothing was found stored.
  Either way the GET shows the attribute mapped with no hydration. On a definition
  made from nothing the same PATCH or POST is refused (`INSUFFICIENT_ACCESS`,
  "Cannot access field … of entity …"), and so is a `ContextAttrHydrationDetail`
  SObject-REST POST, the way a traversal's second hop is written
  (`UNKNOWN_EXCEPTION`) [Measured: 2026-12-28, 264, scratch].
  **Lesson:** a "hydration didn't take" failure is almost always a **missing
  field / build-order** problem. A field without field-level access is left out of
  the GET too, so ask the **Tooling API** for `EntityParticle`: it lists that
  field and the parts of an address; a plain query for `FieldDefinition` lists
  neither [Measured: 2026-12-28, 264, scratch].

## Gotchas

| Symptom | Cause | Fix |
|---------|-------|-----|
| `JSON_PARSER_ERROR` on create | `primaryDomainObject` / `primaryObject` in the create payload — **or** a bare-date `startDate` | Remove the domain-object key; make `startDate` an **xsd:dateTime** (`"2020-01-01T00:00:00.000Z"`), not `"2020-01-01"` |
| `DATA_MAPPING_NOT_FOUND` on activate | No mapping is flagged `isDefault:true` on the version | PATCH the default mapping before `isActive:"true"` (see *Activation & deactivation*); with the scripts, pass `--default-mapping <name>` or set `defaultMapping` in the plan |
| Hydration write "succeeds" but the GET shows no hydration | Mapped `sObjectField` does not exist on the org, or the user has no access to it | Deploy the field / fix build order; tell the two apart with `EntityParticle` in the Tooling API (see *Hydration, persistence & the mapping intents*). `manage_context_definition` and `apply_context_plan.py` fail when the field does not exist, and name it; a direct request does not |
| New field binds but the Connect GET / Setup picker shows no field (`contextAttrHydrationDetailList: []`) | **Running user lacks FLS on the mapped field.** The binding is stored; the Connect GET honors FLS and leaves it out [Measured: 2026-12-24, 264, scratch]. A deactivate/activate cycle does not change that | Grant read on the field: the GET shows the binding with no definition change. `trace_context.py` and `describe_context.py` read the stored rows too and mark such a binding "(stored; not shown by the Connect GET)". Never re-send a row as the GET shows it: that clears the hidden binding. The apply scripts and the CCI task leave it out and name it in a warning. At run time the user's access counts too: a context instance hydrated the field's value for a user with access and left it empty for the same user without [Measured: 2026-12-24, 264, scratch]. Whether pricing or another engine reads it the same way is not measured |
| `apply_context_plan.py --verify` reports "missing hydration detail" | Verify flags a matched SOBJECT rule that names `sObjectField`/`childSObjectField` while the attribute mapping has no stored binding (one the GET leaves out counts as bound), and a CONTEXT rule whose row has no context source; input-only rules are exempt [Repo: skills/context-service/scripts/context_service/_payload.py, <skill_dir>/scripts/apply_context_plan.py] | Re-send the field or apply traversal hydration via SObject REST. Setting `sObjectField` on a shipped Order rule on an active definition wrote the detail and verify passed; mapping to `Order.Name` was refused ("Many-to-one mapping isn't allowed") [Measured: 2026-11-30, 264, fresh default scratch build]. [Open: rerun verify with the plan that first reported it; control: the shipped plan, which passes] |
| Hydration disappears after a PATCH that returned 200 | The row was sent without `hydrationDetails` on the `context-node-mappings` PATCH, for `SOBJECT` and `CONTEXT` rows alike [Measured: 2026-12-24, 264, scratch] | Re-send the row with its full `hydrationDetails` and its `contextAttributeMappingId`; next time leave the row out of the body |
| `MappedContextDefinition` is empty after a node mapping was added | The Connect POST refuses the property and leaves the field empty. The GET shows one node mapping's value for the whole context mapping, so it can look set [Measured: 2026-12-24, 264, scratch] | Read `ContextNodeMapping.MappedContextDefinition` with SOQL and set it via **SObject REST**. The apply does both; a rerun of the plan repairs an org that has the gap |
| The second hop of a relationship traversal is gone after a PATCH that succeeded | The row was sent to `context-node-mappings` with its first hop only [Measured: 2026-12-24, 264, scratch] | Restore it with an SObject REST POST of the second `ContextAttrHydrationDetail` (`ContextAttributeMappingId`, `ObjectName`, `QueryAttribute`, `ParentHydrationDetailId`). Next time send `childDetails` too, or leave the row out of the body |
| Relationship traversal rejected on PATCH (`JSON_PARSER_ERROR`) | `childDetails` was sent as a plain list or one object. The `context-node-mappings` PATCH takes a second hop only in the wrapped form, tried on rows that already had both hops; the `context-mappings` PATCH was not tried [Measured: 2026-12-24, 264, scratch] | Wrap it: `"childDetails": {"contextAttrHydrationDetails": [{"sObjectDomain": …, "queryAttribute": …}]}`. In a plan use `childSObject`/`childSObjectField`, applied through **SObject REST** |
| `INVALID_INPUT` "cannot have both SObject and Context hydration infos" | One **context mapping** cannot mix `SOBJECT` and `CONTEXT` hydration; the error names the context mapping, not one node mapping [Measured: 2026-12-24, 264, scratch] | Put the two kinds in separate context mappings |
| `INVALID_INPUT` "can only have one ContextSObjectHydrationInfo object" | A granular `context-attribute-mappings` PATCH sent hydration for a row already bound to an SObject field, whether a new field or the same one [Measured: 2026-12-24, 264, scratch] | Same field: leave `hydrationDetails` out; this PATCH keeps the binding. New field: SObject REST PATCH of that row's `ContextAttrHydrationDetail` (`QueryAttribute`), or a node-mappings PATCH of that one row with its full hydration; then [clear the runtime schema cache](runtime-and-persistence.md#clearing-the-runtime-schema-cache) |
| SOQL on `ContextAttrHydrationDetail` returns no rows, but the binding exists | A listing or filtered query on that object returns nothing, `WHERE Id = …` included, while `COUNT(Id)` counts the row [Measured: 2026-12-24, 264, scratch] | Query the parent with a child subquery: `SELECT Id, (SELECT ObjectName, QueryAttribute, ParentHydrationDetailId FROM ContextAttrHydrationDetails) FROM ContextAttributeMapping WHERE …`. It also returns what the Connect GET leaves out |
| Deactivate fails | An active consumer (ExpressionSet/ContextRules/PricingActionParameters/DecisionTable) references it | Unlink/deactivate consumers first |
| Pricing procedure breaks | Its context definition was deactivated | Reactivate; don't deactivate a consumed definition |
| **`RECORD_UPDATE_FAILED` "Cannot modify/delete an active context definition"** on a delete **or an in-place edit** | **The version is active** AND the endpoint enforces the block. **BLOCKED on active** — Connect PATCH `context-definitions/{id}/context-mappings` (`isDefault`/`description`), SObject REST PATCH `ContextAttribute` (`IsTransient`), and Connect or SObject REST DELETE of a node, attribute, tag or context mapping. **NOT blocked on active** — Connect POST children (nodes/attrs/tags/mapping shells), SObject REST PATCH `ContextNodeMapping` (`MappedContextDefinition`), SObject REST POST `ContextAttributeMapping`+`ContextAttrHydrationDetail` (traversal), and Connect or SObject REST DELETE of an attribute mapping or a node mapping [Measured: 2026-12-24, 264, scratch] | **Deactivate first, then edit/delete.** `delete_context.py --deactivate-first` (delete) or `mutate_context.py --deactivate-first --reactivate` (edit) does this in one run; `manage_context_definition -o deactivate_before true` for a plan that edits existing artifacts. See the matrix in *Activation & deactivation* above for the full per-endpoint picture |
| Sibling `ContextAttributeMapping` rows are gone after a node-mappings PATCH that returned `isSuccess:true` | Recorded on 262 / v67.0 for Connect PATCH `context-mappings/{id}/context-node-mappings`, as a delete of the rows the body left out. Not reproduced on 264, on an active or an inactive version [Measured: 2026-12-24, 264, scratch] | On an org where it happens, re-emit every existing custom row with its hydration, or add a single binding with `mutate_context.py --add-mapping` (SObject REST POST pair, never touches siblings) or a POST to the granular `context-attribute-mappings` endpoint |
| `TransactionType` mapping change ignored | Inherited from the standard base; the task skips it | Leave it; it comes from the base |
| Orphan definition after a failed create | Payload-create has **no full rollback** on partial failure | Inspect with `describe_context.py`; delete/clean up the orphan before retrying |
| Context tag rejected / collides | A tag equals a decision table's label/API name | Rename the tag |
| **`DUPLICATE_VALUE` "Tag name already exists for this definition"** on a tag POST | **Tag names are unique per *definition*, not per attribute** (live-verified v67.0) — the same name cannot be used on two different attributes, even as an intended shared alias | Pick a distinct name. (A bare tag name is therefore a globally unambiguous handle for an ES; that 1:1 name→attribute map is the whole point) |
| Definition `name` rejected | Spaces / special chars in `name` | Alphanumeric `name`; use a separate DisplayName |
| **`INVALID_API_INPUT` "the custom artifact name … must have an '\_\_c' suffix in an extended context definition"** at INSERT (POST of a node/attribute/tag on an extended base) | The `__c` suffix is **platform-enforced at creation on a standard/extended base**, not just a downstream/naming nicety — a suffix-less custom artifact is **rejected outright** | Add `__c` to the custom artifact name. The offline validator errors on this for non-create plans, so it is caught before you hit the API |

## See also

- `data-model-and-api.md` — object model, enums, endpoint split, plan format,
  limits, MDAPI.
- `SKILL.md` — Quick Rules, DO NOT, task/script routing.
- `docs/references/context-service-utility.md` — `manage_context_definition`
  options.

## Measured behaviors from VOC rounds (264)

`[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]` unless noted.

- **FLS-withheld fields are invisible to the data API.** Before binding a field, check it with a
  Tooling API `FieldDefinition` query (the data API describe omits fields the user cannot see).
  A script for this does not exist yet.
- **Stale binding after a late field.** Adding the field after the mapping existed: a redeploy
  fixes the Connect GET but not runtime. Deactivate then activate the definition. An existing binding pointed at
  another field: [clear the mapping's runtime schema cache](runtime-and-persistence.md#clearing-the-runtime-schema-cache).
- **SOQL on `ContextAttrHydrationDetail` is unreliable**, a filter on `Id` included; read
  `sobjects/ContextAttrHydrationDetail/{id}`, or the child subquery on `ContextAttributeMapping`
  (*Gotchas*) [Measured: 2026-12-24, 264, scratch].
- **Source needs API 68.0** for a `ContextDefinition` that sets `localizationDisabled`.
- **PICKLIST attributes are insert-only**, and a many-to-one mapping (several attributes bound to
  one field) is refused.
- **Extended attributes carry the `__c` suffix.** The recorded form of the parent
  `QueryAttribute` in traversal hydration is the relationship name (`Account`). 264 stored the ID field (`AccountId`)
  there too; run-time hydration through it was not measured.
- **A procedure that writes a context attribute with no field binding on the mapping in use fails
  the whole pricing call** with the generic "couldn't fetch the data for <context> context
  definition" `UNKNOWN_EXCEPTION`. Bind the attribute on every mapping the procedure runs on.
- **Browse Catalogs writes no catalog or category** into the context; the place-sales-transaction
  call is the extension point.
- **LMS `valueChanged`** takes a list payload built from `ContextFields` plus `fieldName`; the key
  must be the `productKey` array.
