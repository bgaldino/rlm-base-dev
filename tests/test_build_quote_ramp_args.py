#!/usr/bin/env python3
"""Offline tests for skills/usage-consumption/scripts/build_quote_to_asset.py's ramp and binding-target arguments.

The ramp options are refused before any org call, so a wrong combination can't leave an
Opportunity or Quote behind: the N-year span, single-line quotes, positive values, and a
group ramp's first year without 29 February.

--binding-target is refused early for the same reason: a grant binding can't be changed once
the asset exists. A bound asset has no AssetRateCardEntry rows (measured on 264), so its usage
check must count the target's BindingObjectRateCardEntry rows instead.

Run:  python tests/test_build_quote_ramp_args.py   (no org, stdlib only)
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_PATH = os.path.join(_HERE, "..", "skills", "usage-consumption", "scripts", "build_quote_to_asset.py")
spec = importlib.util.spec_from_file_location("build_quote_to_asset", _PATH)
bq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bq)

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("build quote ramp args")


def refused(*argv):
    """True if main() exits with an argument error before touching an org."""
    sys.argv = ["build_quote_to_asset.py", "--target-org", "x", "--accounts", "A", "--sku", "S", *argv]
    # Every sf_* helper goes through _run, so stubbing it too keeps any org call out.
    trip = lambda *a, **k: (_ for _ in ()).throw(AssertionError("reached the org"))
    real_build, bq.build_one = bq.build_one, trip
    real_run, bq._run = bq._run, trip
    stderr, sys.stderr = sys.stderr, open(os.devnull, "w")
    stdout, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        bq.main()
    except SystemExit as exc:
        return exc.code == 2
    except AssertionError:
        return False
    finally:
        sys.stderr.close()
        sys.stderr = stderr
        sys.stdout.close()
        sys.stdout = stdout
        bq.build_one = real_build
        bq._run = real_run
    return False


expect = harness.equal


RAMP = ("--ramp-years", "2", "--ramp-quantities", "1,2")
expect("an end that isn't N years from the start", refused(*RAMP, "--start", "2026-05-01", "--end", "2027-04-30"), True)
expect("extra lines on a ramp", refused(*RAMP, "--start", "2026-05-01", "--end", "2028-04-30", "--with-sku", "X"), True)
expect("a zero quantity", refused("--ramp-years", "2", "--ramp-quantities", "0,2", "--start", "2026-05-01",
                                  "--end", "2028-04-30"), True)
expect("negative ramp years", refused("--ramp-years", "-2", "--start", "2026-05-01", "--end", "2028-04-30"), True)
expect("quantities without a matching count", refused("--ramp-years", "2", "--ramp-quantities", "1",
                                                      "--start", "2026-05-01", "--end", "2028-04-30"), True)
expect("--ramp-kind group without --ramp-years", refused("--ramp-kind", "group", "--start", "2026-05-01"), True)
expect("a group ramp whose year 1 has 29 February",
       refused(*RAMP, "--ramp-kind", "group", "--start", "2027-03-01", "--end", "2029-02-28"), True)
expect("a line ramp across 29 February is fine",
       refused(*RAMP, "--start", "2027-03-01", "--end", "2029-02-28"), False)
expect("a group ramp whose later year has 29 February is fine (measured)",
       refused(*RAMP, "--ramp-kind", "group", "--start", "2026-05-01", "--end", "2028-04-30"), False)

# --record-name names one account's opportunity and quote, so it refuses several accounts.
expect("--record-name with two accounts", refused("--record-name", "WS-FIX", "--accounts", "A,B"), True)
expect("--record-name with one account is fine", refused("--record-name", "WS-FIX"), False)
expect("--record-name sets both names", bq.record_names("WS-FIX", "A"), ("WS-FIX Opportunity", "WS-FIX Quote"))
expect("without it the defaults stay", bq.record_names("", "A"), ("New Opportunity for A", "New Quote For A"))
expect("the opportunity Apex takes the name as an escaped literal",
       bq.opportunity_name_apex("O'Brien"), "'" + bq.esc("O'Brien Opportunity") + "'")
expect("the default opportunity Apex is unchanged",
       bq.opportunity_name_apex(""), "'New Opportunity for ' + acct.Name")

# --binding-target
CONTRACT = "800000000000001AAA"


def parsed(*argv):
    """The args main() hands to build_one, or None if it refused them."""
    seen = []
    sys.argv = ["build_quote_to_asset.py", "--target-org", "x", "--accounts", "A", "--sku", "S", *argv]
    real, bq.build_one = bq.build_one, lambda org, account, args: seen.append(args)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            bq.main()
    except SystemExit:
        return None
    finally:
        bq.build_one = real
    return seen[0]


expect("no option means no target", parsed().binding_target, None)
expect("an empty value is refused", parsed("--binding-target", ""), None)
expect("'account' is accepted", parsed("--binding-target", "account").binding_target, "account")
expect("'account' works for several accounts",
       parsed("--binding-target", "account", "--accounts", "A,B") is not None, True)
expect("a record id is accepted", parsed("--binding-target", CONTRACT).binding_target, CONTRACT)
expect("a record id with several accounts is refused",
       parsed("--binding-target", CONTRACT, "--accounts", "A,B"), None)
expect("a name is refused", parsed("--binding-target", "My Contract"), None)
expect("an asset id is refused (that is --anchor-sku)",
       parsed("--binding-target", "02i000000000001AAA"), None)
expect("a 15-character id is accepted",
       [parsed("--binding-target", p + CONTRACT[3:15]) is not None for p in ("001", "800", "1TG")], [True] * 3)
expect("an id with anything after it, or of another length, is refused",
       [parsed("--binding-target", v) for v in (CONTRACT + "x", CONTRACT + " ", CONTRACT[:16], CONTRACT[:14])],
       [None] * 4)
expect("a quote or quote line id is refused",
       [parsed("--binding-target", p + CONTRACT[3:]) for p in ("0Q0", "0QL")], [None] * 2)
expect("with --link-commitment is refused",
       parsed("--binding-target", "account", "--link-commitment", "QB-DB"), None)
expect("with --anchor-sku is refused",
       parsed("--binding-target", "account", "--anchor-sku", "QB-DB"), None)
expect("with --with-sku is refused, since the extra line would be sold unbound",
       parsed("--binding-target", "account", "--with-sku", "QB-DB-TOKEN"), None)
expect("with --ramp-years is refused, since the later segments' target wasn't measured",
       parsed("--binding-target", "account", "--start", "2026-11-01", "--end", "2028-10-31",
              "--ramp-years", "2", "--ramp-quantities", "1,2"), None)
expect("the same ramp without --binding-target is accepted",
       parsed("--start", "2026-11-01", "--end", "2028-10-31", "--ramp-years", "2",
              "--ramp-quantities", "1,2").ramp_years, 2)
expect("--with-sku alone is still accepted", parsed("--with-sku", "QB-DB-TOKEN").with_sku, ["QB-DB-TOKEN"])


def placed_lines(**extra):
    """The quote line records place_quote would send."""
    ids = {"ACCOUNT_ID": "001A", "OPP_ID": "006A", "PRICEBOOK_ID": "01sA", "CURRENCY": "USD",
           "TREATMENT_ID": "T", **extra}
    for i in (0, 1):
        ids.update({f"SKU{i}_PRODUCT_ID": "01t", f"SKU{i}_PBE_ID": "01u", f"SKU{i}_UNIT_PRICE": "1"})
    sent = []

    class Sent(Exception):
        pass

    def capture(*args, **kwargs):
        sent.append(kwargs.get("body") or next(a for a in args if isinstance(a, dict)))
        raise Sent

    real, bq.sf_rest = bq.sf_rest, capture
    try:
        bq.place_quote("x", ids, "A", "2026-11-01", "2027-10-31", 1, "Anniversary", "Monthly")
    except Sent:
        pass
    finally:
        bq.sf_rest = real
    records = sent[0]["graph"]["records"]
    return [r["record"] for r in records if r["record"]["attributes"]["type"] == "QuoteLineItem"]


lines = placed_lines(BINDING_TARGET_ID="001A")
expect("only the first line is bound to the target",
       [l.get("BindingInstanceTargetId") for l in lines], ["001A", None])
expect("no target leaves the lines unbound",
       [l.get("BindingInstanceTargetId") for l in placed_lines()], [None, None])
expect("--anchor-sku still binds the first line to the asset",
       placed_lines(ANCHOR_ASSET_ID="02iA")[0]["BindingInstanceTargetId"], "02iA")


def verified(target):
    """The object names verify_usage_buckets counts, and the queries it sends."""
    queries = []
    real, bq.sf_query = bq.sf_query, lambda org, soql: queries.append(soql) or [{"n": 1}]
    try:
        return bq.verify_usage_buckets("x", ["02iA"], target), queries
    finally:
        bq.sf_query = real


counts, _ = verified("")
expect("a Self-bound asset is checked for its own rates",
       ("AssetRateCardEntry" in counts, "BindingObjectRateCardEntry" in counts), (True, False))
counts, queries = verified("001A")
expect("a bound asset is checked for the target's rates",
       ("AssetRateCardEntry" in counts, "BindingObjectRateCardEntry" in counts), (False, True))
expect("scoped to this target and this asset",
       any("BindingObjectId = '001A'" in q and "SourceAssetId IN ('02iA')" in q for q in queries), True)


ACCOUNT_ID, CUSTOM_ID, OTHER_ID = "001" + CONTRACT[3:], "1TG" + CONTRACT[3:], "001000000000002AAA"


def built_with(target, model="Anchor", owner=ACCOUNT_ID, named=(ACCOUNT_ID,), account="A", literal="'A'"):
    """(target sent with the quote, target the usage check is given) for one build_one run, or
    None if build_one refused it before creating the opportunity. `named` holds the ids of the
    accounts called `account`, whose SOQL literal is `literal`; `owner` is the account the target
    contract belongs to (None: no such target)."""
    seen = {}

    def query(org, soql):
        # Whole queries, so a changed filter or a dropped field fails here. Ids come back in
        # their 18-character form, as the org returns them.
        full = (target + "AAA")[:18]
        return {
            "SELECT UsageModelType FROM Product2 WHERE StockKeepingUnit = 'S'": [{"UsageModelType": model}],
            f"SELECT Id FROM Account WHERE Name = {literal}": [{"Id": i} for i in named],
            f"SELECT Id FROM Account WHERE Id = '{target}'": [{"Id": full}] if owner else [],
            f"SELECT Id, AccountId FROM Contract WHERE Id = '{target}'":
                [{"Id": full, "AccountId": owner}] if owner else [],
            f"SELECT Id FROM BindingObjectCustomExt WHERE Id = '{target}'": [{"Id": full}] if owner else [],
        }.get(soql, [])

    stubs = {
        "sf_query": query,
        "create_opportunity": lambda *a, **k: seen.update(created=True) or {
            "ACCOUNT_ID": ACCOUNT_ID, "OPP_ID": "006A", "CURRENCY": "USD", "SKU0_SELLING_MODEL": "TermDefined"},
        "place_quote": lambda org, ids, *a, **k: seen.update(sent=ids.get("BINDING_TARGET_ID", "")) or "0Q0",
        "wait_for_quote": lambda *a: "Completed", "create_order": lambda *a: "801A",
        "wait_for_calculation": lambda *a: ("Completed", None), "activate_order": lambda *a: {},
        "wait_for_assets": lambda *a, **k: [{"Id": "02iA", "Name": "N", "CurrencyIsoCode": "USD",
                                             "LifecycleStartDate": "2026-11-01", "LifecycleEndDate": "2027-10-31"}],
        "verify_usage_buckets": lambda org, ids, binding="": seen.update(checked=binding) or {"x": 1},
    }
    args = parsed("--start", "2026-11-01", "--end", "2027-10-31", *(("--binding-target", target) if target else ()))
    real = {name: getattr(bq, name) for name in stubs}
    try:
        for name, stub in stubs.items():
            setattr(bq, name, stub)
        with contextlib.redirect_stdout(io.StringIO()):
            bq.build_one("x", account, args)
    except bq.StepError:
        return "refused late" if seen.get("created") else None
    finally:
        for name, fn in real.items():
            setattr(bq, name, fn)
    return seen["sent"], seen["checked"]


expect("'account' becomes the quote's own account id, sold and checked", built_with("account"),
       (ACCOUNT_ID, ACCOUNT_ID))
expect("an account name with an apostrophe is escaped",
       built_with("account", account="O'Brien", literal=r"'O\'Brien'"), (ACCOUNT_ID, ACCOUNT_ID))
expect("a record id is sold and checked as given", built_with(CONTRACT), (CONTRACT, CONTRACT))
expect("an account id and a custom object id are sold and checked as given",
       [built_with(i) for i in (ACCOUNT_ID, CUSTOM_ID)], [(ACCOUNT_ID,) * 2, (CUSTOM_ID,) * 2])
expect("15-character ids of the sale's own account and contract are sold",
       [built_with(i[:15]) for i in (ACCOUNT_ID, CONTRACT)], [(ACCOUNT_ID[:15],) * 2, (CONTRACT[:15],) * 2])
expect("another account's id or contract is refused before the opportunity exists",
       [built_with(OTHER_ID), built_with(CONTRACT, owner=OTHER_ID)], [None] * 2)
expect("two accounts of that name, or none, are refused before the opportunity exists",
       [built_with(t, named=n) for t in ("account", ACCOUNT_ID, CONTRACT, CUSTOM_ID)
        for n in ((ACCOUNT_ID, OTHER_ID), (OTHER_ID, ACCOUNT_ID), ())], [None] * 12)
expect("two accounts of that name still sell an unbound asset",
       built_with("", named=(ACCOUNT_ID, OTHER_ID)), ("", ""))
expect("an id that isn't in the org is refused before the opportunity exists",
       [built_with(i, owner=None) for i in (ACCOUNT_ID, CONTRACT, CUSTOM_ID)], [None] * 3)
expect("no option sells and checks an unbound asset", built_with(""), ("", ""))
expect("a commitment product is refused before the opportunity exists",
       [built_with("account", m) for m in ("Commit", "CommitmentQuantity", "CommitmentSpend")], [None] * 3)
expect("a pack can be bound to the account", built_with("account", "Pack"),
       (ACCOUNT_ID, ACCOUNT_ID))
expect("a commitment without the option still sells", built_with("", "Commit"), ("", ""))

# --dry-run
READS = ("SELECT Id FROM Asset WHERE Account.Name = 'A' AND Product2.StockKeepingUnit = 'S'",)


def dry_run(*argv, rows=()):
    """(exit code, output lines, queries, other sf calls) of main() with --dry-run. Every sf_* helper goes through
    _run, so the fake there sees each call to the org. `rows` is what each query returns."""
    queries, others = [], []

    def run(args, timeout=300):
        if args[:3] == ["sf", "data", "query"]:
            queries.append(args[args.index("-q") + 1])
            return 0, json.dumps({"result": {"records": list(rows)}}), ""
        others.append(args)
        return 1, "", "the fake org takes no write"

    out = io.StringIO()
    real_argv, real_run = sys.argv, bq._run
    sys.argv = ["build_quote_to_asset.py", "--target-org", "x", "--accounts", "A", "--sku", "S", "--dry-run", *argv]
    bq._run = run
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = bq.main()
    except SystemExit as exc:
        code = exc.code
    finally:
        sys.argv, bq._run = real_argv, real_run
    return code, out.getvalue().splitlines(), tuple(queries), others


def plan(lines):
    """The plan's lines: from the one that says nothing is sent to the next blank line."""
    first = next((i for i, line in enumerate(lines) if "nothing is sent" in line), len(lines))
    return lines[first:lines.index("", first)] if first < len(lines) else []


