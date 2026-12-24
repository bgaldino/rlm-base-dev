---
name: billing-operations
description: >-
  Run and verify billing after setup: invoices, tax, payments, refunds, credit and debit
  memos, write-offs, accounting periods and the ledger in Revenue Cloud. Covers how
  billing schedules are created at order activation, invoice runs (scheduled, on-demand,
  preview, catch-up, forecast, draft vs posted), invoice documents, tax policies,
  treatments and engines, estimated vs actual tax, applying payments, and legal
  entities. Use when planning or running the operate side of billing, checking why an
  account was not invoiced, or reading back invoices, tax, payments, credits or
  journals. Dunning and overdue accounts: collections. Billing frequency, billing
  policies and treatments, milestones and payment terms: billing-setup. Billing schema:
  revenue-cloud-data-model.
metadata:
  area: transactions
  title: "Billing Operations"
  router: "Run and verify **billing after setup**: schedules, invoice runs and previews, tax engines and treatments, payments, refunds, credit and debit memos, legal entities, accounting periods and the ledger"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Billing Operations — Invoicing, Tax, Payments, Credits and Accounting

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill after billing is set up (see [billing-setup](../billing-setup/SKILL.md)) and
you must decide, run or check what happens next: schedules, invoices, tax, cash, credits,
the ledger. Every product claim comes from the 264 Help snapshot or the dev guide and is
tagged `[Help: <article_id>]` (id without `.htm.md`), `[Dev guide: <page>]`,
`[Repo: <path>]` or `[inferred]`. **A passage was measured live where it
carries** `[Measured: <date>, <release>, <org shape>]` or its `T13` to `T16` shorthand, or says the harness measured it; the rest is a read of those sources. An unsettled point carries `[Open: <the check that would settle it>]`. A measured fact is an observation on the build(s) its tags name: re-measure it on
the release patch in hand before relying on it or repeating it. Where billing-setup holds a
measurement, link it instead of restating it.
Object and field names are in `revenue-cloud-data-model` → `references/domains/billing.md`.

## Quick Rules

1. **Billing starts at order activation.** One active order-to-billing-schedule flow (or the
   Create Billing Schedules for Orders API) turns an activated order into billing schedules
   and a schedule group. Context definition and mapping come from Billing Settings or a
   custom procedure plan [Help: ind.billing_schedules_from_orders] [Help: ind.billing_schedules_from_transactions_create]. Setup and the duplicate-flow trap are
   in billing-setup. Orders need a bill-to contact, billing address and shipping address, or
   activation fails [Help: ind.billing_setup_enable].
2. **Invoices come from schedules, not orders.** A run picks schedules whose next billing
   date is on or before the target date and that match the scheduler's filter criteria; the
   invoice date is stamped on the invoice and drives tax
   [Help: ind.billing_understand_target_date_and_billing_period_count]. Choose scheduled
   batch run, on-demand, or preview by [invoicing.md](references/invoicing.md).
