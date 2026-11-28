"""sf_describe.py - one `sf sobject describe`, read so that "not found" means not found.

A describe that times out, drops its connection or prints something unparseable says nothing about
whether the object exists. The ERD scripts used to read every failure as "not in this org", so a
slow run reported live objects as missing, patched or pruned the ERD on that reading, and wrote
partial snapshots. `describe_sobject` returns the describe, returns None only for the platform's
own not-found answer, and raises DescribeError when retries could not get an answer either way.
Used by validate_erd_against_org.py, cleanup_orphan_erd_fields.py and schema_diff/extract_schema.py.
"""

import json
import subprocess
import time
from typing import Optional, Tuple

# What `sf sobject describe --json` reports when the type does not exist. The REST describe
# (GET .../sobjects/<type>/describe) answers 404 with errorCode NOT_FOUND and that message; jsforce
# names its error after the errorCode and the sf CLI prints that name in the JSON envelope. Both
# halves are matched so a CLI that keeps only one of them still classifies. INVALID_TYPE is the
# same answer from the query side ("sObject type 'X' is not supported").
NOT_FOUND_NAMES = frozenset({"NOT_FOUND", "INVALID_TYPE"})
NOT_FOUND_MESSAGES = ("The requested resource does not exist",)

DEFAULT_CONCURRENCY = 4
DEFAULT_ATTEMPTS = 3
DEFAULT_TIMEOUT = 60
BACKOFF_SECONDS = 2.0
_sleep = time.sleep  # replaced in tests

# Classification results (validate_erd_against_org.py also uses them as ObjectDiff.status)
OK, NOT_FOUND, EXPECTED_ABSENT, ERRORED = "ok", "not_found", "expected_absent", "errored"


class DescribeError(Exception):
    """A describe that did not answer (timeout, connection, unparseable output, any other error).
    It says nothing about whether the object exists."""


def _envelope(text: str) -> Optional[dict]:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def is_not_found(payload: dict) -> bool:
    """True when an sf JSON error envelope is the platform saying the type does not exist."""
    if payload.get("name") in NOT_FOUND_NAMES:
        return True
    message = str(payload.get("message") or "")
    return any(m in message for m in NOT_FOUND_MESSAGES)


def classify_describe(returncode: int, stdout: str, stderr: str) -> Tuple[str, object]:
    """(OK, describe) / (NOT_FOUND, message) / (ERRORED, detail) for one finished sf call."""
    payload = _envelope(stdout) or _envelope(stderr)
    if payload is None:
        return ERRORED, (f"exit {returncode}, output is not JSON: "
                         f"{(stdout or stderr or '').strip()[:200]!r}")
    if returncode == 0 and payload.get("status", 0) == 0:
        result = payload.get("result", payload)
        if isinstance(result, dict) and isinstance(result.get("fields"), list):
            return OK, result
        return ERRORED, "exit 0 but the result carries no fields list"
    if is_not_found(payload):
        return NOT_FOUND, f"[{payload.get('name', '')}] {payload.get('message', '')}".strip()
    return ERRORED, (f"exit {returncode}: [{payload.get('name', '')}] "
                     f"{str(payload.get('message', ''))[:200]}")


def describe_sobject(org_alias: str, object_name: str, attempts: int = DEFAULT_ATTEMPTS,
                     timeout: int = DEFAULT_TIMEOUT) -> Optional[dict]:
    """The describe of `object_name`, or None when the org says the type does not exist.

    Raises DescribeError when no attempt got an answer either way: every failure except a
    not-found is retried, `attempts` times in all, sleeping BACKOFF_SECONDS * 2**n in between.
    """
    detail = ""
    for attempt in range(1, attempts + 1):
        try:
            result = subprocess.run(
                ["sf", "sobject", "describe", "--sobject", object_name,
                 "--target-org", org_alias, "--json"],
                capture_output=True, text=True, timeout=timeout)
            status, value = classify_describe(result.returncode, result.stdout, result.stderr)
        except subprocess.TimeoutExpired:
            status, value = ERRORED, f"timed out after {timeout}s"
        except FileNotFoundError:
            raise DescribeError("sf CLI not found on PATH") from None
        if status == OK:
            return value
        if status == NOT_FOUND:
            return None
        detail = value
        if attempt < attempts:
            _sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
    raise DescribeError(f"{attempts} attempt(s) failed; last: {detail}")
