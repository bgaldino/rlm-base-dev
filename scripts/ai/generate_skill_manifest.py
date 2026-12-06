#!/usr/bin/env python3
"""
generate_skill_manifest.py — regenerate the derived fields of the Foundations skill list.

`.claude/skill-manifest.yml` lists every skill under `foundations.skills`. Part of each
entry can be read off the skill tree, and part is judgement only a person can supply.
This script owns the first part and never touches the second:

  Generated, from `.cursor/skills/<id>/`:
    - one entry per skill folder that has a SKILL.md. A folder with no entry gets one,
      appended in id order, with `purpose` taken from its SKILL.md `description` and
      `consumed_by_pmos: []`;
    - `path`, always `.cursor/skills/<id>/SKILL.md`;
    - `sub_skills`: every other `.md` file in the folder, at any depth, except the ones
      the entry lists under `auto_generated_subfiles`. Files already listed keep their
      place; new ones are added in path order; a listed file inside the folder that no
      longer exists is dropped.

  Kept as written (the entry itself is the overlay):
    - `purpose` once an entry has one, `consumed_by_pmos`, `provenance`, `caveats`,
      `tooling`, `governs` and every other field, with their comments;
    - `sub_skills` items that point outside the skill's folder, such as a shared
      reference under `docs/`: a folder scan cannot find them, so they are kept.

Everything outside `foundations.skills` is left byte-for-byte alone. The script edits
lines rather than reloading and dumping YAML, because a YAML round-trip drops the
manifest's comments and reflows its values. It needs only the standard library.

An entry whose folder is gone is reported and left in place: removing it would discard
the hand-written fields, so that is for a person to do.

Usage:
    python scripts/ai/generate_skill_manifest.py            # rewrite the manifest
    python scripts/ai/generate_skill_manifest.py --check    # exit 1 if it would change

`python scripts/ai/skill_manifest.py --check` runs the same comparison, so a skill added
or a sub-file created without regenerating fails the PR gate.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST = ".claude/skill-manifest.yml"
SKILLS_DIR = ".cursor/skills"

_ENTRY = re.compile(r"^    - id:\s*(\S+)\s*(#.*)?$")
_FIELD = re.compile(r"^      ([A-Za-z_][A-Za-z0-9_]*):(.*)$")
_ITEM = re.compile(r"^        - (.*)$")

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
    """The string value of a one-line YAML scalar, comment removed and quotes undone."""
    value = value.strip()
    if value.startswith('"'):
        out, i = [], 1
        while i < len(value) and value[i] != '"':
            if value[i] == "\\" and i + 1 < len(value):
                i += 1
            out.append(value[i])
            i += 1
        return "".join(out)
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


def _quote(value: str) -> str:
    """A one-line YAML scalar for `value`. Single quotes when the text has a double quote
    and no single one, so skill_manifest.py's no-PyYAML fallback, which strips quotes but
    undoes no escapes, reads the same string PyYAML does."""
    if '"' in value and "'" not in value:
        return "'" + value + "'"
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def description(skill_md: Path) -> str | None:
    """The front-matter `description` of a SKILL.md, folded to one line.

    Reads the plain, quoted and block (`>`, `>-`, `|`) forms the skills use. Block
    lines are joined with single spaces whatever the indicator, because a purpose is
    one line.
    """
    lines = skill_md.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return None
        match = re.match(r"^description:(.*)$", line)
        if not match:
            continue
        value = match.group(1).strip()
        if value and not re.fullmatch(r"[|>][+-]?[0-9]?", value):
            return " ".join(_scalar(value).split()) or None
        block = []
        for follow in lines[index + 1:]:
            if follow.strip() == "---" or (follow and not follow[0].isspace()):
                break
            block.append(follow.strip())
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
        if line.strip() and len(line) - len(line.lstrip(" ")) <= 2:
            break
        end += 1
    while end > start and not lines[end - 1].strip():
        end -= 1  # trailing blank lines belong to what follows
    return start, end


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


def _list_values(entry: list[str], begin: int, stop: int) -> list[tuple[str, str]]:
    """(value, original line) for each item of a block list field, or of an inline one."""
    head = _FIELD.match(entry[begin]).group(2).strip()
    if head and not head.startswith("#"):
        inner = _scalar(head) if head[0] in "\"'" else head
        inner = re.split(r"\s#", inner, maxsplit=1)[0].strip()
        if inner.startswith("[") and inner.endswith("]"):
            return [(_scalar(part), "") for part in inner[1:-1].split(",") if part.strip()]
        return [(_scalar(inner), "")]
    items = []
    for line in entry[begin + 1:stop]:
        match = _ITEM.match(line)
        if match:
            items.append((_scalar(match.group(1)), line))
    return items


def _folder_files(root: Path, skill_id: str, excluded: set[str]) -> list[str]:
    folder = root / SKILLS_DIR / skill_id
    found = []
    for path in folder.rglob("*.md"):
        rel = path.relative_to(root).as_posix()
        if path == folder / "SKILL.md" or rel in excluded or not path.is_file():
            continue
        found.append(rel)
    return sorted(found)


def _sub_skills_lines(declared: list[tuple[str, str]], on_disk: list[str],
                      folder_prefix: str) -> list[str]:
    disk = set(on_disk)
    kept = [(value, line) for value, line in declared
            if value in disk or not value.startswith(folder_prefix)]
    seen = {value for value, _ in kept}
    lines = [line or f"        - {value}" for value, line in kept]
    lines += [f"        - {value}" for value in on_disk if value not in seen]
    return ["      sub_skills:", *lines] if lines else []


def _regenerate_entry(entry: list[str], skill_id: str, root: Path) -> list[str]:
    spans = _fields(entry)
    by_key = {key: (begin, stop) for key, begin, stop in spans}
    out = list(entry)

    expected_path = f"{SKILLS_DIR}/{skill_id}/SKILL.md"
    if "path" in by_key:
        begin, stop = by_key["path"]
        if _scalar(_FIELD.match(entry[begin]).group(2)) != expected_path:
            out[begin] = f"      path: {expected_path}"  # lines under it are kept
            return _regenerate_entry(out, skill_id, root)
    else:
        out[1:1] = [f"      path: {expected_path}"]
        return _regenerate_entry(out, skill_id, root)

    excluded = set()
    if "auto_generated_subfiles" in by_key:
        excluded = {v for v, _ in _list_values(entry, *by_key["auto_generated_subfiles"])}
    on_disk = _folder_files(root, skill_id, excluded)
    declared = []
    if "sub_skills" in by_key:
        begin, stop = by_key["sub_skills"]
        stray = [line for line in entry[begin + 1:stop] if line.strip() and not _ITEM.match(line)]
        if stray:
            # A comment or nested value here has no place in a regenerated list; keep
            # the entry as written rather than silently dropping it.
            raise ValueError(f"its sub_skills list holds a line the generator would drop: "
                             f"{stray[0].strip()!r}")
        declared = _list_values(entry, begin, stop)
    new = _sub_skills_lines(declared, on_disk, f"{SKILLS_DIR}/{skill_id}/")

    if "sub_skills" in by_key:
        begin, stop = by_key["sub_skills"]
        out[begin:stop] = new
    elif new:
        anchor = next(by_key[key][1] for key in (*_SUB_SKILLS_AFTER, "id") if key in by_key)
        out[anchor:anchor] = new
    return out


def _new_entry(skill_id: str, root: Path, problems: list[str]) -> list[str]:
    purpose = description(root / SKILLS_DIR / skill_id / "SKILL.md")
    if not purpose:
        problems.append(f"{skill_id}: SKILL.md has no front-matter description to use "
                        f"as its purpose")
        purpose = ""
    entry = [f"    - id: {skill_id}",
             f"      path: {SKILLS_DIR}/{skill_id}/SKILL.md",
             f"      purpose: {_quote(purpose)}",
             "      consumed_by_pmos: []"]
    return _regenerate_entry(entry, skill_id, root)


def render(text: str, root: Path) -> Result:
    """Return the manifest text with its generated skill fields brought up to date."""
    lines = text.split("\n")
    start, end = _skills_block(lines)
    block = lines[start:end]

    preamble, entries = [], []
    for line in block:
        match = _ENTRY.match(line)
        if match:
            entries.append((_scalar(match.group(1)), [line]))
        elif entries:
            entries[-1][1].append(line)
        else:
            preamble.append(line)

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
            new = _regenerate_entry(body, skill_id, root)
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
        if rendered and (not rendered[-1] or rendered[-1][-1].strip()):
            rendered[-1] = [*rendered[-1], ""]
        rendered.append(_new_entry(skill_id, root, result.problems))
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
