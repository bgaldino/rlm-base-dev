# Transaction Data Harness

Generate realistic, high-volume Revenue Cloud demo data by driving the **real
transaction lifecycle** against a target org. Three scenario kinds:

```text
kind: sales_txn_quote (default) — (Opportunity) → Quote → Order (createOrderFromQuote) → Activate → Draft Invoice → Posted Invoice → (Credit) → (Payment)
kind: sales_txn_order           — Order (PST direct-place) → Activate → Draft Invoice → Posted Invoice → (Credit) → (Payment)
kind: invoice_ingestion         — POST /commerce/invoicing/.../actions/ingest → Draft (or Posted) Invoice (CreationMode=External) → (Credit) → (Payment)
```

Every kind can continue past the Posted invoice into two **settlement**
stages: `credit_applied` (a credit memo applied to the invoice) and
`payment_applied` (a processed payment created after the invoice posts and
applied to it), driven by a scenario `settlement:` block. The org's Credit,
Payment and Refund Application Level is read once by the payment stage and
decides whether the payment is applied to invoice lines (Line Level) or the
invoice (Header Level); the credit stage needs no level.
Both levels are live-verified on 264. Contract:
[`contracts-billing-settlement.md`](contracts-billing-settlement.md);
examples: [`assets/scenarios/sales_txn_quote/17-settlement.yaml`](../assets/scenarios/sales_txn_quote/17-settlement.yaml),
[`assets/scenarios/invoice_ingestion/17-settlement.yaml`](../assets/scenarios/invoice_ingestion/17-settlement.yaml).

The two PST kinds share the same post-Order tail (Activate → Invoice → Post);
only the head differs. `sales_txn_order` places an Order via PST directly (no
Quote), then writes the `AppUsageAssignment(AppUsageType =
RevenueLifecycleManagement)` row that gates the Revenue Cloud assetization
pipeline — without it, activation is a silent no-op (no BillingSchedule, no
Asset, no AsyncOperationTracker). See
[`contracts-sales-txn-order.md`](contracts-sales-txn-order.md) for
the live-verified contract and
[`assets/scenarios/sales_txn_order/16-direct-orders.yaml`](../assets/scenarios/sales_txn_order/16-direct-orders.yaml) for a
ready-to-run example.

`Invoice`, `InvoiceLine`, and `BillingSchedule` are **system-generated** by the
billing engine (`createable: false`) — they cannot be bulk-loaded via SFDMU. The
only way to mint them is to call the same Connect/Business APIs the product uses.
This tool does exactly that, scenario by scenario, and records every id it creates
in a per-run manifest.

The `invoice_ingestion` path is **standalone billing** — it skips PST/Order/
Activate/BillingSchedule entirely and mints an `Invoice` (with
`CreationMode = External`) plus its `InvoiceLine`s in a single typed
Composite-Graph call. Both Draft (`target_stage: invoice_draft`, default for
this kind) and Posted (`target_stage: invoice_posted`) are live-verified. Posted
ingestion requires an active non-taxable `TaxTreatment` in the org
(`IsTaxable=false`, `Status=Active`); the harness discovers it at bootstrap
and stamps `taxTreatmentId` on every line. Without one, `ingest_invoice`
raises `LifecycleError` with seed instructions. Tax-on Posted ingestion
(`taxable: true` lines, with explicit `InvoiceLineTax` graph records) is
also live-verified and additionally requires an active **taxable**
`TaxTreatment` (`IsTaxable=true`, `Status=Active`). Examples:
[`assets/scenarios/invoice_ingestion/15-standalone-billing-draft.yaml`](../assets/scenarios/invoice_ingestion/15-standalone-billing-draft.yaml),
[`assets/scenarios/invoice_ingestion/15-standalone-billing.yaml`](../assets/scenarios/invoice_ingestion/15-standalone-billing.yaml) (non-taxable Posted),
and [`assets/scenarios/invoice_ingestion/15-standalone-billing-taxable.yaml`](../assets/scenarios/invoice_ingestion/15-standalone-billing-taxable.yaml) (tax-on Posted);
contract in [`contracts.md`](contracts.md) → *Invoice Ingestion*.

It is **standalone** — not part of `prepare_rlm_org`. Each run is **additive**
(new records every time, tagged with a run id). With no config it auto-discovers a
billing-ready account and a billable product; config lets one run mix shapes.

