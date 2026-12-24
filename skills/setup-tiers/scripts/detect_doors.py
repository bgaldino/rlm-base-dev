#!/usr/bin/env python3
"""Report which "doors" this machine opens for the Revenue Cloud skills library.

Doors: knowledge (the skill files alone), mcp (a Salesforce MCP Server connector),
workstation (open only when the `sf` CLI lists an unexpired org, and Python and the
repository's files are present; with only some of them it is `partly`), build (a clone of this
repository with CumulusCI found: the place builds run from). The toolchain's versions are
confirmed by `cci task run validate_setup` (needs no org), which is the authority, so a `yes`
build always names it as the next step. A script cannot see an agent's connectors, so `mcp`
is not detected here; the agent looks in its own tool list.

Read-only and self-contained: standard library only, Python 3.9 compatible, no imports
from the repository. It runs `sf org list --json --skip-connection-status` and `cci version`
(30 s timeout each), never signs in or installs anything, and prints no org details (only
whether an unexpired org was listed).

Usage: python /full/path/to/detect_doors.py      (no arguments; always exits 0; any argument
prints a short usage note and runs nothing)
Run it from the person's own working folder: the repository files are looked for from this
script's folder up, then from the current folder up (each: that folder and up to 8 parents).
Build is open only when the current folder, where builds run, is in a clone: the nearest folder
with a .git entry, from the current folder up the same way (never from inside a .git folder),
holds a .git DIRECTORY, a cumulusci.yml and the repository marker, so another project's clone
does not count. A .git file (a worktree or a submodule, even one nested under a main clone) is
not a build root: build `partly`, workstation still satisfied. A clone around the repository
files found above never opens build; it only gives a "cd <clone>" step. A copy that a coding
agent's client keeps for a plugin (PLUGIN_COPIES below) is never a clone, with or without a
.git folder: the client replaces it. GIT_DIR and GIT_WORK_TREE are not consulted.
An empty org list is reported as "no unexpired org was returned, so sign-in is unconfirmed"
(`sf org list --skip-connection-status` can drop scratch orgs whose dev hub it cannot reach),
and workstation is then `partly`, never `yes`.
"""

import json
import os
import shlex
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
# Where a client keeps its own copies, told apart from a clone by the path, because .git does not
# tell: Codex keeps .git in the installed plugin, and both clients keep a full clone of the
# marketplace. Measured in Claude Code (~/.claude/plugins/cache and plugins/marketplaces) and Codex
# ($CODEX_HOME/plugins/cache and .tmp/marketplaces). scripts/_output_root.py has a similar rule for
# the installed plugin only, in exact letter case; this script imports nothing from the repository. A person's own clone kept
# under such a path counts as a copy too: the path is all there is to go by.
PLUGIN_COPIES = ("/plugins/cache/", "/plugins/marketplaces/", "/.tmp/marketplaces/")
DISCOVERY_GUIDE = "https://github.com/bgaldino/rlm-base-dev/tree/main/docs/guides/agent-skill-discovery.md"

NEXT_WORKSTATION = ("Use this library's `setup` skill, which asks before it installs anything, or "
                    "install the Salesforce CLI from "
                    "https://developer.salesforce.com/tools/salesforcecli.")
NEXT_PYTHON = "Install Python 3 and put it on PATH (the `setup` skill can do it)."
NEXT_FILES = "Install the plugin (the `setup` skill can do it) or clone the repository (routes in %s)." % DISCOVERY_GUIDE
NEXT_TIMEOUT = "If sf keeps timing out, see the `toolchain` skill."
# An empty or failed list proves nothing about stored sign-ins (scratch orgs are dropped from the
# list when their dev hub cannot be reached), so the person looks before anyone signs in.
NEXT_ORG_UNKNOWN = ("Run `sf org list` yourself and see the `troubleshooting` skill if it "
                    "fails or looks incomplete.")
NEXT_ORG_UNCONFIRMED = ("Run `sf org list` yourself (the `troubleshooting` skill covers a list "
                        "that looks incomplete) before signing in; only if it shows no org, "
                        "sign in with this library's `setup` skill.")
