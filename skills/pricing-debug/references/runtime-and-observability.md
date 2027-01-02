# Pricing Debug: Runtime and Observability

> Sub-file of `skills/pricing-debug/SKILL.md`. Release 264 / API v68.0. Sources:
> Help `ind.pricing_*` articles (cited inline); the platform (264) for the runtime model. Not
> live-verified except where tagged [Measured]; among those, the headless pricing action (measured on 2026-11-10 and 2026-11-11,
> below) and the persisted waterfall read (2026-11-11). Companion to [`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md), which covers
> procedure selection, Simulate/activate, plans, output resolution and tag mapping, and to
> [`symptoms.md`](symptoms.md), which covers decision-table sync and the cross-element symptom table.

How to see what a pricing run did (waterfall, logs, decision explainer, Operations Console,
batch jobs, execution messages) and how a run executes (Place Sales Transaction order, parallel
execution, Apex hooks, the runtime model and guardrails, limits).

## Observability

### API-based verification [Platform behaviour, traced][inferred from client call shapes]
Endpoint reference: [`docs/api/pricing-business-apis-v68.md`](../../../docs/api/pricing-business-apis-v68.md).
Headless call shapes (v68.0): `POST /connect/contexts` (metadata + data as a JSON string;
returns `contextId`), `POST /connect/core-pricing/price-contexts/{contextId}` with
`{"procedureName": "<name>", "configurationOverrides": {...}}` (returns an `executionId`),
`GET /connect/core-pricing/waterfall/{ref}/{executionId}` (`ref` is the part of
`PriceWaterfallIdentifier` before its last colon, used as stored; measured below), and
`POST /connect/contexts/query-tags` with `{"contextId","tags":[...]}` to read results. Naming a
procedure bypasses the procedure plan. Waterfall needs the waterfall setting on (below). This
multi-call chain is not exercised in this repo; the single-call action below was run by hand
on 2026-11-10 and recorded, and `skills/expression-sets/scripts/run_headless_pricing.py` calls it.

The `contextId` is **request-scoped** by default: each HTTP call is a separate Salesforce
request, so running these calls one after another from a script does **not** keep the context
alive, and the price and query calls get an expired handle. `query-tags` is also pilot-gated.
On a normal org, keep the lifecycle in **one request**. Either make one
`POST /services/data/v68.0/actions/standard/runSalesforceHeadlessPricing` call (scriptable): it
takes `contextDefinitionId`, `contextMappingId`, `pricingProcedureId` and `pricingData`, builds
the context, prices it and returns `pricingResult` in the same request, so the default request
scope is enough (`businessObjectType` in `pricingData` must be the SObject the mapping uses). Or
use one Flow that builds the context, runs `runSalesforcePricing` (Flow-only) with its
`contextInstanceId` and `pricingProcedureName`, and reads the tags in the same transaction
[Dev guide: pricing-invocable-actions-parent.md, actions-obj-run-salesforce-headless-pricing.md,
actions-obj-run-salesforce-pricing.md]. The multi-call REST path works only with
SESSION scope or context reuse enabled, plus the query pilot. Which path fits which org:
[`../../context-service/references/runtime-and-persistence.md`](../../context-service/references/runtime-and-persistence.md).

**Measured: `runSalesforceHeadlessPricing` against a named procedure** [Measured: 2026-11-10, 264,
scratch]; worked example in
[../../pricing-procedures/references/elements/commitment-term-discount.md](../../pricing-procedures/references/elements/commitment-term-discount.md):

- Request: `POST /services/data/v68.0/actions/standard/runSalesforceHeadlessPricing` with
  `{"inputs":[{"contextDefinitionId":"<RLM_SalesTransactionContext 11O…>","contextMappingId":"<QuoteEntitiesMapping 11j…>","pricingProcedureId":"<procedure API name>","pricingData":"<JSON string>","skipDiscovery":true,"isSkipWaterfall":true,"persistContext":false,"useSessionScopedContext":false,"displayContext":false,"taggedData":false}]}`.
  Sent with `sf api request rest … --target-org <sf_alias>`, so no token handling.
- `pricingProcedureId` accepts the procedure's **API name**; an inactive procedure fails with
  `Ensure that this procedure has at least one active version.`
- `pricingData` that worked: a root `SalesTransaction` **object** (not an array) holding the
  lines as an **array** of objects under `SalesTransactionItem`, **no `id` keys** on either node,
  `businessObjectType` `Quote` on the `SalesTransaction` node and `QuoteLineItem` on each
  `SalesTransactionItem`; keys are context **attribute** names (`Product`,
  `ProductSellingModel`, `PricebookEntry`, `Quantity`, `StartDate`, `EndDate`, `UnitPrice`,
  `Discount`, `SubscriptionTerm`, `SubscriptionTermUnit`, `SellingModelType`, `PricingTermUnit`,
  `SalesTransactionItemSource`, …). Values passed inline price the line without any record:
  `ListPrice` still came from the price book entry, and `UnitPrice` was used as the input unit price.
- Line inputs that failed pricing when missing or malformed [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]:
  - `SalesTransactionItemSource` missing: the first step fails with `nulltagName = LineItem`. A
    per-line string such as `PROBE_LINE_1` worked.
  - `PeriodBoundary` missing: `INVALID_PERIOD_BOUNDARY`. `Anniversary` worked.
  - `StartDate` or `EndDate` as a bare date: proration fails with `StartDate and EndDate are
    required`. Date-times (`2027-01-01T00:00:00.000Z`) worked. One Time and Evergreen lines
    priced without an `EndDate`.
- The dev guide sample's mapping (`businessObjectType` `SalesTransaction` with the definition's
  `SalesTransaction` mapping) failed both ways tried (a root object without `id` keys, and a root array with `id` keys):
  `INTERNAL_ERROR: We couldn’t fetch the data for RLM_SalesTransactionContext context definition.
  Try again later or contact your Salesforce admin for help.` [Dev guide:
  actions-obj-run-salesforce-headless-pricing.md shows that sample].
- Response: `outputValues.pricingResult` (and `contextDetails`, `pricingProcessErrors`) come back
  as **JSON strings**, not the nested objects the dev guide sample shows. `pricingResult` is keyed
  by context attribute name (`NetUnitPrice`, `NetTotalPrice`, `PricingTermCount`, `TotalAmount`,
  …); each value carries a `dataPath` of generated ids (`CTX_Quote_1`, `CTX_QuoteLineItem_2`, …,
  in payload order). `pricingProcessStatus` was `Completed`. A line-level failure (for example a
  Term Defined line with no end date and no term: `END_DATE_MISSING`) shows only inside that
  line's `PriceWaterFall` value, while the call still reports `isSuccess: true`.
- `isSkipWaterfall: true` still returned each line's `PriceWaterFall`, with per-step entries (the
  formula step's included); the dev guide defines `true` as *generate* the waterfall, despite the name.
- With `persistContext: false` and inline values, no context is stored and no quote record is
  changed. The run is still recorded as a pricing API execution log (table below).

**Measured: reading a saved line's waterfall** [Measured: 2026-11-11, 264, fresh ent-sb0 scratch
org]. For a priced quote line, read `QuoteLineItem.PriceWaterfallIdentifier`, a `<ref>:<executionId>`
pair, split it at the last colon, and call `GET /connect/core-pricing/waterfall/<ref>/<executionId>`.
The response lists each step with its `pricingElement` and output values. Calls built from the
line's record id and from a `PricingApiExecution.ExecutionKey` returned
`FETCH_EXPLAINABILITY_LOG_ERROR`. The describe spells the object `PricingApiExecution`
[Repo: `scripts/erd/schema_diff/264-schema.json`]; the dev guide titles it `PricingAPIExecution`
[Dev guide: `sforce-api-objects-pricingapiexecution`].

`FETCH_EXPLAINABILITY_LOG_ERROR` is the fetch path's catch-all for an exception while reading the log;
bad input returns `INVALID_INPUT` instead. [Platform behaviour, traced] An id with no stored waterfall
rows is the likely trigger. [inferred]
Order lines read the same way: the part of `OrderItem.PriceWaterfallIdentifier` before the last colon is
the Place graph referenceId (for example `refOrderLine1`), and the part after it is the execution id.
That call returned 21-22 steps for both a Draft and an Activated order; the OrderItem id returned
`FETCH_EXPLAINABILITY_LOG_ERROR`, as the QuoteLineItem id does for a quote (its referenceId works).
[Measured: 2026-11-30, 264, fresh default scratch build]

Each step's input parameters carry the hydrated input values it consumed, including a field the
quote's rep cannot read (Elevated Data Access); anyone who can open the line can read it in the
waterfall [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build, one org]. See
[`../../pricing-setup/references/elevated-data-access.md`](../../pricing-setup/references/elevated-data-access.md).

An order whose custom Order plan is active can fail every Place with a generic context message; see
[`../../pricing-wiring/references/procedure-plans-and-overlays.md`](../../pricing-wiring/references/procedure-plans-and-overlays.md)
-> *An Order plan*. [Open: does an Order waterfall error body name the failing criterion; settle by reading the waterfall of a failed Order Place on an active Order plan]

| Capability | Enable / find | Notes |
|---|---|---|
| Price waterfall | Salesforce Pricing Setup > Activate Price Waterfall for API responses | `ind.pricing_enable_price_waterfall.htm` |
| Waterfall persistence | Same page > Price Waterfall Persistence | Stores each calculation step; `ind.pricing_set_price_waterfall_persistence.htm` |
| Waterfall tag mapping | Map `price_water_fall` in **both** Pricing Setting and Map Line Item | Else error below; `ind.pricing_map_context_tags_in_pricing_procedures.htm`. Shipped Pricing Setting maps `PriceWaterfall` to `price_water_fall`. [Repo] |
| Waterfall setup objects | Setup > Decision Explainer | Subtype Definition, Business Process Type Definition, Explainability Action Definition/Version; `ind.pricing_view_setup_objects_price_waterfall.htm` |
| Price Logs Capture | Salesforce Pricing Setup > Price Logs Capture | Turning it on auto-enables waterfall and persistence (logs derive from waterfall data); `ind.pricing_set_up_price_logs_capture.htm` |
| Advanced price logs | Salesforce Pricing Setup > Advanced Price Log Settings | Per-element input values and exceptions (Attribute-Based, Derived, Price Propagation, Pricing Promotion). Needs Salesforce Pricing Admin. Turn off after debugging (performance). Read via Pricing Waterfall API; `ind.pricing_advanced_price_log_settings.htm` |
| Decision explainer | Setup > Decision Explainer: Expression Set Message Token, Explainability Message Template (Step Type Business Element, Usage Type Pricing) | Then in the Builder: deactivate, refresh, element gear > Show decision explainer, pick success/failure templates, map tokens (`${TokenName}`) to tags; `ind.pricing_configure_decision_explainer_for_price_waterfall.htm` |
| API execution logs | App Launcher > Revenue Cloud Operations Console | Every headless/pricing API run (discovery and pricing) incl. failures; Details and Debug Details tabs. Deleting a log removes it from PricingApiExecution / PricingProcessExecution but the waterfall still shows it; `ind.pricing_view_pricing_api_execution_logs.htm` |
| Price history tracking | Salesforce Pricing Setup > min/max price tracking, duration | Max 30 days, default 7 [Help]; the page showed 30 when tracking was turned on [Measured: 2026-12-24, 264, second used Enterprise scratch build]. Changing it resets the daily history jobs; avoid; `ind.pricing_set_price_history_tracking.htm`. The page warns that once enabled it can't be disabled [Measured: 2026-12-24, 264, used Enterprise scratch build], but deploying `IndustriesPricing` settings with the two compliance values false did turn it off, and history stopped with no error [Measured: 2026-12-24, 264, second used Enterprise scratch build]. Don't use that as a way back: that was measured on one scratch org, where a second deploy turned it off again after tracking had been turned on again. The stored history was seen to come back once, at that turning on [Measured: 2026-12-26, 264, one used Enterprise scratch build], so don't rely on it on a real org: try tracking on a disposable org first ([caution](../../pricing-procedures/references/elements/price-tracking.md#before-you-turn-tracking-on-or-off)). `runSalesforceHeadlessPricing` can fail, with tracking on or off, when the request sends neither `discoveryProcedure` nor `skipDiscovery`; pass the discovery procedure that is active: see [price-tracking → Measured](../../pricing-procedures/references/elements/price-tracking.md#measured) |

### Pricing adjustment batch jobs

[Help] `ind.pricing_pricing_adjustment_batch_jobs.htm`, `ind.pricing_perform_pricing_adjustment_batch_job.htm`,
`ind.pricing_execute_failed_pricing_batch_jobs.htm`, `ind.pricing_view_pricing_adjustment_batch_job_logs.htm`

Bulk price edits from list views/related lists of Price Book Entry, Attribute Based Adjustment,
Bundle Based Adjustment, Price Adjustment Tier. Update types: Amount, Percentage, Override
(negative number to decrease). Max 200 records per batch; run one job at a time. Price
adjustment schedules need effective dates; price book entries do not. Failed or partial jobs:
App Launcher > Price Adjustment Batch Jobs > Related > Pricing Adjustment Batch Job Log, edit
records, Rerun. After bulk price changes, refresh decision tables ([`symptoms.md`](symptoms.md) → *Decision table sync*).
Bulk load order and packaged export/import: [`../../pricing-setup/references/import-export-and-bulk-data.md`](../../pricing-setup/references/import-export-and-bulk-data.md).

### API execution messages

[Help] `ind.pricing_understand_and_resolve_api_execution_messages.htm` (article title "Resolve
API Execution Errors"). The
article gives guidance, not a message catalog; summary of what it states:

| Situation | Where to look / meaning |
|---|---|
| One line item fails, others succeed | Expand the line item under Debug Details > Pricing Procedure; failure is per line (example: wrong Adjustment Type on a Manual Discount fails only that line) |
| Derived price call fails | Check Debug Details > Discovery Procedure (JSON) and Pricing Procedure separately |
| Error status but empty error log | A line item was never executed for pricing |
| "Specify a context tag for the Price Waterfall variable in the Map Line Item element when price waterfall is enabled and setup in the Pricing Settings element." | Waterfall on but Map Line Item lacks the `price_water_fall` mapping [Help] |

### Price log cleanup

The Price Logs Capture setup page names no retention or purge setting
[Help: `ind.pricing_set_up_price_logs_capture`], so old `PricingApiExecution` and `PricingProcessExecution`
rows probably stay until something deletes them [inferred]. Deleting an execution log record removes it from
both objects and the waterfall view keeps the details (see the API execution logs row in the table above)
[Help: `ind.pricing_view_pricing_api_execution_logs`]. The two objects share only an `ExecutionKey` string,
with no lookup between them [Repo: `scripts/erd/schema_diff/264-schema.json`], so whether an API delete of a
`PricingApiExecution` row also removes its `PricingProcessExecution` rows is part of the Open below. Until it
is settled, a cleanup job should delete both by `ExecutionKey` [inferred].

- The dev guide lists `delete()` for `PricingApiExecution`
  [Dev guide: `sforce-api-objects-pricingapiexecution`]; whether Apex and Flow deletes succeed on 264 is
  unverified.
  [Open: on 264, delete a few `PricingApiExecution` rows from anonymous Apex, from a Flow Delete Records
  element and from REST; control: a delete from the record page; for a job outside the org, a Bulk API 2.0
  hard delete of a few rows under an integration user; for each path, count
  `PricingProcessExecution` rows with the same `ExecutionKey` before and after].
- The objects are available in API version 63.0 and later
  [Dev guide: `sforce-api-objects-pricingapiexecution`]
  [Dev guide: `sforce-api-objects-pricingprocessexecution`]; that Apex saved at an earlier version fails to
  compile is [inferred] [Open: compile a class at an earlier API version
  that queries `PricingApiExecution`; control: the same class at 63 or later].
- Pricing adjustment batch jobs are a separate pair, `PricingAdjBatchJob` and `PricingAdjBatchJobLog`
  (API 62.0, `delete()` listed) [Dev guide: `sforce-api-objects-pricingadjbatchjob`]
  [Dev guide: `sforce-api-objects-pricingadjbatchjoblog`]. The four batch-job Help articles listed under
  Pricing adjustment batch jobs above name no retention setting. `PricingAdjBatchJobLog.PricingAdjBatchJobId`
  is a master-detail to `PricingAdjBatchJob` [Dev guide: `sforce-api-objects-pricingadjbatchjoblog`], so
  deleting a job should delete its log rows [inferred]. Whether a `PricingAdjBatchJob` delete works from Apex,
  Flow and REST is [Open: the same delete paths as above, on a few `PricingAdjBatchJob` rows, confirming the
  job's log rows go with it; for retention, read the oldest `CreatedDate` on a long-lived org].

## Execution

### Place Sales Transaction order of execution
[Help] `ind.pricing_understand_the_order_of_execution_for_place_sales_transaction.htm`

Save header; header triggers; sync context data in; hydrate; configuration; resolve Amend/Renew/Cancel
(ARC) data; **ARC validation** (skipped when the `validateAmendRenewCancel` request option is false; it defaults to true) [Platform behaviour, traced]; pricing = pre-pricing Apex hook, pricing logic, post-pricing Apex
hook; persist context; record triggers; sync context out; record-triggered flows. ARC validation
runs **before** the pre-pricing hook, so hook edits to Start Date or Quantity bypass ARC
validation: set them in the request payload instead.

### Quote action after a procedure changes an amended line

On an amendment, the action resolution service sets each line's action (Amend, No Change and so on)
and runs before the pricing procedure. If the procedure changes an amended line's sales price, the
action does not update until a new transaction runs. A manual price edit does update it, because the
edit happens before action resolution. The Help covers the sales price case and suggests a custom
post-pricing Apex class that updates the action [Help: `ind.qocal_amend_line_items_pricing_procedure`].

A quantity the procedure changes on a No Change line may fail at save with "Specify 0 in Quantity of the
Quote Line Item record with the action of type No Change": the check fires while the line's action is No
Change [Platform behaviour, traced in part], and the Help says a procedure change to the sales price leaves
the action unchanged [Help: `ind.qocal_amend_line_items_pricing_procedure`]; that a quantity change does
too is [inferred]. Whether the check reads the quantity before or after the procedure runs is not traced,
so a silent persist isn't ruled out. The measured refusal was of a quantity the caller sent
([quantities-from-attributes.md](../../constraint-models/references/quantities-from-attributes.md#reading-a-result)).
[Open: first confirm a procedure step can write `Quantity` back at all; then, with a step that changes a No
Change child's quantity on an amendment, check whether the error reproduces, and if it does not, read back
`Quantity` and `QuoteAction.Type` (a non-zero quantity on a No Change line is the silent case); then repeat
the same run sent with Force (expect Amend and the procedure's quantity kept), with `Skip` plus a
`QuoteAction` update to Amend, and with a post-pricing Apex class that sets Amend (expect the action to land
before the save check)].
That this is the save-time quantity check and not ARC validation is [inferred] from the check firing only
while the action is No Change
([Reading a result](../../constraint-models/references/quantities-from-attributes.md#reading-a-result)). ARC validation
runs before pricing, so it never sees procedure changes
[Help: `ind.pricing_understand_the_order_of_execution_for_place_sales_transaction`].
The Help names no fix for quantity. Routes:

- Force the configuration method on the request. `Force` accepted a non-zero quantity sent by the caller and
  set Amend [Measured: 2026-11-12, 264, scratch; caller-sent quantity, one standalone asset]; see
  [quantities-from-attributes.md](../../constraint-models/references/quantities-from-attributes.md#reading-a-result).
  Whether it helps when the procedure sets the quantity is part of the No Change check above. On a bundle
  quote, Force also turned untouched lines to Amend: the root in both runs, the other sibling in one
  [Measured: 2026-11-12, 264, scratch, one org]; see
  [amendments-and-attributes.md](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-7-constraints-apply-to-amendments-too).
- Set the action from the caller: `Skip` plus a QuoteAction update to Amend in one request was accepted and
  stayed on that line, but it let an incomplete bundle through to an order [Measured: 2026-11-12, 264,
  scratch, one org]; on a component price change it also left no detail rows and a 0 total
  [Measured: 2026-11-17, 264, fresh ent-sb0 scratch org]; see
  [amendments-and-attributes.md](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-7-constraints-apply-to-amendments-too)
  and, for the component price change,
  [Rule 3](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets).
  It covers changes the caller makes, not a rep's edit in the standard line editor [inferred]. Whether it
  holds when the procedure sets the quantity is part of the No Change check above.
- Derive the child quantity in the constraint model instead of the procedure. Configuration runs before ARC
  data resolution [Help: `ind.pricing_understand_the_order_of_execution_for_place_sales_transaction`], which
  we take to be where the action is set [inferred], so a quantity the model sets should arrive as an ordinary
  line change [inferred]. Changing the root's sizing answer on an amendment re-derived each CML-sized child as
  a delta line at its price, and activation wrote "Change / Upsells" actions [Measured: 2026-11-11, 264,
  fresh `ent-sb0` scratch org]; see
  [amendments-and-attributes.md](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets).
  On that path a changed answer resets the others to their defaults unless the root's asset action source
  rows carry node status; see
  [Rule 2](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices).
  [Open: in that run shape, read each re-derived child's `QuoteAction.Type` after pricing; control: the same
  change typed by hand in the line editor]
- A post-pricing Apex class that sets the line's action to Amend. Documented for price only; whether it
  covers quantity is part of the No Change check above.
- Proportional quantity scaling on the bundle relationship avoids the action problem when the ratio is
  fixed [inferred], but it refuses manual quantity edits on amendment, and the scale method sticks on assets,
  so a later amendment that changes a sizing answer is refused
  (`PROPORTIONAL_QUANTITY_MANUAL_UPDATE_NOT_ALLOWED`) [Measured: 2026-11-16, 264, scratch, one org]; Quick
  Rule 10 in [quantities-from-attributes.md](../../constraint-models/references/quantities-from-attributes.md#quick-rules)
  says to leave `QuantityScaleMethod` blank.

### Parallel execution
[Help] `ind.pricing_execute_pricing_elements_in_parallel.htm`

Salesforce Pricing Setup > Parallel Execution (needs the Salesforce Pricing Design Time permission) applies to **all** active procedures called from
Headless/Pricing APIs. Traced: a procedure containing a Price Propagation or Apex Action element runs sequentially (Help is silent on this), and the platform leaves Map Line Item and Pricing Setting steps out of the parallel task graph [Platform behaviour, traced]. Independent elements (no output feeding another's input) run together;
list filters run sequentially, elements inside them in parallel; waterfall sequence tags change
but execution order does not. **Map Line Item does not support parallel execution**: disable it
to use that element.

### Apex hooks
[Help] `ind.pricing_customize_pricing_procedures_with_apex_hooks.htm`, `ind.pricing_apex_hooks_best_practices.htm`

- Class implements `RevSignaling.SignalingApexProcessor`; add as an Apex-type section in the
  procedure plan, prehooks above and posthooks below the Pricing Procedure section.
- Apex must be the first or last element of the plan sequence (the Revenue Cloud process type, as Help words it).
- No DML in hooks (stale context). External callouts only when PST is triggered from the UI or
  PST API (not Apex/Flow), and not with Double Persist; they hurt performance, no SLO.
- Governor limits are cumulative; retrieve only needed data (heap).
- Prefer `leanerQueryTags` over `queryTags`; query specific tags (`LineItem`,
  `ItemProductCode`, ...) not broad `SalesTransactionItem`; request `LineItem$DmlStatus` as its
  own tag and skip DELETED items. `leanerQueryTags` returns `leanerQueryTagResult` plus a shared
  `recordsInfo` list indexed by `recordIdIndexesForPath` (0 transaction, 1 item, 2 detail).

### Runtime model and guardrails [Platform behaviour, traced]
- Per request: validate context, resolve the procedure (no procedure named: the active pricing
  recipe's default procedure), then execute elements in order. Each element runs list operation,
  payload update (decision-table lookup), calculate. The waterfall is assembled at the end and
  written back to the context.
- Delta pricing: see [Delta pricing](#delta-pricing).
- **Parallel execution:** the procedure is split into per-element tasks; independent tasks run on a
  bounded thread pool (per-request and org-wide thread caps are org values). Apex Action and Price
  Propagation elements are not eligible, and one of either makes the whole procedure run
  sequentially (runtime log: "Dependency Graph is not eligible for parallel execution"). Map Line Item (Breakdown Line Mapping) and Pricing Setting steps are skipped when the task graph is built
  (prerequisites, not parallelized) and do not block the other elements; Help still requires parallel execution off to use Map Line Item. Price Revision additionally dispatches ramp groups in parallel only when the
  procedure has at least 4 compound ramp groups; fewer run sequentially (threshold constant of 4 read in the platform).
- **Guardrails:** exceeding the procedure max runtime or element max runtime throws a timeout
  error that fails the call; saving a procedure over the max element count or exceeding the max
  procedure count is rejected at design time. Limits are org values (table below); the
  element-count check and both runtime-timeout checks are skipped only when an internal
  performance-environment gate is open (not a production path); the procedure-count check is not gated [Platform behaviour, traced].
- Version selection rank: [`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md) → section 2.

