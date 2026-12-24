# Billing Operations — Invoice Scheduler, Grouping and Invoice Values (Measured)

Read this when scripting invoice schedulers through the Connect API, holding or grouping
schedules, reading or reporting a grouping key, explaining why lines merged, triggering invoices from an event,
or explaining what a promotion or multi-period schedule looks like on an invoice. Parent: [SKILL.md](../SKILL.md); stage overview in
[invoicing.md](invoicing.md). Every item is an observation on the build named by its tag
(`T15` = `[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]`, a harness-built
multi-currency org; `T16` = `[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`; `T13` and `T14` =
`[Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]` and the same for 2026-12-14).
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
  is invoiceable (Ready For Invoicing, Error, or Waiting For Milestone Event Accomplishment). Draft-order preview returns no schedule ids. T15
- **Read the run.** Poll `InvoiceBatchRun` by `BillingBatchSchedulerId`. Scheduler name field is
  `BillingSchedulerName`; run number field is `InvoiceBatchRunNumber`. Row-level failures are in
  `RevenueTransactionErrorLog`. T15
- **Who ran it.** The user who started it. Runs a non-admin started, at once or scheduled, had that user in
  `BatchJob.RunByUser` and as creator of the run, invoice and invoice lines; only the job's last-modified user was the
  org's admin. T16 Query `BatchJob` by `Id` taken from `InvoiceBatchRun.BatchJobId`
  (`ORDER BY` or `CreatedDate` queries return nothing). T15
- **Isolating a test scheduler.** `InvoiceRunMatchingValue` is a dynamic enum that can have no
  values; filter on `BillingSchedule.BillingAccount` with an **Account** id (an account with no
  schedules; a BillingAccount id is refused, see above) to keep a test run from billing the rest of
  the org, and confirm the filter was accepted so a rejected one does not leave an unfiltered run. T15

### Permissions for schedulers

Billing Operations User alone creates, edits and runs schedulers (no Data Pipelines set needed;
the Connect doc saying otherwise is a doc defect). The shipped Billing Admin set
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
- To hold a whole schedule group until a known date, use the next billing date override (next section) instead.

## Next billing date override

`BillingScheduleGroup.NextBillingDateOverride` holds the group until its date. It is not bill-through: on-demand
generation with a target on or after that date bills every period due up to the target, one line each, and clears the override. T14 T15
A batch run against an override was not measured.

- **It holds on demand too.** An order-wide request with an earlier target left out the two schedules with an override
  and billed the third; asking for a held schedule by id was refused ("don't meet the filter criteria"). With the
  target on the override date it was invoiced, the line kept its original service date, and the override read null. T14
- **Reading it.** While it waits, `EffectiveNextBillingDate` and the schedule's `NextBillingDate` don't change; only the
  override field shows the new date. T14
- **Dates it accepts.** Not before today, by the refusal's own wording (Help says after today; today itself wasn't tried), and after the group's start date; for a recurring group also before its end
  date. T14 Help adds: schedules Ready for Invoicing, not all completely billed, not a milestone plan, and used once
  [Help: ind.billing_schedule_group_update_next_billing_date_override].
- **One-time groups.** A date after the group's end date was accepted, so a one-time charge can be delayed. T14 Help still
  gives the old window (up to the end date), which left a one-time group no room. Earlier
  patches weren't tested, so one may refuse it.
- **To bill a one-time charge early**, don't use the override: generate for that charge's schedule id alone, with the target on its
  start date. Measured with the order id (`billingTransactionId`) instead, which billed the charge a month before it started; the order's other
  lines stayed out only because each had an override. An order id bills every line due by the target. T14

## Bill through a date

Call the Invoice Creation API (`POST /commerce/invoicing/invoices/collection/actions/generate`) with `action` (`Draft` or
`Posted`), `invoiceDate`, `billingScheduleIds` (up to 200) and the bill-through date as `targetDate`
[Dev guide: connect-resources-create-invoices-from-billing-schedules].

- **Send the schedule ids alone.** An account id in the same request takes precedence and bills its other schedules too. T15 An order
  id (`billingTransactionId`) takes precedence over both [Dev guide: connect-resources-create-invoices-from-billing-schedules].
- **On or before.** A period that starts on the target date is billed. T15
- **The rest of a term:** the term's end date as target billed all twelve months of a monthly schedule on one invoice, one line per
  period; posting it left the schedule `CompletelyBilled` and its sibling on the same order untouched. T15
