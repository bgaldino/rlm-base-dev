# Query pack: lab SOQL in one place

[Workshop index](README.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** a browser and your training org, with nothing installed
(`knowledge`): every statement runs in the org's own console. The `sf sobject describe`
route under [When a query fails](#when-a-query-fails) needs the Salesforce CLI and a
signed-in org (`workstation`; those two parts of it are enough).

## Run a query

- In orgs with **Web Console** (verified in the Amsterdam workshop org), open gear →
  **Web Console**, open the command palette with `Ctrl+Shift+P` (Windows/Linux) or
  `Cmd+Shift+P` (macOS), choose **SFDX: Create SOQL Query**, and use a scratch file
  such as `WorkshopQuery` in the default folder. Replace the editor contents with one
  statement and choose **Run Query** → **REST API**. Read the rows and count in
  **Output → SOQL**.
- If the gear menu instead shows **Developer Console**, use
  **Query Editor** → **Execute**. If neither console is available to your training
  user, ask the facilitator to run it and share the result.

Replace `<...>` placeholders with an ID from your org. All statements are read only.
Run one statement at a time. **(Measured)** marks a notable result from the
reference org on 2026-12-07, not a guarantee of matching rows or attendee permissions.
Unmarked statements do not guarantee fixture results. The Amsterdam run matched
new draft lines to exact schedules in Labs 4 and 6. Policy-driven uplift and the ramp
and evergreen stretches were run later on a scratch org
[Measured: 2026-12-27, 264, Enterprise scratch]; the backdated stretch was
not exercised.

## Catalog and price

```sql
-- Environment check: the three products (measured)
SELECT StockKeepingUnit, Name, Type FROM Product2
WHERE StockKeepingUnit IN ('QB-COMPLETE', 'QB-API', 'QB-API-MGMT')

-- Lab 1.1: price book entries for QB-API, one row per selling model (measured)
SELECT ProductSellingModel.Name, UnitPrice, CurrencyIsoCode
FROM PricebookEntry
WHERE Product2.StockKeepingUnit = 'QB-API' AND CurrencyIsoCode = 'USD'

-- Lab 1.2: the procedures in the org
SELECT DeveloperName, MasterLabel FROM ExpressionSetDefinition

-- Lab 1.3 and 2.2: verify the flag independently from measured quote tier prices
SELECT Name, IsActive FROM PriceAdjustmentSchedule WHERE Name = 'Standard Price Adjustment Tier'
```

## Decision tables

`Status` reads Active for every table, fresh or not. Read **freshness** on Home → Decision
Tables; use the query only for the sync dates.

```sql
SELECT DeveloperName, Status, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable
WHERE DeveloperName = 'Price_Book_Entry_Decision_Table_v2'
```

## Quotes, ramps and approvals

```sql
-- Lab 3.1: ramp segments share one RampIdentifier
SELECT SegmentName, RampIdentifier, SegmentIdentifier, RampUpliftType, UnitPriceUplift,
       ApplUnitPriceUpliftPct, NetUnitPrice, PriceWaterfallIdentifier, QuoteLineGroup.Name
FROM QuoteLineItem WHERE QuoteId = '<quoteId>' ORDER BY StartDate

-- Lab 3.2: the level and the status are custom fields; Quote.Status stays Draft
SELECT RLM_Approval_Level__c, RLM_Approval_Status__c, RLM_Payment_Terms__c FROM Quote WHERE Id = '<q>'
SELECT Id, Status, SubmittedBy.Name FROM ApprovalSubmission WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
SELECT Id, Status, ApprovalChainName, AssignedToId FROM ApprovalWorkItem WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
```

## Order, asset and amendment

```sql
-- Lab 3.3
SELECT Id, Status, EffectiveDate FROM Order WHERE Id = '<originalOrderId>'

-- Asset.Quantity is null; read CurrentQuantity (the period covering today; a change dated ahead shows only in the periods)
SELECT Id, Name, CurrentQuantity, CurrentMrr, PricingSource, LifecycleStartDate, LifecycleEndDate,
       Product2.StockKeepingUnit
FROM Asset WHERE Id = '<licenseAssetId>'

SELECT AssetId, StartDate, EndDate, Quantity, Mrr FROM AssetStatePeriod
WHERE AssetId = '<licenseAssetId>' ORDER BY StartDate

-- The amendment quote: AccountId is null, QuoteAccountId is set
SELECT Id, AccountId, QuoteAccountId FROM Quote WHERE Id = '<amendQuote>'
SELECT Quantity, StartDate, EndDate, NetUnitPrice, QuoteAction.Type FROM QuoteLineItem
WHERE QuoteId = '<amendQuote>'
```

Do not reprice a lifecycle quote after its order is activated: it reprices to 0.

## Billing

```sql
-- Lab 4.1: ReferenceEntityId points at the Order on every schedule; ReferenceEntityItemId points at the
-- order item, or at its OrderItemDetail when the line is a reduction or a cancellation (measured)
SELECT Id, ReferenceEntityItemId, TotalAmount, BilledAmount, Status FROM BillingSchedule
WHERE ReferenceEntityId = '<order>'

-- measured: 'Default Payment Term' (default) and 'Net 45'; there is no Net 60 record
SELECT Name, IsDefault FROM PaymentTerm

-- Lab 4.2: schedule ID from 4.1; invoice ID from the matching draft line
SELECT Id, InvoiceId, BillingScheduleId
FROM InvoiceLine WHERE BillingScheduleId IN ('<scheduleId>')
SELECT Id, Status, Balance, TotalAmount, InvoiceBatchRunId FROM Invoice WHERE Id = '<invoiceId>'
SELECT InvoiceLineId, TaxAmount, TaxCode FROM InvoiceLineTax WHERE InvoiceLine.InvoiceId = '<invoiceId>'
SELECT BillingSchedulerName, Status, JobType FROM BillingBatchScheduler
```

## Usage and rating

```sql
-- Lab 4.3 (measured: six rows, only QB-DB and QB-DB-TOKEN)
SELECT ProductUsageResource.Product.StockKeepingUnit, ProductUsageResource.UsageResource.Name,
       UsageOveragePolicy.OverageChargeable
FROM ProductUsageResourcePolicy WHERE UsageOveragePolicyId != null

SELECT Name, Type, EffectiveFrom, EffectiveTo FROM RateCard
```

## Fulfilment

```sql
-- Lab 5: record the actual composition before comparing plan counts
SELECT Product2.StockKeepingUnit, ProductSellingModel.Name, Quantity FROM OrderItem
WHERE OrderId = '<orderId>'
ORDER BY Product2.StockKeepingUnit

-- FulfillmentOrder.Status is not the signal; read the plan and its steps
SELECT Id, Name, State, SourceType FROM FulfillmentPlan WHERE SourceIdentifier = '<orderId>'
SELECT Name, State, StepType, ExecutionMessage, RetryAttempts, NextEarliestRunTime
FROM FulfillmentStep WHERE FulfillmentPlan.SourceIdentifier = '<orderId>'

-- Lab 5 T3: which decomposition rules match each product
SELECT Name, SourceProduct.StockKeepingUnit, SourceProductClassification.Name,
       DestinationProduct.StockKeepingUnit
FROM ProductFulfillmentDecompRule
WHERE SourceProduct.StockKeepingUnit IN ('QB-API', 'QB-API-PROD')

-- Copy planId from the plan query, not from the source Order
SELECT COUNT(Id) edgeCount FROM FulfillmentStepDependency
WHERE DependentStepId IN
  (SELECT Id FROM FulfillmentStep WHERE FulfillmentPlanId = '<planId>')
```

## Advanced lifecycle (Lab 6)

Use your own training org. Copy the asset ID from its record in 6.1, the
**cancellation** order ID from 6.2 (not the +1 or −1 amendment orders), and the
relevant source order **item** ID for cancellation or renewal. For 6.4, copy the +1
order and schedule IDs.

```sql
-- 6.1: record the amended asset’s periods and actions
SELECT StartDate, EndDate, Quantity, Mrr
FROM AssetStatePeriod WHERE AssetId = '<asset id>' ORDER BY StartDate

SELECT Type, CategoryEnum, ActionDate, QuantityChange, MrrChange, ProductAmountChange
FROM AssetAction WHERE AssetId = '<asset id>' ORDER BY ActionDate

-- 6.2: schedules for the cancellation order only
SELECT Id, Category, Status, TotalAmount, CancellationDate, OriginalBillingScheduleId
FROM BillingSchedule
WHERE ReferenceEntityId = '<cancellationOrderId>'

-- 6.2: the cancelled asset's original schedule keeps its total and records the cancellation date
SELECT Id, Status, CancellationDate, TotalAmount FROM BillingSchedule
WHERE ReferenceEntityItemId = '<cancelSourceOrderItemId>'

-- 6.3: policy on the retained asset's ORIGINAL source order item (not an amendment line) and renewal quote line
SELECT Id, PriceRevisionPolicyId FROM OrderItem WHERE Id = '<retainedSourceOrderItemId>'
SELECT Quantity, StartDate, EndDate, NetUnitPrice, PriceRevisionPolicyId, NetTotalPrice
FROM QuoteLineItem WHERE QuoteId = '<renewalQuoteId>'

-- 6.4: amendment schedule and matching invoice lines; confirm Invoice.Status is Draft
SELECT Id, Category, Status, BillingScheduleStartDate, TotalAmount, BillingPeriodAmount,
  OriginalBillingScheduleId
FROM BillingSchedule WHERE ReferenceEntityId = '<amendmentOrderId>'
SELECT InvoiceId, Invoice.Status, BillingScheduleId, ChargeAmount, LineAmount, TaxAmount
FROM InvoiceLine WHERE BillingScheduleId = '<amendmentScheduleId>'
```

## When a query fails

An `INVALID_FIELD` or `INVALID_TYPE` error means the field or object name on your release
differs from the lab. Do not guess: ask your assistant to describe the object
(`sf sobject describe` for coding-agent users with the Salesforce CLI signed in, or the revenue-cloud-data-model skill's
domain file for chat users) and note the difference. It is a finding for the roadmap
session.
