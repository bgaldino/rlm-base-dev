# AI Tools Guide — Transaction Data Harness

This file is the model-facing operating guide for creating and working with
Revenue Cloud transaction demo data. Prefer these commands over ad hoc API calls
unless you are changing the harness itself.

## Golden Rules

1. Always plan first with `cli plan` (`cli run --dry-run` does the same); do not write records until the
   account, product, stage caps, and target org look correct.
2. `--target-org` is an **sf CLI alias or username**, not a CCI-only alias. Name one org per
   command. The command prints it as `Org: <alias>` on stderr.
   `--dry-run` on a command other than `run` that writes to the org prints the org and
   what the command was asked to do. It calls nothing, so it does not check that the org, the
   account or an id exists. Without `--dry-run` those commands write at once.
3. Treat every run as additive. Re-running creates new records with a new run id.
4. Use manifest ids for verification and cleanup. Do not rely on
   `Order.Description` SOQL filters; that field is not filterable.
5. Do not claim a Posted invoice exists until the manifest has `reached_stage:
   "post"` and an org query confirms the invoice id/number or order link.
6. The manifest cleanup recipe leaves invoices and BillingSchedules behind. Manual
   deletion outside Draft or Canceled requires **Delete Invoice and Invoice Lines**;
   plan demo orgs accordingly because cleanup cannot fully restore a pre-run state.

## Where to run

The commands below assume a clone's root. From a plugin install, run from your own folder as
`PYTHONPATH=<install folder> python -m scripts.txn_data_harness.cli ...`. Manifests are then
written under `scripts/txn_data_harness/out/` in the folder you ran from, or under
`RLM_OUTPUT_ROOT`, and the harness finds a run only from that same folder. The zip and the
installer do not carry the harness.

## Tool Surface

### Plan Only

```bash
python -m scripts.txn_data_harness.cli plan --target-org <sf-alias> \
  --config scripts/txn_data_harness/scenarios/sales_txn_quote/01-smoke-test.yaml
```

Use this before every write. It resolves auth, org discovery, account/product
targets, start-date ranges, stage caps, and concurrency without creating records.

### Run

```bash
python -m scripts.txn_data_harness.cli run --target-org <sf-alias> \
  --config scripts/txn_data_harness/scenarios/sales_txn_quote/01-smoke-test.yaml \
  --concurrency 1 -v
```

Start with a smoke test before volume. Increase `--concurrency` gradually; higher
values are not broadly tested against API limits and async billing contention.

`--count N` does NOT shrink a `--config` whose scenarios pin `count:` (per-scenario
wins over CLI; see `scenarios/README.md` → Precedence). To smoke a multi-scenario
config, edit the per-scenario `count:` to 1 (or copy the scenario you want into a
small one-off config) rather than relying on `--count`.

Transient failures (network blips, `UNABLE_TO_LOCK_ROW`, rate limits) are retried
automatically, resuming from the last checkpointed stage. Tune with
`--max-retries N` (default 2; `0` disables). Deterministic failures (e.g. a
missing field, a precondition like "quote_id is required before order") fail fast
and are never retried. After a batch, a report is written to
`out/<base_run_id>-report.json` (and `.md`) with success/failure counts, a
stage-reached histogram, and a failure-signature rollup.

Activation only checkpoints `reached_stage: "activate"` after BillingSchedule
polling and asset polling complete. Draft invoice ingestion retries only when a
transient failure happens before any invoice id is observed; once an invoice id
is known, the manifest records it and stops rather than replaying the ingest
graph.

### Inspect

```bash
python -m scripts.txn_data_harness.cli inspect --latest
python -m scripts.txn_data_harness.cli inspect --manifest scripts/txn_data_harness/out/<run_id>.json
python -m scripts.txn_data_harness.cli inspect --latest --json    # machine-readable
```

Use inspect after every run. The default output is human-readable. Pass `--json`
for scripted workflows; JSON includes `run_id`, account, reached stage, error,
line count, created ids, invoice number, warning fields, and a `path` field that
can be piped into `cli step --manifest`.

### Rate (usage orchestration — one-shot, ~15 min, org-wide)

```bash
python -m scripts.txn_data_harness.cli rate --target-org <sf-alias>
python -m scripts.txn_data_harness.cli rate --target-org <sf-alias> --flow-name <flow>
```

