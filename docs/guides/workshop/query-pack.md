# Query pack: every query the labs use, in one place

[Workshop index](README.md) · [Cheat sheet](attendee-cheat-sheet.md)

Run these in the Developer Console (gear menu → **Developer Console** → **Query Editor**
tab → **Execute**). Replace `<...>` placeholders with an Id from your org. All are read
only. Every query below ran without error on the reference org on 2026-12-07 except those that
need an Id from a record you create (quotes, orders, invoices); queries that returned
rows of note are marked **(measured)**.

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
SELECT Id, Status, EffectiveDate FROM Order WHERE AccountId = '<acct>' ORDER BY CreatedDate DESC

-- Asset.Quantity is null; read CurrentQuantity (it can lag after an amendment: check the periods)
SELECT Id, Name, CurrentQuantity, CurrentMrr, PricingSource, LifecycleStartDate, LifecycleEndDate,
       Product2.StockKeepingUnit
FROM Asset WHERE AccountId = '<acct>'

SELECT AssetId, StartDate, EndDate, Quantity, Mrr FROM AssetStatePeriod
WHERE Asset.AccountId = '<acct>' ORDER BY AssetId, StartDate

-- The amendment quote: AccountId is null, QuoteAccountId is set
SELECT Id, AccountId, QuoteAccountId FROM Quote WHERE Id = '<amendQuote>'
SELECT Quantity, StartDate, EndDate, NetUnitPrice, QuoteAction.Type FROM QuoteLineItem
WHERE QuoteId = '<amendQuote>'
```

Do not reprice a lifecycle quote after its order is activated: it reprices to 0.

## Billing

```sql
-- Lab 4.1: join on ReferenceEntityItemId (ReferenceEntityId points at the Order) (measured)
SELECT Id, ReferenceEntityItemId, BilledAmount, Status FROM BillingSchedule
WHERE ReferenceEntityItemId IN (SELECT Id FROM OrderItem WHERE OrderId = '<order>')

-- measured: 'Default Payment Term' (default) and 'Net 45'; there is no Net 60 record
SELECT Name, IsDefault FROM PaymentTerm

-- Lab 4.2
SELECT Id, Status, Balance, TotalAmount, InvoiceBatchRunId FROM Invoice
WHERE BillingAccount.Name = 'Infinitech Billing Account' ORDER BY CreatedDate DESC
SELECT InvoiceLineId, TaxAmount, TaxCode FROM InvoiceLineTax WHERE InvoiceLine.InvoiceId = '<inv>'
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
-- Lab 5: FulfillmentOrder.Status is not the signal; read the plan and its steps
SELECT Id, Name, State, SourceType FROM FulfillmentPlan WHERE SourceIdentifier = '<orderId>'
SELECT Name, State, StepType, ExecutionMessage, RetryAttempts, NextEarliestRunTime
FROM FulfillmentStep WHERE FulfillmentPlan.SourceIdentifier = '<orderId>'
```

## When a query fails

An `INVALID_FIELD` or `INVALID_TYPE` error means the field or object name on your release
differs from the lab. Do not guess: ask your assistant to describe the object
(`sf sobject describe` for coding-agent users, or the revenue-cloud-data-model skill's
domain file for chat users) and note the difference. It is a finding for the roadmap
session.
