"""Offline checks for scripts/ai/sync_skill_copies.py: the generated helper copies inside skill folders.

A small repository is built in a temporary folder: two skills and their helpers, one of which needs
another. The generator runs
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
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import sync_skill_copies as ssc  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"  # for the scripts run below
REAL_LISTED = dict(ssc.LISTED)
ssc.LISTED.clear()  # the toy repository has none of these files; test_this_repository starts a process of its own

PATHS = ('import sys\nfrom pathlib import Path\nHERE = Path(__file__).resolve().parent\n'
         'sys.path[:0] = [str(HERE), str(HERE / "_shared")]\n')
FILES = {
    "scripts/__init__.py": "",
    "scripts/toy_errors.py": '"""Errors."""\nfrom __future__ import annotations\n\n\nclass ToyError(Exception):\n    pass\n',
    "scripts/toy_token.py": "from toy_errors import ToyError\n\n\ndef token(name):\n    if not name:\n"
                            "        raise ToyError('no name')\n    return 'token-' + name\n",
    "scripts/toy_quote.py": "#!/usr/bin/env python3\ndef quote(text):\n    return \"'\" + text + \"'\"\n",
    "scripts/toy_unused.py": "x = 1\n",
    "docs/toy.txt": "toy\n",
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
}
COPIES = {
    "skills/alpha/scripts/_shared/toy_errors.py", "skills/alpha/scripts/_shared/toy_token.py",
    "skills/beta/scripts/_shared/toy_errors.py", "skills/beta/scripts/_shared/toy_quote.py",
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


def run(root, *args):
    """(exit code, stdout, stderr) of the command over the repository at `root`."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ssc.main(list(args), root=root)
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
    check("this repository's copies match", done.returncode == 0 and "copies match" in done.stdout, done.stdout + done.stderr)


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
        quote = after["skills/beta/scripts/_shared/toy_quote.py"].decode().split("\n")
        check("a #! line stays first",
              quote[0] == "#!/usr/bin/env python3" and quote[1].startswith("# GENERATED COPY of scripts/toy_quote.py."))
        code, out, _ = run(root)
        check("a second run changes nothing", code == 0 and tree(root) == after and "0 changed" in out, out)
        code, out, _ = run(root, "--check")
        check("the check is clean", code == 0 and "4 copies match" in out, out)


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
        edit("skills/beta/scripts/_shared/toy_quote.py")(root)
        replace(beta, "from toy_quote import quote", "quote = str")(root)
        out = run(root, "--check")[1]
        check("for a copy that a run would delete, the check says where to read how to keep it", "README.md says how to keep it" in out, out)
        out = run(root)[1]
        check("a run, which has deleted it although it was edited, does not say it",
              "NOT NEEDED" in out and "how to keep" not in out and not (root / "skills/beta/scripts/_shared/toy_quote.py").exists(), out)


