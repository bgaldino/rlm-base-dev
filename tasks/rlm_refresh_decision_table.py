import time
from abc import abstractmethod
from typing import List

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import (
    check_address, network_reason, option_flag, option_text, project_api_version, requested_names, soql_quote, url_path,
    without_org,
)

# Why: skills/cci-orchestration/references/custom-task-authoring.md → Import Pattern (tasks.* first) and Task Options (no offline process_bool_arg fallback).
try:
    import requests
    from cumulusci.tasks.sfdx import SFDXBaseTask
    from cumulusci.core.keychain import BaseProjectKeychain
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:  # pragma: no cover - exercised only in the offline test environment
    requests = None
    SFDXBaseTask = object
    BaseProjectKeychain = object
    CommandException = Exception
    TaskOptionsError = Exception


CONNECTION_ATTEMPTS = 3


def queued_guidance(is_incremental):
    """What to check once a queued refresh completes. Kept identical to the copy in
    rlm_manage_decision_tables.py; tests/cci_tasks/test_decision_table_tasks.py holds them together."""
    # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Queued is not refreshed.
    # False requests no incremental; it is not a request for a full refresh.
    requested = ("an incremental request does not fix the type that runs" if is_incremental
                 else "with no incremental requested, the platform chooses the type")
    return (
        f"Completion is asynchronous, and {requested}: "
        "a full refresh advances LastSyncDate, an incremental one only LastIncrementalSyncDate. "
        "AFTER the job completes, judge it by the later of the two."
    )


