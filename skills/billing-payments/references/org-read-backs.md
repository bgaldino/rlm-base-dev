# Billing Payments — Org Read-backs in Full

Read this after a write, before you compare: each item gives the full query, what to wait for, how long, which status is a
failure, and which cases are not measured. The list in [SKILL.md](../SKILL.md#org-read-back) says which item a write needs. Text moved
from billing-operations' SKILL.md unchanged, apart from this split; invoice, schedule and tax read-backs stay in
[billing-operations](../../billing-operations/references/org-read-backs.md).

Record the time `T0` (UTC) and the row counts you will compare (`SELECT COUNT() FROM Payment`,
and the same for `Invoice`, `CreditMemo` or the junction the write touches) before the write.
Use `--target-org <sf_alias_or_username>` with `sf`; the harness `verify` takes it as `--org`.

- **Payment, credit, unapply and rule-based application** (the Connect calls in
  [payments-and-credits.md](payments-and-credits.md)). Wait for: none (the measured calls are synchronous).
  Run `PYTHONPATH="<skill_dir>/../.." python -m scripts.txn_data_harness.cli verify --org <sf_alias_or_username> --invoice-ids <ids> [--payment-ids <ids>] --json`
  and read `checked` and `skipped`, not just the exit code. It compares `Balance` with the amounts and application
  rows for the ids you pass and skips anything outside the measured cases (Line and Header Level, 264;
  at Header Level the invoice line balances, write-offs and credit-memo refunds), so a skip is not a pass. It does not find rows you did not name, so also compare the junction row count at the
  org's settlement level (Line Level: `PaymentLineInvoiceLine`, `CreditMemoLineInvoiceLine`; Header Level:
  `PaymentLineInvoice`, `CreditMemoInvApplication`) with the count before: prior plus the rows the call should
  add, and the other level's junction empty. After an unapply, the original row stays Applied with its unapplied flag Yes
  (`UnappliedStatus` on line rows, `HasBeenUnapplied` on header rows) and a new Unapplied row exists.
- **Write-off.** Before it, record each invoice's `Balance`. Wait for: `Invoice.WriteOffStatus` to read `Completed` with `Balance` 0 (asynchronous; up to about three
  minutes measured). Check both: an invoice reopened after an earlier write-off still reads `Completed`. `Failed`, or anything else after about five minutes, is a failure to investigate. Then
  `SELECT Id, Balance, WriteOffStatus, WriteOffTotalChargeAmount, WriteOffTotalTaxAmount FROM Invoice WHERE Id IN ('<ids>')` has `Balance` 0, and
  `SELECT Id, Status, ReasonCode, TotalAmountWithTax, ReferenceEntityId FROM CreditMemo WHERE ReferenceEntityId IN ('<ids>') AND CreatedDate > <T0>` has one `Posted`
  memo per invoice, with your reason code and a total equal to the balance you recorded. Compare the two write-off totals only by their sum, which is that balance too.
