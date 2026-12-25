#!/usr/bin/env python3
"""Write the generated copies inside skill folders, or with `--check` compare them.

    python scripts/ai/sync_skill_copies.py            # write what is missing or out of date
    python scripts/ai/sync_skill_copies.py --check    # change nothing; the gate runs this

A skill can be installed without the rest of the repository, so a script in `skills/<skill>/scripts/`
cannot import a module from `scripts/`. It gets a copy instead:

- **Helper copies.** For each skill this reads the imports of every `.py` file under its `scripts/`
  folder. Each module directly under the repository's `scripts/` that one of them imports by plain name
  (`from sf_errors import ...`), and each one that module imports in turn, is copied to
  `skills/<skill>/scripts/_shared/`. Nobody keeps a list.
- **Whole files.** WHOLE_FILES names the other files a skill needs: a tool whose source stays at the
  top level, an Apex script, or the data a tool reads. A `.py` or `.apex` file is copied to the skill's
  `scripts/`, and the helpers a `.py` file imports come with it. Any other file is data and goes to
  `_shared/`.

A `.py` or `.apex` copy starts with a line that names its source (after a `#!` line, if there is one).
Data has no room for a comment and is copied as it is. Only copies belong in `_shared/`; hidden files are
not looked at. A copy does not keep the source's executable bit: run it with `python3`.

A script directly in `scripts/` finds its helpers with these two lines before its other imports:

    HERE = Path(__file__).resolve().parent
    sys.path[:0] = [str(HERE), str(HERE / "_shared")]

Every import in a skill's scripts, and in what is copied, must be one the skill has when it is installed
alone: the standard library, the skill's own module, a helper, or a package named in PACKAGES. Anything
else stops the run, such as a helper that was renamed, or `scripts.<folder>`. So do three shapes that no
skill needs yet:

- a listed `.py` file that something imports: a listed file is a tool, not a module;
- a listed tool that imports a name which a file or folder beside it also has, unless the tool is
  directly under `scripts/`, where the files beside it are the helpers;
- a symbolic link anywhere under a skill's `scripts/` folder, or in place of the skill or that folder.

Reported, one line each: MISSING, DIFFERS (the copy or its source was edited) and NOT NEEDED (nothing
asks for it any more). Without `--check` the first two are written and a NOT NEEDED file is deleted if it
starts with the generated line, even if somebody edited it. One that does not may be somebody's own work,
so it stays and the run exits 1. For the same reason a `.py` or `.apex` file without that line is never
replaced. In a data file the line does not count: one in `_shared/` with the name of a copy the skill
needs is replaced, and any other is NOT NEEDED and stays, also when it is a copy that was taken off the
list.

Not seen: an import by a name built at run time or named in a string
(`importlib.import_module("sf_errors")`), and a relative import (`from .x import y`).

Exit 0 when the copies match or were written, 1 when `--check` finds a difference or a file is left for a
person to remove, 2 when it cannot run: a script that does not parse, a skill or source that is not
there, an import the skill would not have or that could mean two files, a listed `.py` file with the name
of another helper, one of the three shapes above, a copy that would replace a script somebody wrote, a
Python older than 3.10.
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SHARED = "_shared"
#: Source file -> the skills that get a copy.
WHOLE_FILES: dict[str, tuple[str, ...]] = {}
#: Installed packages a skill's scripts may import. The skill says that it needs them.
PACKAGES = frozenset({"requests"})
COMMENT = {".py": "#", ".apex": "//"}
MARK = "GENERATED COPY of "
FLOOR = (3, 10)  # sys.stdlib_module_names


class CopyError(Exception):
    """The copies cannot be worked out or written safely."""


def rendered(root, source):
    """The bytes of the copy of `source`: its own bytes, with the generated line when it can hold one."""
    data = (root / source).read_bytes()
    comment = COMMENT.get(Path(source).suffix)
    if comment is None:
        return data
    line = (f"{comment} {MARK}{source}. Do not edit: change the source and run "
            "scripts/ai/sync_skill_copies.py.\n").encode()
    if data.startswith(b"#!"):
        first, _, rest = data.partition(b"\n")
        return first + b"\n" + line + rest
    return line + data


def is_marked(path):
    """True when the file starts with the generated line, alone or after a `#!` line."""
    comment = COMMENT.get(path.suffix)
    if comment is None:
        return False
    lines = path.read_bytes().split(b"\n", 2)
    line = lines[1] if lines[0].startswith(b"#!") and len(lines) > 1 else lines[0]
    return line.startswith(f"{comment} {MARK}".encode())


def imported(path):
    """The top-level names a Python file imports, relative imports left out."""
    try:
        tree = ast.parse(path.read_bytes(), filename=str(path))
    except (SyntaxError, ValueError) as exc:
        raise CopyError(f"cannot read the imports of {path}: {exc}") from None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            yield node.module.split(".")[0]


def files_in(folder):
    """Every file below `folder`, without Python's caches and hidden files such as .DS_Store."""
    return sorted(p for p in folder.rglob("*") if p.is_file()
                  and not any(part == "__pycache__" or part.startswith(".")
                              for part in p.relative_to(folder).parts))


