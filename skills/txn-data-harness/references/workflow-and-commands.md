# Transaction Data Harness: workflow, commands and run files

Read this before you run, continue or clean up a harness run, when the harness can't find or write its run files, or when
you need the file or command for a task. Copy-paste recipes are in `command-recipes.md` and
`docs/guides/txn-data-harness.md`. The numbered Quick Rules are in [`SKILL.md`](../SKILL.md#quick-rules).

## Where the run files live (Quick Rule 3)

**Use manifests as truth:** inspect and verify by ids in
`scripts/txn_data_harness/out/<run_id>.json` in a clone; run from another folder (a plugin install), the same path sits under the current folder, or under `RLM_OUTPUT_ROOT`.
From an installed copy run the harness from your own folder. The harness finds its run files only from the
folder they were written under, so keep working from one folder or set `RLM_OUTPUT_ROOT`.
Run manifests hold org record data; they show up as untracked files if that folder is a
git repository. That folder holds NEW runs only: `step` and `unapply` save every checkpoint
back to the manifest file they were given (resolved, so a symlink's target), wherever it is.
`run` and `quote-to-cash` create the folder and check it is writable before their first org
call; `step` and `unapply` check the given file and its folder instead. Each stops with one
`ERROR:` line (exit 4, 4, 1, 2) if it cannot; read-only commands (`inspect`, `report`,
`verify`) and the billing actions do not need it writable.

## How `--count` is resolved (Quick Rule 10)

**`--count` does NOT override per-scenario `count:`** in a config. Precedence is
per-scenario > CLI > `defaults` > builtins, so passing `--count 1` against a
config whose scenarios pin `count: 100` runs all 100. To smoke a multi-scenario
config, edit the per-scenario `count:` (or comment scenarios out) instead.

## Source Files

| Need | File | Read when... |
| ---- | ---- | ------------ |
| AI command recipes and stop conditions | `command-recipes.md` | Running or recovering harness jobs. |
| CLI/config reference | `command-line.md` | Explaining flags, stages, auth, manifests, limitations. |
| Scenario schema and examples | `scenario-files.md` | Editing YAML examples or config fields. |
| Operational guide, verification, cleanup | `docs/guides/txn-data-harness.md` | Giving user-facing runbooks or cleanup steps. |
| Quote-to-cash procedure, stage by stage | `docs/guides/quote-to-cash-runbook.md` | Walking one transaction from quote to an applied payment, or checking a built org. |
| Live-verified API contracts | `contracts.md` | Changing lifecycle payloads, polling, or sequencing. |
| Open probes and anomalies | `open-probes.md` | Investigating behavior not yet safe to generalize. |
| Unit tests | `tests/txn_data_harness/` | Changing code, config parsing, manifests, steps, or docs examples. |

## Command Selection

| Need | Prefer |
| ---- | ------ |
| Show what would happen without writes | `python3 "<skill_dir>/scripts/txn_harness.py" plan ...` |
| Create records | `python3 "<skill_dir>/scripts/txn_harness.py" run ...` |
| Follow an older instruction | `python -m scripts.txn_data_harness.cli ...` is now `python3 "<skill_dir>/scripts/txn_harness.py" ...`. `python -m scripts.txn_data_harness.generate ...` is now `python3 "<skill_dir>/scripts/txn_harness.py" run ...` with the same options, `generate --dry-run` is `cli plan`, `--org` is `--target-org`, and `prune --yes` is `prune --confirm` |
| Inspect the latest or a specific manifest | `python3 "<skill_dir>/scripts/txn_harness.py" inspect ...` |
| Continue a partial manifest | `python3 "<skill_dir>/scripts/txn_harness.py" step ...` |
| Rebuild a batch summary | `python3 "<skill_dir>/scripts/txn_harness.py" report ...` |
| Prune old local manifests | `python3 "<skill_dir>/scripts/txn_harness.py" prune ...` |
| Start usage rating after `target_stage: usage_upload` | `python3 "<skill_dir>/scripts/txn_harness.py" rate ...`. It first reads the org for the Apex class it calls (`RLM_UsageOrchestrationController`, from the optional tools, so absent when `utils` is off) and for the flow; if a read does not find one it names it, prints "Nothing was started." and exits 1, so there is nothing to wait for. A read that fails, a flow with no active version, or a namespaced `--flow-name` the read does not find only warns, and the command carries on |
| Check invoice, line and payment balances against their applications (read-only) | `python3 "<skill_dir>/scripts/txn_harness.py" verify ...` |
| Prove an org can carry a quote to an applied payment (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" quote-to-cash ...`, or `cci task run verify_quote_to_cash` |
| Reverse a settled run's payment and credit applications (either level; writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" unapply ...` |
| Apply an account's open payments and credits by the Billing Settings rules, then verify (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" apply-rules ...` |
| Credit a Posted invoice with a standalone credit memo, then verify (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" credit-memo ...` |
| Write off a Posted invoice's open balance, then verify (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" write-off ...` |
| Refund a payment's or a Posted credit memo's open balance without a payment gateway, then verify (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" refund ...` |
| Run an invoice scheduler now for one account's billing schedules, then verify the invoices (writes records; a scheduler can't be deleted) | `python3 "<skill_dir>/scripts/txn_harness.py" invoice-run ...` |
| Give a Posted invoice a Draft payment schedule and item, or report the one it has, then verify (writes records) | `python3 "<skill_dir>/scripts/txn_harness.py" payment-schedule ...` |

## Standard Workflow

1. Confirm the target org is an `sf` alias:

   ```bash
   sf org display --target-org <sf-alias> --json
   ```

1. Plan with no writes:

   ```bash
   python3 "<skill_dir>/scripts/txn_harness.py" plan --target-org <sf-alias> \
     --config "<skill_dir>/assets/scenarios/sales_txn_quote/01-smoke-test.yaml"
   ```

1. Run one smoke scenario. Pick a config whose scenarios already have a small
   `count:` (e.g. `01-smoke-test.yaml`); `--count` will NOT shrink a config that
   pins `count:` per scenario (see Quick Rule 10). For a high-volume config,
   edit the per-scenario `count:` to 1 (or copy the scenario out) before
   smoking.

   ```bash
   python3 "<skill_dir>/scripts/txn_harness.py" run --target-org <sf-alias> \
     --config "<skill_dir>/assets/scenarios/sales_txn_quote/01-smoke-test.yaml" \
     --concurrency 1 -v
   ```

1. Inspect the manifest:

   ```bash
   python3 "<skill_dir>/scripts/txn_harness.py" inspect --latest --json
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
   python3 "<skill_dir>/scripts/txn_harness.py" verify --target-org <sf-alias> --latest --json
   python3 "<skill_dir>/scripts/txn_harness.py" verify --target-org <sf-alias> \
     --manifest <run_id> --manifest <run_id> --json
   ```

1. Scale only after the smoke run verifies cleanly. Increase `--concurrency`
   gradually.

## Continuing Partial Runs

Use `step` to continue from a manifest's `reached_stage`. Pass `--account`
explicitly for older manifests or whenever ambiguity would be risky (the manifest
path below is the clone's; see Quick Rules for where it sits elsewhere):

```bash
python3 "<skill_dir>/scripts/txn_harness.py" step --target-org <sf-alias> \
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

## Adjacent tool: `skills/usage-consumption/scripts/build_quote_to_asset.py`

Usage rating needs **assets carrying usage entitlements**, and the interesting cases
are **backdated** so a billing period has actually ended — a state this harness does
not produce. `skills/usage-consumption/scripts/build_quote_to_asset.py` builds that chain reproducibly
(Opportunity → Quote via Place Sales Transaction → Order via `createOrdersFromQuote`
→ activation → asset), then verifies the usage buckets.

Its module docstring is the live-verified reference for **which endpoints are gone** (`/commerce/sales-transactions/actions/place`,
`/commerce/quotes/actions/create-order`,
`/connect/revenue-management/orders/actions/activate` all return NOT_FOUND, last measured at v68.0) and the
billing-frequency rule for TermDefined lines
([billing-setup](../../billing-setup/SKILL.md) item 3). Use Place, as the script does:
direct `QuoteLineItem` DML gives un-priced, inconsistent lines without the derived children
(`scripts/df_workshop/README.md` → *Why replay, not DML*). Read the docstring
before adding any quote-creation path to either tool.
