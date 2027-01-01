#!/usr/bin/env python3
"""Offline unit tests for skills/renewal-asset-creation/scripts/build_renewal_buckets.py.

The month arithmetic (`minus_months`), the even end-date `spread`, and the
`build_plan` window planner are pure functions with no org dependency, but a
dry-run only proves they *run* -- it does not pin month-end/leap-year clamping
or the exact 30/60/90/91 bucket boundaries against regression. These cases do. The last
group runs `main` with a stand-in for the builder: refusals, the builder's command line,
the missing builder and the results file.

Run:  python tests/test_renewal_bucket_planner.py   (no org, no deps beyond stdlib)
"""
import contextlib
import csv
import datetime as dt
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_SKILL = os.path.join(_HERE, "..", "skills", "renewal-asset-creation")
_SRC = os.path.join(_SKILL, "scripts", "build_renewal_buckets.py")

spec = importlib.util.spec_from_file_location("renewal_bucket_planner", _SRC)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("renewal bucket planner")
check = harness.equal


# ── minus_months: month-end + leap-year clamping ───────────────────────────
# The bug this guards: a naive fallback returned day 28 for any overflow, so
# 31 May - 1mo became 28 Apr instead of 30 Apr.
check("May31 -1mo",  m.minus_months(dt.date(2026, 5, 31), 1), dt.date(2026, 4, 30))
check("Mar31 -1mo",  m.minus_months(dt.date(2027, 3, 31), 1), dt.date(2027, 2, 28))  # non-leap
check("Mar31 -1mo leap", m.minus_months(dt.date(2028, 3, 31), 1), dt.date(2028, 2, 29))  # leap
check("Mar30 -1mo",  m.minus_months(dt.date(2026, 3, 30), 1), dt.date(2026, 2, 28))
check("Jan31 -1mo",  m.minus_months(dt.date(2026, 1, 31), 1), dt.date(2025, 12, 31))  # year rollback
check("Jul31 -1mo",  m.minus_months(dt.date(2026, 7, 31), 1), dt.date(2026, 6, 30))
check("Dec31 -12mo", m.minus_months(dt.date(2026, 12, 31), 12), dt.date(2025, 12, 31))
check("Jun15 -3mo",  m.minus_months(dt.date(2026, 6, 15), 3), dt.date(2026, 3, 15))  # no clamp needed
check("Dec31 -10mo", m.minus_months(dt.date(2026, 12, 31), 10), dt.date(2026, 2, 28))

# ── spread: even end-dates across [first, last] inclusive ──────────────────
d0, d30 = dt.date(2026, 1, 1), dt.date(2026, 1, 31)
check("spread n=1", m.spread(d0, d30, 1), [d0])
check("spread n=2", m.spread(d0, d30, 2), [d0, d30])           # endpoints
s3 = m.spread(d0, d30, 3)
check("spread n=3 ends", (s3[0], s3[-1]), (d0, d30))
check("spread n=3 mid", s3[1], dt.date(2026, 1, 16))            # midpoint (round)
check("spread n=3 len", len(s3), 3)

# ── build_plan: bucket boundaries + shape ──────────────────────────────────
TODAY = dt.date(2026, 9, 10)
plan = m.build_plan(TODAY, per_bucket=1, far_days=365, term_months=12,
                    skus=["QB-DB"], accounts=["A"])
check("plan len 4x1", len(plan), 4)
labels = [r["bucket"] for r in plan]
check("bucket labels", labels, ["<=30", "30-60", "60-90", ">90"])
# per_bucket=1 -> spread returns [first], i.e. the low edge of each window.
ends = {r["bucket"]: dt.date.fromisoformat(r["end"]) for r in plan}
check("<=30 low edge",  ends["<=30"],  TODAY + dt.timedelta(days=1))
check("30-60 low edge", ends["30-60"], TODAY + dt.timedelta(days=31))
check("60-90 low edge", ends["60-90"], TODAY + dt.timedelta(days=61))
check(">90 low edge",   ends[">90"],   TODAY + dt.timedelta(days=91))
# start = end - term + 1 day
r0 = plan[0]
check("start = end-term+1d",
      dt.date.fromisoformat(r0["start"]),
      m.minus_months(dt.date.fromisoformat(r0["end"]), 12) + dt.timedelta(days=1))

# per_bucket=2 -> each window spans its full [lo, hi] edges.
plan2 = m.build_plan(TODAY, per_bucket=2, far_days=365, term_months=12,
                     skus=["QB-DB"], accounts=["A", "B"])
