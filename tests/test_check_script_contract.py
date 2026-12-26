"""Offline checks for scripts/ai/check_script_contract.py, the lint of the scripts inside skill folders.

Each case builds a small repository with one skill in a temporary folder, changes one thing and runs the lint.

The last part checks two rows of the contract that the lint leaves to it: a run leaves no file in the skill's folder,
and a script for one org refuses a second one. It RUNS every script in skills/, each in a copy of its skill, with
nothing to reach an org with: `trial()` has the details.

Run: python tests/test_check_script_contract.py   (stdlib only; no org, no network)
"""
import ast
import contextlib
import inspect
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_script_contract as lint  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

TOOL = "skills/toy/scripts/tool.py"
KIT = "skills/toy/scripts/kit/core.py"
LINES = 'HERE = Path(__file__).resolve().parent\nsys.path[:0] = [str(HERE), str(HERE / "_shared")]\n'
SCRIPT = f'''"""Purge toys.

Org access: deletes.

Exit 0 when done, 1 when a toy stays,
2 for bad input.
"""
import argparse
import sys
from pathlib import Path

{LINES}from kit.core import run
from toy_errors import ToyError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("toy")
    parser.add_argument("-t", "--target-org", required=True)
    parser.add_argument("--execute", action="store_true")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
'''
SKILL = '''---
name: toy
description: Toys.
metadata:
  writes_org: "true"
  destructive: "true"
---

# Toy

## DO NOT

- **DO NOT** run `tool.py --execute` without a yes.

## Usage

Run it.
'''
FILES = {"scripts/toy_errors.py": "", "skills/README.md": "",
         "skills/toy/SKILL.md": SKILL, TOOL: SCRIPT, KIT: "def run(args):\n    return open(args.toy).read()\n"}
ORG = 'def run(p):\n    p.add_argument("--org")\n'
READS = SCRIPT.replace("access: deletes", "access: reads").replace('    parser.add_argument("--execute", action="store_true")\n', "")


