"""Create the DRO fallout and jeopardy decision tables on a fresh build.

Turning on the Fallout and Jeopardy org preferences (the settings metadata under
unpackaged/pre/2_settings) does not create the two decision tables the features read. The
Setup page does: after it sets the preference it PUTs the DRO configuration resource, which
deploys the bundled table definition and activates the table. Without the tables a
failing auto step goes Fatally Failed at once with "Fallout Rule is misconfigured: Specify valid
name for Data set Link", with no retry, and manual steps never get a jeopardy threshold.
[Platform behaviour, traced]

This task makes the same PUT, only for a table that is missing. The platform replaces
a table that already exists (deactivate, delete, redeploy), so calling it for a present table
would empty it; hence the existence check, which also makes a rerun a no-op.
[Platform behaviour, traced]
The tables hold no rows until they are refreshed, and the refresh skips a table that is not
Active, so this task waits until each table it created is Active. Run the DRO decision-table
refresh after the rules are loaded (prepare_dro does).
"""
import time
from typing import Dict, List

# Import before CumulusCI: see tasks/soql_utils.py usage elsewhere (cumulusci replaces the tasks package path).
from tasks.soql_utils import (
    network_reason, option_text, positive_int, project_api_version, soql_quote, url_path, without_org,
)

try:
    import requests
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:  # pragma: no cover - offline test environment
    requests = None
    BaseSalesforceTask = object
    CommandException = Exception
    TaskOptionsError = Exception

# Same connection policy as RefreshDecisionTable._make_request: 120 s timeout; GETs try 3 times,
# the PUT once (see _request).
CONNECTION_ATTEMPTS = 3
REQUEST_TIMEOUT = 120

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
            "description": f"How long to wait for the created tables to become Active (one budget for all). Default {WAIT_SECONDS}.",
            "required": False,
        },
    }

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.org_config.access_token}",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, url: str, retry: bool = True, **kwargs):
        """requests.request with the refresh task's timeout and retry on dropped connections.

        retry=False sends once. The PUT uses it: when the server took the request and the socket
        drops before the answer, requests raises ConnectionError although the handler may still be
        deploying, and a resend would reach a handler that deactivates, deletes and redeploys an
        existing table. The caller decides success by polling the tables instead.
        """
        attempts = CONNECTION_ATTEMPTS if retry else 1
        for attempt in range(1, attempts + 1):
            try:
                return requests.request(method, url, headers=self._headers(), timeout=REQUEST_TIMEOUT, **kwargs)
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                if attempt == attempts:
                    raise
                # No org identifier: the host is the org's instance address, and the log is kept.
                self.logger.warning(
                    f"{method.upper()} {url_path(url)} failed on attempt {attempt}/{attempts} "
                    f"({network_reason(exc, url, self.org_config)}); retrying"
                )
                time.sleep(2 * attempt)

    def _tables(self, api_version: str) -> Dict[str, str]:
        """DeveloperName -> Status for the two tables that exist."""
        names = ", ".join(soql_quote(name) for name, _ in TABLES)
        resp = self._request(
            "get",
            f"{self.org_config.instance_url}/services/data/v{api_version}/query",
            params={"q": f"SELECT DeveloperName, Status FROM DecisionTable WHERE DeveloperName IN ({names})"},
        )
        if not resp.ok:
            raise CommandException(
                f"DecisionTable query failed: {resp.status_code} {without_org(resp.text, self.org_config)}")
        return {r["DeveloperName"]: r.get("Status") for r in resp.json().get("records", [])}

    def _run_task(self):
        api_version = project_api_version(self.project_config, TaskOptionsError)
        raw = option_text(self.options.get("wait_seconds"), "wait_seconds", TaskOptionsError)
        wait = WAIT_SECONDS if raw is None else positive_int(raw, "wait_seconds", TaskOptionsError)
        existing = self._tables(api_version)
        missing: List = [(n, k) for n, k in TABLES if n not in existing]
        for name, status in existing.items():
            if status == "Active":
                self.logger.info("Decision table %s already exists (Active); not recreated", name)
            else:
                # The configuration call replaces an existing table, so it is not used to repair one.
                self.logger.warning(
                    "Decision table %s already exists with status %s, not Active; it is left as is and "
                    "refresh_dt_dro will skip it until it is activated (Setup > Decision Tables)",
                    name, status,
                )
        if not missing:
            return
        values = {key: "true" for _, key in missing}
        dropped = None
        try:
            resp = self._request(
                "put",
                f"{self.org_config.instance_url}/services/data/v{api_version}{CONFIG_PATH}",
                retry=False,
                json={"values": values},
            )
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            # Never resent: the handler may have taken the request. The poll below decides.
            dropped = exc
            # No org identifier: the log is kept.
            reason = network_reason(exc, self.org_config.instance_url, self.org_config)
            self.logger.warning(
                f"PUT {CONFIG_PATH} got no answer ({reason}); not resending, checking whether the tables appear"
            )
        else:
            if not resp.ok:
                raise CommandException(
                    f"PUT {CONFIG_PATH} failed ({resp.status_code}): {without_org(resp.text, self.org_config)}")
        created = [n for n, _ in missing]
        deadline = time.time() + wait
        while True:
            now = self._tables(api_version)
            pending = {n: now.get(n) or "absent" for n in created if now.get(n) != "Active"}
            if not pending:
                break
            if time.time() >= deadline:
                detail = ", ".join(f"{n} ({st})" for n, st in pending.items())
                raise CommandException(
                    f"The configuration call {'got no answer' if dropped else 'succeeded'} but these tables were not Active within {wait}s: "
                    f"{detail}. Refresh skips a table that is not Active. Check that the Fallout and "
                    "Jeopardy org preferences are on (unpackaged/pre/2_settings "
                    "DynamicFulfillmentOrchestrator settings)."
                )
            time.sleep(POLL_SECONDS)
        for name in created:
            self.logger.info("Decision table %s created (%s)", name, now[name])
