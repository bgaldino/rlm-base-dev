#!/usr/bin/env python3
"""Inspect and drive the QuantumBit usage-rating pipeline in a live org.

Three subcommands, matching the three questions you actually ask when a usage
demo misbehaves:

    audit        is the DESIGN-TIME data right?      (products, policies, rates)
    report       what did the RUNTIME actually do?   (buckets, drawdown, rating)
    orchestrate  drive aggregation to completion     (loop until journals settle;
                 rating then finishes in DPE batch jobs -- see below)

Auth is delegated to the sf CLI -- pass an sf alias or username with --target-org. No
access token is handled here.

    python3 "<skill_dir>/scripts/qb_usage.py" audit --target-org rlm-base__pr308
    python3 "<skill_dir>/scripts/qb_usage.py" report --target-org rlm-base__pr308 --accounts "Robot Resellers"
    python3 "<skill_dir>/scripts/qb_usage.py" report --target-org rlm-base__pr308 --as-of 2026-06-15
    python3 "<skill_dir>/scripts/qb_usage.py" orchestrate --target-org rlm-base__pr308
    python3 "<skill_dir>/scripts/qb_usage.py" orchestrate --target-org <alias> --dry-run    (starts nothing)

The companion Apex is in the _shared/ folder beside this script:
    consumeUsageProfile.apex  record usage        (run BEFORE orchestrating)
    validateRatedUsage.apex   assert the results  (run AFTER)
    clearUsageData.apex       clear usage only    (org-wide unless ACCOUNT_NAME is set;
                                                   not needed before an account reset)

ORDER MATTERS AND IS NOT RECOVERABLE. A UsageSummary that has reached
RatableSummaryComplete never reopens, and an orchestration pass closes every
period that ended more than about three days ago, with or without usage -- so
record usage BEFORE orchestrating that period, and book it into a period past
that wait, because drawdown and final rating only settle then. See
datasets/sfdmu/qb/en-US/qb-rating/README.md.

Org access: writes.
(``orchestrate`` writes; ``audit`` and ``report`` only read.)

Exit codes of a real orchestrate run (a refused argument exits 2 before any job is checked, and a dry run's exit 0
means only that the plan printed):
    0  journals aggregated AND the rating jobs have settled -- no Data Processing
       Engine job running at two looks --quiet-window seconds apart, and none created
       between them -- safe to validate a period past its wait (one that ended less than
       about three days ago can still be InProgress, and the validator fails on it if it
       holds usage)
    1  not ready, look again: journals still pending after the last pass, or jobs still
       running --max-wait seconds (default 900) after the first orchestration call with
       journals pending, or aggregation finished while Data Processing Engine
       rating jobs are still running, or new journals arrived while they ran. Once no journal is pending, later passes only
       poll those jobs: re-running orchestration would restart the rating chain. Zero pending journals is NOT "rated"; validating
       on that signal reads a healthy run as a failure.
    2  stalled: journals still pending, none moved, no job running and none started
       across --quiet-window. The output says what the org shows: orchestration runs
       paused although no job is running (when they started, and where the subscriber
       that resumes them stands), jobs that failed, or neither -- then the journals are
       usually stranded behind a period that closed before the usage was recorded
    3  a read of the org did not find what orchestration calls (the Apex class
       RLM_UsageOrchestrationController, or the RLM_OrchestrateUsageManagement
       flow: not there, or not visible to the running user); nothing was
       started. Checked by two reads before any Apex is sent
       (_shared/usage_tools_check.py). A read that fails, or a flow with no active
       version, is reported and does not stop the command
A failed Apex run, or a failed count of the journals or the jobs, raises ApexRunError
rather than being reported as success. Python then exits 1 too, with a traceback and no
"not ready" line: read the error before you run the command again. A read that only
describes what the org shows (the lists of jobs and paused runs, the subscriber) does not
end the command: it prints "could not read ..." and does not change the exit code.

``audit`` returns 1 when it counts a problem and 0 when it counts none. ``report`` returns 0, or 1 when a query
failed: it prints what it could read and then how many failed. In both, a query that fails prints
"query failed: ..." and is read as no rows, so for ``audit`` read the output and not the code alone. A refused
argument is 2 in all three, and so is an ``sf`` CLI that cannot be started (one line on stderr).
"""
import argparse
import datetime
import json
import os
import subprocess
import tempfile
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from sf_errors import sf_error_detail  # noqa: E402
    from soql_literal import soql_quote  # noqa: E402
    from usage_tools_check import usage_tools_problems  # noqa: E402
finally:  # a process that imports this file keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

CURRENCIES = {"USD", "GBP", "EUR", "AUD", "CAD", "CHF", "JPY"}
BILLING_PERIOD = "Monthly"
PERIOD_RANK = {"Daily": 1, "Weekly": 2, "Monthly": 3, "Quarterly": 4, "Yearly": 5}

QB_USAGE_SKUS = [
    "QB-DB", "QB-DB-TOKEN", "QB-CMT-TKN-FLAT", "QB-CMT-TKN-BND",
    "QB-CMT-TKN-EACH", "QB-CMT-TKN-TIER", "QB-QTY-CMT", "QB-MTY-CMT",
    "QB-TOKENS-PACK", "QB-DAT-THPT",
]


# ----------------------------------------------------------------------
# sf CLI plumbing
# ----------------------------------------------------------------------
def soql_str(value):
    """Quote a value as a SOQL string literal (_shared/soql_literal.py's rule).

    Account names legitimately contain apostrophes (O'Brien). Unescaped, the query
    fails, sf_query returns [], and the report shows "no buckets" instead of an
    error -- a silent wrong answer rather than a loud one.
    """
    return soql_quote(value)


