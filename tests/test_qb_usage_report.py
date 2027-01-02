#!/usr/bin/env python3
"""`qb_usage.py report` labels each bucket's shape and scopes it with --as-of (todo 301).

    python tests/test_qb_usage_report.py   (no org, stdlib only)

On a 264 asset that shares no grant, each usage entitlement has a term-length top bucket and one
child under it: a MONTHLY bucket holding the period's consumption and balance, or an OPEN bucket
(null end) carrying zeros (todo 051). A backdated asset gets a monthly bucket for its first period
only. The rows below are the shapes measured on a 264 qb asset started 2026-10-01; sf_query is
stubbed.
"""
import contextlib
import datetime
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("qb usage report")
check = harness.check


spec = importlib.util.spec_from_file_location("qb_usage", REPO / "skills/usage-consumption/scripts/qb_usage.py")
qb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qb)
real_sf_query = qb.sf_query  # the checks below put fakes in its place
SCRIPT = REPO / "skills/usage-consumption/scripts/qb_usage.py"


def bucket(bid, parent, code, start, end, balance, consumed):
    return {
        "Id": bid, "ParentId": parent,
        "UsageResource": {"Code": code},
        "EffectiveStartDateTime": f"{start}T00:00:00.000+0000",
        "EffectiveEndDateTime": f"{end}T23:59:59.000+0000" if end else None,
        "BucketBalance": balance, "ConsumedEntitlement": consumed,
        "TransactionUsageEntitlement": {
            "Product": {"StockKeepingUnit": "QB-DB-TOKEN"},
            "Account": {"Name": "Kingsbridge Digital"},
            "EntitlementQuantity": 10000 if code == "QB-TOKEN" else 0,
        },
    }


BINDING = "1GvBINDING"  # a UsageEntitlementAccount, not a bucket
BUCKETS = [
    bucket("TERM1", BINDING, "QB-TOKEN", "2026-10-01", "2027-09-30", 0, None),
    bucket("MON1", "TERM1", "QB-TOKEN", "2026-10-01", "2026-10-31", 10000, 0),
    bucket("TERM2", BINDING, "UR-CPUTIME-TKN", "2026-10-01", "2027-09-30", 0, None),
    bucket("OPEN2", "TERM2", "UR-CPUTIME-TKN", "2026-10-01", None, 0, 0),
]
IDS = {b["Id"] for b in BUCKETS}

print("bucket_shape")
shapes = {b["Id"]: qb.bucket_shape(b, IDS) for b in BUCKETS}
check("the top bucket is TERM", shapes["TERM1"] == "TERM" and shapes["TERM2"] == "TERM", str(shapes))
check("the child with an end is MONTHLY", shapes["MON1"] == "MONTHLY", str(shapes))
check("the child with no end is OPEN", shapes["OPEN2"] == "OPEN", str(shapes))

print("overlaps_day")
mon = BUCKETS[1]
check("a day inside the monthly bucket overlaps", qb.overlaps_day(mon, datetime.date(2026, 10, 15)))
check("its last day overlaps", qb.overlaps_day(mon, datetime.date(2026, 10, 31)))
check("the next day does not", not qb.overlaps_day(mon, datetime.date(2026, 11, 1)))
check("the day before it starts does not", not qb.overlaps_day(mon, datetime.date(2026, 9, 30)))
check("an open bucket overlaps any later day", qb.overlaps_day(BUCKETS[3], datetime.date(2030, 1, 1)))


def run_report(as_of):
    def fake_query(org, soql):
        if "FROM UsageEntitlementBucket" in soql:
            return [dict(b) for b in BUCKETS]
        if "COUNT(Id)" in soql:
            return [{"c": 0}]
        return []
    qb.sf_query = fake_query
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        qb.cmd_report(types.SimpleNamespace(target_org="x", accounts=None, as_of=as_of))
    return out.getvalue()


def bucket_lines(text):
    return [l for l in text.splitlines() if "Kingsbridge Digital " in l and "QB-DB-TOKEN" in l]


