#!/usr/bin/env python3
"""
generate_skill_manifest.py — regenerate the derived fields of the Foundations skill list,
and the two skill indexes (AGENTS.md's list and the router in skills/README.md).

`.claude/skill-manifest.yml` lists every skill under `foundations.skills`. Part of each
entry can be read off the skill tree, and part is judgement only a person can supply.
This script owns the first part and never touches the second:

  Generated, from `skills/<id>/` (the files git tracks or would add, so an
  ignored file never reaches the manifest; a plain directory walk outside a work tree):
    - one entry per skill folder that has a SKILL.md. A folder with no entry gets one,
      appended in id order, with `purpose` taken from its SKILL.md `description` and
      `consumed_by_pmos: []`;
    - `path`, always `skills/<id>/SKILL.md`;
    - `version`, right after `path`: the SKILL.md `metadata:` map's `version`
      (`"MAJOR.MINOR.PATCH"`), removed when the skill has none. A skill whose entry has
      a non-empty `consumed_by_pmos` must have one; a missing or malformed version is
      reported and that entry is left for a person;
    - `sub_skills`: every other `.md` file in the folder, at any depth, except the ones
      the entry lists under `auto_generated_subfiles`. Files already listed keep their
      place; new ones are added in path order; a listed file inside the folder is dropped
      only when it no longer exists or is listed as generated. The `references/org-needs.md`
      of a skill that declares org needs is listed whether or not it is on disk yet,
      because the same run writes it.
    - `related_skills`: the sorted ids of the other skills that the SKILL.md or one of
      those sub-files links to. A link is a Markdown `[text](target)` or `[x]: target`
      outside code (fenced, indented, code spans) and HTML comments, read as
      analyze_agent_tooling.py's link check reads it (front matter is not read). Its
      target, with any `#fragment` dropped, is resolved against the linking file's
      folder; URLs and absolute paths are skipped. It counts when it lands inside another
      folder that has a SKILL.md. Written right after `sub_skills` (or where that would go), left
      out when empty, and rewritten whole each run, so a hand edit or comment is lost.
      (A hand list of the CLI tools a skill uses was considered and dropped: nothing
      reads it, and it would be one more list to keep by hand.)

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
would read as a boolean, number or null (`true`, `123`) is quoted. A new skill whose
description is missing, cannot be decoded, or has both quote kinds gets no entry at all,
never a blank purpose, so the problem stays reported until the description or a
hand-written entry fixes it.
Any problem, in the manifest or in an index, fails the run with nothing written.

The skill indexes are generated whole from each SKILL.md's front-matter `metadata:` map,
written after the other keys, two-space keys, one-line values:

    metadata:
      area: "transactions"
      title: "Quote Negotiation Rounds"
      router: "Model **negotiation or bid rounds** as quote versions: ..."
      min_door: "knowledge"
      full_doors: "workstation"
      index_note: "Python tasks: `cci-orchestration/references/custom-task-authoring.md`"

`area` is a key of AREAS (below), `title` the router's Skill column and its sort key,
`router` its "I need to..." cell, and the optional `index_note` follows the id in the
AGENTS.md list. `min_door` is what a person needs to read the skill and plan from it and `full_doors`
the setups it works fully in, comma-separated with no spaces, from `DOORS` (`knowledge`,
`mcp`, `workstation`, `build`). `build` implies `workstation`, so do not list both.
`knowledge` stands alone in `full_doors`. A skill with `mcp` in `full_doors` also needs
`mcp_measured: "YYYY-MM-DD"`, the date of the live check. `min_door` may not rank above
every full door, and unless it is `knowledge` it must be a door `full_doors` opens (`build`
opens `workstation`; `mcp` and `workstation` are separate routes): see parse_doors.
The router's Needs column shows `min_door \u2192 full_doors` (one door when they are equal).
`version`, `min_door`, `full_doors`, and `mcp_measured` and `org_needs` (when set) are copied
into the skill's manifest entry. A generated `**Needs:**` line sits between
`<!-- BEGIN GENERATED: needs -->` and `<!-- END GENERATED: needs -->` markers on the lines
after the SKILL.md's first `# ` heading (inserted when absent, rewritten when it differs).
A heading-less SKILL.md, or one with only one marker, is refused. In a SKILL.md the heading,
the section headings below and the markers are all read through `_content_lines`, so a code
fence hides them alike, and an HTML comment hides a heading (a marker line ends in `-->`, so
it closes a comment rather than sitting inside one).
Values are read by the rules analyze_agent_tooling.py reads front matter with: double
quotes are JSON-compatible (`\\"` and `\\\\`; nothing, not even a comment,
after the closing quote), single quotes double their quotes, and a plain value YAML would
read as anything but that string (`**bold**`, `a: b`, `yes`, `123`) is refused.
Write a literal `|`; the router escapes it.
Each index sits between a `<!-- BEGIN GENERATED: skill index ... -->` line and a
`<!-- END GENERATED: skill index -->` line; everything outside them is kept byte for byte.
Within an area the router sorts skills by title and AGENTS.md by id; areas with no skill
are left out. A skill missing `area`, `title`, `router`, `min_door` or `full_doors`, an
unknown area, a bad door value, an undecodable value, or a marker that is missing or
repeated is reported, and then nothing is written, so the indexes are never left
half-regenerated.

Each SKILL.md must also hold a `## Validation Checks` section and, exactly when its
metadata sets `writes_org: "true"`, an `### Org read-back` inside it (see section_problems).
Headings in code fences and HTML comments do not count. A missing or misplaced section is
reported with the metadata problems, and then nothing is written, the manifest included.
A skill's file that cannot be opened or decoded, or looked up because its folder cannot be
searched, stops the run there: one line, exit 1, nothing written.
The run does not guard against files that appear, vanish or change while it runs, so do not
edit skills during one.
When it does write, no file is left empty or half-written: every output is encoded and
staged before any file is replaced, so a failure up to there leaves all of them as they
were. A failure while the files are being replaced can leave some replaced and some not;
the run names both and exits 1, and the next run finishes it (see write_all).
`writes_org` and `destructive` are read and checked here but are not copied into the indexes or
the manifest.

A skill declares what an org must hold before its commands and scripts run:
`org_needs: "usage-tools,qb-catalog"`, need ids comma-separated with no spaces, or `"none"`,
which stands alone. Each id is defined once in `config/org_needs.json`: a `title`, a
`look_for` list, a `source` phrase, a `basis` (`measured` or `derived`) and, when measured,
`measured` (date, release, org shape). A `look_for` item is one of `apex_class`, `flow`,
`permission_set`, `object`, `license` (an API name), `field` (`Object.Field`) or `record`
(`{"sobject": ..., "where": {field: text}}`, text fields only: each value is compared as a
quoted string), and says where it comes from: `from`, a folder
in this repository, which must hold the matching file (`classes/<name>.cls`,
`flows/<name>.flow-meta.xml`, `permissionsets/<name>.permissionset-meta.xml`,
`objects/<name>/<name>.object-meta.xml`, `objects/<Object>/fields/<Field>.field-meta.xml`,
or for a record a row of `<sobject>.csv` with those values); `scratch_feature`, which must be
a feature of an org definition under `orgs/`; or neither, for a platform thing no file here
provides, and then the need's basis must be `measured`. The registry names no build flag:
which flags deploy a path is in `cumulusci.yml`. A skill with `writes_org: "true"` must have
the key (`ORG_NEEDS_NOT_DECLARED_YET`, the list of skills let off, is empty), and for any other
skill the key is optional. A missing key, an unknown id, a need no skill names, a
malformed entry and text that is not valid UTF-8 (an unpaired surrogate escape) are
reported, and then nothing is written. A declaring skill gets a
generated file, `references/org-needs.md` in its folder, written whole: a table of each
need's title, queries, what they return when the need is met and where it comes from, then
what to do when one is not met, between an org needs BEGIN marker and
`<!-- END GENERATED: org needs -->`. The row of a need whose basis is `derived` says its
queries were not measured on an org. The file is complete without the registry. The skill's
body gets one line that points to it, inside the Needs region after the Needs line and a
blank line, so the body pays for the pointer and not for the table. A skill that declares
`"none"`, or has no key, gets neither. The file name is the generator's, and it writes the
whole file, the heading included. A file there that does not open as its own files do (a
`# ` heading, a blank line, then an org needs BEGIN marker as the third line) is refused
(rename it): only those three lines decide, so nothing a person's notes quote further down,
in a code fence or out of one, hands the file over. So is one in a skill that declares no
need (delete it; the generator deletes nothing). A SKILL.md that still holds an org needs
marker of its own, from when the table sat in the body, is refused: delete those lines.
(There a marker counts when it is the whole line, from the first column, outside a code
fence.) The key is copied into the manifest entry.

Usage:
    python scripts/ai/generate_skill_manifest.py            # rewrite the manifest and indexes
    python scripts/ai/generate_skill_manifest.py --check    # exit 1, with a diff, if any would change

`python scripts/ai/skill_manifest.py --check` runs the same comparison, so a skill added,
a sub-file created, a link to another skill changed or metadata edited without
regenerating fails the PR gate.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import difflib
import errno
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

# A stdlib-only sibling; skill_manifest.py loads this file by path, so add its folder.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_agent_tooling  # noqa: E402

MANIFEST = ".claude/skill-manifest.yml"
SKILLS_DIR = "skills"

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
#: A skill's `metadata.version`: MAJOR.MINOR.PATCH, no leading zeros, nothing after.
_SEMVER = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


@dataclass
class Result:
    text: str
    problems: list[str] = field(default_factory=list)
    changed_ids: list[str] = field(default_factory=list)
    added_ids: list[str] = field(default_factory=list)


def _one_line(path: str) -> str:
    """`path` for an error line: control characters, line breaks and backslashes escaped."""
    return "".join(c if c.isprintable() and c != "\\" else c.encode("unicode_escape").decode("ascii")
                   for c in path)


class UnreadableSkillFile(OSError):
    """A skill's file that cannot be read, bad UTF-8 included. It ends the run (see main)."""

    def __str__(self) -> str:
        return f"{_one_line(self.filename)} cannot be read ({self.strerror})"