def run_sf(command, **options):
    """subprocess.run for every sf call here. An sf that cannot be started ends the command: one line, exit 2."""
    try:
        return subprocess.run(command, **options)
    except OSError as exc:
        if exc.filename != "sf":
            raise
        print(f"ERROR: cannot start the sf CLI (sf): {exc.strerror}. Check that it is installed and on PATH.",
              file=sys.stderr)
        sys.exit(2)  # also out of usage_tools_problems, which counts an OSError as one read it could not make


def sf_rows(org, soql):
    """Run SOQL and return (records, None), or ([], why) when the read failed."""
    proc = run_sf(
        ["sf", "data", "query", "-q", soql, "--target-org", org, "--json"],
        capture_output=True, text=True,
        # Scratch orgs need this with CCI 4.10 + newer sf CLI, else INVALID_AUTH_HEADER.
        env={**os.environ, "SF_TEMP_SHOW_SECRETS": "true"})
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return [], sf_error_detail(proc, limit=200)
    if "result" not in data:
        return [], str(data.get("message"))[:200]
    return data["result"]["records"], None


FAILED_QUERIES = []  # the SOQL of each sf_query that failed, which `report` counts for its exit code


def sf_query(org, soql):
    """Run SOQL and return records, or [] with a message on failure."""
    rows, error = sf_rows(org, soql)
    if error is not None:
        FAILED_QUERIES.append(soql)
        print(f"  query failed: {soql[:70]}\n    {error}")
    return rows


class ApexRunError(RuntimeError):
    """Anonymous Apex failed to compile or threw. Raised so a failed orchestration
    pass can never be mistaken for a successful one."""


def sf_apex(org, path):
    proc = run_sf(
        ["sf", "apex", "run", "--file", path, "--target-org", org],
        capture_output=True, text=True,
        env={**os.environ, "SF_TEMP_SHOW_SECRETS": "true"})
    blob = proc.stdout + proc.stderr
    # Check BOTH signals. `sf apex run` can exit non-zero on a compile failure, and
    # can also exit zero while the anonymous block threw -- in which case the log
    # carries the failure instead. Silently returning [] on either makes a broken
    # orchestration pass look like a clean one.
    failed = proc.returncode != 0 or "EXECUTION_FAILED" in blob or (
        "Error (execute" in blob)
    if failed:
        detail = "\n".join(
            l for l in blob.splitlines()
            if "Error" in l or "EXCEPTION_THROWN" in l or "FATAL_ERROR" in l
        )[:2000]
        raise ApexRunError(
            f"apex run failed for {path} (exit {proc.returncode}):\n"
            f"{detail or blob[-2000:]}")
    # A log line is ...|USER_DEBUG|[1]|DEBUG|MESSAGE -- split from the RIGHT, because
    # "USER_DEBUG|" itself contains "DEBUG|" and a left split returns the wrong half.
    return [l.rsplit("|DEBUG|", 1)[-1].strip()
            for l in blob.splitlines()
            if "USER_DEBUG" in l and "|DEBUG|" in l]


def nested(record, *path):
    """Walk a SOQL relationship path, tolerating nulls at any level."""
    cur = record
    for key in path:
        if cur is None:
            return None
        cur = cur.get(key)
    return cur


