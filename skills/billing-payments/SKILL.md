---
name: billing-payments
description: >-
  Payments, credits, write-offs, period close and the ledger on billed invoices in Revenue
  Cloud: apply cash or credit to an invoice, unapply it, payment runs, saved payment
  methods, retries, lockbox matching, refunds, credit memos, debit memos and turning one
  into an invoice, legal entities, accounting periods, general ledger accounts and rules,
  and transaction journals. Use when taking or applying a payment, crediting an invoice
  or writing off what a payment left, asking why a payment run charged or skipped an item, closing or reopening an
  accounting period, or finding a missing or doubled journal. Invoice runs, previews, voids
  and tax: billing-operations. Dunning and overdue accounts: collections. Billing
  frequency, policies, treatments and payment terms: billing-setup. Schema:
  revenue-cloud-data-model.
metadata:
  area: transactions
  title: "Billing Payments"
  router: "**Settle and account for invoices**: payments and payment runs, application rules, refunds, credit and debit memos, write-offs, legal entities, period close, ledger rules and journals"
  version: "1.1.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Billing Payments — Payments, Credits, Write-offs, Period Close and the Ledger

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root (`<skill_dir>/../..` in commands), else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill once an invoice exists and you must take the money, correct the amount or close the
books. Creating the invoice, and its tax, is [billing-operations](../billing-operations/SKILL.md).
Every product claim comes from the 264 Help snapshot or the dev guide and is tagged `[Help: <article_id>]`
(id without `.htm.md`), `[Dev guide: <page>]`, `[Repo: <path>]` or `[inferred]`. A passage was measured live
where it carries `[Measured: <date>, <release>, <org shape>]`, or says the harness measured it; the rest is a read of
those sources. An unsettled point carries `[Open: <the check that would settle it>]`. A measured fact is an observation on the
build(s) its tags name: re-measure it on the release patch in hand before relying on it or repeating it.
Object and field names are in `revenue-cloud-data-model` → `references/domains/billing.md`.

## Quick Rules

1. **Cash and credits settle by an application level and a rule order.** Header or line
   level, payments first or credits first, and the match rules are Billing Settings, and
   they change what a balance means [Help: ind.billing_setup_payments_configure] [Help: ind.billing_setup_credit_memos_payments_application_rules]
   ([payments-and-credits.md](references/payments-and-credits.md)). Line Level is the default.
2. **At Line Level, apply to invoice lines, not to the invoice.** The payment apply call refused an invoice id as `appliedToId`
   [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0].