- **Nothing is stored.** A standing bill-through date needs a custom field and code that passes it as the target
  [inferred]. For batch runs the target date is at most 12 months ahead by default [Help: ind.billing_invoice_batch_run].

## Posting and draft holds

An unposted draft invoice holds its schedules: later runs filter 0 of them until the draft is
posted with `actions/standard/postDraftInvoice`. Posting advances `NextBillingDate`. T15
Voiding an invoice reverts its schedule to Ready For Invoicing. T15

## Grouping

- `BillingScheduleGroup.LegalEntityId` is fixed at creation (not createable or updateable). Legal
  entity is part of the default invoice group, so different legal entities always split invoices.
  T15
- **When lines merge.** Schedules in one group merge into one line when their period start and end dates match.
  Quantity and amount are summed, `HasMultipleItems` is true and `BillingScheduleId` is null. This held for an original
  with a +1 amendment (on demand and in a run) and with a -1 one (in a run); a mid-period change stayed a separate line in its prorated first
  period, then merged. T13 Help: [Help: ind.billing_invoice_scheduler_amended_bundle_schedule_groups].
- **Read or print the split** from `BillingPeriodItem` (`BillingScheduleId`, `InvoiceLineId`, `Amount`), one row per schedule. T13 T15
  It has no quantity or unit price: take those, and `Category` (Original or Amendment), from its schedule.
  [Open: a document template that lists these rows under a merged line]
- **Keep an amendment on its own line.** Setting that schedule's `InvoiceGroupType` to Billing Schedule before the run
  did it, but on a separate invoice. T13 No setting for separate lines on the same invoice was found in Help.
- **Different periods don't merge**, except where a negative schedule nets out the original's remaining term:
  [after a cancellation](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#what-a-cancelled-group-still-bills), or on a
  [rebill after a void and a price amendment](invoicing.md#void-correct-rebill). A run over several periods, or the catch-up after a suspension, writes one line
  per period. T13 For one line across periods set `BillingTerm` before activation: monthly with a term of 3 gave one line of
  300 for three months. Afterwards it is fixed: an edit on the activated order product did not reach the schedule, and
  the schedule and group fields aren't editable. T13
- **Invoice Line Summary** (a component on the invoice page) groups a product's lines under one row, on screen only. T14
- **Grouping key on the invoice.** `Invoice` has no custom key or group type field. `Invoice.GroupingKey` holds the full
  lowercased composite key, ending in the custom key; two schedules with one key made one invoice, and an admin could
  query the field. T15 [Open: read it as a non-admin]
- **Report the custom key.** Two `InvoiceLine` formulas through `BillingScheduleId` returned `CustomInvoiceGroupKey` and
  `InvoiceGroupType`. An asynchronous flow on `InvoiceBatchRun` (Status Completed) copied them to custom `Invoice` fields, on
  posted invoices too. T15 On a merged line the formulas would be blank, since it has no schedule id [inferred].
- **In the preview.** For an activated order the preview response gave `customGroupingKey` on the invoice and on each line,
  with schedule ids; for a draft order both were null. T15 The dev guide's preview pages don't list the key.
- Invoice grouping, the custom key included, needs the Revenue Cloud Billing license [Help: ind.billing_schedule_invoice_grouping].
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

- **One net schedule per order product.** Activation created one `LineItemCharge` schedule per order product, already net,
  and no schedule for the discount or promotion (T13 a manual discount, T14 T15 a promotion). Don't create a standalone
  schedule for the adjustment line: it billed as a negative Charge line (T14), which counts the discount twice because the
  charge is already net [inferred].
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
  [billing-setup](../../billing-setup/references/measured-264.md)): the ratio divides by zero. Take gross as
  `BillingSchedule.UnitPrice` x billed quantity x the period's share of the pricing term; the
  whole gross is the discount. [inferred] [Open: measure gross on a 100% discount line's invoice
  period]
- **Billing Term** accepts 1 to 1200; an 18-month term bills as periods plus a stub; see
  [billing-setup](../../billing-setup/references/measured-264.md). T15

## Ingestion (debit memo to invoice)

- Minimal header: `referenceEntityId`, `status`, `invoiceDate`, `billToContactId`; no
  `billingAccountId` and no lines. Ingested lines need `billingAddressId`. T15
- Lines on one ingested invoice can carry different legal entities; posting gives each line its
  own entity's accounting period. T15
- On an invoice ingested with its own lines, not from a memo, the header takes the org's default legal entity unless the request sends `legalEntityId`, even when every line names another. T14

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