@contextlib.contextmanager
def toy(files=()):
    with tempfile.TemporaryDirectory() as tmp:
        for rel, text in {**FILES, **dict(files)}.items():
            if text is not None:
                path = Path(tmp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        yield Path(tmp)


def run(root, *args):
    """(exit code, {(file, rule)} found, everything printed) for the repository at `root`."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = lint.main(list(args), root=root)
    return code, {tuple(l.split(": ")[:2]) for l in out.getvalue().splitlines() if l.startswith("skills/")}, out.getvalue()


def changed(old, new, text=SCRIPT):
    assert text.count(old) == 1, (text.count(old), old)
    return text.replace(old, new)


def test_this_repository():
    done = subprocess.run([sys.executable, str(REPO / "scripts/ai/check_script_contract.py")], capture_output=True, text=True)
    check("this repository's skill scripts keep the contract, and some are read", done.returncode == 0
          and re.search(r"[1-9]\d* file\(s\), 0 finding", done.stdout), done.stdout + done.stderr)


def test_what_passes():
    nothing = SCRIPT.replace("access: deletes", "access: none").replace('"-t", "--target-org", required=True', '"--json"')
    for label, files in [
        ("a script that meets every rule", {}),
        ("a script that only reads, in a skill that writes nothing", {TOOL: READS, "skills/toy/SKILL.md": "---\nname: toy\n---\n"}),
        ("a script that touches no org", {TOOL: nothing}),
        ("a script that writes, without the destructive key", {
            TOOL: SCRIPT.replace("access: deletes", "access: writes"),
            "skills/toy/SKILL.md": SKILL.replace('  destructive: "true"\n', "").replace("tool.py", "it")}),
        ("--dry-run in place of --execute", {TOOL: changed('"--execute"', '"--dry-run"')}),
        ("--preview in place of --execute", {TOOL: changed('"--execute"', '"--preview"')}),
        ("--confirm in place of --execute", {TOOL: changed('"--execute"', '"--confirm"')}),
        # The lint goes by the end of the name, and does not look at what the subclass does with the docstring.
        ("a subclass of ArgumentParser that gets the docstring", {TOOL: changed("argparse.ArgumentParser(", "ToyArgumentParser(")}),
        ("the docstring in the epilog", {TOOL: changed("description=__doc__", "epilog=__doc__")}),
        ("a module with another if at the top", {KIT: "def run():\n    pass\n\n\nif x:\n    y = 1\n"}),
        ("a script that imports only the standard library and an installed package, without the path lines", {
            TOOL: READS.replace(LINES, "").replace("from kit.core import run\nfrom toy_errors import ToyError\n", "import requests\n")}),
        ("a module beside the script that only a module of a package imports", {
            "skills/toy/scripts/beside.py": "x = 1\n", KIT: "import beside\n\n\ndef run():\n    pass\n"}),
        ("a module beside the script that the script imports", {
            "skills/toy/scripts/beside.py": "x = 1\n", TOOL: changed("from kit.core", "import beside\nfrom kit.core")}),
        ("other words in an option that hold token or org", {TOOL: changed('"toy"', '"--tokens", "--my-org", "--tokenizer"')}),
        ("an access line without a full stop", {TOOL: changed("access: deletes.", "access: deletes")}),
        ("an indented access line with a space at its end", {TOOL: changed("Org access: deletes.", "  Org access: deletes. ")}),
        ("more to say on the line after the access line", {
            TOOL: changed("access: deletes.", "access: writes.\nReads back what it wrote.")}),
        ("a script named under a smaller heading in the DO NOT section", {
            "skills/toy/SKILL.md": changed("## DO NOT\n", "## DO NOT\n\n### Purge\n", SKILL)}),
        ("--source-org beside --target-org", {TOOL: changed('"toy"', '"--source-org"')}),
        ("a repeatable --target-org", {TOOL: changed("required=True", 'action="append"', READS)}),
        *((f"the dest {dest}", {TOOL: changed('"toy"', f'"--toy", dest="{dest}"')}) for dest in ("source_org", "target_org")),
        ("the exit codes in a list right below the line", {
            TOOL: changed("Exit 0 when done, 1 when a toy stays,\n2 for", "Exit codes:\n  0  done\n  2  for")}),
        ("an __init__.py that nothing imports", {"skills/toy/scripts/__init__.py": ""}),
        ("a script that only reads, in a skill whose metadata cannot be read", {TOOL: READS, "skills/toy/SKILL.md": "# Toy\n"}),
        ("a docstring that says Exits", {TOOL: changed("Exit 0", "Exits 0")}),
        ("a __main__ test inside a function, in a module", {KIT: 'def run():\n    if __name__ == "__main__":\n        pass\n'}),
        ("copies in _shared/, hidden files and files that are not Python", {
            "skills/toy/scripts/_shared/bad.py": ORG, "skills/toy/scripts/.venv/bad.py": ORG,
            "skills/toy/scripts/run.sh": "x"}),
        ("a skill without scripts", {"skills/other/SKILL.md": ""}),
    ]:
        with toy(files) as root:
            code, _, out = run(root)
            check(f"passes: {label}", code == 0 and "0 finding(s)" in out, out)


def test_what_is_found():
    meta = "skills/toy/SKILL.md"
    for label, rule, files in [
        ("an --org option", "org-option", {TOOL: changed('"-t", "--target-org"', '"--org", "--target-org"')}),
        ("an --org option in a module", "org-option", {KIT: ORG}),
        # argparse takes `--org x` as short for each of these three, so the old name would go on working.
        *((f"an {name} option", "org-option", {TOOL: changed('"toy"', f'"{name}"')}) for name in (
            "--organization", "--orgname", "--org-alias")),
        *((f"{label}, {name}", "org-option", {TOOL: changed('"toy"', f'"{name}"')}) for label, name in (
            ("a single dash", "-org"), ("capital letters", "--ORG"), ("a positional argument", "org"))),
        # argparse takes `--target-org x` as short for each of these.
        *((f"an {name} option", "org-option", {TOOL: changed('"toy"', f'"{name}"')}) for name in (
            "--target-orgs", "--target-org-alias")),
        ("the dest target_orgs", "org-option", {TOOL: changed('"toy"', '"--toy", dest="target_orgs"')}),
        ("a dest in capital letters", "org-option", {TOOL: changed('"toy"', '"-o", dest="ORG"')}),
        ("-o with the dest org", "org-option", {TOOL: changed('"toy"', '"-o", dest="org"')}),
        ("a dest that begins with org", "org-option", {TOOL: changed('"toy"', '"-o", dest="org_alias"')}),
        ("a dest that names a token", "token-option", {TOOL: changed('"toy"', '"--key", dest="access_token"')}),
        ("a dest in a variable", "option-names", {TOOL: changed('"toy"', '"--toy", dest=NAME')}),
        ("a dest that stands for --target-org", "org-access", {TOOL: changed('"--target-org"', '"-o", dest="target_org"', READS)}),
        ("an --access-token option", "token-option", {TOOL: changed('"toy"', '"--access-token"')}),
        ("a --token option", "token-option", {TOOL: changed('"toy"', '"--token"')}),
        ("a --session-id option", "token-option", {TOOL: changed('"toy"', '"--session-id"')}),
        ("a --sid option", "token-option", {TOOL: changed('"toy"', '"--sid"')}),
        *((f"an {name} option", "token-option", {TOOL: changed('"toy"', f'"{name}"')}) for name in (
            "--access_token", "--accesstoken", "--accessToken", "--oauth-token", "--sf-access-token", "--sessionId", "--session")),
        ("add_argument under another name", "option-names", {TOOL: changed('    parser.add_argument("toy")', '    add = parser.add_argument\n    add("--org")')}),
        ("an option name in a variable", "option-names", {TOOL: changed('"toy"', "NAME")}),
        ("an option name that is a number", "option-names", {TOOL: changed('"toy"', "5")}),
        ("option names in a list", "option-names", {TOOL: changed('"toy"', "*NAMES")}),
        ("no path lines, with a helper", "path-lines", {TOOL: changed(LINES, "").replace("from kit.core import run\n", "")}),
        ("no path lines, with only a module of the skill", "path-lines", {TOOL: changed(LINES, "").replace("from toy_errors import ToyError\n", "")}),
        ("no path lines, in a module beside the script", "path-lines", {
            "skills/toy/scripts/beside.py": "import toy_errors\n", TOOL: changed("from kit.core", "import beside\nfrom kit.core")}),
        ("one path line", "path-lines", {TOOL: changed('sys.path[:0] = [str(HERE), str(HERE / "_shared")]\n', "")}),
        ("path lines without _shared", "path-lines", {TOOL: changed(', str(HERE / "_shared")', "")}),
        ("path lines after the imports", "path-lines", {TOOL: changed(LINES, "").replace("import ToyError\n", "import ToyError\n" + LINES)}),
        ("path lines after an import in a function", "path-lines", {
            TOOL: changed(LINES, "def early():\n    import toy_errors\n\n\n" + LINES)}),
        ("a file that is neither a script nor imported", "main", {TOOL: changed('if __name__ == "__main__":\n    main()', "main()")}),
        ("a file that only imports itself", "main", {"skills/toy/scripts/beside.py": LINES + "import beside\n"}),
        *((f"{name} in scripts/", "main", {f"skills/toy/scripts/{name}": ""}) for name in ("conftest.py", "test_tool.py")),
        ("no docstring in --help", "help", {TOOL: changed("description=__doc__", "description='Purge toys'")}),
        ("only a part of the docstring in --help", "help", {TOOL: changed("__doc__", "__doc__.split()[0]")}),
        ("no parser", "help", {TOOL: changed("argparse.ArgumentParser(description=__doc__)", "make(description=__doc__)")}),
        ("no exit codes", "exit-codes", {TOOL: changed("Exit 0", "Ends 0")}),
        ("the docstring as another argument of the parser", "help", {TOOL: changed("description=__doc__", "prog=__doc__")}),
        ("exit codes without 0", "exit-codes", {TOOL: changed("Exit 0 when done, 1", "Exit 1")}),
        ("exit codes without 2", "exit-codes", {TOOL: changed("2 for bad", "for bad")}),
        ("a 2 only in another paragraph", "exit-codes", {TOOL: changed("2 for bad input", "\nTakes 2 toys")}),
        ("a blank line between the Exit line and the codes", "exit-codes", {TOOL: changed("Exit 0", "Exit codes:\n\n0")}),
        ("a first Exit line without the codes", "exit-codes", {TOOL: changed("Exit 0", "Exit early if you can.\n\nExit 0")}),
        ("Exit in the middle of a line", "exit-codes", {TOOL: changed("Exit 0", "It does Exit 0")}),
        ("exit in small letters", "exit-codes", {TOOL: changed("Exit 0", "exit 0")}),
        ("an access line in the docstring of a function", "org-access", {
            TOOL: changed("Org access: deletes.", "").replace("def main():\n", 'def main():\n    """Org access: deletes."""\n')}),
        ("no access line, and an option with org in its name", "org-access", {
            TOOL: changed("Org access: deletes.", "").replace("--target-org", "--my-org").replace("--execute", "--now"),
            meta: "---\nname: toy\n---\n"}),
        ("no access line", "org-access", {TOOL: changed("Org access: deletes.", "")}),
        *((f"the access line {line!r}", "org-access", {TOOL: changed("access: deletes.", f"access: {line}")}) for line in (
            "reads and writes.", "reads; deletes toys with --yes.", "reads/writes.", "reads, mostly.", "some.",
            "reads. It also deletes records with --yes.",
            "reads.writes", "Reads.", "")),
        ("the access words in the middle of a line", "org-access", {TOOL: changed("Org access: deletes.", "The tool's Org access: reads.")}),
        ("two access lines", "org-access", {TOOL: changed("access: deletes.", "access: reads.\nOrg access: deletes.")}),
        ("the same access line twice", "org-access", {TOOL: changed("access: deletes.", "access: deletes.\nOrg access: deletes.")}),
        ("a second access line in another form", "org-access", {TOOL: changed("access: deletes.", "access: deletes.\nOrg access: some.")}),
        ("access none with --target-org", "org-access", {TOOL: changed("access: reads", "access: none", READS)}),
        ("access reads without --target-org", "org-access", {TOOL: changed("--target-org", "--target", READS)}),
        ("access reads with --source-org and no --target-org", "org-access", {TOOL: changed("--target-org", "--source-org", READS)}),
        ("a writer in a skill without writes_org", "org-access", {
            TOOL: changed("access: deletes", "access: writes"), meta: "---\nname: toy\n---\n"}),
        ("a writer without a preview", "preview", {
            TOOL: changed("access: deletes", "access: writes").replace('"--execute"', '"--now"')}),
        ("a deleter without the destructive key", "destructive", {meta: changed('  destructive: "true"\n', "", SKILL)}),
        ("a deleter the DO NOT section does not name", "destructive", {meta: changed("tool.py", "it", SKILL)}),
        ("a name that ends the same way in the DO NOT section", "destructive", {meta: changed("`tool.py", "`my-tool.py", SKILL)}),
        ("a name that starts the same way in the DO NOT section", "destructive", {meta: changed("tool.py", "tool.pyx", SKILL)}),
        ("a longer name in the DO NOT section", "destructive", {meta: changed("`tool.py", "`my_tool.py", SKILL)}),
        ("a name in another section", "destructive", {meta: changed("tool.py", "it", SKILL).replace("Run it", "Run tool.py")}),
        ("a name under a later heading of the first level", "destructive", {
            meta: changed("tool.py", "it", SKILL).replace("## Usage\n\nRun it", "# Usage\n\nRun tool.py")}),
        ("a name in a comment", "destructive", {meta: changed("`tool.py --execute`", "it <!-- tool.py -->", SKILL)}),
    ]:
        with toy(files) as root:
            code, found, out = run(root)
            where = next(path for path in files if path != meta) if set(files) - {meta} else TOOL
            check(f"found: {label}", code == 1 and found == {(where, rule)}, out)
    for text, words in ((changed("access: reads", "access: none", READS), "none`, and this file defines a --target-org"),
                        (changed("--target-org", "--target", READS), "reads`, and this file defines no --target-org")):
        with toy({TOOL: text}) as root:
            check(f"the finding says: {words}", words in run(root)[2], run(root)[2])
    for name, text in (("cli.py", 'if __name__ == "__main__":\n    pass\n'), ("__main__.py", "run()\n"),
                       ("purge.py", "p = ArgumentParser()\n"), ("own.py", "p = OwnArgumentParser()\n")):
        with toy({f"skills/toy/scripts/kit/{name}": text}) as root:
            check(f"{name} in a package folder has to meet the rules for scripts", run(root)[1] == {
                (f"skills/toy/scripts/kit/{name}", rule) for rule in ("help", "exit-codes", "org-access")})
    with toy({TOOL: changed("--target-org", "--target-orgs", READS)}) as root:
        _, found, out = run(root)
        check("the finding for --target-orgs says to make --target-org repeatable",
              (TOOL, "org-option") in found and '--target-org, and for several orgs it is repeatable (action="append")' in out, out)
    with toy({"skills/toy/scripts/test_tool.py": ""}) as root:
        check("the finding for a test file says where a skill's tests go", "tests/ folder" in run(root)[2], run(root)[2])
    unsafe = changed("Org access: deletes.", "").replace('"--execute"', '"--now"')
    with toy({TOOL: unsafe, meta: "---\nname: toy\n---\n"}) as root:
        _, _, out = run(root)
        check("a script without an access line gets one finding for it, with the four forms", out.count("org-access") == 1
              and all(f"`Org access: {word}.`" in out for word in ("none", "reads", "writes", "deletes")), out)
        code, found, out = run(root)
        check("a script without an access line also has to meet the rules for a script that deletes", code == 1 and found == {
            (TOOL, "org-access"), (TOOL, "preview"), (TOOL, "destructive")} and "may delete" in out, out)


def test_no_rule_can_be_switched_off():
    """Looks for a parameter, a list and a rule that passes over a real script. A switch of another kind, such as
    an environment variable, a comment in the script or a file beside it, is for the review to find."""
    check("the lint takes the arguments and the folder, and nothing else",
          [list(inspect.signature(f).parameters) for f in (lint.main, lint.findings)] == [["argv", "root"], ["root"]])
    check("it holds no list of exceptions", not [name for name in vars(lint) if "exception" in name.lower()])
    for path in sorted(REPO.glob("skills/*/scripts/*.py")):
        rel = path.relative_to(REPO).as_posix()
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        rest = text.splitlines(keepends=True)[tree.body[0].end_lineno if ast.get_docstring(tree) else 0:]
        text = '"""Nothing."""\nimport toy_errors\n' + "".join(rest).replace("__doc__", "None") + (
            '\nArgumentParser().add_argument("--target-org")\nparser.add_argument("--org", dest="token")\nparser.add_argument(NAME)\n')
        for name in lint.PREVIEW:
            text = text.replace(name, "--now")
        skill = f"skills/{rel.split('/')[1]}/SKILL.md"
        with toy({rel: text.replace("__main__", "main"), skill: "---\nname: broken\n---\n"}) as root:
            _, found, out = run(root)
            check(f"broken on purpose, {path.name} has a finding for each of the ten rules", {(rel, rule) for rule in (
                "org-option", "token-option", "option-names", "path-lines", "main", "help", "org-access", "exit-codes",
                "preview", "destructive")} <= found, out)


def test_where_findings_go():
    with toy({TOOL: changed("Exit 0", "Ends 0")}) as root, contextlib.redirect_stdout(io.StringIO()) as out:
        lint.main([], root=root)
    check("findings are printed to standard output", f"{TOOL}: exit-codes" in out.getvalue(), out.getvalue())


def test_the_count():
    with toy({"skills/toy/scripts/kit/more.py": "", "skills/other/scripts/__init__.py": ""}) as root:
        check("the files of all skills are counted", "check_script_contract: 4 file(s), 0" in run(root)[2], run(root)[2])


def test_cannot_run():
    for label, files, words in [
        ("a script that does not parse", {TOOL: "def (:\n"}, "tool.py"),
        ("a SKILL.md without metadata", {"skills/toy/SKILL.md": "# Toy\n"}, "toy/SKILL.md: no YAML front matter"),
        ("no SKILL.md", {"skills/toy/SKILL.md": None}, "SKILL.md"),
    ]:
        with toy(files) as root:
            code, _, out = run(root)
            check(f"exit 2: {label}", code == 2 and words in out and "finding(s)" not in out, out)
    with toy() as root:
        (root / "skills/toy/scripts/link.py").symlink_to(root / TOOL)
        check("exit 2: a symbolic link", run(root)[0] == 2)
    with toy() as root:
        code, _, out = run(root, "--fix")
        check("exit 2: an argument", code == 2 and "usage" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        check("exit 2: a folder with no skills/", run(Path(tmp))[0] == 2)


# Python reads this file before the script. It stops every program but the fake `sf`, and every use of the network,
# and writes down each attempt, because the script may catch the error and go on.
GUARD = """
import os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "bin", "sf")

