#!/usr/bin/env python3
"""Check the scripts inside skill folders against the script contract.

    python scripts/ai/check_script_contract.py

The contract is the table in skills/skill-authoring/references/structure.md ("The script contract"). This
reads the source of every `.py` file under each skill's `scripts/` folder and runs nothing. Generated copies
in `_shared/` and hidden files are left out.

Every file:
  org-option     has no option that begins with `--org`; the org option is `--target-org`. `--organization` is
                 refused too, because argparse would take `--org` as short for it. No exception is allowed
  token-option   has no option whose last word is token, session, session id or sid
  option-names   calls `add_argument` directly, with the option's names and its `dest` as plain text, so that
                 the two rules above can read them. They read a `dest` as if it were an option's name

A file directly in `scripts/`:
  path-lines     has the two path lines before it imports a helper, and also when a script imports a module of
                 its own skill, because that module may import a helper
  main           has an `if __name__ == "__main__":` block, or is imported by another file of its skill. An
                 `__init__.py` needs neither

A script, which is a file with an `if __name__ == "__main__":` block or an `ArgumentParser`, or a `__main__.py`:
  help           prints its docstring: `ArgumentParser(description=__doc__, ...)`, or `epilog=__doc__`
  org-access     has `Org access: none.`, `reads.`, `writes.` or `deletes.` once in its docstring, on a line of
                 its own; what else there is to say goes on the next line. Anything else is refused, two such
                 lines too, and then a script with `--target-org` has to meet the two rules for one that deletes.
                 The word agrees with the `--target-org` option, and the last two with `writes_org` in the
                 skill's metadata
  exit-codes     has a line in its docstring that starts with "Exit" or "Exits". The first such line and the
                 lines below it, up to the first blank line, name at least 0 and 2, as numbers
  preview        has `--dry-run`, `--preview`, `--confirm` or `--execute`, if it writes or deletes
  destructive    if it deletes: the skill has `destructive: "true"`, and its DO NOT section names the script

A file that breaks a rule on purpose, or did when it came into the skill, has a line in EXCEPTIONS with the
reason. A line that is no longer needed is a finding too.

What this does not check, and a reviewer has to:

- The lint checks that the access word is present and consistent with the options and the metadata, not that it
  is true; whether a script that says "reads" really only reads is the reviewer's to find out.
- Whether a script reads a file outside its skill, and where it writes its files. The reviewer checks both by
  the run that the contract requires in every PR that moves a script: from the skill's folder copied out
  alone, started from an empty folder, and the PR says where every file landed.
- An option defined by anything but a direct `add_argument` call: one that a helper adds,
  `getattr(p, "add_argument")("--org")`, `add_option("--org")` of `optparse`, a `dest` inside `**settings`, or
  `--org` read from `sys.argv` by hand.
- Whether a package that `python -m` starts finds its helpers; scripts that are not Python.

What a script may import is the job of `sync_skill_copies.py`, and `scripts.<helper>` that of
`check_helper_imports.py`.

Exit 0 when clean, 1 on any finding, 2 when it cannot run: a script that does not parse, a symbolic link, or,
for a script that writes, deletes or may delete, a SKILL.md whose metadata cannot be read. A script may delete
when it has `--target-org` and no valid access line.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from generate_skill_manifest import _content_lines, skill_metadata
from sync_skill_copies import SHARED, CopyError, files_in, imported, parsed, script_folders

REPO = Path(__file__).resolve().parents[2]
#: (file, rule): why the file may break it, and what takes the line out. The scripts below were in their skills
#: before the contract. A follow-up change that brings them up to it removes every line; each says how.
EXCEPTIONS = {
    ("skills/implementation-planning/scripts/ledger.py", "exit-codes"):
        "ends with 1 for bad input too; that becomes 2, and the docstring lists the codes",
    ("skills/implementation-planning/scripts/ledger.py", "org-access"): "no line yet; the docstring gets it",
    ("skills/implementation-planning/scripts/org_truth.py", "help"):
        "--help prints the first line only; it will print the whole docstring",
    ("skills/implementation-planning/scripts/org_truth.py", "org-access"): "no line yet; the docstring gets it",
    ("skills/implementation-planning/scripts/org_truth.py", "preview"): "only reads; the access line will say so",
    ("skills/implementation-planning/scripts/org_truth.py", "destructive"): "only reads; the access line will say so",
    ("skills/setup-tiers/scripts/detect_doors.py", "help"): "has no parser; it gets one that takes no arguments",
    ("skills/setup-tiers/scripts/detect_doors.py", "exit-codes"):
        "exits 0 for an unknown argument too; the parser makes that 2, and the docstring lists the codes",
    ("skills/setup-tiers/scripts/detect_doors.py", "org-access"): "no line yet; the docstring gets it",
}
NO_EXCEPTION = {"org-option"}
PATH_LINES = [ast.dump(line) for line in ast.parse(
    'HERE = Path(__file__).resolve().parent\nsys.path[:0] = [str(HERE), str(HERE / "_shared")]\n').body]
TOKEN_OPTION = re.compile(r"-+(.*[-_])?(\w*token|session[-_]?(id)?|sid)", re.I)
PREVIEW = {"--dry-run", "--preview", "--confirm", "--execute"}
ACCESS = re.compile(r"^[ \t]*Org access: (none|reads|writes|deletes)\.?[ \t]*$", re.M)


def called(node):
    """The last part of the name a call uses: `open` for `open()` and for `path.open()`."""
    return getattr(node.func, "attr", getattr(node.func, "id", ""))


def text(node):
    """The value of a plain string in the source, else None."""
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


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
    if (access == "none") == ("--target-org" in options):
        yield "org-access", (f"the docstring says `Org access: {access}`, and the script has "
                             f"{'a' if access == 'none' else 'no'} --target-org option")
    if access in ("none", "reads"):
        return
    if not PREVIEW & set(options):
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
                                  f"name {path.name} in the DO NOT section")


def file_findings(path, tree, skill, own, helpers, imports):
    """(rule, message) for each rule the file breaks."""
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    defined = [n for n in calls if called(n) == "add_argument"]
    options = [text(arg) for n in defined for arg in n.args]
    dests = [text(k.value) for n in defined for k in n.keywords if k.arg == "dest"]
    names = options + [dest and "--" + dest for dest in dests]
    if any((name or "").startswith("--org") for name in names):
        yield "org-option", ("it has an option or a dest that begins with org; the org option is --target-org. "
                             "Rename it and change every caller")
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
            yield "main", ('it has no `if __name__ == "__main__":` block, and no other file of its skill imports it; '
                           "a skill's tests go in its tests/ folder")
    if main or path.name == "__main__.py" or any(called(n).endswith("ArgumentParser") for n in calls):
        yield from script_findings(path, tree, options, skill / "SKILL.md")


def findings(root, exceptions):
    """(number of files, one line of text per finding)."""
    helpers = {p.stem for p in (root / "scripts").glob("*.py")}
    count, used, out = 0, set(), []
    for scripts in script_folders(root):
        own = [p for p in files_in(scripts) if p.suffix == ".py" and p.relative_to(scripts).parts[0] != SHARED]
        trees = {p: parsed(p) for p in own}
        imports = {p: set(imported(tree)) for p, tree in trees.items()}
        count += len(own)
        for path, tree in trees.items():
            rel = path.relative_to(root).as_posix()
            for rule, message in file_findings(path, tree, scripts.parent, own, helpers, imports):
                if (rel, rule) in exceptions and rule not in NO_EXCEPTION:
                    used.add((rel, rule))
                else:
                    out.append(f"{rel}: {rule}: {message}")
    out += [f"{rel}: {rule}: its line in EXCEPTIONS is not needed or not allowed; remove it"
            for rel, rule in sorted(set(exceptions) - used)]
    return count, out


def main(argv, root=REPO, exceptions=None):
    if argv:
        print("usage: check_script_contract.py", file=sys.stderr)
        return 2
    try:
        count, problems = findings(Path(root).resolve(), EXCEPTIONS if exceptions is None else exceptions)
    except (CopyError, OSError) as exc:
        print(f"check_script_contract: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    print(f"check_script_contract: {count} file(s), {len(problems)} finding(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
