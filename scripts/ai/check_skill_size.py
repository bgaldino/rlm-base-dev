#!/usr/bin/env python3
"""Report the size of every skill's SKILL.md body, largest first.

A client loads the whole body when it selects a skill, so an over-long one costs context on
every use. The body is the text after the front matter's closing `---`; its size is counted in
characters, not bytes or lines (dense lines make a short file long). Sub-files beside SKILL.md
are not measured: an agent opens those only when a step sends it there.

Report only: without `--fail-over` it exits 0 whatever it finds. `pr_gate.py` runs it that way and
shows its last line, a WARN naming the over-long bodies, as a notice.

Usage:
    python scripts/ai/check_skill_size.py                      # table; marks bodies over the default limit
    python scripts/ai/check_skill_size.py --fail-over 18000    # exit 1 when a body is over the limit given

Stdlib only.
Exit codes: 0 = reported (or nothing over --fail-over), 1 = a body over --fail-over, 2 = tool error.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_LIMIT = 18000  # the target; leaves headroom under the length some clients flag
FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)


def body(text: str) -> str:
    """The text after the front matter, or all of it when there is none."""
    match = FRONT_MATTER.match(text)
    return text[match.end():] if match else text


def measure(root: Path) -> list[tuple[int, int, str]]:
    """(body characters, file lines, skill name) for each skill under root, largest first."""
    rows = []
    for path in root.glob("skills/*/SKILL.md"):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise OSError(f"{path}: {exc}") from exc
        rows.append((len(body(text)), len(text.splitlines()), path.parent.name))
    return sorted(rows, key=lambda row: (-row[0], row[2]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO)
    parser.add_argument("--fail-over", type=int, metavar="CHARS",
                        help="exit 1 when a body is over CHARS characters")
    args = parser.parse_args(argv)
    try:
        rows = measure(args.root)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not rows:
        print(f"error: no skills under {args.root / 'skills'}", file=sys.stderr)
        return 2
    limit = DEFAULT_LIMIT if args.fail_over is None else args.fail_over
    over = sum(chars > limit for chars, _, _ in rows)
    print(f"{len(rows)} skills, {over} with a body over {limit} characters\n")
    print("| Skill | Body characters | Lines | Over |")
    print("|---|---|---|---|")
    for chars, lines, name in rows:
        print(f"| `{name}` | {chars} | {lines} | {'yes' if chars > limit else 'no'} |")
    long = [f"{name} ({chars})" for chars, _, name in rows if chars > limit]
    if long:
        print(f"\nWARN {len(long)} SKILL.md bodies over {limit} characters; move reference text to "
              f"references/: {', '.join(long)}")
    return 1 if over and args.fail_over is not None else 0


if __name__ == "__main__":
    sys.exit(main())