def guard(event, args):
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn"):
        env = args[3 if event == "subprocess.Popen" else 2]
        if shutil.which(os.fsdecode(args[0]), path=(os.environ if env is None else env).get("PATH", "")) == FAKE:
            return
    elif event not in ("os.system", "os.spawn", "os.fork", "os.forkpty", "pty.spawn", "socket.connect", "socket.getaddrinfo",
                       "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto", "socket.sendmsg"):
        return
    with open(os.path.join(HERE, "blocked"), "a") as log:
        log.write(event + " " + repr(args[:2]) + "\\n")
    raise PermissionError(event + " is blocked in this test")

sys.addaudithook(guard)
"""
FAKE_SF = '#!/bin/sh\necho "sf $*" >> "$0.calls"\necho "{}"\nexit 1\n'
TWICE = [["--target-org", "one", "--target-org", "two"], ["--target-org=one", "--target-org=two"],
         ["--target-org", "one", "--target", "two"], ["--target", "one", "--target-org", "two"], ["--targ=one", "--targ=two"]]


@contextlib.contextmanager
def trial(script):
    """Copy the script's skill out alone and yield a function that runs the script there, started from an empty folder.

    The run finds one program, a fake `sf` that writes down its calls. Another program, by whatever path, and the network
    are blocked. HOME is an empty folder, so the sf CLI's own files are not found either. The function gives back the
    finished process, what the script tried to reach (calls of the fake included) and the files that are new."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        skill = tmp / "work" / script.parents[1].name
        shutil.copytree(script.parents[1], skill, ignore=shutil.ignore_patterns("__pycache__"))
        for folder in ("work/empty", "home", "guard/bin"):
            (tmp / folder).mkdir(parents=True)
        (tmp / "guard/sitecustomize.py").write_text(GUARD, encoding="utf-8")
        fake = tmp / "guard/bin/sf"
        fake.write_text(FAKE_SF, encoding="utf-8")
        fake.chmod(0o755)
        env = {"PATH": str(fake.parent), "PYTHONPATH": str(tmp / "guard"), "HOME": str(tmp / "home"), "PYTHONUTF8": "1"}
        logs = [tmp / "guard/bin/sf.calls", tmp / "guard/blocked"]

        def start(*args):
            before = set((tmp / "work").rglob("*"))
            done = subprocess.run([sys.executable, str(skill / "scripts" / script.name), *args], cwd=tmp / "work/empty",
                                  env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            reached = [line for log in logs if log.exists() for line in log.read_text(encoding="utf-8").splitlines()]
            for log in logs:
                log.unlink(missing_ok=True)
            return done, reached, sorted(str(p.relative_to(tmp / "work")) for p in set((tmp / "work").rglob("*")) - before)
        yield start


def is_main(tree):
    return any(isinstance(node, ast.If) and "__main__" in ast.unparse(node.test) for node in tree.body)


def kind_of(tree, shown):
    """"no org", "one org" or "several orgs", from the usage lines of --help and the source; else why it is unclear."""
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and lint.called(n) == "add_argument" and "--target-org" in map(lint.text, n.args)]
    if not shown and not calls:
        return "no org"
    if not shown or len(calls) != 1:
        return (f"cannot classify: the usage lines of --help {'show' if shown else 'do not show'} --target-org, and the file "
                f"has {len(calls)} add_argument call(s) with that name")
    action = {k.arg: k.value for k in calls[0].keywords}
    if None in action:
        return "cannot classify: ** in the add_argument call of --target-org"
    action = action.get("action")
    if action is None or isinstance(action, ast.Name) or lint.text(action) == "store":
        return "one org"
    return "several orgs" if lint.text(action) == "append" else f"cannot classify: action={ast.unparse(action)}"


