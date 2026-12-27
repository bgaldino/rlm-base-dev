# Billing Operations — Schedules and Invoicing

Read this when choosing how invoices are produced or setting a run's dates. Parent:
[SKILL.md](../SKILL.md). A read of Help and the dev guide, except passages tagged `[Measured: ...]`, which are
dated live observations; re-measure them on the release patch in hand. How a run groups, merges and holds
lines is measured in [scheduler-and-invoice-measured.md](scheduler-and-invoice-measured.md).

## Where billing schedules come from

- Order to Billing Schedule flow: orders in this org
  [Help: ind.billing_schedules_from_orders]; the repo's route
  [Repo: cumulusci.yml → prepare_billing].
- Create Billing Schedules for Orders API: the same, called from code
  [Help: ind.billing_schedules_from_transactions_create].
- Create Standalone Billing Schedules API: external transactions or any object
  [Help: ind.billing_schedules_standalone_api].

The standalone API covers original, amended, canceled, renewed, ramped, bundled and
usage-based transactions, and from Summer '26 takes minimal intent-based requests for
changes [Help: ind.billing_schedules_standalone_api]. Help
names `BillingContext` for its request [Help: ind.billing_schedules_from_order_items] but
`StandaloneBillingContext` as the definition it uses [Help:
ind.billing_standard_context_definitions]; which applies is not measured. Help
recommends extending the standard definitions and using the extended copy
[Help: ind.billing_standard_context_definitions].

- A schedule group holds one or more billing schedules for an order product
  [Help: ind.billing_schedules_and_schedule_groups]; billing day of month, next billing
  date override, addresses, tax treatment and payment term on the group can be changed
  later [Help: ind.billing_schedule_group_update].
- Billing needs the order's bill-to contact and addresses at activation
  [Help: ind.billing_setup_enable].
- Turning Billing off stops schedule creation for newly activated orders and fails queued
  asynchronous requests and runs [Help: ind.billing_considerations].
- Billing can't be turned on while Subscription Management is enabled, and the Order Bill
  To Contact field-level security must be set by hand before the Billing context definition
  is cloned [Help: ind.billing_considerations].

### Amend a billing-only schedule group

A group with no asset behind it has no editable field for quantity, price, term or frequency, and Help shows no screen
for changing them [Help: ind.billing_schedule_group_update]. Call the Create Standalone Billing Schedules action
(`createBillingSchedulesFromTrxn`) from a flow instead. Its inputs are `transactionDetails` (a JSON **string**),
`contextDefinitionName`, `readContextMappingName` and `saveContextMappingName`; it runs asynchronously and returns
`requestId` and `statusUrl` [Dev guide: actions-obj-create-billing-schedules-from-transaction]. Asset-linked groups go through the order
or asset instead ([SKILL.md](../SKILL.md) → *DO NOT*). [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build],
as an admin, from an autolaunched flow with no Apex:

- **One request per call.** Two inputs in one call were both refused (`LIMIT_EXCEEDED`), so don't call it from a
  bulk record-triggered flow.
- **Sub-action names depend on the key.** A request keyed on `BillingScheduleGroupId__std` took `QuantityAmendment` and
  `ChangeEndDate`; it refused `QuantityAmend` and `EndDateChange`, which the dev guide's text lists for
  either key; its group-keyed samples show the accepted names. A price change is `PriceAmend` for either key
  [Dev guide: connect-requests-billing-schedule-input-for-amendment]; it was measured in a separate run, not through this flow.
- **Frequency.** `BillingFrequencyChange` to Quarter was refused until the request gave a billing start month. A billing
  term change was refused as unsupported.
- **What it writes.** A quantity increase added one schedule. A frequency or end-date change cancelled the original from
  the change date and added a negative schedule and a new one. A reduction was taken from the newest schedule first.
- [Open: launch the flow from a screen on the schedule group page, and run it as a non-admin with Billing Operations User]

Read back: [SKILL.md](../SKILL.md) → *Org read-back*.

### Standalone schedule payload

