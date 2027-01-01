---
name: usage-consumption
description: >-
  Build, rate, verify, and reset metered Revenue Cloud consumption demos. Use when
  creating usage-entitled assets, recording usage, configuring commitments,
  orchestrating drawdown and rating, or diagnosing zero or incorrect rated summaries.
metadata:
  area: transactions
  title: "Usage & Consumption"
  router: "Build, rate, and verify metered consumption demos; set up usage resources and policies"
  version: "3.0.0"
  writes_org: "true"
  org_needs: "qb-catalog,usage-tools,usage-management-license,rate-management-license"
  min_door: "knowledge"
  full_doors: "build"
---

# Usage & Consumption — Building, Rating, and Verifying Metered Demos

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Covers **metered/consumption products**: the QuantumBit consumption demo and the usage
model behind it.

The defining hazard of this domain: **almost every mistake is silent.** A wrong
ordering does not error — it produces a rated summary of zero, or a plausible price
that is not the one you configured. Assume nothing worked until a validator says so.

Scenarios and worked arithmetic: `docs/guides/qb-consumption-demo-scenarios.md`.
End-user runbook: `docs/guides/usage-consumption-runbook.md`.

## Quick Rules

1. **The order is `build asset → record usage → orchestrate`, once per period.**
   A closed period never takes usage again. Usage inside the wait counted: one resource
   rated daily, one monthly period [Measured: 2026-12-25 to 2026-12-30, 264, two Developer orgs].