AGAIN = " Then run this again."
NEXT_BUILD = "Follow this library's `toolchain` skill, then run this again from a clone."
NEXT_CD = "cd %s and run this again from there."  # a clone of this repository exists elsewhere
NEXT_BUILD_CD = "Follow this library's `toolchain` skill, then " + NEXT_CD
NEXT_BUILD_PLUGIN = ("Work from your own folder, not the plugin's copy, and run its scripts by their "
                     "full path. To build, follow this library's `toolchain` skill, then run this "
                     "again from a clone of your own.")
# This script confirms only a clone with cci; validate_setup owns the version floors (no copies here).
NEXT_VALIDATE = ("Run `cci task run validate_setup` from the clone (no org needed) to confirm "
                 "the toolchain's versions, SFDMU included.")


def _call(run, cmd, timeout=TIMEOUT):
    """Return (ok, stdout, timed_out); a command that cannot run is (False, "", False).

    Output printed before a non-zero exit or a timeout is kept (decoded, bad bytes replaced).
    """
    try:
        done = run(cmd, capture_output=True, text=True, timeout=timeout,
                   stdin=subprocess.DEVNULL)
        return done.returncode == 0, _text(done.stdout), False
    except subprocess.TimeoutExpired as exc:
        return False, _text(exc.stdout if exc.stdout is not None else exc.output), True
    except Exception:  # noqa: BLE001 - a missing binary, anything: report, never raise
        return False, "", False


def _text(value):
    """Output as text: bytes are decoded with replacement, None is empty."""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value if isinstance(value, str) else ""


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
    """An org entry (a non-empty string `username`, as in every group `sf org list --json`
    returns: nonScratchOrgs, scratchOrgs, devHubs, sandboxes, other) that is not an expired
    scratch org (a missing isExpired key counts)."""
    if not isinstance(item, dict) or item.get("isExpired") is True:
        return False
    username = item.get("username")  # every real entry has one; it is never printed
    return isinstance(username, str) and bool(username.strip())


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


def _in_plugin_copy(folder):
    """True when `folder` is, or is inside, a copy a client keeps for a plugin (links resolved;
    whole folder names in any case, since macOS opens Plugins/Cache as plugins/cache)."""
    try:
        path = Path(folder).resolve().as_posix().lower() + "/"
        return any(part in path for part in PLUGIN_COPIES)
    except Exception:  # noqa: BLE001
        return False


def _nearest_git(start):
    """The nearest folder with a .git entry of any kind (`start`, then up to MAX_LEVELS
    parents), as (folder, is_directory); None when there is none. The nearest one decides:
    a worktree nested under a main clone must not be taken for that clone."""
    try:
        here = Path(start).resolve()
        for folder in [here] + list(here.parents)[:MAX_LEVELS]:
            if folder.name == ".git":  # inside git's own data, which is no working tree
                return None
            git = folder / ".git"
            if git.is_dir():
                return folder, True
            if git.is_file():
                return folder, False
            if os.path.lexists(git):  # a FIFO, a broken link: no repository, and no worktree
                return None
    except Exception:  # noqa: BLE001
        pass
    return None


def _repo_checkout(start, want_dir, require_marker=True):
    """The nearest .git entry's folder when it is a directory (`want_dir`) or a file, holds a
    cumulusci.yml and (unless `require_marker` is False) MARKER; else None. A plugin's copy is
    neither a clone nor a worktree of the person's."""
    if _in_plugin_copy(start):
        return None
    found = _nearest_git(start)
    if found is None or found[1] != want_dir:
        return None
    folder = found[0]
    try:
        if (folder / "cumulusci.yml").is_file() and (_has_marker(folder) or not require_marker):
            return folder
    except Exception:  # noqa: BLE001
        pass
    return None


def _find_clone(start, require_marker=True):
    """The build root: the nearest .git entry is a directory beside a cumulusci.yml, in a
    folder that also holds MARKER (unless `require_marker` is False, to spot another
    project's clone)."""
    return _repo_checkout(start, True, require_marker)


def _find_worktree(start):
    """This repository's git worktree: the nearest .git entry is a file (see _find_clone)."""
    return _repo_checkout(start, False)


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
            missing.append(("sf org list failed or could not be read", NEXT_ORG_UNKNOWN))
        elif count == 0:
            missing.append(("no unexpired org was returned, so sign-in is unconfirmed",
                            NEXT_ORG_UNCONFIRMED))
        else:
            present.append("an unexpired org is listed")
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
        return {"state": "yes", "why": "sf and Python are present, an unexpired org is listed and the "
                                       "repository files are installed", "next": ""}
    steps = list(dict.fromkeys(step for _, step in missing))
    return {"state": "partly" if present else "no",
            "why": ("present: %s\n" % ", ".join(present) if present else "")
            + "missing: " + "; ".join(why for why, _ in missing),
            "next": " ".join(steps) + AGAIN}


