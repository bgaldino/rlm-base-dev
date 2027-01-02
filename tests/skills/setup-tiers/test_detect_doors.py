#!/usr/bin/env python
"""Offline checks for skills/setup-tiers/scripts/detect_doors.py.

The detector tells a person which "doors" (knowledge, workstation, build) their machine
opens. It must never raise, never sign in or install, and never print org details, so each
group injects `run` and `which` and pins one of those promises.

Run: python tests/skills/setup-tiers/test_detect_doors.py   (stdlib only; no org, no network, no real subprocess)
"""

import ast
import importlib.util
import inspect
import io
import json
import os
import shlex
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

HERE = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

SCRIPT = HERE.parent / "skills" / "setup-tiers" / "scripts" / "detect_doors.py"
spec = importlib.util.spec_from_file_location("detect_doors", SCRIPT)
dd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dd)

SECRET = "secret-user@example.com"

# No test may start a real process: every real subprocess.run is recorded and one test fails on it.
REAL_CALLS = []


def _sentinel_run(cmd, **kw):
    REAL_CALLS.append(list(cmd))
    return subprocess.CompletedProcess(cmd, 1, "", "")


subprocess.run = _sentinel_run
_TMP = TemporaryDirectory()
ROOT = Path(_TMP.name) / "installed"
(ROOT / "scripts").mkdir(parents=True)
(ROOT / "scripts" / "verify_org_state.py").write_text("")
EMPTY_ROOT = Path(_TMP.name) / "skills-only"
EMPTY_ROOT.mkdir()


class patched_detect:
    """Make dd.main() call detect with injected tools, never the machine's real ones."""

    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        self.real = dd.detect
        dd.detect = lambda **_: self.real(repo_root=ROOT, **self.kw)

    def __exit__(self, *exc):
        dd.detect = self.real


def det(**kw):
    kw.setdefault("repo_root", ROOT)
    kw.setdefault("cwd", Path("/nonexistent-dir"))  # never the real current folder
    kw.setdefault("executable", "")  # a test says when a running Python counts
    return dd.detect(**kw)


def nothing(name):
    return None


def only(*names):
    return lambda name: "/bin/" + name if name in names else None


def done(stdout="", code=0):
    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, stdout, "")


def sf_orgs(n):
    orgs = [{"username": SECRET, "orgId": "00D000000000001", "instanceUrl": "https://x.example"}
            for _ in range(n)]
    return json.dumps({"status": 0, "result": {"nonScratchOrgs": orgs, "scratchOrgs": []}})


def sf_scratch(*expired):
    """A signed-in list of scratch orgs; each argument is the isExpired value (None = key absent)."""
    orgs = []
    for flag in expired:
        org = {"username": SECRET, "orgId": "00D000000000001"}
        if flag is not None:
            org["isExpired"] = flag
        orgs.append(org)
    return json.dumps({"status": 0, "result": {"nonScratchOrgs": [], "scratchOrgs": orgs}})


def runner(sf, cci_code=0):
    def run(cmd, **kw):
        if cmd[0] == "sf":
            if isinstance(sf, Exception):
                raise sf
            return subprocess.CompletedProcess(cmd, 0, sf, "")
        return subprocess.CompletedProcess(cmd, cci_code, "CumulusCI version 3.0" if cci_code == 0 else "error", "")
    return run


def test_knowledge_and_nothing_installed():
    out = det(which=nothing, run=done(), repo_root=EMPTY_ROOT)
    check("knowledge is always yes", out["knowledge"]["state"] == "yes")
    check("knowledge has an empty next", out["knowledge"]["next"] == "")
    check("workstation is no with nothing on PATH", out["workstation"]["state"] == "no")
    check("build is no with nothing on PATH", out["build"]["state"] == "no")
    check("only the three detectable doors are keys",
          sorted(out) == ["build", "knowledge", "workstation"])
    for door in ("workstation", "build"):
        entry = out[door]
        check(door + " carries state, why and next only",
              sorted(entry) == ["next", "state", "why"] and entry["why"] and entry["next"])


