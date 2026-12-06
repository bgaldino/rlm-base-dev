#!/usr/bin/env python3
"""
generate_skill_manifest.py — regenerate the derived fields of the Foundations skill list.

`.claude/skill-manifest.yml` lists every skill under `foundations.skills`. Part of each
entry can be read off the skill tree, and part is judgement only a person can supply.
This script owns the first part and never touches the second:

  Generated, from `.cursor/skills/<id>/` (the files git tracks or would add, so an
  ignored file never reaches the manifest; a plain directory walk outside a work tree):
    - one entry per skill folder that has a SKILL.md. A folder with no entry gets one,
      appended in id order, with `purpose` taken from its SKILL.md `description` and
      `consumed_by_pmos: []`;
    - `path`, always `.cursor/skills/<id>/SKILL.md`;
    - `sub_skills`: every other `.md` file in the folder, at any depth, except the ones
      the entry lists under `auto_generated_subfiles`. Files already listed keep their
      place; new ones are added in path order; a listed file inside the folder is dropped
      only when it no longer exists or is listed as generated.

  Kept as written (the entry itself is the overlay):
    - `purpose` once an entry has one, `consumed_by_pmos`, `provenance`, `caveats`,
      `tooling`, `governs` and every other field, with their comments (a comment on a
      `sub_skills:` or `path:` line moves with the regenerated line);
    - `sub_skills` items that point outside the skill's folder, such as a shared
      reference under `docs/`: a folder scan cannot find them, so they are kept.

Everything outside `foundations.skills` is left byte-for-byte alone. The script edits
lines rather than reloading and dumping YAML, because a YAML round-trip drops the
manifest's comments and reflows its values. It needs only the standard library.

It refuses rather than guesses. The whole file is left alone, and the line named, when
the skill list strays from the shape it edits: entries at `    - id:`, fields at six
spaces, list items and comments at eight. A comment between entries is the common case.
An entry whose folder is gone, a `sub_skills` list holding a comment, a non-empty
inline list (`[a, b]`; only `[]` is edited) and a new file whose name would need YAML
quoting are reported, and that entry is left for a person. A generated id that YAML
would read as a boolean, number or null (`true`, `123`) is quoted. A new skill whose description is missing, cannot be decoded, or has
both quote kinds gets no entry at all, never a blank purpose, so the problem stays
reported until the description or a hand-written entry fixes it.

Usage:
    python scripts/ai/generate_skill_manifest.py            # rewrite the manifest
    python scripts/ai/generate_skill_manifest.py --check    # exit 1 if it would change

`python scripts/ai/skill_manifest.py --check` runs the same comparison, so a skill added
or a sub-file created without regenerating fails the PR gate.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST = ".claude/skill-manifest.yml"
SKILLS_DIR = ".cursor/skills"

_ENTRY = re.compile(r"^    - id:\s*(\S+)\s*(#.*)?$")
_FIELD = re.compile(r"^      ([A-Za-z_][A-Za-z0-9_]*):(.*)$")
_ITEM = re.compile(r"^        - (.*)$")

#: A path or id the script writes unquoted. Anything else (a space, `:`, `#`, a quote) could
#: be read as a mapping, a comment or a different string, so it is refused instead.
_SAFE_PLAIN = re.compile(r"[A-Za-z0-9._/-]+")
#: Plain scalars YAML reads as something other than a string (YAML 1.1, which PyYAML uses).
_YAML_WORDS = {"y", "n", "yes", "no", "on", "off", "true", "false", "null"}

#: Fields the new sub_skills field goes after, in order of preference. The manifest's
#: entries read id, path, purpose, consumed_by_pmos, then the rest.
_SUB_SKILLS_AFTER = ("consumed_by_pmos", "purpose", "path")


@dataclass
class Result:
    text: str
    problems: list[str] = field(default_factory=list)
    changed_ids: list[str] = field(default_factory=list)
    added_ids: list[str] = field(default_factory=list)


def _scalar(value: str) -> str:
    """The string value of a one-line YAML scalar, comment removed and quotes undone.

    A double-quoted value is decoded, not just unquoted: `caf\\u00e9` is `café`. Its
    escapes are decoded as JSON's, which YAML's include; any other YAML escape (`\\x41`,
    `\\e`, a line continuation) raises ValueError, so a value is never stored with its
    escapes half-undone.
    """
    value = value.strip()
    if value.startswith('"'):
        end = 1
        while end < len(value) and value[end] != '"':
            end += 2 if value[end] == "\\" else 1
        try:
            return json.loads(value[:end + 1], strict=False)
        except ValueError:
            raise ValueError(f"{value[:end + 1]} uses a quote or escape this script does not "
                             f"decode") from None
    if value.startswith("'"):
        end = 1
        while end < len(value):
            if value[end] == "'" and value[end + 1:end + 2] == "'":
                end += 2
                continue
            if value[end] == "'":
                break
            end += 1
        return value[1:end].replace("''", "'")
    return re.split(r"\s#", value, maxsplit=1)[0].strip()


def _quote(value: str) -> str | None:
    """A one-line YAML scalar that PyYAML and skill_manifest.py's no-PyYAML fallback read
    as the same string, or None when there is none.

    The fallback strips the quotes and undoes no escapes, so the value may need none:
    single quotes keep backslashes literal and need escaping only for a single quote,
    and double quotes need it only for a double quote or a backslash.
    """
    if "'" not in value:
        return "'" + value + "'"
    if '"' not in value and "\\" not in value:
        return '"' + value + '"'
    return None


def description(skill_md: Path) -> str | None:
    """The front-matter `description` of a SKILL.md, folded to one line.

    Reads the plain, quoted and block (`>`, `>-`, `|`) forms the skills use. Block
    lines are joined with single spaces whatever the indicator, because a purpose is
    one line.
    """
    lines = skill_md.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].rstrip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.rstrip() == "---":
            return None
        match = re.match(r"^description:(.*)$", line)
        if not match:
            continue
        value = match.group(1).strip()
        block = []
        for follow in lines[index + 1:]:
            # Only a column-0 line ends it (the closing `---` included); an indented `---`
            # is the description's own text.
            if follow and not follow[0].isspace():
                break
            block.append(follow.strip())
        if value and not re.fullmatch(r"[|>][+-]?[0-9]?", value):
            # A plain or quoted value may continue on indented lines; YAML folds them.
            return " ".join(_scalar(" ".join([value, *block])).split()) or None
        return " ".join(" ".join(block).split()) or None
    return None


def _skills_block(lines: list[str]) -> tuple[int, int]:
    """[start, end) of the lines under `foundations:` -> `  skills:`."""
    try:
        top = lines.index("foundations:")
    except ValueError:
        raise SystemExit(f"{MANIFEST}: no top-level `foundations:` section")
    start = None
    for index in range(top + 1, len(lines)):
        line = lines[index]
        if line and not line[0].isspace() and not line.startswith("#"):
            break
        if line.rstrip() == "  skills:":
            start = index + 1
            break
    if start is None:
        raise SystemExit(f"{MANIFEST}: no `skills:` list under `foundations:`")
    end = start
    while end < len(lines):
        line = lines[end]
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip(" ")) <= 2:
            break
        end += 1
    # Trailing blank lines and comments at the list's own indent or less introduce what
    # follows (the manifest has `  # CCI tasks ...` above `cci_tasks:`). A comment between
    # two entries stays inside, where _shape_problems refuses it.
    while end > start and (not lines[end - 1].strip() or (
            lines[end - 1].lstrip().startswith("#")
            and len(lines[end - 1]) - len(lines[end - 1].lstrip(" ")) <= 4)):
        end -= 1
    return start, end


def _shape_problems(block: list[str], first_line: int) -> list[str]:
    """Lines in the skill list outside the shape this script edits safely.

    The script edits lines, so it relies on that shape: entries at `    - id:`, fields at
    six spaces, list items at eight, and nothing else below eight spaces but blank lines.
    A comment between entries, an entry that does not start with `id`, or a list item at
    the key's own indent would otherwise be read as part of a neighbouring entry. Rather
    than guess, the whole file is left alone and the line is named.
    """
    problems = []
    for offset, line in enumerate(block):
        if not line.strip() or _ENTRY.match(line) or _FIELD.match(line):
            continue
        if line.startswith("        ") and (_ITEM.match(line) or line.strip().startswith("#")):
            continue
        problems.append(f"line {first_line + offset + 1}: {line.strip()!r} is outside the "
                        f"shape the generator edits (entries at `    - id:`, fields at six "
                        f"spaces, list items and comments at eight); move or reformat it")
    if block and block[0].strip() and not _ENTRY.match(block[0]):
        problems.append(f"line {first_line + 1}: the skill list must start with `    - id:`")
    return problems


def _listed_files(root: Path) -> set[str] | None:
    """Files under the skill tree that git tracks or would add, or None outside a work tree.

    Asking git rather than walking the disk keeps ignored files (a `node_modules/`) out of
    the manifest, so a workstation and CI derive the same list. Untracked files that are
    not ignored still count: they are about to be committed.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
             "--exclude-standard", "--", SKILLS_DIR],
            capture_output=True, text=True, env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, env=env).stdout.strip()
    if not top or Path(top).resolve() != root.resolve():
        return None  # root is inside some other repository, not its own work tree
    return {rel for rel in out.split("\0") if rel and (root / rel).is_file()}


