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
  version: "1.3.3"
  writes_org: "true"
  min_door: "workstation"
  full_doors: "workstation"
  org_needs: "qb-catalog,usage-tools"
---

# Transaction Data Harness — Sales Demo Data Workflows

<!-- BEGIN GENERATED: needs -->
**Needs:** To read, plan and run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

## Quick Rules

1. **Plan before writes:** run `cli plan` before creating records. On `step`, `rate` and the settlement commands `--dry-run`
   only repeats what you asked for: it does not read the org. Without it they write at once.
2. **Use an sf alias, not a CCI alias:** `--target-org <sf-alias>`, not a CCI-only alias.
3. **Use manifests as truth:** inspect and verify by ids in `scripts/txn_data_harness/out/<run_id>.json` (plugin install: same path
   under your current folder or `RLM_OUTPUT_ROOT`; run with `PYTHONPATH=<install folder>`). `cli` is `python -m scripts.txn_data_harness.cli`.
   Run files are found only from the folder they were written under: stay in one folder or set `RLM_OUTPUT_ROOT`. `step` and `unapply` save back to the manifest they were given. Manifests hold org record data.
4. **Start with smoke:** run one small scenario before any volume or concurrency.
5. **Treat runs as additive:** re-running creates a new batch; there is no idempotency or dedup.
6. **Verify in Salesforce before claiming success:** `--dry-run` and unit tests do not prove lifecycle behavior.
7. **Usage is two-step:** `target_stage: usage_upload` writes `TransactionJournal` rows; `cli rate` starts the
   separate org-wide async rating flow once per batch.
8. **Lifecycle/API changes require contracts:** read `CONTRACTS.md`, update tests, and live-verify the changed
   behavior before presenting it as verified.
9. **Completed-stage checkpoints:** `reached_stage` records durable stage completion, not "step started"; activation
   reaches `order_activated` only after BillingSchedule and asset polling finish.
10. **`--count` does NOT override per-scenario `count:`**. Precedence is per-scenario > CLI > `defaults` > builtins. To smoke a multi-scenario config,
    edit the per-scenario `count:` (or comment scenarios out).
11. **Three scenario kinds.** Read [`scenario-kinds.md`](references/scenario-kinds.md) before you write or choose a config.
    - `kind: sales_txn_quote` (default): a Quote, then its Order, then a Posted Invoice.
    - `kind: sales_txn_order`: PST places the Order with no Quote, and the harness adds `AppUsageAssignment(RevenueLifecycleManagement)`; without that
      row, activation can silently skip downstream BillingSchedule/Asset work.
    - `kind: invoice_ingestion`: skips PST and mints a Draft or Posted `Invoice` directly. Posted requires an active non-taxable `TaxTreatment`;
      tax-on Posted also requires an active **taxable** one.
    - The harness checks the Account's billing profile and activation prerequisites. A missing `BillingAccount` row alone does not prevent a complete account from reaching billing stages; plan output can still cap an account that lacks required contact/address data. Use [`billing-profile-diagnostic.md`](../../scripts/txn_data_harness/docs/billing-profile-diagnostic.md) for a controlled comparison.
13. **Opportunity inputs are frozen per scenario:** `opportunity_stage` must be an active open stage; `opportunity_close_date` accepts ISO date, `today`, or signed day offsets anchored to plan `as_of`. Omitted dates freeze to `as_of + 30 days`. Continued plan rows use their stored stage and date.
14. **Settlement continues past the Posted invoice on every kind:** `invoice_posted → credit_applied → payment_applied`, driven by a scenario
    `settlement:` block. Batches with more than one transaction on an account must run `--concurrency 1` (`cli run` refuses otherwise). At most one
    credit and one payment per run. The block is fixed once a settlement step records it: new options = a new run. The org's Application Level
    (Billing Settings) puts the payment on invoice lines (Line Level) or the invoice (Header Level). A refused write is resent by a rerun and normally
    refused again; after a lost response a write is never re-sent. Read [`settlement.md`](references/settlement.md) before a settlement run or when a
    stage fails; some failures need a new run.
15. **New-product and new-account scaffolds** [Measured: 2026-11-25 to 2026-12-16, 264] (evidence: `scenario-kinds.md`):
    - After creating Product2/PBE rows, run an incremental refresh of `Price_Book_Entry_Decision_Table_v2` before Place, a Force Place or the
      configurator. Without it Place fails `ProductDetailsNotFound`, or the line prices 0 and a Force reprice does not fix it.
    - A direct-placed order needs the account's addresses and a contact before activation (account data; do not require `Order.BillToContactId`).
    - The Account/Contact duplicate rule blocks `sf data create record` on generic names. Use distinctive names, or REST with header
      `Sforce-Duplicate-Rule-Header: allowSave=true` (scratch orgs only; never on a real org).
    - A new `TransactionProcessingType` is not in the `Quote.TransactionType` picklist for some minutes; wait or retry.
