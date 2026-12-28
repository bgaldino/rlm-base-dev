# GENERATED COPY of scripts/_output_root.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""One rule for where a script writes its reports, receipts and scratch files.

A plugin install copies the whole repository into the harness's plugin cache, and a script
run from there must not write into that copy. The rule, first match:

1. the environment variable RLM_OUTPUT_ROOT, if set and not empty (created if missing);
2. the current folder, if it is not the repository root or inside it;
3. the repository root.

A clone run from its own root or a folder inside it writes where it always did; run from any
other folder, output goes to that folder (where no ignore rule covers it, and it can hold org
record data), so run from your clone, or set RLM_OUTPUT_ROOT.

Whether a folder is a plugin cache copy is judged by the shape of its path (`plugins/cache`),
which both Claude Code's and Codex's install folders have (checked 2026-12-20).

One case is refused rather than guessed: the repository root looks like a plugin cache copy (its
resolved path has the consecutive folders `plugins` then `cache`), the variable is not set, and
the current folder is that root or inside it. Writing there would put run manifests and receipts
in a folder the harness replaces on update, so output_root raises PluginCacheOutputError.

A script inside a skill folder (`skills/<skill>/scripts/`) calls skill_output_root instead. A skill
can be installed without the repository, where the folders above it are the user's own.
"""
from __future__ import annotations

import os
from pathlib import Path


class PluginCacheOutputError(OSError):
    """The script runs from a plugin cache copy, from inside it, with nowhere safe to write."""


class InstalledSkillOutputError(OSError):
    """The script runs from inside an installed skill, with nowhere safe to write."""


def _looks_like_plugin_cache(repo: Path) -> bool:
    parts = repo.parts
    return any(parts[i] == "plugins" and parts[i + 1] == "cache" for i in range(len(parts) - 1))


def output_root(repo_root: Path) -> Path:
    """Return the folder a script should write under. Raises OSError if RLM_OUTPUT_ROOT
    cannot be created or the run is from inside a plugin cache copy; the caller decides how to report that."""
    configured = os.environ.get("RLM_OUTPUT_ROOT", "").strip()
    if configured:
        # Resolved, so a relative value means the folder at the time of the call, not later.
        root = Path(configured).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root
    cwd = Path.cwd().resolve()
    repo = Path(repo_root).resolve()
    if cwd == repo or repo in cwd.parents:
        if _looks_like_plugin_cache(repo):
            raise PluginCacheOutputError(
                f"{repo} looks like a plugin cache copy, which is replaced on update; run the "
                "script from your own folder, or set RLM_OUTPUT_ROOT to a folder to write under")
        return Path(repo_root)
    return cwd


def skill_output_root(skill_dir: Path) -> Path:
    """Return the folder a script inside the skill at `skill_dir` should write under.

    `skill_dir` is the folder that holds SKILL.md. In a clone or a plugin install of this repository,
    known by the `cumulusci.yml` beside `skills/`, this follows output_root of that repository. Anywhere else the
    skill was installed alone, or by a plugin that does not carry this repository, and the folder is
    RLM_OUTPUT_ROOT if set, else the current folder.

    In every install, with RLM_OUTPUT_ROOT not set, a current folder outside this repository is refused
    with InstalledSkillOutputError, an OSError, when it is inside this skill, inside any folder that holds
    a SKILL.md, or inside a plugin cache: nothing a user should keep belongs there.
    """
    skill = Path(skill_dir).resolve()
    root = skill.parent.parent
    in_repo = skill.parent.name == "skills" and (root / "cumulusci.yml").is_file()
    if not in_repo:
        root = skill
    if not os.environ.get("RLM_OUTPUT_ROOT", "").strip():
        cwd = Path.cwd().resolve()
        folders = (cwd, *cwd.parents)
        if not (in_repo and root in folders):
            inside = next((f for f in folders if f == skill or (f / "SKILL.md").is_file()), None)
            if inside or _looks_like_plugin_cache(cwd):
                raise InstalledSkillOutputError(
                    f"{cwd} is inside {f'the skill {inside}' if inside else 'a plugin cache'}; run the script "
                    "from your own folder, or set RLM_OUTPUT_ROOT to a folder to write under")
    return output_root(root)