print("cmd_report")
everything = run_report(None)
rows = bucket_lines(everything)
check("without --as-of every bucket prints", len(rows) == 4, everything)
check("each row carries its window and shape",
      any("MONTHLY" in l and "2026-10-01..2026-10-31" in l for l in rows)
      and any("OPEN" in l and "2026-10-01..open" in l for l in rows), everything)

october = bucket_lines(run_report(datetime.date(2026, 10, 15)))
check("--as-of inside the first period keeps the monthly bucket",
      len(october) == 4 and any("MONTHLY" in l for l in october), "\n".join(october))

november_text = run_report(datetime.date(2026, 11, 28))
november = bucket_lines(november_text)
check("--as-of past the first period drops the October monthly bucket",
      len(november) == 3 and not any("MONTHLY" in l for l in november), november_text)
check("and says no monthly bucket covers the day",
      "Kingsbridge Digital: no MONTHLY bucket covers this day" in november_text, november_text)

before = bucket_lines(run_report(datetime.date(2026, 9, 30)))
check("--as-of before the asset starts lists nothing", before == [], "\n".join(before))

print("rated summaries on a binding target")


def run_rated(targets, accounts=None):
    """(printed text, rated query, bound-asset query) with one summary on an account binding, which
    has no AssetId."""
    seen, asked = [], []

    def fake_query(org, soql):
        if "FROM UsageRatableSummary" in soql:
            seen.append(soql)
            return [{"Account": {"Name": "Kingsbridge Digital"}, "UsageResource": {"Code": "UR-DATASTORAGE"},
                     "StartDateTime": "2026-11-01T00:00:00.000+0000", "TierQuantity": 40,
                     "OverageQuantity": 40, "NetUnitRate": 15, "TotalAmount": 600,
                     "Status": "RatingComplete",
                     "GrantBindingTarget": {"Type": "Account"} if "GrantBindingTarget.Type" in soql else None}]
        if "FROM Asset WHERE BindingInstanceTargetId != null " in soql:
            asked.append(soql)
            return [{"BindingInstanceTargetId": t} for t in targets]
        return [{"c": 0}] if "COUNT(Id)" in soql else []
    qb.sf_query = fake_query
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        qb.cmd_report(types.SimpleNamespace(target_org="x", accounts=accounts, as_of=None))
    return out.getvalue(), seen[0], asked[0]


text, soql, bound = run_rated(["001A", "001A"])
check("the target's summaries are queried, each target once",
      "GrantBindingTargetId IN ('001A')" in soql, soql)
check("a row needs the product or the target, not both: a bound row has no asset to match",
      ") OR GrantBindingTargetId IN (" in soql, soql)
check("only QuantumBit assets' targets are looked up",
      "Product2.StockKeepingUnit IN (" in bound and "'QB-DB'" in bound and "Account.Name" not in bound, bound)
check("the row says what it is bound to", "Account                RatingComplete" in text, text)
_, soql, _ = run_rated([])
check("no bound asset leaves the asset filter alone",
      "GrantBindingTargetId IN" not in soql and "Asset.Product2.StockKeepingUnit IN" in soql, soql)
_, soql, bound = run_rated(["001A"], ["Kingsbridge Digital"])
check("--accounts still limits both kinds of row",
      soql.split(")) AND ")[-1] == "Account.Name = 'Kingsbridge Digital'", soql)
check("and the bound assets looked up", bound.endswith(" AND Account.Name = 'Kingsbridge Digital'"), bound)
_, soql, bound = run_rated(["001A"], ["O'Brien"])
check("an apostrophe in the account name is escaped in both queries",
      all(q.endswith("Account.Name = 'O\\'Brien'") for q in (soql, bound)), soql + bound)

print("org line and exit code")


def run_command(command, fail=(), rows=True):
    """(exit code, printed lines) with sf_rows faked: a query that reads from a name in `fail` is refused."""
    def fake_rows(org, soql):
        if any(f"FROM {name} " in soql for name in fail):
            return [], "INVALID_SESSION_ID"
        if "COUNT(Id)" in soql:
            return [{"c": 0}], None
        return [dict(b) for b in BUCKETS] if rows and "FROM UsageEntitlementBucket" in soql else [], None
    real_rows, qb.sf_rows, qb.sf_query = qb.sf_rows, fake_rows, real_sf_query
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = command(types.SimpleNamespace(target_org="my-alias", accounts=None, as_of=None))
    finally:
        qb.sf_rows = real_rows
    return code, out.getvalue().splitlines()


