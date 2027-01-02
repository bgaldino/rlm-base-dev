#!/usr/bin/env python3
"""Write the generated helper copies inside skill folders, or with `--check` compare them.

    python scripts/ai/sync_skill_copies.py            # write what is missing or out of date
    python scripts/ai/sync_skill_copies.py --check    # change nothing; the gate runs this

A skill can be installed without the rest of the repository, so a script in `skills/<skill>/scripts/`
cannot import a module from `scripts/`. It gets a copy instead. For each skill this reads the imports of
every `.py` file under its `scripts/` folder. Each helper, a module directly under the repository's
`scripts/`, that one of them imports by plain name (`from sf_errors import ...`), and each one that helper
imports in turn, is copied to `skills/<skill>/scripts/_shared/`. Nobody keeps a list of those.

LISTED names the few other files that a skill gets there: a tool whose command the skill's text gives, and the
data it reads. A listed tool imports the standard library only, and has a name that no helper, no standard library
module, no package in PACKAGES and no module directly in the skill's `scripts/` has. A listed path is that of a regular file outside `skills/`,
written plainly from the repository root. Two copies in one skill never differ in letter case only.

A copy of a Python file starts with a line that names its source (after a `#!` line, if there is one). A data file
is copied byte for byte, and whatever stands in its place is overwritten. Only copies belong in `_shared/`. Hidden
files are not looked at, except that a hidden symbolic link stops the run like any other.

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
imports it any more, or it is off the list). Without `--check` the first two are written, and a NOT NEEDED
file is deleted if it starts with the generated line, even if somebody edited it. One that does not may be
somebody's own work, so it stays and the run exits 1; so does a data file that is off the list. For the same
reason a Python file without that line is never replaced.

Not seen: an import by a name built at run time or named in a string
(`importlib.import_module("sf_errors")`), and a relative import (`from .x import y`).

Exit 0 when the copies match or were written, 1 when `--check` finds a difference or a file is left for a
person to remove, 2 when it cannot run: a script that does not parse, an import, a link, a file or a
listed path that is refused above, an import that could mean both a helper and the skill's own module, a standard library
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
PACKAGES = frozenset({"docx", "requests", "selenium", "yaml"})
#: Files that a skill gets because its text gives their command: {skill: (path of the source, ...)}.
LISTED = {
    "revenue-cloud-data-model": (
        "scripts/ai/query_erd.py", "docs/erds/erd-data.json", "docs/erds/contracts-erd-data.json"),
    "usage-consumption": (
        "scripts/apex/clearUsageData.apex", "scripts/apex/consumeUsageProfile.apex",
        "scripts/apex/validateRatedUsage.apex"),
}
MARK = b"# GENERATED COPY of "
FLOOR = (3, 10)  # sys.stdlib_module_names


class CopyError(Exception):
    """The copies cannot be worked out or written safely."""


def rendered(source, root):
    """The bytes of the copy of the Python file at `source`: its own, with the generated line."""
    data = source.read_bytes()
    line = MARK + (f"{source.relative_to(root).as_posix()}. Do not edit: change the source and run "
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


def listed_source(root, name):
    """The file at `name`, a plain path from the repository root."""
    path = root / name
    parts = name.split("/")
    if not all(parts) or any(part.startswith(".") for part in parts) or parts[0] == "skills":
        raise CopyError(f"LISTED has {name}; name a file outside skills/ by its plain path from the repository root")
    if any(folder.is_symlink() for folder in (path, *path.parents[:len(parts) - 1])) or not path.is_file():
        raise CopyError(f"LISTED has {name}, which is not a regular file")
    return path


def listed_copies(root, scripts, helpers, own_modules):
    """{path of a copy: its bytes} for the files that LISTED gives the skill."""
    want = {}
    for name in LISTED.get(scripts.parent.name, ()):
        source = listed_source(root, name)
        copy = scripts / SHARED / source.name
        if copy in want:
            raise CopyError(f"LISTED gives the skill {scripts.parent.name} two files named {source.name}")
        if source.suffix != ".py":
            want[copy] = source.read_bytes()
            continue
        if source.parent == root / "scripts":
            raise CopyError(f"LISTED has {name}, which is a helper; a script gets it by its import")
        # Python looks in _shared/ and in scripts/, so one of the two modules would hide the other.
        for kind, names in (("a helper", helpers), ("a standard library module", sys.stdlib_module_names),
                            ("an installed package", PACKAGES),
                            ("the skill's own module", {p.stem for p in own_modules if p.parent == scripts})):
            if source.stem in names:
                raise CopyError(f"{name} has the name of {kind}; rename it")
        tree = parsed(source)
        if any(isinstance(node, ast.ImportFrom) and node.level for node in ast.walk(tree)):
            raise CopyError(f"{name} has a relative import, which its copy in _shared/ cannot resolve")
        for module in imported(tree):
            if module not in sys.stdlib_module_names:
                raise CopyError(f"{name} imports {module}; a listed tool may import the standard library only")
        want[copy] = rendered(source, root)
    return want


def expected(root, folders):
    """{path of a copy: its bytes} for every copy the skills need."""
    helpers = {p.stem: p for p in (root / "scripts").glob("*.py")}
    want = {}
    if wrong := set(LISTED) - {scripts.parent.name for scripts in folders if (scripts.parent / "SKILL.md").is_file()}:
        raise CopyError(f"LISTED has a name that is no skill: {', '.join(sorted(wrong))}")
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
        copies = {scripts / SHARED / f"{name}.py": rendered(helpers[name], root) for name in needed}
        copies.update(listed_copies(root, scripts, helpers, own_modules))
        spelled = {}
        for copy in copies:
            if copy.is_dir():
                raise CopyError(f"{copy.relative_to(root)} is a folder where a copy belongs; move or remove it")
            if copy.suffix == ".py" and copy.exists() and not is_marked(copy):
                raise CopyError(f"{copy.relative_to(root)} has no generated line, so the generated copy "
                                "does not replace it; move or remove it")
            if other := spelled.get(copy.name.lower()):
                raise CopyError(f"the skill {scripts.parent.name} would get {other} and {copy.name}, which differ in "
                                "letter case only; rename one")
            spelled[copy.name.lower()] = copy.name
        want.update(copies)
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