### Delta pricing

Delta pricing is an org setting (Setup > Revenue Settings > Delta Pricing for Quotes and Orders)
[Platform behaviour, traced], off unless enabled; its platform declaration marks it beta [Platform behaviour, traced],
though neither Help nor the Metadata API reference says so (Setup label not checked). Delta pricing
applies only when all of these hold: the org setting is on and Dual Persistence mode is off; the
request is a PATCH of a Quote, Order or Cart with System pricing; the header's calculation status is
Completed with Pricing or Completed with Tax (a Cart: Completed with Pricing only) with no
validation errors; and the transaction tracks its updates. Force pricing, Reprice All and any other
request reprice every line [Platform behaviour, traced]. Under delta pricing, unchanged lines are
skipped unless they depend on a changed line or the step always runs (aggregation, discount
distribution, compound uplift in Price Revision) [Platform behaviour, traced]. The repo enables it
in `config/project-scratch-def.json` and most `orgs/*.json` (not the TFID shapes), and
`prepare_rlm_org` deploys it as true from the pre settings bundle on every build, including shapes
whose definition does not set it, so an org built by `prepare_rlm_org` has it on [Repo]. Its
documented default is false [Metadata API: `meta-revenuemanagementsettings`], so an org that does
not set it has it off. When it applies, the run mode (set through configuration overrides; the
waterfall reports execution mode "Delta Pricing") starts all non-deleted lines skipped, updated
lines become roots of the dependency graph, and lines derived from them are found and repriced: a
partial PATCH reprices the edited lines plus the lines that depend on them and skips the rest; which
relations count as a dependency was not traced [Platform behaviour, traced]. A deleted line gets
error `LINE_ITEM_DELETED_IN_CONTEXT` and is not priced; Map Product and Rule Fetch also handle
deleted lines in discovery, and Asset Discovery runs only when a derived line or contributor was
updated or deleted [Platform behaviour, traced]. Help: delta pricing recalculates modified lines and
their dependents, applies automatically to updates with no validation errors that follow a
successful pricing run (otherwise a full reprice), and can't be used with Dual Persistence mode
[Help: ind.qocal_use_delta_pricing_for_quotes_and_orders]. Reprice All runs a full recalculation
whatever the delta setting [Help: ind.qocal_reprice_all_quotes_and_orders]. Compound Uplift lines
in a ramp group reprice on every run regardless of delta pricing [Help:
ind.pricing_use_the_price_revision_element_in_a_pricing_procedure]; what System PATCHes did to
compound ramp lines when measured is in [Price Revision](../../pricing-procedures/references/elements/price-revision.md).

