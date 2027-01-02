"""Run the Playwright setup scripts in ``scripts/setup_ui/`` from CCI tasks.

Playwright lives in an environment of its own, ``.venv-ui`` at the root of a checkout, and never in
CumulusCI's: pipx would lose it on every Python patch update, and a shared package set could break
CumulusCI. So a task starts the script as a separate program, as it does for Robot. The first of
these is used:

1. the interpreter that ``RLM_SETUP_UI_PYTHON`` names (the Docker image sets it)
2. this checkout's own ``.venv-ui``
3. in a linked worktree without one, the main checkout's, when it can be run from here (``.git`` is a
   folder there; a clone that keeps its Git data elsewhere has only its own)

A ``.venv-ui`` that is a link is followed. Where it leads somewhere other than the main checkout's, the
check says so and names the folder. The installer here installs nothing through a link.

It is never looked for in the home folder or anywhere else outside a checkout. Its browser is inside it
too, not in Playwright's per-user cache, unless the caller sets ``PLAYWRIGHT_BROWSERS_PATH``.

``python -m tasks.setup_ui_utils [<checkout>]``, from the repo root, creates the environment in that
checkout (default: this one). One that is installed and does not work stays there; the message says what
to do. ``--where`` instead of a checkout prints the one whose ``.venv-ui`` this one is to use, and creates
nothing.
``scripts/bash/update-toolchain.sh`` runs both with pyenv's Python, so this module and what it imports
stay standard library only.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from scripts.ai.gate_python import main_checkout
from scripts.build_harness.harness.failure import classify_signature

PYTHON_VARIABLE = "RLM_SETUP_UI_PYTHON"
BROWSERS_VARIABLE = "PLAYWRIGHT_BROWSERS_PATH"
SETUP_COMMAND = "cci task run validate_setup -o auto_fix_ui true"
_ANY_SCRIPT = "scripts/setup_ui/enable_document_builder.py"  # every script there takes --check
_NOT_INSTALLED = 3  # the exit code of --check when something has to be installed
_WRONG_BROWSER = 4  # and when the browser that CHROME_BINARY names does not start

_BORROWED = "in the main checkout's environment"
_LINKED = ".venv-ui is a link to another folder"

READY, MISSING, BROKEN = "ready", "missing", "broken"


class Detail(str):
    """What ``check_setup_ui`` says, and which environment it looked at, so that no one reads that
    from the text: ``borrowed`` is the main checkout's, ``link`` says this checkout's ``.venv-ui`` is one,
    ``wrong_browser`` that only the browser named by CHROME_BINARY did not start."""

    def __new__(cls, text: str, borrowed: bool = False, link: bool = False, wrong_browser: bool = False) -> "Detail":
        detail = super().__new__(cls, text)
        detail.borrowed, detail.link, detail.wrong_browser = borrowed, link, wrong_browser
        return detail


def setup_ui_env() -> Dict[str, str]:
    """What every program started from the environment gets. ``0`` is Playwright's word for a browser
    folder inside its own package, so inside ``.venv-ui``; without it, it uses one cache per user. A
    folder that the caller names (the Docker image does) is kept."""
    env = dict(os.environ)
    if not env.get(BROWSERS_VARIABLE):
        env[BROWSERS_VARIABLE] = "0"
    return env


def setup_ui_python(repo_root: Path) -> Path:
    chosen = os.environ.get(PYTHON_VARIABLE)
    if chosen:
        return Path(chosen)
    return _main_checkouts_python(repo_root) or Path(repo_root) / ".venv-ui" / "bin" / "python"


def _main_checkouts_python(repo_root: Path) -> Optional[Path]:
    """The main checkout's interpreter, for a linked worktree with no ``.venv-ui`` of its own. None when
    it cannot be run from here too: a sandbox or a container may not see the main checkout."""
    if (Path(repo_root) / ".venv-ui").exists():
        return None
    home = environment_checkout(repo_root)
    python = home / ".venv-ui" / "bin" / "python" if home else None
    return python if python and os.access(python, os.X_OK) else None


def environment_checkout(repo_root: Path) -> Optional[Path]:
    """The checkout whose ``.venv-ui`` is the one to share and to create: the main checkout, also from a
    linked worktree. This one itself when its Git data is kept elsewhere: the folder that holds the data is
    then no checkout. None when Git does not say."""
    main = main_checkout(Path(repo_root))
    return main if main is None or (main / ".git").is_dir() else Path(repo_root)


def check_setup_ui(repo_root: Path) -> Tuple[str, str]:
    """``(state, detail)``. MISSING: something has to be installed, so nothing was started.
    BROKEN: it is installed and its browser does not start."""
    python = setup_ui_python(repo_root)
    local = Path(repo_root) / ".venv-ui"
    named = os.environ.get(PYTHON_VARIABLE)  # it can be any path, also one with no folder above it
    whose, borrowed, link = "", False, False
    if not named:
        link = local.is_symlink()
        # By the real folder: a .venv-ui here can be a link, to the main checkout's or anywhere else.
        folder = os.path.realpath(python.parents[1])
        if python.parents[1] != local:  # the main checkout's, used because there is none here
            borrowed = True
        elif folder != os.path.join(os.path.realpath(repo_root), ".venv-ui"):
            borrowed = _is_main_checkouts(repo_root, folder)
        if borrowed:
            whose = f" ({_BORROWED}, {folder})"
        elif link:
            whose = f" ({_LINKED}, {folder})"
    if not python.exists():
        if named:
            said = f"{PYTHON_VARIABLE} ({python}) does not exist"
        elif link and python.parents[1] == local:
            if not os.path.exists(local):
                said = ".venv-ui is a link that leads nowhere"
            else:
                said = f".venv-ui is a link to {folder}, with no interpreter in it" + (whose if borrowed else "")
        else:
            said = f".venv-ui does not exist{whose}"
        return MISSING, Detail(said, borrowed, link)
    try:
        result = subprocess.run([str(python), str(Path(repo_root) / _ANY_SCRIPT), "--check"],
                                capture_output=True, text=True, timeout=120, env=setup_ui_env())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return BROKEN, Detail(f"{python} could not be run ({type(exc).__name__}){whose}", borrowed, link)
    # Its own message is the first line it prints; a Python error's is the last line on stderr.
    detail = (result.stdout.strip().splitlines()[:1] or result.stderr.strip().splitlines()[-1:] or ["no output"])[0]
    state = {0: READY, _NOT_INSTALLED: MISSING}.get(result.returncode, BROKEN)
    return state, Detail(detail + whose, borrowed, link, result.returncode == _WRONG_BROWSER)


def _is_main_checkouts(repo_root: Path, folder: str) -> bool:
    """Whether ``folder`` is the ``.venv-ui`` of a main checkout that is not this one."""
    home = environment_checkout(repo_root)
    if home is None or os.path.realpath(home) == os.path.realpath(repo_root):
        return False
    return folder == os.path.realpath(home / ".venv-ui")


def wrong_browser(detail: str) -> bool:
    """``--check`` started the browser that CHROME_BINARY names, and only that failed."""
    return getattr(detail, "wrong_browser", False)


def is_borrowed(detail: str) -> bool:
    """``check_setup_ui`` looked at the main checkout's environment, which is not this one's to change."""
    return getattr(detail, "borrowed", False)


def how_to_set_up(state: str = MISSING, detail: str = "") -> str:
    own = os.environ.get(PYTHON_VARIABLE)  # not this clone's .venv-ui, so auto_fix_ui leaves it alone
    link = getattr(detail, "link", False)  # nothing is installed through a link
    if wrong_browser(detail):  # and it installs no browser while CHROME_BINARY is set
        return "Set CHROME_BINARY to a browser that runs, or unset it" + (
            "" if own or link or is_borrowed(detail) else f" and run: {SETUP_COMMAND}")
    if own:
        return (f"{PYTHON_VARIABLE} is set, so repair that environment by hand, "
                f"its browser with {BROWSERS_VARIABLE}=0 (in Docker: pull or rebuild the image)")
    if is_borrowed(detail):
        unlink = "remove the link .venv-ui, then run " if link else ""
        return (f"Run this in the main checkout: {SETUP_COMMAND}. Or, when this branch pins another version, give "
                f"this checkout its own, at its root: {unlink}python3 -m tasks.setup_ui_utils")
    if link:
        return ("Remove the link .venv-ui at the root of this checkout, then run, at that root: "
                "python3 -m tasks.setup_ui_utils")
    return f"{'Repair it' if state == BROKEN else 'Set it up'} with: {SETUP_COMMAND}"


def install_setup_ui(repo_root: Path, start_over: bool = False) -> None:
    """Create or complete ``.venv-ui``: the environment, the pinned package and its browser.

    ``start_over`` is for one that is there and does not work: pip and Playwright each keep what they
    find installed, also when it is damaged. The old environment comes back when the new one cannot be
    installed: a check that was only slow counts as broken too, and there may be no network."""
    venv = Path(repo_root) / ".venv-ui"
    if venv.is_symlink():
        raise RuntimeError(f"{venv} is a link to another environment, so nothing was installed. "
                           "Remove the link to give this checkout its own")
    old = Path(repo_root) / ".venv-ui.old"
    if os.path.lexists(old) and not venv.exists():  # a repair was stopped after it had moved the old one aside
        raise RuntimeError(f"{old} is there without a {venv}, left by a repair that was stopped, so nothing was "
                           "installed. Rename it back to .venv-ui, or remove it")
    python = str(venv / "bin" / "python")
    # Absent, a link to a Python that has been removed, or left half made by a run that was killed.
    rebuild = start_over or not os.path.exists(python) or not _has_pip(python)
    keep = rebuild and venv.exists()
    if keep:  # moved, not copied: an environment holds its own path
        shutil.rmtree(old, ignore_errors=True)
        venv.rename(old)
    try:
        if rebuild:
            _run_install([sys.executable, "-m", "venv", "--clear", str(venv)])
        _run_install([python, "-m", "pip", "install", "--quiet", "-r",
                      str(Path(repo_root) / "scripts" / "setup_ui" / "requirements.txt")])
        if not os.environ.get("CHROME_BINARY"):
            browser = [python, "-m", "playwright", "install", "--only-shell", "chromium"]
            _run_install(browser)
            # When its download fails, --force has already deleted the browser that was there.
            if check_setup_ui(repo_root)[0] != READY:
                _run_install(browser + ["--force"])
    except BaseException:  # Ctrl-C too
        if rebuild:
            shutil.rmtree(venv, ignore_errors=True)
        if keep:
            old.rename(venv)
        raise
    shutil.rmtree(old, ignore_errors=True)


def _has_pip(python: str) -> bool:
    try:
        return subprocess.run([python, "-m", "pip", "--version"], capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _run_install(command: List[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True, timeout=900, env=setup_ui_env())
    if result.returncode != 0:
        text = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"`{' '.join(command[1:4])}` failed: {text[-500:]}")


def run_setup_ui(repo_root: Path, script: Path, org: str, folder: Path, logger,
                 scratch_org: Optional[str] = None) -> None:
    """Run one setup script; raise ``RuntimeError`` with the reason from its ``result.json``.

    ``scratch_org`` is ``scratch_org_name`` of the org, for when Salesforce asks for a new password."""
    cmd = [str(setup_ui_python(repo_root)), str(script), "--org", org, "--outputdir", str(folder)]
    if scratch_org:
        cmd += ["--scratch-org", scratch_org]
    try:
        result = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=1800,
                                env=setup_ui_env())
        output, code = result.stdout + result.stderr, result.returncode
    except subprocess.TimeoutExpired as exc:  # what it printed so far is bytes here, also with text=True
        output, code = b"".join((exc.stdout or b"", exc.stderr or b"")).decode("utf-8", "replace"), None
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
    # timeline.jsonl is written as the run goes, result.json only at its end.
    left = next((name for name in ("result.json", "timeline.jsonl") if (folder / name).exists()), None)
    where = f"See {left} in the results folder named above." if left else "See its output above."
    message = f"{script.stem} failed: {reason}. {where}"
    # The build harness repeats a step whose error reads like a network problem, and a repeat would
    # hide a real failure of the browser step. The script's own reasons do not read like that.
    if classify_signature(message) == "transient":
        message = f"{script.stem} failed. {where}"
    raise RuntimeError(message)


def main(arguments: List[str]) -> int:
    """Create or complete ``.venv-ui``; print one line, what is ready or why it is not. 0 when ready."""
    this = Path(__file__).resolve().parents[1]
    if arguments == ["--where"]:
        home = environment_checkout(this)
        if home is None:
            print(f"Git does not say which is the main checkout of {this}", file=sys.stderr)
            return 1
        print(home)
        return 0
    if os.environ.get(PYTHON_VARIABLE):  # the check would look at that one, not at what is installed here
        print(f"{PYTHON_VARIABLE} is set, so nothing was installed. Unset it to create a checkout's own .venv-ui")
        return 1
    repo_root = Path(arguments[0]) if arguments else this
    try:
        install_setup_ui(repo_root)
        state, detail = check_setup_ui(repo_root)
    except Exception as exc:
        print(" ".join(str(exc).split()))
        return 1
    said = " ".join(detail.split())
    if state != READY:
        venv = repo_root / ".venv-ui"
        step = ("the Document Builder step runs its Robot suite and the Revenue Insights step changes nothing, "
                "each with a warning") if state == MISSING else (
                "the Document Builder and Revenue Insights steps stop and say how to repair it")
        said += (f". {venv} stays there; with it, {step}. "
                 f"To repair it, in {this}: python3 -m tasks.setup_ui_utils {shlex.quote(str(repo_root))}. "
                 f"To remove it: rm -rf {shlex.quote(str(venv))}")
    print(said)
    return 0 if state == READY else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
