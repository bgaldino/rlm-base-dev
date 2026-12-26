# Billing Operations — Org Read-backs in Full

Read this after a write, before you compare: each item gives the full query, what to wait for, how long, which status is a
failure, and which cases are not measured. The list in [SKILL.md](../SKILL.md#org-read-back) says which item a write needs. Text moved
from billing-operations' SKILL.md unchanged, apart from this split; payments, credits, refunds, write-offs, debit memos, period close and the ledger are in
[billing-payments](../../billing-payments/references/org-read-backs.md).

Record the time `T0` (UTC) and the row counts you will compare (`SELECT COUNT() FROM Invoice`,
and the same for `BillingSchedule`, or `CreditMemo` for a void) before the write.
Use `--target-org <sf_alias_or_username>` with `sf`.

- **Invoice generation, scheduled batch.** Wait for: the run. Poll
  `sf data query -q "SELECT Id, Status, JobType, CreatedDate, BillingBatchSchedulerId FROM InvoiceBatchRun ORDER BY CreatedDate DESC" --target-org <sf_alias_or_username>`
  until the run you started (newer than `T0`) has `Status` `Completed`; any other final status is a failed run to
  investigate, not to wait out; no new run after about two minutes, or a run not `Completed` after about 10 minutes,
  is also a failure. Then query `Invoice`
  (`Status`, `Balance`, `InvoiceBatchRunId`) and `InvoiceLine` (`BillingScheduleId`, `HasMultipleItems`, `ChargeAmount`,
  `TaxProcessingStatus`) as in the *Read-backs* query block of [invoicing.md](invoicing.md). Compare: the invoices with
  that run's `InvoiceBatchRunId` number what the run's filters should select (none missing, none doubled; the total is
  the prior count plus those), `Status` is Draft or Posted as the Post invoices switch was set, and each line's
  `ChargeAmount` equals its schedule's `BillingPeriodAmount` (joined on `BillingScheduleId`) rounded to the currency's
  precision, so allow half a unit of it per line (JPY has no decimals: a 44,033.42 period bills 44,033;
  [backdated-asset-lifecycle.md](../../rlm-business-apis/references/backdated-asset-lifecycle.md)). A run over
  several periods writes one line per period, each compared on its own. A merged line (`HasMultipleItems` true) has no
  `BillingScheduleId`: compare its `BillingPeriodItem` rows instead, each `Amount` with its own schedule's `BillingPeriodAmount`,
  and the line with their sum ([when lines merge](scheduler-and-invoice-measured.md#grouping)). For a partial period, record the
  lines without comparing them (not measured). After a cancellation, don't compare
  with the period amount: match the lines to the case in the table of
  [asset-lifecycle-changes](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#what-a-cancelled-group-still-bills) (a credit, a zero line, or two
  lines whose net is the charge up to the cancellation date). A rebill after a void and a price amendment also carries one zero line, the original's
  remaining amount netted against the negative schedule; frequency and end-date amendments are not measured for this. A schedule's `BilledAmount` and `NextBillingDate` move only when its invoice is posted, so read them after
  posting, not on a draft.
- **Catch-up bill run.** It creates no invoices; it advances the schedules a legacy system already billed
  ([invoicing.md](invoicing.md) → *Suspend, resume and catch-up*). Whether it writes an `InvoiceBatchRun` is not
  measured: if one newer than `T0` appears, wait for it as above. Then, against the schedules you targeted, check
  `SELECT COUNT() FROM InvoiceLine WHERE BillingScheduleId IN ('<id1>','<id2>') AND CreatedDate > <T0>` is 0, and that
  each schedule's `NextBillingDate` is now after the target date and its `BilledAmount` rose. The exact amounts are not
  measured. Schedules still unchanged after about two minutes are a failure to investigate.
- **On-demand generation and draft-to-posted.** An on-demand run is not measured to create an `InvoiceBatchRun`
  ([invoicing.md](invoicing.md) → *On demand* covers only the Generate Invoices action), and posting drafts later may run
  as an `InvBatchDraftToPostedRun` record (named in the data-model billing domain; not measured here), so do not
  poll `InvoiceBatchRun` for them. For on-demand generation, query
  `SELECT Id, Status, Balance FROM Invoice WHERE BillingAccountId = '<acct>' AND CreatedDate > <T0>`, where `<acct>`
  is the billing account whose due schedules you invoiced: the rows must number exactly the invoices those schedules
  should add (only new invoices, so no prior count is added). Fewer rows after about two minutes is a failure to
  investigate. The Invoice Creation API gives the status you send as `action` (Draft or Posted); the status the Generate
  Invoices quick action gives is not measured, so record it. Fail on an `... In Progress` status still there at two minutes. Posting drafts creates no invoices, so for draft-to-posted skip
  the count. Wait for: each invoice you posted to read `Posted`; poll by Id, and any not `Posted` after about two
  minutes (still `Draft`, in an `... In Progress` status, or any other status) is a failure to investigate. For both,
  read the `InvoiceLine` rows of those Ids (the new rows, or the ones you posted) and compare `ChargeAmount` with the
  schedule's `BillingPeriodAmount` as above. Record `Balance` without comparing it: tax is estimated on draft and actual on posted
  ([invoicing.md](invoicing.md)), so it can change on posting, and no expected value is measured.
- **Void, correct, rebill** ([invoicing.md](invoicing.md#void-correct-rebill)). Before the void, record each affected schedule's
  `NextBillingDate`. Wait for: the invoice to read `Voided` (any other status after about two minutes, `Void In Progress` or still `Posted`, is a failure to investigate).
  Then `SELECT Id, Status, Balance FROM Invoice WHERE Id = '<invoice>'` has `Balance` 0,
  `SELECT Id, Status, TotalAmountWithTax FROM CreditMemo WHERE ReferenceEntityId = '<invoice>'` has one `Posted` memo equal to the
  invoice's `TotalAmountWithTax`, and
  `SELECT Id, Status, NextBillingDate FROM BillingSchedule WHERE Id IN ('<ids>')` shows the date moved back to the voided period. After the
  correction, read the group fields you changed; after the rebill, check the new invoice as for on-demand generation.
- **Next billing date override.** Wait for: none. `SELECT Id, NextBillingDateOverride, EffectiveNextBillingDate FROM BillingScheduleGroup WHERE Id = '<group>'`
  has the override you set, and `EffectiveNextBillingDate` unchanged. After on-demand generation bills it, the override is null; a batch run is not measured.
- **Standalone schedule amendment** ([invoicing.md](invoicing.md#amend-a-billing-only-schedule-group)). Before it, record the group's rows from
  `SELECT Id, Category, Quantity, UnitPrice, TotalAmount, BillingTermUnit, BillingScheduleStartDate, BillingScheduleEndDate, CancellationDate FROM BillingSchedule WHERE BillingScheduleGroupId = '<group>'`.
  Wait for: the returned `statusUrl` to report the request completed; an error, or no result after about two minutes, is a failure to investigate. Then
  run the query again and compare the net, not each added row: one request can write several rows. For a quantity change, `Quantity` summed over
  the rows covering each period from the change date equals the sum you recorded for that period plus the signed change you sent (it is a delta, not a
  target). For `PriceAmend`, a frequency or an end-date change on a group with one original row, that row has `CancellationDate` equal to the change
  date, one added row is negative for its remainder, and one has the requested price, unit or end date. `DeltaPriceAmend`, and these changes on a group with
  several rows, are not measured: record the rows and report them as unverified.
- **Billing Forecast run.** Wait for: the `InvoiceBatchRun` with `JobType = 'Forecast'` to read `Completed`
  (about a minute measured; a `Failed` run, or any other final status, is a stop; still in progress after about 5 minutes is a failure to investigate). Run the three queries in [invoicing.md](invoicing.md) → *Billing Forecast*. Compare:
  `TotalForecastLines` equals the `BillingForecast` rows for that `InvoiceBatchRunId`, each `ChargeAmount` equals its
  schedule's `BillingPeriodAmount` within half a currency unit (rounding as above), and forecast schedules read `Forecasted`. Count the target schedules in `PendingForecast` before the
  run: with any pending, a 0-line `Completed` run is not success; with none pending and `shouldRecalculateAllForecastLn`
  false, 0 lines is the expected no-op ([invoicing.md](invoicing.md) → *Billing Forecast*).
- **Invoice document** (`.../document/actions/generate`). Wait for: `DocumentGenerationProcess.Status`
  `Success` (poll `SELECT Id, Status FROM DocumentGenerationProcess WHERE Id = '<id from the response>'`).
  `Failure` or `Blocked` is a stop (264 picklist: `Blocked`, `Failure`, `InProgress`, `Success`, `Waiting`,
  `scripts/erd/schema_diff/264-clm-schema.json`). Only `Waiting` or `InProgress` is waited out, and still
  in progress after about 5 minutes is a failure to investigate. Then read
  `InvoiceDocument.ContentDocumentId`, download the `ContentVersion` file and apply the PDF checks in
  [invoicing.md](invoicing.md) (magic bytes, size equal to `ContentSize`, title equal to the document number).
  Those three do not show that the PDF has its values: on quote PDFs, where the title was the one the request set, they also passed
  two that were the template frame only [Measured: 2026-12-26, 264, Enterprise scratch build]. So read the PDF's text too: the document
  number, a charge line's name and the total, compared as in invoicing.md (by the repository's copy of the mapper, the printed Total is
  the balance at generation). [Open: run the text check on a full invoice PDF and all the checks on an empty one.]
- **Tax.** The skill gives no
  tested read-back for it: label the result "unverified: human must read back" unless you query the stored
  records (`InvoiceLineTax` and the like) and compare them with what you intended.