### Pricing limits
[Help] `ind.pricing_limits.htm` (raise via Support ticket)

| Value | Default | Min | Max |
|---|---|---|---|
| Discovery procedures per org | 2000 | 1 | 10000 |
| Discovery procedure active duration | 10 s | 1 s | 60 s |
| Pricing procedures per org | 2000 | 1 | 10000 |
| Pricing procedure active duration | 1 min | 1 s | 2 min |
| Elements per discovery procedure | 50 | 2 | 100 |
| Elements per pricing procedure | 200 | 2 | 200 |
| Element active duration | 60 s | 4 ms | 80 s |
| Map Line Item mappings | 70 | 1 | 100 |
| Assignment context tag mappings | 20 (platform default 25 [Platform behaviour, traced]; see [assignment](../../pricing-procedures/references/elements/assignment.md)) | 1 | 50 |
| Line items per pricing execution (org value, API 262+) | 1000 | 1000 | 3000 |
| Sub-lines (breakdown lines) per pricing execution (API 262+) | 2000 | 1000 | 3000 |
| Threads per parallel request | 5 | 1 | 20 |
| Variables in an expression set (API 242+) | 1000 | 1 | 5000 |
| Steps in an expression set (API 242+) | 200 | 1 | 250 |
| Conditions per step (API 242+) | 200 | 1 | 200 |
| Business elements in an expression set (API 242+) | 50 | 1 | 200 |
| Context tags used in an expression set (API 248+) | 200 | 0 | 400 |
| Local list node depth in an expression set (API 262+) | 6 | 0 | 6 |
| Multi-hit decision tables per expression set version (API 264+; can differ per process type) | 10 | 1 | 25 |
| Price impacting attributes per product | 25 | 1 | 50 |
| Contributing products per derived product | 40 | 1 | 50 |
| Assets associated with one contributing asset | - | - | 50 |