def contract_problems(script):
    """(kind, the problems) of one script directly in a skill's scripts/."""
    tree = ast.parse(script.read_text(encoding="utf-8"))
    with trial(script) as start:
        done, reached, new = start("--help")
        problems = [f"--help left {name}" for name in new] + [f"--help reached for: {what}" for what in reached]
        if done.returncode or not done.stdout.startswith("usage:"):
            return "?", problems + [f"cannot classify: --help ends with {done.returncode} and prints no usage; {done.stderr[-300:]}"]
        kind = kind_of(tree, "--target-org" in done.stdout.split("\n\n")[0])
        if kind.startswith("cannot"):
            return "?", problems + [kind]
        if kind != "one org":
            return kind, problems
        short_off = [k.value for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "allow_abbrev"]
        short_off = len(short_off) == 1 and getattr(short_off[0], "value", None) is False
        for args in TWICE:
            done, reached, new = start(*args)
            error = done.stderr.partition(": error: ")[2]
            # The error has to be about the org: a script may also end with 2 because another argument is missing.
            about_org = "--targ" in error or (error and short_off and args not in TWICE[:2])
            if done.returncode != 2 or not about_org or reached or new:
                problems.append(f"{' '.join(args)}: exit {done.returncode}, error {error.strip()!r}, reached for {reached}, left {new}")
    return kind, problems


