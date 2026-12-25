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
Data has no room for a comment and is copied as it is. Every file in `_shared/` is a copy.

The script finds its helpers with these two lines before its other imports:

    HERE = Path(__file__).resolve().parent
    sys.path[:0] = [str(HERE), str(HERE / "_shared")]

Reported, one line each: MISSING, DIFFERS (the copy or its source was edited) and NOT NEEDED (nothing
asks for it any more). Without `--check` the first two are written and a NOT NEEDED file is deleted if it
starts with the generated line. One that does not may be somebody's own work, so it stays and the run
exits 1.

Not seen: a helper imported by a name built at run time or named in a string
(`importlib.import_module("sf_errors")`).

Exit 0 when the copies match or were written, 1 when `--check` finds a difference or a file is left for a
person to remove, 2 when it cannot run: a script that does not parse, a skill or source that is not
there, a copy that would replace a file somebody wrote.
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
COMMENT = {".py": "#", ".apex": "//"}
MARK = "GENERATED COPY of "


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
        first, newline, rest = data.partition(b"\n")
        return first + (newline or b"\n") + line + rest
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
    return sorted(p for p in folder.rglob("*") if (p.is_file() or p.is_symlink())
                  and not any(part == "__pycache__" or part.startswith(".")
                              for part in p.relative_to(folder).parts))


def skill_script_folders(root):
    """{skill name: its scripts/ folder}, whether or not that folder exists yet."""
    folders = {}
    for skill in sorted(p for p in (root / "skills").iterdir() if p.is_dir()):
        scripts = skill / "scripts"
        for folder in (skill, scripts, scripts / SHARED):
            if folder.is_symlink():  # writing through one could change the source itself
                raise CopyError(f"{folder.relative_to(root)} is a symbolic link; use a real folder")
        folders[skill.name] = scripts
    return folders


def expected(root, whole_files):
    """{path of a copy: its bytes} for every copy the skills need."""
    helpers = {p.stem for p in (root / "scripts").glob("*.py")} - {"__init__"}
    folders = skill_script_folders(root)
    for source, skills in whole_files.items():
        for name in skills:
            if name not in folders:
                raise CopyError(f"WHOLE_FILES names the skill {name}, which does not exist")
    want = {}
    for skill, scripts in folders.items():
        sources = [source for source, skills in whole_files.items() if skill in skills]
        todo = [root / source for source in sources if source.endswith(".py")]
        copied = {path.stem for path in todo}
        own = [p for p in files_in(scripts) if p.relative_to(scripts).parts[0] != SHARED and not is_marked(p)]
        # What this skill's scripts can import by plain name from their own folder.
        own_names = {Path(p.relative_to(scripts).parts[0]).stem for p in own if p.suffix == ".py"}
        todo += [p for p in own if p.suffix == ".py"]
        needed = set()
        while todo:
            path = todo.pop()
            for name in imported(path):
                if name not in helpers or name in needed or name in copied:
                    continue
                if name in own_names:
                    raise CopyError(f"{path.relative_to(root)} imports {name}, which is both scripts/{name}.py "
                                    f"and a module of the skill {skill}; rename the skill's own")
                needed.add(name)
                todo.append(root / "scripts" / f"{name}.py")
        sources += [f"scripts/{name}.py" for name in sorted(needed)]
        for source in sources:
            name = Path(source).name
            whole = source in whole_files and Path(source).suffix in COMMENT
            target = scripts / name if whole else scripts / SHARED / name
            if target in want:
                raise CopyError(f"two sources of {skill} are named {name}")
            if target.is_dir() or (whole and target.exists() and not is_marked(target)):
                raise CopyError(f"{target.relative_to(root)} is not a generated copy; the copy of {source} "
                                "would replace it")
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
        exists = path.exists() and not path.is_symlink()
        if exists and path.read_bytes() == data:
            continue
        lines.append(f"{'DIFFERS' if exists else 'MISSING'} {path.relative_to(root)}")
        if check:
            left += 1
            continue
        path.unlink(missing_ok=True)  # a symbolic link would carry the write to another file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for path in sorted(set(present(root)) - set(want)):
        line = f"NOT NEEDED {path.relative_to(root)}"
        if check:
            left += 1
        elif is_marked(path):
            path.unlink()
        else:
            left += 1
            line += " (it has no generated line, so it was not deleted; remove it yourself)"
        lines.append(line)
    return len(want), lines, left


def main(argv=None, root=REPO, whole_files=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 when a copy is out of date")
    args = parser.parse_args(argv)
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
