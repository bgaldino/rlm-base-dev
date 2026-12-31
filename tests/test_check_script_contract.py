"""Offline checks for scripts/ai/check_script_contract.py, the lint of the scripts inside skill folders.

Each case builds a small repository with one skill in a temporary folder, changes one thing and runs the lint.

The last part checks two rows of the contract that the lint leaves to it: a run leaves the skill's folder as
it was, and a script for one org refuses a second one. It RUNS every script directly in a skill's scripts/, and each listed tool in _shared/, with `--help`, and
those for one org also with one org and with the org given twice, in a copy of the skill and with nothing to reach an
org with (`trial()`). A script without the option has to refuse it. Any other script fails, because this test cannot
classify it. The contract's own code block is run too, in each place that the contract allows, also with a blank org.

It proves what these starts leave behind. It does not see code that these starts do not reach, such as an import inside
a function. The test tries the org twice in the usual spellings, in each place where argparse takes it. A script that
handles its arguments in its own way is for the reviewer. Some parts of `trial()` have no check of their own, among them
the blocks on fork and on most name lookups, the closed stdin, and that the copy leaves `__pycache__` out.

Run: python tests/test_check_script_contract.py   (stdlib only; no org, no network)
"""
import argparse
import ast
import contextlib
import inspect
import io
import itertools
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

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
    return code, {tuple(l.split(": ")[:2]) for l in out.getvalue().splitlines() if l.startswith(("skills/", "scripts/"))}, out.getvalue()


def changed(old, new, text=SCRIPT):
    assert text.count(old) == 1, (text.count(old), old)
    return text.replace(old, new)


def test_this_repository():
    done = subprocess.run([sys.executable, str(REPO / "scripts/ai/check_script_contract.py")], capture_output=True, text=True)
    check("this repository's skill scripts keep the contract, and some are read", done.returncode == 0
          and re.search(r"[1-9]\d* file\(s\), 0 finding", done.stdout), done.stdout + done.stderr)


BROWSER = """

def browser():
    from selenium import webdriver
    options = webdriver.ChromeOptions()
    options.add_argument("--org")
    for switch in ("--headless=new", "--no-sandbox"):
        options.add_argument(switch)
"""
# A browser's options, made by a class with the name `Options`; {} takes what else in the file binds that name.
CHROME_CLASS = """
def browser():
    from selenium.webdriver.chrome.options import Options
    options = Options()
    options.add_argument("--headless=new")

{}
"""
# The same class reached through its module; {} takes the line that binds `o`.
CHROME_MODULE = """
def browser():
    {}
    options = o.Options()
    options.add_argument("--org")
"""
MORE_OPTIONS = "    options = Options()\n    options.add_argument('--org')\n"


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
        ("the switches of a Selenium browser", {TOOL: SCRIPT + BROWSER}),
        ("the same with the options class imported by its name", {TOOL: SCRIPT + BROWSER.replace(
            "from selenium import webdriver", "from selenium.webdriver.chrome.options import Options as BrowserOptions").replace(
            "webdriver.ChromeOptions", "BrowserOptions")}),
        ("the same class imported from Selenium in two functions", {TOOL: SCRIPT + CHROME_CLASS.format(
            "def second():\n    from selenium.webdriver.edge.options import Options\n" + MORE_OPTIONS)}),
        ("the module of that class imported under a name", {TOOL: SCRIPT + CHROME_MODULE.format("import selenium.webdriver.chrome.options as o")}),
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
        ("the dest source_org", {TOOL: changed('"toy"', '"--toy", dest="source_org"')}),
        ("a positional target-org, which argparse keeps with its dash", {TOOL: changed('"toy"', '"target-org"')}),
        ("two arguments named --target-org, as two subcommands have", {TOOL: changed('"toy"', '"--target-org"')}),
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
        *((f"a second option for the org: {names}", "org-option", {TOOL: changed('"toy"', names)}) for names in (
            '"-u", "--username", dest="target_org"', '"target_org"', '"--toy", dest="target_org"')),
        ("a second option for the org's own dest", "org-option", {
            TOOL: changed('"-t", "--target-org"', '"-t", "--target-org", dest="alias"').replace('"toy"', '"--alias"')}),
        ("a dest in capital letters", "org-option", {TOOL: changed('"toy"', '"-o", dest="ORG"')}),
        ("-o with the dest org", "org-option", {TOOL: changed('"toy"', '"-o", dest="org"')}),
        ("a dest that begins with org", "org-option", {TOOL: changed('"toy"', '"-o", dest="org_alias"')}),
        ("a dest that names a token", "token-option", {TOOL: changed('"toy"', '"--key", dest="access_token"')}),
        ("a dest in a variable", "option-names", {TOOL: changed('"toy"', '"--toy", dest=NAME')}),
        ("two of them, one for the org", "option-names", {
            TOOL: changed('"-t", "--target-org"', '"-t", "--target-org", dest=NAME').replace('"toy"', '"--toy", dest=OTHER')}),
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
        *((f"{label}, beside a Selenium browser", rule, {TOOL: changed('"toy"', name) + BROWSER}) for label, rule, name in (
            ("a parser's option name in a variable", "option-names", "NAME"), ("a parser's --org", "org-option", '"--org"'))),
        # The class that makes the options is called by a name that something else in the file binds too.
        *((f"`Options` is Selenium's and also {label}", "org-option", {TOOL: SCRIPT + CHROME_CLASS.format(other)}) for label, other in (
            ("a parser, imported in another function", "def second():\n    from argparse import ArgumentParser as Options\n" + MORE_OPTIONS),
            ("a parameter that defaults to a parser", "def second(Options=argparse.ArgumentParser):\n" + MORE_OPTIONS),
            ("an assigned name", "def second():\n    Options = argparse.ArgumentParser\n" + MORE_OPTIONS),
            ("a function", "def second():\n    def Options():\n        return argparse.ArgumentParser()\n" + MORE_OPTIONS),
            ("a class", "def second():\n    class Options(argparse.ArgumentParser):\n        pass\n" + MORE_OPTIONS),
            ("a module", "def second():\n    import Options\n" + MORE_OPTIONS),
            ("the first part of a module's name", "def second():\n    import Options.toy\n" + MORE_OPTIONS),
            ("the rest of a pattern", "def second(x):\n    match x:\n        case {**Options}:\n            pass\n" + MORE_OPTIONS),
            ("maybe in a star import", "from toy import *\n\n\ndef second():\n" + MORE_OPTIONS))),
        ("another module imported under that name", "org-option", {TOOL: SCRIPT + CHROME_MODULE.format("import argparse as o")}),
        ("that name bound by Selenium's module and by another", "org-option", {TOOL: SCRIPT + CHROME_MODULE.format(
            "import selenium.webdriver.chrome.options as o") + "\n\ndef second():\n    import argparse as o\n"}),
        # Each of these may hold a parser, so its options are read as a parser's are: --org, and a name in a variable.
        *((label, "option-names", {TOOL: SCRIPT + BROWSER.replace('"--org"', '"--toy"').replace(old, new)}) for label, old, new in (
            ("a parser with the name `options`", "webdriver.ChromeOptions()", "argparse.ArgumentParser(description=__doc__)"),
            ("options of another module", "from selenium import webdriver", "import webdriver"),
            ("another object of Selenium", "ChromeOptions", "Chrome"),
            ("browser options in one function and an argument of that name in another", "def browser():", "def other(options):\n    pass\n\n\ndef browser():"),
            ("browser options or a parser", "    for switch", "    options = options or argparse.ArgumentParser(description=__doc__)\n    for switch"))),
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