# Queues the refreshDecisionTable action for each named table; backs every refresh_dt_* task.
class RefreshDecisionTable(SFDXBaseTask):

    # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Auth and the token refresh.
    salesforce_task = True

    def _update_credentials(self):
        """Refresh the OAuth token before the task runs."""
        # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Auth and the token refresh.
        with self.org_config.save_if_changed():
            self.org_config.refresh_oauth_token(self.project_config.keychain)

    # Task options are used to set up configuration settings for this particular task.
    task_options = {
        "access_token": {
            "description": "The access token for the org. Defaults to the project default",
        },
        "developerNames": {
            "description": "Required. DeveloperName of each active decision table to refresh: a comma-separated string or a list. Blank entries are ignored; an empty value is refused.",
            "required": True,
        },
        "isIncremental": {
            "description": "Specifies whether to trigger an incremental refresh (true) or not (false); blank or unset means false, a list is refused, and an unparseable value such as maybe is refused. If set to true, this field triggers an update only on changes made to the recent sObject data instead of performing a full refresh. An incremental refresh advances LastIncrementalSyncDate, not LastSyncDate. In Release 264, false lets the platform choose full or incremental itself.",
            "required": False,
        },
    }

    # Initialize the task options and environment variables    
    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        self.env = self._get_env()

    # Load keychain with either the current keychain or generate a new one based on environment configuration
    def _load_keychain(self):
        if not hasattr(self, 'keychain') or not self.keychain:
            keychain_class = self.get_keychain_class() or BaseProjectKeychain
            keychain_key = self.get_keychain_key() if keychain_class.encrypted else None
            self.keychain = keychain_class(self.project_config or self.universal_config, keychain_key)
            if self.project_config:
                self.project_config.keychain = self.keychain

    # Prepare runtime by loading keychain and setting up access token and instance URL from options or defaults
    def _prep_runtime(self):
        self._load_keychain()
        # A falsy non-string (YAML false or 0) is unset, not the text "False" or "0".
        self.access_token = option_text(self.options.get("access_token") or None, "access_token", TaskOptionsError) or self.org_config.access_token
        self.instance_url = option_text(self.options.get("instance_url") or None, "instance_url", TaskOptionsError) or self.org_config.instance_url

    def _option_text(self, name):
        return option_text(self.options.get(name), name, TaskOptionsError)

    def _option_flag(self, name) -> bool:
        """soql_utils.option_flag: None, blank or whitespace is False, any int its truth value, and a
        list or an unparseable value is refused by name."""
        return option_flag(self.options.get(name), name, TaskOptionsError)

    def _option_names(self, name) -> List[str]:
        return requested_names(self.options.get(name), name, TaskOptionsError)

    # Execute the task after preparation, where the core functionality will be implemented
    def _run_task(self):
        # Options are read before any request: a refused option must leave the org untouched.
        # Why: skills/cci-orchestration/references/custom-task-authoring.md → Task Options (the option helpers).
        developer_names = self._option_names("developerNames")
        is_incremental = self._option_flag("isIncremental")
        if not developer_names:
            raise TaskOptionsError("developerNames is required: name at least one decision table to refresh")
        self._prep_runtime()
        
        # Debug: Print the values of developer_names and is_incremental
        self.logger.info(f"developer_names: {developer_names}")
        self.logger.info(f"is_incremental: {is_incremental}")

        # De-duplicate, then skip missing/inactive tables and fail on any that do not queue.
        # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Missing, inactive and failed tables.
        seen = set()
        developer_names = [
            name for name in developer_names
            if not (name.lower() in seen or seen.add(name.lower()))
        ]
        found = self._query_decision_table_statuses(developer_names)
        missing, inactive, refreshable = [], [], []
        for name in developer_names:
            table = found.get(name.lower())
            if table is None:
                missing.append(name)
            elif table.get("Status") != "Active":
                inactive.append(f"{name} ({table.get('Status')})")
            else:
                # The org's spelling, not the caller's.
                refreshable.append(table["DeveloperName"])
        if missing:
            self.logger.warning(
                f"Skipping {len(missing)} decision table(s) not in this org: {', '.join(missing)}"
            )
        if inactive:
            self.logger.warning(
                f"Skipping {len(inactive)} decision table(s) that are not Active; refreshDecisionTable "
                f"needs an active table: {', '.join(inactive)}"
            )
        failed = []
        for name in refreshable:
            # One table's exception must not abandon the tables after it.
            try:
                queued = self._refresh_decision_table(name, is_incremental)
            except CommandException as exc:
                # The request's own error: its text is already without the org (`_make_request`).
                self.logger.error(f"Exception refreshing Decision Table '{name}': {exc}")
                queued = False
            except Exception as exc:
                # No org identifier: an exception's text can hold the instance address or the username.
                reason = network_reason(exc, self.instance_url, self.org_config)
                self.logger.error(f"Exception refreshing Decision Table '{name}': {reason}")
                queued = False
            if not queued:
                failed.append(name)
        self.logger.info(
            f"Refresh summary: {len(refreshable) - len(failed)} queued, "
            f"{len(failed)} not queued, {len(missing) + len(inactive)} skipped"
        )
        if failed:
            raise CommandException(
                f"Failed to queue a refresh for {len(failed)} decision table(s): {', '.join(failed)}"
            )

    def _query_decision_table_statuses(self, developer_names):
        """Return {lowercased DeveloperName: record} for the named tables in the org.

        Raises when the query itself fails: without it a missing table cannot be told
        apart from a failed refresh, and the refreshes would fail for the same reason.
        """
        quoted = ", ".join(soql_quote(name) for name in developer_names)
        url, headers = self._build_url_and_headers("query")
        response = self._make_request(
            "get",
            url,
            headers=headers,
            params={"q": "SELECT DeveloperName, Status FROM DecisionTable "
                         f"WHERE DeveloperName IN ({quoted})"},
        )
        if not isinstance(response, dict) or "records" not in response:
            raise CommandException("Could not query DecisionTable to check which tables exist in this org")
        return {rec["DeveloperName"].lower(): rec for rec in response["records"]}

    def _shown(self, answer) -> str:
        """What the org answered, without the values that name the org: the log is kept."""
        return without_org(answer, getattr(self, "org_config", None), getattr(self, "instance_url", None))

    # Core logic to refresh decision tables. Returns True only when the refresh queued.
    def _refresh_decision_table(self, developer_name, is_incremental):
        url, headers = self._build_url_and_headers("actions/standard/refreshDecisionTable")
        # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Request shape.
        payload = {
            "inputs": [
                {
                    "decisionTableApiName": developer_name,
                    "isDecisionTableIncremental": is_incremental
                }
            ]
        }
        response = self._make_request("post", url, headers=headers, json=payload)
        if response:
            # Debug: Print the type and content of the response
            self.logger.info(f"Type of response: {type(response)}")
            self.logger.info(f"Content of response: {self._shown(response)}")

            # Handle the case where response is a list
            if isinstance(response, list):
                if len(response) > 0:
                    result = response[0]
                else:
                    self.logger.error(f"Empty response list for Decision Table '{developer_name}'")
                    return False
            elif isinstance(response, dict):
                result = response
            else:
                raise TypeError(f"Unexpected response type: {type(response)}")

            # Only an explicit Queued counts; kept identical to manage_decision_tables.
            # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Queued is not refreshed.
            success = result.get('isSuccess')
            status = ((result.get('outputValues') or {}).get('Status') or '').strip() or 'Unknown'
            if success and status.lower() == 'queued':
                self.logger.info(
                    f"Refresh queued for Decision Table '{developer_name}' - Status: {status}. "
                    + queued_guidance(is_incremental)
                )
                return True
            elif success:
                self.logger.error(
                    f"Decision Table '{developer_name}' was accepted but reported "
                    f"Status: {status} (expected 'Queued'); treating as not queued. "
                    "If this is a new platform status rather than a failure, confirm with "
                    "check_decision_table_freshness once any queued job completes, then "
                    "extend the accepted set."
                )
            else:
                self.logger.error(f"Decision Table '{developer_name}' Refresh Process Failed")
                errors = result.get('errors', [])
                for error in errors:
                    if isinstance(error, dict):
                        self.logger.error(f"Error: {self._shown(error.get('message', 'Unknown error'))}")
                    else:
                        self.logger.error(f"Error: {self._shown(error)}")
        else:
            self.logger.error(f"No response received for Decision Table '{developer_name}'")
        return False

    # Helper to construct the request URL and headers for making API calls
    def _build_url_and_headers(self, endpoint):
        url = f"{self.instance_url}/services/data/v{project_api_version(self.project_config, TaskOptionsError)}/{endpoint}"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        return url, headers

    # Make an HTTP request using the requests library and handle the response
    def _make_request(self, method, url, **kwargs):
        check_address(method, url, CommandException)
        # Why: skills/decision-tables/references/build-refresh-tasks.md → The CCI refresh tasks → Dropped connections.
        for attempt in range(1, CONNECTION_ATTEMPTS + 1):
            try:
                response = requests.request(method, url, timeout=120, **kwargs)
                break
            except requests.RequestException as exc:
                reason = network_reason(exc, url, self.org_config)
                retry = isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout))
                if not retry or attempt == CONNECTION_ATTEMPTS:
                    # from None: the raw error's text names the host, and a traceback is kept in the log too.
                    raise CommandException(f"{method.upper()} {url_path(url)} failed: {reason}") from None
                # No org identifier: the host is the org's instance address, and the log is kept.
                self.logger.warning(
                    f"{method.upper()} {url_path(url)} failed on attempt {attempt}/{CONNECTION_ATTEMPTS} "
                    f"({reason}); retrying"
                )
                time.sleep(2 * attempt)
        if response.ok:
            return response.json()
        else:
            # No org identifier: the host is the org's instance address, and the log is kept.
            self.logger.error(
                f"Failed {method.upper()} request to {url_path(url)}: {without_org(response.text, self.org_config, url)}")
            return None

    # Abstract method to get the keychain class, needs to be implemented by subclasses
    @abstractmethod
    def get_keychain_class(self):
        pass

    # Abstract method to retrieve the keychain key, needs to be implemented by subclasses
    @abstractmethod
    def get_keychain_key(self):
        pass
