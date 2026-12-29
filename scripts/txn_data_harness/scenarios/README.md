# Transaction Data Harness — example scenario configs

Ready-to-run `--config` files for common demo-data shapes. Each is a small,
commented YAML you can run as-is or copy and tweak.

```bash
python -m scripts.txn_data_harness.cli run --target-org <sf-alias> \
    --config scripts/txn_data_harness/scenarios/sales_txn_quote/01-smoke-test.yaml [--dry-run]
```

Always `--dry-run` first — it resolves auth + discovery and prints the plan
(account, product, stages, any auto-caps) **without writing anything**.

> `<sf-alias>` is an **sf** CLI alias or username, not a CCI alias.

## The examples

Scenarios are grouped by [`kind`](#fields-by-kind) under one subfolder each:

- [`sales_txn_quote/`](sales_txn_quote/) — Opportunity → Quote → Order → Activate → Invoice → Post (the default chain).
- [`sales_txn_order/`](sales_txn_order/) — direct-Order PST, no Quote.
- [`invoice_ingestion/`](invoice_ingestion/) — Composite-Graph ingest, no PST chain.

### `sales_txn_quote/`

| File | Stage | Volume | What it's for |
| ---- | ----- | ------ | -------------- |
| `01-smoke-test.yaml` | `invoice_posted` | 1 | Fastest end-to-end proof: one full chain to a Posted invoice. **Run this first** on a new org. |
| `02-pipeline-quotes.yaml` | `quote_placed` | 40 | Opportunities + quotes only (no billing). Cheap, fast pipeline data; works on any account. |
| `03-activated-orders.yaml` | `order_activated` | 15 | Activated orders → Assets + BillingSchedules, but not invoiced. Installed-base / asset demos. |
| `04-draft-invoices.yaml` | `invoice_draft` | 10 | Draft invoices — demo the review/approval step; Draft invoices are deletable. |
| `05-posted-invoices-volume.yaml` | `invoice_posted` | 50 | Bulk billed invoices. The heavy one — run with `--concurrency`. |
| `06-mixed-stages.yaml` | mixed | 55 | A realistic spread: lots of pipeline, fewer activated, fewest billed. "Lived-in" org. |
| `07-multi-account.yaml` | `invoice_posted` + `order_draft` | 30 | Mixed-depth example: Infinitech reaches Posted; Global Media is explicitly held at `order_draft`. Missing profile is not proof of a platform activation limit. |
| `08-product-mix.yaml` | `invoice_posted` | 30 | Posted invoices across several SKUs so invoices aren't all one line item. |
| `09-quantity-spread.yaml` | `invoice_posted` | 35 | Same product, varied quantities → a range of invoice amounts (small/medium/large deals). |
| `10-randomized-discounts.yaml` | `invoice_posted` | 35 | Per-line discounts drawn from a range → a spread of discounted invoice amounts. |
| `11-randomized-product-mix.yaml` | `invoice_posted` | 25 | A product **pool** placed as a random non-empty subset → varied multi-line invoices (1–N lines, mixed SKUs, per-line qty + discount ranges). |
| `12-usage-consumption.yaml` | `usage_upload` | 5 | Usage-based products (`QB-DB`, `QB-TOKENS-PACK`) with `TransactionJournal` consumption rows against each activated asset. Stops after journals; kick off org-wide rating separately. |
| `13-multi-year-terms.yaml` | `invoice_posted` | 5 | Multi-year and non-month subscription cadences: 1-Annual, 3-Annual, bare-int (count-only) form, PSM-default fallback, and mixed terms on one quote. Exercises the per-line `(count, unit)` term model. |
| `14-end-date-overrides.yaml` | `order_activated` | 5 | Explicit `EndDate` override examples for co-terming and off-cycle spans: absolute anchors, day/month/quarter/year offsets, per-line overrides, and mixed cadence orders. |
| `17-settlement.yaml` | `payment_applied` | 2 | **Settlement** after the Posted invoice: a 10% credit then an exact payment (fully settled), and a fixed credit then a smaller fixed payment (partially paid). Run with `--concurrency 1` (both scenarios use one account). See [Settlement](#settlement). Both scenarios ran live at Line Level on 264 — see [`../docs/contracts-billing-settlement.md`](../docs/contracts-billing-settlement.md). |
| `20-quote-to-cash.yaml` | `payment_applied` | 1 | **Quote to cash** on one account: a 10% credit, then a payment for exactly what is left. The default config of `cli quote-to-cash` and the `verify_quote_to_cash` CCI task, which run it and then the verifier. Runbook: [`docs/guides/quote-to-cash-runbook.md`](../../../docs/guides/quote-to-cash-runbook.md). Ran live at Line Level on 264. |

### `sales_txn_order/`

| File | Stage | Volume | What it's for |
| ---- | ----- | ------ | -------------- |
| `16-direct-orders.yaml` | `invoice_posted` | 5 | **Direct-Order PST** — `kind: sales_txn_order`. Places an Order via the same `actions/place` endpoint with the Order/OrderAction/OrderItem graph (no preceding Quote), then writes the `AppUsageAssignment(RevenueLifecycleManagement)` row that gates the assetization pipeline before activating. Mirrors `sales_txn_quote/05-posted-invoices-volume.yaml` end-to-end (Activate → BillingSchedule + Asset → Draft invoice → Posted invoice) but exercises the order-path head. Live-verified on R262 — see [`../docs/contracts-sales-txn-order.md`](../docs/contracts-sales-txn-order.md). |

### `invoice_ingestion/`

| File | Stage | Volume | What it's for |
| ---- | ----- | ------ | -------------- |
| `15-standalone-billing-draft.yaml` | `invoice_draft` (ingest) | 5 | **Standalone billing path** — `kind: invoice_ingestion`. Skips the PST chain entirely; each transaction is a single typed Composite-Graph `POST` to `/commerce/invoicing/.../actions/ingest` that creates a **Draft** invoice (`CreationMode = External`) directly. Targets a billing-ready account (Infinitech) and a pipeline-only account (Global Media) to exercise the no-BillingAccount path. Every line is non-taxable in the supported config. Live-verified on R262 — see [`../docs/contracts-invoice-ingestion.md`](../docs/contracts-invoice-ingestion.md). Draft ingested invoices are deletable. |
| `15-standalone-billing.yaml` | `invoice_posted` (ingest) | 5 | Same ingest path as the Draft scenario above, but `target_stage: invoice_posted` — mints a Posted invoice directly. **Prereq:** the org must have an active non-taxable `TaxTreatment` (`IsTaxable=false`, `Status=Active`); the harness discovers it at bootstrap and stamps `taxTreatmentId` on every line. Without one, `ingest_invoice` raises `LifecycleError` with seed instructions (see the scenario YAML header). Every line is non-taxable in this scenario; tax-on Posted lives in `15-standalone-billing-taxable.yaml`. Live-verified on R262 — see [`../docs/contracts-invoice-ingestion.md`](../docs/contracts-invoice-ingestion.md). The harness cleanup procedure leaves invoices; manual deletion outside Draft or Canceled requires **Delete Invoice and Invoice Lines**. |
| `15-standalone-billing-expanded.yaml` | `invoice_posted` (ingest) | 4 | Companion stress scenario for the non-taxable Posted path. Same prereq as `15-standalone-billing.yaml` (active non-taxable `TaxTreatment`). Exercises shapes the canonical smoke doesn't: multi-line invoices, the `charge_amount` override (line bills at the override, not `quantity × unit_price`), per-line `description` + `line_start_date`/`line_end_date`, invoice-level `currency` override on a multi-currency org (EUR on a USD account), and explicit `invoice_date`/`due_date`/`posted_date` (not derived from defaults). Live-verified on R262 — see the **Verified Posted shapes** section in [`../docs/contracts-invoice-ingestion.md`](../docs/contracts-invoice-ingestion.md). |
| `15-standalone-billing-taxable.yaml` | `invoice_posted` (ingest) | 4 | **Tax-on Posted** — each `taxable: true` line ships its own `InvoiceLineTax` graph record in the same composite-graph POST. **Prereqs:** both an active non-taxable `TaxTreatment` (stamped on non-taxable lines) and an active taxable `TaxTreatment` (stamped on taxable lines, picked by `discovery.resolve_taxable_tax_treatment` with most-recent `CreatedDate`; override via `invoice.taxable_tax_treatment_name`). Covers uniform-rate, mixed taxable+exempt on one invoice, and per-line tax overrides (flat amount, different jurisdiction/rate). Live-verified on R262 — see the **Tax-on Posted Path** section in [`../docs/contracts-invoice-ingestion.md`](../docs/contracts-invoice-ingestion.md). |
| `17-settlement.yaml` | `payment_applied` (ingest) | 2 | **Settlement on ingested invoices** — ingests Posted (same non-taxable `TaxTreatment` prereq as `15-standalone-billing.yaml`), credits one line by name, pays 50% of the rest; a second scenario over-pays (120%). Run with `--concurrency 1`. The first scenario's shape ran live; the 120% over-payment ran live on the direct-order path, not from this file. See [Settlement](#settlement). |
| `18-negative-line.yaml` | `invoice_posted` (ingest) | 1 | **Negative invoice line converted to credit** — a 200.00 line and a −50.00 line (`charge_amount: -50`). With the build's Billing Settings, posting converts the negative line to a Posted credit memo applied to the positive line; the invoice keeps a 150.00 balance. Same `TaxTreatment` prereq as `15-standalone-billing.yaml`. Then `cli verify --latest` checks the converted balances and the memo. Ran live on 264 — see *Negative invoice lines* in [`../docs/contracts-billing-settlement.md`](../docs/contracts-billing-settlement.md). |

These are tuned for the **QuantumBit (QB)** demo org. The only values that are
org-specific are the **account names** (`Infinitech`, `Global Media`) and the
**product SKUs** (`QB-…`). Change those for a different org — everything else
(pricebook, legal entity, opportunity stage) is auto-discovered.

## Scenario schema

A config file has up to three top-level keys, **all optional**:

```yaml
defaults:     # broad settings applied to every scenario (a mapping)
volume:       # used ONLY when there is no `scenarios:` block
scenarios:    # an explicit list of shapes; each entry runs `count` times
```

### Per-scenario fields (and `defaults`)

Every field below is valid in a `scenarios:` entry **and** in the `defaults`
block (where it applies to all scenarios unless the scenario overrides it).

| Field | Type | Default | Meaning |
| ----- | ---- | ------- | ------- |
| `kind` | enum | `sales_txn_quote` | Scenario handler. `sales_txn_quote` (default) drives the Opportunity → Quote → Order (via `createOrderFromQuote`) → Activate → Invoice → Post chain. `sales_txn_order` skips the Quote — PST direct-places the Order, the harness writes the `AppUsageAssignment(RevenueLifecycleManagement)` row, and the post-Order tail is identical to the quote path. `invoice_ingestion` skips PST entirely and mints a Draft invoice through the Composite-Graph ingest API. Legacy aliases `sales_transaction` and `transaction` are **rejected** with a hint pointing at the new name. |
| `account` | string | auto | Account **Name** (not id). Omit → first account with the required billing and activation prerequisites, by account name (Infinitech on a default QB build). A pinned account without a `BillingAccount` profile can proceed when its contact/address prerequisites pass; otherwise the plan may cap at `order_draft`. |
| `target_stage` | enum | `invoice_posted` | How far to run. Valid set depends on `kind`: <br/>• `sales_txn_quote`: `opportunity_created` \| `quote_placed` \| `order_draft` \| `order_activated` \| `usage_upload` \| `invoice_draft` \| `invoice_posted` \| `credit_applied` \| `payment_applied` <br/>• `sales_txn_order`: `order_draft` \| `order_activated` \| `usage_upload` \| `invoice_draft` \| `invoice_posted` \| `credit_applied` \| `payment_applied` (no Opportunity, no Quote — R262 `Order` has no `OpportunityId` field) <br/>• `invoice_ingestion`: `invoice_draft` \| `invoice_posted` \| `credit_applied` \| `payment_applied` (Posted requires an active non-taxable `TaxTreatment` in the org; see the `kind: invoice_ingestion` section below). Defaults to `invoice_draft` for this kind. <br/>Hierarchical — each stage runs all stages before it. `usage_upload` writes TransactionJournals for any line that declares a `usage:` block (skipped silently otherwise); see [Usage-based products](#usage-based-products) below. `credit_applied` / `payment_applied` need a `settlement:` block; see [Settlement](#settlement). |
| `with_opportunity` | bool | `false` | **`sales_txn_quote` only.** Prepend an Opportunity the quote links to. (`target_stage: opportunity_created` implies one even if this is false.) Rejected at parse time for `sales_txn_order` (R262 `Order` has no `OpportunityId` field) and `invoice_ingestion` (no Opportunity step). |
| `opportunity_stage` | string | first active open stage | **`sales_txn_quote` only.** Pin the Opportunity `StageName` per scenario. Must be active and open in the org; invalid or closed values fail before any write, with no fallback. Different scenarios can choose different stages. Rejected for `sales_txn_order` and `invoice_ingestion`. |
| `opportunity_close_date` | ISO date, `today`, or signed day offset (`+30`, `-15`) | frozen `as_of + 30 days` | **`sales_txn_quote` only.** Resolves per scenario against the plan's frozen `as_of`; the resolved ISO date is stored in the frozen row and manifest so continuation does not move it. Rejected for `sales_txn_order` and `invoice_ingestion`. |
| `product` | string | auto (QB-preferred) | Product **SKU** for a single-product pool. Shorthand for a one-entry `products:` list. |
| `products` | list | — | The line **pool**: a list of entries with `sku` and optional per-product fields documented below, including `quantity`, `discount`, `selling_model`, and `currency`. Each transaction places a **random non-empty subset** of the pool as **multiple** quote lines (a 3-entry pool yields 1–3 lines; if the dice exclude everything, one entry is forced so every quote has ≥1 line). Per-entry `quantity`/`discount` override the scenario-level values for that entry. |
| `selection` | `random` \| `exact` | `random` | Sales transaction kinds only. `random` keeps the historical random non-empty subset behavior. `exact` places every `products[]` entry in declaration order on every transaction, including repeated SKUs; each entry keeps its own quantity, discount, term and other line overrides. |
| `min_lines` | positive integer | unset | Optional line-count lower bound for sales transaction kinds. With `selection: random`, setting either bound activates bounded selection: choose a line count uniformly between the effective minimum and maximum, then sample distinct product entries and emit them in config order. Unset bounds preserve the legacy random subset behavior. With `selection: exact`, the number of declared entries must meet this bound. |
| `max_lines` | positive integer | unset | Optional line-count upper bound for sales transaction kinds. Defaults to the product pool size when bounded random selection is active. Bounds cannot exceed the declared pool size; `selection: exact` requires the pool size to fit both bounds. |
| `quantity` | int ≥ 1, or `[min, max]` | `1` | Line quantity. A scalar fixes it; a `[min, max]` range draws an integer **per line** (so a pool/`count > 1` yields a spread). A `products[].quantity` overrides this for that entry. |
| `count` | int ≥ 1 | `1` | How many times to run this shape. |
| `discount` | number or `[min, max]` | none | Line-discount **percent** (0..100). A scalar (`10`) fixes it; a range draws a value **per line** (so `count > 1` yields a spread). May sit on the scenario or on a `products[]` entry (per-product wins, like `quantity`). |
| `start_date` | date / range / window | today | The quote line **StartDate** (the platform anchors the line's `EndDate` off this + the term). One date is drawn **per transaction** and applied to all of that quote's lines, so a range spreads quotes over time. Forms: exact (`"2026-03-15"`, `today`, `"+30"`/`"-15"` relative days); range list `["2026-01-01", "+90"]` or map `{from:…, to:…}`; window `{around: <anchor>, plus_or_minus: N}` (anchor ± N days, anchor defaults to today). |
| `term` | int, or `{count, unit}` | PSM default → `{12, Months}` | Subscription cadence for **TermDefined** lines only. Drives `QuoteLineItem.SubscriptionTerm` / `SubscriptionTermUnit`; the platform derives `EndDate` from those + `StartDate`. A bare int (`term: 36`) overrides count only — unit follows the resolved PSM. A map (`{count: 3, unit: Annual}`) sets both; `unit` must match the resolved PSM's `PricingTermUnit`. Picklist: `Months`, `Quarterly`, `Semi-Annual`, `Annual`. Alias: `Years -> Annual`. Range 1–120. Rejected on `Evergreen` / `OneTime` products. Falls back through line → scenario → `ProductSellingModel.PricingTerm` → `(12, Months)`. May sit on the scenario (default for all lines) or on a `products[]` entry (per-line wins). |
| `end_date` | ISO date, int (days), or `"<n><unit>"` | unset (platform derives) | **Optional** explicit `EndDate` override for **TermDefined** lines only. Requires an accompanying `term:` — a cadence is still needed for `SubscriptionTerm` / billing-schedule derivation. Forms: absolute (`"2027-01-14"` or a YAML date), bare int = days (`364`), suffixed offset (`"364d"`, `"12mo"`, `"3q"`, `"1y"`). Supported units: `d` (days), `mo` (calendar months, day-clamped), `q` (3 months), `y` (12 months). Bare `"m"` is **rejected** as ambiguous. Forward-only (zero/negative reject). Range 1d–20y. The override is resolved against the line's drawn `StartDate` at place time, so a scenario-level `end_date:` co-terms every line on the quote to the same calendar anchor. The platform honors the explicit date and prorates `PricingTermCount` against the actual span (~0.27% drift vs the derived 365/366-day default). |
| `settlement` | mapping | none | **All kinds.** Credit and payment options for the `credit_applied` / `payment_applied` stages: `application_level` (`auto` \| `line` \| `header`), `credit: {amount \| percent, lines?, tax_strategy?}`, `payment: {amount: exact \| <n> \| percent: <n>, lines?}`. Required when `target_stage` is a settlement stage (`payment_applied` needs `payment:`). A block set on a scenario with an earlier target is kept (and recorded on the manifest only when a settlement step starts); one inherited from `defaults` is dropped there. See [Settlement](#settlement). |
| `selling_model` | string | unpinned | Exact `ProductSellingModel.Name`; applied after currency filtering. Set on the scenario or per `products[]` entry. Multiple PBEs remaining in the selected currency require a model pin; duplicate PBEs with the same currency/model remain an error. |
| `currency` | three-letter ISO code | account currency | **Sales transaction kinds:** selects the PBE currency and transaction header currency. Set in `defaults`, on the scenario, or per `products[]` entry (entry wins). Codes are normalized to uppercase; an explicit `null` returns to the account default. Every product in a pool must resolve to the same currency. Missing currency/model combinations fail before writes. On single-currency orgs omit this pin; `CurrencyIsoCode` is absent. Invoice ingestion keeps its separate `invoice.currency` option. |

The table above lists every field the parser understands. Which fields are
*valid* on a given scenario depends on its [`kind`](#fields-by-kind), spelled
out below.

### Fields by kind

The parser dispatches on `kind` and runs a kind-specific coercer
(`_coerce_sales_transaction_spec` for the two PST kinds,
`_coerce_invoice_ingestion_spec` for ingestion). Each coercer enforces its
own field allowlist — passing a field that doesn't apply is a **config-parse
error**, not a silent ignore. This section is the authoritative per-kind
schema; the parser logic lives in [`config.py`](../config.py).

#### `kind: sales_txn_quote` (default)

Drives the **Opportunity → Quote → Order (via `createOrderFromQuote`) →
Activate → Invoice → Post** chain. Every field in the table above is valid
on this kind.

- **Valid `target_stage` values:** `opportunity_created`, `quote_placed`,
  `order_draft`, `order_activated`, `usage_upload`, `invoice_draft`,
  `invoice_posted`, `credit_applied`, `payment_applied`.
- **Opportunity head:** `with_opportunity: true` prepends an Opportunity the
  Quote links to (`Quote.OpportunityId` is writable on R262).
  `opportunity_stage:` may differ per scenario and must name an active open
  stage in the org; invalid and closed values fail before writes. Omitted stage
  uses the discovered first active open stage. `opportunity_close_date:` accepts
  an ISO date, `today`, or signed day offset such as `+30` or `-15`, anchored to
  the frozen plan `as_of`; omission resolves to `as_of + 30 days`. The plan row
  and manifest keep the resolved stage/date for resume.
- **Line model:** `product` (single SKU) **or** `products: [{sku, quantity, discount}, …]`
  (a pool — each transaction places a random non-empty subset as multiple
  Quote lines). `term`, `end_date`, `start_date`, `selling_model` all apply.
- **Forbidden fields:** `invoice_lines`, `invoice` (those are
  ingestion-only).

Minimal scenario:

```yaml
defaults:
  kind: sales_txn_quote          # optional — this is the default
  target_stage: invoice_posted

scenarios:
  - account: "Infinitech"
    product: "QB-API-FLEX"
    count: 1
```

#### `kind: sales_txn_order`

Direct-Order PST: places an `Order` via the same `actions/place` endpoint
with the Order/OrderAction/OrderItem graph, then writes the
`AppUsageAssignment(RevenueLifecycleManagement)` row that gates assetization.
The post-Order tail (Activate → BillingSchedule + Asset → Invoice → Post) is
shared with the quote path.

- **Valid `target_stage` values:** `order_draft`, `order_activated`,
  `usage_upload`, `invoice_draft`, `invoice_posted`, `credit_applied`,
  `payment_applied`.
- **No Opportunity:** the R262 `Order` sobject has **no** `OpportunityId`
  field (live-verified via describe
  [Measured: 2026-06-25, 262, scratch org]). The direct-Order PST graph cannot link to an
  Opportunity. The parser rejects all three Opportunity knobs:
  - `with_opportunity: true` → `ConfigError`
  - `opportunity_stage: <...>` → `ConfigError`
  - `target_stage: opportunity_created` → `ConfigError`
  - `target_stage: quote_placed` → `ConfigError` (no Quote step)

  To link a transaction to an Opportunity, use `kind: sales_txn_quote`. See
  [`../docs/contracts-sales-txn-order.md` § 1](../docs/contracts-sales-txn-order.md).
- **Line model:** identical to `sales_txn_quote` — `product` / `products`,
  `term`, `end_date`, `start_date`, `selling_model` all apply. Note
  `OrderItem.Discount` (percent) round-trips on readback — DIVERGES from the
  quote path where `QuoteLineItem.Discount` reads back 0.
- **Forbidden fields:** `with_opportunity`, `opportunity_stage`,
  `invoice_lines`, `invoice`.

Minimal scenario:

```yaml
defaults:
  kind: sales_txn_order
  target_stage: invoice_posted

scenarios:
  - account: "Infinitech"
    product: "QB-API-FLEX"
    count: 1
```

#### `kind: invoice_ingestion`

Standalone billing: a single typed Composite-Graph `POST` to
`/commerce/invoicing/.../actions/ingest` mints a **Draft** invoice
(`CreationMode = External`) without going through PST. No Opportunity, no
Quote, no Order, no Asset, no BillingSchedule.

- **Valid `target_stage` values:** `invoice_draft` (default),
  `invoice_posted`, `credit_applied` and `payment_applied` (the settlement
  targets ingest the invoice Posted). Posted ingestion requires an active non-taxable
  `TaxTreatment` in the org (`IsTaxable=false`, `Status=Active`); the
  harness discovers it at bootstrap and stamps `InvoiceLine.taxTreatmentId`
  on every line. Without one, `ingest_invoice` raises `LifecycleError`
  with seed instructions. Tax-on Posted ingestion (`taxable: true` lines)
  additionally requires an active taxable `TaxTreatment` and ships
  `InvoiceLineTax` graph records — see
  [`../docs/contracts-invoice-ingestion.md`](../docs/contracts-invoice-ingestion.md)
  → *Tax-on Posted Path*.
- **Line model:** the kind uses a **typed line shape** —
  `invoice_lines: [{name, sku?, quantity, unit_price, charge_amount?, line_start_date?, line_end_date?, taxable?, description?, tax? }, …]`.
  At least one line is required. The optional `tax:` block on a line is
  `{amount?, rate?, name?, code?, effective_date?, transaction_number?, document_number?, exempt_amount?, description?}`
  and overrides any scenario-level `tax:` defaults.
- **Invoice-level overrides:** `invoice: {invoice_date?, due_date?, posted_date?, currency?, description?, should_calculate_tax?, tax_calculation_status?, taxable_tax_treatment_name?}`.
  Setting `should_calculate_tax: true` is rejected at parse time (the
  harness ships explicit `InvoiceLineTax` records instead of asking the
  server to compute tax). `taxable_tax_treatment_name` pins which active
  taxable `TaxTreatment` to stamp on `taxable: true` lines; absent, the
  harness auto-discovers the most-recently-created one.
- **Scenario-level `tax:` defaults:**
  `tax: {amount?, rate?, name?, code?, effective_date?, transaction_number?, document_number?, exempt_amount?}`.
  Inherited by every `taxable: true` line in the scenario; per-line `tax:`
  blocks override individual fields. If neither `tax.amount` nor
  `tax.rate` is resolvable on a taxable line, the handler raises.
- **Forbidden fields** (rejected at parse time, with a hint pointing at
  `sales_txn_quote`): `with_opportunity`, `opportunity_stage`, `products`,
  `product`, `quantity`, `discount`, `start_date`, `term`, `end_date`,
  `period_boundary`, `billing_frequency`.

Minimal scenario:

```yaml
defaults:
  kind: invoice_ingestion
  target_stage: invoice_draft

scenarios:
  - account: "Infinitech"
    invoice_lines:
      - name: "Consulting hours"
        quantity: 10
        unit_price: 250.0
        taxable: false
    count: 1
```

### `defaults` vs `volume` vs `scenarios`

- **`scenarios:` present** → each list entry is one shape. `defaults` supplies
  anything an entry omits. `volume` is ignored.
- **No `scenarios:`** → a single shape is built from `defaults` (+ CLI flags),
  and `volume.scenarios` sets its `count` (unless `--count` overrides).

### Precedence (most specific wins)

```text
per-scenario field  >  CLI flag  >  config `defaults`  >  built-in default
```

So `--target-stage quote_placed` on the CLI overrides a
`defaults.target_stage: invoice_posted`, but a scenario that pins
`target_stage: invoice_posted` still wins over the CLI flag.
(`--with-opportunity` is a store_true flag — it can only *enable*; pin
`with_opportunity: false` on a scenario to opt it out.)

**Common gotcha — `--count` and per-scenario `count:`.** Passing `--count 1` to
smoke-test a config whose scenarios pin `count: 100` does **not** shrink the run:
the per-scenario value wins. To smoke a multi-scenario config, edit the
per-scenario `count:` (or temporarily comment out scenarios) rather than passing
`--count`. `--count` only takes effect when no `--config` is given, or against a
config whose `count` lives in `defaults:` (not on a scenario).

This table is the same contract enforced in
[`config.py`](../config.py) (`_coerce_spec` / `load_scenarios`).

### Discounts

`discount` sets the QuoteLineItem `Discount` percent on the placed line. Because
PST prices with `pricingPref: "System"`, the engine **applies** it to the derived
net prices and it flows through to the **posted invoice** — live-verified: a 25%
discount drove a $450 line to a `NetUnitPrice` of 337.50 and a Posted invoice
`TotalAmount` to match (see [`../CONTRACTS.md`](../CONTRACTS.md) → *Line discounts*).

⚠️ **Verify a discount by the net price, not the `Discount` field.** The engine
consumes the input but reads `QuoteLineItem.Discount` back as `0` post-place — the
discount lives in `NetUnitPrice`/`NetTotalPrice` (and `Invoice.TotalAmount` /
`InvoiceLine.ChargeAmount`), not that column.

### Subscription terms

For TermDefined products, `term` is the **author input** that drives the line's
cadence — it writes `QuoteLineItem.SubscriptionTerm` + `SubscriptionTermUnit`
and the **platform** derives `EndDate` from `StartDate` + those two fields
(inclusive `start + term - 1 day` — e.g. a 1×Annual line starting 2026-01-15
ends 2027-01-14). `PricingTerm` / `PricingTermCount` are **auto-calculated**
by the platform from these inputs and the PBE; the harness writes none of
them.

```yaml
# 3-year deal -- explicit (count, unit). Unit must match the PSM bound to
# the PBE (i.e. the SKU must actually be sold under an Annual selling model;
# pin selling_model: if multiple models remain in the selected currency).
- sku: QB-LIC-CLOUD
  term: {count: 3, unit: Annual}

# 4-quarter deal on a Quarterly SOM.
- sku: QB-LIC-QTR
  term: {count: 4, unit: Quarterly}

# Bare int -- count only. The harness fills in the unit from the resolved
# PSM ("give me 24 of whatever this product is measured in").
- sku: QB-API-FLEX
  term: 24

# No `term` -- harness uses the PSM's discovered PricingTerm / PricingTermUnit
# (and falls back to (12, Months) if the PSM declares none).
- sku: QB-API-FLEX
```

Rules:

- **Unit must match the PSM.** An explicit `term.unit` that disagrees with the
  resolved `ProductSellingModel.PricingTermUnit` raises `ConfigError`. Pin a
  matching `selling_model:` instead — the harness will not implicitly switch
  PBEs.
- **`Years` alias.** `unit: Years` is accepted and mapped to `Annual`. Other
  unit names (e.g. `Days`) are rejected.
- **Bounds.** `1 <= count <= 120`. The cap catches typos like `360`.
- **Evergreen / OneTime products reject `term`** at config-load time —
  `createOrderFromQuote` rejects `EndDate` (and `SubscriptionTerm`) on those
  selling models. Omit the key entirely; the line places without a term.
- **Multi-PBE SKUs.** If a SKU has more than one active PBE on the standard
  pricebook after filtering by the selected/account currency, the resolver fails fast with the candidate `ProductSellingModel`
  names — set `selling_model:` to disambiguate.

See [`13-multi-year-terms.yaml`](sales_txn_quote/13-multi-year-terms.yaml) for a worked example
covering the bare-int form, an explicit Annual cadence, PSM-default fallback,
and a mixed-term quote.

### Explicit `EndDate` overrides (co-terming)

When you want a specific calendar `EndDate` — for co-terming a multi-line
quote to the same anchor, or for off-cycle ramp deals — pin `end_date:`
alongside `term:`. The platform honors the explicit date and prorates
`PricingTermCount` against the actual span (a 366-day span on a 1×Annual
line yields `PricingTermCount = 1.0027` vs the derived 1.0; accepted drift).

```yaml
# Absolute calendar anchor at scenario level -- every TermDefined line on
# the quote co-terms to 2027-01-14 regardless of cadence.
scenarios:
  - end_date: "2027-01-14"
    term: {count: 1, unit: Annual}
    products:
      - sku: QB-LIC-CLOUD
      - sku: QB-API-FLEX

# Per-line relative offsets. Units: d / mo / q / y.
- sku: QB-API-FLEX
  term: 12
  end_date: "12mo"     # 12 calendar months from StartDate (day-clamped)

- sku: QB-LIC-CLOUD
  term: {count: 1, unit: Annual}
  end_date: "1y"       # equivalent to 12mo

- sku: QB-LIC-QTR
  term: {count: 4, unit: Quarterly}
  end_date: "3q"       # 9 calendar months from StartDate

- sku: QB-API-FLEX
  term: 12
  end_date: 364        # bare int -> days. Lands on platform's inclusive
                       # convention (start + 364 days for a "1-year" line).
```

Rules:

- **Requires a `term:`** — line, scenario, or PSM. `end_date` without a
  cadence raises `ConfigError` (`SubscriptionTerm` is still needed for
  billing-schedule derivation, and silently falling through to
  `Term(12, Months)` would be surprising).
- **TermDefined only.** `Evergreen` / `OneTime` products reject `EndDate`
  at place time; the harness fails fast at resolve time instead.
- **Forward-only.** Zero and negative offsets are rejected.
- **`m` is ambiguous** between months/minutes/meters; spell it `mo`.
  Other unit suffixes (`w`, `h`, …) are rejected.
- **Day clamp on months.** Jan 31 + `1mo` lands on Feb 28 (or 29 in a
  leap year); Aug 31 + `1mo` lands on Sep 30.
- **Line wins over scenario.** A scenario-level `end_date:` is co-term
  shorthand; any line that pins its own overrides for just that line.
- **`EndDate` wins the pricing math.** When `end_date:` is set, the
  platform computes `PricingTermCount` as `(EndDate − StartDate) / 365`
  days — *not* from `SubscriptionTerm`. If you pin `term: {count: 2,
  unit: Annual}` and an `end_date` only one year out, the line is
  billed for one year and `SubscriptionTerm` is stored verbatim as 2
  (no cross-validation). Author both fields consistently if you want
  them to agree. See `../CONTRACTS.md` → *Probed edge cases* for the live
  evidence behind this rule.
- **`EndDate` carries through to `BillingSchedule.TotalAmount`.**
  Activation emits **one** `BillingSchedule` row per `OrderItem`
  spanning the full deal — it is **not** fanned out into per-period
  rows at activation. Periodic invoicing advances `NextBillingDate`
  lazily as invoices post. `BillingTerm` is the period length
  (always `1`, with `BillingTermUnit` taking the PSM cadence —
  `Year` for Annual, `Month` for Monthly), and `TotalAmount` is
  prorated against the actual `(EndDate − StartDate)` span using
  the same 365-day math as `PricingTermCount`. `Quantity`
  multiplies `BillingPeriodAmount`, not `UnitPrice`. **Caveat for
  Monthly SOMs:** short spans (28- and 30-day) both billed
  `1548.39` against `BillingPeriodAmount = 1500` — Monthly
  proration appears to use an internal day denominator (~30.97),
  not calendar days. See `../CONTRACTS.md` →
  *BillingSchedule fan-out across `end_date` scenarios*.

## Settlement

`credit_applied` and `payment_applied` follow `invoice_posted` on every kind.
A `settlement:` block drives them. `credit_applied` is a no-op without a
`credit:` sub-block (a payment-only scenario passes through it);
`payment_applied` needs a `payment:` sub-block and refuses to advance without
one. Contract and live evidence:
[`../docs/contracts-billing-settlement.md`](../docs/contracts-billing-settlement.md).

```yaml
target_stage: payment_applied
settlement:
  application_level: auto      # auto (read Billing Settings once) | line | header
  credit:                      # one credit memo, applied to the Posted invoice
    percent: 10                # or amount: 50 -- pre-tax; exactly one of the two
    lines: [0, "Onboarding"]   # optional: 0-based index (the line's record-Id order, usually ingest order) or line name / SKU (matched ignoring case and spaces around the entry)
    tax_strategy: auto         # auto | Calculate | Ignore | CopyFromInvoiceLine
  payment:                     # one processed payment (no gateway), applied after the invoice posts
    amount: exact              # exact | a number | percent: N (over 100 = over-payment)
    lines: all                 # optional; ignored at Header Level
```

`payment: exact` or `payment: {}` asks for an exact payment; `payment:` with no
value (null) means no payment, like leaving the key out.

- **Run settlement serially per account.** Posting an invoice applies the
  account's open payment balance to it, and a payment is open between its
  create and apply calls. `cli run` refuses `--concurrency > 1` when a batch
  has a settlement target on an account with more than one transaction;
  `cli plan` warns. Pass `--concurrency 1`.
- **Shared `defaults.settlement`:** a block inherited from `defaults` is
  dropped on scenarios that stop before `credit_applied`. A block set on
  the scenario itself is kept whatever the target (so `--target-stage
  invoice_posted` on a settlement config is fine). A kept block is kept
  whole, and the manifest records all of it when the first settlement step
  starts. Only a
  settlement target with nothing to do is an error: `credit_applied` without
  `credit:`, or `payment_applied` without `payment:` (for a credit only, stop
  at `credit_applied`). Amounts and percents must be finite numbers (`.nan`
  and `.inf` are refused).

- **Order:** credit first, then payment, so `amount: exact` pays what is left
  after the credit.
- **Application level:** only the payment uses it. At Line Level the payment
  goes to the chosen invoice lines (one apply call per line); at Header Level
  to the invoice. The credit always names invoice lines and reads its rows
  back from both junctions, so it needs no level. `auto` reads the org's
  setting once, in the payment stage; the manifest records it. Both levels are live-verified on 264.
- **Amounts** are computed against the open balance when the stage runs.
  `percent` on a credit is a share of the creditable pre-tax amount of the
  chosen lines, taken after the invoice-`Balance` cap below (a warning says
  when the cap reduced that base); on a payment, of their open balance,
  capped at the invoice's `Balance` at Line Level as at Header Level. A credit is capped per
  line so the memo (tax included) fits the line's balance, and in total so
  the memo (tax included) fits the invoice's `Balance` (the budget's pre-tax
  share per line); a larger request is capped with a warning naming the
  limit. A Posted memo with no application rows yet means: rerun `cli step`
  to look again.
- **`tax_strategy: auto`** sends `Calculate` on lines with tax (tax added in
  proportion) and `Ignore` on lines without. `CopyFromInvoiceLine` was
  measured copying the line's **whole** tax onto a partial credit.
- **Posting applies open balances.** Posting an invoice through the post action
  applied the account's unapplied payment and credit balances to it (measured
  on the quote path). The harness creates its payment after the post and
  records what was already applied in `settlement_baseline`. An `over`
  payment leaves its rest on the payment, where the account's next posted
  invoice — possibly another scenario's in the same batch — may absorb it.
- **Manifest fields:** `settlement`, `application_level`,
  `application_level_source`, `settlement_baseline`, `credit_memo_ids`,
  `credit_application_ids`, `credit_submitted`, `credit_baseline`,
  `credit_amount_requested`, `credit_amount_applied`,
  `payment_ids`, `payment_submitted`, `payment_application_ids`, `payment_amount`,
  `payment_apply_target`, `payment_amount_applied`, `payment_mode`
  (`partial` \| `exact` \| `over`), `invoice_balance`, `settlement_warnings`,
  and `unapplied_row_ids` (the Unapplied rows `cli unapply` recorded).
- **Amounts** are rounded to the invoice currency's
  `CurrencyType.DecimalPlaces` everywhere they are computed or sent: credit
  caps and allocations, `Payment.Amount`, each apply amount, and the balances
  they are compared with (JPY = 0, KWD = 3). Config `amount:` values are not
  pre-rounded. A single-currency org uses its default currency's ISO 4217
  minor units (JPY 0, KWD 3, most others 2). Only USD was settled live.
- **Account:** the credit and the payment belong to the invoice's account
  (`Invoice.BillingAccountId`, else the manifest's `account_id`). `cli step`
  looks the account up by the manifest's `account_id`; an `--account` name is
  accepted when the manifest's Id is among the accounts with that name (names
  are not unique), else refused before anything is written. Before the
  payment insert, the recorded application level is checked against the
  invoice's `SettlementLevel` or any application row on it; a mismatch fails
  before inserting.
- **Resume:** The settlement block is fixed once it is recorded on the manifest, which happens when the first settlement step starts (the whole block, `payment` included when the run stops at `credit_applied`, so the run can be stepped on to `payment_applied`). `cli step` then uses the recorded block only; a `--config` that differs from it is refused, naming the keys (changed options = a new run). `--config` supplies the block only when the manifest has none (a run that stopped before the settlement stages), evaluated against `--to-stage`, not the file's own `target_stage`. The config must hold exactly one
  `settlement:` block among the scenarios of the manifest's `kind` and
  account (a renamed account matches by Id). A `--config` identical to the
  recorded block is accepted, even on a manifest that already reached its
  target (which runs nothing and changes nothing: an earlier error stays;
  only a step that runs and succeeds clears it). A recorded block without
  `payment` (a credit-only block, or a manifest recorded by an early version of
  the harness, when a run stopped at `credit_applied` recorded only the credit) refuses
  `--to-stage payment_applied` before any step runs; such an old manifest
  also refuses a `--config` that has a payment part, so resume its credit
  step without `--config`.
  `--application-level line|header` (`--to-stage payment_applied` only, not on a
  manifest that already reached the target; a value equal to the recorded
  level is ignored) sets the level when it could not be read or was read
  wrong, until the payment is planned; after that it is refused
  (an apply refused with `INVALID_FIELD` on `appliedToId` needs a new run
  with `settlement.application_level` pinned). The recipe is "run to `invoice_posted`, then `cli
  step --to-stage credit_applied --config <file>`, then `cli step --to-stage
  payment_applied`" (or straight to `payment_applied`); the second step needs
  no `--config`, because the first recorded the whole block.
- **At most one credit and one payment per run.** `credit_submitted` (with
  the `NetCreditsApplied` baseline) or `payment_submitted` is recorded
  before the write (memo tagged `<run> credit`, payment `<run>-PAY`). Any
  HTTP 4xx created nothing and clears it: a throttle or lock (429, 420,
  `UNABLE_TO_LOCK_ROW`, ...) is retried; a refusal fails the stage, and
  rerunning sends the same write again (normally refused again; to change
  options, start a new run). A 5xx or lost response keeps it: the write is never re-sent; the stage looks the record up by its tag for a short wait (15 s) and fails only if it has not appeared; every
  resume looks it up again. A memo applied to this invoice short of its
  `TotalAmountWithTax`, a memo in `Error`, `Canceled` or `Voided`, two
  records under a tag, an application reversed in the org, a recorded credit
  memo that can no longer be read (deleted, or no access), a payment applied
  beyond its planned target, or a `NetCreditsApplied` gain the memo does not
  explain fail for good: this run cannot settle; start a new run.

## What makes an account / product a valid target

Discovery (in [`discovery.py`](../discovery.py)) resolves targets against the
**live org** — there is no fixture to set up beyond having the right records
exist. Requirements, by what you want to reach:

### Accounts

| To reach… | The account needs… | How it's checked |
| --------- | ------------------ | ----------------- |
| `quote` / `order` | just to **exist** (by Name) | `Account WHERE Name = '…'` |
| `activate` / `invoice` / `post` | a BillingAccount profile is optional when the account has a bill-to contact and complete billing and shipping addresses; settlement still needs a profile | `BillingAccount WHERE AccountId = '…'` |

An account with **no** BillingAccount still runs `quote → order`. The current
harness checks contact/address prerequisites as well as profile state; a
complete no-profile account can proceed through activation and invoices. The cap
is not proof that the platform requires a BillingAccount row. The bundled QB
examples use **Infinitech** for ordinary full-chain runs and **Global Media** as
the explicit `order_draft` example to preserve pipeline-data intent. Use the
isolated diagnostic to compare existing account shapes.

To measure whether a no-BillingAccount account can activate and proceed through
the billing tail, use the isolated scratch-only
[billing profile diagnostic](../docs/billing-profile-diagnostic.md). It does
not change the normal stage cap.

### Products

A product is a valid target when it has an **active `PricebookEntry` on the
standard pricebook** and an **active `Product2`**:

```sql
SELECT Id FROM PricebookEntry
WHERE Pricebook2.IsStandard = true AND IsActive = true
  AND Product2.IsActive = true AND Product2.StockKeepingUnit = '<SKU>'
```

If you pin a SKU with no such PBE, the run errors clearly (exit 3).

> ⚠️ **A clean PricebookEntry is necessary but not sufficient for every product.**
> The tool places one or more **flat lines** (each Product2 + PBE + Quantity +
> dates + optional Discount) — multiple lines per quote when a `products:` pool is
> given, but every line is still flat. Simple term/one-time/evergreen products like
> **`QB-API-FLEX`** and **`QB-API`** place cleanly (the line's `EndDate` is set only
> for **term-defined** selling models — evergreen/one-time reject it; see
> [`../CONTRACTS.md`](../CONTRACTS.md) → *Selling models*). Products that require
> component/attribute wiring to configure/price do **not** — see below.

## Bundles — default-configured only

Bundles **do work** for SKUs whose components are all defaultable. The harness still
sends a single flat line per `products:` entry, but PST expands the bundle
server-side using its default component graph and returns a fully configured set of
child `QuoteLineItem`s wired to the parent via `ParentQuoteLineItemId`. Activation,
billing schedule generation, invoice draft, and posting all succeed.

Live-verified on a Revenue Cloud R262 scratch org with `QB-COMPLETE` → 5 lines
(1 root Bundle + 4 child Simple) on the quote, the resulting order activated,
and the invoice posted at $91,000.

Caveats:

- **Configuration is whatever the bundle defaults to.** You cannot influence
  attribute values, selling-model choices on child slots, or component selection
  from the YAML. `quantity:` and `discount_percent:` apply to the **root line**
  only; child quantities/prices come from the bundle definition.
- **Bundles whose components require user choice** (mandatory attributes with no
  default, or required slots with multiple optional components) will likely fail
  to place. Only default-configured bundles like `QB-COMPLETE` are confirmed.

## Usage-based products

Usage SKUs (`QB-DB`, `QB-TOKENS-PACK`, the token/quantity/monetary commit
products, etc.) are opted in per-line by adding a `usage:` block to a product
entry. After activation, the new `usage` stage writes
`TransactionJournal` consumption rows against the line's asset, one set per
`ProductUsageResource` binding the product carries (so `QB-DB` writes rows for
both `UR-DATASTORAGE` and `UR-CPUTIME` by default).

```yaml
products:
  - sku: QB-DB
    quantity: 1
    usage:
      quantity: [100, 500]      # per-row quantity (scalar or [min, max])
      records_per_line: [5, 10] # journals per binding, per asset
      days_back: 30             # spread ActivityDate across N days back
      resource: UR-CPUTIME      # optional UsageResource.Code; omit for all bindings
      unit_of_measure: hr       # optional UoM.UnitCode; requires explicit resource
```

Every TJ row is tagged with a deterministic
`UniqueIdentifier = txn-harness-<run_id>-<asset_id>-<target_idx>-<row_idx>`,
so a retried run dedupes against rows the prior attempt already wrote.

The rating/billing job that turns these into `UsageSummary` / liable-summary
records runs across **every** usage product in the org and takes ~15 minutes,
so the harness exposes it as a one-shot top-level command instead of a
per-scenario stage:

```bash
python -m scripts.txn_data_harness.cli rate --target-org <sf-alias>
```

`rate` first reads the org for the Apex class it calls and for the flow it
starts; if it does not find one it names it, starts nothing and exits 1 (a
namespaced `--flow-name` it does not find is only a warning).

Run rating once after the batch of `usage`-stage scenarios completes; the
example config above is at `scenarios/sales_txn_quote/12-usage-consumption.yaml`.

### Not handled yet — verifying rated output

Tooling for confirming the rating job *finished* (polling
`AsyncOperationTracker` for the orchestration flow, checking
`UsageSummary.Status`) is not in scope; the `rate` subcommand fires the flow
and exits. Monitor progress in **Setup → Monitor Workflow Services**, then
verify rated output by SOQL (see the harness guide).

## See also

- [`../README.md`](../README.md) — CLI flags, exit codes, auth/transport, output.
- [`../config.example.yaml`](../config.example.yaml) — the original worked example.
- [`../../../docs/guides/txn-data-harness.md`](../../../docs/guides/txn-data-harness.md)
  — operational how-to: verification SOQL, cleanup recipes, troubleshooting.
- [`../CONTRACTS.md`](../CONTRACTS.md) — the live-verified lifecycle contracts.

### Multi-currency product selection

The account's currency is used unless a currency is pinned. For example, to
plan a EUR transaction for an account whose default is USD:

```yaml
scenarios:
  - account: "<account name>"
    product: QB-API-FLEX
    currency: EUR
    target_stage: quote_placed
    count: 1
```

On QuantumBit builds, the existing `RLM_Default_Opportunity_Currency` flow
forces new Opportunities into the account currency. Keep the account currency
with `with_opportunity: true`; for a cross-currency quote, omit the optional
Opportunity. A currency pin does not bypass org automation.

Run `cli plan` first; it prints the selected currency and PBE id. All options
in a product pool must use one currency, even though a run draws a subset.
New manifests retain PBE id, selling model, and currency so `cli step` resumes
the original selection. Older manifests without those fields use the account
currency and fail if the product remains ambiguous.

## Deterministic account allocation plan

Top-level `plan` settings freeze random choices and dates for previews and replay. `accounts` selects an existing-account pool per scenario. `include_required` pins named accounts first; `distinct` and `per_account` define an exact quota, so `count` must equal their product. An optional `allowlist` bounds automatic candidates by account name. Every candidate is resolved for the scenario's actual kind, product, pricebook entry, currency, and requested stage before allocation. Missing or ambiguous required accounts and candidate shortfalls are reported before writes.

```yaml
plan:
  seed: 42
  as_of: '2026-12-15'
  max_transactions: 6
  on_eligibility_change: strict
scenarios:
  - kind: sales_txn_quote
    target_stage: invoice_posted
    product: QB-API-FLEX
    count: 6
    accounts:
      source: existing
      include_required: [Infinitech]
      distinct: 3
      per_account: 2
```

`on_eligibility_change` accepts `strict` or `automatic`. `strict` stops when replayed eligibility differs. `automatic` can replace only unstarted, unpinned rows and records the old and new account plus the reason before dispatch. Started rows and explicit account pins remain fixed.

**Measured: 2026-12-29, API v68, Enterprise scratch.** A six-row USD quote plan
allocated two rows each to required Infinitech, Apex Dynamics, and Global Media.
For a read-only drift check, local discovery omitted Global Media while resolving
the same existing-account pool. Strict replay stopped with the two proposed
replacements; automatic dry-run assigned both rows to Sample Split Billing
Owner. The replacement kept the saved QB-API-FLEX product, PBE, currency, line
quantity, and requested `invoice_posted` stage. No transaction records were
created during the drift check.

For comparative runs that need one currency, bound the candidate pool with an `allowlist` of verified accounts in that currency. When a scenario does not pin `currency`, each existing account's currency is used for that candidate's product/PBE eligibility check.

For an order-draft comparison against a known USD account set, bound the pool explicitly and pin the account that must be represented:

```yaml
plan:
  seed: 42
  as_of: '2026-12-15'
  max_transactions: 6
  on_eligibility_change: strict
scenarios:
  - kind: sales_txn_order
    target_stage: order_draft
    product: QB-API-FLEX
    currency: USD
    count: 6
    accounts:
      source: existing
      include_required: [Infinitech]
      allowlist: [Infinitech, Apex Dynamics, Global Media]
      distinct: 3
      per_account: 2
```

**Measured: 2026-12-29, API v68, Enterprise scratch.** A six-row direct-order
draft batch using the configuration above created two USD Draft Orders per
account. Each order had one QB-API-FLEX line at quantity 1 and the planned
pricebook entry. A read-only batch-resume preflight found six completed rows,
zero partial rows, and zero pending rows; read-back found six distinct Orders
and six matching OrderItems. No resume writes were needed.
