# Manufacturing: Advanced Account Forecasting

A forecast by product category and product for Manufacturing accounts, with two measures the account manager enters. **The `mfg_aaf` flag deploys this folder**, off by default, in `prepare_manufacturing`, and then loads its data, the [mfg-aaf plan](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md). It needs `mfg` and `mfg_core`: `mfg_core` turns Advanced Account Forecasting on and gives the running user `RLM_MFG_scratch`, which grants the forecast objects.

The flow deploys the four folders one at a time, in this order:

1. `fields` (`deploy_post_manufacturing_aaf_fields`): three custom fields on `AdvAccountForecastFact` (`Category__c` and the account manager's quantity and revenue), and the label "Advanced Forecast" for `AdvAcctForecastSetPartner`.
2. `permissions` (`deploy_post_manufacturing_aaf_permissions`): `MFG_AAF`, which grants those fields, and read, create and edit on the object. It grants no delete, because the plan deletes nothing; `RLM_MFG_scratch` does grant it. The flow then assigns it to the running user.
3. `dim_source` (`deploy_post_manufacturing_aaf_dim_source`): the `Category` dimension, read from `ProductCategory`.
4. `forecast_set` (`deploy_post_manufacturing_aaf_forecast_set`): `CategoryForecastSet`, an active quarterly set that uses the dimension and the custom fields. It also names the platform's `DefaultForecastPeriodGroup` and `DefaultForecastDimensionSource`.

`CategoryForecastSet` calculates the forecasted revenue and quantity of each fact as the average of the account manager, opportunity and sales agreement figures.

## How far ahead it calculates

The set's two formulas run from `startPeriod` 1 to `endPeriod` 8. Counted from six quarters before the current one (the platform's period group has `startPeriod` -6), period 1 was `FQ2 FY 2025` and period 8 was `FQ1 FY 2027` on 2026-12-25. What was measured that day on a scratch org (264) fits this:

- Facts in period 8 and earlier got the average, and facts after it got 0. The start did not cut anything off: `FQ1 FY 2025`, one quarter before period 1, got the average too. That makes nine quarters with values in the [plan's data](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#the-forecasted-revenue-and-quantity).
- A trial copy of the set with `endPeriod` 11 calculated all four quarters of fiscal 2027. The shipped set keeps 8.
- The platform refuses to change or delete a set while it is Active. The trial set could be deployed as Inactive, which left its facts as they were, then deployed again with another range and Active.

The counting, and so that the range moves on with the current quarter, is inferred, not measured.

## Seeing a forecast

Open the Advanced Forecasts list (`/lightning/o/AdvAcctForecastSetPartner/list`), then a record.

## Left out on purpose

The folder holds no `AdvAccountForecastFact.object-meta.xml` and no files for the object's standard fields: deploying them would set the org's sharing model and field history to the source org's values.