def test_nothing_of_a_persons_is_lost():
    with toy() as root:
        stray = root / "skills/alpha/scripts/_shared/mine.py"
        stray.write_text("import some_package\n", encoding="utf-8")
        code, out, _ = run(root, "--check")
        check("a file somebody put in _shared fails the check, whatever it imports, and the check says what to run",
              code == 1 and "; run python scripts/ai/sync_skill_copies.py and commit" in out, out)
        code, out, _ = run(root)
        check("a run leaves it, says so and exits 1", code == 1 and stray.exists() and "remove it yourself" in out
              and "; run python" not in out, out)
    for name, text in [("mine.csv", "a,b\n"), ("one_line.py", "#!/usr/bin/env python3"), ("more/deep.py", "x = 1\n"), ("quotes_it.py", "x = 1\n# GENERATED COPY of scripts/toy_errors.py. Do not edit.\n")]:
        with toy() as root:
            stray = root / "skills/alpha/scripts/_shared" / name
            stray.parent.mkdir(exist_ok=True)
            stray.write_text(text, encoding="utf-8")
            code, out, _ = run(root)
            check(f"{name} in _shared does not start with the generated line, so a run leaves it", code == 1 and stray.exists()
                  and f"NOT NEEDED skills/alpha/scripts/_shared/{name}" in out and "remove it yourself" in out, out)
    with toy() as root:
        old = root / "skills/alpha/scripts/_shared/old.csv"
        old.write_text(ssc.MARK.decode() + "scripts/old.csv.\na,b\n", encoding="utf-8")
        code, out, _ = run(root)
        check("a file of any type in _shared that starts with the generated line is a copy, and a run deletes it",
              code == 0 and not old.exists() and "NOT NEEDED skills/alpha/scripts/_shared/old.csv" in out, out)
    with toy() as root:
        kept = root / "skills/beta/scripts/kept.py"
        kept.write_bytes((root / ALPHA_ERRORS).read_bytes())
        code, out, _ = run(root)
        check("a script outside _shared/ is never touched, even with the generated line", code == 0 and kept.exists()
              and "0 changed" in out, out)
    with toy() as root:
        copy = root / ALPHA_ERRORS
        copy.write_text("# my own work\n", encoding="utf-8")
        check("a helper copy without the generated line fails the check", run(root, "--check")[0] == 2)
        code, _, err = run(root)
        check("a run does not replace it", code == 2 and "toy_errors.py has no generated line" in err
              and copy.read_text(encoding="utf-8") == "# my own work\n", err)
    with toy(sync=False) as root:
        write(root, {"skills/beta/scripts/_shared/toy_quote.py": "# my own work\n"})
        before = tree(root)
        code, _, err = run(root)
        check("when one copy is refused, no other is written first", code == 2 and "has no generated line" in err
              and tree(root) == before, err)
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
    for label, files, words in [
        ("a script that does not parse", {"skills/beta/scripts/bad.py": "def (:\n"}, "bad.py"),
        ("a skill's own module with a helper's name", {"skills/beta/scripts/toy_quote.py": "x = 1\n"},
         "beta_tool.py imports toy_quote, which is both scripts/toy_quote.py and a module of the skill beta"),
        ("a helper with the name of a standard library module",
         {"scripts/queue.py": "", "skills/gamma/scripts/use.py": "import queue\n"},
         "skills/gamma/scripts/use.py imports queue, which is both scripts/queue.py and a standard library module"),
        ("a helper that imports a helper with the name of a standard library module",
         {"scripts/queue.py": "", "scripts/toy_quote.py": "import queue\n"},
         "scripts/toy_quote.py imports queue, which is both scripts/queue.py and a standard library module"),
        ("the same after another helper",
         {"scripts/queue.py": "", "skills/gamma/scripts/use.py": "import toy_errors\nimport queue\n"},
         "skills/gamma/scripts/use.py imports queue, which is both scripts/queue.py and a standard library module"),
        ("a helper with the name of an installed package",
         {"scripts/requests.py": "", "skills/gamma/scripts/use.py": "import requests\n"},
         "skills/gamma/scripts/use.py imports requests, which is both scripts/requests.py and an installed package"),
        ("a folder with only data in it, which is not the skill's own module",
         {"scripts/toy_quote.py": "import toml\n", "skills/beta/scripts/toml/schema.json": "{}"},
         "scripts/toy_quote.py imports toml, which the skill beta would not have"),
        ("a helper that imports a module in another folder", {"scripts/ai/beside.py": "", "scripts/toy_quote.py": "import beside\n"},
         "toy_quote.py imports beside"),
        ("a helper that imports a package under scripts/", {"scripts/toy_quote.py": "from scripts.ai.other import x\n"},
         "toy_quote.py imports scripts"),
        ("a copy imported as _shared.<name>", {"skills/beta/scripts/bad.py": "from _shared.toy_quote import quote\n"},
         "bad.py imports _shared"),
        ("a package that is not listed", {"skills/beta/scripts/bad.py": "import some_package\n"}, "PACKAGES"),
        ("a scripts that is a file", {"skills/gamma/scripts": "x"}, "skills/gamma/scripts is not a folder"),
        ("a _shared that is a file", {"skills/gamma/scripts/_shared": "x"}, "skills/gamma/scripts/_shared is not a folder"),
        ("a folder where a copy belongs", {"skills/gamma/scripts/use.py": "import toy_errors\n",
                                           "skills/gamma/scripts/_shared/toy_errors.py/x": ""}, "toy_errors.py"),
    ]:
        with toy(sync=False) as root:
            write(root, files)
            before = tree(root)
            code, _, err = run(root, "--check")
            check(f"{label}: exit 2 and it is named", code == 2 and words in err and "Traceback" not in err, (code, err))
            check(f"{label}: the check writes nothing", tree(root) == before)
            check(f"{label}: a run writes nothing", run(root)[0] == 2 and tree(root) == before)
    with toy() as root:
        (root / "scripts/toy_token.py").rename(root / "scripts/toy_token2.py")
        before = tree(root)
        code, _, err = run(root)
        check("a helper that was renamed while a skill still imports it: exit 2, and its copy stays",
              code == 2 and "core.py imports toy_token" in err and tree(root) == before, err)
    with tempfile.TemporaryDirectory() as tmp:
        check("a folder with no skills/ is exit 2, not a pass", run(Path(tmp), "--check")[0] == 2)


