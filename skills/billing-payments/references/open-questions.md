# Billing Payments — Open Questions

Read this before promising any of these behaviors. Parent: [SKILL.md](../SKILL.md). Each item is a
question raised in field work. Its `[Open: ...]` part is **not measured here**; where another part is, the item
links the result, and where an article covers the area it is named. Each says what check would settle it. Measure one,
then move it into the sub-file for its stage with a `[Measured: ...]` tag.
Questions on invoicing: [billing-operations](../../billing-operations/references/open-questions.md).

## Credits, memos and tax

- **Tax-only credits and `ManualOverride`** on the credit invoice API: the traced path and its two Opens (a
  tax-only `ManualOverride` credit with a non-zero amount, and a `ManualOverride` line without addresses) are
  tracked in [payments-and-credits.md](payments-and-credits.md#credit-memos).
- **Zero-amount memo voids and memo addresses.** Credit memo addresses were reported to need tax strategy
  Calculate. [Open: void a zero-amount memo, and create a memo with a tax strategy other than Calculate, then
  read the results; the credit-invoice line's `addresses` note is in
  [payments-and-credits.md](payments-and-credits.md#credit-memos).]
- **Card fee as a debit memo.** `Payment` can't start a flow; an autolaunched flow called for each payment is measured
  ([payments-and-credits.md](payments-and-credits.md#a-card-fee-as-a-debit-memo)). [Open: run it on a payment a gateway processed, and on a card used once]
- **A converted memo whose invoice is voided, deleted or recovered.** Help says it returns to Ready for Invoice Generation; the open check is in
  [payments-and-credits.md](payments-and-credits.md#from-debit-memo-to-invoice).
- **A platform late-fee action** (not the repo's `RLM_Charge_Late_Fee`, covered in
  [collections](../../collections/references/setup-and-operate.md)). [Open: is a platform late-fee action hidden in 264? Read the CollectionPlan quick actions and layout on a fresh 264 build]
- **Chargebacks and disputes.** [Open: record a card chargeback against a payment and read the payment and invoice]

## Payments

- **Payment retries on collection-plan items** and the dunning-email sending domain
  (see [collections](../../collections/references/setup-and-operate.md)). [Open: run a retry on a plan item and send a dunning reminder on a disposable org, then read the results]
- **Payment method sets on a payment link.** Routing payment runs by `PaymentRunMatchingValue` is measured
  ([payments-and-credits.md](payments-and-credits.md#payment-runs)). [Open: on an org with a Salesforce Payments merchant and a Pay Now store, create links with two
  method sets and read what the pay page offers]
- **One payment item over two invoices** and a treatment detail's matching value against a flow's: the open checks are in
  [payments-and-credits.md](payments-and-credits.md#payment-runs). Changing the default saved method, and charging an imported one:
  [Saved payment methods](payments-and-credits.md#saved-payment-methods). What a run does to a promise item after a manual payment is measured
  under [Payment runs](payments-and-credits.md#payment-runs).

## Accounting

- **General ledger rules** cannot be targeted at orders (reported). [Open: try an order-targeted rule] Inserting a `TransactionJournal` is measured
  ([accounting.md](accounting.md#add-a-segment-to-journals)).
- **A GL rule criterion on a custom field.** Help allows it [Help: ind.billing_general_ledger_account_assignment_rules_criteria]. [Open: add the field, post, and read the journals]
- **Quote or order creation in a closed period.** The close itself is measured ([accounting.md](accounting.md#what-a-close-checks)); the open check is in
  [accounting.md](accounting.md#closed-periods-and-quotes-or-orders), which also has a
  validation-rule block.