3. **Draft vs posted is a switch on the run.** Without Post invoices a run leaves invoices
   in Draft; estimated tax is calculated on drafts and actual tax on posted invoices [Help:
   ind.billing_automate_invoice_run_schedules, ind.billing_tax_calculation_results].
   Help warns that deleting a posted invoice (possible only with a cloned Billing Admin
   permission set) risks data integrity; void it instead, which creates a credit memo [Help:
   ind.billing_invoice_delete, ind.billing_invoices_void]. Voids run in reverse
   chronological order, most recent first on each billing schedule
   ([measured](references/invoicing.md#void-correct-rebill)), and an invoice partly or fully settled by credit
   memos, payments or write-offs can't be voided; use a credit memo or write-off for those
   [Help: ind.billing_invoices_void].
4. **Convert synchronous automation before the first run.** Record-triggered flows and Apex
   triggers on billing objects can stop a run or strand invoices in Draft In Progress,
   Posting In Progress or Error [Help: ind.billing_invoice_run_sync_process].
5. **Tax is a per-product choice of engine.** A tax policy on the product, its treatment, and
   the treatment's tax engine decide how a line is taxed; engines can be mixed
   [Help: ind.billing_tax_policies_and_treatments_create] [Help: ind.billing_tax_configuration_engine]. Pick the engine with [tax.md](references/tax.md).
6. **Cash and credits settle by an application level and a rule order.** Header or line
   level, payments first or credits first, and the match rules are Billing Settings, and
   they change what a balance means [Help: ind.billing_setup_payments_configure] [Help: ind.billing_setup_credit_memos_payments_application_rules]
   ([payments-and-credits.md](references/payments-and-credits.md)).
7. **Legal entity is the accounting key.** It is required for financial accounting, it
   selects tax treatments when a tax policy says Legal Entity, and every journal and
   accounting period hangs on it [Help: ind.billing_legal_entity_default]
   ([accounting.md](references/accounting.md)). Billing treatment selection by legal entity is in
   [billing-setup](../billing-setup/SKILL.md#billing-policies-and-treatments).
8. **Read back each stage before the next.** Schedules, then invoices, tax, payments,
   credits, journals; queries per stage are in the sub-files and under Validation Checks.

## DO NOT

- **DO NOT** start an invoice batch run while a catch-up bill run is in progress; parallel
  invoicing can leave schedules and invoices inconsistent [Help: ind.billing_catch_up_bill_runs].
- **DO NOT** run a catch-up for schedules that already have a draft or posted invoice; they
  are not included [Help: ind.billing_catch_up_bill_runs].
- **DO NOT** use the Create Standalone Billing Schedules API for a billing schedule group
  linked to an asset; amend, renew and cancel from the order or asset and use the
  order-to-schedule flow or the orders API [Help: ind.billing_schedules_standalone_api].
- **DO NOT** expect `BillingType__std` or `BillingTypePicklistTiming__std` to set Advance or
  Arrears in a Create Standalone Billing Schedules payload: the action rejects both
  (`Invalid tag attribute name key`) [Measured: 2026-11-26, 264, scratch]. Timing comes only
  from the billing treatment sent as `BillingTreatmentId__std`, which also sets the group's
  Billing Type [Measured: 2026-11-26, 264, scratch]. `LegalEntityId__std` sets the group's
  legal entity and `BillingTerm__std` is accepted, and a shipping address tag
  (`ShippingCity__std` alone suffices) is required or the action fails with
  `REQUIRED_FIELD_MISSING: shippingAddress` [Measured: 2026-11-26, 264, scratch]. The
  Billing UI's Create Billing Schedule Group modal sends the legal entity, the treatment
  (the legal entity's treatment in the charge currency for the chosen timing; one-time: see
  [billing-setup](../billing-setup/SKILL.md#billing-policies-and-treatments)) and the
  shipping city, but no billing term (it has no input for one). Account sent: the account
  page the modal opened on when it is the billing account's own or is linked to it through
  `AccountBillingAccount`; a page account that is not found, unreadable, not linked (link
  deleted) or whose link read is refused refuses create; with no page account, the billing
  account's own account, else its oldest link (create refuses when it has neither).
  Shipping city: that account's shipping city, else the billing city the caller submitted,
  which the modal reads from that same account [Repo:
  unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls].
- **DO NOT** treat the Revenue Standard Tax Engine as a compliance engine: Help says it
  is designed for simple calculations and may not suit tax compliance needs; it calculates,
  and might round, at line level [Help: ind.billing_standard_tax_rate].
- **DO NOT** write off, void or delete as a shortcut for a wrong amount. Each has its own
  effect on credits, tax and journals ([payments-and-credits.md](references/payments-and-credits.md)).
- **DO NOT** state a number, amount, count or elapsed time for any stage as fact unless a
  `[Measured: ...]` tag covers it, and then quote its date and release. Otherwise say "not
  measured".
- **DO NOT** promise revenue recognition. The 264 Help area for Billing documents accounting
  periods, ledger accounts and transaction journals, and no revenue recognition schedules
  [inferred] Help is silent on it; see [accounting.md](references/accounting.md).

## Entry Conditions

Read the sub-file for the stage; for anything else, go to the neighbor:

- Schedules, invoices, preview, documents, posting, batch runs, Billing Forecast:
  [invoicing.md](references/invoicing.md).
- Tax engine choice, policies, treatments, estimated vs actual, header tax: [tax.md](references/tax.md).
- Payments, retries, refunds, credit and debit memos, unapply, rule-based application, write-off
  effects: [payments-and-credits.md](references/payments-and-credits.md).
- Collection plans, promises to pay, dunning, late fees, disputes, collections permissions and
  dashboards: `collections` (Billing collections; Collections and Recovery is a different product).
- Legal entities, accounting periods, ledger accounts, journals: [accounting.md](references/accounting.md).
- Billing frequency, policies, treatments, milestones, payment terms: `billing-setup`.
- Billing objects, fields, relationships: `revenue-cloud-data-model` → `references/domains/billing.md`.
- Invoice and credit values after amendment, cancellation or a backdated change:
  `asset-lifecycle-changes`; `rlm-business-apis` → `backdated-asset-lifecycle.md`.
- Usage that is rated then billed: `usage-consumption`. Invoice demo volume:
  `txn-data-harness`. Invoice PDF templates: `document-generation`.
- A billing build step fails: `troubleshooting`.

## Sub-files

- [invoicing.md](references/invoicing.md): read for [what Billing doesn't include](references/invoicing.md#what-billing-doesnt-include) (e-invoicing, fiscal
  certification, payables, a minimum invoice amount), or when choosing how invoices are produced (batch,
  on-demand, preview, standalone ingestion), checking size limits, invoicing one contract, amending a
  billing-only schedule group, setting a run's dates, reviewing drafts, recovering a failed run, grouping or splitting
  invoices, suspending billing, voiding and rebilling, numbering invoices, generating invoice documents (including fetching an
  invoice PDF through the API), or running and reading back a Billing Forecast.
- [scheduler-and-invoice-measured.md](references/scheduler-and-invoice-measured.md): read when scripting
  invoice schedulers through the Connect API, holding or bill-through of schedules, the next billing date
  override, exclude holidays and weekends, custom group keys, why invoice lines merged, invoicing on order activation, post-run hooks,
  promotion values on an invoice, debit-memo ingestion, or scheduler permissions.
- [tax.md](references/tax.md): read when choosing a tax engine, building tax policies and treatments,
  explaining estimated vs actual tax, writing a tax adapter or checking what the request sends it (exemptions, ship-from, custom fields), or importing external tax.
- [payments-and-credits.md](references/payments-and-credits.md): read when configuring payment
  collection, retries and application rules, issuing refunds, creating credit or debit
  memos, writing off (also the rest of a short payment), applying a payment or credit through the API at Line Level, unapplying
  one, running rule-based application, checking the automatic payment schedule after posting, routing or explaining a payment run, setting a default
  saved payment method, turning a debit memo into an invoice, reconciling lockbox files, finding unapplied payments, or auditing a payment's account.
- [open-questions.md](references/open-questions.md): read before promising a behavior raised in field work
  that has no measurement here (two orders in one Preview API call, suspending with a draft open, tax-only credits, payment links by method set, GL rules on orders).
- [accounting.md](references/accounting.md): read when setting up legal entities, accounting periods,
  ledger accounts and journal rules, closing a period or blocking a close, adding a segment to journals, finding missing journals, rolling legal
  entities up to a parent, or showing amounts in the entity's currency.
- [verification.md](references/verification.md): read when checking, read-only, that invoice, line
  and payment balances agree with their applications and the application level
  (`cli verify` in the Transaction Data Harness), working out an invoice's balance on a past date, or listing orders that failed to
  become assets or schedules.

## What the repo ships for these stages

A snapshot; the files are the source [Repo]:

- Billing flow and settings: `unpackaged/post_billing/` and `prepare_billing` in
  `cumulusci.yml`; detail in billing-setup → `shipped-billing.md`.
- Tax: `datasets/sfdmu/qb/en-US/qb-tax/README.md` (policy, treatment, engine, provider).
- Accounting: `datasets/sfdmu/qb/en-US/qb-billing/README.md` (ledger accounts, assignment
  rules, accounting periods) and `qb-tax/README.md` (legal entities).
- Sequence policies: `tasks/rlm_billing.py` (`CreateSequencePolicies`), gapless numbering.
- Invoice email template: `create_default_invoice_email_template` in `cumulusci.yml`.
- Billing UI (aging, split invoices, journals): `unpackaged/post_billing_ui/`, deployed by
  `deploy_post_billing_ui` (its generator script is a one-shot bootstrap; do not re-run it).
  Payments metadata: the `prepare_payments` flow (webhook site, payment settings, refund UI).
  The Apply Payment flow and quick action ship in `unpackaged/post_billing/`.
- Backdated billing check: `scripts/backdated_arc/verify_backdated_billing.py`.
- Quote to cash, end to end: `cli quote-to-cash` in the Transaction Data Harness and the
  opt-in `verify_quote_to_cash` CCI task; procedure in `docs/guides/quote-to-cash-runbook.md`.

The quote-to-cash chain was run end to end (quote through an applied credit and payment, Line Level, 2026-11-26; see
`docs/guides/quote-to-cash-runbook.md`). For any other procedure, look in the sub-file that holds it for a dated `[Measured: …]` tag (`T13` to
`T16` in [scheduler-and-invoice-measured.md](references/scheduler-and-invoice-measured.md)), or for a passage that says the harness measured it. Without either, treat it as not run here.

## Discovery

Find what an org has before designing (`<sf-alias>` is the SF CLI alias):

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, Status FROM LegalEntity"
sf data query --target-org <sf_alias_or_username> -q "SELECT TaxEngineName, Status FROM TaxEngine"
sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Status FROM TaxPolicy"
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT BillingSchedulerName, Status, JobType FROM BillingBatchScheduler"
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT ApiName, IsActive FROM FlowDefinitionView WHERE Label LIKE '%Billing Schedule%'"
```

Field names above and in the sub-files come from the data-model reference; confirm any that
errors with `sf sobject describe -s <Object> -o <sf-alias>`.

## Decisions to ask the customer

Ask these, then pick from the options (Help-grounded consequences in the sub-files):

- **How often, on what date, do you invoice?** Sets scheduler frequency, target date and
  invoice date offset. Options: recurring batch run; on-demand from account or order; both.
- **Do invoices post automatically?** Drafts get estimated tax and can be reviewed; posted
  get actual tax. Options: post in the run; post later by the draft-to-posted action.
- **One invoice per account, or per contract or PO?** Invoice group type on each schedule:
  Default, Billing Schedule, or Custom key.
- **Which tax engine and jurisdictions?** The treatment names the engine per product:
  partner or custom engine, Revenue Standard Tax Engine, or imported tax lines.
- **One legal entity or several?** Treatments, tax, periods and journals are per entity.
- **Who pays how, and what on failure?** Gateway, saved methods, retry rules; native or
  bring-your-own gateway; or manual application only.
- **Credits before or after payments?** Application order and rules (Payments First is the
  default; Match ID, Match Balance, oldest, highest balance).
- **Do you need journals in Salesforce?** They need ledger accounts, rules and a Billing
  license feature; or feed an external accounting system from invoices.
- **Is revenue recognition expected?** Help documents none; confirm the system of record.

## Examples

**"Invoice monthly, post automatically, one invoice per account."** Create an active invoice
scheduler with Post invoices selected, a monthly frequency, target date based on the run
date and an invoice date offset the customer names; leave schedules on the Default invoice
group. Read back the run, the invoices and tax lines ([invoicing.md](references/invoicing.md)).
Whether this works on the repo's build is not measured.

**"Customer already billed the first year elsewhere."** Import accounts, orders, schedules
and groups, run a catch-up bill run with the target date set to the last date billed, then
start normal invoice runs [Help: ind.billing_catch_up_bill_runs]. Not measured here.

**"Simple sales tax in one country, a vendor in another."** Two tax engines: the Revenue
Standard Tax Engine on the simple legal entity's treatments and a partner or custom engine on
the other ([tax.md](references/tax.md)). Not measured here.

## Validation Checks

Run per stage; each is a read-back, not a measurement of timing or volume. Each query is capped
at `LIMIT 20` (add a `WHERE` on the order or run you own, or use `SELECT COUNT()`, to prove a count):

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
# journals, when ledger rules are on
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, ActivityDate FROM TransactionJournal LIMIT 20"
```

- Each billing promise has an activated test order whose first invoice has the expected
  period, amount, tax and due date (billing-setup's check; tax and refunds have no tested read-back, see *Org read-back*).
- Posted and draft invoices carry the tax status the customer expects (estimated vs actual).
- A payment or credit applied to an invoice changes its balance as measured;
  `cli verify` checks this by id at either level (both measured on 264), and at Header Level
  skips the invoice line balances, write-offs and credit-memo refunds, which are unmeasured there
  (`scripts/txn_data_harness/verify.py` docstring).
- `python3 scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

### Org read-back

Record the time `T0` (UTC) and the row counts you will compare (`SELECT COUNT() FROM Invoice`,
and the same for `BillingSchedule`, `Payment` or `CreditMemo` as the write needs) before the write.
Use `--target-org <sf_alias_or_username>` with `sf`; the harness `verify` takes it as `--org`.

- **Invoice generation, scheduled batch.** Wait for: the run. Poll
  `sf data query -q "SELECT Id, Status, JobType, CreatedDate, BillingBatchSchedulerId FROM InvoiceBatchRun ORDER BY CreatedDate DESC" --target-org <sf_alias_or_username>`
  until the run you started (newer than `T0`) has `Status` `Completed`; any other final status is a failed run to
  investigate, not to wait out; no new run after about two minutes, or a run not `Completed` after about 10 minutes,
  is also a failure. Then query `Invoice`
  (`Status`, `Balance`, `InvoiceBatchRunId`) and `InvoiceLine` (`BillingScheduleId`, `HasMultipleItems`, `ChargeAmount`,
  `TaxProcessingStatus`) as in the *Read-backs* query block of [invoicing.md](references/invoicing.md). Compare: the invoices with
  that run's `InvoiceBatchRunId` number what the run's filters should select (none missing, none doubled; the total is
  the prior count plus those), `Status` is Draft or Posted as the Post invoices switch was set, and each line's
  `ChargeAmount` equals its schedule's `BillingPeriodAmount` (joined on `BillingScheduleId`) rounded to the currency's
  precision, so allow half a unit of it per line (JPY has no decimals: a 44,033.42 period bills 44,033;
  [backdated-asset-lifecycle.md](../rlm-business-apis/references/backdated-asset-lifecycle.md)). A run over
  several periods writes one line per period, each compared on its own. A merged line (`HasMultipleItems` true) has no
  `BillingScheduleId`: compare its `BillingPeriodItem` rows instead, each `Amount` with its own schedule's `BillingPeriodAmount`,
  and the line with their sum ([when lines merge](references/scheduler-and-invoice-measured.md#grouping)). For a partial period, record the
  lines without comparing them (not measured). After a cancellation, don't compare
  with the period amount: match the lines to the case in the table of
  [asset-lifecycle-changes](../asset-lifecycle-changes/references/cancel-swap-and-linking.md#what-a-cancelled-group-still-bills) (a credit, a zero line, or two
  lines whose net is the charge up to the cancellation date). A rebill after a void and a price amendment also carries one zero line, the original's
  remaining amount netted against the negative schedule; frequency and end-date amendments are not measured for this. A schedule's `BilledAmount` and `NextBillingDate` move only when its invoice is posted, so read them after
  posting, not on a draft.
- **Catch-up bill run.** It creates no invoices; it advances the schedules a legacy system already billed
  ([invoicing.md](references/invoicing.md) → *Suspend, resume and catch-up*). Whether it writes an `InvoiceBatchRun` is not
  measured: if one newer than `T0` appears, wait for it as above. Then, against the schedules you targeted, check
  `SELECT COUNT() FROM InvoiceLine WHERE BillingScheduleId IN ('<id1>','<id2>') AND CreatedDate > <T0>` is 0, and that
  each schedule's `NextBillingDate` is now after the target date and its `BilledAmount` rose. The exact amounts are not
  measured. Schedules still unchanged after about two minutes are a failure to investigate.
- **On-demand generation and draft-to-posted.** An on-demand run is not measured to create an `InvoiceBatchRun`
  ([invoicing.md](references/invoicing.md) → *On demand* covers only the Generate Invoices action), and posting drafts later may run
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
  ([invoicing.md](references/invoicing.md)), so it can change on posting, and no expected value is measured.
- **Void, correct, rebill** ([invoicing.md](references/invoicing.md#void-correct-rebill)). Before the void, record each affected schedule's
  `NextBillingDate`. Wait for: the invoice to read `Voided` (any other status after about two minutes, `Void In Progress` or still `Posted`, is a failure to investigate).
  Then `SELECT Id, Status, Balance FROM Invoice WHERE Id = '<invoice>'` has `Balance` 0,
  `SELECT Id, Status, TotalAmountWithTax FROM CreditMemo WHERE ReferenceEntityId = '<invoice>'` has one `Posted` memo equal to the
  invoice's `TotalAmountWithTax`, and
  `SELECT Id, Status, NextBillingDate FROM BillingSchedule WHERE Id IN ('<ids>')` shows the date moved back to the voided period. After the
  correction, read the group fields you changed; after the rebill, check the new invoice as for on-demand generation.
- **Next billing date override.** Wait for: none. `SELECT Id, NextBillingDateOverride, EffectiveNextBillingDate FROM BillingScheduleGroup WHERE Id = '<group>'`
  has the override you set, and `EffectiveNextBillingDate` unchanged. After on-demand generation bills it, the override is null; a batch run is not measured.
- **Standalone schedule amendment** ([invoicing.md](references/invoicing.md#amend-a-billing-only-schedule-group)). Before it, record the group's rows from
  `SELECT Id, Category, Quantity, UnitPrice, TotalAmount, BillingTermUnit, BillingScheduleStartDate, BillingScheduleEndDate, CancellationDate FROM BillingSchedule WHERE BillingScheduleGroupId = '<group>'`.
  Wait for: the returned `statusUrl` to report the request completed; an error, or no result after about two minutes, is a failure to investigate. Then
  run the query again and compare the net, not each added row: one request can write several rows. For a quantity change, `Quantity` summed over
  the rows covering each period from the change date equals the sum you recorded for that period plus the signed change you sent (it is a delta, not a
  target). For `PriceAmend`, a frequency or an end-date change on a group with one original row, that row has `CancellationDate` equal to the change
  date, one added row is negative for its remainder, and one has the requested price, unit or end date. `DeltaPriceAmend`, and these changes on a group with
  several rows, are not measured: record the rows and report them as unverified.
- **Billing Forecast run.** Wait for: the `InvoiceBatchRun` with `JobType = 'Forecast'` to read `Completed`
  (about a minute measured; a `Failed` run, or any other final status, is a stop; still in progress after about 5 minutes is a failure to investigate). Run the three queries in [invoicing.md](references/invoicing.md) → *Billing Forecast*. Compare:
  `TotalForecastLines` equals the `BillingForecast` rows for that `InvoiceBatchRunId`, each `ChargeAmount` equals its
  schedule's `BillingPeriodAmount` within half a currency unit (rounding as above), and forecast schedules read `Forecasted`. Count the target schedules in `PendingForecast` before the
  run: with any pending, a 0-line `Completed` run is not success; with none pending and `shouldRecalculateAllForecastLn`
  false, 0 lines is the expected no-op ([invoicing.md](references/invoicing.md) → *Billing Forecast*).
- **Invoice document** (`.../document/actions/generate`). Wait for: `DocumentGenerationProcess.Status`
  `Success` (poll `SELECT Id, Status FROM DocumentGenerationProcess WHERE Id = '<id from the response>'`).
  `Failure` or `Blocked` is a stop (264 picklist: `Blocked`, `Failure`, `InProgress`, `Success`, `Waiting`,
  `scripts/erd/schema_diff/264-clm-schema.json`). Only `Waiting` or `InProgress` is waited out, and still
  in progress after about 5 minutes is a failure to investigate. Then read
  `InvoiceDocument.ContentDocumentId`, download the `ContentVersion` file and apply the PDF checks in
  [invoicing.md](references/invoicing.md) (magic bytes, size equal to `ContentSize`, title equal to the document number).
- **Payment, credit, unapply and rule-based application** (the Connect calls in
  [payments-and-credits.md](references/payments-and-credits.md)). Wait for: none (the measured calls are synchronous).
  Run `python -m scripts.txn_data_harness.cli verify --org <sf_alias_or_username> --invoice-ids <ids> [--payment-ids <ids>] --json`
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
- **Payment run** ([payments-and-credits.md](references/payments-and-credits.md#payment-runs)). Before it, list the items the run should take, each one's `RequestedAmount` and its invoice's
  `Balance`. Wait for: your scheduler's new run to read `Completed`. A daily or monthly scheduler keeps its earlier runs, so ask only for
  runs from the start time you expect, converted to UTC from the scheduler's `TimeZone`:
  `SELECT Id, Status, CreatedDate, TotalFilteredScheduleItems, TotalFailedScheduleItems FROM PaymentBatchRun WHERE BillingBatchSchedulerId = '<scheduler>' AND CreatedDate >= <that start time in UTC> ORDER BY CreatedDate DESC`.
  The run is created at the scheduler's start time, not when you save it. `Failed` or `Stopped`, no run about two minutes after that start time, or one still going after about 10
  minutes, is a failure to investigate. A completed run can hold failed items, so read them:
  `SELECT Id, Status, RequestedAmount, ProcessedAmount, PaymentId, Payment.Amount, PaymentRunMatchingValue FROM PaymentScheduleItem WHERE Id IN ('<ids>')`.
  Compare it, and `SELECT Id, Balance FROM Invoice WHERE Id IN ('<invoice ids>')`, with your list.
  Each item with an open invoice is `Applied` with one payment for the smaller of the requested amount and the invoice's balance, and the balance fell by what was applied to it; an item whose invoice was already
  settled is `Canceled`, not charged; `Failed` or `Apply Failed` is a failure to investigate. (An item over several invoices is not measured.) An item on a schedule that references a collection plan has no such check: compare its payment with the requested amount. Items you filtered out keep their status.
- **Debit memo to invoice** ([payments-and-credits.md](references/payments-and-credits.md#from-debit-memo-to-invoice)). Before it, read the memo's lines
  (`SELECT Id, ChargeAmount FROM DebitMemoLine WHERE DebitMemoId = '<memo>'`) and, for a run, check that its `NextBillingDate` is on or before the run's target date: a later memo rightly stays Ready. Wait for: the run, as for *Invoice generation, scheduled batch*, or for ingestion,
  `SELECT Id, Status, InvoiceGenerationStatus FROM DebitMemo WHERE Id = '<memo>'` to read `Draft Invoice Generated` or `Posted Invoice Generated` (still `Ready for Invoice Generation` or `Processing` after about
  two minutes is a failure to investigate). The memo reads `Draft Invoice Generated` if the new invoice is a draft and `Posted Invoice Generated` once it is posted, and
  `SELECT Id, InvoiceId, ChargeAmount FROM InvoiceLine WHERE ReferenceEntityItemId IN ('<memo line ids>')` has exactly one line per memo line with its charge. A memo still Ready after a completed
  run was not converted: read `RevenueTransactionErrorLog`, and then check the tax engine, since the message doesn't name it.
- **Accounting period close** ([accounting.md](references/accounting.md#what-a-close-checks)). Wait for:
  `SELECT Id, Status, ClosureStage FROM LegalEntyAccountingPeriod WHERE Id = '<period>'` to read Closed with `ClosureStage` `Completed` (about eleven minutes measured, Pending Closure
  meanwhile). `Error`, a period still `Open` after about two minutes, or one still pending after about 30 minutes, is a failure to investigate. `Open` with a `ClosureStage` that is no longer blank after those
  two minutes is a close that failed to start. With a cloned closing definition compare `Status` only.
- **Ledger rules.** After you add or change one, post one test transaction, then
  `SELECT Id, Debit, Credit, DebitGeneralLedgerAccountId, CreditGeneralLedgerAccountId, GeneralLedgerAcctAsgntRuleId, GenlLdgrJournalEntryRuleId, ReferenceTransactionRecordId FROM TransactionJournal WHERE ReferenceTransactionRecordId IN ('<source record ids>')`.
  The source record is the one the rule's transaction type names: an invoice line, a memo line, a payment, or an application row. Wait for: the rows; none after about two
  minutes is a failure to investigate, unless no rule should match. Compare: one debit and one credit row for each rule that applies to that record (for each of its journal entry rules, when it has them), no other rule's rows, the accounts you intended, and total `Debit` equal to total `Credit`. For application rules, unapply once
  as well and pass both rows' ids, the apply's and the unapply's: each account's debits and credits then net to zero. Equal totals alone don't show an unapply posted in the wrong direction.
- **Default saved payment method.** Wait for: none known (the call is not measured). `SELECT Id, IsDefault FROM SavedPaymentMethod WHERE Id IN ('<old>','<new>')` has true on the new one only.
- **Standard value sets** (`CreditMemoReasonCode`, `PaymentRunBatch`). Before it, save the field's values with
  `sf sobject describe --sobject CreditMemo --target-org <sf_alias_or_username> --json` (`ReasonCode`; for the other set, `PaymentScheduleItem` and `PaymentRunMatchingValue`). Wait for: the deploy to succeed. Run it again: every
  earlier value is still there, plus yours.
- **Tax and refunds.** The skill gives no
  tested read-back for these: label the result "unverified: human must read back" unless you query the stored
  records (`InvoiceLineTax`, `Refund` and the like) and compare them with what you intended.