3. **A payment run takes only items that are Ready for Processing on Open schedules**
   [Help: ind.billing_payment_batch_run_overview]. Route items to different runs with
   `PaymentRunMatchingValue`, stamped when the item is created; its picklist ships
   empty, so add the values first [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build] ([Payment runs](references/payments-and-credits.md#payment-runs)).
4. **Apply the payment first, then write off the rest** under its own reason code. A payment applied after the write-off was
   refused [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]. The platform ships the Reason Code picklist
   empty [Measured: 2026-11-27, 264, fresh scratch build, API 68.0], so add the value first (a build with `collections` on adds "Bad Debt"
   [Repo: unpackaged/post_collections/standardValueSets/CreditMemoReasonCode.standardValueSet-meta.xml]) ([steps](references/payments-and-credits.md#short-payment-or-sold-debt-apply-then-write-off-the-rest)).
5. **Legal entity is the accounting key.** It is required for financial accounting, it
   selects tax treatments when a tax policy says Legal Entity, and every journal and
   accounting period hangs on it [Help: ind.billing_legal_entity_default]
   ([accounting.md](references/accounting.md)).
6. **A close checks the order of periods, not whether the work in them is finished.** It did not refuse a draft invoice dated
   in the period [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Count the open work first
   ([What a close checks](references/accounting.md#what-a-close-checks)).
7. **Matching ledger rules of equal priority all post.** They add up, so each invoice line can get several pairs of journals
   [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. Give them different priorities, or criteria that exclude each other
   ([rules and journals](references/accounting.md#chart-of-accounts-rules-and-journals)).
8. **Read back each stage before the next**: payments, then credits, then journals; see [Org read-back](#org-read-back).

## DO NOT

- **DO NOT** write off, void or delete as a shortcut for a wrong amount. Each has its own
  effect on credits, tax and journals ([payments-and-credits.md](references/payments-and-credits.md)).
- **DO NOT** leave a collection plan's promise items open once the customer has paid another way: a run sent the gateway
  such an item's full amount, also when every invoice on the plan was settled (a test adapter that declined every charge; no money moved)
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Cancel the open items
  ([Payment runs](references/payments-and-credits.md#payment-runs)).
- **DO NOT** take a successful HTTP status from the rule-based apply call as proof. With nothing eligible it answered 2xx with `isSuccess` false
  [Measured: 2026-11-26, 264, scratch, API 68.0].
- **DO NOT** use one unfiltered ledger rule for application rows (`PaymentLineInvoiceLine`, `CreditMemoLineInvoiceLine`): an unapply then posted in
  the same direction as the apply. Use one rule with `Type` Equals Applied and one with Unapplied, the second with the accounts swapped
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]
  ([rules and journals](references/accounting.md#chart-of-accounts-rules-and-journals)).
- **DO NOT** credit an invoice you mean to void: a credit counts as a settlement, and the void is refused ("Can't void invoices that have settlements.")
  [Measured: 2026-12-24, 264, scratch].
- **DO NOT** leave the sample data's filtered ledger rules as the plan loads them (Inactive): run `activate_ledger_rule_filters` after every load
  of the billing plan ([The filtered rules](references/accounting.md#the-filtered-rules)).
- **DO NOT** state a number, amount, count or elapsed time for any stage as fact unless a
  `[Measured: ...]` tag covers it, and then quote its date and release. Otherwise say "not
  measured".
- **DO NOT** promise revenue recognition. The 264 Help area for Billing documents accounting
  periods, ledger accounts and transaction journals, and no revenue recognition schedules
  [inferred] Help is silent on it; see [accounting.md](references/accounting.md#revenue-recognition).

## Entry Conditions

| Situation | Read |
|---|---|
| Payments, retries, refunds, credit and debit memos, unapply, rule-based application, write-off effects | [payments-and-credits.md](references/payments-and-credits.md) |
| Legal entities, accounting periods, ledger accounts, journals | [accounting.md](references/accounting.md) |
| Check that balances agree with their applications; an invoice's balance on a past date | `billing-operations` → [verification.md](../billing-operations/references/verification.md) |
| Schedules, invoice runs, previews, voiding and rebilling an invoice, tax engines and treatments | [billing-operations](../billing-operations/SKILL.md) |
| Collection plans, promises to pay, dunning, late fees, disputes, the write-off call, quick action and console, collections permissions and dashboards | `collections` (Billing collections; Collections and Recovery is a different product) |
| Billing frequency, policies, treatments, milestones, payment terms | `billing-setup` |
| Credit values after an amendment, cancellation or backdated change | `asset-lifecycle-changes`; `rlm-business-apis` → `backdated-asset-lifecycle.md` |
| Payments and credits on demo invoices in bulk | `txn-data-harness` (settlement stages) |
| A billing build step fails | `troubleshooting` |

## Sub-files

- [payments-and-credits.md](references/payments-and-credits.md): read when configuring payment
  collection, retries and application rules, issuing refunds, creating credit or debit
  memos, writing off (also the rest of a short payment), applying a payment or credit through the API at Line Level, unapplying
  one, running rule-based application, checking the automatic payment schedule after posting, routing or explaining a payment run, setting a default
  saved payment method, turning a debit memo into an invoice, reconciling lockbox files, finding unapplied payments, or auditing a payment's account.
- [accounting.md](references/accounting.md): read when setting up legal entities, accounting periods,
  ledger accounts and journal rules, closing a period or blocking a close, adding a segment to journals, finding missing journals, rolling legal
  entities up to a parent, or showing amounts in the entity's currency.
- [org-read-backs.md](references/org-read-backs.md): read after a write, before you compare: the full query, wait and
  comparison for each write listed under [Org read-back](#org-read-back).
- [open-questions.md](references/open-questions.md): read before promising a behavior raised in field work that has no measurement
  here (tax-only credits, payment links by method set, chargebacks, GL rules on orders).

## What the repo ships for these stages

A snapshot; the files are the source [Repo]:

- Accounting: `datasets/sfdmu/qb/en-US/qb-billing/README.md` (ledger accounts, assignment
  rules, accounting periods) and `qb-tax/README.md` (legal entities).
- Payments metadata: the `prepare_payments` flow (webhook site, payment settings, refund UI).
  The Apply Payment flow and quick action ship in `unpackaged/post_billing/`.
- Aging and journals on the Billing UI: `unpackaged/post_billing_ui/`, deployed by `deploy_post_billing_ui`
  (its generator script is a one-shot bootstrap; do not re-run it).
- One credit and one payment applied at Line Level were run end to end in the quote-to-cash chain (2026-11-26;
  `docs/guides/quote-to-cash-runbook.md`). Treat any other procedure as not run here unless its passage carries a dated
  `[Measured: …]` tag or says the harness measured it.

## Discovery

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, Status FROM LegalEntity"
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT Id, LegalEntityId, AccountingPeriodId, Status, ClosureStage FROM LegalEntyAccountingPeriod"
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, LegalEntityId, TransactionType, Priority, Status, FilterCriteria FROM GeneralLedgerAcctAsgntRule"
```

Confirm a field that errors with `sf sobject describe --sobject <Object> --target-org <sf_alias_or_username>`.

## Decisions to ask the customer

- **Who pays how, and what on failure?** Gateway, saved methods, retry rules; native or
  bring-your-own gateway; or manual application only.
- **Credits before or after payments?** Application order and rules (Payments First is the
  default; Match ID, Match Balance, oldest, highest balance).
- **One legal entity or several?** Treatments, tax, periods and journals are per entity.
- **Do you need journals in Salesforce?** They need ledger accounts, rules and a Billing
  license feature; or feed an external accounting system from invoices.
- **Is revenue recognition expected?** Help documents none; confirm the system of record.

## Examples

**"The customer short-paid; write off the rest."** Add the reason code and its ledger rule, apply the payment to the invoice's
lines, then write off the remainder, and wait for `WriteOffStatus` `Completed` with `Balance` 0
([steps and measurement](references/payments-and-credits.md#short-payment-or-sold-debt-apply-then-write-off-the-rest)).

**"Close December."** Count drafts, unprocessed and unapplied payments and unbilled schedules by legal entity, decide on each,
check that the previous period is closed and a next one exists, then close and wait
([What a close checks](references/accounting.md#what-a-close-checks)).

**Routing.** "Why was this account not invoiced?" is `billing-operations`; "why did the run not charge this
invoice?" is this skill; "send a reminder for the overdue invoice" is `collections`.
"Write off what is left after a short payment", and what a write-off does to balances, credits and journals, are this skill. The write-off call's
[request body](../collections/references/setup-and-operate.md#operate), a write-off with no payment and the quick action on the invoice page are `collections`.

## Validation Checks

- A payment or credit applied to an invoice changes its balance as measured;
  `cli verify` checks this by id at either level (both measured on 264), and at Header Level
  skips the invoice line balances, write-offs and credit-memo refunds, which are unmeasured there
  (`scripts/txn_data_harness/verify.py` docstring).
- Journals exist, when ledger rules are on:
  `sf data query --target-org <sf_alias_or_username> -q "SELECT Id, ActivityDate FROM TransactionJournal LIMIT 20"`. It reads at most 20 rows, so it doesn't
  prove a count or that each source record has its journals; for that use **Ledger rules** below.
- `python3 "<skill_dir>/../../scripts/ai/analyze_agent_tooling.py" check` passes in a clone after edits to this skill.

### Org read-back

Record the time `T0` (UTC) and the row counts you will compare (`SELECT COUNT()` on `Payment`, `CreditMemo` or the junction
the write touches) before the write. Run each query with `sf data query -q "..." --target-org <sf_alias_or_username>`. A wait that runs out, or any other
final status, is a failure to investigate. Exceptions and unmeasured cases per item:
[org-read-backs.md](references/org-read-backs.md); read the item before you compare.

- **Payment, credit, unapply, rule-based application.** Wait for: none (the measured calls are synchronous). Run
  `PYTHONPATH="<skill_dir>/../.." python -m scripts.txn_data_harness.cli verify --org <sf_alias_or_username> --invoice-ids <ids> [--payment-ids <ids>] --json`
  and read `checked` and `skipped`: a skip is not a pass. It doesn't find rows you did not name, so also compare the junction row count
  (Line Level: `PaymentLineInvoiceLine`, `CreditMemoLineInvoiceLine`; Header Level: `PaymentLineInvoice`, `CreditMemoInvApplication`) with the
  prior count plus the rows the call should add, and the other level's junction with 0. After an unapply, the original row stays Applied with
  its unapplied flag Yes and a new Unapplied row exists.
- **Write-off.** Record each invoice's `Balance`. Wait for: `WriteOffStatus` `Completed` **and** `Balance` 0 (up to about three minutes measured; stop
  at five). `SELECT Id, Balance, WriteOffStatus, WriteOffTotalChargeAmount, WriteOffTotalTaxAmount FROM Invoice WHERE Id IN ('<ids>')`; then
  `SELECT Id, Status, ReasonCode, TotalAmountWithTax FROM CreditMemo WHERE ReferenceEntityId IN ('<ids>') AND CreatedDate > <T0>` has one `Posted` memo per
  invoice, with your reason code and a total equal to the recorded balance.
- **Payment run.** List the items, their `RequestedAmount` and their invoices' `Balance`. Wait for: your scheduler's new run to read `Completed`:
  `SELECT Id, Status, CreatedDate FROM PaymentBatchRun WHERE BillingBatchSchedulerId = '<scheduler>' AND CreatedDate >= <expected start time in UTC> ORDER BY CreatedDate DESC`
  (created at the scheduler's start time; stop when none shows two minutes after it, or after about 10 minutes). Then
  `SELECT Id, Status, RequestedAmount, ProcessedAmount, PaymentId, Payment.Amount FROM PaymentScheduleItem WHERE Id IN ('<ids>')`: an item with an open
  invoice is `Applied`, with one payment for the smaller of the requested amount and the invoice's balance, which fell by it; an item whose invoice was
  already settled is `Canceled`; `Failed` or `Apply Failed` is a failure even in a completed run. An item on a collection plan's schedule has no such check:
  compare its payment with the requested amount.
- **Debit memo to invoice.** Read the memo's lines first (`SELECT Id, ChargeAmount FROM DebitMemoLine WHERE DebitMemoId = '<memo>'`), and for a run check that the
  memo's `NextBillingDate` is on or before the target date. Wait for: the run ([batch read-back](../billing-operations/SKILL.md#org-read-back)), or for ingestion
  `DebitMemo.InvoiceGenerationStatus` to read `Draft Invoice Generated` or `Posted Invoice Generated` (about two minutes). Then
  `SELECT Id, InvoiceId, ChargeAmount FROM InvoiceLine WHERE ReferenceEntityItemId IN ('<memo line ids>')` has exactly one line per memo line with its charge. A
  memo still Ready after a completed run was not converted.
- **Accounting period close.** Wait for: `SELECT Id, Status, ClosureStage FROM LegalEntyAccountingPeriod WHERE Id = '<period>'` to read Closed with
  `ClosureStage` `Completed` (about eleven minutes measured; stop at `Error`, when still `Open` after two minutes, or pending after 30). With a cloned
  closing definition compare `Status` only.
- **Ledger rules.** After you add or change one, post one test transaction. Wait for: its rows (about two minutes).
  `SELECT Id, Debit, Credit, DebitGeneralLedgerAccountId, CreditGeneralLedgerAccountId, GeneralLedgerAcctAsgntRuleId, GenlLdgrJournalEntryRuleId FROM TransactionJournal WHERE ReferenceTransactionRecordId IN ('<source record ids>')`
  has one debit and one credit row for each rule that applies (for each of its journal entry rules, when it has them), no other rule's rows, the accounts you intended, and equal totals. For
  application rules, unapply once too: each account then nets to zero, over the apply's and the unapply's rows.
  For the filtered rules first run `cci task run activate_ledger_rule_filters --org <cci_alias> -o param1 check,strict`, and wait for 2 rows per charge line.
- **Default saved payment method.** Wait for: none known (the call is not measured). `SELECT Id, IsDefault FROM SavedPaymentMethod WHERE Id IN ('<old>','<new>')`
  has true on the new one only.
- **Standard value sets** (`CreditMemoReasonCode`, `PaymentRunBatch`). Save the field's values with `sf sobject describe` first. Wait for: the deploy to succeed.
  Describe again: every earlier value is still there, plus yours.
- **Refunds.** The skill gives no tested read-back: label the result "unverified: human must read back" unless you query the stored `Refund` records and
  compare them with what you intended.