Invokes `RLM_UsageOrchestrationController.startOrchestration(...)` via
anonymous Apex to start `RLM_OrchestrateUsageManagement` (or another flow
via `--flow-name`). Before it sends the Apex it reads the org for that class
and for the flow; if it does not find one it says which, starts nothing and
exits 1. A read that fails ("could not check"), a flow with no active
version, or a namespaced flow name (`ns__Flow`) the read does not find
(both warnings) is reported and the command carries on. The job runs asynchronously, processes **every** usage
product in the org, and typically takes ~15 minutes. Fires and exits — no
polling. Run **once per batch** after `usage`-stage scenarios finish, then
monitor in Setup → Monitor Workflow Services and verify rated output by
SOQL (`TransactionJournal.Status` flips `Pending → Processed`, `UsageSummary`
rows appear).

### Continue To A Stage

```bash
python -m scripts.txn_data_harness.cli step --target-org <sf-alias> \
  --manifest scripts/txn_data_harness/out/<run_id>.json \
  --account "<billing-ready-account-name>" \
  --to-stage invoice_draft
```

The step command runs the remaining lifecycle steps from the manifest's
`reached_stage` through `--to-stage`. It uses the shared step registry, so it
preserves the live-verified ordering rules.

### Report

```bash
python -m scripts.txn_data_harness.cli report <base_run_id>
python -m scripts.txn_data_harness.cli report <base_run_id> --markdown
```

Rebuilds the batch report from manifests already on disk (all `out/*.json` sharing
the `<base_run_id>` prefix). Use it to re-summarize an older batch or to read a
failure-signature rollup when triaging which scenarios to continue or clean up.

### Quote to cash in one command (writes records)

```bash
python -m scripts.txn_data_harness.cli quote-to-cash --target-org <sf-alias>
```

Runs `scenarios/sales_txn_quote/20-quote-to-cash.yaml` (or `--config`, whose
scenarios must target `payment_applied`) at `--concurrency 1`, then the
`verify` checks on the run's invoices and payments. Exit 0 only when every
scenario reached `payment_applied` and at least one balance was checked with
none failing; 1 for a short stage, a scenario that created no credit memo or
payment of its own (its invoice was already settled), or a failed or empty
check (a request
refused mid-run is a short stage); 2 when the command could not finish (no
`sf` or no token, the verify read refused, an unreadable manifest; records may
exist if the run had started, and when only the verify failed the `ERROR:`
line names the runs, to check with `cli verify --target-org <sf-alias> --manifest
<run>`, a pass only when it checked at least one balance); 3 when discovery
fails (including an expired session); 4 for
an unreadable config, one with a scenario not targeting `payment_applied`, or
one the generator refuses while resolving accounts and products (all refused
before any write). CCI wrapper: `cci task run verify_quote_to_cash --org
<cci-alias>`. Stage-by-stage procedure: `docs/guides/quote-to-cash-runbook.md`.

### Unapply a run's settlement (writes records)

```bash
python -m scripts.txn_data_harness.cli unapply --target-org <sf-alias> --manifest <run_id>
python -m scripts.txn_data_harness.cli unapply --target-org <sf-alias> --manifest <run_id> --only payment
```

Reverses the run's own recorded applications, at Line or Header Level (payment, then
credit) with the unapply actions, and records the `Type` Unapplied rows (new,
or found for a row already unapplied) in the manifest's `unapplied_row_ids`. A row already unapplied is not sent again.
Only a finished settlement is taken (no error; `payment_applied` reached, or
`credit_applied` with a block that has no payment). A rerun recovers a row
whose unapply response or manifest write was lost. Exit 0 when every selected application is unapplied
and recorded, 1 when one could not be or nothing was recorded to unapply, 2
when the manifest cannot be read, the settlement is not finished, or the org
cannot be read before any unapply.
Afterwards the payment and credit memo carry open balances that the
account's next posted invoice may absorb. Measurements: `docs/contracts-billing-settlement.md`
→ *Unapply* and *Header Level*.

### Apply an account's open balances by the rules (writes records)