OPTION = 'import argparse, os\np = argparse.ArgumentParser()\np.add_argument("--target-org"{})\n'
UNNAMED = {
    "a fixed alias as the default": OPTION.format(', default="my-org"'),
    "a fixed alias as the default of another org option": 'p.add_argument("--source-org", default="x")\n',
    "a default from the environment": OPTION.format(', default=os.environ.get("MY_ALIAS")'),
    "a default from the environment, behind a fixed one": OPTION.format(', default=os.getenv("MY_ALIAS", "my-org")'),
    "a default from a constant": 'ORG = "my-org"\n' + OPTION.format(", default=ORG"),
    "a const": OPTION.format(', const="my-org"'),
    "an option that may stand without a value": OPTION.format(', nargs="?"'),
    "an argument that may be left out": OPTION.format(', nargs="?"').replace("--target-org", "org"),
    "set_defaults": OPTION.format("") + 'p.set_defaults(target_org="my-org")\n',
    "a default under another dest": 'p.add_argument("--target", dest="target_org", default="my-org")\n',
    "an argument that has only a dest": 'p.add_argument(dest="org", nargs="?")\n',
    "a const behind a default of None": OPTION.format(', nargs="?", default=None, const="my-org"'),
    "a fixed alias of an org-alias option": 'p.add_argument("--source-org-alias", default="x")\n',
    "an org that may be several or none": 'p.add_argument("orgs", nargs="*")\n',
    "a constant behind an or": 'ORG = "my-org"\norg = args.org or ORG\n',
    "a fixed alias behind an or": OPTION.format("") + 'org = p.parse_args().target_org or "my-org"\n',
    "a variable of the environment, through a constant": 'import os\nNAME = "TOY_ORG"\norg = None or os.environ.get(NAME)\n',
    "a variable of the environment, by index": 'import os\norg = os.environ["SF_TARGET_ORG"]\n',
    "a variable of the environment, by getenv": 'import os\norg = os.getenv("TOY_ORG_ALIAS")\n',
    "the sf CLI's own variable": 'import os\norg = os.environ["SFDX_DEFAULTUSERNAME"]\n',
    "the variables of the sf CLI's dev hub": 'import os\nhub = os.environ["SF_TARGET_DEV_HUB"]\n',
    "its older name": 'import os\nhub = os.environ["SFDX_DEFAULTDEVHUBUSERNAME"]\n',
    "a variable of the environment, through an annotated constant": 'import os\nNAME: str = "TOY_ORG"\norg = os.environ[NAME]\n',
    "a variable of the environment, by pop": 'import os\norg = os.environ.pop("TOY_ORG", None)\n',
    "sf without an org": 'import subprocess\nsubprocess.run(["sf", "data", "query", "--query", "SELECT Id FROM User", "--json"])\n',
    "sf org list metadata without an org": 'cmd = ["sf", "org", "list", "metadata", "-m", "Flow"]\n',
    "sf without an org in an attribute, next to a list that grows": 'self.cmd = ["sf", "data", "query"]\nself.rows.append(1)\n',
    "values are no org": 'cmd = ["sf", "data", "update", "record", "-s", "Account", "-i", i, "-v", "Name=x"]\n',
    **{f"sf {topic} without an org": f'cmd = ["sf", "{topic}", "run"]\n'
       for topic in ("agent", "api", "apex", "package", "project", "sfdmu", "sobject")},
    "sf org display without an org": 'cmd = ("sf", "org", "display", "--json")\n',
    "sf without an org, next to a function whose list of that name grows":
        'def a():\n    cmd = ["sf", "data", "query"]\n    go(cmd)\n\n\ndef b():\n    cmd = ["ls"]\n    cmd.append("x")\n',
    "sf org logout without an org": 'cmd = ["sf", "org", "logout", "--no-prompt"]\n',
    "sf with a fixed alias": 'cmd = ["sf", "data", "query", "--target-org", "my-org"]\n',
    "sf with a constant for the org": 'ORG = "my-org"\ncmd = ["sf", "org", "display", "-o", ORG]\n',
    "sf flow without an org, in an annotated list": 'cmd: list = ["sf", "flow", "run", "test"]\n',
    "sf logic without an org": 'cmd = ["sf", "logic", "run", "test"]\n',
    "a fixed alias behind an or, by index": 'org = args["org"] or "my-org"\n',
    "a fixed alias behind an or, by get": 'org = config.get("org") or "my-org"\n',
    "a fixed alias behind an or, by getattr": 'org = getattr(args, "target_org") or "my-org"\n',
    "an annotated constant behind an or": 'ORG: str = "my-org"\norg = args.org or ORG\n',
}
NAMED = {
    "a required option": OPTION.format(", required=True"),
    "an option without a default, None and SUPPRESS": OPTION.format("") + 'p.add_argument("--source-org", default=None)\np.add_argument("--my-org", default=argparse.SUPPRESS)\n',
    "several orgs": OPTION.format(', action="append", default=[]'),
    "a default of an option that is no org": 'p.add_argument("--output", default="org.json")\n',
    "sf with the org": 'cmd = ["sf", "data", "query", "--target-org", org]\nother = ["sf", "org", "display", "-o", org]\n',
    "sf with the org in one word": 'cmd = ["sf", "data", "query", f"--target-org={org}"]\n',
    "set_defaults without an org": OPTION.format("") + 'p.set_defaults(target_org=None)\n',
    "a switch about an org": 'p.add_argument("--keep-org", action="store_true", default=False)\np.add_argument("--no-org", action="store_false", default=True)\n'
                             'p.add_argument("--use-org", action=argparse.BooleanOptionalAction, default=False)\n',
    "a number of orgs": 'p.add_argument("--max-orgs", type=int, default=5)\n',
    "a number of orgs of another type": 'p.add_argument("--max-orgs", type=positive, default=5)\n',
    "words for a person behind an or": 'print(org or "(all orgs)", org or "none", org or "unknown", org or "-")\n',
    "an sf command that is only compared": 'same = cmd[:3] == ["sf", "org", "display"]\n',
    "the help of an sf command": 'cmd = ["sf", "data", "query", "--help"]\n',
    "a list outside every function that one of them adds to": 'cmd = ["sf", "org", "display"]\n\n\ndef a():\n    cmd.append(org)\n',
    "a list that a function in a function adds to": 'def a():\n    cmd = ["sf", "org", "display"]\n\n    def b():\n        cmd.append(org)\n    b()\n',
    **{f"sf {' '.join(words)} acts on no org": f"cmd = {['sf', *words, '--json']}\n" for words in (
        ("apex", "generate"), ("org", "login"), ("project", "generate"), ("project", "list", "ignored"))},
    "a list that grows in other ways": 'a = ["sf", "org", "display"]\na.append(org)\nb = ["sf", "org", "display"]\nb.insert(3, org)\nc = env + ["sf", "org", "display"]\n',
    "a package command with a dev hub": 'cmd = ["sf", "package", "list", "-v", hub]\n',
    "sf with the org in another list": 'cmd = ["sf", "data", "query"]\ncmd += ["--target-org", org]\nother = ["sf", "org", "display"] + more\nlast = ["sf", "org", "display"]\nlast.extend(more)\n',
    "sf with the org under its other names": 'a = ["sf", "sfdmu", "run", "--sourceusername", org]\nb = ["sf", "sfdmu", "run", "-u", org]\nc = ["sf", "org", "create", "scratch", "-v", hub]\n',
    "sf with a dev hub": 'cmd = ["sf", "org", "create", "scratch", "--target-dev-hub", hub]\n',
    "sf commands that act on no org": 'a = ["sf", "--version"]\nb = ["sf", "org", "list", "--json"]\nd = ["sf", "org", "list"]\ne = ["sf", "org", "list", "auth"]\nc = ["sf", "project", "convert", "source"]\n',
    "sf with words that the lint cannot see": 'cmd = ["sf", "data", "query", *more]\n',
    "another variable of the environment": 'import os\nx = os.environ.get("TOY_MODE")\nos.environ["TOY_ORG"] = "x"\n',
}


def test_the_person_names_the_org():
    for place in ("scripts/toy_tool.py", "scripts/kit/toy_tool.py", KIT):
        for label, text in UNNAMED.items():
            text = text + ("\n\ndef run():\n    pass\n" if place == KIT else "")
            # In a skill, a module with a parser also has to meet the rules for a script.
            with toy({place: text}) as root:
                code, found, out = run(root)
                check(f"org-named, found in {place}: {label}", code == 1 and (place, "org-named") in found
                      and out.count(": org-named: ") == 1, out)
        for label, text in NAMED.items():
            with toy({place: text}) as root:
                check(f"org-named, passes in {place}: {label}", (place, "org-named") not in run(root)[1], run(root)[2])
    with toy({"scripts/toy_tool.py": 'p.add_argument("--org")\n'}) as root:
        check("the other rules are not for the top-level scripts/", run(root)[0] == 0, run(root)[2])


@contextlib.contextmanager
def stand_in(answer):
    """(folder, start, calls) with an `sf` that notes its arguments and runs the shell line `answer`. Nothing else is on the PATH."""
    with tempfile.TemporaryDirectory() as tmp:
        noted, fake = Path(tmp) / "calls", Path(tmp) / "bin" / "sf"
        fake.parent.mkdir()
        fake.write_text(f"#!/bin/sh\necho \"$@\" >> '{noted}'\n{answer}\n", encoding="utf-8")
        fake.chmod(0o755)
        env = {"PATH": str(fake.parent), "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1", "SF_TARGET_ORG": "stale",
               "RLM_MCP_ORG": "stale", "RLM_MCP_PROFILES": f"{tmp}/profiles.json"}

        def start(script, *args, shell=sys.executable, stdin="", **more):
            noted.unlink(missing_ok=True)
            return subprocess.run([shell, str(REPO / "scripts" / script), *args], input=stdin, capture_output=True, text=True, env={**env, **more}, cwd=tmp)
        yield Path(tmp), start, lambda: noted.read_text(encoding="utf-8").splitlines() if noted.exists() else []


def org_is_named(script, option, says, before=()):
    """Without an org the script stops before any call; with one it says so and calls `sf` with it. The stand-in
    fails, so the script ends at its first call, and what it printed came before that."""
    with stand_in("exit 1") as (_, start, calls):
        name = " ".join([script, *before])
        for what, args in (("no org", []), ("a blank org", [option, " "] if option else [" "])):
            done = start(script, *before, *args)
            check(f"{name} with {what}: exit 2, a line that names it, no call to sf", done.returncode == 2
                  and (option or "<sf-alias>") in done.stderr.splitlines()[-1] and not calls(), f"{done.returncode} {done.stderr} {calls()}")
        done = start(script, *before, *([option] if option else []), "named")
        check(f"{name} with an org: prints it before the first call, which names it", says in (done.stdout + done.stderr).splitlines()
              and len(calls()) == 1 and "--target-org named" in calls()[0], f"{done.stdout} {done.stderr} {calls()}")


