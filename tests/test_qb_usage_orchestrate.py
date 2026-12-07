#!/usr/bin/env python3
"""`qb_usage.py orchestrate` reports settled only after a quiet window (todo 047).

    python tests/test_qb_usage_orchestrate.py   (no org, stdlib only)

Each orchestration pass runs a Data Processing Engine chain one step after another, a few
seconds apart, with Create_Liable_Summary_v4 last. On 2026-12-07 orchestrate exited 0 in the
gap between two steps: every job so far was Completed and the liable-summary job did not exist
yet. These checks script the SOQL rows (sf_query, sf_apex and time.sleep are stubbed) for that
gap and for the cases around it.
"""
import contextlib
import importlib.util
import io
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("qb usage orchestrate")
check = harness.check

spec = importlib.util.spec_from_file_location("qb_usage", REPO / "scripts/qb_usage.py")
qb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qb)

TERMINAL = ("Completed", "Failed", "Canceled", "CompletedWithFailures")


class FakeOrg:
    """Answers the three COUNT queries orchestrate makes, from scripted job lists.

    `journals` is consumed one value per TransactionJournal query (the last one repeats).
    `jobs` is a list of BatchJob snapshots, each a list of Status values; one snapshot is
    consumed per pair of BatchJob queries (non-terminal count, then total). The last
    snapshot repeats. `fail_batch` makes every BatchJob query fail as sf_query does: [].
    """

    def __init__(self, journals, jobs, fail_batch=False):
        self.journals = list(journals)
        self.jobs = list(jobs)
        self.fail_batch = fail_batch
        self.batch_soql = []
        self.sleeps = []
        self.apex_runs = 0
        self._snapshot = None

    def _next(self, seq):
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def query(self, org, soql):
        if "FROM TransactionJournal" in soql:
            return [{"c": self._next(self.journals)}]
        if "FROM BatchJob" in soql:
            self.batch_soql.append(soql)
            if self.fail_batch:
                return []
            if "NOT IN" in soql:
                self._snapshot = self._next(self.jobs)
                return [{"c": sum(1 for s in self._snapshot if s not in TERMINAL)}]
            return [{"c": len(self._snapshot)}]
        raise AssertionError(f"unexpected SOQL: {soql}")

    def apex(self, org, path):
        self.apex_runs += 1
        return ["ORCH: ok"]

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def run(fake, passes=4, quiet_window=60):
    qb.sf_query = fake.query
    qb.sf_apex = fake.apex
    qb.time = types.SimpleNamespace(sleep=fake.sleep)
    out = io.StringIO()
    error = None
    with contextlib.redirect_stdout(out):
        try:
            code = qb.cmd_orchestrate(types.SimpleNamespace(
                org="x", passes=passes, interval=90, quiet_window=quiet_window))
        except qb.ApexRunError as exc:
            code, error = None, exc
    return code, out.getvalue(), error


DONE = ["Completed"] * 5          # Empty Summaries .. Retrieve Net Unit Rates, all Completed
WITH_LIABLE_RUNNING = DONE + ["InProgress"]
WITH_LIABLE_DONE = DONE + ["Completed"]

print("the between-steps gap is not settled")
# Pass 1 looks in the gap: five jobs Completed, Create_Liable_Summary_v4 not created yet.
# During the quiet window it is created and is running at the second look.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, WITH_LIABLE_RUNNING, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("the gap on the last pass exits 1, not 0", code == 1, out)
check("and never prints settled", "settled" not in out, out)
check("it waited the quiet window before deciding", 60 in fake.sleeps, str(fake.sleeps))

# Same gap, but the liable job is created AND completes inside the window: nothing is
# running at either look, only the job count gives it away.
fake = FakeOrg(journals=[3, 0], jobs=[DONE, WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("a step created and finished inside the window still exits 1", code == 1, out)
check("and says a job started during the window", "started during the 60s quiet window" in out,
      out)

print("a quiet chain settles")
fake = FakeOrg(journals=[3, 0], jobs=[DONE, WITH_LIABLE_RUNNING, WITH_LIABLE_DONE])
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

print("journals still pending never consults the jobs")
fake = FakeOrg(journals=[3, 2, 1], jobs=[WITH_LIABLE_DONE])
code, out, _ = run(fake, passes=1)
check("pending journals on the last pass exit 1", code == 1, out)
check("without querying BatchJob", fake.batch_soql == [], "\n".join(fake.batch_soql))

sys.exit(harness.finish())
