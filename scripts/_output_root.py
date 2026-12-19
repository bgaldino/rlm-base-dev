"""One rule for where a script writes its reports, receipts and scratch files.

A plugin install copies the whole repository into the harness's plugin cache, and a script
run from there must not write into that copy. The rule, first match:

1. the environment variable RLM_OUTPUT_ROOT, if set and not empty (created if missing);
2. the current folder, if it is not the repository root or inside it;
3. the repository root.

A clone used from its own root therefore behaves exactly as it always did.
"""
from __future__ import annotations

import os
from pathlib import Path


def output_root(repo_root: Path) -> Path:
    """Return the folder a script should write under. Raises OSError if RLM_OUTPUT_ROOT
    cannot be created; the caller decides how to report that."""
    configured = os.environ.get("RLM_OUTPUT_ROOT", "").strip()
    if configured:
        root = Path(configured).expanduser()
        root.mkdir(parents=True, exist_ok=True)
        return root
    cwd = Path.cwd().resolve()
    repo = Path(repo_root).resolve()
    if cwd == repo or repo in cwd.parents:
        return Path(repo_root)
    return cwd