# ----------------------------------------------------------------------
# audit -- design time
# ----------------------------------------------------------------------
def cmd_audit(args):
    org = args.target_org
    print(f"org={org}")
    # Scoped to QB_USAGE_SKUS. Unscoped this pulled every usage product in the org,
    # so on a build that also carries q3/mfg data the loop evaluated those against
    # QuantumBit assumptions and could return a nonzero result for unrelated rows.
    sku_list = ", ".join(soql_str(s) for s in QB_USAGE_SKUS)
    products = sf_query(org, "SELECT StockKeepingUnit, Name, UsageModelType FROM Product2 "
                             f"WHERE UsageModelType != null AND StockKeepingUnit IN ({sku_list}) "
                             "ORDER BY StockKeepingUnit")
    if not products:
        print("No usage products found — is qb-rating loaded?")
        return 1
    # Completeness, not merely non-empty. If one SKU loads and another does not,
    # a bare emptiness check passes and the audit silently says nothing about the
    # missing product -- the failure this PR exists to catch.
    missing_skus = sorted(set(QB_USAGE_SKUS) - {p["StockKeepingUnit"] for p in products})
    if missing_skus:
        print(f"  MISSING usage product(s): {', '.join(missing_skus)} — the catalog is "
              "incomplete, so nothing below reports on them.")

    pur_active, pur_draft = defaultdict(set), defaultdict(set)
    for r in sf_query(org, "SELECT Product.StockKeepingUnit, UsageResource.Code, Status "
                           "FROM ProductUsageResource "
                           f"WHERE Product.StockKeepingUnit IN ({sku_list})"):
        sku = nested(r, "Product", "StockKeepingUnit")
        code = nested(r, "UsageResource", "Code")
        (pur_active if r["Status"] == "Active" else pur_draft)[sku].add(code)

    purp_by = defaultdict(list)
    for r in sf_query(org,
            "SELECT ProductUsageResource.Product.StockKeepingUnit, "
            "ProductUsageResource.UsageResource.Code, ProductUsageResource.Status, "
            "RatingFrequencyPolicy.RatingPeriod, UsageAggregationPolicy.Code, "
            "UsageAggregationPolicy.UsageAccumulationPeriod, "
            "UsageCommitmentPolicy.Name, UsageOveragePolicy.Name "
            "FROM ProductUsageResourcePolicy "
            f"WHERE ProductUsageResource.Product.StockKeepingUnit IN ({sku_list})"):
        purp_by[nested(r, "ProductUsageResource", "Product", "StockKeepingUnit")].append({
            "res": nested(r, "ProductUsageResource", "UsageResource", "Code"),
            "purStatus": nested(r, "ProductUsageResource", "Status"),
            "rating": nested(r, "RatingFrequencyPolicy", "RatingPeriod"),
            "accumCode": nested(r, "UsageAggregationPolicy", "Code"),
            "accum": nested(r, "UsageAggregationPolicy", "UsageAccumulationPeriod"),
            "commit": nested(r, "UsageCommitmentPolicy", "Name"),
            "overage": nested(r, "UsageOveragePolicy", "Name"),
        })

    grant_by = defaultdict(list)
    for r in sf_query(org, "SELECT Product.StockKeepingUnit, UsageRsrc.Code, Status, Quantity "
                           "FROM ProductUsageGrant "
                           f"WHERE Product.StockKeepingUnit IN ({sku_list})"):
        grant_by[nested(r, "Product", "StockKeepingUnit")].append(
            f"{nested(r, 'UsageRsrc', 'Code')}={r['Quantity']:g}({r['Status']})")

    rce_by = defaultdict(lambda: defaultdict(set))
    rce_ids = defaultdict(list)
    for r in sf_query(org, "SELECT Id, Product.StockKeepingUnit, UsageResource.Code, "
                           "RateCard.Name, RateCard.Type, RateUnitOfMeasure.UnitCode, Status "
                           "FROM RateCardEntry "
                           f"WHERE Product.StockKeepingUnit IN ({sku_list})"):
        if r["Status"] != "Active":
            continue
        sku = nested(r, "Product", "StockKeepingUnit")
        key = (nested(r, "RateCard", "Name"), nested(r, "RateCard", "Type"),
               nested(r, "UsageResource", "Code"))
        rce_by[sku][key].add(nested(r, "RateUnitOfMeasure", "UnitCode"))
        rce_ids[sku].append((key, r["Id"]))

    tiered = {r["RateCardEntryId"] for r in sf_query(
        org, "SELECT RateCardEntryId FROM RateAdjustmentByTier WHERE RateCardEntryId != null")}

    print("=" * 96)
    print("QUANTUMBIT USAGE — DESIGN-TIME AUDIT")
    print("=" * 96)

    # Seeded with the missing SKUs. They are absent from `products`, so the loop
    # below can never account for them -- leaving the audit to print "the catalog
    # is incomplete" and then exit 0, which is the exact silent pass this audit
    # exists to prevent.
    total = len(missing_skus)
    for p in products:
        sku = p["StockKeepingUnit"]
        print(f"\n{sku}  [{p['UsageModelType']}]  {p['Name']}")
        issues = []

        active, draft = sorted(pur_active.get(sku, [])), sorted(pur_draft.get(sku, []))
        print(f"  resources (Active) : {', '.join(active) if active else 'NONE'}")
        if draft:
            print(f"  resources (Draft)  : {', '.join(draft)}   <- duplicate/unactivated")
        if not active:
            issues.append("no Active ProductUsageResource")

        seen = set()
        for row in sorted(purp_by.get(sku, []), key=lambda x: str(x["res"])):
            if row["purStatus"] != "Active":
                continue
            seen.add(row["res"])
            bits = []
            if row["rating"] or row["accum"]:
                bits.append(f"rating={row['rating']} accum={row['accum']}({row['accumCode']})")
                if row["rating"] and row["accum"]:
                    ok = (PERIOD_RANK[BILLING_PERIOD] >= PERIOD_RANK.get(row["rating"], 0)
                          > PERIOD_RANK.get(row["accum"], 0))
                    if not ok:
                        issues.append(f"{row['res']}: period order billing={BILLING_PERIOD} "
                                      f"rating={row['rating']} accum={row['accum']} "
                                      f"— Create Empty Summaries will reject this")
                elif row["rating"]:
                    issues.append(f"{row['res']}: rating set but no accumulation policy")
            if row["commit"]:
                bits.append(f"commit={row['commit']}")
            if row["overage"]:
                bits.append(f"overage={row['overage']}")
            print(f"  policy {str(row['res']):<20} {' | '.join(bits) or '(no policies)'}")

            # The platform rejects both period fields on a commitment product.
            if p["UsageModelType"] in ("Commit", "CommitmentQuantity", "CommitmentSpend"):
                if row["rating"] or row["accum"]:
                    issues.append(f"{row['res']}: commitment products must carry ONLY a "
                                  f"commitment policy (rating/accumulation are rejected)")

        unpolicied = [r for r in active if r not in seen]
        if unpolicied:
            print(f"  no policy for      : {', '.join(unpolicied)}")
            # Printing without counting let an Anchor that lost its PURP report OK and
            # the audit exit 0 -- the exact silent load failure this audit exists to
            # catch. Pack is exempt: the platform REJECTS a PURP on a Pack product, so
            # absence there is correct, not a gap.
            if p["UsageModelType"] != "Pack":
                issues.append(f"{', '.join(unpolicied)}: active resource(s) with no "
                              f"ProductUsageResourcePolicy — nothing rates them")
        if grant_by.get(sku):
            print(f"  grants             : {', '.join(sorted(grant_by[sku]))}")

        if rce_by.get(sku):
            for (card, ctype, res), ccys in sorted(rce_by[sku].items(), key=lambda x: str(x[0])):
                missing, token = CURRENCIES - ccys, ccys - CURRENCIES
                label = f"{card}/{res}"
                if token:
                    print(f"  rates {label:<34} token-denominated ({', '.join(sorted(token))})")
                else:
                    flag = f"  MISSING {','.join(sorted(missing))}" if missing else ""
                    print(f"  rates {label:<34} {len(ccys)} currencies{flag}")
                    if missing:
                        issues.append(f"{label}: missing {','.join(sorted(missing))}")
                if ctype == "Tier":
                    without = [i for k, i in rce_ids[sku]
                               if k == (card, ctype, res) and i not in tiered]
                    if without:
                        issues.append(f"{label}: {len(without)} Tier entry(ies) with no tier "
                                      f"adjustment — activate_rates will fail the build")
        else:
            if [r for r in active if r != "QB-TOKEN"]:
                issues.append("no Active RateCardEntry for any resource")
            else:
                print("  rates              : none (token/pack product)")

        total += len(issues)
        for i in issues:
            print(f"  ISSUE  {i}")
        if not issues:
            print("  OK")

    print("\n" + "=" * 96)
    scope = f"{len(products)} product(s)"
    if missing_skus:
        scope += f"; {len(missing_skus)} expected product(s) MISSING from the org"
    print(f"{total} issue(s) across {scope}")
    return 1 if total else 0