def test_a_copy_can_be_taken_over():
    """The steps in scripts/ai/README.md: a new name in scripts/, the import changed, a run."""
    with toy() as root:
        copy, tool = root / "skills/beta/scripts/_shared/toy_quote.py", root / "skills/beta/scripts/beta_tool.py"
        text = copy.read_text(encoding="utf-8")
        write(root, {"skills/beta/scripts/beta_quote.py": "".join(l for l in text.splitlines(True) if "GENERATED COPY" not in l)})
        tool.write_text(tool.read_text(encoding="utf-8").replace("from toy_quote", "from beta_quote"), encoding="utf-8")
        code, out, err = run(root)
        check("a copy can be taken over", code == 0 and not copy.exists() and run(root, "--check")[0] == 0, out + err)


def test_links_are_refused():
    for label, link, to in [
        ("a file outside _shared/", "skills/beta/scripts/more.py", "docs/toy.txt"),
        ("a file four levels deep", "skills/beta/scripts/a/b/c/more.txt", "docs/toy.txt"),
        ("a broken link", "skills/beta/scripts/broken.txt", "nowhere"),
        ("a hidden link", "skills/beta/scripts/.hidden", "docs/toy.txt"),
        ("a link in a hidden folder, such as a virtual environment", "skills/beta/scripts/.venv/bin/python", "docs/toy.txt"),
        ("a link in __pycache__", "skills/beta/scripts/__pycache__/x.pyc", "docs/toy.txt"),
        ("a broken link directly in skills/", "skills/broken", "nowhere"),
        ("a link to a file directly in skills/", "skills/notes.txt", "docs/toy.txt"),
    ]:
        with toy() as root:
            path = root / link
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(root / to)
            before = tree(root)
            for args in (["--check"], []):
                code, _, err = run(root, *args)
                check(f"{label} is refused {args}", code == 2 and f"{link} is a symbolic link" in err and tree(root) == before, err)


def test_a_write_that_fails():
    with toy(sync=False) as root:
        real, done = Path.write_bytes, []

        def second_fails(path, data):
            if done:
                raise PermissionError(f"no write: {path}")
            done.append(path)
            return real(path, data)
        Path.write_bytes = second_fails
        try:
            code, _, err = run(root)
        finally:
            Path.write_bytes = real
        check("a write the system refuses is exit 2, and the copy written before it stays",
              code == 2 and "no write" in err and done[0].exists(), err)