def test_workstation_states():
    py = ("sf", "python3")
    w = det(which=only("sf"), run=runner(sf_orgs(0)))["workstation"]
    check("sf alone with no org is partly", w["state"] == "partly")
    w = det(which=only(*py), run=runner(sf_orgs(0)))["workstation"]
    check("sf and python but no org is partly", w["state"] == "partly")
    check("the empty-list reason says no unexpired org was returned and sign-in is unconfirmed",
          "no unexpired org was returned" in w["why"] and "sign-in is unconfirmed" in w["why"]
          and "sf is not" not in w["why"], w["why"])
    check("an empty list never claims no org is signed in", "no org is signed in" not in w["why"], w["why"])
    check("an empty list is partly, never yes", w["state"] == "partly", w)
    check("the empty-list next sends the person to run sf org list and troubleshooting before login",
          "sf org list" in w["next"] and "troubleshooting" in w["next"]
          and w["next"].index("troubleshooting") < w["next"].index("`setup`"), w["next"])
    for label, sf in (("garbage output", "not json {"), ("a list", "[]"),
                      ("wrong shape", json.dumps({"result": 5})),
                      ("a null result", "null")):
        w = det(which=only(*py), run=runner(sf))["workstation"]
        check("sf printing " + label + " is partly, no traceback", w["state"] == "partly", w)
    for label, exc in (("times out", subprocess.TimeoutExpired("sf", 30)),
                       ("is missing", FileNotFoundError("sf")),
                       ("fails oddly", OSError("boom"))):
        w = det(which=only(*py), run=runner(exc))["workstation"]
        check("sf that " + label + " is partly", w["state"] == "partly", w)
    w = det(which=only(*py), run=runner(subprocess.TimeoutExpired("sf", 30)))["workstation"]
    check("a timeout says so", "sf did not answer within 30 seconds" in w["why"], w["why"])
    w = det(which=only(*py), run=runner("not json"))["workstation"]
    check("unreadable output does not claim a timeout", "did not answer" not in w["why"], w["why"])
    w = det(which=only(*py), run=done(sf_orgs(1), code=1))["workstation"]
    check("a non-zero sf exit is partly", w["state"] == "partly", w)
    check("a failed org list says failed or unreadable",
          "sf org list failed or could not be read" in w["why"], w["why"])
    check("a failed org list is unknown: troubleshooting, not login",
          "troubleshooting" in w["next"] and "`setup`" not in w["next"]
          and "sign in" not in w["next"], w["next"])
    w = det(which=only(*py), run=runner(sf_orgs(2)))["workstation"]
    check("sf, python and an org is yes", w["state"] == "yes", w)
    check("the why states no count and no org detail", w["why"] == "sf and Python are present, an unexpired org is listed and the repository files are installed", w["why"])
    w = det(which=only("python"), run=runner(sf_orgs(1)))["workstation"]
    check("python alone is partly", w["state"] == "partly", w)
    w = det(which=only("sf", "python"), run=runner(sf_orgs(1)))["workstation"]
    check("a plain python on PATH counts", w["state"] == "yes", w)
    w = det(which=only("sf", "python3"),
                  run=runner(json.dumps({"result": [{"username": "a"}]})))["workstation"]
    check("a result that is a list of orgs counts", w["state"] == "yes", w)
    for group in ("nonScratchOrgs", "scratchOrgs", "devHubs", "sandboxes", "other"):
        w = det(which=only("sf", "python3"),
                run=runner(json.dumps({"result": {group: [{"username": "a@b.c"}]}})))["workstation"]
        check("an org with a username in " + group + " counts", w["state"] == "yes", w)
    for label, entry in (("no username", {"x": 1}), ("an empty username", {"username": ""}),
                         ("a non-string username", {"username": 5}), ("a null username", {"username": None})):
        w = det(which=only("sf", "python3"),
                run=runner(json.dumps({"result": {"other": [entry]}})))["workstation"]
        check("an entry with " + label + " is not an org", w["state"] == "partly"
              and "no unexpired org was returned" in w["why"], w)
    calls = []

    def recording(cmd, **kw):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    w = det(which=only("python3"), run=recording)["workstation"]
    check("python without sf is partly", w["state"] == "partly", w)
    check("python without sf does not run sf", calls == [], calls)


def test_python_missing_and_expired_orgs():
    run = runner(sf_orgs(1))
    w = det(which=only("sf"), run=run)["workstation"]
    check("sf and an org without python is partly", w["state"] == "partly", w)
    check("the reason names Python", "Python" in w["why"], w["why"])
    check("the next step is the Python one", w["next"] == dd.NEXT_PYTHON + dd.AGAIN, w["next"])
    check("the Python next names no sf pointer", "salesforcecli" not in w["next"], w["next"])
    check("the Python next names no installer command",
          not any(t in dd.NEXT_PYTHON for t in ("brew", "pip", "apt", "pyenv")), dd.NEXT_PYTHON)
    w = det(which=only("sf"), run=runner(sf_orgs(0)))["workstation"]
    check("no org and no python names both next steps and both reasons",
          "sign in with this library's `setup` skill" in w["next"] and dd.NEXT_PYTHON in w["next"]
          and "no unexpired org was returned" in w["why"] and "Python is not on PATH" in w["why"], w)
    check("the run-again line is said once", w["next"].count("run this again") == 1, w["next"])
    w = det(which=only("python3"), run=nothing)["workstation"]
    check("python without sf keeps the sf pointer", "salesforcecli" in w["next"]
          and dd.NEXT_PYTHON not in w["next"], w["next"])
    w = det(which=nothing, run=nothing, repo_root=EMPTY_ROOT)["workstation"]
    check("nothing present is no", w["state"] == "no", w)
    check("neither tool names both next steps",
          "salesforcecli" in w["next"] and dd.NEXT_PYTHON in w["next"], w["next"])
    py = only("sf", "python3")
    w = det(which=py, run=runner(sf_scratch(True)))["workstation"]
    check("expired orgs say no unexpired org was returned", "no unexpired org was returned" in w["why"], w)
    check("only an expired scratch org is not signed in", w["state"] == "partly", w)
    w = det(which=py, run=runner(sf_scratch(True, False)))["workstation"]
    check("a live scratch org beside an expired one counts", w["state"] == "yes", w)
    w = det(which=py, run=runner(sf_scratch(None)))["workstation"]
    check("an entry without isExpired still counts", w["state"] == "yes", w)
    check("isExpired false counts", dd._org_count(sf_scratch(False)) == 1)
    check("expired entries are skipped in the count", dd._org_count(sf_scratch(True, True, False)) == 1)


