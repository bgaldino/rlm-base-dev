# Expression Set Programmatic Management — Reference

> **Release 264 / API v68.0** (endpoint versions). **Behavior below was
> live-verified on Release 262 / API v67.0 and has not been re-verified on 264,
> except where a row or paragraph is tagged `[Measured: ... 264.15 ...]`.**
> Setup/admin reference for programmatically
> managing BRE Expression Sets / pricing procedures — **not** a runtime business
> API. Companion to `tasks/rlm_expression_set_connect.py` (the Connect CRUD
> tasks), `skills/expression-sets/scripts/expression_sets/_schema.py` (the
> pre-flight validator), and the link index `docs/salesforce/262/dev-guide/expression-set-business-apis-links.md`.
> The Expression Sets skill (`skills/expression-sets/SKILL.md`) is the
> task-level entry point; this file is the exhaustive detail behind it. For where
> Expression Set CRUD fits into the **pricing** layering model, see
> `skills/pricing-wiring/SKILL.md`.
>
> Scope: programmatically reading and mutating pricing procedures during org
> setup/configuration. Two paths are available and both handle nested
> procedures: the **Connect API** for runtime/programmatic edits, and the
> **Metadata API** for source-controlled authoring. Use the verification
> checklist at the end before applying Connect mutations to a real target.

## Supported Management Paths

- **Connect API — full CRUD on expression sets, including nested pricing
  procedures.** GET (export), POST (create), PATCH (replace / declarative
  overlay), DELETE.
