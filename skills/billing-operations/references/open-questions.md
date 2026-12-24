# Billing Operations — Open Questions

Read this before promising any of these behaviors. Parent: [SKILL.md](../SKILL.md). Each item is a
question raised in field work. Its `[Open: ...]` part is **not measured here**; where another part is, the item
links the result, and where an article covers the area it is named. Each says what check would settle it. Measure one,
then move it into the sub-file for its stage with a `[Measured: ...]` tag.

## Invoicing

- **Invoice Creation API inputs, and the Preview API.** The Preview API was reported to cover a
  single order. [Open: call both with two orders and read what each returns]
- **Custom invoice group key from a flow.** Two schedules with the same key landed on one invoice
  ([Grouping](scheduler-and-invoice-measured.md#grouping)); setting the key as schedules are created is not measured. [Open: set the
  key from a flow on new schedules, then run and read the grouping] [Help: ind.billing_schedule_invoice_grouping]
  (The key's refusal on a schedule whose group type isn't custom is in
  [billing.md](../../revenue-cloud-data-model/references/domains/billing.md#custominvoicegroupkey-on-billingschedule).)
- **Suspending with an invoice already in draft.** Runs during and after a suspension are measured
  ([invoicing.md](invoicing.md#suspend-resume-and-catch-up)). [Open: draft an invoice, suspend the group, then read and post the draft]
  [Help: ind.billing_suspend_and_resume]
- **Unit price on a merged invoice line.** Reported to equal line total divided by quantity. The merge itself is measured, at equal
  prices ([Grouping](scheduler-and-invoice-measured.md#grouping)). [Open: merge two same-period schedules with different
  prices and read `UnitPrice`]
- **Billing schedule start.** Reported to follow the order item's start date, with deferral options.
  [Open: activate an order whose start is in the future and read the schedule]
- **Order-to-schedule flow entry conditions.** What stops a schedule from being created for an
  activated order. [Open: activate orders that vary one condition at a time]
- **Invoice email sender.** Reported to be the running user. [Open: run as two users and read the
  sent email]
- **Outbound hooks for invoice delivery.** [Open: list the outbound hooks an org offers for invoice delivery]
- **Reporting and analytics coverage** of billing objects. [Open: list the report types an org
  offers for Invoice, Payment and CreditMemo]

Open questions on credits, memos, payments and the ledger:
[billing-payments](../../billing-payments/references/open-questions.md).