DATES = ("--start", "2026-05-01", "--end", "2028-04-30")
HEAD = '  dry run      nothing is sent. A real run would attempt this, in order; steps marked "if ..." depend on what the org holds:'
OPPORTUNITY = "    1. insert Opportunity 'New Opportunity for A': account 'A', close date 2028-04-30"
QUOTE = ("    2. place Quote 'New Quote For A' on <opportunity id>: lines S, quantity 1, 2026-05-01 to {end}, first selling "
         "model by name, billing Monthly, timing Advance, boundary Anniversary (each as the selling model allows)")
ORDER = ("create an Order from <quote id>", "activate <order id>, effective 2026-05-01")


def numbered(first, *steps):
    return [f"    {n}. {step}" for n, step in enumerate(steps, first)]


code, lines, queries, others = dry_run(*DATES)
expect("a dry run exits 0, reads only what comes before the first write and sends nothing",
       (code, queries, others), (0, READS, []))
expect("a plain build's plan", plan(lines), [HEAD, OPPORTUNITY, QUOTE.format(end="2028-04-30"), *numbered(3, *ORDER)])
expect("its last line claims no asset", lines[-1:], ["1/1 account(s) planned (--dry-run: nothing was sent)"])

code, lines, queries, others = dry_run(*RAMP, *DATES)
expect("a line ramp's dry run sends nothing", (code, queries, others), (0, READS, []))
expect("a line ramp's plan", plan(lines), [HEAD, OPPORTUNITY, QUOTE.format(end="2028-04-30"), *numbered(
    3, "ramp <quote line id> into 2 yearly segments (ramp-deal-create)", "place the segment quantities 1.0, 2.0", *ORDER)])