- **Payment run** ([payments-and-credits.md](payments-and-credits.md#payment-runs)). Before it, list the items the run should take, each one's `RequestedAmount` and its invoice's
  `Balance`. Wait for: your scheduler's new run to read `Completed`. A daily or monthly scheduler keeps its earlier runs, so ask only for
  runs from the start time you expect, converted to UTC from the scheduler's `TimeZone`:
  `SELECT Id, Status, CreatedDate, TotalFilteredScheduleItems, TotalFailedScheduleItems FROM PaymentBatchRun WHERE BillingBatchSchedulerId = '<scheduler>' AND CreatedDate >= <that start time in UTC> ORDER BY CreatedDate DESC`.
  The run is created at the scheduler's start time, not when you save it. `Failed` or `Stopped`, no run about two minutes after that start time, or one still going after about 10
  minutes, is a failure to investigate. A completed run can hold failed items, so read them:
  `SELECT Id, Status, RequestedAmount, ProcessedAmount, PaymentId, Payment.Amount, PaymentRunMatchingValue FROM PaymentScheduleItem WHERE Id IN ('<ids>')`.
  Compare it, and `SELECT Id, Balance FROM Invoice WHERE Id IN ('<invoice ids>')`, with your list.
  Each item with an open invoice is `Applied` with one payment for the smaller of the requested amount and the invoice's balance, and the balance fell by what was applied to it; an item whose invoice was already
  settled is `Canceled`, not charged; `Failed` or `Apply Failed` is a failure to investigate. (An item over several invoices is not measured.) An item on a schedule that references a collection plan has no such check: compare its payment with the requested amount. Items you filtered out keep their status.
- **Debit memo to invoice** ([payments-and-credits.md](payments-and-credits.md#from-debit-memo-to-invoice)). Before it, read the memo's lines
  (`SELECT Id, ChargeAmount FROM DebitMemoLine WHERE DebitMemoId = '<memo>'`) and, for a run, check that its `NextBillingDate` is on or before the run's target date: a later memo rightly stays Ready. Wait for: the run, as for [*Invoice generation, scheduled batch*](../../billing-operations/references/org-read-backs.md), or for ingestion,
  `SELECT Id, Status, InvoiceGenerationStatus FROM DebitMemo WHERE Id = '<memo>'` to read `Draft Invoice Generated` or `Posted Invoice Generated` (still `Ready for Invoice Generation` or `Processing` after about
  two minutes is a failure to investigate). The memo reads `Draft Invoice Generated` if the new invoice is a draft and `Posted Invoice Generated` once it is posted, and
  `SELECT Id, InvoiceId, ChargeAmount FROM InvoiceLine WHERE ReferenceEntityItemId IN ('<memo line ids>')` has exactly one line per memo line with its charge. A memo still Ready after a completed
  run was not converted: read `RevenueTransactionErrorLog`, and then check the tax engine, since the message doesn't name it.
- **Accounting period close** ([accounting.md](accounting.md#what-a-close-checks)). Wait for:
  `SELECT Id, Status, ClosureStage FROM LegalEntyAccountingPeriod WHERE Id = '<period>'` to read Closed with `ClosureStage` `Completed` (about eleven minutes measured, Pending Closure
  meanwhile). `Error`, a period still `Open` after about two minutes, or one still pending after about 30 minutes, is a failure to investigate. `Open` with a `ClosureStage` that is no longer blank after those
  two minutes is a close that failed to start. With a cloned closing definition compare `Status` only.
- **Ledger rules.** After you add or change one, post one test transaction, then
  `SELECT Id, Debit, Credit, DebitGeneralLedgerAccountId, CreditGeneralLedgerAccountId, GeneralLedgerAcctAsgntRuleId, GenlLdgrJournalEntryRuleId, ReferenceTransactionRecordId FROM TransactionJournal WHERE ReferenceTransactionRecordId IN ('<source record ids>')`.
  The source record is the one the rule's transaction type names: an invoice line, a memo line, a payment, or an application row. Wait for: the rows; none after about two
  minutes is a failure to investigate, unless no rule should match. Compare: one debit and one credit row for each rule that applies to that record (for each of its journal entry rules, when it has them), no other rule's rows, the accounts you intended, and total `Debit` equal to total `Credit`. For application rules, unapply once
  as well and pass both rows' ids, the apply's and the unapply's: each account's debits and credits then net to zero. Equal totals alone don't show an unapply posted in the wrong direction, nor a line posted twice: count the rows per line.
- **Default saved payment method.** Wait for: none known (the call is not measured). `SELECT Id, IsDefault FROM SavedPaymentMethod WHERE Id IN ('<old>','<new>')` has true on the new one only.
- **Standard value sets** (`CreditMemoReasonCode`, `PaymentRunBatch`). Before it, save the field's values with
  `sf sobject describe --sobject CreditMemo --target-org <sf_alias_or_username> --json` (`ReasonCode`; for the other set, `PaymentScheduleItem` and `PaymentRunMatchingValue`). Wait for: the deploy to succeed. Run it again: every
  earlier value is still there, plus yours.
- **Refunds.** The skill gives no
  tested read-back for these: label the result "unverified: human must read back" unless you query the stored
  records (`Refund` and the like) and compare them with what you intended.
