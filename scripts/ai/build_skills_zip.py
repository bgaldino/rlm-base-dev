#!/usr/bin/env python3
"""Build the skills zip: one folder per skill, taken from `skills/`, plus the license.

A person who will not clone the repo unzips it into a personal skills folder. The file list
comes from git and is limited to files git tracks (committed or staged), so an ignored or
untracked file never ships and a CI run and a workstation build the same zip. Entries are sorted
and carry a fixed timestamp, and the executable bit comes from git's recorded mode (100755 or
100644), not from the file system, so two builds of one tree give the same bytes for the same
Python and zlib. Only when git gives no mode for a file does the build fall back to the file's
own executable bit on disk.

A symlink among the skill files stops the build: an unzip without symlink support (Windows,
some sandboxes) must still get real files. The check reads git's listing of tracked and
untracked, non-ignored files, so an untracked, non-ignored symlink under `skills/` also
stops a local build, on purpose, even though it would not ship: it would be committed next. A
file git lists that is missing from disk, or replaced by a folder, stops it too, since the zip
would silently leave it out. Nothing is written when the build stops.

A tracked file that would ship and is Python bytecode, by its name (`.pyc`) or because it is in a
`__pycache__` folder, stops the build. The rule reads the path only. An ignored local cache is not
tracked, so it does not ship and is no problem. check_skill_packaging.py applies the same rule to
every tracked file of the repository, which is what a plugin install copies.

The archive also carries the repository's `LICENSE.txt` (and `NOTICE`, if the repository has
one) at its root, beside the skill folders, because Apache-2.0 section 4(a) requires giving every
recipient a copy. A missing, untracked or symlinked license file stops the build.

A symlink anywhere on the way to a listed file stops the build too: a tracked skill folder
replaced by a link still lists its children with regular-file modes, and reading them would
leave the skill tree.

Usage: python scripts/ai/build_skills_zip.py --out <dir> --version <version>
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import generate_skill_manifest as gen  # noqa: E402

_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
_STAMP = (1980, 1, 1, 0, 0, 0)
LICENSE_FILE = "LICENSE.txt"
NOTICE_FILE = "NOTICE"


def bytecode_reason(rel: str):
    """Why `rel`, a path as git lists it, is Python bytecode or part of its cache; None when it is neither."""
    *folders, name = rel.split("/")
    if "__pycache__" in folders:
        return "is in a __pycache__ folder"
    return "is Python bytecode (.pyc)" if name.endswith(".pyc") else None


def refuse_links_and_gaps(root: Path) -> None:
    """Stop on any symlink, submodule entry, missing file or non-file entry in the skill tree.

    `_listed_files` keeps only entries that are files once links are followed, so a link to a
    folder, a dangling link, a symlinked skill folder or a listed file replaced by a folder never
    reaches it and would drop out of the zip unnoticed. Read git's own list.
    The working tree alone is not enough: with `core.symlinks=false` git checks a tracked
    symlink out as an ordinary file holding the link's target, so `is_symlink()` is false and
    the target string would ship as a file. The index mode decides too: `120000` is a symlink,
    `160000` a submodule entry. Untracked files are covered by the on-disk checks.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
             "--exclude-standard", "--", gen.SKILLS_DIR],
            capture_output=True, text=True, env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"cannot list {gen.SKILLS_DIR} with git: {exc}") from exc
    modes = _tracked_files(root)
    for rel in sorted(r for r in out.split("\0") if r):
        mode = modes.get(rel)
        if mode == "120000":
            raise ValueError(f"{rel}: git tracks it as a symlink (mode 120000); "
                             "the zip holds real files only")
        if mode == "160000":
            raise ValueError(f"{rel} is a git submodule entry (mode 160000); "
                             "the zip holds real files only")
        _refuse_linked_path(root, rel)
        if not (root / rel).exists():
            raise ValueError(f"{rel} is listed by git but missing from disk")
        if not (root / rel).is_file():
            raise ValueError(f"{rel} is listed by git but is not a file on disk (a folder?); "
                             "the zip would leave it out")


def _refuse_linked_path(root: Path, rel: str) -> None:
    """Refuse a symlink at any step from the repository root down to `rel`, the file included."""
    parts = Path(rel).parts
    for depth in range(1, len(parts) + 1):
        step = Path(*parts[:depth]).as_posix()
        if (root / step).is_symlink():
            what = "" if depth == len(parts) else f" ({rel} is under it)"
            raise ValueError(f"{step} is a symlink{what}; the zip holds real files only")