code, lines = run_command(qb.cmd_report)
check("report: every query answers with rows, exit 0", code == 0 and any("MONTHLY" in l for l in lines),
      f"{code} {lines}")
check("report names the org on its first line", lines[0] == "org=my-alias", str(lines[:3]))
code, lines = run_command(qb.cmd_report, rows=False)
check("report: every query answers with no rows, exit 0", code == 0 and not any("failed" in l for l in lines),
      f"{code} {lines}")
code, lines = run_command(qb.cmd_report, fail=("UsageRatableSummary",))
check("report: one failed query, exit 1", code == 1, f"{code} {lines}")
check("and the last line says how many failed", lines[-1] == "1 query failed, so this report is incomplete.",
      str(lines[-3:]))
check("and the rest of the report is still printed",
      any("MONTHLY" in l for l in lines) and any("rated summaries" in l for l in lines), str(lines))
code, lines = run_command(qb.cmd_report, fail=("UsageEntitlementBucket", "TransactionJournal"))
check("two failed queries are counted", code == 1 and lines[-1] == "2 queries failed, so this report is incomplete.",
      f"{code} {lines[-3:]}")
code, lines = run_command(qb.cmd_report)
check("an earlier run's failures are not counted again", code == 0, f"{code} {lines[-3:]}")
code, lines = run_command(qb.cmd_audit)
check("audit names the org on its first line", lines[0] == "org=my-alias", str(lines[:3]))
check("audit's exit is as before: 1 with no usage products", code == 1, str(code))

print("sf cannot be started")
def without_sf(*argv, sf_mode=None):
    """(exit code, stderr) of the real script on a PATH that holds no sf it can start."""
    with tempfile.TemporaryDirectory() as path:
        if sf_mode is not None:
            Path(path, "sf").write_text("", encoding="utf-8")
            Path(path, "sf").chmod(sf_mode)
        done = subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=path, capture_output=True, text=True,
                              env={**os.environ, "PATH": path, "PYTHONDONTWRITEBYTECODE": "1"})
    return done.returncode, done.stderr


def one_line_about_sf(result):
    """True when the run ended 2 with one line on stderr that names the sf CLI, and no traceback."""
    code, err = result
    return code == 2 and err.count("\n") == 1 and "sf CLI" in err and "Traceback" not in err


check("report: a missing sf is one line and exit 2", one_line_about_sf(without_sf("report", "--target-org", "x")),
      str(without_sf("report", "--target-org", "x")))
check("audit: a missing sf is one line and exit 2", one_line_about_sf(without_sf("audit", "--target-org", "x")),
      str(without_sf("audit", "--target-org", "x")))
check("an sf that may not be run is the same case",
      one_line_about_sf(without_sf("report", "--target-org", "x", sf_mode=0o644)),
      str(without_sf("report", "--target-org", "x", sf_mode=0o644)))


def raised_by_sf_rows(filename):
    """What sf_rows raises when starting the process fails for the file `filename`."""
    def fail(*args, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", filename)
    real_run, subprocess.run = subprocess.run, fail
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            qb.sf_rows("o", "SELECT 1")
    except BaseException as exc:  # noqa: B036 - SystemExit is the case under test
        return type(exc)
    finally:
        subprocess.run = real_run


check("only sf itself is reported that way: another missing file is raised as before",
      raised_by_sf_rows("/tmp/other") is FileNotFoundError, str(raised_by_sf_rows("/tmp/other")))

print("validator size")
for name in ("validateRatedUsage", "validateMulticurrencyRates"):
    size = len((REPO / f"scripts/apex/{name}.apex").read_text(encoding="utf-8"))
    # The org refused a 32,7xx-character copy ("Script too large") and ran a 31,2xx one (264,
    # 2026-12-24). The margin leaves room for the edited dates and one more account filter.
    check(f"{name}.apex leaves room under the anonymous Apex limit", size <= 31000, f"{size} characters")

sys.exit(harness.finish())