# ----------------------------------------------------------------------
# report -- runtime
# ----------------------------------------------------------------------
def parse_sf_datetime(value):
    """Parse an sf CLI datetime ("2026-06-01T00:00:00.000+0000") as an aware UTC datetime."""
    if not value:
        return None
    return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")


def bucket_shape(bucket, bucket_ids):
    """MONTHLY, TERM or OPEN for one bucket, given the Ids of every bucket the report read.

    On an asset that shares no grant, each usage entitlement has a term-length top bucket
    (consumed null, balance 0) and one child under it: a MONTHLY bucket holding the period's
    consumption and balance, or an OPEN bucket (null end) carrying zeros (todo 051, measured
    on 264). Assets bound to one account share the top buckets (not run on a contract or
    custom object). Only MONTHLY is a per-period figure. NO bucket has a null ParentId -- a
    top bucket's parent is a UsageEntitlementAccount -- so a child is told by set membership,
    not a null check.
    """
    if not bucket.get("EffectiveEndDateTime"):
        return "OPEN"
    return "MONTHLY" if bucket.get("ParentId") in bucket_ids else "TERM"


def overlaps_day(bucket, day):
    """True when the bucket's effective period overlaps the UTC day `day`.

    validateRatedUsage.apex's overlap predicate (todo 051): start before the day ends
    and end (null = open) after it starts.
    """
    day_start = datetime.datetime.combine(day, datetime.time(0), tzinfo=datetime.timezone.utc)
    day_end = day_start + datetime.timedelta(days=1)
    start = parse_sf_datetime(bucket.get("EffectiveStartDateTime"))
    end = parse_sf_datetime(bucket.get("EffectiveEndDateTime"))
    return (start is None or start < day_end) and (end is None or end > day_start)


