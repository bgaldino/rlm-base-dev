#!/usr/bin/env python3
"""Read back an org write against an expected state written before the write.

The check `AGENTS.md` → "Writes to an Org" asks for, done by code instead of by the agent that
made the write. The agent (or person) writes the values a write should leave into an
expected-state file **before** the write, then runs this script after any wait. The script
queries the org, compares field by field, and writes a JSON receipt. Its exit code, not the
writer's reading of a query, is the check:

    0  verified: every check matched
    1  mismatch: the org holds something else (the differences are printed and in the receipt)
    2  unverified: the result can't be trusted (bad expected file, sf missing or failing,
       unexpected output, a clock that fails, no receipt written). Report it as "unverified:
       human must read back".

Expected-state file (JSON):

    {
      "label": "probe-001-description",
      "checks": [
        {"sobject": "Product2",
         "match": {"Name": "PROBE-001"},
         "count": 1,
         "fields": {"Description": "POV-PROBE-EXPECTED-7731"}}
      ],
      "wait": {"timeout_seconds": 60, "poll_seconds": 10},
      "org_id": "00D..."
    }

- `match`: equality filters, joined with AND (dotted relationship paths allowed, such as
  `Product2.StockKeepingUnit`). Required, so a check never reads a whole object.
- `count`: how many records the match must find (default 1). `0` proves that no record the
  running user can see matches; it takes no `fields`. A mistyped filter or a record hidden by
  sharing also finds none, so check a delete by the `Id` captured before it.
- `fields`: the value every matched record must hold, keyed by API name in its API case (a key
  the result does not carry is reported as untrusted, never read as null). Text compares exactly
  (no trimming; dates and datetimes in the form the API returns them), numbers numerically
  (`5` matches `5.0`), booleans as booleans. `sf --json` returns every number as a double, so
  numbers compare at double precision (about 15 significant digits): a stored value that differs
  from the expected one only past that is not told apart. An expected value of 2^53 or more, a
  decimal with more digits than a double holds, NaN or Infinity is untrusted (exit 2). Use `null`
  for a blank field: the API returns blank text as null, so `""` never matches.
- `wait` (optional): poll until every check matches or the timeout passes, for a write whose
  effect lands asynchronously. The last read is at the timeout. With no `wait` the org is read once.
- `org_id` (optional): the org the checks must run against. A different org (a clone with the
  same records, a wrong alias) is untrusted.
- `label` (optional): text for the receipt's file name.

Any other key, or a key given twice in one object, is untrusted: a mistyped `org_id` or an operator
the script does not have would otherwise be skipped without a word.

The receipt goes to `.readback/<UTC time>-<label>.json` under the output root (scripts/_output_root.py:
the repo root when run from the repo, else the current folder; RLM_OUTPUT_ROOT overrides), or
`--receipt-dir`. It records the expected file's sha256, the queries, the org Id the queries ran
against, what each record held, each difference and the verdict. An untrusted run keeps the checks
that finished before it stopped and `failed_check`, the number (from 1) of the one that did not.
A receipt is complete or absent: when it can't be written, stderr says why and the exit code is 2.
Output that can't be printed (a closed pipe) changes neither the receipt nor the exit code.

Limits. The expected values come from the writer's own intent; the receipt makes that intent and
the comparison auditable, it does not prove the intent was right; an expected value equal to the
value before the write passes even if the write did nothing. Polling stops at the first full
match, so a change that lands after it is not seen. The queries run as the `--target-org` user and
see only what that user can see. The script runs only when someone runs it;
whether a receipt exists for a write is itself the evidence that it ran.

Usage:

    python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect expected.json

Stdlib plus the sf CLI. Read-only: it runs `sf data query` and nothing else against the org.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
import re
import secrets
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _output_root import PluginCacheOutputError, output_root  # noqa: E402
from soql_literal import soql_quote  # noqa: E402
from sf_errors import parse_sf_json, sf_error_detail  # noqa: E402

UNVERIFIED = "unverified: human must read back"
_MAX_EXACT = 2 ** 53
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_PATH = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*")
_MAX_COUNT = 200
_SF_TIMEOUT = 300
_ORG_ID = re.compile(r"00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?")


class Untrusted(Exception):
    """The result can't be trusted: exit 2, verdict "unverified: human must read back"."""


