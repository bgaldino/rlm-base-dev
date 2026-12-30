# Billing Payments — Legal Entities, Accounting Periods and the Ledger

Read this when setting up legal entities, accounting periods, ledger accounts or journal
rules, or closing a period. Parent: [SKILL.md](../SKILL.md). Mostly a read of Help; measured items
are tagged.

Licensing varies by record type: legal entity accounting periods and corporate-currency
amounts cover invoices and credit memos with Advanced or Billing licenses and payments,
refunds and debit memos with the Billing license only; transaction journals need the
Billing license [Help: ind.billing_setup_financial_accounting_features]. Confirm first.

## Discovery queries

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, Status FROM LegalEntity"
sf data query --target-org <sf_alias_or_username> -q \
  "SELECT Id, LegalEntityId, AccountingPeriodId, Status, ClosureStage FROM LegalEntyAccountingPeriod"
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, LegalEntityId, TransactionType, Priority, Status, FilterCriteria FROM GeneralLedgerAcctAsgntRule"
```

Confirm a field that errors with `sf sobject describe --sobject <Object> --target-org <sf_alias_or_username>`.

## Legal entities

A legal entity models how the organization is structured and governs billing treatments,
tax treatments, finance periods and finance books. Create each one Active; its currency
can't be edited after creation in a multi-currency org
[Help: ind.billing_legal_entities_manage] [Help: ind.billing_create_legal_entities].

Where the legal entity comes from [Help: ind.billing_legal_entity_default]:

- Billing schedule groups: the order item's legal entity, else the order's, else the org
  default legal entity.
- Billing transactions: filled automatically from their source, once, when the record is created. The field stays
  editable in any status, but a change doesn't carry over: update the accounting period, the related records and any
  journals by hand, and reopen and close the period to correct unrealized foreign exchange journals. Help's list of fields you can update on a
  billing schedule group doesn't include it [Help: ind.billing_schedule_group_update]. [Open: renew under another legal entity,
  and read the entity on the group and on its next invoice]

Decision: one entity is enough when billing and tax treatments do not vary; add entities
when tax locations, currencies or ledgers differ, since treatment selection of Legal Entity
is per entity ([billing-setup](../../billing-setup/SKILL.md) → treatments, [tax.md](../../billing-operations/references/tax.md))
[inferred]. Email preferences resolve billing account first, then legal entity
[Help: ind.billing_invoice_pdf_document_delivery_through_email].

**Parent and child entities.** `LegalEntity` has no parent field [Dev guide: sforce-api-objects-legalentity]. A custom lookup from the
object to itself deployed, and custom report types then grouped invoices and transaction journals by parent, where the parent's total equaled
its children's sum. Billing ignores the lookup: each child invoice took the child's own accounting period and ledger rules, and the parent
needed neither [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Give report users access to the custom field [inferred].

## Accounting periods

- Create **accounting periods** with start and end dates and a financial year, avoiding
  overlaps and gaps.
- Create a **legal entity accounting period** per entity per period; its status can only be
  Open at creation. Transactions are assigned to the entity's period
  [Help: ind.billing_accounting_periods_explain] [Help: ind.billing_legal_entity_accounting_periods_create].
- Permission sets: Accounts Receivables Admin to create; Accounts Receivables Admin and
  Data Pipelines Base User to close or reopen
  [Help: ind.billing_legal_entity_accounting_periods_create] [Help: ind.billing_legal_entity_accounting_periods_close] [Help: ind.billing_legal_entity_accounting_period_reopen].

### Close and reopen

Before closing: enable Data Pipelines, turn on Create Transaction Journals for
Transactions and for Foreign Exchange Gains or Losses (with their ledger accounts), select
the default Data Processing Engine definition for closing, and for multiple currencies
set dated exchange rates (run data sync after deleting one)
[Help: ind.billing_legal_entity_accounting_periods_close]. Closing runs up to three Data
Processing Engine definitions, depending on the org's licenses; closing copies closing
balances as the next period's opening balances
[Help: ind.billing_legal_entity_accounting_period_closure_importance].
Reopen to reconcile; it also removes unrealized foreign exchange journals where that
license applies [Help: ind.billing_legal_entity_accounting_period_reopen]. General
ledger accounts created before Winter '26 have no Type; set it by hand or opening and
closing balances cannot be computed [Help: ind.billing_general_ledger_accounts_create].

### What a close checks

A close checks the order of periods, not whether the work in the period is finished. Closed in the UI, on test legal entities with their own periods [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]:

- **Refused** when the entity's previous period is still open, and when it has no next period.
- **Not refused** with a draft invoice dated in the period. The period went to Pending Closure and then Closed, and the invoice stayed Draft.
  Posting it afterwards put it in the next open period, as Help says
  [Help: ind.billing_legal_entity_accounting_periods_create_result].
- **Time.** One close took about eleven minutes. `ClosureStage` moved through the closing and ledger-summary stages to `Completed`.
- **A failed start leaves a trace.** Without the two permission sets above, the close was refused, `Status` stayed Open and `ClosureStage` was already set.

A draft invoice is the only exception that was run. Help says the job evaluates posted invoices and processed payments among others
[Help: ind.billing_legal_entity_accounting_periods_close_result], so expect open payments, draft orders and unbilled schedules not to stop it either [inferred].

**Look before closing.** A draft has no accounting period yet, so count by legal entity and by the period's dates. A flow that made these six counts returned the
same numbers as direct queries [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. The credit memo and payment filters below were corrected afterwards and
not run again:

| Count | Filter besides the entity | Date |
|---|---|---|
| Draft invoices | `Status = 'Draft'` | `InvoiceDate` in the period |
| Draft credit memos | `Status = 'Draft'` | None: count them all. The period follows Credit Date [Help: ind.billing_legal_entity_accounting_periods_create_result], which is the posting date [Dev guide: sforce-api-objects-creditmemo] |
| Payments not processed yet | `Status IN ('Draft','Pending')` | `EffectiveDate` in the period [Help: ind.billing_legal_entity_accounting_periods_create_result] |
| Payments with money left to apply | `Status = 'Processed'` and `Balance > 0` | `EffectiveDate` in the period [Help: ind.billing_legal_entity_accounting_periods_create_result] |
| Draft orders | `Status = 'Draft'` | `EffectiveDate` in the period |
| Unbilled schedules | `Status = 'ReadyForInvoicing'` | `NextBillingDate` on or before the period's end |

`BillingSchedule` has no legal entity of its own: filter on `BillingScheduleGroup.LegalEntityId`. The two payment counts filter on `EffectiveDate`,
so they miss payments where it is blank. Count those separately for the entity (`EffectiveDate = null` and `Status IN ('Draft','Pending','Processed')`): a payment applied
without one got no accounting period [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

**Block the close while a draft exists.** A before-save flow on `LegalEntyAccountingPeriod`, run when `ClosureStage` changes from blank, looked for a
draft invoice in the period and raised a custom error. The close was refused, the period stayed Open with `ClosureStage` blank, and after the draft was posted the
same period closed [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Limits:

- The user sees only "An error occurred while trying to update the record. Please try again.", not your message
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]. Tell the accounting team what it means.
- A retry after a failed start skips the check, because `ClosureStage` is no longer blank [inferred].
- It needs transaction journals on: with them off, the close doesn't write `ClosureStage` first, so the flow never runs
  [Platform behaviour, traced]. Not measured with journals off.
- Running a closing definition directly, such as a clone, goes around it [inferred].

**A cloned closing definition** ends with the period Closed, or Error if its job fails, but the foreign exchange and ledger-summary jobs that follow the shipped one
don't run [Platform behaviour, traced].

### Closed periods and quotes or orders

Help's period-closure pages scope closure to billing documents, by license, and say nothing about
quotes or orders [Help: ind.billing_legal_entity_accounting_period_closure_importance]
[Help: ind.billing_legal_entity_accounting_periods_close]. A trace of quote and order
creation found no accounting-period check [Platform behaviour, traced]. A close has since been measured
([above](#what-a-close-checks)), but no quote or order was created against the closed period.

To block quote and order creation yourself
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]:

- Keep a closed-through date in a custom metadata record, and add validation rules on `Order`
  (`EffectiveDate`), `OrderItem` (`ServiceDate`), `Quote` (`StartDate`) and `QuoteLineItem`
  (`StartDate`). Fire on `ISNEW()` or `ISCHANGED(date)`, when the date is not blank, is on or
  before the closed-through date, and the user lacks a bypass custom permission. The `OrderItem`
  rule was deployed, but no test hit it.
- The rules blocked the record API, the transaction API (Place, on a quote line) and
  `createOrderFromQuote`, each with the rule's message (`FIELD_CUSTOM_VALIDATION_EXCEPTION`). A
  user holding the bypass permission could create the closed-period order and run quote-to-order.
- The platform refuses an order line that starts before its order, so on a new order the `Order`
  rule also covers backdated lines [inferred].
- A Place whose only line failed on a validation rule or an order-line refusal still commits the header with no lines (not every
  refusal does); see [rlm-business-apis](../../rlm-business-apis/references/transaction-request-details.md#place-failures-and-line-dates) → Place failures and line dates.

Not measured:

- Platform-created amendment, renewal and integration orders would need the bypass too, and lines
  added later to an order already dated in the closed period need the `OrderItem` rule [inferred].
- A quote line may start before its quote, which is why the `QuoteLineItem` rule is there
  [inferred]; the check is in [rlm-business-apis](../../rlm-business-apis/references/transaction-request-details.md#place-failures-and-line-dates) → Place failures
  and line dates.
- The rules read a date, not the period status. A flow that reads `LegalEntyAccountingPeriod.Status`
  and blocks anything other than Open or Reopened would follow the real close [inferred]. A
  record-triggered flow runs in system context, so it may read the period even for a user without
  access; if its query returns no rows it must block, not allow [inferred]. [Open: build the flow,
  create a quote and an order dated inside a closed period, then repeat as a user without Accounts
  Receivables Admin access]

Status writes [Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]: an API update of
a `LegalEntyAccountingPeriod` `Status` from Open to Closed is refused ("Can't change status from
Open to Closed."), and closing an `AccountingPeriod` is refused until its legal entity accounting
periods are closed.

## Chart of accounts, rules and journals

1. **General ledger accounts**: accounting name, unique code, the financial statement they
   feed (such as Income Statement or Balance Sheet)
   [Help: ind.billing_general_ledger_accounts_create].
2. **Assignment rules**: one per legal entity and transaction type, with a priority when
   several exist; equal priorities all apply. Each rule's entries name credit and debit
   accounts and criteria [Help: ind.billing_general_ledger_account_assignment_rules_create] [Help: ind.billing_general_ledger_account_assignment_rules_criteria].
3. **Settings**: turn on Create Transaction Journals for Transactions
   [Help: ind.billing_setup_financial_accounting_features].
4. **Journals** are created as dual entries (a debit and a credit) when [Help:
   ind.billing_general_ledger_results]:
   - an invoice, credit memo or their lines and taxes change to Posted, Voided or Canceled;
   - a credit memo is applied to an invoice;
   - a payment or refund becomes Processed, and when payment lines for invoices or refund
     line payments are created;
   - debit memo lines are created.

What the runs showed about rules and rows:

- **Equal priorities add up.** Three invoice line rules of priority 1 each wrote a debit and a credit, so every line got six journals
  [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. Give segment rules different priorities, or criteria that exclude each other.
  The sample data has one general rule at priority 1 and filtered rules that exclude each other at 0: see [The filtered rules](#the-filtered-rules).
- **Split application rules by `Type`.** With one unfiltered rule on `PaymentLineInvoiceLine` and on `CreditMemoLineInvoiceLine`, an unapply posted in the
  same direction as the apply, so receivables were off by twice the amount unapplied. Separate rules with the criterion `Type` Equals Applied and Unapplied, with the
  accounts swapped, posted it correctly [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **`ActivityDate` is when the source record was processed**, measured as its
  [`LastModifiedDate`](../../billing-operations/references/scheduler-and-invoice-measured.md#reporting-and-visibility), not its business date: invoices posted for 1 and 2 December and
  applications effective on 5 and 10 December all carried the day they were entered [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].
- **Criteria** take up to 10 conditions on standard or custom fields of the transaction [Help: ind.billing_general_ledger_account_assignment_rules_criteria].

### Add a segment to journals

The posting job fills a fixed set of fields: amount, account, legal entity, period, activity date, source record, rules, currency and types
[Platform behaviour, traced]. A custom field on `TransactionJournal` stayed empty on a line's six journals until something filled it [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]:

- **A before-insert Apex trigger works.** It runs on the job's journals, synchronously, as the Automated Process user. It copied a segment from the
  invoice line to all 12 journals of two lines. A payment's journals run it too, but point to the payment, not to a line.
- **Catch its errors.** When the trigger threw for one line, the invoice still posted and only that line's journals were missing, each with an error log.
- **A before-save flow** on the object passed validation only; it was not run. [Open: activate one and read the field on a posted invoice's journals]
- `TransactionJournal` accepts an insert through the API, as an admin, so an outside entry or a correction can be loaded.

### Journals that are missing

Two cases look the same on the invoice:

- **The write failed.** Each failed journal leaves a `RevenueTransactionErrorLog` row with category Transaction Journal Generation and the whole
  journal as JSON in `Request` [Help: ind.billing_general_ledger_reconcile], as in the trigger failure above. Help gives two Apex classes, `TransactionJournalReconciler` and
  `TransactionJournalBatchReconciler`. Save them in that order and run the batch in anonymous Apex with the log ids of both the debit and the credit. A second
  run creates no duplicates, and the logs stay as they are. It needs Accounts Receivables Admin and Author Apex
  [Help: ind.billing_general_ledger_reconcile]. The classes were not run here; inserting the saved payloads again with our own Apex, after fixing the cause,
  created the six missing journals [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].
- **No rule matched.** Then expect no journal and no log [inferred]; an ordinary credit memo that met no rule got no journal
  [Measured: 2026-12-11, 264.15.2 (USA1000, R0), ent-r0 harness build]. To find these, list the posted
  transactions and compare them with the `ReferenceTransactionRecordId` values on the journals, in Apex or an export. That field can't be added to a custom report type
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build].

Journals are meant to be integrated with the customer's accounting system for financial
statements [Help: ind.billing_general_ledger_results]. Ask whether Salesforce is the
ledger of record or only a sub-ledger feed [inferred].

Period summaries per ledger account and period are created during closure by data
processing definitions, or by hand while the period is Open
[Help: ind.billing_general_ledger_accounting_period_summary_create]. Foreign exchange
realized and unrealized gain or loss journals have their own use cases
[Help: ind.billing_fgn_exch_realized_gains_losses_use_case] [Help: ind.billing_fgn_exch_unrealized_gains_losses_use_case].

### Amounts in the legal entity's currency

With Store Transaction Amounts in Corporate and Functional Currencies on, each transaction also stores its amounts in the corporate currency and in the
functional currency, which is the legal entity's. They are converted at the dated rate (advanced currency management) of the day the transaction is posted or processed, and
a user with Accounts Receivables Admin can correct the rate on the record [Help: ind.billing_transaction_amounts_corporate_currency]. On `Invoice` the
fields are `FunctionalCurrencyIsoCode`, `FunctionalCurrencyCvsnRate`, `FunctionalCurrencyCvsnDate` and `FuncCrcyCnvTotAmtWithTax`, from API 66.0
[Dev guide: sforce-api-objects-invoice]. The customer still owes the transaction currency. For a contract priced in one currency and stated in the local one, print
these fields on the document next to the invoice total [inferred]. Not measured.

## Revenue recognition

The 264 Help snapshot's Billing area describes financial accounting (periods, ledger accounts,
journals) and no revenue recognition schedules or deferred-revenue waterfall. Do not promise
recognition from this product, and do not show the filtered ledger rules as it: they fill the deferred accounts and never release them; ask where the customer's recognition system of record lives.
This is an inference from reading the Billing article list, not from a product statement
[inferred].

## What the repo ships

`qb-billing` loads the ledger accounts and assignment rules, plus accounting periods and
legal entity accounting periods; it reads the legal entities that `qb-tax` creates. `mfg-billing`, which
loads with the `mfg` flag, ships the same rules except the intercompany one, and the accounts they use, with the same values.
`deploy_billing_id_settings` sets the org defaults
[Repo: datasets/sfdmu/qb/en-US/qb-billing/README.md, datasets/sfdmu/mfg/en-US/mfg-billing/README.md,
datasets/sfdmu/qb/en-US/qb-tax/README.md, billing-setup/references/shipped-billing.md].

### The filtered rules

Three rules split invoice line charges on the US entity by what the line sells, and three more mirror them for credit memo lines
[Repo: datasets/sfdmu/qb/en-US/qb-billing/GeneralLedgerAcctAsgntRule.csv, datasets/sfdmu/mfg/en-US/mfg-billing/GeneralLedgerAcctAsgntRule.csv]. Each compares one formula field, `RLM_Ledger_Class__c`, with one value
[Repo: unpackaged/post_billing/objects, scripts/apex/activateLedgerRuleFilters.apex]:

| Class | The line | Invoice line | Credit memo line | Rule |
|---|---|---|---|---|
| `Subscription` | Has a period, billed in advance, any other family | Debit 1100, credit 2200 | Debit 2200, credit 1100 | `... - Subscriptions`, priority 0 |
| `Deferred Service` | Has a period, billed in advance, a service family | Debit 1100, credit 2210 | Debit 2210, credit 1100 | `... - Deferred Services`, priority 0 |
| `Service` | One-time, billed in arrears or without a billing policy, a service family | Debit 1100, credit 4200 | Debit 4200, credit 1100 | `... - Services`, priority 0 |
| `Product` | Everything else: the same three cases, any other family or no product | Debit 1100, credit 4100 | Debit 4100, credit 1100 | the general rule, priority 1, no filter |

The names start with `USD Revenue Rule` for invoice lines and `USD CML Charges` for credit memo lines. A line has a period when its end date is after its start date. It is
billed in arrears when its product's billing policy has `Arrears` in its name, whatever treatment the line uses;
any other policy, the milestone one included, counts as in advance [Repo: unpackaged/post_billing/objects]. A service family is `Services` or `Service`.
**A line counts as billed in advance only when its product has a billing policy.** With a one-year period and no policy, a service
credited 4200, and a product of another family and a line with no product credited 4100 [Measured: 2026-12-24, 264, scratch].
So give a recurring product a billing policy, even where the org's default treatment bills it in advance.

Each of the four classes got exactly one debit and one credit per line, with these accounts, on a posted invoice, on a 10% credit and on a void [Measured: 2026-12-24, 264, scratch].

What it does and does not show:

- **It is not revenue recognition.** It shows how billing posts to the ledger. Nothing here moves an amount out of 2200 or 2210 over time. 4300 is a possible account to
  release to.
- **A credit or a void reverses its whole amount on 2200 or 2210**, even where the customer's accounting system has already released part of it.
- **A credit memo line posts by its own product and dates, not by the invoice it answers.** A credit made from an invoice line and a void carry both, so they reverse the invoice's
  accounts. On a standalone credit memo without dates, a subscription debited 4100 and a maintenance product 4200; with a start and end date they debited 2200 and 2210
  [Measured: 2026-12-24, 264, scratch]. So give a standalone credit line the product and the period of what it credits.
- **Billed in arrears counts as earned when billed.** Strictly it was earned during the period, before the invoice; the example does not model unbilled revenue. In the
  sample data that is mostly the products named on usage charges, such as `QB-DATA-STORAGE-BLNG`; they credit 4100. The products that sell usage, such as `QB-DB`, are billed in advance.
- **A one-time service credits 4200 on the assumption that the work is done when it is billed.** That holds for a milestone billed on completion, not for a prepaid service.
  Nothing on the line says which it is.
- **The other entities have no charge rule at all.** Only the US entity posts invoice and credit memo lines.

**To add or change such a rule:**

- **Choose the priority per line.** For each line, the matching rules with the lowest number post, and no others. A rule with no filter rows matches every line, `All` or
  `Any` included. So put filtered rules in front of the general one [Measured: 2026-12-24, 264, scratch].
- **Filter on the line's own fields.** A path to a related record is stored without complaint and fails at posting. A formula field that reads the related record works, and needs no
  field access for anyone [Measured: 2026-12-24, 264, scratch].
- **Spell the field name exactly.** A row with `rlm_ledger_class__c` was stored, failed at posting, and the line fell to the general rule. The value's case does not matter:
  a row with `SERVICE` matched a line of class `Service` [Measured: 2026-12-27, 264, scratch].
- **Add filter rows (`BillingBatchFilterCriteria`) while the rule is Inactive**, then activate it. The API can create a row, not change or delete one; Define Criteria on the rule
  can remove it [Measured: 2026-12-24, 264, scratch].
- **Mirror it on `CreditMemoLine`.** A credit and a void both post through those rules, so without the mirror they leave the deferred account standing.
- **Keep the field.** A rule whose filter names a missing field writes a `RevenueTransactionErrorLog` row and posts nothing; the line falls to the general rule, and the invoice
  shows no sign of it [Measured: 2026-12-24, 264, scratch]. The task below checks for the field first.

**After every load of a billing plan (`qb-billing` or `mfg-billing`), run the step again.** The plan loads the six rules Inactive, because SFDMU cannot load their filter rows. Until
`cci task run activate_ledger_rule_filters --org <cci_alias>` has run, their lines post to 4100. `prepare_billing` runs it after both plans (step 19, or step 24 on a `refresh`), with `billing` and either `qb` or `mfg` on. After a load by hand, run the step yourself.
A second run changes nothing. After it writes, it reads the rules it handled and their filter rows back, and fails if one is not as intended. With
`-o param1 check` it only reports, and `check_org_readiness` includes that report when `billing` and either `qb` or `mfg` are on. **Read its output:** a rule that is missing, or has another priority or other filter rows, is
reported as needing attention and left alone, and the run still succeeds. `-o param1 strict` writes too, but fails on such a rule, names it, and undoes the whole run; `prepare_billing` step 19 uses it,
because the plan has just loaded there; step 24 does not, because a `refresh` loads no billing data. `-o param1 check,strict` writes nothing and fails on a rule that is not ready for any reason.

**The step sets three older rules Inactive.** They are `USD Invoice Line Hardware`, `USD Invoice Line Journal Entry Rule - SaaS Subscription Invoice (Deferred Revenue)` and
`USD Revenue Rule - Equipment`. It does so only where the rule is Active, has no filter rows, and its priority number is not higher than that of an Active `USD Revenue Rule` on the
same legal entity. Such a rule makes lines post twice, or takes them from the right account. The output names each one and says why, and `check` names them before anything changes.
**To keep one**, set it Inactive, give it a filter row (Define Criteria) and a priority that no other rule matching those lines has, and activate it. The step leaves a rule
that has filter rows, and one behind the general rule, which posts nothing.

**On an org built earlier:**

1. Deploy the custom fields of the two line objects, not all of `deploy_post_billing`, which also rewrites Billing Settings: `sf project deploy start --source-dir unpackaged/post_billing/objects/InvoiceLine --source-dir unpackaged/post_billing/objects/CreditMemoLine --target-org <sf_alias_or_username>`.
2. Load the plan (`insert_billing_data`), but only where nobody has edited billing data or closed a period: the load also writes the CSV's ledger rules and accounts,
   product billing policies, retry rules and period statuses (all Open) [Repo: datasets/sfdmu/qb/en-US/qb-billing/export.json]. What it does to a closed period is not measured.
   Otherwise create the six rules by hand, as they are in the CSV.
3. Run `activate_ledger_rule_filters` with `-o param1 check` to see which older rules it would set Inactive (above), then without it.
4. Read back (below). Journals already posted stay as they were, so demonstrate on an invoice posted after the change.

## Read-backs

```sql
SELECT Id, Name, Status FROM LegalEntity
SELECT Id, LegalEntityId, AccountingPeriodId, Status, ClosureStage FROM LegalEntyAccountingPeriod
SELECT Id, Name, AccountingCode FROM GeneralLedgerAccount
SELECT Id, Name, LegalEntityId, TransactionType, Priority, Status, FilterCriteria FROM GeneralLedgerAcctAsgntRule
SELECT BatchCriteriaId, COUNT(Id) FROM BillingBatchFilterCriteria GROUP BY BatchCriteriaId
SELECT Id, ActivityDate, Debit, Credit, DebitGeneralLedgerAccountId, CreditGeneralLedgerAccountId, ReferenceTransactionRecordId, GeneralLedgerAcctAsgntRuleId, GenlLdgrJournalEntryRuleId FROM TransactionJournal
SELECT Id, PrimaryRecordId, PrimaryRecord2Id, ErrorMessage, Request FROM RevenueTransactionErrorLog WHERE Category = 'Transaction Journal Generation'
SELECT Id, LegalEntityAccountingPeriodId FROM GeneralLdgrAcctPrdSummary
```

Check: every legal entity used by a treatment has an Open period covering the invoice date;
each transaction type per entity has an Active assignment rule, and no two Active ones of equal priority match the same record (`FilterCriteria` only says how conditions combine: a rule with no
`BillingBatchFilterCriteria` rows matches every record of its type and entity); a posted invoice produces a
balanced pair of journals for each rule that applies, or for each of that rule's journal entry rules when it has them; a closed period's closing balances become the next period's
opening balances [Help: ind.billing_legal_entity_accounting_period_closure_importance]
(the balances were not compared in the measured close). For the six filtered rules and the three older ones, `cci task run activate_ledger_rule_filters --org <cci_alias>
-o param1 check,strict` fails when one is not ready; it does not check their accounts,
or the general, tax or payment rules. A draft posted after its period closed lands in the next open one
([What a close checks](#what-a-close-checks)); for quote and order creation see
[Closed periods and quotes or orders](#closed-periods-and-quotes-or-orders).
