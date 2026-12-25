# Price Tracking (`MinimumPrice`)

> Release 264 / API v68.0. Sources: `ind.pricing_price_tracking.htm`,
> `ind.pricing_price_tracking_actions.htm`,
> `ind.pricing_ensure_price_transparency_using_the_price_tracking_element.htm`,
> `ind.pricing_update_your_product_price_range_entries_decision_table.htm`,
> `ind.pricing_set_price_history_tracking.htm` (referenced); shipped XML: none;
> traced platform behaviour; steps saved and run on fresh 264 scratch orgs on 2026-11-30 and
> 2026-12-07, and the element read in the Builder with tracking off on a used build on 2026-12-24 (see [Measured](#measured)).

Fetches and/or saves a product's historical minimum and maximum recorded price
for a product, selling model, price book and currency combination, so the
procedure can display or evaluate it.

## When to use it

- Price-transparency or regional-compliance display ("lowest price in last 30 days"). [Help]
- Not a price calculator: it does not change `NetUnitPrice`.

## actionType

Builder name is Price Tracking; the stored `actionType` is `MinimumPrice`
(registered with the Price Tracking icon) [Platform behaviour, traced]; [Dev guide] lists `MinimumPrice` from API 62.0. `PriceGuidance` is a different element (registered as a separate non-lookup element; Builder offers it only in orgs with an analytics pilot enabled [Platform behaviour, traced]). Its runtime reads floor, ceiling and target value percentages from context rules; its exact design-time parameters (input `ListPrice`, price and percentage outputs) were not verified [inferred]; [Dev guide] lists it from API 64.0. Do not use it for tracking.

## Configuration

| Builder field | Parameter name | Type | Required | Notes |
|---|---|---|---|---|
| Lookup table | `LookUpName`, `LookUpApiName`, `LookUpId` | Literal | yes | Help picks Price Book Entries V2 in the example; the traced test procedure uses a Product Price Range Entries table. Set `LookUpId` to the table's record Id; this repo's CCI transforms do not resolve a token for this table (see Metadata shape). [Help][Platform behaviour, traced] |
| Action Type | `selectedFunction` | Literal | yes | With price tracking off and no lookup table picked, the Builder lists only Get [Measured: 2026-12-24, 264, used Enterprise scratch build]. Stored values `Get`, `Save`, `Save and Get` (Builder constants; Help shows "Save & Get") [Platform behaviour, traced]. |
| Input: Product | `ProductId` | Parameter | yes | [Platform behaviour, traced] |
| Input: Price Book | `PricebookId` | Parameter | yes | [Platform behaviour, traced] |
| Input: Product Selling Model | per lookup table | Parameter | per Help | Inputs are generated from the lookup table's input columns, so the name is the column mapping you choose [Platform behaviour, traced] |
| Inputs for Save / Save and Get | `TrackedPrice`, `TransactionDate` | Parameter | yes | Tag names the platform reads; added when `selectedFunction` is not `Get`. `TransactionDate` is a date-time tag; the history save uses the `yyyy-MM-dd` day. All three of `TrackedPrice`, `TransactionDate` and the currency are required on the Save paths. [Platform behaviour, traced] |
| Output: Min recorded | `SavedRecordedPrice` | Parameter, output | On Get (the Builder marks it required; read with tracking off and no lookup table picked [Measured: 2026-12-24, 264, used Enterprise scratch build]) | Absent when function is `Save` [inferred]; the platform sets it only when the tag exists on the step. Help label "Saved Min Recorded Price" (`ItemRecordedPrice`). [Help][Platform behaviour, traced] |
| Output: Max recorded | `MaxRecordedPrice`, `SavedMaxRecordedPrice` | Parameter, output | | `SavedMaxRecordedPrice` exists only when the org's maximum-price-compliance preference is on and function is not `Save` [Platform behaviour, traced]. Help example maps `ItemMaxRecordedPrice_std`; the traced test procedure uses `ItemMaxRecordedPrice__std`. [Help][Platform behaviour, traced] |
| (fixed) | `sectionCount`=`0`, `IsRealTime`, `IsOutputResolutionEnabled` | Literal | yes | As on lookup elements [inferred]; the test procedure below shows `sectionCount`, `selectedFunction` and `IsRealTime`. |

## Placement and ordering

- Help example places it after List Price and Manual Discount, so it can record the final price. [Help]
- Whether it must precede or follow DDS and the aggregate tail: not stated. See [../procedure-anatomy-and-ordering.md](../procedure-anatomy-and-ordering.md).
- Top-level; the result is JSON-only (not in the waterfall). [Help]

## Rules and limits

| Rule | Source |
|---|---|
| Help: every run or simulation saves its result to Product Price History Log, and a larger same-day price "overwrites" the maximum entry. Traced: only Save and Save and Get write history (Get only reads the range table), and the overwrite is the net effect of the purge job below, not an inline overwrite. So a Get-only step may record nothing: it wrote 0 rows (see Measured). | [Help][Platform behaviour, traced]; Get wrote no rows [Measured: 2026-11-30, 264, fresh scratch build] |
| Product Price Range stores the min/max for the configured duration and is the source for Get / Save & Get. | [Help] |
| The save only inserts a Product Price History Log row (range, day, tracked price, currency) per call; it never overwrites inline, for minimum or maximum tracking. A save with no matching range row creates a new range first. Two same-day Save and Get runs seconds apart each inserted a row, at the same price [Measured: 2026-11-30, 264, fresh scratch build] and at different prices [Measured: 2026-12-07, 264, fresh scratch build], so no uniqueness check rejected the second. | [Platform behaviour, traced]; measured as noted |
| A scheduled purge job later reads rows created since its previous run, grouped by range and day. Per group it keeps one row at the minimum price (if minimum tracking is on) and one at the maximum price (if maximum tracking is on); ties keep the lowest record name, and one row survives when both are equal. All other rows for that range and day are deleted. It then recomputes the range's recorded min/max over the configured duration (null when 0). So within a day only the minimum and/or maximum row remain, per enabled tracking. With minimum tracking only, two rows of one day (450, then 405) became one, the 405 row, but the range's recorded minimum was still empty (see [Measured](#measured)). | [Platform behaviour, traced]; one row per day [Measured: 2026-12-09, 264, fresh scratch build] |
| The async save runs only when price tracking is enabled in the org. | [Platform behaviour, traced] |
| To rerun Get you must manually refresh the decision table. | [Help] |
| If maximum tracking is enabled in Price Tracking History settings but the Product Price Range Entries decision table lacks `MaxRecordedPrice`, the procedure fails at execution. | [Help] |
| New enablement with both min and max: use predefined Product Price Range Entries V2. | [Help] |

## Metadata shape

Parameter names and values from a platform test procedure (not shipped here); the flags follow
the shipped convention for inputs and outputs. The `__...__` values are placeholders you
replace yourself: `LookUpId` is the decision table's record Id, and this repo's CCI
transforms resolve only the `__LOOKUPID_*__` tokens of the shipped tables, not this one.

```xml
<steps>
  <actionType>MinimumPrice</actionType>
  <customElement>
    <parameters><input>true</input><name>ProductId</name><output>false</output><type>Parameter</type><value>Product</value></parameters>
    <parameters><input>true</input><name>PricebookId</name><output>false</output><type>Parameter</type><value>PriceBooks</value></parameters>
    <parameters><input>true</input><name>LookUpName</name><output>false</output><type>Literal</type><value>__TRACKING_TABLE_NAME__</value></parameters>
    <parameters><input>true</input><name>LookUpApiName</name><output>false</output><type>Literal</type><value>__TRACKING_TABLE_API_NAME__</value></parameters>
    <parameters><input>true</input><name>LookUpId</name><output>false</output><type>Literal</type><value>__PRICE_RANGE_TABLE_ID__</value></parameters>
    <parameters><input>true</input><name>sectionCount</name><output>false</output><type>Literal</type><value>0</value></parameters>
    <parameters><input>true</input><name>selectedFunction</name><output>false</output><type>Literal</type><value>Get</value></parameters>
    <parameters><input>true</input><name>IsRealTime</name><output>false</output><type>Literal</type><value>false</value></parameters>
    <parameters><input>false</input><name>MaxRecordedPrice</name><output>true</output><type>Parameter</type><value>__MAX_TAG__</value></parameters>
    <parameters><input>false</input><name>SavedRecordedPrice</name><output>true</output><type>Parameter</type><value>__MIN_TAG__</value></parameters>
  </customElement>
  <name>PriceTracking</name>
  <stepType>BusinessKnowledgeModel</stepType>
</steps>
```

Decision table work: `../../../decision-tables/SKILL.md`.

## Shipped in this repo (snapshot)

None. Discover live:
`python scripts/expression_sets/describe_expression_set.py --target-org <sf_alias> --developer-name <name> --params`

## Verify

1. Simulate; read the min/max output tags in the JSON (not waterfall). [Help] With tracking enabled, a Save or Save and Get run writes history even from Simulate, and the daily purge keeps the extreme rows, so a deliberately low or high test price can become the recorded minimum or maximum. Test with realistic prices, in a sandbox or disposable org. [Help][Platform behaviour, traced][inferred]
2. Query Product Price Range / Product Price History Log for the product, selling model and price book. (Object names per Help.)
3. If Get returns stale values, refresh the decision table. [Help]

## Runtime behavior [Platform behaviour, traced]

- Function `Save` with `TrackedPrice` on the step skips the lookup and goes straight to the insert list. Save and Get runs the lookup first: one matching range row adds history for that range, none creates a new range, more than one logs a duplicate-lookup error. History is written by an asynchronous job, only when price tracking is enabled, so rows appear after the transaction. Get only reads the lookup (the Product Price Range table).
- For Save, the other lookup input columns plus `TrackedPrice` and `TransactionDate` are what is stored.
- Output tags: the platform sets `SavedRecordedPrice` (min) and `SavedMaxRecordedPrice` (max) only when the tag exists in the step.
- Multiple-output resolution is supported (candidate priority and resolution strategy). An inactive or unknown strategy logs `RESOLUTION_STRATEGY_NOT_ACTIVE`; an invalid strategy formula logs `RESOLUTION_FORMULA_ERROR`; the winner's min/max are written to the output tags. With resolution on, Help says a line with no matching row stops pricing as a configuration error (no zero, no skip) [Help]; not checked against the platform. The one probe on List Price (not Price Tracking) saw no error in the overall response (line-level not read) [Measured: 2026-11-30, 264, fresh scratch build], see [output resolution](../operations-and-troubleshooting.md#4-procedure-output-resolution).

## Troubleshooting

| Symptom / error | Cause | Fix |
|---|---|---|
| Procedure fails after enabling max tracking | Decision table lacks `MaxRecordedPrice` | Deactivate, add result, reactivate, or use V2 [Help] |
| Run-time failure (error code `INVALID_INPUT`) before any line is priced | Maximum-price preference is on and the step's output parameters do not include `MaxRecordedPrice` (the lookup table lacks that result column) | Add `MaxRecordedPrice` to the table and step outputs [Platform behaviour, traced] |
| Line error `TRACKED_PRICE_NULL` ("Specify a valid tracked price value and try again."), `TRANSACTION_DATE_NULL` ("Specify a valid transaction date and try again."), `CURRENCY_ISO_CODE_NULL` ("Specify a valid currency ISO code and try again.") | The tag is on the step but empty for the line; the currency error also needs price tracking enabled in the org. Skipped when the tag is not on the step | Map `TrackedPrice`, `TransactionDate`, currency [Platform behaviour, traced] |
| `UNEXPECTED_ERROR_DURING_LOOKUP` | Lookup failed unexpectedly | Check the lookup table and rerun [Platform behaviour, traced] |
| Get returns old value | Table not refreshed | Refresh table [Help] |
| `runSalesforceHeadlessPricing` fails with "The rule API name Salesforce Default Pricing Discovery Procedure is invalid" | Seen after price tracking was enabled on a built org, when the request sends neither `discoveryProcedure` nor `skipDiscovery` | Pass `discoveryProcedure` `RLM_DefaultPricingDiscoveryProcedure` (it must have an active version), or call `POST /connect/core-pricing/pricing` [Measured: 2026-11-30 and 2026-12-07, 264, fresh scratch builds]; see [Measured](#measured) |
| Few history-log rows per day | Purge job deleted all but the day's minimum and/or maximum row | Expected [Platform behaviour, traced]; Help describes the same-day maximum overwrite [Help] |

## Help coverage
- `ind.pricing_set_price_history_tracking.htm`: enablement only; enable min and/or max, duration up to 30 days (default 7); changing it resets the daily jobs and can distort history and prices [Help].
- `ind.pricing_price_tracking_actions.htm`: defines Get, Save, Save & Get only; reflected above.

## Measured
- Enabling: deploy an `IndustriesPricing` settings file (type `IndustriesPricingSettings`, mdapi
  `settings/IndustriesPricing.settings`) with `enableLowestPriceCompliance` true. The repo ships
  `unpackaged/pre/2_settings/IndustriesPricing.settings-meta.xml` with it false, and a rebuild or
  `ensure_pricing_schedules` redeploys that file, so enable it after the build or in an overlay. [Repo]
  The deploy that set it to true succeeded, and a describe of `ProductPriceRange` and `ProductPriceHistoryLog` then returned both objects. The
  earlier precheck on the same org, before the deploy, found neither sObject.
  [Measured: 2026-11-30, 264, fresh scratch build]
  What a later redeploy of the shipped false values does is not known: Setup says the setting can't be disabled
  (below). [Open: redeploy the shipped file with tracking on, then read the setting back]
- **After that deploy, `runSalesforceHeadlessPricing` sent with neither `discoveryProcedure` nor `skipDiscovery`
  failed.** On two built orgs the REST action then returned
  "The rule API name Salesforce Default Pricing Discovery Procedure is invalid"
  [Measured: 2026-11-30 and 2026-12-07, 264, two fresh scratch builds]. On the second org the same call had completed
  shortly before the deploy; that the deploy is the cause is [inferred], since turning tracking off again was not tried (Setup says it can't be).
  - What worked: passing `discoveryProcedure` `RLM_DefaultPricingDiscoveryProcedure` in the same action
    [Measured: 2026-11-30, 264, fresh scratch build], or calling `POST /connect/core-pricing/pricing` instead,
    which named no discovery procedure [Measured: 2026-12-07, 264, fresh scratch build].
  - `RLM_DefaultPricingDiscoveryProcedure` needs an active version. The repo ships it Inactive, and the build activates it only when
    `Salesforce_Default_Pricing_Discovery_Procedure` is absent [Repo: tasks/rlm_reconfigure_expression_set.py], so check
    it first.
  - On the second org `Salesforce_Default_Pricing_Discovery_Procedure` was absent after the build, and was created and
    active right after the deploy. Running `reconfigure_pricing_discovery`, deactivating that procedure, and activating it
    again each left the call failing [Measured: 2026-12-07, 264, fresh scratch build].
  - Not checked: `skipDiscovery` `true`, which `scripts/expression_sets/run_headless_pricing.py` sends, and saving a
    quote in the UI. Enable tracking on a disposable org first. [Open: with price tracking on, run that script and save
    a quote in the UI]
- **With tracking off, the Builder still offers the Price Tracking element.** On an unsaved step with no lookup table
  picked, the Action Type list held Get alone and the only output was Saved Min Recorded Price (required).
  `ProductPriceRange` was not a supported object and no Product Price Range table existed, so there was no range table
  to pick; whether picking another table changes the list wasn't tested. Turn tracking on before you add the step.
  [Measured: 2026-12-24, 264, used Enterprise scratch build]
- Setup > Salesforce Pricing Setup > Price Tracking History carries this warning: "Once you enable this setting, you
  can't disable it." Try it on a disposable org. [Measured: 2026-12-24, 264, used Enterprise scratch build]
- Step shape that saved and ran: `MinimumPrice` after List Price, inputs `ProductId`, `PricebookId`,
  `ProductSellingModelId`, `CurrencyIsoCode`, the Product Price Range Entries V2 table; Save adds
  `TrackedPrice` and `TransactionDate`. Two saves were refused: an output bound to a name that is
  not a context tag (`ItemMaxRecordedPrice`) failed with "Select either a context tag or constant";
  and a variable declared with the name of an existing tag (`ItemRecordedPrice`) failed with
  "A context variable ... already exists".
  [Measured: 2026-11-30, 264, fresh scratch build]
- Get, run twice: 0 range rows and 0 history rows. Save and Get, run twice: 1 range row and 2 history
  rows (one per run, tracked price 450); both runs were seconds apart on the same day and no purge
  ran in that window. The asynchronous write is [Platform behaviour, traced]; no delay was timed. The platform holds, Help ("every
  run writes") does not. The larger-same-day-overwrite claim was not exercised (one price only).
  [Measured: 2026-11-30, 264, fresh scratch build]
- Maximum-price tracking was off (only `enableLowestPriceCompliance` was set; it is the
  minimum-price switch [Dev guide: meta-industriespricingsettings]; `enableHighestPriceCompliance`, the
  separate maximum switch, stayed off), so the step had no `MaxRecordedPrice` output and the
  `SavedMaxRecordedPrice` path was not exercised.
  [Measured: 2026-11-30, 264, fresh scratch build]
- Same-day purge, minimum tracking only: two Save and Get runs 22 seconds apart, at net 450 and then 405, each
  inserted a history row with the same date [Measured: 2026-12-07, 264, fresh scratch build]. Two days later only the
  405 row was left. The 450 row was hard-deleted: a query that includes deleted rows did not return it. The range
  row had last been modified at 02:00 UTC, less than two hours after the saves, and no scheduled or Apex job for the
  purge was visible. 405 was both the lowest and the latest price, so this run fits the traced rule (keep the
  minimum) but does not prove it. The range row's recorded minimum was still empty.
  [Measured: 2026-12-09, 264, fresh scratch build]

## Open questions
- Which same-day row the purge keeps when the lowest price is not the latest. [Open: with minimum tracking on, save
  405 and then 450 on one day, and read the history after the next purge]
- Why the range's recorded minimum stayed empty after the purge, when the trace says the purge recomputes it. [Open:
  read the configured duration and the range row after a purge on an org with saves on several days]
- What the Builder step offers with Price Tracking History turned on, compared with the tracking-off reading under
  [Measured](#measured). [Open: with minimum tracking on, then maximum too, open the step and read its lookup tables,
  actions and outputs, before and after picking a table]
