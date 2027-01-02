#!/usr/bin/env python
"""Offline checks for scripts/ai/check_skill_packaging.py.

The repository is itself an installable plugin (Claude Code, Codex) and a skills.sh source.
All of them must read the one copy of the skills under skills/, so the check pins what
the manifests say and fails with a named problem when they drift apart.

Run: python tests/test_check_skill_packaging.py   (stdlib only; no org, no network)
"""

import copy
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import check_skill_packaging as csp  # noqa: E402
from _harness import Harness  # noqa: E402

PLUGIN = {
    "name": "revenue-cloud-foundations",
    "description": "Revenue Cloud skills.",
    "license": "Apache-2.0",
    "repository": "https://github.com/example/repo",
    "skills": csp.SKILLS_PATH,
}
MARKET = {
    "name": "rlm-base",
    "owner": {"name": "Example"},
    "plugins": [{"name": "revenue-cloud-foundations", "source": "./",
                 "description": "Revenue Cloud skills."}],
}
FILES = {
    ".claude-plugin/plugin.json": PLUGIN,
    ".codex-plugin/plugin.json": dict(PLUGIN),
    ".claude-plugin/marketplace.json": MARKET,
    "skills.sh.json": csp.SKILLS_SH,
}


def build(root, edit=None):
    """Write the good tree, then apply edit(files) to a copy of the contents first."""
    files = copy.deepcopy(FILES)
    if edit:
        edit(files)
    Path(root, "skills/alpha").mkdir(parents=True, exist_ok=True)
    Path(root, "skills/alpha/SKILL.md").write_text("---\nname: alpha\n---\n")
    if not Path(root, ".git").exists():
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(root)], check=True, env=env)
    for rel, value in files.items():
        if value is None:
            continue
        path = Path(root, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def problems(edit=None, mutate_tree=None):
    with TemporaryDirectory() as root:
        build(root, edit)
        if mutate_tree:
            mutate_tree(Path(root))
        return csp.check(Path(root))


def expect(label, needle, edit=None, mutate_tree=None):
    found = problems(edit, mutate_tree)
    check(label, any(needle in p for p in found), found)


def test_good_tree():
    check("a correct tree has no problems", problems() == [], problems())


def test_named_problems():
    expect("a skills path that is not ./skills/", "skills",
           lambda f: f[".claude-plugin/plugin.json"].update(skills="./docs/skills/"))
    expect("the codex skills path is checked too", ".codex-plugin/plugin.json",
           lambda f: f[".codex-plugin/plugin.json"].update(skills="./x/"))
    expect("plugin names that differ", "name",
           lambda f: f[".codex-plugin/plugin.json"].update(name="other"))
    expect("a pinned version in the claude manifest", "commit identifies the version",
           lambda f: f[".claude-plugin/plugin.json"].update(version="0.1.0"))
    expect("a pinned version in the codex manifest", ".codex-plugin/plugin.json: must not set version",
           lambda f: f[".codex-plugin/plugin.json"].update(version="0.1.0"))
    expect("a pinned version on the marketplace entry", "plugin entry must not set version",
           lambda f: f[".claude-plugin/marketplace.json"]["plugins"][0].update(version="1"))
    expect("a hooks key in the claude manifest", "hooks",
           lambda f: f[".claude-plugin/plugin.json"].update(hooks={}))
    expect("an mcpServers key in the codex manifest", "mcpServers",
           lambda f: f[".codex-plugin/plugin.json"].update(mcpServers={}))
    expect("invalid JSON names the file", ".claude-plugin/plugin.json",
           lambda f: f.update({".claude-plugin/plugin.json": "{nope"}))
    expect("skills.sh.json that differs", "skills.sh.json",
           lambda f: f.update({"skills.sh.json": {"paths": ["./docs/skills"]}}))
    expect("a missing manifest names the file", ".codex-plugin/plugin.json",
           lambda f: f.update({".codex-plugin/plugin.json": None}))
    expect("a missing skills.sh.json names the file", "skills.sh.json",
           lambda f: f.update({"skills.sh.json": None}))
    expect("a skills path that does not exist under the root", "does not exist",
           mutate_tree=lambda r: __import__("shutil").rmtree(r / "skills"))
    expect("a marketplace entry whose name differs from the plugin", "marketplace",
           lambda f: f[".claude-plugin/marketplace.json"]["plugins"][0].update(name="other"))
    expect("a marketplace source that is not ./", "source",
           lambda f: f[".claude-plugin/marketplace.json"]["plugins"][0].update(source="./plugin"))
    expect("a marketplace name that is not rlm-base", "rlm-base",
           lambda f: f[".claude-plugin/marketplace.json"].update(name="x"))
    expect("a manifest that is not an object", ".claude-plugin/plugin.json",
           lambda f: f.update({".claude-plugin/plugin.json": "[]"}))


def test_marketplace_forbidden_keys():
    expect("a hooks key on the marketplace entry", "hooks",
           lambda f: f[".claude-plugin/marketplace.json"]["plugins"][0].update(hooks={}))
    expect("an mcpServers key on the marketplace entry", "mcpServers",
           lambda f: f[".claude-plugin/marketplace.json"]["plugins"][0].update(mcpServers={}))
    expect("a hooks key at the top of the marketplace", "hooks",
           lambda f: f[".claude-plugin/marketplace.json"].update(hooks={}))


def test_auto_discovered_paths_and_extra_keys():
    for rel in csp.AUTO_DISCOVERED:
        def make(root, rel=rel):
            path = Path(root, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x") if "." in path.name else path.mkdir(exist_ok=True)
        expect(f"{rel} at the root is refused, by name", f"{rel}: exists at the repository root",
               mutate_tree=make)
    for key in ("commands", "agents", "lspServers", "outputStyles"):
        expect(f"a {key} key in the manifest", key,
               lambda f, k=key: f[".claude-plugin/plugin.json"].update({k: "./x"}))


def test_links_and_gaps_refused():
    def link(root):
        os.symlink("alpha", Path(root, "skills/beta"))
    expect("a symlink in the skill tree", "is a symlink", mutate_tree=link)
    check_public = __import__("build_skills_zip")
    assert callable(check_public.refuse_links_and_gaps), "the guard keeps a public name"
    def gap(root):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-C", str(root), "add", "skills/alpha/SKILL.md"],
                       check=True, env=env)
        Path(root, "skills/alpha/SKILL.md").unlink()
    expect("a listed file missing from disk", "missing from disk", mutate_tree=gap)
    def non_git(root):
        __import__("shutil").rmtree(Path(root, ".git"))
        Path(root, ".git").write_text("gitdir: nowhere\n")  # so git stops here, whatever holds the temp folder
    expect("a tree git cannot list", "cannot list skills with git", mutate_tree=non_git)


def test_tracked_file_replaced_by_a_folder_refused():
    """The file lister skips a folder, so a tracked SKILL.md replaced by one would drop the skill."""
    def swap(root):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        path = Path(root, "skills/alpha/SKILL.md")
        subprocess.run(["git", "-C", str(root), "add", str(path)], check=True, env=env)
        path.unlink()
        path.mkdir()
    expect("a tracked SKILL.md replaced by a folder", "skills/alpha/SKILL.md",
           mutate_tree=swap)


def test_symlinked_parent_folder_refused():
    """A tracked skill folder swapped for a link (unstaged) still lists regular-file children."""
    with __import__("tempfile").TemporaryDirectory() as probe:
        try:
            os.symlink("x", Path(probe, "l"))
        except (OSError, NotImplementedError):
            print("  skip: symlinks cannot be created here")
            return
    def swap(root):
        import shutil
        copy = Path(root).parent / (Path(root).name + "-copy")
        shutil.copytree(Path(root, "skills/alpha"), copy)
        shutil.rmtree(Path(root, "skills/alpha"))
        os.symlink(copy, Path(root, "skills/alpha"))
    expect("a skill folder replaced by a link", "skills/alpha is a symlink",
           mutate_tree=swap)


def test_git_symlink_mode_reported():
    def tracked_link(root):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        path = Path(root, "skills/alpha/fake.md")
        path.write_text("guide.md")  # what core.symlinks=false checks a link out as
        blob = subprocess.run(["git", "-C", str(root), "hash-object", "-w", str(path)],
                              capture_output=True, text=True, check=True, env=env).stdout.strip()
        subprocess.run(["git", "-C", str(root), "update-index", "--add", "--cacheinfo",
                        f"120000,{blob},skills/alpha/fake.md"], check=True, env=env)
    expect("a path git tracks as a symlink though the file on disk is regular",
           "alpha/fake.md", mutate_tree=tracked_link)


def test_skill_root_layout():
    def add(rel):
        def make(root):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n")
        return make
    for rel in ("skills/alpha/notes.md", "skills/alpha/data.json"):
        expect(f"{rel} at a skill's root", f"{rel}: not allowed at a skill's root", mutate_tree=add(rel))
    expect("a folder outside the allowed set", "skills/alpha/elements/: not an allowed skill folder",
           mutate_tree=add("skills/alpha/elements/x.md"))
    expect("a stray file beside the skill folders", "skills/stray.md: only README.md and skill folders",
           mutate_tree=add("skills/stray.md"))
    expect("a folder with no SKILL.md", "skills/empty/: a skill folder needs a SKILL.md",
           mutate_tree=add("skills/empty/references/x.md"))
    # Written out, so that widening the allowed set fails here until this line changes too.
    check("the allowed set is unchanged",
          (csp.SKILL_ROOT_FILES, csp.SKILL_FOLDERS)
          == (("SKILL.md", "README.md"), ("references", "scripts", "assets", "examples", "tests")))
    for rel in ("skills/alpha/README.md", "skills/README.md", "skills/alpha/references/elements/x.md",
                *(f"skills/alpha/{folder}/x.md" for folder in csp.SKILL_FOLDERS)):
        found = problems(mutate_tree=add(rel))
        check(f"{rel} is allowed", found == [], found)

    def ignored(root):
        (root / ".gitignore").write_text("__pycache__/\n")
        add("skills/alpha/__pycache__/x.pyc")(root)
    check("an ignored local folder is not a finding", problems(mutate_tree=ignored) == [])


ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
SCRIPT = os.path.join(HERE, "..", "scripts", "ai", "check_skill_packaging.py")


def staged(root, *forced):
    """The good tree, staged, with caches ignored; then each of `forced` written and added all the same."""
    build(root)
    Path(root, csp.zipper.LICENSE_FILE).write_text("Apache License\n")  # the zip needs it
    ignore = Path(root, ".git", "ignore-list.txt")
    ignore.write_text("__pycache__/\n*.pyc\n")
    subprocess.run(["git", "-C", root, "config", "core.excludesFile", str(ignore)], check=True, env=ENV)
    subprocess.run(["git", "-C", root, "add", "-A"], check=True, env=ENV)
    for rel in forced:
        Path(root, rel).parent.mkdir(parents=True, exist_ok=True)
        Path(root, rel).write_text("x\n")
        subprocess.run(["git", "-C", root, "add", "-f", "--", rel], check=True, env=ENV)
    listed = subprocess.run(["git", "-C", root, "ls-files"], check=True, env=ENV, capture_output=True, text=True).stdout
    check(f"fixture: git tracks {', '.join(forced) or 'the good tree'}",
          {"skills/alpha/SKILL.md", *forced} <= set(listed.splitlines()), listed)


def cli(root):
    return subprocess.run([sys.executable, SCRIPT, "--root", root], capture_output=True, text=True)


def test_plugin_refuses_tracked_skill_cache_and_pyc():
    for rel, why in (("skills/alpha/scripts/lib/__pycache__/marker.txt", "is in a __pycache__ folder"),
                     ("skills/alpha/scripts/helper.pyc", "is Python bytecode")):
        with TemporaryDirectory() as root:
            staged(root, rel)
            found = csp.check(Path(root))
            check(f"{rel} is the one problem, with its reason", len(found) == 1 and found[0].startswith(f"{rel} {why}"), found)


def test_plugin_refuses_tracked_bytecode_outside_skills():
    for rel, why in (("tools/helper.pyc", "is Python bytecode"), ("docs/a/__pycache__/marker.txt", "is in a __pycache__ folder")):
        with TemporaryDirectory() as root, TemporaryDirectory() as out:
            staged(root, rel)
            found = csp.check(Path(root))
            check(f"{rel} is the one problem, with its reason", len(found) == 1 and found[0].startswith(f"{rel} {why}"), found)
            run = cli(root)
            check(f"the CLI exits 1 and names {rel}", run.returncode == 1 and rel in run.stdout, run.stdout + run.stderr)
            with zipfile.ZipFile(csp.zipper.build(Path(root), Path(out), "1.0.0")) as zf:
                check(f"with {rel} tracked, a skills-only zip still builds, without it",
                      zf.namelist() == ["alpha/SKILL.md", csp.zipper.LICENSE_FILE], zf.namelist())
            # An index named by the caller's environment is not this repository's.
            with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(Path(out, "none"))}):
                found = csp.check(Path(root))
            check(f"{rel} is found with a GIT_ override set", len(found) == 1, found)


