"""Report why an `sf ... --json` call failed (stdlib only).

`sf --json` writes a failure to **stdout** as JSON: `message`, and for a deploy
`result.details.componentFailures` (a dict for one failure, a list for several).
stderr often holds nothing but a warning such as
`Warning: @salesforce/cli update available from X to Y.`, so code that reports
`stderr or stdout` shows the warning in place of the cause. Use `sf_error_detail`
for the text of any failed `sf` call.

This file is the scripts-side copy of `tasks/sf_cli.py` (scripts run without the
`tasks` package on the path); `tests/test_sf_cli.py` fails when the two differ. [Measured: 2026-11, sf 2.158]
"""
import json
import re
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_MAX_CHARS = 1500


def _clean(text: Any) -> str:
    """One line of a stream with ANSI codes, the `›` prefix and CLI update/warning notices removed."""
    kept: List[str] = []
    for line in _ANSI.sub("", str(text or "")).splitlines():
        bare = line.strip().lstrip("›").strip()
        if not bare:
            continue
        if "update available" in bare or bare.startswith("Warning:"):
            continue
        kept.append(bare)
    return " ".join(kept)


def parse_sf_json(text: Any) -> Optional[Dict[str, Any]]:
    """The JSON object `sf --json` printed, or None when `text` is not one.

    Tolerates text before the object (a notice printed ahead of the payload).
    """
    raw = _ANSI.sub("", str(text or "")).strip()
    if not raw:
        return None
    candidates = [raw]
    start = raw.find("{")
    if start > 0:
        candidates.append(raw[start:])
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(payload, dict):
            return payload
    return None


def _failures(payload: Dict[str, Any]) -> List[str]:
    found: List[str] = []
    result = payload.get("result")
    details = result.get("details") if isinstance(result, dict) else None
    items = details.get("componentFailures") if isinstance(details, dict) else None
    if isinstance(items, dict):
        items = [items]
    for item in items or []:
        if isinstance(item, dict):
            name = item.get("fullName") or item.get("fileName") or ""
            problem = item.get("problem") or item.get("message") or ""
            text = f"{name}: {problem}" if name and problem else (problem or name)
            if text:
                found.append(str(text))
    return found


def sf_error_detail(result: Any, *, limit: int = _MAX_CHARS) -> str:
    """The cause of a failed `sf --json` call, from a `CompletedProcess`-like object.

    Order: the JSON `message` plus any `componentFailures` on stdout (or on stderr
    for a CLI that writes the error there); then stderr and stdout with CLI
    notices removed; then the exit code. Never empty.
    """
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", "replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    for stream in (stdout, stderr):
        payload = parse_sf_json(stream)
        if payload is None:
            continue
        parts = [str(payload.get("message") or "").strip()] + _failures(payload)
        text = "; ".join(p for p in parts if p)
        if text:
            return text[:limit]
    text = _clean(stderr) or _clean(stdout)
    if text:
        return text[:limit]
    return f"exit {getattr(result, 'returncode', '?')} with no error text"


def sf_error_text(stdout: Any, stderr: Any, returncode: Any = None, *, limit: int = _MAX_CHARS) -> str:
    """`sf_error_detail` for callers that hold the streams and exit code rather than a process object."""
    return sf_error_detail(SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode), limit=limit)


def sf_error_message(result: Any, *, limit: int = 500) -> str:
    """Like `sf_error_detail`, but safe where stdout can hold a credential.

    Reads only the JSON `message` of a failure payload and the cleaned stderr; raw stdout is
    never returned (a successful-looking `sf org display` or `show-access-token` prints the
    token there). A failure payload carries no `result`, so its `message` cannot hold one.
    """
    stdout = getattr(result, "stdout", "") or ""
    payload = parse_sf_json(stdout)
    if payload is not None and payload.get("status") not in (None, 0):
        message = str(payload.get("message") or "").strip()
        if message:
            return message[:limit]
    text = _clean(getattr(result, "stderr", "") or "")
    return text[:limit] if text else f"exit {getattr(result, 'returncode', '?')} with no error text"
