---
name: txn-data-harness
description: >-
  Generate demo quotes, orders and invoices in bulk, continue a run to a later stage,
  and clean up, with the Transaction Data Harness. Use for harness scenarios, run
  manifests, lifecycle checkpoints, smoke runs, separate usage-upload and rating stages,
  and crediting and paying the Posted invoices a run created (settlement stages).
metadata:
  area: transactions
  title: "Transaction Data Harness"
  router: "Generate, inspect, continue, or verify transaction demo data"
  version: "1.1.0"
  writes_org: "true"
  min_door: "workstation"
  full_doors: "workstation"
  org_needs: "qb-catalog,usage-tools"
---

# Transaction Data Harness — Sales Demo Data Workflows

<!-- BEGIN GENERATED: needs -->
**Needs:** To read, plan and run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

<!-- BEGIN GENERATED: org needs -->
**Org needs.** This skill's commands and scripts read, call or depend on each thing below, so check them before the first one runs. Each query is a read and runs with plain `sf data query` (no Tooling API flag).

| Need | Query | When present | Where it comes from |
|---|---|---|---|
| the qb sample products | `SELECT Id FROM Product2 WHERE StockKeepingUnit = 'QB-DB'` | at least 1 row | Revenue Cloud Base Foundations: the qb sample data (`datasets/sfdmu/qb/en-US/qb-pcm`) |
| the Apex helper and the flow that start the usage orchestration | `SELECT Name FROM ApexClass WHERE Name = 'RLM_UsageOrchestrationController'` and `SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = 'RLM_OrchestrateUsageManagement'` | 1 row, and 1 row with `IsActive` true | Revenue Cloud Base Foundations: the optional tools bundle and the core metadata (`unpackaged/post_utils`, `force-app`) |

Fewer rows than shown, or `IsActive` false: the need is not met. Say which need and where it comes from, and do not run the steps that use it until the person chooses. A query that fails: could not tell; say so, and do not count it as present. Unless a row says otherwise, the queries were measured as an admin user; as another user, treat an empty result as could not tell. A met need shows the thing exists, not that the skill will work.
<!-- END GENERATED: org needs -->

Use this skill when a user asks to plan, generate, inspect, continue, verify, or
clean up Revenue Cloud transaction demo data with the Transaction Data Harness.
The skill routes agents to the right command surface and safety checks; detailed
copy-paste recipes live in `scripts/txn_data_harness/AI_TOOLS.md` and
`docs/guides/txn-data-harness.md`.

## Quick Rules

1. **Plan before writes:** run `cli plan` or `generate --dry-run` before creating
   records.