def test_the_fixed_scripts_name_their_org():
    org_is_named("sync_appmenu_from_user.py", "--target-org", "Resolving the running user Id of named...")
    org_is_named("df_workshop/extract_workshop_quotes.py", "--org", "Extracting 3 quote(s) from org 'named'")
    with stand_in("exit 1") as (_, start, calls):  # a shell wrapper, which the lint does not read
        env = {"RLM_REPO": str(REPO)}
        for what, args in (("no org", []), ("a blank org", [" "])):
            done = start("../docker/rlm-cli", "open", *args, shell="/bin/bash", **env)
            check(f"rlm open with {what}: exit 2, a line that asks for it, no call to sf",
                  done.returncode == 2 and "open ALIAS" in done.stderr and not calls(), f"{done.returncode} {done.stderr} {calls()}")
        done = start("../docker/rlm-cli", "open", "named", shell="/bin/bash", **env)
        check("rlm open with an org: prints it, and opens that one", "Login URL for named" in done.stdout
              and any("org open --target-org named" in c for c in calls()), f"{done.stdout} {done.stderr} {calls()}")
    listed = {"result": {"scratchOrgs": [{"alias": "toy__named", "username": "scratch@toy.test"}],
                         "nonScratchOrgs": [{"alias": "named", "username": "named@toy.test"}]}}
    with stand_in(f"""case "$2" in list) echo '{json.dumps(listed)}';; *) echo URL;; esac""") as (tmp, start, calls):
        (tmp / "bin" / "jq").symlink_to(shutil.which("jq") or "jq-is-not-installed")  # the checks below then fail
        for given, user in (("named", "named@toy.test"), ("toy__named", "scratch@toy.test")):
            start("../docker/rlm-cli", "open", given, shell="/bin/bash", RLM_REPO=str(REPO))
            check(f"rlm open {given}: opens the org of that name, not one whose alias only ends in it",
                  calls()[-1] == f"org open --target-org {user} --url-only", str(calls()))
        listed["result"]["nonScratchOrgs"] = []
        (tmp / "bin" / "sf").write_text(f"""#!/bin/sh
echo "$@" >> '{tmp}/calls'
case "$2" in list) echo '{json.dumps(listed)}';; esac
""")
        start("../docker/rlm-cli", "open", "named", shell="/bin/bash", RLM_REPO=str(REPO))
        check("rlm open: the name CumulusCI uses still finds its org", "--target-org scratch@toy.test" in calls()[-1], str(calls()))
    with stand_in("""case "$1" in org) echo '{"result": {"username": "u@toy.test"}}';; *) echo Id; echo 0051;; esac""") as (_, start, calls):
        start("sync_appmenu_from_user.py", "--target-org", "named")
        check("sync_appmenu_from_user.py names the org in every call", len(calls()) > 2 and all("--target-org named" in c for c in calls()), str(calls()))


PROXY = "skills/mcp-integration/scripts/mcp_multiplex_proxy.py"
SIGN_IN = "skills/mcp-integration/scripts/mcp_auth.py"
MCP = "../skills/mcp-integration/scripts"  # from the top-level scripts/, where the starts above count from


