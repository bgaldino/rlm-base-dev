# Pricing Procedures: Operations

> Release 264 / API v68.0. Sources: Help `ind.pricing_*` articles (cited inline);
> shipped XML and `cumulusci.yml` in this repo. Live only where a repo measurement is cited. Generic Expression Set
> lifecycle (Connect CRUD, overlays, activation mechanics) lives in
> [`../../expression-sets/SKILL.md`](../../expression-sets/SKILL.md); do not repeat it here.

Ongoing management of pricing procedures in a live org: which one runs, how to test and
activate. The cross-element symptom table, how to observe a run, the execution model and the
limits are in the [`pricing-debug`](../../pricing-debug/SKILL.md) skill.

## 1. Which procedure does the org run?

Salesforce uses **three separate selections**; they are not the same setting.
[Help] `ind.pricing_set_default_pricing_procedure.htm`

| Where (Setup) | Section | Used for |
|---|---|---|
| Revenue Settings | Set Up Salesforce Pricing | Pricing of quotes and orders (the one transactions run) |
| Salesforce Pricing Setup | Select a Pricing Procedure | Headless pricing calls only |
| Product Discovery Settings | Select a Pricing Procedure | List price shown in Product Discovery (see [discovery-procedures.md](./discovery-procedures.md)) |

- Never assume a name such as `RLM_DefaultPricingProcedure`. Read Revenue Settings, then list
  what exists (inferred: a customer org often runs a clone with a different name):

```bash
python3 skills/expression-sets/scripts/list_expression_sets.py --target-org <sf_alias> --type PricingProcedure --versions
```

- The Revenue Settings default is an org value (`QocalPricingProcedure`) that the Setup page's Aura
  controller writes (an empty value clears it). [Platform behaviour, traced]
  `RevenueManagementSettings` documents no such field. [Metadata API: `meta-revenuemanagementsettings`]
  For a build with no browser step, the Robot task `configure_revenue_settings`
  (`-o pricing_procedure "<name>"`) drives the same page. It also sets the usage rating
  procedure and the create-orders flow, by default to this repository's; on an org that has
  others, pass `-o usage_rating_procedure` and `-o create_orders_flow` too.
  [Repo: tasks/rlm_configure_revenue_settings.py]
  A Metadata retrieve does not carry it: after the task switched it, the RevenueManagement settings retrieve
  was byte-identical, none of 219 Settings types named it, and Tooling has no RevenueManagementSettings
  object. `PricingRecipe.DefaultPricingProcedureId` is a separate field and did not change. The Setup page
  showed the change, so the Robot task is the only known headless path.
  [Measured: 2026-11-30, 264, fresh default scratch build]
  [Open: whether a Connect, REST or UI API call sets it; control: the Setup pill]
  If the default is blank after the task (a spinner once intercepted the combobox click after the pill was
  cleared), rerun it and check the Setup pill. [Measured: 2026-11-30, 264, fresh default scratch build]
  With an org default promotions library set, saving this repo's default pricing procedure was refused and left the
  org with none: [check and recover](../../promotions/references/promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings)
  [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]
- Salesforce ships a **template, not an executable procedure**. Clone from App Launcher >
  Expression Set Templates > pick template > Save As (new procedure or new version); for quotes
  and orders clone the "Revenue Management Default Pricing Procedure" template. [Help]
- Cloning rules: you may assign a custom context definition on Save As; a cloned version
  takes only a version name and number; the clone's start date must be later than the
  context definition's Effective From. [Help]
- Permission sets: Salesforce Pricing Design Time User (create/update/delete/clone),
  Salesforce Pricing Run Time User (use). [Help] Personas, sharing and pricing actions: [`../../pricing-setup/references/org-enablement-and-permissions.md`](../../pricing-setup/references/org-enablement-and-permissions.md), [`../../pricing-setup/references/pricing-actions.md`](../../pricing-setup/references/pricing-actions.md).