def _fields(entry: list[str]) -> list[tuple[str, int, int]]:
    """(key, start, end) for each field of an entry; the `- id:` line is key `id`."""
    starts = [(0, "id")]
    for index, line in enumerate(entry[1:], start=1):
        match = _FIELD.match(line)
        if match:
            starts.append((index, match.group(1)))
    spans = []
    for n, (begin, key) in enumerate(starts):
        stop = starts[n + 1][0] if n + 1 < len(starts) else len(entry)
        while stop > begin + 1 and not entry[stop - 1].strip():
            stop -= 1
        spans.append((key, begin, stop))
    return spans


def _head(entry: list[str], begin: int) -> tuple[str, str]:
    """(value, comment) of a field's first line. A `#` inside quotes is not a comment."""
    head = _FIELD.match(entry[begin]).group(2).strip()
    quote = None
    for index, char in enumerate(head):
        if quote:
            if char == "\\" and quote == '"':
                continue
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or head[index - 1].isspace()):
            return head[:index].strip(), head[index:]
    return head, ""


def _list_values(entry: list[str], begin: int, stop: int) -> list[tuple[str, str]]:
    """(value, original line) for each item of a block list field, or of an inline one.

    Raises ValueError when the field holds a line that is not an item, so a value the
    script cannot read is never mistaken for an empty list.
    """
    value, _ = _head(entry, begin)
    stray = [line for line in entry[begin + 1:stop] if line.strip() and not _ITEM.match(line)]
    if stray:
        raise ValueError(f"its {_FIELD.match(entry[begin]).group(1)} list holds a line the "
                         f"generator cannot read or would drop: {stray[0].strip()!r}")
    if value:
        if value == "[]":
            return []
        # An inline list's commas and comments sit among quoted scalars; rather than parse
        # them, ask for the block form the rest of the manifest uses.
        raise ValueError(f"write its {_FIELD.match(entry[begin]).group(1)} as a block list, "
                         f"one `- item` per line; the generator edits no inline list but []")
    return [(_scalar(match.group(1)), line)
            for line in entry[begin + 1:stop] if (match := _ITEM.match(line))]


