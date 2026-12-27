#!/usr/bin/env python3
"""Offline unit tests for the DF workshop capture/replay scripts.

Three pure/near-pure pieces need pinning against regression without an org:

  1. insert_workshop_quotes._partition_ramp_lines -- splits a quote's lines into
     ramp groups (by RampIdentifier) + plain lines, sorts each group by StartDate,
     and picks the primary. This is the core of the full multi-ramp/mixed replay:
     a wrong split silently drops or mis-groups segments.
  2. extract_workshop_quotes.extract_anchors -- must FAIL on a duplicate seed
     name (not silently pick one), mirroring the quote-name ambiguity guard. We
     stub the sf CLI layer so this runs with no org.
  3. insert_workshop_quotes.apply_config -- the command it prints for an active DISTI
     pricing procedure must run as printed and only preview.

Run:  python tests/test_df_workshop_replay.py   (no org, stdlib only)
"""
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_DF = os.path.join(_HERE, "..", "scripts", "df_workshop")


def _load(mod_name, filename):
    spec = importlib.util.spec_from_file_location(mod_name, os.path.join(_DF, filename))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ins = _load("df_insert", "insert_workshop_quotes.py")
ext = _load("df_extract", "extract_workshop_quotes.py")


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("df workshop replay")
check = harness.equal


def expect_raises(label, exc, fn):
    try:
        fn()
    except exc:
        return
    except Exception as e:  # noqa: BLE001 - wrong exception type is a failure
        harness.check(f"{label}: raised {type(e).__name__}, want {exc.__name__}", False)
        return
    harness.check(f"{label}: did not raise {exc.__name__}", False)


def _line(sku, rid=None, primary=False, start=None, qty=1, seg=None):
    ln = {"Quantity": qty, "_keys": {"Product2Key": sku}}
    if rid is not None:
        ln["RampIdentifier"] = rid
    if primary:
        ln["IsPrimarySegment"] = True
    if start is not None:
        ln["StartDate"] = start
    if seg is not None:
        ln["SegmentName"] = seg
    return ln


# ── _partition_ramp_lines: single ramp (the current shipped data shape) ─────
single = {"lineItems": [
    _line("AI", "R1", start="2027-01-01", seg="Y1", primary=True),
    _line("AI", "R1", start="2028-01-01", seg="Y2"),
    _line("AI", "R1", start="2029-01-01", seg="Y3"),
]}
plain, groups = ins._partition_ramp_lines(single)
check("single: no plain lines", plain, [])
check("single: one group", len(groups), 1)
check("single: 3 segments", len(groups[0]["segs"]), 3)
check("single: primary is Y1", groups[0]["primary"]["SegmentName"], "Y1")

# ── multiple ramp groups in one quote ───────────────────────────────────────
multi = {"lineItems": [
    _line("AI", "R1", start="2027-01-01", seg="A1", primary=True),
    _line("DB", "R2", start="2027-01-01", seg="B1", primary=True),
    _line("AI", "R1", start="2028-01-01", seg="A2"),
    _line("DB", "R2", start="2028-01-01", seg="B2"),
]}
plain, groups = ins._partition_ramp_lines(multi)
check("multi: no plain", plain, [])
check("multi: two groups", len(groups), 2)
check("multi: group order preserved (R1 first)", [g["rid"] for g in groups], ["R1", "R2"])
check("multi: R1 has 2 segs", len(groups[0]["segs"]), 2)
check("multi: R2 has 2 segs", len(groups[1]["segs"]), 2)

# ── mixed: plain non-ramp lines coexist with a ramp group ───────────────────
mixed = {"lineItems": [
    _line("SVC"),                                              # plain, no rid
    _line("AI", "R1", start="2027-01-01", seg="Y1", primary=True),
    _line("AI", "R1", start="2028-01-01", seg="Y2"),
    _line("HW"),                                               # plain, no rid
]}
plain, groups = ins._partition_ramp_lines(mixed)
check("mixed: two plain lines", [p["_keys"]["Product2Key"] for p in plain], ["SVC", "HW"])
check("mixed: one ramp group", len(groups), 1)
check("mixed: ramp group has 2 segs", len(groups[0]["segs"]), 2)

