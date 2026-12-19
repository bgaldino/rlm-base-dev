#!/usr/bin/env python
"""Offline checks for scripts/_output_root.py, the one rule for where scripts write.

A plugin install copies the whole repository into the harness's plugin cache, so a script run
from there must not write there. The rule, first match: RLM_OUTPUT_ROOT (created if missing);
the current folder when it is not the repository or inside it; else the repository root. A clone
used from its own root therefore behaves exactly as before.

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
        with setting(elsewhere, env=""):
            check("an empty RLM_OUTPUT_ROOT is ignored", oroot.output_root(repo) == elsewhere)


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


if __name__ == "__main__":
    harness = Harness("output_root", expected=9)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
