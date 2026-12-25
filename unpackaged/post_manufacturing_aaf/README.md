# Manufacturing: Advanced Account Forecasting

A forecast by product category and product for Manufacturing accounts, with two measures the account manager enters. **The `mfg_aaf` flag deploys this folder**, off by default, in `prepare_manufacturing`, and then loads its data, the [mfg-aaf plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md). It needs `mfg` and `mfg_core`: `mfg_core` turns Advanced Account Forecasting on and gives the running user `RLM_MFG_scratch`, which grants the forecast objects.

The flow deploys the four folders one at a time, in this order:

1. `fields` (`deploy_post_manufacturing_aaf_fields`): three custom fields on `AdvAccountForecastFact` (`Category__c` and the account manager's quantity and revenue), and the label "Advanced Forecast" for `AdvAcctForecastSetPartner`.
2. `permissions` (`deploy_post_manufacturing_aaf_permissions`): `MFG_AAF`, which grants those fields, and read, create and edit on the object. It grants no delete, because the plan deletes nothing; `RLM_MFG_scratch` does grant it. The flow then assigns it to the running user.
3. `dim_source` (`deploy_post_manufacturing_aaf_dim_source`): the `Category` dimension, read from `ProductCategory`.
4. `forecast_set` (`deploy_post_manufacturing_aaf_forecast_set`): `CategoryForecastSet`, an active quarterly set that uses the dimension and the custom fields. It also names the platform's `DefaultForecastPeriodGroup` and `DefaultForecastDimensionSource`.

`CategoryForecastSet` calculates the forecasted revenue and quantity of each fact as the average of the account manager, opportunity and sales agreement figures.

## How far ahead it calculates

The set's two formulas run from `startPeriod` 1 to `endPeriod` 19. Counted from six quarters before the current one (the platform's period group has `startPeriod` -6), period 1 was `FQ2 FY 2025` and period 19 was `FQ4 FY 2029` on 2026-12-25. The set came from its source org with 8, which ended at `FQ1 FY 2027`. It is 19 here so that it reaches the last fact of the [plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md).

Measured that day on a scratch org (264):

- Facts up to the end of the range got the average, and the quarter after it got 0: `FQ2 FY 2027` with 8, `FQ1 FY 2030` with 19.
- The start did not cut anything off: `FQ1 FY 2025`, one quarter before period 1, got the average too.

That the range moves on with the current quarter is inferred, not measured. If it does, it soon ends after the plan's last fact.

## An org that already has the set with another range

The platform refuses to change or delete a set while it is Active. Deploying the same set again passes and changes nothing (measured 2026-12-25). On an org that has the set with another range, the build stops in `prepare_manufacturing` step 13 (`deploy_post_manufacturing_aaf_forecast_set`) with "Can't update the Adv Account Forecast Set as it's status is Active", and the data does not load. By hand (measured 2026-12-25; the facts kept their Ids and values through steps 1 to 3):

1. Copy the folder `forecast_set` to a place outside the repository. In the copy, change the set's `<status>Active</status>` to `Inactive`.
2. Deploy the copy, which sets the new range and makes the set Inactive:

   ```bash
   cci task run deploy_post_manufacturing_aaf_forecast_set --org <org> -o path <copy of forecast_set>
   ```

3. Deploy the shipped set, which makes it Active again:

   ```bash
   cci task run deploy_post_manufacturing_aaf_forecast_set --org <org>
   ```

4. Load the data: `cci task run insert_mfg_aaf_data --org <org>`.
5. Facts saved under the old range still hold 0. Save them once, unchanged, and the org calculates them:

   ```bash
   sf data query --target-org <sf alias> --result-format csv -q "SELECT Id, Status FROM AdvAccountForecastFact WHERE AdvAcctForecastSetPartner.Name = 'Acme Forecast' AND ForecastedRevenue = 0" > facts.csv
   sf data update bulk --target-org <sf alias> --sobject AdvAccountForecastFact --file facts.csv --wait 10
   ```

## Seeing a forecast

Open the Advanced Forecasts list (`/lightning/o/AdvAcctForecastSetPartner/list`), then a record.

## Left out on purpose

The folder holds no `AdvAccountForecastFact.object-meta.xml` and no files for the object's standard fields: deploying them would set the org's sharing model and field history to the source org's values.