# ── primary fallback: no IsPrimarySegment -> earliest StartDate ─────────────
noflag = {"lineItems": [
    _line("AI", "R1", start="2029-01-01", seg="Y3"),
    _line("AI", "R1", start="2027-01-01", seg="Y1"),
    _line("AI", "R1", start="2028-01-01", seg="Y2"),
]}
_, groups = ins._partition_ramp_lines(noflag)
check("fallback: segs sorted by StartDate", [s["SegmentName"] for s in groups[0]["segs"]],
      ["Y1", "Y2", "Y3"])
check("fallback: primary = earliest when no flag", groups[0]["primary"]["SegmentName"], "Y1")

# ── all plain (no ramp at all): partition yields no groups ──────────────────
allplain = {"lineItems": [_line("A"), _line("B")]}
plain, groups = ins._partition_ramp_lines(allplain)
check("allplain: two plain", len(plain), 2)
check("allplain: no groups", groups, [])


# ── _is_real_id: dry-run placeholders must never reach a SOQL Id filter ─────
check("real 18-char id", ins._is_real_id("001gw0000012345AAA"), True)
check("real 15-char id", ins._is_real_id("001gw0000012345"), True)
check("dry account placeholder", ins._is_real_id("[dry-new-account]"), False)
check("dry contact placeholder", ins._is_real_id("[dry-new-contact]"), False)
check("dry opp placeholder", ins._is_real_id("[dry-new-opp]"), False)
check("none is not real", ins._is_real_id(None), False)
check("empty is not real", ins._is_real_id(""), False)


# ── replay_ramp_quote guards: refuse cases the ordinal match can't do safely ─
# Both guards fire before any org call, so no stubbing is needed. A dict header is
# enough — they raise before _line_record / _place are reached.
def _ramp_spec(lines, attrs=None):
    spec = {"name": "T", "lineItems": lines}
    if attrs:
        spec["childRecords"] = {"QuoteLineItemAttribute": attrs}
    return spec


# Guard A: a ramp/mixed quote carrying configured attributes is refused (not
# silently dropped, which would also wedge _assert_complete on later runs).
expect_raises("ramp + QLIA -> InsertError", ins.InsertError,
              lambda: ins.replay_ramp_quote(
                  "org", _ramp_spec(
                      [_line("AI", "R1", start="2027-01-01", seg="Y1", primary=True),
                       _line("AI", "R1", start="2028-01-01", seg="Y2")],
                      attrs=[{"AttributeName": "Color"}]),
                  header={}, pricebook_name="PB", currency="USD", dry_run=True))

# Guard B: two ramp groups sharing a SKU in one quote defeat the SKU-verified
# ordinal match -> refuse.
expect_raises("same-SKU multi-ramp -> InsertError", ins.InsertError,
              lambda: ins.replay_ramp_quote(
                  "org", _ramp_spec(
                      [_line("AI", "R1", start="2027-01-01", seg="A1", primary=True),
                       _line("AI", "R2", start="2027-01-01", seg="B1", primary=True),
                       _line("AI", "R1", start="2028-01-01", seg="A2"),
                       _line("AI", "R2", start="2028-01-01", seg="B2")]),
                  header={}, pricebook_name="PB", currency="USD", dry_run=True))

# Guard B also fires when a plain line shares the primary's SKU.
expect_raises("plain line shares primary SKU -> InsertError", ins.InsertError,
              lambda: ins.replay_ramp_quote(
                  "org", _ramp_spec(
                      [_line("AI"),                                            # plain, same SKU
                       _line("AI", "R1", start="2027-01-01", seg="Y1", primary=True),
                       _line("AI", "R1", start="2028-01-01", seg="Y2")]),
                  header={}, pricebook_name="PB", currency="USD", dry_run=True))

