# Settlement stages: credit, then payment

Read this before a run through `credit_applied` or `payment_applied`, or when a settlement stage fails, is refused or
has to be resumed. The commands that reverse or apply payments outside a run are in
[`workflow-and-commands.md`](workflow-and-commands.md).

Batches with more than one transaction on an account must run `--concurrency 1`: posting a sibling's invoice could absorb
a payment between its create and apply.

## The settlement rules in full (Quick Rule 12)

**Settlement continues past the Posted invoice on every kind:**
`invoice_posted → credit_applied → payment_applied`, driven by a scenario
`settlement:` block (`credit: {amount | percent, lines?, tax_strategy?}`,
`payment: {amount: exact | <n> | percent: <n>, lines?}`). The org's
Credit, Payment and Refund Application Level is read once (Billing
Settings) by the payment stage and recorded on the manifest: Line Level
applies the payment to invoice lines, Header Level to the invoice (the
credit stage needs no level). Both levels are live-verified on 264
(Header Level on 2026-11-28: `scripts/txn_data_harness/docs/contracts-billing-settlement.md` →
*Header Level*). Posting an invoice through the post action applied the account's open
payment and credit balances to it, so the harness creates its payment
after the post, records what was already applied in
`settlement_baseline`, and reads back what it applied to this invoice.
Settlement batches with more than one transaction on an account must run
`--concurrency 1` (`cli run` refuses otherwise). Amounts round to the
invoice currency's decimal places; the credit and payment use the
invoice's account (`cli step` accepts an `--account` name only when the
manifest's Id is among the accounts with that name).
At most one credit and one payment are created per run (the submitted
flag is recorded first; any 4xx clears it; after a lost response the
write is never re-sent, the record is looked up by its tag for a short
wait, and the stage fails only if it has not appeared). A refused write is resent by a rerun and normally refused
again; a failed memo, two records under a tag, a reversed application, a
memo not applied in full (its `TotalAmountWithTax`) to this invoice, a
recorded memo that can no longer be read, a payment applied beyond its
planned target, or a `NetCreditsApplied` gain other than the run's memo
fail the stage; recovering needs a new run.
The settlement block is fixed once a settlement step records it; `cli
step --config` supplies it only to a manifest without one and is refused
if it differs (new options = a new run). Contract:
`scripts/txn_data_harness/docs/contracts-billing-settlement.md`; examples:
`scenarios/*/17-settlement.yaml`.
