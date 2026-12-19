# Billing Operations — Legal Entities, Accounting Periods and the Ledger

Read this when setting up legal entities, accounting periods, ledger accounts or journal
rules, or closing a period. Parent: [SKILL.md](SKILL.md). Mostly a read of Help; measured items
are tagged.

Licensing varies by record type: legal entity accounting periods and corporate-currency
amounts cover invoices and credit memos with Advanced or Billing licenses and payments,
refunds and debit memos with the Billing license only; transaction journals need the
Billing license [Help: ind.billing_setup_financial_accounting_features]. Confirm first.

## Legal entities

A legal entity models how the organization is structured and governs billing treatments,
tax treatments, finance periods and finance books. Create each one Active; its currency
can't be edited after creation in a multi-currency org
[Help: ind.billing_legal_entities_manage] [Help: ind.billing_create_legal_entities].

Where the legal entity comes from [Help: ind.billing_legal_entity_default]:

- Billing schedule groups: the order item's legal entity, else the order's, else the org
  default legal entity.
- Billing transactions: filled automatically from their source; editing has
  considerations listed in the article.

Decision: one entity is enough when billing and tax treatments do not vary; add entities
when tax locations, currencies or ledgers differ, since treatment selection of Legal Entity
is per entity ([billing-setup](../billing-setup/SKILL.md) → treatments, [tax.md](tax.md))
[inferred]. Email preferences resolve billing account first, then legal entity
[Help: ind.billing_invoice_pdf_document_delivery_through_email].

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

### Closed periods and quotes or orders

Help's period-closure pages scope closure to billing documents, by license, and say nothing about
quotes or orders [Help: ind.billing_legal_entity_accounting_period_closure_importance]
[Help: ind.billing_legal_entity_accounting_periods_close]. A core code search of quote and order
creation found no accounting-period check [Platform behaviour, traced]. A real period close was not
run: the org lacked the closing Data Processing Engine definition
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build].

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
  refusal does); see [rlm-business-apis](../rlm-business-apis/SKILL.md) → Place failures and line dates.

Not measured:

- Platform-created amendment, renewal and integration orders would need the bypass too, and lines
  added later to an order already dated in the closed period need the `OrderItem` rule [inferred].
- A quote line may start before its quote, which is why the `QuoteLineItem` rule is there
  [inferred]; the check is in [rlm-business-apis](../rlm-business-apis/SKILL.md) → Place failures
  and line dates.
- The rules read a date, not the period status. A flow that reads `LegalEntyAccountingPeriod.Status`
  and blocks anything other than Open or Reopened would follow the real close [inferred]. A
  record-triggered flow runs in system context, so it may read the period even for a user without
  access; if its query returns no rows it must block, not allow [inferred]. [Open: build the flow,
  close a legal entity accounting period through the UI and record Status at each step, create a
  quote and an order dated inside it, then run the flow as a user without Accounts Receivables
  Admin access]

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

Journals are meant to be integrated with the customer's accounting system for financial
statements [Help: ind.billing_general_ledger_results]. Ask whether Salesforce is the
ledger of record or only a sub-ledger feed [inferred].

Period summaries per ledger account and period are created during closure by data
processing definitions, or by hand while the period is Open
[Help: ind.billing_general_ledger_accounting_period_summary_create]. Foreign exchange
realized and unrealized gain or loss journals have their own use cases
[Help: ind.billing_fgn_exch_realized_gains_losses_use_case] [Help: ind.billing_fgn_exch_unrealized_gains_losses_use_case], and amounts can be stored in
transactional, functional and corporate currency
[Help: ind.billing_transaction_amounts_corporate_currency].

## Revenue recognition

The 264 Help snapshot's Billing area describes financial accounting (periods, ledger accounts,
journals) and no revenue recognition schedules or deferred-revenue waterfall. Do not promise
recognition from this product; ask where the customer's recognition system of record lives.
This is an inference from reading the Billing article list, not from a product statement
[inferred].

## What the repo ships

`qb-billing` loads the ledger accounts and assignment rules, plus accounting periods and
legal entity accounting periods; it reads the legal entities that `qb-tax` creates.
`deploy_billing_id_settings` sets the org defaults
[Repo: datasets/sfdmu/qb/en-US/qb-billing/README.md,
datasets/sfdmu/qb/en-US/qb-tax/README.md, billing-setup/shipped-billing.md].
That journals appear correctly on a posted invoice for the repo's rules: not measured.

## Read-backs

```sql
SELECT Id, Name, Status FROM LegalEntity
SELECT Id, LegalEntityId, AccountingPeriodId, Status FROM LegalEntyAccountingPeriod
SELECT Id, Name, AccountingCode FROM GeneralLedgerAccount
SELECT Id, Name, LegalEntityId FROM GeneralLedgerAcctAsgntRule
SELECT Id, ActivityDate FROM TransactionJournal
SELECT Id, LegalEntityAccountingPeriodId FROM GeneralLdgrAcctPrdSummary
```

Check: every legal entity used by a treatment has an Open period covering the invoice date;
each transaction type per entity has an assignment rule; a posted invoice produces a
balanced pair of journals; a closed period's closing balances become the next period's
opening balances [Help: ind.billing_legal_entity_accounting_period_closure_importance]
(behavior of postings into a closed period: not measured; quote and order creation: see
[Closed periods and quotes or orders](#closed-periods-and-quotes-or-orders)).
