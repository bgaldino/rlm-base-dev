#!/usr/bin/env python3
"""Report which "doors" this machine opens for the Revenue Cloud skills library.

Doors: knowledge (the skill files alone), mcp (a Salesforce MCP Server connector),
workstation (the sf CLI, Python and the repository's files), build (a full clone with
the build toolchain). A script cannot see an agent's connectors, so `mcp` is not
detected here; the agent looks in its own tool list.

Read-only and self-contained: standard library only, Python 3.9 compatible, no imports
from the repository. It runs `sf org list --json` and `cci version` (10 s timeout each),
never signs in or installs anything, and prints no org details (only whether an org is
signed in, and how many).

Usage: python detect_doors.py      (no arguments; always exits 0)
"""

import json
import shutil
import subprocess
from pathlib import Path

TIMEOUT = 10

NEXT_WORKSTATION = ("Follow the setup and login steps of the sf-skills "
                    "`salesforce-development` plugin, then run this again.")
NEXT_BUILD = "Follow this library's `toolchain` skill, then run this again from a clone."


def _call(run, cmd):
    """Return (ok, stdout); any failure to run the command is (False, "")."""
    try:
        done = run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
        return done.returncode == 0, done.stdout or ""
    except Exception:  # noqa: BLE001 - a missing binary, a timeout, anything: report, never raise
        return False, ""


def _org_count(text):
    """Count org entries in `sf org list --json` output; None when the shape is unexpected."""
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return None
    result = data.get("result") if isinstance(data, dict) else None
    if isinstance(result, list):
        return sum(1 for item in result if isinstance(item, dict))
    if isinstance(result, dict):
        return sum(1 for value in result.values() if isinstance(value, list)
                   for item in value if isinstance(item, dict))
    return None


def _in_clone(cwd):
    try:
        here = Path(cwd).resolve()
        return any((folder / "cumulusci.yml").is_file() for folder in [here] + list(here.parents))
    except Exception:  # noqa: BLE001
        return False


def _workstation(run, which):
    has_sf = bool(which("sf"))
    has_py = bool(which("python3") or which("python"))
    if not has_sf and not has_py:
        return {"state": "no", "why": "neither sf nor Python is on PATH", "next": NEXT_WORKSTATION}
    if not has_sf:
        return {"state": "partly", "why": "Python is present but sf is not on PATH",
                "next": NEXT_WORKSTATION}
    ok, out = _call(run, ["sf", "org", "list", "--json"])
    count = _org_count(out) if ok else None
    if count is None:
        return {"state": "partly", "why": "sf is installed but its org list could not be read",
                "next": NEXT_WORKSTATION}
    if count == 0:
        return {"state": "partly", "why": "sf is installed but no org is signed in",
                "next": NEXT_WORKSTATION}
    if not has_py:
        return {"state": "partly", "why": "sf is ready but Python is not on PATH",
                "next": NEXT_WORKSTATION}
    return {"state": "yes", "why": "sf and Python are present and an org is signed in (%d)" % count,
            "next": ""}


def _build(run, which, cwd):
    cci_ok = False
    if which("cci"):
        cci_ok, _ = _call(run, ["cci", "version"])
    clone = _in_clone(cwd)
    if cci_ok and clone:
        return {"state": "yes", "why": "cci works and this folder is inside a clone", "next": ""}
    if cci_ok:
        return {"state": "partly", "why": "cci works but this folder is not inside a clone",
                "next": NEXT_BUILD}
    if clone:
        return {"state": "partly", "why": "this folder is inside a clone but cci is not working",
                "next": NEXT_BUILD}
    return {"state": "no", "why": "cci is not working and this folder is not inside a clone",
            "next": NEXT_BUILD}


def detect(run=subprocess.run, which=shutil.which, cwd=None):
    """Return {door: {"state": yes|partly|no, "why": str, "next": str}}. Never raises."""
    cwd = Path.cwd() if cwd is None else cwd
    out = {"knowledge": {"state": "yes", "why": "the skill files are all it needs", "next": ""}}
    for door, fn in (("workstation", lambda: _workstation(run, which)),
                     ("build", lambda: _build(run, which, cwd))):
        try:
            out[door] = fn()
        except Exception:  # noqa: BLE001
            out[door] = {"state": "no", "why": "the check could not run",
                         "next": NEXT_WORKSTATION if door == "workstation" else NEXT_BUILD}
    return out


def main(argv=None):
    result = detect()
    rows = [("door", "state", "why", "next")]
    rows += [(door, v["state"], v["why"], v["next"]) for door, v in result.items()]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    for row in rows:
        print("  ".join(row[i].ljust(widths[i]) for i in range(3)) + "  " + row[3])
    print()
    print("mcp cannot be detected by a script. The agent checks its own tool list for "
          "`discover` and `dispatch_readonly`; if both are there, the mcp door is open.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
