# Billing Operations — Verifying Balances and Applications

Read this when checking, without writing anything, that invoices, invoice lines,
payments, credit memos, refunds, write-offs and payment schedules agree with the rows
applied to them. Parent: [SKILL.md](../SKILL.md). What the application levels do and how
they were measured is in [payments-and-credits.md](../../billing-payments/references/payments-and-credits.md) →
*Measured: Line Level application*, and for Header Level in the harness's
`scripts/txn_data_harness/docs/contracts-billing-settlement.md` → *Header Level*
[Repo: scripts/txn_data_harness/docs/contracts-billing-settlement.md]; this page does not
repeat it.

## The verifier

`cli verify` in the Transaction Data Harness reads records by id and runs the checks
below. It only runs SOQL queries [Repo: scripts/txn_data_harness/verify.py].

```bash
# ids from a harness manifest (repeat --manifest for several; --latest reads only the newest)
PYTHONPATH="<skill_dir>/../.." python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> --manifest <run-id-or-path>
# ids by hand; add --payment-ids for a payment with no applications, --credit-memo-ids
# for a memo applied to nothing, --payment-schedule-ids for payment schedules
PYTHONPATH="<skill_dir>/../.." python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> \
  --invoice-ids <invoiceId>,<invoiceId> --payment-ids <paymentId> --json
# force the level, for example as a negative control
PYTHONPATH="<skill_dir>/../.." python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> \
  --invoice-ids <invoiceId> --expect-level header
```

Exit codes:

- **0**: no check failed. A skipped check is not a failure, so a run where every
  balance check skipped also exits 0: read the counts. The last text line is
  `RESULT: pass (N checked, M skipped)`, or `RESULT: pass (no balances checked; M
  skipped)`; `--json` carries `checked` and `skipped`. They count balance-check
  results: one per invoice for `invoice_balance`, one per line when
  `invoice_line_balance` runs and one per invoice when it skips (or when it fails
  because no lines could be read, counted as checked), one per payment for
  `payment_balance`, one per credit memo for `credit_memo_balance`, one per refund for
  `refund_balance`, one per invoice with a `WriteOffStatus` or a write-off credit memo
  for `invoice_write_off`, and one per payment schedule asked for, for
  `payment_schedule`.
- **1**: at least one check failed. `--json` prints every result with its check name,
  subject id, status and detail.
- **2**: no report, because the input or a Salesforce request was bad: a malformed,
  unknown or unreadable id, a missing manifest, one that is not UTF-8 JSON or not a JSON
  object, or an id value in it that is not a string or a list of strings; a refused
  query or login, a failed connection (including the `--api-version latest` lookup), or
  an `sf` CLI that is not on `PATH`, or any other unexpected error (named with its
  type). An `ERROR:` line goes to stderr; with `--json`, stdout gets
  `{"ok": false, "error": "..."}`. A usage error (no `--target-org`, an unknown
  `--expect-level` value, an unrecognized or extra argument) is reported by argparse
  instead: usage text and the error on stderr, exit 2, and, when the command line
  contains the token `--json`, one `{"ok": false, "error": "usage: ..."}` object on
  stdout. `verify` refuses abbreviated options: `--jso` is an unrecognized argument.

Ids may be 15 or 18 characters; they are converted to the 18-character form before
querying. As in Salesforce, the suffix of an 18-character id restores the case of its
first 15 characters, so `3TT000000000001AAA` reads as `3tt000000000001AAA`; an id whose
suffix fits no casing is refused. If stdout is closed early (`verify --json | head -1`),
the output stops quietly and the verify process still exits with the checks' result; a
shell pipeline reports the last command's status, so read verify's with
`set -o pipefail` or `PIPESTATUS` (`pipestatus` in zsh). From a manifest, `verify` reads `invoice_id` or `invoice_ids`, and `payment_id` or
`payment_ids` when the manifest has them (the `payment_applied` settlement stage writes
`payment_ids`; earlier stages write none). A manifest with no ids is only a warning when another
source supplies ids.
`--latest` reads only the newest manifest, so after a batch of several scenarios pass
each manifest with `--manifest` (repeatable) or the ids with `--invoice-ids`.
Payments are found through the invoices' application rows, or passed with
`--payment-ids` (for example one with no applications). `--payment-ids` alone checks just
those payments.