def _folder_files(root: Path, skill_id: str, excluded: set[str],
                  listed: set[str] | None) -> list[str]:
    prefix = f"{SKILLS_DIR}/{skill_id}/"
    if listed is not None:
        candidates = [rel for rel in listed if rel.startswith(prefix) and rel.endswith(".md")]
    else:
        candidates = [p.relative_to(root).as_posix() for p in (root / prefix).rglob("*.md")
                      if p.is_file()]
    return sorted(rel for rel in candidates if rel != prefix + "SKILL.md" and rel not in excluded)


def _sub_skills_lines(declared: list[tuple[str, str]], on_disk: list[str], root: Path,
                      folder_prefix: str, excluded: set[str], head: tuple[str, str] | None
                      ) -> list[str]:
    """The regenerated field. `head` is the existing field's (value, comment), else None.

    A listed item inside the folder is dropped only when it is gone or is declared as
    generated; anything else listed (a .json, a directory, a path outside the folder) is
    kept, because the scan of `.md` files cannot prove it should not be there.
    """
    kept = [(value, line) for value, line in declared
            if not value.startswith(folder_prefix)
            or ((root / value).exists() and value not in excluded)]
    seen = {value for value, _ in kept}
    new = [value for value in on_disk if value not in seen]
    unsafe = [value for value in new if not _SAFE_PLAIN.fullmatch(value)]
    if unsafe:
        raise ValueError(f"{unsafe[0]!r} would need quoting in the manifest; rename the file "
                         f"(letters, digits and ._/- only) or list it by hand")
    lines = [line for _, line in kept] + [f"        - {value}" for value in new]
    comment = f"  {head[1]}" if head and head[1] else ""
    if lines:
        return [f"      sub_skills:{comment}", *lines]
    return [f"      sub_skills: []{comment}"] if head else []


