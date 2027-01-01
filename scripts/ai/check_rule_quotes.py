#!/usr/bin/env python3
"""Check that what a Cursor rule quotes still stands in the page it quotes.

A rule in `.cursor/rules/` is a short pointer to the page that owns the guidance. It repeats the few
lines an agent must not miss as a Markdown quote, under a line that names the page:

    From `skills/demo/SKILL.md`:

    > - **DO NOT** commit a debug line.

Each quoted list item (or paragraph) must be a whole list item (or paragraph) of that page, word for
word, so a changed, shortened or extended source line fails. Three differences are ignored: line wraps
and runs of spaces, the item's marker (`-`, `3.`), and a link's target (`[text](target)` reads as `text`,
because a relative link would not resolve from the rule's folder).

It also fails a rule that quotes nothing, unless NO_QUOTE_NEEDED names it; a quote with no source line
above it; more than MAX_QUOTES quotes in one rule; and a source that is missing or is neither
`AGENTS.md` nor under `skills/`. It does not see text outside the quotes, so keep guidance out of there.

Usage:
    python scripts/ai/check_rule_quotes.py

Stdlib only.
Exit codes: 0 = every quote matches, 1 = at least one problem (one line each), 2 = no rules to read.
"""
from __future__ import annotations

import argparse
import difflib
import os
import posixpath
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RULES = ".cursor/rules"
MAX_QUOTES = 5
# Rule file name -> why it may quote nothing. Empty: every rule has a line worth quoting.
NO_QUOTE_NEEDED: dict[str, str] = {}

SOURCE_LINE = re.compile(r"From `([^`]+)`:\s*")
MARKER = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
# A heading, a table row or a code fence is a line of its own.
OTHER_BLOCK = re.compile(r"\s*(?:#{1,6}\s|\||```|~~~)")
LINK = re.compile(r"(?<!!)\[([^\]]+)\]\([^)]*\)")


def items(text: str) -> list[str]:
    """Each list item or paragraph of `text` as one line, without its marker and link targets."""
    blocks: list[list[str]] = []
    open_block = False
    for line in text.splitlines():
        marker = MARKER.match(line)
        if not line.strip():
            open_block = False
            continue
        other = OTHER_BLOCK.match(line)
        if marker or other or not open_block:
            blocks.append([])
        open_block = not other
        blocks[-1].append(line[marker.end():] if marker else line)
    return [LINK.sub(r"\1", " ".join(" ".join(block).split())) for block in blocks]


def quoted(text: str) -> list[tuple[str | None, str]]:
    """(source path or None, quoted item) for each quoted item of a rule."""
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


def source_items(root: Path, source: str) -> tuple[list[str], str]:
    """(the page's items, '') or ([], why it cannot be a source)."""
    if source != posixpath.normpath(source) or not (source == "AGENTS.md" or source.startswith("skills/")):
        return [], "only `skills/` and `AGENTS.md` can be quoted"
    try:
        return items((root / source).read_text(encoding="utf-8")), ""
    except UnicodeDecodeError:
        return [], "the file is not UTF-8"
    except OSError:
        return [], "the file does not exist"


def difference(quote: str, have: list[str]) -> str:
    """The quote and the nearest item of the page, both from just before the first difference."""
    extended = [item for item in have if item.startswith(quote)]
    near = extended or difflib.get_close_matches(quote, have, n=1, cutoff=0.6)
    if not near:
        return f'"{quote[:120]}": the page has nothing like it'
    start = max(0, len(os.path.commonprefix([quote, near[0]])) - 40)
    return f'"{quote[start:start + 120]}": the page has "{near[0][start:start + 120]}"'


def problems_in(root: Path, rule: Path) -> tuple[int, list[str]]:
    """(number of quotes, problems) for one rule."""
    try:
        found = quoted(rule.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        return 0, ["the rule is not UTF-8"]
    if not found and rule.name not in NO_QUOTE_NEEDED:
        return 0, ["quotes nothing: quote the lines an agent must not miss"]
    problems = []
    if len(found) > MAX_QUOTES:
        problems.append(f"{len(found)} quotes: keep at most {MAX_QUOTES}, and leave the rest to the page")
    for source, quote in found:
        if source is None:
            problems.append(f'"{quote[:120]}": names no source; put a line "From `<path>`:" above it')
            continue
        have, why_not = source_items(root, source)
        if why_not:
            problems.append(f'"{quote[:120]}" from {source}: {why_not}')
        elif quote not in have:
            problems.append(f"from {source}: {difference(quote, have)}")
    return len(found), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO)
    root = parser.parse_args(argv).root
    rules = sorted((root / RULES).rglob("*.mdc"))
    if not rules:
        print(f"check_rule_quotes: no rule files under {RULES}/", file=sys.stderr)
        return 2
    total = failed = 0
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