def _tracked_at_root(root: Path, name: str):
    """Git's mode for a top-level file `name` when git tracks it, else None."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z", "--", name],
                             capture_output=True, text=True, env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"cannot list {name} with git: {exc}") from exc
    for entry in out.split("\0"):
        meta, _, rel = entry.partition("\t")
        if rel == name and meta.split():
            return meta.split()[0]
    return None


def license_files(root: Path) -> list:
    """The top-level files that go in the zip beside the skill folders: LICENSE.txt (required)
    and NOTICE (only if the repository has one), each a tracked regular file with a mode."""
    found = []
    for name, required in ((LICENSE_FILE, True), (NOTICE_FILE, False)):
        path = root / name
        mode = _tracked_at_root(root, name)
        if mode is None:
            if required:
                raise ValueError(f"{name} is missing or not tracked by git; the zip must carry "
                                 "the license (Apache-2.0 section 4(a))")
            if path.exists() or path.is_symlink():
                raise ValueError(f"{name} exists but git does not track it; track it or remove it")
            continue
        if mode in ("120000", "160000") or path.is_symlink():
            raise ValueError(f"{name} is a symlink or submodule entry; the zip holds real files only")
        if not path.is_file():
            raise ValueError(f"{name} is listed by git but missing from disk")
        found.append((name, mode))
    return found


def _tracked_files(root: Path) -> dict:
    """Map each path under the skill tree that git tracks (committed or staged) to its git
    file mode ("100755", "100644", ...), or to None when git printed no mode. Untracked paths
    are left out."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z", "--",
                              gen.SKILLS_DIR],
                             capture_output=True, text=True, env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"cannot list {gen.SKILLS_DIR} with git: {exc}") from exc
    modes = {}
    for entry in out.split("\0"):
        if not entry:
            continue
        meta, _, rel = entry.partition("\t")
        fields = meta.split()
        modes[rel] = fields[0] if fields and fields[0].isdigit() else None
    return modes


def _is_executable(root: Path, rel: str, mode) -> bool:
    """The git mode decides; only a missing mode falls back to the file's own bit on disk."""
    if mode is not None:
        return mode == "100755"
    return os.access(root / rel, os.X_OK)


def build(root: Path, out_dir: Path, version: str) -> Path:
    """Write `rlm-base-skills-<version>.zip` into out_dir and return its path."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"version {version!r} is not usable in a file name")
    try:
        listed = gen._listed_files(root)
        if listed is None:
            raise ValueError(f"{root} is not a git checkout; the skill list comes from git")
        refuse_links_and_gaps(root)
        extras = license_files(root)
        modes = _tracked_files(root)
    except UnicodeDecodeError as exc:
        # git prints file names as raw bytes; one that is not UTF-8 cannot be a zip entry name
        # that unzips the same everywhere, so stop rather than ship or guess it.
        raise ValueError(f"git lists a file name that is not valid UTF-8 ({exc.reason} at byte "
                         f"{exc.start}); rename or remove it, the zip holds UTF-8 names only") from exc
    listed = listed & set(modes)
    ids = set(gen._skill_ids(root, listed))
    prefix = gen.SKILLS_DIR + "/"
    files = sorted(rel for rel in listed
                   if rel.startswith(prefix) and rel[len(prefix):].split("/")[0] in ids)
    for rel in files:
        reason = bytecode_reason(rel)
        if reason:
            raise ValueError(f"{rel} {reason}; the zip holds none, so remove it from git")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"rlm-base-skills-{version}.zip"
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel in files:
                src = root / rel
                info = zipfile.ZipInfo(rel[len(prefix):], _STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                executable = _is_executable(root, rel, modes.get(rel))
                info.external_attr = (0o100755 if executable else 0o100644) << 16
                zf.writestr(info, src.read_bytes())
            for name, mode in extras:
                info = zipfile.ZipInfo(name, _STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (0o100755 if mode == "100755" else 0o100644) << 16
                zf.writestr(info, (root / name).read_bytes())
        os.chmod(tmp, 0o644)  # mkstemp makes it private; a release asset is not
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, type=Path, help="folder to write the zip into")
    parser.add_argument("--version", required=True, help="version for the file name")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        print(build(args.root, args.out, args.version))
    except ValueError as exc:
        print(f"build_skills_zip: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
