#!/usr/bin/env python3
"""Report which "doors" this machine opens for the Revenue Cloud skills library.

Doors: knowledge (the skill files alone), mcp (a Salesforce MCP Server connector),
workstation (open only when the `sf` CLI with an org signed in, Python and the repository's
files are all present; with only some of them it is `partly`), build (a full clone with
the build toolchain). A script cannot see an agent's connectors, so `mcp` is not
detected here; the agent looks in its own tool list.

Read-only and self-contained: standard library only, Python 3.9 compatible, no imports
from the repository. It runs `sf org list --json --skip-connection-status` and `cci version`
(30 s timeout each), never signs in or installs anything, and prints no org details (only
whether an org is signed in).

Usage: python /full/path/to/detect_doors.py      (no arguments; always exits 0; any argument
prints a short usage note and runs nothing)
Run it from the person's own working folder, not from inside the install folder: the
clone check looks upward from the current folder.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT = 30  # seconds, for each external tool
RANK = {"no": 0, "partly": 1, "yes": 2}

# The repository root is the nearest folder above this file that holds MARKER.
MAX_LEVELS = 8
MARKER = "scripts/verify_org_state.py"
DISCOVERY_GUIDE = "https://github.com/bgaldino/rlm-base-dev/tree/main/docs/guides/agent-skill-discovery.md"

NEXT_WORKSTATION = ("Follow the setup and login steps of the sf-skills "
                    "`salesforce-development` plugin, or install the Salesforce CLI from "
                    "https://developer.salesforce.com/tools/salesforcecli, then run this again.")
NEXT_PYTHON = "Install Python 3 and put it on PATH, then run this again."
NEXT_FILES = ("Install the plugin or clone the repository (routes in %s), then run this again."
              % DISCOVERY_GUIDE)
NEXT_AGAIN = "Run this again; if it repeats, see the `toolchain` skill."
NEXT_BUILD = "Follow this library's `toolchain` skill, then run this again from a clone."


def _call(run, cmd, timeout=TIMEOUT):
    """Return (ok, stdout, timed_out); any failure to run the command is (False, "", ...)."""
    try:
        done = run(cmd, capture_output=True, text=True, timeout=timeout,
                   stdin=subprocess.DEVNULL)
        return done.returncode == 0, done.stdout or "", False
    except subprocess.TimeoutExpired:
        return False, "", True
    except Exception:  # noqa: BLE001 - a missing binary, anything: report, never raise
        return False, "", False


def _org_count(text):
    """Count org entries in `sf org list --json` output; None when the shape is unexpected."""
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return None
    result = data.get("result") if isinstance(data, dict) else None
    if isinstance(result, list):
        return sum(1 for item in result if _live_org(item))
    if isinstance(result, dict):
        return sum(1 for value in result.values() if isinstance(value, list)
                   for item in value if _live_org(item))
    return None


def _live_org(item):
    """An org entry that is not an expired scratch org (a missing isExpired key counts)."""
    return isinstance(item, dict) and item.get("isExpired") is not True


def _default_root(start=None):
    """The nearest folder above `start` (default: this file) holding MARKER; None if none."""
    try:
        here = Path(start if start is not None else __file__).resolve()
        for folder in list(here.parents)[:MAX_LEVELS]:
            if (folder / MARKER).is_file():
                return folder
    except Exception:  # noqa: BLE001
        pass
    return None


def _has_repo_files(repo_root):
    try:
        return repo_root is not None and (Path(repo_root) / MARKER).is_file()
    except Exception:  # noqa: BLE001
        return False


def _in_clone(cwd):
    """A cumulusci.yml with a .git entry (folder or file) beside it; a plugin has no .git."""
    if cwd is None:
        return False
    try:
        here = Path(cwd).resolve()
        return any((folder / "cumulusci.yml").is_file() and (folder / ".git").exists()
                   for folder in [here] + list(here.parents))
    except Exception:  # noqa: BLE001
        return False


def _workstation(run, which, repo_root):
    has_sf = bool(which("sf"))
    has_py = bool(which("python3") or which("python"))
    if not has_sf and not has_py:
        return {"state": "no", "why": "neither sf nor Python is on PATH",
                "next": NEXT_WORKSTATION + " " + NEXT_PYTHON}
    if not has_sf:
        return {"state": "partly", "why": "Python is present but sf is not on PATH",
                "next": NEXT_WORKSTATION}
    ok, out, timed_out = _call(run, ["sf", "org", "list", "--json", "--skip-connection-status"],
                               TIMEOUT)
    count = _org_count(out) if ok else None
    py_note = "" if has_py else "; Python is not on PATH"
    py_next = "" if has_py else " " + NEXT_PYTHON
    if timed_out:
        return {"state": "partly",
                "why": "sf did not answer within %d seconds%s" % (TIMEOUT, py_note),
                "next": NEXT_AGAIN + py_next}
    if count is None:
        return {"state": "partly",
                "why": "sf is installed but its org list could not be read" + py_note,
                "next": NEXT_WORKSTATION + py_next}
    if count == 0:
        return {"state": "partly", "why": "sf is installed but no org is signed in" + py_note,
                "next": NEXT_WORKSTATION + py_next}
    if not has_py:
        return {"state": "partly", "why": "sf is ready but Python is not on PATH",
                "next": NEXT_PYTHON}
    if not _has_repo_files(repo_root):
        return {"state": "partly",
                "why": "sf, Python and an org are ready, but only the skill files are installed "
                       "(scripts/ is absent)",
                "next": NEXT_FILES}
    return {"state": "yes", "why": "sf and Python are present, an org is signed in and the "
                                   "repository files are installed", "next": ""}


def _build(run, which, cwd):
    cci_ok = False
    if which("cci"):
        # `cci version` calls PyPI and exits non-zero offline; its banner is the proof.
        _, out, _ = _call(run, ["cci", "version"])
        cci_ok = "CumulusCI version" in out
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


def detect(run=None, which=None, cwd=None, repo_root=None):
    """Return {door: {"state": yes|partly|no, "why": str, "next": str}}. Never raises."""
    # Bound at call time so a test that patches subprocess.run or shutil.which is seen.
    run = run or subprocess.run
    which = which or shutil.which
    if repo_root is None:
        repo_root = _default_root()
    if cwd is None:
        try:
            cwd = Path.cwd()
        except Exception:  # noqa: BLE001 - a deleted current folder
            cwd = None
    out = {"knowledge": {"state": "yes", "why": "the skill files are all it needs", "next": ""}}
    for door, fn in (("workstation", lambda: _workstation(run, which, repo_root)),
                     ("build", lambda: _build(run, which, cwd))):
        try:
            out[door] = fn()
        except Exception:  # noqa: BLE001
            out[door] = {"state": "no", "why": "the check could not run",
                         "next": NEXT_WORKSTATION if door == "workstation" else NEXT_BUILD}
    # build includes workstation: it is never more open than workstation.
    ws, bd = out["workstation"], out["build"]
    if RANK[bd["state"]] > RANK[ws["state"]]:
        out["build"] = {"state": ws["state"],
                        "why": bd["why"] + "; build includes workstation, which is %s" % ws["state"],
                        "next": ws["next"] or NEXT_BUILD}
    return out


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if args:
        print("usage: python detect_doors.py   (takes no arguments; prints which doors this machine opens)")
        print("It runs only `sf org list --json --skip-connection-status` and `cci version`, and always exits 0.")
        return 0
    result = detect()
    rows = [("door", "state", "why", "next")]
    rows += [(door, v["state"], v["why"], v["next"]) for door, v in result.items()]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    for row in rows:
        print("  ".join(row[i].ljust(widths[i]) for i in range(3)) + "  " + row[3])
    print()
    print("mcp cannot be detected by a script. The agent checks its own tool list (deferred "
          "tools count) for `discover` and `dispatch_readonly` from the same Salesforce MCP "
          "Server, under any prefix; if both are there, the mcp door is open.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
