# Scenario kinds, new-product scaffolds and saved bundles

Read this before you write or choose a scenario config, when a Posted ingestion raises `LifecycleError`, when a line of a
new product prices 0 or fails with `ProductDetailsNotFound`, or when a new account's order won't activate.

## Which config to use for a standalone invoice

Use `scenarios/invoice_ingestion/15-standalone-billing-draft.yaml` (Draft), `15-standalone-billing.yaml` (non-taxable Posted; needs an active non-taxable `TaxTreatment`), or `15-standalone-billing-taxable.yaml` (tax-on Posted; additionally needs an active taxable `TaxTreatment`).

## The three scenario kinds (Quick Rule 11)

**Three scenario kinds:**
- `kind: sales_txn_quote` (default) — Opportunity → Quote → Order
  (`createOrderFromQuote`) → Activate → Draft Invoice → Posted Invoice.
- `kind: sales_txn_order` — Opportunity (optional) → Order (PST direct-place)
  → `AppUsageAssignment(RevenueLifecycleManagement)` → Activate → Draft
  Invoice → Posted Invoice. Skips the Quote; the post-Order tail is
  identical to the quote path. The AppUsageAssignment row is the
  assetization-pipeline gate — without it, activation can silently skip
  downstream BillingSchedule/Asset work. Live-verified contract:
  `scripts/txn_data_harness/docs/contracts-sales-txn-order.md`. Reference
  config: `scenarios/sales_txn_order/16-direct-orders.yaml`.
- `kind: invoice_ingestion` skips PST and `POST`s a typed Composite-Graph
  payload to `/commerce/invoicing/.../actions/ingest`, minting an
  `Invoice` (`CreationMode = External`) directly. Both `invoice_draft`
  (default for this kind) and `invoice_posted` are live-verified. Posted
  ingestion requires an active non-taxable `TaxTreatment` in the org
  (`IsTaxable=false`, `Status=Active`) — the harness discovers it at
  bootstrap and stamps `taxTreatmentId` on every line; without one,
  `ingest_invoice` raises `LifecycleError` with seed instructions.
  **Tax-on** Posted ingestion (`taxable: true` lines with explicit
  `InvoiceLineTax` graph records) is live-verified and additionally
  requires an active **taxable** `TaxTreatment` (`IsTaxable=true`,
  `Status=Active`) — the harness discovers it at bootstrap and stamps
  it on every taxable line, raising `LifecycleError` with seed
  instructions when missing. Reference configs:
  `scenarios/invoice_ingestion/15-standalone-billing-draft.yaml` (Draft),
  `scenarios/invoice_ingestion/15-standalone-billing.yaml` (non-taxable
  Posted), `scenarios/invoice_ingestion/15-standalone-billing-taxable.yaml`
  (tax-on Posted).

Legacy `sales_transaction` and `transaction` kind names are rejected at
config-load time with a hint pointing at the new names.

## New-product and new-account scaffolds (Quick Rule 13)

**New-product and new-account scaffolds (live-measured traps):**
- After creating Product2/PBE rows, run an incremental refresh of
  `Price_Book_Entry_Decision_Table_v2` before Place, a Force Place or the
  configurator. Without it Place fails `ProductDetailsNotFound` ("Could not
  find product"), or the line prices 0 and a Force reprice does not fix it
  [Measured: 2026-12-16, 264.15.4 (USA1016), ent-r1 harness build].
- A direct-placed order needs the account's addresses and a contact before
  activation (account data: a 264 direct order with no
  `AppUsageAssignment` activated as a plain order with only the shipping
  address written to it [Measured: 2026-11-30, 264, fresh default
  scratch build], so do not require `Order.BillToContactId`). The
  `AppUsageAssignment` row (rule 11) is what produces RLM output, not
  what allows the status change: without it the order can reach
  Activated with no billing schedule and no error [Measured: 2026-11-28,
  264, scratch], while the harness's shipping-only direct order with the
  row reached a Posted invoice [Measured: 2026-11-25, 264, scratch org,
  Line Level]. The sold root's configured answers are on `AssetStatePeriodAttribute`
  [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build].
- The org's Account/Contact duplicate rule blocks `sf data create record`
  on generic names. Create through REST with the header
  `Sforce-Duplicate-Rule-Header: allowSave=true` (scratch orgs only; never on a real org), or use distinctive names
  [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build].
- A new `TransactionProcessingType` is not in the `Quote.TransactionType`
  picklist for some minutes after creation; wait or retry before setting it
  [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build].

## Placing a saved bundle composition

Use `lifecycle.place_sales_transaction(..., bundle_links=lifecycle.resolve_bundle_links(client, lines))`
with the root as `lines[0]` and each chosen child after it. It sends one Place call
with a line per root and child, one `QuoteLineRelationship` per pair, pricing
`System` and configuration `Skip`. Placed live
on 264 with non-default children of `QB-BDL-STND` (not included in the bundle
price) and of `QB-BDL-R750` (included in the bundle price): each quote held exactly
the chosen lines and their relationships. It chooses child products only, not
attribute values. Contract and live checks:
`scripts/txn_data_harness/docs/contracts-sales-txn-quote.md` → *Bundles with a
saved composition*. A scenario YAML can't express this yet; call
the function from Python.