def test_call_keeps_partial_output_on_timeout():
    for label, partial, want in (("bytes", b"abc\xff", "abc\ufffd"), ("text", "abc", "abc"),
                                 ("None", None, "")):
        def run(cmd, _p=partial, **kw):
            raise subprocess.TimeoutExpired(cmd, 30, output=_p)
        ok, out, timed_out = dd._call(run, ["x"])
        check("a timeout keeps " + label + " output decoded", (ok, out, timed_out) == (False, want, True),
              (ok, out, timed_out))
    ok, out, timed_out = dd._call(lambda cmd, **kw: (_ for _ in ()).throw(OSError("boom")), ["x"])
    check("any other failure is empty and not a timeout", (ok, out, timed_out) == (False, "", False))
    ok, out, timed_out = dd._call(done("out", code=1), ["x"])
    check("a non-zero exit keeps its output", (ok, out, timed_out) == (False, "out", False))


def test_root_search_walks_upward():
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        deep = base / "a" / "b" / "c" / "d" / "e" / "f" / "scripts"
        deep.mkdir(parents=True)
        (base / "a" / "b" / "scripts").mkdir()
        (base / "a" / "b" / "scripts" / "verify_org_state.py").write_text("")
        check("a deeper layout finds the folder with the marker",
              dd._find_root(deep) == (base / "a" / "b").resolve())
        shallow = base / "x" / "scripts"
        shallow.mkdir(parents=True)
        (base / "x" / "scripts" / "verify_org_state.py").write_text("")
        check("a shallow layout finds it too",
              dd._find_root(shallow) == (base / "x").resolve())
        lone = base / "lone" / "skill" / "scripts"
        lone.mkdir(parents=True)
        check("no marker anywhere is None (skill files only)",
              dd._find_root(lone) is None)
        far = base / "far"
        (far / "scripts").mkdir(parents=True)
        (far / "scripts" / "verify_org_state.py").write_text("")
        nest = far
        for name in "12345678":
            nest = nest / name
        nest.mkdir(parents=True)
        check("the marker is found at the 8th parent", dd._find_root(nest) == far.resolve())
        nest = nest / "9"
        nest.mkdir()
        check("the marker is not found at the 9th parent", dd._find_root(nest) is None)
        check("the folder itself is examined", dd._find_root(far) == far.resolve())
    check("the real script location resolves to this repository",
          dd._find_root(SCRIPT) == HERE.parent.resolve())


def test_python_is_present_when_running_and_partly_lists_both():
    run = runner(sf_orgs(0))
    w = det(which=only("sf"), run=run, executable="/usr/bin/python3")["workstation"]
    check("a running Python counts as present", "Python" not in w["why"].split("\n")[-1], w)
    check("no Python next step when one is running", dd.NEXT_PYTHON not in w["next"], w["next"])
    w = det(which=only("sf"), run=run)["workstation"]
    check("with no Python at all the next step stays", dd.NEXT_PYTHON in w["next"], w["next"])
    w = det(which=only("sf", "python3"), run=run)["workstation"]
    check("partly lists present then missing, one line each",
          w["why"] == "present: sf, Python, the repository files\nmissing: no unexpired org was returned, so sign-in is unconfirmed", w["why"])
    w = det(which=nothing, run=nothing, repo_root=EMPTY_ROOT)["workstation"]
    check("a no with nothing present lists only missing", w["why"].startswith("missing: "), w["why"])
    buf = io.StringIO()
    with redirect_stdout(buf), patched_detect(which=only("sf", "python3"), run=runner(sf_orgs(0))):
        dd.main([])
    lines = buf.getvalue().splitlines()
    check("the table shows present and missing lines",
          any("present: sf, Python, the repository files" in ln for ln in lines) and any("missing: no unexpired org" in ln for ln in lines))
    check("no printed line ends in a space", all(ln == ln.rstrip() for ln in lines), lines)


def test_repository_root_is_looked_for_in_both_places():
    py = only("sf", "python3")
    run = runner(sf_orgs(1))
    with TemporaryDirectory() as tmp:
        mine = Path(tmp) / "mine" / "sub"
        mine.mkdir(parents=True)
        (mine.parent / "scripts").mkdir()
        (mine.parent / "scripts" / "verify_org_state.py").write_text("")
        elsewhere = Path(tmp) / "elsewhere"
        elsewhere.mkdir()
        w = det(which=py, run=run, cwd=mine, repo_root=EMPTY_ROOT)["workstation"]
        check("a clone around the current folder counts when none is above the script",
              w["state"] == "yes", w)
        w = det(which=py, run=run, cwd=elsewhere, repo_root=EMPTY_ROOT)["workstation"]
        check("neither place having the marker means only the skill files",
              w["state"] == "partly" and "only the skill files" in w["why"], w)
        out = det(which=only("sf", "python3", "cci"), run=run, cwd=mine, repo_root=ROOT)
        check("both places: the script's root wins for the files; neither is a clone, so build is partly",
              out["workstation"]["state"] == "yes" and out["build"]["state"] == "partly", out)
        clone = Path(tmp) / "clone"
        (clone / "sub").mkdir(parents=True)
        (clone / "cumulusci.yml").write_text("")
        (clone / ".git").mkdir()
        (clone / "scripts").mkdir()
        (clone / "scripts" / "verify_org_state.py").write_text("")
        other = Path(tmp) / "other-project"
        (other / "sub").mkdir(parents=True)
        (other / "cumulusci.yml").write_text("")
        (other / ".git").mkdir()
        out = det(which=only("sf", "python3", "cci"), run=run, cwd=other / "sub", repo_root=ROOT)
        check("an unrelated CumulusCI clone (no repository marker) is not this repository's: build is not yes",
              out["build"]["state"] == "partly" and "not this repository's" in out["build"]["why"], out)
        check("_find_clone needs the marker, unless asked not to",
              dd._find_clone(other / "sub") is None
              and dd._find_clone(other / "sub", require_marker=False) == other.resolve())
        out = det(which=only("sf", "python3"), run=run, cwd=other / "sub", repo_root=ROOT)
        check("an unrelated clone with no cci says so too, and is not open",
              out["build"]["state"] == "no" and "not this repository's" in out["build"]["why"], out)
        out = det(which=only("sf", "python3", "cci"), run=run, cwd=clone / "sub", repo_root=ROOT)
        check("a plugin's files above the script do not mask a clone around the current folder",
              out["workstation"]["state"] == "yes" and out["build"]["state"] == "yes", out)
        check("the clone is found from the current folder when the script root is not one",
              dd._find_clone(clone / "sub") == clone.resolve() and dd._find_clone(elsewhere) is None)
        deep = clone
        for name in "12345678":
            deep = deep / name
        deep.mkdir(parents=True)
        check("a clone 8 parents up is found", dd._find_clone(deep) == clone.resolve())
        (deep / "9").mkdir()
        check("a clone 9 parents up is not (same bound as the files search)",
              dd._find_clone(deep / "9") is None)
        out = det(which=only("sf", "python3", "cci"), run=run, cwd=Path("/nonexistent-dir"), repo_root=ROOT)
        check("no clone anywhere stays partly", out["build"]["state"] == "partly", out)