def cmd_report(args):
    org = args.target_org
    accounts = args.accounts or [None]
    failed_before = len(FAILED_QUERIES)
    print(f"org={org}")

    for acct in accounts:
        where_bucket = ("WHERE TransactionUsageEntitlement.Product.StockKeepingUnit IN "
                        f"({', '.join(repr(s) for s in QB_USAGE_SKUS)})")
        if acct:
            where_bucket += (" AND TransactionUsageEntitlement.Account.Name = "
                             + soql_str(acct))
            print(f"\n{'=' * 90}\n{acct}\n{'=' * 90}")
        else:
            print(f"\n{'=' * 90}\nALL ACCOUNTS\n{'=' * 90}")

        buckets = sf_query(org,
            "SELECT Id, ParentId, UsageResource.Code, BucketBalance, ConsumedEntitlement, "
            "EffectiveStartDateTime, EffectiveEndDateTime, "
            "TransactionUsageEntitlement.Product.StockKeepingUnit, "
            "TransactionUsageEntitlement.Account.Name, "
            "TransactionUsageEntitlement.EntitlementQuantity "
            f"FROM UsageEntitlementBucket {where_bucket}")

        # Shapes read against every bucket of the account (the top/child test needs the
        # top bucket), then --as-of keeps the rows whose period overlaps that day.
        ids = {b["Id"] for b in buckets}
        for b in buckets:
            b["shape"] = bucket_shape(b, ids)
        scope = ""
        if args.as_of:
            buckets = [b for b in buckets if overlaps_day(b, args.as_of)]
            scope = f" overlapping {args.as_of.isoformat()} (UTC)"
        if buckets:
            print(f"\n  buckets{scope} -- only MONTHLY rows are per-period figures; "
                  "TERM and OPEN rows carry zeros")
            print(f"    {'account':<32} {'product':<18} {'resource':<20} {'shape':<8} "
                  f"{'window':<23} {'granted':>10} {'consumed':>10} {'balance':>10}")
            for b in sorted(buckets, key=lambda b: (
                    nested(b, "TransactionUsageEntitlement", "Account", "Name") or "",
                    nested(b, "UsageResource", "Code") or "",
                    b.get("EffectiveStartDateTime") or "",
                    b["shape"])):
                tue = b.get("TransactionUsageEntitlement") or {}
                start = parse_sf_datetime(b.get("EffectiveStartDateTime"))
                end = parse_sf_datetime(b.get("EffectiveEndDateTime"))
                window = (f"{start.date() if start else '?'}.."
                          f"{end.date() if end else 'open'}")
                print(f"    {(nested(tue, 'Account', 'Name') or '?'):<32} "
                      f"{(nested(tue, 'Product', 'StockKeepingUnit') or '?'):<18} "
                      f"{(nested(b, 'UsageResource', 'Code') or '?'):<20} "
                      f"{b['shape']:<8} {window:<23} "
                      f"{str(tue.get('EntitlementQuantity') or '-'):>10} "
                      f"{str(b['ConsumedEntitlement'] or 0):>10} "
                      f"{str(b['BucketBalance'] or 0):>10}")
            if args.as_of:
                # A backdated asset gets a monthly bucket for its first period only.
                def acct_of(b):
                    return nested(b, "TransactionUsageEntitlement", "Account", "Name") or "?"
                with_monthly = {acct_of(b) for b in buckets if b["shape"] == "MONTHLY"}
                for name in sorted({acct_of(b) for b in buckets} - with_monthly):
                    print(f"    {name}: no MONTHLY bucket covers this day -- usage booked "
                          "into it rates at full overage")
        else:
            print(f"\n  buckets{scope}: none")

        # A summary rated for an account, contract or custom-object binding has no AssetId,
        # so those are found through the target their assets are bound to.
        sku_list = ', '.join(repr(s) for s in QB_USAGE_SKUS)
        bound = sf_query(org,
            "SELECT BindingInstanceTargetId FROM Asset WHERE BindingInstanceTargetId != null "
            f"AND Product2.StockKeepingUnit IN ({sku_list})"
            + (" AND Account.Name = " + soql_str(acct) if acct else ""))
        targets = sorted({r["BindingInstanceTargetId"] for r in bound})
        where_rated = f"WHERE (Asset.Product2.StockKeepingUnit IN ({sku_list})"
        if targets:
            where_rated += f" OR GrantBindingTargetId IN ({', '.join(repr(t) for t in targets)})"
        where_rated += ")"
        if acct:
            where_rated += " AND Account.Name = " + soql_str(acct)
        rated = [r for r in sf_query(org,
            "SELECT Account.Name, UsageResource.Code, StartDateTime, TierQuantity, "
            "OverageQuantity, NetUnitRate, TotalAmount, Status, GrantBindingTarget.Type "
            f"FROM UsageRatableSummary {where_rated}")
            if (r["TierQuantity"] or 0) > 0 or (r["TotalAmount"] or 0) > 0]

        print("\n  rated summaries")
        if rated:
            print(f"    {'account':<32} {'resource':<20} {'period':<10} {'quantity':>12} "
                  f"{'rate':>9} {'amount':>13}  {'bound to':<22} status")
            for r in sorted(rated, key=lambda r: (nested(r, "Account", "Name") or "",
                                                  r["StartDateTime"] or "")):
                print(f"    {(nested(r, 'Account', 'Name') or '?'):<32} "
                      f"{(nested(r, 'UsageResource', 'Code') or '?'):<20} "
                      f"{(r['StartDateTime'] or '')[:10]:<10} "
                      f"{str(r['TierQuantity']):>12} {str(r['NetUnitRate']):>9} "
                      f"{str(r['TotalAmount']):>13}  "
                      f"{(nested(r, 'GrantBindingTarget', 'Type') or '?'):<22} {r['Status']}")
        else:
            print("    (none — orchestration may still be running, or the journals stranded)")

    # A journal still pending after orchestration usually means a period that closed
    # before the usage was recorded, and that never recovers, so surface it prominently.
    # Scoped to UsageManagement: the other UsageType is Billing, and a pending
    # billing journal has nothing to do with usage rating -- counting it here
    # reports a healthy usage run as stranded.
    pending = sf_query(org, "SELECT COUNT(Id) c FROM TransactionJournal "
                            "WHERE Status = 'Pending' AND UsageType = 'UsageManagement'")
    n = pending[0].get("c") if pending else 0
    if n:
        print(f"\n  ⚠ {n} TransactionJournal row(s) still Pending. If orchestration has "
              f"finished,\n    usually their period closed before the usage was recorded, and "
              f"then they NEVER rate.\n    `orchestrate` says whether a job is still running or "
              f"its runs are paused instead.")
    failed = len(FAILED_QUERIES) - failed_before
    if failed:
        print(f"\n{failed} {'query' if failed == 1 else 'queries'} failed, so this report is incomplete.")
        return 1
    return 0


# ----------------------------------------------------------------------
# orchestrate
# ----------------------------------------------------------------------
START_ORCH = """
String status = RLM_UsageOrchestrationController.startOrchestration('RLM_OrchestrateUsageManagement');
System.debug('ORCH: ' + status);
"""

# The jobs orchestrate looks at. Yesterday is included because TODAY starts over at the
# running user's midnight: a run that crosses it would lose sight of a job still running.
RECENT_JOBS = "FROM BatchJob WHERE CreatedDate = LAST_N_DAYS:1"
NOT_TERMINAL = "Status NOT IN ('Completed','Failed','Canceled','CompletedWithFailures')"
# How RLM_OrchestrateUsageManagement labels its runs (its interviewLabel, before the time).
ORCH_RUN_LABEL = "RLM Orchestrate Usage Management"


def minutes(seconds):
    return f"{int(seconds) // 60}m{int(seconds) % 60:02d}s"


def print_jobs(org, condition, heading):
    """Print the recent BatchJob rows that match. True: some. False: none. None: read failed."""
    rows, error = sf_rows(org, "SELECT BatchJobDefinitionName, Status, CreatedDate "
                               f"{RECENT_JOBS} AND {condition} ORDER BY CreatedDate")
    if error is not None:
        print(f"  could not read the job list: {error}")
        return None
    if rows:
        print(f"  {heading}")
        for row in rows:
            print(f"    {row['BatchJobDefinitionName']} ({row['Status']}, "
                  f"created {row['CreatedDate'][:19].replace('T', ' ')}Z)")
    return bool(rows)