def test_plugin_check_fails_when_git_cannot_list():
    """Only the listing of the whole repository fails; the earlier ones, of skills/, go through."""
    run = subprocess.run

    def failing(cmd, *args, **kwargs):
        if cmd[3:] == ["ls-files", "--cached", "-z"]:
            raise subprocess.CalledProcessError(128, cmd)
        return run(cmd, *args, **kwargs)
    with TemporaryDirectory() as root:
        staged(root)
        with mock.patch.object(subprocess, "run", failing):
            found = csp.check(Path(root))
        check("no listing of the tracked files is the one problem, not a pass",
              len(found) == 1 and found[0].startswith("cannot list the tracked files with git"), found)


def test_ignored_local_cache_is_allowed():
    with TemporaryDirectory() as root:
        staged(root, "docs/a/__pycache__old/x.md", "docs/x.pyc.md")  # look-alikes
        cache = Path(root, "skills/alpha/scripts/lib/__pycache__/helper.pyc")
        cache.parent.mkdir(parents=True)
        cache.write_text("local\n")
        found, run = csp.check(Path(root)), cli(root)
        check("an ignored, untracked cache is no problem", found == [] and run.returncode == 0, (found, run.stdout + run.stderr))
        check("the local cache is left as it was", cache.read_text() == "local\n")


