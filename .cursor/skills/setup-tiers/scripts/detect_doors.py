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
Run it from the person's own working folder: the repository files are looked for from this
script's folder up, then from the current folder up (each: that folder and up to 8 parents).
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT = 30  # seconds, for each external tool
RANK = {"no": 0, "partly": 1, "yes": 2}

# The repository root: the nearest folder that holds MARKER, searching from this script's folder,
# else from the current folder (each search examines that folder and up to MAX_LEVELS parents).
MAX_LEVELS = 8
MARKER = "scripts/verify_org_state.py"
DISCOVERY_GUIDE = "https://github.com/bgaldino/rlm-base-dev/tree/main/docs/guides/agent-skill-discovery.md"

NEXT_WORKSTATION = ("Follow the setup and login steps of the sf-skills "
                    "`salesforce-development` plugin, or install the Salesforce CLI from "
                    "https://developer.salesforce.com/tools/salesforcecli.")
NEXT_PYTHON = "Install Python 3 and put it on PATH."
NEXT_FILES = "Install the plugin or clone the repository (routes in %s)." % DISCOVERY_GUIDE
NEXT_TIMEOUT = "If sf keeps timing out, see the `toolchain` skill."
AGAIN = " Then run this again."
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


def _has_marker(folder):
    try:
        return folder is not None and (Path(folder) / MARKER).is_file()
    except Exception:  # noqa: BLE001
        return False


def _find_root(start):
    """The nearest folder holding MARKER: the folder `start`, then up to MAX_LEVELS parents."""
    try:
        here = Path(start).resolve()
        for folder in [here] + list(here.parents)[:MAX_LEVELS]:
            if _has_marker(folder):
                return folder
    except Exception:  # noqa: BLE001
        pass
    return None


def _in_clone(root):
    """A cumulusci.yml with a .git entry (folder or file) beside it; a plugin has no .git."""
    try:
        return root is not None and (Path(root) / "cumulusci.yml").is_file() \
            and (Path(root) / ".git").exists()
    except Exception:  # noqa: BLE001
        return False


def _workstation(run, which, root, executable):
    """Collect what is present and missing (sf, org, Python, repository files); derive the rest."""
    missing = []  # (why, next) per missing part, in a fixed order
    present = []
    if which("sf"):
        present.append("sf")
        ok, out, timed_out = _call(run, ["sf", "org", "list", "--json", "--skip-connection-status"])
        count = _org_count(out) if ok else None
        if timed_out:
            missing.append(("sf did not answer within %d seconds" % TIMEOUT, NEXT_TIMEOUT))
        elif count is None:
            missing.append(("sf org list failed or could not be read", NEXT_WORKSTATION))
        elif count == 0:
            missing.append(("no org is signed in", NEXT_WORKSTATION))
        else:
            present.append("an org is signed in")
    else:
        missing.append(("sf is not on PATH", NEXT_WORKSTATION))
    # This script is running under a Python, so Python is never missing here.
    for found, name, why, step in ((which("python3") or which("python") or executable, "Python",
                                    "Python is not on PATH", NEXT_PYTHON),
                                   (root is not None, "the repository files",
                                    "only the skill files are installed (scripts/ is absent)",
                                    NEXT_FILES)):
        if found:
            present.append(name)
        else:
            missing.append((why, step))
    if not missing:
        return {"state": "yes", "why": "sf and Python are present, an org is signed in and the "
                                       "repository files are installed", "next": ""}
    steps = list(dict.fromkeys(step for _, step in missing))
    return {"state": "partly" if present else "no",
            "why": ("present: %s\n" % ", ".join(present) if present else "")
            + "missing: " + "; ".join(why for why, _ in missing),
            "next": " ".join(steps) + AGAIN}


def _build(run, which, root):
    cci_ok = False
    if which("cci"):
        # `cci version` calls PyPI and exits non-zero offline; its banner is the proof.
        _, out, _ = _call(run, ["cci", "version"])
        cci_ok = "CumulusCI version" in out
    clone = _in_clone(root)
    if cci_ok and clone:
        return {"state": "yes", "why": "cci works and the repository files are a clone", "next": ""}
    if cci_ok:
        return {"state": "partly", "why": "cci works but no clone was found", "next": NEXT_BUILD}
    if clone:
        return {"state": "partly", "why": "a clone was found but cci is not working",
                "next": NEXT_BUILD}
    return {"state": "no", "why": "cci is not working and no clone was found", "next": NEXT_BUILD}


def detect(run=None, which=None, cwd=None, repo_root=None, executable=None):
    """Return {door: {"state": yes|partly|no, "why": str, "next": str}}. Never raises."""
    # Bound at call time so a test that patches subprocess.run or shutil.which is seen.
    run = run or subprocess.run
    which = which or shutil.which
    executable = sys.executable if executable is None else executable
    if repo_root is None:
        repo_root = _find_root(Path(__file__).parent)
    if not _has_marker(repo_root):  # not above the script: try the current folder and its parents
        try:
            repo_root = _find_root(Path.cwd() if cwd is None else cwd)
        except Exception:  # noqa: BLE001 - a deleted current folder
            repo_root = None
    out = {"knowledge": {"state": "yes", "why": "the skill files are all it needs", "next": ""}}
    for door, fn in (("workstation", lambda: _workstation(run, which, repo_root, executable)),
                     ("build", lambda: _build(run, which, repo_root))):
        try:
            out[door] = fn()
        except Exception:  # noqa: BLE001
            out[door] = {"state": "no", "why": "the check could not run",
                         "next": NEXT_WORKSTATION + AGAIN if door == "workstation" else NEXT_BUILD}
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
    widths = [max(len(ln) for r in rows for ln in r[i].split("\n")) for i in range(3)]
    for row in rows:
        first, *more = row[2].split("\n")
        print(("  ".join((row[0].ljust(widths[0]), row[1].ljust(widths[1]), first.ljust(widths[2])))
               + "  " + row[3]).rstrip())
        for line in more:  # continuation lines of the why column
            print((" " * (widths[0] + widths[1] + 4) + line).rstrip())
    print()
    print("mcp cannot be detected by a script. The agent checks its own tool list (deferred "
          "tools count) for `discover` and `dispatch_readonly` from the same Salesforce MCP "
          "Server, under any prefix; if both are there, the mcp door is open.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