```bash
python -m scripts.txn_data_harness.cli apply-rules --target-org <sf-alias> --account "<account-name>"
python -m scripts.txn_data_harness.cli apply-rules --target-org <sf-alias> --account <accountId> --target-date 2026-11-25
```

Calls the rule-based application (`/revenue/billing/transactions/actions/apply`)
once for the whole account: the platform considers every open payment and
credit memo there by the Billing Settings rules, not only a run's. Reads every
application row on the account's payments and credit memos before and after,
prints each new row (`APPLIED:`) and the rules the response names (`RULES:`, as
Help names, e.g. Match Balance), then runs the `verify` checks on the invoices
and payments the new rows touch; the pass line gives the checked and skipped
counts (a row naming nothing readable to check is a `SKIP:`). Without `--target-date`, one measured evening's calls considered only
invoices posted that UTC day. Exit 0 when the platform reports success with no
errors and nothing was applied or the checks passed with a balance checked, 1 when it
reports failure or errors (no eligible invoice included), a check fails,
nothing could be checked, or it counts more applications of a kind than new
rows of that kind were found, 2 when the account (none or several by that name) or the org cannot
be read, or the call, its response or a later read fails; read the account's
payments and credit memos before calling again after a 2. To free a run's
balances first, `unapply` it. Measurements:
`docs/contracts-billing-settlement.md` → *Rule-based application*.

### Credit an invoice with a standalone credit memo (writes records)

```bash
python -m scripts.txn_data_harness.cli credit-memo --target-org <sf-alias> --invoice <invoiceId> --amount 25
python -m scripts.txn_data_harness.cli credit-memo --target-org <sf-alias> --invoice <invoiceId> --amount 25 --product <product2Id>
```

Generates a standalone credit memo (not from an order or an invoice credit)
in Draft for the invoice's account and currency, one charge line with tax
ignored, posts it, applies the whole amount to the invoice by its id, and runs
the `verify` checks on the invoice and the memo. Prints `GENERATED:`,
`DRAFT:`, `POSTED:` and `APPLIED:` lines with the ids. Refused before any write
when the invoice is not Posted or the amount is not above 0 and up to its
balance. Exit 0 when every step passed and a balance was checked with none
failing, 1 when a step after the generate failed (the memo is named and keeps
its balance; post it first if it is still Draft, then `apply-rules` can place it) or a check failed or nothing was
checked, 2 when nothing was written, the generate call failed (a lost answer
may still have made the memo: look for the printed description first) or the
verify could not report. It writes no manifest. Measurements: `docs/contracts-billing-settlement.md` →
*Standalone credit memo*.

Negative invoice lines: run `scenarios/invoice_ingestion/18-negative-line.yaml`
and `verify --latest`. With the build's Billing Settings, posting converts the
negative line to a posted credit memo applied to the invoice; the harness does
not wrap the convert action (*Negative invoice lines* in the same file).

### Write off an invoice's open balance (writes records)

```bash
python -m scripts.txn_data_harness.cli write-off --target-org <sf-alias> --invoice <invoiceId>
python -m scripts.txn_data_harness.cli write-off --target-org <sf-alias> --invoice <invoiceId> --reason-code "Bad Debt" --reason "uncollectible"
```

Sends the platform write-off action (the one `RLM_WriteOffInvoices` calls) once
for one Posted invoice. The platform creates a credit memo for the open
balance, tax included, posts it and applies it to the open lines. The harness
finds the memo by its description (`WO-<time> <reason>`), waits for it to be
Posted and applied and for `WriteOffStatus` Completed, then runs the `verify`
checks on the invoice and the memo. Prints `REQUESTED:` and `WRITTEN OFF:`
lines with the ids. `--reason-code` must be a value of the Credit Memo Reason
Code picklist. A build with `collections` on (the default) ships "Bad Debt"; on
an org built earlier, or without collections, the picklist is empty: add a
value first (Setup, or deploy the `CreditMemoReasonCode` standard value set
from `unpackaged/post_collections`). Refused before any write when the
invoice is not Posted or has no balance above 0; the platform also refuses an
invoice already written off. There is no partial amount. Exit 0 when the
write-off completed and the `invoice_write_off` check passed with none
failing, 1 when it did not complete or failed, a check failed or the
write-off check did not run, 2 when nothing was written (including the
platform's refusal), the call had no answer (look for the printed description
first) or the verify could not report. It writes no manifest. Measurements:
`docs/contracts-billing-settlement.md` → *Invoice write-off*.

