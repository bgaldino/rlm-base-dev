# Billing Payments — Payments, Refunds, Memos and Write-offs

Read this when configuring payment collection, application rules, refunds, credit or debit
memos or write-offs. Collections (plans, promises to pay, dunning, late fees, disputes) is its own
skill: [collections](../../collections/SKILL.md). Parent: [SKILL.md](../SKILL.md). A read of Help and the dev
guide, except where a passage carries a dated `[Measured: ...]` tag.

Licensing: Salesforce Payments (native or bring-your-own gateways) is part of the Revenue
Cloud Billing license with a cost-per-transaction model, and orgs licensed on or before
July 2025 must ask to add it [Help: ind.billing_payments]. Collections licensing (Billing
Advanced, Marketing Cloud Growth for dunning emails) is in
[collections](../../collections/references/permissions-and-personas.md) and
[collections](../../collections/references/setup-and-operate.md) (Setup, step 6).
Confirm licensing before promising.

## Contents

- [Billing Settings that change behavior](#billing-settings-that-change-behavior)
- [Collect payments](#collect-payments)
- [Payment runs](#payment-runs)
- [Saved payment methods](#saved-payment-methods)
- [Level 2 and Level 3 card data](#level-2-and-level-3-card-data)
- [Lockbox and bank reconciliation](#lockbox-and-bank-reconciliation)
- [Application rules](#application-rules)
- [Measured: Line Level application](#measured-line-level-application)
- [Measured: unapply](#measured-unapply)
- [Measured: rule-based application](#measured-rule-based-application)
- [Find unapplied payments](#find-unapplied-payments)
- [Audit a change of account on a payment](#audit-a-change-of-account-on-a-payment)
- [Credit memos](#credit-memos)
- [Debit memos](#debit-memos)
- [Refunds](#refunds)
- [Write-off, disputes, collections](#write-off-disputes-collections)
- [Read-backs](#read-backs)

## Billing Settings that change behavior

From Setup, Billing Settings [Help: ind.billing_setup_payments_configure] [Help: ind.billing_setup_credit_memo_features_enable]:

- Create Payment Schedules and Payment Schedule Items: automatic, for posted invoices.
  Otherwise create them by hand [Help: ind.billing_payment_schedules_and_payment_schedule_items].
  Of the six `Billing.settings-meta.xml` files, only two set
  `enablePaymentSchedulesAndItemsCreation`: `unpackaged/pre/2_settings`
  sets it false and `unpackaged/post_billing/settings` sets
  it true. No repo file creates a payment schedule treatment or sets its Grouping Source
  [Repo: unpackaged/pre/2_settings/Billing.settings-meta.xml;
  unpackaged/post_billing/settings/Billing.settings-meta.xml].

  Help says: the first time the setting is turned on it creates four default records, Default
  Payment Schedule Policy, Default Payment Schedule Treatment, Default Payment Schedule
  Treatment Detail and Default Payment Schedule Distribution Method
  [Help: ind.billing_setup_payment_schedules_and_payment_schedule_items_enable]; each posted
  invoice then gets a single payment schedule for its whole balance
  [Help: ind.billing_setup_payment_schedules_and_payment_schedule_items_enable]; Grouping
  Source defaults to Invoice, and one account's invoices are grouped into one schedule under
  Grouping Source Account when their due dates fall within the Due Date Window and their
  currency and payment method match [Help: ind.billing_payments_consolidate_invoices].

  Measured on 2026-11-24: the Default Payment Schedule Treatment read Grouping Source
  **Account** and a blank Due Date Window. Two invoices posted for one account with the same due
  date (currency and payment method not recorded) produced one Draft payment schedule, which
  both invoices point to through `PaymentScheduleId`. A second payment schedule with
  `ReferenceEntityId` set to one of those invoices was refused (error
  `INVALID_FIELD_FOR_INSERT_UPDATE`, "We can't create this Payment Schedule because its invoice
  is associated with another Payment Schedule that's in Draft or Open status.").
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0] [Open: turn the setting on in a fresh 264 ent-sb0 org with no post_billing deploy and read the Default Payment Schedule Treatment's Grouping Source] [Open: post two invoices for one account with the same due date under Grouping Source Invoice and count the schedules] [Open: under Grouping Source Account, post two invoices whose due dates are N days apart, once under a Due Date Window ≥ N and once under one < N, and count the schedules] [Open: under Grouping Source Account, post two invoices with the same due date and different currencies, then two with different payment methods, and count the schedules] [Open: cancel the automatic Draft schedule, then create one referencing an invoice]
  Whether that schedule starts Draft or Open: [Payment runs](#payment-runs) → *Which payment method*.
- Retry Failed Payments: needs a default payment retry rule set
  [Help: ind.billing_setup_payment_retry_rules].
- Application of Payments to Posted Invoices: standalone processed payments apply during
  an invoice run.
- Issue Refunds and Settle Balances: automatic refund when a fully settled invoice is
  amended or canceled.
- Conversion of Negative Invoice Lines to Credit Memo Lines, and application of the
  converted memos to the invoice.
- Apply Credits to Posted Invoices: automatic application of available credit balances,
  with the default flow used to apply the credit memo to invoices.
- Credit, Payment and Refund Application Level: **Line Level** (default) or **Header
  Level**. Decide this early [inferred]: it changes where balances live and how header tax works
  ([tax.md](../../billing-operations/references/tax.md)) [Help: ind.billing_setup_header_tax_enable].
- Rule-Based Credit and Payment Application, with an order and rules (below).
- Level 2 and Level 3 data support ([below](#level-2-and-level-3-card-data)), Share Payment Accounts.

## Collect payments

- **Gateway.** Native or third-party (bring your own); saved payment methods per account,
  with a default; externally tokenized methods can be migrated in
  [Help: ind.billing_setup_third_party_payments] [Help: ind.billing_saved_payment_methods] [Help: ind.billing_migrate_saved_payment_methods].
- **Process.** Payment batch runs process payment schedule items through a payment
  scheduler (Billing Batch Schedulers, New Payment Scheduler) and apply the result at the
  application level [Help: ind.billing_payment_runs_schedule]. Ad hoc: Payment Sale,
  Authorization, Capture, Authorization Reversal and Tokenize Payment Method APIs
  [Help: ind.billing_payments_apis].
- **Consolidation.** Posted invoices of one account can share one payment schedule and
  item, which cuts gateway calls and fees [Help: ind.billing_payments_consolidate_invoices].
- **Retries.** A retry rule set holds the default behavior, rules override by error
  category, gateway and raw error code; intervals are Fixed or Staggered; a fixed interval has a
  maximum number of attempts [Help: ind.billing_retry_failed_payments] [Help: ind.billing_setup_payment_retry_rules].
- **Reconciliation.** Document AI extracts payment advice and matches it against bank
  proofs, with its own Data 360 setup: [Lockbox and bank reconciliation](#lockbox-and-bank-reconciliation).
- Pay Now links let a customer pay as a guest and save the method
  [Help: ind.billing_generate_pay_now_payment_links_for_business_accounts]. The
  self-service portal exists [Help: ind.billing_self_service_portal]. The 264 Aura Self-Service
  Billing Portal template already carries Posted Invoices, Invoice Line Viewer, Payment Sheet and
  Payment Confirmation; the 264 "LWR components" are the same components, now also offered on
  LWR sites. A portal user needs the `BillingAdvancedExpCloudUserPsl` license before the
  `BillingExperienceCloudUser` permission set, a Customer Community Plus user needs an account
  owner with a role, and Payment Sheet renders nothing until the site has a merchant account.
  `prepare_billing_portal` builds the site and, with `billing_portal_deploy`, `qb`, `tax` and
  `sample_data` on and `refresh` off, one sample user; see
  `unpackaged/post_billing_portal/README.md` [Measured: 2026-11-29, 264, fresh scratch].
- **Several invoices in one portal payment.** The portal pays from an invoice's own page
  [Help: ind.billing_self_service_portal_pay_invoices]; the payment sheet takes one invoice and charges its balance
  [Platform behaviour, traced]. To collect several at once from the back office, use *Consolidation* above. [Open: take
  one payment for the total of two invoices with a Pay Now link, apply it to both, and read both balances]

## Payment runs

A run takes payment schedule items that are Ready for Processing on Open schedules, creates one `Payment` for each item it
processes, and applies it at the application level; at line level the invoice line with the highest balance is paid first
[Help: ind.billing_payment_batch_run_overview]. [Open: run a consolidated item that covers two invoices, and read one
payment, an application row per invoice and both balances at zero]

**What a run charges when the invoice was paid some other way.** Applying a manual payment to the invoice left its items Ready for
Processing [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build], and again on three more invoices [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. What the next
run then did depended on what the schedule points to [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]:

| Item | Result of the run |
|---|---|
| Its invoice is fully settled (schedule references the invoice, or is the invoice's automatic one) | Canceled, with a revenue transaction error log |
| Its invoice is partly paid (300 item, 100 already paid) | Charged the 200 left |
| Promise item on a schedule that references a collection plan | Charged the full 300, also when every invoice on the plan was settled |

- The amounts are what the run sent to a test gateway adapter that declined every charge, so the charged items ended Failed. No
  money moved.
- **Help differs on the second row**: its status table says the item is Canceled when the invoice balance is less than the
  schedule line [Help: ind.billing_payment_batch_run_overview].
- So a promise recorded against a plan can collect twice [inferred]. Cancel its open items when the customer pays, by hand or with a
  record-triggered flow on `Invoice` (after update, posted, balance reaching zero). Such a flow canceled an item that
  references the invoice, and the plan's Ready and Draft items once all its invoices were settled. It could not reach the
  invoice's automatic schedule: a reference to `Invoice.PaymentScheduleId` in the flow is refused [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

**Failed items.** Read the error logs on the run and the schedule. To try again by hand, cancel the failed item, create a new one with the same details and
run again [Help: ind.billing_payment_batch_run_overview], or use *Retries* above.

**Which payment method.** Automatic schedules collect with the account's default saved payment method; for schedules you create by
hand, the most recently created saved method is used [Help: ind.billing_payment_batch_run_overview]. On a manual item, set `PaymentMethodId` yourself
so a newly added card doesn't change who pays with what [inferred].

- An invoice posted before the account had a saved method got a Draft schedule with a Draft item, which a run doesn't take. One posted
  after got an Open schedule with a Ready item that holds the saved method and no matching value [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. A run without
  criteria would charge that second item [inferred].
- An item on an invoice's schedule refuses a `CardPaymentMethod` id ("Card payment methods aren't supported. Specify a
  saved payment method.") and accepts a `SavedPaymentMethod` of type card [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

**Route items to different runs with a matching value.** A payment scheduler filters on one field only,
`PaymentScheduleItem.PaymentRunMatchingValue`, with `Equals`, `InList` or `NotEquals`
[Dev guide: connect-requests-payment-run-batch-filter-criteria-input]. With no criteria it takes every item whose target
date is on or before the run date [Help: ind.billing_payment_runs_schedule].

- **Add the values first.** The picklist ships empty. Retrieve the standard value set `PaymentRunBatch`, append your values and deploy
  it [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **Stamp the value on insert.** The treatment detail's value is one for all automatic items, since the treatment selection is always the
  default [Help: ind.billing_setup_payment_schedules_and_payment_schedule_items_enable]. To vary it, for example by amount or method, use a
  before-save record-triggered flow on create of `PaymentScheduleItem`. It fired on items made by hand and on items the platform made when an
  invoice was posted. On the platform's items `PaymentMethodId` is still empty at that point, so fall back to the schedule's
  `DefaultPaymentMethodId`. The matching value and amount of a Ready item can't be edited afterwards [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **Result.** A scheduler filtered on one value filtered, processed and applied 2 items (400 and 300) through a test gateway adapter with
  no real callout. The items with another value or none stayed Ready [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- [Open: set a value on the treatment detail as well, post an invoice, and read whether it overwrites the flow's stamp]

**Payment method sets** carry no amount limit: the set and its rows have no amount field [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. A flow decision on the link amount picked the intended set, but creating the
`PaymentLink` failed (`UNKNOWN_EXCEPTION`) on that org, which had no Salesforce Payments merchant or Pay Now store, so the pay page
is not measured [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

## Saved payment methods

- **Set the default** while creating the method; Help offers that for a native gateway's method, optionally
  [Help: ind.billing_saved_payment_methods]. Customers can add, view, delete and set a default themselves with the Saved Payment
  Methods component, on LWR sites [Help: ind.billing_self_service_lwr_components] and on Aura sites
  [Help: release-notes.rn_billing_saved_payment_method_aura_component].
- **Change the default later.** `SavedPaymentMethod.IsDefault` can be set only on create. To change it, call
  `PATCH /services/data/v68.0/payments/merchant-accounts/{merchantAccountId}/saved-payment-methods/{savedPaymentMethodId}?effectiveAccountId={accountId}`
  with `{"markAsDefault": true}`, which also clears the old default [Platform behaviour, traced]. [Open: call it on an account with two
  saved methods and read `IsDefault` on both]
- **Tokens stay with their gateway.** A saved method holds the token its gateway issued and requires a `MerchantAccountId`. The Billing
  Checkout API created a method from a made-up token and passed it to a third-party adapter's Sale request; the adapter was a mock, with no callout
  [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]. [Open: import a method as in *Gateway* above, then charge it in a payment run].
  That import brings in tokens a gateway already issued; don't expect it to make one gateway's token work on another [inferred].

## Level 2 and Level 3 card data

With Level 2 and Level 3 data support on, Billing sends line detail to the native gateways, Stripe and Adyen, by itself, from a
fixed mapping of invoice, line and legal entity fields. A third-party gateway gets it through its Apex adapter, which can map other
fields [Help: ind.billing_send_l2_l3_data].

- Every line needs a description, unit price, quantity and amount.
- Stripe: an invoice with more than 200 lines sends Level 2 data only, and the payment still goes through. Adyen has no such limit.
- Check what was sent in the payment gateway log.

[Help: ind.billing_send_l2_l3_data_process] Not measured.

## Lockbox and bank reconciliation

Payment reconciliation reads payment advice (lockbox files, documents, emails) and bank payment proofs, and matches them to each other and to open
invoices [Help: ind.billing_payment_reconciliation]. It proposes matches; it doesn't record or apply cash. Not measured.

- **Setup** [Help: ind.billing_payment_reconciliation_setup]: the Billing Admin and Data Cloud Architect permission sets, Data 360 connected,
  Document AI, a custom batch data transform that turns the extracted text and numbers into the currency and date types reconciliation needs,
  a vector search index on Account, an Ingestion API connector, and the Payment Reconciliation data kit. The repo configures none
  of it ([known limitations](../../../docs/guides/known-limitations-264.md)).
- **Run** two more data transforms, `PaymentAdvicePaymentProofReconciliation` (advice to proof) and `PaymentAdviceInvoiceReconciliation` (advice
  to open invoices with a balance), from the Data Transforms tab or by API [Help: ind.billing_payment_reconciliation_run].
- **What counts as a match.** The currency code must agree first. Then the payer is scored against accounts, an amount within 2% matches,
  and a date within 5 days matches. A short payment is recorded as a deduction with its code, such as `EARLYPAY`
  [Help: ind.billing_payment_reconciliation_match_evaluation].
- **After the match.** The results are Payment Advice Reconciliation and Payment Advice Invoice Reconciliation records with review status Pending.
  Creating and applying the payment after a confirmed match is custom logic [Help: ind.billing_payment_reconciliation_match_evaluation]:
  create the `Payment`, then apply it as in *Measured: Line Level application* or by [rule](#measured-rule-based-application) [inferred].

## Application rules

How a payment or credit memo settles an invoice, when more than one invoice is
open [Help: ind.billing_setup_credit_memos_payments_application_rules]:

- **Order**: Payments First (default) or credits first.
- **Rules**, in the sequence you select: Match ID (the invoice referenced on the credit
  memo or payment), Match Balance (invoice with the same balance), Prioritize Oldest
  Invoices, Prioritize Highest Balance Invoices. Beyond 2,000 invoices only the first rule
  applies. If both Rule-Based Credit and Payment Application and Apply Credits to Posted
  Invoices are on, the rule-based feature wins.
- Match ID ignores a payment's referenced invoice that is Draft, has zero balance, or
  differs in legal entity, account or currency, and falls to the next rule
  [Help: ind.billing_rules_based_credits_payments_application].
- **Same currency only.** A payment run applies payments only to invoices of the same currency
  [Help: ind.billing_payment_batch_run_overview], and in a multi-currency org the apply call refuses a mismatch
  [Platform behaviour, traced]. For a customer who pays in another currency, convert outside Billing and record the payment in the
  invoice's currency at the converted amount. Keep the received amount, currency and rate in custom fields on the payment, and book any
  difference outside Billing [inferred].

**Settings code.** The value is stored coded: the build deploys `ruleBasedCrAndPymtAppln` =
`{"first":"Payments","rules":["EA","OI","HI"]}` (the metadata has no separate enable element)
[Repo: unpackaged/post_billing_id_settings/settings/Billing.settings-meta.xml]
[Repo: skills/txn-data-harness/references/contracts-billing-settlement.md]. The response's `appliedRules`
named Match Balance and Prioritize Oldest Invoices
[Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]. That EA is Match Balance and OI is
Prioritize Oldest Invoices [inferred: from the codes and their order; the response carries names, not codes],
and HI is Prioritize Highest Balance Invoices [inferred: from the codes and their order; no call reported a third rule]. The code for Match ID was
not seen. Endpoint behavior:
*Measured: rule-based application* below.

Decision: choose Match ID when customers pay with a reference, Match Balance or oldest
otherwise. Ask what the customer's finance team expects for unreferenced cash
[inferred].

## Measured: Line Level application

What the APIs did with Credit, Payment and Refund Application Level set to Line Level. Each was
observed on the build(s) its tags name, so re-measure on the release patch in hand before relying on it; error text
and object names may change between patches. Header Level was measured later, by the harness
[Repo: skills/txn-data-harness/references/contracts-billing-settlement.md → Header Level].
[Measured: 2026-10-15, 264, harness build, API 68.0, Line Level]
[Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0, Line Level] Details first recorded on 2026-11-24 carry their own tag.

- **Apply a payment.** `POST /services/data/v68.0/commerce/billing/payments/{id}/actions/apply` with an invoice id
  as `appliedToId` failed (error `INVALID_FIELD`, "Specify an InvoiceLineId as the appliedToId
  because the Credit Application Level is Invoice Line."; the error code was first recorded
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0]). With an invoice line id the call created a
  `PaymentLineInvoiceLine` (Type Applied) and no `PaymentLineInvoice`.
- **Credit an invoice.** `POST /services/data/v68.0/commerce/invoicing/invoices/{id}/actions/credit` on a posted
  invoice, copying from the invoice lines, created a `CreditMemoLineInvoiceLine` and no
  `CreditMemoInvApplication`.
- **Balance and test payments.** `Invoice.Balance` rolled up as invoice amount minus applied
  credits minus applied payments (250 less a 50 credit and a 100 payment left 100). A payment
  could be created directly as a record (`Amount`, `Status` Processed, `Type` Sale,
  `ProcessingMode` External, `AccountId`) with no gateway.
- **Payment Schedule Item.** One, on a Payment Schedule with no reference entity, could not
  request more than its payment's balance (error `INVALID_OPERATION`, "The payment balance
  can't be less than requested amount on the Payment Schedule Item. Provide a payment with
  sufficient balance."). A request equal to the balance was accepted. The schedule without a
  reference entity, the error code, the text after "requested amount" and the equal request
  were first recorded
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0].
- **The shipped Apply Payment flow.** The Apply Payment quick action launches the flow
  `RLM_Apply_Payments_on_Invoice`, which calls the subflow `RLM_Apply_Payment_To_Invoice_Lines`.
  The subflow spreads a payment over the invoice's open lines in record Id order, capped at the
  smaller of the payment's balance and the invoice's balance. Copies ship in the
  billing and collections bundles. [Repo: unpackaged/post_billing/, unpackaged/post_collections/] On the 2026-10-15 harness build the subflow spread a
  payment over a three-line invoice with no header-level rows. [Measured: 2026-10-15, 264,
  harness build, API 68.0, Line Level] Called directly
  (`/services/data/v68.0/actions/custom/flow/RLM_Apply_Payment_To_Invoice_Lines`, inputs
  `paymentId`, `invoiceId`), the subflow applied a 1,000 payment to lines of 250, 250 and 1,200 as 250,
  250 and 500. A second 1,000 payment on the remaining 700 applied 700 and reported
  `unappliedAmount` 0, while the payment kept a balance of 300.
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org, API 68.0] That output is what was left
  of the capped amount when the lines ran out of balance, not the payment's remaining balance
  [Repo: unpackaged/post_billing/flows/RLM_Apply_Payment_To_Invoice_Lines.flow-meta.xml].

Read-back after any of these: query the line-level junction (`PaymentLineInvoiceLine`,
`CreditMemoLineInvoiceLine`) and confirm the header-level one (`PaymentLineInvoice`,
`CreditMemoInvApplication`) is empty. Rows in the wrong one mean the org is at the other level.

## Measured: unapply

The first measurement was by the harness
[Repo: skills/txn-data-harness/references/contracts-billing-settlement.md → Unapply]; the tags below say
which run showed each fact. Header Level unapply is in the same file → Header Level. Reapplying with
the explicit apply action after an unapply, and voiding a credit memo, were not measured.

- **Endpoints.** `POST /services/data/v68.0/commerce/billing/payments/{PaymentId}/paymentlines/{PaymentLineInvoiceLine Id}/actions/unapply`
  (body `{"comments": ...}`) and
  `POST /services/data/v68.0/commerce/invoicing/credit-memo-line-invoice-line/{CreditMemoLineInvoiceLine Id}/actions/unapply`
  (body `{}`). [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]
- **Synchronous and whole-row.** Rows and rollups had changed when the call returned; neither body
  takes an amount. [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]
- **Rows.** The original row stays `Type` Applied with `Amount` unchanged and `UnappliedStatus` set
  to Yes. A new row is added: `Type` Unapplied, the same `Amount`, line and source, `UnappliedStatus`
  NA, and `RelatedPaymentLineInvcLineId` or `RelatedCrMemoLineInvcLineId` naming the original. Read
  back by filtering on those Related fields; do not read the Applied row alone as still in force.
  [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]
- **Balances.** Invoice, line, payment and credit memo balances return to what they were before the
  application, and `Invoice.SettlementLevel` goes back to null when nothing remains applied.
  [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0] Repeated on a run with invoice 300, credit 30 and a payment of 135 applied as two
  line rows (100 and 35): all three rows unapplied, the invoice `Balance` returned to 300 and
  `SettlementLevel` to null. [Measured: 2026-11-27, 264, fresh scratch build, API 68.0, Line Level]
- **Twice, and either order.** A second unapply of the same row is HTTP 400
  `INVALID_FIELD_FOR_INSERT_UPDATE` and writes nothing; the credit or the payment can be unapplied
  first. [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]
- **The freed balances do not stay open.** The account's next posted invoice absorbed both the freed
  payment and the memo. [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]

The harness wraps this as `cli unapply` (`txn-data-harness`).

## Measured: rule-based application

`POST /services/data/v68.0/revenue/billing/transactions/actions/apply` with
`{"accountId": ..., optional "targetDate": "YYYY-MM-DD"}`.

- **Synchronous.** The response carries `appliedRules` (Help names, not the settings codes),
  `isSuccess` and `rulesApplicationSummary` (`areAllInvoicesConsidered`, `fetchedCreditMemosCount`,
  `fetchedPaymentsCount`, `totalCreditMemoApplications`, `totalPaymentApplications`). The rows are
  ordinary line-level rows. [Measured: 2026-11-26, 264, scratch, Line Level, API 68.0]
- **Match Balance first.** A payment equal to an open candidate's balance went to that invoice with
  `appliedRules` Match Balance alone. An unmatched payment reported Match Balance then Prioritize
  Oldest Invoices. [Measured: 2026-11-26, 264, scratch, Line Level, API 68.0]
- **Candidates.** Without `targetDate` only invoices posted that UTC day were candidates (inferred
  from calls on one day, not repeated):
  two invoices posted the previous day that matched a payment's balance exactly were skipped, and
  passing their date made them match. [Measured: 2026-11-26, 264, scratch, Line Level, API 68.0]
  The dev guide says `targetDate` selects invoices posted on or after it [Dev guide: connect-resources-rules-application].
- **Nothing open** gives `isSuccess` true, `appliedRules` empty and every count 0. **Nothing
  eligible** (an open payment and a `targetDate` after every invoice) gives `isSuccess` false with
  "We couldn't find eligible invoices to apply rules-based credits and payments" under `errors`, no
  `errorCode`, and a 2xx status, so check `isSuccess`, not the HTTP status. [Measured: 2026-11-26,
  264, scratch, API 68.0]
- **Where an unmatched payment lands is not settled.** Each went to the highest-balance candidate
  posted that day, earliest created among equals, not to the run's own invoice
  [Measured: 2026-11-26, 264, scratch org, Line Level, API 68.0]. On
  2026-11-27 a payment of 135, one of 20 and a credit of 30 (open after an unapply) with seven
  invoices all posted the same UTC day reported Match Balance and Prioritize Oldest Invoices, and all
  three applications went to the invoice (300) the run's own payment and credit had been applied to
  before the unapply, not to the oldest (250 each) or the highest balance (500 each).
  [Measured: 2026-11-27, 264, fresh scratch build, API 68.0, Line Level] Whether the rule order, the
  prior application or record order decided it: [Open: repeat with invoices posted on different UTC
  days, and with no prior application].
- **Post-time absorption.** Help's worked example has the rules run when invoices post; whether the
  absorption measured at posting follows them: [Open: post an invoice with an open payment and
  compare to a rule-based call on the same data].
- Not measured: ties on Match Balance, Credits First, Match ID, a credit memo alone, more than
  2,000 invoices. At Header Level the harness measured the rule-based call writing header rows only
  [Repo: skills/txn-data-harness/references/contracts-billing-settlement.md → Header Level].

The harness wraps this as `cli apply-rules` (`txn-data-harness`).

## Find unapplied payments

`Payment.Balance` is what is left to apply. `TotalUnapplied` is not: it is the gross amount that was applied and then reversed. A payment
of 1,000 with 400 applied and unapplied read `TotalApplied` 400, `TotalUnapplied` 400, `Balance` 1,000 [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

- **List views** (through the UI API) refused `Balance`, `TotalApplied` and `TotalUnapplied` as columns ("Invalid display columns") and `Balance` as a filter
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **What works** [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]: a custom report type on Payment (no standard one was there)
  with a filter `Balance` greater than 0, which returned the open payments and left out the fully applied one; SOQL; and `Balance` in the
  account's Payments related list. The report type refused `PaymentNumber` as a column.

## Audit a change of account on a payment

`Payment` has no field history, and it can't start a record-triggered flow ("A flow can't be triggered by Payment records") or an
Apex trigger ("SObject type does not allow triggers: Payment"). `PaymentLineInvoice` does have history [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].

- **Feed tracking works.** With feeds enabled on `Payment` and tracking on `AccountId`, each change of account through REST, Apex and a flow
  wrote one tracked change with the old and new value, the user and the time; an edit of `Comments` wrote none
  [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. A change on the record page did the same
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **It can be deleted.** An admin deleted an entry and no trace was left. A before-delete Apex trigger on `FeedItem` blocked that
  [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. How long entries are kept was not measured.
- **It has no reason.** For one, reassign payments through an autolaunched flow that also writes a custom log record. That worked, but it
  covers only the changes made through the flow [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].

## Credit memos

- Reduce an invoice after an amendment or cancellation: negative invoice lines convert to
  credit memo lines when posted
  [Help: ind.billing_setup_negative_invoice_lines_conversion_to_credit_memo_lines].
- Credit specific invoice lines: Create and Apply Credit Memo on a posted invoice
  [Help: ind.billing_create_and_apply_credit_memos].
- Credit with no invoice yet: standalone credit memo, then apply
  [Help: ind.billing_credit_memos_standalone_user_interface_create].
- Cancel a posted credit: void an unapplied posted memo. Unstick a Pending or Error memo:
  recover it [Help: ind.billing_credit_memos_void_recover].

Credit amounts are 0 up to the line balance; tax is
automatic from the credit amount, a typed credit tax amount, or none
[Help: ind.billing_create_and_apply_credit_memos]. Voiding a posted credit memo creates
a posted debit memo to offset it for the ledger and carries tax detail
[Help: ind.billing_credit_memos_void_recover]. APIs and flow actions cover create standalone,
create and apply, apply and unapply (header and line level) and convert negative invoice
lines to a posted credit memo
[Help: ind.billing_credit_memos_apis_and_actions]. What an amendment's credit amounts
are: `asset-lifecycle-changes` and `rlm-business-apis` → `backdated-asset-lifecycle.md`.

**Crediting one tax line (one jurisdiction).** The Create and Apply Credit Memo action takes a Credit Tax
Amount when Enable tax calculation is deselected
[Help: ind.billing_create_and_apply_credit_memos]; it appears to take one per invoice line, so it cannot
target one tax line [inferred]. The Credit Invoice input goes further. A line input takes `taxStrategy`
`ManualOverride` and a `taxes` list of the tax lines to create
[Dev guide: connect-requests-credit-invoice-line-input]. The line input also has `isTaxOnlyCredit`, which
credits the tax without the charge [Dev guide: connect-requests-credit-invoice-line-input]
[Dev guide: apex-connectapi-input-credit-invoice-invoice-line]. So an invocable behind a screen flow could
credit one jurisdiction's tax line [inferred]. The platform writes one credit tax line per `taxes`
entry. On the Credit Invoice path, a tax-only line sets the charge credit to 0 itself. On the standalone
credit path, `isTaxOnlyCredit` with `ManualOverride` is rejected unless the credit amount is 0
[Platform behaviour, traced]. The manual tax line is not linked back to the original invoice tax line, so
report by tax name or code [inferred]. [Open: credit one tax line of a posted invoice through the Credit
Invoice API with `isTaxOnlyCredit` true, `ManualOverride`, one `taxes` entry and a non-zero `amountToCredit`,
and read back the memo line's charge amount (expect 0) and its tax line.] The line's `addresses` are optional
and apply only with `ManualOverride` [Dev guide: connect-requests-credit-invoice-line-input]. [Open: whether
the live call refuses a `ManualOverride` line without addresses, despite `addresses` marked Optional in the
dev guide.]

## Debit memos

A debit memo adds a charge: undercharge correction, cancellation or suspension fee, late
payment fee. Created in Draft, with a reason code you add to the Reason Code picklist first;
a posted debit memo can become a draft invoice through the Invoice Ingestion API
[Help: ind.billing_debit_memo_explain] [Help: ind.billing_debit_memo_create] [Help: ind.billing_invoice_creation]. Orgs created before Winter '26 need the Debit Memos and
Debit Memo Lines tabs set to Default On [Help: ind.billing_debit_memo_create].

### From debit memo to invoice

The Help article on conversion results, cited below, was read live on 2026-12-23; it is not in the repo's 264 snapshot. Where a run
showed something else, both are given.

A memo needs at least one line before it can be Posted, and it converts only when it is Posted and its invoice generation status is
Ready for Invoice Generation [Help: ind.billing_debit_memo_consideration_and_result]. A run also needs the memo's next billing date (`NextBillingDate`) to be on or
before the run's target date [Help: ind.billing_debit_memo_create]. A Draft memo was not
billed; after posting it read Ready within seconds [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build].

**By a run.** The memo joins an invoice that the same run generates from billing schedules; a run doesn't make an invoice for a memo alone.
[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]

| Account | Result of the run |
|---|---|
| No billing schedule | No invoice, error log `NO_ELIGIBLE_BILLING_SCHEDULE`, memo stays Ready |
| Schedule of 1,500 due, memo line of 50 with the same tax engine | One invoice of 1,550; memo Draft Invoice Generated |
| Schedule due, memo line whose tax treatment has no tax engine | Schedule invoiced alone, memo stays Ready |
| Zero-value schedule due, memo line of 50 with the same tax engine | One invoice of 50: a 0 line and the 50 line |

- **What must match**: account, currency and legal entity, plus the invoice matching reference key or name if the memo has one
  [Help: ind.billing_debit_memo_create]. The tax engine must match too, taken from each line's tax treatment, and the no-match error doesn't
  name it [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build].
- **No match, or a failed conversion**, leaves an error log on the invoice batch run or the debit memo. Help's remedy is to change the matching
  key or name for the next run, or to convert by hand [Help: ind.billing_debit_memo_consideration_and_result]. When the
  cause was the tax engine, neither a matching key nor leaving it blank helped [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]:
  change the line's tax treatment.
- **On-demand generation** on an account with a memo and no schedule returned `INVALID_BATCH_SIZE` [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build].
- An invoice preview shows debit memo lines only when a matching invoice is found
  [Help: ind.billing_debit_memo_consideration_and_result].

**On its own.** Send the memo to the Invoice Ingestion API; the fields are in
[scheduler-and-invoice-measured.md](../../billing-operations/references/scheduler-and-invoice-measured.md#ingestion-debit-memo-to-invoice). It made a Draft invoice for the
memo's amount and moved the memo to Draft Invoice Generated [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]; posting such an
invoice moved the memo to Posted Invoice Generated [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]. For a conversion by hand, Help
has you select Manually Processed on the memo, which sets Posted Invoice Generated
[Help: ind.billing_debit_memo_consideration_and_result]. Ingestion with the memo as `referenceEntityId` changed the
status without that step [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build].

**Afterwards.** The status is Draft or Posted Invoice Generated, and the invoice line's Reference Entity Item is the memo line
[Help: ind.billing_debit_memo_consideration_and_result], as measured. If the invoice holding the line is voided, deleted
or recovered, Help says the line goes back to Ready for Invoice Generation and a different batch run picks it up
[Help: ind.billing_debit_memo_consideration_and_result]. [Open: convert a memo onto a draft, delete the draft, read the memo's
status and run again; repeat with a posted invoice and a void]

### A card fee as a debit memo

`Payment` can't start a flow, so call an autolaunched flow from whatever records the payment. One that read the payment's
`CardPaymentMethod.CardCategory` created a posted memo of 2.90 for each Processed credit card payment of 100. It created none for a debit
card, a Pending payment or a payment with no method, and none when called again for the same payment
[Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]. The payments were records created with processing mode External. The
memo is then billed as above. [Open: run it on a payment a gateway processed, and on a card used once, and read whether the category is filled]

## Refunds

- **Referenced refund**: triggered by an amendment or cancellation of a fully settled
  invoice; paid to the original payment method; needs the original payment tied to a
  gateway, with both Issue Refunds and Settle Balances and Apply Credits to Posted
  Invoices turned on.
- **Unreferenced refund**: manual, to settle an available credit balance; paid to a saved
  payment method from the request, then the memo, then the billing account or arrangement;
  needs a credit balance, a supported third-party gateway that processes unreferenced
  refunds, and a saved card payment method on the credit memo or billing account.

[Help: ind.billing_refunds_overview] [Help: ind.billing_refund_orchestration] [Help: ind.billing_unreferenced_refunds] [Help: ind.billing_issue_unreferenced_refund]. Header-level
application refunds against the memo; line-level spreads across lines with an open balance,
largest first [Help: ind.billing_unreferenced_refunds] [Help: ind.billing_issue_unreferenced_refund]. Ask whether the customer wants refunds to cash
automatically or credit balances held [inferred].

## Write-off, disputes, collections

Collections, dunning, disputes and the write-off and late-fee operations are in the
[collections](../../collections/SKILL.md) skill. What stays here is the billing-side effect:

- **Write off** an invoice with a credit memo whose Reason Code you add first (such as bad
  debt); it updates write-off fields on the invoice, and afterwards no further credits or
  payments can be applied or unapplied. Use the Write-Off API or a flow action
  [Help: ind.billing_write_off_invoices_impact] [Help: ind.billing_write_off_invoices_invoke_action]. The harness measured one difference: unapplying a
  payment from a written-off invoice was accepted and reopened it
  [Repo: skills/txn-data-harness/references/contracts-billing-settlement.md → Invoice write-off]. The platform ships the Reason Code picklists
  empty, and the call returned INVALID_API_INPUT while the Credit Memo one was empty
  [Measured: 2026-11-27, 264, fresh scratch build, API 68.0]. A build with `collections` on now adds "Bad Debt" to it
  [Repo: unpackaged/post_collections/standardValueSets/CreditMemoReasonCode.standardValueSet-meta.xml] ([collections](../../collections/SKILL.md) →
  `setup-and-operate.md`). A completed write-off: [Short payment](#short-payment-or-sold-debt-apply-then-write-off-the-rest).
- **Invoice aging** components show buckets and overdue counts on Account and Order pages
  [Help: ind.billing_invoice_aging]. The repo ships aging, dispute and collections
  components [Repo: cumulusci.yml → deploy_post_billing_ui].
- **Settlements Central** is one console over invoices, payments, credit memos and debit
  memos [Help: ind.billing_settlements_central].

### Short payment or sold debt: apply, then write off the rest

Apply the payment first, then write off the remainder under its own Credit Memo reason code, and route that code to its own ledger account.
Measured on four posted invoices of 495 (450 plus 45 tax) with 99 paid on each, at Line Level, two through the API and two through a flow [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]:

1. **Reason code.** Deploy a value of your own through the standard value set `CreditMemoReasonCode`, next to the ones already there.
2. **Ledger rule.** Add an assignment rule on Credit Memo with the criterion `ReasonCode` Equals that value, debiting the loss account and
   crediting receivables. An ordinary credit without a reason code got no journal from it.
3. **Apply** the 99 to the invoice's lines.
4. **Write off** the rest: `POST /services/data/v68.0/commerce/invoicing/invoices/actions/write-off` with both invoices in one list.

Each invoice got one Posted credit memo of 396 and ended with `Balance` 0 and `WriteOffStatus` Completed. The work is asynchronous: the second
invoice took about three minutes, where the harness's single write-offs took about four seconds
[Repo: skills/txn-data-harness/references/contracts-billing-settlement.md → Invoice write-off]. The payment posted Cash 99 against receivables 99, and the memo Loss 396 against receivables 396.

- **Order matters.** A payment of 1.00 applied after the write-off was refused (`FIELD_INTEGRITY_EXCEPTION`).
- **Tax goes with it.** `WriteOffTotalChargeAmount` was 396 and `WriteOffTotalTaxAmount` 0, so the unpaid tax landed in the loss account too.
  Reversing tax payable needs another rule or a manual journal [inferred].
- **In bulk.** The API takes up to 300 invoices per call [Dev guide: billing-business-apis-limits]; the collections console's action takes one
  invoice [Help: ind.billing_collections_specialist_console]. The flow created an External payment per invoice, called the shipped
  `RLM_Apply_Payment_To_Invoice_Lines` subflow, and then made one `writeOffInvoices` call with the list.
- **Nothing does this by tolerance.** To write off small remainders automatically, compare the balance with your limit in the process that
  records the payment, or in a scheduled flow [inferred].

## Read-backs

```sql
SELECT Id, Status, Balance, WriteOffStatus, WriteOffTotalChargeAmount, WriteOffTotalTaxAmount FROM Invoice
SELECT Id, Status, Balance, ReasonCode, TotalAmountWithTax, ReferenceEntityId FROM CreditMemo
SELECT Id, Status, InvoiceGenerationStatus, TotalAmount FROM DebitMemo
SELECT Id, InvoiceId, ReferenceEntityItemId, ChargeAmount FROM InvoiceLine
SELECT Id, Amount, Balance FROM Payment
SELECT Id, Status, TotalFilteredScheduleItems, TotalProcessedScheduleItems, TotalScheduleItemsApplied FROM PaymentBatchRun
SELECT Id, Status, RequestedAmount, ProcessedAmount, PaymentId, PaymentRunMatchingValue FROM PaymentScheduleItem
SELECT Id, Amount, Balance FROM Refund
```

Collection plan read-backs: [collections](../../collections/references/verification.md).

Check: an invoice balance falls by exactly the memo or payment applied (at the chosen
level); a voided credit memo has a matching posted debit memo; retries stop at the configured maximum. For a
write-off, a payment run and a debit memo conversion, use the waits and comparisons in [SKILL.md](../SKILL.md) → *Org read-back*.
Volumes: not measured. Use a sandbox gateway; do not run live payment calls against a customer
gateway to verify.