def test_build_states():
    def bdet(**kw):
        return det(repo_root=EMPTY_ROOT, **kw)

    def mark(folder):
        (folder / "scripts").mkdir(parents=True, exist_ok=True)
        (folder / "scripts" / "verify_org_state.py").write_text("")
    with TemporaryDirectory() as root:
        clone = Path(root) / "clone"
        (clone / "sub" / "deeper").mkdir(parents=True)
        (clone / "cumulusci.yml").write_text("")
        (clone / ".git").mkdir()
        mark(clone)
        plugin = Path(root) / "plugin"
        plugin.mkdir()
        (plugin / "cumulusci.yml").write_text("")
        mark(plugin)
        bare = Path(root) / "bare"
        bare.mkdir()
        mark(bare)
        everything = only("sf", "python3", "cci")
        run = runner(sf_orgs(1))
        check("cci, a working version and cumulusci.yml is yes",
              bdet(which=everything, run=run, cwd=clone)["build"]["state"] == "yes")
        check("a parent folder's cumulusci.yml counts",
              bdet(which=everything, run=run, cwd=clone / "sub" / "deeper")["build"]["state"] == "yes")
        check("cci without a clone is partly",
              bdet(which=everything, run=run, cwd=bare)["build"]["state"] == "partly")
        check("a clone without cci is partly",
              bdet(which=only("sf", "python3"), run=run, cwd=clone)["build"]["state"] == "partly")
        check("cci whose version fails, in a clone, is partly",
              bdet(which=everything, run=runner(sf_orgs(1), cci_code=1), cwd=clone)["build"]["state"] == "partly")
        check("cci that fails, outside a clone, is no",
              bdet(which=everything, run=runner(sf_orgs(1), cci_code=1), cwd=bare)["build"]["state"] == "no")
        check("a cumulusci.yml without .git (a plugin install) is not a clone",
              bdet(which=everything, run=run, cwd=plugin)["build"]["state"] == "partly")
        gitfile = Path(root) / "wt"
        gitfile.mkdir()
        (gitfile / "cumulusci.yml").write_text("")
        mark(gitfile)
        (gitfile / ".git").write_text("gitdir: elsewhere")
        out = bdet(which=everything, run=run, cwd=gitfile)
        check("a .git file (worktree) is not a build root: build is partly",
              out["build"]["state"] == "partly", out)
        check("the worktree why says so and names the fix",
              "worktree" in out["build"]["why"] and "main checkout" in out["build"]["why"], out["build"])
        check("a worktree still satisfies the workstation door (the files are there)",
              out["workstation"]["state"] == "yes", out)
        out = det(which=everything, run=run, cwd=Path("/nonexistent-dir"), repo_root=gitfile)
        check("a worktree beside the script, current folder in no repository: build is partly, no cd step",
              out["build"]["state"] == "partly" and "cd " not in out["build"]["next"]
              and out["workstation"]["state"] == "yes", out)
        main = Path(root) / "main"
        nested = main / ".claude" / "worktrees" / "x"
        (nested / "sub").mkdir(parents=True)
        (main / "docs" / "plain").mkdir(parents=True)
        for folder in (main, nested):
            (folder / "cumulusci.yml").write_text("")
            mark(folder)
        (main / ".git").mkdir()
        (nested / ".git").write_text("gitdir: elsewhere")
        for label, kw in (("the current folder", dict(cwd=nested, repo_root=EMPTY_ROOT)),
                          ("a subfolder of it", dict(cwd=nested / "sub", repo_root=EMPTY_ROOT))):
            out = det(which=everything, run=run, **kw)
            check("a worktree nested under a main clone (%s) is a worktree, not the parent clone" % label,
                  out["build"]["state"] == "partly" and "worktree" in out["build"]["why"]
                  and out["workstation"]["state"] == "yes", out)
        out = det(which=everything, run=run, cwd=main / "docs" / "plain", repo_root=EMPTY_ROOT)
        check("a plain subfolder of a main clone (no .git of its own) is still a clone",
              out["build"]["state"] == "yes", out)
        check("build yes always names validate_setup as the check of the toolchain's versions, SFDMU included",
              out["build"]["next"] == dd.NEXT_VALIDATE and "cci task run validate_setup" in out["build"]["next"]
              and "SFDMU" in out["build"]["next"], out["build"])
        check("build yes claims only a clone with cci, not the whole toolchain",
              "toolchain" not in out["build"]["why"] and "cci" in out["build"]["why"], out["build"])
        check("the nearest .git entry decides in _find_clone and _find_worktree",
              dd._find_clone(nested / "sub") is None and dd._find_worktree(nested / "sub") == nested.resolve()
              and dd._find_clone(main / "docs" / "plain") == main.resolve()
              and dd._find_worktree(main / "docs" / "plain") is None)
        check("a worktree without cci is closed for build",
              bdet(which=only("sf", "python3"), run=run, cwd=gitfile)["build"]["state"] == "no")
        check("_find_clone wants a .git directory; a worktree is found separately",
              dd._find_clone(gitfile) is None and dd._find_worktree(gitfile) == gitfile.resolve()
              and dd._find_clone(clone) == clone.resolve())
        offline = lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 1 if cmd[0] == "cci" else 0, sf_orgs(1) if cmd[0] == "sf" else "CumulusCI version 3.0\nPyPI unreachable", "")
        check("cci that prints its version but exits non-zero (offline) works",
              bdet(which=everything, run=offline, cwd=clone)["build"]["state"] == "yes")
        check("neither half is no",
              bdet(which=only("sf"), run=run, cwd=bare)["build"]["state"] == "no")
        timeout = runner(sf_orgs(1))

        def run_cci_hangs(cmd, **kw):
            if cmd[0] == "cci":
                raise subprocess.TimeoutExpired("cci", 30)
            return timeout(cmd, **kw)
        check("cci that hangs does not raise",
              bdet(which=everything, run=run_cci_hangs, cwd=clone)["build"]["state"] == "partly")
        banner = b"CumulusCI version 3.0\n"
        for label, partial, want in (("bytes banner", banner, "yes"), ("text banner", banner.decode(), "yes"),
                                     ("banner with bad bytes", b"\xff" + banner, "yes"),
                                     ("no output (None)", None, "partly"),
                                     ("unrelated output", b"Checking PyPI", "partly")):
            def run_cci_stalls(cmd, _p=partial, **kw):
                if cmd[0] == "cci":
                    raise subprocess.TimeoutExpired("cci", 30, output=_p)
                return timeout(cmd, **kw)
            check("cci that prints a banner then stalls: " + label,
                  bdet(which=everything, run=run_cci_stalls, cwd=clone)["build"]["state"] == want)
        check("build next names the toolchain skill",
              "toolchain" in bdet(which=nothing, run=run, cwd=bare)["build"]["next"])


