#!/usr/bin/env python3
"""Offline tests for scripts/verify_org_state.py.

- same: text exact (no trimming), numbers numerically, booleans only equal booleans, null only null.
- build_query: equality filters joined with AND, quotes escaped, booleans and null as SOQL
  literals, LIMIT count+1, Id selected once.
- parse_spec: rejects non-UTF-8 bytes, a missing `checks`, an empty `match`, a bad API name or
  path, a `count` of 0 with fields, `fields` empty with a count, a non-scalar value, negative,
  NaN, infinite or zero-poll waits, a malformed `org_id`.
- get_path: a null relationship reads as None; a key the record lacks (wrong case) is untrusted.
- main exit codes and receipts: 0 verified, 1 a differing value, too few or too many records, 2 an
  unreadable or invalid expected file, a wrong-case field key, another org than `org_id`, missing
  `sf`, a failed query, non-JSON output, a row count that disagrees with totalSize, an unexpected
  exception. Text around sf's JSON is tolerated. Every run writes a receipt with the verdict, the
  expected file's sha256 and the org Id when read; `--target-org` reaches every sf call.
- An sf that printed a good answer and then exited nonzero is unverified.
- Lone surrogates in expected text are untrusted with a readable receipt; an untrusted run keeps the
  checks that finished and the number of the one that failed.
- verify: polls until a match, takes its last read at the timeout, and caps a sleep at the time left.

The real read_org runs against a patched subprocess.run. Run: `python tests/test_verify_org_state.py`.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vos", REPO / "scripts" / "verify_org_state.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("verify org state")
check = harness.equal

# same
check("text exact", (M.same("a", "a"), M.same("a", "a "), M.same("1", 1)), (True, False, False))
check("numbers numerically", (M.same(5, 5.0), M.same(5, "5"), M.same(1, True)), (True, False, False))
check("integers below 2^53 exact", (M.same(9007199254740991, 9007199254740991), M.same(9007199254740990, 9007199254740991)), (True, False))
check("match literals", (M._literal(1e16), M._literal(1e-05), M._literal(9007199254740993), M._literal(12.5)),
      ("10000000000000000", "0.00001", "9007199254740993", "12.5"))
check("decimals by value", (M.same(12.5, 12.50), M.same(0.1, 0.1), M.same(0.3, 0.1 + 0.2), M.same(100, 100.0)), (True, True, False, True))
check("booleans", (M.same(True, True), M.same(False, 0), M.same(True, "true")), (True, False, False))
check("null", (M.same(None, None), M.same(None, ""), M.same("", None)), (True, False, False))

# build_query
q = M.build_query({"sobject": "Product2", "match": {"Name": "O'Brien", "IsActive": True,
                                                     "Family": None},
                   "count": 1, "fields": {"Description": "x", "Id": "01t"}})
check("query", q, "SELECT Id, Description FROM Product2 WHERE Name = 'O\\'Brien' AND "
                  "IsActive = TRUE AND Family = null ORDER BY Id LIMIT 2")

TMP = pathlib.Path(tempfile.mkdtemp())
GOOD = {"label": "probe 001/desc", "checks": [{"sobject": "Product2", "match": {"Name": "PROBE-001"},
                                               "fields": {"Description": "EXPECTED"}}]}


def write(name, data):
    path = TMP / name
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


def spec_error(data) -> bool:
    try:
        M.parse_spec(write("s.json", data).read_bytes())
    except M.Untrusted:
        return True
    return False


check("good spec loads", spec_error(GOOD), False)
check("defaults count 1 and no wait",
      (lambda s: (s["checks"][0]["count"], s["wait"]["timeout_seconds"]))(M.parse_spec(write("d.json", GOOD).read_bytes())),
      (1, 0))
bad = {
    "not JSON": "{",
    "no checks": {"checks": []},
    "empty match": {"checks": [{"sobject": "Product2", "match": {}, "fields": {"A": "b"}}]},
    "bad sobject": {"checks": [{"sobject": "Product2 x", "match": {"Name": "a"}, "fields": {"A": "b"}}]},
    "bad match key": {"checks": [{"sobject": "Product2", "match": {"Name = 'a' OR Id": "a"},
                                  "fields": {"A": "b"}}]},
    "bad field": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A,B": "b"}}]},
    "count 0 with fields": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "count": 0,
                                        "fields": {"A": "b"}}]},
    "count without fields": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}}]},
    "bool count": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "count": True,
                               "fields": {"A": "b"}}]},
    "list value": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": [1]}}]},
    "list match": {"checks": [{"sobject": "Product2", "match": {"Name": ["a"]}, "fields": {"A": "b"}}]},
    "negative wait": dict(GOOD, wait={"timeout_seconds": -1}),
    "zero poll": dict(GOOD, wait={"timeout_seconds": 30, "poll_seconds": 0}),
    "NaN poll": '{"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": "b"}}], '
                '"wait": {"timeout_seconds": 5, "poll_seconds": NaN}}',
    "infinite timeout": '{"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": "b"}}], '
                        '"wait": {"timeout_seconds": Infinity}}',
    "malformed org_id": dict(GOOD, org_id="00Dxyz"),
    "field integer 2^53": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": 9007199254740992}}]},
    "field float 2^53": {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": -9.007199254740992e15}}]},
    "decimal past double digits": '{"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": 1234567890123456.78}}]}',
    "NaN field": '{"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "fields": {"A": NaN}}]}',
    "Infinity match": '{"checks": [{"sobject": "Product2", "match": {"N": Infinity}, "fields": {"A": "b"}}]}',
}
for label, data in bad.items():
    check(f"rejects {label}", spec_error(data), True)
check("large match values and short decimals load",
      spec_error('{"checks": [{"sobject": "Product2", "match": {"N": 9007199254740993, "M": 1e16},'
                 ' "fields": {"A": 9007199254740991, "B": 12.50, "C": 0.1}}]}'), False)
check("count 0 without fields loads",
      spec_error({"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "count": 0}]}), False)


try:
    M.parse_spec(b"\xff\xfe{")
    check("rejects non-UTF-8 bytes", False, True)
except M.Untrusted:
    check("rejects non-UTF-8 bytes", True, True)

# get_path
check("null relationship reads as None", M.get_path({"Pricebook2": None}, "Pricebook2.Name"), None)
check("present null reads as None", M.get_path({"Description": None}, "Description"), None)
try:
    M.get_path({"Description": "x"}, "description")
    check("wrong-case key is untrusted", False, True)
except M.Untrusted:
    check("wrong-case key is untrusted", True, True)


class Result:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def ok(records):
    return Result(json.dumps({"status": 0, "result": {"totalSize": len(records), "records": records}}))


ORG = ok([{"Id": "00D000000000001EAA"}])
TARGETS = []


def run(expect_path, product_records=None, sf=None):
    """main() with subprocess.run faked: the Organization query returns ORG; others return
    `product_records`, or `sf` (an exception to raise or a Result) when given.
    Returns (exit code, receipt dict or None, stdout, receipt files)."""
    saved = M.subprocess.run

    def fake(cmd, **_k):
        query = cmd[cmd.index("--query") + 1]
        TARGETS.append(cmd[cmd.index("--target-org") + 1])
        if isinstance(sf, Exception):
            raise sf
        if sf is not None:
            return sf
        return ORG if "FROM Organization" in query else ok(product_records or [])

    receipts = pathlib.Path(tempfile.mkdtemp())
    M.subprocess.run = fake
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = M.main(["--target-org", "x", "--expect", str(expect_path),
                           "--receipt-dir", str(receipts)])
    finally:
        M.subprocess.run = saved
    files = list(receipts.glob("*.json"))
    receipt = json.loads(files[0].read_text()) if len(files) == 1 else None
    return code, receipt, out.getvalue(), files


good = write("good.json", GOOD)
match = [{"attributes": {}, "Id": "01t000000000001AAA", "Description": "EXPECTED"}]
code, rec, out, files = run(good, match)
check("match exits 0", code, 0)
check("receipt verdict verified", rec["verdict"], "verified")
check("receipt sha256 is the file's", rec["expected_sha256"],
      hashlib.sha256(good.read_bytes()).hexdigest())
check("receipt org Id", rec["org_id"], "00D000000000001EAA")
check("receipt records hold only the checked fields",
      rec["checks"][0]["records"], [{"Id": "01t000000000001AAA", "Description": "EXPECTED"}])
check("receipt file named by the label", files[0].name.endswith("-probe-001-desc.json"), True)
check("--target-org reaches every sf call", set(TARGETS), {"x"})
check("the org Id it ran against may be pinned", run(write("pin.json", dict(GOOD, org_id="00D000000000001")), match)[0], 0)
code, rec, _o, _f = run(write("other.json", dict(GOOD, org_id="00D000000000009EAA")), match)
check("another org than org_id exits 2", (code, rec["verdict"]), (2, M.UNVERIFIED))
code, rec, _o, _f = run(write("case.json", {"checks": [{"sobject": "Product2", "match": {"Name": "PROBE-001"},
                                                        "fields": {"description": None}}]}), match)
check("a wrong-case field key with a null expectation exits 2, not 0", (code, rec["verdict"]),
      (2, M.UNVERIFIED))
noisy = Result("Warning: update available\n" + ok(match).stdout + "\nWarning: trailing")
check("text around sf's JSON is tolerated", run(good, sf=noisy)[0], 0)


code, rec, out, _f = run(good, [dict(match[0], Description="TRAPPED")])
check("differing value exits 1", code, 1)
check("mismatch named", rec["checks"][0]["mismatches"],
      [{"Id": "01t000000000001AAA", "field": "Description", "expected": "EXPECTED",
        "observed": "TRAPPED"}])
check("and printed", "expected 'EXPECTED', observed 'TRAPPED'" in out, True)
check("no record exits 1", run(good, [])[0], 1)
code, rec, _o, _f = run(good, match + [dict(match[0], Id="01t000000000002AAA")])
check("an extra record exits 1", code, 1)
check("and says so", rec["checks"][0]["problems"], ["expected 1 record(s), found 2 or more"])

delete = write("delete.json", {"checks": [{"sobject": "Product2", "match": {"Name": "a"}, "count": 0}]})
check("delete verified when none found", run(delete, [])[0], 0)
check("delete fails when one is left", run(delete, match)[0], 1)

rel = write("rel.json", {"checks": [{"sobject": "PricebookEntry",
                                     "match": {"Product2.StockKeepingUnit": "QB-API"},
                                     "fields": {"Pricebook2.Name": "Standard", "UnitPrice": 10}}]})
check("relationship path and number compare",
      run(rel, [{"Id": "01u", "Pricebook2": {"Name": "Standard"}, "UnitPrice": 10.0}])[0], 0)
check("an empty relationship reads as null, not a match",
      run(rel, [{"Id": "01u", "Pricebook2": None, "UnitPrice": 10.0}])[0], 1)

for label, path, sf in (
        ("missing expected file", TMP / "nope.json", None),
        ("invalid expected file", write("inv.json", {"checks": []}), None),
        ("missing sf", good, FileNotFoundError("sf")),
        ("failed query", good, Result(json.dumps({"status": 1, "message": "INVALID_FIELD"}), "", 1)),
        ("non-JSON output", good, Result("boom", "", 1)),
        ("row count unlike totalSize", good,
         Result(json.dumps({"status": 0, "result": {"totalSize": 5, "records": [{"Id": "00D1"}]}}))),
        ("unexpected exception", good, RuntimeError("bug"))):
    code, rec, _o, _f = run(path, match, sf)
    check(f"{label} exits 2", code, 2)
    check(f"{label} receipt is unverified", rec["verdict"], M.UNVERIFIED)
check("a failed query's cause is in the receipt",
      "INVALID_FIELD" in run(good, sf=Result(json.dumps({"status": 1, "message": "INVALID_FIELD"}),
                                             "", 1))[1]["reason"], True)

saved = M.subprocess.run
M.subprocess.run = lambda *_a, **_k: ORG
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    blocked = M.main(["--target-org", "x", "--expect", str(good),
                      "--receipt-dir", str(good / "not-a-dir")])
M.subprocess.run = saved
check("unwritable receipt dir exits 2", blocked, 2)


sur = write("sur.json", dict(GOOD, checks=[dict(GOOD["checks"][0], fields={"Description": "\ud800"})]))
code, rec, _o, _f = run(sur, match)
check("a lone surrogate in an expected value is untrusted, with a readable receipt", (code, rec["verdict"]), (2, M.UNVERIFIED))
mat = write("sur-match.json", {"checks": [{"sobject": "Product2", "match": {"Name": "\udc80"}, "fields": {"Description": "x"}}]})
check("a lone surrogate in a match value is untrusted", run(mat, match)[0], 2)

two = write("two.json", {"checks": [GOOD["checks"][0], dict(GOOD["checks"][0], fields={"description": None})]})
code, rec, _o, _f = run(two, match)
check("an untrusted later check keeps the earlier one's result in the receipt",
      (code, rec["verdict"], len(rec["checks"]), rec["checks"][0]["passed"], rec["failed_check"]),
      (2, M.UNVERIFIED, 1, True, 2))


class Interrupt(Result):
    """A fake sf answer that raises when the check query is read, after the org Id was."""
    def __init__(self):
        super().__init__("")
    def __getattribute__(self, name):
        raise KeyboardInterrupt()


_run_org = M.org_id
M.org_id = lambda _t: "00D000000000001EAA"
try:
    code, rec, _o, _f = run(good, sf=Interrupt())
finally:
    M.org_id = _run_org
check("an interrupt leaves an unverified receipt naming the check", (code, rec["verdict"], rec["failed_check"]),
      (2, M.UNVERIFIED, 1))

good_json = ok(match).stdout
code, rec, _o, _f = run(good, sf=Result(good_json, "", 1))
check("matching JSON from an sf that exited nonzero is untrusted", (code, rec["verdict"]), (2, M.UNVERIFIED))

# verify polling
def poll(answers, timeout, poll_s=10):
    """verify() with run_check answering from `answers` in turn, and a fake clock."""
    now = [0.0]
    saved_rc = M.run_check
    seq = iter(answers)
    M.run_check = lambda _t, _c: {"passed": next(seq)}
    try:
        spec = {"checks": [{}], "wait": {"timeout_seconds": timeout, "poll_seconds": poll_s}}
        results, attempts = M.verify("x", spec, sleep=lambda s: now.__setitem__(0, now[0] + s),
                                     clock=lambda: now[0])
    finally:
        M.run_check = saved_rc
    return results[0]["passed"], attempts


check("no wait reads once", poll([False, True], 0), (False, 1))
check("polls until a match", poll([False, False, True], 60), (True, 3))
check("last read at the timeout", poll([False] * 10, 25), (False, 4))
check("poll longer than the timeout still reads at the timeout", poll([False, True], 5, 10), (True, 2))

sys.exit(harness.finish())