def print_stall(org, count):
    """Say what the org shows when journals are Pending and no job is running.

    Two causes look the same from the journals alone. Their period may have closed before the
    usage was recorded, which nothing undoes. Or the orchestration runs are paused, waiting to
    be told that a job finished, and the journals were never looked at (seen on two 264 orgs on
    2026-12-25). So read the paused runs, and the subscriber that resumes them, before naming
    a cause. Neither cause is ruled out by the other: a paused run can be an old one. A read
    that fails or finds nothing says only that: the rows may be hidden from the running user.
    """
    print(f"  stalled: {count} journal(s) still pending, no job running, and none started "
          "in the last look.")
    failed = print_jobs(org, "Status IN ('Failed','Canceled','CompletedWithFailures')",
                        "job(s) that did not complete since yesterday, a possible cause:")
    paused, error = sf_rows(
        org, "SELECT InterviewLabel, CurrentElement, CreatedDate FROM FlowInterview "
             f"WHERE InterviewStatus = 'Paused' AND InterviewLabel LIKE '{ORCH_RUN_LABEL}%' "
             "ORDER BY CreatedDate")
    if error is not None:
        print(f"  could not read the paused orchestration runs: {error}")
    elif paused:
        print(f"  {len(paused)} orchestration run(s) paused, though no job is running for them "
              "to wait for:")
        for row in paused:
            started = row["CreatedDate"][:19].replace("T", " ")
            print(f"    paused at {row['CurrentElement']}, started {started}Z")
        print_resume_subscriber(org)
        print("  The journals may only be waiting on those runs, or their period may already "
              "have closed\n  before the usage was recorded. Do not reset the account: "
              "check the journals\n  after the next daily run, and after the one that follows "
              "if they are still Pending.")
        return
    else:
        print("  no paused orchestration run is visible to this user.")
    if failed is not False or error is not None:
        print("  The journals may also be stranded behind a period that already closed: usage "
              "recorded\n  after its period closed never rates.")
    else:
        print("  Either rating is complete for every open period, or these journals are "
              "stranded behind\n  a period that already closed (unrecoverable: record usage "
              "BEFORE orchestrating that\n  period). Also check that it was recorded on the anchor "
              "asset, not on a commitment.")


def print_resume_subscriber(org):
    """Where the subscriber that resumes paused runs stands on the job-status event."""
    rows, error = sf_rows(org, "SELECT Name, Status, LastProcessed, LastPublished, LastError "
                               "FROM EventBusSubscriber "
                               "WHERE Topic = 'BatchJobStatusChangedEvent'")
    if error is not None:
        print(f"  could not read the subscriber that resumes them: {error}")
    elif not rows:
        print("  no subscriber to BatchJobStatusChangedEvent, which resumes them, is visible "
              "to this user.")
    for row in rows:
        # Text fields, and not always an event number. Position and Tip held the same
        # values as numbers. [Measured: 2026-12-25, 264, two Enterprise scratch orgs]
        at, newest = row["LastProcessed"], row["LastPublished"]
        print(f"  {row['Name']}: {row['Status']}, at event {at}, newest event {newest}")
        if str(at).isdigit() and str(newest).isdigit() and int(at) < int(newest):
            print("    it has not reached the newest event, so the message that a job finished "
                  "may not have\n    been delivered.")
        if row["LastError"]:
            print(f"    last error: {row['LastError']}")