def _regenerate_entry(entry: list[str], skill_id: str, root: Path,
                      listed: set[str] | None) -> list[str]:
    spans = _fields(entry)
    by_key = {key: (begin, stop) for key, begin, stop in spans}
    out = list(entry)

    expected_path = f"{SKILLS_DIR}/{skill_id}/SKILL.md"
    if "path" in by_key:
        begin, stop = by_key["path"]
        value, comment = _head(entry, begin)
        if stop != begin + 1 or not value:
            raise ValueError("its path is not a one-line value")
        if _scalar(value) != expected_path:
            out[begin] = f"      path: {expected_path}" + (f"  {comment}" if comment else "")
            return _regenerate_entry(out, skill_id, root, listed)
    else:
        out[1:1] = [f"      path: {expected_path}"]
        return _regenerate_entry(out, skill_id, root, listed)

    excluded = set()
    if "auto_generated_subfiles" in by_key:
        excluded = {v for v, _ in _list_values(entry, *by_key["auto_generated_subfiles"])}
    on_disk = _folder_files(root, skill_id, excluded, listed)
    declared, head = [], None
    if "sub_skills" in by_key:
        declared = _list_values(entry, *by_key["sub_skills"])
        head = _head(entry, by_key["sub_skills"][0])
    new = _sub_skills_lines(declared, on_disk, root, f"{SKILLS_DIR}/{skill_id}/", excluded, head)

    if "sub_skills" in by_key:
        begin, stop = by_key["sub_skills"]
        out[begin:stop] = new
    elif new:
        anchor = next(by_key[key][1] for key in (*_SUB_SKILLS_AFTER, "id") if key in by_key)
        out[anchor:anchor] = new
    return out


def _new_entry(skill_id: str, root: Path, problems: list[str],
               listed: set[str] | None) -> list[str] | None:
    """The entry for a new skill, or None (with a problem) when its purpose is unknown.

    No placeholder is ever written: an existing purpose is kept as written, so a blank one
    would pass every later run and check. Without an entry the skill stays undeclared,
    and the problem is reported until the description or a hand-written entry fixes it.
    """
    try:
        purpose = description(root / SKILLS_DIR / skill_id / "SKILL.md")
    except ValueError as exc:
        problems.append(f"{skill_id}: its SKILL.md description cannot be read ({exc}); fix it "
                        f"or add the entry by hand")
        return None
    if not purpose:
        problems.append(f"{skill_id}: SKILL.md has no front-matter description to use "
                        f"as its purpose; add one or add the entry by hand")
        return None
    quoted = _quote(purpose)
    if quoted is None:
        problems.append(f"{skill_id}: no quoting carries its description unchanged through "
                        f"both manifest parsers (it has both quote kinds); add the entry by hand")
        return None
    if re.fullmatch(r"[a-z][a-z0-9-]*", skill_id) and skill_id not in _YAML_WORDS:
        written_id = skill_id
    else:
        # `true` or `123` unquoted would be read as a boolean or a number, not a name.
        written_id = _quote(skill_id) if _SAFE_PLAIN.fullmatch(skill_id) else None
        if written_id is None:
            problems.append(f"{skill_id!r}: a skill folder name the manifest cannot carry "
                            f"safely; rename it (letters, digits and ._- only)")
            return None
    entry = [f"    - id: {written_id}",
             f"      path: {SKILLS_DIR}/{skill_id}/SKILL.md",
             f"      purpose: {quoted}",
             "      consumed_by_pmos: []"]
    try:
        return _regenerate_entry(entry, skill_id, root, listed)
    except ValueError as exc:
        # Same as an existing entry: report it and leave the skill undeclared, rather than
        # aborting the run for every other skill.
        problems.append(f"{skill_id}: not added; {exc}")
        return None


