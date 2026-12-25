#!/usr/bin/env python3
"""Fail when a file imports a module that sits directly under `scripts/` as `scripts.<name>`.

`scripts/sf_errors.py`, `scripts/soql_literal.py` and the others beside them are shared by scripts,
CCI tasks, the build harness and tests. Python treats `scripts.sf_token` and `sf_token` as two
modules, each with its own `SfTokenError`, so when one process loads both, an `except` in one half
misses an error raised in the other half. CumulusCI runs all of its tasks in one process.

One form is therefore used everywhere, the plain name:

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))   # from tasks/
    from sf_errors import sf_error_detail

Fails on, in any `.py` file Git tracks or would add: `import scripts.<name>`, `from scripts import <name>`,
`from scripts.<name> import ...`, the relative forms that mean the same module
(`from ..<name> import ...` in a package under `scripts/`), and a string that is exactly such a
dotted name (`importlib.import_module("scripts.<name>")`, `mock.patch("scripts.<name>.x")`).
Packages in a folder (`scripts.txn_data_harness`, `scripts.context_service`) are not affected.
<name> is read from the tree, so a new helper is covered from the start.

Does not see: `import scripts` followed by `scripts.<name>.x`, `from scripts import *`, a name built at
run time (an f-string or a concatenation), `importlib.import_module(".<name>", "scripts")`, and code
inside a string (`python -c`). No file here did any of these when the check was added.

Exit 0 when clean, 1 on any finding, 2 when the check cannot run.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOTTED = re.compile(r"scripts\.([A-Za-z_]\w*)(?:\.[A-Za-z_]\w*)*")


def absolute_module(rel, node):
    """The dotted name an `ImportFrom` starts from, with a relative import resolved for `rel`."""
    if not node.level:
        return node.module or ""
    package = rel.split("/")[:-1]
    package = package[: len(package) - (node.level - 1)]
    return ".".join(package + ([node.module] if node.module else []))


def names_in(rel, source, helpers):
    """(line, helper) for each package-form use of a helper in one file's source."""
    found = set()

    def note(line, dotted):
        parts = dotted.split(".")
        if len(parts) > 1 and parts[0] == "scripts" and parts[1] in helpers:
            found.add((line, parts[1]))

    for node in ast.walk(ast.parse(source, filename=rel)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                note(node.lineno, alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = absolute_module(rel, node)
            if module == "scripts":
                for alias in node.names:
                    note(node.lineno, f"scripts.{alias.name}")
            else:
                note(node.lineno, module)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if DOTTED.fullmatch(node.value):
                note(node.lineno, node.value)
    return sorted(found)


def findings(root, paths):
    """One line of text per package-form import among `paths` (relative to `root`)."""
    helpers = {p[len("scripts/"):-len(".py")] for p in paths
               if p.startswith("scripts/") and p.count("/") == 1 and p.endswith(".py")}
    helpers.discard("__init__")
    out = []
    for rel in sorted(p for p in paths if p.endswith(".py")):
        path = Path(root) / rel
        if not path.is_file():
            continue  # deleted in the working tree
        try:
            hits = names_in(rel, path.read_bytes(), helpers)
        except (OSError, SyntaxError, ValueError) as exc:
            out.append(f"{rel}: cannot be read, so its imports were not checked: {exc}")
            continue
        out += [f"{rel}:{line}: uses `scripts.{name}`; import it by its plain name, `{name}`, with "
                "scripts/ on sys.path" for line, name in hits]
    return out


def main(argv):
    if argv:
        print("usage: check_helper_imports.py", file=sys.stderr)
        return 2
    try:
        listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.py"],
                                cwd=REPO, capture_output=True, text=True)
    except OSError as exc:
        print(f"check_helper_imports: cannot run git: {exc}", file=sys.stderr)
        return 2
    if listed.returncode:
        print(f"check_helper_imports: git ls-files failed: {listed.stderr.strip()}", file=sys.stderr)
        return 2
    paths = sorted({p for p in listed.stdout.split("\0") if p})
    if not paths:
        print("check_helper_imports: git lists no Python file, so nothing was checked", file=sys.stderr)
        return 2
    problems = findings(REPO, paths)
    for problem in problems:
        print(problem)
    print(f"check_helper_imports: {len(paths)} file(s), {len(problems)} finding(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
