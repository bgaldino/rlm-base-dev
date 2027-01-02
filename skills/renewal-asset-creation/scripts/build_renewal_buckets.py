#!/usr/bin/env python3
"""Fan renewal assets out across the four expiry windows, reusing build_quote_to_asset.py.

Purpose
-------
Renewal revenue-insights and renewal-quote testing wants assets whose
``LifecycleEndDate`` lands in each of the four expiry windows the platform's
renewal views bucket by:

    <=30   1-30  days out
    30-60  31-60 days out
    60-90  61-90 days out
    >90    91+   days out

Producing that spread by hand is tedious and error-prone (each asset needs a
back-dated term so an already-aged subscription expires inside its window). This
driver computes the windows from *today*, back-solves a start date per asset,
and drives the existing, org-verified Quote -> Order -> Activation flow once per
asset.

Reuse, not reimplementation
---------------------------
Every asset is built by shelling out to the repository's
``skills/usage-consumption/scripts/build_quote_to_asset.py``,
so a real run needs a clone or the full plugin; ``--dry-run`` works from the skill's folder alone. It uses
the same Place-Sales-Transaction -> createOrdersFromQuote -> activate path a
seller/admin uses, so ``LifecycleEndDate`` is platform-derived, never hand-set.
This script only *schedules* those runs (which window, which SKU, which start
date); it issues no Quote/Order/Asset DML of its own. For a plain renewal term
product (no usage entitlements) it passes ``--skip-usage-verify`` so a valid
non-usage asset is not failed for carrying zero usage buckets; for a usage-anchor
SKU (QB-DB etc.) drop that by passing ``--verify-usage``.

Accounts must pre-exist
-----------------------
``build_quote_to_asset.py`` resolves accounts by name and does not create them
(mirroring RLM_QuickQuote against an existing Account). Pass ``--accounts`` with
names that already exist in the org; assets are distributed round-robin across
them. Placing more than one asset of the SAME SKU on one account is fine -- each
per-asset run gets ``--allow-existing-asset`` so the post-activation poll waits
for a genuinely NEW asset id rather than matching a prior one.

Product mix
-----------
Pass one SKU (``--skus QB-DB``) for a single-product spread, or several
(``--skus "QB-DB,QB-DAT-THPT"``) to place one distinct product per asset in each
bucket, cycling with repeats when a bucket needs more assets than SKUs given.
Unlike the toolkit it was ported from, this driver does not auto-discover products -- you name
the SKUs, which keeps it schema-agnostic and avoids guessing which products this
flow can activate.

Usage
-----
    # dry-run first -- prints the plan, touches nothing
    python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <alias> \
        --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
        --term-months 12 --selling-model "Term Annual" --billing-frequency Annual --dry-run

    # then execute. NOTE --far-bucket-days 180 (not the 365 default): with 2+ per
    # bucket the >90 window's OUTER edge back-solves a start of end - term + 1 day, so a far
    # edge beyond the term (365 default vs a ~360-day 12-month term) would start the
    # asset in the future. Keep far-bucket-days <= the term, or raise --term-months.
    python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <alias> \
        --accounts "Infinitech,Kingsbridge Digital" --skus QB-DB \
        --per-bucket 2 --term-months 12 --far-bucket-days 180 \
        --selling-model "Term Annual" --billing-frequency Annual

Org access: writes.

Exit codes: 0 every asset build succeeded, or --dry-run printed the plan; 1 one or more builds failed;
2 no build was started: an option argparse refuses, a --today that is no date (or, without --dry-run, not the real
day), no account or SKU, no selling model or an Evergreen or OneTime one, --per-bucket, --term-months or
--far-bucket-days out of range, a start after today, no repository around the skill, no sf CLI, `sf org display` fails
for the target, or no place for the results file.

A --dry-run writes no results file and does not check the date against today. An empty --today is read as not given.
Each real run writes one new results file, logs/renewal_bucket_results_<random>.csv, under RLM_OUTPUT_ROOT if
that is set, else under the repository root when started inside the clone, else under the current folder.
Read back: the results file and the exit code are not the check. Run the queries under "Org read-back" in the
skill's SKILL.md, and count the account's assets before the run, because every run adds new ones.
"""
import argparse
import csv
import datetime as dt
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from _output_root import skill_output_root
finally:  # a process that imports this file keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

# The repository root, three folders up, and the builder in it, which is not part of this skill.
REPO = HERE.parent.parent.parent
BUILDER = REPO / "skills" / "usage-consumption" / "scripts" / "build_quote_to_asset.py"