## Checks

Amounts compare exactly as decimals, with no rounding, so a currency with zero or three
decimal places is checked as it is stored. The net of a set of application rows is the
sum of the Applied amounts less the Unapplied amounts. A null `Balance` fails wherever the check runs.

**Only what was measured is checked.** The balance checks run only on records inside
one allow-list, the cases measured on 264 orgs at Line Level and at Header Level.
Anything outside it is skipped with the first cause found; nothing is guessed.

| Record | Measured when |
| ------ | ------------- |
| Application row | `Type` Applied, and no unapplied flag (`UnappliedStatus`, `HasBeenUnapplied`) is `Yes`. Both flags are picklists of No, Yes and NA [Measured: 2026-11-25, 264, scratch org, API 68.0]. Or a reversed pair: the Applied row flagged Yes and the one `Type` Unapplied row (its own flag NA) that names it, on the same invoice or invoice line and the same payment, credit memo or credit memo line, with the same `Amount`. The naming field is `RelatedPaymentLineInvcLineId` / `RelatedCrMemoLineInvcLineId` on line rows [Measured: 2026-11-26, 264, scratch org, API 68.0, Line Level] and `AssociatedPaymentLineId` / `AssociatedLineId` on header rows [Measured: 2026-11-28, 264, fresh scratch org, API 68.0, Header Level]. Rows net as Applied minus Unapplied, so a pair nets to zero, as the rollups did. |
| Refund row | `RefundLinePayment`: `Type` Applied with `HasBeenUnapplied` No, or a reversed pair whose Unapplied row's `AssociatedRefundLinePaymentId` names the Applied one (same payment, refund and amount). `CreditMemoLineRefund`: `Type` Applied with `UnappliedStatus` No. [Measured: 2026-11-28, 264, scratch org, API 68.0, Line Level] |
| Invoice line | `Type` Charge (Tax, Adjustment, null or any other value is not); `AdjustmentAmount` null or zero; and nothing converted, or a negative line converted whole with no tax part (`ConvertedNegAmount` = `ChargeConvertedNegAmount` = `-LineAmount`). |
| Invoice | `Status` Posted; its own evidence is not both levels; no `WriteOffStatus`, or Completed with at most one write-off credit memo; `WriteOffTotalChargeAmount` null or zero unless `WriteOffStatus` is set; `WriteOffTotalTaxAmount`, `TotalAdjustmentAmount` and `TotalTaxesCapturedAtHeader` null or zero; `TotalConvertedNegAmount` equal to the sum of its lines' `ConvertedNegAmount`; every line and every application row measured. |
| Payment | `Status` Processed with application or refund rows, or Canceled with neither; application rows of one level only; `NetPaymentCreditApplied` null or zero; every application and refund row measured. |
| Credit memo | `Status` Posted, or Draft with no application or refund rows (Pending, Void In Progress, Canceled, Error and Voided are not); application rows of one level only; no header-level refund rows (`CreditMemoRefund`, not measured); every application and refund row measured. Read by the ids on the credit application rows (through `CreditMemoLine` for line rows), or passed with `--credit-memo-ids`. |
| Refund | `Status` Processed; no `CreditMemoRefund` rows; every row measured. Refunds are found through the refund rows of the payments and credit memos read. A refund's skip does not reach its payment or credit memo: each checks its own rows. |

An invoice and a payment or credit memo joined by an application row, both read, are
measured only together: when either is outside the allow-list, the other is skipped too,
and this repeats until nothing changes, so a payment or memo applied to two invoices
links them. At every hop the skip names the neighbour and the origin record with its
cause, for example `linked payment 0aQ...; origin invoice 3tt...: Status Draft; ...`.
Invoices and payments outside the set are not read, so they do not propagate. At Header
Level the invoice, payment and credit memo balances are checked against the header
rows; the invoice line balances are skipped, because Header Level leaves the line
rollups at zero, and so is `invoice_write_off`, which was measured at Line Level only.
An unpaid invoice with no evidence still gets `invoice_balance`, and
`application_level` still runs.

