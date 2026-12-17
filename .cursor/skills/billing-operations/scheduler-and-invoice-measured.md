# Billing Operations — Invoice Scheduler, Grouping and Invoice Values (Measured)

Read this when scripting invoice schedulers through the Connect API, holding or grouping
schedules, triggering invoices from an event, or explaining what a promotion or multi-period
schedule looks like on an invoice. Parent: [SKILL.md](SKILL.md); stage overview in
[invoicing.md](invoicing.md). Every item is an observation on the build named by its tag
(`T15` = `[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]`, a harness-built
multi-currency org; `T16` = `[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`).
Re-measure on the release patch in hand.

## Scheduler API (POST `commerce/invoicing/invoice-schedulers`)

- **Status case.** `status` is `Draft` or `Active`; `DRAFT` is refused. T16
- **Run-now and time zone.** With `shouldStartRunImmediately` omit `timezone` and `startDate`;
  both are refused. T15
- **Filter on `BillingSchedule.BillingAccount`.** Operator `Equals` with an **Account** id (a
  BillingAccount id gives "Provide a valid value."); `InList` is refused; `NotEquals` is refused
  on `InvoiceRunMatchingValue`. T15 T16
- **Multi-currency.** A currency filter is required in a multi-currency org. T15
- **Deactivate.** `PUT` refuses an active scheduler ("can't update ... active state"); an
  undocumented `PATCH` with `{"status":"Inactive"}` on the same resource deactivates it. T15
- **Delete** is not supported for anyone. T16
- **Void** needs an empty body. The custom invoice group key is editable only while the schedule
  is invoiceable (Ready For Invoicing). Draft-order preview returns no schedule ids. T15
- **Read the run.** Poll `InvoiceBatchRun` by `BillingBatchSchedulerId`. Scheduler name field is
  `BillingSchedulerName`; run number field is `InvoiceBatchRunNumber`. Row-level failures are in
  `RevenueTransactionErrorLog`. T15
- **Who ran it.** Batch runs execute as an admin or admin-equivalent user; read it from
  `BatchJob.RunByUser`. Query `BatchJob` by `Id` taken from `InvoiceBatchRun.BatchJobId`
  (`ORDER BY` or `CreatedDate` queries return nothing). Run records carry the initiator. T15 T16
- **Isolating a test scheduler.** `InvoiceRunMatchingValue` is a dynamic enum that can have no
  values; filter on `BillingSchedule.BillingAccount` with an **Account** id (an account with no
  schedules; a BillingAccount id is refused, see above) to keep a test run from billing the rest of
  the org, and confirm the filter was accepted so a rejected one does not leave an unfiltered run. T15

### Permissions for schedulers

Billing Operations User alone creates, edits and runs schedulers (no Data Pipelines set needed;
the Connect doc saying otherwise is a doc defect, W-24957144). The shipped Billing Admin set
alone is refused. T16 Permission-set-group-only billing permissions work since 262; the DPE admin
check is gated on the black-tab permission. T15

## Exclude holidays and weekends

- Available for Daily, Weekly and Monthly frequencies; the Connect field is
  `frequencyCadenceOptions.shouldExcludeWkendAndHldy` (`BillingBatchScheduler` has no DML create or
  update). The Connect wording that it applies to Monthly only is stale. T15
- Daily skips the day with **no catch-up**. Holidays are evaluated in GMT, so run the scheduler in
  UTC. A one-time Setup Holiday row is honored; recurring and floating holiday rows are ignored
  (the lookup matches the stored activity date only), so enter each year's holiday as a one-time
  row. T15 [Open: weekend skip not measured]

## Holding a schedule out of runs (matching value)

Set the held schedule's `InvoiceRunMatchingValue` to a value no scheduler selects, then flip it
to the normal value to release. T15
- Every billable schedule needs a **non-null** normal value (new schedules, including amendment
  schedules, arrive null) and the scheduler must filter `Equals`/`InList` on it; a filtered
  scheduler never bills null-valued schedules.
- An unfiltered scheduler bills every schedule regardless of the value; on-demand generation
  (the Invoice Creation API) ignores the value.
- Next billing date does not move while held; the first run after release bills the held periods.
- Other schedules in the same schedule group keep billing.
- A BSG override of next billing date is not a hold and is not bill-through: generation clears it.

## Bill through a date

Ids alone win (an account or order id beats other filters); the target date is **on or before**;
one invoice line per period up to the date. T15

## Posting and draft holds

An unposted draft invoice holds its schedules: later runs filter 0 of them until the draft is
posted with `actions/standard/postDraftInvoice`. Posting advances `NextBillingDate`. T15
Voiding an invoice reverts its schedule to Ready For Invoicing. T15

## Grouping

- `BillingScheduleGroup.LegalEntityId` is fixed at creation (not createable or updateable). Legal
  entity is part of the default invoice group, so different legal entities always split invoices.
  T15
