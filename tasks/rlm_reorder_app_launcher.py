"""Reorder the App Launcher via the Aura AppLauncherController/saveOrder API.

Salesforce blocks AppSwitcher Metadata API deployment on orgs whose AppMenu
contains managed ConnectedApp or Network entries. AppMenuItem.SortOrder is also
read-only via Tooling API, REST, and Apex.

The Robot suite navigates to the Lightning home page, queries all AppMenuItem
records via the Salesforce REST API (SOQL), builds a priority-ordered ID list,
and calls the Aura AppLauncherController/saveOrder action directly via sync XHR.
No modal or DOM scraping required.
"""

import subprocess
import sys
from pathlib import Path

import requests

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, project_api_version, requested_names, split_names, without_org

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    CumulusCIException = TaskOptionsError = Exception  # type: ignore

from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments

DEFAULT_SUITE = "robot/rlm-base/tests/setup/reorder_app_launcher.robot"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"
DEFAULT_PRIORITY_LABELS = (
    "Revenue Cloud,"
    "Billing,"
    "Product Catalog Management,"
    "Price Management,"
    "Dynamic Revenue Orchestrator,"
    "Rate Management,"
    "Usage Management,"
    "Approvals,"
    "Salesforce Contracts,"
    "Payments,"
    "Collections,"
    "Revenue Cloud Operations Console"
)
# One app, two labels: the platform calls the Collections console "Collections", and a build with the
# `collections` flag deploys it as "Billing - Collections"
# (templates/applications/conditional/collections/standard__CollectionConsole.app-meta.xml).
ALTERNATIVE_LABELS = {"Collections": "Billing - Collections"}
# The listed apps that a build deploys itself (templates/applications, with `ux`), and the flags of which
# one is enough. Without such an app the build is broken; the other listed apps are the platform's, and an
# org can lack one.
SHIPPED_APPS = {"Revenue Cloud": (), "Billing": ("billing", "billing_ui"), "Collections": ("collections",)}


def _names(label: str) -> set:
    """The labels of the app that has this one."""
    return next(({name, other} for name, other in ALTERNATIVE_LABELS.items() if label in (name, other)), {label})


