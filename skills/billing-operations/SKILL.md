---
name: billing-operations
description: >-
  Run and verify invoicing and tax after billing setup in Revenue Cloud: how billing
  schedules are created at order activation, invoice runs (scheduled, on-demand, preview,
  catch-up, forecast, draft vs posted), invoice documents, voiding and rebilling, tax
  policies, treatments and engines, and estimated vs actual tax. Use when planning or
  running invoice generation, checking why an account was not invoiced, or reading back
  schedules, invoices, tax or invoice balances. Payments, refunds, credit and debit memos,
  write-offs, accounting periods and the ledger: billing-payments. Dunning and overdue
  accounts: collections. Billing frequency, billing policies and treatments, milestones
  and payment terms: billing-setup. Billing schema: revenue-cloud-data-model.
metadata:
  area: transactions
  title: "Billing Operations"
  router: "Run and verify **invoicing and tax after billing setup**: billing schedules, invoice runs and previews, invoice documents, void and rebill, tax engines and treatments, balance checks"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Billing Operations — Schedules, Invoicing and Tax

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill after billing is set up (see [billing-setup](../billing-setup/SKILL.md)) and
you must decide, run or check what happens next: schedules, invoices and tax. Cash, credits, period close and
the ledger are [billing-payments](../billing-payments/SKILL.md). Every product claim comes from the 264 Help snapshot or the dev guide and is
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
6. **Cash, credits, write-offs and the books are [billing-payments](../billing-payments/SKILL.md).** How they settle an invoice
   (application level, rule order) changes what its balance means [Help: ind.billing_setup_payments_configure].
