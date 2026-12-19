#!/usr/bin/env python3
"""Check the plugin manifests and skills.sh.json against the skill tree.

`.cursor/skills/` is the only copy of the skills. The Claude Code and Codex plugin manifests
and `skills.sh.json` must all point at it, with the repository root as the plugin, and must
agree with each other. A plugin that ships hooks or an MCP server would install more than the
skills, so those keys are refused, and so is any file or folder at the repository root that a
plugin install activates on its own. No manifest may pin `version`: a pinned version keeps every
installed user on the cached copy until it changes, and with none the commit is the version.
A symlink or missing file inside a skill is refused here too, as the zip build would.

Exit codes: 0 no problems, 1 problems printed, 2 tool error.
Run: python scripts/ai/check_skill_packaging.py [--root <repo>]
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_skills_zip as zipper  # noqa: E402

PLUGIN_NAME = "revenue-cloud-foundations"
MARKETPLACE_NAME = "rlm-base"
SKILLS_PATH = "./.cursor/skills/"
SKILLS_SH = {"paths": ["./.cursor/skills"]}
PLUGIN_FILES = (".claude-plugin/plugin.json", ".codex-plugin/plugin.json")
MARKET_FILE = ".claude-plugin/marketplace.json"
SKILLS_SH_FILE = "skills.sh.json"
FORBIDDEN_KEYS = ("hooks", "mcpServers", "commands", "agents", "lspServers", "outputStyles")
# Paths a plugin install picks up with no manifest key, so one at the repository root would be
# activated for every user. This is the set Claude Code's documentation names as of 2026-12-18,
# not a guarantee about later versions. A root `settings.json` is not in that documentation, so
# it is deliberately not listed. None exists on the real tree (checked 2026-12-18); a future one
# must be a deliberate decision, not an accident. `skills/` is listed too: the plugin points at
# .cursor/skills/ explicitly, and a root skills/ folder would be a second copy of the skills.
AUTO_DISCOVERED = ("skills", "commands", "agents", "hooks/hooks.json", ".mcp.json",
                   ".lsp.json", "output-styles", "workflows", "themes",
                   "monitors/monitors.json", "bin", "SKILL.md")


def load(root: Path, rel: str, problems: list):
    """Parse one JSON object, or record a named problem and return None."""
    path = root / rel
    if not path.is_file():
        problems.append(f"{rel}: missing")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"{rel}: not valid JSON ({exc})")
        return None
    if not isinstance(data, dict):
        problems.append(f"{rel}: must be a JSON object")
        return None
    return data


def check(root: Path) -> list:
    """Return one line per problem; an empty list means the manifests are consistent."""
    root = Path(root)
    problems: list = []
    plugins = {}
    for rel in PLUGIN_FILES:
        data = load(root, rel, problems)
        if data is None:
            continue
        plugins[rel] = data
        if data.get("name") != PLUGIN_NAME:
            problems.append(f"{rel}: name is {data.get('name')!r}, must be {PLUGIN_NAME!r}")
        if data.get("skills") != SKILLS_PATH:
            problems.append(f"{rel}: skills is {data.get('skills')!r}, must be {SKILLS_PATH!r}")
        for key in FORBIDDEN_KEYS:
            if key in data:
                problems.append(f"{rel}: must not set {key} (the plugin installs skills only)")
        if "version" in data:
            problems.append(f"{rel}: must not set version; a pinned version keeps installed "
                            "users on the cached copy until it changes, and with none the "
                            "commit identifies the version")
    if len(plugins) == len(PLUGIN_FILES):
        first, second = (plugins[r] for r in PLUGIN_FILES)
        if first.get("name") != second.get("name"):
            problems.append("plugin manifests: names differ between "
                            + " and ".join(PLUGIN_FILES))
    if not (root / SKILLS_PATH).is_dir():
        problems.append(f"{SKILLS_PATH} does not exist under {root}")

    market = load(root, MARKET_FILE, problems)
    if market is not None:
        if market.get("name") != MARKETPLACE_NAME:
            problems.append(f"{MARKET_FILE}: marketplace name is {market.get('name')!r}, "
                            f"must be {MARKETPLACE_NAME!r}")
        for key in FORBIDDEN_KEYS:
            if key in market:
                problems.append(f"{MARKET_FILE}: must not set {key} (the plugin installs skills only)")
        entries = market.get("plugins")
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            problems.append(f"{MARKET_FILE}: plugins must hold exactly one plugin entry")
        else:
            entry = entries[0]
            same = all(d.get("name") == entry.get("name") for d in plugins.values())
            if entry.get("name") != PLUGIN_NAME or not same:
                problems.append(f"{MARKET_FILE}: marketplace plugin entry name "
                                f"{entry.get('name')!r} differs from the plugin manifests' name")
            for key in FORBIDDEN_KEYS:
                if key in entry:
                    problems.append(f"{MARKET_FILE}: plugin entry must not set {key} "
                                    "(the plugin installs skills only)")
            if "version" in entry:
                problems.append(f"{MARKET_FILE}: plugin entry must not set version; the commit "
                                "identifies the version, a pinned one stops updates")
            if entry.get("source") != "./":
                problems.append(f"{MARKET_FILE}: plugin source is {entry.get('source')!r}, "
                                "must be './' (the repository root)")

    for rel in AUTO_DISCOVERED:
        if (root / rel).exists() or (root / rel).is_symlink():
            problems.append(f"{rel}: exists at the repository root; a plugin install would "
                            "activate it for every user, and the plugin installs skills only "
                            "(the auto-discovered paths Claude Code's documentation names as "
                            "of 2026-12-18)")
    try:
        zipper.refuse_links_and_gaps(root)
    except ValueError as exc:
        problems.append(f"{SKILLS_PATH}: {exc}")

    sh = load(root, SKILLS_SH_FILE, problems)
    if sh is not None and sh != SKILLS_SH:
        problems.append(f"{SKILLS_SH_FILE}: must equal {json.dumps(SKILLS_SH)}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    args = parser.parse_args(argv)
    try:
        found = check(Path(args.root))
    except Exception as exc:  # a tool error, never a verdict on the manifests
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    if found:
        print(f"\n{len(found)} packaging problem(s).")
        return 1
    print("Packaging manifests are consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