> Full how-to (verification steps, troubleshooting, cleanup recipes) lives in
> [`docs/guides/txn-data-harness.md`](../../../docs/guides/txn-data-harness.md).
> The live-verified endpoint/body/async contracts are locked in
> [`contracts.md`](contracts.md) — read it before changing `lifecycle.py`.

## Currency selection

Sales transaction scenarios resolve PBEs in the account's currency by default.
Use a scenario or product `currency:` pin to select another currency; the full
product pool must agree on one currency. `plan` reports the selected currency
and PBE id, and new manifests preserve that selection for resume. See the
[scenario field reference](scenario-files.md#multi-currency-product-selection)
for precedence, single-currency behavior, and an override example.

## Quick start

```bash
# Dry run — resolve auth + discovery and print the plan; NO writes.
python3 "<skill_dir>/scripts/txn_harness.py" plan --target-org <your-sf-alias>

# One full chain to a Posted invoice.
python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <your-sf-alias> --count 1 --target-stage invoice_posted

# 25 transactions, 4 in parallel.
python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <your-sf-alias> --count 25 --concurrency 4

# Config-driven mixed run (billable + pipeline-only accounts).
python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <your-sf-alias> --config "<skill_dir>/assets/config.example.yaml"
```

All commands are in `txn_harness.py`: `plan` and `run` as above, and `inspect`, `step`, `report`,
`verify`, `quote-to-cash`, `unapply`, `apply-rules`, `credit-memo`, `write-off`, `refund`, `invoice-run`, `payment-schedule` and `prune` commands for humans and AI agents that need smaller composable
actions:

```bash
python3 "<skill_dir>/scripts/txn_harness.py" inspect --latest
python3 "<skill_dir>/scripts/txn_harness.py" step --target-org <your-sf-alias> \
  --manifest <run-id-or-path> --account "<account-name>" --to-stage invoice_draft
python3 "<skill_dir>/scripts/txn_harness.py" report <base-run-id>           # batch summary from disk
python3 "<skill_dir>/scripts/txn_harness.py" verify --target-org <your-sf-alias> --latest   # read-only billing checks, newest manifest only
python3 "<skill_dir>/scripts/txn_harness.py" quote-to-cash --target-org <your-sf-alias>  # one quote to an applied payment, then verify (writes records)
python3 "<skill_dir>/scripts/txn_harness.py" unapply --target-org <your-sf-alias> --manifest <run-id>  # reverse a run's payment and credit applications
python3 "<skill_dir>/scripts/txn_harness.py" apply-rules --target-org <your-sf-alias> --account "<account-name>"  # apply the account's open balances by the Billing Settings rules (writes records)
python3 "<skill_dir>/scripts/txn_harness.py" credit-memo --target-org <your-sf-alias> --invoice <invoice-id> --amount 25  # standalone credit memo: generate Draft, post, apply to the invoice, verify (writes records)
python3 "<skill_dir>/scripts/txn_harness.py" write-off --target-org <your-sf-alias> --invoice <invoice-id>  # write off a Posted invoice's open balance, then verify (writes records)
python3 "<skill_dir>/scripts/txn_harness.py" refund --target-org <your-sf-alias> --payment <payment-id>  # refund a payment's open balance without a gateway, then verify (writes records; --credit-memo for a memo)
python3 "<skill_dir>/scripts/txn_harness.py" invoice-run --target-org <your-sf-alias> --account "<account-name>"  # run an invoice scheduler now for one account, then verify (writes records; --post for Posted)
python3 "<skill_dir>/scripts/txn_harness.py" payment-schedule --target-org <your-sf-alias> --invoice <invoice-id>  # give a Posted invoice a payment schedule (or check its own), then verify (writes records)
python3 "<skill_dir>/scripts/txn_harness.py" prune --older-than 7d          # dry run; --confirm to delete
```

Stage-by-stage procedure and the `verify_quote_to_cash` CCI task:
[`docs/guides/quote-to-cash-runbook.md`](../../../docs/guides/quote-to-cash-runbook.md).

## ⚠ `--target-org` takes an *sf CLI* alias, not a CCI alias

CCI and the `sf` CLI use **different alias registries**. This tool talks to the
`sf` CLI only, so `--target-org` must be an **sf alias or username**. If a CCI alias
maps to a differently named sf alias, pass the **sf** alias:

```bash
python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <sf-alias> ...       # sf alias or username
python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <cci-alias> ...      # fails if not also an sf alias
```

## CLI flags

| Flag | Default | Purpose |
| ------ | ------- | ------- |
| `--target-org` | *(required)* | Target org: sf alias or username (NOT a CCI alias). Named once; a second or a blank one is refused. |
| `--config` | — | YAML/JSON config file (all fields optional). |
| `--count` | 1 | Transactions to generate. Overrides `defaults.count` in a config, but **per-scenario `count:` wins** (precedence: builtins < config `defaults` < CLI < per-scenario). To shrink a multi-scenario config for a smoke run, edit the per-scenario `count:` rather than passing `--count`. |
| `--target-stage` | `invoice_posted` | How far to run: `opportunity_created`\|`quote_placed`\|`order_draft`\|`order_activated`\|`usage_upload`\|`invoice_draft`\|`invoice_posted`\|`credit_applied`\|`payment_applied`. The settlement stages need a scenario `settlement:` block, so set them in a config. |
| `--account` | auto | Pin the account by **Name**. |
| `--product` | auto (QB-preferred) | Pin the product by **SKU**. |
| `--with-opportunity` | off | Prepend an Opportunity the quote links to. |
| `--opportunity-stage` | first open | Pin the Opportunity `StageName`. |
| `--concurrency` | 4 | Parallel scenario workers (thread pool). |
| `--poll-timeout` | 180 | Async poll timeout (seconds) per billing step. |
| `--max-retries` | 2 | Retries for **transient** scenario failures (resumes from last checkpoint); `0` disables. |
| `--api-version` | `68.0` | API version; `latest` queries the org for newest. |
| `--transport` | `requests` | `requests` (native) or `cli` (`sf api request rest` proxy). |
| `--no-probe` / `--keep-probes` | — | **Reserved, currently no-ops** (the discovery PST probe is not implemented — see Limitations). |
| `--dry-run` | off | On `run`: resolve and print the plan, as `plan` does; no writes. On the other commands that write: see below. |
| `-v` / `-vv` | warn | INFO / DEBUG logging. |

The flags above are those of `plan` and `run`; `<command> --help` lists the others.

**`--dry-run` on a command that writes** (`step`, `rate`, `quote-to-cash`, `unapply`, `apply-rules`,
`credit-memo`, `write-off`, `refund`, `invoice-run`, `payment-schedule`) prints the org, the command
and what it was asked to act on. It does not read the org and checks nothing. Without `--dry-run`
these commands write at once; there is no question first.

Exit codes: `0` success · `1` a scenario, a step or a check failed, or `step` or `rate` refused the work ·
`2` bad options, no `sf`, no sign-in to the org, a missing Python package, a run file that cannot be
read, or `unapply` or a command for one account, invoice, payment or credit memo refused the work · `3` discovery/resolution · `4` bad config, or no writable folder for run files (`3` and `4`:
`plan`, `run` and `quote-to-cash` only, refused before any write).

### Output & progress

A startup line announces the batch, then one line prints **as each scenario
completes** (completion order, not submission order):

```text
Running 10 scenario(s) across 1 spec(s), concurrency=3, run base DEMO-<timestamp> ...
[1/10] DEMO-<timestamp>-001: OK reached=post order=<order-id> manifest=.../out/....json
[2/10] DEMO-<timestamp>-004: FAILED reached=order order=<order-id> manifest=.../out/....json
...
Done: 9/10 scenario(s) succeeded. Manifests in .../out/
```

With `-v` (INFO) / `-vv` (DEBUG) each lifecycle step also logs, **prefixed with the
emitting scenario's run id** (`DEMO-<timestamp>-004 | order <order-id> activated`)
so interleaved output from concurrent workers stays attributable. Lines outside
any scenario (discovery, etc.) use `-` as the prefix. Errors always print
regardless of `-v`.

After the batch, a report is written to `out/<base_run_id>-report.json` (and a
`.md` companion) with success/failure counts, a histogram of how far each scenario
got, poll/link warnings, and a failure-signature rollup. Regenerate it later with
`cli report <base_run_id>`.

### Transient-failure retries

A flaky lifecycle (async billing polls, row locks, rate limits) is the common
failure mode. Failures are classified (`failure.py`): **transient** ones — network
timeouts, `UNABLE_TO_LOCK_ROW`, `REQUEST_LIMIT_EXCEEDED`, HTTP 429/5xx — are
retried up to `--max-retries` times (default 2) with exponential backoff,
**resuming from the last checkpointed stage** rather than redoing completed steps.
**Deterministic** failures (a missing field, a precondition like "quote_id is
required before order") fail fast and are never retried. The manifest records the
`attempts` count and the final `failure_class`.

Activation is checkpointed only after both derived-record barriers complete:
BillingSchedule polling and asset polling. Draft invoice ingestion retries only
when a transient failure occurs before any invoice id is observed; once an invoice
id is known, the manifest records it and the run stops instead of replaying the
ingest graph.

## Lifecycle stages

The PST chain (`kind: sales_txn_quote`, the default — `sales_txn_order` shares
the same stage list minus `quote_placed`) progresses through these stages. The
ingestion path (`kind: invoice_ingestion`) runs a single `ingest_invoice` step
that creates an `Invoice` directly — Draft or Posted, depending on
`target_stage` — and an optional `promote_to_posted` step for the
Draft→Posted resume case; it has no Quote/Order/Activate/BillingSchedule.
All three kinds share the two settlement stages after `invoice_posted`.

`target_stage` is hierarchical — each stage runs everything before it.

| Stage | Produces | Needs a BillingAccount? |
| ----- | -------- | ------------------------ |
| `opportunity_created` | Opportunity (opt-in head) | no |
| `quote_placed` | Quote (+ line) via Place Sales Transaction (`sales_txn_quote` only) | no |
| `order_draft` | Order — `sales_txn_quote` via `createOrderFromQuote`; `sales_txn_order` via PST direct-place + `AppUsageAssignment` | no |
| `order_activated` | Activated Order → BillingSchedule(s) + Asset(s) | **yes** |
| `usage_upload` | TransactionJournal consumption rows for opted-in usage lines | **yes** |
| `invoice_draft` | Draft Invoice (+ lines), tagged | **yes** |
| `invoice_posted` | Posted Invoice (InvoiceNumber assigned) | **yes** |
| `credit_applied` | Credit memo applied to the Posted invoice (`settlement.credit`; no-op without it) | **yes** (PST kinds) |
| `payment_applied` | Processed payment created and applied (`settlement.payment`; required: refuses without it) | **yes** (PST kinds) |

An account **without** a BillingAccount still goes `quote → order` (useful
pipeline + order demo data), but **activation** generates BillingSchedules and
Assets that require the account's billing setup, so the tool **auto-caps** such
scenarios at `order` and warns, rather than failing the run. This lets one config
mix billable-account invoices with pipeline-only-account orders in the same run.
The bundled QB example configs use **Infinitech** as the billing-ready account
and **Global Media** as the pipeline-only account; substitute equivalent account
names for another dataset.

## Config

All fields optional — anything omitted is auto-discovered. Precedence
(most-specific wins):

```text
per-scenario field  >  CLI flag  >  config `defaults`  >  built-in default
```

**Full scenario schema** (every field, types, defaults) and **what makes an
account/product a valid target** are documented in
[`scenario-files.md`](scenario-files.md), alongside ready-to-run example
configs (smoke test, pipeline quotes, draft/posted invoices, mixed stages,
multi-account, product/quantity spreads, randomized discounts, usage
consumption, and term/end-date examples). Start there.

[`assets/config.example.yaml`](../assets/config.example.yaml) is a single-file worked example.
With no `scenarios:` block, a single spec runs and `volume.scenarios` sets its
count.

### Targets, bundles, and usage (at a glance)

- **Account** — exists by Name to reach `quote`/`order`; needs a
  **`BillingAccount`** to reach `activate`/`invoice`/`post` (else auto-capped at
  `order`). The bundled QB examples use `Infinitech` for a billing-ready account
  and `Global Media` for a pipeline-only account; substitute equivalents for
  your dataset.
- **Product** — needs an active `PricebookEntry` on the **standard** pricebook.
- **Subscription term** — per-line `term: {count, unit}` (or bare int) for
  `TermDefined` products drives `SubscriptionTerm` / `SubscriptionTermUnit`;
  the platform derives `EndDate` from those + `StartDate`. Defaults to the
  PSM's discovered
  `PricingTerm`/`PricingTermUnit`; falls back to `(12, Months)`. SKUs with multiple PBEs
  remaining after selected/account currency filtering need an explicit
  `selling_model:`. Evergreen / OneTime lines reject `term`.
  See `scenario-files.md` → *Subscription terms* for the rules and
  `assets/scenarios/sales_txn_quote/13-multi-year-terms.yaml` for worked examples.
- **Explicit `end_date` override** (optional) — when set, the harness
  writes a calendar `EndDate` on the line and the platform prorates
  `PricingTermCount` against the actual span. Forms: absolute ISO date
  (`"2027-01-14"`), bare int days (`364`), or suffixed offset
  (`"364d"` / `"12mo"` / `"3q"` / `"1y"`). Supported units: `d`/`mo`/`q`/`y`
  (bare `m` is rejected as ambiguous — spell it `mo`). Co-term shorthand:
  pin `end_date:` at scenario level and every TermDefined line anchors to
  the same date. Requires an accompanying `term:`; TermDefined-only. See
  `scenario-files.md` → *Explicit `EndDate` overrides*.
- **Multi-line via a product pool** — a scenario's `products:` list is a pool; each
  transaction places a random non-empty subset as flat lines (per-line qty/discount
  ranges). One SKU per quote is just a one-entry pool.
- **Bundles work for default configurations** — the tool sends one flat line, but
  PST expands the bundle's default component graph server-side and returns the
  configured child lines. `QB-COMPLETE` is the confirmed bundled-QB example. You
  cannot influence attribute or selling-model choices from YAML; bundles that
  require user input on mandatory slots will fail to place. See **Bundles caveat**
  below for the known invoice-poller workaround.
- **Settlement is opt-in** — a `settlement:` block with `credit:` (`amount` or
  `percent`, optional `lines`, `tax_strategy`) and/or `payment:` (`amount:
  exact` by default, a number, or `percent`; optional `lines`) runs
  `credit_applied` / `payment_applied` after the Posted invoice. The manifest
  records `application_level`, `credit_memo_ids`, `payment_ids`, the
  application record ids, the amounts applied and a `settlement_baseline` of
  anything the platform applied at post. Settlement batches with more than one
  transaction on an account need `--concurrency 1` (`cli run` refuses
  otherwise). `cli step --application-level line|header` sets the level
  until the payment is planned; at most one credit and one payment are
  created per run. A refused write can be rerun (it is normally refused
  again; new options need a new run) and a retryable 4xx (429, 420, a lock)
  retries; these need a new run: a write whose outcome stayed unknown and
  whose record never appeared, a memo in `Error` / `Canceled` / `Voided`, two
  records under one tag, a reversed application, a memo not applied in full
  (its `TotalAmountWithTax`) to this invoice, a recorded credit memo that can
  no longer be read (deleted, or no access), a payment applied beyond its
  planned target, and a `NetCreditsApplied` mismatch. The settlement block is
  fixed once a settlement step records it on the manifest; `cli step
  --config` supplies it only to a manifest without one. Amounts round to the
  invoice currency's `CurrencyType.DecimalPlaces`. See `scenario-files.md` →
  *Settlement*.
- **Usage / consumption is opt-in** — add a per-product `usage:` block to write
  `TransactionJournal` rows after activation. `target_stage: usage_upload` stops
  after journals so you can run `cli rate --target-org <sf-alias>` once for the batch;
  rating is org-wide and asynchronous. See `scenario-files.md` →
  *Usage-based products* and `assets/scenarios/sales_txn_quote/12-usage-consumption.yaml`.

## Auth & transport

- **Token + instance URL** come from two `sf` CLI calls — the token from
  `sf org auth show-access-token`, the (non-secret) instance URL from
  `sf org display`. The token is held in memory for the run only: never written
  to disk, never logged, and **never passed *to* the `sf` CLI** (we read it out,
  we don't feed it in).
- **`requests` (default)** — native `requests.Session` with connection pooling and
  bounded retry/backoff. Sessions aren't thread-safe, so each worker gets its own
  (thread-local); all workers share the read-only token + instance URL.
- **`cli` fallback** (`--transport cli`) — shells out to `sf api request rest
  --include`, so our process sends no token (BillingSettings is read with `sf
  project retrieve start`, bounded by `--wait 1` and a 90 s timeout). The status line it prints gives the real HTTP
  status, so a 4xx refusal and a 5xx are told apart as on `requests`. Retries
  are the CLI's own (its HTTP library's defaults: GET/PUT/DELETE/HEAD retried
  up to twice on 5xx/429/network errors; POST and PATCH never), not the
  harness's backoff. Maximally stable if the CLI ever stops surfacing tokens,
  at the cost of a process spawn per call. JWT/connected-app auth is outside
  the current command surface.

## Manifests & cleanup

Every scenario writes `scripts/txn_data_harness/out/<run_id>.json` listing all ids it
created (quote, order, billing schedules, assets, invoice, and for settlement
runs the credit memo, payment and application records). This directory is
**git-ignored** — it's runtime output, not source. The manifest is the source of
truth for verification and cleanup. That path is from a clone's root: run from another
folder (a plugin install), the same path, `scripts/txn_data_harness/out/`, sits under the
folder you ran from, or under `RLM_OUTPUT_ROOT`, and later commands find a run only from
that same folder.

The manifest is **checkpointed after every completed lifecycle stage**
(write-then-rename, so the file on disk is always valid JSON), not just on
completion. If the process is
killed or crashes mid-run, every scenario that had started still leaves a manifest
recording the ids created so far — so the partial org records can be found and
cleaned up. Within a run, a **transient** failure is retried from that last
checkpoint (see *Transient-failure retries*). Across invocations there is no
automatic resume — re-running `cli run` starts a fresh batch — but the
`cli step --manifest <id> --to-stage <stage>` command will continue a specific
manifest from its `reached_stage` (clean up unwanted partials from their manifests
first).

Old manifests accumulate in `out/`; prune them by age with
`cli prune --older-than 7d` (dry run by default; `--confirm` to delete — only the harness's
own `DEMO-*.json` run files in `out/` are ever touched, so another tool's `.json` there is left
alone). That `out/` moves with the folder you run from (or `RLM_OUTPUT_ROOT`), as above, so prune
from the folder the runs were written under.

**Drive cleanup from the manifest ids** — delete the ids the run recorded
(child → parent: assets/order, then quote, then opportunity). Records carry the
run id in `Description` for ad-hoc inspection, but standard description fields
are not a reliable SOQL cleanup key across orgs. In particular,
`Order.Description` is not filterable in this flow. Filter by manifest ids, not
by `Description`.

Deletability to assume:

- **Opportunities, Quotes, Assets** — deletable.
- **Activated Orders** — must be reverted to `Status=Draft` first (`sf data update
  record --sobject Order --record-id <id> --values "Status=Draft"`), then deletable.
- **Posted Invoices** — **not** deletable (only Draft/Canceled are; `Invoice.Status`
  isn't directly writable to Canceled). A `--target-stage invoice_draft` Draft invoice is.
- **BillingSchedules** — **not** deletable (system-managed: "insufficient access
  rights on object id").
- **Payments, credit memos and their application records** (settlement
  stages) — no delete, void or cancel path is probed; `cli unapply` reverses a
  run's applications, which leaves the payment and memo with open
  balances.
  An over-payment's unapplied rest stays on the payment and the account's next
  invoice posted through the post action may absorb it.

See [`docs/guides/txn-data-harness.md`](../../../docs/guides/txn-data-harness.md)
→ *Cleanup* for copy-paste recipes. There is no dedup/idempotency — re-running adds
a fresh batch with a new run id (by design).

## Known limitations

- **Bundles from a scenario: default configuration only.** The harness submits one flat input
  line per `products:` entry; PST expands a bundle's default component graph
  server-side, so default-configured bundle SKUs (example: `QB-COMPLETE`) place,
  activate, and post cleanly in the bundled QB dataset. You cannot drive
  attribute values or selling-model choices for child slots — only
  default-configured bundles succeed from a scenario. To choose non-default
  children in place of the defaults, call
  `lifecycle.place_sales_transaction(..., bundle_links=lifecycle.resolve_bundle_links(client, lines))`
  from Python; it still sets no attribute values. Contract:
  [`contracts-sales-txn-quote.md`](contracts-sales-txn-quote.md) →
  *Bundles with a saved composition*.
- **`--no-probe` / `--keep-probes` are no-ops.** The discovery PST probe (place a
  throwaway quote to prove a product before fanning out volume) was scoped but not
  implemented; the flags are reserved for it. Discovery currently surfaces
  candidates by `PricebookEntry` only — a clean PBE is necessary but not sufficient
  for a complex bundle to *place*. Pin a known-good SKU (example: `QB-API-FLEX`
  in the QB demo dataset; substitute any term-defined SKU on the standard
  pricebook for your dataset) if a product fails to place.
- **Concurrency is lightly tested.** Verified at `--concurrency 3`. Higher values
  are untested against Salesforce API limits and billing-engine async contention —
  raise gradually for large volume runs.
- **Designed for admin invocation.** The harness is verified end-to-end as an
  org **admin** — that is the assumed invoker. The minimal PSL/PS for a
  non-admin/integration user is out of scope and intentionally not specified
  here.
- **Standalone credit memo: measured on a one-line invoice at Line Level.**
  `cli credit-memo` applies the memo to the invoice by its id; how the platform
  spreads it over several lines, and Header Level, were not measured (verify
  checks whatever it wrote). A memo left open by a failed step is not retried
  or recorded in a manifest: the output names it. A memo still in Draft must be
  posted first; a Posted memo can be placed with `cli apply-rules` or by hand.
  Posting another invoice on the account while it is open may absorb it.
- **Negative invoice lines: conversion is the platform's.** Posting converts
  them when Billing Settings has the conversion on (as this repo's billing
  build does); the harness does not wrap the convert action, and `cli verify`
  checks only a negative line converted whole with no tax part.
- **Write-off: measured at Line Level; needs a reason code value.** `cli
  write-off` needs a value of the Credit Memo Reason Code picklist (default
  "Bad Debt"). A build with `collections` on (the default) ships "Bad Debt" in
  the `CreditMemoReasonCode` standard value set; an org built earlier, or
  without collections, has the picklist empty: add the value in Setup or deploy
  that value set. It writes off the whole open
  balance (the platform offers no partial amount). A payment unapplied after a
  write-off reopens the invoice, and a second write-off then succeeds;
  `cli verify` skips an invoice with two write-off memos. Header Level was not
  measured: there the write-off check skips, so `cli write-off` exits 1.
- **Refunds: no gateway, measured at Line Level.** `cli refund` records an
  External refund and applies it; it never calls a payment gateway, so no money
  moves (gateway refunds, including the repo's Refund button, need a
  `PaymentGateway`). A credit memo refund runs at Line Level only (Header Level
  was not measured). A refund left open by a failed apply is named in the
  output, not retried; with nothing applied it can be set to Canceled.
  `cli verify` checks a refund row unapplied by its measured Unapplied pair,
  but the harness does not unapply refunds.
- **Invoice runs and payment schedules: no payment run.** `cli invoice-run`
  creates a billing batch scheduler per call, which can't be deleted; it creates
  none when the account has nothing to invoice. `cli payment-schedule` leaves the
  item Draft and no payment batch is run: an item needs a saved payment method,
  and so a payment gateway, before a run will process it. It does not
  cancel an invoice's automatic schedule to make another. Measured at Line Level
  only.
- **Composite batching intentionally skipped.** The lifecycle is async-poll-bound,
  not request-bound, so Composite would save negligible wall-clock;
  scenario-level concurrency is the real win. See `contracts.md` for the
  rationale.

## Layout

The skill's folder. Run files are not in it: see *Manifests & cleanup* above.

```text
scripts/
  txn_harness.py       # the command, `cli` in this text; subcommands: plan/run/inspect/rate/step/report/verify/quote-to-cash/unapply/apply-rules/credit-memo/write-off/refund/invoice-run/payment-schedule/prune
  _shared/             # generated copies of helpers from the repository's scripts/ (do not edit)
  txn_data_harness/
    generate.py          # what `plan` and `run` do: spec resolution, concurrency loop (not a command)
    auth.py              # SfRestClient: transport-agnostic REST (requests | cli)
    discovery.py         # org introspection: accounts, products, pricebook, legal entity
    lifecycle.py         # lifecycle API calls, usage journals, and async polling contracts
    models.py            # shared execution models (Manifest, LineItem, resolved specs)
    runner.py            # resolved-plan execution, batching, checkpoint + retry policy
    steps.py             # composable step registry over lifecycle.py calls
    failure.py           # transient/deterministic/unknown failure classifier (retry decisions)
    report.py            # batch report: counts, stage histogram, failure-signature rollup
    manifests.py         # manifest write/load/list/inspect + retention prune helpers
    config.py            # YAML/JSON spec load + validate + merge
    handlers/            # one handler per scenario kind
assets/
  scenarios/           # example configs, by kind (scenario-files.md)
  config.example.yaml  # worked example
references/
  command-recipes.md   # AI-safe command recipes and verification rules
  contracts.md         # index of the live-verified endpoint/body/async contracts (read before editing lifecycle.py)
  open-probes.md       # open questions / anomalies / probes that would generalize a finding
```