The pricing-procedure count, duration and element rows, element active duration, the
price-impacting attributes row and the line-item, sub-line and thread rows match the platform's org-value
defaults and bounds; discovery procedures per org use the same procedure-count value [Platform behaviour, traced]; Map Line
Item mappings (default 70, min 1, max 100) also match the pricing settings org value, enforced at save with "The limit of {0} mappings that can be added to the Map Line Item element was reached in the org. Delete some mappings and try again." [Platform behaviour, traced]. The expression-set rows (variables through multi-hit decision tables) are Expression Set Builder org values, not on the pricing Help page; defaults, bounds and minimum API versions are from the platform [Platform behaviour, traced]. The platform disagrees with Help on these rows: Assignment mappings
default 25 (Help: 20); contributing products org value default 500, max 2000 (Help: 40/50);
assets per contributing asset org value default 100, max 1000 (Help: 50); discovery elements
and discovery duration reuse the pricing element and procedure org values (max 200 elements)
rather than Help's 2-100 and 10 s, with discovery-specific error messages [Platform behaviour, traced]. Treat Help as the published number and verify on the org
before relying on either.

The Record Action cap ("You can add up to {0} Record Action elements to an expression set.") is a fixed 10, not an org value, and its only check is in the event-orchestration usage type; pricing procedures do not hit it [Platform behaviour, traced].

