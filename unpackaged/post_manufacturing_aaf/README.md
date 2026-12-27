# Manufacturing: Advanced Account Forecasting

A forecast by product category and product for Manufacturing accounts, with two measures the account manager enters. **The `mfg_aaf` flag deploys this folder**, off by default, in `prepare_manufacturing`, and then loads its data, the [mfg-aaf plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md). It needs `mfg` and `mfg_core`: `mfg_core` turns Advanced Account Forecasting on and gives the running user `RLM_MFG_scratch`, which grants the forecast objects.

The flow deploys the four folders one at a time, in this order:

1. `fields` (`deploy_post_manufacturing_aaf_fields`): three custom fields on `AdvAccountForecastFact` (`RLM_MFG_Category__c` and the account manager's quantity and revenue), and the label "Advanced Forecast" for `AdvAcctForecastSetPartner`.
2. `permissions` (`deploy_post_manufacturing_aaf_permissions`): `RLM_MFG_AAF`, which grants those fields, and read, create and edit on the object. It grants no delete, because the plan deletes nothing. A user with `RLM_MFG_scratch` can delete facts all the same: on a scratch org, `ObjectPermissions` showed delete on the object for that group (264, 2026-12-25). It comes from the platform's sets in the group, not from a file here. The flow then assigns `RLM_MFG_AAF` to the running user.
3. `dim_source` (`deploy_post_manufacturing_aaf_dim_source`): the `RLM_MFG_Category` dimension source, read from `ProductCategory`.
4. `forecast_set` (`deploy_post_manufacturing_aaf_forecast_set`): `RLM_MFG_CategoryForecastSet`, an active quarterly set that uses the dimension and the custom fields. It also names the platform's `DefaultForecastPeriodGroup` and `DefaultForecastDimensionSource`.

`RLM_MFG_CategoryForecastSet` calculates the forecasted revenue and quantity of each fact as the average of the account manager, opportunity and sales agreement figures.

## How far ahead it calculates

The set's two formulas run from `startPeriod` 1 to `endPeriod` 19. Counted from six quarters before the current one (the platform's period group has `startPeriod` -6), period 1 was `FQ2 FY 2025` and period 19 was `FQ4 FY 2029` on 2026-12-25. The set came from its source org with 8, which ended at `FQ1 FY 2027`. It is 19 here so that it reaches the last fact of the [plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md), twelve quarters after the current one.

Measured that day on a scratch org (264):

- Facts up to the end of the range got the average, and the quarter after it got 0: `FQ2 FY 2027` with 8, `FQ1 FY 2030` with 19.
- One loaded quarter lay before period 1, `FQ1 FY 2025`, and it got the average too. Whether a quarter further back does is not known.