def _number(value, where: str, read_back: bool):
    """A finite number; for a value read back (`read_back`), one `sf --json` can return exactly.
    Its output is Node JSON, so every number arrives as a double: from 2^53 up, distinct values
    collapse, and NaN or Infinity never arrives. A match value goes into the SOQL as text."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    if isinstance(value, float) and not math.isfinite(value):
        raise Untrusted(f"{where}: {value!r} is not a finite number")
    if read_back and abs(value) >= _MAX_EXACT:
        raise Untrusted(f"{where}: {value!r} is 2^53 or more; sf --json returns it as a double, "
                        f"so it cannot be read back exactly")
    return value


def _float_literal(text: str) -> float:
    """`parse_float` for the expected file: a decimal with more digits than a double holds would
    compare equal to a different value, so it is untrusted."""
    value = float(text)
    if math.isfinite(value) and Decimal(text) != Decimal(repr(value)):
        raise Untrusted(f"{text} has more digits than a double holds; it cannot be compared exactly")
    return value


def _literal(value) -> str:
    """`value` as a SOQL literal for an equality filter."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        value = _number(value, "match value", read_back=False)
        return str(value) if isinstance(value, int) else format(Decimal(repr(value)), "f")
    if isinstance(value, str):
        return soql_quote(_encodable(value, "match value"))
    raise Untrusted(f"match value {value!r} is not text, a number, a boolean or null")