# (label, first day offset, last day offset) from today.
WINDOWS = [("<=30", 1, 30), ("30-60", 31, 60), ("60-90", 61, 90), (">90", 91, None)]


class OneOrg(argparse.Action):
    # The parsed options then carry a mark, `_target_org_given`, also in vars(args). An org read into them again is refused.

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"
        if any(c < " " or "\x7f" <= c <= "\x9f" for c in value or ""):  # one line, and not the value
            parser.exit(2, f"{parser.prog}: error: {name} holds a control character; name an org\n")
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not (value or "").strip():  # None: a bare option with nargs="?", which the lint refuses
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def minus_months(d, months):
    """Return d shifted back `months` calendar months, clamping the day."""
    m = d.month - 1 - months
    year = d.year + m // 12
    month = m % 12 + 1
    # clamp to the last valid day of the target month (e.g. 31 Mar - 1 month ->
    # 28/29 Feb; 31 May - 1 month -> 30 Apr). Try the original day first, then the
    # largest valid day DESCENDING so we land on the month's true last day, not 28.
    for day in (d.day, 31, 30, 29, 28):
        try:
            return d.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    return d.replace(year=year, month=month, day=1)


def spread(first, last, n):
    """n end-dates evenly spaced across [first, last] (inclusive)."""
    span = (last - first).days
    if n <= 1:
        return [first]
    return [first + dt.timedelta(days=round(span * i / (n - 1))) for i in range(n)]


def build_plan(today, per_bucket, far_days, term_months, skus, accounts):
    """Produce the ordered list of per-asset runs. Pure -- no org calls."""
    plan = []
    global_idx = 0
    for label, lo, hi in WINDOWS:
        hi_off = hi if hi is not None else far_days
        first = today + dt.timedelta(days=lo)
        last = today + dt.timedelta(days=hi_off)
        for i, end in enumerate(spread(first, last, per_bucket)):
            start = minus_months(end, term_months) + dt.timedelta(days=1)
            plan.append({
                "bucket": label,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "sku": skus[i % len(skus)],
                "account": accounts[global_idx % len(accounts)],
            })
            global_idx += 1
    return plan


def future_start_rows(plan, today):
    """Rows whose back-solved start date is AFTER today (pure -- no org calls).

    A bucket asset must be CURRENTLY active and merely expiring in its window, but
    start = end - term + 1 day, so when the >90 window's outer edge (far_bucket_days) exceeds
    the term the start lands in the future -- an asset that is not active yet and so
    not renewal-ready. Callers reject a plan with any such row.
    """
    return [r for r in plan if dt.date.fromisoformat(r["start"]) > today]