check("plan2 len 4x2", len(plan2), 8)
b1 = [dt.date.fromisoformat(r["end"]) for r in plan2 if r["bucket"] == "30-60"]
check("30-60 spans 31..60", (b1[0], b1[1]),
      (TODAY + dt.timedelta(days=31), TODAY + dt.timedelta(days=60)))
far = [dt.date.fromisoformat(r["end"]) for r in plan2 if r["bucket"] == ">90"]
check(">90 outer edge = far_days", far[-1], TODAY + dt.timedelta(days=365))
# round-robin account assignment across the flat plan
check("accounts round-robin", [r["account"] for r in plan2[:3]], ["A", "B", "A"])
# sku cycling within a bucket
plan3 = m.build_plan(TODAY, per_bucket=2, far_days=365, term_months=12,
                     skus=["QB-DB", "QB-DAT-THPT"], accounts=["A"])
first_bucket = [r["sku"] for r in plan3 if r["bucket"] == "<=30"]
check("sku cycles in bucket", first_bucket, ["QB-DB", "QB-DAT-THPT"])

# ── future_start_rows: reject a plan whose start back-solves past today ─────
# far_days (365) > ~360-day 12mo term -> the >90 outer edge (end=today+365) yields
# start = today+1, a future-dated asset that is not active yet. per_bucket=1 never
# hits the outer edge, so it is safe; per_bucket>=2 does.
safe = m.build_plan(TODAY, per_bucket=1, far_days=365, term_months=12,
                    skus=["QB-DB"], accounts=["A"])
check("per_bucket=1 no future starts", m.future_start_rows(safe, TODAY), [])
risky = m.build_plan(TODAY, per_bucket=2, far_days=365, term_months=12,
                     skus=["QB-DB"], accounts=["A", "B"])
fsr = m.future_start_rows(risky, TODAY)
check("per_bucket=2 far=365 term=12 -> 1 future start", len(fsr), 1)
check("future start is the >90 outer edge", fsr[0]["bucket"], ">90")
check("future start date = today+1",
      dt.date.fromisoformat(fsr[0]["start"]), TODAY + dt.timedelta(days=1))
# far_days <= term keeps every start on/before today (the documented far=180 fix).
fixed = m.build_plan(TODAY, per_bucket=2, far_days=180, term_months=12,
                     skus=["QB-DB"], accounts=["A", "B"])
check("far=180 term=12 no future starts", m.future_start_rows(fixed, TODAY), [])

# The augment script is anonymous Apex, so only its text can be checked offline. The platform leaves
# AssetStatePeriod.Amount at 0; taking the amounts from there gave every added event an amount of 0.
with open(os.path.join(_SKILL, "assets", "augment_asset_lifecycle.apex"), encoding="utf-8") as fh:
    apex = " ".join(fh.read().split())
check("augment takes its amounts from the Initial Sale action",
      "perUnitAmount = sale.Amount / sale.QuantityChange;" in apex, True)
check("augment skips evergreen assets", "SellingModelType == 'Evergreen'" in apex, True)
check("augment prorates the action amount", "Amount = delta * perUnitAmount * left" in apex, True)
check("augment prorates the source amount", "ProductAmount = delta * perUnitAmount * (1 - FRACS[i])" in apex, True)


# ── main: refusals, the builder's command line, the results file ───────────
GOOD = ["--target-org", "o1", "--accounts", "A", "--selling-model", "Term Annual"]


SF_CALLS = []  # each start of the sf CLI: its command line, and where its two outputs go
SF_KWARGS = []  # and how each was started


class FixedDate(dt.date):
    """main() reads the clock. Over a 29 February a 365-day far edge is within a 12-month term, and then no start is late."""

    @classmethod
    def today(cls):
        return cls(TODAY.year, TODAY.month, TODAY.day)


def drive(*argv, child=0, builder=None, sf=0):
    """Run main() with stand-ins for the builder (child: its exit code, or one for each build; an exception is raised)
    and the sf CLI (None: not on PATH): (exit code, stderr, the builder's command lines)."""
    calls, out, err = [], io.StringIO(), io.StringIO()

    def fake(cmd, **kw):
        if cmd[0] == "sf":
            SF_CALLS.append((cmd, kw.get("stdout"), kw.get("stderr")))
            SF_KWARGS.append(kw)
            if isinstance(sf, Exception):
                raise sf
            return SimpleNamespace(returncode=sf)
        calls.append(cmd)
        result = child[len(calls) - 1] if isinstance(child, list) else child
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(stdout="", stderr="", returncode=result)

    with mock.patch.object(sys, "argv", ["build_renewal_buckets.py", *argv]), \
            mock.patch.object(m.shutil, "which", lambda _: None if sf is None else "/bin/sf"), \
            mock.patch.object(m, "dt", SimpleNamespace(date=FixedDate, timedelta=dt.timedelta)), \
            mock.patch.object(m.subprocess, "run", fake), mock.patch.object(m, "BUILDER", builder or m.BUILDER), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = m.main()
        except SystemExit as exc:
            code = exc.code
        except Exception as exc:  # a traceback, which ends the script with 1
            code = f"{type(exc).__name__}"
    return code, err.getvalue(), calls