Don't expect `BillingType__std` or `BillingTypePicklistTiming__std` to set Advance or
Arrears in a Create Standalone Billing Schedules payload: the action rejects both
(`Invalid tag attribute name key`) [Measured: 2026-11-26, 264, scratch]. Timing comes only
from the billing treatment sent as `BillingTreatmentId__std`, which also sets the group's
Billing Type [Measured: 2026-11-26, 264, scratch]. `LegalEntityId__std` sets the group's
legal entity and `BillingTerm__std` is accepted, and a shipping address tag
(`ShippingCity__std` alone suffices) is required or the action fails with
`REQUIRED_FIELD_MISSING: shippingAddress` [Measured: 2026-11-26, 264, scratch]. The
Billing UI's Create Billing Schedule Group modal sends the legal entity, the treatment
(the legal entity's treatment in the charge currency for the chosen timing; one-time: see
[billing-setup](../../billing-setup/references/treatment-selection.md#the-create-billing-schedule-group-modal)) and the
shipping city, but no billing term (it has no input for one). Account sent: the account
page the modal opened on when it is the billing account's own or is linked to it through
`AccountBillingAccount`; a page account that is not found, unreadable, not linked (link
deleted) or whose link read is refused refuses create; with no page account, the billing
account's own account, else its oldest link (create refuses when it has neither).
Shipping city: that account's shipping city, else the billing city the caller submitted,
which the modal reads from that same account [Repo:
unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls].

## Choose how invoices are produced

- Invoice batch run: regular cycle for many accounts (a scheduler; parallel; processed by
  the Batch Management Service [Help: ind.billing_invoice_batch_run]; the limits article
  also applies Data Processing Engine limits [Help: ind.billing_limits]).
- Generate Invoices on an account or order: a person bills one customer now (quick action)
  [Help: ind.billing_invoice_generation_for_accounts_orders].
- Invoice Creation API: another system triggers invoicing for an account,
  order or list of schedules [Help: ind.billing_invoices_apis_and_actions].
- Invoice Ingestion API: invoices exist outside Billing, or come from a debit memo; it
  creates the invoice, lines and tax lines [Help: ind.billing_invoice_creation].
- Preview Invoices: show a customer the next invoice; never creates an invoice
  [Help: ind.billing_preview_invoice].

- **Batch run.** A scheduler (App Launcher: Billing Batch Schedulers, New Invoice
  Scheduler) can run once, daily, weekly or monthly, immediately with Start run now, and
  only while Active. Job types are Invoice, Catch-Up Bill Run and Forecast
  [Help: ind.billing_invoice_batch_run]; scheduling [Help: ind.billing_automate_invoice_run_schedules];
  forecast runs: *Billing Forecast* below.
  Limit: 30 active billing batch schedulers, and 2,000 invoice lines per invoice
  [Help: ind.billing_limits]; more under *Size limits* below.
- **On demand.** The Generate Invoices quick action takes a target date and invoices the
  related schedules with status Ready for Invoicing; it is on the Account layout by default
  and added by hand to Order [Help: ind.billing_invoice_generation_for_accounts_orders].
  That article says next billing date *before* the target date, but a schedule due **on** the target date
  is billed: measured through the Invoice Creation API
  ([Bill through a date](scheduler-and-invoice-measured.md#bill-through-a-date)), which the action calls.
  One suspended schedule in the set stops invoices for all of them
  [Help: ind.billing_invoice_generation_for_accounts_orders].
- **Ingestion.** A posted debit memo can be turned into a draft invoice; ingested lines
  with tax status Pending or Estimated get estimated tax
  [Help: ind.billing_invoice_creation]. It also covers an amount no billing schedule produces, such as only what the
  customer has paid: send the details from any record, with the order id as `referenceEntityId` to list the invoice on
  the order's All Invoices related list [Help: ind.billing_invoice_creation]. Help doesn't say that this
  reduces the order's own schedules, so keep those out of invoicing or the amount can bill twice [inferred].
- **Preview.** Up to two billing periods and up to 200 schedules, for an order, account or
  schedule group; quotes need a procedure plan, then the Preview Invoices button or the
  Invoice Preview API; a PDF needs
  document generation [Help: ind.billing_preview_invoice] [Help: ind.billing_invoice_preview_create].
  A customer who asks for a **proforma invoice** gets this preview PDF [Help: ind.billing_invoice_preview_example].

### Size limits

| Path | Documented limit [Dev guide: billing-business-apis-limits] |
|---|---|
| Invoice Creation API (on demand) | 200 schedules and 200 invoice lines per request |
| Invoice batch run | 2,000 lines per invoice |
| Invoice Draft to Posted Status API (single) | 200 invoice lines |
| Batch Invoices Draft to Posted Status API | 2,000 invoice lines |

What a run did at those sizes [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]: on-demand generation refused an order and an account with
250 schedules, and a list of 201 schedule ids (`INVALID_BATCH_SIZE`); an order with 200 gave one 200-line
invoice. A one-time scheduler filtered on the account put the 250 schedules on one draft, and the **single** posting API
posted that 250-line draft, so 200 was not a hard stop for posting there. Don't plan on it: use the batch version
above 200. [Open: what a run does with more than 2,000 lines for one invoice, and whether batch posting takes such a draft]

### Invoice one contract on demand

Neither the Invoice Creation API nor the scheduler filters take a contract
[Dev guide: connect-resources-create-invoices-from-billing-schedules] [Dev guide: connect-requests-batch-invoice-filter-criteria-input].
Go through the orders:

1. Find the orders with that `Order.ContractId`, then the `BillingSchedule` rows whose `ReferenceEntityId` is one of
   them (the field holds the parent order [Dev guide: sforce-api-objects-billingschedule]).
2. For one invoice, set `InvoiceGroupType` Custom and the contract number as `CustomInvoiceGroupKey` on those schedules
   (key rules: [Grouping](scheduler-and-invoice-measured.md#grouping)). Schedules whose default group differs still split.
3. Call the API with `billingScheduleIds` only, at most 200 per call. More than one call means more than one invoice.

[Open: run the three steps on a contract with two orders and count the invoices]

## Dates: invoice date, target date, billing period count

Three controls on a scheduler [Help: ind.billing_understand_target_date_and_billing_period_count]:

- **Invoice date**: stamped on the invoice and used for tax. For recurring runs it is the
  target date or run date plus an offset (negative allowed).
- **Target date**: selects schedules whose next billing date is on or before it. With none,
  every schedule matching the filters is invoiced. Recurring runs can base it on the run
  date plus offset or on a calendar day of a month.
- **Billing period count**: 1 to 12 periods billed per schedule, as an alternative to a
  target date (or combined with one). Each schedule bills that many periods even when next
  billing dates or period lengths differ, which avoids extra periods. It does not apply to
  milestone or usage schedules.

Decision: a fixed target date is simplest but bills schedules with earlier next billing
dates for extra periods; a period count bills the same number of periods per schedule
instead. Ask which the customer's contracts need [inferred].

Milestone and usage schedules differ. For milestones the target date picks which
accomplished milestones invoice (the run date when none is set); usage schedules with
liable summaries Ready for Invoicing are always invoiced
[Help: ind.billing_understand_target_date_and_billing_period_count]. Both need the
Revenue Cloud Billing license.

## Draft, posted and what a run does

Stages of a run: select schedules and assign grouping keys; process keys in parallel
(finished invoices are usable before the run ends); calculate tax (estimated on draft,
actual on posted); update schedules and groups for the next cycle; write the run summary
[Help: ind.billing_invoice_batch_run]. Run status is Completed or Failed; add the status
subtype field to the layout to see the stage [Help: ind.billing_invoice_batch_run].
Posting later: Invoice Draft to Posted Status API, the Post Draft Invoice action, or the
batch version for a credit application [Help: ind.billing_invoices_apis_and_actions].

**Review drafts before posting.** Posting checks the request, the permission and the invoice's status, not whether
the amounts look right [Platform behaviour, traced]. Invoice Risk Scoring (pilot) doesn't fill that gap: it predicts late payment of open
invoices [Help: ind.billing_invoice_risk_score]. So leave Post invoices off, review the drafts, then post; a draft holds its
schedules out of later runs until then ([Posting and draft holds](scheduler-and-invoice-measured.md#posting-and-draft-holds)).
[Open: build an asynchronous check that flags drafts (total against recent invoices, lines with no tax, a blank purchase order) and
post only the clean ones]

Before the first run, find active record-triggered flows and Apex triggers on billing
objects and make them asynchronous; recovery of stranded invoices is in the same article
[Help: ind.billing_invoice_run_sync_process].

### Recover a failed run or a stuck schedule

Documented or traced; no recovery was run here.

- **Failed run.** Read the run's `RevenueTransactionErrorLog` rows and fix the cause. Click Recover on the invoice
  batch run, then generate again [Help: ind.billing_invoice_run_sync_process], with a scheduler filtered to the affected accounts [inferred]. The Invoice Run
  Recovery API does the same from code, and is needed only while schedules remain in `Processing`, `Void In Progress` or
  `Error` [Dev guide: connect-resources-recover-errored-invoices-batch-run]. [Open: does the rerun bill only the schedules the failed run left unbilled?]
- **Schedule stuck in `Error` or `Processing`.** Use the `recoverBillingSchedules` action or
  `POST /commerce/invoicing/billing-schedules/collection/actions/recover`, with the Manage Errors Using Invoice Error Recovery
  API permission set [Dev guide: actions-obj-recover-billing-schedule] [Dev guide: connect-resources-recover-billing-schedules]. Send one schedule per
  request, as that API page says; the limits page lists 200. If the schedule's invoice is already posted, recovery can be
  refused with `BS_NOT_SELECTED` [Platform behaviour, traced].
- **A log row with only a generic message and an error id** is a failure the platform doesn't classify
  [Platform behaviour, traced]. Look first for synchronous flows and triggers on billing objects and for missing setup data; the id is for Support.
- **Don't overlap runs over the same accounts.** One locked schedule can stop the whole group of schedules
  processed with it [Platform behaviour, traced].

## Grouping and splitting

- **Invoice group type** on each schedule: Default (one invoice per billing account,
  bill-to contact, billing arrangement, currency, payment term, tax engine, legal entity and
  saved payment method), Billing Schedule (its own invoice), or Custom with a key (such as contract
  number, purchase order number, account, legal entity or your own value;
  case-insensitive). The default group is applied first, then the key
  [Help: ind.billing_schedule_invoice_grouping].
- **Billing arrangements** bill one transaction to several accounts by percentage; each
  arrangement line makes a separate invoice. Review the Split Invoices tab before posting,
  voiding or deleting [Help: ind.billing_billing_arrangements] [Help: ind.billing_review_split_invoices]. Repo UI: `Order.RLM_Billing_Arrangement__c`
  [Repo: cumulusci.yml → deploy_post_billing_ui].

## Suspend, resume and catch-up

- **Suspend** from an Account or schedule group. Charges are deferred, not waived; a run
  with a target date on or after the resumption date bills the deferred periods. The
  suspension is judged as of the target date, not the run date
  [Help: ind.billing_suspend_and_resume_overview] [Help: ind.billing_understand_billing_suspensions_and_target_date].
  Measured on a monthly group suspended from 2027-01-01 to 2027-03-01: a run with target 2027-02-01 selected nothing, and one
  with target 2027-03-01 billed January, February and March as three separate lines; once it was posted, the next billing date was 2027-04-01
  [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].
- **A suspension has no reason or fee.** The Suspend Billing action takes the account and the two dates [Dev guide: actions-obj-blng-svc-suspend-billing]; the Connect
  request takes the account or schedule group and the same dates [Dev guide: connect-requests-suspend-billing-entity-input]. Keep the reason on your own record, such
  as the dispute case [inferred]. Charge a suspension fee as a debit memo [Help: ind.billing_debit_memo_explain]. A run bills a memo only with a schedule's invoice, so while the
  whole account is suspended, turn the memo into an invoice by ingestion instead ([payments-and-credits.md](../../billing-payments/references/payments-and-credits.md#from-debit-memo-to-invoice)) [inferred].
  [Open: suspend an account, post a fee memo, run a batch, and read the memo's status]
- **Catch-up bill run** advances next billing date, billed and pending amounts for
  transactions a legacy system already billed. It runs with the Once frequency and needs a
  target date; it creates no invoices, tax, memos, payments or documents
  [Help: ind.billing_catch_up_bill_runs].

## Invoice documents and delivery

- Turn on server-side and batch document generation in Document Generation Settings, then
  Document Generation in Billing Settings; batch is required for PDFs from a run
  [Help: ind.billing_setup_document_generation]. The repo lets Billing default the preview
  and document templates and selects only the email template
  [Repo: cumulusci.yml → deploy_billing_template_id_settings description].
- Generate for a batch, a single invoice, or per billing profile template
  [Help: ind.billing_invoice_document_generation_batch_and_single].
- Email goes after posting and before the due date; preferences resolve billing account,
  then legal entity, then org setting
  [Help: ind.billing_invoice_pdf_document_delivery_through_email] [Help: ind.billing_invoices_email_prerequisites].
  **Limit:** 5,000 a day to Bill To contacts' email addresses. Billing first looks for an enabled customer community
  user on the contact, and email to that user doesn't count [Help: ind.billing_limits]. Size for the peak billing day, or spread the runs [inferred].
- **Which template a PDF uses.** Billing takes the template on the invoice's billing profile, then the one on the
  billing account's default profile, then the org default
  [Help: ind.billing_account_specific_invoice_template_configure]. The profile's field is `BillingAccount.InvoiceDocumentTemplateId`
  (API 66.0 and later) [Dev guide: billling-sforce-api-objects-billingaccount]. `LegalEntity` has an `EmailTemplateId` but no document template field
  [Dev guide: sforce-api-objects-legalentity], so a layout per legal entity needs a billing profile per entity, or a generate call that names
  the template (below).
- Template authoring: `document-generation`.
- **Who can run batch generation.** A billing persona on the Minimum Access profile, or on a
  minimal custom profile, presses **Generate Invoice Documents** and the batch process stays
  `New`; the same user moved to the Standard User profile completes.
  None of the user or object permissions Standard User has over Minimum Access fixed it, in a set
  or on a minimal custom profile, and no permission was found to add. Standard User is the only
  non-admin profile measured to work, but it brings broad CRM permissions unrelated to invoicing
  (Export Reports, Mass Email, Account and Contact create and edit, among others). So keep the
  persona on its minimal profile, where on-demand generation works and batch generation does not
  start; Standard User is not recommended for a billing persona. An
  admin can set a stalled `DocGenerationBatchProcess` to `Canceled`; the run then reads Canceled.
  Batch files are created and owned by the org's admin user and shared to the invoice as Viewer,
  and a Standard User persona opened one [Measured: 2026-11-30, 264 scratch org, Login As persona].
  On-demand generation works on Minimum Access [Measured: 2026-11-26, 264, scratch, Login As
  persona, UI buttons]. That run did not control for an earlier run by an administrator (next bullet). Bisection table and sets:
  [docs/references/revenue-cloud-permissions.md → Billing personas and invoice documents](../../../docs/references/revenue-cloud-permissions.md#billing-personas-and-invoice-documents).
- **A persona's first PDF can be empty.** A Standard User persona's PDF came out as the template frame only, with
  Success status, before any administrator had generated an invoice document on the build, and again after the
  Extract data mapper was edited. Each time its PDF was complete after an administrator had generated one
  [Measured: 2026-11-30, 264 scratch org, Login As persona, on demand, UI button]. Its batch
  PDFs on the new build were empty too, and are taken to be the same case [inferred: batch not re-run]. The cause is not
  known. The tests on invoices, and what is inferred, are in
  [Billing personas and invoice documents](../../../docs/references/revenue-cloud-permissions.md#billing-personas-and-invoice-documents);
  the same symptom on quote documents is in [When the first document is empty](../../document-generation/references/quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty).
  - Workaround, not a fix: after the build, and after a data mapper is saved or redeployed (a redeploy was not measured), an administrator
    generates once from a template that uses the same data mappers and checks that the PDF has its values.
  - If that PDF is full, the persona generates again. If the persona's PDF is still empty or has no addresses, check the
    persona's reads (the "Invoice document data" row in the first of those two references).
  - If the administrator's PDF is empty too, the persona's access is not the reason: generate again later as the administrator.
    This was not seen on invoices. It was seen once on quote documents, which were full 13 hours later [Measured: 2026-11-26,
    264, fresh scratch build]: the row "One-time blank OmniDataTransform documents" of
    [docgen-setup.md](../../../docs/guides/docgen-setup.md) has that case.
  - With Omnistudio User and the OmniStudio license, assigned next to `RLM_Billing_Admin`, this persona's PDF was complete right after
    an edit of the Extract data mapper (same runs as above). For a sales rep on the quote data mappers, in requests through the
    API, the same set did not help [Measured: 2026-12-26, 264, Enterprise scratch build].
- **Fetching an invoice PDF through the API.** [Measured: 2026-10-15, 264, harness build, API 68.0]
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0]
  Re-measure on the release patch in hand; the endpoint and field names are those of the builds named.
  - Posting an invoice attached no PDF, even with invoice PDF generation enabled; generate it.
  - Generate: `POST /services/data/v68.0/revenue/billing/document/actions/generate` with
    `recordId` (the invoice) and `shouldForceRegenerate`. The template resolved on its own; the optional
    `documentTemplateId` overrides it, and must name an active template with usage type `INVOICE`
    [Dev guide: connect-resources-generate-documents] (override not run). The
    response carried the `InvoiceDocument` id and the `DocumentGenerationProcess` id.
  - Poll `DocumentGenerationProcess.Status` until `Success` (`Failure` or `Blocked` is a stop; `Waiting` and
    `InProgress` are waited out, limit about 5 minutes), then read
    `InvoiceDocument.ContentDocumentId` for the file.
  - Download the `ContentVersion` `VersionData` with
    `sf api request rest <path> --stream-to-file <file>`. Without `--stream-to-file` the bytes were
    re-encoded and the file came out larger than the real PDF.
  - Check the file: PDF magic bytes, size equal to `ContentSize`, title equal to the invoice's
    document number. These do not show that the PDF has the invoice's values.
  - Then read the PDF's text and look for the invoice's own values: its document number, the name of an `InvoiceLine` with `Type` =
    `Charge`, and the total. If none of them is there, the PDF is the template frame only: see *A persona's first PDF can be empty*, above.
    Open the file or use a PDF text tool, not a plain search of the file: in two full quote PDFs the text was compressed, and a
    byte search found none of the values [Measured: 2026-12-26, 264, Enterprise scratch build].
  - Which amount is printed as the total depends on the template, so a different amount is not by itself a fault. By the repository's files,
    `RLM_InvoiceTemplate` prints `Invoice.Balance` as its Total
    [Repo: unpackaged/post_docgen/documentTemplates/RLM_InvoiceTemplate_1.dt; unpackaged/post_docgen/omniDataTransforms/BillingDocumentGenerationGetInvoiceDetails_1.rpt-meta.xml].
  - Why the text: a PDF that is the template frame only can pass the three checks. On four saved quote PDFs, two of them the frame
    only, all four passed them (the title was the one the request set). The quote's own values in the text told them apart, 0 of 3
    against 3 of 3. File size alone did not: each empty PDF was smaller than the full one from the same template, but one was larger than
    the full one from the other template [Measured: 2026-12-26, 264, Enterprise scratch build]. [Open: run the
    text check on a full invoice PDF and all the checks on an empty one, and read whether the empty one's title is the document number.]
- **Credit memo PDF.** That API takes invoices only: a credit memo id returned "CreditMemo isn't a supported record ID for
  document generation." What worked, attaching a correct PDF to the memo: a custom document template, and an after-save flow on `CreditMemo`
  (Status = Posted) that creates a `DocumentGenerationProcess` with the values Help gives for invoices
  [Help: ind.billing_invoice_document_generation_process_record], the template's `templateContentVersionId` in the request text
  ([document-generation](../../document-generation/references/template-lifecycle-and-testing.md)), and the credit memo id as both the data mapper input and the reference object
  [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. Two traps:
  - The memo number is still blank in that flow, so don't build the title from it. The document itself showed the number.
  - A template created through the API also needs a `DocumentTemplateContentDoc` row and a Transform data mapper. Without them generation
    failed with "You must specify templateContentVersionId for your Request", even with the id in the request.
  - [Open: does the user who posts the memo need a DocGen permission set? The test user had one]

## Correcting an invoice

Void a posted invoice from the record; it creates a credit memo that mirrors the invoice,
tax is voided or adjusted at the engine and the credit memo status follows the engine
response ([tax.md](tax.md)) [Help: ind.billing_invoices_void]. Limits: void in reverse
chronological order, starting with the most recent invoice; an invoice partly or fully
settled by credit memos, payments or write-offs can't be voided, so correct a settled
invoice with a credit memo or write-off ([payments-and-credits.md](../../billing-payments/references/payments-and-credits.md))
[Help: ind.billing_invoices_void]. Delete is for Draft or Canceled invoices with Billing
Operations User; other statuses need a cloned Billing Admin set with the Delete Invoice and
Invoice Lines permission, and Help warns of data integrity issues
[Help: ind.billing_invoice_delete].

### Void, correct, rebill

[Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build], as an admin with the
Void a Posted Invoice API permission set, which the API needs [Dev guide: connect-resources-void-a-posted-invoice]:

1. **Void newest first, per billing schedule.** The order is checked on each schedule, not across the account: "You can
   void only the most recent invoice on a billing schedule." After voiding the newer invoice the older one could be voided, and each
   void moved the schedule's next billing date back.
2. **Correct the data before generating again.** On the schedule group, a new payment term, billing address, bill-to contact and tax
   treatment all landed on the rebilled invoice. The group's billing account (`BillingAccountId`) can't be edited
   [Dev guide: sforce-api-objects-billingschedulegroup], so this doesn't correct a wrong account. For an amount, amend after the void.
3. **Generate again.** The group correction gave one invoice for both voided periods.

- **Void before a price change.** Void, amend, generate gave one corrected charge plus a zero line. The same amendment without the
  void gave a net-negative invoice and an automatic credit memo, with the original still posted. There the generate
  request had to list only the two amendment schedules: with the original's id included, already billed through that period, the whole call
  was refused ("don't meet the filter criteria").
- **No link to the original.** The rebilled invoice's `ReferenceEntityId` was null; the void's credit memo points to the voided invoice.
- **A wrong Description** can be edited on the posted invoice, with no void.

### Sequential numbers

Gapless numbering for invoices and credit memos is a sequence policy
[Help: ind.billing_sequential_numbering_for_invoices_configure]; the repo creates them
[Repo: tasks/rlm_billing.py].

- **Pattern.** `{SequenceValue}` is required. Static text, `{Date}` and standard, custom or formula fields of the invoice or credit memo
  are optional; field types are text, number, date and text area, and the pattern holds up to 255 characters. After activation the
  pattern, increment and target object can't be edited [Help: ind.billing_sequence_policies_manage]. A lookup such as legal entity isn't a
  listed type. [Open: put a text formula over the legal entity in a pattern and post an invoice]
- **Debit memos have no policy.** The target object is `Invoice` or `CreditMemo` [Dev guide: connect-requests-sequence-policy-input]. If the charge needs a
  sequential number, turn the posted debit memo into an invoice with the Invoice Ingestion API; the invoice is numbered when it is posted,
  if one policy resolves for it [Help: ind.billing_sequence_policies_manage]. The debit memo itself stays outside the sequence.

## What Billing doesn't include

On 264 none of these is built in, and the 264 Help documents none [Platform behaviour, traced]:

- **E-invoicing, or clearing or registering invoices with a tax authority.** Billing creates and posts invoices and gets tax from a tax
  engine. The Billing Account can store tax identifiers for that engine ([tax.md](tax.md)), but nothing sends the invoice
  to an authority. To report invoices, credit memos and debit memos to a government portal or clearance network, connect an e-invoicing
  provider or build an integration that sends each posted document and stores what comes back, such as a registration number or QR code [inferred].
- **Fiscal certification, SAF-T or another statutory audit file.** Produce them from the accounting system of record, fed from Billing's
  invoices, payments and transaction journals [inferred]. A gapless sequence policy covers only the numbering
  ([Sequential numbers](#sequential-numbers)).
- **Accounts payable.** Billing covers receivables: invoices, credit and debit memos, payments received, refunds to customers and
  write-offs. It has no vendor invoices, payables or outgoing vendor payments, so keep those in the ERP.
- **A minimum invoice amount.** No setting holds an invoice back until its total reaches a threshold.

## Billing Forecast: generate and read back

Billing Forecast estimates upcoming invoice charges before invoices exist, before tax and
before credit or debit memos; milestone and usage schedules are excluded
[Help: ind.billing_forecast_schedule]. The Billing Forecast Console (Tableau Next, Data 360)
is out of scope here [Help: ind.billing_forecast_console].

- **Switch.** Setup: Billing Settings, Turn on Billing Forecast [Help: ind.billing_forecast_enable];
  the metadata field is `BillingSettings.enableBillingForecast`, which the repo sets
  [Repo: unpackaged/post_billing/settings/Billing.settings-meta.xml]. Confirm with a
  Settings retrieve of `Billing`.
- **Trigger.** A forecast is a scheduler with job type Forecast. In the UI: Billing Batch
  Schedulers, New Billing Forecast Scheduler, Start run now, a target date (up to 5 years),
  optional Recalculate All Forecast Lines (Once frequency) [Help: ind.billing_forecast_schedule].
  Headless: the invoice-scheduler Connect resource with `jobType` Forecast. The dev guide lists the
  Billing Operations User and Data Pipelines Base User permission sets for that resource
  [Dev guide: connect-resources-create-an-invoice-scheduler]. For **invoice** jobs Billing Operations User alone was enough
  ([measured](scheduler-and-invoice-measured.md#permissions-for-schedulers)).
  [Open: run a Forecast job as a user without Data Pipelines Base User]
  `BillingBatchScheduler` itself has no `create()`
  [Dev guide: sforce_api_objects_billingbatchscheduler].
- **Read back.** `BillingForecast` rows (one per schedule and billing period
  [inferred]; see the measured block below),
  `InvoiceBatchRun` (JobType Forecast, `TotalForecastLines`, `TotalForecastedAmount`) and
  `BillingSchedule.ForecastStatus` (`PendingForecast`, `Processing`, `Forecasted`, `Error`)
  [Dev guide: sforce_api_objects_billingforecast] [Dev guide: sforce_api_objects_invoicebatchrun] [Dev guide: sforce_api_objects_billingschedule]. `TotalForecastedAmount` is blank when a run
  processes several currencies [Dev guide: sforce_api_objects_invoicebatchrun]. Reading
  `BillingForecast` needs the Billing license and Billing Admin
  [Dev guide: sforce_api_objects_billingforecast].
- **Do not overlap** a forecast run with an invoice run, another forecast run or a catch-up
  run: overlapping runs can give inaccurate forecast data. Generating invoices while a
  forecast run is in progress is allowed [Help: ind.billing_forecast_schedule]. The same
  paragraph also says not to run an invoice batch run meanwhile, so read "generate" as
  on-demand generation [inferred].

```bash
# shouldRecalculateAllForecastLn true overwrites existing forecast rows (full refresh);
# false is the faster incremental run over PendingForecast schedules (unchecked by default
# in the UI [Help: ind.billing_forecast_schedule]; the API default was not found in the
# dev guide [inferred], so set it explicitly).
cat > forecast.json <<'JSON'
{"schedulerName":"<unique name>","jobType":"Forecast","status":"Active",
 "frequencyCadence":"Once","frequencyCadenceOptions":{"shouldStartRunImmediately":true},
 "targetDate":"<YYYY-MM-DD>","filterCriteria":[],"shouldRecalculateAllForecastLn":true}
JSON
sf api request rest /services/data/v68.0/commerce/invoicing/invoice-schedulers \
  -X POST -b @forecast.json --target-org <sf-alias>
```

Read back with one `sf data query --target-org <sf-alias> -q "<SOQL>"` call per query
(an empty result from the first query means no forecast run has happened yet; the POST
above creates the data). The first query lists every Forecast run, newest last. A
Completed non-recalculate run with 0 lines found nothing `PendingForecast` to forecast
[inferred]; check Status before reading 0 lines as success.

```sql
SELECT Id, Status, JobType, CreatedDate, TotalForecastLines, TotalForecastedAmount, BillingBatchSchedulerId FROM InvoiceBatchRun WHERE JobType = 'Forecast' ORDER BY CreatedDate
SELECT Name, BillingSchedule.BillingScheduleNumber, BillingSchedule.BillingPeriodAmount, Category, BillingTermUnit, BillingPeriodStartDate, BillingPeriodEndDate, ChargeAmount, InvoiceBatchRunId FROM BillingForecast ORDER BY Name
SELECT BillingScheduleNumber, ForecastStatus, LastForecastRunTargetDate FROM BillingSchedule ORDER BY BillingScheduleNumber
```

Match each `BillingForecast.InvoiceBatchRunId` to a run from the first query; that is the
way to link a schedule to its run (see the measured block for `ForecastBatchRunId`).
Schedules created after the run should show `PendingForecast` until a later run whose
filters include them picks them up [inferred]. The third query lists every schedule in the
org, including milestone and usage ones that Help excludes from forecasting. The forecast
object and field names come from the dev-guide object pages cited above; the data-model
skill does not cover them yet.

[Measured: 2026-11-25, 264, fresh ent-sb0 build, API 68.0, default flags]. One observation:

- The setting read back `true` in a Settings retrieve of `Billing`.
- The org held three billing schedules (Type LineItemCharge, Category Original, Year term,
  BillingMethod OrderAmount, 2026-11-24 to 2027-11-23; amounts 20000, 450, 450), all
  `ForecastStatus = PendingForecast`, and no `BillingForecast` rows.
- The POST above (target date 2027-12-31; no `startDate`, `preferredTime`, `invoiceStatus` or `invoiceDate`,
  which the dev guide marks Required but its forecast example
  [Dev guide: connect_requests_batch_invoice_scheduler_input] also omits) returned `{"billingBatchScheduler":{"id":...}}`
  and nothing else. Within one minute the scheduler was `Inactive` (a Once run is spent [inferred]), and
  one `InvoiceBatchRun` (JobType Forecast, Status `Completed`) had `TotalForecastLines` 3 and
  `TotalForecastedAmount` 20900.
- `BillingForecast` had three rows (Category Original, Year, 2026-11-24 to 2027-11-23,
  `ChargeAmount` 450, 450, 20000 for BS-000000002, -003, -001), one per schedule, equal to the schedules' amounts
  (annual term, one period). All three schedules became `Forecasted` with
  `LastForecastRunTargetDate` 2027-12-31.
- A second run with `shouldRecalculateAllForecastLn` false completed with 0 lines and
  0 amount, and no rows were added: it skipped schedules already `Forecasted` [inferred], consistent with Help's
  incremental behaviour [Help: ind.billing_forecast_schedule]. Not measured: a
  non-recalculate run over `PendingForecast` schedules, and a recalculate run over
  schedules already `Forecasted` (the first run used recalculate, over `PendingForecast`).
- A later read-only query of the same org also returned two schedules created after the run
  (BS-000000004 and -005) still `PendingForecast` with null `LastForecastRunTargetDate`, and
  `ForecastBatchRunId` null even on the three `Forecasted` schedules, which differs from
  the dev guide's description of that field as the forecast run reference [Dev guide: sforce_api_objects_billingschedule].
- Not measured: multi-period or ramped schedules, amended or canceled schedules, run
  duration beyond "under a minute", the UI path, the Console, and a non-admin user.

## Read-backs

```sql
SELECT Id, ReferenceEntityId, BillingPeriodAmount, BilledAmount, NextBillingDate FROM BillingSchedule
SELECT Id, Status, Balance, InvoiceBatchRunId FROM Invoice
SELECT InvoiceId, BillingScheduleId, HasMultipleItems, ChargeAmount, TaxProcessingStatus FROM InvoiceLine
SELECT InvoiceLineId, BillingScheduleId, Amount, BillingPeriodStartDate, BillingPeriodEndDate FROM BillingPeriodItem
SELECT Id, BillingBatchSchedulerId FROM InvoiceBatchRun
```

Confirm each invoice run (scheduled or on demand; catch-up and forecast runs create no invoices and
have their own checks in [SKILL.md](../SKILL.md) → *Org read-back*): invoices exist for the expected
schedules only, none stuck in a `... In Progress` status, schedules' next billing date moved once
the invoice is posted (a Draft leaves it unchanged), and no duplicate schedules per
order product (a second active flow). A merged line (`HasMultipleItems` true) has no
`BillingScheduleId`; read its schedules from `BillingPeriodItem`. Counts and timings: not measured.
