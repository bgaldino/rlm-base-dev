"""When a browser step meets "Change Your Password": set a new random password once, then stop (stdlib only).

Salesforce can ask the scratch org user for a new password at a login, also after the build has set one.
No browser step fills in that form. Both kinds of step call ``set_password_once_more`` and then open a new
session: the Robot suites (``robot/rlm-base/resources/SessionUrlGuard.py``) and the Playwright scripts
(``scripts/setup_ui/setup_page.py``). It runs the CumulusCI task, which makes the password inside the org,
so no value passes through here.

Only for a scratch org, as the task that started the browser step knows it: that task names the org in
``RLM_SCRATCH_ORG`` (``browser_environment`` in ``tasks/robot_utils.py``), and only when it is one.
"""
import os
import shutil
import subprocess
from pathlib import Path

ORG_VARIABLE = "RLM_SCRATCH_ORG"  # CumulusCI's name of the scratch org; not set for any other org
TASK = "set_scratch_org_password"
_MINUTES = 5

_ran = False  # one browser step is one process


class PasswordNotSet(RuntimeError):
    """Nothing more is tried. ``str()`` names the task; ``detail`` is the last line it printed, if it ran."""

    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.detail = detail


def is_password_page(title):
    return "change your password" in str(title).lower()


def set_password_once_more():
    """Run the task for the scratch org of this browser step. Raises ``PasswordNotSet``, also the second time."""
    global _ran
    if _ran:
        raise PasswordNotSet(f"Salesforce still asks for a new password after {TASK} ran once more. "
                             "Open the org to see what it asks for")
    org = os.environ.get(ORG_VARIABLE)
    if not org:
        raise PasswordNotSet("Salesforce asks for a new password, and this step was not started for a scratch org. "
                             f"If it is one, run `cci task run {TASK}` on it, then rerun")
    _ran = True
    _run_task(org)


def _run_task(org):
    cci = shutil.which("cci")
    if cci is None:
        raise PasswordNotSet(f"Salesforce asks for a new password, and cci is not on PATH to run {TASK}")
    try:
        result = subprocess.run([cci, "task", "run", TASK, "--org", org], cwd=Path(__file__).resolve().parents[1],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=_MINUTES * 60)
    except subprocess.TimeoutExpired:
        raise PasswordNotSet(f"Salesforce asks for a new password, and {TASK} did not end "
                             f"within {_MINUTES} minutes") from None
    if result.returncode != 0:
        lines = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
        # CumulusCI ends with advice; its own error line is the one to keep.
        errors = [line for line in lines if line.startswith("Error:")] or lines
        raise PasswordNotSet(f"Salesforce asks for a new password, and {TASK} failed", (errors or [""])[-1][:300])
