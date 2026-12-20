#!/usr/bin/env python3
"""Keep three things the docs sweep settled from drifting back.

1. Every guide directly under `docs/guides/` is linked from `docs/index.md`. A guide the index
   does not list is one nobody finds.
2. The retired name of Salesforce's hosted MCP product appears only where its retirement is
   described (`RETIRED_NAME_ALLOWED`). Anywhere else it is a stale description of the way in.
3. A `git clone` command appears only in the pages that own cloning (`CLONE_ALLOWED`). The
   skills install without a clone, so a new clone block elsewhere sends a reader down the build
   path by accident. Only a command counts: `git clone` at the start of a line or of a code
   span, followed by an option, a `<placeholder>`, a URL or a path ending in `.git`. Prose that
   mentions a clone is not a command, even when wrapping puts the words at the start of a line.

A path on either list that is no longer tracked is reported too, so the lists shrink with
the tree.

Each rule is an exact list or a single pattern on purpose. If one starts drawing edge cases,
make it simpler, not cleverer.

Exit codes: 0 no problems, 1 problems printed, 2 tool error.
Run: python scripts/ai/check_docs_entry_paths.py [--root <repo>]
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

INDEX = "docs/index.md"
GUIDES = "docs/guides"

RETIRED_NAME = re.compile(r"headless[ \t]+360", re.IGNORECASE)   # read a line at a time
RETIRED_NAME_ALLOWED = (
    ".cursor/skills/mcp-integration/salesforce-mcp-server.md",  # the retirement timeline
    "scripts/ai/check_docs_entry_paths.py",
    "tests/test_check_docs_entry_paths.py",
)
# Per-release Help and developer-guide snapshots are frozen copies of Salesforce's own text.
RETIRED_NAME_SKIPPED = ("docs/salesforce/",)

# `git clone` followed by something only a command has: an option, a <placeholder>, a URL or a
# path ending in .git. Prose wrapped so that "git clone with ..." starts a line is not one.
CLONE_COMMAND = re.compile(
    r"(?:^|`)[ \t]*(?:\$ )?git clone[ \t]+(?:-|<|https?://|git@|[^\s`]+\.git\b)")
CLONE_ALLOWED = (
    "docs/guides/agent-skill-discovery.md",  # get the skills, including the clone route
    "docs/guides/local-installation.md",     # install the build toolchain
    "CONTRIBUTING.md",                       # fork and clone to contribute
    ".cursor/skills/todo-tracker/SKILL.md",  # clones the maintainers' tracker, not this repo
    # the Docker path is a build path, and its clone needs a Windows symlink setting
    "docs/guides/workshop/docker-path-for-windows.md",
)


def tracked_files(root):
    """Paths git tracks under root, as posix strings. Raises OSError when git cannot list."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                         capture_output=True, env=env)
    if run.returncode != 0:
        raise OSError(run.stderr.decode("utf-8", "replace").strip() or "git ls-files failed")
    return [p for p in run.stdout.decode("utf-8", "replace").split("\0") if p]


def read_text(path):
    """The file's text, or None for a file that is missing, a folder, or not UTF-8."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None


def unlisted_guides(root, files):
    index = read_text(Path(root, INDEX))
    if index is None:
        return [f"{INDEX}: missing or unreadable, so no guide is listed"]
    guides = sorted(f for f in files
                    if f.startswith(GUIDES + "/") and f.endswith(".md")
                    and "/" not in f[len(GUIDES) + 1:])
    return [f"{g}: not linked from {INDEX} (add a row under the heading it belongs to)"
            for g in guides if f"guides/{g.rsplit('/', 1)[1]}" not in index]


def retired_name_uses(root, files):
    out = []
    for rel in files:
        if rel in RETIRED_NAME_ALLOWED or rel.startswith(RETIRED_NAME_SKIPPED):
            continue
        text = read_text(Path(root, rel))
        if text is None:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if RETIRED_NAME.search(line):
                out.append(f"{rel}:{n}: names the retired hosted MCP product; say "
                           f"\"Salesforce MCP Server\", or link to {RETIRED_NAME_ALLOWED[0]}")
    return out


def stray_clone_commands(root, files):
    out = []
    for rel in files:
        if not rel.endswith(".md") or rel in CLONE_ALLOWED:
            continue
        text = read_text(Path(root, rel))
        if text is None:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if CLONE_COMMAND.search(line):
                out.append(f"{rel}:{n}: a `git clone` command outside the pages that own "
                           f"cloning; link to {CLONE_ALLOWED[0]} or {CLONE_ALLOWED[1]}")
    return out


def stale_allowances(files):
    """An allowed path that is no longer tracked: the list must shrink with the tree."""
    tracked = set(files)
    return [f"{rel}: allowed in scripts/ai/check_docs_entry_paths.py but not a tracked file; "
            "remove it from the list or restore the file"
            for rel in dict.fromkeys(RETIRED_NAME_ALLOWED + CLONE_ALLOWED) if rel not in tracked]


def find_problems(root):
    files = tracked_files(root)
    return unlisted_guides(root, files) + retired_name_uses(root, files) \
        + stray_clone_commands(root, files) + stale_allowances(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    args = parser.parse_args(argv)
    try:
        problems = find_problems(args.root)
    except OSError as exc:
        print(f"check_docs_entry_paths: cannot list tracked files: {exc}", file=sys.stderr)
        return 2
    for line in problems:
        print(line)
    if problems:
        print(f"\n{len(problems)} problem(s). See scripts/ai/README.md, "
              "check_docs_entry_paths.py.")
        return 1
    print("Docs entry paths are consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