# Distinct-SKU multi-ramp (+ distinct-SKU plain) passes both guards: dry_run returns
# None after printing, without raising. Stub resolve_pbe so building the (previewed)
# place payload does not touch an org.
def _distinct_sku_dry_run():
    orig = ins.resolve_pbe
    ins.resolve_pbe = lambda org, sku, pb, cur, sm: {
        "pbeId": f"pbe-{sku}", "productId": f"prod-{sku}", "unitPrice": 100}
    try:
        return ins.replay_ramp_quote(
            "org", _ramp_spec(
                [_line("SVC"),
                 _line("AI", "R1", start="2027-01-01", seg="A1", primary=True),
                 _line("DB", "R2", start="2027-01-01", seg="B1", primary=True),
                 _line("AI", "R1", start="2028-01-01", seg="A2")]),
            header={}, pricebook_name="PB", currency="USD", dry_run=True)
    finally:
        ins.resolve_pbe = orig


check("distinct-SKU multi-ramp passes guards", _distinct_sku_dry_run(), None)


# ── extract_anchors: FAIL on duplicate seed name (not silently pick one) ────
# Stub the sf query layer so no org is touched. extract_anchors resolves each
# seed name via ext.sf_query; a >1 row result must raise ExtractError.
def _run_anchors(opp_rows, acct_rows, seed_opps=(), seed_accounts=()):
    calls = {"opp": opp_rows, "acct": acct_rows}

    def fake_query(org, soql):
        # The seed-resolution queries filter by Name; the fetch/resolve_key queries
        # filter by Id. Both hit the same tables -- return the canned rows either way.
        if "FROM Opportunity" in soql:
            return calls["opp"]
        if "FROM Account" in soql:
            return [{**r, "Name": r.get("Name", "Acme")} for r in calls["acct"]]
        return []

    orig_query, orig_fields = ext.sf_query, ext.queryable_fields
    ext.sf_query = fake_query
    ext.queryable_fields = lambda org, sobject: ["Id", "Name", "AccountId"]
    try:
        return ext.extract_anchors("stub-org", quotes=[], seed_opps=seed_opps,
                                   seed_accounts=seed_accounts)
    finally:
        ext.sf_query, ext.queryable_fields = orig_query, orig_fields


expect_raises("dup seed opp -> ExtractError", ext.ExtractError,
              lambda: _run_anchors(
                  opp_rows=[{"Id": "1", "AccountId": "a"}, {"Id": "2", "AccountId": "b"}],
                  acct_rows=[], seed_opps=["Dup Opp"]))

expect_raises("dup seed account -> ExtractError", ext.ExtractError,
              lambda: _run_anchors(
                  opp_rows=[], acct_rows=[{"Id": "1"}, {"Id": "2"}],
                  seed_accounts=["Dup Acct"]))

expect_raises("missing seed opp -> ExtractError", ext.ExtractError,
              lambda: _run_anchors(opp_rows=[], acct_rows=[], seed_opps=["Gone"]))

# A single unambiguous match resolves cleanly (opp pulls its account in too).
res = _run_anchors(opp_rows=[{"Id": "o1", "AccountId": "acc1"}],
                   acct_rows=[{"Id": "acc1", "Name": "Acme"}],
                   seed_opps=["Starter"])
check("single seed opp: opp captured", len(res["opportunities"]), 1)
check("single seed opp: its account pulled in", len(res["accounts"]), 1)