2. **Book usage into a PAST period.** Drawdown and final rating settle only when a
   period *completes*, after a wait of 3 days by default [Help: `ind.um_usage_orchestration_flow_stages`]. Use a period
   that ended more than 3 days ago; exit `0` from `orchestrate` doesn't mean a period inside its wait has settled. Once a
   period has started and its end is less than one day after the run time, a run creates zero-usage summaries and, once
   the current period has expired, moves the usage entitlement account to the next [Platform behaviour, traced].
   An earlier run gives only provisional amounts [Measured: 2026-12-11, 264, scratch, one org], so don't plan to settle the
   current period early. Record a backdated asset's usage before the next daily `RLM_OrchestrateUsageManagement` run,
   or it closes the periods past their wait empty `[inferred]`. ["Settles", evidence, open points](references/orchestration-and-reset.md#when-a-period-closes).
3. **Record usage against the ANCHOR asset,** never the commitment. A commitment is
   a rate modifier, not a consumption target.
4. **Wait for the jobs.** One run starts the whole chain but returns early.
   `python scripts/qb_usage.py orchestrate` waits for you.
5. **A commitment sale is three steps** — anchor, then commitment, then a
   `UsageCmtAssetRelatedObj` link. Without the link the commitment is inert.
6. **A commitment PURP may carry ONLY `UsageCommitmentPolicyId`** — platform-enforced
   for `Commit` / `CommitmentQuantity` / `CommitmentSpend`.
7. **Verify with a validator, not by reading numbers.** Offline:
   `python tests/test_qb_multicurrency_data.py`. Live:
   `sf apex run --file scripts/apex/validateRatedUsage.apex --target-org <alias>`.
8. **Tear down with a convergent loop.** The usage graph's delete constraints are
   circular; no fixed order works.

## DO NOT

- **DO NOT** record usage into a period a run (by hand or daily) has closed — a `UsageSummary` at
  `RatableSummaryComplete` / `LiableSummaryComplete` **never reopens**, and the
  journals stay `Pending` forever with no error
- **DO NOT** expect `clearUsageData.apex` to reopen a closed period. It drains the
  summaries but the period state survives, so re-recording into the **same** period
  strands the journals exactly as above. Re-testing one period needs a full account
  reset and an asset rebuild
- **DO NOT** assume a freshly sold commitment's rate is live on an org built before
  `Commitment_based_Rate_Adjustment` was added to the `CreateAssetOrderEvent` refresh
  chain: nothing there re-syncs the table, and consumption rates at the undiscounted anchor rate with no
  error. Check `LastSyncDate` is after the `AssetRateAdjustment` rows
  ([detail](references/orchestration-and-reset.md#a-commitment-rate-that-is-not-live))
- **DO NOT** read a zero `UsageBillingPeriodItem.OverageAmount` on an asset with no
  commitment as "nothing to bill" when its rated summary is non-zero: the platform's liable-summary job bills that
  overage as 0. `prepare_rating` step 10 (`patch_liable_summary_dpe`) patches it. An org
  built earlier needs a repair by hand ([steps](references/orchestration-and-reset.md#a-zero-overage-amount))
- **DO NOT** read a non-zero `UsageRatableSummary.OverageQuantity` as commitment
  exhaustion — on ordinary rows it mirrors `TierQuantity` and means "beyond the
  included allowance"
- **DO NOT** put a `RatingFrequencyPolicyId` or `UsageAggregationPolicyId` on a
  commitment product's PURP
- **DO NOT** re-run `qb-rates` / `qb-pricing` into an org that already has usage
  assets (`qb-rating` and `qb-rating-entitlements` match existing rows and delete
  nothing, so they're safe to reload) — see `sfdmu-data-plans/references/reload-and-status-objects.md` → *Reloading a Plan Into a Live
  Org*. Load new products surgically instead
- **DO NOT** infer runtime behaviour from a field description in the dev-guide or
  help snapshot — neither documents how a commitment and a grant interact. Establish it
  live and record it
- **DO NOT** wrap a usage teardown in a savepoint that rolls back on failure — the
  rollback hides all progress and you will chase a different error every run

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Record/rate usage, debug a zero rated summary | Yes | Start with Quick Rules 1–4. |
| Build an asset that carries usage entitlements | Yes | See [building-usage-assets.md](references/building-usage-assets.md). |
| Add or change a commitment / pack / grant product | Yes | Check the PURP shape rule first. |
| Verify a consumption build, add an invariant | Yes | See [verification.md](references/verification.md). |
| Set up usage resources, units, policies, grants (Help-grounded) | Yes | See [usage-setup.md](references/usage-setup.md). |
| Share a grant across assets, or bind to an account, contract or tenant | Yes | See [binding-targets.md](references/binding-targets.md). |
| Choose or configure rate cards, tiers, rating procedures | No | Use [`rate-management`](../rate-management/SKILL.md). |
| Reset an org or account holding usage data | Yes | Convergent teardown, below. |
| Understand a usage object's fields/relationships | Partly | Object reference is `revenue-cloud-data-model/references/domains/usage.md`. |
| Generate Quote→Order→**Invoice** demo volume | No | Use `txn-data-harness/SKILL.md`. |
| Change the rating/rates SFDMU plans themselves | Partly | Also read `sfdmu-data-plans/SKILL.md`. |
| Wire a pricing procedure or lookup step | No | Use `pricing-wiring/SKILL.md`. |

## The Pipeline

```
build asset (with entitlements, backdated)
        ↓
record usage        → TransactionJournal (Pending)
        ↓
orchestrate, wait   → UsageSummary → UsageRatableSummary
        ↓             drawdown against UsageEntitlementBucket
verify              → amount = qty × rate, commitment before grant
```

### 1. Build the asset — [building-usage-assets.md](references/building-usage-assets.md)

Usage needs an asset carrying entitlements, and the interesting cases are
**backdated** so a period has ended. `scripts/build_quote_to_asset.py` produces that
state reproducibly. Read the sub-file before touching quote creation. Use Place, as
the script does, not direct `QuoteLineItem` DML, which gives un-priced, inconsistent lines.

### 2. Record usage

```bash
# edit MULTIPLIER / USAGE_DATE / ONLY_ACCOUNTS at the top of the script first
sf apex run --file scripts/apex/consumeUsageProfile.apex --target-org <alias>
```

`USAGE_DATE` must be in a period past its wait. `MULTIPLIER` scales the declared profile —
`1` for baseline scenarios, `3` to drive commitment exhaustion and overage.

### 3. Orchestrate

```bash
python scripts/qb_usage.py orchestrate --org <alias>   # --help lists the options
```

Rating is asynchronous and multi-stage, and zero pending journals means
**aggregated, not rated** — rating finishes afterwards in Data Processing Engine
jobs. **Branch on the exit code, not on the last line of output:**

| Exit | Meaning |
|---|---|
| `0` | Journals aggregated **and** rating jobs finished — safe to verify a period past its wait |
| `1` | Not ready: journals pending, or rating jobs still running |
| `2` | Stalled, no job running: runs paused, a job failed, or (usually) the period closed before the usage was recorded |
| `3` | Nothing started: the class or flow it calls was not found; the output names which |

Treat exit `1` as "check again", not as a failed run, unless a traceback comes with it. A rating step that starts more than `--quiet-window` (default 60 seconds) after
the previous one escapes the exit code, so confirm before verifying:

```bash
sf data query -q "SELECT BatchJobDefinitionName, Status FROM BatchJob WHERE CreatedDate = LAST_N_DAYS:1 AND Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')" --target-org <alias>
```

Key any wait on **status, not job name**. Why, how the command decides, and measured timings:
[orchestration-and-reset.md](references/orchestration-and-reset.md#how-orchestrate-decides-it-is-done).

Watch for batch failures; do not assume success —
`troubleshooting/references/usage-and-billing-errors.md` → *Async rating/entitlement batch failed*.

### 4. Verify — [verification.md](references/verification.md)

```bash
python scripts/qb_usage.py report --org <alias> [--accounts "Name" ...]
sf apex run --file scripts/apex/validateRatedUsage.apex --target-org <alias>
```

### 5. Reset

```bash
sf apex run --file scripts/apex/clearUsageData.apex --target-org <alias>   # org-wide, usage only
```

Per-account, the in-org utility is `RLM_AccountUtilities.delAccountRelatedObjects`
(destructive: it clears the account's transactional records **and** its usage graph).
It is **admin-only**: a user without Modify All Data and View All Data is refused before
anything is read, and `RLM_UtilitiesPermset` does not enable it. Detail,
delete blockers and the junction rule: [usage-operations.md](references/usage-operations.md).

Both use a **convergent loop** within the transaction's DML row budget:

- **Re-run until the remaining counts read zero.** A partial teardown is expected on
  a large graph and is real progress, not a failure.
- **Usage teardown must sit outside any rollback boundary.** Why:
  [orchestration-and-reset.md](references/orchestration-and-reset.md#why-the-reset-converges).

## How Drawdown Actually Works

Consumption settles **commitment → grant → overage**, and the two buckets decrement
on *different bases*:

| Consumer | Decrements by | Why |
|----------|---------------|-----|
| commitment bucket | the **discounted** quantity | 27,777.78 raw × 0.90 = exactly 25,000 |
| anchor grant | the **raw** quantity | a grant is an included allowance, not a discount — what it absorbs is never discounted |
| overage | per `UsageCommitmentPolicy.CommitmentRate` | see below |

`CommitmentRate` is a **design-time global switch that no runtime object snapshots** —
you cannot tell from runtime data which applied:

| Value | Past the commitment boundary |
|-------|------------------------------|
| `Lowest Commitment Rate` | the discount **survives** into overage |
| `Bounded Object Rate` | reverts to the **standard anchor rate** |

**Commit and Pack are opposites.** A Commit product *discounts* a rate and carries no
grant; a Pack product *adds* allowance and carries a grant but no commitment policy.

## Examples

### Example 1 — "The rated usage is zero and nothing errored"

Do **not** start by inspecting rates. Check ordering first:

1. Was usage recorded *before* a run, by hand or daily, closed that period? If not,
   it is unrecoverable — reset and rebuild.
2. Was `USAGE_DATE` in a period past its wait?
3. Was this the account's *first* run (manual or scheduled)? It closes each
   period past its wait with the usage recorded by then.
4. Were the journals uploaded to the **anchor**, not the commitment?

Then `python scripts/qb_usage.py report --org <alias>` to see what actually landed.

### Example 2 — "Add a commitment product to the demo"

1. Add the product with `UsageModelType = Commit` to the catalog/pricing/rating CSVs.
2. Give its PURP **only** `UsageCommitmentPolicyId` — no period fields.
3. Load it **surgically** if the org is live (re-running the plan duplicates or fails).
4. Sell it in three steps and link with `UsageCmtAssetRelatedObj`.
5. Refresh decision tables and rebuild the search index — catalog/pricing changes
   require this, exactly as at the end of `prepare_rlm_org`.
6. Verify plan-level wiring on the next full build; a surgical load does not prove it.

### Example 3 — "Reset the demo org and start over"

Pick the tool by what must survive:

- **Clearing usage but keeping the assets** — only for a period **still open** (none settles yet):
  `clearUsageData.apex` alone. It preserves `AssetRateCardEntry` by default —
  those rows are created with the asset and are **not** recreated for an existing
  one, so deleting them strands a rate-less asset. Set
  `DELETE_ASSET_RATE_CARD_ENTRIES = true` only when reloading `qb-rates` or when
  the assets are going away too.
- **Re-testing the SAME period**: a usage clear is **not enough**.
  Reset the account and rebuild the asset ([why](references/orchestration-and-reset.md#why-a-usage-clear-is-not-enough)).
- **Rebuilding assets from scratch**: `clearUsageData.apex` is **not enough** — it does **not** delete `Asset` records.
  Use the full per-account reset (`RLM_AccountUtilities`, or Account Utilities in the org) first.

If a reset fails with a delete error, do not add another ordered delete step —
confirm the teardown is a convergent loop and that no savepoint is discarding its
progress.

## Validation Checks

```bash
python tests/test_qb_multicurrency_data.py                  # the 18 offline invariants, no org
python scripts/validate_sfdmu_v5_datasets.py                # plan v5 compliance
python scripts/ai/check_plan_readme_consistency.py --strict  # plan README ↔ CSVs
cci task run validate_multicurrency_rates --org <cci_alias> # live design+runtime
sf apex run --file scripts/apex/validateRatedUsage.apex --target-org <sf_alias_or_username>
```

Before a PR that touches usage data or behaviour:

- Offline invariants pass, including `check_commitment_purp_has_no_periods`
- Plan READMEs report **0 errors** repo-wide (not just the plan you edited)
- If a product was added surgically, the owed full-build verification is recorded
- Any newly established runtime rule is written into
  `revenue-cloud-data-model/references/domains/usage.md`, not left in the PR description

### Org read-back

Record `SELECT COUNT() FROM TransactionJournal WHERE UsageType = 'UsageManagement'` before each
write below, as `N0`.

- **Asset build** (`build_quote_to_asset.py`). Wait for: none; the script polls for the asset
  itself. Query `SELECT Account.Name, Product2.StockKeepingUnit, Status FROM Asset WHERE Product2.StockKeepingUnit IN ('QB-DB','QB-DB-TOKEN')`
  and run `python scripts/qb_usage.py report --org <sf_alias_or_username>` (it lists the entitlement buckets).
  Expect exactly one anchor asset per requested account and SKU (a second is a leftover unless
  `--allow-existing-asset` made it) and the report listing buckets for each; commitment links need the `UsageCmtAssetRelatedObj` check
  in [verification.md](references/verification.md).
- **Record usage** (`consumeUsageProfile.apex`). Wait for: none (synchronous). Read the script's
  `CONSUME: <n> journal(s)` debug line and re-run the count: it must equal `N0 + n` with the same rows
  `Pending`. Per-journal quantities and `USAGE_DATE` are not read back here; the rated results below check the arithmetic.
- **Orchestrate** (`qb_usage.py orchestrate`). Wait for: exit `0` plus the `BatchJob` query in step 3
  returning no rows (rows still running after about 30 minutes with the default options, a limit
  and not a measured duration, are a failure). Also query
  `SELECT BatchJobDefinitionName, Status FROM BatchJob WHERE Status IN ('Failed','Canceled','CompletedWithFailures') AND CreatedDate >= <T0>`
  (`T0` is the UTC time before the run): any row is a stop and a failure to investigate
  ([verification.md](references/verification.md)), not one to wait out. Then run `validateRatedUsage.apex` with `USAGE_PERIOD_START`/`USAGE_PERIOD_END` set
  to the period you recorded. It throws on any failure, so a clean run means no journal is left `Pending`
  and every row with overage has `TotalAmount` = `OverageQuantity x NetUnitRate`. Read its `NOT CHECKED` lines too. It reads rated rows only for binding targets with QuantumBit
  usage recorded in that window; other rows are not checked.
- **Reset** (`clearUsageData.apex`, `RLM_AccountUtilities`). Wait for: none, but re-run while the log shows `STOPPED EARLY` (the DML row budget was spent), at most about 5 times. Read
  the `CLEAR: remaining` debug line, or `SELECT COUNT()` on `TransactionJournal`, `UsageSummary` and
  `UsageRatableSummary` (scope to the account when the reset was per-account). Expect 0 for each;
  `AssetRateCardEntry` is preserved by default, so it is not expected to reach 0. After a per-account
  reset also expect no `Asset` for that account before rebuilding. Any `CLEAR blocked` line, or counts that stop falling between runs, is a failure to investigate.

## Related Skills

- Skills (`skills/`): `rate-management`, `sfdmu-data-plans`, `troubleshooting`, `txn-data-harness` (demo data,
  invoices), `pricing-wiring`, `revenue-cloud-docs` (grounding)
- Usage setup: [usage-setup.md](references/usage-setup.md)
- Operating, resetting and reading usage: [usage-operations.md](references/usage-operations.md)
- Surprising period or exit code, wrong commitment rate or overage, changing a reset:
  [orchestration-and-reset.md](references/orchestration-and-reset.md)
