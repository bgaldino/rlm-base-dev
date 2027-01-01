#!/usr/bin/env python3
"""Check that what a Cursor rule quotes still stands in the page it quotes.

A rule in `.cursor/rules/` is a short pointer to the page that owns the guidance. It repeats the few
lines an agent must not miss as a Markdown quote, under a line that names the page:

    From `skills/demo/SKILL.md`:

    > - **DO NOT** commit a debug line.

Each quoted block must be one whole block of that page, word for word and with its links as written, so
a changed, shortened or extended source line fails. A block is a list item or a paragraph, up to the next
blank line, list marker, heading or table row. Only whitespace is normalised: wrapped lines are joined
and runs of spaces count as one. The marker (`-`, `3.`) is not compared. The block must stand in the page
exactly once; text in a fenced code block of the page does not count.

Every line of a quote starts with `> ` in column one. Anything that looks like a quote and is not
written so is refused, not skipped, and so are a code fence and an HTML comment anywhere in a rule. It
also fails a rule that quotes nothing or more than MAX_QUOTES blocks, a quote with no source line above
it, and a source that is not a file in `skills/` or the repository's `AGENTS.md` (a link that leads
elsewhere is refused). This is not a Markdown parser: the limits are in
`skills/skill-authoring/references/cursor-rules-and-consumption.md`. Other text outside the quotes is not
compared with anything, so keep guidance out of there.

Usage:
    python scripts/ai/check_rule_quotes.py

Stdlib only.
Exit codes: 0 = every quote matches, 1 = at least one problem (one line each), 2 = no rules to read.
"""
from __future__ import annotations

import argparse
import difflib
import itertools
import os
import posixpath
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RULES = ".cursor/rules"
MAX_QUOTES = 5

SOURCE_LINE = re.compile(r"From `([^`]+)`:\s*")
MARKER = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
# A heading or a table row is a line of its own.
OTHER_BLOCK = re.compile(r"\s*(?:#{1,6}\s|\|)")
# A code fence may open on the line of a list marker.
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(`{3,}(?=[^`]*$)|~{3,})")
# A quote marker that is not in column one: indented, or inside a list item.
INDENTED_QUOTE = re.compile(r"(?:\s|[-*+]\s|\d+[.)]\s)+>")
EMPTY_ITEM = re.compile(r">\s*(?:[-*+]|\d+[.)])\s*")


def items(text: str) -> list[str]:
    """Each block of `text` as one line, without its list marker; fenced code is left out."""
    blocks: list[list[str]] = []
    open_block, fence, deepest = False, "", 0
    for line in text.expandtabs(4).splitlines():
        if fence:
            # Only a run of the same character closes, at least as long as the opener, at most 3 spaces deeper.
            run = line.strip()
            if run.startswith(fence) and not run.strip(fence[0]) and line.index(run) <= deepest:
                fence = ""
            continue
        opening = FENCE.match(line)
        if opening or not line.strip():
            fence, deepest = (opening[1], opening.start(1) + 3) if opening else ("", 0)
            open_block = False
            continue
        marker = MARKER.match(line)
        other = OTHER_BLOCK.match(line)
        if marker or other or not open_block:
            blocks.append([])
        open_block = not other
        blocks[-1].append(line[marker.end():] if marker else line)
    return [" ".join(" ".join(block).split()) for block in blocks]


def refusals(text: str) -> list[str]:
    """Each line of a rule that looks like part of a quote and is not in the one form that is read."""
    found = []
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        after_quote = number > 1 and lines[number - 2].startswith(">")
        why = ""
        if FENCE.match(line.lstrip("> \t")) or "<!--" in line:
            why = "a rule holds no code fence and no HTML comment"
        elif INDENTED_QUOTE.match(line):
            why = "a quote starts in column one"
        elif not line.startswith(">"):
            if after_quote and line.strip():
                why = "text right under a quote reads as part of it: put a blank line between, or start it with `> `"
        elif line.strip() != ">" and not line.startswith("> "):
            why = "start each line of a quote with `> `"
        elif EMPTY_ITEM.fullmatch(line):
            why = "an empty item"
        elif not after_quote:
            block = itertools.takewhile(lambda other: other.startswith(">"), lines[number - 1:])
            if not any(other[1:].strip() for other in block):
                why = "an empty quote"
        if why:
            found.append(f"line {number}: {why}")
    return found