## 2. Simulate and activate

[Help] `ind.pricing_simulate_activate_pricing_procedure.htm`

1. In the Builder add elements, map context tags, choose a rank, tick Include in Output, Save.
2. Simulate. Input modes: Simplified (a field per variable) or Advanced (JSON box; download,
   edit, paste back). Optionally pick a context definition and "Auto-fill line items" with a
   record id (only tags with sObject mapping and a populated field auto-fill).
3. Read the Waterfall View, then Activate.

- Procedures containing List Price or Price Adjustment Matrix elements may need
  deactivate, save, reactivate before the Simulate button appears. [Help]
- If profile access is set at element level, only those profiles see that element's
  pricing in the waterfall. [Help]
- Versions [Platform behaviour, traced] [Measured: 264, live org, date not recorded]: disabled versions are skipped; a
  version is kept only if its start/end dates cover the execution date (headless `effectiveDate`
  must be a full ISO datetime); the
  greater rank wins, whatever the version number. None kept: "Ensure that this procedure has at
  least one active version." Enabling by record update needs a rank unused by any other enabled version,
  even with disjoint dates ("N rank is already in use"), and not null ("Enter a valid rank"), so
  the equal-Rank tie case is unreachable [inferred]. The null-rank branch is reachable: a Metadata deploy of
  an Active version with no `<rank>` creates an active null-Rank version [Measured: 2026-12-18, 264.15.6
  (USA1016), ent-r1 harness build], and among null Ranks the earliest created ran [Measured: 2026-11-25, 264,
  QB scratch build, disposable sets]
  ([`../../expression-sets/references/multi-version-orgs.md`](../../expression-sets/references/multi-version-orgs.md)). A named version number or id is returned
  if its dates match, regardless of rank [Platform behaviour, traced]. Help (discovery) [Help]: give the wanted version
  the larger rank. [Measured: 2026-11-30, 264, fresh scratch build] A describe of the
  `runSalesforceHeadlessPricing` invocable action has no separate version input (inputs:
  `contextDefinitionId`, `contextMappingId`, `pricingProcedureId`, `pricingData`, `isSkipWaterfall`,
  `useSessionScopedContext`, `persistContext`, `taggedData`, `discoveryProcedure`, `skipDiscovery`,
  `effectiveDate`, `displayContext`, `isHighVolumeLineItems`), so the named-version rule was not
  tested through it. [Open: whether `pricingProcedureId` accepts a version id; the Connect core-pricing
  endpoint was not checked.]
  An enabled version cannot be edited; deactivate, edit, re-enable.
- **Plan lock (the one statement; other files point here).** An active procedure plan version that
  references the expression set locks it from Metadata API updates: deactivate that plan version before
  any deploy to the set, then reactivate it. The lock surfaces as a generic "unexpected error", distinct
  from the expression set version lock [Repo: [`../../pricing-wiring/SKILL.md`](../../pricing-wiring/SKILL.md),
  deploy troubleshooting]. The lock is a Metadata deploy statement only, and no deploy under an active plan
  was run to confirm it. A record update and a Connect PATCH were not blocked when measured: with a plan version active and
  referencing the set, setting `ExpressionSetVersion.IsActive` to false by record update, and a Connect
  full-graph PATCH with the toolkit's cascade off (`--no-cascade`), both succeeded and read back, for a
  product qualification set and for a clone of the default pricing procedure
  [Measured: 2026-12-20, 264, ent-r0 harness build, disposable sets and plan]. So the toolkit's plan cascade is
  its default on those routes, not something the platform demanded there. The deploy shapes in
  [`../../expression-sets/references/metadata-vs-connect.md`](../../expression-sets/references/metadata-vs-connect.md) were measured on
  sets no plan referenced, so the lock was not exercised there. A plan names the procedure, not a
  version, so a cutover needs no plan edit [inferred]. `[Open: whether a deploy that adds only a new
  higher-Rank Active version is refused while a plan version referencing the set is active; run it on a
  plan-referenced set.]` Until that is run, deactivate the plan version for a cutover too [inferred]; while it is inactive, pricing
  falls back to the Revenue Settings default procedure, so a plan-referenced set has a window, and the
  plan version's reactivation and `IsActive` state are part of the read-back.