def cmd_orchestrate(args):
    org = args.target_org
    # Before anything is sent: without the class START_ORCH does not compile, and the
    # error names an unknown type, not what is missing or where it comes from.
    problems = usage_tools_problems(
        org, env={**os.environ, "SF_TEMP_SHOW_SECRETS": "true"}, run=run_sf)
    if problems:
        for problem in problems:
            print(f"  {problem}")
        print("  Nothing was started.")
        return 3
    # Written to the system temp dir, NOT the repo. A scratch file inside the
    # working tree gets swept into commits by `git add -A` (it was, once), and
    # every later run then deletes a tracked file out from under the user.
    fd, tmp = tempfile.mkstemp(prefix="qb_start_orch_", suffix=".apex")
    with os.fdopen(fd, "w") as fh:
        fh.write(START_ORCH)

    def pending():
        # UsageManagement only -- an unrelated pending Billing journal would
        # otherwise hold this loop open and exit 2 on a healthy usage run.
        rows = sf_query(org, "SELECT COUNT(Id) c FROM TransactionJournal "
                             "WHERE Status = 'Pending' AND UsageType = 'UsageManagement'")
        # An aggregate COUNT always returns exactly one row, even when the count is
        # zero -- so an EMPTY result means the query itself failed (auth, session,
        # malformed SOQL). Treating that as "0 pending" made an auth failure print
        # "all journals processed" and exit 0.
        if not rows:
            raise ApexRunError(
                "pending-journal query returned no rows. An aggregate COUNT always "
                "returns one row, so this means the query failed (auth/session/SOQL) "
                f"-- see the error above. Refusing to report progress for org {org}.")
        return rows[0].get("c")

    def batch_job_count(running_only):
        """BatchJob rows created since yesterday: the non-terminal ones, or all of them.

        Zero pending journals means AGGREGATED, not RATED -- rating finishes in DPE
        jobs (Create_Liable_Summary_v4, Create Ratable Summary For ...). Returning 0
        while those run tells automation the pipeline is settled when it is not, and
        anything that validates on that signal reads a half-rated org as a failure.

        Deliberately broad -- any BatchJob in that window, not a name match.
        Over-matching costs an extra wait; under-matching would restore the lie.

        Excludes the TERMINAL states rather than listing the running ones, so a status
        this predates is treated as still-running (an extra wait) instead of as done.
        Note 'Canceled' is spelled with ONE l in the picklist, and
        'CompletedWithFailures' is terminal -- verified against the org, not assumed.
        """
        soql = f"SELECT COUNT(Id) c {RECENT_JOBS}"
        if running_only:
            soql += f" AND {NOT_TERMINAL}"
        rows = sf_query(org, soql)
        # Same rule as pending(): an aggregate COUNT always returns one row, so an
        # empty result is a failed query. Reading it as 0 jobs reported "settled".
        if not rows:
            raise ApexRunError(
                "BatchJob count query returned no rows. An aggregate COUNT always "
                "returns one row, so this means the query failed (auth/session/SOQL) "
                f"-- see the error above. Refusing to report rating settled for org {org}.")
        return rows[0].get("c") or 0

    def rating_settled():
        """(settled, running): settled only when the DPE chain has stayed quiet.

        The chain runs its steps one after another, a few seconds apart, ending with
        Create_Liable_Summary_v4 -- the step that writes UsageBillingPeriodItem
        OverageAmount and status. Between two steps every job so far is terminal and
        the next does not exist yet, so a single "0 non-terminal" look read the gap as
        settled (2026-12-07: exit 0, then Create_Liable_Summary_v4 ran for ~4 minutes).

        So look twice, --quiet-window seconds apart, and call it settled only if
        nothing is running at either look AND no job was created in between. This keys
        on status and on the job count, never on a job name, so it survives the next
        release renaming the steps the way 264 dropped the _v3 names.

        The two status reads are BRACKETED by the total reads: total first, total
        last. Each COUNT is its own query, so a job can be created between any two of
        them. Read the other way round (running, then total), a step created between
        the two reads of the first look lands in the baseline total without ever
        being seen running; if it then finishes inside the window, both looks read
        (0, same total) and the chain is called settled mid-step. Bracketed, any job
        created after the first total read raises the last one.
        """
        total = batch_job_count(running_only=False)
        running = batch_job_count(running_only=True)
        if running:
            return False, running
        time.sleep(args.quiet_window)
        running = batch_job_count(running_only=True)
        if running:
            return False, running
        total_after = batch_job_count(running_only=False)
        if total_after < total:
            # Midnight: the oldest day left RECENT_JOBS. Nothing to conclude, so look again.
            print("  the job count dropped during the quiet window — looking again")
            return False, 0
        if total_after != total:
            print(f"  {total_after - total} rating job(s) started during the "
                  f"{args.quiet_window}s quiet window — the chain is still stepping")
            return False, 0
        return True, 0

    def wait_for_jobs():
        """Journals have not moved: wait while a job runs. Returns (pending, gave_up).

        The summary job moves the journals only near its end, and it can outlast three
        passes: 4 to 9 minutes on the runs measured, against about 4.5 for three passes.
        Reporting a stall while it ran sent people to reset a healthy org (2026-10-27 and
        2026-12-24).

        Any running job counts, whoever started it: a job left by an earlier run of this
        command is the one that will move the journals. rating_settled() makes the call that
        nothing is running, because it also covers the gap between two steps. Journals are
        read AFTER it, so what a job did just before it finished is seen.
        """
        print(f"  no journal moved in the last pass; checking for running jobs, and waiting "
              f"while one runs (about {minutes(args.max_wait)} from the start at most)")
        named = False
        while True:
            settled, running = rating_settled()
            left = pending()
            if settled or not left:
                return left, False
            waited = time.monotonic() - started
            if waited >= args.max_wait:
                return left, True
            if running and not named:
                named = print_jobs(org, NOT_TERMINAL, "running now:")
            print(f"  {minutes(waited)}: {left} journal(s) pending, {running} job(s) running")
            time.sleep(min(args.interval, args.max_wait - waited))

    try:
        if args.dry_run:
            print(f'dry run on {org}: nothing is sent. A real run would attempt this; steps marked "if ..." depend on what the org holds.')
            print(f"  {pending()} journal(s) pending")
            if args.passes < 1:
                print(f"  with --passes {args.passes} no pass would run: a real run starts no orchestration and exits 1")
                return 0
            limit = minutes(args.max_wait) if args.max_wait >= 0 else f"{args.max_wait}s"
            print(f"  a real run would start orchestration: up to {args.passes} passes, {args.interval}s apart "
                  f"(--passes, --interval); if no journal moves, up to {limit} from the start "
                  f"for a running job (--max-wait); then {args.quiet_window}s without a job before the rating jobs "
                  "count as settled (--quiet-window)")
            return 0
        print(f"driving orchestration on {org} "
              f"(up to {args.passes} passes, {args.interval}s apart)")
        started = time.monotonic()
        # One pass starts the whole chain but returns long before its jobs are done. (On
        # all eight measured runs whose journals cleared, 2026-12-24 and 25, pass 1's
        # own chain aggregated them; the later passes only repeated Create Empty Summaries.
        # That is three orgs and 2 to 11 journals, not proof that a later pass is never
        # needed. By the time a stall is reported three passes have run and their jobs have
        # ended.)
        #
        # Once a pass has left no journal pending, STOP re-running orchestration
        # and only poll the rating jobs. Each startOrchestration call starts the DPE
        # chain over (Create Empty Summaries onward), so re-running it every interval
        # kept the chain permanently busy: on 2026-12-07 every pass read "rating jobs
        # still running", Create_Liable_Summary_v4 ran twice, and the command exited 1
        # after 8 passes although the first chain had already rated the period.
        aggregated = False
        for p in range(1, args.passes + 1):
            if aggregated:
                time.sleep(args.interval)
                print(f"  pass {p}: polling rating jobs only (re-running orchestration "
                      "would restart the chain)")
            else:
                before = pending()
                sf_apex(org, tmp)
                time.sleep(args.interval)
                after = pending()
                print(f"  pass {p}: pending journals {before} -> {after}")
                if after != 0:
                    if after != before or p < 3:
                        continue
                    left, gave_up = wait_for_jobs()
                    if gave_up:
                        # Exit 1, NOT 2: a job that is still running may yet move them.
                        print(f"  gave up waiting after {minutes(time.monotonic() - started)}: "
                              f"{left} journal(s) still pending.")
                        if print_jobs(org, NOT_TERMINAL, "still running:") is False:
                            print("  no job is running at this moment.")
                        print("  Check the jobs (Setup, Data Processing Engine) and run "
                              "orchestrate again when none is\n  running, if journals are still "
                              "pending. Do not reset anything "
                              "while one runs. --max-wait sets the limit.")
                        return 1
                    if left == after:
                        # Exit 2, NOT 0. Journals still Pending means the run did not do
                        # what this command promises; reporting success would let
                        # automation treat a stranded orchestration as a good build.
                        # This compares counts, not records: if the job cleared these
                        # journals while the same number of new ones arrived, the count is
                        # unchanged and this reports a stall that is not one.
                        print_stall(org, left)
                        return 2
                    if left:
                        continue
                aggregated = True
            settled, jobs = rating_settled()
            if settled:
                # Re-count journals before claiming they are all processed. Later passes
                # no longer read pending() (they only poll the jobs), so usage recorded
                # while the chain ran would otherwise sit Pending behind an exit 0.
                # Exit 1 rather than re-run orchestration here: that restarts the chain.
                late = pending()
                if late:
                    print(f"  rating jobs settled, but {late} journal(s) arrived while they "
                          "ran — run orchestrate again\n  to aggregate and rate them, "
                          "if their period is still open.")
                    return 1
                print("  all journals processed and rating jobs settled "
                      f"(no job running or started for {args.quiet_window}s)")
                return 0
            if jobs:
                print(f"  journals aggregated; {jobs} rating job(s) still running")
            if p == args.passes:
                # Exit 1, NOT 0. Aggregation finished but rating did not, so the
                # org is not ready to validate. Reporting success here is what
                # makes a healthy run look like a failed one downstream.
                print("  rating still in flight after the last pass — wait for the "
                      "Data Processing Engine jobs\n  to finish before validating.")
                return 1
        print(f"  still {pending()} pending after {args.passes} passes")
        return 1
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class OneOrg(argparse.Action):
    """Refuse an org option given twice, of which argparse would keep the last without a word, a blank one, and one
    with a control character in it, such as a line break. That value is not printed. Each error is one line."""

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"

        def refuse(why):  # argparse's own form, without the usage text that parser.error() prints first
            parser.exit(2, f"{parser.prog}: error: {name} {why}\n")

        if hasattr(namespace, mark):
            refuse("is given more than once; give it once")
        if not (value or "").strip():
            refuse("is blank, as an unset shell variable gives; name an org")
        if any(unicodedata.category(char) in ("Cc", "Zl", "Zp") for char in value):
            refuse("holds a control character, such as a line break or a tab; give the org's alias or username")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


