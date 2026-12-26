#!/usr/bin/env python3
"""Write the generated helper copies inside skill folders, or with `--check` compare them.

    python scripts/ai/sync_skill_copies.py            # write what is missing or out of date
    python scripts/ai/sync_skill_copies.py --check    # change nothing; the gate runs this

A skill can be installed without the rest of the repository, so a script in `skills/<skill>/scripts/`
cannot import a module from `scripts/`. It gets a copy instead. For each skill this reads the imports of
every `.py` file under its `scripts/` folder. Each helper, a module directly under the repository's
`scripts/`, that one of them imports by plain name (`from sf_errors import ...`), and each one that helper
imports in turn, is copied to `skills/<skill>/scripts/_shared/`. Nobody keeps a list.

A copy starts with a line that names its source (after a `#!` line, if there is one). Only copies belong
in `_shared/`. Hidden files are not looked at, except that a hidden symbolic link stops the run like any
other.

A script directly in `scripts/` finds its helpers with these two lines before its other imports:

    HERE = Path(__file__).resolve().parent
    sys.path[:0] = [str(HERE), str(HERE / "_shared")]

This tool does not check that a script has them; `check_script_contract.py` does. The import itself has to leave no
bytecode in the skill: skills/skill-authoring/references/structure.md, "The script contract", has the lines for that.

Every import in a skill's scripts, and in the helpers copied for them, must be one the skill has when it
is installed alone: the standard library, the skill's own module, a helper, or a package named in
PACKAGES. Anything else stops the run, such as a helper that was renamed, or `scripts.<folder>`. A name is
the skill's own module when the skill has a `.py` file of that name, or a folder of that name with a `.py`
file somewhere in it.

A symbolic link directly in `skills/`, in place of a skill's `scripts/`, or anywhere below that folder
stops the run, broken or not, tracked or not. So does a `scripts` or `_shared` that is not a folder.

Reported, one line each: MISSING, DIFFERS (the copy or its source was edited) and NOT NEEDED (nothing
imports it any more). Without `--check` the first two are written, and a NOT NEEDED file is deleted if it
starts with the generated line, even if somebody edited it. One that does not may be somebody's own work,
so it stays and the run exits 1. For the same reason a file without that line is never replaced.

Not seen: an import by a name built at run time or named in a string
(`importlib.import_module("sf_errors")`), and a relative import (`from .x import y`).

Exit 0 when the copies match or were written, 1 when `--check` finds a difference or a file is left for a
person to remove, 2 when it cannot run: a script that does not parse, an import, a link or a file that is
refused above, an import that could mean both a helper and the skill's own module, a standard library
module or a package named in PACKAGES, a copy that would replace a file somebody wrote, a Python older than
3.10. A refusal writes nothing. If the operating system refuses a read or a write, the exit is also 2, and
copies written before it stay.
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SHARED = "_shared"
#: Installed packages a skill's scripts may import. The skill says that it needs them.
PACKAGES = frozenset({"requests"})
MARK = b"# GENERATED COPY of "
FLOOR = (3, 10)  # sys.stdlib_module_names


class CopyError(Exception):
    """The copies cannot be worked out or written safely."""


def rendered(source):
    """The bytes of the copy of the helper at `source`: its own, with the generated line."""
    data = source.read_bytes()
    line = MARK + (f"scripts/{source.name}. Do not edit: change the source and run "
                   "scripts/ai/sync_skill_copies.py.\n").encode()
    if data.startswith(b"#!"):
        first, _, rest = data.partition(b"\n")
        return first + b"\n" + line + rest
    return line + data


def is_marked(path):
    """True when the file starts with the generated line, alone or after a `#!` line."""
    lines = path.read_bytes().split(b"\n", 2)
    line = lines[1] if lines[0].startswith(b"#!") and len(lines) > 1 else lines[0]
    return line.startswith(MARK)


def parsed(path):
    """The syntax tree of a Python file."""
    try:
        return ast.parse(path.read_bytes(), filename=str(path))
    except (SyntaxError, ValueError) as exc:
        raise CopyError(f"cannot read {path}: {exc}") from None


def imported(tree):
    """The top-level names imported anywhere in `tree`, relative imports left out."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            yield node.module.split(".")[0]


def files_in(folder):
    """Every file below `folder`, without Python's caches and hidden files such as .DS_Store."""
    return sorted(p for p in folder.rglob("*") if p.is_file()
                  and not any(part == "__pycache__" or part.startswith(".")
                              for part in p.relative_to(folder).parts))