| Check | Passes when |
| ----- | ----------- |
| `application_level` | The invoice has no application rows of the other level, and its `SettlementLevel` does not name the other level. Line rows: `PaymentLineInvoiceLine`, `CreditMemoLineInvoiceLine`. Header rows: `PaymentLineInvoice`, `CreditMemoInvApplication`. Skipped for an invoice with neither application rows nor a `SettlementLevel`, whether the level was detected or forced with `--expect-level`. Not gated by the allow-list. |
| `invoice_balance` | On a measured invoice: `Balance = TotalAmountWithTax - NetCreditsApplied - NetPaymentsApplied + TotalConvertedNegAmount`, and each rollup equals the net of the invoice's credit or payment rows at its own level (header rows when its evidence is header level, otherwise line rows). An unpaid invoice with no rows and no `SettlementLevel` is measured. A write-off credit memo's rows count in `NetCreditsApplied`, so the formula is the same for a written-off invoice. |
| `invoice_line_balance` | On a measured invoice whose own evidence is line level (line rows or `SettlementLevel` `InvoiceLine`; an invoice with no evidence is skipped, and so is a header-level one): per line, `Balance = LineAmount - NetCreditsApplied - NetPaymentsApplied + ConvertedNegAmount`, and each rollup equals the net of that line's rows. An invoice with no readable lines fails. |
| `payment_balance` | On a measured payment: `Balance = Amount - NetApplied - NetRefundApplied`, `NetApplied` equals the net of the payment's application rows on any invoice, and `NetRefundApplied` the net of its `RefundLinePayment` rows. |
| `credit_memo_balance` | On a measured credit memo: `Balance = TotalAmountWithTax - NetCreditsApplied - NetRefundsApplied`, `NetCreditsApplied` equals the net of the memo's application rows on any invoice, and `NetRefundsApplied` the net of the `CreditMemoLineRefund` rows on its lines. |
| `refund_balance` | On a measured refund: `Balance = Amount - NetApplied`, and `NetApplied` equals the net of the refund's rows on any payment or credit memo line. |
| `invoice_write_off` | Only for an invoice with a `WriteOffStatus` or a write-off credit memo (`SourceAction` `WriteOffPostedInvoice`, `ReferenceEntityId` the invoice): `WriteOffStatus` is Completed, and `WriteOffTotalChargeAmount`, the memo's `TotalAmountWithTax` and the net of the memo's rows on the invoice are equal. Skipped at Header Level. |
| `payment_schedule` | Only for the schedules passed with `--payment-schedule-ids`: `TotalPaymentScheduleItemAmount` equals the net of its items' `RequestedAmount` (Canceled items left out), `TotalCanceledAmount` the Canceled items' amount (null when there are none), `AvailableRequestedAmount = TotalRequestedAmount - TotalPaymentScheduleItemAmount`, and `RemainingAmountToBeProcessed = TotalPaymentScheduleItemAmount - TotalProcessedAmount`. Measured only for a schedule in Draft, Open or Canceled whose items are Draft or Canceled and name no payment (no payment run has run, which needs a payment gateway); any other schedule skips. |

The level to expect comes from `--expect-level`, or else from the records: application
rows of one level, or a `SettlementLevel` of `InvoiceLine` or `Invoice`. An invoice with
neither is skipped, however the level was chosen. When the invoices show both levels, each invoice with
rows or a `SettlementLevel` fails, and each invoice with neither is skipped. The Billing Settings
level itself is not read: `BillingSettings` is not queryable through the Tooling API
(`INVALID_TYPE`) [Measured: 2026-11-25, 264, scratch org, API 68.0].

## What the formulas rest on

[Measured: 2026-11-25, 264, scratch org, API 68.0, Line Level], on a payment applied at
posting and two credit memos applied to one line:

- `Invoice.SettlementLevel` was `InvoiceLine` on invoices with an application and null
  on invoices without one. It is also null on an invoice whose every
  application was unapplied (the original rows stay Applied with `UnappliedStatus` Yes, so
  do not read an Applied row alone as in force)
  [Measured: 2026-11-27, 264, fresh scratch build, API 68.0, Line Level]
  (*Measured: unapply* in [payments-and-credits.md](../../billing-payments/references/payments-and-credits.md)).