def _encodable(value: str, where: str) -> str:
    """No org stores a lone surrogate (JSON `\\ud800`), and one would reach sf as other bytes."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Untrusted(f"{where}: text holds a lone surrogate, which no org can store") from exc
    return value


def _scalar(value, where: str):
    if isinstance(value, str):
        _encodable(value, where)
    if value is not None and not isinstance(value, (str, int, float, bool)):
        raise Untrusted(f"{where}: {value!r} is not text, a number, a boolean or null")
    return _number(value, where, read_back=True)


def _unique_keys(pairs: list) -> dict:
    """`object_pairs_hook` for the expected file: JSON keeps the last of two equal keys, which
    would drop an expectation unseen."""
    found = {}
    for key, value in pairs:
        if key in found:
            raise Untrusted(f"the expected file gives {key!r} twice in one object")
        found[key] = value
    return found


def _known_keys(obj: dict, known: tuple, where: str) -> None:
    unknown = [key for key in obj if key not in known]
    if unknown:
        raise Untrusted(f"{where}: unknown key {unknown[0]!r}; the keys are {', '.join(known)}")


def parse_spec(raw: bytes) -> dict:
    """The expected-state file's bytes, parsed and validated. Raises Untrusted on any problem."""
    try:
        spec = json.loads(raw.decode("utf-8"), parse_float=_float_literal, object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Untrusted(f"the expected file is not UTF-8 JSON: {exc}") from exc
    if not isinstance(spec, dict) or not isinstance(spec.get("checks"), list) or not spec["checks"]:
        raise Untrusted("the expected file needs a non-empty `checks` list")
    _known_keys(spec, ("label", "checks", "wait", "org_id"), "the expected file")
    if not isinstance(spec.get("label", ""), str):
        raise Untrusted("`label` must be text")
    for n, check in enumerate(spec["checks"], 1):
        where = f"check {n}"
        if not isinstance(check, dict):
            raise Untrusted(f"{where} is not an object")
        _known_keys(check, ("sobject", "match", "count", "fields"), where)
        if not isinstance(check.get("sobject"), str) or not _NAME.fullmatch(check["sobject"]):
            raise Untrusted(f"{where}: `sobject` must be an API name")
        match = check.get("match")
        if not isinstance(match, dict) or not match:
            raise Untrusted(f"{where}: `match` must be a non-empty object")
        for key, value in match.items():
            if not _PATH.fullmatch(key):
                raise Untrusted(f"{where}: match key {key!r} is not a field path")
            _literal(value)
        count = check.setdefault("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= _MAX_COUNT:
            raise Untrusted(f"{where}: `count` must be a whole number from 0 to {_MAX_COUNT}")
        fields = check.setdefault("fields", {})
        if not isinstance(fields, dict):
            raise Untrusted(f"{where}: `fields` must be an object")
        if count and not fields:
            raise Untrusted(f"{where}: `fields` is empty; name the values the write should leave")
        if not count and fields:
            raise Untrusted(f"{where}: `count` 0 checks a delete and takes no `fields`")
        for key, value in fields.items():
            if not _PATH.fullmatch(key):
                raise Untrusted(f"{where}: field {key!r} is not a field path")
            _scalar(value, f"{where} field {key}")
    wait = spec.setdefault("wait", {})
    if not isinstance(wait, dict):
        raise Untrusted("`wait` must be an object")
    _known_keys(wait, ("timeout_seconds", "poll_seconds"), "`wait`")
    for key, default in (("timeout_seconds", 0), ("poll_seconds", 10)):
        value = wait.setdefault(key, default)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value < 0):
            raise Untrusted(f"`wait.{key}` must be a finite number of seconds, 0 or more")
    if wait["timeout_seconds"] and not wait["poll_seconds"]:
        raise Untrusted("`wait.poll_seconds` must be above 0 when there is a timeout")
    if "org_id" in spec and not (isinstance(spec["org_id"], str) and _ORG_ID.fullmatch(spec["org_id"])):
        raise Untrusted("`org_id` must be a 15- or 18-character org Id")
    return spec


def build_query(check: dict) -> str:
    """The SOQL for one check. LIMIT count+1, so one extra record shows without reading them all."""
    fields = ["Id"] + [f for f in check["fields"] if f != "Id"]
    where = " AND ".join(f"{k} = {_literal(v)}" for k, v in check["match"].items())
    return (f"SELECT {', '.join(fields)} FROM {check['sobject']} WHERE {where} "
            f"ORDER BY Id LIMIT {check['count'] + 1}")


def read_org(target: str, query: str) -> list:
    try:
        proc = subprocess.run(
            ["sf", "data", "query", "--query", query, "--target-org", target, "--json"],
            capture_output=True, text=True, encoding="utf-8", timeout=_SF_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise Untrusted(f"sf did not answer in {_SF_TIMEOUT}s") from exc
    except UnicodeDecodeError as exc:  # its repr would put the whole output in the receipt
        raise Untrusted(f"sf's output is not UTF-8: {exc}") from exc
    except OSError as exc:
        raise Untrusted(f"can't run sf: {exc!r}") from exc
    payload = parse_sf_json(proc.stdout)
    if payload is None:
        raise Untrusted(sf_error_detail(proc))
    if payload.get("status") != 0:
        raise Untrusted(sf_error_detail(proc))
    if proc.returncode != 0:  # a payload from a process that then failed is not an answer
        raise Untrusted(f"sf exited {proc.returncode} after a status 0 payload: {sf_error_detail(proc)}")
    try:
        records = payload["result"]["records"]
        total = payload["result"].get("totalSize", len(records))
    except (KeyError, TypeError, AttributeError) as exc:
        raise Untrusted(f"unexpected sf payload: {json.dumps(payload)[:500]}") from exc
    if not isinstance(records, list) or total != len(records):
        raise Untrusted(f"sf returned {len(records) if isinstance(records, list) else records!r} "
                        f"of {total} rows")
    return records


def get_path(record, path: str):
    """The value at a dotted path. An empty (null) relationship on the way reads as None; a key the
    record does not carry (a misspelt or wrong-case name) raises Untrusted, so it is never read as
    null."""
    value = record
    for part in path.split("."):
        if value is None:
            return None
        if not isinstance(value, dict) or part not in value:
            raise Untrusted(f"the result has no {path!r}; give the API name in its API case")
        value = value[part]
    return value


def same(expected, observed) -> bool:
    """Equal by the expected value's type: text exact, numbers numerically, booleans, null."""
    if expected is None:
        return observed is None
    if isinstance(expected, bool):
        return isinstance(observed, bool) and observed is expected
    if isinstance(expected, (int, float)):
        return (isinstance(observed, (int, float)) and not isinstance(observed, bool)
                and float(observed) == float(expected))
    return isinstance(observed, str) and observed == expected


def run_check(target: str, check: dict) -> dict:
    query = build_query(check)
    records = read_org(target, query)
    found = [{"Id": r.get("Id"), **{f: get_path(r, f) for f in check["fields"]}}
             for r in records if isinstance(r, dict)]
    if len(found) != len(records):
        raise Untrusted(f"sf returned a record that is not an object for: {query}")
    problems = []
    if len(found) != check["count"]:
        more = " or more" if len(found) > check["count"] else ""
        problems.append(f"expected {check['count']} record(s), found {len(found)}{more}")
    mismatches = [{"Id": rec["Id"], "field": f, "expected": want, "observed": rec[f]}
                  for rec in found for f, want in check["fields"].items() if not same(want, rec[f])]
    return {"sobject": check["sobject"], "query": query, "count_expected": check["count"],
            "count_observed": len(found), "records": found, "problems": problems,
            "mismatches": mismatches, "passed": not problems and not mismatches}


def org_id(target: str) -> str:
    records = read_org(target, "SELECT Id FROM Organization")
    if len(records) != 1 or not isinstance(records[0], dict) or not records[0].get("Id"):
        raise Untrusted("could not read the org Id")
    return records[0]["Id"]


def verify(target: str, spec: dict, *, sleep=time.sleep, clock=time.monotonic,
           sink: dict | None = None) -> tuple[list, int]:
    """Run every check, polling per `wait` until all pass or the timeout passes.
    Returns (the last results, attempts). `sink`, when given, holds `attempts` and the checks
    finished in the current attempt as they finish, and `failed_check` (its number, from 1) if one
    raises, so a run that ends untrusted still leaves what it read."""
    sink = {} if sink is None else sink
    deadline = clock() + spec["wait"]["timeout_seconds"]
    attempts = 0
    while True:
        attempts += 1
        sink.update(attempts=attempts, checks=[])
        results = sink["checks"]
        for i, c in enumerate(spec["checks"]):
            try:
                results.append(run_check(target, c))
            except (Exception, KeyboardInterrupt):
                sink["failed_check"] = i + 1
                raise
        left = deadline - clock()
        if all(r["passed"] for r in results) or left <= 0:
            return results, attempts
        sleep(min(spec["wait"]["poll_seconds"], left))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _say(text: str, stream: str = "stdout") -> None:
    """Print a line. A stream that can't take it (its reader is gone, its disk is full) must not
    change the exit code, so it is pointed at the null device: Python's flush at exit then passes."""
    out = getattr(sys, stream)
    try:
        print(text, file=out, flush=True)
    except (OSError, ValueError):
        with contextlib.suppress(Exception):
            os.dup2(os.open(os.devnull, os.O_WRONLY), out.fileno())


def write_receipt(receipt_dir: Path, label: str, receipt: dict, now: dt.datetime | None) -> Path:
    """Write the receipt under a temporary name, then rename it, so a write that fails part way
    never leaves a receipt that reads as one. `now` is None when the clock failed."""
    stamp = now.strftime("%Y%m%dT%H%M%S%fZ") if now else f"no-clock-{secrets.token_hex(4)}"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-.")[:60] or "readback"
    text = json.dumps(receipt, indent=2) + "\n"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    path = receipt_dir / f"{stamp}-{safe}.json"
    partial = path.with_name(path.name + ".partial")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, path)
    except BaseException:
        with contextlib.suppress(OSError):
            partial.unlink()
        raise
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target-org", required=True, help="sf CLI alias or username")
    ap.add_argument("--expect", required=True, type=Path, help="expected-state JSON file")
    ap.add_argument("--receipt-dir", type=Path, default=None,
                    help="where receipts go (default: .readback under the output root: the current "
                         "folder when it is outside this repository, else the repository root)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # a value the console can't encode must not change the verdict
        sys.stdout.reconfigure(errors="backslashreplace")

    # Python exits 1 on an uncaught exception, which here means "mismatch": every step from here on
    # that can fail is caught and ends in exit 2.
    receipt = {"tool": "scripts/verify_org_state.py", "target_org": args.target_org,
               "expected_file": str(args.expect), "expected_sha256": None, "org_id": None,
               "started_at": None}
    label = args.expect.stem
    code = 2
    try:
        receipt["started_at"] = _now().isoformat(timespec="seconds")
        try:
            raw = args.expect.read_bytes()
        except OSError as exc:
            raise Untrusted(f"can't read {args.expect}: {exc}") from exc
        receipt["expected_sha256"] = hashlib.sha256(raw).hexdigest()
        spec = parse_spec(raw)
        if isinstance(spec.get("label"), str) and spec["label"].strip():
            label = spec["label"]
        receipt["expected"] = spec
        receipt["org_id"] = org_id(args.target_org)
        if "org_id" in spec and spec["org_id"][:15] != receipt["org_id"][:15]:
            raise Untrusted(f"{args.target_org} is org {receipt['org_id']}, "
                            f"not the expected {spec['org_id']}")
        results, _ = verify(args.target_org, spec, sink=receipt)
        code = 0 if all(r["passed"] for r in results) else 1
        receipt["verdict"] = "verified" if code == 0 else "mismatch"
        for r in results:
            _say(f"{'PASS' if r['passed'] else 'FAIL'}  {r['sobject']}: {r['query']}")
            for p in r["problems"]:
                _say(f"      {p}")
            for m in r["mismatches"]:
                _say(f"      {m['Id']} {m['field']}: expected {m['expected']!r}, "
                     f"observed {m['observed']!r}")
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001  anything unexpected, or an interrupt, is "unverified", never "mismatch"
        code = 2
        reason = str(exc) if isinstance(exc, Untrusted) else f"unexpected error: {exc!r}"
        receipt.update(verdict=UNVERIFIED, reason=reason)
        _say(f"UNTRUSTED  {reason}", "stderr")
    finished = None
    try:
        finished = _now()
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
        code = 2
        receipt["verdict"] = UNVERIFIED
        receipt.setdefault("reason", f"no time for the end of the run: {exc!r}")
        _say(f"UNTRUSTED  no time for the end of the run: {exc!r}", "stderr")
    receipt.update(finished_at=finished.isoformat(timespec="seconds") if finished else None, exit_code=code)
    receipt_dir = args.receipt_dir
    try:
        if receipt_dir is None:
            receipt_dir = output_root(REPO) / ".readback"
        path = write_receipt(receipt_dir, label, receipt, finished)
    except PluginCacheOutputError as exc:
        # No folder was chosen at all: say that, not that a folder was unreadable.
        _say(f"no output folder chosen: {exc}", "stderr")
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001  no receipt, whatever the cause, is "unverified"
        where = receipt_dir if receipt_dir is not None else (
            os.environ.get("RLM_OUTPUT_ROOT") or "the current folder (not accessible)")
        detail = getattr(exc, "strerror", None) or repr(exc)
        _say(f"could not write the receipt to {where}: {detail}", "stderr")
    else:
        _say(f"verdict: {receipt['verdict']}  receipt: {path}")
        return code
    _say(f"verdict: {UNVERIFIED} (no receipt)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