def test_current_folder_decides_where_builds_run():
    """Builds run from the current folder, so its checkout outranks the script's own clone."""
    everything = only("sf", "python3", "cci")
    run = runner(sf_orgs(1))
    with TemporaryDirectory() as root:
        main, wt = Path(root) / "main", Path(root) / "wt"
        nested = main / ".claude" / "worktrees" / "x"
        other, plain = Path(root) / "other-project", Path(root) / "plain-repo"
        for folder in (main, wt, nested, other, plain):
            (folder / "sub").mkdir(parents=True)
        for folder in (main, wt, nested):
            (folder / "cumulusci.yml").write_text("")
            (folder / "scripts").mkdir()
            (folder / "scripts" / "verify_org_state.py").write_text("")
        (other / "cumulusci.yml").write_text("")
        (main / ".git").mkdir()
        (other / ".git").mkdir()
        (plain / ".git").mkdir()
        (wt / ".git").write_text("gitdir: elsewhere")
        (nested / ".git").write_text("gitdir: elsewhere")
        for label, cwd in (("a worktree", wt), ("a subfolder of a worktree", wt / "sub"),
                           ("a worktree nested under that clone", nested / "sub")):
            out = det(which=everything, run=run, cwd=cwd, repo_root=main)
            check("script in the main clone, current folder in %s: build is partly, run from the main checkout"
                  % label, out["build"]["state"] == "partly" and "worktree" in out["build"]["why"]
                  and "main checkout" in out["build"]["why"] and out["workstation"]["state"] == "yes", out)
        out = det(which=everything, run=run, cwd=main / "sub", repo_root=wt)
        check("script in a worktree, current folder in the main clone: build is yes",
              out["build"]["state"] == "yes", out)
        cd_main = "cd %s and run this again from there." % shlex.quote(str(main.resolve()))
        deep = wt
        for name in "123456789":
            deep = deep / name
        deep.mkdir(parents=True)
        (main / ".git" / "objects").mkdir()
        for label, cwd in (("a folder in no repository", Path("/nonexistent-dir")),
                           ("an unrelated repository", plain / "sub"),
                           ("a folder 9 levels inside a worktree", deep),
                           ("the main clone's .git folder", main / ".git" / "objects")):
            out = det(which=everything, run=run, cwd=cwd, repo_root=main)
            check("script in the main clone, current folder in %s: build is partly, next is to cd to the clone"
                  % label, out["build"]["state"] == "partly" and out["build"]["next"] == cd_main
                  and "toolchain" not in out["build"]["next"], out["build"])
        out = det(which=only("sf", "python3"), run=run, cwd=plain / "sub", repo_root=main)
        check("the same without cci: build is no, next is the toolchain skill and then the cd step",
              out["build"]["state"] == "no" and "toolchain" in out["build"]["next"]
              and cd_main in out["build"]["next"], out["build"])
        check("a folder inside .git is in no working tree", dd._nearest_git(main / ".git" / "objects") is None)
        out = det(which=everything, run=run, cwd=Path("/nonexistent-dir"), repo_root=wt)
        check("current folder in no repository, script in a worktree: build is partly, no cd step",
              out["build"]["state"] == "partly" and "cd " not in out["build"]["next"], out)
        out = det(which=everything, run=run, cwd=other / "sub", repo_root=main)
        check("script in the main clone, current folder in another project's clone: not this repository's",
              out["build"]["state"] == "partly" and "not this repository's" in out["build"]["why"]
              and out["build"]["next"] == cd_main, out)
        out = det(which=everything, run=run, cwd=wt, repo_root=main)
        check("the worktree why calls a .git file a worktree or a submodule",
              ".git is a file (a worktree or a submodule)" in out["build"]["why"], out["build"])
        locked = wt / "locked"
        locked.mkdir()
        locked.chmod(0)
        try:
            out = det(which=everything, run=run, cwd=locked, repo_root=main)
        finally:
            locked.chmod(0o755)
        check("an unreadable folder in a worktree is never build yes", out["build"]["state"] == "partly", out)


