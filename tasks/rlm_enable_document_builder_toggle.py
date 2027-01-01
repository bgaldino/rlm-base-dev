"""Turn on three Document Generation controls in a browser.

Three switches in Setup: Document Builder (Revenue Settings), then Design Document Templates and
Document Templates Export (General Settings). Required before deploy_post_docgen when the org does
not have them on via metadata.

The default is the Playwright script. When its environment (.venv-ui) is not installed, the task
warns and runs the Robot suite instead. A Playwright run that fails is never repeated with Robot:
the step fails and keeps its evidence. result.json in the results folder says which one ran.
"""

import json
import subprocess
import sys
from pathlib import Path

# Before cumulusci: its project_config empties tasks.__path__, so a later `tasks.*` import can fail.
from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments, scratch_org_name
from tasks.soql_utils import without_org
from tasks.setup_ui_utils import BROKEN, MISSING, check_setup_ui, how_to_set_up, run_setup_ui

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

# Relative to repo root (project_config.repo_root when running under CCI)
DEFAULT_SUITE = "scripts/setup_ui/enable_document_builder.py"
ROBOT_SUITE = "robot/rlm-base/tests/setup/enable_document_builder.robot"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"


class EnableDocumentBuilderToggle(BaseSalesforceTask):
    """Turn on Document Builder, Design Document Templates and Document Templates Export."""

    task_options = {
        "suite": {
            "description": f"What to run: the Playwright script ({DEFAULT_SUITE}, the default) or a Robot suite ({ROBOT_SUITE}).",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for the results; each run gets its own <suite>_<timestamp> folder.",
            "required": False,
        },
    }

    def _run_task(self):
        # sf org open -o requires a value the CLI knows: username or CLI alias.
        # CCI org name (e.g. tfid-cdo) is not always in the CLI; username is.
        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "EnableDocumentBuilderToggle requires an org (run as part of a flow with --org, or set org_config)."
            )

        repo_root = Path(self.project_config.repo_root)
        suite = self.options.get("suite") or DEFAULT_SUITE
        reason = "named by the suite option"
        if suite.endswith(".py"):
            state, detail = check_setup_ui(repo_root)
            if state == MISSING:
                self.logger.warning(
                    "Playwright is not set up (%s), so the Robot suite runs instead. %s", detail, how_to_set_up(MISSING, detail),
                )
                suite, reason = ROBOT_SUITE, detail
            elif state == BROKEN:
                self.logger.error("Playwright is installed but cannot run: %s", detail)
                raise RuntimeError(
                    "The Playwright setup for Document Builder is installed but cannot run (see the line above). "
                    f"{how_to_set_up(BROKEN, detail)}. Or run the Robot suite with -o suite {ROBOT_SUITE}"
                )
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise FileNotFoundError(f"Suite not found: {suite_path}")

        base = repo_root / (self.options.get("outputdir") or DEFAULT_OUTPUT_DIR)
        if suite.endswith(".py"):
            # No org identifier: a CCI name can be the username, an email address, and the log is kept.
            self.logger.info("Turning on the Document Builder controls in the target org (Playwright)")
            run_setup_ui(repo_root, suite_path, org_name, robot_results_dir(base, suite_path), self.logger,
                         scratch_org_name(self.org_config))
        else:
            check_urllib3_for_robot(task_name="EnableDocumentBuilderToggle")
            self._run_robot(repo_root, suite_path, org_name, robot_results_dir(base, suite_path), reason)
        self.logger.info("Document Builder toggle enabled successfully.")

    def _run_robot(self, repo_root, suite_path, org_name, out_path, reason):
        (out_path / "result.json").write_text(json.dumps({"engine": "robot", "reason": reason}) + "\n", encoding="utf-8")
        # Use same Python as CCI (e.g. pipx venv) so injected robot package is found
        cmd = [
            sys.executable,
            "-m",
            "robot",
            "--variable",
            f"ORG_ALIAS:{org_name}",
            *scratch_org_arguments(self.org_config),
            "--outputdir",
            str(out_path),
            str(suite_path),
        ]
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its variables name the org.
        self.logger.info("Running enable Document Builder toggle test for the target org: %s", suite_path)
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            self.logger.error("Robot stdout: %s", without_org(result.stdout, self.org_config))
            self.logger.error("Robot stderr: %s", without_org(result.stderr, self.org_config))
            raise RuntimeError(
                f"Enable Document Builder toggle test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
