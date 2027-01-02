#!/usr/bin/env python3
"""`qb_usage.py orchestrate` reports settled only after a quiet window (todo 047).

    python tests/test_qb_usage_orchestrate.py   (no org, stdlib only)

Each orchestration pass runs a Data Processing Engine chain one step after another, a few
seconds apart, with Create_Liable_Summary_v4 last. On 2026-12-07 orchestrate exited 0 in the
gap between two steps: every job so far was Completed and the liable-summary job did not exist
yet. These checks script the SOQL rows (sf_query, sf_apex and time.sleep are stubbed) for that
gap and for the cases around it.

They also cover the stall report (exit 2). Until 2026-12-25 it was printed after three passes
with no journal moved, even while the job that moves them was still running, and it called
those journals unrecoverable. TimedOrg plays such runs against a clock.

It also covers the check orchestrate makes before it sends any Apex
(scripts/usage_tools_check.py): the org must hold the class it calls and the flow it starts.
`sf` is stubbed there too.
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("qb usage orchestrate")
check = harness.check

spec = importlib.util.spec_from_file_location("qb_usage", REPO / "skills/usage-consumption/scripts/qb_usage.py")
qb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qb)
real_sf_rows, real_sf_query = qb.sf_rows, qb.sf_query     # run() puts fakes in their place

TERMINAL = ("Completed", "Failed", "Canceled", "CompletedWithFailures")


class FakeOrg:
    """Answers the three COUNT queries orchestrate makes, from scripted job lists.

    `journals` is consumed one value per TransactionJournal query (the last one repeats).
    `jobs` is a list of org states, each a list of BatchJob Status values. ONE state is
    consumed per BatchJob query, whichever count it asks for, and the last one repeats --
    so a job can appear between any two queries, as it can in a live org. A settle check
    makes four: total, non-terminal, (quiet window), non-terminal, total.
    `fail_batch` makes every BatchJob query fail as sf_query does: [].
    """

    def __init__(self, journals, jobs, fail_batch=False, missing=()):
        self.journals = list(journals)
        self.jobs = list(jobs)
        self.fail_batch = fail_batch
        self.missing = list(missing)
        self.needs_checks = []
        self.batch_soql = []
        self.sleeps = []
        self.apex_runs = 0

    def _next(self, seq):
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def query(self, org, soql):
        if "FROM TransactionJournal" in soql:
            return [{"c": self._next(self.journals)}]
        if "FROM BatchJob" in soql:
            self.batch_soql.append(soql)
            if self.fail_batch:
                return []
            state = self._next(self.jobs)
            if "NOT IN" in soql:
                return [{"c": sum(1 for s in state if s not in TERMINAL)}]
            return [{"c": len(state)}]
        raise AssertionError(f"unexpected SOQL: {soql}")

    def apex(self, org, path):
        self.apex_runs += 1
        return ["ORCH: ok"]

    def needs(self, org, *args, **kwargs):
        self.needs_checks.append((org, args, kwargs))
        return list(self.missing)

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def clock(self):
        return sum(self.sleeps)

    def rows(self, org, soql):
        return self.query(org, soql), None


class TimedOrg(FakeOrg):
    """An org whose rows depend on how long the command has slept.

    `journals` is a list of (from_second, pending count). `jobs` is a list of (name, start,
    end, final status); an `end` of None never ends. `interviews` and `subscribers` are the
    rows those two reads return, or a string: the message of a failed read. `job_list_error`
    fails the reads that list jobs, not the ones that count them. The org also holds a run
    that is not paused and a subscriber to another event: a read without its filter gets them.
    """

    OTHER_RUN = {"InterviewLabel": "RLM Orchestrate Usage Management 12/1/2026, 1:00 AM",
                 "CurrentElement": "NotPaused", "CreatedDate": "2026-12-01T09:00:00.000+0000"}
    OTHER_SUBSCRIBER = {"Name": "Other Subscriber", "Status": "Running", "LastProcessed": "1",
                        "LastPublished": "9", "LastError": None}

    def __init__(self, journals, jobs=(), interviews=(), subscribers=(), job_list_error=None):
        super().__init__(journals=[0], jobs=[[]])
        self.timeline = list(journals)
        self.timed_jobs = list(jobs)
        self.interviews = interviews
        self.subscribers = subscribers
        self.job_list_error = job_list_error
        self.other_soql = []

    def _jobs_now(self):
        t = self.clock()
        return [{"BatchJobDefinitionName": name, "Type": "Calc",
                 "Status": final if end is not None and t >= end else "InProgress",
                 "CreatedDate": f"2026-12-25T02:{start // 60:02d}:{start % 60:02d}.000+0000"}
                for name, start, end, final in self.timed_jobs if t >= start]

    def query(self, org, soql):
        if "FROM TransactionJournal" in soql:
            return [{"c": [n for at, n in self.timeline if self.clock() >= at][-1]}]
        assert "COUNT(Id) c FROM BatchJob" in soql, f"unexpected SOQL: {soql}"
        self.batch_soql.append(soql)
        jobs = self._jobs_now()
        if "NOT IN" in soql:
            jobs = [j for j in jobs if j["Status"] not in TERMINAL]
        return [{"c": len(jobs)}]

    def rows(self, org, soql):
        self.other_soql.append(soql)
        if "FROM BatchJob" in soql:
            if self.job_list_error:
                return [], self.job_list_error
            jobs = self._jobs_now()
            if " IN (" not in soql:
                return jobs, None
            before, listed = soql.split(" IN (", 1)
            named = listed.split(")")[0].replace("'", "").split(",")
            return [j for j in jobs
                    if (j["Status"] in named) != before.endswith("NOT")], None
        if "FROM FlowInterview" in soql:
            answer, other, kept = (self.interviews, self.OTHER_RUN,
                                   "InterviewStatus = 'Paused'" in soql)
        elif "FROM EventBusSubscriber" in soql:
            answer, other, kept = (self.subscribers, self.OTHER_SUBSCRIBER,
                                   "Topic = 'BatchJobStatusChangedEvent'" in soql)
        else:
            raise AssertionError(f"unexpected SOQL: {soql}")
        if isinstance(answer, str):
            return [], answer
        return list(answer) + ([] if kept else [other]), None


def run(fake, passes=4, quiet_window=60, org_check=None, max_wait=900, dry_run=False):
    qb.sf_query = fake.query
    qb.sf_rows = fake.rows
    qb.sf_apex = fake.apex
    qb.usage_tools_problems = org_check or fake.needs
    qb.time = types.SimpleNamespace(sleep=fake.sleep, monotonic=fake.clock)
    out = io.StringIO()
    error = None
    with contextlib.redirect_stdout(out):
        try:
            code = qb.cmd_orchestrate(types.SimpleNamespace(
                target_org="x", passes=passes, interval=90, quiet_window=quiet_window,
                max_wait=max_wait, dry_run=dry_run))
        except qb.ApexRunError as exc:
            code, error = None, exc
    return code, out.getvalue(), error


DONE = ["Completed"] * 5          # Empty Summaries .. Retrieve Net Unit Rates, all Completed
WITH_LIABLE_RUNNING = DONE + ["InProgress"]
WITH_LIABLE_DONE = DONE + ["Completed"]

print("the between-steps gap is not settled")
# Pass 1 looks in the gap: five jobs Completed, Create_Liable_Summary_v4 not created yet.
# During the quiet window it is created and is running at the second look.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, DONE, WITH_LIABLE_RUNNING, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("the gap on the last pass exits 1, not 0", code == 1, out)
check("and never prints settled", "settled" not in out, out)
check("it waited the quiet window before deciding", 60 in fake.sleeps, str(fake.sleeps))

# Same gap, but the liable job is created AND completes inside the window: nothing is
# running at either look, only the job count gives it away.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, DONE, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("a step created and finished inside the window still exits 1", code == 1, out)
check("and says a job started during the window", "started during the 60s quiet window" in out,
      out)

print("a job created between the first look's two queries is not settled")
# The race the bracketing closes. The liable job is created just after the first total
# read and finishes before the first status read, so no status read ever sees it running
# and its successor has not started by the second look. Only the last total read, taken
# after the window, can see it -- read running-then-total and it hides in the baseline.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("a step that hides between the first look's queries exits 1", code == 1, out)
check("the first look reads the total before the status",
      len(fake.batch_soql) == 4 and "NOT IN" not in fake.batch_soql[0]
      and "NOT IN" in fake.batch_soql[1], "\n".join(fake.batch_soql))
check("and the second look reads the status before the total",
      "NOT IN" in fake.batch_soql[2] and "NOT IN" not in fake.batch_soql[3],
      "\n".join(fake.batch_soql))

print("a quiet chain settles")
fake = FakeOrg(journals=[3, 0], jobs=[DONE, DONE, WITH_LIABLE_RUNNING, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=4)
check("the gap, then the liable job, then quiet: exit 0 on a later pass", code == 0, out)
check("only after the liable job finished",
      out.count("pass ") == 2 and "all journals processed and rating jobs settled" in out, out)

fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("nothing running and no new job across the window: exit 0", code == 0, out)
check("the window length is reported", "for 60s" in out, out)

fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1, quiet_window=150)
check("--quiet-window sets the wait", 150 in fake.sleeps and code == 0, str(fake.sleeps))

print("orchestration is not re-run once journals reach 0")
# Live run, 2026-12-07: re-running startOrchestration every pass restarted the DPE chain
# (Create Empty Summaries every ~95s), so it never went quiet and orchestrate exited 1.
# Once a pass leaves no journal pending, later passes must only poll the jobs.
RUNNING = DONE + ["InProgress"]
fake = FakeOrg(journals=[3, 0], jobs=[RUNNING] * 6 + [WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=8)
check("a chain that runs for several passes settles with exit 0", code == 0, out)
check("orchestration ran exactly once -- the pass that drained the journals",
      fake.apex_runs == 1, f"apex_runs={fake.apex_runs}\n{out}")
check("and the later passes say they only poll", "polling rating jobs only" in out, out)

fake = FakeOrg(journals=[0], jobs=[RUNNING] * 4 + [WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=8)
check("nothing pending from the start: one kick, then poll", fake.apex_runs == 1 and code == 0,
      f"apex_runs={fake.apex_runs} code={code}\n{out}")

fake = FakeOrg(journals=[5, 3, 3, 0], jobs=[RUNNING] * 4 + [WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=8)
check("while journals are still pending each pass re-runs orchestration, then it stops",
      fake.apex_runs == 2 and code == 0, f"apex_runs={fake.apex_runs} code={code}\n{out}")

fake = FakeOrg(journals=[3, 0], jobs=[RUNNING])
code, out, _ = run(fake, passes=3)
check("a chain still running after the last poll exits 1 without re-running orchestration",
      code == 1 and fake.apex_runs == 1, f"apex_runs={fake.apex_runs} code={code}\n{out}")

print("journals that arrive while polling are not reported processed")
# pending() is read twice on the draining pass (0 before, 0 after), then once more when the
# jobs settle -- by then 2 journals have arrived.
fake = FakeOrg(journals=[0, 0, 2], jobs=[RUNNING, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=8)
check("settled jobs with newly pending journals exit 1, not 0", code == 1, out)
check("without claiming every journal was processed", "all journals processed" not in out, out)
check("and without re-running orchestration", fake.apex_runs == 1,
      f"apex_runs={fake.apex_runs}\n{out}")

print("still-running and unknown statuses are not settled")
fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_RUNNING])
code, out, _ = run(fake, passes=1)
check("a running job exits 1 without waiting the window", code == 1 and 60 not in fake.sleeps,
      out + str(fake.sleeps))
check("and reports it", "1 rating job(s) still running" in out, out)

fake = FakeOrg(journals=[3, 0], jobs=[DONE + ["SomeNewStatus"]])
code, out, _ = run(fake, passes=1)
check("a status the script does not know counts as running", code == 1, out)
check("because the query excludes terminal states rather than listing running ones",
      any("Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')" in s
          for s in fake.batch_soql), "\n".join(fake.batch_soql))

print("a failed BatchJob query is not settled")
fake = FakeOrg(journals=[3, 0], jobs=[DONE], fail_batch=True)
code, out, error = run(fake, passes=1)
check("an empty COUNT result raises instead of reading as 0 jobs",
      error is not None and code is None, f"code={code} out={out}")
check("and never prints settled", "settled" not in out, out)

print("before the third pass, journals still pending do not consult the jobs")
fake = FakeOrg(journals=[3, 2, 1], jobs=[WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("pending journals on the last pass exit 1", code == 1, out)
check("without querying BatchJob", fake.batch_soql == [], "\n".join(fake.batch_soql))

print("a summary job that is still running is not a stall")
# The shape of a healthy run whose summary job is slow: it starts 17s in, the journals move
# when it is nearly done, and the liable job follows. The third look, at 270s, sees no journal
# moved.
SUMMARY = "Create_Usage_Summary_v4"
LIABLE = "Create_Liable_Summary_v4"
fake = TimedOrg(journals=[(0, 2), (380, 0)],
                jobs=[("Create Empty Summaries", 0, 2, "Completed"),
                      (SUMMARY, 17, 390, "Completed"), (LIABLE, 405, 660, "Completed")])
code, out, _ = run(fake, passes=8)
check("a 6 minute summary job ends in exit 0", code == 0, f"code={code}\n{out}")
check("and the output never calls the journals stranded",
      "stranded" not in out and "unrecoverable" not in out, out)
check("it names the job it waits for", f"{SUMMARY} (InProgress, created 2026-12-25 02:00:17Z)" in out, out)
check("once, not at every look", out.count("running now:") == 1, out)
check("and starts no more orchestration while it waits", fake.apex_runs == 3,
      f"apex_runs={fake.apex_runs}\n{out}")

# The limit is on the journals. Here they clear at 380s and the liable job runs past 900s.
fake = TimedOrg(journals=[(0, 2), (380, 0)],
                jobs=[(SUMMARY, 17, 390, "Completed"), (LIABLE, 405, 5000, "Completed")])
code, out, _ = run(fake, passes=8)
check("once the journals clear, a long rating job is left to the passes",
      code == 1 and "rating still in flight after the last pass" in out
      and "gave up waiting" not in out, f"code={code}\n{out}")

print("the wait has a limit")
STUCK = [("Create Empty Summaries", 0, 2, "Completed"), (SUMMARY, 17, None, None)]
fake = TimedOrg(journals=[(0, 2)], jobs=STUCK)
code, out, _ = run(fake, passes=8)
check("a job still running at the limit exits 1, not 2", code == 1, f"code={code}\n{out}")
check("at 900s after the first orchestration call", fake.clock() == 900, str(fake.sleeps))
last = out[out.rfind("  gave up waiting"):]
check("it says how long it waited, how many journals are pending and which job is running",
      "15m00s" in last and "2 journal(s)" in last
      and f"{SUMMARY} (InProgress, created 2026-12-25 02:00:17Z)" in last, out)
check("and to reset nothing, without calling the journals stranded",
      "Do not reset" in last and "stranded" not in out and "unrecoverable" not in out, out)

fake = TimedOrg(journals=[(0, 2)], jobs=STUCK)
code, out, _ = run(fake, passes=8, max_wait=400)
check("--max-wait sets the limit", code == 1 and fake.clock() == 400,
      f"code={code} {fake.sleeps}")

# The limit passes during a quiet window in which a job started and finished.
fake = TimedOrg(journals=[(0, 2)], jobs=[(SUMMARY, 17, 860, "Completed"),
                                         ("Next Step", 930, 945, "Completed")])
code, out, _ = run(fake, passes=8)
check("at the limit with a job that came and went, it says none is running now",
      code == 1 and "still running:" not in out and "no job is running at this moment" in out,
      f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)], jobs=STUCK, job_list_error="NO_JOBS")
code, out, _ = run(fake, passes=8)
check("nor says none is running when the job list could not be read",
      code == 1 and "could not read the job list: NO_JOBS" in out
      and "no job is running" not in out, f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)], jobs=STUCK)
code, out, _ = run(fake, passes=8, max_wait=100)
check("a limit already passed at the third look exits 1 at once",
      code == 1 and fake.clock() == 270, f"code={code} {fake.sleeps}")
check("and prints the time that really passed", "gave up waiting after 4m30s" in out, out)

print("the look between two steps is not a stall either")
# Nothing is running at 270s; the summary job starts 20s later.
fake = TimedOrg(journals=[(0, 2), (500, 0)],
                jobs=[("Create Empty Summaries", 260, 265, "Completed"),
                      (SUMMARY, 290, 520, "Completed")])
code, out, _ = run(fake, passes=8)
check("a job that starts inside the quiet window is waited for", code == 0,
      f"code={code}\n{out}")

# The job ends at 350s; the journals clear at 380s, inside the quiet window that starts at 360s.
fake = TimedOrg(journals=[(0, 2), (380, 0)], jobs=[(SUMMARY, 17, 350, "Completed")])
code, out, _ = run(fake, passes=8)
check("journals are read after the quiet window, not before it", code == 0,
      f"code={code}\n{out}")

print("a chain that moved only some journals goes on")
# Pass 3 itself moves some (200 s is between its two reads): that is progress, not a stall.
fake = TimedOrg(journals=[(0, 5), (200, 3), (400, 0)], jobs=[(SUMMARY, 17, 240, "Completed")])
code, out, _ = run(fake, passes=8)
check("a third pass that moves some journals is not a stall",
      code == 0 and fake.apex_runs == 4 and "stalled" not in out,
      f"code={code} apex_runs={fake.apex_runs}\n{out}")

fake = TimedOrg(journals=[(0, 5), (350, 3), (450, 0)], jobs=[(SUMMARY, 17, 360, "Completed")])
code, out, _ = run(fake, passes=8)
check("orchestration runs again for the rest", code == 0 and fake.apex_runs == 4,
      f"code={code} apex_runs={fake.apex_runs}\n{out}")

fake = TimedOrg(journals=[(0, 2), (350, 3), (450, 0)], jobs=[(SUMMARY, 17, 360, "Completed")])
code, out, _ = run(fake, passes=8)
check("and when journals arrived during the wait, for the new ones",
      code == 0 and fake.apex_runs == 4, f"code={code} apex_runs={fake.apex_runs}\n{out}")

print("no job running and no journal moved is a stall")
PAUSED = [{"InterviewLabel": f"RLM Orchestrate Usage Management 12/24/2026, 6:0{m} PM",
           "CurrentElement": "WaitForSummaryCreationJobCompletion",
           "CreatedDate": f"2026-12-25T02:0{m}:51.000+0000"} for m in (7, 9)]
BEHIND = [{"Name": "Flow Resume", "Status": "Running", "LastProcessed": "20",
           "LastPublished": "23", "LastError": None}]
fake = TimedOrg(journals=[(0, 2)], jobs=[("Create Empty Summaries", 0, 2, "Completed")],
                interviews=PAUSED, subscribers=BEHIND)
code, out, _ = run(fake, passes=8)
check("a summary job that never starts exits 2", code == 2, f"code={code}\n{out}")
check("after one quiet window, not at the wait limit", fake.clock() == 270 + 60,
      str(fake.sleeps))
check("it lists each paused run, where it waits and since when",
      "2 orchestration run(s) paused" in out
      and "paused at WaitForSummaryCreationJobCompletion, started 2026-12-25 02:07:51Z" in out
      and "02:09:51Z" in out, out)
check("and where the subscriber that resumes them stands",
      "Flow Resume: Running, at event 20, newest event 23" in out
      and "has not reached the newest event" in out, out)
check("and no other run or subscriber", "NotPaused" not in out and "Other Sub" not in out, out)
check("and does not call those journals unrecoverable", "unrecoverable" not in out, out)
check("nor print a missing subscriber or an error when there is neither",
      "no subscriber" not in out and "last error" not in out, out)
check("but still names a closed period as a possible cause: a paused run can be an old one",
      "period may already have closed" in out, out)

fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED,
                subscribers=[dict(BEHIND[0], LastProcessed=None)])
code, out, _ = run(fake, passes=8)
check("a subscriber with no position is printed, not compared",
      code == 2 and "at event None, newest event 23" in out and "has not reached" not in out,
      f"code={code}\n{out}")
fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED,
                subscribers=[dict(BEHIND[0], LastProcessed="-2", LastPublished="23")])
code, out, _ = run(fake, passes=8)
check("nor is one whose position is not an event number",
      code == 2 and "at event -2" in out and "has not reached" not in out, f"code={code}\n{out}")
fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED,
                subscribers=[dict(BEHIND[0], LastPublished=None)])
code, out, _ = run(fake, passes=8)
check("nor is one whose newest event is not known",
      code == 2 and "newest event None" in out and "has not reached" not in out,
      f"code={code}\n{out}")
fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED,
                subscribers=[dict(BEHIND[0], LastProcessed="9", LastPublished="10")])
code, out, _ = run(fake, passes=8)
check("event numbers are compared as numbers, not as text", "has not reached" in out, out)

fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED,
                subscribers=[dict(BEHIND[0], LastProcessed="23", LastError="boom")])
code, out, _ = run(fake, passes=8)
check("a subscriber at the newest event is not called behind, and its error is printed",
      code == 2 and "has not reached" not in out and "boom" in out, f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED)
code, out, _ = run(fake, passes=8)
check("no subscriber row: says none is visible to this user",
      code == 2 and "no subscriber" in out and "visible to this user" in out,
      f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)])
code, out, _ = run(fake, passes=8)
check("nothing paused: says so for this user, and gives the closed-period cause",
      code == 2 and "no paused orchestration run is visible to this user" in out
      and "already closed" in out, f"code={code}\n{out}")
check("and the other known cause, usage recorded on a commitment asset",
      "anchor asset" in out, out)
check("and does not read the subscriber, which has no row when nothing is paused",
      not any("EventBusSubscriber" in s for s in fake.other_soql), str(fake.other_soql))

for status in ("Canceled", "CompletedWithFailures"):
    fake = TimedOrg(journals=[(0, 2)], jobs=[("Create Empty Summaries", 0, 2, "Completed"),
                                             (SUMMARY, 17, 200, status)])
    code, out, _ = run(fake, passes=8)
    check(f"a job that ended {status} is named, a Completed one is not",
          code == 2 and f"{SUMMARY} ({status}," in out and "Create Empty" not in out,
          f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)], interviews="INSUFFICIENT_ACCESS", subscribers="NO_ACCESS")
code, out, _ = run(fake, passes=8)
check("a failed read of the paused runs is reported as one, and still exits 2",
      code == 2 and "could not read the paused orchestration runs: INSUFFICIENT_ACCESS" in out
      and "no paused" not in out, f"code={code}\n{out}")
check("and the journals are not called unrecoverable on half the evidence",
      "unrecoverable" not in out, out)

fake = TimedOrg(journals=[(0, 2)], jobs=[(SUMMARY, 17, 200, "Failed")], job_list_error="NO_JOBS")
code, out, _ = run(fake, passes=8)
check("nor when the job list could not be read",
      code == 2 and "could not read the job list: NO_JOBS" in out and "unrecoverable" not in out,
      f"code={code}\n{out}")

fake = TimedOrg(journals=[(0, 2)], interviews=PAUSED, subscribers="NO_ACCESS")
code, out, _ = run(fake, passes=8)
check("so is a failed read of the subscriber",
      code == 2 and "could not read the subscriber" in out and "NO_ACCESS" in out
      and "no subscriber" not in out, f"code={code}\n{out}")

flow_xml = (REPO / "force-app/main/default/flows/RLM_OrchestrateUsageManagement.flow-meta.xml"
            ).read_text(encoding="utf-8")
check("the label the paused runs are found by is the one the flow gives its runs",
      f"<interviewLabel>{qb.ORCH_RUN_LABEL} " in flow_xml
      and any(f"LIKE '{qb.ORCH_RUN_LABEL}%'" in s for s in fake.other_soql), qb.ORCH_RUN_LABEL)

print("a job that failed is named")
fake = TimedOrg(journals=[(0, 2)], jobs=[(SUMMARY, 17, 200, "Failed")])
code, out, _ = run(fake, passes=8)
check("a failed summary job exits 2 and is named as a possible cause",
      code == 2 and f"{SUMMARY} (Failed, created 2026-12-25 02:00:17Z)" in out, f"code={code}\n{out}")
check("and the journals are not called unrecoverable", "unrecoverable" not in out, out)

print("the job reads do not lose sight of a job at midnight")
fake = TimedOrg(journals=[(0, 2)], jobs=STUCK)
run(fake, passes=8)
job_reads = fake.batch_soql + [s for s in fake.other_soql if "FROM BatchJob" in s]
check("every BatchJob read covers yesterday too",
      job_reads and all("CreatedDate = LAST_N_DAYS:1" in s for s in job_reads),
      "\n".join(job_reads))

# Midnight inside the quiet window: the oldest day leaves the count.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, DONE, DONE, DONE[:1]])
code, out, _ = run(fake, passes=1)
check("a job count that drops is not called jobs that started",
      code == 1 and "started during" not in out and "count dropped" in out, f"code={code}\n{out}")

print("the default limit is 15 minutes")
seen = []
real_orchestrate, real_argv = qb.cmd_orchestrate, sys.argv
try:
    qb.cmd_orchestrate = lambda args: seen.append(args.max_wait) or 0
    sys.argv = ["qb_usage.py", "orchestrate", "--target-org", "x"]
    qb.main()
    sys.argv += ["--max-wait", "1800"]
    qb.main()
finally:
    qb.cmd_orchestrate, sys.argv = real_orchestrate, real_argv
check("900 seconds unless --max-wait says otherwise", seen == [900, 1800], str(seen))

print("orchestrate checks the org before it sends anything")
fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("a run with nothing missing asked once, for the org it was given",
      [c[0] for c in fake.needs_checks] == ["x"] and code == 0, f"{fake.needs_checks} code={code}")
_, extra, options = fake.needs_checks[0]
check("for the default flow, with the environment its other reads use and the one way this script runs sf",
      extra == () and set(options) == {"env", "run"} and options["run"] is qb.run_sf
      and options["env"].get("SF_TEMP_SHOW_SECRETS") == "true", f"{extra} {sorted(options)}")

fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE],
               missing=["this org has no Apex class X, which this command calls."])
code, out, error = run(fake, passes=1)
check("a missing class exits 3", code == 3 and error is None, f"code={code} error={error}")
check("names what is missing and says nothing was started",
      "this org has no Apex class X" in out and "Nothing was started." in out, out)
check("and sends no Apex and reads no journal",
      fake.apex_runs == 0 and fake.sleeps == [] and fake.journals == [3, 0]
      and "pass " not in out,
      f"apex_runs={fake.apex_runs} sleeps={fake.sleeps} journals={fake.journals}\n{out}")

print("the check itself: scripts/usage_tools_check.py")
import usage_tools_check as needs  # noqa: E402

# The queries a skill's `references/org-needs.md` lists for the `usage-tools` need, built by the
# generator from the registry, so the check and the file cannot drift apart unnoticed.
gen_spec = importlib.util.spec_from_file_location(
    "generate_skill_manifest", REPO / "scripts/ai/generate_skill_manifest.py")
gen = importlib.util.module_from_spec(gen_spec)
sys.modules[gen_spec.name] = gen
gen_spec.loader.exec_module(gen)
registry = json.loads((REPO / "config/org_needs.json").read_text(encoding="utf-8"))
PRINTED = [query for query, _ in gen.need_queries(registry["needs"]["usage-tools"])]


class FakeSf:
    """Answers `sf data query --json` from a map of object name to rows, a failure or an error.

    A list is the rows of a successful read. A string is the message of a failed read
    (exit 1, the JSON `sf` prints for a failure). An exception is raised, as when `sf`
    cannot be run.
    """

    def __init__(self, classes, flows):
        self.answers = {"ApexClass": classes, "FlowDefinitionView": flows}
        self.commands = []
        self.envs = []

    def __call__(self, command, capture_output=False, text=False, env=None):
        self.commands.append(command)
        self.envs.append(env)
        soql = command[command.index("-q") + 1]
        answer = next(a for name, a in self.answers.items() if f"FROM {name} " in soql)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, str):
            return types.SimpleNamespace(
                returncode=1, stderr="",
                stdout=json.dumps({"status": 1, "name": "Error", "message": answer}))
        return types.SimpleNamespace(
            returncode=0, stderr="",
            stdout=json.dumps({"status": 0, "result": {"records": answer,
                                                       "totalSize": len(answer)}}))


def problems(classes, flows, flow=None, env=None):
    sf = FakeSf(classes, flows)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        found = (needs.usage_tools_problems("an-org", env=env, run=sf) if flow is None
                 else needs.usage_tools_problems("an-org", flow, env=env, run=sf))
    return found, err.getvalue(), sf


HAS_CLASS = [{"Name": "RLM_UsageOrchestrationController"}]
ACTIVE = [{"ApiName": "RLM_OrchestrateUsageManagement", "IsActive": True}]
INACTIVE = [{"ApiName": "RLM_OrchestrateUsageManagement", "IsActive": False}]

found, err, sf = problems(HAS_CLASS, ACTIVE, env={"A": "b"})
check("class present and flow active: nothing missing, nothing on stderr",
      found == [] and err == "", f"{found} {err!r}")
check("two reads, each a plain `sf data query` against the org given, as JSON",
      [c[:4] for c in sf.commands] == [["sf", "data", "query", "-q"]] * 2
      and all(c[5:] == ["--target-org", "an-org", "--json"] for c in sf.commands),
      str(sf.commands))
check("the queries are the ones the org needs file lists",
      len(PRINTED) == 2 and [c[4] for c in sf.commands] == PRINTED,
      f"{[c[4] for c in sf.commands]}\n{PRINTED}")
check("the caller's environment reaches both reads", sf.envs == [{"A": "b"}] * 2, str(sf.envs))

found, err, _ = problems([], ACTIVE)
check("no class: one sentence that names it and where it comes from",
      len(found) == 1 and "no Apex class RLM_UsageOrchestrationController" in found[0]
      and "unpackaged/post_utils" in found[0], str(found))

found, err, _ = problems(HAS_CLASS, [])
check("no flow: one sentence that names it and where it comes from",
      len(found) == 1 and "no flow RLM_OrchestrateUsageManagement" in found[0]
      and "force-app" in found[0], str(found))

found, err, _ = problems(HAS_CLASS, INACTIVE)
check("a flow with no active version is a warning on stderr, not a stop",
      found == [] and "warning" in err and "no active version" in err, f"{found} {err!r}")

found, err, _ = problems([], [])
check("both missing: two sentences, the class first",
      len(found) == 2 and "Apex class" in found[0] and "no flow" in found[1], str(found))

found, err, sf = problems(HAS_CLASS, [], flow="My_Flow")
check("another flow name is the one looked for",
      "WHERE ApiName = 'My_Flow'" in sf.commands[1][4], sf.commands[1][4])
check("and its sentence does not claim this repository ships it",
      len(found) == 1 and "no flow My_Flow" in found[0] and "force-app" not in found[0]
      and "Revenue Cloud Base Foundations" not in found[0], str(found))

found, err, sf = problems(HAS_CLASS, [{"ApiName": "My_Flow", "IsActive": True}], flow="My_Flow")
check("another flow that is active: nothing missing", found == [], str(found))

found, err, sf = problems(HAS_CLASS, ACTIVE, flow="it's")
check("a flow name is quoted as a SOQL literal",
      "WHERE ApiName = 'it\\'s'" in sf.commands[1][4], sf.commands[1][4])

found, err, _ = problems([], ACTIVE)
check("a sentence does not claim more than the read shows",
      "was found in this org" in found[0] and "this user cannot see it" in found[0], str(found))
found, err, _ = problems(HAS_CLASS, [])
check("for the flow too",
      "was found in this org" in found[0] and "this user cannot see it" in found[0], str(found))

found, err, sf = problems(HAS_CLASS, [], flow="ns__My_Flow")
check("a namespaced flow name the read does not find is a warning, not a stop",
      found == [] and "warning" in err and "ns__My_Flow" in err and "not been verified" in err,
      f"{found} {err!r}")
found, err, sf = problems(HAS_CLASS, [{"ApiName": "ns__My_Flow", "IsActive": True}],
                          flow="ns__My_Flow")
check("a namespaced flow name the read finds says nothing", found == [] and err == "",
      f"{found} {err!r}")
found, err, sf = problems([], [], flow="ns__My_Flow")
check("and a missing class still stops beside it",
      len(found) == 1 and "no Apex class" in found[0] and "warning" in err, f"{found} {err!r}")

print("a read that fails is reported and not counted")
found, err, _ = problems("sObject type 'ApexClass' is not supported", ACTIVE)
check("a failed class read leaves nothing in the list", found == [], str(found))
check("and says on stderr that it could not check, with the cause",
      "could not check" in err and "is not supported" in err, err)

found, err, _ = problems(HAS_CLASS, "INVALID_TYPE: FlowDefinitionView")
check("a failed flow read leaves nothing in the list either",
      found == [] and "could not check" in err and "INVALID_TYPE" in err, f"{found} {err}")

found, err, _ = problems("no auth", [])
check("a failed class read does not hide a missing flow",
      len(found) == 1 and "no flow" in found[0] and "could not check" in err, f"{found} {err}")

found, err, _ = problems(FileNotFoundError("sf"), FileNotFoundError("sf"))
check("`sf` that cannot be run is two could-not-check lines, not a crash",
      found == [] and err.count("could not check") == 2, f"{found} {err}")


class NotJson:
    """A read that exits 0 but prints no result, as a wrapper or a warning-only run can."""

    def __call__(self, command, capture_output=False, text=False, env=None):
        return types.SimpleNamespace(returncode=0, stderr="", stdout="Warning: something\n")


err = io.StringIO()
with contextlib.redirect_stderr(err):
    found = needs.usage_tools_problems("an-org", run=NotJson())
check("output with no result is could not check, never read as no rows",
      found == [] and err.getvalue().count("could not check") == 2, f"{found} {err.getvalue()}")

print("the names are the ones the registry gives the usage-tools need")
look_for = registry["needs"]["usage-tools"]["look_for"]
check("the class and where it comes from",
      {"apex_class": needs.USAGE_CLASS, "from": needs.USAGE_CLASS_SOURCE} in look_for,
      str(look_for))
check("the default flow and where it comes from",
      {"flow": needs.DEFAULT_FLOW, "from": needs.DEFAULT_FLOW_SOURCE} in look_for, str(look_for))
check("and orchestrate's Apex names the same two",
      needs.USAGE_CLASS in qb.START_ORCH and f"'{needs.DEFAULT_FLOW}'" in qb.START_ORCH,
      qb.START_ORCH)

print("orchestrate with the real check, end to end")


def run_with_real_check(classes, flows):
    """cmd_orchestrate with the real check; only `sf data query` (subprocess.run) is faked."""
    fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE])
    sf = FakeSf(classes, flows)
    err = io.StringIO()
    real_run, subprocess.run = subprocess.run, sf
    try:
        with contextlib.redirect_stderr(err):
            code, out, _ = run(fake, passes=1, org_check=needs.usage_tools_problems)
    finally:
        subprocess.run = real_run
    return code, out, err.getvalue(), fake, sf


code, out, err, fake, sf = run_with_real_check("no auth", "no auth")
check("two failed reads: it says so twice and carries on to send its Apex",
      code == 0 and fake.apex_runs == 1 and err.count("could not check") == 2,
      f"code={code} apex_runs={fake.apex_runs}\n{err}")
check("the reads went out with the environment orchestrate's other reads use",
      len(sf.envs) == 2 and all(e and e.get("SF_TEMP_SHOW_SECRETS") == "true" for e in sf.envs),
      str([sorted(e or {})[:3] for e in sf.envs]))

code, out, err, fake, sf = run_with_real_check(HAS_CLASS, INACTIVE)
check("an inactive flow: a warning, and it carries on to send its Apex",
      code == 0 and fake.apex_runs == 1 and "warning" in err and "Nothing was started" not in out,
      f"code={code} apex_runs={fake.apex_runs}\n{err}\n{out}")

code, out, err, fake, sf = run_with_real_check([], ACTIVE)
check("a class the read does not find: exit 3, its sentence, no Apex",
      code == 3 and fake.apex_runs == 0 and "no Apex class RLM_UsageOrchestrationController" in out
      and "Nothing was started." in out, f"code={code} apex_runs={fake.apex_runs}\n{out}")

print("the read behind the stall report: a refused query is a failure, not an empty answer")


def read_rows(payload, returncode, read=real_sf_rows):
    """A real read, with only the sf CLI (subprocess.run) faked. A str payload is no JSON."""
    real_run = subprocess.run
    stdout = payload if isinstance(payload, str) else json.dumps(payload)
    subprocess.run = lambda *a, **k: types.SimpleNamespace(
        stdout=stdout, stderr="", returncode=returncode)
    try:
        return read("an-org", "SELECT Id FROM FlowInterview")
    finally:
        subprocess.run = real_run


rows, why = read_rows({"status": 1, "message": "sObject type 'FlowInterview' is not supported."}, 1)
check("a refused query returns its message", rows == [] and "is not supported" in (why or ""),
      f"rows={rows} why={why}")
rows, why = read_rows("Error: no such org", 1)
check("so does output that is not JSON", rows == [] and "no such org" in (why or ""),
      f"rows={rows} why={why}")
rows, why = read_rows({"status": 0, "result": {"records": [], "totalSize": 0}}, 0)
check("an empty answer returns no message", rows == [] and why is None, f"rows={rows} why={why}")

qb.sf_rows = real_sf_rows
for payload, told in (({"status": 1, "message": "INVALID_SESSION_ID"}, True),
                      ({"status": 0, "result": {"records": []}}, False)):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rows = read_rows(payload, int(told), read=real_sf_query)
    check(f"sf_query {'prints why a query failed' if told else 'is silent on an empty answer'}",
          rows == [] and ("INVALID_SESSION_ID" in out.getvalue()) is told
          and ("query failed" in out.getvalue()) is told, out.getvalue())

print("a journal count that fails stops the command, and is never read as none pending")
fake = FakeOrg(journals=[3, 0], jobs=[WITH_LIABLE_DONE])
fake.query = lambda org, soql: []
code, out, error = run(fake, passes=1)
check("it raises ApexRunError before any Apex is sent",
      code is None and "pending-journal query" in str(error) and fake.apex_runs == 0,
      f"code={code} error={error}\n{out}")

print("--dry-run sends nothing")
fake = FakeOrg(journals=[3, 0], jobs=[DONE])
code, out, _ = run(fake, passes=8, dry_run=True)
check("a dry run runs no Apex, never sleeps, reads no job and exits 0",
      (code, fake.apex_runs, fake.sleeps, fake.batch_soql) == (0, 0, [], []), f"code={code}\n{out}")
check("it prints that nothing is sent, the pending count, and the limits of a real run",
      out.splitlines() == [
          'dry run on x: nothing is sent. A real run would attempt this; steps marked "if ..." depend on what the org holds.',
          "  3 journal(s) pending",
          "  a real run would start orchestration: up to 8 passes, 90s apart (--passes, --interval); if no journal "
          "moves, up to 15m00s from the start for a running job (--max-wait); then 60s without a job before the "
          "rating jobs count as settled (--quiet-window)"], out)
for passes in (0, -1):
    fake = FakeOrg(journals=[3, 3], jobs=[DONE])
    code, out, _ = run(fake, passes=passes, dry_run=True)
    check(f"with --passes {passes} the plan says that a real run starts nothing and exits 1",
          (code, fake.apex_runs, out.splitlines()[1:]) == (0, 0, [
              "  3 journal(s) pending",
              f"  with --passes {passes} no pass would run: a real run starts no orchestration and exits 1"]), out)
    fake = FakeOrg(journals=[3, 3], jobs=[DONE])
    code, out, _ = run(fake, passes=passes)
    check("and so does the real run", (code, fake.apex_runs) == (1, 0), f"code={code}\n{out}")
_, out, _ = run(FakeOrg(journals=[3, 0], jobs=[DONE]), max_wait=-1, dry_run=True)
check("a negative --max-wait is printed in seconds", ", up to -1s from the start" in out, out)
fake = FakeOrg(journals=[3, 0], jobs=[DONE], missing=["the class is missing"])
code, out, _ = run(fake, dry_run=True)
check("with the tools missing a dry run ends as a real run does: exit 3, the same lines",
      (code, out) == (3, run(FakeOrg(journals=[3, 0], jobs=[DONE], missing=["the class is missing"]))[1])
      and "Nothing was started." in out and fake.apex_runs == 0, f"code={code}\n{out}")

print("--org is now --target-org")


def org_option(func, command, *words):
    """(exit code, stderr, the orgs the command was handed). The command is stubbed, so no org is read."""
    seen = []
    real_argv, real_command = sys.argv, getattr(qb, func)
    sys.argv = ["qb_usage.py", command, *words]
    setattr(qb, func, lambda args: seen.append(args.target_org) or 0)
    err, code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            qb.main()
    except SystemExit as exc:
        code = exc.code
    finally:
        sys.argv = real_argv
        setattr(qb, func, real_command)
    return code, err.getvalue(), seen


def org_refused(command, why, *words):
    """Whether main() ended exit 2 with the one line that `why` begins, and never started the command."""
    code, err, seen = org_option(f"cmd_{command}", command, *words)
    return (code, seen, err.count("\n")) == (2, [], 1) and err.startswith(
        f"qb_usage.py {command}: error: --target-org {why}")


for command in ("audit", "report", "orchestrate"):
    got = org_option(f"cmd_{command}", command, "--target-org", "x")
    check(f"{command} takes --target-org", got == (0, "", ["x"]), repr(got))
    for words in (["--org", "x"], ["--org=x"], ["--target-org", "x", "--org", "y"]):
        got = org_option(f"cmd_{command}", command, *words)
        check(f"{command} {' '.join(words)} ends exit 2 with one line naming --target-org",
              got == (2, "ERROR: --org is now --target-org; give the org with --target-org\n", []), repr(got))

    alone = ("--target-org", "x")
    for words in ((*alone, "--target-org", "y"), ("--target-org=x", "--target-org=x")):
        check(f"{command}: a second org is refused: {' '.join(words)}",
              org_refused(command, "is given more than once", *words))
    for blank in ("", "  "):
        check(f"{command}: a blank org is refused: {blank!r}",
              org_refused(command, "is blank", "--target-org", blank))
    for char in "\n\t\0\u2028\u2029":
        words = ("--target-org", f"first{char}second")
        check(f"{command}: a control character in the org is refused: {char!r}",
              org_refused(command, "holds a control character", *words))
        check(f"{command}: and its value is not printed: {char!r}",
              not any(w in org_option(f"cmd_{command}", command, *words)[1] for w in ("first", "second")))
    code, _, seen = org_option(f"cmd_{command}", command, "--target", "x")
    check(f"{command}: a short form of --target-org is refused", (code, seen) == (2, []), repr((code, seen)))

for command, short in (("report", ("--account", "A")), ("orchestrate", ("--pass", "1")), ("orchestrate", ("--dry",))):
    code, _, seen = org_option(f"cmd_{command}", command, "--target-org", "x", *short)
    check(f"{command}: a short form of another option is refused: {short[0]}", (code, seen) == (2, []),
          repr((code, seen)))

got = org_option("cmd_orchestrate", "orchestrate", "--target-org", "x", "--interval", "-1")
check("orchestrate --interval -1 ends exit 2 with one line before any org call",
      got == (2, "qb_usage.py orchestrate: error: --interval must be 0 or more, got -1\n", []), repr(got))
got = org_option("cmd_orchestrate", "orchestrate", "--target-org", "x", "--interval", "0", "--dry-run")
check("orchestrate --interval 0 --dry-run is fine", got == (0, "", ["x"]), repr(got))


class FirstQuery(Exception):
    """Ends a real handler at the first thing it asks the org."""


def first_org_sent(command):
    """(the orgs sent, what stopped the run). The handler is the real one; only its queries are fakes."""
    sent = []

    def fake(org, *args, **kwargs):
        sent.append(org)
        raise FirstQuery

    real = (sys.argv, qb.sf_query, qb.sf_rows, qb.usage_tools_problems)
    sys.argv = ["qb_usage.py", command, "--target-org", "given-org"]
    qb.sf_query = qb.sf_rows = qb.usage_tools_problems = fake
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            qb.main()
    except Exception as exc:
        return sent, type(exc).__name__
    finally:
        sys.argv, qb.sf_query, qb.sf_rows, qb.usage_tools_problems = real
    return sent, None


for command in ("audit", "report", "orchestrate"):
    got = first_org_sent(command)
    check(f"{command}'s real handler sends the --target-org value with its first query",
          got == (["given-org"], "FirstQuery"), repr(got))

print("sf cannot be started")
SCRIPT = REPO / "skills/usage-consumption/scripts/qb_usage.py"
for dry in ((), ("--dry-run",)):
    # The check for the Apex class and the flow runs first and counts a read it could not make as neither found
    # nor missing, so a missing sf has to end the command there.
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run([sys.executable, str(SCRIPT), "orchestrate", "--target-org", "x", *dry], cwd=empty,
                              capture_output=True, text=True,
                              env={**os.environ, "PATH": empty, "PYTHONDONTWRITEBYTECODE": "1"})
    check(f"orchestrate {' '.join(dry)}: a missing sf is one line and exit 2",
          done.returncode == 2 and done.stderr.count("\n") == 1 and "sf CLI" in done.stderr
          and "Traceback" not in done.stderr, f"{done.returncode} {done.stderr[-600:]}")

sys.exit(harness.finish())