ONCE = """
class Once(argparse.Action):
    def __call__(self, parser, namespace, value, option=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("--target-org is given more than once")
        setattr(namespace, self.dest, value)
"""
HEAD = "import argparse, os, socket, subprocess, sys\nfrom pathlib import Path\n"
PARSER = "p = argparse.ArgumentParser()\n"
OPTION = 'p.add_argument("--target-org", action=Once)\n'
GOOD = HEAD + ONCE + PARSER + OPTION + "p.parse_args()\n"
QUIET = """was = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import helper
finally:
    sys.dont_write_bytecode = was
"""
SHARED_PATH = 'sys.path.insert(0, str(Path(__file__).parent / "_shared"))\n'


def before_parsing(line):
    """A script that is right but for one line, which runs first and whose error it swallows."""
    return GOOD.replace("p.parse_args()", f"try:\n    {line}\nexcept OSError:\n    pass\np.parse_args()")


def tried(source, more=()):
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in {"tool.py": source, "_shared/helper.py": "", **dict(more)}.items():
            path = Path(tmp) / "toy/scripts" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        kind, problems = contract_problems(Path(tmp) / "toy/scripts/tool.py")
        return kind, "\n".join(problems)


def test_the_run_of_a_right_script():
    for label, kind, source in [
        ("a refusal in the option's action", "one org", GOOD),
        ("the same with shortened options switched off", "one org", GOOD.replace("ArgumentParser()", "ArgumentParser(allow_abbrev=False)")),
        ("the same with another argument required", "one org", GOOD.replace(OPTION, OPTION + 'p.add_argument("file")\n')),
        ("both", "one org", GOOD.replace("ArgumentParser()", "ArgumentParser(allow_abbrev=False)")
            .replace(OPTION, OPTION + 'p.add_argument("file")\n')),
        ("a repeatable --target-org", "several orgs", GOOD.replace("action=Once", 'action="append"')),
        ("no org, and a docstring that names --target-org", "no org",
            HEAD + 'argparse.ArgumentParser(description="Unlike others, it has no --target-org.").parse_args()\n'),
        ("a helper imported without bytecode", "one org", GOOD.replace(ONCE, SHARED_PATH + QUIET + ONCE)),
    ]:
        found = tried(source)
        check(f"run, passes: {label}", found == (kind, ""), str(found))