def script_folders(root):
    """The `scripts/` folder of each skill, whether or not it exists yet."""
    folders = []
    for skill in sorted((root / "skills").iterdir()):
        scripts = skill / "scripts"
        for path in (skill, scripts, *sorted(scripts.rglob("*"))):
            if path.is_symlink():  # writing through one could change the source itself
                raise CopyError(f"{path.relative_to(root)} is a symbolic link; use a real file or folder")
        for path in (scripts, scripts / SHARED):
            if path.exists() and not path.is_dir():
                raise CopyError(f"{path.relative_to(root)} is not a folder; move or remove it")
        folders.append(scripts)
    return folders


def expected(root, folders):
    """{path of a copy: its bytes} for every copy the skills need."""
    helpers = {p.stem: p for p in (root / "scripts").glob("*.py")}
    want = {}
    for scripts in folders:
        own = {p for p in files_in(scripts) if p.suffix == ".py" and p.relative_to(scripts).parts[0] != SHARED}
        own_modules = own | {folder for p in own for folder in p.parents}
        todo = sorted(own)
        needed = set()
        while todo:
            path = todo.pop()
            for name in imported(parsed(path)):
                # A script finds modules in scripts/, and in its own folder when it is run by path.
                places = [folder / tail for folder in (scripts, path.parent) for tail in (f"{name}.py", name)]
                if any(place in own_modules for place in places):
                    if name in helpers:
                        raise CopyError(f"{path.relative_to(root)} imports {name}, which is both scripts/{name}.py "
                                        f"and a module of the skill {scripts.parent.name}; rename the skill's own")
                elif name in helpers:
                    if name in sys.stdlib_module_names or name in PACKAGES:  # the copy would hide it
                        kind = "an installed package" if name in PACKAGES else "a standard library module"
                        raise CopyError(f"{path.relative_to(root)} imports {name}, which is both scripts/{name}.py and "
                                        f"{kind}; rename the helper")
                    if name not in needed:
                        needed.add(name)
                        todo.append(helpers[name])
                elif name not in sys.stdlib_module_names and name not in PACKAGES:
                    raise CopyError(f"{path.relative_to(root)} imports {name}, which the skill {scripts.parent.name} "
                                    "would not have when installed alone. Make it a helper directly under scripts/ or "
                                    "the skill's own module, or add an installed package to PACKAGES")
        for name in needed:
            copy = scripts / SHARED / f"{name}.py"
            if copy.exists() and not is_marked(copy):
                raise CopyError(f"{copy.relative_to(root)} has no generated line, so the copy of scripts/{name}.py "
                                "does not replace it; move or remove it")
            want[copy] = rendered(helpers[name])
    return want


def sync(root, check):
    """Compare, and unless `check` also write. Returns (number of copies, report lines, how many of
    them still need a person or a run without `--check`)."""
    folders = script_folders(root)
    want = expected(root, folders)
    lines, left = [], 0
    for path, data in sorted(want.items()):
        exists = path.exists()
        if exists and path.read_bytes() == data:
            continue
        lines.append(f"{'DIFFERS' if exists else 'MISSING'} {path.relative_to(root)}")
        if check:
            left += 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for path in sorted({p for scripts in folders for p in files_in(scripts / SHARED)} - set(want)):
        line, marked = f"NOT NEEDED {path.relative_to(root)}", is_marked(path)
        if not marked:
            line += " (it has no generated line, so a run does not delete it; remove it yourself)"
        elif check:
            line += " (a run deletes it, even if somebody edited it; scripts/ai/README.md says how to keep it)"
        lines.append(line)
        if check or not marked:
            left += 1
        else:
            path.unlink()
    return len(want), lines, left


def main(argv=None, root=REPO):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 when a copy is out of date")
    args = parser.parse_args(argv)
    if sys.version_info < FLOOR:
        print(f"sync_skill_copies: needs Python {FLOOR[0]}.{FLOOR[1]} or later", file=sys.stderr)
        return 2
    try:
        count, lines, left = sync(Path(root).resolve(), args.check)
    except (CopyError, OSError) as exc:
        print(f"sync_skill_copies: {exc}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    if left:
        print(f"sync_skill_copies: {left} file(s) to put right" +
              ("; run python scripts/ai/sync_skill_copies.py and commit the result" if args.check else ""))
        return 1
    print(f"sync_skill_copies: {count} copies " + ("match" if args.check else f"in place, {len(lines)} changed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