class ReorderAppLauncher(BaseSalesforceTask):
    """Run the Robot test that applies a priority order to the App Launcher."""

    task_options = {
        "suite": {
            "description": "Path to the Robot test suite (reorder_app_launcher).",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for Robot output; each run gets its own <suite>_<timestamp> folder.",
            "required": False,
        },
        "priority_app_labels": {
            "description": (
                "Display labels of apps to place first in the App Launcher, in the desired order: "
                "a comma-separated string or a list. Labels are the display names shown in the App Launcher "
                "(e.g. 'Revenue Cloud', not 'RLM_Revenue_Cloud'). "
                "Apps not in this list follow in their current relative order. "
                "'Collections' also matches 'Billing - Collections', the label the collections flag deploys. "
                "A listed app that the org lacks is a warning, and an error for Revenue Cloud, Billing and Collections when this build deploys them. "
                f"Default: '{DEFAULT_PRIORITY_LABELS}'."
            ),
            "required": False,
        },
    }

    @staticmethod
    def _shipped_flags(label: str):
        """The flags that deploy the shipped app with this label (none for one that comes with ux), or None."""
        return next((flags for name, flags in SHIPPED_APPS.items() if label in _names(name)), None)

    def _is_shipped(self, label: str) -> bool:
        """Whether a build with this project's flags deploys the app."""
        custom = dict(getattr(self.project_config, "project__custom", None) or {})

        def on(flag: str) -> bool:
            return option_flag(custom.get(flag), flag, TaskOptionsError)
        flags = self._shipped_flags(label)
        return flags is not None and on("ux") and (not flags or any(on(flag) for flag in flags))

    def _build_ordered_app_ids(self, priority_list: list, api_version: str) -> str:
        """Query AppMenuItem via REST API and return priority-ordered ApplicationIds.

        Runs in Python (has access_token + instance_url) to avoid cross-origin XHR
        issues from browser JS (Lightning on *.lightning.force.com, REST API on
        *.my.salesforce.com).

        Returns a comma-separated string of ApplicationId values, priority apps first.
        """
        instance_url = self.org_config.instance_url.rstrip("/")
        access_token = self.org_config.access_token

        soql = (
            "SELECT ApplicationId, Label, SortOrder "
            "FROM AppMenuItem "
            "WHERE IsVisible=true "
            "ORDER BY SortOrder"
        )
        url, params, records = f"{instance_url}/services/data/v{api_version}/query", {"q": soql}, []
        while url:  # every page: an app on a later one must not count as missing
            resp = requests.get(url, params=params, headers={"Authorization": f"Bearer {access_token}"}, timeout=30)
            resp.raise_for_status()
            body = resp.json()
            records += body.get("records", [])
            next_path = None if body.get("done", True) else body.get("nextRecordsUrl")
            url, params = (f"{instance_url}{next_path}" if next_path else None), None

        # A listed label the org does not have falls back to its alternative, unless the list places that one itself.
        org_labels = {rec["Label"] for rec in records if rec.get("ApplicationId") and rec.get("Label")}
        priority_map = {}
        for i, label in enumerate(priority_list):
            alternative = ALTERNATIVE_LABELS.get(label)
            if label not in org_labels and alternative in org_labels and alternative not in priority_list:
                priority_map[alternative] = i
            else:
                priority_map[label] = i

        priority_ids: list = [None] * len(priority_list)
        remaining_ids: list = []
        for rec in records:
            label = rec.get("Label", "")
            app_id = rec.get("ApplicationId", "")
            if not app_id:
                continue
            idx = priority_map.get(label)
            if idx is not None:
                if priority_ids[idx] is not None:  # two apps with one label: keep the other in the list
                    remaining_ids.append(priority_ids[idx])
                priority_ids[idx] = app_id
            else:
                remaining_ids.append(app_id)

        unmatched = [label for label, app_id in zip(priority_list, priority_ids) if app_id is None]
        shipped = [label for label in unmatched if self._is_shipped(label) and not _names(label) & org_labels]
        if shipped:
            apps = {" or ".join(sorted(_names(label))): self._shipped_flags(label) or ("ux",) for label in shipped}
            flags = "; ".join(f"{app}: {', '.join(names)}" for app, names in apps.items())
            raise CumulusCIException(
                f"App(s) that this build deploys are not in the org's App Launcher under a label the task looks for: {', '.join(apps)}. "
                "Check that assemble_and_deploy_ux ran, and that the app has that label in the org and in templates/applications. "
                f"If the org was built without the app, set all of its flags to false in cumulusci.yml too ({flags})."
            )
        if unmatched:
            self.logger.warning(
                "Priority app(s) not found in AppMenuItem (will be skipped): %s",
                ", ".join(unmatched),
            )

        ordered = [i for i in priority_ids if i is not None] + remaining_ids
        return ",".join(ordered)

    def _run_task(self):
        check_urllib3_for_robot(task_name="ReorderAppLauncher")

        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "ReorderAppLauncher requires an org (run as part of a flow with --org, "
                "or set org_config)."
            )

        # Unset, blank or whitespace-only falls back to the default list. Read before anything is created.
        priority_labels = requested_names(
            self.options.get("priority_app_labels"), "priority_app_labels", TaskOptionsError
        ) or split_names(DEFAULT_PRIORITY_LABELS, "priority_app_labels", TaskOptionsError)

        repo_root = Path(self.project_config.repo_root)
        suite = option_text(self.options.get("suite"), "suite", TaskOptionsError) or DEFAULT_SUITE
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise FileNotFoundError(f"Robot suite not found: {suite_path}")

        outputdir = option_text(self.options.get("outputdir"), "outputdir", TaskOptionsError) or DEFAULT_OUTPUT_DIR

        api_version = project_api_version(self.project_config, TaskOptionsError)

        ordered_ids = self._build_ordered_app_ids(priority_labels, api_version)
        ordered_list = [i for i in ordered_ids.split(",") if i]
        self.logger.info(
            "App order resolved: %d total app(s) queued for reorder.",
            len(ordered_list),
        )

        out_path = robot_results_dir(repo_root / outputdir, suite_path)
        cmd = [
            sys.executable,
            "-m",
            "robot",
            "--variable",
            f"ORG_ALIAS:{org_name}",
            *scratch_org_arguments(self.org_config),
            "--variable",
            f"ORDERED_APP_IDS:{ordered_ids}",
            "--outputdir",
            str(out_path),
            str(suite_path),
        ]
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its variables name the org.
        self.logger.info("Reordering App Launcher for the target org: %s", suite_path)
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            self.logger.error("Robot stdout: %s", without_org(result.stdout, self.org_config)[-3000:])
            self.logger.error("Robot stderr: %s", without_org(result.stderr, self.org_config)[-1000:])
            raise RuntimeError(
                f"App Launcher reorder Robot test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        self.logger.info("App Launcher reordered successfully.")