### Refund a payment or a credit memo without a gateway (writes records)

```bash
python -m scripts.txn_data_harness.cli refund --target-org <sf-alias> --payment <paymentId>
python -m scripts.txn_data_harness.cli refund --target-org <sf-alias> --payment <paymentId> --amount 10
python -m scripts.txn_data_harness.cli refund --target-org <sf-alias> --credit-memo <creditMemoId>
```

Refunds a Processed payment's or a Posted credit memo's open balance (or
`--amount` of it) with no payment gateway: inserts a Processed, External
`Refund` tagged `RF-<time>` in `GatewayRefNumber` (Referenced to the payment,
NonReferenced for a memo), applies it (the refund apply action on the payment;
`CreditMemoLineRefund` rows on the memo's lines with a balance, in Id order),
then runs the `verify` checks on the payment or memo. Prints `REFUND:` and
`APPLIED:` lines with the ids. No money moves. The gateway routes (the repo's
Refund button, `RLM_RefundController`, and the unreferenced-refunds process
action) refuse a payment or account without a gateway. Refused before any write
when the payment is not Processed, the memo not Posted, the amount not above 0
and up to the balance, or (memo) the org is at Header Level. Exit 0 when it was
applied and the payment or memo balance check and the refund's
`refund_balance` check passed with none failing, 1 when the apply failed (the
refund is named and keeps its balance; with nothing applied it can be set to
Canceled) or a check failed or did not run, 2 when nothing was written, the
create had no answer (look for the printed tag first) or the verify could not
report. It writes no manifest. Measurements:
`docs/contracts-billing-settlement.md` → *Refunds without a gateway*.

### Run an invoice scheduler now for one account (writes records)

```bash
python -m scripts.txn_data_harness.cli invoice-run --target-org <sf-alias> --account "<account-name>"
python -m scripts.txn_data_harness.cli invoice-run --target-org <sf-alias> --account <accountId> --target-date 2027-01-01 --post
```

Prints a `CANDIDATE:` line per billing schedule of the account that is ready for
invoicing, due by the target date (default: today), has a period amount above 0
and has no line on a Draft invoice, and writes nothing when there is none. Otherwise creates an Active, Once
invoice scheduler that starts now (on the next minute), filtered to the account,
named `TDH IR-<time>`, making Draft invoices (`--post`: Posted); waits for its
invoice batch run (`--timeout`, default 300 s); prints `SCHEDULER:`, `RUN:` and
one `INVOICE:` line per invoice; and checks the run (Completed, no failures,
counts equal to the invoices, every invoice the account's and in the asked
status). Posted invoices then get the `verify` checks. Schedulers can't be
deleted: each call that gets past the candidates leaves one (Inactive after its
run). Exit 0 when all passed (a run that invoiced nothing included), 1 when the
run was not done in time or a check failed, 2 when nothing was written, the
create had no answer (look for the printed name first) or the verify could not
report. It writes no manifest. Measurements:
`docs/contracts-billing-settlement.md` → *Invoice scheduler runs*.

### Give an invoice a payment schedule (writes records)

```bash
python -m scripts.txn_data_harness.cli payment-schedule --target-org <sf-alias> --invoice <invoiceId>
python -m scripts.txn_data_harness.cli payment-schedule --target-org <sf-alias> --invoice <invoiceId> --amount 500 --date 2026-12-28
```

For a Posted invoice: when it already has a Draft or Open payment schedule (with
automatic creation on, posting makes one), prints `EXISTING:` and checks it,
writing nothing (the platform refuses a second). Otherwise inserts a Draft
`PaymentSchedule` for `--amount` (default: the open balance) and one Draft
`PaymentScheduleItem` on `--date` (default: the due date), tagged `PS-<time>` in
`Comments`, then runs the `payment_schedule` check. The item stays Draft: Ready
for Processing needs a saved payment method, which needs a payment gateway, so the
harness runs no payment batch. Exit 0 when the check passed, 1 when the item
create failed (the schedule is named) or the check failed or skipped, 2 when
nothing was written, the create had no answer (look for the printed tag first)
or the verify could not report. Measurements:
`docs/contracts-billing-settlement.md` → *Payment schedules*.

### Verify billing (read-only)

```bash
python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> --latest --json
python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> --manifest <run_id>
python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> \
  --invoice-ids <invoiceId>,<invoiceId> --payment-ids <paymentId>
python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> --credit-memo-ids <creditMemoId>
```

Checks, by id and with SOQL only, that each invoice, invoice line, payment
and credit memo balance agrees with its payment and credit applications, that the
applications are at one level (line or header), and that a written-off invoice's
`WriteOffTotalChargeAmount` matches its write-off memo and that memo's rows, and
that each payment's and memo's refunds and each refund's balance agree with the
refund rows (`refund_balance`). Exit 0 when nothing fails,
skips included, so read the counts (`RESULT: pass (N checked, M skipped)`, or
`no balances checked`; `checked` and `skipped` in `--json`, counting one result
per invoice, per checked line or skipped invoice (an invoice whose lines
cannot be read is one failed result, counted as checked), per payment, per
credit memo, per written-off invoice, per refund and per payment schedule); 1 on any
failed check, 2 with an `ERROR:` line for bad input (unknown or malformed
id, missing or malformed manifest, refused query, failed connection, no `sf`
on `PATH`, any unexpected error); with `--json` an error also prints
`{"ok": false, "error": ...}`. A usage error (no `--target-org`, bad
`--expect-level`, an unrecognized or extra argument) exits 2 with argparse
usage on stderr and, when the command line contains `--json`, one
`{"ok": false, "error": "usage: ..."}` object on stdout. Abbreviated options
are refused. Ids may be 15 or 18
characters. A manifest's payment ids are read when it has them (the
`payment_applied` stage writes `payment_ids`); other payments are found
through the invoices' application rows, or passed with `--payment-ids`;
credit memos likewise, or with `--credit-memo-ids` (each memo's rows on any
invoice are read for its check); refunds through the refund rows on those
payments and memos. `--payment-schedule-ids` adds the `payment_schedule` check
on those schedules (rollups against their items; Draft, Open or Canceled
schedules with Draft or Canceled items that name no payment; anything else
skips); schedules are read only when asked for.
`--latest` checks only the newest manifest: after a batch of several
scenarios, pass each manifest (`--manifest` repeats) or the ids. Balance checks run only on records
inside one allow-list of measured cases (Line Level and Header Level; the
invoice-line and write-off checks skip at Header Level: Posted invoices, taxed
ones included, without write-off or with one Completed write-off, and without
other unmeasured totals, separate Tax lines or header-captured tax; Charge
lines, a negative one converted whole with no tax part included; Applied rows,
and an Applied/Unapplied pair from an unapply at either level; Processed
payments with applications or refunds, or Canceled ones without; Posted credit
memos, or Draft ones without applications or refunds; Processed refunds; refund
rows Applied, or a payment refund row's measured Unapplied pair, and none at
Header Level (`CreditMemoRefund`)), and
an invoice and a payment or credit memo joined by a row are measured only
together; anything else skips naming its first cause and origin.
`--expect-level line|header` forces the level (default: detect from the
records). Checks and formulas: `billing-operations` → `verification.md`.