def _read_skill_file(path: Path, newline: str | None = None) -> str:
    """The text of a skill's file; `newline` as for `open`."""
    try:
        with open(path, encoding="utf-8", newline=newline) as handle:
            return handle.read()
    except (OSError, UnicodeError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise UnreadableSkillFile(getattr(exc, "errno", None), reason, str(path)) from exc


def _mode(path: Path, follow: bool = True) -> int | None:
    """The file mode of `path`, or None when nothing is there. `follow=False` asks about the
    folder entry itself, so a link that leads nowhere is still there to be read and reported.

    Unlike `Path.is_file` and `Path.exists`, a folder that cannot be searched is not an
    answer: it ends the run, as a file that cannot be read does.
    """
    try:
        return path.stat(follow_symlinks=follow).st_mode
    except OSError as exc:
        # A link loop is no file to `is_file` either; on the entry itself it is an error.
        if exc.errno in (errno.ENOENT, errno.ENOTDIR) or (follow and exc.errno == errno.ELOOP):
            return None
        raise UnreadableSkillFile(exc.errno, exc.strerror, str(path)) from exc


def _is_file(path: Path) -> bool:
    return stat.S_ISREG(_mode(path) or 0)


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
    lines = _read_skill_file(skill_md).splitlines()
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


def _listed_files(root: Path, under: str = SKILLS_DIR) -> set[str] | None:
    """Files under `under` (the skill tree by default) that git tracks or would add, or None
    outside a work tree.

    Asking git rather than walking the disk keeps ignored files (a `node_modules/`) out of
    the manifest, so a workstation and CI derive the same list. Untracked files that are
    not ignored still count: they are about to be committed.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
             "--exclude-standard", "--", under],
            capture_output=True, text=True, env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    top = os.fsdecode(subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                                     capture_output=True, env=env).stdout).removesuffix("\n")
    if not top or Path(top).resolve() != root.resolve():
        return None  # root is inside some other repository, not its own work tree
    return {rel for rel in out.split("\0") if rel and _is_file(root / rel)}


def _skill_ids(root: Path, listed: set[str] | None) -> list[str]:
    """The skill ids: each folder directly under the skill tree that has a SKILL.md."""
    if listed is not None:
        return sorted({rel.split("/")[1] for rel in listed
                       if re.fullmatch(rf"{re.escape(SKILLS_DIR)}/[^/]+/SKILL\.md", rel)})
    return sorted(p.name for p in (root / SKILLS_DIR).glob("*") if _mode(p / "SKILL.md", follow=False) is not None)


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
                      if _is_file(p)]
    return sorted(rel for rel in candidates if rel != prefix + "SKILL.md" and rel not in excluded)


def _sub_skills_lines(declared: list[tuple[str, str]], on_disk: list[str], root: Path,
                      folder_prefix: str, excluded: set[str], head: tuple[str, str] | None
                      ) -> list[str]:
    """The regenerated field. `head` is the existing field's (value, comment), else None.

    A listed item inside the folder is dropped only when it is gone (and is not one of
    `on_disk`, which can hold a file this run is about to write) or is declared as
    generated; anything else listed (a .json, a directory, a path outside the folder) is
    kept, because the scan of `.md` files cannot prove it should not be there.
    """
    kept = [(value, line) for value, line in declared
            if not value.startswith(folder_prefix)
            or ((_mode(root / value) is not None or value in on_disk) and value not in excluded)]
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


def _consumed(entry: list[str], by_key: dict[str, tuple[int, int]]) -> bool:
    """Whether the entry's `consumed_by_pmos` names anything. Raises ValueError when it
    is not a list this script can read."""
    if "consumed_by_pmos" not in by_key:
        return False
    begin, stop = by_key["consumed_by_pmos"]
    value, _ = _head(entry, begin)
    if value.startswith("[") and value.endswith("]") and stop == begin + 1:
        return bool(value[1:-1].strip())
    if not value:
        return bool(_list_values(entry, begin, stop))
    raise ValueError("its consumed_by_pmos is not a list")


def _skill_version(root: Path, skill_id: str, consumed: bool) -> str:
    """The skill's `metadata.version`, or "" when it has none and is not consumed."""
    meta = skill_metadata(root / SKILLS_DIR / skill_id / "SKILL.md")
    version = meta.get("version", "")
    if version and not _SEMVER.fullmatch(version):
        raise ValueError(f"its SKILL.md metadata version {version!r} is not "
                         f"MAJOR.MINOR.PATCH (for example \"1.0.0\")")
    if consumed and not version:
        raise ValueError("it is consumed by PMOS, so its SKILL.md `metadata:` map needs "
                         "a version (for example `version: \"1.0.0\"`)")
    return version


#: The one-line manifest fields copied from a skill's `metadata:` map, in the order written.
_GENERATED_FIELDS = ("version", "min_door", "full_doors", "mcp_measured", "org_needs")


def _metadata_fields(root: Path, skill_id: str, consumed: bool) -> list[tuple[str, str]]:
    """The (key, value) pairs of `_GENERATED_FIELDS` the entry must carry. Raises ValueError
    for a malformed version, for door values that parse_doors refuses, or for an `org_needs`
    value that parse_org_needs refuses."""
    version = _skill_version(root, skill_id, consumed)
    meta = skill_metadata(root / SKILLS_DIR / skill_id / "SKILL.md")
    min_door, full_doors = parse_doors(meta)
    needs = parse_org_needs(meta)
    return [*([("version", version)] if version else []),
            ("min_door", min_door), ("full_doors", ",".join(full_doors)),
            *([("mcp_measured", meta["mcp_measured"])] if meta.get("mcp_measured") else []),
            *([("org_needs", ",".join(needs) or "none")] if needs is not None else [])]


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

    # `version`, `min_door`, `full_doors`, and `mcp_measured` and `org_needs` (when set) sit
    # right after `path`, copied from the SKILL.md metadata.
    wanted = _metadata_fields(root, skill_id, _consumed(entry, by_key))
    after_path = by_key["path"][1]
    present = {key: by_key[key] for key in _GENERATED_FIELDS if key in by_key}
    want = []
    for key, value in wanted:
        line = f'      {key}: "{value}"'
        if key in by_key:
            begin, stop = by_key[key]
            if stop != begin + 1:
                raise ValueError(f"its {key} is not a one-line value")
            comment = _head(entry, begin)[1]
            line += f"  {comment}" if comment else ""
        want.append(line)
    if (set(present) != {key for key, _ in wanted}
            or entry[after_path:after_path + len(want)] != want):
        for begin, stop in sorted(present.values(), reverse=True):
            del out[begin:stop]
        after_path = next(stop for key, begin, stop in _fields(out) if key == "path")
        out[after_path:after_path] = want
        return _regenerate_entry(out, skill_id, root, listed)

    excluded = set()
    if "auto_generated_subfiles" in by_key:
        excluded = {v for v, _ in _list_values(entry, *by_key["auto_generated_subfiles"])}
    on_disk = _folder_files(root, skill_id, excluded, listed)
    # A skill that declares org needs has a generated file the same run writes
    # (render_indexes), so it is listed before it is on disk. It links to no skill, and
    # may not be there to read.
    generated = f"{SKILLS_DIR}/{skill_id}/{ORG_NEEDS_FILE}"
    if (any(key == "org_needs" and value != "none" for key, value in wanted)
            and generated not in excluded):
        on_disk = sorted({*on_disk, generated})
    else:
        generated = None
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
    return _place_related(out, related_skills(
        root, skill_id, [rel for rel in on_disk if rel != generated], listed))


def _link_targets(text: str) -> list[str]:
    """Link targets in the file's Markdown prose, front matter skipped.

    The prose is read by analyze_agent_tooling.py's link check, so a link counts here
    exactly when that check would follow it: not in comments, fenced or indented code,
    or code spans.
    """
    lines = text.split("\n")
    if lines and lines[0].rstrip() == "---":
        close = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), 0)
        lines = lines[close + 1:]
    return analyze_agent_tooling.markdown_link_targets("\n".join(lines))


