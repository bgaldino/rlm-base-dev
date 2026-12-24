# Billing Setup — Org Read-Back in Full

Read this after a billing build or a policy, treatment or payment-term change, for what the read-back does not detect;
after a test placement that was refused or returned no `salesTransactionId`; and for how many billing schedules to
expect. Moved from [SKILL.md](../SKILL.md#org-read-back) unchanged; the Discovery queries "above" are in
[SKILL.md](../SKILL.md#discovery).

- **Billing build or a policy, treatment or payment-term change** (`prepare_billing`, `insert_billing_data`,
  `activate_*`, `deploy_billing_id_settings`; [shipped-billing.md](shipped-billing.md)). Wait for: none
  (synchronous), but the plan loads records Draft and later tasks activate them, so read after the
  activation steps. Run the Discovery queries above with `--target-org <sf_alias_or_username>`. Compare
  with `datasets/sfdmu/qb/en-US/qb-billing/` (`BillingPolicy.csv`, `BillingTreatment.csv`, `BillingTreatmentItem.csv`,
  `PaymentTerm.csv`): one org row per CSV `Name`, none missing, none twice (a rerun must not add rows; the other
  `qb-billing` CSVs, legal entities, ledger and accounting periods, and `insert_q3_billing_data` rows are not compared
  here: this check does not detect missing or extra rows in them), `Status`
  `Active` where the CSV says Draft, and exactly one `PaymentTerm` with `IsDefault` true (the CSV holds false; the
  activation script sets it). Exactly one active order-to-billing-schedule flow. The default treatment, legal
  entity and settings from `deploy_billing_id_settings` and `Billing.settings-meta.xml` are not queryable
  here (`BillingSettings` is not queryable through the Tooling API): label them "unverified: human must read back",
  or retrieve `Settings:Billing` into a scratch directory and compare each element with the file.
- **A test quote, order and activation** ([measured-264.md](measured-264.md) → Test). The Place response is synchronous but pricing and save settle afterwards: poll `SELECT CalculationStatus FROM Quote WHERE Id = '<quote>'`
  until the expected value (`CompletedWithPricing` on the default build, where tax is off; `CompletedWithTax` when estimated tax runs; list in `ramped-quotes` skill, `verify-and-discover.md`); any value containing `Failed`, `QuoteRequestPartiallySaved` or
  `PartialSaveSuccess` is a stop, and give up after about 5 minutes. Then read
  `sf data query -q "SELECT Id, Product2Id, BillingFrequency, BillingTreatmentId, BillingTerm, PeriodBoundary, EndDate, TotalPrice FROM QuoteLineItem WHERE QuoteId = '<quote>'" --target-org <sf_alias_or_username>`
  and compare each line with the request body, matched by `Product2Id` (one line per line sent; a refused placement can leave an empty
  quote). When the response `salesTransactionId` is empty, a header may still exist: find it with the orphan query in `../../rlm-business-apis/references/measured-api-recipes.md` (`Quote` name prefix, empty `QuoteLineItems` subquery); no equivalent was measured for an Order graph, so read an order back by name prefix and label it "unverified: human must read back" if none is found. After order activation, wait for the record-triggered billing schedule flow, which runs asynchronously
  ([order-to-billing-flow-entry-conditions.md](order-to-billing-flow-entry-conditions.md)): poll
  `SELECT BillingScheduleNumber, ReferenceEntityItemId, BillingTerm, BillingTermUnit, BilledAmount, BillingScheduleGroup.BillingTreatmentId, BillingScheduleGroup.PaymentTermId FROM BillingSchedule WHERE ReferenceEntityId = '<order>'`
  until the order's `Status` is `Activated` and the row count equals the expected count (one schedule per billable order line is the
  measured case; where the plan differs, record the observed count as the baseline). If the count is short after about three minutes, or none appear after the order's other work finishes, treat it as a billing gate failure, not
  slowness. Compare the schedule count with the order lines that bill, and, matching each schedule to its order line
  by `ReferenceEntityItemId`, each frequency (`BillingTermUnit`, `BillingTerm`), treatment and payment
  term with the promise. Delete the test quote and order afterwards and confirm they no longer query.