def test_the_mcp_org_is_an_argument():
    for command in ("show", "env", "json", "refresh"):
        org_is_named(f"{MCP}/mcp_org.py", "--target-org", "org: named", [command])
    org_is_named(f"{MCP}/write_connector_config.py", "--target-org", "org: named")
    # The variables that say which org a shell's settings are for never pick the org.
    with stand_in("exit 1") as (_, start, calls):
        for script, args in (("mcp_org.py", ["env"]), ("mcp_org.py", ["show"]), ("write_connector_config.py", []),
                             ("mcp_auth.py", ["status"]), ("mcp_multiplex_proxy.py", []), ("mcp_multiplex_proxy.py", ["--prime"])):
            address = "https://marked.my.salesforce.com"
            done = start(f"{MCP}/{script}", *args, RLM_MCP_SETTINGS_FOR=address, SF_INSTANCE=address, SF_CID="toykey", SF_USER_ID="0051")
            check(f"{script} {args} with only a marked shell to go by: exit 2, asks for the org, no call to sf",
                  done.returncode == 2 and re.search("--target-org|--instance", done.stderr.splitlines()[-1]) and address not in done.stderr
                  and not done.stdout and not calls(), f"{done.returncode} {done.stdout} {done.stderr} {calls()}")
    with stand_in("exit 1") as (_, start, calls):
        for script, *args in (("mcp_org.py", "env", "named"), ("mcp_org.py", "show", "named"), ("write_connector_config.py", "named")):
            done = start(f"{MCP}/{script}", *args)
            check(f"{script} {args}, the alias without its option: exit 2, one line that names --target-org, no call to sf", done.returncode == 2
                  and "--target-org" in done.stderr.splitlines()[-1] and ": error: " in done.stderr.splitlines()[-1] and not calls(), done.stderr)
    with stand_in("echo '{\"status\": 1}'") as (tmp, start, _):
        for script, *args in (("mcp_org.py", "show"), ("write_connector_config.py",)):
            done = start(f"{MCP}/{script}", *args, "--target-org", "named")
            check(f"{script} with an org that nobody is signed in to: exit 2, a line, no traceback", done.returncode == 2
                  and done.stderr.splitlines()[-1] == "FATAL: 'named' is not an authenticated sf alias", done.stderr)
            done = start(f"{MCP}/{script}", *args, "--target-org", "named", PATH=str(tmp))
            check(f"{script} without the sf CLI: exit 2, a line, no traceback", done.returncode == 2
                  and done.stderr.splitlines()[-1].startswith("FATAL: the sf CLI is not installed"), done.stderr)
    org = {"instanceUrl": "https://toy.my.salesforce.com", "id": "00D1", "username": "u@toy.test", "apiVersion": "68.0"}
    answer = f"""case "$*" in *"--target-org named"*) echo '{json.dumps({"status": 0, "result": org})}';; *) exit 1;; esac"""
    with stand_in(answer) as (tmp, start, calls):
        (tmp / "profiles.json").write_text(json.dumps({"named": {
            "instance": org["instanceUrl"], "org_id": org["id"], "username": org["username"], "user_id": "0051",
            "consumer_key": "toykey", "eca": "RLM_McpClient"}}), encoding="utf-8")
        done = start(f"{MCP}/mcp_org.py", "env", "--target-org", "named")
        lines = done.stdout.splitlines()
        check("mcp_org.py env: standard output holds only lines for the shell, and they are for the named org",
              f"export RLM_MCP_SETTINGS_FOR='{org['instanceUrl']}'" in lines and all(l.split()[0] in ("export", "unset") for l in lines),
              done.stdout + done.stderr)
        check("mcp_org.py json: standard output is JSON", json.loads(start(f"{MCP}/mcp_org.py", "json", "--target-org", "named").stdout)["alias"] == "named")
        # What `env` of an earlier version left in the shell, for another org.
        older = {"SF_INSTANCE": "https://other.my.salesforce.com", "SF_CID": "key-of-other", "SF_MCP_BASES": "https://gateway.toy.test/d/other",
                 "SF_MCP_BASE": "https://gateway.toy.test/d/other", "SF_CSEC": "SECRET-OF-OTHER", "SF_AUTH_MODE": "client_credentials"}
        done = start(f"{MCP}/mcp_org.py", "env", "--target-org", "named", **older)
        check("mcp_org.py env in a shell set up for another org by an earlier version: drops that org's gateway address",
              "unset SF_MCP_BASE" in done.stdout and "gateway.toy.test" not in done.stdout and not done.returncode, done.stdout + done.stderr)
        start(f"{MCP}/write_connector_config.py", "--target-org", "named", str(tmp), **older)
        kept = (tmp / ".mcp.json").read_text(encoding="utf-8") + (tmp / "profiles.json").read_text(encoding="utf-8")
        check("write_connector_config.py in such a shell: neither that org's gateway nor its secret is written",
              org["instanceUrl"] in kept and "gateway.toy.test" not in kept and "SECRET-OF-OTHER" not in kept, kept)
        done = start(f"{MCP}/write_connector_config.py", "--target-org", "named", str(tmp))
        entry = json.loads((tmp / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["revenue-cloud"]
        check("write_connector_config.py: the org given as an argument reaches sf and the client's configuration",
              calls() and all("--target-org named" in call for call in calls()) and entry["env"]["RLM_MCP_SETTINGS_FOR"] == org["instanceUrl"]
              and entry["args"][0].endswith("mcp_multiplex_proxy.py") and entry["args"][1:] == ["--instance", org["instanceUrl"]],
              done.stdout + done.stderr)
        # The client starts the entry as written. `initialize` is answered without a call to the gateway. The shell
        # that starts the client has another org's address in SF_INSTANCE, which must stand in for nothing.
        hello = '{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}\n'

        def client(args, **more):
            return start(f"{MCP}/mcp_multiplex_proxy.py", *args, stdin=hello, **{**entry["env"], "SF_INSTANCE": "https://stale.my.salesforce.com", **more})
        done = client(entry["args"][1:])
        check("the proxy, started as the written entry says: prints the org, serves", done.returncode == 0
              and done.stderr.startswith(f"org: {org['instanceUrl']}\n"), f"{done.returncode} {done.stdout} {done.stderr}")
        for mode, more in (([], {}), (["--prime"], {}), ([], {"SF_AUTH_MODE": "client_credentials", "SF_CSEC": "toysecret"})):
            done = client(mode, **more)
            check(f"the proxy without the argument, as an entry without it starts it {mode} {list(more)}: exit 2, a line with the command to run",
                  done.returncode == 2 and not done.stdout and "write_connector_config.py --target-org <sf-alias> <folder>" in done.stderr.splitlines()[-1]
                  and "--instance <address>" in done.stderr.splitlines()[-1], f"{done.returncode} {done.stderr}")
        for mode in ([], ["--prime"]):
            done = client([*mode, *entry["args"][1:]], RLM_MCP_SETTINGS_FOR="https://other.my.salesforce.com")
            check(f"the proxy with another org's settings {mode}: exit 2, names both", done.returncode == 2 and not done.stdout
                  and all(a in done.stderr for a in ("https://other.my.salesforce.com", org["instanceUrl"])), done.stderr)
        check("the proxy's offline self-test needs no org", "SELFTEST" in client(["--selftest"]).stdout)


class Noted(dict):
    """An environment that notes every name asked for."""

    def __init__(self, *args):
        super().__init__(*args)
        self.asked = set()

    def get(self, key, default=None):
        self.asked.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.asked.add(key)
        return super().__getitem__(key)

    def __contains__(self, key):
        self.asked.add(key)
        return super().__contains__(key)


def test_the_proxy_never_reads_the_address_from_the_environment():
    """Run in this process, so that every read is seen. Nothing here opens a connection or starts a program."""
    address, stale = "https://toy.my.salesforce.com", "https://stale.my.salesforce.com"
    folder = (REPO / "scripts" / MCP).resolve()

    def refuse(*args, **kwargs):
        raise AssertionError("a connection or a program")

    def begin(name, args, tmp):
        env = Noted({"SF_INSTANCE": stale, "SF_CID": "toykey", "SF_USER_ID": "0051", "SF_AUTH_MODE": "client_credentials",
                     "SF_CSEC": "toysecret", "SF_MCP_SERVERS": "toy/one", "RLM_MCP_AUTH_DIR": tmp, "HOME": tmp})
        out, err, code, left = io.StringIO(), io.StringIO(), 0, {}
        for module in ("mcp_auth", "mcp_org"):
            sys.modules.pop(module, None)
        with mock.patch.object(os, "environ", env), mock.patch.object(sys, "argv", [name, *args]), \
                mock.patch.object(sys, "stdin", io.StringIO("")), mock.patch.object(sys, "path", [str(folder), *sys.path]), \
                mock.patch("urllib.request.urlopen", refuse), mock.patch("subprocess.run", refuse), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                left = runpy.run_path(str(folder / name), run_name="__main__")
            except SystemExit as stop:
                code = stop.code
            except AssertionError as tried:
                code = str(tried)
        for module in ("mcp_auth", "mcp_org"):
            sys.modules.pop(module, None)
        return env.asked, code, left, out.getvalue(), err.getvalue()

    with tempfile.TemporaryDirectory() as tmp:
        for name, args, code in (("mcp_multiplex_proxy.py", ["--instance", address], 0), ("mcp_multiplex_proxy.py", [], 2),
                                 ("mcp_multiplex_proxy.py", ["--prime", "--instance", address], "a connection or a program"),
                                 ("mcp_auth.py", ["status", "--instance", address], "a connection or a program"),
                                 ("mcp_auth.py", ["login", "--instance", address], 0), ("mcp_auth.py", ["token"], 2)):
            asked, got, left, _, err = begin(name, args, tmp)
            check(f"{name} {args}: ends as expected and never asks the environment for SF_INSTANCE",
                  got == code and "SF_CID" in asked | ({"SF_CID"} if code == 2 or args[0] == "login" else set())
                  and "SF_INSTANCE" not in asked, f"{got} {sorted(asked)} {err}")
            check(f"{name} {args}: says which org it uses, and never the stale one",
                  err.startswith(f"org: {address}\n") == (code != 2) and stale not in err, err)
            if left.get("_BASES"):
                check("the proxy's gateway address is the named org's", "/d/toy" in left["_BASES"][0], str(left["_BASES"]))


def test_no_rule_can_be_switched_off():
    """Looks for a parameter, a list and a rule that passes over a real script. A switch of another kind, such as
    an environment variable, a comment in the script or a file beside it, is for the review to find."""
    check("the lint takes the arguments and the folder, and nothing else",
          [list(inspect.signature(f).parameters) for f in (lint.main, lint.findings)] == [["argv", "root"], ["root"]])
    check("its only list of exceptions holds exactly two scripts, each with a reason", [n for n in vars(lint) if "except" in n.lower()] == ["EXCEPTIONS"]
          and {name: access for name, (access, why) in lint.EXCEPTIONS.items() if len(why) > 40} == {PROXY: "writes", SIGN_IN: "signs in"}
          and len(lint.EXCEPTIONS) == 2, str(lint.EXCEPTIONS))
    contract = (REPO / "skills/skill-authoring/references/structure.md").read_text(encoding="utf-8")
    check("the contract page names the two scripts and that they are the only ones", f"**Two scripts are excepted: `{PROXY}` and `mcp_auth.py` beside it.**" in contract)
    wrong = []
    for path in sorted(REPO.glob("skills/*/scripts/*.py")):
        rel = path.relative_to(REPO).as_posix()
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        rest = text.splitlines(keepends=True)[tree.body[0].end_lineno if ast.get_docstring(tree) else 0:]
        text = '"""Nothing."""\nimport toy_errors\n' + "".join(rest).replace("__doc__", "None") + (
            '\nArgumentParser().add_argument("--target-org")\nparser.add_argument("--org", dest="token", default="x")\nparser.add_argument(NAME)\n')
        for name in lint.PREVIEW:
            text = text.replace(name, "--now")
        skill = f"skills/{rel.split('/')[1]}/SKILL.md"
        with toy({rel: text.replace("__main__", "main"), skill: "---\nname: broken\n---\n"}) as root:
            _, found, out = run(root)
            if not {(rel, rule) for rule in (
                    "org-option", "token-option", "option-names", "path-lines", "main", "help", "org-access", "exit-codes",
                    "preview", "destructive", "org-named")} <= found:
                wrong.append(out)
    check("broken on purpose, each script in skills/ has a finding for each of the eleven rules", not wrong, "\n".join(wrong))


def test_the_exception():
    """The proxy needs neither --target-org nor a preview option, and the sign-in no --target-org. Everything else still holds
    for them, and all of it for every other script."""
    server = SCRIPT.replace("access: deletes", "access: writes").replace('    parser.add_argument("--execute", action="store_true")\n', "").replace(
        '"-t", "--target-org", required=True', '"--instance", required=True')
    skill = SKILL.replace('  destructive: "true"\n', "")
    beside = PROXY.replace("mcp_multiplex_proxy", "other")
    for label, path, source, rules in [
        ("as it is", PROXY, server, set()),
        ("another script of that skill", beside, server, {"org-access", "preview"}),
        ("a script of that name in another skill", PROXY.replace("mcp-integration", "toy"), server, {"org-access", "preview"}),
        ("the proxy says none", PROXY, server.replace("access: writes", "access: none"), {"org-access"}),
        ("the proxy says reads", PROXY, server.replace("access: writes", "access: reads"), {"org-access"}),
        ("the proxy says deletes", PROXY, server.replace("access: writes", "access: deletes"), {"org-access", "preview", "destructive"}),
        ("the proxy says nothing", PROXY, server.replace("Org access: writes.", ""), {"org-access"}),
        ("the proxy with an org of its own", PROXY, server.replace('"--instance", required=True', '"--org", default="mine"'), {"org-named", "org-option"}),
        ("the sign-in as it is", SIGN_IN, server.replace("access: writes", "access: signs in"), set()),
        ("the sign-in with --target-org beside it", SIGN_IN, server.replace("access: writes", "access: signs in").replace(
            '"--instance", required=True)', '"--instance", required=True); p.add_argument("--target-org", required=True)'), {"org-access"}),
        ("the sign-in says none", SIGN_IN, server.replace("access: writes", "access: none"), {"org-access"}),
        ("the sign-in says reads", SIGN_IN, server.replace("access: writes", "access: reads"), {"org-access"}),
        ("the proxy says signs in", PROXY, server.replace("access: writes", "access: signs in"), {"org-access"}),
        ("another script says signs in", beside, server.replace("access: writes", "access: signs in"), {"org-access"}),
        ("another script says signs in, and takes --target-org", beside, server.replace("access: writes", "access: signs in").replace(
            '"--instance"', '"--target-org"'), {"org-access"}),
        ("the sign-in says writes", SIGN_IN, server, {"org-access", "preview"}),
        ("another script of that skill that only reads", beside, server.replace("access: writes", "access: reads"), {"org-access"}),
        ("the proxy without exit codes", PROXY, server.replace("Exit 0", "Ends 0"), {"exit-codes"}),
    ]:
        assert source != server or label in ("as it is", "another script of that skill", "a script of that name in another skill", "the sign-in says writes"), label
        module = {str(Path(path).parent / "kit/__init__.py"): "", str(Path(path).parent / "kit/work.py"): "def run(args):\n    pass\n"}
        with toy({TOOL: None, KIT: None, "skills/toy/SKILL.md": skill, str(Path(path).parents[1] / "SKILL.md"): skill, path: source, **module}) as root:
            _, found, out = run(root)
            check(f"the exception: {label}", found == {(path, rule) for rule in rules}, out)


def test_where_findings_go():
    with toy({TOOL: changed("Exit 0", "Ends 0")}) as root, contextlib.redirect_stdout(io.StringIO()) as out:
        lint.main([], root=root)
    check("findings are printed to standard output", f"{TOOL}: exit-codes" in out.getvalue(), out.getvalue())


def test_the_count():
    with toy({"skills/toy/scripts/kit/more.py": "", "skills/other/scripts/__init__.py": ""}) as root:
        check("the files of all skills are counted", "check_script_contract: 4 file(s), 0" in run(root)[2], run(root)[2])
        check("the output says how many skills were read", "the scripts/ folders of 2 skill(s)" in run(root)[2], run(root)[2])
    with toy({"skills/other/SKILL.md": "", "scripts/toy_tool.py": ORG}) as root:
        code, _, out = run(root)
        check("a skill without scripts is not counted, and a tool under the top-level scripts/ is named as not checked",
              code == 0 and "folders of 1 skill(s). Not checked: tools under the top-level scripts/" in out, out)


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


# Python reads this file before the script. It stops every program but the fake `sf`, and the network, and writes down
# each attempt, because the script may catch the error and go on.
SEAL = """
import argparse, json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "bin", "sf")
BLOCKED = {"os.system", "os.spawn", "os.fork", "os.forkpty", "pty.spawn", "ctypes.dlsym", "socket.connect", "socket.getaddrinfo",
           "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto", "socket.sendmsg"}

def note(name, text):
    with open(os.path.join(HERE, name), "a") as log:
        log.write(text + "\\n")

def guard(event, args):
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn"):
        env = args[3 if event == "subprocess.Popen" else 2]
        paths = [e.get("PATH", "") for e in (os.environ, os.environ if env is None else env)]
        if all(shutil.which(os.fsdecode(args[0]), path=path) == FAKE for path in paths):
            return note("reached", "sf " + " ".join(map(str, args[1][1:])))
    elif event not in BLOCKED:
        return
    note("reached", event + " " + repr(args[:2]))
    raise PermissionError(event + " is blocked in this test")

sys.addaudithook(guard)
note("sealed", "")
"""
# This also writes down the options that the script defines and whether argparse finished reading them. For that, every
# argument may be left out.
GUARD = SEAL + """
def places(parser, path=()):
    # Each option of a parser and of its subcommands, however it was added: the subcommand's words, its names, its action.
    for action in parser._actions + parser._mutually_exclusive_groups:
        action.required = False
    for action in parser._actions:
        yield path, action.option_strings, type(action).__name__ if type(action).__module__ == "argparse" else "its own"
        if isinstance(action, argparse._SubParsersAction):
            for word, sub in action.choices.items():
                yield from places(sub, (*path, word))

def watched(parse):
    def parse_and_note(self, *args, **settings):
        found = list(places(self))
        for each in found:
            note("options", json.dumps(each))
        ours = any("--target-org" in names for _, names, _ in found)
        if ours:
            note("began", "")
        result = parse(self, *args, **settings)
        if ours:
            note("finished", "")
        return result
    return parse_and_note
for name in ("parse_args", "parse_known_args", "parse_intermixed_args", "parse_known_intermixed_args"):
    setattr(argparse.ArgumentParser, name, watched(getattr(argparse.ArgumentParser, name)))
"""
FAKE_SF = '#!/bin/sh\necho "{}"\nexit 1\n'
LIMIT = 60  # seconds for one run
DATA = {".csv", ".json", ".md", ".toml", ".txt", ".yaml", ".yml"}
WANTED = ("wanted, with the org given twice: exit 2 while argparse reads the options, nothing called, and an error that names "
          "--target-org. Give the option the action OneOrg of the script contract, in skills/skill-authoring/references/structure.md")


@contextlib.contextmanager
def trial(script, guard=None):
    """Copy the script's skill out alone and yield a function that runs the script there, started from an empty folder.

    Two things keep a run away from every org. The only program it finds is a fake `sf`: any other one that is started in
    one of Python's usual ways is blocked, and so is the network. And the run gets an empty HOME and none of this process's
    environment, so even the real `sf` would find no org and no default org.

    The function gives back the finished process with three more things: what the script `reached` for (calls of the fake
    included), the `options` it defined, whether argparse `finished` reading them, and the paths that are new, `changed` or gone."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        source = next(folder.parent for folder in script.parents if folder.name == "scripts")
        work, logs, skill = tmp / "work", tmp / "guard", tmp / "work" / source.name
        shutil.copytree(source, skill, ignore=shutil.ignore_patterns("__pycache__"))
        for folder in (work / "empty", tmp / "home", logs / "bin"):
            folder.mkdir(parents=True)
        (logs / "sitecustomize.py").write_text(guard or GUARD, encoding="utf-8")
        (logs / "bin/sf").write_text(FAKE_SF, encoding="utf-8")
        (logs / "bin/sf").chmod(0o755)
        env = {"PATH": str(logs / "bin"), "PYTHONPATH": str(logs), "HOME": str(tmp / "home"), "PYTHONUTF8": "1"}
        if "LD_LIBRARY_PATH" in os.environ:  # some builds of Python on Linux need it to start
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]

        def files():
            """Every path with its kind, and the content of a file or the target of a link."""
            return {p.relative_to(work).as_posix(): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
                    for p in work.rglob("*")}

        def lines(name):
            log = logs / name
            found = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
            log.unlink(missing_ok=True)
            return found

        def start(*args):
            before = files().items()
            done = subprocess.run([sys.executable, *args], cwd=work / "empty", env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=LIMIT)
            done.reached, done.options = lines("reached"), [json.loads(line) for line in lines("options")]
            done.finished = 0 < len(lines("began")) == len(lines("finished"))  # all that began, and parse_args calls parse_known_args
            done.changed = sorted({name for name, _ in before ^ files().items()})
            return done

        start("-c", "")
        if not lines("sealed"):
            raise RuntimeError("the guard did not load, so no script is started")
        yield lambda *args: start(str(skill / script.relative_to(source)), *args)


def is_main(path, tree):
    return path.name == "__main__.py" or any(
        isinstance(node, ast.If) and "__main__" in ast.unparse(node.test) for node in tree.body)


def twice(names, others):
    """The ways to give an org twice, after each other, to an option with these names beside `others`."""
    full = "--target-org"
    starts = [[full, "one", full, "two"], [f"{full}=one", f"{full}=two"], [full, "one", full, "one"], [full, "", full, "two"]]
    short = [full[:n] for n in range(3, len(full)) if not any(other.startswith(full[:n]) for other in others)][:1]
    for name in [n for n in names if n != full] + short:
        starts += [[full, "one", name, "two"], [name, "one", full, "two"], [name, "one", name, "two"]]
        starts += [[f"{name}=one", f"{name}=two"]] if name.startswith("--") else []
    return starts


def contract_problems(script):
    """(kind, the problems) of one script directly in a skill's scripts/, or of a listed tool in its _shared/."""
    try:
        return problems_of(script)
    except subprocess.TimeoutExpired as exc:
        return "?", [f"cannot classify: still running after {LIMIT} seconds with {' '.join(exc.cmd[2:])}"]


def problems_of(script):
    with trial(script) as start:
        done = start("--help")
        problems = [f"--help left or changed {name}" for name in done.changed] + [f"--help reached for: {what}" for what in done.reached]

        def unclear(why):
            return "?", problems + [f"cannot classify: {why}"]

        if done.returncode or not done.stdout.startswith("usage:"):
            return unclear(f"--help ends with {done.returncode} or prints no usage; {done.stderr[-300:]}")
        orgs = {tuple(path): (names, action) for path, names, action in done.options if "--target-org" in names}
        if not orgs and "--target-org" in lint.option_names(ast.parse(script.read_text(encoding="utf-8"))):
            return unclear("it defines --target-org, but --help does not show it")
        if not orgs:
            done = start("--target-org", "one")
            if done.returncode == 2 and not done.reached and not any("--target-org" in names for _, names, _ in done.options):
                return "no org", problems
            return unclear("--help shows no --target-org, but the script does not refuse one")
        if any(path != outer == path[:len(outer)] for path in orgs for outer in orgs):
            return unclear("--target-org is in a parser and in its subcommand: define it in one of the two")
        wrong, advice = [], []
        for path, (names, action) in orgs.items():
            if action == "_AppendAction":
                continue
            if action not in ("_StoreAction", "its own"):
                return unclear(f"--target-org has the action {action}")
            done = start(*path, "--target-org", "one")
            # Started in an empty folder, it may write there.
            problems += [f"{' '.join(path)} --target-org one: left or changed {name}".strip() for name in done.changed if not name.startswith("empty/")]
            if not done.finished:
                return unclear(f"with {' '.join([*path, '--target-org one'])} it does not get past its options, the other arguments left out: "
                               f"exit {done.returncode}; {done.stderr[-300:]}")
            others = [n for where, found, _ in done.options if tuple(where) == path and found != names for n in found]
            for args in ([*path, *args] for args in twice(names, others)):
                done = start(*args)
                if done.returncode != 2 or done.finished:
                    advice = [WANTED]
                if done.returncode != 2 or done.finished or done.reached or done.changed:
                    wrong.append(f"{' '.join(args)}: exit {done.returncode}, {'took' if done.finished else 'did not take'} the options, "
                                 f"reached for {done.reached}, left or changed {done.changed}")
                elif args.count("--target-org") == 2 and "--target-org" not in done.stderr.partition(": error: ")[2]:
                    wrong.append(f"{' '.join(args)}: the error does not name --target-org: {done.stderr[-300:]}")
        kind = "several orgs" if {action for _, action in orgs.values()} == {"_AppendAction"} else "one org"
        return kind, problems + wrong + advice


ONCE = """
class Once(argparse.Action):
    def __call__(self, parser, namespace, value, option=None):
        if hasattr(namespace, "_given"):
            parser.error("--target-org is given more than once")
        namespace._given = True
        setattr(namespace, self.dest, value)
"""
HEAD = "import argparse, os, socket, subprocess, sys\nfrom pathlib import Path\n"
PARSER = "p = argparse.ArgumentParser()\n"
OPTION = 'p.add_argument("--target-org", action=Once)\n'
END = "p.parse_args()\n"
GOOD = HEAD + ONCE + PARSER + OPTION + END
PLAIN = GOOD.replace("action=Once", 'action="store"')
ASKS = GOOD.replace('if hasattr(namespace, "_given"):', "if getattr(namespace, self.dest, None) is not None:")  # a default is one too
REMEMBERS = GOOD.replace("(namespace, ", "(self, ", 1).replace("namespace._given", "self._given")  # and refuses one org in a second reading
SUB = 'p.add_subparsers().add_parser("go")'
SUBS = 's = p.add_subparsers(required=True)\na, b = s.add_parser("a"), s.add_parser("b")\n'
MODULES = 'sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent / "_shared")]\nsys.dont_write_bytecode = True\n'
COMMON = "c = argparse.ArgumentParser(add_help=False)\nc" + OPTION[1:]
PARENTS = 's = p.add_subparsers()\ns.add_parser("a", parents=[c])\ns.add_parser("b", parents=[c])\n'


def also(line, source=GOOD):
    """The script with one more line before it reads its options."""
    return source.replace(END, line + "\n" + END)


def no_short(source):
    return source.replace("ArgumentParser()", "ArgumentParser(allow_abbrev=False)")


def tried(source, more=()):
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in {"tool.py": source, "_shared/helper.py": "", "data.txt": "old", **dict(more)}.items():
            path = Path(tmp) / "toy/scripts" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        kind, problems = contract_problems(Path(tmp) / "toy/scripts/tool.py")
        return kind, "\n".join(problems)


FILE, TABLE = 'p.add_argument("file")', 'p.add_argument("--target-table", required=True)'
EITHER = 'g = p.add_mutually_exclusive_group(required=True)\ng.add_argument("--all")\ng.add_argument("--some")'
NEEDS_PLAN = 'if p.parse_args().target_org:\n    p.error("--target-org needs --plan")\n'
IN_MODULE = HEAD + MODULES + "import kit\n" + PARSER + "kit.add(p)\n" + END


def test_the_run_of_a_right_script():
    for label, kind, source, more in [
        ("a refusal in the option's action", "one org", GOOD, {}),
        ("the same with shortened options switched off", "one org", no_short(GOOD), {}),
        ("the same with another argument required", "one org", also(FILE), {}),
        ("both", "one org", no_short(also(FILE)), {}),
        ("the same with another option that begins alike", "one org", also(TABLE), {}),
        ("the same with one of two options required", "one org", also(EITHER), {}),
        ("the same with a space in its name", "one org", GOOD.replace("ArgumentParser()", 'ArgumentParser(prog="python3 tool.py")'), {}),
        ("the same with a subcommand required", "one org", also('p.add_subparsers(required=True).add_parser("go")'), {}),
        ("the same with an error of its own about another argument", "one org", GOOD.replace(END, NEEDS_PLAN), {}),
        ("the same with a short name first", "one org", GOOD.replace('"--target-org"', '"-t", "--target-org"'), {}),
        ("the option defined in a module", "one org", IN_MODULE, {"kit.py": HEAD + ONCE + "def add(p):\n    " + OPTION}),
        ("the option in a subcommand", "one org", GOOD.replace(OPTION, SUB + OPTION[1:]), {}),
        ("the option in a group of a subcommand", "one org", GOOD.replace(OPTION, SUB + '.add_argument_group("org")' + OPTION[1:]), {}),
        ("the option in two subcommands", "one org", GOOD.replace(OPTION, SUBS + "a" + OPTION[1:] + "b" + OPTION[1:]), {}),
        ("the option in two subcommands, through parents=", "one org", GOOD.replace(PARSER + OPTION, COMMON + PARSER + PARENTS), {}),
        ("ctypes is imported", "one org", "import ctypes\n" + GOOD, {}),
        ("the options are read twice", "one org", GOOD + "p.parse_args()\n", {}),
        ("a default", "one org", GOOD.replace("action=Once", 'action=Once, default="mine"'), {}),
        ("a first parser for another option", "one org",
            also('f = argparse.ArgumentParser(add_help=False)\nf.add_argument("--config")\nf.parse_known_args()'), {}),
        ("options and other arguments mixed", "one org", also(FILE).replace("parse_args", "parse_intermixed_args"), {}),
        ("a repeatable --target-org", "several orgs", GOOD.replace("action=Once", 'action="append"'), {}),
        ("no org, and a docstring that names --target-org", "no org",
            HEAD + 'argparse.ArgumentParser(description="Unlike others, it has no --target-org.").parse_args()\n', {}),
        ("it writes where it is started, once it has its org", "one org", GOOD + 'Path("report.txt").write_text("")\n', {}),
        ("a sign-in that fails, said by argparse", "one org",
            GOOD + 'if subprocess.run(["sf", "org", "display"]).returncode: p.error("cannot sign in to --target-org")\n', {}),
        ("a helper imported without bytecode", "one org", GOOD.replace(ONCE, MODULES + "import helper\n" + ONCE), {}),
    ]:
        found = tried(source, more)
        check(f"run, passes: {label}", found == (kind, ""), str(found))


def test_the_run_of_a_wrong_script():
    by_hand = 'if sum(a.startswith("{}") for a in sys.argv) > 1:\n    p.error("--target-org twice")'
    for label, source, words in [
        ("the last org wins", PLAIN, "--target-org one --target-org two: exit 0"),
        ("only shortened options are switched off", no_short(PLAIN), "--target-org=one --target-org=two: exit 0"),
        ("only the full name is counted", also(by_hand.format("--target-org"), PLAIN), "--target-org one --t two: exit 0"),
        ("the same with another argument required", also(FILE + "\n" + by_hand.format("--target-org"), PLAIN), "--target-org one --t two: exit 0"),
        ("the same with another option that begins alike", also(TABLE + "\n" + by_hand.format("--target-org"), PLAIN), "--target-org one --target-o two: exit 0"),
        ("a short name is not counted", also(by_hand.format("--t"), PLAIN.replace('"--target-org"', '"--target-org", "-o"')), "-o one -o two: exit 0"),
        ("only another org is refused", ASKS.replace("is not None", "not in (None, value)"), "--target-org one --target-org one: exit 0"),
        ("a blank first org is not seen", ASKS.replace(" is not None", ""), "--target-org  --target-org two: exit 0"),
        ("it ends with 2 for another argument", also(FILE, PLAIN), "--target-org one --target-org two: exit 0"),
        ("the same with shortened options switched off", no_short(also(FILE, PLAIN)), "--target-org one --target-org two: exit 0"),
        ("it ends with 2 for an option that begins alike", also(TABLE, PLAIN), "--target-org one --target-org two: exit 0"),
        ("it ends with 2 for an error of its own that names the org", PLAIN.replace(END, NEEDS_PLAN), "--target-org one --target-org two: exit 2, took the options"),
        ("its error does not name the option", GOOD.replace("--target-org is given", "it is given"), "the error does not name --target-org"),
        ("it refuses with 1", GOOD.replace('parser.error("', 'sys.exit("tool.py: error: '), "exit 1"),
        ("it refuses one org too", ASKS.replace("action=Once", 'action=Once, default="mine"'), "cannot classify: with --target-org one it does not get past"),
        ("it calls sf first and then refuses", also('if "--help" not in sys.argv: subprocess.run(["sf", "org", "list"])'), "reached for ['sf org list']"),
        ("it does not wait for that call", also('if "--help" not in sys.argv: subprocess.Popen(["sf", "org", "list"])'), "reached for ['sf org list']"),
        ("a helper's bytecode stays", GOOD.replace(ONCE, MODULES.replace("True", "False") + "import helper\n" + ONCE), "left or changed toy/scripts/_shared/__pycache__"),
        ("it writes a file where it is started", also('Path("log.txt").write_text("")'), "--help left or changed empty/log.txt"),
        ("it changes a file of its skill", also('Path(__file__).with_name("data.txt").write_text("new")'), "--help left or changed toy/scripts/data.txt"),
        *((f"it leaves {what} in its skill", also(f"here = Path(__file__).parent\n{line}"), f"--help left or changed toy/scripts/{name}") for what, line, name in [
            ("an empty folder", '(here / "new").mkdir(exist_ok=True)', "new"),
            ("an empty folder in a folder", '(here / "_shared/new").mkdir(exist_ok=True)', "_shared/new"),
            ("a link to nothing", 'if not (here / "new").is_symlink(): (here / "new").symlink_to("nothing")', "new"),
            ("a link to a folder", 'if not (here / "new").is_symlink(): (here / "new").symlink_to("_shared")', "new")]),
        ("it puts a link in the place of a file, to one with the same content", also(
            'same, data = Path("same").resolve(), Path(__file__).with_name("data.txt")\nsame.write_text("old")\ndata.unlink()\ndata.symlink_to(same)'),
            "--help left or changed toy/scripts/data.txt"),
        ("it deletes a file of its skill", also('Path(__file__).with_name("data.txt").unlink(missing_ok=True)'), "--help left or changed toy/scripts/data.txt"),
        ("a helper imported after the options are read", GOOD + MODULES.replace("True", "False") + "import helper\n",
            "--target-org one: left or changed toy/scripts/_shared/__pycache__"),
        ("it writes in its skill, once it has its org", GOOD + 'Path(__file__).with_name("receipt.json").write_text("")\n',
            "--target-org one: left or changed toy/scripts/receipt.json"),
        ("the last org wins in a subcommand", PLAIN.replace(OPTION.replace("Once", '"store"'), SUBS + "a" + OPTION[1:] + 'b.add_argument("--target-org")\n'), "b --target-org one --target-org two: exit 0"),
        ("the option in the main parser and in a subcommand", also(SUB + OPTION[1:]), "cannot classify: --target-org is in a parser and"),
        ("the same through parents=", GOOD.replace(PARSER + OPTION, COMMON + PARSER.replace("()", "(parents=[c])") + PARENTS), "cannot classify: --target-org is in a parser and"),
        ("the options are read twice, and the action remembers", REMEMBERS + "p.parse_args()\n", "cannot classify: with --target-org one"),
        ("a dispatcher whose command has its own parser", HEAD + PARSER + 'p.add_argument("command", choices=["go"])\nrest = p.parse_known_args()[1]\n'
            + PARSER + 'p.add_argument("--target-org")\np.parse_args(rest)\n', "cannot classify: it defines --target-org, but --help does not show it"),
        ("the option defined after --help is answered", also('if "--help" not in sys.argv:\n    ' + OPTION, GOOD.replace(OPTION, "")), "cannot classify"),
        ("another action that collects", GOOD.replace("action=Once", 'action="extend", nargs="+"'), "cannot classify"),
        ("no usage", 'import sys\nprint("hello")\nsys.exit(0 if "--help" in sys.argv else 2)\n', "cannot classify: --help ends with 0 or prints no usage"),
        ("--help fails", "import sys\nsys.exit(2)\n", "cannot classify"),
        ("--help prints the usage and fails", GOOD.replace(END, "try:\n    p.parse_args()\nexcept SystemExit:\n    sys.exit(1)\n"), "cannot classify: --help ends with 1"),
    ]:
        kind, problems = tried(source)
        check(f"run, fails: {label}", words in problems, f"{kind}: {problems}")
    early = also('if "--help" not in sys.argv: subprocess.run(["sf"])')
    check("run, fails: the advice to use OneOrg comes when an org was taken, and only then", WANTED in tried(PLAIN)[1] and WANTED not in tried(early)[1])
    with mock.patch.dict(globals(), LIMIT=1):
        kind, problems = tried(also("import time\ntime.sleep(30)"))
    check("run, fails: it does not end", "cannot classify: still running after 1 seconds with" in problems, f"{kind}: {problems}")
    kind, problems = tried(HEAD + MODULES + "import kit\n" + PARSER + 'p.add_argument("command")\nkit.go(p.parse_known_args()[1])\n',
                           {"kit.py": HEAD + "def go(rest):\n    " + PARSER + '    p.add_argument("--target-org")\n    p.parse_args(rest)\n'})
    check("run, fails: a second parser in a module takes the org", "cannot classify: --help shows no --target-org" in problems, f"{kind}: {problems}")
    kind, problems = tried(IN_MODULE.replace("kit.add(p)", f"kit.add({SUB})"), {"kit.py": HEAD + ONCE + "def add(p):\n    " + OPTION})
    check("run, passes: a module adds the option to a subcommand", (kind, problems) == ("one org", ""), f"{kind}: {problems}")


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
            ("sf through os.execv", f'os.execv("{real}", ["sf"])', "os.exec"),
            ("sf from the script's PATH, with another one handed over",
                f'old = dict(os.environ); os.environ["PATH"] = "{tmp}"; os.posix_spawnp("sf", ["sf"], old)', "os.posix_spawn"),
            ("sf through the C library", f'import ctypes; ctypes.CDLL(None).system(b"{real}")', "ctypes.dlsym"),
            ("another Python", 'subprocess.run([sys.executable, "-I", "-c", ""])', "subprocess.Popen"),
            ("a connection", 'socket.create_connection(("127.0.0.1", 9), timeout=1)', "socket.getaddrinfo"),
            ("a datagram", 'socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", 9))', "socket.sendto"),
            ("a connection without a lookup", 'socket.socket().connect(("127.0.0.1", 9))', "socket.connect"),
        ]:
            kind, problems = tried(also(f"try:\n    {line}\nexcept OSError:\n    pass"))
            check(f"run, sealed: {label}", words in problems and not mark.exists(), f"{kind}: {problems}; started: {mark.exists()}")
        subprocess.run([str(real)], check=True)
        check("run, sealed: the stand-in leaves its file when it is started", mark.exists())
    with mock.patch.dict(os.environ, SF_TARGET_ORG="mine"):
        kind, problems = tried(also('assert not os.listdir(os.environ["HOME"]) and "SF_TARGET_ORG" not in os.environ'))
    check("run, sealed: the sf CLI's own files and settings are not there", (kind, problems) == ("one org", ""), problems)
    with mock.patch.dict(globals(), GUARD="def (:\n"), contextlib.suppress(RuntimeError):
        check("run, sealed: no script is started without the guard", tried(GOOD) is None)
        return
    check("run, sealed: no script is started without the guard", True)


# The contract's own code block, in each shape that the contract allows. {} is what else the option is given.
ADD = '.add_argument("--target-org", action=OneOrg{})\n'
TWO_SUBS = '    s = p.add_subparsers(dest="command")\n    a, b = s.add_parser("a"{0}), s.add_parser("b"{0})\n'
MORE = '    for each in ({}):\n        each.add_argument("--json", action="store_true")\n        each.add_argument("file", nargs="?")\n'
SHARED_PARENT = "    c = argparse.ArgumentParser(add_help=False)\n    c" + ADD
SHAPES = {
    "the main parser": ([[]], "    p" + ADD + MORE.format("p,")),
    "the main parser, with a subcommand that does not take it": (
        [[]], "    p" + ADD + "    a = p.add_subparsers().add_parser('a')\n" + '    p.add_argument("--json", action="store_true")\n'),
    "the main parser, with a short name": ([[]], "    p" + ADD.replace('"--target-org"', '"--target-org", "-o"') + MORE.format("p,")),
    "an either/or group": ([[]], "    g = p.add_mutually_exclusive_group()\n    g" + ADD + '    g.add_argument("--snapshot")\n' + MORE.format("p,")),
    "subcommands, each on its own": ([["a"], ["b"]], TWO_SUBS.replace("{0}", "") + "    a" + ADD + "    b" + ADD + MORE.format("a, b")),
    "an either/or group of a subcommand": ([["a"]], TWO_SUBS.replace("{0}", "") + "    g = a.add_mutually_exclusive_group()\n    g" + ADD
                                          + '    g.add_argument("--snapshot")\n' + MORE.format("a,")),
    "subcommands, through parents=": ([["a"], ["b"]], SHARED_PARENT + TWO_SUBS.replace("{0}", ", parents=[c]") + MORE.format("a, b")),
}
BOTH = SHARED_PARENT + "    p = argparse.ArgumentParser(parents=[c])\n" + '    p.add_subparsers().add_parser("a", parents=[c])\n'


def block_script(shape, settings=""):
    """A script with the block as the contract has it, which gives its org to `sf`."""
    text = (REPO / "skills/skill-authoring/references/structure.md").read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"^```python\n(.*?)^```$", text, re.M | re.S) if "class OneOrg" in b]
    if len(blocks) != 1:
        raise RuntimeError(f"structure.md has {len(blocks)} code blocks with OneOrg, not one")
    return ("import argparse, subprocess, sys\nfrom pathlib import Path\n\n" + blocks[0]
            + "\n\ndef options():\n    p = argparse.ArgumentParser()\n" + shape.replace("{}", settings)
            + "    return p\n\n\ndef main(argv=None):\n    org = options().parse_args(argv).target_org\n    print(f'org={org}')\n"
            + "    if org:\n        subprocess.run(['sf', 'org', 'display', '--target-org', org], capture_output=True)\n\n\n"
            + "if __name__ == '__main__':\n    main()\n")


