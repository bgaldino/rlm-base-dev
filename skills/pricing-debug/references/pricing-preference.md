# Pricing Debug: Pricing Preference and the Persisted Waterfall

Day-2 facts a partner needs after the first build: how to stop or force
repricing on a transaction type, and where the stored waterfall can be read. How to make a deployed procedure take effect is in
[*After a deploy*](../../pricing-procedures/references/operations-and-troubleshooting.md#after-a-deploy-cycle-the-plan-version-then-refresh-the-tables). Companion to
[`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md) (versions, plans),
[`symptoms.md`](symptoms.md) (symptoms) and
[`runtime-and-observability.md`](runtime-and-observability.md) (waterfall call shapes). Source tags are defined in
`skills/skill-authoring/SKILL.md`.

## 1. Pricing preference: Force, System, Skip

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
  the executor has a separate catalog-rates enum, since its execute overload adds `catalogRatesPreferenceEnum`
  [Dev guide: apex-class-revsalestrxn-placesalestransactionexecutor] [Open: set the input to Skip in an Agentforce Quoting flow and place a line; if `NetUnitPrice` and `TotalPrice` stay null the input skips pricing, if only rate-card entries are missing it skips catalog rates].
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
  `OrderItem.EndDate`: null means the type default skips pricing, populated means it does not]. When an order must be repriced after the fact, send one Force call [inferred].
- **Force clears an incomplete flag.** After Create Contract From Quote, `Quote.ValidationResult` is
  `TransactionIncomplete`, and one Force reprice (Place Sales Transaction, `pricingPref` Force,
  `configurationMethod` Skip) clears it. A reprice request needs the Quote record in its graph (a graph with only a
  line PATCH returns "No quote found in the record list") [Measured: 2026-11-28, 264, scratch]
  [Repo: skills/rlm-business-apis/SKILL.md]; the Force and `TransactionIncomplete` steps are in
  [`../../salesforce-contracts/references/contract-record-behaviors.md`](../../salesforce-contracts/references/contract-record-behaviors.md)
  [Repo: skills/salesforce-contracts/references/contract-record-behaviors.md].
- **System is not Force.** A System reprice of a changed line can price only the delta, which is why a cloned ramp
  segment's unedited lines can keep their clone-time price (edited lines and their dependents re-run); see
  [`../../ramped-quotes/references/pitfalls.md`](../../ramped-quotes/references/pitfalls.md).

## 2. Reading a saved line's waterfall

The waterfall stored for a priced line may not be reachable by SOQL or a report; no queryable object was found in this repo's searches of the Help and developer-guide snapshots [inferred]
[Open: run `sf sobject list -o <sf_alias> | rg -i waterfall` and describe each hit; a queryable object with line-level rows means SOQL works, no hit means the API is the only read]. Three surfaces read it:

- **API.** Split `QuoteLineItem.PriceWaterfallIdentifier` at the last colon and call
  `GET /connect/core-pricing/waterfall/<ref>/<executionId>` (the record id of the line, or an execution key, returns an
  explainability error) [Measured: 2026-11-11, 264, fresh scratch org; see runtime-and-observability.md]. A 264 org built
  from main returned a 22-element waterfall for a freshly placed quote line; this count comes from a separate run from
  the 21 in [*After a deploy*](../../pricing-procedures/references/operations-and-troubleshooting.md#after-a-deploy-cycle-the-plan-version-then-refresh-the-tables) and the two are not compared [Measured: 2026-11-28, 264, scratch]. Persistence must be on (Salesforce Pricing Setup > Price Waterfall Persistence)
  [Help: ind.pricing_set_price_waterfall_persistence].
- **Operations Console.** A pricing API execution log shows its status on the Details and Debug Details tabs; deleting
  the log record leaves the API execution details in the Price Waterfall view of the pricing procedure
  [Help: ind.pricing_view_pricing_api_execution_logs].
- **Rep view.** On an order, hover over Net Unit Price in the line editor to see the waterfall (bundles, tiers,
  attributes, derived and contract prices) [Help: ind.qocal_view_and_edit_orders]. The same hover works on a quote line
  [Help: ind.qocal_view_and_edit_quotes].

Reporting across many lines from the waterfall is therefore unlikely to work (see the [Open] in this section); for a reportable margin or term value, write the
number to a line field in the procedure instead (`../../pricing-setup/examples/full-term-value.md`).
