# Pricing Procedures: Operations and Troubleshooting

> Release 264 / API v68.0. Sources: Help `ind.pricing_*` articles (cited inline);
> shipped XML and `cumulusci.yml` in this repo. Live only where a repo measurement is cited. Generic Expression Set
> lifecycle (Connect CRUD, overlays, activation mechanics) lives in
> [`../../expression-sets/SKILL.md`](../../expression-sets/SKILL.md); do not repeat it here.

Ongoing management of pricing procedures in a live org: which one runs, how to test and
activate, and a cross-element symptom table. How to observe a run, the execution model and the
limits are in [`runtime-and-observability.md`](runtime-and-observability.md).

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
python scripts/expression_sets/list_expression_sets.py --target-org <sf_alias> --type PricingProcedure --versions
```

- The Revenue Settings default is an org value (`QocalPricingProcedure`) that the Setup page's Aura
  controller writes (an empty value clears it). [Platform behaviour, traced]
  `RevenueManagementSettings` documents no such field. [Metadata API: `meta-revenuemanagementsettings`]
  For a build with no browser step, the Robot task `configure_revenue_settings`
  (`-o pricing_procedure "<name>"`) drives the same page.
  [Repo: tasks/rlm_configure_revenue_settings.py]
  A Metadata retrieve does not carry it: after the task switched it, the RevenueManagement settings retrieve
  was byte-identical, none of 219 Settings types named it, and Tooling has no RevenueManagementSettings
  object. `PricingRecipe.DefaultPricingProcedureId` is a separate field and did not change. The Setup page
  showed the change, so the Robot task is the only known headless path.
  [Measured: 2026-11-30, 264, fresh default scratch build]
  [Open: whether a Connect, REST or UI API call sets it; control: the Setup pill]
  If the default is blank after the task (a spinner once intercepted the combobox click after the pill was
  cleared), rerun it and check the Setup pill. [Measured: 2026-11-30, 264, fresh default scratch build]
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
batch jobs and execution messages: [`runtime-and-observability.md`](runtime-and-observability.md#observability).

## <a name="6-execution"></a>6. Execution

PST order of execution, parallel execution, Apex hooks, runtime guardrails and the limits table:
[`runtime-and-observability.md`](runtime-and-observability.md#execution).

## 7. Context tag mapping

[Help] `ind.pricing_map_context_tags_in_pricing_procedures.htm`, `ind.pricing_add_context_tags_automatically_to_your_pricing_elements.htm`

Tags bind procedure variables to context definition fields; without them the procedure cannot
read input or write results. Pricing Setting (first element, common variables) and Map Line Item
(precise line/sub-line mapping) do the mapping. "Auto Populate Context Tags" (Einstein, needs
Prompt Template User) suggests mappings with a confidence score; unsupported on Discount
Distribution Service, Formula Based Pricing, Stop Pricing. Context definition authoring and
tag lifecycle: [`../../context-service/SKILL.md`](../../context-service/SKILL.md). An
`Invalid tag attribute name key` error ([Live, repo owner]; string not found in the platform labels) means a tag name being used isn't defined on the context
definition. Either the tag was never applied (for example a context plan the build didn't run; see
[`../../context-service/SKILL.md`](../../context-service/SKILL.md) rule 11), or an attribute name was used
where the tag name is required
([`../../context-service/references/runtime-and-persistence.md`](../../context-service/references/runtime-and-persistence.md)
→ *Tag names are a distinct namespace from attribute names*).

## 8. Decision table sync

[Help] `ind.pricing_sync_decision_tables_in_a_pricing_recipe.htm`, `ind.pricing_automate_pricing_data_sync.htm`

Pricing reads decision-table snapshots, not the source rows. A stale table prices silently and
plausibly with no error. Refresh paths: Pricing Recipes > Sync (one recipe); Salesforce Pricing
Setup > Sync Pricing Data; a schedule-triggered Flow calling the **Refresh Decision Table**
action (one action per table, off-peak, add a fault path, pause during bulk loads, hourly
refresh limit exists; Help gives Manage Flow to create and activate the flow, Salesforce
Pricing Design Time to enable data sync (measured on one 264 org, the Setup page also needed Customize Application; [pricing-setup](../../pricing-setup/references/import-export-and-bulk-data.md#sync-pricing-data)) and Assetize Order for a complete sync; the action
itself is admin-only, with measured exceptions that include the repo's contract- and order-activation flows; the Connect refresh route has a different gate; see
[decision-tables](../../decision-tables/SKILL.md)).
Verify with the sync stamp and `RefreshStatus`; the Last Refreshed timestamp alone doesn't show a warned refresh ([the wait
rule](../../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)). Authoring and refresh: [`../../decision-tables/SKILL.md`](../../decision-tables/SKILL.md).

## 9. Troubleshooting (cross-element)

Deploy and Connect mutation errors are not repeated here; see the *Troubleshooting Decision
Tree* in [`../../pricing-wiring/SKILL.md`](../../pricing-wiring/SKILL.md) and *Known errors &
conditions* in [`../../../docs/references/expression-set-connect-api-reference.md`](../../../docs/references/expression-set-connect-api-reference.md).
Element-specific errors are in the element files under [`elements/`](./elements/).

| Symptom | Likely cause | Fix |
|---|---|---|
| Plausible but wrong price, no error | Stale decision table [Help] (section 8); missing `CurrencyIsoCode` input on a lookup (multicurrency): with several currency rows for the product, resolution off gives a duplicate-value error (an error, not this symptom) and, on a List Price or Price Tracking step with resolution on, a pick by resolution strategy [Help] and candidate priority [Platform behaviour, traced, via pricing-wiring] that can be another currency's row [inferred]; a Price Adjustment Matrix with Stack or Sequence resolution and Tier Discount lookups behave differently (pricing-wiring); a lone row in another currency prices the line [inferred]; wrong procedure selected [inferred] | Check freshness (section 8); pricing-wiring wrong-currency entry; confirm procedure in Revenue Settings (section 1) |
| Element appears ignored | Not "Include in Output"; condition/list filter excludes the line; output variable overwritten by a later element; another enabled version takes precedence [inferred] (section 2) | Simulate with the waterfall; check ordering ([procedure-anatomy-and-ordering.md](./procedure-anatomy-and-ordering.md)) and the enabled versions (section 2) |
| Only one line fails | Per-line failure (bad adjustment type, no matching table row) [inferred] | Operations Console > Debug Details tab troubleshoots a failed API call [Help] `ind.pricing_operations_console.htm`; expand the line [inferred] |
| Error status, empty error log | A line item was not executed for pricing, so the status is Error while the log is empty [Help] `ind.pricing_understand_and_resolve_api_execution_messages.htm` | Check line filters and procedure plan routing [inferred] |
| Price Waterfall error about Map Line Item | `price_water_fall` unmapped in Map Line Item | Map in Pricing Setting and Map Line Item [Help] `ind.pricing_map_context_tags_in_pricing_procedures.htm` ([`runtime-and-observability.md`](runtime-and-observability.md#observability)) |
| Pricing slow or timing out | Procedure over its 1 min default (max 2 min), element over its 60 s default (max 80 s) [Help] `ind.pricing_limits.htm`; advanced price logs left on, Apex hook callouts, many Map Line Item mappings [inferred] | Disable advanced logs; trim elements; query lean tags; enable parallel execution (an org-wide setting that affects every active procedure, and not with Map Line Item); limits: [`runtime-and-observability.md`](runtime-and-observability.md#pricing-limits) |
| Procedure never invoked | Wrong selection in Revenue Settings vs Salesforce Pricing Setup vs Product Discovery Settings [Help] (section 1); version not active or start date earlier than context definition Effective From [Help, cloning rules]; plan routes elsewhere [inferred] | Section 1; list versions with `list_expression_sets.py` |
| Place Sales Transaction returns "We couldn't find the default pricing procedure"; a quote line never saves after Browse Catalogs and the quote sits at SaveFailedOrIncomplete | Revenue Settings > Set Up Salesforce Pricing has no procedure. A procedure set on the CorePricingSetup page does not cover it [Measured: 2026-11-29, 264, fresh scratch] | Rerun `configure_revenue_settings`; section 1 |
| Procedure plan skips procedures | Plan inactive (repo default `procedureplans_active: false`) [Repo], orchestration setting off [Help], rule-based section criteria unmet [inferred] | Check plan version status and Revenue Settings; see pricing-wiring section C |
| Price revision or header discount applied twice | Active plan: the Revenue Settings procedure re-runs, or with `skipOrgSttPricing=true` the plan's distribution procedure re-distributes [Repo, measured] (section 3) | Deactivate the plan version, or keep one pricing procedure per run |
| Waterfall shows only the last procedure | Multiple procedures chained in one plan | Consolidate into one procedure |
| Promotions misapplied after editing tag mappings | Parallel execution caches custom tag mappings at activation [Help] `ind.pricing_procedure_plan_limits.htm` | Deactivate and reactivate |
| Hook change to Start Date/Quantity ignored by validation | ARC validation precedes the pre-pricing hook [inferred] | Set values in the PST payload [inferred] |
| Output resolution stops a line (List Price or Price Tracking) | No Price Book decision-table row for the product | Add the row, refresh the table. For a Price Adjustment Matrix, check its adjustment table instead |
| Per-line pricing errors [Platform behaviour, traced]: `DUPLICATE_VALUE_FOUND_IN_LOOKUP` (a lookup returned more than one row: List Price, Minimum Price, Bundle Discount and the other lookup-based discount elements incl. Price Adjustment Matrix, Base Rate in rating), `UNEXPECTED_ERROR_DURING_LOOKUP` (the lookup returned errors: List Price, Volume/Tier Discount, Bundle Discount, others), `OVERLAPPING_ADJUSTMENT_TIERS` (Tier Discount, tier range matches more than once; overlapping Volume rows give the duplicate-value error instead, see [volume-and-tier-discount.md](./elements/volume-and-tier-discount.md)), `INVALID_FORMULA` (Formula-Based Pricing, any failure evaluating the formula) | Duplicate rows or overlapping tiers in the decision table or matrix; lookup failure; formula that fails to evaluate | Fix the table data and refresh; fix the formula in the element |
| Save error "Add Pricing Setting as the first element…" or "You can only add one Pricing Setting element…" [Platform behaviour, traced] | Pricing Setting missing or duplicated | Keep exactly one (see save-time table in procedure-anatomy) |
| Save error `Ensure that the lookup table in the <name> step is valid and try again.` [Platform behaviour, traced] | Lookup id cannot be resolved from the step; or the element type has no table mapped in the pricing recipe for the procedure's usage subtype (the message then reads "The pricing element type isn’t valid. Use elements that are associated with lookup tables and try again."; Discount Distribution Service is exempt from this check); or the step's table is not among the tables mapped for that type. The recipe check is skipped during package install; Minimum Price has its own table checks | Map the table in the pricing recipe for the procedure's usage subtype (pricing-wiring section A) |
| Bulk price change not reflected | Decision tables not refreshed | Refresh (section 8) |
| Amend/cancel/renew with Order output, a plain reprice of an existing order, or a new order placed with pricing, fails with UNKNOWN_EXCEPTION "We couldn't fetch the data for RLM_SalesTransactionContext context definition"; Quote output works | A stock tag the procedure declares whose attribute has a Quote-lens row and no Order-lens row: on two orgs this was `ItemSubscriptionTermUnit` (attribute `SubscriptionTermUnit`; `OrderItem` has no such field). On a 2026-11-12 org a plain reprice of an existing order (Place with System or Force) failed while Skip and order creation from the quote (`createOrdersFromQuote`) succeeded, and bisecting the declared tags (an Apex tag query on the Order lens) found this tag [Measured: 2026-11-12, 264, scratch, one org]. A new Order created by Place (Order and OrderItem POST, `pricingPref` System) failed the same way when the procedure had a group whose filter reads `ItemSubscriptionTermUnit`: the Order was left with no items and `PriceCalculationFailed`, while a group on `ItemSubscriptionTerm` instead priced a new Order [Measured: 2026-11-29, 264, fresh scratch, one org; clone set in Revenue Settings; mapping by SOQL on `ContextAttributeMapping`, field by describe]. A custom tag with the same gap is untested. Or a custom attribute the procedure reads mapped on `QuoteEntitiesMapping` but not `OrderEntitiesMapping` [Repo]. [Open: whether a field-less SubscriptionTermUnit Order-lens row lets a new Order created by Place price with an ItemSubscriptionTermUnit filter] | Query the procedure's declared tags on the Order lens, halving the set to find the offender, and add a field-less Order-lens row for it: for `SubscriptionTermUnit` that cleared the tag-query failure; a Force reprice (which had failed) and an Order-output amend (not run without the row) then succeeded (System pricing was not rerun after the fix) [Measured: 2026-11-12, 264, scratch, one org]. The row leaves the tag empty on Orders ([`../../context-service/references/authoring-and-lifecycle.md`](../../context-service/references/authoring-and-lifecycle.md) → the Order lens), so for a new Order filter an order-capable procedure on `ItemSubscriptionTerm`, not `ItemSubscriptionTermUnit` [inferred from the empty mapping]. Also map custom attributes on both lenses; `validate_context_plan.py` flags those. Details: [`../../rlm-business-apis/references/backdated-asset-lifecycle.md`](../../rlm-business-apis/references/backdated-asset-lifecycle.md); mappings: [`../../context-service/references/authoring-and-lifecycle.md`](../../context-service/references/authoring-and-lifecycle.md) → *Populate an attribute from org data* |

## Open questions

- Setup labels per edition (Growth vs Advanced) were not compared.