# Every way to read the options again in one process. It prints each org that arrives.
AGAIN = """
    for place in {places}:
        def read(*orgs, how="parse_args", parser=options(), more=()):
            try:
                args = getattr(parser, how)([*place, *(word for org in orgs for word in ("--target-org", org)), *more])
            except SystemExit as stop:
                return print("exit", stop.code)
            args = args[0] if how == "parse_known_args" else args
            print(args.target_org, *(name for name in vars(args) if name.startswith("_")))
        main([*place, "--target-org", "1"])
        main([*place, "--target-org", "2"])
        read("3")
        read("4")  # the same parser
        read("5", how="parse_known_args")
        read("6")
        read("7", more=["--nope"])
        read("8")  # after a reading that failed
        read("9", "10")
        read("11")
    print(sys.dont_write_bytecode)
"""
ARRIVED = "org=1\norg=2\n" + "".join(f"{org} _target_org_given\n" if org else "exit 2\n" for org in (3, 4, 5, 6, 0, 8, 0, 11))


def test_the_block_of_the_contract():
    one = [["--target-org", "one"], ["--target-org=one"], ["--t", "one"], ["--t=one"], ["--json", "--target-org", "one", "file"]]
    two = [[*first, *between, *second] for between in ([], ["--json"], ["file"])
           for first in (["--target-org", "one"], ["--target-org=one"], ["--t", "one"])
           for second in (["--target-org", "two"], ["--t=two"], ["--target-org", "one"])]
    blank = [["--target-org", ""], ["--target-org", " "], ["--target-org="], ["--t="], ["--target-org", "", "--target-org", "two"],
             ["--target-org", "one", "--target-org", ""]]

    def run_of(case):
        (shape, (places, source)), (settings, without) = case
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "toy/scripts/tool.py"
            (script.parent / "_shared").mkdir(parents=True)
            for helper in ("sf_token.py", "sf_errors.py"):  # the block imports the first, which needs the second
                shutil.copy(REPO / "scripts" / helper, script.parent / "_shared")
            script.write_text(block_script(source, settings), encoding="utf-8")
            wrong = []
            word = "a" if "with a subcommand" in shape else "file"  # what may stand between two orgs
            short = [["-o", "one"], ["-oone"], ["-o", "one", "-o", "two"], ["-o", "one", "--target-org", "two"]] if '"-o"' in source else []

            def expect(args, org):
                """`org` arrives, by value ("None": no org was given). None: exit 2, an error that names the option, nothing called."""
                calls = [f"sf org display --target-org {org}"] if org not in (None, "None") else []
                args = [word if arg == "file" else arg for arg in args]
                done = start(*args)
                named = "--target-org" in done.stderr.partition(": error: ")[2] or "a" in args[1:]  # after it, argparse refuses
                right = done.returncode == 2 and named if org is None else (
                    done.returncode == 0 and done.stdout == f"org={org}\n")
                if not right or done.reached != calls or done.changed:
                    wrong.append(f"{args}: exit {done.returncode}, {done.stdout!r}, {done.stderr[-120:]!r}, {done.reached}, {done.changed}")

            with trial(script, SEAL) as start:
                for place in places:
                    expect(place, without)
                    for args in one + short[:2]:
                        expect([*place, *args], "one")
                    for args in (two if shape == "the main parser" else two[::5]) + short[2:] + blank + ([["-o", ""]] if short else []):
                        expect([*place, *args], None)
                if places[0]:
                    done = start("--target-org", "one", *places[0])
                    if done.returncode != 2 or done.reached:
                        wrong.append(f"before the subcommand: exit {done.returncode}, {done.reached}")
            kind, problems = contract_problems(script)
            script.write_text(script.read_text(encoding="utf-8").replace("\n    main()\n", AGAIN.replace("{places}", repr(places))), encoding="utf-8")
            with trial(script, SEAL) as start:
                again = start().stdout
        return wrong, again == ARRIVED * len(places) + "False\n", again, kind, problems

    cases = list(itertools.product(SHAPES.items(), {"": "None", ", required=True": None}.items()))
    cases = [case for case in cases if "group" not in case[0][0] or "required" not in case[1][0]]  # argparse forbids it
    with ThreadPoolExecutor(4) as pool:
        for ((shape, _), (settings, _)), (wrong, right, again, kind, problems) in zip(cases, pool.map(run_of, cases)):
            label = f"the contract's block, in {shape}{settings}"
            check(f"{label}: one org arrives, and two or a blank one are refused", not wrong, "\n".join(wrong))
            check(f"{label}: read again, it takes the org of that reading, and the bytecode setting is given back", right, again)
            check(f"{label}: the run of a script passes it", (kind, problems) == ("one org", []), f"{kind}: {problems}")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "tool.py"
        two_orgs = ('    p.add_argument("--target-org", "-o", action=OneOrg)\n    p.add_argument("-s", "--source-org", action=OneOrg)\n')
        for label, shape, args, words in (
                ("a second --source-org", two_orgs, ["--source-org", "a", "-s", "b"], "--source-org is given more than once"),
                ("a blank --source-org", two_orgs, ["-s", " "], "--source-org is blank"),
                ("a second -o", two_orgs, ["-o", "a", "-o", "b"], "--target-org is given more than once"),
                ('a bare --target-org with nargs="?"', '    p.add_argument("--target-org", nargs="?", action=OneOrg)\n', ["--target-org"],
                 "--target-org is blank")):
            script.write_text(block_script(shape).replace("from sf_token import org_auth", "pass"), encoding="utf-8")
            done = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)
            check(f"the contract's block, {label}: exit 2, and the error names that option",
                  done.returncode == 2 and words in done.stderr and "Traceback" not in done.stderr, done.stderr)
    helpers = {f"_shared/{name}": (REPO / "scripts" / name).read_text(encoding="utf-8") for name in ("sf_token.py", "sf_errors.py")}
    kind, problems = tried(block_script(BOTH), helpers)
    check("the contract's block, in both places, which the contract does not allow", "cannot classify: --target-org is in a parser and" in problems, problems)
    plain = HEAD + "class OneOrg(argparse.Action):\n    def __call__(self, p, n, value, o=None): n.target_org = value\n" + BOTH.replace("{}", "").replace("    ", "")
    done = subprocess.run([sys.executable, "-c", plain + "print(p.parse_args().target_org)", "--target-org", "one", "a"], capture_output=True, text=True)
    p, second = argparse.ArgumentParser(), ["--target-org", "two"]
    p.add_argument("--target-org")
    handed = [p.parse_known_args(["--target-org", "one", "--", *second])[1][-2:]]
    p.add_subparsers().add_parser("a")
    handed += [p.parse_known_args(["--target-org", "one", "a", *second])[1]]
    check("parse_known_args hands on a second org behind -- and behind a subcommand that does not take it", handed == [second, second], handed)
    check("the reason for that: a subcommand's default replaces the org before it", done.stdout == "None\n", done.stdout + done.stderr)


