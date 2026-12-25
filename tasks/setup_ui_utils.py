"""Run the Playwright setup scripts in ``scripts/setup_ui/`` from CCI tasks.

Playwright lives in an environment of its own, ``.venv-ui`` at the repo root, and never in
CumulusCI's: pipx would lose it on every Python patch update, and a shared package set could break
CumulusCI. So a task starts the script as a separate program, as it does for Robot.
``RLM_SETUP_UI_PYTHON`` names another interpreter (the Docker image sets it).
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

from scripts.build_harness.harness.failure import classify_signature

PYTHON_VARIABLE = "RLM_SETUP_UI_PYTHON"
SETUP_COMMAND = "cci task run validate_setup -o auto_fix_ui true"
_ANY_SCRIPT = "scripts/setup_ui/enable_document_builder.py"  # every script there takes --check
_NOT_INSTALLED = 3  # the exit code of --check when something has to be installed

READY, MISSING, BROKEN = "ready", "missing", "broken"


def setup_ui_python(repo_root: Path) -> Path:
    chosen = os.environ.get(PYTHON_VARIABLE)
    return Path(chosen) if chosen else Path(repo_root) / ".venv-ui" / "bin" / "python"


def check_setup_ui(repo_root: Path) -> Tuple[str, str]:
    """``(state, detail)``. MISSING: something has to be installed, so nothing was started.
    BROKEN: it is installed and its browser does not start."""
    python = setup_ui_python(repo_root)
    if not python.exists():
        where = f"{PYTHON_VARIABLE} ({python})" if os.environ.get(PYTHON_VARIABLE) else ".venv-ui"
        return MISSING, f"{where} does not exist"
    try:
        result = subprocess.run([str(python), str(Path(repo_root) / _ANY_SCRIPT), "--check"],
                                capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return BROKEN, f"{python} could not be run ({type(exc).__name__})"
    # Its own message is the first line it prints; a Python error's is the last line on stderr.
    detail = (result.stdout.strip().splitlines()[:1] or result.stderr.strip().splitlines()[-1:] or ["no output"])[0]
    if result.returncode == 0:
        return READY, detail
    return (MISSING if result.returncode == _NOT_INSTALLED else BROKEN), detail


def how_to_set_up() -> str:
    if os.environ.get(PYTHON_VARIABLE):  # not this clone's .venv-ui, so auto_fix_ui leaves it alone
        return f"{PYTHON_VARIABLE} is set, so repair that environment by hand (in Docker: pull or rebuild the image)"
    return f"Set it up once per clone with: {SETUP_COMMAND}"


def install_setup_ui(repo_root: Path) -> None:
    """Create or repair ``.venv-ui``: the environment, the pinned package and its browser."""
    venv = Path(repo_root) / ".venv-ui"
    python = str(venv / "bin" / "python")
    steps: List[List[str]] = []
    if not os.path.exists(python):  # absent, or a link to a Python that has been removed
        steps.append([sys.executable, "-m", "venv", "--clear", str(venv)])
    steps.append([python, "-m", "pip", "install", "--quiet", "-r",
                  str(Path(repo_root) / "scripts" / "setup_ui" / "requirements.txt")])
    if not os.environ.get("CHROME_BINARY"):
        steps.append([python, "-m", "playwright", "install", "--only-shell", "chromium"])
    for step in steps:
        result = subprocess.run(step, capture_output=True, text=True, timeout=900)
        if result.returncode != 0:
            text = (result.stderr or result.stdout).strip()
            raise RuntimeError(f"`{' '.join(step[1:4])}` failed: {text[-500:]}")


def run_setup_ui(repo_root: Path, script: Path, org: str, folder: Path, logger) -> None:
    """Run one setup script; raise ``RuntimeError`` with the reason from its ``result.json``."""
    cmd = [str(setup_ui_python(repo_root)), str(script), "--org", org, "--outputdir", str(folder)]
    try:
        result = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=1800)
        output, code = result.stdout + result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        output, code = "", None
    for line in output.splitlines():
        (logger.info if code == 0 else logger.error)("%s", line)
    if code == 0:
        return
    logger.error("Results folder: %s", folder)
    reason = "it was stopped after 30 minutes" if code is None else f"exit code {code}"
    try:
        reason = json.loads((folder / "result.json").read_text(encoding="utf-8"))["failure"]["reason"]
    except (OSError, ValueError, KeyError, TypeError):
        pass  # it stopped before it wrote one
    message = f"{script.stem} failed: {reason}. See result.json in the results folder named above."
    # The build harness repeats a step whose error reads like a network problem, and a repeat would
    # hide a real failure of the browser step. The script's own reasons do not read like that.
    if classify_signature(message) == "transient":
        message = f"{script.stem} failed. The reason is in result.json in the results folder named above."
    raise RuntimeError(message)