def related_skills(root: Path, skill_id: str, sub_files: list[str],
                   listed: set[str] | None) -> list[str]:
    """Sorted ids of the other skills that the skill's SKILL.md or sub-files link to.

    Links are read, and targets resolved, as analyze_agent_tooling.py's link check does:
    relative to the linking file, `#fragment` and `%`-escapes undone, URLs skipped.
    Absolute paths are skipped too. A target counts when it lands in another skill folder.
    """
    skills = set(_skill_ids(root, listed)) - {skill_id}
    base = (root / SKILLS_DIR).resolve()
    found = set()
    for rel in [f"{SKILLS_DIR}/{skill_id}/SKILL.md", *sub_files]:
        for target in _link_targets(_read_skill_file(root / rel)):
            parts = urlsplit(target)
            if parts.scheme or parts.netloc or not parts.path or parts.path.startswith("/"):
                continue
            resolved = ((root / rel).parent / unquote(parts.path)).resolve()
            try:
                first = resolved.relative_to(base).parts[0]
            except (ValueError, IndexError):
                continue
            if first in skills:
                found.add(first)
    return sorted(found)


def _place_related(entry: list[str], related: list[str]) -> list[str]:
    """entry with its `related_skills` field rewritten after `sub_skills`, or dropped if empty."""
    spans = {key: (begin, stop) for key, begin, stop in _fields(entry)}
    if "related_skills" in spans:
        begin, stop = spans["related_skills"]
        entry = entry[:begin] + entry[stop:]
        spans = {key: (begin, stop) for key, begin, stop in _fields(entry)}
    if not related:
        return entry
    items = []
    for skill_id in related:
        plain = re.fullmatch(r"[a-z][a-z0-9-]*", skill_id) and skill_id not in _YAML_WORDS
        item = skill_id if plain else _quote(skill_id)
        if item is None:
            raise ValueError(f"related skill {skill_id!r} cannot be written safely")
        items.append(f"        - {item}")
    anchor = next(spans[key][1] for key in ("sub_skills", *_SUB_SKILLS_AFTER, "id")
                  if key in spans)
    return entry[:anchor] + ["      related_skills:", *items] + entry[anchor:]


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
    on_disk = _skill_ids(root, listed)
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


# --- The skill indexes: AGENTS.md's list and the router's tables ---------------------------

AGENTS_INDEX = "AGENTS.md"
ROUTER = f"{SKILLS_DIR}/README.md"
BEGIN = ("<!-- BEGIN GENERATED: skill index (scripts/ai/generate_skill_manifest.py; "
         "edit each skill's SKILL.md metadata) -->")
END = "<!-- END GENERATED: skill index -->"

#: area key -> (router heading, router nav label, AGENTS.md label), in index order.
AREAS = {
    "knowledge": ("Knowledge and APIs", "Knowledge and APIs", "Knowledge and APIs"),
    "configuration": ("Product configuration and pricing", "Configuration and pricing",
                      "Configuration and pricing"),
    "transactions": ("Transactions, usage and documents", "Transactions and usage",
                     "Transactions, usage and documents"),
    "builds": ("Environment builds and data", "Environment builds",
               "Builds, data and environment"),
    "enablement": ("Demos and enablement", "Enablement", "Demos and enablement"),
    "maintenance": ("Repository maintenance", "Repository maintenance",
                    "Repository maintenance"),
    "integrations": ("Optional maintainer integrations", "Optional integrations",
                     "Maintainer integrations"),
}
#: Lines the router prints under an area's heading, before its table.
AREA_INTROS = {
    "integrations": [
        "Use these only when you have access to the corresponding private repository.",
        "Public contributions follow [CONTRIBUTING.md](../CONTRIBUTING.md); no private",
        "tracker or sibling clone is required.",
    ],
}
_REQUIRED_METADATA = ("area", "title", "router", "min_door", "full_doors")

#: The setups a skill can run in. `build` implies `workstation`; nothing implies `mcp`.
DOORS = ("knowledge", "mcp", "workstation", "build")
#: `mcp` and `workstation` are different routes to an org, so neither outranks the other.
_DOOR_RANK = {"knowledge": 0, "mcp": 1, "workstation": 1, "build": 2}
_DOOR_NEEDS = {
    "knowledge": "these skill files",
    "mcp": "a Salesforce MCP Server connector on a prepared org",
    "workstation": ("the `sf` CLI or Python, and the repository files a step names "
                    "(plugin or clone)"),
    "build": "a full clone with the build toolchain (the `toolchain` skill)",
}
#: What a door reads as in the Needs line of the skill that opens it, which must not ask for
#: what it is there to set up.
_SELF_NEEDS = {
    "toolchain": {"build": "a full clone; this skill sets up the build toolchain"},
    "setup": {"workstation": ("the `sf` CLI, Python and the repository files (plugin or clone); "
                              "this skill sets up what is missing")},
}
NEEDS_BEGIN = "<!-- BEGIN GENERATED: needs -->"
NEEDS_END = "<!-- END GENERATED: needs -->"
_METADATA_KEY = re.compile(r"^  ([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*?))?[ \t]*$")
_YAML_TIMESTAMP = (r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}(?:[Tt]|[ \t]+)"
                   r"[0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]*)?"
                   r"(?:[ \t]*(?:Z|[-+][0-9]{1,2}(?::[0-9]{2})?))?")
_YAML_NON_STRINGS = {"null", "~", "true", "false", "yes", "no", "y", "n", "on", "off",
                     ".nan", ".inf", "-.inf", "+.inf"}


@dataclass
class Skill:
    id: str
    area: str
    title: str
    router: str
    min_door: str
    full_doors: tuple[str, ...]
    index_note: str = ""
    #: The need ids it declares: None without the key, () for "none".
    org_needs: tuple[str, ...] | None = None