def committed(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                   check=True, env=ENV, capture_output=True)


def test_root_must_be_the_top_of_its_repository():
    """A folder inside some other repository would be listed from that repository's index."""
    with TemporaryDirectory() as parent, TemporaryDirectory() as other:
        subprocess.run(["git", "init", "-q", parent], check=True, env=ENV)
        inner = Path(parent, "inner")
        Path(inner, ".git").mkdir(parents=True)  # keeps build() from running git init here
        build(inner)
        Path(inner, ".git").rmdir()
        check("fixture: the folder has no git metadata of its own", not Path(inner, ".git").exists())
        found, run = csp.check(inner), cli(str(inner))
        check("a folder inside another repository is the one problem",
              len(found) == 1 and "not the top of its repository" in found[0], found)
        check("the CLI exits 1 and says why",
              run.returncode == 1 and "not the top of its repository" in run.stdout, run.stdout + run.stderr)
        # A caller's GIT_WORK_TREE would name the folder as the top.
        subprocess.run(["git", "init", "-q", other], check=True, env=ENV)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(Path(other, ".git")), "GIT_WORK_TREE": str(inner)}):
            found = csp.check(inner)
        check("an inherited Git environment does not make it a top",
              len(found) == 1 and "not the top of its repository" in found[0], found)