class OrgArgumentParser(argparse.ArgumentParser):
    """The error for the old `--org` is one line that names the new option."""

    def __init__(self, **options):
        super().__init__(**options)
        self._given = []

    def parse_known_args(self, args=None, namespace=None):
        self._given = list(sys.argv[1:] if args is None else args)
        return super().parse_known_args(args, namespace)

    def error(self, message):
        if any(word == "--org" or word.startswith("--org=") for word in self._given):
            print("ERROR: --org is now --target-org; give the org with --target-org", file=sys.stderr)
            sys.exit(2)
        super().error(message)


def main():
    ap = OrgArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("audit", allow_abbrev=False, help="design-time audit of every usage product")
    a.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username")
    a.set_defaults(func=cmd_audit)

    r = sub.add_parser("report", allow_abbrev=False, help="runtime buckets, drawdown and rated amounts")
    r.add_argument("--target-org", action=OneOrg, required=True)
    r.add_argument("--accounts", nargs="*", help="account names (default: all)")
    r.add_argument("--as-of", type=datetime.date.fromisoformat, metavar="YYYY-MM-DD",
                   help="list only the buckets whose effective period overlaps this UTC day "
                        "(default: every bucket, each labelled with its window and shape)")
    r.set_defaults(func=cmd_report)

    o = sub.add_parser("orchestrate", allow_abbrev=False, help="drive usage orchestration to convergence")
    o.add_argument("--target-org", action=OneOrg, required=True)
    o.add_argument("--passes", type=int, default=8)
    o.add_argument("--interval", type=int, default=90, help="seconds between passes")
    o.add_argument("--quiet-window", type=int, default=60,
                   help="seconds the rating jobs must stay quiet (none running, none "
                        "started) before orchestrate reports them settled, or a stall; "
                        "must exceed the gap between two DPE steps")
    o.add_argument("--max-wait", type=int, default=900,
                   help="seconds from the first orchestration call to wait for a running job "
                        "when no journal moves (default 900, 15 minutes); then exit 1. The "
                        "rating jobs that follow are not covered: --passes limits those")
    o.add_argument("--dry-run", action="store_true",
                   help="start nothing: after the check for the Apex class and the flow (exit 3 if one is missing), "
                        "print the count of pending journals and the limits a real run would use, and exit 0")
    o.set_defaults(func=cmd_orchestrate)

    args = ap.parse_args()
    if args.cmd == "orchestrate" and args.interval < 0:  # else the sleep fails after the first orchestration call
        o.exit(2, f"{o.prog}: error: --interval must be 0 or more, got {args.interval}\n")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
