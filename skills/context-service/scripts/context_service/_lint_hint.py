"""The path of the plan linter, as the commands print it."""

import shlex
from pathlib import Path


def lint_script_path() -> str:
    """The linter as a shell takes it: from the current folder when it lies below it, else in full.

    The relative form starts with ``./``, so a folder whose name starts with a dash is not read as an option.
    """
    path = Path(__file__).resolve().parents[1] / "validate_context_plan.py"
    here = Path.cwd().resolve()
    return shlex.quote(f"./{path.relative_to(here)}" if here in path.parents else str(path))