def quoted(text: str) -> list[tuple[str | None, str]]:
    """(source path or None, quoted block) for each quoted block of a rule that has no refusals."""
    found: list[tuple[str | None, str]] = []
    source, block = None, []
    for line in [*text.splitlines(), ""]:
        if line.startswith(">"):
            block.append(line[1:])
            continue
        found += [(source, item) for item in items("\n".join(block))]
        block = []
        named = SOURCE_LINE.fullmatch(line)
        if named:
            source = named[1]
    return found


def read(path: Path) -> tuple[str, str]:
    """(the file's text, '') or ('', why it cannot be read)."""
    try:
        return path.read_text(encoding="utf-8"), ""
    except UnicodeDecodeError:
        return "", "the file is not UTF-8"
    except FileNotFoundError:
        return "", "a link to a file that does not exist" if path.is_symlink() else "the file does not exist"
    except (OSError, ValueError):
        return "", "the file cannot be read"


def source_items(root: Path, source: str) -> tuple[list[str], str]:
    """(the page's blocks, '') or ([], why it cannot be a source)."""
    allowed = source == "AGENTS.md" or source.startswith("skills/")
    if not allowed or "\0" in source or source != posixpath.normpath(source):
        return [], "only `skills/` and `AGENTS.md` can be quoted"
    top = Path(os.path.realpath(root))
    target = Path(os.path.realpath(root / source))
    if target != top / source and (source == "AGENTS.md" or top / "skills" not in target.parents):
        return [], "a link that leaves `skills/` (or `AGENTS.md`) cannot be quoted"
    text, why_not = read(target)
    return items(text), why_not


def difference(quote: str, have: list[str]) -> str:
    """The quote and the nearest block of the page, both from just before the first difference."""
    extended = [item for item in have if item.startswith(quote)]
    near = extended or difflib.get_close_matches(quote, have, n=1, cutoff=0.6)
    if not near:
        return f'"{quote[:120]}": the page has nothing like it'
    start = max(0, len(os.path.commonprefix([quote, near[0]])) - 40)
    return f'"{quote[start:start + 120]}": the page has "{near[0][start:start + 120]}"'


def problems_in(root: Path, rule: Path) -> tuple[int, list[str]]:
    """(number of quotes, problems) for one rule."""
    text, why_not = read(rule)
    if why_not:
        return 0, [why_not]
    problems = refusals(text)
    if problems:
        return 0, problems
    found = quoted(text)
    if not found:
        return 0, ["quotes nothing: quote the lines an agent must not miss"]
    if len(found) > MAX_QUOTES:
        problems.append(f"{len(found)} quoted blocks: keep at most {MAX_QUOTES}, and leave the rest to the page")
    for source, quote in found:
        if source is None:
            problems.append(f'"{quote[:120]}": names no source; put a line "From `<path>`:" above it')
            continue
        have, why_not = source_items(root, source)
        if why_not:
            problems.append(f'"{quote[:120]}" from {source}: {why_not}')
        elif quote not in have:
            problems.append(f"from {source}: {difference(quote, have)}")
        elif have.count(quote) > 1:
            problems.append(f'"{quote[:120]}" from {source}: matches {have.count(quote)} places, so it does not '
                            "show which one it follows")
    return len(found), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO)
    root = parser.parse_args(argv).root
    unlisted: list[OSError] = []
    rules = sorted(Path(folder, name) for folder, folders, files in os.walk(root / RULES, onerror=unlisted.append)
                   for name in folders + files if name.endswith(".mdc"))
    if not rules and all(isinstance(error, FileNotFoundError) for error in unlisted):
        print(f"check_rule_quotes: no rule files under {RULES}/", file=sys.stderr)
        return 2
    total, failed = 0, len(unlisted)
    for error in unlisted:
        print(f"  [ERROR] {Path(error.filename).relative_to(root).as_posix()}: the directory cannot be listed")
    for rule in rules:
        count, problems = problems_in(root, rule)
        total += count
        failed += len(problems)
        for problem in problems:
            print(f"  [ERROR] {rule.relative_to(root).as_posix()}: {problem}")
    print(f"check_rule_quotes: {total} quote(s) in {len(rules)} rule(s), {failed} problem(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