def render(text: str, root: Path) -> Result:
    """Return the manifest text with its generated skill fields brought up to date."""
    lines = text.split("\n")
    start, end = _skills_block(lines)
    block = lines[start:end]
    shape = _shape_problems(block, start)
    if shape:
        return Result(text=text, problems=shape)

    preamble, entries = [], []
    for offset, line in enumerate(block):
        match = _ENTRY.match(line)
        if match:
            try:
                skill_id = _scalar(match.group(1))
            except ValueError as exc:
                return Result(text=text, problems=[f"line {start + offset + 1}: {exc}"])
            entries.append((skill_id, [line]))
        elif entries:
            entries[-1][1].append(line)
        else:
            preamble.append(line)

    listed = _listed_files(root)
    if listed is not None:
        on_disk = sorted({rel.split("/")[2] for rel in listed
                          if re.fullmatch(rf"{re.escape(SKILLS_DIR)}/[^/]+/SKILL\.md", rel)})
    else:
        on_disk = sorted(p.parent.name for p in (root / SKILLS_DIR).glob("*/SKILL.md"))
    result = Result(text="")
    declared = []
    rendered: list[list[str]] = []
    for skill_id, entry in entries:
        declared.append(skill_id)
        body = entry
        while body and not body[-1].strip():
            body = body[:-1]
        gap = entry[len(body):]
        if skill_id not in on_disk:
            result.problems.append(f"{skill_id}: declared, but {SKILLS_DIR}/{skill_id}/"
                                   f"SKILL.md does not exist; remove the entry by hand")
            rendered.append(entry)
            continue
        try:
            new = _regenerate_entry(body, skill_id, root, listed)
        except ValueError as exc:
            result.problems.append(f"{skill_id}: left as written; {exc}")
            rendered.append(entry)
            continue
        if new != body:
            result.changed_ids.append(skill_id)
        rendered.append(new + gap)

    duplicates = sorted({s for s in declared if declared.count(s) > 1})
    for skill_id in duplicates:
        result.problems.append(f"{skill_id}: declared more than once")

    for skill_id in on_disk:
        if skill_id in declared:
            continue
        new = _new_entry(skill_id, root, result.problems, listed)
        if new is None:
            continue
        if rendered and (not rendered[-1] or rendered[-1][-1].strip()):
            rendered[-1] = [*rendered[-1], ""]
        rendered.append(new)
        result.added_ids.append(skill_id)

    new_block = preamble + [line for entry in rendered for line in entry]
    result.text = "\n".join(lines[:start] + new_block + lines[end:])
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="report drift and exit 1 instead of writing")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root (default: this script's checkout)")
    args = parser.parse_args(argv)

    manifest = args.root / MANIFEST
    text = manifest.read_text(encoding="utf-8")
    result = render(text, args.root)
    for problem in result.problems:
        print(f"[ERROR] {problem}")

    if result.text == text:
        print(f"{MANIFEST}: skill list is current")
        return 1 if result.problems else 0
    if args.check:
        print(f"{MANIFEST}: skill list is out of date "
              f"(changed: {', '.join(result.changed_ids) or 'none'}; "
              f"added: {', '.join(result.added_ids) or 'none'}).")
        print("Run: python scripts/ai/generate_skill_manifest.py")
        sys.stdout.writelines(difflib.unified_diff(
            text.splitlines(keepends=True), result.text.splitlines(keepends=True),
            MANIFEST, f"{MANIFEST} (generated)", n=1))
        return 1
    manifest.write_text(result.text, encoding="utf-8")
    print(f"{MANIFEST}: updated (changed: {', '.join(result.changed_ids) or 'none'}; "
          f"added: {', '.join(result.added_ids) or 'none'})")
    return 1 if result.problems else 0


if __name__ == "__main__":
    sys.exit(main())
