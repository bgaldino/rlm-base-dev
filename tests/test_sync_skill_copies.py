"""Offline checks for scripts/ai/sync_skill_copies.py: the generated copies inside skill folders.

A small repository is built in a temporary folder: two skills, three helpers (one needs another), an
Apex file, and a tool that keeps its source at the top level and reads a data file. The generator runs
on it, and the copies are then used the way an installed skill uses them.

Run: python tests/test_sync_skill_copies.py   (stdlib only; no org, no network)
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import sync_skill_copies as ssc  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"  # for the scripts run below

PATHS = ('import sys\nfrom pathlib import Path\nHERE = Path(__file__).resolve().parent\n'
         'sys.path[:0] = [str(HERE), str(HERE / "_shared")]\n')
FILES = {
    "scripts/__init__.py": "",
    "scripts/toy_errors.py": '"""Errors."""\nfrom __future__ import annotations\n\n\nclass ToyError(Exception):\n    pass\n',
    "scripts/toy_token.py": "from toy_errors import ToyError\n\n\ndef token(name):\n    if not name:\n"
                            "        raise ToyError('no name')\n    return 'token-' + name\n",
    "scripts/toy_quote.py": "def quote(text):\n    return \"'\" + text + \"'\"\n",
    "scripts/toy_unused.py": "x = 1\n",
    "scripts/apex/toyReset.apex": "delete [SELECT Id FROM Account];\n",
    "scripts/ai/toy_lookup.py": "#!/usr/bin/env python3\n" + PATHS + "from toy_quote import quote\n"
                                "data = HERE / '_shared' / 'toy-data.txt'\n"
                                "print('LOOKUP', quote(data.read_text().strip()))\n",
    "docs/toy-data.txt": "toy data\n",
    "skills/README.md": "",
    "skills/alpha/SKILL.md": "",
    "skills/alpha/scripts/alpha_tool.py": PATHS + "from alpha_kit.core import run\n\n\nif __name__ == '__main__':\n"
                                                  "    print(run(sys.argv[1]))\n",
    "skills/alpha/scripts/alpha_kit/__init__.py": "",
    "skills/alpha/scripts/alpha_kit/core.py": "def run(name):\n    from toy_token import token\n"
                                              "    return 'ALPHA ' + token(name)\n",
    "skills/beta/SKILL.md": "",
    "skills/beta/scripts/beta_tool.py": PATHS + "from toy_errors import ToyError\nfrom toy_quote import quote\n\n\n"
                                                "def run():\n    return 'BETA ' + quote(ToyError.__name__)\n",
    "skills/gamma/SKILL.md": "",
}
WHOLE = {
    "scripts/apex/toyReset.apex": ("beta",),
    "scripts/ai/toy_lookup.py": ("gamma",),
    "docs/toy-data.txt": ("gamma",),
}
COPIES = {
    "skills/alpha/scripts/_shared/toy_errors.py", "skills/alpha/scripts/_shared/toy_token.py",
    "skills/beta/scripts/_shared/toy_errors.py", "skills/beta/scripts/_shared/toy_quote.py",
    "skills/beta/scripts/toyReset.apex",
    "skills/gamma/scripts/toy_lookup.py", "skills/gamma/scripts/_shared/toy_quote.py",
    "skills/gamma/scripts/_shared/toy-data.txt",
}
ALPHA_ERRORS = "skills/alpha/scripts/_shared/toy_errors.py"


def write(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@contextlib.contextmanager
def toy(sync=True):
    """The toy repository, with its copies written unless `sync` is False."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve() / "toy"
        write(root, FILES)
        if sync:
            run(root)
        yield root


