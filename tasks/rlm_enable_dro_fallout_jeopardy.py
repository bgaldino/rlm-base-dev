"""Create the DRO fallout and jeopardy decision tables on a fresh build.

Turning on the Fallout and Jeopardy org preferences (the settings metadata under
unpackaged/pre/2_settings) does not create the two decision tables the features read. The
Setup page does: after it sets the preference it PUTs the DRO configuration resource, whose
handler deploys the bundled table definition and activates the table. Without the tables a
failing auto step ends with "Fallout Rule is misconfigured: Specify valid name for Data set
Link" instead of its real error, and manual steps never get a jeopardy threshold.
[Core: DfoConfigInfoApiServiceImpl, core-264-public]

This task makes the same PUT, only for a table that is missing. The platform handler replaces
a table that already exists (deactivate, delete, redeploy), so calling it for a present table
would empty it; hence the existence check, which also makes a rerun a no-op.
[Core: DfoConfigInfoApiServiceImpl.enableFalloutManagement / enableJeopardyManagement]
The tables hold no rows until they are refreshed, so run the DRO decision-table refresh
after the rules are loaded (prepare_dro does).
"""
import time
from typing import Dict, List

# Import before CumulusCI: see tasks/soql_utils.py usage elsewhere (cumulusci replaces the tasks package path).
from tasks.soql_utils import project_api_version, soql_quote

try:
    import requests
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:  # pragma: no cover - offline test environment
    requests = None
    BaseSalesforceTask = object
    TaskOptionsError = Exception

# DecisionTable.DeveloperName created by each feature, and the value key the resource takes.
TABLES = (
    ("FulfillmentFalloutRules", "DfoEnableFalloutSettings"),
    ("Fulfillment_Step_Jeopardy_Rule_Decision_Table", "DfoEnableJeopardySettings"),
)
CONFIG_PATH = "/connect/revenue/dro/configurations"
WAIT_SECONDS = 90
POLL_SECONDS = 3


class EnableDroFalloutJeopardy(BaseSalesforceTask):
    """Create the fallout and jeopardy decision tables when they are missing."""

    task_options = {
        "wait_seconds": {
            "description": f"How long to wait for each created table to appear. Default {WAIT_SECONDS}.",
            "required": False,
        },
    }

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.org_config.access_token}",
            "Content-Type": "application/json",
        }

    def _tables(self, api_version: str) -> Dict[str, str]:
        """DeveloperName -> Status for the two tables that exist."""
        names = ", ".join(soql_quote(name) for name, _ in TABLES)
        resp = requests.get(
            f"{self.org_config.instance_url}/services/data/v{api_version}/query",
            headers=self._headers(),
            params={"q": f"SELECT DeveloperName, Status FROM DecisionTable WHERE DeveloperName IN ({names})"},
        )
        if not resp.ok:
            raise TaskOptionsError(f"DecisionTable query failed: {resp.status_code} {resp.text}")
        return {r["DeveloperName"]: r.get("Status") for r in resp.json().get("records", [])}

    def _run_task(self):
        api_version = project_api_version(self.project_config, TaskOptionsError)
        raw = self.options.get("wait_seconds")
        wait = WAIT_SECONDS if raw in (None, "") else int(raw)
        existing = self._tables(api_version)
        missing: List = [(n, k) for n, k in TABLES if n not in existing]
        for name in existing:
            self.logger.info("Decision table %s already exists (%s); not recreated", name, existing[name])
        if not missing:
            return
        values = {key: "true" for _, key in missing}
        resp = requests.put(
            f"{self.org_config.instance_url}/services/data/v{api_version}{CONFIG_PATH}",
            headers=self._headers(),
            json={"values": values},
        )
        if not resp.ok:
            raise TaskOptionsError(
                f"PUT {CONFIG_PATH} failed ({resp.status_code}): {resp.text}. The running user needs the "
                "Dynamic Fulfillment Orchestrator admin permission and Create Decision Tables."
            )
        deadline = time.time() + wait
        while True:
            now = self._tables(api_version)
            still = [n for n, _ in missing if n not in now]
            if not still:
                break
            if time.time() >= deadline:
                raise TaskOptionsError(
                    f"The configuration call succeeded but {', '.join(still)} did not appear within {wait}s. "
                    "Check that the Fallout and Jeopardy org preferences are on (unpackaged/pre/2_settings "
                    "DynamicFulfillmentOrchestrator settings) and that the user can create decision tables."
                )
            time.sleep(POLL_SECONDS)
        for name, status in now.items():
            self.logger.info("Decision table %s created (%s)", name, status)