def _build(run, which, clone, other_clone=False, worktree=False, elsewhere=None,
           in_copy=False, files_in_copy=False):
    """`clone`, `other_clone`, `worktree` and `in_copy` (a plugin's copy) describe the current
    folder; `elsewhere` is a clone of this repository found from the repository files instead
    (only a cd step), and `files_in_copy` says those files are a plugin's copy (never one)."""
    cci_ok = False
    if which("cci"):
        # `cci version` calls PyPI and exits non-zero offline; its banner is the proof.
        _, out, _ = _call(run, ["cci", "version"])
        cci_ok = "CumulusCI version" in out
    clone = clone is not None
    # A cumulusci.yml with .git but without MARKER is some other CumulusCI project's clone.
    found = ("the clone found is not this repository's (no %s)" % MARKER if other_clone
             else "the current folder is in a plugin's copy, which is no place to build" if in_copy
             else "the current folder is not in a clone" if elsewhere is not None
             else "no clone was found (the repository files are a plugin's copy, which is no place "
                  "to build)" if files_in_copy
             else "no clone was found")
    if worktree:  # CumulusCI's project root needs a .git directory (the build harness enforces it)
        found = ("the current folder is not a build root: its .git is a file (a worktree or a "
                 "submodule), so CumulusCI could load another checkout's configuration; run from "
                 "the main checkout")
    path = shlex.quote(str(elsewhere)) if elsewhere is not None else None
    # In a worktree the person has a checkout of their own: its why already says where to go.
    step = NEXT_BUILD_PLUGIN if (in_copy or files_in_copy) and not worktree else NEXT_BUILD
    if cci_ok and clone:
        return {"state": "yes", "why": "cci works and the current folder is in a clone",
                "next": NEXT_VALIDATE}
    if cci_ok:
        return {"state": "partly", "why": "cci works but " + found,
                "next": NEXT_CD % path if path else step}
    if clone:
        return {"state": "partly", "why": "a clone was found but cci is not working",
                "next": NEXT_BUILD}
    return {"state": "no", "why": "cci is not working and " + found,
            "next": NEXT_BUILD_CD % path if path else step}


def detect(run=None, which=None, cwd=None, repo_root=None, executable=None):
    """Return {door: {"state": yes|partly|no, "why": str, "next": str}}. Never raises."""
    # Bound at call time so a test that patches subprocess.run or shutil.which is seen.
    run = run or subprocess.run
    which = which or shutil.which
    executable = sys.executable if executable is None else executable
    if repo_root is None:
        repo_root = _find_root(Path(__file__).parent)
    try:
        here = Path.cwd() if cwd is None else cwd
    except Exception:  # noqa: BLE001 - a deleted current folder
        here = None
    if not _has_marker(repo_root):  # not above the script: try the current folder and its parents
        repo_root = _find_root(here) if here is not None else None
    # Builds run from the current folder (the harness and CumulusCI work from it), so build is
    # open only when the current folder is in a clone. Its nearest .git entry decides (a worktree
    # nested under a main clone is a worktree); a clone must also hold the repository marker,
    # since another project's clone is not this repository. A clone around the repository files
    # found above is never a source of `yes`: it only gives the cd step.
    clone_root = _find_clone(here) if here is not None else None
    worktree = clone_root is None and here is not None and _find_worktree(here) is not None
    other_clone = (clone_root is None and not worktree and here is not None
                   and _find_clone(here, require_marker=False) is not None)
    in_copy = here is not None and _in_plugin_copy(here)
    files_in_copy = repo_root is not None and _in_plugin_copy(repo_root)
    elsewhere = None if clone_root is not None or repo_root is None else _find_clone(repo_root)
    out = {"knowledge": {"state": "yes", "why": "the skill files are all it needs", "next": ""}}
    for door, fn in (("workstation", lambda: _workstation(run, which, repo_root, executable)),
                     ("build", lambda: _build(run, which, clone_root, other_clone, worktree, elsewhere,
                                              in_copy, files_in_copy))):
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