### Prune

```bash
python -m scripts.txn_data_harness.cli prune --older-than 7d        # dry run
python -m scripts.txn_data_harness.cli prune --older-than 7d --confirm  # delete
```

Deletes manifest JSON in `out/` older than the retention window (`7d` / `24h` /
`30m`). Defaults to a dry run; pass `--confirm` to delete. Only the harness's own
`out/` directory can be pruned.

### Recipes — direct-Order PST (`kind: sales_txn_order`)

When the demo needs an Order without a Quote upstream (channel-style flow,
exported-order ingestion, "place the order directly"), use the
`sales_txn_order` kind. The post-Order tail is identical to the quote path —
Activate, BillingSchedule + Asset, Draft invoice, Posted invoice — so the only
behavioral difference is the head:

```yaml
defaults:
  kind: sales_txn_order
  target_stage: invoice_posted

scenarios:
  - account: "<billing-ready-account-name>"
    products:
      - sku: "<term-defined-sku>"
        quantity: 1
    count: 5
```

Reference config: `scenarios/sales_txn_order/16-direct-orders.yaml`.

Rules:

- **The `AppUsageAssignment` row is mandatory.** `createOrderFromQuote` writes
  it implicitly on the quote path; PST direct-place does not. The harness
  POSTs `AppUsageAssignment(AppUsageType = RevenueLifecycleManagement,
  RecordId = <orderId>)` between Order place and `Order.Status = Activated`.
  Without that row, the platform can flip the status without emitting a
  BillingSchedule, Asset, or AsyncOperationTracker. The supported direct-Order
  path always writes the row before activation; do not skip it in any
  extension.