- Merged invoice lines (several schedules in one group period) have a null `BillingScheduleId`;
  map them through `BillingPeriodItem` (`BillingScheduleId`, `InvoiceLineId`, `Amount`). T15
- **Custom group key rules.** Allowed characters are letters, digits, underscore and period (a
  hyphen is refused); reserved operator and function words are checked per word and refused
  (a key such as `INV.AND` is refused), and a space-separated key is accepted; the stored
  `GroupingKey` is lowercased. T15

## Invoice-on-activation pattern

The 264 billing flow actions include no invoice action. To invoice when an order activates:
Apex trigger on `BillingScheduleCreatedEvent` (`CorrelationIdentifier` = order id in this run; the detail
carries `BillingScheduleId`) enqueues `ConnectApi.Billing.generateInvoices`. The event contract marks
`CorrelationIdentifier` reserved for future use and nillable
[Dev guide: sforce-api-objects-billingschedulecreatedevent], so enqueue only details with `IsSuccess` true and a
`BillingScheduleId`, pass those schedule ids rather than the order id (an order-wide run would also pick up schedules
whose details failed or that another run handles), and report failed details separately [Open: event with a failed detail; null
`CorrelationIdentifier`]. It needs a
`PlatformEventSubscriberConfig` (folder `PlatformEventSubscriberConfigs`) naming a run-as billing
user, and the trigger must be set Inactive then Active before the config takes effect. As Automated
Process the call fails with "Connect API is not enabled for this user type". T15

## Post-run hooks and zero-invoice delivery

`InvoiceBatchRun` supports record-triggered flows on `Status` and `DocGenStatus` (use the
asynchronous path, which has no label) as the hook after a run. To skip delivery of zero-total
invoices: turn built-in delivery off, trigger only on the `DocGenStatus` change that marks generation
finished (not on any change: it can change before the PDF exists, and a retry can fire it again),
check that each invoice has its PDF, and send from Apex that skips zero totals and deduplicates
delivery by invoice. [Open: the exact finished value and retry behaviour were not measured.] T15

## Invoice values

- **Promotion or discount.** An order-based invoice shows the **net** price on a `Charge` line:
  `ChargeAmount` net, `AdjustmentAmount` 0, `GrossUnitPrice` and `ReferenceEntityItemId` null.
  `InvoiceLine.UnitPrice` and `BillingSchedule.UnitPrice` carry the gross unit price,
  `BillingSchedule.NetUnitPrice` the net. Chain: invoice line, `BillingScheduleId`, schedule,
  `ReferenceEntityItemId`, order item, `OrderItemAdjustmentLineItem` (AdjustmentSource Promotion).
  T15
- **Gross for the invoiced period** = `InvoiceLine.ChargeAmount` x `BillingSchedule.UnitPrice` /
  `BillingSchedule.NetUnitPrice` (scales to any period; `UnitPrice` x quantity equals gross only
  when the billing period equals the pricing term, the unit `UnitPrice` is quoted per). The
  reduction is gross minus `ChargeAmount`: the promotion amount only when the promotion is the
  line's only adjustment, otherwise the combined reduction. Use the ratio only when `NetUnitPrice`
  is nonzero, and only on a single-schedule line: a merged invoice line has no `BillingScheduleId`
  (see above), so identify each contributing schedule through `BillingPeriodItem` and compute per
  schedule. T15
- **Fully discounted line** (`NetUnitPrice` 0, `ChargeAmount` 0, a zero-total posted invoice; see
  [billing-setup](../billing-setup/measured-264.md)): the ratio divides by zero. Take gross as
  `BillingSchedule.UnitPrice` x billed quantity x the period's share of the pricing term; the
  whole gross is the discount. [inferred] [Open: measure gross on a 100% discount line's invoice
  period]
- **Billing Term** accepts 1 to 1200; an 18-month term bills as periods plus a stub; see
  [billing-setup](../billing-setup/measured-264.md). T15

## Ingestion (debit memo to invoice)

- Minimal header: `referenceEntityId`, `status`, `invoiceDate`, `billToContactId`; no
  `billingAccountId` and no lines. Ingested lines need `billingAddressId`. T15
- Lines on one ingested invoice can carry different legal entities; posting gives each line its
  own entity's accounting period. T15

## Reporting and visibility

- **Transaction Journal** list views offer no audit-field columns; `ActivityDate` is the source
  record's `LastModifiedDate`. Use a formula `DATEVALUE(CreatedDate)` for a created date; no
  standard report type exists. T15
- **Billing Forecast.** Multi-period schedules produce one `BillingForecast` row per period; a
  BillingAccount filter scopes a forecast run; `BillingAccountId` is blank on forecast rows; there
  is no standard report type (use a custom report type plus a matrix report). Billing Operations
  User reads the rows. T15
- **Invoice Notes** need Notes enabled for the object and a per-page related list; the shipped
  `RLM_Invoice_Record_Page` has no Notes component. T15
