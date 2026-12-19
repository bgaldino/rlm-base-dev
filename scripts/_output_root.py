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
and that shape was checked for Claude Code only. Codex's install layout has not been checked, so
from a Codex plugin install run scripts from your own folder or set RLM_OUTPUT_ROOT.

One case is refused rather than guessed: the repository root looks like a plugin cache copy (its
resolved path has the consecutive folders `plugins` then `cache`), the variable is not set, and
the current folder is that root or inside it. Writing there would put run manifests and receipts
in a folder the harness replaces on update, so output_root raises PluginCacheOutputError.
"""
from __future__ import annotations

import os
from pathlib import Path


class PluginCacheOutputError(OSError):
    """The script runs from a plugin cache copy, from inside it, with nowhere safe to write."""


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