- **`quote_placed` is not a valid `target_stage`** for this kind. The order
  path skips the Quote entirely; pin `order_draft` (or further) instead.
- **Field-level divergences from QuoteLineItem.** `OrderItem.ServiceDate`
  (not `StartDate`), `SubscriptionTerm` only (no `SubscriptionTermUnit`),
  and `Discount` round-trips on the OrderItem (unlike QuoteLineItem, where
  the engine reads it back as 0). The live-verified field contract is in
  `docs/contracts-sales-txn-order.md`.

### Recipes — subscription terms

```yaml
# Place a 3-year subscription on a TermDefined product.
scenarios:
  - account: "<billing-ready-account-name>"
    products:
      - sku: "<term-defined-sku>"
        term: {count: 3, unit: Annual}
```

```yaml
# Place a 4-quarter (1-year on a Quarterly SOM) subscription. The SKU MUST
# be bound to a PBE whose ProductSellingModel.PricingTermUnit = "Quarterly".
scenarios:
  - account: "<billing-ready-account-name>"
    products:
      - sku: "<quarterly-term-sku>"
        term: {count: 4, unit: Quarterly}
```

```yaml
# Bare-int form -- count only; unit follows the resolved PSM.
scenarios:
  - account: "<billing-ready-account-name>"
    products:
      - sku: "<term-defined-sku>"
        term: 24
```

Rules to keep in mind when authoring `term:`:

- `unit` is the `ProductSellingModel.PricingTermUnit` picklist: `Months`,
  `Quarterly`, `Semi-Annual`, `Annual`. `Years` is accepted as an alias for
  `Annual`. Anything else (e.g. `Days`) raises `ConfigError`.
- An explicit `unit` must equal the resolved PSM's `PricingTermUnit`; the
  harness will not implicitly switch PBEs. Pin `selling_model: "<PSM Name>"`
  on the product entry when a SKU has multiple PBEs.
- `term` is for **TermDefined** products only. The platform rejects `EndDate`
  (and the SubscriptionTerm fields) on Evergreen / OneTime lines, so the
  config layer raises before the call goes out.
- The harness writes `SubscriptionTerm` and `SubscriptionTermUnit` **only**;
  it never writes `EndDate`, `PricingTerm`, or `PricingTermCount`. The
  platform derives `EndDate` (inclusive `start + term - 1 day`) and
  recalculates the pricing-term fields from your inputs + the PBE. Verify a
  term by reading all of those back.

Full schema in `scenarios/README.md` → *Subscription terms*.

### Recipes — explicit `end_date` (co-term / off-cycle)

When the demo needs a **specific** `EndDate` (co-terming a multi-line
quote to one calendar anchor; landing on a fiscal-quarter boundary; an
off-cycle ramp), pin `end_date:` alongside `term:`. The platform honors
the explicit date and prorates `PricingTermCount` against the actual span
(~0.27% drift for a 366-day "1×Annual" line).

```yaml
# Scenario-level co-term: every TermDefined line on the quote anchors to
# 2027-01-14 regardless of individual cadences.
scenarios:
  - account: "<billing-ready-account-name>"
    term: {count: 1, unit: Annual}
    end_date: "2027-01-14"
    products:
      - sku: "<term-defined-sku>"
      - sku: "<another-term-defined-sku>"
```

```yaml
# Per-line relative offset. Supported units: d, mo, q, y.
scenarios:
  - account: "<billing-ready-account-name>"
    products:
      - sku: "<term-defined-sku>"
        term: 12
        end_date: "12mo"   # 12 calendar months from StartDate (day-clamp)
      - sku: "<quarterly-term-sku>"
        term: {count: 4, unit: Quarterly}
        end_date: "3q"     # 9 calendar months
```