def _repo_copy(folder, git):
    """The files the detector looks at, at `folder`, with or without a .git folder."""
    (folder / "sub").mkdir(parents=True)
    (folder / "cumulusci.yml").write_text("")
    (folder / "scripts").mkdir()
    (folder / "scripts" / "verify_org_state.py").write_text("")
    if git:
        (folder / ".git").mkdir()
    return folder


def test_a_plugin_copy_is_never_a_clone():
    """The folders each client was measured to make: Codex keeps .git in its cache copy, and both
    clients keep a full clone of the marketplace. None is a place to build from."""
    run = runner(sf_orgs(1))
    tools = (("with cci", only("sf", "python3", "cci"), "partly"),
             ("without cci", only("sf", "python3"), "no"))
    with TemporaryDirectory() as root:
        base = Path(root)
        own = base / "own"
        own.mkdir()
        name = Path("rlm-base") / "revenue-cloud-foundations"
        copies = (
            ("Codex plugin copy", base / ".codex" / "plugins" / "cache" / name / "local", True),
            ("Codex marketplace clone", base / ".codex" / ".tmp" / "marketplaces" / "rlm-base", True),
            ("Claude Code plugin copy", base / ".claude" / "plugins" / "cache" / name / "abc123", False),
            ("Claude Code marketplace clone", base / ".claude" / "plugins" / "marketplaces" / "rlm-base", True))
        for label, folder, git in copies:
            _repo_copy(folder, git)
            for tool, which, state in tools:
                for place, cwd in (("the person's own folder", own), ("that folder", folder),
                                   ("a subfolder of it", folder / "sub")):
                    out = det(which=which, run=run, cwd=cwd, repo_root=folder)
                    b = out["build"]
                    check(f"{label} {tool}, run from {place}: build is {state}, with no cd into the copy",
                          b["state"] == state and str(folder.resolve()) not in b["next"]
                          and "validate_setup" not in b["next"], b)
                    check(f"{label} {tool}, run from {place}: the next step is the person's own folder, then a clone",
                          b["next"] == dd.NEXT_BUILD_PLUGIN and "your own folder" in b["next"]
                          and "toolchain" in b["next"], b)
                    check(f"{label} {tool}, run from {place}: the why names the plugin's copy",
                          "plugin" in b["why"], b)
                    check(f"{label} {tool}, run from {place}: its files still open workstation",
                          out["workstation"]["state"] == "yes", out["workstation"])
        clone = _repo_copy(base / "clone", True)
        for tool, which, inside in (("with cci", tools[0][1], "yes"), ("without cci", tools[1][1], "partly")):
            b = det(which=which, run=run, cwd=clone / "sub", repo_root=clone)["build"]
            check(f"a real clone {tool}, run from inside it: build is {inside}", b["state"] == inside, b)
            b = det(which=which, run=run, cwd=own, repo_root=clone)["build"]
            check(f"a real clone {tool}, run from another folder: the cd step names the clone",
                  dd.NEXT_CD % shlex.quote(str(clone.resolve())) in b["next"], b)
            for label, folder, _ in copies:
                b = det(which=which, run=run, cwd=clone / "sub", repo_root=folder)["build"]
                check(f"a real clone {tool}, script in the {label}: build is {inside}", b["state"] == inside, b)
        b = det(which=tools[0][1], run=run, cwd=copies[0][1], repo_root=clone)["build"]
        check("script in a real clone, current folder in a plugin copy: the cd step names the real clone",
              b["state"] == "partly" and "plugin" in b["why"]
              and b["next"] == dd.NEXT_CD % shlex.quote(str(clone.resolve())), b)
        worktree = _repo_copy(base / "worktree", False)
        (worktree / ".git").write_text("gitdir: elsewhere")
        b = det(which=tools[0][1], run=run, cwd=worktree, repo_root=copies[0][1])["build"]
        check("script in a plugin copy, current folder in a worktree: still sent to the main checkout",
              b["state"] == "partly" and "main checkout" in b["why"] and b["next"] == dd.NEXT_BUILD, b)
        b = det(which=tools[0][1], run=run, cwd=copies[0][1], repo_root=worktree)["build"]
        check("script in a worktree, current folder in a plugin copy: sent to the person's own folder",
              b["state"] == "partly" and "in a plugin's copy" in b["why"]
              and b["next"] == dd.NEXT_BUILD_PLUGIN, b)
        cache = base / ".codex" / "plugins" / "cache"
        b = det(which=tools[0][1], run=run, cwd=cache, repo_root=ROOT)["build"]
        check("the current folder is plugins/cache itself: sent to the person's own folder",
              b["state"] == "partly" and "in a plugin's copy" in b["why"]
              and b["next"] == dd.NEXT_BUILD_PLUGIN, b)
        cased = _repo_copy(base / "cased" / "Plugins" / "Cache" / "x", True)
        for place, cwd in (("the person's own folder", own), ("that folder", cased)):
            b = det(which=tools[0][1], run=run, cwd=cwd, repo_root=cased)["build"]
            check("a copy reached as Plugins/Cache, run from %s: still a plugin copy" % place,
                  b["state"] == "partly" and "plugin's copy" in b["why"]
                  and b["next"] == dd.NEXT_BUILD_PLUGIN, b)
        other = base / "other-project"
        (other / ".git").mkdir(parents=True)
        (other / "cumulusci.yml").write_text("")
        b = det(which=tools[0][1], run=run, cwd=other, repo_root=copies[0][1])["build"]
        check("script in a plugin copy, current folder in another project's clone: neither is a build root",
              b["state"] == "partly" and "not this repository's" in b["why"]
              and b["next"] == dd.NEXT_BUILD_PLUGIN, b)
        link = base / "link"
        link.symlink_to(copies[0][1])
        b = det(which=tools[0][1], run=run, cwd=link, repo_root=link)["build"]
        check("a link to a plugin copy is still a plugin copy", b["next"] == dd.NEXT_BUILD_PLUGIN, b)
        for parts in (("plugins", "x", "cache"), ("my-plugins", "cache"), ("plugins", "cache2"),
                      ("marketplaces",), ("work", "marketplaces")):
            near = _repo_copy(base.joinpath("near", *parts) / "clone", True)
            b = det(which=tools[0][1], run=run, cwd=near, repo_root=near)["build"]
            check("a clone under %s is an ordinary clone" % "/".join(parts), b["state"] == "yes", b)