REFUSED = {
    "--org": ["--org", "o1", *GOOD[2:]],
    "no org": GOOD[2:],
    "a second org": [*GOOD, "--target-org", "o2"],
    "a second org, with =": [*GOOD, "--target-org=o1"],
    "a blank org": ["--target-org", " ", *GOOD[2:]],
    "--today that is no date": [*GOOD, "--today", "soon"],
    "--today in a real build": [*GOOD, "--today", "2020-01-01"],
    "no account": ["--target-org", "o1", "--accounts", ",", *GOOD[4:]],
    "no SKU": [*GOOD, "--skus", ","],
    "no selling model": GOOD[:4],
    "a one-time model": [*GOOD[:4], "--selling-model", "OneTime"],
    "an evergreen model": [*GOOD[:4], "--selling-model", "Evergreen"],
    "--per-bucket 0": [*GOOD, "--per-bucket", "0"],
    "--term-months 0": [*GOOD, "--term-months", "0"],
    "a term beyond the calendar": [*GOOD, "--term-months", "99999"],
    "--far-bucket-days 90": [*GOOD, "--far-bucket-days", "90"],
    "a far edge beyond the calendar": [*GOOD, "--far-bucket-days", "9999999"],
    "a start after today": [*GOOD, "--per-bucket", "2"],
}
with tempfile.TemporaryDirectory() as _tmp, mock.patch.dict(os.environ, {"RLM_OUTPUT_ROOT": _tmp}):
    for label, argv in REFUSED.items():
        code, _, calls = drive(*argv)
        check(f"refused with exit 2 and no build: {label}", (code, len(calls)), (2, 0))
    check("a refusal writes no results file", os.listdir(_tmp), [])

    code, err, calls = drive("--target-org", "o1\nzz9", *GOOD[2:])
    check("a control character in the org: exit 2, one line that names the option and not the value, no build",
          (code, err.count("\n"), "--target-org" in err, "zz9" in err, len(calls)), (2, 1, True, False, 0))

    gone = Path(_tmp, "no-clone", "build_quote_to_asset.py")
    code, err, calls = drive(*GOOD, builder=gone)
    check("without the builder: exit 2, one line, no build, no file",
          (code, err.count("\n"), "needs a clone" in err, len(calls), os.listdir(_tmp)), (2, 1, True, 0, []))
    check("--dry-run needs no builder", drive(*GOOD, "--dry-run", builder=gone)[0::2], (0, []))
    check("the builder is the repository's", m.BUILDER.resolve(),
          Path(_HERE, "..", "skills", "usage-consumption", "scripts", "build_quote_to_asset.py").resolve(strict=True))

    # The skill installed alone, in a folder whose owner has a script of the builder's name.
    alone, ran = Path(_tmp, "alone"), Path(_tmp, "ran")
    shutil.copytree(Path(_SKILL, "scripts"), alone / "skills" / "renewal-asset-creation" / "scripts")
    (alone / "skills" / "usage-consumption" / "scripts").mkdir(parents=True)
    (alone / "skills" / "usage-consumption" / "scripts" / "build_quote_to_asset.py").write_text(f"open({str(ran)!r}, 'w')")
    p = subprocess.run([sys.executable, str(alone / "skills/renewal-asset-creation/scripts/build_renewal_buckets.py"), *GOOD],
                       capture_output=True, text=True, env={**os.environ, "PATH": _tmp})
    check("outside the repository a file of the builder's name is not run: exit 2, one line",
          (p.returncode, p.stderr.count("\n"), "needs a clone" in p.stderr, ran.exists()), (2, 1, True, False))

    # The same, with a cumulusci.yml two folders up and the folder above the skill not named skills.
    (alone / "cumulusci.yml").write_text("")
    shutil.copytree(Path(_SKILL, "scripts"), alone / "tools" / "renewal-asset-creation" / "scripts")
    p = subprocess.run([sys.executable, str(alone / "tools/renewal-asset-creation/scripts/build_renewal_buckets.py"), *GOOD],
                       capture_output=True, text=True, env={**os.environ, "PATH": _tmp})
    check("a skill folder that is not under skills/ is in no repository: exit 2",
          (p.returncode, "needs a clone" in p.stderr, ran.exists()), (2, True, False))

    for label, sf, why in (("no sf CLI", None, "not on PATH"), ("an org sf cannot show", 1, "`sf org display` fails for o1"),
                           ("an sf that does not start", OSError("no"), "`sf org display` fails for o1"),
                           ("an sf that hangs", subprocess.TimeoutExpired("sf", 1), "`sf org display` fails for o1")):
        code, err, calls = drive(*GOOD, sf=sf)
        check(f"{label}: exit 2, one line, no build, no results file",
              (code, err.count("\n"), why in err, len(calls), list(Path(_tmp).rglob("*.csv"))), (2, 1, True, 0, []))
    SF_CALLS.clear()
    check("--dry-run needs no sf CLI", (drive(*GOOD, "--dry-run", sf=None)[0::2], SF_CALLS), ((0, []), []))

    SF_KWARGS.clear()
    code, _, calls = drive(*GOOD)
    check("the org is looked up once, and what sf prints is discarded",
          SF_CALLS, [(["sf", "org", "display", "--target-org", "o1"], subprocess.DEVNULL, subprocess.DEVNULL)])
    check("the look-up is limited to 120 seconds", [kw.get("timeout") for kw in SF_KWARGS], [120])
    check("the look-up reads no input", [kw.get("stdin") for kw in SF_KWARGS], [subprocess.DEVNULL])
    check("four windows, four builds, exit 0", (code, len(calls)), (0, 4))
    cmd = calls[0] if calls else []
    check("the builder is started by this Python and gets --target-org",
          cmd[:4], [sys.executable, str(m.BUILDER), "--target-org", "o1"])
    check("the builder does not get the old --org", "--org" in cmd, False)
    check("the builder's fixed switches",
          [f for f in ("--allow-existing-asset", "--require-term-end", "--skip-usage-verify") if f not in cmd], [])
    check("--verify-usage drops --skip-usage-verify",
          "--skip-usage-verify" in (drive(*GOOD, "--verify-usage")[2] or [["--skip-usage-verify"]])[0], False)
    files = sorted(Path(_tmp).rglob("*.csv"))
    check("each run has its own results file, in logs/ under the output root",
          (len(files), {f.parent.resolve() for f in files}), (2, {Path(_tmp).resolve() / "logs"}))
    with open(files[0], newline="") if files else io.StringIO() as fh:
        check("the results file has a row for each build", [r["status"] for r in csv.DictReader(fh)], ["OK"] * 4)
    code, _, polled = drive(*GOOD, "--interval", "0")
    check("--interval 0 is not refused and reaches every build as 0",
          (code, [c[c.index("--interval") + 1] for c in polled]), (0, ["0"] * 4))
    check("a failed build exits 1", drive(*GOOD, child=1)[0], 1)

    for label, child, want in (
            ("some builds fail", [0, 2, 1, 0], ["OK", "FAIL", "FAIL", "OK"]),
            ("a build cannot be started", [0, OSError("no"), 0, 0], ["OK", "FAIL", "OK", "OK"])):
        with tempfile.TemporaryDirectory() as own, mock.patch.dict(os.environ, {"RLM_OUTPUT_ROOT": own}):
            code, _, calls = drive(*GOOD, child=child)
            with open(next(Path(own).rglob("*.csv")), newline="") as fh:
                rows = [(r["n"], r["status"]) for r in csv.DictReader(fh)]
            check(f"{label}: the rest still run, each row has its own status, exit 1",
                  (code, len(calls), rows), (1, 4, [(str(i), s) for i, s in enumerate(want, 1)]))

    Path(_tmp, "taken").write_text("")
    for label, root in (("a file is in its place", os.path.join(_tmp, "taken")), ("a ~ of no user", "~no-such-user-here/out")):
        with mock.patch.dict(os.environ, {"RLM_OUTPUT_ROOT": root}):
            code, err, calls = drive(*GOOD)
            check(f"no place for the results file, {label}: exit 2, one line, no build",
                  (code, err.count("\n"), len(calls)), (2, 1, 0))
    with mock.patch.object(m, "open", mock.Mock(side_effect=PermissionError("no")), create=True):
        code, err, calls = drive(*GOOD)
        check("the results file cannot be opened: exit 2, one line, no build",
              (code, err.count("\n"), len(calls)), (2, 1, 0))

sys.exit(harness.finish())
