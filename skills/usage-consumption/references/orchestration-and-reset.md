# Orchestration Timing, Exit Codes and the Convergent Reset

Read this when a period will not settle or closed empty, when `qb_usage.py orchestrate` exits `1`, `2` or `3` or a wait of
your own ends too early, when you need what an exit of one of the three scripts means, when a commitment rate or an
overage amount looks wrong, when a usage clear did not let you re-test a period, or before changing either reset.
Goes with [SKILL.md](../SKILL.md).

## When a period closes

**Book usage into a PAST period.** Drawdown and final rating settle only when a
period *completes*. A period **settles** when its summary is final and drawdown and final rating are done.
To settle a demo, use a period that ended more than 3 days ago (the default wait below): record its usage, then orchestrate.
The one-day condition and the wait below are two separate statements about two steps:

- **The one-day condition: zero-usage summaries and the next period.** Once the period has started and its end is less
  than one day after the run time, a run creates zero-usage summaries (their usage amount is zero) and moves the usage entitlement account to its next billing period
  once the current one has expired [Platform behaviour, traced].
- **The wait: when a usage summary is complete.** Help says the process adds a waiting period after the ratable period's
  end, 3 days by default, which can be changed in the flows. After it the usage summary becomes `UsageSummaryComplete`,
  drawdown and the net unit rate follow on the day after the wait, and usage added later is ignored for that period
  [Help, "Orchestrate Usage Management Flow Stages": `ind.um_usage_orchestration_flow_stages`]. So a period that has just
  ended can stay `InProgress`: run the orchestration again after the wait.
  - **In this repo.** `RLM_OrchestrateUsageManagement` passes no input to the platform subflows it calls, so it sets no
    wait of its own [Repo: force-app/main/default/flows/RLM_OrchestrateUsageManagement.flow-meta.xml]. Those subflows are
    not in the repo. [Open: read in an org what wait the subflow that creates usage summaries uses, and whether the
    one-day condition is a separate input]
  - **Measured.** One resource rated daily, with a rating delay of 0 on its policy: a run on 11 December left the days up
    to 7 December `RatingComplete` and 8 to 11 December `InProgress` (both on `UsageRatableSummary`)
    [Measured: 2026-12-11, 264, one scratch org, one resource]. Why it still lagged
    three days with a delay of 0 is not explained, so do not treat the policy's rating delay as the control for the wait.
    On another org, of Developer shape, 22, 23 and 24 December each closed 3 days and 8 hours after the day ended, by the daily run. A run by
    hand on 25 December had left all three open
    [Measured: 2026-12-25 to 2026-12-28, 264, one scratch org, one resource rated daily].
    One monthly period, 27 November to 26 December, stayed open through the runs of 28 and 29 December and closed with
    the daily run of 30 December, also 3 days and 8 hours after it ended [Measured: 2026-12-28 to 2026-12-30, 264, one
    Developer shape scratch org, one asset, the default period boundary].
- **A run before the period ends.** It still summarises recorded usage, with provisional amounts. The same run left a
  monthly resource's December `UsageRatableSummary` `InProgress`, with an amount for the usage so far, while November's was
  `RatingComplete` [Measured: 2026-12-11, 264, one scratch org]. No such run has been seen to settle its period, so do
  not plan a demo on settling the current one early.

It is inferred, not measured, that settling also needs the move to the next billing period. In that monthly case the next period's
summaries were there from the first run, two days before the period closed, so having them did not close it [Open: read when
the usage entitlement account moves, for a period that is still inside its wait].

**Usage recorded late.** Record a period's usage before you orchestrate it.

- **After the period has closed** it is too late. June periods were read on 24 July 2026, more than three weeks after they
  ended: usage recorded after a pass had closed June stayed `Pending` [Repo: datasets/sfdmu/qb/en-US/qb-rating/README.md].
- **Inside the wait** it still counted, as Help says. Usage was recorded for days that had ended up to about two and a half days
  before, after a run had already gone over them. The next run rated it, and the amounts held when the days closed, also where
  the closing daily run was the first to see the usage
  [Measured: 2026-12-25 to 2026-12-28, 264, one scratch org, one resource rated daily].
- **For a monthly period** it counted too, once: usage recorded about a day and a half after the period had ended, and after
  a run, was taken by the next run, and the amount held when the period closed [Measured: 2026-12-28 to 2026-12-30,
  264, one Developer shape scratch org, one asset, the default period boundary]. Don't plan on it: record first.

