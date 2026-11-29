#!/usr/bin/env python3
"""Offline tests for scripts/ai/check_commit_signatures.py.

No network: the GitHub API is a fixture, either an in-process stand-in for `gh_json` or a
stub `gh` executable on PATH (which drives the real subprocess path and exit codes).

Pins the exit contract the workflow's retry loop depends on: 0 all verified, 1 at least one
commit unverified, 2 tool error (API failure, missing `gh`, more than 250 commits, or a
commit list that does not match the PR's count). Retrying is safe only because a finding
is never a 2.

Usage: python tests/test_commit_signatures.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "ai" / "check_commit_signatures.py"

spec = importlib.util.spec_from_file_location("check_commit_signatures", SCRIPT)
sigs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sigs)

PASSED = 0
FAILED = []


def check(name, condition, detail=""):
    global PASSED
    if condition:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED.append(name)
        print(f"[FAIL] {name}" + (f"\n       {detail}" if detail else ""))


def commit(sha, verified=True, reason="valid", name="Ada Author", login="ada",
           message="feat: a change\n\nbody"):
    c = {"sha": sha, "author": {"login": login} if login else None,
         "commit": {"author": {"name": name}, "message": message,
                    "verification": {"verified": verified, "reason": reason}}}
    return c


def api(commits, count=None, base="main"):
    """A fake `gh_json` serving one PR, paged the way GitHub pages it."""
    calls = []

    def get(path):
        calls.append(path)
        if path == "repos/o/r/pulls/7":
            return {"commits": len(commits) if count is None else count, "base": {"ref": base}}
        if path.startswith("repos/o/r/pulls/7/commits?"):
            query = dict(p.split("=") for p in path.split("?", 1)[1].split("&"))
            size, page = int(query["per_page"]), int(query["page"])
            return commits[(page - 1) * size:page * size]
        raise sigs.ToolError(f"unexpected path {path}")

    get.calls = calls
    return get


def run(get, argv=("--pr", "7", "--repo", "o/r")):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = sigs.main(list(argv), get=get)
    return code, out.getvalue(), err.getvalue()


print("Verdicts")
code, out, _ = run(api([commit("a" * 40), commit("b" * 40)]))
check("an all-verified PR exits 0", code == 0, out)
check("and says how many commits it checked", "all 2 commit(s)" in out, out)

code, out, _ = run(api([commit("a" * 40),
                        commit("615d9301" + "0" * 32, verified=False, reason="unsigned",
                               name="Tony Example", login="tonyexample",
                               message="fix: unsigned work")]))
check("one unsigned commit exits 1", code == 1, out)
check("the failure names the offending SHA", "615d93010000" in out, out)
check("and its author, by name and login", "Tony Example (tonyexample)" in out, out)
check("and GitHub's reason", "reason: unsigned" in out, out)
check("and says how to re-sign, against the PR's base",
      "base=main\n" in out and 'git merge-base HEAD "upstream/$base"' in out
      and "commit --amend --no-edit --no-verify -S" in out and "gpg.format ssh" in out, out)
# CONTRIBUTING.md is the source of the re-sign commands; printing a different form is how the
# fork case went wrong once (a push aimed at `upstream`).
contributing = (REPO / "CONTRIBUTING.md").read_text(encoding="utf-8")
resign = [ln.strip() for ln in sigs.REMEDY.splitlines()
          if ln.strip().startswith(("git fetch", "git rebase", "git push"))]
check("the printed re-sign commands are CONTRIBUTING.md's, line for line",
      len(resign) == 3 and all(ln in contributing for ln in resign), resign)
check("and the push goes to origin, the contributor's own remote",
      "git push --force-with-lease origin HEAD" in resign, resign)
# Step 1 too: `--amend` re-signs as the current user.email, so leaving that line out made the
# printed fix fail again for the email reasons (no_user, unverified_email, bad_email).
setup = [ln.strip() for ln in sigs.REMEDY.splitlines() if ln.strip().startswith("git config")]
check("the printed signing setup is CONTRIBUTING.md's, line for line, user.email included",
      len(setup) == 4 and any("user.email" in ln for ln in setup)
      and all(ln in contributing for ln in setup), setup)
check("and does not list the verified commit", "a" * 12 not in out, out)

code, out, _ = run(api([commit("c" * 40, verified=False, reason="unknown_key")], base="preview/266"))
check("a signed commit GitHub cannot verify is a finding too", code == 1, out)
check("with the hint for its reason", "signing key" in out and "unknown_key" in out, out)
check("and the remedy names the PR's own base", "base=preview/266\n" in out, out)

missing = commit("d" * 40)
del missing["commit"]["verification"]
code, out, _ = run(api([missing]))
check("a commit with no verification object counts as unverified", code == 1, out)
check("and prints reason: missing", "reason: missing" in out, out)

code, out, _ = run(api([commit("e" * 40, verified="true")]))
check("only a JSON true passes, not a truthy string", code == 1, out)

code, out, _ = run(api([commit("f" * 40, login=None, name="No Account")]))
check("a commit with no GitHub account still checks", code == 0, out)

print("\nPaging and the 250-commit cap")
many = [commit(f"{i:040x}") for i in range(250)]
get = api(many)
code, out, _ = run(get)
check("250 verified commits pass", code == 0, out)
check("fetched in three pages of 100", sum("/commits?" in c for c in get.calls) == 3, get.calls)
many[249] = commit("9" * 40, verified=False, reason="unsigned")
code, out, _ = run(api(many))
check("an unsigned commit on the last page is still found", code == 1 and "9" * 12 in out, out)

code, out, err = run(api(many + [commit("1" * 40)]))
check("more than 250 commits is a tool error, never a pass", code == 2, (code, out, err))
check("and says why", "at most 250" in err, err)

code, out, err = run(api([commit("a" * 40)], count=2))
check("a commit list shorter than the PR's count is a tool error", code == 2, (code, out, err))

print("\nTool errors are never verdicts")


def failing(path):
    raise sigs.ToolError("gh api exited 1\nHTTP 503")


code, out, err = run(failing)
check("an API failure exits 2", code == 2, (code, out, err))
check("and reports the error on stderr", "HTTP 503" in err, err)
code, _, _ = run(lambda path: {"commits": "3"})
check("a PR with no usable commit count exits 2", code == 2)
code, _, err = run(api([commit("a" * 40)]), argv=("--repo", "o/r"))
check("a missing --pr is a usage error, exit 2", code == 2, err)

print("\nThe real gh path, through a stub on PATH")
with tempfile.TemporaryDirectory() as tmp:
    fixtures = Path(tmp) / "fixtures.json"
    stub = Path(tmp) / "gh"
    stub.write_text(
        "#!" + sys.executable + "\n"
        "import json, os, sys\n"
        "data = json.load(open(os.environ['SIGS_FIXTURES']))\n"
        "path = sys.argv[2]\n"
        "if path not in data:\n"
        "    sys.stderr.write('gh: Not Found (HTTP 404)\\n'); sys.exit(1)\n"
        "print(json.dumps(data[path]))\n")
    stub.chmod(0o755)

    def real(data, repo="o/r", path_dirs=(tmp,)):
        fixtures.write_text(json.dumps(data))
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_REPOSITORY"}
        env.update(SIGS_FIXTURES=str(fixtures), PATH=os.pathsep.join(path_dirs))
        return subprocess.run([sys.executable, str(SCRIPT), "--pr", "7", "--repo", repo],
                              capture_output=True, text=True, env=env)

    pr = {"commits": 1, "base": {"ref": "main"}}
    page = "repos/o/r/pulls/7/commits?per_page=100&page=1"
    proc = real({"repos/o/r/pulls/7": pr, page: [commit("a" * 40)]})
    check("exit 0 end to end for a verified PR", proc.returncode == 0, proc.stdout + proc.stderr)
    proc = real({"repos/o/r/pulls/7": pr,
                 page: [commit("b" * 40, verified=False, reason="unsigned")]})
    check("exit 1 end to end for an unsigned commit", proc.returncode == 1,
          proc.stdout + proc.stderr)
    proc = real({})
    check("exit 2 end to end when the API refuses", proc.returncode == 2, proc.stdout + proc.stderr)
    proc = real({}, path_dirs=(str(Path(tmp) / "empty"),))
    check("exit 2, not 1, when gh is not installed", proc.returncode == 2,
          proc.stdout + proc.stderr)
    env = dict(os.environ)
    env.update(SIGS_FIXTURES=str(fixtures), PATH=tmp, GITHUB_REPOSITORY="o/r")
    fixtures.write_text(json.dumps({"repos/o/r/pulls/7": pr, page: [commit("a" * 40)]}))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--pr", "7"],
                          capture_output=True, text=True, env=env)
    check("the repository defaults to $GITHUB_REPOSITORY, which Actions sets",
          proc.returncode == 0, proc.stdout + proc.stderr)

print(f"\n{PASSED} passed, {len(FAILED)} failed")
if FAILED:
    sys.exit(1)