code, lines, queries, others = dry_run("--ramp-years", "3", "--ramp-quantities", "1,2,3", "--ramp-kind", "group",
                                       "--start", "2026-05-01", "--end", "2029-04-30")
expect("a group ramp's dry run sends nothing", (code, queries, others), (0, READS, []))
expect("a group ramp's plan", plan(lines), [
    HEAD, OPPORTUNITY.replace("2028", "2029"), QUOTE.format(end="2027-04-30") + ", in one quote line group",
    *numbered(3, "place <group id> as yearly segment 1 (EditGroup)", "clone segment 1 into segment 2",
              "clone segment 2 into segment 3", "place a RampScheduleGroup on <quote id>, if the quote has none",
              "update the segments that are not under <ramp schedule group id>, if any",
              "place the segment quantities 1.0, 2.0, 3.0", *ORDER)])

code, lines, queries, others = dry_run(*DATES, "--link-commitment", "ANCHOR")
expect("a commitment link's dry run sends nothing", (code, queries, others), (0, READS, []))
expect("a commitment link is the last write", plan(lines)[-3:], numbered(
    3, *ORDER, "link <new S asset id> to the account's newest ANCHOR asset (UsageCmtAssetRelatedObj), if not yet linked"))

code, lines, _, others = dry_run(*DATES, "--with-sku", "T", "--bind-extra-lines", "--selling-model", "Term Annual",
                                 "--record-name", "WS", "--anchor-sku", "P")