A later run rates an open period again: with more usage recorded, the ratable summary was rated on the new total, tiers
included, while the liable summary kept its first amount, because its job did not run that time. The run was about a day
from the end of its period, so it may already have met the one-day condition
[Measured: 2026-12-13, 264, one scratch org] [Open: rerun until `Create_Liable_Summary_v4` runs, then compare the liable summary with the ratable one].

The platform's own orchestration and scheduled
flow templates are Draft with a one-time schedule, so nothing runs them automatically.
This repo's `RLM_OrchestrateUsageManagement` is different: it is deployed Active with a
Daily schedule `[Repo: force-app/main/default/flows/RLM_OrchestrateUsageManagement.flow-meta.xml]`,
so a scheduled run can close a period past its wait on its own. A backdated asset's
past periods are open to that run as soon as the asset exists, so record their usage before the next
daily run; otherwise that run closes those past their wait empty, as a first manual pass
would (Example 1, step 3, in [SKILL.md](../SKILL.md#examples)) `[inferred]`. The daily run is at midnight in the
org's default time zone, not UTC. This repo's flow sets it: a Daily schedule with `<startTime>00:00:00.000Z</startTime>` and no
time zone of its own. The stored `Z` does not mean UTC: a schedule-triggered flow's start time follows the org's default time zone
[Help: [schedule-triggered flow considerations](https://help.salesforce.com/s/articleView?id=platform.flow_considerations_trigger_schedule.htm&type=5), live page read 2026-12-25, not in the snapshot].
On three builds set to Los Angeles, the job's own time zone was `America/Los_Angeles` and its next run 08:00 UTC
[Measured: 2026-12-25, 264, three scratch orgs, Enterprise and Developer shape]. It fired at 08:00 UTC on those three and on a
fourth. On the two Developer shape orgs its jobs ran to the end; on the two Enterprise ones it paused at the same step as the runs started by hand;
the next day's daily run ran to the end ([When runs stay paused](#when-runs-stay-paused))
[Measured: 2026-12-25 and 2026-12-26, 264, four scratch orgs]. On one Developer shape org it closed a day that held no usage,
3 days and 8 hours after the day ended [Measured: 2026-12-27, 264, one scratch org, one resource rated daily]. To read it on an org:
`SELECT CronJobDetail.Name, TimeZoneSidKey, PreviousFireTime, NextFireTime FROM CronTrigger WHERE CronJobDetail.Name LIKE 'RLM_OrchestrateUsageManagement%'`. Not established: how raw usage is aggregated into the summary, and whether the
period dates can be edited.

## Preview with `orchestrate --dry-run`

`python3 "<skill_dir>/scripts/qb_usage.py" orchestrate --target-org <alias> --dry-run` starts nothing. It makes the same check for
the Apex class and the flow (exit `3` if one is not found), reads the count of pending journals, prints it and exits
`0`. With `--passes` of 1 or more it also prints the `--passes`, `--interval`, `--max-wait` and `--quiet-window` a
real run would use.

The plan lists what a real run would attempt with these arguments. Steps marked "if ..." depend on what the org holds,
and the plan does not predict a step that the real run skips or refuses because of what the org holds.

- It does not predict whether the journals will move, and does not look at running jobs.
- It still writes a local temp file, the Apex a real run would send, removed on a normal return and on a failed read.
  Nothing is sent from it.
- `--passes`, `--quiet-window` and `--max-wait` are not range-checked. With `--passes` below 1, the plan says that no pass
  would run: a real run starts no orchestration and exits `1` (the class and flow check comes first, and exits `3`).

The script refuses, with exit `2` and before any org call: an option name that is not written in full, on any of its
subcommands; `--target-org` given more than once, blank, or with a control character; and `orchestrate --interval`
below 0. Such an exit `2` prints an `error:` line and is not a stall. A real run with `--interval 0` polls without a
pause between passes; the quiet window still waits (`--quiet-window`).

## Exit codes of the three scripts

What each exit ordinarily means today. All three exit `0` for `--help`. An `sf` CLI that is missing or cannot
be executed ends each with `2` and one line on standard error, at whichever of the script's own `sf` calls meets it. The
rows below call that "cannot be started"; its two exceptions are the last two lines under *Limits of these codes*. No sign-in does not give `2`, so read
the output as well as the code. Two limits hold for every row:

- **Exit `1` is also any error the script does not catch,** with a traceback and possibly before its summary prints:
  a reply in a shape it does not expect, or a date its arithmetic cannot hold (a year near 9999). The rows name the
  common cases, not all of them.
- **Exit `0` does not prove that every read succeeded or that every name you gave was acted on.** The cases known
  are stated under each table.

**`qb_usage.py`** (`audit`, `report`, `orchestrate`):

| Exit | When |
|---|---|
| `0` | `audit`: no problem counted. `report`: it ran to the end and no query failed, with rows or with none. `orchestrate`: the journals aggregated and the rating jobs settled; with `--dry-run`, the plan printed |
| `1` | `audit`: a problem counted, or no usage products read, as with no sign-in. `report`: a query failed, as with no sign-in; it prints what it could read and then how many failed. `orchestrate`: not ready or a failed run ([below](#how-orchestrate-decides-it-is-done)), no sign-in, a real run with `--passes` below 1, or a negative `--quiet-window` once the run reaches its quiet wait (a traceback, possibly after orchestration started) |
| `2` | A refused argument, or an `sf` CLI that cannot be started, in all three. `orchestrate` also: a real run stalled, with journals pending and no job running. To tell them apart: a stall prints its report on standard output; the missing tool prints one line on standard error, before any org call when `sf` cannot be started from the first call; a refused argument prints the parser's message |
| `3` | `orchestrate`, a dry run too: the Apex class or the flow was not found, and nothing was started |

`audit` and `report` print `org=<the --target-org value>` first. In both, a reply that is not JSON, or a JSON object
with no result, prints `query failed:` and is read as no rows. `report` then ends `1`, and `audit` can still exit `0`
after a failed read. The `sf` exit status does not decide it: a reply that carries rows is taken as read even when
`sf` exited non-zero.

**`build_quote_to_asset.py`:**

| Exit | When |
|---|---|
| `0` | No account failed: each one processed reached an asset, with usage buckets unless `--skip-usage-verify`; with `--dry-run`, no plan failed. Also when `--accounts` names no account, as an empty value does (`0/0`) |
| `1` | At least one account failed, in a dry run too: a step or a read failed (as with no sign-in) or an `sf` call timed out |
| `2` | A refused argument, before any account is processed. An `sf` CLI that cannot be started, at whichever call meets it |

In a dry run without `--allow-existing-asset`, an account named twice is planned once and the repeat is not counted:
the summary line reads `1/2 account(s) planned` and the exit is still `0`. Read the count, not only the code.

**`verify_backdated_billing.py`:**

| Exit | When |
|---|---|
| `0` | The scenario passed (for `rollback`, a refusal whose text contains `period has started` is the pass, a substring test that does not prove why it was refused; a refusal without it fails); `--prepare-only` built and invoiced the asset and printed the next command; or `--dry-run` printed the plan |
| `1` | A step, a read or a check failed, in a dry run too (as with no sign-in). A timed-out `sf` call (a traceback; a timeout inside the build it starts is a `FAIL` line instead) |
| `2` | An argument that the parser or the script's own checks refuse, such as an `--effective` that is not a 1st or not a calendar date. In a dry run also arguments for the build that the builder refuses; a real run ends `1` for those. An `sf` CLI that cannot be started at one of the verifier's own calls |

One read does not fail it: when the currency read is refused or returns nothing, amounts are compared at two decimal
places.

Limits of these codes:

- No sign-in ends all three with `1`, not `2`.
- `orchestrate` keeps `3` for a class or flow it does not find.
- Without `--ramp-years`, `build_quote_to_asset.py` does not refuse a `--start` or `--end` that is not a calendar date.
  The value goes on to the org (not run against an org).
- An empty `--effective` takes the default date.
- Most refusals print the usage text before the `error:` line.
- The one-line exit `2` is for an `sf` that is missing or cannot be executed. A host that cannot create a process at
  all (a process or open-file limit reached) ends in a traceback and `1`.
- The verifier starts the builder as a process of its own. A builder that ends `2` in a real run, for an argument it
  refuses or an `sf` it cannot start, is a `FAIL` line on standard output and exit `1` from the verifier.

## How `orchestrate` decides it is done

The exit codes here are those of a real run whose arguments parsed. A refused argument exits `2` before any job is
checked, and a dry run's exit `0` means only that the plan printed. An `sf` that cannot be started from the first call also
exits `2`, with one line on standard error and no stall report; if it stops working during a run, that line can follow
output already printed, a stall line included.

The command polls the rating jobs itself, so exit `0` already covers them (the jobs only: a period still inside its wait can stay `InProgress` after an exit `0`); treat exit
`1` as "check again", not as a failed run, unless it comes with a traceback, usually naming
`ApexRunError`: then a count of the journals or the jobs, or an Apex run, failed (a `ValueError` instead is a
negative `--quiet-window`). (A read that only
describes what the org shows prints "could not read" and does not change the exit code.) Contract is stated at the top of
`<skill_dir>/scripts/qb_usage.py`. Before its first pass it reads the org for the Apex class it calls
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
`BatchJobStatusChangedEvent`). What to check and do then: [When runs stay paused](#when-runs-stay-paused). A
closed period stays possible. A paused run is
normal while its job runs, and the subscriber has no row when nothing is paused. Nothing in this
repo describes the fields read on `FlowInterview` and `EventBusSubscriber`; live reads showed which
ones to use [Measured: 2026-12-25, 264, three scratch orgs, Enterprise and Developer shape].

The `BatchJob` query keys on **status, not job name** — deliberately, and so does the script. The
`_v3` names these jobs carried through 262 are *absent* on 264, not merely renamed, so a
hand-written wait keyed to a name matches nothing and reads as "rating finished" the
moment it starts. See `docs/guides/usage-consumption-runbook.md` → *Step 3* for the
measured timings.

## When runs stay paused

On a new org, the orchestration runs can stop after their first job and stay paused for hours, with no error. Seen on two of
five fresh scratch orgs, both Enterprise shape. The third Enterprise shape org and the two Developer shape ones ran to the end, so
on a Developer shape org look for another reason first. **The cause is not known** [Measured: 2026-12-24 to 2026-12-26, 264, five
scratch orgs: three Enterprise shape, two Developer shape].

**What you see.** The job "Create Empty Summaries" is Completed, `Create_Usage_Summary_v4` never starts, and the journals stay
`Pending`. `orchestrate` exits `2` and lists the paused runs. Runs started later, the daily one included, paused too.

**What to check:**

| Check | Query | In this state |
|---|---|---|
| The daily job's last run | the `CronTrigger` query under [When a period closes](#when-a-period-closes) | it fired on time |
| Paused runs | `SELECT InterviewLabel, CurrentElement, CreatedDate FROM FlowInterview WHERE InterviewStatus = 'Paused' AND InterviewLabel LIKE 'RLM Orchestrate Usage%'` | one per run started, though no job is running |
| The subscriber that resumes them | `SELECT Name, Status, Position, Tip FROM EventBusSubscriber WHERE Topic = 'BatchJobStatusChangedEvent'` | `Position` stays behind `Tip`. `Status` reads `Running` either way |
| The journals | `SELECT Status, COUNT(Id) FROM TransactionJournal WHERE UsageType = 'UsageManagement' GROUP BY Status` | `Pending` |

On a healthy run one interview is paused while each job works and `Position` equals `Tip`. With nothing paused, the subscriber has no row.

**What to do: don't reset the account; read the journals after each daily run.** The first daily run can pause too: it did on both
orgs [Measured: 2026-12-25, 264, two Enterprise shape scratch orgs]. The paused runs went away by themselves, about 4 and 24 hours
after the first one paused. No job followed at once, so the journals were still `Pending`; the next daily run processed them on both
[Measured: 2026-12-26, 264, the same two orgs]. So no paused run does not mean the usage is rated. What released them is not known, and starting a run by
hand after the release was not tried. A closed period can still be the reason for `Pending` journals: see above.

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

## Which reset to use

- **Clearing usage but keeping the assets** — only for a period **still open** (none settles yet):
  `clearUsageData.apex` alone. It preserves `AssetRateCardEntry` by default —
  those rows are created with the asset and are **not** recreated for an existing
  one, so deleting them strands a rate-less asset. Set
  `DELETE_ASSET_RATE_CARD_ENTRIES = true` only when reloading `qb-rates` or when
  the assets are going away too.
- **Re-testing the SAME period**: a usage clear is **not enough**.
  Reset the account and rebuild the asset ([why](#why-a-usage-clear-is-not-enough)).
- **Rebuilding assets from scratch**: `clearUsageData.apex` is **not enough** — it does **not** delete `Asset` records.
  Use the full per-account reset (`RLM_AccountUtilities`, or Account Utilities in the org) first.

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
commitment rate). `prepare_rating` step 10 (`patch_liable_summary_dpe`) patches it. An org
built earlier needs that task run by hand, then the row reset to `LiableSummaryComplete`
and orchestrated again [Measured: 2026-12-07, 264, scratch, one org; todo 047]