16. **Allocation replay:** follow the [pool and replay quick start](../../docs/guides/txn-data-harness.md#2a-existing-account-pools-and-safe-replay) for strict/automatic preview, partial rows and `--resume-batch`.

## DO NOT

- **DO NOT** pass a CCI alias to `--target-org`; this harness uses the `sf` CLI alias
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
- **DO NOT** copy org aliases, run ids, or invoice or order numbers from
  `CONTRACTS.md` / `scripts/txn_data_harness/docs/followups.md` into operator
  docs. Those are evidence notebooks; reusable docs use placeholders or
  labeled example data.

## Entry Conditions

| User intent | Use this skill? | Notes |
| ----------- | --------------- | ----- |
| Generate Sales/Revenue Cloud demo transactions | Yes | Plan first, then run one smoke scenario. |
| Mint standalone-billing Draft or Posted invoices (no PST chain) | Yes | `15-standalone-billing*.yaml`; which one, and its `TaxTreatment`: `scenario-kinds.md`. |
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
| Set billing settings, gateways or application rules | No | `billing-payments` (tax, runs: `billing-operations`); the harness only reads the application level. |
| Record or rate usage against assets | No | Use `skills/usage-consumption/SKILL.md`. |

## Workflow

Read [`workflow-and-commands.md`](references/workflow-and-commands.md) before you run, continue or clean up: commands,
cleanup steps (recipes: `docs/guides/txn-data-harness.md`), files, and `scripts/build_quote_to_asset.py` for backdated
quote-to-asset chains. In order: confirm the `sf` alias, `cli plan`, one smoke `cli run --concurrency 1`, `cli inspect`,
SOQL by manifest ids, `cli verify` for payments or credits. Scale only after the smoke run verifies cleanly, raising
`--concurrency` gradually. `cli step` continues a partial run; pass `--account` for older manifests or if ambiguity
is risky. Before adding a quote-creation path to either tool, read that script's docstring; use Place, not direct
`QuoteLineItem` DML.

## Cleanup

Follow the manifest-id deletion recipe in
[`docs/guides/txn-data-harness.md`](../../docs/guides/txn-data-harness.md#cleanup): query no broad tag
filters, revert an Activated Order to Draft, then delete only the recorded Assets, Order, Quote, and
Opportunity ids in child-to-parent order. BillingSchedules remain platform-managed. Posted Invoices
are not made deletable by changing their status; deleting an Invoice outside Draft or Canceled requires
**Delete Invoice and Invoice Lines**. One known grant source is the
`RLM_DeleteInvoices` permission set in `RLM_RCB`; check effective access with
`SELECT PermissionsBillingInvoiceSuperUser FROM UserPermissionAccess`. No invoice
deletion was performed in the live diagnostic.
Settlement payments, credit memos and their applications have no probed delete, void or cancel path (`cli unapply`
reverses the applications). Tell the user before cleanup.

## Examples

### User asks: "Create a few posted invoices in my demo org"

1. Confirm the target is an `sf` alias or username, not a CCI-only alias.
2. Run `cli plan` with a smoke scenario.
3. If the plan targets the expected account/product and no unexpected cap appears,
   run `cli run --concurrency 1`.
4. Inspect the manifest and verify the invoice with SOQL.

### User asks: "Why did my run stop at order?"

Inspect the manifest and plan output. The standard harness checks both billing
profile state and activation prerequisites. A missing `BillingAccount` row alone
does not block a complete account from the billing stages; a missing contact or
address can still cap the plan. For a controlled profile comparison, use the
[billing profile diagnostic](../../scripts/txn_data_harness/docs/billing-profile-diagnostic.md).

### User asks: "Make some invoices that are partly paid and one that was over-paid"

Use the `settlement:` examples in [`settlement.md`](references/settlement.md).
Run `cli plan` first, then use `cli verify` and report its checked and skipped
counts.

### User asks: "Add this bundle with the components we saved, not the defaults"

Read [`scenario-kinds.md`](references/scenario-kinds.md) for the supported
`bundle_links` API pattern and current YAML limits.

### User asks: "Change the PST payload"

Read `scripts/txn_data_harness/CONTRACTS.md` first, update tests in
`tests/txn_data_harness/test_lifecycle_payloads.py`, and live-verify the changed
contract before presenting it as verified.

## Validation Checks

For harness code or docs changes, run:

```bash
python -m pytest tests/txn_data_harness/
python -m compileall scripts/txn_data_harness
python -m scripts.txn_data_harness.cli run --help
python -m scripts.txn_data_harness.cli --help
python -m scripts.txn_data_harness.cli step --help
python -m scripts.txn_data_harness.cli verify --help
```

For behavioral lifecycle changes, also run a live smoke scenario against a
scratch/sandbox org and verify the manifest ids in Salesforce. For settlement
changes, run `cli verify --target-org <sf_alias_or_username> --manifest <run_id>` and read its checked and skipped counts; use SOQL for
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
  when `SELECT BatchJobDefinitionName, Status FROM BatchJob WHERE CreatedDate = LAST_N_DAYS:1 AND Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')`
  returns no rows on two reads about 60 seconds apart with the `BatchJob` count for those two days unchanged (`cli rate` only starts the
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
  printed (no manifest lists those); expect 0. Use the manifest-id deletion recipe
  in the guide. Invoices and BillingSchedules need separate handling;
  settlement records have no probed delete path (**Cleanup** above), so they remain.