def test_the_run_of_a_wrong_script():
    plain = GOOD.replace("action=Once", 'action="store"')
    by_hand = 'if sum(a.startswith("--target-org") for a in sys.argv) > 1:\n    p.error("--target-org twice")\n'
    file_too = plain.replace("p.parse_args()", 'p.add_argument("file")\np.parse_args()')
    for label, source, words in [
        ("the last org wins", plain, "--target-org one --target-org two: exit 0"),
        ("only shortened options are switched off", plain.replace("ArgumentParser()", "ArgumentParser(allow_abbrev=False)"),
            "--target-org=one --target-org=two: exit 0"),
        ("only the full name is counted", plain.replace("p.parse_args()\n", by_hand + "p.parse_args()\n"),
            "--target-org one --target two: exit 0"),
        ("the same with another argument required", file_too.replace("p.parse_args()\n", by_hand + "p.parse_args()\n"),
            "--target-org one --target two: exit 2"),
        ("it ends with 2 for another reason", file_too, "--target-org one --target-org two: exit 2"),
        ("the same with shortened options switched off", file_too.replace("ArgumentParser()", "ArgumentParser(allow_abbrev=False)"),
            "--target-org one --target-org two: exit 2"),
        ("it refuses with 1", GOOD.replace('parser.error("--target-org is given more than once")',
            'sys.exit("tool.py: error: --target-org twice")'), "exit 1"),
        ("it calls sf first and then refuses", GOOD.replace("p.parse_args()", 'if "--help" not in sys.argv:\n    '
            'subprocess.run(["sf", "org", "list"])\np.parse_args()'), "reached for ['sf org list']"),
        ("a helper's bytecode stays", GOOD.replace(ONCE, SHARED_PATH + "import helper\n" + ONCE), "--help left toy/scripts/_shared/__pycache__"),
        ("it writes a file where it is started", GOOD.replace("p.parse_args()", 'Path("log.txt").write_text("")\np.parse_args()'),
            "--help left empty/log.txt"),
        ("the option's name in a variable", GOOD.replace('p.add_argument("--target-org"', 'NAME = "--target-org"\np.add_argument(NAME'),
            "cannot classify"),
        ("the option in a subcommand", GOOD.replace(OPTION, "s = p.add_subparsers().add_parser('go')\ns." + OPTION[2:]), "cannot classify"),
        ("its keywords in a dictionary", GOOD.replace("action=Once", "**{}"), "cannot classify"),
        ("another action that collects", GOOD.replace("action=Once", 'action="extend", nargs="+"'), "cannot classify"),
        ("no usage", 'print("hello")\n', "cannot classify"),
        ("--help fails", "import sys\nsys.exit(2)\n", "cannot classify"),
        ("--help prints the usage and fails", GOOD.replace("p.parse_args()", "try:\n    p.parse_args()\nexcept SystemExit:\n    sys.exit(1)"),
            "cannot classify: --help ends with 1"),
    ]:
        kind, problems = tried(source)
        check(f"run, fails: {label}", words in problems, f"{kind}: {problems}")