- The invoice total to use is `TotalAmountWithTax`. `TotalChargeAmountWithTax` held the
  charge without tax, and `InvoiceLine.ChargeAmountWithTax` equalled `ChargeAmount`
  with `ChargeTaxAmount` 0, although the line carried `TaxAmount`.
- `InvoiceLine.LineAmount` was charge plus tax, and the line's `Balance` was
  `LineAmount` less its `NetCreditsApplied` and `NetPaymentsApplied`.
- A Canceled payment with no applications kept `Balance` equal to `Amount`.

[Measured: 2026-11-28, 264, fresh scratch org, API 68.0, Header Level]:

- Every application was a header row and `Invoice.SettlementLevel` read `Invoice`. The
  invoice, payment and credit memo balances followed the same formulas, each rollup the
  net of the header rows. The invoice lines kept `Balance` = `LineAmount` with both
  rollups 0, and the credit memo lines kept `NetCreditsApplied` 0.

[Measured: 2026-11-28, 264, scratch org, API 68.0, Line Level], each in the harness's
`scripts/txn_data_harness/docs/contracts-billing-settlement.md` under the section named:

- *Negative invoice lines*: a negative line converted whole adds back through
  `ConvertedNegAmount` on the line and `TotalConvertedNegAmount` on the invoice.
- *Standalone credit memo*: a memo's `NetCreditsApplied` is the net of its application
  rows on any invoice.
- *Invoice write-off*: a write-off makes one credit memo whose rows count in the
  invoice's `NetCreditsApplied`.
- *Refunds without a gateway*: `NetRefundApplied` on a payment and `NetRefundsApplied`
  on a credit memo are the net of their refund rows.
- *Payment schedules*: the four schedule totals above, before any payment run.

Not measured, so outside the allow-list: unapplied rows other than the measured reversed
pair (an unapply is always whole; `cli unapply` and the measurements are in
`scripts/txn_data_harness/docs/contracts-billing-settlement.md` → *Unapply* and → *Header Level*), an invoice
whose own evidence shows both levels, write-offs at Header Level or with more than one
write-off credit memo, header-level refund rows (`CreditMemoRefund`), a partly converted
negative line or one with a tax part, how `NetPaymentCreditApplied` and adjustments
change a `Balance`, invoices with header-level tax or separate tax lines, credit memos
in any status other than Posted or an unapplied Draft, payments in any status other than
Processed or Canceled, refunds in any status other than Processed, and payment schedules
after a payment run. A failure in one of those cases may be the formula, not the data;
measure the fields with SOQL before changing either.

## An invoice's balance on a past date

`Invoice.Balance` is today's. For an earlier date D at Line Level, start from the invoice's `TotalAmountWithTax` if `PostedDate` is on or before D (else 0), and
add `ImpactAmount` from every row, Applied and Unapplied, whose `EffectiveDateTime` is on or before D:

```sql
SELECT Type, ImpactAmount, EffectiveDateTime FROM PaymentLineInvoiceLine WHERE InvoiceLine.InvoiceId = '<invoice>'
SELECT Type, ImpactAmount, EffectiveDateTime FROM CreditMemoLineInvoiceLine WHERE InvoiceLine.InvoiceId = '<invoice>'
```

