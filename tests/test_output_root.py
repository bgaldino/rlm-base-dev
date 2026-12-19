#!/usr/bin/env python
"""Offline checks for scripts/_output_root.py, the one rule for where scripts write.

A plugin install copies the whole repository into the harness's plugin cache, so a script run
from there must not write there. The rule, first match: RLM_OUTPUT_ROOT (created if missing);
the current folder when it is not the repository or inside it; else the repository root. A clone
run from its own root or a folder inside it writes where it always did; from any other folder,
output goes to that folder.

Run: python tests/test_output_root.py   (stdlib only; no org, no network)
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = Path(HERE).parent
sys.path.insert(0, HERE)

from _harness import Harness  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


oroot = load("_output_root_under_test", "scripts/_output_root.py")


@contextlib.contextmanager
def setting(cwd, env=None):
    """Run with the given cwd and RLM_OUTPUT_ROOT (None unsets it); restore both after."""
    old_cwd, old_env = os.getcwd(), os.environ.get("RLM_OUTPUT_ROOT")
    os.chdir(cwd)
    if env is None:
        os.environ.pop("RLM_OUTPUT_ROOT", None)
    else:
        os.environ["RLM_OUTPUT_ROOT"] = str(env)
    try:
        yield
    finally:
        os.chdir(old_cwd)
        if old_env is None:
            os.environ.pop("RLM_OUTPUT_ROOT", None)
        else:
            os.environ["RLM_OUTPUT_ROOT"] = old_env


def test_rule():
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        repo, elsewhere = base / "repo", base / "elsewhere"
        (repo / "scripts").mkdir(parents=True)
        elsewhere.mkdir()
        with setting(repo):
            check("cwd is the repo root: the repo root", oroot.output_root(repo) == repo)
        with setting(repo / "scripts"):
            check("cwd inside the repo: the repo root", oroot.output_root(repo) == repo)
        with setting(elsewhere):
            check("cwd outside the repo: the current folder", oroot.output_root(repo) == elsewhere)
        custom = base / "made" / "here"
        with setting(elsewhere, env=custom):
            got = oroot.output_root(repo)
            check("RLM_OUTPUT_ROOT wins and is created", got == custom and custom.is_dir())
        with setting(repo, env=custom):
            check("RLM_OUTPUT_ROOT wins from inside the repo too", oroot.output_root(repo) == custom)
        with setting(elsewhere, env="rel/out"):
            got = oroot.output_root(repo)
            check("a relative RLM_OUTPUT_ROOT is resolved against the current folder",
                  got.is_absolute() and got == elsewhere / "rel" / "out" and got.is_dir(), got)
        saved_home = os.environ.get("HOME")
        os.environ["HOME"] = str(base)
        try:
            with setting(elsewhere, env="~/tilde/out"):
                got = oroot.output_root(repo)
                check("a ~ RLM_OUTPUT_ROOT is expanded and absolute",
                      got == base / "tilde" / "out" and got.is_dir(), got)
        finally:
            if saved_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved_home
        with setting(elsewhere, env=""):
            check("an empty RLM_OUTPUT_ROOT is ignored", oroot.output_root(repo) == elsewhere)


def test_plugin_cache_copy():
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        repo = base / ".claude" / "plugins" / "cache" / "rlm-base" / "revenue-cloud-foundations" / "abc"
        (repo / "scripts").mkdir(parents=True)
        elsewhere = base / "elsewhere"
        elsewhere.mkdir()
        for inside in (repo, repo / "scripts"):
            with setting(inside):
                try:
                    oroot.output_root(repo)
                    raised = None
                except OSError as exc:
                    raised = exc
            check(f"cache-like repo, cwd {inside.name}, no variable: refused with an OSError",
                  isinstance(raised, oroot.PluginCacheOutputError)
                  and "RLM_OUTPUT_ROOT" in str(raised) and "own folder" in str(raised), raised)
        with setting(elsewhere):
            check("cache-like repo, cwd outside: the current folder", oroot.output_root(repo) == elsewhere)
        custom = base / "chosen"
        with setting(repo, env=custom):
            check("cache-like repo, variable set: the variable", oroot.output_root(repo) == custom)
        plain = base / "plugins" / "other" / "cache2"
        plain.mkdir(parents=True)
        with setting(plain):
            check("plugins and cache not consecutive: an ordinary clone, unchanged",
                  oroot.output_root(plain) == plain)


def test_verify_org_state_default():
    vos = load("vos_under_test", "scripts/verify_org_state.py")
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        elsewhere = base / "elsewhere"
        elsewhere.mkdir()
        expect = base / "expect.json"
        expect.write_text(json.dumps({"label": "probe", "checks": [{"sobject": "Product2", "match": {"Name": "P"},
                                                                  "fields": {"Description": "E"}}]}), encoding="utf-8")
        saved = vos.subprocess.run

        class Result:
            returncode, stderr = 0, ""
            stdout = json.dumps({"status": 0, "result": {"totalSize": 1,
                                                         "records": [{"Id": "00D000000000001EAA",
                                                                     "Description": "E"}]}})

        vos.subprocess.run = lambda *_a, **_k: Result()
        try:
            err = io.StringIO()
            with setting(elsewhere), contextlib.redirect_stdout(io.StringIO()):
                vos.main(["--target-org", "x", "--expect", str(expect)])
            check("the receipt lands under the current folder", any((elsewhere / ".readback").glob("*.json")))
            blocker = base / "file"
            blocker.write_text("x", encoding="utf-8")
            with setting(elsewhere, env=blocker / "sub"), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(err):
                code = vos.main(["--target-org", "x", "--expect", str(expect)])
            lines = [l for l in err.getvalue().splitlines() if l.strip()]
            check("an unwritable output folder exits non-zero", code != 0)
            check("and says so in one line naming the folder",
                  len(lines) == 1 and str(blocker / "sub") in lines[0] and "Traceback" not in err.getvalue(),
                  err.getvalue())
        finally:
            vos.subprocess.run = saved


def test_verify_org_state_plugin_cache_refusal():
    vos = load("vos_cache", "scripts/verify_org_state.py")
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        expect = base / "expect.json"
        expect.write_text(json.dumps({"label": "probe", "checks": [{"sobject": "Product2",
                          "match": {"Name": "P"}, "fields": {"Description": "E"}}]}), encoding="utf-8")
        saved, saved_repo = vos.subprocess.run, vos.REPO
        cache_repo = base / "plugins" / "cache" / "x" / "y"
        cache_repo.mkdir(parents=True)

        class Result:
            returncode, stderr = 0, ""
            stdout = json.dumps({"status": 0, "result": {"totalSize": 1, "records": [
                {"Id": "00D000000000001EAA", "Description": "E"}]}})

        vos.subprocess.run = lambda *_a, **_k: Result()
        vos.REPO = cache_repo
        err = io.StringIO()
        try:
            with setting(cache_repo):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = vos.main(["--target-org", "x", "--expect", str(expect)])
        finally:
            vos.subprocess.run, vos.REPO = saved, saved_repo
        lines = [l for l in err.getvalue().splitlines() if l.strip()]
        check("a plugin-cache refusal exits non-zero", code != 0)
        check("and says no output folder was chosen, with the refusal's message, not 'not accessible'",
              any(l.startswith("no output folder chosen: ") and "plugin cache" in l for l in lines)
              and "not accessible" not in err.getvalue(), err.getvalue())


def test_symlinked_and_deleted_cwd():
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        repo, elsewhere = base / "repo", base / "elsewhere"
        (repo / "scripts").mkdir(parents=True)
        elsewhere.mkdir()
        into_repo, out_link = base / "into_repo", base / "out_link"
        into_repo.symlink_to(repo / "scripts", target_is_directory=True)
        out_link.symlink_to(elsewhere, target_is_directory=True)
        with setting(into_repo):
            check("cwd reached by a link into the repo: the repo root", oroot.output_root(repo) == repo)
        with setting(out_link):
            check("cwd reached by a link outside the repo: the real folder",
                  oroot.output_root(repo) == elsewhere)
        gone = base / "gone"
        gone.mkdir()
        with setting(gone):
            gone.rmdir()
            try:
                oroot.output_root(repo)
                raised = False
            except OSError:
                raised = True
        check("a deleted cwd raises OSError, not a traceback of another kind", raised)


def test_verify_org_state_deleted_cwd():
    vos = load("vos_gone", "scripts/verify_org_state.py")
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        expect = base / "expect.json"
        expect.write_text(json.dumps({"label": "probe", "checks": [{"sobject": "Product2",
                          "match": {"Name": "P"}, "fields": {"Description": "E"}}]}), encoding="utf-8")
        gone = base / "gone"
        gone.mkdir()
        saved = vos.subprocess.run

        class Result:
            returncode, stderr = 0, ""
            stdout = json.dumps({"status": 0, "result": {"totalSize": 1, "records": [
                {"Id": "00D000000000001EAA", "Description": "E"}]}})

        vos.subprocess.run = lambda *_a, **_k: Result()
        err = io.StringIO()
        try:
            with setting(gone):
                gone.rmdir()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = vos.main(["--target-org", "x", "--expect", str(expect)])
        finally:
            vos.subprocess.run = saved
        lines = [l for l in err.getvalue().splitlines() if l.strip()]
        check("a deleted cwd exits non-zero", code != 0)
        check("and one line says where it tried to write",
              len(lines) == 1 and "current folder (not accessible)" in lines[0], err.getvalue())


if __name__ == "__main__":
    harness = Harness("output_root", expected=23)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