def test_below_the_floor():
    floor = ssc.FLOOR
    check("the floor is the first Python with sys.stdlib_module_names", floor == (3, 10))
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
              and COPIES <= set(tree(root)) and "5 copies" in out, out)
    with toy() as root:
        write(root, {"skills/alpha/scripts/dotted.py": "import alpha_kit.core\nimport os.path\n"})
        code, _, err = run(root, "--check")
        check("a dotted import means its first part", code == 0, err)
    with toy() as root:
        write(root, {"skills/alpha/scripts/uses.py": "import kit3\nimport kit4\n", "skills/alpha/scripts/kit3/tool.py": "",
                     "skills/alpha/scripts/kit4/more/deep.py": ""})
        code, _, err = run(root, "--check")
        check("a folder without an __init__.py is the skill's own module when it holds Python, at any depth", code == 0, err)


def test_left_alone():
    with toy() as root:
        write(root, {"skills/alpha/scripts/_shared/__pycache__/toy_errors.pyc": "x", "skills/alpha/scripts/_shared/.DS_Store": "x",
                     "skills/alpha/references/x.py": "from toy_unused import x\n",
                     "skills/alpha/scripts/rel.py": "from .toy_unused import x\nimport json\nimport requests\nimport beside\n",
                     "skills/alpha/scripts/beside.py": "", "skills/alpha/scripts/notes.txt": "not Python (",
                     "skills/alpha/scripts/kit2/tool.py": "import near\nimport alpha_kit\n",
                     "skills/alpha/scripts/kit2/near.py": ""})
        code, out, _ = run(root, "--check")
        check("caches, hidden files, Python outside scripts/, files that are not Python, relative imports, a listed package and a skill's own modules ask for nothing", code == 0, out)
    with toy() as root:
        write(root, {"skills/alpha/scripts/browser.py": "def driver():\n    from selenium import webdriver\n    return webdriver\n"})
        code, _, err = run(root, "--check")
        check("selenium is a listed package, also when a function imports it", code == 0, err)
    with toy() as root:
        write(root, {"skills/alpha/scripts/document.py": "from docx import Document\n"})
        code, _, err = run(root, "--check")
        check("docx, the module of python-docx, is a listed package", code == 0, err)


LOOKUP = {"alpha": ("scripts/tools/toy_lookup.py", "docs/toy-data.json")}
LOOKUP_FILES = {
    "scripts/tools/toy_lookup.py": "#!/usr/bin/env python3\nimport json\nfrom pathlib import Path\n"
                                   "print(json.loads(Path(__file__).with_name('toy-data.json').read_text())['x'])\n",
    "docs/toy-data.json": '{"x": "found"}\n',
}
LOOKUP_COPIES = {"skills/alpha/scripts/_shared/toy_lookup.py", "skills/alpha/scripts/_shared/toy-data.json"}


@contextlib.contextmanager
def listing(files=(), listed=LOOKUP, sync=True):
    """The toy repository with a tool and its data file on the list."""
    with toy(sync=False) as root, mock.patch.dict(ssc.LISTED, listed):
        write(root, {**LOOKUP_FILES, **dict(files)})
        if sync:
            check("the listed files are copied", run(root)[0] == 0)
        yield root