# ── apply_config: the step it prints for an active DISTI pricing procedure ──
def _active_disti_message(org):
    """What --apply-config raises when the DISTI pricing procedure has an active version."""
    def fake_query_one(_org, soql):
        row = {"Id": "x"}
        if "FROM ExpressionSetVersion" in soql:
            row = {"Id": "v1", "VersionNumber": 2, "ApiName": "Disti_V2"}
        elif "FROM ExpressionSet " in soql:
            row = {"Id": "es1", "Name": "DISTI"}
        # As in an org, only the fields that the query names come back.
        fields = soql.partition("SELECT ")[2].partition(" FROM ")[0].split(", ")
        return {field: row[field] for field in fields}

    orig_run, orig_query_one = ins._run, ins.sf_query_one
    ins._run = lambda args: (0, '{"result": {"username": "user@example.com"}}', "")
    ins.sf_query_one = fake_query_one
    try:
        ins.apply_config(org)
    except ins.InsertError as exc:
        return str(exc)
    finally:
        ins._run, ins.sf_query_one = orig_run, orig_query_one
    return ""


# Stands in for `sf`: writes down each call and answers the queries for one active version, used by one active plan.
_STUB_SF = """
import json, sys, urllib.parse
args = sys.argv[1:]
with open(LOG, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")
soql = urllib.parse.unquote_plus(" ".join(args))
rows = [("FROM ExpressionSetVersion", {"Id": "9QM1", "ApiName": "Disti_V2", "VersionNumber": 2, "IsActive": True, "Rank": 1}),
        ("FROM ExpressionSetDefinition", {"Id": "9QA1"}), ("FROM ExpressionSet", {"Id": "9QL1"}),
        ("FROM ProcedurePlanOption", {"Id": "1", "ProcedurePlanSection": {"ProcedurePlanVersionId": "PLAN1"}}),
        ("FROM ProcedurePlanDefinitionVersion", {"Id": "PLAN1", "IsActive": True})]
print(json.dumps({"done": True, "records": [row for name, row in rows if name in soql][:1]}))
"""


def _run_with_stub_sf(argv, cwd):
    """Run ``argv`` with the stub as the only program on PATH, so no real CLI or org is in reach."""
    with tempfile.TemporaryDirectory() as bindir:
        log, body, stub = (os.path.join(bindir, name) for name in ("calls", "stub.py", "sf"))
        with open(body, "w", encoding="utf-8") as fh:
            fh.write(f"LOG = {log!r}\n{_STUB_SF}")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(body)} "$@"\n')
        os.chmod(stub, 0o755)
        done = subprocess.run(argv, cwd=cwd, env={**os.environ, "PATH": bindir},
                              capture_output=True, text=True, timeout=60)
        calls = []
        if os.path.exists(log):
            with open(log, encoding="utf-8") as fh:
                calls = [json.loads(line) for line in fh]
    return done, calls


message = _active_disti_message("work shop")
printed = message.partition("`")[2].partition("`")[0]
argv = shlex.split(printed)
check("DISTI remedy: prints a python3 command", argv[:1], ["python3"])
check("DISTI remedy: names the org, the set and the version", argv[2:],
      ["--target-org", "work shop", "--expression-set", ins.DISTI_PRICING_APINAME,
       "--version", "Disti_V2", "--deactivate"])
check("DISTI remedy: says that procedure plans go off too", "procedure plan" in message, True)
if argv:
    with tempfile.TemporaryDirectory() as elsewhere:
        done, calls = _run_with_stub_sf([sys.executable, *argv[1:]], elsewhere)
    check("DISTI remedy: runs as printed, from any folder", done.returncode, 0)
    check("DISTI remedy: is a preview of that version", "Disti_V2" in done.stderr and "[preview]" in done.stderr, True)
    check("DISTI remedy: the preview switches the procedure plan off too",
          "[dry-run] PATCH" in done.stderr and "ProcedurePlanDefinitionVersion/PLAN1" in done.stderr, True)
    check("DISTI remedy: only reads, and only that org",
          {(c[c.index("-X") + 1], c[c.index("--target-org") + 1]) for c in calls}, {("GET", "work shop")})

sys.exit(harness.finish())