def skill_script_folders(root):
    """{skill name: its scripts/ folder}, whether or not that folder exists yet."""
    folders = {}
    for skill in sorted(p for p in (root / "skills").iterdir() if p.is_dir()):
        scripts = skill / "scripts"
        for path in (skill, scripts, *sorted(scripts.rglob("*"))):
            if path.is_symlink():  # writing through one could change the source itself
                raise CopyError(f"{path.relative_to(root)} is a symbolic link; use a real file or folder")
        folders[skill.name] = scripts
    return folders


def expected(root, whole_files):
    """{path of a copy: its bytes} for every copy the skills need."""
    helpers = {p.stem for p in (root / "scripts").glob("*.py")}
    folders = skill_script_folders(root)
    for source, skills in whole_files.items():
        for name in skills:
            if name not in folders:
                raise CopyError(f"WHOLE_FILES names the skill {name}, which does not exist")
    want = {}
    for skill, scripts in folders.items():
        sources = [source for source, skills in whole_files.items() if skill in skills]
        whole = [root / source for source in sources if source.endswith(".py")]
        listed = {path.stem: path.relative_to(root) for path in whole}
        own = {p for p in files_in(scripts) if p.relative_to(scripts).parts[0] != SHARED and not is_marked(p)}
        own_modules = own | {folder for p in own for folder in p.parents}
        for path in whole:
            if path.stem in helpers and path != root / "scripts" / path.name:
                raise CopyError(f"{path.relative_to(root)} is in WHOLE_FILES for {skill} and has the name of "
                                f"scripts/{path.name}; an import could mean either, so rename one")
        todo = whole + sorted(p for p in own if p.suffix == ".py")
        needed = set()
        while todo:
            path = todo.pop()
            for name in imported(path):
                if name in listed:
                    raise CopyError(f"{path.relative_to(root)} imports {name}, but {listed[name]} is in WHOLE_FILES for "
                                    f"{skill}: a listed file is a tool, not a module. A module that a script imports is "
                                    "a helper directly under scripts/ (take it off the list) or the skill's own")
                for beside in (path.parent / f"{name}.py", path.parent / name):
                    if path in whole and path.parent != root / "scripts" and beside.exists():
                        raise CopyError(f"{path.relative_to(root)} imports {name}, and {beside.relative_to(root)} is "
                                        "beside it. A listed tool cannot bring a module from its own folder: make it a "
                                        "helper directly under scripts/, or rename it if the import means another module")
                # A script finds modules in scripts/, and in its own folder when it is run by path.
                places = [folder / tail for folder in (scripts, path.parent) for tail in (f"{name}.py", name)]
                if any(place in own_modules for place in places):
                    if name in helpers:
                        raise CopyError(f"{path.relative_to(root)} imports {name}, which is both scripts/{name}.py "
                                        f"and a module of the skill {skill}; rename the skill's own")
                elif name in helpers:
                    if name not in needed:
                        needed.add(name)
                        todo.append(root / "scripts" / f"{name}.py")
                elif name not in sys.stdlib_module_names and name not in PACKAGES:
                    raise CopyError(f"{path.relative_to(root)} imports {name}, which the skill {skill} would not have "
                                    "when installed alone. Make it a helper directly under scripts/ or the skill's own "
                                    "module, or add an installed package to PACKAGES")
        sources += [f"scripts/{name}.py" for name in sorted(needed)]
        for source in sources:
            name = Path(source).name
            script = Path(source).suffix in COMMENT
            target = scripts / name if script and skill in whole_files.get(source, ()) else scripts / SHARED / name
            if target in want:
                raise CopyError(f"two sources of {skill} are named {name}")
            if script and target.exists() and not is_marked(target):
                raise CopyError(f"{target.relative_to(root)} has no generated line, so the copy of {source} "
                                "does not replace it; move or remove it")
            want[target] = rendered(root, source)
    return want


def present(root):
    """The copies there are now: all of `_shared/`, and any other script that starts with the line."""
    for scripts in skill_script_folders(root).values():
        for path in files_in(scripts):
            if path.relative_to(scripts).parts[0] == SHARED or is_marked(path):
                yield path


def sync(root, check, whole_files):
    """Compare, and unless `check` also write. Returns (number of copies, report lines, how many of
    them still need a person or a run without `--check`)."""
    want = expected(root, whole_files)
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
    for path in sorted(set(present(root)) - set(want)):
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


def main(argv=None, root=REPO, whole_files=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 when a copy is out of date")
    args = parser.parse_args(argv)
    if sys.version_info < FLOOR:
        print(f"sync_skill_copies: needs Python {FLOOR[0]}.{FLOOR[1]} or later", file=sys.stderr)
        return 2
    try:
        count, lines, left = sync(Path(root).resolve(), args.check,
                                  WHOLE_FILES if whole_files is None else whole_files)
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
