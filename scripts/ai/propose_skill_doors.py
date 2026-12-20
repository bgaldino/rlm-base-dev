#!/usr/bin/env python
"""Print a first-pass `full_doors` proposal for every skill, from the commands it invokes.

`propose(text)` reads markdown and returns `build` when its commands run CumulusCI or the
build harness, `workstation` when they run any other local tool (`sf`, Python scripts, Node,
git), and `knowledge` otherwise. Only commands count: fenced code, inline code, and lines that
begin with a command; inline code counts only when it starts with a command or a repo script
path, so prose such as `leaf node` never hits. Matches are whole words, so `scientific` and
`sfdmu_plan` never hit `sf`. In a `.py` helper only the string arguments of subprocess-style
calls (found with `ast`) count; its comments, docstrings and other strings do not.

The result is a starting point for a person who reads each skill, not a label: labels never
overstate, and a skill can call a tool for one optional step. `proposals(skills_dir)` reads each
`SKILL.md` and every `.md` and `.py` file beside it.

It proposes only `build`, `workstation` or `knowledge`, never `mcp`: an `mcp` label needs a
dated live measurement, which no command text can show.

Run: python scripts/ai/propose_skill_doors.py [--skills-dir .cursor/skills]
Prints one `id<TAB>proposed full_doors` row per skill. Reads files only; writes nothing.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

_WORD = r"(?<![\w./-])(?:{})(?![\w-])"
BUILD = re.compile(_WORD.format(r"cci|prepare_rlm_org") + r"|build_harness/harness\.py")
WORKSTATION = re.compile(
    _WORD.format(r"sf|sfdmu|python3?|pytest|node|npm|npx|pipx|robot|git|gh|bash|sh")
    + r"|(?<![\w-])scripts/[\w./-]+")
_FENCE = re.compile(r"^\s*(```|~~~)[ \t]*([\w+.-]*)")
#: Fence languages whose lines are shell commands. An unlabeled fence counts too (skills
#: label most command blocks with nothing); json, python, xml, sql, text and the rest are
#: file or output samples, whose words are not commands.
_SHELL_FENCES = {"", "bash", "sh", "shell", "zsh", "console", "shell-session", "shellsession"}
#: The tools a command line or inline code may start with; one list for both patterns below.
_TOOLS = ("cci", "sf", "sfdmu", "python3?", "pytest", "node", "npm", "npx", "pipx", "robot",
          "git", "gh", "bash", "sh", "prepare_rlm_org")
_TOOL_ALT = "|".join(_TOOLS)
_INLINE_COMMAND = re.compile(
    rf"^\s*(?:[$>]\s*)?(?:(?:{_TOOL_ALT})(?![\w-])|(?:\./)?scripts/)")
_SUBPROCESS = {"run", "call", "check_call", "check_output", "Popen", "system", "popen"}
_INLINE = re.compile(r"`([^`\n]+)`")
_COMMAND_LINE = re.compile(rf"^\s*(?:[$>]\s*)?(?:{_TOOL_ALT})\s")


def commands(text: str) -> list[str]:
    """The pieces of `text` that are commands: fenced lines, inline code, command-led lines."""
    found: list[str] = []
    opening = ""
    shell = True
    for line in text.splitlines():
        fence = _FENCE.match(line)
        if fence and not opening:
            opening = fence.group(1)
            shell = fence.group(2).lower() in _SHELL_FENCES
            continue
        if fence and fence.group(1) == opening:
            opening = ""
            continue
        if opening:
            if shell:
                found.append(line)
        elif _COMMAND_LINE.match(line):
            found.append(line)
        else:
            found.extend(piece for piece in _INLINE.findall(line) if _INLINE_COMMAND.match(piece))
    return found


def python_commands(source: str) -> list[str]:
    """The string arguments of subprocess-style calls in Python `source`, each list joined.

    `subprocess.run(["sf", "org", "list"])` gives `sf org list`. Comments, docstrings and
    strings outside such a call are not read; source that does not parse gives nothing.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in _SUBPROCESS:
            continue
        first = node.args[0]
        if isinstance(first, (ast.List, ast.Tuple)):
            parts = [e.value for e in first.elts
                     if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if parts:
                found.append(" ".join(parts))
        elif isinstance(first, ast.Constant) and isinstance(first.value, str):
            found.append(first.value)
    return found


def propose_python(source: str) -> str:
    """The door the subprocess-style calls in Python `source` imply."""
    return _door(python_commands(source))


def propose(text: str) -> str:
    """`build`, `workstation` or `knowledge`: the strongest door a command in `text` implies."""
    return _door(commands(text))


def _door(pieces: list[str]) -> str:
    """The strongest door any command piece implies."""
    if any(BUILD.search(piece) for piece in pieces):
        return "build"
    if any(WORKSTATION.search(piece) for piece in pieces):
        return "workstation"
    return "knowledge"


def proposals(skills_dir: Path) -> list[tuple[str, str]]:
    """`(skill id, proposed full_doors)` for each skill folder holding a SKILL.md, by id.

    The proposal is `build`, `workstation` or `knowledge`; never `mcp`.
    """
    rank = {"knowledge": 0, "workstation": 1, "build": 2}
    rows = []
    for skill_md in sorted(Path(skills_dir).glob("*/SKILL.md")):
        best = "knowledge"
        for path in sorted(skill_md.parent.rglob("*")):
            if path.suffix not in (".md", ".py") or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            door = propose(text) if path.suffix == ".md" else propose_python(text)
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