def nested(folder):
    """A good tree in `folder` that has no git metadata, so its listings are the parent's."""
    Path(folder, ".git").mkdir(parents=True)  # keeps build() from running git init here
    build(folder)
    Path(folder, ".git").rmdir()
    return folder


def refused(found):
    return len(found) == 1 and "not the top of its repository" in found[0]


def test_a_top_whose_name_ends_in_white_space():
    for name in ("repo ", "repo\t", "re\rpo"):
        with TemporaryDirectory() as holder:
            root = Path(holder, name)
            build(root)
            found, run = csp.check(root), cli(str(root))
            check(f"a checkout named {name!r} is its own top", found == [] and run.returncode == 0,
                  (found, run.stdout + run.stderr))


def test_a_sibling_link_does_not_stand_in_for_the_top():
    with TemporaryDirectory() as holder:
        parent = Path(holder, "repo ")
        subprocess.run(["git", "init", "-q", str(parent)], check=True, env=ENV)
        inner = nested(Path(parent, "copy"))
        os.symlink(inner, Path(holder, "repo"))  # what trimming the top's name would name
        found, run = csp.check(inner), cli(str(inner))
        check("the nested copy is still refused", refused(found) and run.returncode == 1,
              (found, run.stdout + run.stderr))


def test_a_top_level_probe_that_fails_never_passes():
    run = subprocess.run
    for label, status, answer in (("fails", 128, b""), ("fails but answers", 128, None), ("answers nothing", 0, b"")):
        with TemporaryDirectory() as parent:
            subprocess.run(["git", "init", "-q", parent], check=True, env=ENV)
            inner = nested(Path(parent, "inner"))
            said = os.fsencode(inner.resolve()) + b"\n" if answer is None else answer

            def probe(cmd, *args, **kwargs):
                if "--show-toplevel" in cmd:
                    out = os.fsdecode(said) if kwargs.get("text") else said
                    return subprocess.CompletedProcess(cmd, status, out, out[:0])
                return run(cmd, *args, **kwargs)
            with mock.patch.object(subprocess, "run", probe), mock.patch("sys.stdout"):
                found, code = csp.check(inner), csp.main(["--root", str(inner)])
            check(f"a probe that {label} is a problem and exit 1",
                  code == 1 and any("cannot find the top of the repository" in p for p in found), (code, found))