Rules for `end_date:`:

- **Requires a `term:`**. The platform still needs `SubscriptionTerm` for
  billing-schedule derivation; `end_date` only overrides the anchor.
- **TermDefined only.** Evergreen / OneTime reject `EndDate`; the config
  layer raises before the call goes out.
- **Units:** `d` (days), `mo` (calendar months, day-clamped), `q` (= 3 mo),
  `y` (= 12 mo). Bare `m` is **rejected** (ambiguous between months /
  minutes / meters — spell it `mo`).
- **Forms:** absolute ISO date (`"2027-01-14"`), bare int = days (`364`),
  or `"<n><unit>"`.
- **Forward-only.** Zero / negative offsets reject. Range 1d–20y.
- **Line wins over scenario.** A line that pins its own `end_date:`
  overrides the scenario default for just that line.
- **`EndDate` wins pricing math.** `PricingTermCount` is computed from
  `(EndDate − StartDate) / 365` regardless of the `SubscriptionTerm`
  value. Keep `term:` and `end_date:` consistent or the readback will
  surprise you. (See `CONTRACTS.md` → *Probed edge cases*.)
- **One `BillingSchedule` per `OrderItem` at activation.** A
  multi-year deal is **not** fanned out into per-period rows at
  activation — it's a single row spanning the deal, with
  `BillingTerm = 1` / `BillingTermUnit` = PSM cadence and
  `TotalAmount` prorated against the actual `(EndDate − StartDate)`
  span (same 365-day math as `PricingTermCount`). Periodic
  invoicing advances `NextBillingDate` lazily as invoices post.
  Monthly-SOM short spans (28- and 30-day) have a known proration
  anomaly. See `docs/followups.md` → *Monthly-Advance short-span proration
  denominator* before generalizing that math.

Full schema in `scenarios/README.md` → *Explicit `EndDate` overrides*.

### Recipes — settlement (credit and payment after the Posted invoice)

```bash
python -m scripts.txn_data_harness.cli plan --target-org <sf-alias> \
  --config scripts/txn_data_harness/scenarios/invoice_ingestion/17-settlement.yaml
python -m scripts.txn_data_harness.cli run --target-org <sf-alias> \
  --config scripts/txn_data_harness/scenarios/invoice_ingestion/17-settlement.yaml \
  --concurrency 1
python -m scripts.txn_data_harness.cli inspect --latest --json   # read the "settlement" block
```

- `target_stage: credit_applied | payment_applied` needs a `settlement:` block
  (schema: `scenarios/README.md` → *Settlement*). Valid on all three kinds.
- The manifest records `application_level` (+ source), `settlement_baseline`
  (what the platform applied at post), credit memo / payment ids, application
  record ids, amounts, `payment_mode` and the invoice balance after.
- Continue a Posted manifest: `cli step --manifest <id> --to-stage
  payment_applied`, adding `--config` with a `settlement:` scenario when the
  manifest has no block yet (a run that stopped at `invoice_posted`).
- `--concurrency 1` is required when a settlement target shares its account
  with another transaction in the batch (`cli run` refuses otherwise; `cli
  plan` warns): posting an invoice applies the account's open payment balance.
- Only the payment stage needs the application level (the credit reads its
  rows back from both junctions). A level that could not be read fails the
  payment stage. After a transient settings read failure (5xx, timeout,
  network) with no evidence on the invoice, the failure is transient: a later
  retry may succeed. In either case `cli step ... --to-stage payment_applied
  --application-level line|header` pins it (before the target is reached). Once the payment is planned the level is
  fixed (an apply refused with `INVALID_FIELD` on `appliedToId` needs a new
  run with `settlement.application_level` pinned).
- At most one credit and one payment are created per run. After a 5xx or a
  lost response the write is never re-sent; the stage looks the record up by its tag for a short wait (15 s) and fails only if it has not appeared; a `cli step` resume keeps looking it up. A refused write created nothing; rerunning sends the same
  write again and will normally be refused again (new options need a new
  run). A memo in `Error` / `Canceled` / `Voided`, two records under a tag,
  a reversed application, a memo not applied in full (its
  `TotalAmountWithTax`) to this invoice, a recorded credit memo that can no
  longer be read (deleted, or no access), a payment applied beyond its
  planned target, or a `NetCreditsApplied` mismatch mean the run cannot
  settle: report it; a new run is the only recovery.