- **Mutations must normalize HTML entities first.** Connect GET escapes
  JSON-in-string values (`customElement.parameters[].value`,
  `advancedCondition.criteria[].value`, formula text) as `&quot;`/`&#39;`. The
  engine rejects those entities on input, so the mutation tasks `html.unescape`
  the payload before the Connect call (`normalize_html_entities`, default
  `true`). See [HTML-entity normalization](#html-entity-normalization).
- **Metadata API — source-controlled authoring.** Edit `expressionSetDefinition`
  metadata and deploy it (`cumulusci.tasks.salesforce.Deploy`). This is how all
  shipped procedures get into the org and gives specific, actionable
  validation errors. See [Metadata API authoring](#metadata-api-authoring).
- **Pre-flight schema validation**
  (`skills/expression-sets/scripts/expression_sets/_schema.py`) runs before any Connect call, so a malformed payload fails locally with an actionable
  message. It also warns when a value still carries un-normalized HTML entities.
- **Choose by use case:** Connect for runtime/programmatic edits; Metadata for
  changes that should live in git. The step/param/variable shapes are identical
  between the two representations, so a step authored once works for both.

---

## The CCI tasks

| Task | Verb | Notes |
|---|---|---|
| `export_expression_set` | GET | Export a definition to JSON (export/inspect). |
| `import_expression_set` | POST (create) / PATCH (replace) | Create a new ES or replace an existing one. Handles nested graphs. |
| `apply_expression_set_overlay` | declarative PATCH | Add/remove/update/reorder steps & variables with a deactivate→modify→reactivate lifecycle. Handles nested graphs. |
| `delete_expression_set` | DELETE (whole) / sObject DELETE (one version) | Destructive — requires `confirm: true`. |
| `validate_expression_set` | — (org-less) | Run the pre-flight validator standalone on a definition or overlay JSON. |

The mutation tasks (`import`, `apply_expression_set_overlay`) run the schema pre-flight (pass
`skip_validation: true` to bypass) and HTML-unescape the payload immediately
before the Connect call (`normalize_html_entities`, default `true`).

---

## Object / ID model

| Object | Key prefix | Role |
|---|---|---|
| `ExpressionSetDefinition` | `9QA` | Design-time definition; `DeveloperName` = the api name passed to tasks. |
| `ExpressionSet` (runtime) | `9QL` | **The `{id}` the Connect path expects.** |
| `ExpressionSetVersion` (runtime) | `9QM` | Carries `IsActive` (the activation toggle) + `ApiName`. sObject-deletable. |
| `ExpressionSetDefinitionVersion` | `9QB` | **Tooling object.** `FullName` + `Metadata` — the version-authoring route. |
| `ContextDefinition` | `11O` | Referenced by `{id, name}` (e.g. `RLM_SalesTransactionContext`). |
| `DecisionTable` | `0lD` | Expression-set dependency. |
| `ProcedurePlanOption` → `ProcedurePlanDefinitionVersion` | — | A procedure plan referencing the ES. An active plan version did not block the ES version's deactivation or a Connect PATCH [Measured: 2026-12-20, 264, ent-r0 harness build, disposable sets and plan]; the toolkit still deactivates the plan version first by default (the cascade). It locks Metadata deploys of the set [Repo]; the lock is stated once in [`operations-and-troubleshooting.md`](../../skills/pricing-procedures/references/operations-and-troubleshooting.md) section 2. |

**Resolution SOQL** (`ExpressionSetConnectBase`):
- api name → runtime expression set:
  `SELECT Id FROM ExpressionSet WHERE ExpressionSetDefinition.DeveloperName = '…'`
- runtime expression set → version (source of truth for identity / `IsActive`):
  `SELECT Id, ApiName, IsActive, VersionNumber FROM ExpressionSetVersion WHERE ExpressionSetId = '<ExpressionSetId>' ORDER BY IsActive DESC, VersionNumber DESC`
- referencing plans:
  `SELECT Id, ProcedurePlanSection.ProcedurePlanVersionId FROM ProcedurePlanOption WHERE ExpressionSetDefinitionId = '<ExpressionSetDefinitionId>'`
- runtime version → Tooling `ExpressionSetDefinitionVersion` (9QB, for label read/write):
  `SELECT Id, DeveloperName, VersionNumber FROM ExpressionSetDefinitionVersion WHERE ExpressionSetDefinitionId = '<9QA>' [AND VersionNumber = N]`

> ⚠ **9QB resolution — use the STABLE key.** At rest, `9QB.DeveloperName == 9QM.ApiName`, so a
> label read can find the ESDV by ApiName. But a **Connect full-graph PATCH rewrites the ESDV
> `DeveloperName` in place** (live-verified 262/v67.0 — after an overlay apply, the same 9QB Id
> returned under an *unrelated* `DeveloperName`, so a lookup by ApiName got 0 rows and label
> auto-restore silently no-op'd). The stable identifiers are `9QM.ApiName`,
> `9QM.ExpressionSetDefinitionId`, and `9QB.ExpressionSetDefinitionId` (→ 9QA). Any path that
> resolves the 9QB **right after a Connect mutation** (label auto-restore, relabel of a
> just-imported set) MUST query `ExpressionSetDefinitionId [+ VersionNumber]`, not `DeveloperName`.
> `skills/expression-sets/scripts/expression_sets/_tooling.resolve_esdv(es_def_id=…, version_number=…)` is the stable path.

---

## Connect mutation lifecycle

The tasks encapsulate these rules; they matter when reading the code or
debugging a run.

1. **An enabled version cannot be modified or deleted.** A mutation runs
   **deactivate → PATCH → reactivate**.
2. **Reactivation is explicit.** The CCI task sends `enabled: false` in the
   full-graph PATCH, restores readable step labels while the version is inactive,
   then activates once. `_set_version_active` still checks `IsActive` to avoid
   a redundant update if another path already activated the version.
3. **PATCH is not atomic.** A failed (400) PATCH still commits the parts it
   accepted, so on failure the task **leaves the version deactivated** and raises
   loudly rather than re-enabling a half-mutated procedure. Once it has confirmed
   the version is off, it reactivates the procedure plans it cascaded off (an
   inactive plan silently skips its procedures; an active plan over an inactive
   version fails loudly). The plans stay off when `activate_after` is false, or
   when the version can't be confirmed off (the tool assumes a failed PATCH
   might leave the version half-written or active, a precaution that was not traced;
   an active plan routing pricing to it is [inferred]). It gives
   a restore command for each record the run left inactive, except a version a
   failed PATCH may have half-written, which must be re-imported first (other
   inactive plan versions are listed for inspection only).
4. **Version `id` handling differs by verb.** A PATCH (replace) body **must keep**
   the version-level `id` (from the `ExpressionSetVersion` sObject) so the server
   matches the version in place. A POST (create) of a new ES **must omit** the
   version `id`.
5. **Top-level `id`/`error` are output-only** and stripped before any
   PATCH/POST.
6. **Procedure-plan cascade.** If a procedure plan references the ES, its
   `ProcedurePlanDefinitionVersion` is deactivated before the ES version, then
   reactivated after. This is the toolkit's default, not a platform requirement on
   this route (see the `ProcedurePlanOption` row above); `--no-cascade` leaves the
   plans alone.

---

## <a name="html-entity-normalization"></a>HTML-entity normalization

Connect GET escapes JSON-in-string values as `&quot;`/`&#39;` — e.g. a
`customElement.parameters[].value` comes back as `"{&quot;whereConditions&quot;:[]}"`
and an `advancedCondition.criteria[].value` as `"&#39;Evergreen&#39;"`.
`json.loads` returns those entity characters verbatim, so sending an
un-normalized payload back delivers literal `&quot;` to the engine's value
sub-parser, which rejects it.

**The mutation tasks `html.unescape` every string leaf before the Connect call**
(`_normalize_html_entities` / `_unescape_value`, toggled by
`normalize_html_entities`, default `true`). `html.unescape()` is the exact
inverse of one escape pass and a no-op on entity-free strings, so the recursive
walk is safe (the data contains no `&amp;`, so there is no double-escaping to
worry about).

**Why the Metadata API needs no equivalent step:** the shipped
`expressionSetDefinition` XML carries the *same* entities, but in XML `&quot;`/
`&apos;` are an entity layer the XML parser decodes (→ `"`/`'`) before the engine
sees the value. JSON has no such layer, so the Connect path unescapes explicitly.
The validator (`skills/expression-sets/scripts/expression_sets/_schema.py`) emits a **warning** when a value
still contains HTML entities, flagging raw GET output before it reaches the org.

---

## POST-create vs. PATCH-replace

Both round-trip nested graphs; a few fields are handled differently:

| Concern | PATCH (replace existing) | POST (create new) |
|---|---|---|
| Version `id` | **Keep** (matches version in place) | **Omit** |
| `contextDefinitions[].id` | n/a | **Keep** — needed so context-node parameter data types resolve (omitting it yields `Specify a valid data type for the … variable`) |
| `resourceInitializationType` | Must equal the stored value (immutable — see below) | Set correctly up front (`Default` is common); cannot be changed later |
| `usageType` | unchanged | Set correctly (`DefaultPricing` for pricing, `Bre` for BRE); a wrong value (e.g. `sample`) means the ES won't surface in product UIs or be invocable |

---

## Known errors & conditions

A reference for the errors a mutation can surface and what each means. The tasks
handle the first three automatically.

| Error / condition | Meaning | Resolution |
|---|---|---|
| `An enabled Expression Set Version cannot be updated/deleted.` | The version is active; Connect won't modify or delete an active version. | Deactivate first (the tasks do this). |
| `INVALID_INPUT: An expression set version with the name <label> exists in this expression set. Specify a unique version name and try again.` on a replace PATCH | The set has several versions and the PATCH would give a version a label another version already carries: the payload's version was rebound onto a different version (a 264 org: payload `_V1`, target the executing v4; it partially applied before failing), or another version shares the target's label — measured on 264 (2026-11-24) even for a one-version payload aimed at the target; or an overlay sends every version and its GET returns one name for two of them (measured on 264, 2026-11-25, also after an sObject update had made their `Name` values differ). An import payload with the target first and the other version renamed failed instead with `duplicate value found: CalculationProcedureId`. | Both importers refuse every multi-version shape except a one-version payload for the targeted version whose label no other version shares, and both overlay surfaces refuse versions whose names are not unique, before any write. Edit one version with `skills/expression-sets/scripts/set_step_formula.py`; see the expression-sets skill → *Multi-version orgs*. |
| `The resourceInitializationType is set to null and cannot be changed.` | `ExpressionSet.ResourceInitializationType` is **immutable once set**, and the PATCH body's value must equal the stored value. GET reports `Off` even when the stored sObject field is `null` (common on seeded procedures), so copying GET output sends `Off` against a stored `null`. | Align the stored field once before PATCH (`_ensure_resource_initialization_type`). For a new ES, set it correctly at create time. *(Immutability observed empirically on 262.)* |
| `Specify a valid formula … Syntax error. Found '&'` (flat) / `INVALID_INPUT: Error processing JSON` (nested) | HTML-escaped values (`&quot;`/`&#39;`) reached the engine's value parser. The nested case surfaces as an opaque "Error processing JSON" because the failure is in a deeper parse path. | Normalize entities before sending (`normalize_html_entities`, default on). |
| `Specify a valid data type for the … variable` (on POST create) | A context-node parameter's data type can't resolve because `contextDefinitions[].id` was omitted from a create payload. | Keep `contextDefinitions[].id` on a POST. |
| `INVALID_ID_FIELD: Invalid identifier: 9QL…` (dependencies endpoint) | The dependencies endpoint expects an `ExpressionSetVersion` id (`9QM`), not an `ExpressionSet` id (`9QL`). | Call `/version/{9QM…}/dependencies`. |
| Transient version-apiName divergence | GET can briefly serve a stale clone version apiName disagreeing with the `ExpressionSetVersion` sObject (eventual-consistency in the GET serializer; not persistent). | Identity is resolved from the sObject (source of truth); `_check_version_name_consistency` logs a warning if GET disagrees. Re-GET / toggle activation until aligned. |
| Semantic rule-builder errors, e.g. `Select list filter as the first element in list group` | The step graph is genuinely invalid (ordering/shape). | Fix the graph; these messages are specific. The Metadata API surfaces the same class of message on deploy. |
| `FIELD_INTEGRITY_EXCEPTION` on a Tooling `Metadata` PATCH that appends a step | Appending a step to an existing version via Tooling PATCH is unreliable. | Prefer create-with-content (a new `ExpressionSetDefinitionVersion`) or the Metadata API deploy. |
| `INVALID_ID_FIELD: LatestVersionSnapshotId not found for expressionSetDefinitionId …` on a **Tooling `Metadata` PATCH** only | The version is **active**; the Tooling `Metadata` PATCH (used to set step `label`s) is rejected and does **not** persist, mirroring the Connect active-version guard. | Deactivate the `ExpressionSetVersion` first (`PATCH sobjects/ExpressionSetVersion/{9QM} {"IsActive":false}`), PATCH the `Metadata`, then reactivate. See [Step names vs. labels](#step-names-vs-labels). |
| `You can't update the expression set version … because it's active. Deactivate it and try again.` on a **Metadata deploy** | The package carries an `Active` version edited, or `Inactive` on its own. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] | Do not edit a live version: deploy a new version `Active` at a higher unique `<rank>` (cutover), or deactivate the version by record update first, which leaves a single-version set with no active version until the redeploy (use the fallback in the linked section, on a set that serves no traffic). See [`metadata-vs-connect.md`](../../skills/expression-sets/references/metadata-vs-connect.md) → *Activating a new version by deploy*. |
| `LatestVersionSnapshotId not found for expressionSetDefinitionId: … and expressionSetDefinitionVersionId: …` on a **Metadata deploy** | The package carries V1 `Inactive` together with a new V2 `Active` while V1 is active. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] | Do the cutover instead: V1 untouched, V2 `Active` at a higher unique Rank. |
| `Assign a unique rank to expression set version … and try again.` on a **Metadata deploy** | The new `Active` version's `<rank>` is already used by an enabled version. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] | Use a higher unused Rank. |
| `You can't update the usageSubtype. Change the usageSubtype to RevenueCloud and try again.` on a **Metadata deploy** | The definition omits `<usageSubtype>` (or sets another value [inferred]). [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] | Carry the definition's existing `<usageSubtype>RevenueCloud</usageSubtype>`. |
| `couldn't update the value in the Usage Subtype because the expression set has one or more active versions` on a **Metadata deploy** | Logged on 264.15.3 for an edited active version alone and for a Rank already in use; not reproduced on 264.15.6. [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build] | Treat it as an active-version or Rank conflict and apply the fixes above. |
| `JSON_PARSER_ERROR: Unrecognized field "label"` on a Connect POST/PATCH | The Connect `ExpressionSetInputRepresentation` has **no** `label` field (like `developerName` / top-level `id`, it is rejected on input). | Never send `label` to Connect. Set labels only via the Tooling `Metadata` path. See [Step names vs. labels](#step-names-vs-labels). |
| `INVALID_INPUT: Enter an API Name … Spaces and consecutive underscores aren't allowed.` on a Connect POST/PATCH | A step `name` contained spaces; `name` is validated as an API Name (it is the `parentStep` foreign key). | Keep `name` identifier-safe (underscores are the only legal separator); put the human-readable text in `label` via Tooling. See [Step names vs. labels](#step-names-vs-labels). |
| `INVALID_INPUT: A context variable with the name '<Name>' already exists.` on a Connect POST/PATCH | A step's **output** variable was declared **twice** — implicitly by the step's own output param (`section-N-output` / `formula-section-N-output`) *and* again in `addVariables`. A step output is materialized implicitly; listing it in `addVariables` double-registers it. | `addVariables` is for **input** version variables only (Constants the new steps consume). Never list a step output there. `validate_overlay` catches the output of an added step at authoring time, and the check against the target version that of a step already there. [Measured: 2026-12-27, 264, scratch, for the output of an existing step] |
| `INVALID_INPUT: Specify a valid data type for the section-0-output variable.` on a Connect PATCH | An `AssignmentElement` step writes to a name that is no context tag. Declaring the name in `addVariables` does not help: as a `Variable` it is refused with `Select either a context tag or constant`. [Measured: 2026-12-27, 264, scratch] | Write to a context tag of the bound context definition. |
| `INVALID_INPUT: You can add the Discount Distribution Service element only before the Rounding Rules and Aggregate elements …` on a Connect POST/PATCH | **Misleading — it names DDS, but the trigger is any step other than Aggregate Price or Rounding Values ordered *after* the DDS step** (typically a `FormulaBasedPricing` step appended after the aggregates). The check runs only when the procedure has a DDS. In a DDS procedure, a top-level formula *before* DDS is accepted but reads stale, pre-reprice aggregate operands, so a header-scope formula on aggregate outputs has no slot that is both accepted and fed fresh values. | Don't add a trailing formula step on top of aggregates. Compute the value with an earlier aggregate/derivation step, or with a Salesforce formula field on the record. See `skills/pricing-procedures/references/procedure-anatomy-and-ordering.md` → *Rule 1*. |

> A real mutation failure can still be reported as an opaque server error by the
> PATCH/POST handler, so when a failure is opaque, **bisect the
> payload** — POST/Tooling *validation* messages are more specific than a PATCH's
> generic response. PATCH/CREATE/DELETE require
> `InteractionCalculation.userHasInteractionCalculationAdminAccess` (GET needs
> only user-level access); confirm the running user has it.

---

## Verified schema (OAS-confirmed)

Sourced from the generated Connect API OpenAPI spec (the closest published spec
to v67.0) and cross-checked against seeded procedure exports. These are the
enums the validator enforces.

**Top-level** (`ExpressionSetInputRepresentation`): `apiName`, `name`,
`description`, `usageType`, `interfaceSourceType`, `resourceInitializationType`,
`executionMode` (`Cloud|Local`), `executionScale` (`High|Low`), `usageSubtype`,
`contextDefinitions[]` (`{id, name}`), `versions[]`. Output-only: `id`, `error`.

- `interfaceSourceType` (complete enum, 11): `Constraint`, `DiscoveryProcedure`,
  `EventOrchestration`, `GpaCalculationProcedure`, `IntelligentDecisionStudio`,
  `ItServiceManagement`, `PricingProcedure`, `QualificationProcedure`,
  `RatingDiscoveryProcedure`, `RatingProcedure`, `Sample`. This field lives on the
  **runtime `ExpressionSet` object** (not tooling `ExpressionSetDefinition`).
  Revenue Cloud uses six of them — see the Revenue-Cloud taxonomy below.
- `resourceInitializationType`: `Default`, `Off`.

### Revenue Cloud `interfaceSourceType` taxonomy

Grounded against a live RLM org
(`SELECT InterfaceSourceType, UsageType, COUNT(Id) FROM ExpressionSet GROUP BY …`
on Release 262) and the dev-guide/Help snapshots. Only the first six are
Revenue Cloud.

| `interfaceSourceType` | Live `usageType` | Purpose | Shipped RC example(s) | Authoring model |
|---|---|---|---|---|
| `PricingProcedure` | `DefaultPricing` | Pricing waterfall (list → discounts → net) on repricing | `RLM_DefaultPricingProcedure`, `RLM_ProductDiscoveryPricingProcedure`, `RLM_PRM_DISTI_Pricing_Procedure`, `RLM_Price_Distribution_Procedure`, `RLM_Revenue_Management_Recalc_Procedure` | Step graph |
| `DiscoveryProcedure` | `PricingDiscovery` | Product Discovery pricing (pre-quote browse/add) | `RLM_DefaultPricingDiscoveryProcedure`, `Salesforce_Pricing_Discovery_Procedure` | Step graph |
| `RatingProcedure` | `DefaultRating` | Usage/consumption rating | `RLM_DefaultRatingProcedure`, `Negotiable_Rating_Procedure` | Step graph |
| `RatingDiscoveryProcedure` | `RatingDiscovery` | Rating discovery (discovery-phase rating) | `RLM_DefaultRatingDiscoveryProcedure` | Step graph |
| `QualificationProcedure` | `ProductQualification` | Product (dis)qualification / eligibility gating | `RLM_ProductDiscoveryQualificationProcedure` | Step graph |
| `Constraint` | `Constraint` | Product Configurator constraint rules (GA 262) | *(constraint models, not `expressionSetDefinition` step XML)* | **CML** (not a step graph) |

**`Constraint` is CML-based.** It surfaces in the same `ExpressionSet` enum but
is authored in Constraint Modeling Language via the
Configurator Constraint Builder / CML editor — the `steps[]`/`parentStep` model
and Connect-overlay tooling documented here **do not apply** to it. See the
`cml-*` dev-guide articles and the Configurator Help suite. Deep CML coverage is
out of scope for this reference.

**Not Revenue Cloud** (engine-supported, other clouds/verticals):
`EventOrchestration`, `GpaCalculationProcedure`, `IntelligentDecisionStudio`,
`ItServiceManagement`. **`Sample`** is a dev-guide placeholder (the "Declarative
Metadata Sample Definition" example) with 0 live instances — not a real RC type.

**Version** (`ExpressionSetVersionRepresentation`): `id` (**keep for PATCH**),
`apiName`, `name`, `description`, `versionNumber`, `rank`, `decimalScale`,
`enabled`, `startDate`, `endDate`, `showExplExternally`, `steps[]`, `variables[]`.

**Step** (`ExpressionSetVersionStepRepresentation`): `name`, `sequenceNumber`,
`stepType`, `actionType`, `parentStep` (**by name**), `resultIncluded`,
`description`, `customElement`, `assignment`, `conditionExpression`,
`subExpression`, `advancedCondition`, `aggregation`, `lookupTable`,
`hasNestedExplainability`, the three `*ExplainerTemplate`/`*MessageTokenMappings`
pairs, and the `should*` flags. **No `id`/`uniqueIdentifier` on steps.**

- `stepType` (complete, 9): `AdvancedCondition`, `AdvancedListFilter`, `Branch`,
  `BusinessKnowledgeModel`, `Condition`, `DefaultPath`, `ListFilter`, `ListGroup`,
  `SubExpression`.
- `actionType` (`BusinessKnowledgeModelEnumRepresentation`): **~130 values**, so
  the validator treats unknown values as a *warning*, not an error. Pricing-
  relevant ones include `PricingSettings`, `AssignmentElement`,
  `DiscountDistributionService`, `BreakdownLineMapping` (← Map Line Item),
  `ListPrice`, `DerivedPricing`, `PriceRevision`, `Proration`, `ManualDiscount`,
  `VolumeDiscount`, `AttributeDiscount`, `BundleDiscount`, `FormulaBasedPricing`,
  `SubscriptionPricing`, `GroupingAndAggregatePricing`.

**customElement.parameter** (`ExpressionSetCustomElementParameterRepresentation`):
`name`, `type`, `value`, `input`, `output`.
- `type` (complete, 5): `Formula`, `Literal`, `Lookup`, `Parameter`, `PickList`.

**Variable** (`ExpressionSetVersionVariableRepresentation`): `name`, `dataType`,
`type`, `collection`, `decimalPlaces`, `description`, `input`, `output`, `value`,
`lookupName`, `lookupType`, `objectName`, `resultStep`.
- `dataType` (complete, 14): `ActionOutput`, `Boolean`, `Context`, `ContextNode`,
  `Currency`, `Date`, `DateTime`, `DecisionMatrix`, `DecisionTable`, `Numeric`,
  `Percent`, `Sobject`, `SubExpression`, `Text`. **(NOT Number/Decimal/Double.)**
- `type` (5): `Constant`, `Formula`, `LocalListVariable`, `LocalNode`, `Variable`.
- `lookupType` (3): `DecisionMatrix`, `DecisionTable`, `SubExpression`.

**Serializer behaviors to know when reading GET output:**
- Top-level steps are returned **alphabetically by name**, NOT by
  `sequenceNumber`. Never infer execution order from the GET array index — read
  `sequenceNumber`.
- `sequenceNumber` is **scoped per parent**: child steps restart at 1 under each
  parent. The validator checks contiguity per scope.
- JSON-in-string values are **HTML-escaped** (see
  [HTML-entity normalization](#html-entity-normalization)).

---

## <a name="authoring-overlays"></a>Authoring overlays (`apply_expression_set_overlay`)

An overlay is a small JSON file with `expressionSetApiName`, `versionApiName`,
and any of `addSteps` / `removeSteps` / `updateSteps` / `reorderSteps` /
`addVariables` / `removeVariables`. The task GETs the live definition, applies
the overlay in memory, and PATCHes the result (deactivate → modify → reactivate).

**The reliable way to build `addSteps` is to capture from a live GET**, not to
hand-author (a hand-authored element is easy to get subtly wrong — wrong/missing
`actionType`, missing node params). GET a procedure that already has the element,
then slice the step(s) out. **A top-level step and a child step slice
differently:**

| | Top-level step | Child step |
|---|---|---|
| `sequenceNumber` | **drop it** — the task computes the final slot and renumbers siblings | **keep it** — scoped per parent, children start at 1 |
| `placement` | **add** (`afterStep` / `beforeStep` / `sequenceNumber`) | **omit** — children ride with their parent, not placed independently |
| `parentStep` | absent | **keep** (a step **name**) |

Because the step graph is **flat** (one `steps` array linked by `parentStep`, not
nested `steps` arrays), a nested subtree becomes one `addSteps` array: the parent
(with `placement`) immediately followed by each child (with `parentStep` + its
own `sequenceNumber`). List the parent before its children. Always HTML-unescape
captured values and run the validator before applying.

Shipped examples: `datasets/expression_set_overlays/map_line_item.json` (flat,
single step) and `discount_distribution.json` (nested — three `ListGroup` parents
each with an `AdvancedListFilter` + `AssignmentElement` child, followed by the
`DiscountDistributionService` element, **plus** 4 `Constant_DDS_*` version
constants in `addVariables`), and `approval_flags.json` (nested — a reset
`ListGroup` that clears every line, followed by three band `ListGroup`s, each
with an `AdvancedListFilter` + `AssignmentElement` child, plus 8 Constants in
`addVariables`).

Environment-specific examples belong under
`docs/references/expression-set-overlay-examples/`, not the shipped overlay
directory, so authors can study their dependency patterns without treating them
as broadly applicable payloads.

### Capture the steps' dependencies, not just the steps

An `addSteps` element references variables/fields by name — in
`customElement.parameters[]` where `type: Parameter` (the name is the `value`) or
`type: Formula` (field names appear **inside the expression string**), and in
`advancedCondition.criteria[].sourceFieldName`. Each reference resolves to one of
**three** scopes, handled differently:

| Scope | How to tell | Overlay action |
|---|---|---|
| **Version-level variable** | the name appears in the source version's `variables[]` (`type: Constant`/`Variable`/`LocalListVariable`/…) | if the **target** lacks it, ship it in `addVariables` |
| **Custom external dependency** | a custom field/relationship (`__c`/`__r`) or custom `ContextDefinition` node — **not** in `variables[]`, not standard | declare it in `externalDependencies` — the overlay can't create it; the target must already define it and map it into the bound context |
| **Standard context** | `__std` fields and no-suffix names — standard fields shipped with the standard context definitions, supplied by the bound `ContextDefinition` (e.g. `RLM_SalesTransactionContext`) | nothing — present wherever the standard context is bound |

The trap: the source org *has* the version variable / custom field, so the
captured element looks self-contained — but applied to a target lacking it, the
step references something undefined. To classify, collect every `Parameter`
value, `Formula` token, and `sourceFieldName` the extracted steps use; intersect
with the source version's `variables[]` (→ `addVariables`); of the rest, the
`__c`/`__r`/custom-node names are `externalDependencies` and the `__std`/no-suffix
names are standard context.

The validator emits two complementary warnings:
- the cross-check ([`validate_overlay_against_definition`](#authoring-overlays))
  warns when an added step references a **version-level variable** that is
  neither in `addVariables` nor in the target;
- `validate_overlay` warns when an added step consumes a **custom reference**
  (`__c`/`__r`) not declared in `externalDependencies` — so the requirement gets
  documented rather than failing only at apply time against a target that lacks
  the field.

#### The `externalDependencies` block

Declarative metadata for what the overlay does **not** create (in contrast to
`addVariables`, which it does) — what the target org must already have:

```json
"externalDependencies": {
  "customFields":  ["SalesTransaction_Hospitals__c (mapped into RLM_SalesTransactionContext)"],
  "contextNodes":  ["<custom ContextDefinition node>"],
  "contextFields": ["<custom context field, if any>"],
  "note": "why these are required and where they're mapped"
}
```

The apply task ignores it; the validator checks its shape and uses it to silence
the custom-reference warning. (`__std`/standard fields don't belong here — they
ship with the standard context.)

Overlay examples:
- `discount_distribution.json` — references **19** names: **4** version-level
  constants (`Constant_DDS_Amount` = `"Amount"`, `_Percentage`, `_Override`,
  `_NetUnitPrice`, all `Constant`/`Text`) shipped in `addVariables`; the rest are
  standard context (`__std` discount fields + standard tags). No custom external
  dependency, so no `externalDependencies` block.
- `docs/references/expression-set-overlay-examples/facility-quantity.overlay.example.json`
  — environment-specific reference overlay. It ships the `HospitalPrice`
  constant in `addVariables` and declares the **custom field
  `SalesTransaction_Hospitals__c` (mapped into `RLM_SalesTransactionContext`)**
  in `externalDependencies`. It references that field as a filter
  `sourceFieldName`, a `Parameter`, **and** inside a `Formula`
  (`SalesTransaction_Hospitals__c - ItemStartQuantity`). `ItemProductCode`,
  `ItemStartQuantity`, etc. are standard context. Because it depends on a custom
  field, matching context mapping, and target procedure anchor, keep it as a
  reference/example unless the target environment is known to match.

### Removing steps — validation is structural, not functional

A `removeSteps` (or any PATCH) that passes validation and reactivates is **not**
proof it is correct. Connect/engine validation is **structural** (the graph shape
is legal; every variable still has *a* producer) — **not functional** (the
*right* producer feeds a given line subset). Removing a price-producing element
can leave a filter/`ListGroup` selecting that subset with no correct producer,
even if another step produces the same output variable elsewhere. Before
removing a step, check what consumes its outputs and whether a filter/`ListGroup`
selecting its target line subset is orphaned; do removals on a disposable clone
and verify with a test repricing, not by "it reactivated."

**Nested-child overlay rules:** Child steps carry `parentStep` and keep their
per-parent `sequenceNumber`; they do not use top-level `placement`. A later
`addSteps` entry may place itself after/before a sibling added earlier in the
same overlay, because `_add_steps` processes entries in array order. Forward
references to steps added later remain invalid.

---

## <a name="metadata-api-authoring"></a>Metadata API authoring (source-controlled path)

To author or modify a pricing procedure in git, edit `expressionSetDefinition`
metadata and deploy it via the repo's pipeline
(`cumulusci.tasks.salesforce.Deploy`, e.g. the `deploy_expression_sets` /
`deploy_post_prm_pricing_expression_sets` tasks). All 11 shipped procedures load
this way.

Characteristics:
- **Handles nested step graphs** — shipped metadata contains the full nested
  graph and deploys.
- **Validation errors are specific and actionable** — e.g. *"ListGroup can not be
  empty"*, *"a filter can't be the last or only step element in a group"*,
  *"Select list filter as the first element in list group"*, *"Local variables
  aren't supported when a business element is used in a list group; specify a
  list variable"*. Each names exactly what to fix.
- **No deactivate/reactivate cycle in the tool** — no version-id juggling,
  no entity normalization (the XML parser decodes entities), no procedure-plan
  cascade. You edit source XML and deploy, but the platform refuses a deploy that
  changes an Active version; add a new version instead (see
  `skills/expression-sets/references/metadata-vs-connect.md` → *Activating a new version by deploy*).
- **Source-controlled and diffable.**
- **Shape parity with Connect:** the Metadata XML step/param/variable shapes are
  identical to the Connect JSON shapes (only diffs: XML adds `<label>`, uses the
  legacy-misspelled `<shouldExposExecPathMsgOnly>` — missing the second "e" — and
  omits the empty `*MessageTokenMappings`). The validator
  (`skills/expression-sets/scripts/expression_sets/_schema.py`) covers both. A step authored once maps
  cleanly between representations.

Deploying to a scratch org skips the 75% Apex-coverage gate a production
`deploy validate` enforces; the `expressionSetDefinition` component validates
independently of that gate.

## <a name="step-names-vs-labels"></a>Step names vs. labels

Every step carries **two** human-facing fields, and they behave very differently
across the three management paths. This trips people up because the Connect
export/describe output shows only run-on, spaceless step names
(`Mapcontexttagstocommonpricingvariables`) while the Setup UI shows a friendly,
spaced title (`Map Context Tags to Common Pricing Variables`).

| Field | Example | Role |
|---|---|---|
| `name` | `ApplyHeaderPriceOverride` | **API-Name identifier.** It is the **foreign key** every child step's `parentStep` points at, so the platform validates it as an API Name: alphanumerics + underscores only, must start with a letter, **no spaces**, no consecutive/trailing underscores. |
| `label` | `Apply Header Price Override` | **Human-readable display text** shown in the Setup UI. Free text (spaces, hyphens allowed). |

**Where each field lives, by path** (all live-verified on 262 / v67.0):

| Path | `name` | `label` |
|---|---|---|
| **Connect** GET / POST / PATCH | ✅ present | ❌ **absent** — the `ExpressionSetInputRepresentation` has no `label` field; sending one → `JSON_PARSER_ERROR: Unrecognized field "label"`. |
| **Metadata API** (`expressionSetDefinition` XML) | ✅ `<name>` | ✅ `<label>` — this is how shipped procedures get readable labels (the default PP carries a spaced `<label>` on 92 of 93 steps). |
| **Tooling** `ExpressionSetDefinitionVersion.Metadata.steps[]` | ✅ present | ✅ present (read **and** write). |

**Two consequences that drive the tooling design:**

1. **A Connect full-graph PATCH clobbers every step's `label` back to its `name`.**
   `import_expression_set` and `apply_expression_set_overlay` both do a
   GET→merge→**full-graph PATCH replace**; because the Connect representation has
   no `label`, the server rebuilds each step's label from its `name` on every
   write. Steps created via Connect therefore come out with `label == name`
   (spaceless). **This is the mechanism behind the run-on names**, and it means a
   Connect mutation and Tooling-set labels are mutually exclusive on the same
   version: any Connect write wipes the labels. A relabel pass must run **last**,
   after all Connect work — or be re-applied after each Connect round trip.

2. **Labels are read and written only via the Tooling API.** The
   `ExpressionSetDefinitionVersion.Metadata.steps[]` shape is richer than Connect
   (adds `label`, `aggregation`, `assignment`, `decisionTable`, `subExpression`,
   explainer templates, the legacy-misspelled `shouldExposExecPathMsgOnly`).
   - **Read:** `GET tooling/sobjects/ExpressionSetDefinitionVersion/{9QB}` →
     `Metadata.steps[].label`. Join onto Connect steps **by `name`** (a clean 1:1;
     `name` is a de-spaced/de-punctuated derivation of `label`, occasionally with a
     uniqueness suffix, e.g. `Filterlineswithoutcontractorlasttransactionpricing36`).
   - **Write:** `PATCH tooling/sobjects/ExpressionSetDefinitionVersion/{9QB}` with
     `{"Metadata": {…full metadata, read-only `urls` key dropped…}}`. It is a
     full-`Metadata` PATCH (~180 KB on the default PP), not a targeted field patch.
     The **active-version guard applies** (as with Connect): PATCHing an active
     version fails with `INVALID_ID_FIELD: LatestVersionSnapshotId not found …` and
     does not persist. Sequence: deactivate `ExpressionSetVersion.IsActive` →
     Tooling `Metadata` PATCH → reactivate. Labels survive reactivation.

**Toolkit support** (`skills/expression-sets/scripts/`):
- `describe_expression_set.py --labels` — read-only; joins Tooling labels onto the
  execution-ordered steps and flags any step where `label == name` (the
  Connect-clobbered drift signal).
- `relabel_expression_set.py` — mutator (preview-by-default, `--confirm`); sets
  readable `label`s via the deactivate→Tooling-PATCH→reactivate lifecycle. Run it
  **last**, after any Connect import/overlay, or the labels get clobbered.

**Guidance:** for a genuinely new step that must ship with a readable label, author
it as an `expressionSetDefinition` `<steps>` block with `<label>` and deploy via
the Metadata API (the build's existing, label-preserving path). Use the Connect
overlay + Tooling relabel combo for exploration on a **disposable clone** (Quick
Rule 8). Never try to reverse-derive `label` from `name` or vice-versa after a
relabel — key any join on `name`, which is immutable-ish (it is the `parentStep`
FK); renaming a shipped step's `name` breaks every `parentStep` reference and any
name-targeting overlay.

### Tooling / sObject versioning (alternative)

For new-version semantics rather than in-place edit:
1. Tooling-create a new `ExpressionSetDefinitionVersion` from the prior version's
   `Metadata` (bump `versionNumber` **and** `rank`, set `status`, drop the
   read-only `urls` key) — create-with-content.
2. Activate via `PATCH /sobjects/ExpressionSetVersion/{9QM…} {"IsActive":true}`.
3. Deactivate + `DELETE /sobjects/ExpressionSetVersion/{9QM…}` the old version.

Prefer create-with-content over create-then-PATCH (appending a step via a Tooling
`Metadata` PATCH returns `FIELD_INTEGRITY_EXCEPTION`). For most cases the
Metadata API deploy above is simpler.

---

## Map Line Item to Detail Item

Salesforce's **documented** method is the **UI**: open the Pricing Procedure, add
a Map Line Item element as the 2nd element (after Pricing Setting), and **paste a
JSON blob** into the element editor — there is no documented API path.

- The UI-paste blob is the **`lds-adapters-industries-rule-builder` LWC
  wire-adapter** shape (`componentName`, `businessKnowledgeModelName:
  "BreakdownLineMapping"`, `inputVariablesMappingText`,
  `outputVariablesMappingText`, `sectionJsonStringN`), **not** the Connect
  `ExpressionSetInputRepresentation`.
- The canonical mapping maps pricing variables → `ItemDetail*__std` outputs via
  BKM `BreakdownLineMapping` (`MapLineItemNodeInput: SalesTransactionItem`,
  `MapLineItemNodeOutput: SalesTransactionItemDetail`).
- The Connect overlay at `datasets/expression_set_overlays/map_line_item.json`
  is the supported programmatic form of the same element. It should be placed
  immediately after the pricing-settings step. Author the `sectionJsonStringN`
  values **unescaped** (`normalize_html_entities` leaves clean values as-is).
- **Automation options:** (a) the Connect overlay above, or (b) author the Map
  Line Item step as an `expressionSetDefinition` `<steps>` block and deploy via
  the Metadata API (see [above](#metadata-api-authoring)) — `BreakdownLineMapping`
  is a known-valid step and the metadata `customElement.parameters` shape is
  identical to the Connect shape. Fallbacks: Robot Framework driving the
  documented UI paste, or a Tooling create-with-content version.

---

## Endpoints & auth

- **Connect base:** `{instance}/services/data/v68.0/connect/business-rules/expression-set`
- **Dependencies** (GET): `/connect/business-rules/expression-set/version/{9QM…}/dependencies`
  → referenced `DecisionTable`s. Keyed by **version Id** (`9QM`); the `9QL`
  variant returns `INVALID_ID_FIELD`.
- **Tooling base:** `{instance}/services/data/v68.0/tooling/sobjects/ExpressionSetDefinitionVersion`
- **Token for manual API checks:** `yes | sf org auth show-access-token --target-org <sf_alias>`
  (add `--json` to read `result.accessToken`). Take only `instanceUrl` from
  `sf org display --json`: since sf 2.136.8 its `accessToken` is redacted unless
  `SF_TEMP_SHOW_SECRETS=true`. In Python, `scripts/sf_token.py`'s `org_auth(alias)` returns both.
- **Validate a payload offline:** `python scripts/ai/validate_expression_set.py <file.json> [--overlay|--definition]`

Endpoints target **264 / v68.0**; the observed behavior was verified on **262 /
v67.0** and is not yet re-verified on 264, except the deploy-error rows tagged `[Measured: ... 264.15 ...]`. Re-verify on the target release at merge time —
platform behavior may change.

---

## Verification Checklist

Use this checklist before applying Connect mutations to a real target org.

1. Run the local validator on every definition or overlay payload.
2. Export the target expression set and confirm the overlay's anchors, update
   targets, removal targets, and required variables exist in that live shape.
3. For create/import testing, POST a uniquely named disposable clone and validate
   the exported clone before applying overlays.
4. Apply overlays to the disposable clone first, with `verify: true` and
   `normalize_html_entities` left at its default.
5. Re-export the clone and confirm the intended steps and variables landed.
6. Confirm the clone version and any cascaded procedure-plan versions are active
   after a successful run.
7. Delete disposable clones after inspection, unless the clone is intentionally
   retained for reviewer validation.
8. For removals, run a functional pricing test; structural validation alone is
   not sufficient.

### Docs note

Public enum listings can lag generated API schemas. Treat the generated OAS spec
and target-org behavior as the authority for enum support; the validator's enums
are OAS-sourced — see [Verified schema](#verified-schema-oas-confirmed).