expect("the plan carries the options a build is given", (code, others, plan(lines)[1:3]), (0, [], [
    "    1. insert Opportunity 'WS Opportunity': account 'A', close date 2028-04-30",
    "    2. place Quote 'WS Quote' on <opportunity id>: lines S, T, quantity 1, 2026-05-01 to 2028-04-30, selling model "
    "Term Annual, billing Monthly, timing Advance, boundary Anniversary (each as the selling model allows), "
    "line 1 bound to <P asset id>, the other lines bound to line 1"]))

code, lines, queries, others = dry_run(*DATES, "--accounts", "A,B")
expect("each account gets a plan", (code, len(queries), others, lines.count(HEAD), lines[-1:]),
       (0, 2, [], 2, ["2/2 account(s) planned (--dry-run: nothing was sent)"]))

REPEATED = ("  repeated     if the earlier entry builds its asset, a real run stops at the existing-asset check unless "
            "--allow-existing-asset")
code, lines, queries, others = dry_run(*DATES, "--accounts", "A,B,a,A")
expect("an account named again gets the line that says where a real run stops, and is not in the count",
       (code, len(queries), others, lines.count(HEAD), lines.count(REPEATED), lines[-1:]),
       (0, 2, [], 2, 2, ["2/4 account(s) planned (--dry-run: nothing was sent)"]))
