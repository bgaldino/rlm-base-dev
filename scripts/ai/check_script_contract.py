#!/usr/bin/env python3
"""Check the scripts inside skill folders against the script contract.

    python scripts/ai/check_script_contract.py

The contract is the table in skills/skill-authoring/references/structure.md ("The script contract"). This
reads the source of every `.py` file under each skill's `scripts/` folder and runs nothing. Of the generated copies
in `_shared/` it reads the tools that `sync_skill_copies.py` has on its list, each as a script, because a person runs
them; a finding is put right in the tool's source. The other copies and hidden files are left out. One rule,
org-named, is also checked in every `.py` file under the top-level `scripts/`.

Every file, those under the top-level `scripts/` too:
  org-named      takes the org from the person on every run. No option or argument for an org (`--target-org`,
                 `--source-org`, `--org`, or a `dest` of that kind) has a `default`, a `const` or a `nargs` that
                 lets it stand without a value; `None`, `[]` and `argparse.SUPPRESS` are allowed as a default.
                 No `set_defaults` gives an org, no environment variable named ORG or ORG_ALIAS, or ending in _ORG
                 or _ORG_ALIAS, or that of the sf CLI, is read, and no `or "..."` stands behind an org. A command written as a list
                 that starts with "sf" and acts on an org names it, with `--target-org`, `-o` or, for a dev hub
                 or SFDMU, their own options. The word after `--target-org` or `-o` is no fixed alias. The commands are
                 those of ORG_TOPICS. A list that the same function adds words to is not read

Every file in a skill:
  org-option     has no argument's name or dest that begins with org, whatever its dashes or case, or with
                 target-org and goes on, such as `--target-orgs`. argparse would take `--org` or `--target-org` as
                 short for these. The org option is `--target-org`, repeatable for several orgs. `--source-org` is
                 allowed. No other argument in the file writes to the destination of `--target-org`; a short name
                 in the same call is allowed
  token-option   has no option whose last word is token, session, session id or sid
  option-names   calls `add_argument` directly, with the option's names and its `dest` as plain text, so that
                 the two rules above can read them. A `dest` is refused as an option's name is. The switches of a
                 browser are no options of the script: `add_argument` of a name that holds nothing but Selenium's
                 browser options (`options = webdriver.ChromeOptions()`), anywhere in the file, is not read.
                 The name that makes the options (`webdriver` there) has to come from an import from Selenium
                 and from nothing else in the file; if anything else binds it too, the call is read

A file directly in `scripts/`:
  path-lines     has the two path lines before it imports a helper, and also when a script imports a module of
                 its own skill, because that module may import a helper
  main           has an `if __name__ == "__main__":` block, or is imported by another file in its skill's
                 `scripts/`. An `__init__.py` needs neither

A script, which is a file with an `if __name__ == "__main__":` block or an `ArgumentParser`, or a `__main__.py`:
  help           prints its docstring: `ArgumentParser(description=__doc__, ...)`, or `epilog=__doc__`. A subclass
                 counts when its name ends in `ArgumentParser`
  org-access     has `Org access: none.`, `reads.`, `writes.` or `deletes.` once in its docstring, on a line of
                 its own; what else there is to say goes on the next line. Anything else is refused, two such
                 lines too, and then a script with `--target-org` has to meet the two rules for one that deletes.
                 The word agrees with the `--target-org` option, and the last two with `writes_org` in the
                 skill's metadata
  exit-codes     has a line in its docstring that starts with "Exit" or "Exits". The first such line and the
                 lines below it, up to the first blank line, name at least 0 and 2, as numbers
  preview        has `--dry-run`, `--preview`, `--confirm` or `--execute`, if it writes or deletes
  destructive    if it deletes: the skill has `destructive: "true"`, and its DO NOT section names the script,
                 outside a code block

The rules read the options that the file itself defines. When a script's `--target-org` is in another module of
its package, org-access refuses every access line but `none`; the PR that moves such a script settles it.

EXCEPTIONS names two scripts that take the org as `--instance <address>`; that option itself is for the tests.
org-access lets them off `--target-org` and wants the access line that stands there, for one of them
`Org access: signs in.`, which it refuses in every other script; preview lets off the one that writes. Every other
rule holds for both.

What this does not check, and a reviewer has to:

- A skill's tool that is still under the top-level `scripts/`, but for org-named. The last line of the output says so.
- The lint checks that the access word is present and consistent with the options and the metadata, not that it
  is true; whether a script that says "reads" really only reads is the reviewer's to find out.
- Whether a script reads a file outside its skill, and where it writes its files. The reviewer checks both by
  the run that the contract requires in every PR that moves a script: from the skill's folder copied out
  alone, started from an empty folder, and the PR says where every file landed.
- An option defined by anything but a direct `add_argument` call: one that a helper adds,
  `getattr(p, "add_argument")("--org")`, `add_option("--org")` of `optparse`, a `dest` inside `**settings`, or
  `--org` read from `sys.argv` by hand.
- A positional argument named `token` or `session_id`.
- That a script whose org option is not `required` stops with one line that names the option before it calls an
  org; an org that comes from a settings file or by another way than the ones org-named lists; an `sf` command
  that is put together from parts, given to a wrapper function, or written as one string.
- Whether a package that `python -m` starts finds its helpers; scripts that are not Python.

Two rows of the contract need a run, so tests/test_check_script_contract.py checks them and not this: a start leaves the
skill's folder as it was, and a script for one org refuses a second `--target-org`.

What a script may import is the job of `sync_skill_copies.py`, and `scripts.<helper>` that of
`check_helper_imports.py`.

Exit 0 when clean, 1 on any finding, 2 when it cannot run: an argument, no `skills/` folder, a `scripts` that is
not a folder, a script that does not parse, a symbolic link, or, for a script that writes, deletes or may
delete, a SKILL.md whose metadata cannot be read. A script may delete when it has `--target-org` and no valid
access line.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from generate_skill_manifest import _content_lines, skill_metadata
from sync_skill_copies import LISTED, SHARED, CopyError, files_in, imported, parsed, script_folders

REPO = Path(__file__).resolve().parents[2]
PATH_LINES = [ast.dump(line) for line in ast.parse(
    'HERE = Path(__file__).resolve().parent\nsys.path[:0] = [str(HERE), str(HERE / "_shared")]\n').body]
ORG_NAME = re.compile(r"org|target-org.")
ORG_ARGUMENT = re.compile(r"-*([a-z0-9]+-)*orgs?(-alias)?")
ORG_VARIABLE = re.compile(r"(\w*_)?ORG(_ALIAS)?|SF_TARGET_DEV_HUB|SFDX_DEFAULT(DEVHUB)?USERNAME")
NAMES_ORG = re.compile(r"-o|--(target|source)-?(org|username)|--target-dev-hub")
SHORT_ORG = {("sfdmu", "-u"), ("org", "-v"), ("package", "-v")}  # elsewhere -v is not an org: `sf data update record -v` holds values
# The parts of the sf CLI that act on an org, and what in them does not.
ORG_TOPICS = {"agent", "apex", "api", "data", "flow", "logic", "org", "package", "project", "sfdmu", "sobject"}
NO_ORG = {("apex", "generate"), ("org", "login"), ("project", "convert"), ("project", "generate"), ("project", "list")}
TOKEN_OPTION = re.compile(r"-+(.*[-_])?(\w*token|session[-_]?(id)?|sid)", re.I)
PREVIEW = {"--dry-run", "--preview", "--confirm", "--execute"}
# Each with the access line it has to have, and its reason.
EXCEPTIONS = {
    "skills/mcp-integration/scripts/mcp_multiplex_proxy.py": (
        "writes", "a server that an MCP client starts: it forwards the client's calls, writes included; the confirm step is the client's"),
    "skills/mcp-integration/scripts/mcp_auth.py": (
        "signs in", "the sign-in for that server: it authenticates against an address and touches no record"),
}
ACCESS = re.compile(r"^[ \t]*Org access: (none|reads|writes|deletes|signs in)\.?[ \t]*$", re.M)


def called(node):
    """The last part of the name a call uses: `open` for `open()` and for `path.open()`."""
    return getattr(node.func, "attr", getattr(node.func, "id", ""))


def text(node):
    """The value of a plain string in the source, else None."""
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def bound_names(tree):
    """(name, whether an import from Selenium binds it) for each place in the file, in any scope, that binds a name."""
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for alias in n.names:
                module = alias.name if isinstance(n, ast.Import) else "" if n.level else n.module
                yield alias.asname or alias.name.split(".")[0], module.split(".")[0] == "selenium"
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            yield n.id, False
        elif isinstance(n, ast.arg):
            yield n.arg, False
        elif not isinstance(n, ast.alias):  # a function, a class, an exception, a pattern
            yield from ((name, False) for name in (getattr(n, "name", None), getattr(n, "rest", None)) if isinstance(name, str))


def browser_options(tree):
    """The names that hold Selenium's browser options and, anywhere in the file, nothing else. The name that makes the
    options has to come from Selenium everywhere too; with `from toy import *` beside it, nobody can tell."""
    bound = list(bound_names(tree))
    others = {name for name, selenium in bound if not selenium}
    makers = set() if "*" in others else {name for name, selenium in bound if selenium} - others
    made = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and called(n.value).endswith("Options"):
            maker = n.value.func.value if isinstance(n.value.func, ast.Attribute) else n.value.func
            if getattr(maker, "id", None) in makers:
                made += [target.id for target in n.targets if isinstance(target, ast.Name)]
    return {name for name in made if made.count(name) == sum(name == other for other, _ in bound)}


def add_argument_calls(tree):
    browser = browser_options(tree)
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and called(n) == "add_argument"
            and getattr(getattr(n.func, "value", None), "id", None) not in browser]


def option_names(tree):
    """The names of every argument that the file defines."""
    return [text(arg) for n in add_argument_calls(tree) for arg in n.args]


def destination(call):
    """Where argparse puts the value: the `dest`, or the first long name, or else the first name."""
    names = [text(arg) or "" for arg in call.args]
    name = next((n for n in names if n.startswith("--")), names[0] if names else "")
    own = name.lstrip("-").replace("-", "_") if name.startswith("-") else name
    return next((text(k.value) for k in call.keywords if k.arg == "dest"), own)


def has_path_lines_first(tree, names):
    """True when the two path lines come before the first statement that imports one of `names`."""
    lines = [ast.dump(node) for node in tree.body]
    for i, node in enumerate(tree.body):
        if lines[i:i + 2] == PATH_LINES:
            return True
        if names & set(imported(node)):
            return False
    return True


def script_findings(path, tree, options, skill_md):
    """(rule, message) for each rule that only a script has to meet."""
    doc = ast.get_docstring(tree) or ""
    if not any(called(n).endswith("ArgumentParser") and any(
            k.arg in ("description", "epilog") and getattr(k.value, "id", "") == "__doc__" for k in n.keywords)
            for n in ast.walk(tree) if isinstance(n, ast.Call)):
        yield "help", "--help does not print the docstring; use ArgumentParser(description=__doc__, ...)"
    codes = re.search(r"^[ \t]*Exits?\b.*?(?=\n[ \t]*\n|\Z)", doc, re.M | re.S)
    if not codes or not {"0", "2"} <= set(re.findall(r"\b\d+\b", codes[0])):
        yield "exit-codes", ('the docstring needs a line that starts with "Exit" and lists the exit codes, 0 and 2 included, '
                             "on that line or right below it, with no blank line between; only the first such line is read")
    access = ACCESS.findall(doc)
    if not access or doc.count("Org access:") != 1:
        yield "org-access", ("the docstring needs exactly one of these, on a line of its own, the strongest that is true: "
                             "`Org access: none.`, `Org access: reads.`, `Org access: writes.` or `Org access: deletes.`; "
                             "until then a script with --target-org counts as one that may delete")
        access = "may delete" if "--target-org" in options else "none"
    else:
        access = access[0]
    needed = EXCEPTIONS.get(path.relative_to(skill_md.parents[2]).as_posix(), ("",))[0]
    excepted = access == needed
    if needed and not excepted:
        yield "org-access", f"it is let off --target-org, so it has to say what it does: `Org access: {needed}.`"
    if needed and "--target-org" in options:
        yield "org-access", "it takes the org as --instance <address>, in place of --target-org, so it cannot have both"
    if access == "signs in" != needed:
        yield "org-access", "`Org access: signs in.` is for the script that EXCEPTIONS names with it, and for no other"
    if (access == "none") == ("--target-org" in options) and not excepted:
        yield "org-access", (f"the docstring says `Org access: {access}`, and this file defines "
                             f"{'a' if access == 'none' else 'no'} --target-org option")
    if access in ("none", "reads", "signs in"):
        return
    if not PREVIEW & set(options) and not excepted:
        yield "preview", f"it {access} and has none of {', '.join(sorted(PREVIEW))}"
    try:
        meta = skill_metadata(skill_md)
    except ValueError as exc:
        raise CopyError(f"{skill_md}: {exc}") from None
    if "writes_org" not in meta and access != "may delete":
        yield "org-access", f'it {access}, so the metadata of its SKILL.md needs writes_org: "true"'
    if access != "writes":
        section, named = "", False
        for line in _content_lines(skill_md.read_text(encoding="utf-8").split("\n")):
            if line.level in (1, 2):
                section = line.title
            named |= section == "DO NOT" and bool(re.search(rf"(?<![\w.-]){re.escape(path.name)}(?!\w)", line.text))
        if "destructive" not in meta or not named:
            yield "destructive", (f'it {access}, so its SKILL.md needs destructive: "true" in the metadata and the '
                                  f"name {path.name} in the DO NOT section, outside a code block")


def is_org(name):
    """True for the name of an option, argument or variable that holds an org."""
    return bool(ORG_ARGUMENT.fullmatch((name or "").lower().replace("_", "-")))


def acts_on_org(words):
    """True when the words behind `sf` are a command for an org. `sf org list` and `sf org list auth` read this machine."""
    if "--help" in words:
        return False
    if words[:2] == ["org", "list"]:
        return bool(words[2:]) and words[2] not in (None, "auth") and not words[2].startswith("-")
    return bool(words) and words[0] in ORG_TOPICS and tuple(words[:2]) not in NO_ORG


def grown(tree):
    """The ids of the lists that get more words: `[...] + more`, or `cmd = [...]` and, in the same function, `cmd += more`.
    A list outside every function gets them from anywhere in the file."""
    found = {id(side) for n in ast.walk(tree) if isinstance(n, ast.BinOp) for side in (n.left, n.right)}
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    inside = {id(n) for f in functions for n in ast.walk(f)}
    for part in (tree, *functions):
        nodes = list(ast.walk(part))
        names = {n.target.id for n in nodes if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name)} | {
            n.func.value.id for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name) and n.func.attr in ("append", "extend", "insert")}
        found |= {id(n.value) for n in nodes if isinstance(n, (ast.Assign, ast.AnnAssign)) and (part is not tree or id(n) not in inside)
                  and names & {getattr(t, "id", None) for t in getattr(n, "targets", None) or [n.target]}}
    return found


def org_of(value):
    """The name behind `org`, `args.org`, `args["org"]`, `config.get("org")` and `getattr(args, "org")`."""
    if isinstance(value, ast.Subscript):
        return text(value.slice)
    if isinstance(value, ast.Call) and called(value) in ("get", "getattr"):
        return next(filter(None, map(text, value.args)), None)
    return getattr(value, "attr", getattr(value, "id", None))


def unnamed_org(tree):
    """A message for each place where a script gets an org that the person did not name on this run."""
    constants = {target.id: text(node.value) for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
                 for target in (getattr(node, "targets", None) or [node.target])[:1] if isinstance(target, ast.Name)}
    parts = grown(tree) | {id(side) for n in ast.walk(tree) if isinstance(n, ast.Compare) for side in (n.left, *n.comparators)}

    def fixed(value):
        return text(value) or constants.get(getattr(value, "id", None))
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and called(n) == "add_argument":
            names = [text(arg) for arg in n.args]
            given = {k.arg: ast.unparse(k.value) for k in n.keywords}
            name = next(filter(None, names), destination(n))
            no_alias = given.get("type") in ("int", "float") or given.get("default", "").isdigit() or given.get("action", "").strip("'").split(".")[-1] in (
                "store_true", "store_false", "BooleanOptionalAction")
            if any(is_org(word) for word in (*names, destination(n))) and not no_alias:
                if given.get("default", "None").split(".")[-1] not in ("None", "[]", "SUPPRESS") or given.get("const", "None") != "None":
                    own = next(v for v in (given.get("const"), given.get("default")) if v not in (None, "None"))
                    yield n, f"{name} has an org of its own ({own}); take it out"
                elif given.get("nargs") in ("'?'", "'*'"):
                    yield n, f"{name} may stand without an org (nargs={given['nargs']}); take the nargs out"
        elif isinstance(n, ast.Call) and called(n) == "set_defaults":
            for k in n.keywords:
                if is_org(k.arg) and ast.unparse(k.value) != "None":
                    yield n, f"set_defaults gives {k.arg} an org; take it out"
        elif isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and re.fullmatch(
                r"(?!(none|unknown)$)\w[\w.@+-]*", fixed(n.values[-1]) or "") and any(
                is_org(org_of(value)) for value in n.values[:-1]):
            yield n, f"{ast.unparse(n)} puts an org in the place of one that is missing"
        elif isinstance(n, (ast.List, ast.Tuple)) and n.elts and text(n.elts[0]) == "sf":
            words = [text(e) for e in n.elts[1:]]
            if (acts_on_org(words) and id(n) not in parts and not any(isinstance(e, ast.Starred) for e in n.elts)
                    and not any(NAMES_ORG.match(ast.unparse(e).lstrip("f'\"")) or (words[0], text(e)) in SHORT_ORG for e in n.elts)):
                yield n, f"`sf {' '.join(w for w in words[:2] if w)}` names no org, so it acts on the CLI's default org; add --target-org"
            for before, value in zip(n.elts, n.elts[1:]):
                if acts_on_org(words) and text(before) in ("--target-org", "-o") and fixed(value):
                    yield n, f"`sf` gets a fixed org ({ast.unparse(value)})"
        key = None
        if isinstance(n, ast.Call) and n.args and ast.unparse(n.func) in (
                "os.environ.get", "environ.get", "os.environ.pop", "environ.pop", "os.getenv", "getenv"):
            key = n.args[0]
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and ast.unparse(n.value) in ("os.environ", "environ"):
            key = n.slice
        name = text(key) or constants.get(getattr(key, "id", None))
        if name and ORG_VARIABLE.fullmatch(name):
            yield n, f"it reads the org from the environment variable {name}, which outlives the run it was set for"


def org_findings(tree):
    return [("org-named", f"line {node.lineno}: {message}. The person names the org on every run")
            for node, message in sorted(unnamed_org(tree), key=lambda found: found[0].lineno)]


def file_findings(path, tree, skill, own, helpers, imports):
    """(rule, message) for each rule the file breaks. A file that is not in `own` is a listed tool."""
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    defined, options = add_argument_calls(tree), option_names(tree)
    dests = [text(k.value) for n in defined for k in n.keywords if k.arg == "dest"]
    names = options + [dest and "--" + dest for dest in dests]
    yield from org_findings(tree)
    if any(ORG_NAME.match((name or "").lstrip("-").lower().replace("_", "-")) for name in names):
        yield "org-option", ("it has an argument or a dest that begins with org, or with target-org and goes on; the org "
                             'option is --target-org, and for several orgs it is repeatable (action="append"). '
                             "Rename it and change every caller")
    ours = [n for n in defined if "--target-org" in map(text, n.args)]
    if ({destination(n) for n in ours} & {destination(n) for n in defined if n not in ours}) - {None}:
        yield "org-option", ("a second argument writes to the destination of --target-org, so it would replace the org without "
                             "a word; take it out, or give a short name in the add_argument call of --target-org")
    if any(TOKEN_OPTION.fullmatch(name or "") for name in names):
        yield "token-option", "it takes an access token or session id; use --target-org"
    direct = {id(n.func) for n in calls}
    if None in names or any(getattr(n, "attr", "") == "add_argument" and id(n) not in direct for n in ast.walk(tree)):
        yield "option-names", "add_argument is not called directly with its names and dest in plain text, so the option cannot be checked"
    main = any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test) for n in tree.body)
    if path.parent == skill / "scripts":
        modules = {p.relative_to(path.parent).parts[0].removesuffix(".py") for p in own}
        if not has_path_lines_first(tree, helpers | modules):
            yield "path-lines", "it imports a helper or a module of its skill without the two path lines before it"
        if not main and path.name != "__init__.py" and not any(
                path.stem in modules for file, modules in imports.items() if file != path):
            yield "main", ('it has no `if __name__ == "__main__":` block, and no other file in its skill\'s scripts/ imports it; '
                           "a skill's tests go in its tests/ folder")
    if main or path.name == "__main__.py" or path not in own or any(called(n).endswith("ArgumentParser") for n in calls):
        yield from script_findings(path, tree, options, skill / "SKILL.md")


def listed_tools(scripts):
    """The copies of the tools that `sync_skill_copies.py` has on its list for this skill."""
    return [scripts / SHARED / Path(name).name for name in LISTED.get(scripts.parent.name, ()) if name.endswith(".py")]


def top_level_findings(root):
    """(number of files, one line of text per finding of org-named) under the top-level `scripts/`."""
    paths = [p for p in files_in(root / "scripts") if p.suffix == ".py"]
    return len(paths), [f"{path.relative_to(root).as_posix()}: {rule}: {message}"
                        for path in paths for rule, message in org_findings(parsed(path))]


def findings(root):
    """(number of files, number of skills they are in, one line of text per finding)."""
    helpers = {p.stem for p in (root / "scripts").glob("*.py")}
    count, skills, out = 0, 0, []
    for scripts in script_folders(root):
        own = [p for p in files_in(scripts) if p.suffix == ".py" and p.relative_to(scripts).parts[0] != SHARED]
        tools = [p for p in listed_tools(scripts) if p.exists()]  # a missing one is for sync_skill_copies.py
        trees = {p: parsed(p) for p in own + tools}
        imports = {p: set(imported(trees[p])) for p in own}
        count += len(trees)
        skills += bool(trees)
        for path, tree in trees.items():
            rel = path.relative_to(root).as_posix()
            out += [f"{rel}: {rule}: {message}"
                    for rule, message in file_findings(path, tree, scripts.parent, own, helpers, imports)]
    return count, skills, out


def main(argv, root=REPO):
    if argv:
        print("usage: check_script_contract.py", file=sys.stderr)
        return 2
    try:
        count, skills, problems = findings(Path(root).resolve())
        others, more = top_level_findings(Path(root).resolve())
    except (CopyError, OSError) as exc:
        print(f"check_script_contract: {exc}", file=sys.stderr)
        return 2
    problems += more
    for problem in problems:
        print(problem)
    print(f"check_script_contract: {count} file(s), {len(problems)} finding(s)")
    print(f"Read: the scripts/ folders of {skills} skill(s). Not checked: tools under the top-level scripts/, "
          f"including those that belong to a skill, except for one rule, org-named: it was checked in their {others} file(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
