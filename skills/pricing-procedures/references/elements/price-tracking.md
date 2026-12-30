# Price Tracking (`MinimumPrice`)

> Release 264 / API v68.0. Sources: `ind.pricing_price_tracking.htm`,
> `ind.pricing_price_tracking_actions.htm`,
> `ind.pricing_ensure_price_transparency_using_the_price_tracking_element.htm`,
> `ind.pricing_update_your_product_price_range_entries_decision_table.htm`,
> `ind.pricing_set_price_history_tracking.htm` (referenced); shipped XML: none;
> traced platform behaviour; steps saved and run on fresh 264 scratch orgs on 2026-11-30 and
> 2026-12-07, and the element read in the Builder with tracking off on a used build on 2026-12-24; pricing, the Builder step, the
> purge and turning tracking off again checked on a second used build the same day; turning it on again, the history duration, several
> days of history, Get after a refresh and the steps on the pages checked on 2026-12-25 to 2026-12-30 (see [Measured](#measured)).

Fetches and/or saves a product's historical minimum and maximum recorded price
for a product, selling model, price book and currency combination, so the
procedure can display or evaluate it.

## When to use it

- Price-transparency or regional-compliance display ("lowest price in last 30 days"). [Help]
- Not a price calculator: it does not change `NetUnitPrice`.

## Before you turn tracking on or off

**Try it on a disposable org first, and don't count on being able to undo it on a real one.** Setup warns that once
tracking is enabled you can't disable it [Measured: 2026-12-24, 264, used Enterprise scratch build]. A settings deploy did turn it off, twice on one scratch
org, the second time after tracking had been turned on again in Setup [Measured: 2026-12-24 and 2026-12-26, 264, one used
Enterprise scratch build]. The history objects could not be read after either deploy. The stored price history was seen to
come back once, when tracking was turned on again about 31 hours after the first deploy (details under
[Measured](#measured)). Every step on this page that turns tracking on or off, or adds the maximum, comes with this caution.

## actionType

Builder name is Price Tracking; the stored `actionType` is `MinimumPrice`
(registered with the Price Tracking icon) [Platform behaviour, traced]; [Dev guide] lists `MinimumPrice` from API 62.0. `PriceGuidance` is a different element (registered as a separate non-lookup element; Builder offers it only in orgs with an analytics pilot enabled [Platform behaviour, traced]). Its runtime reads floor, ceiling and target value percentages from context rules; its exact design-time parameters (input `ListPrice`, price and percentage outputs) were not verified [inferred]; [Dev guide] lists it from API 64.0. Do not use it for tracking.

## Configuration

| Builder field | Parameter name | Type | Required | Notes |
|---|---|---|---|---|
| Lookup table | `LookUpName`, `LookUpApiName`, `LookUpId` | Literal | yes | Help picks Price Book Entries V2 in the example; the traced test procedure uses a Product Price Range Entries table. Set `LookUpId` to the table's record Id; this repo's CCI transforms do not resolve a token for this table (see Metadata shape). [Help][Platform behaviour, traced] |
| Action Type | `selectedFunction` | Literal | yes | The Builder lists only Get with price tracking off [Measured: 2026-12-24, 264, used Enterprise scratch build], and Get, Save, and Save and Get with minimum tracking on; both read before a lookup table was picked [Measured: 2026-12-24, 264, second used Enterprise scratch build]. Stored values `Get`, `Save`, `Save and Get` (Builder constants; Help shows "Save & Get") [Platform behaviour, traced]. |
| Input: Product | `ProductId` | Parameter | yes | [Platform behaviour, traced] |
| Input: Price Book | `PricebookId` | Parameter | yes | [Platform behaviour, traced] |
| Input: Product Selling Model | per lookup table | Parameter | per Help | Inputs are generated from the lookup table's input columns, so the name is the column mapping you choose [Platform behaviour, traced] |
| Inputs for Save / Save and Get | `TrackedPrice`, `TransactionDate` | Parameter | yes | Tag names the platform reads; added when `selectedFunction` is not `Get`. `TransactionDate` is a date-time tag; the history save uses the `yyyy-MM-dd` day. All three of `TrackedPrice`, `TransactionDate` and the currency are required on the Save paths. [Platform behaviour, traced] |
| Output: Min recorded | `SavedRecordedPrice` | Parameter, output | On Get, and on Save and Get (the Builder marks it required on both [Measured: 2026-12-24, 264, used and second used Enterprise scratch builds]) | Absent when the function is `Save` [Measured: 2026-12-24, 264, second used Enterprise scratch build]; the platform sets it only when the tag exists on the step. Help label "Saved Min Recorded Price" (`ItemRecordedPrice`). [Help][Platform behaviour, traced] |
| Output: Max recorded | `MaxRecordedPrice`, `SavedMaxRecordedPrice` | Parameter, output | `SavedMaxRecordedPrice`: on Get, and on Save and Get, with maximum tracking on | `SavedMaxRecordedPrice` exists only when the org's maximum-price-compliance preference is on and function is not `Save` [Platform behaviour, traced]. The Builder agrees: with maximum tracking on, Get and Save and Get each showed Saved Max Recorded Price, required [Measured: 2026-12-24, 264, second used Enterprise scratch build]. Help example maps `ItemMaxRecordedPrice_std`; the traced test procedure uses `ItemMaxRecordedPrice__std`. [Help][Platform behaviour, traced] |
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
| A scheduled purge job later reads rows created since its previous run, grouped by range and day. Per group it keeps one row at the minimum price (if minimum tracking is on) and one at the maximum price (if maximum tracking is on); ties keep the lowest record name, and one row survives when both are equal. All other rows for that range and day are deleted. It then recomputes the range's recorded min/max over the configured duration (null when 0). So within a day only the minimum and/or maximum row remain, per enabled tracking. With minimum tracking only, the 405 row was kept in both orders, 450 then 405 and 405 then 450, so it keeps the lowest and not the latest (see [Measured](#measured)). | [Platform behaviour, traced]; minimum kept [Measured: 2026-12-09, 264, fresh scratch build; 2026-12-24, 264, second used Enterprise scratch build] |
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
`python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> --developer-name <name> --params`

## Verify

1. Simulate; read the min/max output tags in the JSON (not waterfall). [Help] On a real quote (Auto-fill with the quote's id), first empty the date boxes that still hold sample text such as `<<yyyy-MM-dd>>…`: the form refuses them. The price details on the page listed neither the tracking step nor the recorded price; the JSON section wasn't opened [Measured: 2026-12-30, 264, one Enterprise scratch build]. With tracking enabled, a Save or Save and Get run writes history even from Simulate, and the daily purge keeps the extreme rows, so a deliberately low or high test price can become the recorded minimum or maximum. Test with realistic prices, in a sandbox or disposable org. [Help][Platform behaviour, traced][inferred]
2. Query Product Price Range / Product Price History Log for the product, selling model and price book. (Object names per Help.)
3. If Get returns stale or empty values, refresh the decision table [Help]; the path is under [Troubleshooting](#troubleshooting).

## Runtime behavior [Platform behaviour, traced]

- Function `Save` with `TrackedPrice` on the step skips the lookup and goes straight to the insert list. Save and Get runs the lookup first: one matching range row adds history for that range, none creates a new range, more than one logs a duplicate-lookup error. History is written by an asynchronous job, only when price tracking is enabled, so rows appear after the transaction. Get only reads the lookup (the Product Price Range table).
- For Save, the other lookup input columns plus `TrackedPrice` and `TransactionDate` are what is stored.
- Output tags: the platform sets `SavedRecordedPrice` (min) and `SavedMaxRecordedPrice` (max) only when the tag exists in the step.
- Multiple-output resolution is supported (candidate priority and resolution strategy). An inactive or unknown strategy logs `RESOLUTION_STRATEGY_NOT_ACTIVE`; an invalid strategy formula logs `RESOLUTION_FORMULA_ERROR`; the winner's min/max are written to the output tags. With resolution on, Help says a line with no matching row stops pricing as a configuration error (no zero, no skip) [Help]; not checked against the platform. The one probe on List Price (not Price Tracking) saw no error in the overall response (line-level not read) [Measured: 2026-11-30, 264, fresh scratch build], see [output resolution](../operations-and-troubleshooting.md#4-procedure-output-resolution).

## Troubleshooting

| Symptom / error | Cause | Fix |
|---|---|---|
| Procedure fails after enabling max tracking | Decision table lacks `MaxRecordedPrice` | Deactivate the table, add the result, reactivate it, or use V2 [Help]. Don't turn tracking off to get past it ([why](#before-you-turn-tracking-on-or-off)) |
| Run-time failure (error code `INVALID_INPUT`) before any line is priced | Maximum-price preference is on and the step's output parameters do not include `MaxRecordedPrice` (the lookup table lacks that result column) | Add `MaxRecordedPrice` to the table and step outputs [Platform behaviour, traced]. Not seen with the V2 table, which has the column: a Save and Get step with neither `MaxRecordedPrice` nor `SavedMaxRecordedPrice` bound, saved before maximum tracking was turned on, completed, priced the line and wrote its history row with maximum tracking on [Measured: 2026-12-24, 264, second used Enterprise scratch build]. That leaves the missing table column as the likely trigger [inferred] |
| Line error `TRACKED_PRICE_NULL` ("Specify a valid tracked price value and try again."), `TRANSACTION_DATE_NULL` ("Specify a valid transaction date and try again."), `CURRENCY_ISO_CODE_NULL` ("Specify a valid currency ISO code and try again.") | The tag is on the step but empty for the line; the currency error also needs price tracking enabled in the org. Skipped when the tag is not on the step | Map `TrackedPrice`, `TransactionDate`, currency [Platform behaviour, traced] |
| `UNEXPECTED_ERROR_DURING_LOOKUP` | Lookup failed unexpectedly | Check the lookup table and rerun [Platform behaviour, traced] |
| Get returns an old or empty value | Range table not refreshed since the minimum was recorded. Neither daily change of the range row refreshed it [Measured: 2026-12-27 and 2026-12-30, 264, two Enterprise scratch builds] | Refresh the table [Help]: on the page of **Product Price Range Entries V2**, listed under **Setup > Decision Tables**, click **Refresh** (the list was opened by its address, not through the menu), wait for Last Refreshed Date to change, then run Get again. The Lookup Tables list in the App Launcher didn't show the range tables [Measured: 2026-12-30, 264, one Enterprise scratch build] |
| Simulate fails with "Invalid tag attribute name key: ItemProductAmount" | The step can simulate: another procedure with it simulated cleanly on the same quote. The failing clone wasn't retried without the step, so an interaction on that clone isn't ruled out. Seen once, on a clone saved in the Builder and never activated, whose form listed 104 tags its steps don't use, that one included [Measured: 2026-12-30, 264, one Enterprise scratch build]. Why its form listed them isn't known. The quote mapping doesn't map the attribute behind that tag, which may be why the run was refused [inferred] | None tested |
| Repricing a quote from its page records nothing, with tracking on | The org's default pricing procedure has no Price Tracking step that saves [Measured: 2026-12-30, 264, one Enterprise scratch build] | See the quote page bullet under [Measured](#measured) |
| `runSalesforceHeadlessPricing` fails with "The rule API name Salesforce Default Pricing Discovery Procedure is invalid" | The request sends neither `discoveryProcedure` nor `skipDiscovery`, and `Salesforce_Default_Pricing_Discovery_Procedure` is present: the same request priced on an org without it, so its presence looks like the cause [inferred]. Seen after price tracking was enabled on a built org, and on another with tracking off | Pass a `discoveryProcedure` that has an active version (`Salesforce_Default_Pricing_Discovery_Procedure` or `RLM_DefaultPricingDiscoveryProcedure`: which one is active differs by org), send `skipDiscovery` true if no line has a derived price (why: [Measured](#measured)), or call `POST /connect/core-pricing/pricing` [Measured: 2026-11-30 and 2026-12-07, 264, fresh scratch builds; 2026-12-24, 264, two used Enterprise scratch builds] |
| Procedure with a Price Tracking step completes, but nothing is recorded; `ProductPriceRange` isn't a supported object | Price tracking is off. A deploy of `IndustriesPricing` settings with the two compliance values false turns it off [Measured: 2026-12-24, 264, second used Enterprise scratch build] | Read [the caution](#before-you-turn-tracking-on-or-off) first. Then turn it on again on Salesforce Pricing Setup (run once, from Setup, and it worked [Measured: 2026-12-26, 264, one used Enterprise scratch build]), and in the settings file you deploy set `enableLowestPriceCompliance`, `enableHighestPriceCompliance` or both to true, for the prices you track [inferred] |
| Few history-log rows per day | Purge job deleted all but the day's minimum and/or maximum row | Expected [Platform behaviour, traced]; Help describes the same-day maximum overwrite [Help] |

## Help coverage
- `ind.pricing_set_price_history_tracking.htm`: enablement only ([caution](#before-you-turn-tracking-on-or-off)); enable min and/or max, duration up to 30 days (default 7); changing it resets the daily jobs and can distort history and prices [Help].
- `ind.pricing_price_tracking_actions.htm`: defines Get, Save, Save & Get only; reflected above.

## Measured
- Enabling: deploy an `IndustriesPricing` settings file (type `IndustriesPricingSettings`, mdapi
  `settings/IndustriesPricing.settings`) with `enableLowestPriceCompliance` true. The repo ships
  `unpackaged/pre/2_settings/IndustriesPricing.settings-meta.xml` with it false. A rebuild redeploys that
  file, and so does `ensure_pricing_schedules` when it finds something to repair, so enable it after the build or in an overlay
  [Repo], on a disposable org first ([caution](#before-you-turn-tracking-on-or-off)). On the one org where it was read, a deploy
  alone stored no history duration, so prefer the tick in Setup (the bullet on the history duration, below).
  The deploy that set it to true succeeded, and a describe of `ProductPriceRange` and `ProductPriceHistoryLog` then returned both objects. The
  earlier precheck on the same org, before the deploy, found neither sObject.
  [Measured: 2026-11-30, 264, fresh scratch build]
- **Deploying the settings file with both values false turns tracking off**, although Setup says it can't be disabled.
  With minimum and maximum tracking on, that deploy succeeded, and afterwards [Measured: 2026-12-24, 264, second used Enterprise scratch build]:
  - both boxes on the page were unchecked and no longer greyed out, and neither object could be described or queried;
  - the two range lookup tables were still there and Active, and the shipped default procedure priced as before;
  - a procedure with a Save and Get step still completed with the right price and no error, so nothing tells you that
    prices are no longer recorded.

  A rebuild deploys the shipped file, with false values [Repo], so expect the same from it [inferred]. To have a rebuild
  leave tracking on, set the value for each price you track to true in
  `unpackaged/pre/2_settings/IndustriesPricing.settings-meta.xml` [inferred; not run]. `ensure_pricing_schedules` can
  still switch it off for a moment: when it finds something to repair, it first deploys
  `tasks/resources/pricing_settings_disable`, which has both values false and turns Pricing itself off, and then the
  shipped file [Repo]. So expect tracking to come back on only if the shipped file says true [inferred].
  All of this is for a disposable org ([caution](#before-you-turn-tracking-on-or-off)).
- **Turning tracking on again brought the stored history back**, on the org of the bullet above. Tracking had been off for 30 hours
  42 minutes, one 02:00 UTC included, when minimum tracking was ticked again in Setup. The range row and both remaining history
  rows were there again with the same record ids, and the recorded minimum was still 405. The row the purge had deleted earlier did not
  return, not even in a query that includes deleted rows. The range tables were the same two, and the tick didn't refresh them
  [Measured: 2026-12-26, 264, one used Enterprise scratch build]. One org, once; a longer time off wasn't tried.
- **After the deploy that turned tracking on, `runSalesforceHeadlessPricing` sent with neither `discoveryProcedure` nor
  `skipDiscovery` failed.** On two built orgs the REST action then returned
  "The rule API name Salesforce Default Pricing Discovery Procedure is invalid"
  [Measured: 2026-11-30 and 2026-12-07, 264, two fresh scratch builds]. On the second org the same call had completed
  shortly before the deploy; that the deploy is the cause is [inferred], since turning tracking off again was not tried there.
  - What worked: passing `discoveryProcedure` `RLM_DefaultPricingDiscoveryProcedure` in the same action
    [Measured: 2026-11-30, 264, fresh scratch build], or calling `POST /connect/core-pricing/pricing` instead,
    which named no discovery procedure [Measured: 2026-12-07, 264, fresh scratch build].
  - `RLM_DefaultPricingDiscoveryProcedure` needs an active version. The repo ships it Inactive, and the build activates it only when
    `Salesforce_Default_Pricing_Discovery_Procedure` is absent [Repo: tasks/rlm_reconfigure_expression_set.py], so check
    it first.
  - On the second org `Salesforce_Default_Pricing_Discovery_Procedure` was absent after the build, and was created and
    active right after the deploy. Running `reconfigure_pricing_discovery`, deactivating that procedure, and activating it
    again each left the call failing [Measured: 2026-12-07, 264, fresh scratch build].
  - **It also happens with tracking off**, so tracking isn't needed for it. One One Time line on the shipped default
    procedure, both orgs with tracking off [Measured: 2026-12-24, 264, two used Enterprise scratch builds]:

    | Sent with the action | `Salesforce_Default_Pricing_Discovery_Procedure` present and active, `RLM_` one inactive | `Salesforce_` one absent, `RLM_` one active |
    |---|---|---|
    | Neither argument | **fails** with this error | prices |
    | `skipDiscovery` true | prices | prices |
    | `discoveryProcedure` `Salesforce_Default_Pricing_Discovery_Procedure` | prices | fails, invalid rule API name |
    | `discoveryProcedure` `RLM_DefaultPricingDiscoveryProcedure` | fails, no active version | prices |

    `POST /connect/core-pricing/pricing`, naming none, priced on both. The failure went with the Salesforce procedure being
    present, and on the 2026-12-07 org that procedure had also just appeared after the tracking deploy; that its presence is the
    cause is [inferred] from these orgs. Check which of the two is active and pass it.
    `skipDiscovery` true was tried on one One Time line only. Skipping discovery also skips the procedure that gathers the products and assets for derived price [Help], so a line with a derived price could lose it with no error [inferred].
  - **Turning tracking on changed none of this.** On the org in the first column, all five calls gave the same results,
    the two failures included, right after minimum tracking was turned on. `skills/expression-sets/scripts/run_headless_pricing.py`,
    which sends `skipDiscovery` true, priced the line, and a quantity change saved in the line editor priced the quote.
    The five calls gave the same results once more after tracking was turned off again.
    That org already had the active Salesforce discovery procedure, and turning tracking on created no other
    [Measured: 2026-12-24, 264, second used Enterprise scratch build].
- **With tracking off, the Builder still offers the Price Tracking element.** On an unsaved step with no lookup table
  picked, the Action Type list held Get alone and the only output was Saved Min Recorded Price (required).
  `ProductPriceRange` was not a supported object and no Product Price Range table existed, so there was no range table
  to pick; whether picking another table changes the list wasn't tested. For Save, Save and Get, or a range table, turn
  tracking on before you add the step, in a disposable org first ([caution](#before-you-turn-tracking-on-or-off)).
  [Measured: 2026-12-24, 264, used Enterprise scratch build]
- **With minimum tracking on, the same unsaved step offers all three actions**, before any table is picked. With
  `Product Price Range Entries V2` picked, the inputs were Price Book, Product and Product Selling Model (all required)
  and Currency ISO Code, and the optional table outputs were Product Price Range ID, Max Recorded Price and Recorded Price
  [Measured: 2026-12-24, 264, second used Enterprise scratch build]. The rest depends on the action:

  | Action Type | Extra inputs (required) | Extra output (required) |
  |---|---|---|
  | Get | none | Saved Min Recorded Price |
  | Save and Get | Tracked Price, Transaction Date | Saved Min Recorded Price |
  | Save | Tracked Price, Transaction Date | none |

  With maximum tracking on too, Get and Save and Get each gained a second required output, Saved Max Recorded Price, and
  Save still had none [Measured: 2026-12-24, 264, second used Enterprise scratch build].

- Turning minimum tracking on from Setup saved at once, with no Save button. The box was then checked and greyed out,
  a History Duration in Days field appeared at 30 (Help gives 7 as the default; the developer guide describes both settings as tracking over 30 days
  [Dev guide: meta-industriespricingsettings]), `ProductPriceRange` and
  `ProductPriceHistoryLog` could be described, and two active lookup tables existed:
  `Product_Price_Range_Entries_Decision_Table` and `Product_Price_Range_Entries_Decision_Table_v2`
  [Measured: 2026-12-24, 264, second used Enterprise scratch build].
- **The tick in Setup also stores the history duration; a settings deploy didn't.** On an org where tracking had never been on,
  no duration was stored before the tick, and the tick created it at 30. The page then changed it to 29 and back to 30, each saved on
  picking and still there after a reload; no price had been saved yet [Measured: 2026-12-27, 264, one Enterprise scratch build]. After a switch-on by
  deploy only, History Duration in Days was blank and no duration was stored (none at all, not a 0). Picking 30 on the page was refused with
  no message, and the field went blank again [Measured: 2026-12-25 and 2026-12-26, 264, one used Enterprise scratch build]. So turn tracking on from
  Setup, on a disposable org first ([caution](#before-you-turn-tracking-on-or-off)). To read the stored value, query
  `SELECT Name, ConfigurationKey, ConfigurationValue, UsageType FROM AdAvailabilityViewConfig` and look for `LowestPriceDuration`;
  a retrieve of the settings metadata doesn't show it [Measured: 2026-12-26, 264, one used Enterprise scratch build].
- Setup > Salesforce Pricing Setup > Price Tracking History carries this warning: "Once you enable this setting, you
  can't disable it." [Measured: 2026-12-24, 264, used Enterprise scratch build] That holds for the page: a ticked box is
  greyed out [Measured: 2026-12-24, 264, second used Enterprise scratch build]. A settings deploy did turn it off, on one
  scratch org; try either on a disposable org, not a real one ([caution](#before-you-turn-tracking-on-or-off)).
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
  separate maximum switch, stayed off), so the `SavedMaxRecordedPrice` path was not exercised. The step had no
  `MaxRecordedPrice` output either; that one comes from the lookup table's column, not from the switch.
  [Measured: 2026-11-30, 264, fresh scratch build]
- Same-day purge, minimum tracking only: two Save and Get runs 22 seconds apart, at net 450 and then 405, each
  inserted a history row with the same date [Measured: 2026-12-07, 264, fresh scratch build]. Two days later only the
  405 row was left. The 450 row was gone, even from a query that includes deleted rows. The range
  row had last been modified at 02:00 UTC, less than two hours after the saves, and no scheduled or Apex job for the
  purge was visible. 405 was both the lowest and the latest price, so this run fits the traced rule (keep the
  minimum) but does not prove it. The range row's recorded minimum was still empty.
  [Measured: 2026-12-09, 264, fresh scratch build]
- **The purge keeps the lowest price, not the latest.** Minimum tracking only, the saves the other way round: net 405, then
  450 eight seconds later, both dated the same day. Two minutes after the 02:00 UTC purge the 405 row was left, and the 450
  row came back only from a query that includes deleted rows. (In the run above that query, two days later, didn't return
  the purged row; why wasn't established.) The range row was modified at 02:00 UTC and its recorded minimum was now
  **405** [Measured: 2026-12-24, 264, second used Enterprise scratch build].
  - The history row's date is the step's Transaction Date (here the pricing date), not the day the row was created
    [Measured: 2026-12-24, 264, second used Enterprise scratch build]. That date followed the quote's start date: a price
    saved on 30 December from a quote starting on 28 December was dated the 28th [Measured: 2026-12-30, 264, one Enterprise
    scratch build; the same on 2026-12-27, 264, one used Enterprise scratch build].
  - Tracking was turned on from Setup here, with a duration of 30 showing, and by a settings deploy in the run above, where
    the minimum stayed empty. A second org switched on by deploy only gave the same: after a purge that deleted the higher price, the
    minimum was still empty [Measured: 2026-12-26, 264, one used Enterprise scratch build]. Once a duration of 30 was stored there, it filled
    with 405 [Measured: 2026-12-27, 264, one used Enterprise scratch build]. That duration was stored through the API to test this; it isn't a
    repair for an admin. On an org switched on from Setup the minimum filled with no such step
    [Measured: 2026-12-28, 264, one Enterprise scratch build]. That the missing duration is the cause is well supported, not proved [inferred]: see [Open questions](#open-questions).
- **The recorded minimum spans days.** Minimum tracking, duration 30: 405 saved for one day, then 427.50 and 450 for the next. A day
  later the recorded minimum was still **405**; the 405 and 427.50 rows were kept and the 450 row was deleted
  [Measured: 2026-12-29, 264, one Enterprise scratch build]. One product and two days next to each other; a price older than the duration wasn't tested.
- **The range row changes at 23:00 UTC too, not only at 02:00.** Seen on two builds [Measured: 2026-12-26, 264, one used Enterprise scratch
  build; 2026-12-27 to 2026-12-29, 264, one Enterprise scratch build], so there may be a second daily job [inferred]. On the second build the
  day's higher price was already gone at 23:06 UTC, before the 02:00 purge. Let both times pass before you judge an empty minimum.
- **Get returns the recorded minimum only after the range table is refreshed.** With 405 in the range row, Get returned nothing; after a
  refresh of Product Price Range Entries V2, the table the step names, it returned 405 and added no history row
  [Measured: 2026-12-27 and 2026-12-30, 264, two Enterprise scratch builds, the second with Setup's Refresh and Simulate]. Save and Get also returned
  405 after the refresh [Measured: 2026-12-27, 264, one used Enterprise scratch build]. The three empty values of 2026-12-24 (two Save and Get runs
  before the purge, one after it) came with the table not refreshed [Measured: 2026-12-24, 264, second used Enterprise scratch build]. The
  quote's line columns include no recorded price; the rest of the quote page wasn't searched [Measured: 2026-12-30, 264, one Enterprise scratch build].
- **Repricing from a quote's page, compared with two default procedures.** On one quote, Reprice All added no history row with a
  default pricing procedure without the step, and one row with a Save and Get procedure as the default; Save alone wasn't tried there
  [Measured: 2026-12-30, 264, one Enterprise scratch build]. An active procedure plan can run other procedures
  ([procedure plans](../operations-and-troubleshooting.md#3-procedure-plans-summary-only)), so check which procedure ran before you
  change the org's default. The default is on **Setup > Revenue Settings > Set Up Salesforce Pricing**. Clearing that field takes
  effect at once, and the org then has no default until you pick one [Measured: 2026-12-30, 264, one Enterprise scratch build].

## Open questions
- Whether the missing duration is what leaves the minimum empty after a switch-on by deploy. The runs above point to it, but no
  org was read after both daily times without a stored duration and then again with one. [Open: do that on one disposable org]