7. **Legal entity is the accounting key**, and selects tax treatments when a tax policy says Legal Entity
   [Help: ind.billing_legal_entity_default]: [billing-payments](../billing-payments/SKILL.md#quick-rules), rule 5. Billing treatment selection by legal entity is in
   [billing-setup](../billing-setup/references/treatment-selection.md#how-an-order-product-gets-its-treatment).
8. **Read back each stage before the next.** Schedules, then invoices, then tax; queries per
   stage: the sub-files and Validation Checks.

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
  from the billing treatment sent as `BillingTreatmentId__std`. What else the payload needs, and what the Billing UI's modal
  sends: [Standalone schedule payload](references/invoicing.md#standalone-schedule-payload).
- **DO NOT** treat the Revenue Standard Tax Engine as a compliance engine: Help says it
  is designed for simple calculations and may not suit tax compliance needs; it calculates,
  and might round, at line level [Help: ind.billing_standard_tax_rate].
- **DO NOT** write off, void or delete as a shortcut for a wrong amount. Each has its own
  effect on credits, tax and journals ([payments-and-credits.md](../billing-payments/references/payments-and-credits.md)).
- **DO NOT** state a number, amount, count or elapsed time for any stage as fact unless a
  `[Measured: ...]` tag covers it, and then quote its date and release. Otherwise say "not
  measured".

## Entry Conditions

Read the sub-file for the stage; for anything else, go to the neighbor:

- Schedules, invoices, preview, documents, posting, batch runs, Billing Forecast:
  [invoicing.md](references/invoicing.md).
- Tax engine choice, policies, treatments, estimated vs actual, header tax: [tax.md](references/tax.md).
- Payments, retries, refunds, credit and debit memos, unapply, rule-based application, write-offs, legal entities, accounting
  periods, ledger accounts and journals: [billing-payments](../billing-payments/SKILL.md).
- Collection plans, promises to pay, dunning, late fees, disputes, collections permissions and
  dashboards: `collections` (Billing collections; Collections and Recovery is a different product).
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
- [open-questions.md](references/open-questions.md): read before promising a behavior raised in field work
  that has no measurement here (two orders in one Preview API call, suspending with a draft open, a merged line's unit price).
- [org-read-backs.md](references/org-read-backs.md): read after a write, before you compare: the full query, wait and
  comparison for each write listed under [Org read-back](#org-read-back).
- [shipped-and-decisions.md](references/shipped-and-decisions.md): read when planning the operate side: what the repo ships for these
  stages, and what to ask the customer.
- [verification.md](references/verification.md): read when checking, read-only, that invoice, line
  and payment balances agree with their applications and the application level
  (`cli verify` in the Transaction Data Harness), working out an invoice's balance on a past date, or listing orders that failed to
  become assets or schedules.

## What the repo ships, and what to ask

[shipped-and-decisions.md](references/shipped-and-decisions.md) lists both. The quote-to-cash chain was run end to end
(quote through an applied credit and payment, Line Level, 2026-11-26, `docs/guides/quote-to-cash-runbook.md`). Do not re-run the Billing UI's
generator script: it is a one-shot bootstrap. Treat any other procedure as not run here unless its passage carries a dated
`[Measured: …]` tag (or `T13` to `T16`), or says the harness measured it.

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

Settle with the customer how often and on what date to invoice, whether invoices post automatically, how they group
(account, contract or PO), which tax engine and jurisdictions, and one legal entity or several.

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
```

- Each billing promise has an activated test order whose first invoice has the expected
  period, amount, tax and due date (billing-setup's check; tax has no tested read-back, see *Org read-back*).
- Posted and draft invoices carry the tax status the customer expects (estimated vs actual).
- Invoice, line and payment balances agree with what was applied: `cli verify` ([verification.md](references/verification.md)).
- `python3 scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

### Org read-back

Record the time `T0` (UTC) and the row counts you will compare (`SELECT COUNT() FROM Invoice`, `BillingSchedule`) before the
write. Run each query with `sf data query -q "..." --target-org <sf_alias_or_username>`. A wait that runs out, or any other final status,
is a failure to investigate. Exceptions and unmeasured cases (merged lines, partial periods, cancellations, rebills):
[org-read-backs.md](references/org-read-backs.md); read the item before you compare.

- **Invoice generation, scheduled batch.** Wait for: the run newer than `T0` in
  `SELECT Id, Status, CreatedDate FROM InvoiceBatchRun ORDER BY CreatedDate DESC` to read `Completed` (none after
  two minutes, or not completed after 10, is a failure). Then `SELECT Id, Status FROM Invoice WHERE InvoiceBatchRunId = '<run>'` and
  `SELECT BillingScheduleId, ChargeAmount FROM InvoiceLine WHERE InvoiceId IN ('<ids>')`: the run's invoices number
  what its filters should select, `Status` is Draft or Posted as the switch was set, and each
  line's `ChargeAmount` equals its schedule's `BillingPeriodAmount`, to the currency's precision. `BilledAmount` and `NextBillingDate` move only on posting.
- **Catch-up bill run.** Wait for: the schedules to change (about two minutes).
  `SELECT COUNT() FROM InvoiceLine WHERE BillingScheduleId IN ('<ids>') AND CreatedDate > <T0>` is 0; in
  `SELECT NextBillingDate, BilledAmount FROM BillingSchedule WHERE Id IN ('<ids>')` each date is after the target date and each amount rose.
- **On-demand generation.** Don't poll `InvoiceBatchRun`. Wait for: the rows of
  `SELECT Id, Status, Balance FROM Invoice WHERE BillingAccountId = '<acct>' AND CreatedDate > <T0>` to number exactly the invoices the due
  schedules should add (about two minutes), none `... In Progress`; compare the lines as above and record `Balance` without comparing it.
- **Draft to posted.** Wait for: each invoice in `SELECT Id, Status, Balance FROM Invoice WHERE Id IN ('<ids>')` to read `Posted`
  (about two minutes). Compare as for on-demand generation.
- **Void, correct, rebill.** Record each schedule's `NextBillingDate`. Wait for: `Voided` (about two minutes; query as above). `Balance` is 0,
  `SELECT Status, TotalAmountWithTax FROM CreditMemo WHERE ReferenceEntityId = '<invoice>'` has one `Posted` memo equal to the invoice's
  `TotalAmountWithTax`, and the schedule's `NextBillingDate` moved back. Then check the rebill as on-demand generation.
- **Next billing date override.** Wait for: none. `SELECT NextBillingDateOverride, EffectiveNextBillingDate FROM BillingScheduleGroup WHERE Id = '<group>'`
  has the override you set and the effective date unchanged.
- **Standalone schedule amendment.** Record
  `SELECT Quantity, BillingScheduleStartDate, BillingScheduleEndDate FROM BillingSchedule WHERE BillingScheduleGroupId = '<group>'`.
  Wait for: the returned `statusUrl` to report completion (about two minutes). Rerun it and compare the net per period, not each added row: recorded `Quantity` plus the signed change (it is a delta). Price, frequency and
  end-date changes compare differently: see the full item.
- **Billing Forecast run.** Count the schedules in `PendingForecast` first. Wait for: the new run in
  `SELECT Id, Status, TotalForecastLines FROM InvoiceBatchRun WHERE JobType = 'Forecast' ORDER BY CreatedDate DESC` to read `Completed` (stop after
  five minutes). `TotalForecastLines` equals the rows of
  `SELECT ChargeAmount, BillingSchedule.BillingPeriodAmount FROM BillingForecast WHERE InvoiceBatchRunId = '<run>'`, each
  `ChargeAmount` its `BillingPeriodAmount`, to the currency's precision, and the forecast schedules read `Forecasted`; 0 lines with any pending is not success.
- **Invoice document.** Wait for: `SELECT Status FROM DocumentGenerationProcess WHERE Id = '<id>'` to read `Success`
  (stop at `Failure`, `Blocked` or five minutes). Then download the `ContentVersion` file and apply the PDF checks in [invoicing.md](references/invoicing.md).
- **Tax.** No tested read-back: label the result "unverified: human must read back" unless you query `InvoiceLineTax` and compare it with what you intended.
- **Payments, credits, debit memos, period close, ledger:** [billing-payments](../billing-payments/SKILL.md#org-read-back).
