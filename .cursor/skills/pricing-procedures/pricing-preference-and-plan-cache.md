# Pricing preference, the procedure plan cache and the persisted waterfall

Day-2 facts a partner needs after the first build: how to make a deployed procedure take effect, how to stop or force
repricing on a transaction type, and where the stored waterfall can be read. Companion to
[`operations-and-troubleshooting.md`](operations-and-troubleshooting.md) (versions, plans, symptoms) and
[`runtime-and-observability.md`](runtime-and-observability.md) (waterfall call shapes). Source tags are defined in
`.cursor/skills/skill-authoring/SKILL.md`.

## 1. After a deploy: cycle the plan version, then refresh the tables

A deployed procedure may not take effect on a plan version that is already active, so the recipe below cycles the
version. That a procedure plan is read through a cache, what keys it, how long an entry lives and what evicts it is not
documented in the Help or developer-guide snapshot for this release, so none of that is stated here; the hypothesis the
recipe rests on is in the [Open] below.

Recipe after deploying or editing a procedure that an active plan version runs:

1. Plan-version deactivation around a deploy is the repo's own mechanic
   [Repo: .cursor/skills/pricing-wiring/SKILL.md, Active version update failures]. So deactivate the `ProcedurePlanDefinitionVersion`
   (`IsActive = false`), deploy, then set `IsActive = true` again. A pipeline that leaves the version active may leave the old plan in effect (hypothesis, see the [Open] below).
2. Refresh the decision tables the procedure reads after the activation rather than before, so the refreshed lookups
   are read by the plan version that is live [inferred]. (The decision-tables timing rule concerns source data, not
   plan activation: `../decision-tables/SKILL.md`.)
3. Price one line and read its waterfall (section 3) to confirm the new step ran.

Query to find the version to cycle:

```bash
sf data query -o <sf_alias> -q "SELECT Id, IsActive, Rank, ProcedurePlanDefinition.DeveloperName FROM ProcedurePlanDefinitionVersion"
```

[Open: the hypothesis that a plan cache exists, that an `IsActive` change on the plan version evicts it and that nothing else a deploy does is not measured, so the cycle in step 1 is a precaution, not a proven requirement. Activating the
shipped plan version and forcing a reprice changed nothing visible, because the plan runs the same pricing procedure as
the default (21 waterfall elements before and after, counted on the pricing run made for that comparison) [Measured: 2026-11-28, 264, scratch], so that comparison cannot
tell a cached plan from a fresh one. Settle by giving the plan a procedure whose output differs (a step that sets a
visible value): price a quote line, change that step with the plan version deactivated for the deploy, price again
before reactivating and record whether the old result persists, then reactivate and price again.]

