# Usage & Consumption Runbook

How to stand up, run, verify, and reset a metered/consumption demo in a Revenue Cloud
org. Written for SEs and demo users driving the QuantumBit consumption story.

- **What the scenarios are**, with verified arithmetic → [QB Consumption Demo Scenarios](qb-consumption-demo-scenarios.md)
- **How to execute one**, start to finish → this document

> **Working with a coding agent?** Use the [usage-consumption](../../skills/usage-consumption/SKILL.md) skill. Each skill's "Needs" line says what its
> steps ask of your setup, and [setup-tiers](../../skills/setup-tiers/SKILL.md) checks what
> yours has.
>
> Given an org somebody else built? Connect it first:
> [org operations](org-operations.md#connect-an-org-you-were-given).

## The one thing to know first

**Consumption failures are silent.** If you record usage in the wrong order, or into
the wrong period, nothing errors — the rated result is simply zero, or the discount
you configured quietly does not apply. There is no warning banner and no failed job
to click into.

So the sequence below is not a suggestion. Two of its steps cannot be undone for a
given billing period.

## What changed in 264

If you last ran this on 262, four things moved. Each was checked on a freshly built 264
org rather than taken from release notes, and the whole sequence below was then run end
to end on that org — the step 4 validator passes on 264.

| Change | What it means here |
|--------|--------------------|
| The rating batch jobs are now `_v4` | `Create_Liable_Summary_v4` and `Create_Usage_Summary_v4`. The `_v3` names are **absent**, not aliased, so a step 3 wait keyed to them matches nothing and looks instantly finished |
| `TransactionUsageEntitlement` lost `ChargeForOverage`, `DrawdownOrder`, `RatingFrequencyPolicyId` and `UsageAggregationPolicyId` | Overage chargeability is no longer readable on the entitlement, which now carries no overage field or policy lookup at all. It comes from `UsageOveragePolicy.OverageChargeable`, reachable only through the product's `ProductUsageResourcePolicy` for that resource |
| Only an **Anchor** product may carry an overage policy | See the Pack note in step 1 — it changes where you look when an overage charge is missing |
| `CommitmentQuantity` / `CommitmentSpend` strand at `PENDING` | Not supported, and not a bug: Help's [Usage Management Limits](../salesforce/264/help/articles/ind.um_usage_management_limits.htm.md) says Consumption Management doesn't process monetary or quantity commitment products. Sell a token `Commit` product instead (last row of [When something looks wrong](#when-something-looks-wrong)) |

`ProductUsageGrant.DrawdownOrder` was **not** removed, so the drawdown order in step 4
still reads where it always did.

## Prerequisites

| Requirement | Check |
|-------------|-------|
| Org built with the **full** QB catalog | `prepare_rlm_org` completed. `prepare_rating` alone is NOT enough — building an asset also needs products and selling models (qb-pcm), per-currency pricebook entries (qb-pricing) and billing treatments (qb-billing) |
| An account that can transact | Needs a shipping address **and** a bill-to contact, or activation fails with `FAILED_ACTIVATION` |
| `sf` CLI authenticated | `sf org list` shows your alias |

Accounts known to work: Infinitech, Kingsbridge Digital, Coralbay Technologies,
Helvetia Cloud, Northlight Systems, Rheintech Solutions, Sakura Systems, Global Media.

Throughout, `<alias>` is your **sf CLI** alias (e.g. `rlm-base__beta`), not the CCI
alias — the two registries are different.

---

## Step 1 — Build a backdated asset

Usage can only be rated against an asset that carries entitlements, and the period
you record into must have **ended more than three days ago**. So the asset has to start in the past.

```bash
python skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "Infinitech" --sku QB-DB-TOKEN
```

This runs the real lifecycle — Opportunity → Quote → Order → Activation → Asset — and
exits non-zero if any account fails to reach an asset with usage buckets. That is for a real run whose arguments parsed: a
refused argument exits `2` before any account is processed, and a dry run's exit `0` means only that the plan printed.

**Selling a commitment takes a second run plus a link.** A commitment is a separate
sale from its anchor, and it does nothing at all until the two assets are joined:

```bash
python skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "Infinitech" \
    --sku QB-CMT-TKN-FLAT --link-commitment QB-DB-TOKEN
```

Without `--link-commitment`, the commitment sits there looking correct while
consumption quietly drains the anchor's grant at the anchor's undiscounted rate.

> **The commitment rate table refreshes itself.** Selling a commitment creates its
> `AssetRateAdjustment` rows, and activating the order fires `CreateAssetOrderEvent`, which
> `RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info` handles by refreshing
> the rate decision tables — `Commitment_based_Rate_Adjustment` among them since
> **2026-07-26**, on both the 262 and 264 lines. A live check shows it refreshing within
> seconds of the asset rows being created — 3 on a 264 run. The flow ran as the user who
> activated the order, and its refreshes ran when a non-admin activated one (one 264 scratch org,
> 2026-11-18; decision-tables skill, rule 1).
>
> **On an org built before that date**, nothing re-syncs it and a commitment sold after the
> build is invisible to the commitment-rate lookup — consumption rates at the undiscounted
> anchor rate with no error anywhere. Refresh by hand there:
>
> ```bash
> cci task run refresh_dt_asset --org <cci_alias>
> ```
>
> Either way, confirm — and confirm it against the **source rows**, not on its own. A
> `Completed` refresh from before the sale looks identical to one that captured it, so read
> both timestamps and check `LastSyncDate` is the later:
>
> ```bash
> # 1. newest AssetRateAdjustment for the commitment you just sold.
> #    SystemModstamp, not CreatedDate — an EDITED rate invalidates the table too — and not
> #    LastModifiedDate either: internal processing advances only SystemModstamp, so a
> #    LastModifiedDate comparison can read fresh while the table is actually stale.
> sf data query --target-org <sf_alias_or_username> \
>   -q "SELECT SystemModstamp FROM AssetRateAdjustment
>       WHERE AssetRateCardEntry.Asset.Product2.StockKeepingUnit = '<COMMIT_SKU>'
>       ORDER BY SystemModstamp DESC LIMIT 1"
>
> # 2. the table — LastSyncDate must be LATER than the value above
> sf data query --use-tooling-api --target-org <sf_alias_or_username> \
>   -q "SELECT DeveloperName, RefreshStatus, LastSyncDate FROM DecisionTable
>       WHERE DeveloperName = 'Commitment_based_Rate_Adjustment'"
> ```

**A Pack product needs a binding target.** Bind it to the anchor it adds allowance to:

```bash
python skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "Infinitech" \
    --sku QB-TOKENS-PACK --anchor-sku QB-DB-TOKEN
```

If the anchor was itself sold with `--binding-target account`, the platform refuses the anchor
asset as the pack's target [Measured: 2026-12-24, 264, Enterprise scratch]. Replace
`--anchor-sku QB-DB-TOKEN` with `--binding-target account`
([binding targets](../../skills/usage-consumption/references/binding-targets.md)).

> **Overage belongs to the anchor, never to the Pack.** Only an Anchor product's
> `ProductUsageResourcePolicy` may carry a `UsageOveragePolicy` — the platform refuses one
> on a Pack (*"Change the product usage model type from Pack to another valid option"*) and
> on a Commit. On a built org all six overage-carrying policy rows sit on the two anchors,
> `QB-DB` and `QB-DB-TOKEN`. So when an overage charge is missing on a bundle, check the
> anchor's policy; there was never one on the Pack to find.

> ⛔ **Do step 2 before the next midnight in the org's default time zone.** The past periods of a backdated asset are open
> to the daily run as soon as the asset exists, and it can close them empty `[inferred]`. Step 3 says why that is final.

---

## Step 2 — Record usage into a PAST period

Open `scripts/apex/consumeUsageProfile.apex` and set the three values at the top:

| Setting | Meaning |
|---------|---------|
| `USAGE_DATE` | Must fall in a billing period that ended **more than three days ago**. A period stays open for a wait after its end, 3 days by default ([Help](../salesforce/264/help/articles/ind.um_usage_orchestration_flow_stages.htm.md)), so one that ended later may not settle yet. To show a grant or commitment being used, pick a day in the asset's **first** billing period: on 264 a backdated asset had monthly buckets for that period only, and usage booked into the next month rated at full overage ([detail](../../skills/usage-consumption/references/building-usage-assets.md)) |
| `MULTIPLIER` | `1` for baseline scenarios; `3` to drive commitment exhaustion and overage |
| `ONLY_ACCOUNTS` | Empty = every anchor asset; otherwise a set of account names |

```bash
sf apex run --file scripts/apex/consumeUsageProfile.apex --target-org <alias>
```

On an org where another account's period for `USAGE_DATE` has already closed, name the new
account in `ONLY_ACCOUNTS`: journals recorded into a closed period never rate and stay `Pending`.

The standard profile is 5,000 CPU minutes + 50 TB storage = 25,500 tokens per month.

> **Record usage against the anchor, never the commitment.** The script does this for
> you. If you upload usage by hand in the UI, pick the anchor asset — journals posted
> to a commitment asset stay `Pending` forever.

---

## Step 3 — Orchestrate

```bash
python skills/usage-consumption/scripts/qb_usage.py orchestrate --target-org <alias>
```

Rating is asynchronous and multi-stage, so this loops until no journal is pending and
the rating jobs have settled. One run starts the whole chain, but it returns long before the jobs are done. If you start it
another way, wait for the jobs, and start another run only if journals are still `Pending` when none is running. Once a pass leaves no journal pending, the later passes only poll the
rating jobs: each orchestration run starts the Data Processing Engine chain over, so
re-running it every interval would keep the chain busy and never let it settle.

> ⚠ **Read the exit code — "all journals processed" is not "rating finished."** Zero
> pending journals means *aggregated*, not *rated*: rating continues afterwards in Data
> Processing Engine batch jobs. The command already knows this and polls for them, so its
> exit code is the completion signal, not its final line of output:
>
> The table is for a real run whose arguments parsed. A refused argument exits `2` before any job is checked, and a dry
> run's exit `0` means only that the plan printed. An `sf` CLI that is missing or cannot be executed also exits
> `2`, with one line on standard error; when that is so from the first call, there is no stall report.
>
> | Exit | Meaning |
> |------|---------|
> | `0` | Journals aggregated **and** the rating jobs have settled — safe to go to step 4 for a period past its wait. A period that ended less than about three days ago can still be `InProgress`, and step 4's validator fails on one that holds usage |
> | `1` | **Not ready.** Journals are still pending after the last pass, a job was still running at the `--max-wait` limit, aggregation finished while rating jobs are still running, new journals arrived while they ran, or no pass ran (`--passes` below 1) |
> | `2` | **Stalled** (or an `sf` that cannot be run, above): journals pending, none moving, and no job running. Usually they are stranded behind a period that closed before the usage was recorded (see the ⛔ below). The output says if it found orchestration runs paused or a failed job instead ([what to do](#when-orchestrate-reports-a-stall)) |
> | `3` | Nothing was started: a read of the org did not find the `RLM_UsageOrchestrationController` class (it comes with the optional tools in `unpackaged/post_utils`, so a build with `utils` off lacks it) or the `RLM_OrchestrateUsageManagement` flow. The command reads the org for both before it sends any Apex and names the one it did not find, which is either not there or not visible to the running user |
>
> So do not wait "just in case" after an exit `0` when the period is past its wait. When it
> is not, exit `0` says only that the jobs are done: run `orchestrate` again after the wait,
> or let the daily run do it, and then go to step 4. Do not treat an exit `1` as a
> failed run — it means *come back and check*, which is why it is not `0`. One exception: a
> traceback, usually naming `ApexRunError`, also exits `1`. A count of the journals or the
> jobs, or an Apex run, failed (a lost connection, an expired login), so read that error first.
> Other reads that fail print "could not read" or, before the first pass, "could not check".
> They do not change the exit code. The contract is stated at the top of `skills/usage-consumption/scripts/qb_usage.py`.
>
> The jobs it waits on are `Create_Liable_Summary_v4`, `Create_Usage_Summary_v4`, and
> `Create Ratable Summary For …`. **Those names are `_v4` on 264 — the `_v3` names are not
> merely renamed but absent**, which matters if you write your own wait: keyed to the old
> name it matches nothing and reads as "rating finished" immediately. The script itself is
> immune because it polls on non-terminal *status* rather than on job name.
>
> Exit `0` waits out the gaps *between* the chain's steps. Each pass runs its rating jobs
> one after another, a few seconds apart, with `Create_Liable_Summary_v4` (the step that
> writes `UsageBillingPeriodItem.OverageAmount` and status) last. In such a gap every job so
> far is `Completed` and the next one does not exist yet, so a single "nothing running" look
> once exited `0` and the liable-summary job then ran for about four minutes afterwards. So
> the command looks twice, `--quiet-window` seconds apart (default 60), and reports settled
> only if no job is running at either look and none was created in between.
>
> The residual gap: a step that starts more than `--quiet-window` seconds after the one
> before it. It can give a false exit `0`, or a false exit `2` while journals are pending. Raise the window if your org queues Data Processing Engine work, and it costs
> nothing to confirm before validating — **Setup → Data Processing Engine → job runs**, or:
>
> ```bash
> sf data query -q "SELECT BatchJobDefinitionName, Status FROM BatchJob WHERE CreatedDate = LAST_N_DAYS:1 AND Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')" --target-org <alias>
> ```
>
> Validating too early shows summaries at `New`/`InProgress` and reads a healthy run as a
> failure.

### How long it waits

The journals stay `Pending` until the summary job (`Create_Usage_Summary_v4`) is nearly done, so
"no journal moved" is not a stall by itself. From the third pass on, a pass that moves no journal
makes the command look at the jobs:

- **A job is running:** it waits, and starts no more orchestration. The limit is `--max-wait`
  seconds from the first orchestration call, 900 (15 minutes) by default; the last look can add one
  quiet window. It is first checked after the third pass, so a limit shorter than three passes runs over. At the limit it exits
  `1` and names the jobs still running, if any. Check them. When none is running, run the command again if journals are still `Pending`.
- **No job is running, and none started across `--quiet-window`:** it exits `2`. For journals behind a
  closed period that took about 10 and a half minutes, because the run's own jobs have to finish first
  [Measured: 2026-12-25, 264, two runs on one Developer shape scratch org].

How long the summary job takes varies, and one org can be fast on one run and slow on the next:

| Scratch org | Runs of `orchestrate` | Summary job | Same job in the daily run |
|---|---|---|---|
| Developer shape | 5 | 3 min 59 s to 4 min 32 s | 8 min 39 s |
| A second, Developer shape | 1 | 8 min 37 s | 7 min 5 s, with no usage on the org |
| Enterprise | 4 | at most 5 min 32 s to 6 min 9 s | not read |

[Measured: 2026-12-24 and 2026-12-25, 264, three scratch orgs, 2 to 11 journals recorded.] How the time grows with more usage
is not measured, so raise `--max-wait` for a large load. The limit does not cover the rating jobs that follow; `--passes`
and `--interval` do.

**When the jobs are slow, a real stall can end as exit `1` instead of exit `2`,** because they are still running when the
15 minute limit is reached.

**A slow healthy run can need more room too.** In the run with the 8 min 37 s job, all its jobs took 14 minutes 54 seconds
from the first call, and it exited `0` on its last pass, after 16 minutes 26 seconds [Measured: 2026-12-25, 264, one
Developer shape scratch org]. To leave the rating jobs more room, start with `--passes 12`; journals that take longer than
15 minutes also need a higher `--max-wait` [Open: run both on an org with jobs this slow; tried with simulated job times only].

If a run has exited `1`, read its last lines before you run it again, because every run starts the jobs over:

- **"rating still in flight":** the journals are done. Do not run it again. Wait until the `BatchJob` query above
  returns no rows on two looks a minute apart, then go to step 4, if the period is past its wait.
- **"gave up waiting" or "still ... pending after ... passes":** wait for the same two looks, then run
  `python skills/usage-consumption/scripts/qb_usage.py report --target-org <alias>`, which warns if journals are still `Pending`. If none are, go to step 4, if the period is past its wait. If some are, run
  `orchestrate` again with `--passes 12 --max-wait 1800`: with the longer limit a real stall can exit `2`
  [Open: run it on an org with such a stall; tried with simulated job times only].
- **"arrived while they ran":** run it again. Those journals came too late for that run. But a run
  closes the periods whose wait is over. So for a period that ended more than about three days ago, usage that arrived
  during the run is usually too late, and a new run does not help: a closed summary never reopens (see the ⛔ below, which
  also says how far this was measured).
- **A traceback:** read the error first (see the exit codes above).

### When orchestrate reports a stall

| The output says | What it means |
|---|---|
| Orchestration runs are paused | Each run of the flow pauses while a job works, and an event resumes it. Here no job is running and these runs did not resume, so the journals may only be waiting on them. Seen on two of five fresh orgs; the cause is not known. On both, the paused runs went away by themselves after about 4 and 24 hours, and the next daily run after that processed the usage [Measured: 2026-12-24 to 2026-12-26, 264, five scratch orgs]. **Don't reset the account: check the journals after each daily run** (the first one can pause too: it did on both orgs [Measured: 2026-12-25, 264, two Enterprise shape scratch orgs]; [what to check](../../skills/usage-consumption/references/orchestration-and-reset.md#when-runs-stay-paused)). Look at when the runs started: an old paused run does not explain today's journals, and a closed period is still possible |
| A job did not complete | Read that job's error in **Setup → Data Processing Engine** first |
| Neither | Usually the journals' period closed before the usage was recorded (see the ⛔ below). Also check that the usage was recorded on the anchor asset: journals on the commitment asset stay `Pending` too |

"Could not read" and "visible to this user" mean what they say: the running user may not be able to
see these rows. The reads were run as an administrator only.

> ⛔ **Do not run `orchestrate` before step 2 for the period you care about.** A run
> closes every period that ended more than about three days ago, **with or without usage**,
> and a closed summary never reopens. Usage recorded afterwards is stranded permanently.
> The daily run does the same. Usage for a day still inside its wait was taken by the next
> run [Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
> One monthly period closed the same way: it ended on 26 December, took usage recorded after a
> run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30, 264,
> one Developer shape scratch org, one asset, the default period boundary]. That is one period
> on one org, so record first there too.

---

## Step 4 — Verify

```bash
python skills/usage-consumption/scripts/qb_usage.py report --target-org <alias> --accounts "Infinitech"
sf apex run --file scripts/apex/validateRatedUsage.apex --target-org <alias>
```

> ⚠ **Set `USAGE_PERIOD_START` / `USAGE_PERIOD_END` at the top of
> `validateRatedUsage.apex` to the period you recorded into in step 2.** Without a
> declared window the validator picks up every historical journal for these assets:
> an old pending journal fails a clean run, and old rated summaries satisfy the
> arithmetic while the usage you just uploaded never rated at all.

The report shows what the runtime actually did — buckets, drawdown, rating. It labels
each bucket MONTHLY, TERM or OPEN with its window; only MONTHLY rows hold a period's
consumption and balance. Add `--as-of <a day in the period>` to list only the buckets
covering that day. The validator asserts it: `TotalAmount = OverageQuantity × NetUnitRate`, that rating
actually reached `RatingComplete`, and that the commitment drained before the grant.

Expected drawdown order, and the bases each uses:

| Order | Consumer | Decrements by |
|-------|----------|---------------|
| 1 | Commitment | the **discounted** quantity |
| 2 | Anchor grant | the **raw** quantity |
| 3 | Overage | rated per the commitment policy |

The grant is an included *allowance*, not a discount — usage it absorbs is never
discounted at all. That asymmetry is intentional and is the most common source of
"the math looks wrong" reports.

To confirm overage is even chargeable, read the governing policy — since 264 the
entitlement no longer carries the answer:

```bash
sf data query --target-org <alias> \
  -q "SELECT ProductUsageResource.Product.StockKeepingUnit,
             ProductUsageResource.UsageResource.Name,
             UsageOveragePolicy.OverageChargeable
      FROM ProductUsageResourcePolicy
      WHERE UsageOveragePolicyId != null"
```

A resource is shared across products — `Quantum Tokens` by six of them — so read the
product column too. The policy is per product *and* resource, not per resource.

---

## Step 5 — Reset

**In the org (admins only; builds with `utils` on, the default).** The Reset Account action clears an account's
orders, assets, contracts, invoices, quotes, opportunities **and its entire usage
graph**. Its Transactional scope keeps the quotes and opportunities, except quotes
built on its assets (renewals and amendments), renewal opportunities, and an
opportunity whose quotes are all deleted. It is for administrators: it shows only to a user with Modify All Data and
View All Data, and refuses anyone else before changing anything. It is destructive
and has no confirmation step — it resets the account you invoke it on. It ends on a
screen that lists what it removed and what it kept. A run that stops in its usage
cleanup keeps those deletes and asks to be run again; one that stops later keeps
only its usage deletes, and says whether a rerun gets further or what to delete
first (see `unpackaged/post_utils/README.md`).

**From the CLI (whole org).**

```bash
sf apex run --file scripts/apex/clearUsageData.apex --target-org <alias>
```

> ⚠ **`clearUsageData.apex` drains the usage graph — it does NOT delete assets,**
> and by default it preserves their `AssetRateCardEntry` rows too, so the assets keep
> their rates and can take usage again in a period no run has closed (see the table below).
> (Those rows are created
> with the asset and are **not** recreated for an existing one, so deleting them
> would leave a rate-less asset that can never rate again.)
>
> It also means a usage-only clear is *not* enough before rebuilding:
> `build_quote_to_asset.py` matches on **account + product**, so a leftover asset for
> the same SKU makes the next build ambiguous.

> ⛔ **A clear does NOT reopen the period. Re-testing the *same* period needs a full
> asset rebuild.**
>
> `clearUsageData.apex` drains the summaries, but the period state on the
> `UsageEntitlementAccount` / buckets survives, and a closed period never reopens. So
> the "period no run has closed yet" in the table below is the literal constraint,
> not a suggestion: record usage into the *same* period after a clear and the journals
> are stranded exactly as if you had orchestrated before recording them —
>
> ```
> stalled: 2 journal(s) still pending, no job running, and none started in the last look.
> no paused orchestration run is visible to this user.
> Either rating is complete for every open period, or these journals are stranded behind
> a period that already closed (unrecoverable: record usage BEFORE orchestrating that
> period). Also check that it was recorded on the anchor asset, not on a commitment.
> ```
>
> and the graph reads `UsageSummary 0 / UsageRatableSummary 0 / UsageBillingPeriodItem 0`
> while `TransactionJournal` sits at whatever you recorded. Nothing errors; the rated
> summary just reads zero. To re-run the same period, reset the account (Account
> Utilities) and rebuild the asset.

To rebuild from clean, the asset must go too:

| Goal | Do this |
|------|---------|
| Clear usage, then use a period **no run has closed yet** | `clearUsageData.apex` alone (leave `DELETE_ASSET_RATE_CARD_ENTRIES = false`). A run, by hand or daily, closes every period of the asset past its wait, not only the one you used: one run closed the five months after it, all empty [Measured: 2026-12-28, 264, one Developer shape scratch org]. So after a run only the current period and one still inside its wait are left, and neither can settle yet. For a settled result now, reset the account and rebuild the asset |
| Re-test the **same** period | Full per-account reset via **Account Utilities** (admins only), then rebuild the asset — a usage clear is not enough (see above) |
| Reload `qb-rates` design-time data | `clearUsageData.apex` with `DELETE_ASSET_RATE_CARD_ENTRIES = true` — ARCEs reference the RateCardEntry rows and block their replacement. The script doesn't touch `BindingObjectRateCardEntry`, the rates of assets bound to an account, contract or custom object; reloading over those is not measured |
| Rebuild the asset from scratch | Full per-account reset via **Account Utilities** in the org, admins only (removes assets, orders, quotes **and** the usage graph), then rebuild |

Re-run whichever you use until the reported remaining counts read **0** — a partial
teardown is expected on a large graph and is real progress, not a failure.

---

## When something looks wrong

| Symptom | Most likely cause |
|---------|-------------------|
| Rated usage is **zero**, no error | Ordering. Usage recorded after a run had closed that period, or booked into the current (still open) period |
| Zero on a brand-new account | A run, by hand or the daily one, closed the periods past their wait before the usage was recorded |
| Journals stuck at `Pending` | Uploaded to the commitment asset instead of the anchor, or one of the causes under [When orchestrate reports a stall](#when-orchestrate-reports-a-stall) |
| Commitment discount not applied | Missing `UsageCmtAssetRelatedObj` link between commitment and anchor — **or** a stale `Commitment_based_Rate_Adjustment`: check its `LastSyncDate` is later than the newest `AssetRateAdjustment.SystemModstamp` for that commitment (**not** `LastModifiedDate` — an internal process advances only the former, so a `LastModifiedDate` comparison can read fresh while the table is stale) (only bites on orgs built before 2026-07-26, when it joined the `CreateAssetOrderEvent` refresh chain) |
| Discount applied where you expected full price (or vice versa) past the commitment | `Lowest Commitment Rate` vs `Bounded Object Rate` on the commitment policy — design-time only, not visible in runtime data |
| `OverageQuantity` non-zero, commitment not exhausted | Expected. It means "beyond the included allowance", not "beyond the commitment" |
| `UsageRatableSummary` rated non-zero, but the period's `UsageBillingPeriodItem.OverageAmount` is **0**, on an asset with **no commitment** | The platform's `Create_Liable_Summary_v4` DPE: its `IF(ISNULL({CmtNetUnitRate}), …)` takes the wrong branch when no commitment rate exists. `prepare_rating` step 10 (`patch_liable_summary_dpe`) patches it on every build that has the `rating` flag on. An org built earlier needs `cci task run patch_liable_summary_dpe --org <alias>`. Then set the row's `Status` back to `LiableSummaryComplete` (the DPE only picks up `New` or `LiableSummaryComplete`) and orchestrate again. Measured 2026-12-07 on a fresh 264 build: 0 before, 15,500 × 0.7045 = 10,919.75 after |
| A rated line is `RatingFailed` with `INTERNAL_ERROR` | Check first that the asset has rates: `AssetRateCardEntry`, or `BindingObjectRateCardEntry` when it is bound to an account, contract or custom object. Seen on one org whose asset had none |
| Activation fails `FAILED_ACTIVATION` | Account has no shipping address or bill-to contact |
| Prices right in USD, wrong in another currency | A pricing lookup step missing `CurrencyIsoCode` |
| `CommitmentQuantity` / `CommitmentSpend` entitlement stuck `PENDING` | **Not supported by the platform:** Help's [Usage Management Limits](../salesforce/264/help/articles/ind.um_usage_management_limits.htm.md) says Consumption Management doesn't process monetary or quantity commitment products. Both model types hold every entitlement at `PENDING` with zero buckets while an `Anchor` on the same org reaches `PROCESSED`, so the asset looks fine and simply never rates (on 264: both read as `PENDING` on 2026-08-14; `QB-QTY-CMT` again on 2026-12-07, with 0 buckets). Sell a token `Commit` product (`QB-CMT-TKN-*`) instead |

Deeper diagnosis: [Troubleshooting skill](../../skills/troubleshooting/references/usage-and-billing-errors.md)
→ *Usage & Consumption Errors*.

## Reference

| Need | Where |
|------|-------|
| Scenario catalog + arithmetic | [qb-consumption-demo-scenarios.md](qb-consumption-demo-scenarios.md) |
| Object/field model and platform rules | [`domains/usage.md`](../../skills/revenue-cloud-data-model/references/domains/usage.md) |
| Building assets, endpoint contracts | [`building-usage-assets.md`](../../skills/usage-consumption/references/building-usage-assets.md) |
| Verification layers, adding invariants | [`verification.md`](../../skills/usage-consumption/references/verification.md) |
