#!/usr/bin/env python
"""Print a first-pass `full_doors` proposal for every skill, from the commands it invokes.

`propose(text)` reads markdown and returns `build` when its commands run CumulusCI or the
build harness, `workstation` when they run any other local tool (`sf`, Python scripts, Node,
git), and `knowledge` otherwise. Only commands count: fenced code, inline code, and lines that
begin with a command. Matches are whole words, so `scientific` and `sfdmu_plan` never hit `sf`.

The result is a starting point for a person who reads each skill, not a label: labels never
overstate, and a skill can call a tool for one optional step. `proposals(skills_dir)` reads each
`SKILL.md` and every `.md` and `.py` file beside it.

Run: python scripts/ai/propose_skill_doors.py [--skills-dir .cursor/skills]
Prints one `id<TAB>proposed full_doors` row per skill. Reads files only; writes nothing.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

_WORD = r"(?<![\w./-])(?:{})(?![\w-])"
BUILD = re.compile(_WORD.format(r"cci|prepare_rlm_org") + r"|build_harness/harness\.py")
WORKSTATION = re.compile(
    _WORD.format(r"sf|sfdmu|python3?|pytest|node|npm|npx|pipx|robot|git|gh|bash|sh")
    + r"|(?<![\w-])scripts/[\w./-]+")
_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE = re.compile(r"`([^`\n]+)`")
_COMMAND_LINE = re.compile(
    r"^\s*(?:[$>]\s*)?(?:cci|sf|python3?|pytest|node|npm|npx|pipx|robot|git|gh|bash)\s")


def commands(text: str) -> list[str]:
    """The pieces of `text` that are commands: fenced lines, inline code, command-led lines."""
    found: list[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced or _COMMAND_LINE.match(line):
            found.append(line)
        else:
            found.extend(_INLINE.findall(line))
    return found


def propose(text: str) -> str:
    """`build`, `workstation` or `knowledge`: the strongest door a command in `text` implies."""
    pieces = commands(text)
    if any(BUILD.search(piece) for piece in pieces):
        return "build"
    if any(WORKSTATION.search(piece) for piece in pieces):
        return "workstation"
    return "knowledge"


def proposals(skills_dir: Path) -> list[tuple[str, str]]:
    """`(skill id, proposed full_doors)` for each skill folder holding a SKILL.md, by id."""
    rank = {"knowledge": 0, "workstation": 1, "build": 2}
    rows = []
    for skill_md in sorted(Path(skills_dir).glob("*/SKILL.md")):
        best = "knowledge"
        for path in sorted(skill_md.parent.rglob("*")):
            if path.suffix not in (".md", ".py") or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            door = propose(text) if path.suffix == ".md" else propose(f"```\n{text}\n```")
            if rank[door] > rank[best]:
                best = door
        rows.append((skill_md.parent.name, best))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skills-dir", type=Path, default=REPO_ROOT / ".cursor" / "skills")
    args = parser.parse_args(argv)
    for skill_id, door in proposals(args.skills_dir):
        print(f"{skill_id}\t{door}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