An apply is negative and an unapply positive; the original row keeps its amount, so leave neither out. An invoice of 1,000 with a payment of 300, a credit of 200 and
the payment later unapplied gave 0, 1,000, 700, 500 and 800 at five dates, as expected, and today's figure equaled `Balance` on three invoices
[Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

- **Don't date by `AppliedDateTime`.** An unapply row copies the original's, which gave 1,000 instead of 500 at one date.
- An application made without an effective date gets the time it was applied.
- Not measured: Header Level, converted negative lines, separate tax lines, write-offs, tax adjustments and voided invoices. As a check, run the sum for today first and compare it with `Balance`.
- An account statement can't do this: its totals are as of the moment it is generated [Help: ind.billing_account_statement_pdf_details].

## Orders that failed to become assets or schedules

Report on `RevenueTransactionErrorLog` by `Category`: `OrderToAsset`, `OrderItemToAsset` and `OrderToBillingSchedule`. A row stays until a new error with the same
category and primary record replaces it, so an old row doesn't prove the order is still broken. The row that this repo's activation flow writes was not replaced: it and the platform's stood side by side on 4 of 4 orders with no assetizable product. The platform usually deletes the flow's row once the assets are made
[Measured: 2026-12-27, 264, default scratch build]. Reading the object needs the Billing Operations User permission set
[Dev guide: sforce-api-objects-revenuetransactionerrorlog]; other sets of the build grant read too, and without View All on the object a user normally sees only the rows they own
[Measured: 2026-12-27, 264, default scratch build: permissions read, and tried as a sales representative]. In practice the platform can also delete a row by itself: most
[`AssetizationFailed` refusals](../../troubleshooting/references/feature-and-transaction-errors.md#an-activated-order-logs-assetizationfailed-another-request-to-create-or-update-assets-is-in-progress) went within seconds [Measured: 2026-12-27, 264, default scratch build]. To see
those, query with `--all-rows` and select `IsDeleted`; a deleted row needs action only if the order's assets are missing.

The log can miss orders that were skipped without an error, such as one that never met the flow's entry conditions
([billing-setup](../../billing-setup/references/order-to-billing-flow-entry-conditions.md)), and one whose
activation flow ended in an error, such as one from before the flow had its error path [Measured: 2026-12-27, 264, default scratch build]. A large deal whose
asset request failed in the platform's queued job does have a row [Measured: 2026-12-27, 264, one scratch build from the default Enterprise shape, `enableLargeTransaction` on, without `LargeTransactionPilot`]. An ordinary order whose
asset request failed in `RLM_Submit_Order_on_Activation` has no assets until its fulfillment plan completes, and a row from the flow, which can outlive the problem
and is normally private to the order's owner; who else sees it is in the linked section ([the error row](../../dro-plans/references/updates-and-runtime.md#the-error-row-of-the-activation-flow)) [Measured: 2026-12-27, 264, default scratch build]. So also look for activated orders with no schedule or asset, by comparing
lists: the ids of activated orders, the `ReferenceEntityId` values on `BillingSchedule`, and the `ReferenceEntityItemId` values (order products) on `AssetActionSource`. Don't rely
on a `NOT IN` subquery over either lookup: both can point to several objects. A semi-join that filters on such a lookup can match nothing without an
error ([usage and billing errors](../../troubleshooting/references/usage-and-billing-errors.md)), though `ReferenceEntityItemId IN (SELECT Id FROM OrderItem ...)` did return the rows [Measured: 2026-12-27, 264, default scratch build]; the `NOT IN` form was not tried [inferred]. A line on a do-not-bill treatment is expected to have no schedule.

## Validation Checks

- `PYTHONPATH="<skill_dir>/../.." python -m pytest --pyargs tests.txn_data_harness.test_verify_billing` (`tests/txn_data_harness/test_verify_billing.py`) runs every check
  against recorded query results, plus one failing case per check. The line-level
  fixture exercises the balance checks; the header-level fixture asserts that the
  invoice, payment and credit memo balances pass against the header rows, that the line
  check skips, and that its unpaid invoice with no evidence still gets
  `invoice_balance`. A separate test holds an invoice with `SettlementLevel` `Invoice`
  and no rows to the invoice formula.
- On a live org, `--expect-level` set to the wrong level must exit 1 naming
  `application_level`. Use an invoice with application rows or a `SettlementLevel`: an
  invoice with neither is skipped, so it cannot fail.

## Queries per stage

```bash
# schedules exist after activation (one flow active)
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT Id, ReferenceEntityId, BilledAmount FROM BillingSchedule LIMIT 20"
# invoices from a run
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT Id, Status, Balance, InvoiceBatchRunId FROM Invoice ORDER BY CreatedDate DESC LIMIT 20"
# tax lines on those invoices
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT InvoiceLineId, TaxAmount, TaxCode FROM InvoiceLineTax LIMIT 20"
```