2. **Use an sf alias, not a CCI alias:** `--org <sf-alias>`, not a CCI-only alias.
3. **Use manifests as truth:** inspect and verify by ids in
   `scripts/txn_data_harness/out/<run_id>.json` in a clone; run from another folder (a plugin install), the same path sits under the current folder, or under `RLM_OUTPUT_ROOT`.
   From a plugin install run the harness from your own folder as
   `PYTHONPATH=<install folder> python -m scripts.txn_data_harness.cli ...`
   (the commands below assume a clone's root). The harness finds its run files only from the
   folder they were written under, so keep working from one folder or set `RLM_OUTPUT_ROOT`.
   Run manifests hold org record data; they show up as untracked files if that folder is a
   git repository. That folder holds NEW runs only: `step` and `unapply` save every checkpoint
   back to the manifest file they were given (resolved, so a symlink's target), wherever it is.
   `run` and `quote-to-cash` create the folder and check it is writable before their first org
   call; `step` and `unapply` check the given file and its folder instead. Each stops with one
   `ERROR:` line (exit 4, 4, 1, 2) if it cannot; read-only commands (`inspect`, `report`,
   `verify`) and the billing actions do not need it writable.
4. **Start with smoke:** run one small scenario before any volume or concurrency.
5. **Treat runs as additive:** re-running creates a new batch; there is no
   idempotency or dedup.
6. **Verify in Salesforce before claiming success:** `--dry-run` and unit tests
   do not prove lifecycle behavior.
7. **Usage is two-step:** `target_stage: usage_upload` writes `TransactionJournal`
   rows; `cli rate` starts the separate org-wide async rating flow once per
   batch.
8. **Lifecycle/API changes require contracts:** read `CONTRACTS.md`, update
   tests, and live-verify the changed behavior before presenting it as verified.
9. **Completed-stage checkpoints:** `reached_stage` records durable stage
   completion, not "step started"; activation reaches `order_activated` only
   after BillingSchedule and asset polling finish.
10. **`--count` does NOT override per-scenario `count:`** in a config. Precedence is
   per-scenario > CLI > `defaults` > builtins, so passing `--count 1` against a
   config whose scenarios pin `count: 100` runs all 100. To smoke a multi-scenario
   config, edit the per-scenario `count:` (or comment scenarios out) instead.
11. **Three scenario kinds:**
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
12. **Settlement continues past the Posted invoice on every kind:**
    `invoice_posted → credit_applied → payment_applied`, driven by a scenario
    `settlement:` block (`credit: {amount | percent, lines?, tax_strategy?}`,
    `payment: {amount: exact | <n> | percent: <n>, lines?}`). The org's
    Credit, Payment and Refund Application Level is read once (Billing
    Settings) by the payment stage and recorded on the manifest: Line Level
    applies the payment to invoice lines, Header Level to the invoice (the
    credit stage needs no level). Both levels are live-verified on 264
    (Header Level on 2026-11-28: `docs/contracts-billing-settlement.md` →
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
13. **New-product and new-account scaffolds (live-measured traps):**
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

## DO NOT

- **DO NOT** pass a CCI alias to `--org`; this harness uses the `sf` CLI alias
  registry.
- **DO NOT** run a write command without a successful plan/dry-run first.
- **DO NOT** use `Order.Description` in SOQL filters for cleanup; it is not
  filterable. Use manifest ids.
- **DO NOT** promise full cleanup for Posted Invoices or BillingSchedules; they
  are platform-managed leftovers.
- **DO NOT** present `--dry-run` or unit tests as Salesforce lifecycle
  verification. A behavioral claim needs a live smoke run.
- **DO NOT** edit lifecycle payloads from memory; check
  `scripts/txn_data_harness/CONTRACTS.md` and update it with any verified change.
- **DO NOT** create a payment for an account before its invoice posts, or
  apply a payment to the invoice id without knowing the org is at Header
  Level: posting can absorb open balances, and Line Level refuses an invoice
  id. Use the settlement stages, which handle both.
- **DO NOT** present a Header Level write-off or credit-memo refund as verified:
  settlement, unapply and rule-based application were measured at Header Level,
  those two were not, and `cli verify` skips them there.
- **DO NOT** copy org aliases, run ids, invoice numbers, or order numbers from
  `CONTRACTS.md` / `docs/followups.md` into operator docs. Those files are
  evidence notebooks; reusable docs should use placeholders or explicitly
  labeled example data.

## Entry Conditions

| User intent | Use this skill? | Notes |
| ----------- | --------------- | ----- |
| Generate Sales/Revenue Cloud demo transactions | Yes | Plan first, then run one smoke scenario. |
| Mint standalone-billing Draft or Posted invoices (no PST chain) | Yes | Use `scenarios/invoice_ingestion/15-standalone-billing-draft.yaml` (Draft), `15-standalone-billing.yaml` (non-taxable Posted; needs an active non-taxable `TaxTreatment`), or `15-standalone-billing-taxable.yaml` (tax-on Posted; additionally needs an active taxable `TaxTreatment`). |
| Credit or pay demo invoices (partial, exact, over-payment) | Yes | `target_stage: payment_applied` with a `settlement:` block; see `scenarios/*/17-settlement.yaml`. Both levels verified on 264. |
| Inspect or continue a partial harness run | Yes | Use manifest-driven `inspect` / `step`. |
| Verify orders/invoices created by the harness | Yes | Query by manifest ids. |
| Clean up harness-created records | Yes | Explain non-deletable leftovers. |
| Modify harness lifecycle/API behavior | Yes | Also read `CONTRACTS.md` and run tests. |
| Add or revise scenario YAML examples | Yes | Also update `scenarios/README.md`. |
| Change skill guidance itself | Maybe | Also read `skill-authoring/SKILL.md`. |
| Create SFDMU data plans | No | Use `sfdmu-data-plans/SKILL.md`. |
| Use general Revenue Cloud REST APIs | Maybe | Use `rlm-business-apis/SKILL.md` for API reference. |
| Build a **backdated** Quote→Order→**Asset** chain for usage rating | No | This harness ends at a current-dated invoice and its settlement; it does not backdate. Use `usage-consumption/references/building-usage-assets.md`. |
| Configure billing settings, payment gateways, or application rules | No | Use `billing-operations/SKILL.md`; the harness only reads the application level. |
| Record or rate usage against assets | No | Use `skills/usage-consumption/SKILL.md`. |

### Adjacent tool: `scripts/build_quote_to_asset.py`

Usage rating needs **assets carrying usage entitlements**, and the interesting cases
are **backdated** so a billing period has actually closed — a state this harness does
not produce. `scripts/build_quote_to_asset.py` builds that chain reproducibly
(Opportunity → Quote via Place Sales Transaction → Order via `createOrdersFromQuote`
→ activation → asset), then verifies the usage buckets.

Its module docstring is the live-verified reference for **which v67.0 endpoints are
gone** (`/commerce/sales-transactions/actions/place`,
`/commerce/quotes/actions/create-order`,
`/connect/revenue-management/orders/actions/activate` all return NOT_FOUND) and the
billing-frequency rule for TermDefined lines
([billing-setup](../billing-setup/SKILL.md) item 3). Use Place, as the script does:
direct `QuoteLineItem` DML gives un-priced, inconsistent lines without the derived children
(`scripts/df_workshop/README.md` → *Why replay, not DML*). Read the docstring
before adding any quote-creation path to either tool.

## Source Files

| Need | File | Read when... |
| ---- | ---- | ------------ |
| AI command recipes and stop conditions | `scripts/txn_data_harness/AI_TOOLS.md` | Running or recovering harness jobs. |
| CLI/config reference | `scripts/txn_data_harness/README.md` | Explaining flags, stages, auth, manifests, limitations. |
| Scenario schema and examples | `scripts/txn_data_harness/scenarios/README.md` | Editing YAML examples or config fields. |
| Operational guide, verification, cleanup | `docs/guides/txn-data-harness.md` | Giving user-facing runbooks or cleanup steps. |
| Quote-to-cash procedure, stage by stage | `docs/guides/quote-to-cash-runbook.md` | Walking one transaction from quote to an applied payment, or checking a built org. |
| Live-verified API contracts | `scripts/txn_data_harness/docs/README.md` | Changing lifecycle payloads, polling, or sequencing. |
| Open probes and anomalies | `scripts/txn_data_harness/docs/followups.md` | Investigating behavior not yet safe to generalize. |
| Unit tests | `tests/txn_data_harness/` | Changing code, config parsing, manifests, steps, or docs examples. |

## Command Selection

| Need | Prefer |
| ---- | ------ |
| Show what would happen without writes | `python -m scripts.txn_data_harness.cli plan ...` |
| Create records | `python -m scripts.txn_data_harness.cli run ...` |
| Keep compatibility with older instructions | `python -m scripts.txn_data_harness.generate ...` |
| Inspect the latest or a specific manifest | `python -m scripts.txn_data_harness.cli inspect ...` |
| Continue a partial manifest | `python -m scripts.txn_data_harness.cli step ...` |
| Rebuild a batch summary | `python -m scripts.txn_data_harness.cli report ...` |
| Prune old local manifests | `python -m scripts.txn_data_harness.cli prune ...` |
| Start usage rating after `target_stage: usage_upload` | `python -m scripts.txn_data_harness.cli rate ...` |
| Check invoice, line and payment balances against their applications (read-only) | `python -m scripts.txn_data_harness.cli verify ...` |
| Prove an org can carry a quote to an applied payment (writes records) | `python -m scripts.txn_data_harness.cli quote-to-cash ...`, or `cci task run verify_quote_to_cash` |
| Reverse a settled run's payment and credit applications (either level; writes records) | `python -m scripts.txn_data_harness.cli unapply ...` |
| Apply an account's open payments and credits by the Billing Settings rules, then verify (writes records) | `python -m scripts.txn_data_harness.cli apply-rules ...` |

## Standard Workflow

1. Confirm the target org is an `sf` alias:

   ```bash
   sf org display --target-org <sf-alias> --json
   ```

1. Plan with no writes:

   ```bash
   python -m scripts.txn_data_harness.cli plan --org <sf-alias> \
     --config scripts/txn_data_harness/scenarios/sales_txn_quote/01-smoke-test.yaml
   ```

1. Run one smoke scenario. Pick a config whose scenarios already have a small
   `count:` (e.g. `01-smoke-test.yaml`); `--count` will NOT shrink a config that
   pins `count:` per scenario (see Quick Rule 10). For a high-volume config,
   edit the per-scenario `count:` to 1 (or copy the scenario out) before
   smoking.

   ```bash
   python -m scripts.txn_data_harness.cli run --org <sf-alias> \
     --config scripts/txn_data_harness/scenarios/sales_txn_quote/01-smoke-test.yaml \
     --concurrency 1 -v
   ```

1. Inspect the manifest:

   ```bash
   python -m scripts.txn_data_harness.cli inspect --latest --json
   ```

1. Verify by manifest ids with SOQL before reporting success. For a posted
   invoice:

   ```bash
   sf data query --target-org <sf-alias> -q "
     SELECT Id, InvoiceNumber, Status, TotalAmount
     FROM Invoice WHERE Id = '<invoiceId>'"
   ```

1. For invoices with payments or credits applied, run the read-only billing checks
   (exit 1 on a failed check, 2 on bad input; formulas in `billing-operations` →
   `verification.md`; anything unmeasured, such as unapplied rows other than the
   measured reversed pair `cli unapply` leaves, is skipped with a reason, not
   failed). `--latest` checks only the newest manifest; after a batch of
   several scenarios, pass each one with `--manifest` (repeatable) or the ids with
   `--invoice-ids`:

   ```bash
   python -m scripts.txn_data_harness.cli verify --org <sf-alias> --latest --json
   python -m scripts.txn_data_harness.cli verify --org <sf-alias> \
     --manifest <run_id> --manifest <run_id> --json
   ```

1. Scale only after the smoke run verifies cleanly. Increase `--concurrency`
   gradually.

## Continuing Partial Runs

Use `step` to continue from a manifest's `reached_stage`. Pass `--account`
explicitly for older manifests or whenever ambiguity would be risky (the manifest
path below is the clone's; see Quick Rules for where it sits elsewhere):

```bash
python -m scripts.txn_data_harness.cli step --org <sf-alias> \
  --manifest scripts/txn_data_harness/out/<run_id>.json \
  --account "<billing-ready-account-name>" \
  --to-stage invoice_draft
```

The command uses the shared step registry, so it preserves the same sequencing
barriers as full runs.

## Cleanup

Drive cleanup from manifest ids. Delete what is deletable child → parent:
assets/orders, then quote, then opportunity. Activated orders must be reverted to
Draft before deletion. Posted invoices and BillingSchedules are not cleanly
deletable; settlement payments, credit memos and their application records have
no probed delete, void or cancel path (`cli unapply` reverses the applications). Tell the user before attempting cleanup.

Cleanup works from the run manifests, which only the folder they were written under can
find: from a plugin install, run from the same folder as the run, or set `RLM_OUTPUT_ROOT` to
it. For copy-paste cleanup recipes, use `docs/guides/txn-data-harness.md`.

## Examples

### User asks: "Create a few posted invoices in my demo org"

1. Confirm the target is an `sf` alias or username, not a CCI-only alias.
2. Run `cli plan` with a smoke scenario.
3. If the plan targets the expected account/product and no unexpected cap appears,
   run `cli run --concurrency 1`.
4. Inspect the manifest and verify the invoice with SOQL.

### User asks: "Why did my run stop at order?"

Inspect the manifest and plan output. Non-billing accounts cap at `order_draft` because
activation creates BillingSchedules/Assets and needs billing setup. Recommend a
billing-ready account for the target dataset.

### User asks: "Make some invoices that are partly paid and one that was over-paid"

1. Start from `scenarios/invoice_ingestion/17-settlement.yaml` (or the
   `sales_txn_quote` one) and set `payment: {percent: 50}` / `{percent: 120}`.
2. Run `cli plan`, then `cli run --concurrency 1` (required: posting a
   sibling's invoice could absorb a payment between its create and apply).
3. Inspect the manifest's `settlement` block: `application_level`,
   `payment_mode`, `payment_amount_applied`, `invoice_balance`, warnings.
4. Verify with `python -m scripts.txn_data_harness.cli verify --org <sf-alias> --manifest <run_id>` (it reads the manifest's `invoice_id` and
   `payment_ids`; report its checked and skipped counts). Query by hand only
   what it does not check, such as the credit memo by `credit_memo_ids`.

### User asks: "Add this bundle with the components we saved, not the defaults"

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

### User asks: "Change the PST payload"

Read `scripts/txn_data_harness/CONTRACTS.md` first, update tests in
`tests/txn_data_harness/test_lifecycle_payloads.py`, and live-verify the changed
contract before presenting it as verified.

## Validation Checks

For harness code or docs changes, run:

```bash
python -m pytest tests/txn_data_harness/
python -m compileall scripts/txn_data_harness
python -m scripts.txn_data_harness.generate --help
python -m scripts.txn_data_harness.cli --help
python -m scripts.txn_data_harness.cli step --help
python -m scripts.txn_data_harness.cli verify --help
```

For behavioral lifecycle changes, also run a live smoke scenario against a
scratch/sandbox org and verify the manifest ids in Salesforce. For settlement
changes, run `python -m scripts.txn_data_harness.cli verify --org <sf_alias_or_username> --manifest <run_id>` and read its checked and skipped counts; use SOQL for
what it does not require (that the credit memo is `Posted`, and its `TotalAmountWithTax` against the
scenario, by `credit_memo_ids`).

### Org read-back

Read by the manifest's ids (`inspect --json`), never by a name filter. The harness's own
success line and `reached_stage` are not the check.

- **Lifecycle run or step** (`run`, `step`, `quote-to-cash`). Wait for: the harness polls
  assets and the invoice itself; proceed once the manifest has no `error` and, when the run
  activated an order, `asset_poll_status` is `converged` (only activation sets it, so quote-only, Draft-order and
  `invoice_ingestion` runs leave it empty). Query
  `sf data query -q "SELECT Id, OrderNumber, Status FROM Order WHERE Id = '<order_id>'" --target-org <sf_alias_or_username>`,
  the same for `Invoice` (`Id, InvoiceNumber, Status, TotalAmount`) and
  `SELECT COUNT() FROM Asset WHERE Id IN (<asset_ids>)` (also `BillingSchedule` with
  `billing_schedule_ids`). Expect Order `Activated` from `order_activated` on, Invoice
  `Draft` or `Posted` to match `reached_stage`, and each COUNT equal to the manifest list's
  length. This catches missing and wrong-status records; records a run made that are not in
  the manifest are not covered.
- **Usage upload and `cli rate`.** Wait for: the rating flow (~15 minutes, org-wide); it is done
  when `SELECT BatchJobDefinitionName, Status FROM BatchJob WHERE CreatedDate = TODAY AND Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')`
  returns no rows on two reads about 60 seconds apart with today's `BatchJob` count unchanged (`cli rate` only starts the
  chain, and between steps no job is briefly running; this is the double look in `rating_settled()` in
  `scripts/qb_usage.py`. Repeat the queries by hand: running `qb_usage.py orchestrate` would start a second chain).
  Give it about 30 minutes; rows still listed then are a failure. Any `BatchJob` in `Failed`, `Canceled` or
  `CompletedWithFailures` created after `T0` (UTC, recorded before the run) is a stop: the rating failed. Run
  `SELECT Status, COUNT(Id) FROM TransactionJournal WHERE Id IN (<usage_journal_ids>) GROUP BY Status`
  with the ids from the manifests you uploaded: the total must equal the number of ids, and none may stay
  `Pending` after the jobs end (a stranded journal never rates; `usage-consumption`).
- **Settlement (a `run` or `step` through the settlement stages).** Wait for: none (synchronous). Run
  `cli verify --manifest <run_id> --json` and read its checked and skipped counts (a skip is unmeasured,
  not passed). It checks the records against each other, not against the scenario, so also query
  `Invoice` (`Balance, NetCreditsApplied, NetPaymentsApplied`), `Payment` (`Amount, Balance, NetApplied`)
  and `CreditMemo` (`Status, TotalAmountWithTax`) by the manifest's `invoice_id`, `payment_ids` and
  `credit_memo_ids`. Expect `Payment.NetApplied` equal to `payment_amount_applied`, the memo's
  `TotalAmountWithTax` to the manifest's `credit_amount_applied` and `Invoice.Balance` to
  `invoice_balance`. These totals are the settlement's own; a later command does not update them.
  Duplicate payments or memos outside the manifest are not covered.
- **`unapply`.** Wait for: none. It records only `unapplied_row_ids` on the manifest and leaves the
  totals above as they were, so do not compare with them. First record `Invoice`
  (`Balance, NetCreditsApplied, NetPaymentsApplied`), `Payment` (`Balance, NetApplied`) and `CreditMemo`
  (`Balance, NetCreditsApplied`). Afterwards, for what was unapplied (both by default; `--only payment`
  or `--only credit` limits it): `Payment.NetApplied` and the invoice's `NetPaymentsApplied` drop by the
  reversed payment amount and `Payment.Balance` rises by it; the memo's `NetCreditsApplied` and the
  invoice's `NetCreditsApplied` drop by the reversed credit amount and `CreditMemo.Balance` rises by it;
  `Invoice.Balance` rises by the total reversed. Then run
  `cli verify --manifest <run_id> --json` as above.
- **`apply-rules`, `credit-memo`, `write-off`, `refund`.** Wait for: none. They write no manifest, so an
  older `<run_id>` does not list what they made. Each runs its own check and exits 1 on a failed check
  or apply, 2 when nothing was written, a call got no answer or the check could not report; also
  run `cli verify --json` with the Ids the command printed (`--invoice-ids`, `--payment-ids`,
  `--credit-memo-ids`) and query those records as above: a memo from `credit-memo` or `write-off` `Posted` and applied for its amount,
  the written-off invoice's `WriteOffStatus` `Completed`, and the invoice and payment balances moved by
  what was applied. For a refund, pass its source payment or memo Id (verify finds refunds through their
  rows), query the `Refund` by the Id it printed (`Status, Amount, NetApplied, Balance`) and expect `Amount`
  equal to the `--amount` you passed or, without it, the source's `Balance` recorded before the refund
  (the printed `REFUND:` line shows the amount used).
- **Cleanup.** Wait for: none. Run `SELECT COUNT() FROM <Object> WHERE Id IN (<ids>)` per object you
  deleted, with the manifest ids plus any Ids `apply-rules`, `credit-memo`, `write-off` or `refund`
  printed (no manifest lists those); expect 0. Posted invoices and BillingSchedules are not cleanly
  deletable, and settlement records have no probed delete path (**Cleanup** above), so they remain.
