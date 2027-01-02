#!/usr/bin/env python3
"""Check the plugin manifests and skills.sh.json against the skill tree.

`skills/` is the only copy of the skills. The Claude Code and Codex plugin manifests
and `skills.sh.json` must all point at it, with the repository root as the plugin, and must
agree with each other. A plugin that ships hooks or an MCP server would install more than the
skills, so those keys are refused, and so is any file or folder at the repository root that a
plugin install activates on its own. No manifest may pin `version`: a pinned version keeps every
installed user on the cached copy until it changes, and with none the commit is the version.
A symlink or missing file inside a skill is refused here too, as the zip build would, and so is
anything at a skill's root other than SKILL.md, README.md and the folders in SKILL_FOLDERS, a
skill folder with no SKILL.md, and a file directly under `skills/` other than its README.md.
A plugin install copies the whole repository, so a tracked file anywhere in it that is Python
bytecode (`.pyc`) or in a `__pycache__` folder is refused, by the zip build's own rule. An ignored
local cache is not tracked and is no finding.
A `--root` that is not the top of its own repository is refused, and nothing else is checked; one
whose top git cannot name is a problem too.

Exit codes: 0 no problems, 1 problems printed, 2 tool error.
Run: python scripts/ai/check_skill_packaging.py [--root <repo>]
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_skills_zip as zipper  # noqa: E402

PLUGIN_NAME = "revenue-cloud-foundations"
MARKETPLACE_NAME = "rlm-base"
SKILLS_PATH = "./skills/"
SKILLS_SH = {"paths": ["./skills"]}
PLUGIN_FILES = (".claude-plugin/plugin.json", ".codex-plugin/plugin.json")
MARKET_FILE = ".claude-plugin/marketplace.json"
SKILLS_SH_FILE = "skills.sh.json"
FORBIDDEN_KEYS = ("hooks", "mcpServers", "commands", "agents", "lspServers", "outputStyles")
# What a skill folder may hold beside SKILL.md: a sub-file goes in references/, a worked example in
# examples/, a template to copy or a data file in assets/. A folder inside one of these is fine.
SKILL_ROOT_FILES = ("SKILL.md", "README.md")
SKILL_FOLDERS = ("references", "scripts", "assets", "examples", "tests")
# Paths a plugin install picks up with no manifest key, so one at the repository root would be
# activated for every user. This is the set Claude Code's documentation names as of 2026-12-18,
# not a guarantee about later versions. A root `settings.json` is not in that documentation, so
# it is deliberately not listed. None exists on the real tree (checked 2026-12-18); a future one
# must be a deliberate decision, not an accident. The root `skills/` folder is the one such path
# that is meant to exist: it is the only copy of the skills, and the manifests name it.
AUTO_DISCOVERED = ("commands", "agents", "hooks/hooks.json", ".mcp.json",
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


def layout_problems(root: Path) -> list:
    """One line per entry that the layout does not allow, directly under skills/ or at a skill's
    root, and per folder under skills/ with no SKILL.md. Reads git's list
    (untracked files included, ignored ones not), so a stray local cache is not a finding."""
    skills = SKILLS_PATH[2:].rstrip("/")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
         "--", skills], capture_output=True, text=True, env=env, check=True).stdout
    entries = [rel.split("/") for rel in listed.split("\0") if rel]
    have = {parts[1] for parts in entries if parts[2:] == ["SKILL.md"]}
    found = {f"{skills}/{parts[1]}/: a skill folder needs a SKILL.md"
             for parts in entries if len(parts) > 2 and parts[1] not in have}
    for parts in entries:
        rel = "/".join(parts)
        if len(parts) == 2 and parts[1] != "README.md":
            found.add(f"{rel}: only README.md and skill folders belong directly under {skills}/")
        elif len(parts) == 3 and parts[2] not in SKILL_ROOT_FILES:
            found.add(f"{rel}: not allowed at a skill's root; put a sub-file in "
                      f"{skills}/{parts[1]}/references/ (allowed: {', '.join(SKILL_ROOT_FILES)})")
        elif len(parts) > 3 and parts[2] not in SKILL_FOLDERS:
            found.add(f"{'/'.join(parts[:3])}/: not an allowed skill folder "
                      f"(allowed: {', '.join(SKILL_FOLDERS)}); group files inside references/ instead")
    return sorted(found)


def bytecode_problems(root: Path) -> list:
    """One line per tracked file, anywhere in the repository, that is Python bytecode or in its cache."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        listed = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "-z"], capture_output=True,
                                text=True, errors="backslashreplace", env=env, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"cannot list the tracked files with git: {exc}"]
    reasons = {rel: zipper.bytecode_reason(rel) for rel in listed.split("\0")}
    return [f"{rel} {reason}; a plugin install would copy it, so remove it from git"
            for rel, reason in sorted(reasons.items()) if reason]


def root_problems(root: Path) -> tuple:
    """One line when root is a folder inside some other repository, whose index the listings
    would borrow, or when git cannot say which folder the top is. Also returns True for the first
    case, where the other checks would read the wrong repository."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                           capture_output=True, env=env)
    # Bytes, less git's one newline: a folder name may end in a space or hold a carriage return.
    top = os.fsdecode(probe.stdout).removesuffix("\n")
    if probe.returncode or not top:
        return [f"{root}: cannot find the top of the repository with git"], False
    if Path(top).resolve() != root.resolve():
        return [f"{root}: not the top of its repository, which is {top}; give that as --root"], True
    return [], False


def check(root: Path) -> list:
    """Return one line per problem; an empty list means the manifests are consistent."""
    root = Path(root)
    problems, elsewhere = root_problems(root)
    if elsewhere:  # every later listing would be of that repository
        return problems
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
        problems += layout_problems(root)
    except ValueError as exc:  # a link or gap, or a tree git cannot list: fix that first
        problems.append(f"{SKILLS_PATH}: {exc}")
    problems += bytecode_problems(root)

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