- Deploying a procedure version: the refusal depends on the package shape. A whole package that carries the current version Inactive alone, or edited, is refused ("You can't update the expression set version ... because it's active"); one that carries it Inactive with a new Active version gives `LatestVersionSnapshotId not found`; a new higher-unique-Rank version deployed alone succeeds [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build] [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. Those sets had no procedure plan. A plan needs no edit for such a cutover because it names the procedure, not a version [inferred], but an active plan version that references the set locks the deploy, and deactivating it makes pricing fall back to the Revenue Settings default procedure until it is reactivated, so a plan-referenced set has a window [inferred]. The messages by shape: `../../expression-sets/references/metadata-vs-connect.md` -> "Activating a new version by deploy". The plan lock on deploys is the bullet above.

### What the offline pre-flight covers

`python scripts/ai/validate_expression_set.py <path> --overlay` (or `--definition`):

Offline pre-flight of a definition or overlay JSON. It errors unless the first top-level step of a
DefaultPricing or PricingDiscovery definition is PricingSettings, so it rejects a derived-pricing discovery
procedure (starts with Discovery Settings or Fetch Pricing Rules) and a DDS-only or lone Commerce procedure
that the platform saves. It also checks none of the ordering rules (formula after DDS, two DDS, DDS plus
Derived Price and two Pricing Settings all pass), so check those by hand or by Simulate. An unknown actionType
is only a warning (--strict fails on every warning, that one included).

### Checking a change to the tracked procedure XML

Only for a change to the tracked `force-app` procedure XML, on a disposable or freshly
built org: `cci task run deploy_expression_sets --org <cci_alias>`. It deploys the TRACKED
XML (not your clone) with placeholders resolved, so it cannot validate a clone or new
version. It resolves them by querying the org, by name, for three price adjustment schedules
of the sample pricing data and for the decision tables the procedures look up
[Repo: cumulusci.yml], so the org must be one this repository built with that data loaded. It overwrites the org's copy, and an active version blocks the deploy: the
`prepare_expression_sets` flow deactivates versions first and
`activate_and_deploy_expression_sets` flips the tracked Drafts back to Active and fails
when a deployed version is not the one that executes; with the `approvals` flag on it also adds the approval
steps, whose context tags `apply_context_approvals` must have added first (see the expression-sets skill →
Multi-version orgs). Never run it to "check" a working org.

### After a deploy: cycle the plan version, then refresh the tables

An active plan version that references the expression set locks it from Metadata API updates, so the version must be
deactivated for the deploy [Repo: skills/pricing-wiring/SKILL.md]. Whether a procedure plan is also read through
a cache, what keys it, how long an entry lives and what evicts it is not documented in the Help or developer-guide
snapshot for this release, so none of that is stated here; only its existence is open (see the [Open] below).

Recipe after deploying or editing a procedure that an active plan version runs:

1. Deactivate the `ProcedurePlanDefinitionVersion` (`IsActive = false`), run `deactivate_expression_sets`, deploy, then set `IsActive = true` again. The deploy needs the plan version inactive, and without it
   fails with a generic "unexpected error"; the expression-set version gate (`deactivate_expression_sets`) is a second gate.
   Deploy with `activate_and_deploy_expression_sets`: it substitutes the `__LOOKUPID_*__` placeholders a raw deploy of a shipped procedure fails on,
   flips the tracked Draft versions to Active and reads each version back. With the `approvals` flag on it also adds the approval steps to the
   default pricing procedure: run `apply_context_approvals` first, or pass `-o apply_overlay false` for an org without approvals. `deploy_expression_sets` keeps the Draft statuses, so after
   `deactivate_expression_sets` the procedure stays inactive and reactivating the plan does not restore it. Both tasks cover `force-app` only;
   deploy a feature-bundle procedure with that bundle's own task and activate its version
   [Repo: skills/pricing-wiring/SKILL.md] [Repo: cumulusci.yml].
2. Refresh the decision tables the procedure reads after the activation rather than before, so the refreshed lookups
   are read by the plan version that is live [inferred]. (The decision-tables timing rule concerns source data, not
   plan activation: `../../decision-tables/SKILL.md`.)
3. Price one line and read its waterfall ([`../../pricing-debug/references/pricing-preference.md`](../../pricing-debug/references/pricing-preference.md) section 2) to confirm the new step ran.

Query to find the version to cycle:

```bash
sf data query -o <sf_alias> -q "SELECT Id, IsActive, Rank, ProcedurePlanDefinition.DeveloperName FROM ProcedurePlanDefinitionVersion"
```

Activating the shipped plan version and forcing a reprice changed nothing visible, because the plan runs the same
pricing procedure as the default (21 waterfall elements before and after, counted on the pricing run made for that
comparison) [Measured: 2026-11-28, 264, scratch], so that comparison cannot tell a cached plan from a fresh one.

[Open: whether a plan cache exists and whether cycling the plan version evicts it. (1) Give the plan a procedure whose output
differs (a step that sets a visible value) and price a quote line with the plan version active as the baseline. (2) Deactivate the plan
version, deploy a visible change to that step, reactivate. (3) Price once with Force: the new value means no cache survived the cycle; the
old value means a cache survived it. (4) To test eviction separately, change only data the procedure reads (a decision-table row, then a
refresh) without cycling the plan, and price with Force: the old value means data changes do not evict it.]

A related cache is documented for a pricing procedure with parallel execution on: custom tag mappings are cached when
the procedure is activated, so deactivate and reactivate the procedure after modifying a custom tag mapping in a rule library version
[Help: ind.pricing_procedure_plan_limits]. Decision-table
lookups in the shipped procedures have a shorter note in
[`elements/decision-table-lookups.md`](elements/decision-table-lookups.md#plan-cache-after-a-deploy).

## 3. Procedure plans (summary only)

[Help] `ind.pricing_procedure_plan_framework.htm`, `ind.pricing_use_the_procedure_plan_framework.htm`,
`ind.pricing_create_procedure_plans.htm`, `ind.pricing_procedure_plan_limits.htm`

| Concept | Meaning |
|---|---|
| Procedure Plan Definition | Ordered container of sections (pricing procedure, Apex, qualification) tied to a context definition |
| Section / Phase | A section holds one procedure or Apex class; phase = lifecycle stage (e.g. Pricing) |
| Resolution Type | Default (pick one procedure) or Rule-Based (criteria choose it) |
| Read / Save Context Mapping | Load Quote/Order into context at start; write results back at end |

- Definitions are a metadata container only; **only the Place Sales Transaction (PST) API
  orchestrates a plan**. [Help]
- Prerequisites: Context Service on; Revenue Settings > Procedure Plan Orchestration for Pricing
  enabled; the same context definition across procedures and the plan. [Help] "Exclude Default and
  Sales Transaction Type Pricing Procedures" (metadata `skipOrgSttPricing` [Dev guide]) conflicts
  across Help: the plan walkthrough enables it, the Apex-hook article says leave it disabled.
- Do not chain several pricing procedures in one plan. Limits [Help]: the waterfall shows only
  the last procedure; Derived Price sees only the Net Unit Price at the end of its own procedure;
  the Inclusive Price "skip pricing" flag does not survive into the second procedure (workaround:
  second procedure checks `InclusivePrice` and stops pricing); with parallel execution on,
  custom tag mappings are cached at activation, so deactivate and reactivate after editing a
  rule library version.
- Repo mechanics (overlays, `placement.afterSubSectionType`, plan-version deactivation) are in
  [`../../pricing-wiring/SKILL.md`](../../pricing-wiring/SKILL.md) section C. The repo builds the quote
  plan **inactive by default** (`procedureplans_active: false` in `cumulusci.yml`) because an
  active plan re-prices; PRM distributor pricing needs it on. Measured on 264
  (`datasets/sfdmu/procedure-plans/README.md`, Activation): active with `skipOrgSttPricing=false`
  (the repo setting), the Revenue Settings procedure re-runs and doubles a price revision (CPI 4% + 2
  on 2,400: 2,696.64, not 2,544); active with it `true`, a header discount is distributed twice (10% on
  5,240: 4,244.40, not 4,716); inactive, PST runs the Revenue Settings procedure (2,544 / 4,716, full
  waterfall). [Repo, measured]
- Why a price revision doubles: with a plan active, the plan's procedures run in section order and then the Revenue
  Settings default procedure also runs, unless "Exclude Default and Sales Transaction Type Pricing
  Procedures" is on. Two procedures then price the same lines, and a non-idempotent element (price
  revision) applies twice [Platform behaviour, traced]. Turning the setting on removes the double price
  revision; it does not remove the header-discount doubling measured above (cause not traced). The
  other route is to put every element in the plan and leave the default procedure empty of them
  [Platform behaviour, traced]. The plan's context definition must match the
  pricing context definition or no plan procedure runs [Platform behaviour, traced].

## 4. Procedure output resolution

[Help] `ind.pricing_procedure_output_resolution.htm`, `ind.pricing_create_a_procedure_output_resolution_record.htm`,
`ind.pricing_understand_your_resolution_variables.htm`

Picks one definitive price when several candidates exist (multiple price books, stacked
adjustments). Supported only on **List Price, Price Tracking, Price Adjustment Matrix** elements.

| Strategy | Effect |
|---|---|
| Minimum / Maximum | Smallest / largest candidate price |
| Stack | Apply discounts cumulatively (Price Adjustment Matrix only) |
| Sequence | Apply discounts one after another (Price Adjustment Matrix only) |

Setup: App Launcher > Price Management > Procedure Output Resolutions > New; name, element,
formula (for example `Min(List price, Priority)`; a comma list gives tiebreakers). Then enable
output resolution on the element.

| Resolution variable | Elements | Role |
|---|---|---|
| Resolution Strategy | all three | The saved resolution record |
| Use As List | all three | Input the engine resolves over (for example the price book) |
| Candidate Priority | List Price, Price Tracking | Tiebreak |
| Final Price Sequence | List Price, Price Tracking | Last tiebreaker, typically lowest price |

Map variables to context tags; a Write Back section stores the result in a tag. With resolution
on a **List Price or Price Tracking** element, every product needs a matching Price Book
decision-table row: no match is a configuration error that stops pricing that line (no zero
default). [Help] Price Adjustment Matrix resolves over its own adjustment table instead. [Help]
[Measured: 2026-11-30, 264, fresh scratch build] One probe on a missing product row: no error in the
overall response (line-level messages not read). Both arms (resolution on and off) returned the
same stale totals, so the probe cannot tell a stopped line (Help) from kept values (traced) [inferred].
[Open: line-level surfaces (waterfall,
Debug Details); repeat with the other List Price steps removed.]
Setup: clone of `RLM_DefaultPricingProcedure` changed only in `Getbasepricesfrompricebook`:
`Product2Id` bound to `CurrencyIsoCode` so no row matches; the cost-book and contract List Price
steps stayed. Resolution on (`MAX(ListPrice)`, `ResolutionStrategy` and `UseAsList` set) and off ran
on the quote's only line at quantity 3 through `runSalesforceHeadlessPricing`. Each returned
`pricingProcessStatus` Completed, `pricingProcessErrors` `[]`, ListPrice 450, TotalAmount 450 and
Subtotal `[1350, 450]`. The default procedure returned TotalAmount 1350 and Subtotal `[1350, 1350]`.
The stored line had ListPrice 450, Subtotal 450 and TotalPrice 450 at quantity 3: the setup step
priced it at quantity 1, then quantity was set to 3 without repricing. The Subtotal entries were not
decoded; the first matches the default and the second equals the stored 450, so the no-match step
probably wrote no Subtotal [inferred]. Saving resolution on without `ResolutionStrategy` and
`UseAsList` fails with `UseAsList is a required variable in the {1} step.` ("{1}" came back
unfilled) [Measured: 2026-11-30, 264, fresh scratch build].
[inferred from Repo] Shipped XML carries the flag as
`IsOutputResolutionEnabled` (Literal `false`) on ListPrice. [Repo]

## <a name="5-observability"></a>5. Observability

Headless checks, waterfall, price logs, decision explainer, Operations Console, price history,
batch jobs and execution messages: [`../../pricing-debug/references/runtime-and-observability.md`](../../pricing-debug/references/runtime-and-observability.md#observability).

## <a name="6-execution"></a>6. Execution

PST order of execution, parallel execution, Apex hooks, runtime guardrails and the limits table:
[`../../pricing-debug/references/runtime-and-observability.md`](../../pricing-debug/references/runtime-and-observability.md#execution).

## 7. Context tag mapping

[Help] `ind.pricing_map_context_tags_in_pricing_procedures.htm`, `ind.pricing_add_context_tags_automatically_to_your_pricing_elements.htm`

Tags bind procedure variables to context definition fields; without them the procedure cannot
read input or write results. Pricing Setting (first element, common variables) and Map Line Item
(precise line/sub-line mapping) do the mapping. "Auto Populate Context Tags" (Einstein, needs
Prompt Template User) suggests mappings with a confidence score; unsupported on Discount
Distribution Service, Formula Based Pricing, Stop Pricing. The page's button read "Generate Context Tags", where Help says
"Auto Populate Context Tags" [Measured: 2026-12-25 and 2026-12-30, 264, two Enterprise scratch builds]. For an administrator on a new List Price
step it gave nine suggestions on each build, scored 0.7 to 1.0, one of them doubtful (a price book tag for Price Book Entry ID), so
check each one [Measured: 2026-12-25 and 2026-12-30, 264, two Enterprise scratch builds]. Context definition authoring and
tag lifecycle: [`../../context-service/SKILL.md`](../../context-service/SKILL.md). An
`Invalid tag attribute name key` error ([Live, repo owner]; string not found in the platform labels) means a tag name being used isn't defined on the context
definition. Either the tag was never applied (for example a context plan the build didn't run; see
[`../../context-service/SKILL.md`](../../context-service/SKILL.md) rule 11), or an attribute name was used
where the tag name is required
([`../../context-service/references/runtime-and-persistence.md`](../../context-service/references/runtime-and-persistence.md)
→ *Tag names are a distinct namespace from attribute names*). The message was also seen once for a tag that is defined on the
context definition, on a procedure saved in the Builder and never activated; cause unknown
[Measured: 2026-12-30, 264, one Enterprise scratch build].

## 8. Decision table sync

Moved to [`../../pricing-debug/references/symptoms.md`](../../pricing-debug/references/symptoms.md#decision-table-sync): how pricing reads decision-table snapshots, and the refresh paths.

## 9. Troubleshooting (cross-element)

Moved to [`../../pricing-debug/references/symptoms.md`](../../pricing-debug/references/symptoms.md#troubleshooting-cross-element): the cross-element symptom table. Element-specific errors are in the element files.

## Open questions

- Setup labels per edition (Growth vs Advanced) were not compared.