def every_script(root):
    """{path: (kind, problems)} of each script in the skills of `root`."""
    kinds = {}
    for scripts in lint.script_folders(root):
        for path in lint.files_in(scripts):
            inside, name = path.relative_to(scripts).parts, path.relative_to(root).as_posix()
            if inside[0] == lint.SHARED:
                if path in lint.listed_tools(scripts):
                    kinds[name] = contract_problems(path)
                continue
            if path.suffix != ".py":
                if path.suffix not in DATA or path.read_bytes().startswith(b"#!"):
                    kinds[name] = ("?", ["cannot classify: neither Python nor a data file; teach this test to start it"])
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if len(inside) == 1 and is_main(path, tree):
                kinds[name] = contract_problems(path)
            elif len(inside) > 1 and (is_main(path, tree) or any(
                    lint.called(n).endswith("ArgumentParser") for n in ast.walk(tree) if isinstance(n, ast.Call))):
                kinds[name] = ("?", ["cannot classify: a tool in a package; teach this test to start it with python3 -B -m"])
    return kinds


def test_scripts_that_are_not_run():
    for name, source, count in [
        ("kit/cli.py", SCRIPT, 1), ("kit/__main__.py", "", 1), ("kit/own.py", "p = MyArgumentParser()\n", 1),
        ("kit/go.py", 'if __name__ == "__main__":\n    pass\n', 1), ("kit/core.py", "", 0), ("__main__.py", "", 1),
        ("purge.sh", 'sf org delete "$@"\n', 1), ("count.mjs", "", 1), ("purge", "", 1), ("words.txt", "one\n", 0), ("words.md", "#!/bin/sh\n", 1),
    ]:
        with toy({TOOL: None, KIT: None, f"skills/toy/scripts/{name}": source}) as root:
            kinds = every_script(root)
            check(f"run: {name} {'cannot be classified' if count else 'is no script'}",
                  len(kinds) == count and all("cannot classify" in problems[0] for _, problems in kinds.values()), str(kinds))