Other limits [Help]: no children of sibling nodes in any context definition; element logic is
restricted to tags at Transaction Item and Transaction Header level; Connect REST returns
numbers >= 10,000,000 in plain decimal; the Invocable Headless API returns values below 0.000001
in scientific notation; stored trailing zeros are returned at full precision.

## Headless pricing inputs and the helper

`runSalesforceHeadlessPricing` prices without a quote. Inputs the run needs [Measured:
2026-11-26, 264, ent-sb0 harness build]:

- `Pricebook` and `CurrencyIsoCode` on the header and on every line. Without them `ListPrice` is empty and `NetUnitPrice` is 0.
- `ProductSellingModel` on every line. A Term Annual line (entry `UnitPrice` 3,240) with `Product`,
  `PricebookEntry`, price book and currency but no selling model priced `ListPrice` empty and `NetUnitPrice` 0,
  and the action reported no failure; with the model, `ListPrice` 3,240. A line with the model and no
  `PricebookEntry` priced 3,240 too [Measured: 2027-01-01, 264, Enterprise scratch org].
- `Product` on every line. A line with the model and `PricebookEntry` but no `Product` priced `ListPrice`
  empty and `NetUnitPrice` 0, and the action reported no failure
  [Measured: 2027-01-02, 264, Enterprise scratch org].