def test_the_run_reaches_no_org():
    """The real `sf` is never started here: a stand-in outside the fake's folder leaves a file if anything starts it."""
    with tempfile.TemporaryDirectory() as tmp:
        real, mark = Path(tmp) / "sf", Path(tmp) / "started"
        real.write_text(f'#!/bin/sh\necho x > "{mark}"\n', encoding="utf-8")
        real.chmod(0o755)
        for label, line, words in [
            ("sf with no --target-org, so for the default org, gets the fake", 'subprocess.run(["sf", "org", "display"])',
                "--help reached for: sf org display"),
            ("sf by its full path", f'subprocess.run(["{real}", "org", "display"])', "subprocess.Popen"),
            ("sf from another PATH", f'subprocess.run(["sf"], env={{"PATH": "{tmp}"}})', "subprocess.Popen"),
            ("sf from a PATH that the script changed", f'os.environ["PATH"] = "{tmp}"; subprocess.run(["sf"])', "subprocess.Popen"),
            ("sf through a shell", f'subprocess.run("{real}", shell=True)', "subprocess.Popen"),
            ("sf through os.system", f'os.system("{real}")', "os.system"),
            ("sf through os.posix_spawn", f'os.posix_spawn("{real}", ["sf"], os.environ)', "os.posix_spawn"),
            ("another Python", 'subprocess.run([sys.executable, "-I", "-c", ""])', "subprocess.Popen"),
            ("a connection", 'socket.create_connection(("127.0.0.1", 9), timeout=1)', "socket.getaddrinfo"),
            ("a connection without a lookup", 'socket.socket().connect(("127.0.0.1", 9))', "socket.connect"),
        ]:
            kind, problems = tried(before_parsing(line))
            check(f"run, sealed: {label}", words in problems and not mark.exists(), f"{kind}: {problems}; started: {mark.exists()}")
        subprocess.run([str(real)], check=True)
        check("run, sealed: the stand-in leaves its file when it is started", mark.exists())


