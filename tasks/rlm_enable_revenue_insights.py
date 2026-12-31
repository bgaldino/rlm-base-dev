"""Switch on Revenue Insights (Setup > Revenue Settings) in a browser.

The Playwright script ``scripts/setup_ui/enable_revenue_insights.py`` clicks the switch on the Setup page.
There is no Robot suite for it. When the Playwright environment is not set up (no .venv-ui, or one
without its package, pinned version or default browser), the task warns with the command that sets it
up and changes nothing: the build goes on without Revenue Insights.
An environment that is installed and does not work, and a script that fails, fail the step.
"""

import json
from pathlib import Path

# Before cumulusci: its project_config empties tasks.__path__, so a later `tasks.*` import can fail.
from tasks.robot_utils import robot_results_dir, scratch_org_name
from tasks.setup_ui_utils import BROKEN, MISSING, check_setup_ui, how_to_set_up, run_setup_ui

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

# Relative to repo root (project_config.repo_root when running under CCI)
SCRIPT = "scripts/setup_ui/enable_revenue_insights.py"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"
TASK_NAME = "enable_revenue_insights"


class EnableRevenueInsights(BaseSalesforceTask):
    """Switch on Revenue Insights, and only that switch."""

    task_options = {
        "outputdir": {
            "description": "Parent directory for the results; each run gets its own enable_revenue_insights_<timestamp> folder.",
            "required": False,
        },
    }

    def _run_task(self):
        # sf org open -o requires a value the CLI knows: username or CLI alias.
        org_name = getattr(self.org_config, "username", None) or getattr(self.org_config, "name", None) or getattr(
            self.org_config, "alias", None)
        if not org_name:
            raise TaskOptionsError(
                "EnableRevenueInsights requires an org (run as part of a flow with --org, or set org_config)."
            )

        repo_root = Path(self.project_config.repo_root)
        script = repo_root / SCRIPT
        if not script.exists():
            raise FileNotFoundError(f"Script not found: {script}")
        state, detail = check_setup_ui(repo_root)
        if state == MISSING:
            self.logger.warning(
                "Playwright is not set up (%s), so Revenue Insights was not switched on; nothing was changed. "
                "%s, then run: cci task run %s --org <cci_alias>", detail, how_to_set_up(), TASK_NAME,
            )
            return
        if state == BROKEN:
            self.logger.error("Playwright is installed but cannot run: %s", detail)
            raise RuntimeError(
                "The Playwright setup for Revenue Insights is installed but cannot run (see the line above). "
                f"{how_to_set_up(BROKEN, detail)}"
            )

        base = repo_root / (self.options.get("outputdir") or DEFAULT_OUTPUT_DIR)
        # The CCI name only: the username is an email address, and the log is kept.
        self.logger.info("Switching on Revenue Insights in org %s (Playwright)",
                         getattr(self.org_config, "name", None) or "(unnamed)")
        folder = robot_results_dir(base, script)  # a new folder, so a result.json in it is from this run
        run_setup_ui(repo_root, script, org_name, folder, self.logger, scratch_org_name(self.org_config))
        problem = _not_on(folder / "result.json")
        if problem:
            # The folder on a line of its own, as run_setup_ui does: its timestamp can read like an HTTP code,
            # and the build harness repeats a step whose error reads like a network problem.
            self.logger.error("Results folder: %s", folder)
            raise RuntimeError(f"Revenue Insights was not confirmed on: {problem}.")
        self.logger.info("Revenue Insights is on.")


def _not_on(path):
    """Why ``result.json`` does not show Revenue Insights on after a reload, or None when it does."""
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return "the script wrote no result.json"
    except ValueError:
        return "its result.json could not be read"
    if not isinstance(result, dict) or result.get("outcome") != "passed":
        return "its result.json does not record a passed outcome"
    controls = result.get("controls")
    rows = [row for row in (controls if isinstance(controls, list) else [])
            if isinstance(row, dict) and row.get("name") == "Revenue Insights"]
    if not rows or rows[-1].get("after_reload") != "on":
        return "its result.json does not record the switch on after a reload"
    return None
