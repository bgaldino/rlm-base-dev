# Transaction Data Harness — Contract Index

> **Status:** implemented and live-verified against a Revenue Cloud R262
> scratch org with the bundled QB demo dataset (API v67.0). `lifecycle.py` is a
> direct transcription of the endpoint bodies, response shapes, async barriers,
> and sequencing rules captured here. Re-verify against a live org and update
> these files before changing lifecycle behavior.
>
> **Scope guard.** Only behaviors that have been **probed live** belong in
> the contract files. Open questions, anomalies awaiting characterization, and
> probes that would generalize a finding live in
> [`open-probes.md`](open-probes.md) — pair-edit the two when a probe lands a
> new answer (write the verified contract here, move the open entry there
> into *Resolved*).
>
> **Evidence notebook.** These files record what was measured, with neutral
> `[Measured: date, release, scratch org, Level]` tags. The repo is public, so real
> org aliases, run ids, record ids and order and invoice numbers stay out of it.

Live-verified lifecycle contracts are organized by shared behavior and scenario
kind:

| File | Covers |
| ---- | ------ |
| [`contracts-shared.md`](contracts-shared.md) | Environment, object describes, terminal-state detection, timing/sequencing, permissions, Composite batching decision |
| [`contracts-sales-txn-quote.md`](contracts-sales-txn-quote.md) | Quote-path lifecycle steps (Opportunity → PST place → Order → Activate → Usage → Invoice → Post) |
| [`contracts-sales-txn-order.md`](contracts-sales-txn-order.md) | Direct-order path (PST Order graph, AppUsageAssignment gate, shared post-Order tail) |
| [`contracts-invoice-ingestion.md`](contracts-invoice-ingestion.md) | Invoice ingestion path (standalone billing, bypasses PST spine) |
| [`contracts-billing-settlement.md`](contracts-billing-settlement.md) | Settlement stages (`credit_applied`, `payment_applied`) after `invoice_posted` on every kind: credit and payment-apply bodies at the org's application level, errors, auto-application at post. Line Level and Header Level live-verified on 264 (API v68.0) |
| [`open-probes.md`](open-probes.md) | Open probes, anomalies, and behavior not yet safe to generalize |