def every_script(root):
    """{path: (kind, problems)} of each script in the skills of `root`."""
    kinds = {}
    for scripts in lint.script_folders(root):
        for path in lint.files_in(scripts):
            inside = path.relative_to(scripts).parts
            if path.suffix != ".py" or inside[0] == lint.SHARED:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            name = path.relative_to(root).as_posix()
            if len(inside) > 1:
                starts = is_main(tree) or path.name == "__main__.py" or any(
                    lint.called(n).endswith("ArgumentParser") for n in ast.walk(tree) if isinstance(n, ast.Call))
                if starts:
                    kinds[name] = ("?", ["cannot classify: a tool in a package; teach this test to start it with python3 -B -m"])
            elif is_main(tree):
                kinds[name] = contract_problems(path)
    return kinds


def test_a_tool_in_a_package():
    for name, source, count in [("cli.py", SCRIPT, 1), ("__main__.py", "", 1), ("own.py", "p = MyArgumentParser()\n", 1),
                                ("go.py", 'if __name__ == "__main__":\n    pass\n', 1), ("core.py", "", 0)]:
        with toy({TOOL: None, KIT: None, f"skills/toy/scripts/kit/{name}": source}) as root:
            kinds = every_script(root)
            check(f"run: {name} in a package folder {'cannot be classified' if count else 'is a module'}",
                  len(kinds) == count and all("cannot classify" in problems[0] for _, problems in kinds.values()), str(kinds))


def test_every_script_in_skills_is_run():
    kinds = every_script(REPO)
    wrong = [f"{name}: {problem}" for name, (_, problems) in kinds.items() for problem in problems]
    check("a run leaves no file in a skill, and a script for one org refuses a second", not wrong, "\n".join(wrong))
    check("scripts for one org were among them", "one org" in {kind for kind, _ in kinds.values()}, str(kinds))


if __name__ == "__main__":
    harness = Harness("script contract", expected=180)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