**The range moves with the date** (inferred from the period group, not measured), one quarter at a time. The facts do not: [the load sets their quarters](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#the-quarters-move-at-load) around the quarter in which it first runs, so a first load with the default has one quarter before period 1 and ends at period 19. As that org ages, more of its quarters fall before period 1. For a forecast first loaded in October to December 2026, with a fiscal year that is the calendar year:

| Facts saved again in | Period 1 | Period 19 | Loaded quarters before period 1 |
|---|---|---|---|
| October to December 2026 | `FQ2 FY 2025` | `FQ4 FY 2029` | 1 (measured: calculated) |
| January to March 2027 | `FQ3 FY 2025` | `FQ1 FY 2030` | 2 |
| April to June 2027 | `FQ4 FY 2025` | `FQ2 FY 2030` | 3 |
| July to September 2027 | `FQ1 FY 2026` | `FQ3 FY 2030` | 4 |
| October to December 2027 | `FQ2 FY 2026` | `FQ4 FY 2030` | 5 |

After a load, the second query under [Reading it back](#reading-it-back) must return 0. If it does not after a first load, those facts are outside the range, and saving them again does not help. The range reaches later quarters as time passes, never earlier ones. A load placed ahead of the current quarter has such facts on purpose: [a last quarter without a forecast](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#a-last-quarter-without-a-forecast).

## An org that already has the set with another range

The platform refuses to change or delete a set while it is Active. Deploying the same set again passes and changes nothing (measured 2026-12-25). On an org that has the set with another range, the build stops in `prepare_manufacturing` step 16 (`deploy_post_manufacturing_aaf_forecast_set`) with "Can't update the Adv Account Forecast Set as it's status is Active", and the data does not load. **The build does not fix this by itself: someone has to do the steps below.**

All five were run in this order on a scratch org whose set had 8 periods (264, 2026-12-25). Through step 3 its 120 facts kept their Ids and values. Step 4 added 80. Step 5 saved the 30 facts that held 0, and then all 200 held the average.

1. Copy the folder `forecast_set` to a place outside the repository. In the copy, change the set's `<status>Active</status>` to `Inactive`.
2. Deploy the copy, which sets the new range and makes the set Inactive. With a mistyped path the task still passes and deploys nothing: its log then says "not found" and "Deployment package is empty; skipping deployment." instead of "[Success]: Succeeded".

   ```bash
   cci task run deploy_post_manufacturing_aaf_forecast_set --org <org> -o path <copy of forecast_set>
   ```

3. Deploy the shipped set, which makes it Active again:

   ```bash
   cci task run deploy_post_manufacturing_aaf_forecast_set --org <org>
   ```

4. Load the data: `cci task run insert_mfg_aaf_data --org <org>`. The task reads the account, the forecast and the facts back, and fails if one is missing or holds another value than the file sends. It does not compare the two forecasts the org calculates: step 5 is for those. If it stops because the org has [other figures](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#an-org-that-has-other-figures), load with the option named there.
5. Facts saved under the old range still hold 0. Save them once, unchanged, and the org calculates them. The filter covers only the shipped forecast, `Acme Forecast`; for a forecast of your own, put its name there:

   ```bash
   sf data query --target-org <sf alias> --result-format csv -q "SELECT Id, Status FROM AdvAccountForecastFact WHERE AdvAcctForecastSetPartner.Name = 'Acme Forecast' AND ForecastedRevenue = 0" > facts.csv
   sf data update bulk --target-org <sf alias> --sobject AdvAccountForecastFact --file facts.csv --wait 10
   ```

### Reading it back

After step 3, the set must be Active:

```bash
sf data query --target-org <sf alias> -q "SELECT Status FROM AdvAccountForecastSet WHERE DeveloperName = 'RLM_MFG_CategoryForecastSet'"
```

After step 5, no fact may hold 0. Before it, this counts the facts to save:

```bash
sf data query --target-org <sf alias> -q "SELECT COUNT(Id) FROM AdvAccountForecastFact WHERE AdvAcctForecastSetPartner.Name = 'Acme Forecast' AND (ForecastedRevenue = 0 OR ForecastedQuantity = 0)"
```

Without the part from `AND` on, the same query counts all the facts: 200 after step 4.

## An org that has the components under their old names

Before 2026-12-25 the components had no `RLM_MFG_` prefix: the set was `CategoryForecastSet`, the permission set `MFG_AAF`, the dimension source `Category`, and the fields `Category__c`, `Account_Manager_Forecasted_Quantity__c` and `Account_Manager_Forecasted_Revenue__c`. `main` never shipped the components, but its `mfg-aaf` plan used the names of the set and the fields. So an org can have them from an earlier branch, or because someone made them by hand to load that plan.

The build adds the new components beside the old ones and removes nothing. The old forecast needs one step first, because the load finds its forecast by name. It takes the old `Acme Forecast` for its own, does not recognise the old facts, whose new fields are blank, and stops before it loads anything. Do not set `last_orders_quarter` there: that would add 200 new facts beside the old ones (both inferred from the code, not run on an org). **Before you build, rename the old forecast:**

```bash
sf data update record --target-org <sf alias> -s AdvAcctForecastSetPartner -w "Name='Acme Forecast'" -v "Name='Acme Forecast (old names)'"
```

Measured on a scratch org (264, 2026-12-25): the flow then passed and added a new `Acme Forecast` with 200 facts. The old forecast, its 200 facts and its set stayed as they were, so the list shows two forecasts. Nothing in this repository uses the old components any more. Removing them is up to you, and was not tried.

## Seeing a forecast

Open the Advanced Forecasts tab of the Revenue Cloud app (the pages step adds it), or the list itself (`/lightning/o/AdvAcctForecastSetPartner/list`), then a record.

## Left out on purpose

The folder holds no `AdvAccountForecastFact.object-meta.xml` and no files for the object's standard fields: deploying them would set the org's sharing model and field history to the source org's values.
