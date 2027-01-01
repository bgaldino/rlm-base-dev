"""Run E2E functional tests via Robot Framework.

Passes the org identifier (username or alias), feature flags, and browser
mode to Robot Framework test suites. Feature flags are read from the CCI
project custom settings and injected as Robot variables so tests can use
``Skip If`` to gate on feature availability.
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, requested_names, without_org

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

from tasks.robot_utils import check_urllib3_for_robot

DEFAULT_SUITE = "robot/rlm-base/tests/e2e"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"

# Feature flags to pass from project__custom to Robot variables
FEATURE_FLAGS = [
    "qb", "billing", "constraints", "dro", "clm", "rating", "rates",
    "payments", "approvals", "docgen", "prm", "commerce",
    "guidedselling", "tso", "ux",
]


class RunE2ETests(BaseSalesforceTask):
    """Run end-to-end Robot Framework tests with org and feature flag context."""

    task_options = {
        "suite": {
            "description": "Path to the Robot test suite or directory.",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for Robot output; each run gets its own e2e_<timestamp> folder.",
            "required": False,
        },
        "headed": {
            "description": (
                "Run Chrome in headed (visible) mode with CDP debugging port 9222. "
                "Default: false (headless)."
            ),
            "required": False,
        },
        "include_tags": {
            "description": "Robot tags to include (--include): a comma-separated string or a list.",
            "required": False,
        },
        "exclude_tags": {
            "description": "Robot tags to exclude (--exclude): a comma-separated string or a list.",
            "required": False,
        },
        "pause_for_recording": {
            "description": (
                "Pause at key steps for DOM inspection via Chrome DevTools. "
                "Only effective when headed=true. Default: false."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        check_urllib3_for_robot(task_name="RunE2ETests")

        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "RunE2ETests requires an org "
                "(run with --org or set org_config)."
            )

        # Read every option before anything is created, so a refused value leaves no output directory.
        headed = option_flag(self.options.get("headed"), "headed", TaskOptionsError)
        pause = option_flag(self.options.get("pause_for_recording"), "pause_for_recording", TaskOptionsError)
        include_tags = requested_names(self.options.get("include_tags"), "include_tags", TaskOptionsError)
        exclude_tags = requested_names(self.options.get("exclude_tags"), "exclude_tags", TaskOptionsError)

        repo_root = Path(self.project_config.repo_root)
        suite = option_text(self.options.get("suite"), "suite", TaskOptionsError) or DEFAULT_SUITE
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise TaskOptionsError(
                f"Robot suite not found at path: {suite_path}. "
                "Check the 'suite' task option or update the default suite path."
            )

        outputdir = option_text(self.options.get("outputdir"), "outputdir", TaskOptionsError) or DEFAULT_OUTPUT_DIR
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = repo_root / outputdir / f"e2e_{timestamp}"
        out_path.mkdir(parents=True, exist_ok=True)

        cmd = [
            sys.executable,
            "-m",
            "robot",
            "--variable",
            f"ORG_ALIAS:{org_name}",
        ]

        # Pass headed/debug mode
        if headed:
            cmd.extend(["--variable", "HEADED:true"])
        if pause and headed:
            cmd.extend(["--variable", "PAUSE_FOR_RECORDING:true"])
        elif pause and not headed:
            self.logger.warning(
                "pause_for_recording was requested but headed=false; "
                "ignoring PAUSE_FOR_RECORDING to avoid hanging headless/CI runs."
            )

        # Pass feature flags from project custom settings
        custom = getattr(self.project_config, "project__custom", {}) or {}
        for flag in FEATURE_FLAGS:
            raw_value = custom.get(flag, False)
            if isinstance(raw_value, str):
                normalized = raw_value.strip().lower()
                value = normalized in ("true", "1", "yes", "y", "on")
            else:
                value = bool(raw_value)
            robot_value = "true" if value else "false"
            cmd.extend(["--variable", f"{flag.upper()}:{robot_value}"])

        # Tag filtering
        for tag in include_tags:
            cmd.extend(["--include", tag])
        for tag in exclude_tags:
            cmd.extend(["--exclude", tag])

        cmd.extend([
            "--outputdir",
            str(out_path),
            str(suite_path),
        ])

        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its variables name the org.
        self.logger.info("Running E2E tests for the target org: %s", suite_path)
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            tail_lines = 50
            if result.stdout:
                lines = without_org(result.stdout, self.org_config).splitlines()
                tail = "\n".join(lines[-tail_lines:])
                prefix = f"... (truncated, {len(lines) - tail_lines} lines omitted)\n" if len(lines) > tail_lines else ""
                self.logger.warning("Robot stdout (last %d lines):\n%s%s", tail_lines, prefix, tail)
            if result.stderr:
                lines = without_org(result.stderr, self.org_config).splitlines()
                tail = "\n".join(lines[-tail_lines:])
                prefix = f"... (truncated, {len(lines) - tail_lines} lines omitted)\n" if len(lines) > tail_lines else ""
                self.logger.warning("Robot stderr (last %d lines):\n%s%s", tail_lines, prefix, tail)
            raise RuntimeError(
                f"E2E tests failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        self.logger.info("E2E tests passed successfully.")