def test_repo_files_and_build_cap():
    py = ("sf", "python3", "cci")
    run = runner(sf_orgs(1))
    w = det(which=only(*py), run=run, repo_root=EMPTY_ROOT)["workstation"]
    check("a skills-only install is partly", w["state"] == "partly", w)
    check("it says only the skill files are installed", "only the skill files" in w["why"], w["why"])
    check("it names the discovery guide",
          "https://github.com/bgaldino/rlm-base-dev/tree/main/docs/guides/agent-skill-discovery.md"
          in w["next"], w["next"])
    w = det(which=only(*py), run=run, repo_root=ROOT)["workstation"]
    check("with the marker file it is yes", w["state"] == "yes", w)
    w = det(which=only(*py), run=run, repo_root=Path("/nonexistent-dir"))["workstation"]
    check("a missing root is partly, no raise", w["state"] == "partly", w)
    with TemporaryDirectory() as root:
        clone = Path(root)
        (clone / "cumulusci.yml").write_text("")
        (clone / ".git").mkdir()
        (clone / "scripts").mkdir()
        (clone / "scripts" / "verify_org_state.py").write_text("")
        out = det(which=only("sf", "cci"), run=run, cwd=clone, repo_root=EMPTY_ROOT)
        check("build is capped at workstation partly", out["build"]["state"] == "partly", out)
        check("the cap is explained", "includes workstation" in out["build"]["why"], out["build"])
        out = det(which=only(*py), run=run, cwd=clone, repo_root=EMPTY_ROOT)
        check("build is yes when workstation is yes", out["build"]["state"] == "yes", out)
    out = det(which=only("sf", "cci"), run=run, cwd=Path("/nonexistent-dir"))
    check("build is never above workstation", dd.RANK[out["build"]["state"]] <= dd.RANK[out["workstation"]["state"]], out)
    t = det(which=only("sf", "python3"), run=runner(subprocess.TimeoutExpired("sf", 30)))["workstation"]
    check("a timeout next says run again, then toolchain, not setup",
          "again" in t["next"] and "toolchain" in t["next"] and "login" not in t["next"], t["next"])


def test_deleted_current_folder():
    def boom():
        raise FileNotFoundError("gone")
    before = inspect.getattr_static(Path, "cwd")
    with mock.patch.object(Path, "cwd", staticmethod(boom)):
        out = det(which=only("sf", "python3", "cci"), run=runner(sf_orgs(1)))
        buf = io.StringIO()
        with redirect_stdout(buf), patched_detect(which=only("sf", "python3", "cci"),
                                                  run=runner(sf_orgs(1))):
            code = dd.main([])
    check("Path.cwd is the real classmethod again after the patch",
          inspect.getattr_static(Path, "cwd") is before and Path.cwd() == Path(os.getcwd()))
    check("a deleted cwd does not raise and build is partly", out["build"]["state"] == "partly", out)
    check("main still exits 0 when cwd is gone", code == 0)


def test_an_odd_git_entry_is_no_worktree():
    with TemporaryDirectory() as root:
        for label, make in (("a FIFO", lambda git: os.mkfifo(git)),
                            ("a broken symlink", lambda git: os.symlink("nowhere", git))):
            folder = Path(root) / label.replace(" ", "-")
            (folder / "scripts").mkdir(parents=True)
            (folder / "cumulusci.yml").write_text("")
            (folder / "scripts" / "verify_org_state.py").write_text("")
            make(folder / ".git")
            check(f"{label} as .git is not a worktree", dd._find_worktree(folder) is None)
            check(f"{label} as .git is not a clone", dd._find_clone(folder) is None)
            out = det(which=only("sf", "python3", "cci"), run=runner(sf_orgs(1)), cwd=folder,
                      repo_root=EMPTY_ROOT)
            check(f"{label} as .git: the build why does not call it a worktree",
                  "worktree" not in out["build"]["why"], out["build"])
    with TemporaryDirectory() as root:
        folder = Path(root) / "wt"
        folder.mkdir()
        (folder / "cumulusci.yml").write_text("")
        (folder / "scripts").mkdir()
        (folder / "scripts" / "verify_org_state.py").write_text("")
        (folder / ".git").write_text("gitdir: elsewhere")
        check("a regular .git file is still a worktree", dd._find_worktree(folder) == folder.resolve())