def org_problem(target_org):
    """Why no build can start on the org, or None. What `sf org display` prints can hold a token, so nothing reads it."""
    if shutil.which("sf") is None:
        return "the sf CLI is not on PATH"
    try:
        shown = subprocess.run(["sf", "org", "display", "--target-org", target_org], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        shown = False
    return None if shown else f"`sf org display` fails for {target_org}; check the name and sign in"


def run_one(args, row):
    cmd = [
        sys.executable, str(BUILDER),
        "--target-org", args.target_org,
        "--accounts", row["account"],
        "--sku", row["sku"],
        "--start", row["start"],
        "--end", row["end"],
        "--quantity", str(args.quantity),
        "--billing-frequency", args.billing_frequency,
        "--period-boundary", args.period_boundary,
        "--timeout", str(args.timeout),
        "--interval", str(args.interval),
        "--allow-existing-asset",
        # Every bucket asset MUST carry a LifecycleEndDate to fall in a window, so the
        # child must treat a resolved OneTime/Evergreen model (or a missing end) as a
        # hard error, not an exempt skip. The parent's nonblank check cannot see how a
        # NAME resolves; this delegates the authoritative TermDefined/end-date contract
        # to the child, which has the resolved model in hand.
        "--require-term-end",
    ]
    if args.selling_model:
        cmd += ["--selling-model", args.selling_model]
    if not args.verify_usage:
        cmd += ["--skip-usage-verify"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        print(f"the builder could not be started: {exc}")
        return False
    sys.stdout.write(p.stdout)
    if p.returncode != 0:
        sys.stdout.write(p.stderr)
    return p.returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username")
    ap.add_argument("--accounts", required=True,
                    help="comma-separated names of PRE-EXISTING accounts to spread assets across")
    ap.add_argument("--skus", default="QB-DB",
                    help="comma-separated SKUs; one distinct product per asset per bucket, "
                         "cycling with repeats (default: QB-DB)")
    ap.add_argument("--per-bucket", type=int, default=1,
                    help="assets per expiry window; total = 4 x this (default: 1)")
    ap.add_argument("--term-months", type=int, default=12,
                    help="subscription term in months; start = end - term + 1 day "
                         "(inclusive term boundaries) (default: 12)")
    ap.add_argument("--selling-model", default="",
                    help="ProductSellingModel NAME (e.g. 'Term Annual') or TYPE; passed "
                         "through to build_quote_to_asset.py. MUST resolve to a TermDefined "
                         "model — expiry windows need a LifecycleEndDate, so Evergreen/OneTime "
                         "models (which produce no end date) are unsupported here. Note the "
                         "NAME must exist for the SKU: e.g. QB-DB offers only 'Term Annual'")
    ap.add_argument("--quantity", type=int, default=1)
    ap.add_argument("--billing-frequency", default="Monthly",
                    choices=["MilestonePlan", "Monthly", "Quarterly", "Semi-Annual", "Annual"])
    ap.add_argument("--period-boundary", default="Anniversary",
                    choices=["AlignToCalendar", "Anniversary", "DayOfPeriod", "LastDayOfPeriod"])
    ap.add_argument("--today", default="",
                    help="anchor date YYYY-MM-DD for the windows (default: real today)")
    ap.add_argument("--far-bucket-days", type=int, default=365,
                    help="outer edge of the >90 window, in days from today (default: 365). "
                         "With --per-bucket >= 2 keep this <= the term (a 12-month term is "
                         "~360 days): a far edge beyond the term back-solves a future start "
                         "date, and the planner rejects any plan whose computed start > today.")
    ap.add_argument("--verify-usage", action="store_true",
                    help="require usage buckets on each asset (for usage-anchor SKUs). "
                         "Default off: plain renewal term products carry none")
    ap.add_argument("--timeout", type=int, default=300, help="per-poll timeout seconds")
    ap.add_argument("--interval", type=int, default=10, help="poll interval seconds")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan and exit without building anything")
    args = ap.parse_args()

    try:
        today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    except ValueError as exc:
        print(f"FATAL: --today must be a date, YYYY-MM-DD: {exc}", file=sys.stderr)
        return 2
    # --today only reshapes the plan for inspection. Building against a date other than
    # the real current day anchors the windows to a stale date, so assets land OUTSIDE
    # the current renewal windows (or already expired/future) while the run reports
    # success. Allow the override only for --dry-run, or when it equals the real today.
    if args.today and not args.dry_run and today != dt.date.today():
        print("FATAL: --today is a dry-run-only anchor (or must equal the real current "
              "date). A real build against a stale date places assets outside the current "
              "renewal windows while still reporting success. Drop --today for a real build, "
              "or keep --dry-run.", file=sys.stderr)
        return 2
    skus = [s.strip() for s in args.skus.split(",") if s.strip()]
    accounts = [a.strip() for a in args.accounts.split(",") if a.strip()]
    if not skus or not accounts:
        print("FATAL: --skus and --accounts must each name at least one value.", file=sys.stderr)
        return 2
    if not args.selling_model.strip():
        print("FATAL: --selling-model is required and must resolve to a TermDefined model "
              "(e.g. 'Term Annual'). Expiry windows need a LifecycleEndDate, so an empty or "
              "Evergreen/OneTime model would produce an asset with no end date to bucket by. "
              "The builder verifies the resulting end date matches this row's window.",
              file=sys.stderr)
        return 2
    # Reject the two lifecycle-less TYPE keywords up front — the only values known to be
    # non-TermDefined without an org lookup. A NAME could still resolve to Evergreen/OneTime,
    # but that is caught by the child's --require-term-end check (passed in run_one), which
    # has the resolved model in hand. This is just a fast, obvious-mistake guard.
    if args.selling_model.strip().lower() in ("evergreen", "onetime", "one time"):
        print(f"FATAL: --selling-model {args.selling_model!r} is a lifecycle-less model type; "
              "expiry windows need a TermDefined model with a LifecycleEndDate (e.g. "
              "'Term Annual'). Pass a TermDefined model NAME or type.", file=sys.stderr)
        return 2
    if args.per_bucket < 1:
        print("FATAL: --per-bucket must be >= 1 (0 builds nothing).", file=sys.stderr)
        return 2
    if args.term_months < 1:
        print("FATAL: --term-months must be >= 1.", file=sys.stderr)
        return 2
    if args.far_bucket_days < 91:
        print("FATAL: --far-bucket-days must be >= 91 — the >90 window starts at day 91; "
              "a smaller value would place '>90' assets inside an earlier window.",
              file=sys.stderr)
        return 2

    try:
        plan = build_plan(today, args.per_bucket, args.far_bucket_days,
                          args.term_months, skus, accounts)
    except (ValueError, OverflowError) as exc:  # a term or an outer edge beyond the calendar
        print(f"FATAL: no dates for --term-months {args.term_months} and --far-bucket-days "
              f"{args.far_bucket_days}: {exc}", file=sys.stderr)
        return 2
    print(f"org={args.target_org}  today={today}  per-bucket={args.per_bucket}  "
          f"total={len(plan)}  skus={skus}  accounts={len(accounts)}")
    print(f"{'#':>3}  {'bucket':6}  {'start':10}  {'end':10}  {'sku':14}  account")
    for i, r in enumerate(plan, 1):
        print(f"{i:>3}  {r['bucket']:6}  {r['start']:10}  {r['end']:10}  "
              f"{r['sku']:14}  {r['account']}")

    # Every bucket asset must be CURRENTLY active and merely expiring in its window.
    # start = end - term + 1 day, so when --far-bucket-days exceeds the term (e.g. far=365 with
    # term-months=12 puts the >90 end a full year out) the back-solved start lands AFTER
    # today -- a future-dated subscription that is not active yet and so not renewal-ready.
    # Reject the whole plan with actionable guidance rather than building such assets.
    future = future_start_rows(plan, today)
    if future:
        worst = max(future, key=lambda r: r["start"])
        print(f"\nFATAL: {len(future)} of {len(plan)} planned asset(s) would start AFTER today "
              f"(latest {worst['start']} in the {worst['bucket']} bucket) — a future-dated start "
              f"is not currently active, so the asset is not renewal-ready. This happens when "
              f"--far-bucket-days ({args.far_bucket_days}) exceeds the term "
              f"(--term-months {args.term_months} ≈ {args.term_months * 30} days). Raise "
              f"--term-months or lower --far-bucket-days so every computed start ≤ today.",
              file=sys.stderr)
        return 2

    if args.dry_run:
        print("\n(dry-run — nothing built)")
        return 0

    # The test _output_root.py makes. Above a skill installed alone are the user's own folders, and a file there that
    # has the builder's name is not the builder.
    in_repo = HERE.parent.parent.name == "skills" and (REPO / "cumulusci.yml").is_file()
    if not (in_repo and BUILDER.is_file()):
        print(f"FATAL: a real run needs a clone or the full plugin: {BUILDER} is not there, or {REPO} is not "
              "this repository. Nothing was built.", file=sys.stderr)
        return 2

    problem = org_problem(args.target_org)
    if problem:
        print(f"FATAL: {problem}. Nothing was built.", file=sys.stderr)
        return 2

    # mkstemp gives each run a file of its own, so concurrent runs do not overwrite each other's.
    try:
        folder = skill_output_root(HERE.parent) / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        fd, results = tempfile.mkstemp(prefix="renewal_bucket_results_", suffix=".csv", dir=folder)
        fh = open(fd, "w", newline="")
    except (OSError, RuntimeError) as exc:  # RuntimeError: RLM_OUTPUT_ROOT begins with ~ and a name that is no user's
        print(f"FATAL: no place for the results file: {exc}. Nothing was built.", file=sys.stderr)
        return 2
    failures = []
    with fh:
        w = csv.writer(fh)
        w.writerow(["n", "bucket", "start", "end", "sku", "account", "status"])
        for i, r in enumerate(plan, 1):
            print(f"\n### Run {i}/{len(plan)}  bucket={r['bucket']}  sku={r['sku']}  "
                  f"account={r['account']}  {r['start']} -> {r['end']} ###")
            ok = run_one(args, r)
            w.writerow([i, r["bucket"], r["start"], r["end"], r["sku"], r["account"],
                        "OK" if ok else "FAIL"])
            if not ok:
                failures.append(i)

    print(f"\n{'=' * 60}")
    print(f"{len(plan) - len(failures)}/{len(plan)} asset build(s) succeeded  "
          f"(log: {results})")
    if failures:
        print(f"  failed run(s): {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