- The settlement block is fixed once recorded (when the first settlement
  step starts). A `--config` that differs from it is refused, naming the
  keys: different options need a new run. `payment_applied` refuses a block
  without `payment` (stop at `credit_applied` for a credit only).
- `cli step` uses the manifest's `account_id`; an `--account` name is accepted
  when the manifest's Id is among the accounts with that name, else refused. Amounts round to the invoice currency's
  decimal places (KWD = 3, JPY = 0).
- Line Level and Header Level are live-verified on 264. Contract:
  `docs/contracts-billing-settlement.md`.

## Decision Flow

```mermaid
flowchart TD
  startNode[Need Sales Data] --> planNode[cli plan]
  planNode --> saneNode{Targets Look Correct}
  saneNode -->|No| adjustNode[Adjust Config Or Alias]
  adjustNode --> planNode
  saneNode -->|Yes| smokeNode[Run Smoke Scenario]
  smokeNode --> inspectNode[Inspect Manifest]
  inspectNode --> verifiedNode{Reached Expected Stage}
  verifiedNode -->|No| diagnoseNode[Read Error And Continue Or Cleanup]
  verifiedNode -->|Yes| scaleNode[Run Volume Scenario]
```

## Verification Queries

Use ids from the manifest:

```bash
sf data query --target-org <sf-alias> -q "
  SELECT Id, OrderNumber, Status FROM Order WHERE Id = '<orderId>'"

sf data query --target-org <sf-alias> -q "
  SELECT Id, InvoiceNumber, Status, TotalAmount, Description
  FROM Invoice WHERE Id = '<invoiceId>'"
```

For settlement (`credit_applied` / `payment_applied`), run the read-only
verifier on the manifest: `python -m scripts.txn_data_harness.cli verify --target-org <sf-alias> --manifest <run_id>`. It reads the manifest's `invoice_id` and
`payment_ids`; report its checked and skipped counts (a skip carries a reason
and is not a pass). Use SOQL only for what it does not check, e.g. the credit
memo by `credit_memo_ids`:

```bash
sf data query --target-org <sf-alias> -q "
  SELECT Id, Status, Balance, TotalAmountWithTax FROM CreditMemo
  WHERE Id = '<creditMemoId>'"
```

For Posted invoice linkage after `post`:

```bash
sf data query --target-org <sf-alias> -q "
  SELECT Id, InvoiceNumber, Status, TotalAmount
  FROM Invoice WHERE ReferenceEntityId = '<orderId>'"
```

## Stop Conditions

Stop and ask for guidance when:

- The plan caps a scenario unexpectedly, especially from `post` to `order`.
- A product fails PST placement; a clean PricebookEntry is not enough for bundles
  whose mandatory slots need user input, or other products needing unsupported
  configuration. **Default-configured bundles** (example: `QB-COMPLETE` from
  the bundled QB demo dataset; any default-configured bundle works) **do** place
  — PST expands the component graph from defaults.
- A run reaches `post` in the manifest but org verification cannot find the
  invoice by manifest id.
- Cleanup is requested for invoices or BillingSchedules; explain that the harness
  cleanup recipe leaves invoices behind and deleting one outside Draft or Canceled
  requires **Delete Invoice and Invoice Lines**.
- A settlement manifest carries `settlement_warnings` you did not expect (rows
  at the other application level, platform-applied amounts in
  `settlement_baseline`, a capped credit) — report them before scaling up.

## Cleanup Reminder

Use `docs/guides/txn-data-harness.md` cleanup recipes. Delete what is deletable
from manifest ids: assets/orders, then quote, then opportunity. Revert activated
orders to Draft before deleting. Invoices and BillingSchedules remain; manual
invoice deletion outside Draft or Canceled requires **Delete Invoice and Invoice
Lines** (`PermissionsBillingInvoiceSuperUser`). One permission source is
`RLM_DeleteInvoices` through `RLM_RCB`. Verify the current user's effective access
with `SELECT PermissionsBillingInvoiceSuperUser FROM UserPermissionAccess`.
Settlement payments, credit memos and their application records also remain.
