#!/usr/bin/env python
"""Offline checks for scripts/_output_root.py, the one rule for where scripts write.

A plugin install copies the whole repository into the harness's plugin cache, so a script run
from there must not write there. The rule, first match: RLM_OUTPUT_ROOT (created if missing);
the current folder when it is not the repository or inside it; else the repository root. A clone
run from its own root or a folder inside it writes where it always did; from any other folder,
output goes to that folder. A script inside a skill folder follows skill_output_root, which adds the
case of a skill installed without this repository and refuses to write inside a skill.

Run: python tests/script_tools/test_output_root.py   (stdlib only; no org, no network)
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
REPO_ROOT = Path(HERE).parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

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


def refused(skill):
    """The refusal skill_output_root raises for the skill now, or the folder it returns."""
    try:
        return oroot.skill_output_root(skill)
    except OSError as exc:
        return exc


def is_refusal(got):
    return (isinstance(got, oroot.InstalledSkillOutputError) and "RLM_OUTPUT_ROOT" in str(got)
            and "own folder" in str(got))


def test_skill_in_a_repository():
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        elsewhere = base / "elsewhere"
        elsewhere.mkdir()
        clone, plugin = base / "clone", base / "plugins" / "cache" / "x" / "1"
        for root in (clone, plugin):
            (root / "skills" / "demo" / "scripts").mkdir(parents=True)
            (root / "skills" / "demo" / "SKILL.md").touch()
            (root / "cumulusci.yml").touch()
        skill = clone / "skills" / "demo"
        for cwd in (clone, clone / "skills", skill, skill / "scripts"):
            with setting(cwd):
                got = refused(skill)
            check(f"skill in a clone, cwd {cwd.relative_to(base)}: the clone's root", got == clone, got)
        with setting(elsewhere):
            check("skill in a clone, cwd outside: the current folder", refused(skill) == elsewhere)
        installed = base / ".claude" / "skills" / "other"
        installed.mkdir(parents=True)
        (installed / "SKILL.md").touch()
        with setting(installed):
            check("skill in a clone, cwd in an installed skill: refused", is_refusal(refused(skill)))
        link = base / "clone" / ".claude" / "skills"
        link.mkdir(parents=True)
        (link / "demo").symlink_to(skill, target_is_directory=True)
        with setting(clone / "skills"):
            check("skill reached by a link in a clone: the clone's root", refused(link / "demo") == clone)
        skill = plugin / "skills" / "demo"
        for cwd in (plugin, skill):
            with setting(cwd):
                got = refused(skill)
            check(f"skill in a plugin install, cwd {cwd.relative_to(base)}: refused",
                  isinstance(got, oroot.PluginCacheOutputError), got)
        with setting(elsewhere):
            check("skill in a plugin install, cwd outside: the current folder", refused(skill) == elsewhere)


def test_skill_installed_alone():
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        home = base / "home"
        work = home / "work"
        work.mkdir(parents=True)
        for skills in (home / "skills", home / ".claude" / "skills"):
            for name in ("demo", "other"):
                (skills / name / "scripts").mkdir(parents=True)
                (skills / name / "SKILL.md").touch()
            skill = skills / "demo"
            label = f"skills-only in {skills.relative_to(home)}"
            for cwd in (work, home):
                with setting(cwd):
                    got = refused(skill)
                check(f"{label}, cwd {cwd.relative_to(base)}: the current folder", got == cwd, got)
            for cwd in (skill, skill / "scripts", skills / "other", skills / "other" / "scripts"):
                with setting(cwd):
                    got = refused(skill)
                check(f"{label}, cwd inside {cwd.relative_to(skills)}: refused", is_refusal(got), got)
            with setting(skill, env=work / "out"):
                check(f"{label}, cwd inside the skill, variable set: the variable", refused(skill) == work / "out")
            with setting(skill, env=" "):
                check(f"{label}, a blank variable is no permission", is_refusal(refused(skill)))
        unzipped = work / "demo"
        unzipped.mkdir()
        (work / "reports").mkdir()
        with setting(work / "reports"):
            check("skill unzipped into a work folder, cwd beside it: the current folder",
                  refused(unzipped) == work / "reports")
        with setting(unzipped):
            check("and cwd inside it: refused, by its place alone", is_refusal(refused(unzipped)))
        (home / "cumulusci.yml").touch()  # somebody's own CumulusCI project
        with setting(work):
            check("a cumulusci.yml two folders up is not a clone without skills/ between them",
                  refused(unzipped) == work)
        linked = base / "linked" / "skills"
        linked.mkdir(parents=True)
        (linked / "demo").symlink_to(home / "skills" / "demo", target_is_directory=True)
        (linked / "other").mkdir()
        (linked / "other" / "SKILL.md").touch()
        with setting(linked / "other"):
            check("skill reached by a link, cwd in a skill beside the link: refused", is_refusal(refused(linked / "demo")))
        # A plugin that carries skills but not this repository.
        plugin = base / "plugins" / "cache" / "y" / "2"
        (plugin / "skills" / "demo").mkdir(parents=True)
        with setting(plugin):
            check("another plugin's cache copy, cwd at its root: refused", is_refusal(refused(plugin / "skills" / "demo")))
        with setting(work):
            check("another plugin's cache copy, cwd outside: the current folder",
                  refused(plugin / "skills" / "demo") == work)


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
    harness = Harness("output_root", expected=55)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