- End date = start + term - 1 day. A full-year end date counts one term too many (a term count of 2 for a 1-year term).
- Date-times, not bare dates; `PeriodBoundary` Anniversary; a per-line `SalesTransactionItemSource`; a root `SalesTransaction` with a `SalesTransactionItem` array and no `id` keys.

`python3 skills/expression-sets/scripts/run_headless_pricing.py --target-org <sf_alias> --procedure <name> --request <file> --pricebook <id>`
fills these in, runs one request (nothing saved) and prints each line's `ListPrice`, `NetUnitPrice`,
`NetTotalPrice` and `PricingTermCount` [Repo: `skills/expression-sets/scripts/run_headless_pricing.py`]. `--print-request` shows the body.
A header price book or currency that is absent or not a non-empty string takes `--pricebook` or `--currency`
(default USD). A header still without a book or a currency exits 2 before any query, naming the option to pass,
and so does an option given as an empty string. A line's price book and currency are its own, else the header's.
A line without `ProductSellingModel` takes its `PricebookEntry`'s model, and its product when the line has no
`Product` (that line then priced 3,240 [Measured: 2027-01-02, 264, Enterprise scratch org]); with no entry, it
takes the one model of the `Product`'s active entries in the line's price book and currency (the book alone in a
single-currency org, which has no entry currency). A product with several (QB
Additional API has Evergreen Monthly, Term Annual and Term Monthly), none, or a line with neither field
exits 2 with an `Error:` line naming the line; set `ProductSellingModel` or `PricebookEntry` on it
[Measured: 2027-01-01, 264, Enterprise scratch org].
Only on a line without a selling model, so does a `PricebookEntry`, `Product` or `Pricebook` that is present
but not 15 or 18 letters and digits, or a `CurrencyIsoCode` present but not a non-empty string (checked
before any query; a null value counts as present), or a
`PricebookEntry` that is inactive or names another product, price book or currency (not the currency in a
single-currency org) than its line. A line that carries a model is sent as given; a nested
`SalesTransactionItem` is not filled; the model's own status is not checked
[Repo: `skills/expression-sets/scripts/run_headless_pricing.py`].
It looks up the context definition `RLM_SalesTransactionContext` and its quote mapping; where an org names
them otherwise, pass `--context-definition-id` and `--context-mapping-id`.