def test_commands_and_privacy():
    seen = []

    def run(cmd, **kw):
        seen.append((list(cmd), kw))
        return subprocess.CompletedProcess(cmd, 0, sf_orgs(1) if cmd[0] == "sf" else "CumulusCI version 3.0", "")
    out = det(which=only("sf", "python3", "cci"), run=run, cwd=Path("/nonexistent-dir"))
    cmds = [c for c, _ in seen]
    check("only sf org list and cci version run",
          sorted(map(tuple, cmds)) == [("cci", "version"),
                                       ("sf", "org", "list", "--json", "--skip-connection-status")], cmds)
    check("both commands get stdin=DEVNULL", all(kw.get("stdin") == subprocess.DEVNULL for _, kw in seen))
    timeouts = {c[0]: kw.get("timeout") for c, kw in seen}
    check("sf and cci get 30 s each", timeouts == {"sf": 30, "cci": 30}, timeouts)
    check("one timeout constant serves both tools", dd.TIMEOUT == 30 and not hasattr(dd, "SF_TIMEOUT"))
    buf = io.StringIO()
    with redirect_stdout(buf), patched_detect(which=only("sf", "python3"), run=runner(sf_orgs(1)),
                                              cwd=Path("/nonexistent-dir")):
        code = dd.main([])
    check("main exits 0", code == 0)
    for door in ("workstation", "build"):
        for key in ("why", "next"):
            check("no org detail in " + door + " " + key,
                  SECRET not in out[door][key] and "00D" not in out[door][key])
    printed = io.StringIO()
    with redirect_stdout(printed), patched_detect(which=only("sf", "python3"),
                                                  run=runner(sf_orgs(1)),
                                                  cwd=Path("/nonexistent-dir")):
        code = dd.main([])
    text = printed.getvalue()
    check("main exits 0 whatever it finds", code == 0)
    check("the table names every detectable door", all(d in text for d in ("knowledge", "workstation", "build")))
    check("the output says mcp cannot be detected by a script",
          "mcp" in text and "cannot be detected" in text)
    check("the output names the tools the agent looks for",
          "discover" in text and "dispatch_readonly" in text)
    check("the output carries no org detail", SECRET not in text and "00D" not in text and "x.example" not in text)


def test_arguments_run_nothing():
    ran = []
    real = dd.detect
    dd.detect = lambda **_: ran.append("detect")
    try:
        for args, code in ((["--help"], 0), (["-h"], 0), (["install"], 2), (["--json"], 2)):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    got = "returned %s" % dd.main(args)
                except SystemExit as exc:
                    got = exc.code
            check("%s exits %d" % (args[0], code), got == code, got)
            if code:
                check("%s is named in the refusal, and nothing else is printed" % args[0],
                      args[0] in err.getvalue() and out.getvalue() == "", err.getvalue())
            else:
                check("%s prints the whole docstring" % args[0], dd.__doc__.strip() in out.getvalue(), out.getvalue())
        with mock.patch.object(sys, "argv", ["detect_doors.py", "install"]), redirect_stderr(io.StringIO()):
            try:
                got = "returned %s" % dd.main()
            except SystemExit as exc:
                got = exc.code
        check("an argument on the real command line exits 2", got == 2, got)
    finally:
        dd.detect = real
    check("an argument runs no detection", ran == [], ran)


def test_sentinel_catches_an_unpatched_run():
    # Remove only what this test adds: a call an earlier test leaked must still be there
    # for test_zz_nothing_started_a_real_process to report.
    before = len(REAL_CALLS)
    dd.detect(which=only("sf", "python3", "cci"), cwd=Path("/nonexistent-dir"), repo_root=ROOT)
    check("the sentinel catches a detect() that was not given a runner", len(REAL_CALLS) > before, REAL_CALLS)
    del REAL_CALLS[before:]


def test_source_is_self_contained_and_never_installs():
    source = SCRIPT.read_text()
    tree = ast.parse(source)
    stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else {
        "__future__", "argparse", "json", "os", "shlex", "shutil", "subprocess", "sys", "pathlib", "typing"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            check("no relative import", node.level == 0)
            imported.add((node.module or "").split(".")[0])
    check("it imports at least json and subprocess", {"json", "subprocess"} <= imported, imported)
    check("every import is standard library", imported <= stdlib, sorted(imported - stdlib))
    args = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    check("no subprocess argument installs or signs in",
          not any(a in ("install", "login", "auth", "plugins", "pip", "brew", "npm", "pipx") or
                  a.startswith(("install", "login")) for a in args),
          [a for a in args if "install" in a or "login" in a])
    check("it parses as Python 3.9 syntax", ast.parse(source, feature_version=(3, 9)) is not None)


def test_zz_nothing_started_a_real_process():
    check("no test reached the real subprocess.run", REAL_CALLS == [], REAL_CALLS)


if __name__ == "__main__":
    harness = Harness("detect_doors", expected=301)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