A related cache is documented for a pricing procedure with parallel execution on: custom tag mappings are cached when
the procedure is activated, so deactivate and reactivate the procedure after modifying a custom tag mapping in a rule library version
[Help: ind.pricing_procedure_plan_limits]. Decision-table
lookups in the shipped procedures have a shorter note in
[`elements/decision-table-lookups.md`](elements/decision-table-lookups.md#plan-cache-after-a-deploy).

## 2. Pricing preference: Force, System, Skip

The preference decides whether Place Sales Transaction runs the price calculation step. It is set in two places and
they take the same three values: `Force`, `Skip` and `System`.

| Value | Meaning | Source |
|---|---|---|
| `Force` | Reprices all lines | [Dev guide: tooling-api-objects-transactionprocessingtype] |
| `System` | Delta pricing on the unprocessed lines when Delta Pricing is on in the org | [Dev guide: tooling-api-objects-transactionprocessingtype] |
| `Skip` | Skips the pricing request on all lines | [Dev guide: tooling-api-objects-transactionprocessingtype] |

- **On the call.** `pricingPref` in a Place Sales Transaction request, `PricingPreferenceEnum` in
  `PlaceSalesTransactionExecutor`, and the flow action input that Help labels Catalog Rates Preferences and describes
  as how Revenue Cloud prices the quote or order (default System) [Dev guide: apex-enum-revsalestrxn-pricingpreferenceenum]
  [Help: ind.qocal_invoke_place_sales_transaction_in_a_flow]. The enum page lists all three values, with System as the
  default; shipped code calls System
  [Repo: unpackaged/post_agents/classes/RLM_AI_ProductAttributeSaveService.cls]. The Order ingestion enum is a
  separate type with the same three values [Dev guide: apex-enum-commerceorders-pricingpreferenceenum]. The Help label
  looks swapped: the next input, Configuration Method (Fetch or Skip), is described as fetching rate card entries, and
  the executor has a separate catalog-rates enum [Open: set the input in an Agentforce Quoting flow and read which
  behaviour changes].
- **On the transaction type.** `TransactionProcessingType.PricingPreference` (Tooling API, API version 65.0 and later;
  `TaxPreference` Skip, also 65.0 and later, and `RatingPreference` Fetch, 66.0 and later and only when Rate Management
  is enabled, sit beside it) sets the default for a type, for example
  `PricingPreference` Skip for an order type that must keep the quoted prices
  [Dev guide: tooling-api-objects-transactionprocessingtype].
- **Skip leaves the dates and totals unset.** A direct order placed with `pricingPref` Skip and a 12-month
  subscription term left `OrderItem.EndDate` and `TotalLineAmount` null, while the same order placed with Force had
  both populated [Measured: 2026-11-28, 264, scratch]. Skip also needs a price on the line: without `UnitPrice` the
  place call failed with `FIELD_INTEGRITY_EXCEPTION` ("Order Products must have a unit price or total product amount")
  [Measured: 2026-11-28, 264, scratch]. The `TransactionProcessingType` default was not measured, only the call
  parameter [Open: set `PricingPreference` Skip on a transaction type, place an order under it and read
  `OrderItem.EndDate`]. When an order must be repriced after the fact, send one Force call [inferred].
- **Force clears an incomplete flag.** After Create Contract From Quote, `Quote.ValidationResult` is
  `TransactionIncomplete`, and one Force reprice (Place Sales Transaction, `pricingPref` Force,
  `configurationMethod` Skip) clears it. A reprice request needs the Quote record in its graph (a graph with only a
  line PATCH returns "No quote found in the record list") [Measured: 2026-11-28, 264, scratch]
  [Repo: .cursor/skills/rlm-business-apis/SKILL.md]; the Force and `TransactionIncomplete` steps are in
  [`../salesforce-contracts/contract-record-behaviors.md`](../salesforce-contracts/contract-record-behaviors.md)
  [Repo: .cursor/skills/salesforce-contracts/contract-record-behaviors.md].
- **System is not Force.** A System reprice of a changed line can price only the delta, which is why a cloned ramp
  segment's unedited lines can keep their clone-time price (edited lines and their dependents re-run); see
  [`../ramped-quotes/pitfalls.md`](../ramped-quotes/pitfalls.md).

## 3. Reading a saved line's waterfall

The waterfall stored for a priced line may not be reachable by SOQL or a report; no queryable object was found
[Open: describe the org for a waterfall object and query it]. Three surfaces read it:

- **API.** Split `QuoteLineItem.PriceWaterfallIdentifier` at the last colon and call
  `GET /connect/core-pricing/waterfall/<ref>/<executionId>` (the record id of the line, or an execution key, returns an
  explainability error) [Measured: 2026-11-11, 264, fresh scratch org; see runtime-and-observability.md]. A 264 org built
  from main returned a 22-element waterfall for a freshly placed quote line; this count comes from a separate run from
  the 21 in section 1 and the two are not compared [Measured: 2026-11-28, 264, scratch]. Persistence must be on (Salesforce Pricing Setup > Price Waterfall Persistence)
  [Help: ind.pricing_set_price_waterfall_persistence].
- **Operations Console.** A pricing API execution log shows its status on the Details and Debug Details tabs; deleting
  the log record leaves the API execution details in the Price Waterfall view of the pricing procedure
  [Help: ind.pricing_view_pricing_api_execution_logs].
- **Rep view.** On an order, hover over Net Unit Price in the line editor to see the waterfall (bundles, tiers,
  attributes, derived and contract prices) [Help: ind.qocal_view_and_edit_orders]. The same hover works on a quote line
  [Help: ind.qocal_view_and_edit_quotes].

Reporting across many lines from the waterfall is therefore unlikely to work (see the [Open] in this section); for a reportable margin or term value, write the
number to a line field in the procedure instead (`../pricing-setup/scenarios/full-term-value.md`).