code, lines, queries, others = dry_run(*DATES, "--accounts", "A,A", "--allow-existing-asset")
expect("with --allow-existing-asset it gets its plan", (code, others, lines.count(HEAD), lines.count(REPEATED), lines[-1:]),
       (0, [], 2, 0, ["2/2 account(s) planned (--dry-run: nothing was sent)"]))

code, lines, _, others = dry_run(*DATES, rows=[{"Id": "02iA"}])
expect("an existing asset stops a dry run as it stops a build", (code, others, plan(lines)), (1, [], []))
expect("with the same line", any(line.startswith("  FAILED       A already has 1 asset(s) for S. ") for line in lines), True)

code, lines, queries, others = dry_run(*DATES, "--binding-target", "account", rows=[])
expect("a binding target is still checked", (code, len(queries), others, plan(lines)), (1, 3, [], []))
code, lines, _, others = dry_run(*DATES, "--binding-target", "account", "--allow-existing-asset",
                                 rows=[{"Id": ACCOUNT_ID, "UsageModelType": "Anchor"}])
expect("a binding target that passes is in the plan", (code, others, plan(lines)[2:3]),
       (0, [], [QUOTE.format(end="2028-04-30") + ", line 1 bound to <account id>"]))

# --org is now --target-org
def org_option(*words):
    """(exit code, stderr, the orgs build_one was handed). build_one is stubbed, so no org is read."""
    seen = []
    real_argv, real_build = sys.argv, bq.build_one
    sys.argv = ["build_quote_to_asset.py", *words, "--accounts", "A", "--sku", "S"]
    bq.build_one = lambda org, account, args: seen.append((org, args.target_org)) or True
    err, code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            bq.main()
    except SystemExit as exc:
        code = exc.code
    finally:
        sys.argv, bq.build_one = real_argv, real_build
    return code, err.getvalue(), seen