def test_listed_files():
    data, tool = "skills/alpha/scripts/_shared/toy-data.json", "skills/alpha/scripts/_shared/toy_lookup.py"
    with listing() as root:
        odd = b'{"x": "found"}\r\n\xff'
        (root / "docs/toy-data.json").write_bytes(odd)
        check("also with other line ends and bytes that are no text", run(root)[0] == 0 and (root / data).read_bytes() == odd)
    with listing() as root:
        after = tree(root)
        check("a listed tool and its data are copied, beside the helpers", LOOKUP_COPIES | COPIES <= set(after), sorted(after))
        check("a data file is copied byte for byte", after[data] == after["docs/toy-data.json"])
        lines = after[tool].decode().split("\n")
        check("a tool names its source, below its #! line", lines[0].startswith("#!")
              and lines[1].startswith("# GENERATED COPY of scripts/tools/toy_lookup.py. Do not edit"), lines[1])
        check("the check is clean", run(root, "--check")[0] == 0 and run(root)[1].endswith("6 copies in place, 0 changed\n"))
        user = root.parent / "user"
        user.mkdir()
        shutil.copytree(root / "skills/alpha", root.parent / "bare")
        got = python(user, root.parent / "bare/scripts/_shared/toy_lookup.py")
        check("the tool finds its data in the skill's folder alone", got == "found", got)
    for label, name in (("the data file changed", "docs/toy-data.json"), ("the copy of the data was edited", data),
                        ("the tool changed", "scripts/tools/toy_lookup.py"), ("the copy of the tool was edited", tool)):
        with listing() as root:
            (root / name).write_bytes((root / name).read_bytes() + b"\n")
            copy = data if "data" in name else tool
            code, out, _ = run(root, "--check")
            check(f"{label}: the check names the copy", code == 1 and f"DIFFERS {copy}\n" in out, out)
            check(f"{label}: a run repairs the copy", run(root)[0] == 0 and run(root, "--check")[0] == 0)
    with listing({"skills/alpha/scripts/alpha_kit/toy_lookup.py": ""}) as root:
        check("a module inside a package of the skill may have the tool's name", (root / tool).exists())
    with listing() as root:
        (root / data).unlink()
        check("a missing copy is named", f"MISSING {data}\n" in run(root, "--check")[1])
    with listing() as root, mock.patch.dict(ssc.LISTED, clear=True):
        code, out, _ = run(root)
        check("files taken off the list: a run deletes the tool, and leaves the data for a person", code == 1
              and not (root / tool).exists() and (root / data).exists() and f"NOT NEEDED {data} (it has no generated line" in out, out)


