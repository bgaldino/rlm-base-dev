# Orchestration Timing, Exit Codes and the Convergent Reset

Read this when a period will not settle or closed empty, when `qb_usage.py orchestrate` exits `1`, `2` or `3` or a wait of
your own ends too early, when a commitment rate or an overage amount looks wrong, when a
usage clear did not let you re-test a period, or before changing either reset. Goes with [SKILL.md](../SKILL.md).

## When a period closes

**Book usage into a PAST period.** Drawdown and final rating settle only when a
period *completes*. A period is picked up for summarising once its end is less than one
day after the run time (and it has started); run the orchestration after that. Running it
earlier in the same period (more than about a day before the end) creates nothing, so a demo
cannot settle the current period early. No other completion trigger was found
[Platform behaviour, traced in part]. The platform's own orchestration and scheduled
flow templates are Draft with a one-time schedule, so nothing runs them automatically.
This repo's `RLM_OrchestrateUsageManagement` is different: it is deployed Active with a
Daily schedule `[Repo: force-app/main/default/flows/RLM_OrchestrateUsageManagement.flow-meta.xml]`,
so a scheduled run can close an eligible period on its own. A backdated asset's
past periods are eligible as soon as it exists, so record their usage before the next
daily run; otherwise that run closes them empty, as a first manual pass
would (Example 1, step 3, in [SKILL.md](../SKILL.md#examples)) `[inferred]`. The daily run is at midnight in the
org's default time zone, not UTC. This repo's flow sets it: a Daily schedule with `<startTime>00:00:00.000Z</startTime>` and no
time zone of its own. The stored `Z` does not mean UTC: a schedule-triggered flow's start time follows the org's default time zone
[Help: [schedule-triggered flow considerations](https://help.salesforce.com/s/articleView?id=platform.flow_considerations_trigger_schedule.htm&type=5), live page read 2026-12-25, not in the snapshot].
On three builds set to Los Angeles, the job's own time zone was `America/Los_Angeles` and its next run 08:00 UTC
[Measured: 2026-12-25, 264, three scratch orgs, Enterprise and Developer shape]. On a fourth it fired at 08:00:08 UTC and ran its jobs
to the end; that org held no usage, so it does not show what the run closes [Measured: 2026-12-25, 264, one Developer shape scratch org].
It also fired on two of the three, where its run paused at the same step as the ones started by hand [Measured: 2026-12-25, 264, two Enterprise scratch orgs]. To read it on an org:
`SELECT CronJobDetail.Name, TimeZoneSidKey, PreviousFireTime, NextFireTime FROM CronTrigger WHERE CronJobDetail.Name LIKE 'RLM_OrchestrateUsageManagement%'`. Not established: how raw usage is aggregated into the summary, and whether the
period dates can be edited.

## How `orchestrate` decides it is done

The command polls the rating jobs itself, so exit `0` already covers them; treat exit
`1` as "check again", not as a failed run, unless it comes with a traceback, usually naming
`ApexRunError`: then a count of the journals or the jobs, or an Apex run, failed. (A read that only
describes what the org shows prints "could not read" and does not change the exit code.) Contract is stated at the top of
`scripts/qb_usage.py`. Before its first pass it reads the org for the Apex class it calls
(`RLM_UsageOrchestrationController`, deployed with the optional tools in `unpackaged/post_utils`,
so an org built with `utils` off lacks it) and for the flow `RLM_OrchestrateUsageManagement`. If a
read does not find one (it is not there, or the running user cannot see it), the command names it,
starts nothing and exits `3`. A read that fails, or a flow with no active version, is reported and
does not stop it. The chain runs its steps a few seconds apart, ending with
`Create_Liable_Summary_v4`, so between two steps nothing is running yet rating is not done.
Exit `0` therefore needs two looks `--quiet-window` seconds apart (default 60) with no job
running and none created between them. Once no journal is pending, later passes stop re-running
orchestration and only poll: each run restarts the chain, so re-running it every pass kept
the chain busy and the command exited `1` on a healthy org. A step that starts later than that window after the
previous one is the case the exit code cannot cover (a false `0`, or a false `2` while journals are
pending), so confirm before verifying
(the `BatchJob` query in [SKILL.md](../SKILL.md#3-orchestrate)).

**Before it calls a stall** (exit `2`) it asks whether a job is running. Journals stay `Pending`
until the summary job is nearly done, and that job can outlast three passes: about 4 to 9 minutes in
ten runs with 2 to 11 journals [Measured: 2026-12-24 and 2026-12-25, 264, three scratch orgs, Enterprise and Developer shape]. While any job runs it waits, starting no
more orchestration, up to `--max-wait` seconds from the first call (default 900; `--passes` and `--interval` do not
limit this wait), then exits `1` and
names the jobs still running. With no job running, and none started across `--quiet-window`, it exits `2` and prints
what the org shows: jobs that failed, and orchestration runs that are **paused** although no job is
running, with the position of the subscriber that resumes them (`EventBusSubscriber`, topic
`BatchJobStatusChangedEvent`). Such runs were seen on two Enterprise orgs; the cause is not known, and a
closed period stays possible [Measured: 2026-12-25, 264, scratch, two orgs]. A paused run is
normal while its job runs, and the subscriber has no row when nothing is paused. Nothing in this
repo describes the fields read on `FlowInterview` and `EventBusSubscriber`; live reads showed which
ones to use [Measured: 2026-12-25, 264, three scratch orgs, Enterprise and Developer shape].

The `BatchJob` query keys on **status, not job name** — deliberately, and so does the script. The
`_v3` names these jobs carried through 262 are *absent* on 264, not merely renamed, so a
hand-written wait keyed to a name matches nothing and reads as "rating finished" the
moment it starts. See `docs/guides/usage-consumption-runbook.md` → *Step 3* for the
measured timings.

## Why the reset converges

This covers `clearUsageData.apex` and `RLM_AccountUtilities.delAccountRelatedObjects`.

Both use a **convergent loop** — attempt every object each round, stop when a round
makes no progress — and both clamp each delete to the transaction's remaining DML
row budget, reporting a partial teardown rather than throwing. Two consequences
worth knowing:

- **Re-run until the remaining counts read zero.** A partial teardown is expected on
  a large graph and is real progress, not a failure. Account Utilities says so on
  its result screen: a run that stops early asks to be run again.
- **Usage teardown must sit outside any rollback boundary.** In
  `RLM_AccountUtilities` it deliberately runs *before* the savepoint: inside it, one
  later exception would roll back every usage row removed and the reset could never
  converge across reruns.

## Why a usage clear is not enough

- **Re-testing the SAME period**: a usage clear is **not enough**. The clear drains
  the summaries but leaves the period closed, so the next journals strand with
  *"stranded behind a period that already closed"* and the graph reads zero while
  `TransactionJournal` holds what you recorded. Reset the account and rebuild the
  asset.
- **Rebuilding assets from scratch**: `clearUsageData.apex` is **not enough** — it
  drains the usage graph but does **not** delete `Asset` records, and
  `build_quote_to_asset.py` matches on account + product, so a leftover asset for
  the same SKU makes the next build ambiguous. Use the full per-account reset
  (`RLM_AccountUtilities`, or Account Utilities in the org) first.

## A commitment rate that is not live

**DO NOT** assume a freshly sold commitment's rate is live on an org built before
`Commitment_based_Rate_Adjustment` was added to the `CreateAssetOrderEvent` refresh
chain (`RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info`). That flow now
queues the table's refresh on order activation with the asset and binding-object tables
in the chain (it ran as the activating user and refreshed for a non-admin [Measured: 2026-11-18, 264, scratch,
one org]; see decision-tables rule 1), but on an older org
nothing re-syncs the table and consumption rates at the undiscounted anchor rate with no
error. Check `LastSyncDate` is after the `AssetRateAdjustment` rows

## A zero overage amount

**DO NOT** read a zero `UsageBillingPeriodItem.OverageAmount` on an asset with no
commitment as "nothing to bill" when its rated summary is non-zero. The platform's
`Create_Liable_Summary_v4` DPE bills that overage as 0 (an `ISNULL` branch on the missing
commitment rate). `prepare_rating` step 9 (`patch_liable_summary_dpe`) patches it. An org
built earlier needs that task run by hand, then the row reset to `LiableSummaryComplete`
and orchestrated again [Measured: 2026-12-07, 264, scratch, one org; todo 047]
