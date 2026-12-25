# Manufacturing: Advanced Account Forecasting

A forecast by product category and product for Manufacturing accounts, with two measures the account manager enters. **The `mfg_aaf` flag deploys this folder**, off by default, in `prepare_manufacturing`, and then loads its data, the [mfg-aaf plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md). It needs `mfg` and `mfg_core`: `mfg_core` turns Advanced Account Forecasting on and gives the running user `RLM_MFG_scratch`, which grants the forecast objects.

The flow deploys the four folders one at a time, in this order:

1. `fields` (`deploy_post_manufacturing_aaf_fields`): three custom fields on `AdvAccountForecastFact` (`Category__c` and the account manager's quantity and revenue), and the label "Advanced Forecast" for `AdvAcctForecastSetPartner`.
2. `permissions` (`deploy_post_manufacturing_aaf_permissions`): `MFG_AAF`, which grants those fields and the object. The flow then assigns it to the running user.
3. `dim_source` (`deploy_post_manufacturing_aaf_dim_source`): the `Category` dimension, read from `ProductCategory`.
4. `forecast_set` (`deploy_post_manufacturing_aaf_forecast_set`): `CategoryForecastSet`, an active quarterly set that uses the dimension and the custom fields. It also names the platform's `DefaultForecastPeriodGroup` and `DefaultForecastDimensionSource`.

`CategoryForecastSet` calculates the forecasted revenue and quantity of each fact as the average of the account manager, opportunity and sales agreement figures, for a limited range of quarters: facts further ahead get 0. [What was measured](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#the-forecasted-revenue-and-quantity).

To see a forecast, open the Advanced Forecasts list (`/lightning/o/AdvAcctForecastSetPartner/list`), then a record.

The folder holds no `AdvAccountForecastFact.object-meta.xml` and no files for the object's standard fields: deploying them would set the org's sharing model and field history to the source org's values.