def run(root, *args, whole=None):
    """(exit code, stdout, stderr) of the command over the repository at `root`."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ssc.main(list(args), root=root, whole_files=WHOLE if whole is None else whole)
    return code, out.getvalue(), err.getvalue()


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def python(cwd, *args, **env):
    done = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, **env})
    return done.stdout.strip() if done.returncode == 0 else f"exit {done.returncode}: {done.stderr}"


def test_this_repository():
    done = subprocess.run([sys.executable, str(REPO / "scripts/ai/sync_skill_copies.py"), "--check"],
                          capture_output=True, text=True)
    check("this repository's copies match", done.returncode == 0, done.stdout + done.stderr)


def test_what_is_written():
    with toy(sync=False) as root:
        before = tree(root)
        code, out, _ = run(root)
        after = tree(root)
        check("the run writes and exits 0", code == 0, out)
        check("exactly the copies the skills need are added, chained helpers included",
              set(after) - set(before) == COPIES, sorted(set(after) ^ set(before) ^ COPIES))
        check("no other file is changed", all(after[p] == before[p] for p in before))
        line = ("# GENERATED COPY of scripts/toy_errors.py. Do not edit: change the source and run "
                "scripts/ai/sync_skill_copies.py.\n")
        check("a helper copy is the line and then its source",
              after[ALPHA_ERRORS].decode() == line + FILES["scripts/toy_errors.py"])
        lookup = after["skills/gamma/scripts/toy_lookup.py"].decode().split("\n")
        check("a #! line stays first",
              lookup[0] == "#!/usr/bin/env python3" and lookup[1].startswith("# GENERATED COPY of scripts/ai/toy_lookup.py."))
        check("an Apex copy uses an Apex comment",
              after["skills/beta/scripts/toyReset.apex"].startswith(b"// GENERATED COPY of scripts/apex/toyReset.apex."))
        check("a data file is copied as it is",
              after["skills/gamma/scripts/_shared/toy-data.txt"] == before["docs/toy-data.txt"])
        code, out, _ = run(root)
        check("a second run changes nothing", code == 0 and tree(root) == after and "0 changed" in out, out)
        code, out, _ = run(root, "--check")
        check("the check is clean", code == 0 and "8 copies match" in out, out)


def test_a_file_can_be_a_whole_copy_in_one_skill_and_a_helper_in_another():
    with toy(sync=False) as root:
        run(root, whole={**WHOLE, "scripts/toy_quote.py": ("alpha",)})
        check("each skill gets it where that skill asked for it",
              (root / "skills/alpha/scripts/toy_quote.py").exists() and (root / "skills/gamma/scripts/_shared/toy_quote.py").exists()
              and not (root / "skills/gamma/scripts/toy_quote.py").exists())


def test_a_listed_tool_directly_under_scripts_brings_its_helpers():
    with toy(sync=False) as root:
        code, _, err = run(root, whole={"scripts/toy_token.py": ("gamma",)})
        scripts = root / "skills/gamma/scripts"
        check("the files beside it are the helpers", code == 0 and (scripts / "toy_token.py").exists()
              and (scripts / "_shared/toy_errors.py").exists(), err)


def test_the_check_finds():
    """Each state fails the check with the file named, the check changes nothing, and a run repairs it."""
    def edit(rel, text="# edited\n"):
        return lambda root: (root / rel).write_text((root / rel).read_text(encoding="utf-8") + text, encoding="utf-8")

    def replace(rel, old, new):
        def change(root):
            text = (root / rel).read_text(encoding="utf-8")
            assert old in text
            (root / rel).write_text(text.replace(old, new), encoding="utf-8")
        return change

    beta = "skills/beta/scripts/beta_tool.py"
    for label, change, want in [
        ("a stale helper copy: the source changed", edit("scripts/toy_errors.py"),
         {f"DIFFERS {ALPHA_ERRORS}", "DIFFERS skills/beta/scripts/_shared/toy_errors.py"}),
        ("a helper copy that was edited", edit(ALPHA_ERRORS), {f"DIFFERS {ALPHA_ERRORS}"}),
        ("a missing helper copy", lambda root: (root / ALPHA_ERRORS).unlink(), {f"MISSING {ALPHA_ERRORS}"}),
        ("a script that imports one more helper", edit(beta, "from toy_token import token\n"),
         {"MISSING skills/beta/scripts/_shared/toy_token.py"}),
        ("a helper no script imports any more", replace(beta, "from toy_quote import quote", "quote = str"),
         {"NOT NEEDED skills/beta/scripts/_shared/toy_quote.py"}),
        ("an edited Apex copy", edit("skills/beta/scripts/toyReset.apex", "// edited\n"),
         {"DIFFERS skills/beta/scripts/toyReset.apex"}),
        ("a missing Apex copy", lambda root: (root / "skills/beta/scripts/toyReset.apex").unlink(),
         {"MISSING skills/beta/scripts/toyReset.apex"}),
        ("an edited data copy", edit("skills/gamma/scripts/_shared/toy-data.txt"),
         {"DIFFERS skills/gamma/scripts/_shared/toy-data.txt"}),
        ("a changed data source", edit("docs/toy-data.txt"), {"DIFFERS skills/gamma/scripts/_shared/toy-data.txt"}),
        ("a changed whole tool", edit("scripts/ai/toy_lookup.py"), {"DIFFERS skills/gamma/scripts/toy_lookup.py"}),
    ]:
        with toy() as root:
            change(root)
            before = tree(root)
            code, out, _ = run(root, "--check")
            found = {l.split(" (")[0] for l in out.splitlines() if l.startswith(("MISSING", "DIFFERS", "NOT NEEDED"))}
            check(f"{label}: exit 1, and only it is named", code == 1 and found == want, (code, out))
            check(f"{label}: the check changes nothing", tree(root) == before)
            check(f"{label}: a run repairs it", run(root)[0] == 0 and run(root, "--check")[0] == 0)
    with toy() as root:
        whole = {k: v for k, v in WHOLE.items() if not k.endswith((".apex", "toy_lookup.py"))}
        code, out, _ = run(root, "--check", whole=whole)
        check("whole files taken off the list are not needed, nor is the helper one of them imported",
              code == 1 and [l.split(" (")[0] for l in out.splitlines() if l.startswith("NOT NEEDED")]
              == ["NOT NEEDED skills/beta/scripts/toyReset.apex", "NOT NEEDED skills/gamma/scripts/_shared/toy_quote.py",
                  "NOT NEEDED skills/gamma/scripts/toy_lookup.py"], out)
        check("the check says where to read how to keep one of them", out.count("README.md says how to keep it") == 3, out)
        out = run(root, whole=whole)[1]
        check("a run, which has deleted them, does not say it", "how to keep" not in out, out)
        check("one run removes them", run(root, "--check", whole=whole)[0] == 0
              and not (root / "skills/beta/scripts/toyReset.apex").exists())


def test_nothing_of_a_persons_is_lost():
    with toy() as root:
        stray = root / "skills/alpha/scripts/_shared/mine.py"
        stray.write_text("x = 1\n", encoding="utf-8")
        check("a file somebody put in _shared fails the check", run(root, "--check")[0] == 1)
        code, out, _ = run(root)
        check("a run leaves it, says so and exits 1", code == 1 and stray.exists() and "remove it yourself" in out, out)
    line = "# GENERATED COPY of scripts/toy_errors.py. Do not edit.\n"
    with toy() as root:
        stray = root / "skills/alpha/scripts/_shared/mine.csv"
        stray.write_text(line + "a,b\n", encoding="utf-8")
        code, out, _ = run(root)
        check("a data file somebody put in _shared is not needed, and a run leaves it", code == 1 and stray.exists()
              and "NOT NEEDED skills/alpha/scripts/_shared/mine.csv" in out and "remove it yourself" in out, out)
    with toy() as root:
        mine = root / "skills/beta/scripts/quotes_it.py"
        mine.write_text("x = 1\n" + line, encoding="utf-8")
        code, out, _ = run(root)
        check("a script that has the generated line below its first line is somebody's own", code == 0 and mine.exists(), out)
    with toy() as root:
        copy = root / ALPHA_ERRORS
        copy.write_text("# my own work\n", encoding="utf-8")
        check("a helper copy without the generated line fails the check", run(root, "--check")[0] == 2)
        code, _, err = run(root)
        check("a run does not replace it", code == 2 and "toy_errors.py has no generated line" in err
              and copy.read_text(encoding="utf-8") == "# my own work\n", err)
    with toy(sync=False) as root:
        mine = root / "skills/beta/scripts/toyReset.apex"
        mine.write_text("// mine\n", encoding="utf-8")
        before = tree(root)
        code, _, err = run(root)
        check("a whole copy never replaces a script somebody wrote, and nothing else is written first",
              code == 2 and "has no generated line" in err and tree(root) == before, err)
    with toy() as root:
        copy, source = root / ALPHA_ERRORS, root / "scripts/toy_errors.py"
        copy.unlink()
        copy.symlink_to(source)
        before = tree(root)
        check("a copy that is a symbolic link: the check is exit 2 and writes nothing",
              run(root, "--check")[0] == 2 and tree(root) == before and copy.is_symlink())
        code, _, err = run(root)
        check("a copy that is a symbolic link is refused, and its source is not touched", code == 2 and copy.is_symlink()
              and "toy_errors.py is a symbolic link" in err and source.read_text(encoding="utf-8") == FILES["scripts/toy_errors.py"], err)
    for folder in ("skills/alpha", "skills/alpha/scripts"):
        with toy() as root:
            real = root.parent / "real"
            (root / folder).rename(real)
            (root / folder).symlink_to(real, target_is_directory=True)
            check(f"a linked {folder} is refused", run(root)[0] == 2)
    with toy() as root:
        (root / "skills/alpha/scripts/_shared/more").symlink_to(root / "docs", target_is_directory=True)
        check("a link to a folder inside _shared is refused", run(root, "--check")[0] == 2)
    with toy() as root:
        shared = root / "skills/alpha/scripts/_shared"
        shutil.rmtree(shared)
        shared.symlink_to(root / "scripts", target_is_directory=True)
        before = tree(root / "scripts")
        code, _, err = run(root)
        check("a _shared that is a link to scripts/ is refused, and no source is touched",
              code == 2 and "symbolic link" in err and tree(root / "scripts") == before, err)


def test_cannot_run():
    for label, files, whole, words in [
        ("a script that does not parse", {"skills/beta/scripts/bad.py": "def (:\n"}, WHOLE, "bad.py"),
        ("a source that does not exist", {}, {"scripts/apex/none.apex": ("beta",)}, "none.apex"),
        ("a skill that does not exist", {}, {"docs/toy-data.txt": ("delta",)}, "delta"),
        ("a skill's own module with a helper's name", {"skills/beta/scripts/toy_quote.py": "x = 1\n"}, WHOLE, "toy_quote"),
        ("a listed tool with a helper's name", {"scripts/ai/toy_quote.py": ""},
         {**WHOLE, "scripts/ai/toy_quote.py": ("beta",)}, "has the name of scripts/toy_quote.py"),
        ("a listed file that a skill's script imports", {"skills/beta/scripts/uses_token.py": "from toy_token import token\n"},
         {**WHOLE, "scripts/toy_token.py": ("beta",)}, "uses_token.py imports toy_token, but scripts/toy_token.py is in WHOLE_FILES"),
        ("a listed file that a helper imports", {"scripts/ai/extra.py": "", "scripts/toy_quote.py": "import extra\n"},
         {**WHOLE, "scripts/ai/extra.py": ("beta",)}, "toy_quote.py imports extra, but scripts/ai/extra.py is in WHOLE_FILES"),
        ("a listed tool that imports a helper with the name of a file beside it", {"scripts/ai/toy_quote.py": ""},
         WHOLE, "toy_lookup.py imports toy_quote, and scripts/ai/toy_quote.py is beside it"),
        ("a listed tool that imports a standard library name of a file beside it",
         {"scripts/ai/toy_lookup.py": "from queue import Queue\n", "scripts/ai/queue.py": ""}, WHOLE, "scripts/ai/queue.py is beside it"),
        ("a listed tool that imports a folder beside it",
         {"scripts/ai/toy_lookup.py": "import kit\n", "scripts/ai/kit/__init__.py": ""}, WHOLE, "scripts/ai/kit is beside it"),
        ("two sources with one name", {"docs/b/toy-data.txt": ""},
         {"docs/toy-data.txt": ("gamma",), "docs/b/toy-data.txt": ("gamma",)}, "toy-data.txt"),
        ("a whole tool that imports a module beside it", {"scripts/ai/toy_lookup.py": "import beside\n", "scripts/ai/beside.py": ""},
         WHOLE, "toy_lookup.py imports beside, and scripts/ai/beside.py is beside it"),
        ("a whole tool taken off the list while a script still imports it",
         {"skills/gamma/scripts/mine.py": "import toy_lookup\n"}, {}, "mine.py imports toy_lookup"),
        ("a helper that imports a package under scripts/", {"scripts/toy_quote.py": "from scripts.ai.toy_lookup import x\n"},
         WHOLE, "toy_quote.py imports scripts"),
        ("a copy imported as _shared.<name>", {"skills/beta/scripts/bad.py": "from _shared.toy_quote import quote\n"},
         WHOLE, "bad.py imports _shared"),
        ("a package that is not listed", {"skills/beta/scripts/bad.py": "import some_package\n"}, WHOLE, "PACKAGES"),
    ]:
        with toy() as root:
            write(root, files)
            before = tree(root)
            code, _, err = run(root, "--check", whole=whole)
            check(f"{label}: exit 2 and it is named", code == 2 and words in err and "Traceback" not in err, (code, err))
            check(f"{label}: the check writes nothing", tree(root) == before)
            check(f"{label}: a run writes nothing", run(root, whole=whole)[0] == 2 and tree(root) == before)
    with toy() as root:
        (root / "scripts/toy_token.py").rename(root / "scripts/toy_token2.py")
        before = tree(root)
        code, _, err = run(root)
        check("a helper that was renamed while a skill still imports it: exit 2, and its copy stays",
              code == 2 and "core.py imports toy_token" in err and tree(root) == before, err)
    with tempfile.TemporaryDirectory() as tmp:
        check("a folder with no skills/ is exit 2, not a pass", run(Path(tmp), "--check")[0] == 2)


def test_a_copy_can_be_taken_over():
    """The steps in scripts/ai/README.md, for each kind of copy: a new name, the list, a run, a deletion."""
    for kind, copy, mine, listed in [
        ("a helper", "beta/scripts/_shared/toy_quote.py", "beta/scripts/beta_quote.py", None),
        ("a listed tool", "gamma/scripts/toy_lookup.py", "gamma/scripts/gamma_lookup.py", "scripts/ai/toy_lookup.py"),
        ("a listed Apex file", "beta/scripts/toyReset.apex", "beta/scripts/betaReset.apex", "scripts/apex/toyReset.apex"),
        ("a listed data file", "gamma/scripts/_shared/toy-data.txt", "gamma/assets/data.txt", "docs/toy-data.txt"),
    ]:
        with toy() as root:
            text = (root / "skills" / copy).read_text(encoding="utf-8")
            write(root, {f"skills/{mine}": "".join(l for l in text.splitlines(True) if ssc.MARK not in l)})
            tool = root / "skills/beta/scripts/beta_tool.py"
            tool.write_text(tool.read_text(encoding="utf-8").replace("from toy_quote", "from beta_quote")
                            if kind == "a helper" else tool.read_text(encoding="utf-8"), encoding="utf-8")
            whole = {source: skills for source, skills in WHOLE.items() if source != listed}
            _, out, err = run(root, whole=whole)
            for line in out.splitlines():
                if "remove it yourself" in line:
                    (root / line.split()[2]).unlink()
            check(f"{kind} can be taken over", run(root, "--check", whole=whole)[0] == 0 and (root / "skills" / mine).exists()
                  and not (root / "skills" / copy).exists(), out + err)


def test_below_the_floor():
    floor = ssc.FLOOR
    with toy(sync=False) as root:
        before = tree(root)
        ssc.FLOOR = max(floor, (99, 0))
        try:
            code, _, err = run(root)
        finally:
            ssc.FLOOR = floor
        check("a Python below the floor is exit 2 with a message, and nothing is written",
              code == 2 and "needs Python" in err and tree(root) == before, err)


def test_imports_that_are_easy_to_misread():
    with toy(sync=False) as root:
        write(root, {"scripts/toy_errors.py": "import toy_token\n"})
        code, out, _ = run(root)
        check("two helpers that import each other are both copied, once", code == 0
              and COPIES <= set(tree(root)) and "9 copies" in out, out)
    with toy() as root:
        write(root, {"skills/alpha/scripts/dotted.py": "import alpha_kit.core\nimport os.path\n"})
        code, _, err = run(root, "--check")
        check("a dotted import means its first part", code == 0, err)
    with toy(sync=False) as root:
        write(root, {"scripts/ai/core.py": "x = 1\n"})
        code, _, err = run(root, whole={**WHOLE, "scripts/ai/core.py": ("alpha",)})
        check("a listed tool may have the name of a module that is only imported through its package", code == 0, err)


def test_left_alone():
    with toy() as root:
        write(root, {"skills/alpha/scripts/_shared/__pycache__/toy_errors.pyc": "x", "skills/alpha/scripts/_shared/.DS_Store": "x",
                     "skills/alpha/references/x.py": "from toy_unused import x\n",
                     "skills/alpha/scripts/rel.py": "from .toy_unused import x\nimport json\nimport requests\nimport beside\n",
                     "skills/alpha/scripts/beside.py": "",
                     "skills/alpha/scripts/kit2/tool.py": "import near\nimport alpha_kit\n",
                     "skills/alpha/scripts/kit2/near.py": ""})
        code, out, _ = run(root, "--check")
        check("caches, hidden files, Python outside scripts/, relative imports, a listed package and a skill's own modules ask for nothing", code == 0, out)


def test_the_copies_work():
    with toy() as root:
        base = root.parent
        user = base / "user"
        user.mkdir()
        tool = "skills/alpha/scripts/alpha_tool.py"
        bare = base / "bare"
        shutil.copytree(root / "skills/alpha", bare / "alpha")
        shutil.copytree(root / "skills/gamma", bare / "gamma")
        plugin = base / "plugins/cache/x/toy"
        shutil.copytree(root, plugin)
        link = base / "link"
        link.symlink_to(root / "skills/alpha", target_is_directory=True)
        scripts = root / "skills/alpha/scripts"
        for label, cwd, args, env in [
            ("in a clone, from its root", root, [tool, "a"], {}),
            ("in a clone, from another folder", user, [root / tool, "a"], {}),
            ("in isolated mode", user, ["-I", root / tool, "a"], {}),
            ("with -m and PYTHONPATH", user, ["-m", "alpha_tool", "a"], {"PYTHONPATH": str(scripts)}),
            ("with -m from the scripts folder", scripts, ["-m", "alpha_tool", "a"], {}),
            ("the skill folder alone", user, [bare / "alpha/scripts/alpha_tool.py", "a"], {}),
            ("the skill folder alone, from inside it", bare / "alpha", ["scripts/alpha_tool.py", "a"], {}),
            ("a plugin-shaped copy", user, [plugin / tool, "a"], {}),
            ("through a linked skill folder", user, [link / "scripts/alpha_tool.py", "a"], {}),
        ]:
            got = python(cwd, *args, **env)
            check(f"a script finds its helpers: {label}", got == "ALPHA token-a", got)
        got = python(user, bare / "gamma/scripts/toy_lookup.py")
        check("a copied tool finds its helper and its data in the skill folder alone", got == "LOOKUP 'toy data'", got)
        both = ("import runpy, sys\na = runpy.run_path(sys.argv[1]); b = runpy.run_path(sys.argv[2])\n"
                "print(a['run']('a'), b['run']())\n")
        got = python(user, "-c", both, root / tool, root / "skills/beta/scripts/beta_tool.py")
        check("one process can load two skills", got == "ALPHA token-a BETA 'ToyError'", got)


if __name__ == "__main__":
    old = sys.version_info < ssc.FLOOR
    harness = Harness("sync skill copies", expected=1 if old else 129)
    check = harness.check
    if old:  # the generator refuses to run here, so that is all there is to check
        print("sync skill copies: needs Python {}.{}, so only the refusal is checked".format(*ssc.FLOOR))
        test_below_the_floor()
        sys.exit(harness.finish())
    sys.exit(harness.run_groups(globals()))
