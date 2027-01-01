"""Turn on Context Service for Salesforce Contracts via Robot Framework.

Runs the enable_clm_context_service Robot test with the flow's org so the browser
session is authenticated via sf org open --url-only. The setting (Setup > Contract
Lifecycle Management > General Settings, CLMContextServiceOrgPref) has no Metadata
API field. Until it is on, ContractsContextDefinition__stdctx is hidden and
extend_context_contracts cannot create RLM_ContractsContext (todo 536).
"""

import subprocess
import sys
from pathlib import Path

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments
from tasks.soql_utils import without_org

DEFAULT_SUITE = "robot/rlm-base/tests/setup/enable_clm_context_service.robot"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"


class EnableClmContextService(BaseSalesforceTask):
    """Run the Robot test that turns on Context Service for Salesforce Contracts."""

    task_options = {
        "suite": {
            "description": "Path to the Robot test suite (enable_clm_context_service).",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for Robot output; each run gets its own <suite>_<timestamp> folder.",
            "required": False,
        },
    }

    def _run_task(self):
        check_urllib3_for_robot(task_name="EnableClmContextService")
        # sf org open -o needs a name the CLI knows: the username always is.
        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "EnableClmContextService requires an org (run as part of a flow with --org, or set org_config)."
            )

        repo_root = Path(self.project_config.repo_root)
        suite = self.options.get("suite") or DEFAULT_SUITE
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise FileNotFoundError(f"Robot suite not found: {suite_path}")

        outputdir = self.options.get("outputdir") or DEFAULT_OUTPUT_DIR
        out_path = robot_results_dir(repo_root / outputdir, suite_path)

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
        self.logger.info("Running enable CLM Context Service test for the target org: %s", suite_path)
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
                f"Enable CLM Context Service test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        self.logger.info("Context Service for Salesforce Contracts is on.")