**A line can fail inside the waterfall while the action succeeds.** A Term Defined line, quantity 1 at 15,000, with no end date and no term
prices to `NetTotalPrice=15000.0` and an empty `PricingTermCount`; the action reports `isSuccess` true, no `errors` and an empty
`pricingProcessErrors`, and `END_DATE_MISSING` appears only in the line's `PriceWaterFall` value [Measured: 2026-12-24, 264, Enterprise scratch build].
Parse `outputValues.pricingResult` and each `PriceWaterFall[].value` (both come back as JSON strings): `success` is false for that line. The script
exits 1 on such an entry, naming the line by the waterfall's `lineItemId` (the line's `SalesTransactionItemSource`) and the error code, with or without `--json`; the same line with a
2-year term returned `success` true and exit 0 [Repo: `skills/expression-sets/scripts/run_headless_pricing.py`; Measured: 2026-12-24, 264, Enterprise scratch build].
It also fails a value that carries an `error` whatever its `success` says, and an entry with `isSuccess` false or `errors`; neither shape was seen live, and the
developer guide's success sample has `error: null` [Dev guide: connect-responses-line-item-waterfall-response]; an empty error object is not counted. The request sends `isSkipWaterfall: true`, which generates the waterfall for this action (above).
When a response has no readable waterfall, or one that names fewer lines than were priced, the script prints a `WARNING:` line on stderr, also when another line failed, and keeps its exit code:
a failure inside the missing part can't be seen, so check `PricingTermCount` on Term Defined lines yourself. Failures only under a nested child or step entry
whose own `success` is true are not read.