@dataclass
class IndexResult:
    #: repo-relative path -> (current text, generated text); equal when nothing changes.
    files: dict[str, tuple[str, str]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def _metadata_scalar(value: str) -> str:
    """A one-line metadata value, by the rules analyze_agent_tooling.py's _discovery_scalar
    reads front matter with, except that a double-quoted value takes only two escapes.

    Double-quoted is JSON with only the `\\"` and `\\\\` escapes, and nothing after the
    closing quote; single-quoted doubles its quotes; plain may not be anything YAML
    would read as another type or as structure. Anything else raises ValueError.
    """
    if value.startswith('"'):
        if re.search(r'\\[^"\\]', value.replace("\\\\", "")):
            # Only \" and \\ : other escapes (\n, \u2028, a lone \ud800) would decode to
            # text that splits a table row or that UTF-8 can't hold.
            raise ValueError('escape only `"` and `\\` (as \\" and \\\\)')
        try:
            parsed = json.loads(value)
        except ValueError:
            raise ValueError("use a JSON-compatible double-quoted string") from None
        if not isinstance(parsed, str):
            raise ValueError("expected a string")
        if parsed and parsed.splitlines() != [parsed]:
            # A raw separator such as U+2028 would still split a table row.
            raise ValueError("no line breaks: keep the value on one line")
        return parsed
    if value.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", value):
            raise ValueError("malformed single-quoted string")
        return value[1:-1].replace("''", "'")
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    if (not value or value[0] in "#,[]{}&*!|>%@`"
            or re.match(r"[-?:](?:\s|$)", value)
            or re.search(r":(?:\s|$)", value)
            or re.fullmatch(_YAML_TIMESTAMP, value)
            or value.lower() in _YAML_NON_STRINGS
            or re.fullmatch(r"[-+]?(?:\d[\d.eE+_:/-]*|0[xX][0-9a-fA-F_]+|0[oO][0-7_]+"
                            r"|0[bB][01_]+|\.\d+(?:[eE][-+]?\d+)?)", value)):
        raise ValueError("quote it: as a plain value YAML would not read it as this string")
    return value


def parse_doors(meta: dict[str, str]) -> tuple[str, tuple[str, ...]]:
    """`(min_door, full_doors)` from a skill's metadata, or ValueError naming the key and value.

    `min_door` is what a person needs to read the skill and plan from it; `full_doors` (comma-separated
    with no spaces) are the setups it works fully in. `mcp` in `full_doors` needs an
    `mcp_measured` date (YYYY-MM-DD) of the live check that says so. `build` implies
    `workstation`, so listing both is refused; `min_door` may not rank above every full door.
    Unless it is `knowledge`, `min_door` must be a door `full_doors` opens (`build` opens
    `workstation`; `mcp` and `workstation` are separate routes and neither opens the other), so
    the Needs line never asks an MCP-only reader for a workstation just to read.
    """
    for key in ("min_door", "full_doors"):
        if not meta.get(key):
            raise ValueError(f"metadata {key} is missing: set it to a door "
                             f"({', '.join(DOORS)})")
    min_door, raw = meta["min_door"], meta["full_doors"]
    if min_door not in DOORS:
        raise ValueError(f"metadata min_door {min_door!r} is not one of {', '.join(DOORS)}")
    full = tuple(raw.split(","))
    for door in full:
        if door not in DOORS:
            raise ValueError(f"metadata full_doors {raw!r} holds {door!r}, which is not one of "
                             f"{', '.join(DOORS)} (comma-separated, no spaces)")
    if len(set(full)) != len(full):
        raise ValueError(f"metadata full_doors {raw!r} repeats a door")
    if "knowledge" in full and len(full) > 1:
        raise ValueError(f"metadata full_doors {raw!r} lists knowledge with another door: "
                         f"knowledge means the skill files alone, so list the other doors only")
    if "build" in full and "workstation" in full:
        raise ValueError(f"metadata full_doors {raw!r} lists build and workstation: build "
                         f"implies workstation, so list build alone")
    if _DOOR_RANK[min_door] > max(_DOOR_RANK[door] for door in full):
        raise ValueError(f"metadata min_door {min_door!r} ranks above every full_doors "
                         f"entry ({raw!r}); a skill's minimum cannot exceed its full setup")
    opened = set(full) | ({"workstation"} if "build" in full else set())
    if min_door != "knowledge" and min_door not in opened:
        raise ValueError(f"metadata min_door {min_door!r} is not a door full_doors {raw!r} opens: "
                         f"mcp and workstation are separate routes, so a reader at the minimum "
                         f"must be able to use the full setup (build opens workstation, not mcp)")
    if "mcp" not in full and "mcp_measured" in meta:
        raise ValueError(f"metadata mcp_measured {meta['mcp_measured']!r} is set but full_doors "
                         f"{raw!r} has no mcp door: the date belongs only to a skill measured "
                         f"through the MCP Server, so remove it or add the door")
    if "mcp" in full:
        measured = meta.get("mcp_measured", "")
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", measured):
                raise ValueError(measured)
            datetime.date.fromisoformat(measured)  # a real calendar date, not 2026-02-30
        except ValueError:
            raise ValueError(f"metadata mcp_measured {measured!r} must be the YYYY-MM-DD date "
                             f"of the live check that put mcp in full_doors {raw!r}") from None
    return min_door, full


def door_label(min_door: str, full_doors: tuple[str, ...]) -> str:
    """The router's Needs cell: `min \u2192 full` (several full doors joined with ", "), or the
    one door when the minimum is the only full door."""
    if full_doors == (min_door,):
        return min_door
    return f"{min_door} \u2192 {', '.join(full_doors)}"


#: A command that names the repository root from the skill's folder, as a path or a PYTHONPATH.
_ROOT_IN_COMMAND = re.compile(r'"<skill_dir>/\.\./\.\.[/"]')


def _names_root(root: Path, skill_id: str, listed: set[str] | None) -> bool:
    """Whether a page of the skill has such a command. The Needs line's own words do not match."""
    for rel in [f"{SKILLS_DIR}/{skill_id}/SKILL.md",
                *_folder_files(root, skill_id, set(), listed)]:
        if _ROOT_IN_COMMAND.search(_read_skill_file(root / rel)):
            return True
    return False


def needs_line(min_door: str, full_doors: tuple[str, ...], *, repo_url: str,
               skill_id: str = "", root_in_commands: bool = False) -> str:
    """The generated "Needs" line for a skill's SKILL.md. `repo_url` is the manifest's.

    A skill that opens a door says so instead (`_SELF_NEEDS`). The link is to
    `tree/main` on purpose: the public reading copy of the repository is the current line.
    Several full doors are joined with " or " in the order `full_doors` lists them.
    `root_in_commands`: the skill's commands name the root as `<skill_dir>/../..`, so the line says so.
    """
    phrases = {**_DOOR_NEEDS, **_SELF_NEEDS.get(skill_id, {})}
    if full_doors == ("knowledge",):
        # `knowledge` stands alone (parse_doors refuses it beside another door), so a
        # knowledge-only skill has no setup and no paths outside its folder to name.
        return f"**Needs:** {phrases['knowledge']} only."
    run = " or ".join(phrases[door] for door in full_doors)  # in the order they were listed
    url = repo_url.rstrip("/") + "/tree/main/"
    how = " (`<skill_dir>/../..` in commands)" if root_in_commands else ""
    outside = f"Other paths: from the plugin's or clone's root{how}, else <{url}>."
    if full_doors == (min_door,):
        return f"**Needs:** To read, plan and run every step: {run}. {outside}"
    return (f"**Needs:** To read and plan: {phrases[min_door]}. To run every step: {run}. "
            f"{outside}")


def skill_metadata(skill_md: Path) -> dict[str, str]:
    """The front-matter `metadata:` map of a SKILL.md: two-space keys, one-line values.

    Only the keys the indexes, the manifest's `version`, the section check
    (`writes_org`), the script contract check (`destructive`, which like `writes_org` has
    "true" as its only value) and the org needs file (`org_needs`) use are decoded; others must
    still be one-line `  key: value` lines. Comment lines are skipped. No map gives {}. Raises ValueError, naming the
    line, for anything else.
    """
    lines = _read_skill_file(skill_md).lstrip("﻿").splitlines()
    if not lines or lines[0].rstrip() != "---":
        raise ValueError("no YAML front matter")
    close = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if close is None:
        raise ValueError("its front matter is not closed with `---`")
    front = lines[1:close]
    starts = [i for i, line in enumerate(front) if re.fullmatch(r"metadata:[ \t]*", line)]
    if len(starts) > 1:
        raise ValueError("more than one `metadata:` key")
    if not starts:
        return {}
    found: dict[str, str] = {}
    for line in front[starts[0] + 1:]:
        if not line.strip() or re.match(" *#", line):
            continue  # a comment does not end the map: YAML reads on below it (and refuses a tab before it)
        if not line[0].isspace():
            break
        match = _METADATA_KEY.match(line)
        if not match:
            raise ValueError(f"{line.strip()!r} under `metadata:` is not a one-line "
                             f"`  key: value` (two-space indent)")
        key, value = match.group(1), match.group(2) or ""
        if key in found:
            raise ValueError(f"metadata key {key!r} appears twice")
        found[key] = value
    out = {}
    for key in (*_REQUIRED_METADATA, "index_note", "version", "writes_org", "destructive",
                "mcp_measured", "org_needs"):
        if found.get(key):
            try:
                out[key] = _metadata_scalar(found[key])
            except ValueError as exc:
                raise ValueError(f"metadata {key}: {exc}") from None
    if "mcp_measured" in found and not found["mcp_measured"]:
        # An empty `mcp_measured:` is still a key that is present: keep it, so parse_doors
        # refuses it the way it refuses a set one on a skill without an mcp door.
        out["mcp_measured"] = ""
    if "org_needs" in found and not found["org_needs"]:
        out["org_needs"] = ""  # present and empty: parse_org_needs refuses it
    if "writes_org" in found and out.get("writes_org") != "true":
        raise ValueError('metadata writes_org: the only value is "true"; omit the key '
                         "for a skill that does not guide writes to an org")
    if "destructive" in found and (out.get("destructive") != "true" or "writes_org" not in out):
        raise ValueError('metadata destructive: the only value is "true", beside writes_org: '
                         '"true"; omit the key for a skill that does not delete or overwrite '
                         "data in an org")
    return out


# --- Org needs: what an org must hold before a skill's commands and scripts run -------------

ORG_NEEDS = "config/org_needs.json"
ORG_DEFINITIONS = "orgs"
#: Where a declaring skill's generated file goes, inside its folder.
ORG_NEEDS_FILE = "references/org-needs.md"
ORG_NEEDS_BEGIN = ("<!-- BEGIN GENERATED: org needs (the whole file, by "
                   "scripts/ai/generate_skill_manifest.py; edit the skill's org_needs key or "
                   "config/org_needs.json) -->")
ORG_NEEDS_END = "<!-- END GENERATED: org needs -->"
#: A line that is an org needs BEGIN marker and nothing else: the one above however the
#: words in its brackets change, and the bare one a SKILL.md body used to hold. The words
#: hold no `>`, so the line is one comment with nothing after it, and no carriage return.
#: `_is_org_needs_file` says what makes a file the generator's.
_ORG_NEEDS_MARKER = re.compile(r"<!-- BEGIN GENERATED: org needs(?: \([^>\r]*\))? -->")
#: The line a declaring skill's Needs region ends with.
ORG_NEEDS_POINTER = (f"**Org needs:** run the queries in [org-needs.md]({ORG_NEEDS_FILE}) before "
                     "the first command.")
#: What the block calls this repository, before a need's `source` phrase and its paths.
_PROJECT = "Revenue Cloud Base Foundations"
#: Skills that write to an org and may still lack the `org_needs` key. None is left; a test in
#: tests/test_generate_skill_manifest.py fails while a skill is named here.
ORG_NEEDS_NOT_DECLARED_YET = frozenset()
_NEED_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_API_NAME = r"[A-Za-z][A-Za-z0-9_]*"
#: look_for type -> (object queried, field matched, fields selected, file under `from`).
#: A license has no file in a repository, so it takes `scratch_feature` or neither.
_NAMED = {
    "apex_class": ("ApexClass", "Name", "Name", "classes/{0}.cls"),
    "flow": ("FlowDefinitionView", "ApiName", "ApiName, IsActive", "flows/{0}.flow-meta.xml"),
    "permission_set": ("PermissionSet", "Name", "Name",
                       "permissionsets/{0}.permissionset-meta.xml"),
    "object": ("EntityDefinition", "QualifiedApiName", "QualifiedApiName",
               "objects/{0}/{0}.object-meta.xml"),
    "license": ("PermissionSetLicense", "DeveloperName", "DeveloperName", None),
}
LOOK_FOR_TYPES = (*_NAMED, "field", "record")
_ORG_NEEDS_LEAD = ("This skill's commands and scripts read, call or depend on each thing below, "
                   "so check them before the first one runs. Each query is a read and runs with "
                   "plain `sf data query` (no Tooling API flag).")
_ORG_NEEDS_CLOSE = ("Fewer rows than shown, or `IsActive` false: the need is not met. Say which "
                    "need and where it comes from, and do not run the steps that use it until "
                    "the person chooses. A query that fails: could not tell; say so, and do not "
                    "count it as present. Unless a row says otherwise, the queries were measured "
                    "as an admin user; as another user, treat an empty result as could not tell. "
                    "A met need shows the thing exists, not that the skill will work.")
#: Ends the "When present" cell of a need whose basis is `derived`.
_NOT_MEASURED = "; not measured on an org"


def parse_org_needs(meta: dict[str, str]) -> tuple[str, ...] | None:
    """The need ids a skill's metadata declares: None without the key, () for `"none"`.

    Raises ValueError, naming the value, for an empty value, a malformed or repeated id, or
    `none` beside another id.
    """
    if "org_needs" not in meta:
        return None
    raw = meta["org_needs"]
    if raw == "none":
        return ()
    ids = tuple(raw.split(","))
    for need in ids:
        if not _NEED_ID.fullmatch(need):
            raise ValueError(f"metadata org_needs {raw!r} holds {need!r}, which is not a need "
                             f"id: write ids from {ORG_NEEDS} (lower-case letters, digits "
                             f"and hyphens), comma-separated with no spaces, or \"none\"")
    if "none" in ids:
        raise ValueError(f"metadata org_needs {raw!r} lists none with a need: none means the "
                         f"org must hold nothing a query can show, so it stands alone")
    if len(set(ids)) != len(ids):
        raise ValueError(f"metadata org_needs {raw!r} repeats a need")
    return ids


def _look_for_kind(item: dict) -> str:
    return next(key for key in item if key in LOOK_FOR_TYPES)


def _look_for_problem(item: object, basis: object) -> str | None:
    """Why one `look_for` item cannot be used, or None."""
    if not isinstance(item, dict):
        return "is not an object"
    kinds = [key for key in item if key in LOOK_FOR_TYPES]
    if len(kinds) != 1 or set(item) - {kinds[0], "from", "scratch_feature"}:
        return (f"takes exactly one of {', '.join(LOOK_FOR_TYPES)}, and beside it at most "
                f"`from` or `scratch_feature`")
    kind, value = kinds[0], item[kinds[0]]
    if kind == "record":
        where = value.get("where") if isinstance(value, dict) else None
        if (not isinstance(value, dict) or set(value) != {"sobject", "where"}
                or not isinstance(value["sobject"], str)
                or not re.fullmatch(_API_NAME, value["sobject"])
                or not isinstance(where, dict) or not where
                or not all(re.fullmatch(rf"{_API_NAME}(?:\.{_API_NAME})*", key)
                           and isinstance(text, str) and text
                           and not re.search(r"['\\`|\r\n]", text)
                           for key, text in where.items())):
            return ('record takes {"sobject": "<API name>", "where": {"<field>": "<text>"}}, '
                    "with no quote, backslash, backtick, pipe or line break in the text")
    elif kind == "field":
        if not isinstance(value, str) or not re.fullmatch(rf"{_API_NAME}\.{_API_NAME}", value):
            return "field takes `Object.Field`"
    elif not isinstance(value, str) or not re.fullmatch(_API_NAME, value):
        return f"{kind} takes one API name"
    for key in ("from", "scratch_feature"):
        if key in item and not (isinstance(item[key], str) and item[key].strip()):
            return f"`{key}` must be a non-empty string"
    if "from" in item and "scratch_feature" in item:
        return "names both `from` and `scratch_feature`; give the one it comes from"
    if "from" in item and kind == "license":
        return "is a license, which no folder provides: use `scratch_feature`, or neither"
    if "from" not in item and "scratch_feature" not in item and basis != "measured":
        return ("names neither `from` nor `scratch_feature`, so nothing here can check it: "
                'its need must have basis "measured"')
    return None


def _need_problems(need: object) -> list[str]:
    """What is wrong with one registry entry's shape (not with where its things come from)."""
    if not isinstance(need, dict):
        return ["is not an object"]
    problems = []
    allowed = {"title", "look_for", "source", "basis", "measured"}
    if set(need) - allowed:
        problems.append(f"has unknown key(s) {', '.join(sorted(set(need) - allowed))}")
    for key in ("title", "source"):
        text = need.get(key)
        if not isinstance(text, str) or not text.strip() or text.splitlines() != [text]:
            problems.append(f"`{key}` must be one line of text")
    basis = need.get("basis")
    if basis not in ("measured", "derived"):
        problems.append('`basis` must be "measured" or "derived"')
    measured = need.get("measured")
    if basis == "measured" and not (isinstance(measured, str) and measured.strip()
                                    and measured.splitlines() == [measured]):
        problems.append('a "measured" need gives `measured`: the date, release and org shape')
    if basis == "derived" and "measured" in need:
        problems.append('`measured` belongs only to a need whose basis is "measured"')
    look_for = need.get("look_for")
    if not isinstance(look_for, list) or not look_for:
        return [*problems, "`look_for` must be a non-empty list"]
    seen = []
    for number, item in enumerate(look_for, start=1):
        problem = _look_for_problem(item, basis)
        if problem:
            problems.append(f"look_for item {number} {problem}")
            continue
        key = (_look_for_kind(item), json.dumps(item[_look_for_kind(item)], sort_keys=True))
        if key in seen:
            problems.append(f"look_for item {number} repeats an earlier item")
        seen.append(key)
    return problems


def _files_under(root: Path, folder: str) -> set[str]:
    """Repo-relative files under `folder`: what git tracks or would add, or outside a work
    tree every file on disk."""
    listed = _listed_files(root, folder)
    if listed is None:
        listed = {path.relative_to(root).as_posix() for path in (root / folder).rglob("*")
                  if path.is_file()} if (root / folder).is_dir() else set()
    return listed


def _scratch_features(root: Path) -> set[str]:
    """Every feature named in the `features` list of an org definition under `orgs/`."""
    features: set[str] = set()
    for rel in sorted(_files_under(root, ORG_DEFINITIONS)):
        if not rel.endswith(".json"):
            continue
        try:
            listed = json.loads((root / rel).read_text(encoding="utf-8")).get("features")
        except (OSError, ValueError, AttributeError):
            continue  # not an org definition this check can read
        if isinstance(listed, list):
            features.update(item for item in listed if isinstance(item, str))
    return features


def _origin_problem(root: Path, item: dict, cache: dict) -> str | None:
    """Why a `look_for` item does not come from where it says, or None.

    `from` is a folder of this repository that must hold the file its type maps to; a
    record's values must be one row of `<sobject>.csv` there. `scratch_feature` must be a
    feature of an org definition. An item with neither is not checked here.
    """
    kind = _look_for_kind(item)
    value = item[kind]
    if "scratch_feature" in item:
        if "features" not in cache:
            cache["features"] = _scratch_features(root)
        if item["scratch_feature"] not in cache["features"]:
            return (f"scratch feature {item['scratch_feature']!r} is in no org definition "
                    f"under {ORG_DEFINITIONS}/")
        return None
    if "from" not in item:
        return None
    folder = item["from"]
    parts = folder.split("/")
    if folder.startswith("/") or "\\" in folder or any(p in ("", ".", "..") for p in parts):
        return f"`from` {folder!r} must be a folder path inside the repository, such as force-app"
    if not (root / folder).is_dir():
        return f"`from` {folder!r} is not a folder of this repository"
    if ("from", folder) not in cache:  # a tuple, so a folder named `features` keeps its own key
        cache["from", folder] = _files_under(root, folder)
    files = cache["from", folder]
    if kind == "record":
        rel = f"{folder}/{value['sobject']}.csv"
        if rel not in files:
            return f"{rel} does not exist, so no file there provides the record"
        try:
            with open(root / rel, encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        except (OSError, ValueError, csv.Error) as exc:
            return f"{rel} cannot be read ({exc})"
        if not any(all(row.get(key) == text for key, text in value["where"].items())
                   for row in rows):
            return f"{rel} has no row with {value['where']}"
        return None
    if kind == "field":
        entity, name = value.split(".")
        wanted = f"objects/{entity}/fields/{name}.field-meta.xml"
    else:
        wanted = _NAMED[kind][3].format(value)
    if not any(rel.endswith("/" + wanted) for rel in files):
        return f"no {wanted} under {folder}/ (renamed, moved or deleted?)"
    return None


def _no_repeated_keys(pairs: list[tuple[str, object]]) -> dict:
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError(f"key {repeated[0]!r} appears twice in one object")
    return dict(pairs)


def _strings(value: object) -> Iterator[str]:
    """Every string in a decoded JSON value, keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _encodes(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def check_org_needs(root: Path, skills: list[Skill], complete: bool = True
                    ) -> tuple[dict[str, dict], list[str]]:
    """The registry's needs by id, and every problem with it and with the skills' use of it.

    No registry file is an empty registry. `complete` is False when some skill could not be
    read, and then a need no skill names is not reported, since the unread skill may name it.
    """
    declared = [(skill, need) for skill in skills for need in skill.org_needs or ()]
    path = root / ORG_NEEDS
    needs: dict[str, dict] = {}
    if path.is_file():
        try:
            registry = json.loads(path.read_text(encoding="utf-8"),
                                  object_pairs_hook=_no_repeated_keys)
        except (OSError, ValueError) as exc:
            return {}, [f"{ORG_NEEDS}: cannot be read ({exc})"]
        # JSON can spell half of a surrogate pair (`\ud800`), which no file can hold.
        if not all(_encodes(text) for text in _strings(registry)):
            return {}, [f"{ORG_NEEDS}: holds text that is not valid UTF-8 (an unpaired "
                        f"surrogate escape such as \\ud800)"]
        if (not isinstance(registry, dict) or set(registry) != {"version", "needs"}
                or type(registry["version"]) is not int or registry["version"] != 1
                or not isinstance(registry["needs"], dict)):
            return {}, [f'{ORG_NEEDS}: must be {{"version": 1, "needs": {{...}}}}']
        needs = registry["needs"]
    problems = []
    cache: dict = {}
    for need_id, need in needs.items():
        found = _need_problems(need)
        if not _NEED_ID.fullmatch(need_id) or need_id == "none":
            found.insert(0, "is not a usable id (lower-case letters, digits and hyphens; "
                            "not none)")
        if not found:
            found = [f"look_for item {number} {problem}"
                     for number, item in enumerate(need["look_for"], start=1)
                     if (problem := _origin_problem(root, item, cache))]
        problems += [f"{ORG_NEEDS}: need {need_id!r} {problem}" for problem in found]
    for skill, need_id in declared:
        if need_id not in needs:
            problems.append(f"{SKILLS_DIR}/{skill.id}/SKILL.md: metadata org_needs names "
                            f"{need_id!r}, which {ORG_NEEDS} does not define; name an id "
                            f"that it defines, or add this one there")
    if complete:
        named = {need_id for _, need_id in declared}
        problems += [f"{ORG_NEEDS}: need {need_id!r} is named by no skill; remove it, or "
                     f"declare it in the skill that needs it" for need_id in needs
                     if need_id not in named]
    return needs, problems


def need_steps(need: dict) -> list[tuple[str, list[dict]]]:
    """(look_for type, its items) for each query of a need, in `look_for` order. Things of one
    named type share a query; a field and a record each have their own."""
    steps: list[tuple[str, list[dict]]] = []
    grouped: dict[str, list[dict]] = {}
    for item in need["look_for"]:
        kind = _look_for_kind(item)
        if kind in grouped:
            grouped[kind].append(item)
            continue
        steps.append((kind, [item]))
        if kind in _NAMED:
            grouped[kind] = steps[-1][1]
    return steps


def need_queries(need: dict) -> list[tuple[str, str]]:
    """(query, what it returns when the need is met) for each of `need_steps(need)`."""
    queries = []
    for kind, items in need_steps(need):
        value = [item[kind] for item in items] if kind in _NAMED else items[0][kind]
        if kind == "record":
            where = " AND ".join(f"{key} = '{text}'" for key, text in value["where"].items())
            queries.append((f"SELECT Id FROM {value['sobject']} WHERE {where}",
                            "at least 1 row"))
        elif kind == "field":
            entity, name = value.split(".")
            queries.append(("SELECT QualifiedApiName FROM FieldDefinition WHERE "
                            f"EntityDefinition.QualifiedApiName = '{entity}' AND "
                            f"QualifiedApiName = '{name}'", "1 row"))
        else:
            sobject, key, select, _ = _NAMED[kind]
            one = len(value) == 1
            match = (f"= '{value[0]}'" if one
                     else "IN (" + ",".join(f"'{name}'" for name in value) + ")")
            rows = "1 row" if one else f"{len(value)} rows"
            if kind == "flow":
                rows += " with `IsActive` true" if one else ", each with `IsActive` true"
            queries.append((f"SELECT {select} FROM {sobject} WHERE {key} {match}", rows))
    return queries


def org_needs_block(ids: tuple[str, ...], needs: dict[str, dict]) -> list[str]:
    """The lines between the org needs markers: one table row per declared need, then
    what to do when a need is not met. It names paths and scratch features, never a flag,
    and says so in the row of a need whose queries were not measured (basis `derived`)."""
    rows = []
    for need_id in ids:
        need = needs[need_id]
        queries = need_queries(need)
        paths = list(dict.fromkeys(item["from"] for item in need["look_for"] if "from" in item))
        features = list(dict.fromkeys(item["scratch_feature"] for item in need["look_for"]
                                      if "scratch_feature" in item))
        origin = need["source"]
        if paths:
            origin = f"{_PROJECT}: {origin} ({', '.join(f'`{p}`' for p in paths)})"
        if features:
            origin += ("; a scratch org gets it from the scratch feature"
                       f"{'s' if len(features) > 1 else ''} "
                       f"{', '.join(f'`{f}`' for f in features)}")
        rows.append("| " + " | ".join(_cell(cell) for cell in (
            need["title"], " and ".join(f"`{query}`" for query, _ in queries),
            ", and ".join(present for _, present in queries)
            + (_NOT_MEASURED if need["basis"] == "derived" else ""), origin)) + " |")
    return [_ORG_NEEDS_LEAD, "", "| Need | Query | When present | Where it comes from |",
            "|---|---|---|---|", *rows, "", _ORG_NEEDS_CLOSE]


def _is_org_needs_file(text: str) -> bool:
    """Whether `text` is a file the generator wrote, and so may write over: it opens as
    `org_needs_file` writes one, with a `# ` heading, a blank line and an org needs BEGIN
    marker as its third line. Nothing below the third line is read, and no Markdown is
    parsed, so a marker a person's own notes quote (in a code fence, a comment, or plainly
    further down) does not hand their file to the generator. A line ends at a line feed,
    with or without a carriage return before it; a carriage return anywhere else in the
    heading line is refused, since some readers would start a new line there."""
    head = [line.removesuffix("\r") for line in text.split("\n")[:3]]
    return (len(head) == 3 and head[0].startswith("# ") and "\r" not in head[0]
            and head[1] == "" and _ORG_NEEDS_MARKER.fullmatch(head[2]) is not None)


def org_needs_file(ids: tuple[str, ...], needs: dict[str, dict]) -> str:
    """The whole text of a declaring skill's `references/org-needs.md`."""
    return "\n".join(["# Org needs", "", ORG_NEEDS_BEGIN, *org_needs_block(ids, needs),
                      ORG_NEEDS_END, ""])


# A fence may sit in a list item: indented, or on the item's marker line.
_FENCE = re.compile(r"^[ \t]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_BREAK = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_CODE = re.compile(r"^(?: {4}|\t)")
# A list item, block quote or table row. The lines after it continue it (unindented ones
# only until a blank line), so an underline under them is a thematic break, not a setext
# heading.
_CONTAINER = re.compile(r"^ {0,3}(?:[-+*>|]|\d{1,9}[.)])(?:[ \t]|$)")


def _blank_closed_comments(line: str) -> str:
    """Blank each `<!-- ... -->` that opens and closes on this line, keeping columns.

    A comment that is still open at the line's end is left for the caller, which opens
    an HTML block only when the line starts with one (CommonMark type 2).
    """
    start = line.find("<!--")
    while start != -1:
        end = line.find("-->", start + 4)
        if end == -1:
            break
        line = line[:start] + " " * (end + 3 - start) + line[end + 3:]
        start = line.find("<!--", end + 3)
    return line


class _Line(NamedTuple):
    """A line of a skill's Markdown body that is real content (see `_content_lines`)."""
    index: int  # position in the list of lines the walker was given
    text: str  # the line with each closed `<!-- ... -->` blanked, columns kept
    level: int  # heading level (ATX or setext), 0 when the line is not a heading
    title: str  # the heading's text, "" when it is not a heading
    atx: bool  # a `#` heading on this line, rather than a setext underline


def _content_lines(lines: list[str]) -> Iterator[_Line]:
    """Each line of a skill's body that is real content, in order, front matter skipped.

    The one walker every SKILL.md scanner here reads lines through (the section gate, the
    first-heading search and the Needs-region scan), so they cannot disagree about what is
    content. Lines inside, opening or closing a fenced code block are not content, nor are
    lines inside an HTML comment opened outside a fence; a line that opens one is yielded
    blank, and a line that closes one is yielded with the comment blanked. A backtick run
    with another backtick after it on the line is a code span, not a fence; outside a list
    item, a fence opener or closer indented four spaces is text, not a fence line. ATX
    headings may be indented up to three spaces and carry closing hashes; setext (`===` /
    `---` under a paragraph line) count as level 1 and 2, reported on the underline. An
    underline under a list item, block quote or table row, or with no paragraph above it, is
    not a heading. A leading byte-order mark does not hide the front matter.
    """
    start = 0
    if lines and lines[0].lstrip("\ufeff").rstrip() == "---":
        start = next((i + 1 for i in range(1, len(lines)) if lines[i].rstrip() == "---"), 0)
    fence, comment, paragraph, container, after_blank = None, False, None, False, False
    fence_in_item = False
    for index in range(start, len(lines)):
        line = lines[index].rstrip("\r")
        if comment:  # inside an HTML comment opened outside a fence
            if "-->" not in line:
                continue
            comment, line = False, " " * (line.index("-->") + 3) + line[line.index("-->") + 3:]
        if fence:
            match = _FENCE_CLOSE.match(line)
            if match and not fence_in_item and _CODE.match(line):
                match = None  # indented four spaces at top level: content, not a closer
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = None
            continue
        match = _FENCE.match(line)
        if match and match.group(1)[0] == "`" and "`" in line[match.end():]:
            match = None  # a backtick after the opener makes a code span, not a fence
        if match and not container and _CODE.match(line):
            match = None  # indented four spaces outside a list item: code or paragraph text
        if match:  # an indented fence stays inside its list item
            fence, paragraph = match.group(1), None
            container, after_blank = container and line[:1] in " \t", False
            fence_in_item = container or line.lstrip()[:1] not in "`~"  # indented or on a marker line
            continue
        line = _blank_closed_comments(line)
        if re.match(r" {0,3}<!--", line):  # only a line that starts an HTML block opens one
            comment, line = True, ""
        level, text = 0, ""
        atx, setext = _ATX.match(line), _SETEXT.match(line)
        if atx:
            level, text = len(atx.group(1)), (atx.group(2) or "").strip()
        elif setext and paragraph is not None:  # the paragraph line above is the heading
            level, text = (1 if setext.group(1)[0] == "=" else 2), paragraph
        blank = not line.strip()
        if level or _BREAK.match(line):
            paragraph, container = None, False
        elif blank:
            paragraph = None
        elif _CONTAINER.match(line):
            paragraph, container = None, True
        elif container and (not after_blank or line[:1] in " \t"):
            pass  # continues the list item, quote or table
        elif paragraph is None and not _CODE.match(line):
            paragraph, container = line.strip(), False  # other lines continue the paragraph
        after_blank = blank
        yield _Line(index, line, level, text, bool(atx))


def section_problems(skill_md: Path, writes_org: bool) -> list[str]:
    """What a SKILL.md body lacks: a `## Validation Checks` section always, and an
    `### Org read-back` inside it exactly when its metadata sets writes_org: "true".

    Headings are read by `_content_lines`, so those in fenced code blocks or HTML comments
    do not count; a `#` or `##` heading ends the section an `### Org read-back` must sit in.
    """
    lines = _read_skill_file(skill_md).split("\n")
    section, checks, read_back, stray_read_back = None, False, False, False
    for line in _content_lines(lines):
        if line.level in (1, 2):
            section = line.title
            checks = checks or (line.level == 2 and line.title == "Validation Checks")
        elif line.level == 3 and line.title == "Org read-back":
            if section == "Validation Checks":
                read_back = True
            else:
                stray_read_back = True
    problems = []
    if not checks:
        problems.append("add a `## Validation Checks` section (see skill-authoring)")
    if writes_org and checks and not read_back and not stray_read_back:
        problems.append('its metadata sets writes_org: "true", so add an `### Org read-back` '
                        "under `## Validation Checks` (query, what to wait for, comparison)")
    if (read_back or stray_read_back) and not writes_org:
        problems.append('it has an `### Org read-back`, so set writes_org: "true" in its '
                        "front-matter `metadata:` map")
    if stray_read_back:
        problems.append("move its `### Org read-back` under `## Validation Checks`")
    return problems


def index_skills(root: Path, listed: set[str] | None = None) -> tuple[list[Skill], list[str]]:
    """Every skill with its index metadata, and a problem for each that lacks it or lacks
    a required section (see section_problems)."""
    skills, problems = [], []
    for skill_id in _skill_ids(root, listed):
        rel = f"{SKILLS_DIR}/{skill_id}/SKILL.md"
        try:
            meta = skill_metadata(root / rel)
        except ValueError as exc:
            problems.append(f"{rel}: its metadata cannot be read ({exc})")
            continue
        missing = [key for key in _REQUIRED_METADATA if not meta.get(key)]
        if missing:
            problems.append(f"{rel}: add {', '.join(missing)} to its front-matter `metadata:` "
                            f"map (two-space keys, one-line double-quoted values; area is "
                            f"one of {', '.join(AREAS)}; min_door and full_doors use "
                            f"{', '.join(DOORS)})")
            continue
        try:
            min_door, full_doors = parse_doors(meta)
        except ValueError as exc:
            problems.append(f"{rel}: {exc}")
            continue
        if meta["area"] not in AREAS:
            problems.append(f"{rel}: metadata area {meta['area']!r} is not one of "
                            f"{', '.join(AREAS)}")
            continue
        try:
            org_needs = parse_org_needs(meta)
        except ValueError as exc:
            problems.append(f"{rel}: {exc}")
            continue
        writes_org = meta.get("writes_org") == "true"
        problems += [f"{rel}: {p}" for p in section_problems(root / rel, writes_org)]
        if writes_org and org_needs is None and skill_id not in ORG_NEEDS_NOT_DECLARED_YET:
            problems.append(f'{rel}: metadata org_needs is missing, and a skill with writes_org: '
                            f'"true" must say what the org has to hold first: add org_needs: '
                            f'"<ids from {ORG_NEEDS}>", or "none" when you have read the skill '
                            f'for it and found nothing')
            continue
        skills.append(Skill(skill_id, meta["area"], meta["title"], meta["router"],
                            min_door, full_doors, meta.get("index_note", ""), org_needs))
    return skills, problems


def _by_area(skills: list[Skill]) -> list[tuple[str, list[Skill]]]:
    """(area, its skills sorted by title) for each area that has a skill, in AREAS order."""
    return [(area, sorted((s for s in skills if s.area == area),
                          key=lambda s: (s.title.casefold(), s.id)))
            for area in AREAS if any(s.area == area for s in skills)]


def _anchor(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_router(skills: list[Skill]) -> list[str]:
    """The router's nav line and one table per area."""
    groups = _by_area(skills)
    nav = [f"[{AREAS[area][1]}](#{_anchor(AREAS[area][0])})" for area, _ in groups]
    lines = [item + " ·" for item in nav[:-1]] + nav[-1:]
    for area, members in groups:
        lines += ["", f"### {AREAS[area][0]}", ""]
        if area in AREA_INTROS:
            lines += [*AREA_INTROS[area], ""]
        lines += ["| I need to... | Skill | Needs | Entry Point |",
                  "|-------------|-------|-------|-------------|"]
        lines += [f"| {_cell(s.router)} | {_cell(s.title)} | {door_label(s.min_door, s.full_doors)} | "
                  f"[{s.id}/SKILL.md]({s.id}/SKILL.md) |" for s in members]
    return lines


def render_agents_index(skills: list[Skill]) -> list[str]:
    """One AGENTS.md bullet per area, naming its skills in id order."""
    return [f"- **{AREAS[area][2]}:** " + ", ".join(
        f"`{s.id}`" + (f" ({s.index_note})" if s.index_note else "")
        for s in sorted(members, key=lambda s: s.id))
        for area, members in _by_area(skills)]


def _replace_region(text: str, content: list[str]) -> str:
    """text with the lines between its BEGIN and END markers replaced by content, framed by
    one blank line on each side. Raises ValueError unless each marker appears once, in order.
    Every line counts, a fenced one too: a quoted copy of a marker is refused as a repeat,
    and nothing is written. (These are AGENTS.md and the router, not skill bodies; reading
    them through `_content_lines` would let an unclosed fence above the region hide it.)
    """
    lines = text.split("\n")
    begins = [i for i, line in enumerate(lines) if line.rstrip("\r") == BEGIN]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r") == END]
    if len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
        raise ValueError(f"needs exactly one `{BEGIN}` line followed by one `{END}` line "
                         f"(found {len(begins)} and {len(ends)})")
    return "\n".join(lines[:begins[0] + 1] + ["", *content, ""] + lines[ends[0]:])


def _first_heading(lines: list[str]) -> int | None:
    """Index of the first `# ` (ATX level 1) heading after the front matter, read by
    `_content_lines`, so not in a code fence or an HTML comment."""
    return next((line.index for line in _content_lines(lines)
                 if line.atx and line.level == 1), None)


def _replace_needs(text: str, region_lines: list[str]) -> str:
    """text with the Needs region holding `region_lines`: replaced between its markers, or
    inserted right after the first `# ` heading. Raises ValueError unless it has one of each
    marker (or neither) and, with neither, a heading; and when it holds an org needs marker,
    which the body no longer carries."""
    lines = text.split("\n")
    eol = "\r" if "\r\n" in text else ""
    held = [line + eol for line in region_lines]
    if _first_heading(lines) is None:  # a skill with no title is refused with or without a region
        raise ValueError("has no `# ` heading to put its Needs line after")
    # A marker in a code fence is an example, not the region.
    content = [item.index for item in _content_lines(lines)]
    if any(_ORG_NEEDS_MARKER.fullmatch(lines[i].rstrip("\r"))
           or lines[i].rstrip("\r") == ORG_NEEDS_END for i in content):
        raise ValueError(f"holds an org needs marker; the table is in {ORG_NEEDS_FILE} now, so "
                         f"delete the lines from the BEGIN marker to `{ORG_NEEDS_END}`")
    begins = [i for i in content if lines[i].rstrip("\r") == NEEDS_BEGIN]
    ends = [i for i in content if lines[i].rstrip("\r") == NEEDS_END]
    if begins or ends:
        if len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
            raise ValueError(f"needs exactly one `{NEEDS_BEGIN}` line followed by one "
                             f"`{NEEDS_END}` line (found {len(begins)} and {len(ends)})")
        return "\n".join(lines[:begins[0] + 1] + held + lines[ends[0]:])
    heading = _first_heading(lines)
    region = ["" + eol, NEEDS_BEGIN + eol, *held, NEEDS_END + eol]
    if heading + 1 < len(lines) and lines[heading + 1].rstrip("\r"):
        region.append("" + eol)
    return "\n".join(lines[:heading + 1] + region + lines[heading + 1:])


def _foundations_repo_url(text: str) -> str:
    """The `repo_url` directly under the manifest's top-level `foundations:` section, or "".

    Raises ValueError for a manifest that cannot be parsed.
    """
    # Imported here: skill_manifest.py loads this file for its audit.
    from skill_manifest import parse_manifest_text

    section = parse_manifest_text(text).get("foundations")
    url = section.get("repo_url") if isinstance(section, dict) else None
    return url.strip() if isinstance(url, str) else ""


def render_indexes(root: Path) -> IndexResult:
    """Both indexes regenerated from the skills' metadata.

    On any problem (missing or unreadable metadata, a missing or repeated marker, an org
    need the registry does not define or cannot back) every file's generated text is its
    current text, so nothing is written.
    """
    result = IndexResult()
    listed = _listed_files(root)
    skills, result.problems = index_skills(root, listed)
    needs, needs_problems = check_org_needs(
        root, skills, complete=len(skills) == len(_skill_ids(root, listed)))
    result.problems += needs_problems
    for rel, content in ((AGENTS_INDEX, render_agents_index(skills)),
                         (ROUTER, render_router(skills))):
        try:
            # newline="" keeps every byte outside the markers, line endings included.
            with open(root / rel, encoding="utf-8", newline="") as handle:
                current = handle.read()
        except OSError as exc:
            result.problems.append(f"{rel}: cannot be read ({exc})")
            continue
        try:
            result.files[rel] = (current, _replace_region(current, content))
        except ValueError as exc:
            result.problems.append(f"{rel}: {exc}")
            result.files[rel] = (current, current)
    repo_url = ""
    unparsed = ""
    try:
        repo_url = _foundations_repo_url((root / MANIFEST).read_text(encoding="utf-8"))
    except OSError:
        pass
    except ValueError as exc:
        unparsed = _one_line(str(exc))
    if unparsed:
        result.problems.append(f"{MANIFEST}: cannot parse ({unparsed})")
    elif not repo_url:
        result.problems.append(f"{MANIFEST}: has no `repo_url`, which the Needs lines link to")
    # A line break splits a Needs line, and the next --check accepts it. `|` or `>` first is a
    # block scalar marker that the stdlib fallback read as the value.
    elif repo_url[0] in "|>" or any(c.isspace() or not c.isprintable() for c in repo_url):
        result.problems.append(f"{MANIFEST}: `repo_url` cannot be a link ({ascii(repo_url)}): it holds "
                               f"white space or a control character, or is a block scalar marker")
        repo_url = ""
    for skill in skills:
        rel = f"{SKILLS_DIR}/{skill.id}/SKILL.md"
        if not repo_url:
            break
        try:
            current = _read_skill_file(root / rel, newline="")
            region = [needs_line(skill.min_door, skill.full_doors, repo_url=repo_url,
                                 skill_id=skill.id,
                                 root_in_commands=_names_root(root, skill.id, listed))]
            if skill.org_needs:
                region += ["", ORG_NEEDS_POINTER]
            result.files[rel] = (current, _replace_needs(current, region))
        except ValueError as exc:
            result.problems.append(f"{rel}: {exc}")
        # The file the pointer leads to. Its name is the generator's in every skill.
        rel = f"{SKILLS_DIR}/{skill.id}/{ORG_NEEDS_FILE}"
        try:
            current = _read_skill_file(root / rel, newline="")
        except UnreadableSkillFile as exc:
            if not isinstance(exc.__cause__, FileNotFoundError):
                raise
            current = None
        if not skill.org_needs:
            if current is not None:
                result.problems.append(
                    f"{rel}: this skill declares no org need, and the generator writes that "
                    f"file only for a skill that does; delete it, or rename it if it is yours")
        elif current is not None and not _is_org_needs_file(current):
            result.problems.append(
                f"{rel}: is not a generated org needs file (it does not open with a `# ` "
                f"heading, a blank line and an org needs BEGIN marker), and the generator "
                f"would write over it; rename it")
        elif not needs_problems:
            result.files[rel] = (current or "", org_needs_file(skill.org_needs, needs))
    if result.problems:
        result.files = {rel: (old, old) for rel, (old, _) in result.files.items()}
    return result


def _stage(temp: Path, target: Path, data: bytes) -> None:
    """Put `data` in `temp`, beside `target`, with the target's permissions."""
    temp.write_bytes(data)
    if target.exists():
        shutil.copymode(target, temp)


class PartlyWritten(Exception):
    """A file could not be moved into place. `replaced` were, in order; `pending` were not."""

    def __init__(self, cause: OSError, replaced: list[str], pending: list[str]) -> None:
        super().__init__(str(cause))
        self.replaced, self.pending = replaced, pending


def write_all(root: Path, outputs: list[tuple[str, str]]) -> None:
    """Write every output, leaving no file empty or half-written.

    Every text is encoded before any file is touched, and each is then staged in a
    temporary file beside its target. Only when all of them are on disk is each moved over
    its target, in the order given. A text that does not encode, or a file that cannot be
    staged, raises with every target as it was. A move that fails raises PartlyWritten:
    the files before it are replaced and the rest are not, so the generated files can be
    out of step until the next run, which finishes the job. Several files cannot be
    replaced as one, so there is no undo. (Opening a target for writing would empty it
    first, and a failure after that would leave it empty.) A folder made for a new file
    stays when the run fails; an empty folder is nothing to git.
    """
    encoded = [(Path(os.path.realpath(root / rel)), text.encode("utf-8"))
               for rel, text in outputs]
    staged: list[tuple[Path, Path]] = []
    try:
        for target, data in encoded:
            temp = target.with_name(f".{target.name}.generated-tmp")
            staged.append((temp, target))
            # A skill's first generated reference file may be its first file in references/.
            target.parent.mkdir(parents=True, exist_ok=True)
            _stage(temp, target, data)
        for done, (temp, target) in enumerate(staged):
            try:
                os.replace(temp, target)
            except OSError as exc:
                names = [rel for rel, _ in outputs]
                raise PartlyWritten(exc, names[:done], names[done:]) from exc
    finally:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="report drift and exit 1 instead of writing")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root (default: this script's checkout)")
    args = parser.parse_args(argv)

    manifest = args.root / MANIFEST
    text = manifest.read_text(encoding="utf-8")
    try:
        result = render(text, args.root)
        indexes = render_indexes(args.root)
    except UnreadableSkillFile as exc:
        rel = Path(exc.filename).relative_to(args.root).as_posix()
        print(f"[ERROR] {_one_line(rel)} cannot be read ({exc.strerror})")
        return 1
    # A bad door value fails in both passes (the manifest entry, then the index). Print the
    # index pass's line, which names the SKILL.md path, and drop the manifest pass's repeat.
    index_causes = [p.split(": ", 1)[-1] for p in indexes.problems]
    shown = [p for p in result.problems if not any(c in p for c in index_causes)]
    shown += indexes.problems
    for problem in shown:
        print(f"[ERROR] {problem}")
    problems = bool(result.problems or indexes.problems)

    drift = [(rel, old, new) for rel, (old, new) in indexes.files.items() if old != new]
    if result.text != text:
        drift.insert(0, (MANIFEST, text, result.text))
    if not drift:
        if problems:
            return 1
        print(f"{MANIFEST}, {AGENTS_INDEX} and {ROUTER}: current")
        return 0
    if not args.check and problems:
        print("Nothing written: fix the problems above first.")
        return 1
    if not args.check:
        try:
            write_all(args.root, [(rel, new) for rel, _, new in drift])
        except PartlyWritten as exc:
            print(f"[ERROR] {exc}. Replaced: {', '.join(exc.replaced) or 'none'}. Not replaced: "
                  f"{', '.join(exc.pending)}. The generated files may be out of step until the "
                  f"next run: fix the cause and run this again.")
            return 1
        except (OSError, UnicodeEncodeError) as exc:
            print(f"[ERROR] Nothing written: {exc}")
            return 1
    verb = "is out of date" if args.check else "updated"
    for rel, old, new in drift:
        if rel == MANIFEST:
            print(f"{MANIFEST}: skill list {verb} (changed: "
                  f"{', '.join(result.changed_ids) or 'none'}; "
                  f"added: {', '.join(result.added_ids) or 'none'})")
        elif rel.endswith("/SKILL.md"):
            print(f"{rel}: Needs region {verb}")
        elif rel.endswith(f"/{ORG_NEEDS_FILE}"):
            print(f"{rel}: org needs file {verb}")
        else:
            print(f"{rel}: skill index {verb}")
    if args.check:
        print("Run: python scripts/ai/generate_skill_manifest.py")
        for rel, old, new in drift:
            sys.stdout.writelines(difflib.unified_diff(
                old.splitlines(keepends=True), new.splitlines(keepends=True),
                rel, f"{rel} (generated)", n=1))
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
