# Transaction Data Harness — Contract Documentation

> **Status:** implemented and live-verified against a Revenue Cloud R262
> scratch org with the bundled QB demo dataset (API v67.0). `lifecycle.py` is a
> direct transcription of the endpoint bodies, response shapes, async barriers,
> and sequencing rules captured here. Re-verify against a live org and update
> this file before changing lifecycle behavior.
>
> **Scope guard.** Only behaviors that have been **probed live** belong in
> these files. Open questions, anomalies awaiting characterization, and
> probes that would generalize a finding live in
> [`followups.md`](followups.md) — pair-edit the two when a probe lands a
> new answer (write the verified contract here, move the open entry there
> into *Resolved*).
>
> **Evidence notebook.** These files record what was measured, with neutral
> `[Measured: date, release, scratch org, Level]` tags. The repo is public, so real
> org aliases, run ids and record ids stay in the private tracker; order and
> invoice numbers may appear as evidence, never as reusable inputs.

## Document index

| File | Covers |
| ---- | ------ |
| [`contracts-shared.md`](contracts-shared.md) | Environment, object describes, terminal-state detection, timing/sequencing, permissions, Composite batching decision |
| [`contracts-sales-txn-quote.md`](contracts-sales-txn-quote.md) | Quote-path lifecycle steps (Opportunity → PST place → Order → Activate → Usage → Invoice → Post) |
| [`contracts-sales-txn-order.md`](contracts-sales-txn-order.md) | Direct-order path (PST Order graph, AppUsageAssignment gate, shared post-Order tail) |
| [`contracts-invoice-ingestion.md`](contracts-invoice-ingestion.md) | Invoice ingestion path (standalone billing, bypasses PST spine) |
| [`contracts-billing-settlement.md`](contracts-billing-settlement.md) | Settlement stages (`credit_applied`, `payment_applied`) on every kind: application level, credit and payment-apply bodies, errors, auto-application at post (264, API v68.0, Line Level) |
| [`followups.md`](followups.md) | Open probes, anomalies, and behavior not yet safe to generalize |