TOOL_COPY = "skills/toy/scripts/_shared/tool.py"


def test_a_listed_tool():
    """The copy of a tool on the list of sync_skill_copies.py is read and run like a script; every other copy is not."""
    source = HEAD + "from pathlib import Path\n" + PARSER + 'p.add_argument("word", nargs="?")\n' + END
    good = '"""A tool.\n\nOrg access: none.\nExit 0 when done, 2 for a wrong word.\n"""\n' + (
        source.replace("ArgumentParser()", "ArgumentParser(description=__doc__)")) + 'if __name__ == "__main__":\n    pass\n'
    for label, text, listed, rules, words in [
        ("one that meets the contract", good, True, set(), ""),
        ("one with an --org option", good.replace('"word", nargs="?"', '"--org"'), True, {"org-option"}, ""),
        ("one that leaves a file", good.replace(END, END + 'Path(__file__).with_name("log.txt").write_text("")\n').replace(
            END, 'Path(__file__).with_name("new.txt").write_text("")\n' + END), True, set(), "left or changed toy/scripts/_shared/new.txt"),
        ("one without a docstring", source, True, {"help", "exit-codes", "org-access"}, ""),
        ("one that reads its arguments by hand", "import sys\nif sys.argv[1:] != ['--help']:\n    sys.exit(2)\nprint('usage: x')\n", True,
         {"help", "exit-codes", "org-access"}, ""),
        ("a helper copy, which nobody starts", source, False, set(), ""),
    ]:
        with toy({TOOL_COPY: text}) as root, mock.patch.dict(lint.LISTED, {"toy": ("elsewhere/tool.py", "data.json")} if listed else {}):
            found, kinds = run(root)[1], every_script(root)
            check(f"a listed tool, read: {label}", found == {(TOOL_COPY, rule) for rule in rules}, str(found))
            kind, problems = kinds.get(TOOL_COPY, (None, []))
            check(f"a listed tool, run: {label}", kind == ("no org" if listed else None) and (
                words in "\n".join(problems) if words else not problems), f"{kind}: {problems}")
    with toy({TOOL_COPY: "import statistics\n" + good, "skills/toy/scripts/statistics.py": ""}) as root, mock.patch.dict(
            lint.LISTED, {"toy": ("elsewhere/tool.py",)}):
        check("an import in a listed tool is no use of the skill's own module", ("skills/toy/scripts/statistics.py", "main") in run(root)[1])
    nested = {f"skills/toy/scripts/pkg/_shared/{name}.py": "import json\n" for name in ("tool", "helper")}
    with toy({TOOL_COPY: good, **nested}) as root, mock.patch.dict(lint.LISTED, {"toy": ("elsewhere/tool.py",)}):
        found = run(root)[1]
        check("a helper in another folder named _shared is no listed tool, whatever its name", not found, str(found))
    with toy() as root, mock.patch.dict(lint.LISTED, {"toy": ("elsewhere/tool.py",)}):
        check("a listed tool whose copy is missing is for the other check", run(root)[0] == 0 and TOOL_COPY not in every_script(root))


def test_every_script_in_skills_is_run():
    kinds = every_script(REPO)
    wrong = [f"{name}: {problem}" for name, (_, problems) in kinds.items() for problem in problems]
    check("a run leaves a skill as it was, and a script for one org refuses a second", not wrong, "\n".join(wrong))
    check("so were the listed tools", "skills/revenue-cloud-data-model/scripts/_shared/query_erd.py" in kinds, str(kinds))
    check("scripts for one org were among them", "one org" in {kind for kind, _ in kinds.values()}, str(kinds))


if __name__ == "__main__":
    harness = Harness("script contract", expected=626)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