for option, value, least in (("--timeout", "0", 1), ("--timeout", "-1", 1), ("--interval", "-1", 0)):
    expect(f"{option} {value} ends exit 2 with one line before any org call",
           org_option("--target-org", "x", option, value),
           (2, f"build_quote_to_asset.py: error: {option} must be {least} or more, got {value}\n", []))
expect("--timeout 1 and --interval 0, a poll without a pause, are fine",
       org_option("--target-org", "x", "--timeout", "1", "--interval", "0"), (0, "", [("x", "x")]))
expect("--target-org names the org each account is built in", org_option("--target-org", "x")[2], [("x", "x")])
for words in (["--org", "x"], ["--org=x"], ["--target-org", "x", "--org", "y"]):
    expect(f"{' '.join(words)} ends exit 2 with one line naming --target-org", org_option(*words),
           (2, "ERROR: --org is now --target-org; give the org with --target-org\n", []))


def org_refused(why, *words):
    """Whether main() ended exit 2 with the one line that `why` begins, and built nothing."""
    code, err, seen = org_option(*words)
    return (code, seen, err.count("\n")) == (2, [], 1) and err.startswith(
        f"build_quote_to_asset.py: error: --target-org {why}")


for words in (["--target-org", "x", "--target-org", "y"], ["--target-org=x", "--target-org=x"]):
    expect(f"a second org is refused: {' '.join(words)}", org_refused("is given more than once", *words), True)
for blank in ("", "  "):
    expect(f"a blank org is refused: {blank!r}", org_refused("is blank", "--target-org", blank), True)
for char in "\n\t\0\u2028\u2029":
    words = ("--target-org", f"first{char}second")
    expect(f"a control character in the org is refused: {char!r}", org_refused("holds a control character", *words), True)
    expect(f"and its value is not printed: {char!r}", [w in org_option(*words)[1] for w in ("first", "second")], [False] * 2)
code, _, seen = org_option("--target", "x")
expect("a short form of --target-org is refused", (code, seen), (2, []))
code, _, seen = org_option("--target-org", "x", "--dry")
expect("a short form of another option is refused", (code, seen), (2, []))

# sf cannot be started
def without_sf(*argv, sf_mode=None):
    """(exit code, stderr) of the real script on a PATH that holds no sf it can start."""
    with tempfile.TemporaryDirectory() as path:
        if sf_mode is not None:
            Path(path, "sf").write_text("", encoding="utf-8")
            Path(path, "sf").chmod(sf_mode)
        done = subprocess.run([sys.executable, str(_PATH), *argv], cwd=path, capture_output=True, text=True,
                              env={**os.environ, "PATH": path, "PYTHONDONTWRITEBYTECODE": "1"})
    return done.returncode, done.stderr


def one_line_about_sf(result):
    """True when the run ended 2 with one line on stderr that names the sf CLI, and no traceback."""
    code, err = result
    return code == 2 and err.count("\n") == 1 and "sf CLI" in err and "Traceback" not in err


for dry in ((), ("--dry-run",)):
    result = without_sf("--target-org", "x", "--accounts", "A", *dry)
    expect(f"a missing sf is one line and exit 2 {' '.join(dry)}", (one_line_about_sf(result), result[1]),
           (True, result[1]))
    result = without_sf("--target-org", "x", "--accounts", "A", *dry, sf_mode=0o644)
    expect(f"an sf that is not executable is one line and exit 2 {' '.join(dry)}",
           (one_line_about_sf(result), result[1]), (True, result[1]))


def raised_by_run(filename):
    """What _run raises when starting the process fails for the file `filename`."""
    def fail(*args, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", filename)
    real_run, bq.subprocess.run = bq.subprocess.run, fail
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            bq._run(["sf", "data"])
    except BaseException as exc:  # noqa: B036 - SystemExit is the case under test
        return type(exc)
    finally:
        bq.subprocess.run = real_run


expect("only sf itself is reported that way: another missing file is raised as before",
       raised_by_run("/tmp/other"), FileNotFoundError)

sys.exit(harness.finish())