Run live against the shipped default procedure (a 2-year Term Annual line, list 15,000, headless):
`ListPrice` 15,000, `NetTotalPrice` 30,000, `PricingTermCount` 2. Without the pricebook:
`ListPrice` empty and `NetUnitPrice` 0. With a full-year end date (start + 2 years, not minus a
day): `PricingTermCount` 3 and `NetTotalPrice` 45,000 [Measured: 2026-11-26, 264, ent-sb0
harness build]. The response carries each result's `dataPath` as a list, for example
`["CTX_Quote_1", "CTX_QuoteLineItem_2"]`.

### Compare two procedures on the same lines

To see what a changed procedure would do before making it the default, send the same request twice and change only
`pricingProcedureId`. Both procedures must use the same context definition and mapping; keep `persistContext` false so
neither run is saved. Both versions must be active, but neither has to be the default. Compare `NetUnitPrice` and
`PricingTermCount` line by
line, and include a line that should not change as the control. With the helper, run it once per `--procedure` on one
`--request` file.

Three one-time lines (list 1499, 599 and 889, the last with a 10 percent discount) priced through the default and through a
copy whose discount step was altered: the first two matched, the third was 800.1 against 879 [Measured: 2026-12-14,
264.15.3, ent-r1 harness build]. A procedure with a Promotion Execution step fails the whole call while the org's
promotions settings are off: [../../pricing-procedures/references/elements/promotion-execution.md](../../pricing-procedures/references/elements/promotion-execution.md#troubleshooting).

### Reference key, waterfall detail and the console

[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]
- The `runSalesforceHeadlessPricing` invocable has 13 inputs and no `referenceKey`; an extra `referenceKey` is dropped without an error (the row's ReferenceKey stays null). The Connect request stores it through `configurationOverrides.referenceKey`. From Apex, POST the wrapper to `connect/core-pricing/pricing`. A Lightning screen-flow session is not API-enabled; production callouts use a Named Credential.
- The Operations Console list view has a "Search Reference Key" column filter; use it to find a run.
- Per-detail waterfall: `GET connect/core-pricing/waterfall/{referenceKey}/{executionId}`; split a combined value at its last colon. A detail or line record Id in place of the key fails with `FETCH_EXPLAINABILITY_LOG_ERROR`. Reading a waterfall from Apex needs persistence on and a callout through a self-referencing Named Credential [Platform behaviour, traced; callout design not built].
- The persisted waterfall store is not SOQL-queryable ("sObject type is not supported") and has no stock report type.

### Waterfall labels and the line hover
[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]
- A waterfall row's `pricingElement.name` is the step Label. A description-only edit does not change it. An explainer message set on a step comes back on `pricingElement.description` in the persisted waterfall response, but the line-editor hover never renders it.
- The hover omits formula and assignment rows and any row that did not change the price (including a renamed volume row with no effect). It renders Override and Amount adjustments identically (currency, unlabeled) although the API returns `AdjustmentType` Override, Amount or Percentage; an amount discount shows no percent. A formula row appears only for a component named "Uplift" with a non-zero output [Platform behaviour, traced]. The default procedure's own "Uplift" step is a Price Revision step: it raised a line's net price and the hover still showed no row for it, nor for the line's formula steps, while the waterfall API returned them [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. To show a customer-readable reason, use a custom line field, not the hover.

### A post-pricing Apex hook
- Wiring and measured behaviour of an Apex section (signaling processor writing a mapped attribute): `../../pricing-wiring/references/procedure-plans-and-overlays.md` -> "An Apex section".

## Open questions

- Help does not list API execution message strings; the platform keeps them as localized labels keyed
  by code (for example `INVALID_PRICE_REVISION_FORMULA`), so a catalog needs a live sample.