def test_a_listed_file_that_is_refused():
    lookup, data = LOOKUP["alpha"]

    def tool(text):
        return {lookup: text + "\n"}
    for label, files, listed, words in [
        ("a tool that imports a module beside it", {**tool("import beside"), "scripts/tools/beside.py": ""}, (lookup,), "toy_lookup.py imports beside"),
        ("a tool that imports a helper", tool("from toy_errors import ToyError"), (lookup,), "toy_lookup.py imports toy_errors"),
        ("a tool that imports an installed package", tool("import requests"), (lookup,), "toy_lookup.py imports requests"),
        ("a tool with a relative import", tool("from . import json"), (lookup,), "toy_lookup.py has a relative import"),
        ("a tool with a relative import of a module", tool("from .json import x"), (lookup,), "toy_lookup.py has a relative import"),
        ("a tool that does not parse", tool("def (:"), (lookup,), "toy_lookup.py"),
        ("a tool with a helper's name", {"scripts/tools/toy_errors.py": ""}, ("scripts/tools/toy_errors.py",), "the name of a helper"),
        ("a tool with a standard library module's name", {"scripts/tools/json.py": ""}, ("scripts/tools/json.py",), "a standard library module"),
        ("a tool with a package's name", {"scripts/tools/requests.py": ""}, ("scripts/tools/requests.py",), "an installed package"),
        ("a tool with the name of the skill's own script", {"scripts/tools/alpha_tool.py": ""}, ("scripts/tools/alpha_tool.py",), "the skill's own module"),
        ("a tool with the name of the skill's own package", {"scripts/tools/alpha_kit.py": ""}, ("scripts/tools/alpha_kit.py",), "the skill's own module"),
        ("a helper on the list", {}, ("scripts/toy_quote.py",), "is a helper"),
        ("a file that is not there", {}, ("docs/nowhere.json",), "docs/nowhere.json, which is not a regular file"),
        ("a folder", {}, ("docs",), "docs, which is not a regular file"),
        ("a path with ..", {}, ("scripts/../docs/toy-data.json",), "scripts/../docs/toy-data.json"),
        ("a path with .", {}, ("docs/./toy-data.json",), "docs/./toy-data.json"),
        ("a path with a double slash", {}, ("docs//toy-data.json",), "docs//toy-data.json"),
        ("a hidden file", {"docs/.toy.json": "{}"}, ("docs/.toy.json",), "docs/.toy.json"),
        ("a file in skills/", {}, ("skills/README.md",), "skills/README.md"),
        ("two files of one name", {"scripts/toy-data.json": "{}"}, (data, "scripts/toy-data.json"), "toy-data.json"),
        ("two names that differ in letter case only", {"scripts/Toy-Data.json": "{}"}, (data, "scripts/Toy-Data.json"), "letter case"),
        ("the same two the other way round", {"scripts/Toy-Data.json": "{}"}, ("scripts/Toy-Data.json", data), "letter case"),
        ("a folder where the data belongs", {"skills/alpha/scripts/_shared/toy-data.json/x": ""}, (data,), "is a folder where a copy belongs"),
        ("a name that differs from a helper copy's in letter case only", {"docs/TOY_errors.py": ""}, ("docs/TOY_errors.py",), "letter case"),
    ]:
        with listing(files, {"alpha": listed}, sync=False) as root:
            before = tree(root)
            code, _, err = run(root, "--check")
            check(f"list, {label}: exit 2 and it is named", code == 2 and words in err and "Traceback" not in err, (code, err))
            check(f"list, {label}: a run writes nothing", run(root)[0] == 2 and tree(root) == before)
    for label, name, files in (("a skill that is not there", "alpah", {}), ("a file in skills/", "README.md", {}),
                               ("a file that sorts last", "zz.txt", {"skills/zz.txt": ""}),
                               ("a folder that is left over", "ghost", {"skills/ghost/__pycache__/x.pyc": ""})):
        with listing(files, {name: LOOKUP["alpha"]}, sync=False) as root:
            before = tree(root)
            code, _, err = run(root)
            check(f"list, {label} in place of a skill: exit 2 and nothing is written",
                  code == 2 and f"no skill: {name}" in err and tree(root) == before, err)
    for link, to in ((data, "toy.txt"), ("docs/linked", ".")):
        with listing(listed={"alpha": (data if link == data else "docs/linked/toy-data.json",)}, sync=False) as root:
            (root / link).unlink(missing_ok=True)
            (root / link).symlink_to(to)
            check(f"list, a source through the link {link}: exit 2", run(root)[0] == 2 and not (root / "skills/alpha/scripts/_shared").exists())
    with listing(sync=False) as root, mock.patch.dict(ssc.LISTED, {"alpha": (str(root / data),)}):
        code, _, err = run(root)
        check("list, a path from the root of the disk: exit 2", code == 2 and "plain path" in err, err)
    with listing({"skills/alpha/scripts/_shared/toy_lookup.py": "# my own work\n"}, sync=False) as root:
        code, _, err = run(root)
        check("list, a person's own file where the tool's copy belongs: exit 2, and it stays", code == 2 and "has no generated line" in err, err)


def test_the_real_list():
    names = [Path(name).name for name in REAL_LISTED["revenue-cloud-data-model"]]
    check("the data model skill gets its lookup and the two files that it reads",
          names == ["query_erd.py", "erd-data.json", "contracts-erd-data.json"], names)


def test_the_copies_work():
    with toy() as root:
        base = root.parent
        user = base / "user"
        user.mkdir()
        tool = "skills/alpha/scripts/alpha_tool.py"
        bare = base / "bare"
        shutil.copytree(root / "skills/alpha", bare / "alpha")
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
        both = ("import runpy, sys\na = runpy.run_path(sys.argv[1]); b = runpy.run_path(sys.argv[2])\n"
                "print(a['run']('a'), b['run']())\n")
        got = python(user, "-c", both, root / tool, root / "skills/beta/scripts/beta_tool.py")
        check("one process can load two skills", got == "ALPHA token-a BETA 'ToyError'", got)


if __name__ == "__main__":
    old = sys.version_info < ssc.FLOOR
    harness = Harness("sync skill copies", expected=2 if old else 205)
    check = harness.check
    if old:  # the generator refuses to run here, so that is all there is to check
        print("sync skill copies: needs Python {}.{}, so only the refusal is checked".format(*ssc.FLOOR))
        test_below_the_floor()
        sys.exit(harness.finish())
    sys.exit(harness.run_groups(globals()))