def test_a_folder_name_cannot_pass_for_a_different_top():
    run = subprocess.run

    def probe(cmd, *args, **kwargs):
        if "--show-toplevel" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"")
        return run(cmd, *args, **kwargs)
    for name in ("ordinary", "not the top"):
        with TemporaryDirectory() as holder:
            root = Path(holder, name)
            build(root, lambda f: f.update({"skills.sh.json": "{nope"}))
            with mock.patch.object(subprocess, "run", probe):
                found = csp.check(root)
            check(f"with a failed probe, a folder named {name!r} still gets its other problems",
                  any("skills.sh.json: not valid JSON" in p for p in found), found)


def test_a_linked_worktree_is_a_top():
    with TemporaryDirectory() as main_tree, TemporaryDirectory() as holder:
        staged(main_tree)
        committed(main_tree, "commit", "-q", "-m", "tree")
        linked = Path(holder, "linked")
        committed(main_tree, "worktree", "add", "-q", str(linked))
        check("fixture: .git is a file in a linked worktree", Path(linked, ".git").is_file())
        found, run = csp.check(linked), cli(str(linked))
        check("a linked worktree has no problems", found == [] and run.returncode == 0,
              (found, run.stdout + run.stderr))


def test_type_confused_values_never_raise():
    for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
        for key in ("name", "version", "skills"):
            for bad in (["x"], {}, 7):
                try:
                    found = problems(lambda f, r=rel, k=key, b=bad: f[r].update({k: b}))
                    ok = bool(found) and all(isinstance(p, str) for p in found)
                except Exception as exc:  # the point of the test
                    ok, found = False, repr(exc)
                check(f"{rel} {key}={bad!r} gives a named problem, no exception", ok, found)
    for bad in ("x", 7, {}, [[]], ["x"]):
        try:
            found = problems(lambda f, b=bad: f[".claude-plugin/marketplace.json"].update(plugins=b))
            ok = any("plugins" in p for p in found)
        except Exception as exc:
            ok, found = False, repr(exc)
        check(f"marketplace plugins={bad!r} gives a named problem, no exception", ok, found)


def test_real_tree_and_cli():
    root = Path(HERE).parent
    check("the real tree has no problems", csp.check(root) == [], csp.check(root))
    script = os.path.join(HERE, "..", "scripts", "ai", "check_skill_packaging.py")
    with TemporaryDirectory() as tmp:
        build(tmp, lambda f: f[".claude-plugin/plugin.json"].update(skills="./x/"))
        run = subprocess.run([sys.executable, script, "--root", tmp], capture_output=True, text=True)
        check("the CLI exits 1 and names the problem",
              run.returncode == 1 and "skills" in run.stdout + run.stderr, run.stdout + run.stderr)
    run = subprocess.run([sys.executable, script, "--root", root], capture_output=True, text=True)
    check("the CLI exits 0 on the real tree", run.returncode == 0, run.stdout + run.stderr)


if __name__ == "__main__":
    harness = Harness("check_skill_packaging")
    check = harness.check
    sys.exit(harness.run_groups(globals()))
