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
- Fault injection (FAULTS): the script runs as its own process with a stub `sf` on PATH, one fault
  each in sf, the expected file, the receipt write, the clock or the output streams. Each exits 2
  with an unverified receipt, or with a message on stderr and no receipt file; a pass stays 0 and a
  mismatch 1, also when nothing reads their output.

The other cases run the real read_org against a patched subprocess.run. Run: `python tests/script_tools/test_verify_org_state.py`.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("vos", REPO / "scripts" / "verify_org_state.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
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


# Fault injection: the script as its own process, a stub sf on PATH, one fault per case.
ORG_ANSWER, GOOD_ANSWER = ORG.stdout, ok(match).stdout
WRONG_ANSWER = ok([dict(match[0], Description="OTHER")]).stdout
GOOD_TEXT = json.dumps(GOOD)
# Loads the script, applies a patch to it, and exits with main()'s code, or as Python does when
# main() raises.
DRIVER = """import importlib.util, sys
spec = importlib.util.spec_from_file_location("vos", sys.argv[1])
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
exec(sys.argv[2])
sys.exit(M.main(sys.argv[3:]))"""
CLOCK = """import datetime, itertools
calls = itertools.count(1)
class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        if next(calls) in BAD:
            raise OSError("the clock is broken")
        return super().now(tz)
M.dt = type("dt", (), {"datetime": Clock, "timezone": datetime.timezone})"""

# No file may grow past 300 bytes, so the receipt's write fails part way, as on a full disk.
SMALL_DISK = "import resource\nresource.setrlimit(resource.RLIMIT_FSIZE, (300, 300))"


def fault(answer=GOOD_ANSWER, rc=0, *, org=ORG_ANSWER, stub=None, sf=True, mode=0o755, expect=GOOD_TEXT,
          patch=None, receipts="r", env=None, broken=(), prepare=None):
    """Run the script once in its own folder. The stub sf prints `org` for the Organization query,
    else `answer` (text or bytes) and exits `rc`; `stub` replaces its whole body, `sf=False` leaves
    it out. `patch` is run on the loaded script. `broken` names output streams whose reader is gone.
    Returns (exit code, receipts read back, other files left in the receipt folder, stderr)."""
    box = pathlib.Path(tempfile.mkdtemp(dir=TMP))
    (box / "bin").mkdir()
    for name, body in (("org", org), ("answer", answer)):
        (box / name).write_bytes(body if isinstance(body, bytes) else body.encode())
    if sf:
        tool = box / "bin" / "sf"
        tool.write_text(stub or f'#!/bin/sh\ncase "$*" in *"FROM Organization"*) cat {box}/org; exit 0;; esac\n'
                                f"cat {box}/answer; echo 'sf notice' >&2; exit {rc}\n")
        tool.chmod(mode)
    if expect is not None:
        (box / "expect.json").write_bytes(expect if isinstance(expect, bytes) else expect.encode())
    if prepare:
        prepare(box)
    args = ["--target-org", "x", "--expect", "expect.json"] + (["--receipt-dir", receipts] if receipts else [])
    script = str(REPO / "scripts" / "verify_org_state.py")
    cmd = [sys.executable, script] + args if patch is None else [sys.executable, "-c", DRIVER, script, patch] + args
    streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    for name in broken:
        reader, streams[name] = os.pipe()
        os.close(reader)
    # /usr/bin and /bin are for the `cat` and `sleep` a stub calls. They may hold a real sf, so they
    # are left out where the stub can't run.
    environ = {k: v for k, v in os.environ.items() if k not in ("RLM_OUTPUT_ROOT", "PYTHONUNBUFFERED")}
    environ.update({"PATH": f"{box / 'bin'}:/usr/bin:/bin" if sf and mode & 0o100 else str(box / "bin")}, **(env or {}))
    try:
        proc = subprocess.run(cmd, cwd=box, env=environ, timeout=60, **streams)
    finally:
        for name in broken:
            os.close(streams[name])
    folder = box / (receipts or ".readback")
    left = sorted(folder.iterdir()) if folder.is_dir() and os.access(folder, os.R_OK) else []
    found, other = [], []
    for f in left:
        try:
            found.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:  # cut short, or not a receipt
            other.append(f.name)
    shutil.rmtree(box, ignore_errors=True)
    return proc.returncode, found, other, (proc.stderr or b"").decode()


def spec_text(**changes):
    """GOOD's check with `changes` applied, as an expected file's text."""
    return json.dumps({"checks": [dict(GOOD["checks"][0], **changes)]})


FAILED = json.dumps({"status": 1, "message": "INVALID_FIELD: no such column"})
# label: (what the receipt's reason must name, the fault). Each exits 2 with an unverified receipt.
WITH_RECEIPT = {
    "sf: not installed": ("can't run sf", dict(sf=False)),
    "sf: not executable": ("can't run sf", dict(mode=0o644)),
    "sf: exits nonzero with no output": ("sf notice", dict(answer="", rc=1)),
    "sf: exits 0 with no output": ("sf notice", dict(answer="")),
    "sf: reports a failure and exits nonzero": ("INVALID_FIELD", dict(answer=FAILED, rc=1)),
    "sf: reports a failure and exits 0": ("INVALID_FIELD", dict(answer=FAILED)),
    "sf: status 0 payload, then exits nonzero": ("sf exited 1", dict(rc=1)),
    "sf: status 0 payload, then killed by a signal": (
        "sf exited -9", dict(stub="#!/bin/sh\ncat answer\nkill -9 $$\n", answer=ORG_ANSWER)),
    "sf: payload without a status": ("sf notice", dict(answer='{"message": "", "result": {}}')),
    "sf: output is not JSON": ("Segmentation fault", dict(answer="Segmentation fault", stub="#!/bin/sh\ncat answer\n")),
    "sf: JSON cut short": ("sf notice", dict(answer=GOOD_ANSWER[:-20])),
    "sf: output is not UTF-8": ("not UTF-8", dict(answer=b"\xff\xfe" + GOOD_ANSWER.encode())),
    "sf: result is null": ("unexpected sf payload", dict(answer='{"status": 0, "result": null}')),
    "sf: result has no records": ("unexpected sf payload", dict(answer='{"status": 0, "result": {}}')),
    "sf: records is not a list": ("sf returned", dict(answer='{"status": 0, "result": {"records": {}}}')),
    "sf: a record is not an object": ("not an object", dict(answer=ok([5]).stdout)),
    "sf: fewer rows than totalSize": ("of 9 rows", dict(answer=GOOD_ANSWER.replace('"totalSize": 1', '"totalSize": 9'))),
    "sf: no answer in time": ("did not answer in 0.3s", dict(stub="#!/bin/sh\nexec sleep 20\n", patch="M._SF_TIMEOUT = 0.3")),
    "sf: the org Id query fails": ("INVALID_SESSION_ID", dict(org='{"status": 1, "message": "INVALID_SESSION_ID"}')),
    "sf: the org Id query finds nothing": ("could not read the org Id", dict(org=ok([]).stdout)),
    "expected file: missing": ("can't read expect.json", dict(expect=None)),
    "expected file: a folder": ("can't read expect.json", dict(expect=None, prepare=lambda box: (box / "expect.json").mkdir())),
    "expected file: no read permission": (
        "can't read expect.json", dict(prepare=lambda box: (box / "expect.json").chmod(0))),
    "expected file: empty": ("not UTF-8 JSON", dict(expect="")),
    "expected file: cut short": ("not UTF-8 JSON", dict(expect=GOOD_TEXT[:-5])),
    "expected file: not UTF-8": ("not UTF-8 JSON", dict(expect=GOOD_TEXT.encode("utf-16"))),
    "expected file: UTF-8 with a byte order mark": ("not UTF-8 JSON", dict(expect=b"\xef\xbb\xbf" + GOOD_TEXT.encode())),
    "expected file: not an object": ("`checks`", dict(expect="[]")),
    "expected file: nested past the parser's limit": ("RecursionError", dict(expect="[" * 200000)),
    "expected file: an operator as a field value": ("is not text", dict(expect=spec_text(fields={"UnitPrice": {">": 5}}))),
    "expected file: an operator as a match value": ("is not text", dict(expect=spec_text(match={"Name": {"like": "a%"}}))),
    "expected file: an operator in a match key": ("not a field path", dict(expect=spec_text(match={"UnitPrice >": 5}))),
    "expected file: an unknown key in a check": ("'operator'", dict(expect=spec_text(operator="!="))),
    "expected file: a mistyped org_id": ("'orgid'", dict(expect=json.dumps(dict(GOOD, orgid="00D000000000009")))),
    "expected file: an unknown key in wait": ("'timeout'", dict(expect=json.dumps(dict(GOOD, wait={"timeout": 5})))),
    "expected file: a label that is not text": ("`label`", dict(expect=json.dumps(dict(GOOD, label=float("nan"))))),
    "expected file: a key given twice": (
        "'fields' twice", dict(expect=GOOD_TEXT.replace('"fields"', '"fields": {"Description": "OTHER"}, "fields"'))),
    "expected file: a value past double precision": ("2^53", dict(expect=spec_text(fields={"N": 2 ** 53}))),
    "expected file: a lone surrogate": ("lone surrogate", dict(expect=spec_text(fields={"Description": "\ud800"}))),
    "expected file: a NUL in a match value": ("null byte", dict(expect=spec_text(match={"Name": "a\0"}))),
    "clock: fails at the start": ("the clock is broken", dict(patch="BAD = {1}\n" + CLOCK)),
    "clock: fails at the end": ("the clock is broken", dict(patch="BAD = {2}\n" + CLOCK)),
    "clock: fails at the end of a mismatch": ("the clock is broken", dict(answer=WRONG_ANSWER, patch="BAD = {2}\n" + CLOCK)),
    "clock: always fails": ("the clock is broken", dict(patch="BAD = range(99)\n" + CLOCK)),
    "clock: the poll timer fails": (
        "no timer", dict(patch="def bad():\n    raise OSError('no timer')\nM.verify.__kwdefaults__['clock'] = bad")),
    "clock: the poll sleep fails": (
        "OverflowError", dict(answer=WRONG_ANSWER, expect=json.dumps(dict(GOOD, wait={"timeout_seconds": 1e300, "poll_seconds": 1e300})))),
    "output: stderr has no reader": ("can't read expect.json", dict(expect=None, broken=("stderr",))),
    "output: neither stream has a reader": ("can't read expect.json", dict(expect=None, broken=("stdout", "stderr"))),
}
# label: (what stderr must name, the fault). Each exits 2 and leaves no file in the receipt folder.
NO_RECEIPT = {
    "receipt: the folder is a file": ("File exists", dict(prepare=lambda box: (box / "r").write_text(""))),
    "receipt: the folder is not writable": (
        "Permission denied", dict(prepare=lambda box: (box / "r").mkdir(mode=0o555))),
    "receipt: the disk fails part way": ("File too large", dict(patch=SMALL_DISK)),
    "receipt: the disk fails part way on a mismatch": ("File too large", dict(answer=WRONG_ANSWER, patch=SMALL_DISK)),
    "receipt: the rename fails": ("disk error", dict(
        patch="def bad(*_a):\n    raise OSError(5, 'disk error')\nM.os.replace = bad")),
    "receipt: text that can't be encoded": ("UnicodeEncodeError", dict(
        patch="real = M.json.dumps\nM.json.dumps = lambda o, **k: real(o, **k) + '\\ud800'")),
    "receipt: a value JSON can't hold": ("TypeError", dict(patch="M.org_id = lambda _t: b'00D'")),
    "receipt: RLM_OUTPUT_ROOT names an unknown home": (
        "home directory", dict(receipts=None, env={"RLM_OUTPUT_ROOT": "~no-such-user-here/out"})),
    "receipt: an interrupt during the write": ("KeyboardInterrupt", dict(
        patch="def bad(*_a):\n    raise KeyboardInterrupt\nM.os.replace = bad")),
}
# label: (exit code, verdict, the run). The faults here must not change the verdict.
KEPT = {
    "a pass": (0, "verified", {}),
    "a mismatch": (1, "mismatch", dict(answer=WRONG_ANSWER)),
    "a pass, stdout with no reader": (0, "verified", dict(broken=("stdout",))),
    "a pass, unbuffered stdout with no reader": (0, "verified", dict(broken=("stdout",), env={"PYTHONUNBUFFERED": "1"})),
    "a mismatch, stdout with no reader": (1, "mismatch", dict(answer=WRONG_ANSWER, broken=("stdout",))),
}
if os.geteuid() == 0:  # root ignores file permissions, so these two inject no fault
    del WITH_RECEIPT["expected file: no read permission"], NO_RECEIPT["receipt: the folder is not writable"]

FAULTS = {**WITH_RECEIPT, **NO_RECEIPT, **{k: (None, v[2]) for k, v in KEPT.items()}}
with ThreadPoolExecutor(8) as pool:
    outcome = dict(zip(FAULTS, pool.map(lambda case: fault(**case[1]), FAULTS.values())))
for label, (names, _case) in WITH_RECEIPT.items():
    code, found, extra, err = outcome[label]
    rec = found[0] if len(found) == 1 else {}
    check(f"{label}: exit 2, one unverified receipt", (code, len(found), rec.get("verdict"), rec.get("exit_code"), extra),
          (2, 1, M.UNVERIFIED, 2, []))
    check(f"{label}: the receipt's reason names it", names in str(rec.get("reason")) or rec.get("reason"), True)
    if "stderr" not in _case.get("broken", ()):
        check(f"{label}: so does stderr, with no traceback", (names in err, "Traceback" in err), (True, False))
for label, (names, _case) in NO_RECEIPT.items():
    code, found, extra, err = outcome[label]
    check(f"{label}: exit 2, nothing left behind", (code, found, extra), (2, [], []))
    check(f"{label}: stderr says why, with no traceback", (names in err and "could not write the receipt" in err, "Traceback" in err), (True, False))
for label, (want, verdict, _case) in KEPT.items():
    code, found, extra, _err = outcome[label]
    check(f"{label}: exit {want}", (code, [r["verdict"] for r in found], extra), (want, [verdict], []))
rec = (outcome["clock: always fails"][1] or [{}])[0]
check("with no clock the receipt holds no times", (rec.get("started_at", ""), rec.get("finished_at", "")), (None, None))

sys.exit(harness.finish())
