# Billing Settlement (credit_applied / payment_applied) — Contracts

> ✅ VERIFIED LIVE at **Line Level** (2026-11-25, a
> Release 264 scratch org, API v68.0, account Infinitech, Credit, Payment and
> Refund Application Level = Line Level). Every request below was sent at
> `v68.0`.
>
> ✅ **Header Level verified live** (2026-11-28, a fresh Release 264 scratch
> org switched to Header Level before any billing data existed, API v68.0):
> see [Header Level](#header-level). Open items:
> [`followups.md`](followups.md#billing-settlement).

The settlement stages run after `invoice_posted` on every kind
(`sales_txn_quote`, `sales_txn_order`, `invoice_ingestion`):

```text
... → invoice_posted → credit_applied → payment_applied
```

`credit_applied` credits the Posted invoice with one credit memo;
`payment_applied` creates one processed payment and applies it. Each is driven
by the scenario's `settlement:` block and is a no-op (it only advances
`reached_stage`) when its own block is absent. Code: `lifecycle.py` → *Step 7 —
Settlement*; `steps.py` → `run_credit`, `run_payment`.

## Application level — read once per org

| Source | How | Observed |
| ------ | --- | -------- |
| BillingSettings (primary) | Metadata SOAP `readMetadata`, type `BillingSettings`, fullName `Billing`, `POST /services/Soap/m/68.0` with the session id. No REST equivalent (BillingSettings is not a Tooling sObject). | `enableTransactionsApplicationToInvoices` = `false` on this Line Level org (Line Level confirmed by the payment-apply error below). |
| `Invoice.SettlementLevel` of THIS invoice (when the settings cannot be read), else the junction of its application rows | `SELECT ..., SettlementLevel FROM Invoice WHERE Id = '<invoiceId>'` (no org-wide query: another invoice's level may predate a change of the setting) | `null` on a Posted invoice until something is applied, then `InvoiceLine`. Picklist: `InvoiceLine`, `Invoice`. (`CreditMemo.SettlementLevel` read `LineLevel`.) |
| `settlement.application_level: line\|header` | Pinned in the scenario; skips the read. | — |

The harness maps `false → line`, `true → header`; both were read on orgs whose
payment-apply error confirmed the level ([Header Level](#header-level) for
`true`). The result is cached per instance URL
for the process and recorded on the manifest (`application_level`,
`application_level_source`); a resumed manifest keeps its recorded level.

Other BillingSettings values on the verification org that shape settlement:

```xml
<enablePaymentApplicationToPostedInvoices>true</enablePaymentApplicationToPostedInvoices>
<enableCrMemoApplicationToPostedInvoices>true</enableCrMemoApplicationToPostedInvoices>
<ruleBasedCrAndPymtAppln>{"first":"Payments","rules":["EA","OI","HI"]}</ruleBasedCrAndPymtAppln>
```

## Order matters: the platform applies open balances at post

| Observation | Evidence |
| ----------- | -------- |
| **Posting a Draft invoice through the post action applied the account's unapplied payment and credit balances to it.** A payment with 40 unapplied and a credit memo with 10 unapplied were both applied to the next quote-path invoice at post, before the settlement stages ran. | [Measured: 2026-11-25, 264, scratch org, Line Level] Query of the application rows after post on a quote-path run's invoice: one `PaymentLineInvoiceLine` (40, from an earlier probe payment) and one `CreditMemoLineInvoiceLine` (10, from an earlier probe memo), both created 14:23:46Z, the post time. The manifest's `settlement_baseline` recorded both. |
| Same effect reported earlier on this org: a Processed payment created before a Draft invoice was posted was applied to it at post (invoice `NetPaymentsApplied` 1000, payment `Balance` 0). | [Measured: 2026-11-25, 264, scratch org, Line Level] Query of the payment, the invoice and its one `PaymentLineInvoiceLine`. |
| **Ingesting an invoice directly as Posted did not apply open balances.** | [Measured: 2026-11-25, 264, scratch org, Line Level] One ingestion run with 40 + 10 available and two with 99 available: baseline `net_payments_applied` and `net_credits_applied` both 0. |
| **A payment created after the invoice posts was not applied on its own** within 60 s, with several open Posted invoices on the account. | [Measured: 2026-11-25, 264, scratch org, Line Level] Query of the payment: `Balance` 100, no application rows at 0–60 s. |

How the harness designs around it:

1. The payment is created **in `payment_applied`, after the invoice is Posted**,
   and applied explicitly — never created ahead of the post.
2. Before applying anything, the first settlement stage records
   `settlement_baseline` (invoice `Balance`, `NetCreditsApplied`,
   `NetPaymentsApplied`, and the ids of any application rows already there).
   Non-zero values were applied by the platform; the stage adds a warning.
3. Amounts (`exact`, `percent`) are computed against the open balance **read
   when the stage runs**, i.e. after whatever the platform applied.
4. Credits are capped so the memo is fully applied (an over-balance memo keeps
   an unapplied balance, measured below), and an `over` payment warns, because
   either leftover will settle the account's next invoice posted through the
   post action.
5. What was applied is read back from the application records **on this
   invoice**, not assumed: an over-payment's rest applied to another invoice is
   not counted (measured: the 99 left on an over-payment was applied to
   the next posted invoice by one `PaymentLineInvoiceLine` row).
6. **Serial runs per account.** A payment is open between its create and apply
   calls, so a sibling scenario posting an invoice for the same account in that
   gap would absorb it. `cli run` refuses `--concurrency > 1` when a batch has a
   settlement target on an account with more than one transaction (`cli plan`
   warns). Separate harness processes against one account are not guarded.

## Credit — `POST /commerce/invoicing/invoices/{invoiceId}/actions/credit`

Async. Measured request and response (an ingested Posted invoice) [Measured: 2026-11-25, 264, scratch org, Line Level]:

```jsonc
POST /services/data/v68.0/commerce/invoicing/invoices/<invoiceId>/actions/credit
{
  "type": "POSTED",
  "taxStrategy": "CopyFromInvoiceLine",
  "effectiveDate": "2026-11-25",
  "description": "PROBE-275 credit",
  "invoiceLines": [{ "invoiceLineId": "<invoiceLineId>", "amountToCredit": 40 }]
}
→ 201 (0.59 s)
{ "errors": [], "referenceLineErrorResults": null, "referenceLineType": null,
  "requestIdentifier": "7ce2a890-e55f-45eb-bdb9-f165285ada32",
  "statusURL": "", "success": true }
```

- No tracker (`statusURL` empty). The `CreditMemo` row (`ReferenceEntityId` =
  invoice, `Description` from the body) exists at once in `Pending`, then reads
  `Posted` with the application done about 3 s later.
- Line Level read-back: one `CreditMemoLineInvoiceLine` (`Type` Applied,
  `InvoiceLineId`, `CreditMemoLineId`); no `CreditMemoInvApplication`. Invoice
  `Balance` 250 → 210, `SettlementLevel` `InvoiceLine`, `SettlementStatus`
  `Partially Settled`; line `Balance` 100 → 60.
- The harness sends `description: "<run_id> credit"` and finds the memo by
  `ReferenceEntityId` + `Description` (the action has no idempotency key; a
  retry after an accepted POST polls instead of POSTing again).

### Tax strategy (per line; the top-level value is required)

[Measured: 2026-11-25, 264, scratch org, Line Level]

| `taxStrategy` | Line | `amountToCredit` | Memo `TotalAmount` / `TotalTaxAmount` / `TotalAmountWithTax` |
| ------------- | ---- | ---------------- | ------------------------------------------------------------ |
| `CopyFromInvoiceLine` | taxed (charge 450, tax 45) | 45 | 45 / **45** / 90 — the line's **whole** tax was copied onto a partial credit ([live run 2](#live-runs-2026-11-25-line-level)) |
| `Calculate` | same taxed line | 10 | 10 / 1 / 11 — tax in proportion (probe memo) |
| `Calculate` (per line, top-level also `Calculate`) | taxed | 45 | 45 / 4.5 / 49.5 (live run 3) |
| `Ignore` | same taxed line | 10 | 10 / 0 / 10 (probe memo) |
| `CopyFromInvoiceLine` | untaxed ingested line | 20 | 20 / 0 / 20 (live run 1) |
| `Ignore` (per line) | untaxed ingested line | 30 | 30 / 0 / 30 (live runs 4 and 6) |
| `Calculate` | untaxed ingested line | 5 | **refused** (below) |

The harness default `tax_strategy: auto` sends `Calculate` on lines with
`TaxAmount > 0` and `Ignore` on lines without. Each line carries its own
`taxStrategy`; the top-level value is the first line's.

### Credit errors (all synchronous, HTTP 400, no memo created)

| Case | Response |
| ---- | -------- |
| `amountToCredit` 200 > line charge 100 | `{"enhancedErrorType":"RecordError","message":"Can't complete request because one or more invoice lines contained an invalid value.","output":{"errors":[],"referenceLineErrorResults":[{"errors":[{"errorCode":"INVALID_API_INPUT","message":"Couldn't credit invoice line <invoiceLineId> because the credit line amount exceeds the invoice line amount"}],"referenceLineId":"<invoiceLineId>"}],"referenceLineType":"Invoice Line","requestIdentifier":null,"statusURL":"","success":false}}` |
| `invoiceLines: []` | `{"enhancedErrorType":"RecordError","message":"Provide at least one invoice line","output":{"errors":[{"errorCode":"INVALID_API_INPUT","message":"Provide at least one invoice line"}],...,"success":false}}` |
| `Calculate` on a line with no tax line | `{"enhancedErrorType":"RecordError","message":"Couldn't create credit memo.","output":{"errors":[{"errorCode":"INVALID_API_INPUT","message":"To calculate tax, the invoice line must have a tax line."}],...,"success":false}}` |

(Apostrophes arrive HTML-escaped as `&#39;` in the raw body.)

### Over the balance but within the charge: accepted, leaves a credit balance

`amountToCredit` 70 on a line with charge 100 and balance 60 was **accepted**:
a probe memo posted at 70, applied 60, and kept `Balance` 10. That
10 was later applied by the platform to the next invoice posted through the post
action (above). The harness caps each line's credit so the memo, tax included,
fits the line's open balance: `Ignore` → balance; `Calculate` → balance ×
charge / line amount, rounded down to the currency's smallest unit; `CopyFromInvoiceLine` → balance
less the line's tax; every case also capped at the charge amount.

## Payment — create, then `POST /commerce/billing/payments/{paymentId}/actions/apply`

### Create (sObject, synchronous)

```jsonc
POST /services/data/v68.0/sobjects/Payment
{
  "AccountId": "<accountId>",
  "Amount": 230.0,
  "Status": "Processed",
  "Type": "Sale",
  "ProcessingMode": "External",
  "GatewayRefNumber": "<run_id>-PAY",
  "Comments": "Transaction Data Harness payment (<run_id>)",
  "EffectiveDate": "2026-11-25T00:00:00.000Z",
  "CurrencyIsoCode": "USD"          // the invoice's currency; omitted on single-currency orgs
}
→ { "id": "<paymentId>", "success": true, "errors": [] }
```

No gateway is involved. `GatewayRefNumber` is the retry key (`Comments` is a
textarea and cannot be filtered). The org is multi-currency; the harness copies
`Invoice.CurrencyIsoCode` onto the payment. Only USD was exercised.

### Apply (synchronous)

```jsonc
POST /services/data/v68.0/commerce/billing/payments/<paymentId>/actions/apply
{ "appliedToId": "<invoiceLineId>", "amount": 60,
  "comments": "PROBE-275 apply", "effectiveDate": "2026-11-25T00:00:00.000Z" }
→ 201 (1.25 s)
{ "appliedDate": "2026-11-25T14:14:38.273Z", "id": "<paymentLineInvoiceLineId>" }
```

- The returned `id` is the `PaymentLineInvoiceLine` (`Type` Applied,
  `PaymentBalance` 40, `InvoiceLineBalance` 90). No `PaymentLineInvoice` row.
  Payment `Balance` 100 → 40, `NetApplied` 60.
- One call per line at Line Level; the harness spreads the amount over the
  chosen lines in order, each up to its balance.
- At Header Level the harness sends the Invoice id as `appliedToId`
  ([Header Level](#header-level)).

### Apply errors (HTTP 400, synchronous)

| Case | Response |
| ---- | -------- |
| `appliedToId` = Invoice id at Line Level | `[{"errorCode":"INVALID_FIELD","message":"Specify an InvoiceLineId as the appliedToId because the Credit Application Level is Invoice Line."}]` |
| `amount` 160 > line balance 150 | `[{"errorCode":"FIELD_INTEGRITY_EXCEPTION","message":"Enter an amount that’s less than or equal to the balance of the related invoice line."}]` |
| `amount` 5 on a line with balance 0 | same as above |
| `amount` 150 > payment balance 100 | `[{"errorCode":"FIELD_INTEGRITY_EXCEPTION","message":"Enter an amount that’s less than or equal to the balance of the related payment."}]` |

## Writes, retries and errors

- The credit POST, the Payment insert and each apply are sent **once** per
  call (`SfRestClient.post(..., retry=False)`; `sf api request rest` does not
  retry POST either): none has an idempotency key, so a transport-level retry
  after a 5xx the server had committed would credit, pay or apply twice.
  At most one credit and one payment are created per run: the credit and
  the Payment insert follow the write rule below. Each apply is sent once,
  and a retry applies only what is not yet applied to this invoice (read
  back from the application records).
- A refused apply becomes a `SettlementError` with the API's own messages. An apply `INVALID_FIELD` on `appliedToId` is reported as a
  likely wrong application level: the payment is then Processed and unapplied
  (and may be absorbed by the account's next posted invoice). The level cannot
  change once the payment is planned (amount and apply target are fixed
  before the first apply): `cli step --application-level` is refused then;
  start a new run with `settlement.application_level` pinned.
  `--application-level` corrects the level only before the payment is
  planned, and is the remedy when the level cannot be read at all.
- The 4xx / 5xx split holds on both transports. `--transport cli` runs
  `sf api request rest --include`, whose output starts with the HTTP status
  line and headers, then the body with no blank line in between (measured
  with sf 2.159 on 200, 400 and 404); an empty body (204) prints as one blank
  line. `SfApiError.status` is the HTTP status there too. A CLI failure that
  never reached the API (no status line) keeps the CLI exit code and counts
  as an unknown outcome, like a 5xx.
- BillingSettings (the application level) is read through the client's
  transport: Metadata SOAP `readMetadata` on `requests` (SOAP takes the
  session only inside the envelope; a bearer header is refused with
  `INVALID_SESSION_ID`, measured), and `sf project retrieve start --metadata
  Settings:Billing` on `cli`, so nothing from our process carries a token
  there.
- When a step that `cli step` runs fails, `error` and `failure_class` are
  written on the manifest for any failure (`SfApiError` and transport errors
  as well as `LifecycleError`) before it exits. A refusal before any step
  runs (`--config` differences, a target the recorded block cannot reach,
  `--application-level` misuse, an account mismatch) writes nothing.
- **The account.** The memo and the payment belong to the invoice's account:
  `Invoice.BillingAccountId` (an Account id), else the manifest's
  `account_id`. `cli step` resolves the account by the manifest's
  `account_id`; an `--account` name whose accounts do not include that Id
  (names are not unique), or a manifest whose `account_id` differs from the
  invoice's, is refused before any write, so a
  resume can never find-or-create a second payment under another account.
- **Level check before the payment insert.** A wrong level would first show
  at the apply, after the insert, leaving an unapplied Processed payment. So
  before inserting, the recorded level is checked against the invoice's
  `SettlementLevel` (set once something was applied, e.g. the credit) or,
  failing that, the junction of any application row on the invoice; a
  mismatch fails deterministically with nothing inserted (`--application-level`
  while the payment is not yet planned, else a new run). No evidence: the
  insert proceeds as before.
- **Errors are cleared only by a step that runs and succeeds** -- in `cli
  step` or in a batch run's retry -- in the same manifest write that records
  the stage reached, so a kill cannot leave a stale error behind. A `cli
  step` to a stage the manifest already reached runs nothing and changes
  nothing: an earlier `error` / `failure_class` stays (a payment may exist
  that was never fully applied, or a write's outcome may be unknown).
- **Refused before any step runs:** `--to-stage payment_applied` on a
  manifest whose recorded block has no `payment` (the credit stage would
  otherwise write first); `--application-level` with a `--to-stage` other
  than `payment_applied` (the level decides where the payment is applied) or
  on a manifest that already reached it. A value equal to the recorded level
  is ignored (the recorded source is kept).
- **The write rule (credit and payment).** At most one credit memo and one
  payment are created per run. The memo is tagged `<run> credit` (its
  `Description`), the payment `<run>-PAY` (`GatewayRefNumber`). Just before
  the write the harness checkpoints `credit_submitted` (with `credit_baseline`,
  the invoice's `NetCreditsApplied`) or `payment_submitted`. From then on
  neither a scenario retry nor a `cli step` resume writes again: they look
  the record up by its tag.
  - **Any HTTP 4xx** means nothing was created: the flag is cleared. A
    retryable 4xx -- status 420/429, or an `errorCode` such as
    `UNABLE_TO_LOCK_ROW`, `REQUEST_LIMIT_EXCEEDED`, `QUERY_TIMEOUT` -- fails
    the stage as transient (a retry sends the same write again, which is safe).
    Any other 4xx is a refusal: deterministic. Rerunning sends the same write
    again and will normally be refused again; to change the options, start a
    new run.
  - **Anything else** -- a 5xx, a transport failure, a 2xx without `success`
    (or a body that is not JSON) -- keeps the flag: the step waits up to 15 s
    for the record (a convenience, not a safety measure) and otherwise fails
    for good, naming the `cli step` command that keeps looking. A resume
    with the flag set and still no record fails the same way after the
    short wait (the credit is polled for `Posted` only once a memo exists);
    if the record never appears, this run cannot settle: start a new run.
  - A memo that ends in `Error`, `Canceled` or `Voided`, two memos under the
    credit tag, two payments under the payment tag (the stray's id is named
    so it can be canceled), a recorded credit memo that can no longer be
    read (deleted, or no access), or a payment applied to this invoice
    beyond its planned target fail the stage for good: this run cannot
    settle; start a new run.
- **Double-credit check.** After the credit stage the invoice's
  `NetCreditsApplied` gain since `credit_baseline` must equal what the run's
  memo applied; any difference (another credit, a reversal) fails the stage
  rather than warning. A credit the platform applied before the POST is not
  counted. Manifests without `credit_baseline` compare against
  `settlement_baseline.net_credits_applied`.
- **Reversed applications.** Unapplying or voiding keeps the original
  `Applied` row, flags it (`UnappliedStatus` on `CreditMemoLineInvoiceLine` /
  `PaymentLineInvoiceLine`, `HasBeenUnapplied` on `CreditMemoInvApplication` /
  `PaymentLineInvoice` = `Yes`; field names from describe on 264) and adds an
  `Unapplied` row (measured for an unapply: see [Unapply](#unapply) and
  [Header Level](#header-level)). The settlement stages' read-backs of this run's memo
  and payment still read every row: any `Unapplied` row or flag `Yes` fails
  the stage (an application was reversed; this run cannot settle; start a new
  run) instead of computing amounts from it.
- **The settlement block is fixed once recorded.** The settlement block is fixed once it is recorded on the manifest, which happens when the first settlement step starts (the whole block, `payment` included when the run stops at `credit_applied`, so the run can be stepped on to `payment_applied`). `cli step` then uses the recorded block only; a `--config` that differs from it is refused, naming the keys (changed options = a new run). `--config` supplies the block only when the manifest has none (a run that stopped before the settlement stages), evaluated against `--to-stage`, not the file's own `target_stage`. A config
  scenario pinning an account's new name matches the manifest when that name
  resolves to the manifest's `account_id`. The check runs before the
  "already reached" check, so a differing `--config` is never ignored; a
  manifest that reached its target never reruns a stage.
- **Settlement failures are classified from structured fields only.** Every
  settlement error is a `SettlementError` with a pinned class, so
  `failure.py`'s text matching never sees one (run and record ids hold digits:
  `...T150342Z` holds "503"; an amount may read "1503.50"). Every
  `SfApiError` leaving a settlement step is wrapped at the step boundary and
  classed from its HTTP status and the body's `errorCode` fields
  (`lifecycle.settlement_failure_class`): a retryable 4xx (above) and a 5xx
  or `-1` (timeout, exhausted retries) are transient; a refusal, and a CLI
  failure with no HTTP status (expired auth), are deterministic. An
  application level that could not be read is transient when the
  BillingSettings read failed in a way that may clear (5xx, 420/429,
  network, a CLI retrieve timeout or a retrieve error not named as a
  refusal) and this invoice shows no level
  (its `SettlementLevel`, or its application rows); nothing is recorded, so
  a retry reads again. With evidence on this invoice, that level is used
  (source `invoice_evidence`).
  A refused read is deterministic: a 4xx, or a SOAP fault whose
  `faultcode` is `INVALID_SESSION_ID`, `INSUFFICIENT_ACCESS`, `INVALID_TYPE`
  (and similar) -- Metadata SOAP faults arrive as HTTP 500, measured. Only the
  payment stage resolves the level (the credit stage reads its application
  rows back from both junctions by memo id and needs none), so both level
  errors arise there and name `cli step --to-stage payment_applied
  --application-level line|header`. A level taken from this invoice's
  evidence is recorded on the manifest but not cached in the process:
  another manifest reads the settings again.
- **`payment_applied` never advances without a payment.** A config whose
  target is `payment_applied` needs `settlement.payment`, and the stage
  refuses (not retried) a settlement block without one: with `cli step
  --config` when the manifest has no block yet, else by starting a new run.
  A configured credit or payment that rounds to 0 in the invoice currency
  (e.g. JPY 0.4, or a tiny percent) is refused the same way, naming the
  currency and its decimal places; fixed amounts are checked before the
  first write of the run (so a sub-unit payment refuses before the credit
  is sent; this holds on a run that stops at `credit_applied` too, because
  the whole block is recorded), percents where they are computed. The credit is also capped at the invoice's own `Balance` (tax included): per line, the invoice budget left is turned into its pre-tax share by the same rule as the line capacity (`Calculate` in proportion, `CopyFromInvoiceLine` less the line's tax, `Ignore` as is), rounded down, so the memo, tax included, cannot exceed what the invoice owes.
  A credit `percent` is taken of that capped amount (a warning says when the
  cap reduced its base). When the invoice owes something but none of the
  chosen lines can take even the smallest credit (tax included) within it,
  the credit is refused (nothing is sent), naming each such line and the
  least it would need. Only lines with no open balance, or an invoice whose `Balance` is 0,
  skip the stage with a warning (naming which). The payment's open amount is
  capped at the invoice's `Balance` at Line Level too (no tax split), at
  planning and at every apply.
- **The memo must apply its whole total to this invoice.** Every memo the
  harness creates is for this one invoice, so the amount applied to it
  (application rows filtered by this invoice) must equal the memo's
  `TotalAmountWithTax` exactly (both rounded to the currency's decimal places;
  even one minor unit short fails), whatever its `Balance`. Measured: all 7
  harness memos on the verification org applied exactly their total to their
  own invoice.
  The rows are polled until they add up to that total (a multi-line memo's
  rows can arrive one by one) or `poll_timeout` passes. More than the total
  fails for good. Less -- no rows or some rows -- fails naming the applied
  amount, the total and the `cli step` rerun to look again (nothing is sent
  again); only if a rerun still finds it short, start a new run: the rest
  then stayed on the memo (e.g. the platform's tax on a `Calculate` credit
  above what was applied; it would settle the account's next posted
  invoice) or was absorbed by another invoice (measured: the probe
  memo of 70 above has a second row on another invoice).
- A refused payment apply reports the refusal itself (nothing is read after
  it) and says the payment may be partly applied (an earlier line may have
  applied at Line Level): check its applications in the org, then apply the
  rest, or unapply them and cancel the payment, before posting more invoices
  on the account. An apply that answers 2xx without an id may have
  committed: the error names the `cli step` rerun, which re-reads what was
  applied and applies only the rest.
- A failed header read (`fetch_invoice_header`) or `CurrencyType` read raises,
  except the two answers that mean "not there": SOQL `INVALID_FIELD` with
  `No such column 'CurrencyIsoCode'` (single-currency org, read again without
  it; the message echoes the whole SOQL, so the column name alone proves
  nothing) and
  `INVALID_TYPE` on `CurrencyType` (ISO 4217 minor units of the code, not
  cached). A transient error is never recorded as "no currency" or cached.
- The BillingSettings retrieve on `cli` is bounded (`--wait 1` and a 90 s
  process timeout). A failure whose sf JSON error `name` is a measured
  refusal -- `NamedOrgNotFoundError` (unknown alias; sf 2.159, exit 2) or a
  Salesforce refusal code such as `INSUFFICIENT_ACCESS` /
  `INVALID_SESSION_ID`, optionally `sf:`-prefixed -- is a refusal, as a 4xx
  is on `requests`. `RefreshTokenAuthError` is not: sf raises it for any
  failed token refresh, network errors and OAuth 5xx included. On a timeout
  or any other failure the level comes from this invoice's evidence, else
  the stage fails transient (retry later).

## Currency precision

Every amount the harness computes or sends is rounded to
`CurrencyType.DecimalPlaces` of the invoice currency: percent shares, per-line
credit caps and allocations, `Payment.Amount`, each apply `amount`, and the
balances they are compared with. The places are recorded in
`settlement_baseline.decimal_places`. A single-currency org's invoices have
no `CurrencyIsoCode` and the org no `CurrencyType` to read, so its places come
from `Organization.DefaultCurrencyIsoCode` (a field single-currency orgs have;
a multi-currency org answers `INVALID_FIELD`, measured) through ISO 4217 minor
units (source: the ISO 4217 list maintained by SIX): 0 for BIF, CLP, DJF, GNF,
ISK, JPY, KMF, KRW, PYG, RWF, UGX, UYI, VND, VUV, XAF, XOF, XPF; 3 for BHD,
IQD, JOD, KWD, LYD, OMR, TND; 2 otherwise. Config `amount:` values are not
pre-rounded, so a 3-place currency keeps `10.005`. Read on the verification
org: USD, EUR, GBP, CAD, AUD, CHF = 2, **JPY = 0**. Only USD invoices were
settled live; JPY and 3-place currencies (KWD) are covered offline only.

## Read-back queries the harness uses

```sql
-- credit (the run's memo id), on this invoice only; every row is read and any
-- Type 'Unapplied' row or UnappliedStatus / HasBeenUnapplied = 'Yes' fails
SELECT Id, Amount, InvoiceLineId, Type, UnappliedStatus FROM CreditMemoLineInvoiceLine
 WHERE CreditMemoLine.CreditMemoId IN (...)
   AND InvoiceLine.InvoiceId = '<invoiceId>'                            -- Line Level
SELECT Id, Amount, InvoiceId, Type, HasBeenUnapplied FROM CreditMemoInvApplication
 WHERE CreditMemoId IN (...) AND InvoiceId = '<invoiceId>'                 -- Header Level
-- payment, on this invoice only (same reversal rule)
SELECT Id, Amount, InvoiceLineId, Type, UnappliedStatus FROM PaymentLineInvoiceLine
 WHERE PaymentId IN (...) AND InvoiceLine.InvoiceId = '<invoiceId>'     -- Line Level
SELECT Id, Amount, InvoiceId, Type, HasBeenUnapplied FROM PaymentLineInvoice
 WHERE PaymentId IN (...) AND InvoiceId = '<invoiceId>'                    -- Header Level
-- invoice
SELECT Balance, NetCreditsApplied, NetPaymentsApplied, SettlementStatus, SettlementLevel
  FROM Invoice WHERE Id = '<invoiceId>'
```

Both junctions are read whatever the level; rows in the other level's junction
are recorded and raise a warning (they would mean the level read was wrong).

## Live runs (2026-11-25, Line Level)

[Measured: 2026-11-25, 264, scratch org, Line Level] Each ran `cli plan` first, then `cli run --concurrency 1`, count 1. Balances
are from SOQL on the invoice, payment and credit memo by manifest id.

| Run | Kind | Settlement | Invoice (total) | Credit memo (applied) | Payment (amount / applied / mode) | Invoice balance after |
| --- | ---- | ---------- | --------------- | --------------------- | --------------------------------- | --------------------- |
| 1 | `invoice_ingestion` | credit 20% of line 0 (`CopyFromInvoiceLine`, before `auto`), payment exact | 250 | 20 | 230 / 230 / exact (2 line applications) | 0, Settled |
| 2 | `sales_txn_quote` | credit 45 (`CopyFromInvoiceLine`), payment 100 | 495 | 90 (45 + 45 copied tax) | 100 / 100 / partial | 255 (40 + 10 applied by the platform at post) |
| 3 | `sales_txn_quote` | credit 10% (`auto` → `Calculate`), payment exact | 495 | 49.5 | 445.5 / 445.5 / exact | 0, Settled |
| 4 | `invoice_ingestion` | credit 30 on line "Partial Line B" (`auto` → `Ignore`), payment 50% | 300 | 30 | 135 / 135 / partial (2 line applications) | 135 |
| 5 | `sales_txn_order` | payment 120% | 495 | — | 594 / 495 / over (payment keeps 99) | 0, Settled |
| 6 | `invoice_ingestion` | run to `invoice_posted`, then `cli step --to-stage payment_applied --config ...` (credit 30 on "Partial Line B", payment 50%) | 300 | 30 | 135 / 135 / partial | 135 |
| 7 | `sales_txn_quote` | `scenarios/sales_txn_quote/17-settlement.yaml` #1: credit 10% (`auto`), payment exact; `--concurrency 1` | 495 | 39.6 (36 + 3.6 tax) | 356.4 / 356.4 / exact | 0, Settled (99 applied by the platform at post) |
| 8 | `sales_txn_quote` | same file #2: credit 50, payment 300 | 990 | 55 (50 + 5 tax) | 300 / 300 / partial | 635 |

Every application row landed in `CreditMemoLineInvoiceLine` /
`PaymentLineInvoiceLine`; `PaymentLineInvoice` and `CreditMemoInvApplication`
were empty for all eight invoices (re-checked by SOQL on 2026-11-26:
0 `PaymentLineInvoice` and 0 `CreditMemoInvApplication` rows on them). The `cli step` resume without `--config` (no
settlement on the manifest) failed before any write, as designed.

Probe records left on the org (not from a harness run): an ingested Posted
invoice (balance 90 after probes), two memos and a payment;
two probe memos on run 2's invoice
(its balance is 234 after them). Run 5's payment still held 99
unapplied after its run; the next Infinitech post (run 7)
absorbed it, as the baseline of that run shows. The same file run at the
default `--concurrency 4` was refused before any write (and `cli plan`
warned).

## Unapply

Measured live on 2026-11-26 (264 scratch org, Line Level, API 68.0) on a
settled run (invoice 495.00, credit 49.50, payment 445.50, balance 0); `cli
unapply` (todo 490) is built on it.

| Call | Response |
|---|---|
| `POST /services/data/v68.0/commerce/billing/payments/{PaymentId}/paymentlines/{PaymentLineInvoiceLine Id}/actions/unapply`, body `{"comments": ...}` | `{"id": <new row>, "unappliedDate": ...}` |
| `POST /services/data/v68.0/commerce/invoicing/credit-memo-line-invoice-line/{CreditMemoLineInvoiceLine Id}/actions/unapply`, body `{}` | `{"creditMemoLineInvoiceLineId": <new row>, "errors": [], "success": true}` |

- **Synchronous and whole.** The rows and rollups had changed when the call
  returned. Neither body takes an amount: an unapply reverses the whole row.
- **Rows.** The original row stays `Type` Applied with `Amount` and
  `ImpactAmount` unchanged; `UnappliedStatus` goes No -> Yes and
  `UnappliedDateTime` is set (the payment row's `AppliedImpactAmount` goes to
  0). A new row is added: `Type` Unapplied, a positive `Amount` equal to the
  original's, on the same `InvoiceLineId` and `PaymentId` / `CreditMemoLineId`,
  `UnappliedStatus` NA, `RelatedPaymentLineInvcLineId` /
  `RelatedCrMemoLineInvcLineId` naming the original, positive `ImpactAmount`.
  Both Related fields are filterable: a rerun found the existing Unapplied rows
  by them.
- **Balances.** After the payment's unapply: invoice and line `Balance` 445.50,
  `NetPaymentsApplied` 0; payment `Balance` 445.50, `NetApplied` 0. After the
  credit's too: invoice `Balance` 495.00, both nets 0, credit memo `Balance`
  49.50, and `Invoice.SettlementLevel` back to null (it was InvoiceLine).
- **Twice.** A second unapply of the same row is refused with HTTP 400
  `INVALID_FIELD_FOR_INSERT_UPDATE` and writes nothing.
- **The next invoice absorbs it.** The payment and memo then carry open
  balances, and posting the account's next invoice applied both to it (the
  same rule as above): that run's credit and payment steps found no open
  balance and wrote nothing. `cli verify` on that invoice with the reversed
  payment (one run) passed: the payment's pair nets to 0, its
  new Applied row on the next invoice is 445.50, and `NetApplied` 445.50,
  `Balance` 0.
- Header-level unapply: [Header Level](#header-level). Not measured: reapplying with the explicit apply action after an
  unapply (reapplying by the rules is measured: [Rule-based
  application](#rule-based-application)), voiding a credit
  memo.
- **Either order.** Unapplying the credit while the payment stays applied
  (`--only credit`, one run) left invoice and line `Balance`
  49.50 = 495.00 − 445.50 with the payment untouched; the payment's unapply
  after it restored 495.00, as in the first order.

`cli unapply --target-org <sf-alias> --manifest <run> [--only payment|credit]`
reverses the run's own recorded applications, the payment's first, at either
level.
It takes only a finished settlement: no error on the manifest, and
`payment_applied` reached or `credit_applied` with a block that has no payment,
so every application the
run made is recorded and no `cli step` can advance it afterwards. It reads each
row first, from the line and the header junctions, and unapplies only an
Applied row; the junction it is found in decides the call. One already
unapplied is not sent again (the platform would refuse it); its Unapplied row
is looked up instead, and a flagged row with none fails. The new rows go in the
manifest's `unapplied_row_ids`. Exit 0 when every selected application is
unapplied and recorded; 1 when one could not be (a failed read or write on one
row included) or nothing was recorded to unapply; 2 when the manifest cannot be
read, the settlement is not finished, or the org cannot be read before any
unapply. `cli verify` then checks the pair (see `verify.py`).

## Rule-based application

Measured live on 2026-11-26 (264 scratch org, Line Level, API 68.0, org and
API user time zone America/Los_Angeles). BillingSettings carried
`ruleBasedCrAndPymtAppln` = `{"first":"Payments","rules":["EA","OI","HI"]}`
(the value the build deploys; the metadata has no separate enable element).
The account had about 16 open Posted invoices. Probes 1-4 each created one
External Processed payment (as `payment_applied` does) after the invoices
posted; probe 5 used a run's payment and credit memo freed by `cli unapply`.
Each then called:

| Call | Response |
|---|---|
| `POST /services/data/v68.0/revenue/billing/transactions/actions/apply`, body `{"accountId": ...}`, optional `"targetDate": "YYYY-MM-DD"` | `{"appliedRules": [...], "isSuccess": true, "rulesApplicationSummary": {"areAllInvoicesConsidered", "fetchedCreditMemosCount", "fetchedPaymentsCount", "totalCreditMemoApplications", "totalPaymentApplications"}}` |

- **Synchronous.** The rows and balances had changed when the call returned.
  No `errors` key came back on success.
- **Rows.** Ordinary line-level rows: `PaymentLineInvoiceLine` /
  `CreditMemoLineInvoiceLine`, `Type` Applied, `UnappliedStatus` No; the
  invoice's `SettlementLevel` became InvoiceLine. Probe 5 ran through an
  earlier `cli apply-rules` that read rows by payment and memo Id. The current
  one, which reads every row on the account, ran end to end at 07:38Z [Measured: 2026-11-26, 264, scratch org, Line Level]:
  one run through `quote-to-cash`, `unapply`, then `apply-rules`
  listed both new rows (the 445.50 payment and 49.50 credit, both on DOC-35,
  posted that day with 495.00 open before the call, as its verify line shows:
  0.0 = 495.0 - 49.5 - 445.5; not on the run's own DOC-37, also posted that day
  and still open at 495.00 after); its `RULES:` line was Match Balance,
  Prioritize Oldest Invoices with every count 1 and every invoice considered;
  `cli verify` passed on them (3 balances checked, 0 skipped) and it exited 0.
- **Rule names.** `appliedRules` gives Help names, not the settings codes.
  Calls that reported Match Balance alone (probes 1 and 4) put the payment on
  the invoice with that balance. The other name reported was Prioritize Oldest
  Invoices, always second after Match Balance. That EA is Match Balance, OI
  Prioritize Oldest Invoices and HI Prioritize Highest Balance Invoices is
  inferred from the codes and their order (EA, OI, HI in the setting); no
  probe changed the setting. No call reported a third rule.

The probes, in the order they ran (invoice numbers are that org's
`DocumentNumber`s; "candidates" are the open invoices posted that UTC day):

| # | Open on the account before the call | `targetDate` | Went to | `appliedRules` |
|---|---|---|---|---|
| 1 | payment 990.00 | none | DOC-34, the one candidate with Balance 990.00 | Match Balance |
| 2 | payment 100.00 (no invoice at 100.00) | none | DOC-23 (495.00, left 395.00), the earliest-created candidate | Match Balance, Prioritize Oldest Invoices |
| 3 | payment 135.00 (DOC-9 and DOC-11 at 135.00, posted the day before) | none | DOC-25 (495.00, left 360.00); not DOC-23, still open at 395.00 | Match Balance, Prioritize Oldest Invoices |
| 4 | payment 234.00 (DOC-7 at 234.00, posted the day before) | `2026-11-25` | DOC-7 | Match Balance |
| 5 | payment 445.50 and credit memo 49.50, freed by `cli unapply` (no candidate at either balance) | none | both to DOC-28 (495.00): the payment 445.50, the credit the 49.50 it left; not DOC-23 (395.00) or DOC-25 (360.00), and not the run's own DOC-36 (495.00, posted that day, still open after) | Match Balance, Prioritize Oldest Invoices |

- **Without `targetDate` only invoices posted that UTC day were candidates.**
  The calls ran at about 06:10Z (22:10 the previous day in the org's time
  zone); probe 3's payment skipped two invoices posted the previous day that
  matched its balance exactly, and passing that date made such an invoice a
  match (probe 4). `PostedDate` is the
  UTC date (an invoice created at 00:03Z, 16:03 the previous day in the org's
  time zone, carries the UTC day's date). So the
  default is inferred to be "posted on or after today, UTC" from one evening's
  calls; the dev guide only says `targetDate` selects invoices posted on or
  after it.
- **What placed the unmatched payments is not established.** Every candidate
  in probes 2, 3 and 5 was posted the same UTC day, so "oldest" by posted
  date could not separate them. Each unmatched payment went to the candidate
  with the highest balance, the earliest created among equals: probe 2 to
  DOC-23 (all at 495.00), probe 3 to DOC-25 (495.00, over DOC-23 at 395.00),
  probe 5 to DOC-28 (495.00, over DOC-23 and DOC-25). That fits highest-balance placement, or an oldest ordering by a date they
  all share with ties broken by balance; oldest by creation does not fit
  probe 3. The response does not say which
  rule placed each row; probe 5's credit may have been placed by Match Balance
  (49.50 was what the payment left).
- **Nothing to apply.** (2026-11-26, about 07:04Z; raw calls from a probe
  script, not `cli apply-rules`) With no payment or credit
  memo the platform counts as open (the account's only payment with a non-zero
  Balance was Canceled): `isSuccess` true, `appliedRules` [], every count 0. With an open
  50.00 payment and `targetDate` 2026-12-31, so no invoice eligible:
  `{"errors": [{"message": "We couldn&#39;t find eligible invoices to apply
  rules-based credits and payments. "}], "isSuccess": false}` with a 2xx
  status (the client raised no HTTP error), no `errorCode`, no summary,
  nothing applied; the same payment then applied without a
  `targetDate`.
- Not measured: ties among eligible invoices on Match Balance, Credits First,
  Match ID (a payment that names an invoice), a credit memo alone, more than
  2,000 invoices (`areAllInvoicesConsidered` false). Help's
  worked example has the rules run when invoices post; whether the post-time
  absorption [above](#order-matters-the-platform-applies-open-balances-at-post)
  follows them was not measured.

`cli apply-rules --target-org <sf-alias> --account <name or Account Id> [--target-date
YYYY-MM-DD]` (todo 498) reads every application row (line and header) on the
account's payments and credit memos, whatever their balance, sends the call
once (no transport retry), and reads them again: each new row is printed
(`APPLIED:`), with the rules and summary the response gave (`RULES:`). It then
runs the `cli verify` checks on every invoice and payment the new rows touch.
It works on the account, not on a run: the platform considers everything open
there, a run's freed balances or anyone else's, and a row another process
writes on the account meanwhile is listed and checked too. Exit 0 when the
platform reports `isSuccess` true with no errors and either nothing was applied or the checks
passed with at least one balance checked (the pass line gives the checked and
skipped counts; a row naming no readable invoice, and for a payment no
readable payment, is printed as `SKIP:` and counted as skipped); 1 when the platform reports failure or errors (no eligible
invoice included), a check fails, no balance could be checked, or the response
counts more applications of a kind than new rows of that kind were found
(every applied payment or memo writes at least one row of its kind, whether
the count is per source or per row); 2 when the account
cannot be resolved (none or several by that name, or an Id not found), the org
cannot be read, or the call, its response (not the measured shape) or a later
read fails. At Header Level the rows it lists and the checks it runs are
header-level ([Header Level](#header-level)).
A failed call may or may not have applied anything: read the
account's payments and credit memos before calling again.

## Standalone credit memo

Measured live on 2026-11-28 (264 scratch org, Line Level, API 68.0) on a
one-line Posted invoice (495.00, half paid, 247.50 open). Billing Settings had
Apply Credits to Posted Invoices, Convert Negative Invoice Lines and the
converted-memo application on (the build's values). Todo 520.

| Call | Response |
|---|---|
| `POST /services/data/v68.0/commerce/invoicing/credit-memos/actions/generate`, body `{"billingAccountId", "type": "Draft", "description", "currencyIsoCode", "taxStrategy": "Ignore", "charges": [{"chargeAmount", "productId"}]}` | `{"errors": [], "requestIdentifier": ..., "success": true}`: no memo id |
| `POST /services/data/v68.0/commerce/invoicing/credit/collection/actions/post`, body `{"creditMemoIds": [<id>]}` | `{"errors": [], "requestIdentifier": ..., "statusURL": <AsyncOperationTracker>, "success": true}` |
| `POST /services/data/v68.0/commerce/invoicing/credit-memos/{id}/actions/apply`, body `{"applications": [{"appliedToId": <Invoice id>, "amount"}]}` | `{"applyCreditResults": [{"appliedToId": <InvoiceLine id>, "errors": null, "id": <CreditMemoLineInvoiceLine id>, "success": true}]}` |
| `POST /services/data/v68.0/commerce/invoicing/credit-memo-lines/{CreditMemoLine id}/actions/apply`, body `{"applyCreditDetails": [{"invoiceLineId", "appliedAmount"}]}` | `{"appliedCreditResponses": [{"creditMemoLineInvoiceLineId", "errors": null, "invoiceLineId", "success": true}]}` |

- **Generate.** The memo was readable within seconds by its description:
  `Status` Draft, `SourceAction` Standalone, `ReferenceEntityId` null, one
  Charge line on the product, `Balance` = `TotalAmountWithTax` (30.00),
  `NetCreditsApplied` 0.
- **A Draft memo cannot be applied.** The line apply on a Draft memo was HTTP
  400 `INVALID_API_INPUT` "Update the status of the related credit memo to
  Posted."
- **Post.** The memo read `Posted` immediately after the call (`CreditDate`
  set). Posting did not apply it: its `Balance` stayed 30.00 and the account's
  open invoice was unchanged, with Apply Credits to Posted Invoices on.
- **Apply by invoice id at Line Level.** The memo-level apply with the Invoice
  id (the header-level route in the guide) was accepted at Line Level: it
  wrote one `CreditMemoLineInvoiceLine` (`Type` Applied) on the invoice's one
  line and no `CreditMemoInvApplication`. The line-level apply did the same
  for the line named. Both are synchronous: invoice, line and memo balances
  had changed when the call returned.
- **Balances.** Memo `Balance` = `TotalAmountWithTax` − `NetCreditsApplied`
  (30.00 − 10.00 = 20.00, then 0 after the remaining 20.00), memo
  `SettlementLevel` LineLevel; `TotalCreditAmountApplied` stayed 0. The
  invoice and line took the credit as any other (`NetCreditsApplied`, `Balance`
  down by the amount).
- **Beyond the memo's balance.** Applying 5.00 more from a memo at 0 was HTTP
  400 `INVALID_API_INPUT` "Couldn't create Credit Memo Line Invoice Line
  record. Not enough credit balance."
- Not measured: how the memo-level apply spreads over an invoice with several
  lines (Help: descending order), Header Level, `Calculate` or
  `ManualOverride` tax, voiding the memo, and posting an invoice while a
  standalone memo is open (the [rule above](#order-matters-the-platform-applies-open-balances-at-post)
  suggests the invoice absorbs it).

`cli credit-memo --target-org <sf-alias> --invoice <Posted Invoice Id> --amount <n>
[--product <Product2 Id>]` (todo 520) runs those calls once each for the
invoice's account and currency: generate a Draft memo with one charge line
(`--product`, or the product of the invoice's first Charge line; tax
`Ignore`; description `CM-<UTC timestamp> standalone credit`), find it in
Draft, post it, wait for Posted, apply the whole amount to the invoice by its
id, then run the `cli verify` checks on the invoice and the memo. It refuses,
before writing, an invoice that is not Posted or an amount not above 0 and up
to the invoice balance (rounded to the currency). Exit 0 when every step
passed and verify checked at least one balance with none failing; 1 when a
step after the generate failed (the output names the memo, which stays on the
account with its balance) or a check failed or nothing was checked; 2 when
nothing was written, the generate call failed (a lost answer may still have
made the memo: the error names its description), or the verify could not
report.

## Negative invoice lines

Measured live on 2026-11-28 (264 scratch org, Line Level, API 68.0) with
ingested Posted invoices of a 200.00 line and a −50.00 line (no tax), the
shape of `scenarios/invoice_ingestion/18-negative-line.yaml`.

- **It is a setting first.** With Billing Settings
  `enableNegInvoiceLnConversionToCrMemoLn` on (`unpackaged/pre/2_settings` and
  `unpackaged/post_billing/settings` set it true), the line converted when the invoice posted, whether ingested
  Posted or ingested Draft and posted with the post action: a Posted credit
  memo for 50.00 (`SourceAction` NegativeInvoiceLineConversion,
  `ReferenceEntityId` the invoice, `Description` null) was applied to the
  positive line (`enableConvertedCrMemoCrMemoLnAppln` on).
- **The action.** `POST /services/data/v68.0/commerce/invoicing/invoices/{id}/actions/convert-to-credit`,
  body `{"invoiceLines": [<negative line id>], "effectiveDate", "description"}`.
  On a line the setting had already converted: HTTP 400 `INVALID_API_INPUT`
  "Can't convert negative invoice lines as more than one invoice line provided
  is either invalid or not negative." With the setting turned off for the
  probe (and back on after), the invoice posted with the line unconverted
  (line `Balance` −50.00, invoice `Balance` 150.00, no memo); the action then
  answered `{"errors": [], "id": <CreditMemo id>, "success": true}`
  synchronously, and the result matched the automatic conversion, with the
  description and `EffectiveDate` stamped on the memo.
- **Balances after a conversion.** Negative line: `ConvertedNegAmount` and
  `ChargeConvertedNegAmount` 50.00, `Balance` 0 = −50.00 + 50.00. Positive
  line: `NetCreditsApplied` 50.00, `Balance` 150.00. Invoice:
  `TotalAmountWithTax` 150.00, `NetCreditsApplied` 50.00,
  `TotalConvertedNegAmount` 50.00, `Balance` 150.00 = 150.00 − 50.00 + 50.00.
  So the converted amount is added back: `Balance` = total − credits −
  payments + converted, on the invoice and on each line. `cli verify` checks
  this for a negative line converted whole with no tax part.
- The harness does not wrap the action: on this repo's builds posting has
  already converted every negative line. Not measured: taxed negative lines, a
  partial conversion, a converted memo larger than the invoice's balance.

## Header Level

Measured live on 2026-11-28 (todo 524): a fresh Release 264 scratch org, API
68.0, switched to Header Level before any billing data existed by deploying
`BillingSettings` with `enableTransactionsApplicationToInvoices` = `true`. The
payment-apply refusal below confirms the org then ran at Header Level. After
the switch `TaxEngine.ShouldCaptureTaxesAtHeader` became describable; it was
absent at Line Level. Runs: `cli quote-to-cash`, both `17-settlement.yaml`
configs, header-level unapply (first by the raw calls below, then by `cli
unapply`, whose rerun found the rows already unapplied and sent nothing), and
`cli apply-rules` three times. `cli verify` passed on every run's invoices, payments
and credit memos.

- **Rows.** Every credit and payment application was a `CreditMemoInvApplication`
  / `PaymentLineInvoice` row (`Type` Applied, `HasBeenUnapplied` No); no
  line-level row was written. `Invoice.SettlementLevel` read `Invoice`.
- **Credit.** The credit action, sent as at Line Level (`invoiceLines` copied
  from the invoice lines), succeeded and applied the memo to the invoice. The
  memo line still names its invoice line (`ReferenceEntityItemId`).
- **Payment.** Applied with the Invoice id as `appliedToId`. An InvoiceLine id
  was refused: HTTP 400 `INVALID_FIELD`, "Specify an InvoiceId as the
  appliedToId because the Credit Application Level is Invoice." A payment's
  `lines:` is ignored with a warning.
- **Balances.** `Invoice.Balance = TotalAmountWithTax - NetCreditsApplied -
  NetPaymentsApplied`, each rollup the net of the invoice's header rows,
  `Payment.Balance = Amount - NetApplied` and `CreditMemo.Balance =
  TotalAmountWithTax - NetCreditsApplied`, as at Line Level. Unlike Line
  Level, the invoice lines kept `Balance` = `LineAmount` with both rollups 0,
  and the credit memo lines kept `Balance` = `LineAmount` with
  `NetCreditsApplied` 0 while the memo read `Balance` 0. Cases: 495.00 less a
  49.50 credit and a 445.50 payment = 0; 990.00 less 55.00 and 300.00 =
  635.00; an ingested 300.00 less 30.00 and 135.00 = 135.00; a 120.00 payment
  on 100.00 applied 100.00 and kept 20.00.
- **Unapply.**

  | Call | Response |
  |---|---|
  | `POST /services/data/v68.0/commerce/billing/payments/{PaymentId}/paymentlines/{PaymentLineInvoice Id}/actions/unapply`, body `{"comments": ...}` (the Line Level endpoint) | `{"id": <new row>, "unappliedDate": ...}` |
  | `POST /services/data/v68.0/commerce/invoicing/credit-memo-inv-applications/{CreditMemoInvApplication Id}/actions/unapply`, body `{}` or `{"description": ...}` | `{"errors": [], "id": <new row>, "success": true}` |

  `cli unapply` sends these calls for a Header Level run. Synchronous and
  whole, as at Line Level. The original row keeps `Type`
  Applied and its `Amount`; `HasBeenUnapplied` goes No -> Yes and
  `UnappliedDate` is set (the payment row's `EffectiveImpactAmount` goes to
  0). A new row is added: `Type` Unapplied, the same positive `Amount`, on the
  same `InvoiceId` and `PaymentId` / `CreditMemoId`, `HasBeenUnapplied` NA,
  `AssociatedPaymentLineId` / `AssociatedLineId` naming the original, positive
  `ImpactAmount`. The rollups and balances went back, and `SettlementLevel`
  to null once both were unapplied. A second unapply was refused with HTTP
  400: the payment's `INVALID_FIELD_FOR_INSERT_UPDATE` ("Already unapplied
  the Payment Line"), the credit's `INVALID_API_INPUT` ("The Credit Memo
  Invoice Application was already unapplied.").
- **Rules.** `cli apply-rules` wrote header rows only and reported Match
  Balance, Prioritize Oldest Invoices both times. Freed payments of 135.00 and
  20.00 and a 30.00 memo, with no open invoice at any of those amounts, all
  went to the oldest open invoice. A freed 445.50 payment and 49.50 memo both
  went to the one open invoice at 495.00, their sum.

## Invoice write-off

Measured live on 2026-11-28 (264 scratch org, Line Level, API 68.0) on ingested
Posted invoices: unpaid with two untaxed lines; unpaid with an 8% taxed line and
an untaxed line; one line credited by a standalone memo and one open; a taxed
one-line invoice part paid and part credited; and one with a converted negative
line. Todo 521. The repo's `RLM_WriteOffInvoices` screen flow
(`unpackaged/post_collections`) calls the same platform action as the
`writeOffInvoices` invocable action, with reason code "Bad Debt".

| Call | Response |
|---|---|
| `POST /services/data/v68.0/commerce/invoicing/invoices/actions/write-off`, body `{"invoices": [{"invoiceId", "reasonCode", "reason"}]}` | HTTP 201 `{"result": [{"errors": null, "invoiceId", "requestIdentifier": <uuid>, "success": true}]}`, one entry per invoice |

- **Reason code first.** `reasonCode` must be a value of the Credit Memo Reason
  Code picklist, which is empty on a fresh build. With it empty the entry
  answered `success` false, `errors.errorCode` INVALID_API_INPUT "The invoice
  couldn't be written off because an invalid reasonCode is specified." The
  values are the `StandardValueSet` `CreditMemoReasonCode`: deploying it with a
  "Bad Debt" value through the Metadata API made the call succeed. A build
  with `collections` on now ships that value set with "Bad Debt"
  (`unpackaged/post_collections`, todo 527); an org built earlier, or without
  collections, still needs the value added. The dev-guide example's `description` field is refused (HTTP 400
  JSON_PARSER_ERROR "Unrecognized field"); the field is `reason`.
- **Async.** The answer carries no record id. `WriteOffStatus` read
  InProgress and the memo Pending within about a second, the memo Posted next,
  then the invoice Completed with the memo applied (about 4 seconds in all).
- **What it creates.** One credit memo per invoice: `Status` Posted,
  `SourceAction` WriteOffPostedInvoice, `ReferenceEntityId` the invoice,
  `ReasonCode` the code, `Description` the `reason` sent. One Charge memo line
  per invoice line with an open balance (`ReferenceEntityItemId` the invoice
  line), for that line's balance; a settled line gets none. Each memo line is
  applied to its invoice line (`CreditMemoLineInvoiceLine`, `Type` Applied); no
  `CreditMemoInvApplication` was written.
- **The amount is the open balance, tax included.** On the part-paid invoice
  (495.00, 180.00 open) the memo was 180.00, not the total. On the taxed
  invoice (470.00 with 20.00 tax) the memo line for the taxed line was 270.00
  with `TaxAmount` 0, and the invoice's `WriteOffTotalTaxAmount` read 0: the tax
  is written off inside the charge amount.
- **Balances after.** Invoice: `WriteOffStatus` Completed,
  `WriteOffTotalChargeAmount` = the memo total, `WriteOffTotalTaxAmount` 0,
  `NetCreditsApplied` up by the memo total, `Balance` 0, `SettlementStatus`
  Settled. Each written-off line: `NetCreditsApplied` up by its memo line,
  `Balance` 0. Memo: `NetCreditsApplied` = `TotalAmountWithTax`, `Balance` 0. So
  the balance formulas are unchanged: the write-off is a credit.
- **Refused, with nothing written.** A Draft invoice, an invoice with balance 0
  (fully credited), and an invoice already written off each answered `success`
  false, INVALID_API_INPUT "Specify the ID of an invoice with a positive
  balance, posted status, and a settlement status that's either partially or
  not settled." The input has no amount: a partial write-off is not offered.
- **After a write-off.** Unapplying a credit memo row on the written-off
  invoice (the write-off memo's or another memo's) was refused: HTTP 400
  INVALID_OPERATION "You can't unapply the Credit Memo Line Invoice Line record
  because it was created to write off an invoice". Unapplying a payment row was
  **accepted**: the invoice reopened (`Balance` 247.50, `SettlementStatus`
  Partially Settled) with `WriteOffStatus` still Completed, Help's "can't apply
  or unapply any further ... payments" notwithstanding. A second write-off then
  succeeded with a second memo (247.50), and `WriteOffTotalChargeAmount` read
  247.50: the last write-off, not the sum (180.00 + 247.50).
- Not measured: Header Level, a write-off that ends Failed, journals and
  accounting, and voiding a write-off memo.

`cli write-off --target-org <sf-alias> --invoice <Posted Invoice Id> [--reason-code
"Bad Debt"] [--reason <text>]` (todo 521) sends the action once for one
invoice, with the reason `WO-<UTC timestamp> <reason>`, finds the memo by that
description on the invoice's account, waits until it is Posted with `Balance`
0 and the invoice's `WriteOffStatus` is Completed, then runs the `cli verify`
checks on the invoice and the memo. It refuses, before writing, an invoice that
is not Posted or has no balance above 0. Exit 0 when the write-off completed
and the `invoice_write_off` check passed with nothing failing; 1 when it did
not complete in time or failed, a check failed, or the write-off check did not
run; 2 when nothing was written (bad input, refused before the call or by the
platform), the call had no answer (the error names the description to look
for), or the verify could not report. `cli verify` checks a written-off invoice
(`invoice_write_off`): `WriteOffStatus` Completed, and
`WriteOffTotalChargeAmount`, the write-off memo's total and its rows on the
invoice equal. An invoice with two write-off memos, a non-zero
`WriteOffTotalTaxAmount` or a `WriteOffStatus` other than Completed is
skipped, and so is the write-off check at Header Level (not measured; the
balance checks still cover the memo as a credit).

## Refunds without a gateway

Measured live on 2026-11-28 (264 scratch org, Line Level, API 68.0, no
`PaymentGateway` record) on External payments from `cli quote-to-cash` (one
over-paid, its rest open after applying to the invoice) and a standalone one,
and on standalone credit memos. Todo 522. Gateway refunds are out of scope
(pack 255).

**The gateway routes refuse.** The repo's `RLM_RefundController`
(`unpackaged/post_payments_ext`, the Refund button) calls
`ConnectApi.Payments.refund` for the payment's whole balance; on an External
payment it answered `success` false, "Payment gateway error: The payment's
PaymentGatewayId must have a value.", and `POST
/commerce/payments/payments/{paymentId}/refunds` answered HTTP 400
FIELD_INTEGRITY_EXCEPTION with the same message. The unreferenced route, `POST
/revenue/billing/refunds/unreferenced-refunds/actions/process` (body
`appliedToId` the credit memo, `refundAmount`, `currencyIsoCode`,
`refundReason`, `paymentMethodId`), answered `success` false "No Saved Payment
Method could be resolved from the request, the Credit Memo, or its Billing
Account." without a `paymentMethodId`, and "the saved payment method wasn't
found" with an External `AlternativePaymentMethod`'s id: it needs a
`SavedPaymentMethod`, whose `PaymentGatewayId` and `MerchantAccountId` are
required. Its documented `refundNotes` field is refused (HTTP 400
JSON_PARSER_ERROR "Unrecognized field"). Nothing was written by any of these.

**Without a gateway: an External refund, then an application row.**

| Call | Response |
|---|---|
| `POST /services/data/v68.0/sobjects/Refund`, `Type` Referenced or NonReferenced, `ProcessingMode` External, `Status` Processed, `AccountId`, `Amount` (+ `PaymentId` for Referenced) | `{"id", "success": true}`; `Balance` = `Amount`, `NetApplied` 0 |
| `POST /services/data/v68.0/commerce/billing/refunds/{refundId}/actions/apply`, body `{"appliedToId": <payment>, "amount", "comments"}` | HTTP 201 `{"appliedDate", "id": <RefundLinePayment>}`, synchronous |
| `POST /services/data/v68.0/sobjects/CreditMemoLineRefund`, `CreditMemoLineId`, `RefundId`, `Amount`, `Type` Applied, `UnappliedStatus` No | `{"id", "success": true}`, rollups updated on read |

- **Referenced (a payment).** A Referenced refund needs `PaymentId` ("The
  payment must be present in the refund"). The apply writes one
  `RefundLinePayment` (`Type` Applied, `HasBeenUnapplied` No, `ImpactAmount`
  minus the amount). Payment: `NetRefundApplied` and `TotalRefundApplied` up by
  the amount, `NetApplied` unchanged, so **`Balance = Amount - NetApplied -
  NetRefundApplied`**. Refund: `TotalApplied` and `NetApplied` up, **`Balance =
  Amount - NetApplied`**. A payment applied to an invoice and a payment with no
  applications were both refunded; a refund can be applied in parts.
- **Unreferenced (a credit memo, Line Level).** A NonReferenced refund needs no
  payment. The `CreditMemoLineRefund` row moved the memo's `NetRefundsApplied`
  (the memo line has `Balance` but no refund rollup), so **`Balance =
  TotalAmountWithTax - NetCreditsApplied - NetRefundsApplied`**. The refund
  apply action does not take a credit memo (`appliedToId` a memo answered
  "Payment ID: id value of incorrect type"). A memo part applied to an invoice
  was refunded for the rest; the invoice was unchanged. A NonReferenced refund
  can also be applied to a payment with the apply action.
- **Refused.** More than the payment's balance ("Amount can't be greater than
  payment balance"), more than the refund's balance ("Refund Line Payment amount
  cannot be greater than Refund Balance"; a payment over-ask is reported
  first), a Draft refund ("The refund's status must be processed"); on a memo
  line: more than the line's balance, more than the refund's balance, a Draft
  refund (INVALID_STATUS), a Draft credit memo ("Set the credit memo's status to
  Posted"), and a Referenced refund ("You can apply a referenced refund only
  through a refund line payment"). At Line Level a header `CreditMemoRefund`
  row is refused ("requires header-level settlement").
- **Accepted, so the harness guards it.** A Refund with `Amount` 0 and an apply
  of 0 were both accepted; a Referenced refund applied to a payment other than
  its `PaymentId` was accepted too. `cli refund` refuses an amount not above 0
  and applies only to the refund's own payment.
- **Unapply.** As the 264 release note describes, inserting a
  `RefundLinePayment` with `Type` Unapplied, `HasBeenUnapplied` NA and
  `AssociatedRefundLinePaymentId` the Applied row (same amount, refund, payment,
  account, currency and applied date) flagged the original Yes and took the
  amount back: payment `TotalRefundUnapplied` up, `NetRefundApplied` =
  `TotalRefundApplied - TotalRefundUnapplied`, refund `TotalUnapplied` up and
  `NetApplied` down. The harness does not wrap it.
- **Cancel.** A refund with nothing applied could be set to `Status` Canceled;
  one partly applied was refused ("Refund cannot be Canceled when Amount is not
  equal to Balance").
- Not measured: Header Level (`CreditMemoRefund`), unapplying a
  `CreditMemoLineRefund`, a taxed memo line, journals and accounting.

`cli refund --target-org <sf-alias> (--payment <Processed Payment Id> | --credit-memo
<Posted CreditMemo Id>) [--amount N]` (todo 522) refunds the open balance (or
`--amount` of it): it inserts a Processed, External refund tagged `RF-<UTC
timestamp>` in `GatewayRefNumber`, Referenced to the payment or NonReferenced for
the memo, then applies it (the apply action on the payment; one
`CreditMemoLineRefund` per memo line with a balance, in Id order), then runs
the `cli verify` checks on the payment or memo. A memo refund runs at Line Level
only and reads the level first. Exit 0 when it was applied and the payment or
memo balance check and the new refund's `refund_balance` check passed with
nothing failing; 1 when the apply failed (the refund is named and keeps its
balance) or a check failed or did not run; 2 when nothing was written, the
create had no answer (the error names the tag to look for), or the verify could
not report. `cli verify` reads the refund rows on its payments and memos and
the refunds they name: `payment_balance` and `credit_memo_balance` subtract the
refunds and match the rollups to the rows, and `refund_balance` checks each
refund. A header-level refund row, a refund not Processed, or a refund row
flagged unapplied without its measured Unapplied pair skips.

## Invoice scheduler runs

[Measured: 2026-11-28, 264, scratch org, Line Level] API 68.0, user time zone
America/Los_Angeles. Todo 523. An invoice scheduler can be run on demand and
scoped to one account; it can't be deleted afterwards (todo 379), so the harness
creates one only when the account has something to invoice.

| Call | Response |
|---|---|
| `POST /services/data/v68.0/commerce/invoicing/invoice-schedulers`, body `{schedulerName, status: "Active", invoiceStatus: "Draft"\|"Posted", frequencyCadence: "Once", frequencyCadenceOptions: {shouldStartRunImmediately: true}, targetDate, invoiceDate, filterCriteria: [{objectName: "BillingSchedule", fieldName: "BillingAccount", operation: "Equals", value: <Account Id>, criteriaSequence: 1}]}` | `{"billingBatchScheduler": {"id"}}`, nothing else |

- **On demand.** With no `startDate` or `preferredTime`, the scheduler got today's
  start date, the user's time zone and a start time on the next minute. An
  `InvoiceBatchRun` (`JobType` Invoice) appeared when it started and was
  Completed within seconds; the scheduler then read `Inactive`. The run's
  `InvoiceBatchRunCriteria` read `CriteriaMatchType` MatchAll, `CriteriaExpression`
  `1`, and the target and invoice dates sent.
- **Scoped.** With the account filter, the run picked only that account's
  schedules: another account's four schedules, due earlier, were untouched.
- **What a run picks.** Ready-for-invoicing schedules whose next billing date is on
  or before the target date, except those with a period amount of 0 (three such
  schedules were not picked) and one whose period a Draft invoice already held (a
  second run while that Draft existed picked nothing). A future target date picked
  the next period.
- **Draft run.** One Draft invoice per schedule picked (one charge line for the
  period, tax calculated); the schedule's `NextBillingDate` and `BilledAmount`
  did not move until the Draft was posted. Posting it moved both and made an
  automatic payment schedule ([Payment schedules](#payment-schedules)).
- **Posted run.** The invoice came out Posted, the schedule moved on at once, and
  the automatic payment schedule was there.
- **Run counters.** `TotalFilteredBillingSchedules`, `TotalInvoicesGenerated`,
  `TotalDraftInvoices` and `TotalPostedInvoices` matched the invoices that name the
  run (`Invoice.InvoiceBatchRunId`). `TotalInvoicedAmount` and
  `TotalDraftInvoiceAmount` read 0 for a run that made a 1,100 invoice, so the
  harness does not use them.
- **Refused** (HTTP 400, nothing created): a Once run without `targetDate`
  (INVALID_INPUT "Specify the required field(s): targetDate").

`cli invoice-run --target-org <sf-alias> --account <name or Id> [--target-date YYYY-MM-DD]
[--post] [--timeout 300]` lists the account's candidate schedules (ready, due by
the target date, period amount above 0, no line on a Draft invoice, read with a
`NOT IN (SELECT BillingScheduleId FROM InvoiceLine WHERE Invoice.Status = 'Draft')`
semi-join, which the org accepted) and writes nothing when there are none.
Otherwise it creates the scheduler above, named `TDH IR-<UTC timestamp>`, waits for
its run, lists the invoices it made and checks the run: Completed, no failed
schedules or invoices, counts equal to the invoices, every invoice the account's
and in the asked status. Posted invoices then get the `cli verify` checks. Exit 0
when all passed (a run that invoiced nothing included); 1 when the run was not
done in time or a check failed; 2 when nothing was written, the create had no
answer (the error names the scheduler to look for) or the verify could not
report. The default target date is the machine's local date.

## Payment schedules

[Measured: 2026-11-28, 264, scratch org, Line Level] API 68.0, Billing Settings'
automatic payment schedule creation on, the Default Payment Schedule Treatment's
Grouping Source Account with no due date window, no `PaymentGateway`,
`MerchantAccount` or `SavedPaymentMethod` record. Todo 523.

**Automatic at post.** Each invoice posted (through the post action or by a
Posted scheduler run) got a Draft `PaymentSchedule` for its total and one Draft
`PaymentScheduleItem` whose `TargetPaymentProcessingDate` is the invoice's due
date; the invoice names it in `PaymentScheduleId`. The schedule's
`ReferenceEntityId` was null and it had no payment method. An invoice posted
alone got its own schedule, although the account already had a Draft schedule
with the same due date.

**By hand** (sObject inserts and updates, synchronous):

- A `PaymentSchedule` with `ReferenceEntityId` the invoice, `TotalRequestedAmount`,
  `Status` Draft and `DefaultPaymentAccountId` was refused while the invoice had a
  Draft or Open schedule (INVALID_FIELD_FOR_INSERT_UPDATE "We can't create this
  Payment Schedule because its invoice is associated with another Payment Schedule
  that's in Draft or Open status."), and for more than the invoice balance
  (INVALID_INPUT "The invoice balance must be greater than the Payment Schedule's
  total requested amount."). A request equal to the balance was accepted.
- To free the invoice, cancel the automatic schedule's items first: canceling the
  schedule with an item not Canceled was refused (HTTP 403 INVALID_OPERATION
  "Can't cancel a Payment Schedule until all of its Payment Schedule Items have
  been canceled."). The invoice's `PaymentScheduleId` stayed on the Canceled
  schedule after a new one was created for it.
- A `PaymentScheduleItem` (`PaymentScheduleId`, `RequestedAmount`,
  `TargetPaymentProcessingDate`, `Status` Draft) took the account from the schedule.
  Items above the schedule's total were refused (INVALID_OPERATION "Total Payment
  Schedule Item Amount can't exceed the Payment Schedule's total requested
  amount.").

**Rollups**, checked on every schedule in the org: `TotalPaymentScheduleItemAmount`
is the items' `RequestedAmount` with Canceled items out (null with no items);
`TotalCanceledAmount` the Canceled items' (null when none);
`AvailableRequestedAmount = TotalRequestedAmount - TotalPaymentScheduleItemAmount`;
`RemainingAmountToBeProcessed = TotalPaymentScheduleItemAmount -
TotalProcessedAmount`. A schedule's amounts did not follow its invoice: a schedule
stayed Draft for its full amount after a harness payment settled the invoice.

**A payment run needs a payment gateway.** Payment batch runs process items in
Ready for Processing on Open schedules. An item could not reach that status here:

- on a Draft schedule: INVALID_STATUS "Payment Schedule Item's status can't be
  Ready for Processing when Payment Schedule's status is Draft" (the schedule could
  be set Open with a Draft item);
- with no payment method: REQUIRED_FIELD_MISSING "Required fields are missing:
  [PaymentMethodId]";
- with an External `CardPaymentMethod` (no card details): INVALID_FIELD_FOR_INSERT_UPDATE
  "Card payment methods aren't supported. Specify a saved payment method.";
- a `SavedPaymentMethod` requires `PaymentGatewayId` and `MerchantAccountId`
  (describe: not nillable).

**The payment scheduler itself** works without a gateway. `POST
/services/data/v68.0/commerce/payments/payment-schedulers/` with `schedulerName`,
`status` Active, `frequencyCadence` Once, `startDate` and `preferredTime` answered
`{"billingBatchScheduler": {"id"}}` (`JobType` Payment). `preferredTime` must be
`HH:mm` ("Enter the time in HH:mm format." for `HH:mm:ss.SSS`), and `startDate` and
`preferredTime` are required ("Provide the following fields: [startDate,
preferredTime]."). It ran at the preferred time in the user's time zone, not at
once, although `frequencyCadenceOptions.shouldStartRunImmediately` was accepted and
stored. The `PaymentBatchRun` was Completed with `TotalFilteredScheduleItems` 0 and
the other counters null; the scheduler then read `Inactive`.

The harness does not drive a payment run: nothing can be processed without a
gateway. That, and what a run writes (payments, `PaymentLineInvoice` or
`PaymentLineInvoiceLine` rows, item and schedule statuses), waits for pack 255.

`cli payment-schedule --target-org <sf-alias> --invoice <Posted Invoice Id> [--amount N]
[--date YYYY-MM-DD]` reports and checks the invoice's Draft or Open schedule when it
has one (the automatic one, or one whose `ReferenceEntityId` is the invoice) and
writes nothing. Otherwise it inserts a Draft schedule for `--amount` (default: the
open balance) and one Draft item on `--date` (default: the due date), both
commented with a `PS-<UTC timestamp>` tag, then checks it. Exit 0 when the
`payment_schedule` check passed; 1 when the item create failed (the schedule is
named) or the check failed or skipped; 2 when nothing was written or the create
had no answer (look for the printed tag first), or the verify could not report.
`cli verify --payment-schedule-ids` runs the same check: the rollups above against
the items, for a schedule in Draft, Open or Canceled whose items are Draft or
Canceled and name no payment; anything else skips.

## Cleanup

Payments, credit memos and their application records were not deleted, and no
delete, void or cancel path was probed. That includes the standalone,
conversion and write-off memos above. A refund with nothing applied can be
Canceled ([Refunds without a gateway](#refunds-without-a-gateway)). A Payment's `Status` picklist includes
`Canceled`; voiding credit memos is documented but not exercised here.
Unapplying is measured ([Unapply](#unapply)). Treat settlement records like Posted
invoices: leftovers. Tracked in [`followups.md`](followups.md#billing-settlement).
