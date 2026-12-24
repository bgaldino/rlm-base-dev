# Manufacturing: Advanced Account Forecasting

A forecast by product category and product for Manufacturing accounts, with two measures the account manager enters. **No flow deploys this folder yet.** The org needs Advanced Account Forecasting turned on; its data is the [mfg-aaf plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md).

Deploy the four folders one at a time, in this order:

1. `fields`: three custom fields on `AdvAccountForecastFact` (`Category__c` and the account manager's quantity and revenue), and the label "Advanced Forecast" for `AdvAcctForecastSetPartner`.
2. `permissions`: `MFG_AAF`, which grants those fields and the object. Assign it before loading data.
3. `dim_source`: the `Category` dimension, read from `ProductCategory`.
4. `forecast_set`: `CategoryForecastSet`, an active quarterly set that uses the dimension and the custom fields. It also names the platform's `DefaultForecastPeriodGroup` and `DefaultForecastDimensionSource`.

Then load the plan with `LoadAAFData` (`tasks/rlm_aaf_load.py`), after the manufacturing products and the account the plan names. **Each load first deletes every forecast set partner and forecast fact in the org, whichever account or forecast set they belong to**, so do not run it on an org whose forecasts you want to keep. It stops before deleting anything when the org lacks a parent the plan names, a fiscal period included, and reads the facts back by key afterwards. It does not compare amounts.

The folder holds no `AdvAccountForecastFact.object-meta.xml` and no files for the object's standard fields: deploying them would set the org's sharing model and field history to the source org's values.
