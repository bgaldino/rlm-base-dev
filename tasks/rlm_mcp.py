"""
Configure the build's MCP servers on an org (Tooling API writes).

Companion to the ``unpackaged/post_mcp`` and ``unpackaged/post_mcp_custom`` metadata
bundles. They deploy the ``RLM_McpClient`` External Client Application and (custom
server only) the ``RLM_CloneSalesTransaction`` invocable and its
``RLM_McpSalesTransactions`` permission set. This task writes, through the Tooling API:

  * the activations of the hosted servers in the lists below (``McpServerAccess``); the GA
    Salesforce MCP Server rows (``platform_headless`` and two others) are activated only
    by ``-o salesforce_mcp_server True``, alone
  * the custom ``RLMSalesTransactions`` server: ``McpServerDefinition``,
    its ``McpServerToolDefinition`` tools, and their
    ``McpServerToolApiDefinition`` bindings, plus its own access record

``McpServerDefinition`` metadata can carry its tools and bindings inline, so a metadata
deploy can create a server with its tools. This task writes the tools and bindings
through the Tooling API as a repo choice (metadata deploys of API_CATALOG, CLASSIC and
CONNECT tools were each measured to work). ``McpServerAccess`` is Tooling-only, so a
metadata deploy cannot activate a server; that is why this task exists.

The custom server is optional (``mcp_custom_server`` flag, or ``-o custom_server``):
it is a stopgap for place and clone, which no hosted server is known to cover yet
(``revenue-cloud`` is being withdrawn; see the mcp-integration skill's
``salesforce-mcp-server.md``).

ORDERING THAT MATTERS: deploy ``unpackaged/post_mcp_custom`` before running this, because
the ``cloneSalesTransaction`` CLASSIC binding references the Apex invocable by
path (``/actions/custom/apex/RLM_CloneSalesTransaction``). Creating the binding
first fails.

Prerequisites are resolved before the first write: with the custom server
enabled, a missing invocable fails the task with nothing modified.

Every write checks for an existing record first, so re-running is safe and
reports ``already``. An access record that exists but is inactive is reactivated;
one linked to the wrong server fails instead of counting as done. After the writes every
access record meant to be active is read back (stored once, active, linked to its server), and
a create reply without an id fails.
``-o dry_run True`` reports intended changes and writes nothing.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import requests

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote

try:
    from cumulusci.core.tasks import BaseTask
    from cumulusci.core.exceptions import TaskOptionsError, CommandException
    from cumulusci.salesforce_api.exceptions import MetadataApiError
    from cumulusci.tasks.salesforce import Deploy
    from cumulusci.tasks.salesforce.users.permsets import AssignPermissionSets
except ImportError:  # pragma: no cover - offline import path
    BaseTask = Deploy = AssignPermissionSets = object
    TaskOptionsError = Exception
    CommandException = Exception
    MetadataApiError = Exception


# Hosted servers the Revenue Cloud MCP path needs. DeveloperName is the registered
# standard-server name, `<apiDomainName>_<serverName>` with `-` as `_`. revenue-cloud
# registers under domain "revenue" on 264; the other two stay on "industries". An
# unregistered name is read as a custom server and fails with "McpServerId is required".
# [Platform behaviour, traced] The pre-264 domain
# ("industries" on 262) is inferred, not read from 262 source or measured on a 262 org.
# [inferred]
# MasterLabel is what Setup shows.
CORE_HOSTED: Tuple[Tuple[str, str], ...] = (
    ("revenue_revenue_cloud", "revenue-cloud"),
    ("industries_revenue_cloud_billing", "revenue-cloud-billing"),
    ("industries_revenue_configurator", "revenue-configurator"),
)
# The same list with the pre-264 domain: API version 68.0 is 264, so below it revenue-cloud
# is taken to register as industries_revenue_cloud. [inferred]
CORE_HOSTED_PRE_264: Tuple[Tuple[str, str], ...] = (
    ("industries_revenue_cloud", "revenue-cloud"),
) + CORE_HOSTED[1:]


def core_hosted(api_version: Any) -> Tuple[Tuple[str, str], ...]:
    """The Revenue Cloud hosted servers as registered at `api_version` (68.0 and above is 264)."""
    try:
        major = float(str(api_version).strip())
    except ValueError:
        raise TaskOptionsError(f"api_version must be a number such as 68.0, got {api_version!r}")
    return CORE_HOSTED if major >= 68.0 else CORE_HOSTED_PRE_264


# Broad platform servers, opt-in via `-o platform_servers True`. Off by default:
# sobject-all exposes read/write across every object in the org, which is a wider
# grant than the Revenue Cloud servers above and should be a deliberate choice.
# headless-360 (Beta) retires 2027-03-08; its GA replacement, the Salesforce MCP Server
# (platform_headless), is in SALESFORCE_MCP_SERVER below, not here.
PLATFORM_HOSTED: Tuple[Tuple[str, str], ...] = (
    ("platform_sobject_all", "sobject-all"),
    ("platform_headless_360", "headless-360"),
)

# The GA Salesforce MCP Server access rows, activated alone by `-o salesforce_mcp_server True`
# (prepare_mcp, mcp on and tso off). The platform_headless label is the one Setup shows
# [Repo: skills/mcp-integration/references/salesforce-mcp-server.md]; the other two labels
# are taken from their names [inferred], and a differing label only warns. On a rerun all three
# rows read back Active with McpServerId null: stored rows, not their first creation. [Measured:
# 2027-01-01, 264.15 scratch org]
SALESFORCE_MCP_SERVER: Tuple[Tuple[str, str], ...] = (
    ("platform_headless", "headless"),
    ("platform_sobject_reads", "sobject-reads"),
    ("industries_pricing_ngp", "pricing-ngp"),
)

# Servers this task never activates, whatever its lists or options say: a DeveloperName
# containing one of these (any case, any prefix) is dropped with a log line.
NEVER_ACTIVATED: Tuple[str, ...] = ("metadata_experts", "salesforce_api_context")


def never_activated(developer_name: str) -> bool:
    name = developer_name.lower()
    return any(blocked in name for blocked in NEVER_ACTIVATED)

# Rejections that say a registered hosted server is not offered to this org. A name the
# platform does not register is NOT here: it reads as a custom server ("McpServerId is
# required"), which means the core_hosted list is wrong and must fail (the
# SALESFORCE_MCP_SERVER rows are the one exception, below).
# [Platform behaviour, traced] [Measured: 2026-11-28, 264, fresh scratch org]
HOSTED_UNAVAILABLE_MARKS: Tuple[str, ...] = (
    "FUNCTIONALITY_NOT_ENABLED",
    "isn't available to your org",
)

# The reply to a name the platform does not register. For SALESFORCE_MCP_SERVER rows only,
# it is NOT OFFERED as well: a 264 patch before 264.15 does not register them, and the build
# goes on without them. That such an org returns this reply is read from the comments above,
# not measured on one. [Repo: tasks/rlm_mcp.py] [inferred] For any other row it still fails.
UNREGISTERED_NAME_MARK = "McpServerId is required"
SALESFORCE_MCP_SERVER_UNAVAILABLE_MARKS: Tuple[str, ...] = HOSTED_UNAVAILABLE_MARKS + (
    UNREGISTERED_NAME_MARK,
)

# From the Tooling API rejection `No "<id>" identifier found for source "CONNECT"`:
# the org's Connect catalog has no such identifier. (A bad operation on a known
# identifier reads "found for identifier", so it stays a failure.)
UNRESOLVED_IDENTIFIER_MARK = "identifier found for source"

CUSTOM_SERVER_DEVELOPER_NAME = "RLMSalesTransactions"
CUSTOM_SERVER_LABEL = "rlm-sales-transactions"
CUSTOM_SERVER_DESCRIPTION = "Place and clone Revenue Cloud sales transactions"

# (tool name, apiSource, apiIdentifier, operation). The two entries show both
# binding styles: CONNECT hits a Connect API resource, CLASSIC hits an Apex
# @InvocableMethod by action path. A CONNECT identifier is the API's
# "<domain>-<sub-domain>", lowercased; 264 re-catalogued place from
# industries-revenue to Revenue/TransactionManagement.
CUSTOM_TOOLS: Tuple[Tuple[str, str, str, str], ...] = (
    (
        "placeSalesTransaction",
        "CONNECT",
        "revenue-transactionmanagement",
        "placeSalesTransaction",
    ),
    (
        "cloneSalesTransaction",
        "CLASSIC",
        "/actions/custom/apex/RLM_CloneSalesTransaction",
        "RLM_CloneSalesTransaction",
    ),
)

# Bindings an earlier version of this task created, which no longer resolve. A tool
# bound only to one of these is rebound rather than failed. (ToolId is unique on
# McpServerToolApiDefinition, so the old binding is deleted before the new create.)
LEGACY_BINDINGS: Dict[str, Tuple[Tuple[str, str, str], ...]] = {
    "placeSalesTransaction": (
        ("CONNECT", "industries-revenue", "placeSalesTransaction"),
    ),
}


class ConfigureMcpServers(BaseTask):
    """Activate hosted MCP servers and build the custom sales-transactions server."""

    # Every operation here talks to an org. Without this, BaseTask.salesforce_task
    # defaults to False, cci offers no `--org` option, and the task can only ever
    # hit the default org.
    salesforce_task = True

    task_options = {
        "operation": {
            "description": (
                "'ensure' (default) creates anything missing; 'list' reports the "
                "org's current MCP surface and changes nothing."
            ),
            "required": False,
        },
        "platform_servers": {
            "description": (
                "If true, also activate the broad platform servers "
                f"({', '.join(label for _, label in PLATFORM_HOSTED)}). "
                "Defaults to false; blank is unset, and a list or an unparseable value is refused."
            ),
            "required": False,
        },
        "salesforce_mcp_server": {
            "description": (
                "If true, activate only the Salesforce MCP Server access rows "
                f"({', '.join(name for name, _ in SALESFORCE_MCP_SERVER)}): no Revenue Cloud, "
                "platform or custom server. With operation list it also checks the servers "
                "configure_mcp_servers manages. Defaults to false; blank is unset, and a list or an "
                "unparseable value is refused."
            ),
            "required": False,
        },
        "custom_server": {
            "description": (
                "If false, skip the custom RLMSalesTransactions server and configure "
                "only the hosted ones. Defaults to the mcp_custom_server feature flag "
                "(true when the flag is absent); blank is unset. A list or an unparseable "
                "value is refused."
            ),
            "required": False,
        },
        "api_version": {
            "description": (
                "Salesforce API version override. Below 68.0 (pre-264) the revenue-cloud server is "
                "registered as industries_revenue_cloud instead of revenue_revenue_cloud."
            ),
            "required": False,
        },
        "dry_run": {
            "description": (
                "If true, log intended changes without writing to the org. Defaults to false; "
                "blank is unset, and a list or an unparseable value is refused."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        # Every option is read before the first request, so a refused one leaves the org untouched.
        # None, blank or whitespace is unset; a list, or a boolean that isn't one, is refused by name.
        operation = (option_text(self.options.get("operation"), "operation", TaskOptionsError) or "ensure").lower()
        if operation not in {"ensure", "list"}:
            raise TaskOptionsError("operation must be 'ensure' or 'list'")

        self.dry_run = option_flag(self.options.get("dry_run"), "dry_run", TaskOptionsError)
        self.access_token = self.org_config.access_token
        self.instance_url = self.org_config.instance_url
        self.api_version = project_api_version(
            self.project_config, TaskOptionsError, "68.0",
            option_text(self.options.get("api_version"), "api_version", TaskOptionsError),
        )

        self.created: List[str] = []
        self.skipped: List[str] = []
        self.failed: List[str] = []
        self.unavailable: List[str] = []
        self.warnings: List[str] = []

        wanted_hosted = list(core_hosted(self.api_version))
        platform = option_flag(self.options.get("platform_servers"), "platform_servers", TaskOptionsError)
        salesforce_only = option_flag(
            self.options.get("salesforce_mcp_server"), "salesforce_mcp_server", TaskOptionsError
        )
        if platform:
            wanted_hosted.extend(PLATFORM_HOSTED)

        # Absent flag counts as on, the historical default. prepare_mcp's `when:` reads an
        # absent flag as off, so the flow relies on mcp_custom_server being declared.
        # A blank custom_server is unset, so it falls back to the flag too.
        if option_text(self.options.get("custom_server"), "custom_server", TaskOptionsError) is None:
            flag = getattr(self.project_config, "project__custom__mcp_custom_server", None)
            want_custom = option_flag(flag, "mcp_custom_server", TaskOptionsError, default=True)
        else:
            want_custom = option_flag(self.options.get("custom_server"), "custom_server", TaskOptionsError)

        # A Trialforce source build gets none of the three rows, whatever options a flow step
        # passes. Run by hand, outside a flow, the task still ensures them: an owner does so on an
        # org spun from the template, from a project whose tso flag is on (mcp-integration Quick Rule 9).
        tso = option_flag(getattr(self.project_config, "project__custom__tso", None), "tso", TaskOptionsError)
        in_flow = getattr(self, "flow", None) is not None
        if salesforce_only and tso and in_flow and operation == "ensure" and not self.dry_run:
            raise TaskOptionsError(
                "salesforce_mcp_server is refused in a flow step with the tso flag on: a Trialforce "
                "source build gets no Salesforce MCP Server rows. Run configure_salesforce_mcp_server "
                "outside a flow on an org spun from the template, or pass -o operation list or "
                "-o dry_run True to inspect."
            )

        self._preflight()

        if operation == "list":
            # The three rows are reported alongside what configure_mcp_servers manages.
            if salesforce_only:
                wanted_hosted.extend(SALESFORCE_MCP_SERVER)
            self._list_surface(wanted_hosted, want_custom)
            return

        if salesforce_only:
            given = [name for name in ("platform_servers", "custom_server")
                     if option_text(self.options.get(name), name, TaskOptionsError) is not None]
            if given:
                self.logger.info(f"salesforce_mcp_server is on, so {', '.join(given)} ignored")
            wanted_hosted = list(SALESFORCE_MCP_SERVER)
            want_custom = False

        # Resolve every prerequisite before the first write, so a missing one leaves
        # the org untouched instead of half-configured.
        if want_custom:
            self._preflight_custom()

        self._ensure_hosted(wanted_hosted)
        if want_custom:
            self._ensure_custom_server()
        elif not salesforce_only:
            self.logger.info("Skipping custom server (custom_server=False)")

        self._report()

    # ─── Preflight ──────────────────────────────────────────────────────────

    def _preflight(self):
        """Fail fast and legibly when the org has no MCP feature."""
        records = self._tooling_query(
            "SELECT QualifiedApiName FROM EntityDefinition "
            "WHERE QualifiedApiName = 'McpServerDefinition'"
        )
        if not records:
            raise CommandException(
                "This org has no McpServerDefinition entity, so it lacks the MCP "
                "feature. Nothing here can be configured against it."
            )

    def _preflight_custom(self):
        """The CLASSIC binding references the clone invocable by action path, so the
        class must already be deployed (deploy_post_mcp_custom) before anything is written."""
        records = self._tooling_query(
            "SELECT Id FROM ApexClass WHERE Name = 'RLM_CloneSalesTransaction'"
        )
        if not records:
            raise CommandException(
                "ApexClass RLM_CloneSalesTransaction is not on this org, and the "
                "cloneSalesTransaction binding needs it. Run deploy_post_mcp_custom first, or "
                "pass -o custom_server False. No records were modified."
            )

    # ─── Hosted servers ─────────────────────────────────────────────────────

    def _ensure_hosted(self, wanted: List[Tuple[str, str]]):
        self.logger.info("Hosted MCP servers")
        existing = self._existing_access()
        salesforce_rows = {name for name, _ in SALESFORCE_MCP_SERVER}
        expected: Dict[str, Tuple[str, Optional[str]]] = {}

        for developer_name, label in wanted:
            if never_activated(developer_name):
                self.logger.warning(f"  dropped   {developer_name}: never activated by this task")
                continue
            if self._ensure_access(
                existing.get(developer_name),
                {
                    "DeveloperName": developer_name,
                    "MasterLabel": label,
                    "Active": True,
                },
                label,
                soft_error=(
                    SALESFORCE_MCP_SERVER_UNAVAILABLE_MARKS
                    if developer_name in salesforce_rows
                    else HOSTED_UNAVAILABLE_MARKS
                ),
            ):
                expected[developer_name] = (label, None)
        self._read_back_access(expected)

    def _ensure_access(
        self,
        current: Optional[Dict[str, Any]],
        body: Dict[str, Any],
        label: str,
        soft_error: Optional[Any] = None,
    ) -> bool:
        """
        Create the access record, or reactivate it if it exists but is disabled.

        Presence is not activation: a record switched off in Setup still exists, and
        treating it as done would leave the server disabled forever.

        A record is matched on DeveloperName and must also point at the expected
        server: McpServerId is null for a hosted server and the definition's id for
        a custom one. A record linked elsewhere activates the wrong server, so it
        fails rather than counting as done; a changed label only warns.

        True when the record should now be active, so the caller reads it back; False for a
        failure, a NOT OFFERED reply or a dry run.
        """
        if current is None:
            record_id = self._tooling_create("McpServerAccess", body, label, soft_error=soft_error)
            if self._last_soft_error:
                self.unavailable.append(label)
            return record_id is not None
        expected_server = body.get("McpServerId") or None
        if (current.get("McpServerId") or None) != expected_server:
            message = (
                f"{label}: access {current.get('DeveloperName')} is linked to server "
                f"{current.get('McpServerId') or 'none (hosted)'}, expected "
                f"{expected_server or 'none (hosted)'}; fix or delete it in Setup"
            )
            self.failed.append(message)
            self.logger.error(f"  FAILED    {message}")
            return False
        if current.get("MasterLabel") and current["MasterLabel"] != body["MasterLabel"]:
            self.logger.warning(
                f"  label     {label}: org has '{current['MasterLabel']}', "
                f"expected '{body['MasterLabel']}' (left as is)"
            )
        if current.get("Active"):
            self.skipped.append(label)
            self.logger.info(f"  already   {label}")
            return True
        else:
            # A refusal carrying the same not-offered marks as a create is NOT OFFERED here
            # too; any other rejection still fails. That the platform refuses a reactivation
            # with those marks is not measured: no disabled access record to a refused server
            # has been seen. [inferred]
            updated = self._tooling_update(
                "McpServerAccess",
                current["Id"],
                {"Active": True},
                f"reactivate {label}",
                soft_error=soft_error,
            )
            if self._last_soft_error:
                self.unavailable.append(label)
            return updated

    def _read_back_access(self, expected: Dict[str, Tuple[str, Optional[str]]]):
        """After the writes, each expected DeveloperName must be stored once, active, and linked
        to its server (none for a hosted row; measured: the GA rows read back with McpServerId
        null). A write's success reply is not the check. Any other state is a failure."""
        if self.dry_run or not expected:
            return
        names = ", ".join(soql_quote(name) for name in expected)
        rows = self._tooling_query(
            "SELECT Id, DeveloperName, McpServerId, Active FROM McpServerAccess "
            f"WHERE DeveloperName IN ({names})"
        )
        bad = 0
        for name, (label, server_id) in expected.items():
            found = [r for r in rows if r.get("DeveloperName") == name]
            if len(found) != 1:
                problem = f"{len(found)} records"
            elif not found[0].get("Active"):
                problem = "inactive"
            elif (found[0].get("McpServerId") or None) != server_id:
                problem = f"linked to server {found[0].get('McpServerId')}, expected {server_id or 'none'}"
            else:
                continue
            bad += 1
            message = f"{label}: read back after the write, access {name} is {problem}"
            self.failed.append(message)
            self.logger.error(f"  FAILED    {message}")
        if not bad:
            self.logger.info(
                f"  read back {len(expected)} access record(s), each stored once, active, with its "
                f"expected server link: {', '.join(sorted(expected))}")

    # ─── Custom server ──────────────────────────────────────────────────────

    def _ensure_custom_server(self):
        self.logger.info(f"Custom MCP server {CUSTOM_SERVER_DEVELOPER_NAME}")

        server_id = self._custom_server_id()
        if server_id:
            self.skipped.append("definition")
            self.logger.info(
                f"  already   definition {CUSTOM_SERVER_DEVELOPER_NAME}  {server_id}"
            )
        else:
            server_id = self._tooling_create(
                "McpServerDefinition",
                {
                    "DeveloperName": CUSTOM_SERVER_DEVELOPER_NAME,
                    "MasterLabel": CUSTOM_SERVER_LABEL,
                    "Description": CUSTOM_SERVER_DESCRIPTION,
                },
                f"definition {CUSTOM_SERVER_DEVELOPER_NAME}",
            )

        if not server_id:
            # Dry run, or the definition failed. Either way there is no id to hang
            # tools off, and reporting a dozen downstream failures would be noise.
            if self.dry_run:
                for tool_name, api_source, _, _ in CUSTOM_TOOLS:
                    self._note_would_create(f"tool {tool_name}")
                    self._note_would_create(f"binding {tool_name} ({api_source})")
                self._note_would_create(f"access {CUSTOM_SERVER_LABEL} (custom)")
            return

        self._ensure_tools(server_id)
        self._ensure_custom_access(server_id)

    def _ensure_tools(self, server_id: str):
        # Batch both lookups before the loop rather than querying per tool.
        existing_tools = {
            record["ToolName"]: record["Id"]
            for record in self._tooling_query(
                "SELECT Id, ToolName FROM McpServerToolDefinition "
                f"WHERE McpServerId = {soql_quote(server_id)}"
            )
        }
        existing_bindings = self._bindings_by_tool(list(existing_tools.values()))
        # CONNECT identifiers this org could not resolve; tools that depend on one
        # are skipped with a warning rather than failing the build.
        unresolved: set = set()

        for tool_name, api_source, api_identifier, operation in CUSTOM_TOOLS:
            tool_id = existing_tools.get(tool_name)
            if (api_source, api_identifier) in unresolved and not tool_id:
                self._warn(
                    f"tool {tool_name} skipped: depends on CONNECT {api_identifier}, "
                    f"which this org does not resolve"
                )
                continue
            if tool_id:
                self.skipped.append(f"tool {tool_name}")
                self.logger.info(f"  already   tool {tool_name}")
            else:
                tool_id = self._tooling_create(
                    "McpServerToolDefinition",
                    {
                        "McpServerId": server_id,
                        "ToolName": tool_name,
                        "ReadOnly": False,
                        "Destructive": False,
                        "Idempotent": False,
                    },
                    f"tool {tool_name}",
                )

            if not tool_id:
                if self.dry_run:  # same totals as the no-server dry run
                    self._note_would_create(f"binding {tool_name} ({api_source})")
                continue

            # Scoped to THIS tool: another server may bind the same
            # (ApiSource, Operation), which says nothing about this tool.
            bound = existing_bindings.get(tool_id, [])
            if any(
                b.get("ApiSource") == api_source
                and b.get("Operation") == operation
                and b.get("ApiIdentifier") == api_identifier
                for b in bound
            ):
                self.skipped.append(f"binding {tool_name}")
                self.logger.info(f"  already   binding {tool_name}")
                continue
            legacy = LEGACY_BINDINGS.get(tool_name, ())
            if bound and all(
                (b.get("ApiSource"), b.get("ApiIdentifier"), b.get("Operation")) in legacy
                for b in bound
            ):
                if self.dry_run:
                    self.skipped.append(f"binding {tool_name} (would rebind legacy)")
                    self.logger.info(f"  would rebind  {tool_name} (legacy binding)")
                    continue
                if not all(
                    self._tooling_delete(
                        "McpServerToolApiDefinition",
                        b["Id"],
                        f"legacy binding {tool_name} "
                        f"({b.get('ApiSource')} {b.get('ApiIdentifier')}), rebinding",
                        on_failure=(
                            f"could not delete legacy binding {tool_name} ({b['Id']}); the "
                            f"server may stay unserved until it is deleted in Setup"
                        ),
                    )
                    for b in bound
                ):
                    continue
                bound = []
            if bound:
                found = "; ".join(
                    f"{b.get('ApiSource')} {b.get('ApiIdentifier')} {b.get('Operation')}"
                    for b in bound
                )
                message = (
                    f"binding {tool_name}: tool is bound to [{found}], expected "
                    f"{api_source} {api_identifier} {operation}; fix or delete it in Setup"
                )
                self.failed.append(message)
                self.logger.error(f"  FAILED    {message}")
                continue

            binding_id = self._tooling_create(
                "McpServerToolApiDefinition",
                {
                    "ToolId": tool_id,
                    "ApiSource": api_source,
                    "ApiIdentifier": api_identifier,
                    "Operation": operation,
                },
                f"binding {tool_name} ({api_source})",
                # The org's Connect catalog does not list this identifier: not
                # something this task can fix, so warn and skip the tool.
                soft_error=(
                    UNRESOLVED_IDENTIFIER_MARK if api_source == "CONNECT" else None
                ),
            )
            if not binding_id and not self.dry_run:
                # A tool with no binding makes the gateway answer 500 for the WHOLE
                # server (verified on 264), so an unbound tool must not be left behind.
                hint = ""
                if self._last_soft_error:
                    unresolved.add((api_source, api_identifier))
                    hint = f"; the org does not resolve CONNECT {api_identifier}"
                self._tooling_delete(
                    "McpServerToolDefinition",
                    tool_id,
                    f"tool {tool_name} (unbound, removed so the server stays served{hint})",
                    on_failure=(
                        f"could not delete unbound tool {tool_name} ({tool_id}); the gateway "
                        f"returns 500 for the whole server until it is deleted in Setup"
                    ),
                )

        # A tool on this server that CUSTOM_TOOLS does not define (a manual edit, an
        # interrupted or older run). Unbound, it fails the whole server, so remove it;
        # bound, it is not ours to delete, so report it for a check.
        managed = {tool_name for tool_name, _, _, _ in CUSTOM_TOOLS}
        for tool_name, tool_id in existing_tools.items():
            if tool_name in managed:
                continue
            bound = existing_bindings.get(tool_id)
            if bound:
                found = "; ".join(
                    f"{b.get('ApiSource')} {b.get('ApiIdentifier')} {b.get('Operation')}"
                    for b in bound
                )
                self._warn(
                    f"tool {tool_name} is not managed by this task; bound to [{found}], so "
                    f"kept. If the server stops answering tools/list, delete it in Setup"
                )
            elif self.dry_run:
                self.skipped.append(f"tool {tool_name} (would remove: unbound, not managed)")
                self.logger.info(f"  would remove  tool {tool_name} (unbound, not managed)")
            else:
                self._tooling_delete(
                    "McpServerToolDefinition",
                    tool_id,
                    f"tool {tool_name} (unbound and not managed, removed so the server stays served)",
                    on_failure=(
                        f"could not delete unbound tool {tool_name} ({tool_id}); the gateway "
                        f"returns 500 for the whole server until it is deleted in Setup"
                    ),
                )

    def _ensure_custom_access(self, server_id: str):
        # For a CUSTOM server, DeveloperName must EQUAL the definition's
        # DeveloperName. The namespaced form used for hosted servers fails with
        # FIELD_INTEGRITY_EXCEPTION here.
        label = f"access {CUSTOM_SERVER_LABEL} (custom)"
        if self._ensure_access(
            self._existing_access().get(CUSTOM_SERVER_DEVELOPER_NAME),
            {
                "DeveloperName": CUSTOM_SERVER_DEVELOPER_NAME,
                "MasterLabel": CUSTOM_SERVER_LABEL,
                "Active": True,
                "McpServerId": server_id,
            },
            label,
        ):
            self._read_back_access({CUSTOM_SERVER_DEVELOPER_NAME: (label, server_id)})

    # ─── Reporting ──────────────────────────────────────────────────────────

    def _list_surface(self, wanted: List[Tuple[str, str]], want_custom: bool):
        """Report what the org has, and flag anything this task does not manage."""
        expected = {developer_name for developer_name, _ in wanted}
        if want_custom:
            expected.add(CUSTOM_SERVER_DEVELOPER_NAME)
        optional = {developer_name for developer_name, _ in PLATFORM_HOSTED}

        records = self._tooling_query(
            "SELECT DeveloperName, MasterLabel, Active FROM McpServerAccess"
        )
        if not records:
            self.logger.info("No MCP servers are activated on this org.")
        else:
            self.logger.info("Activated MCP servers")
            for record in records:
                developer_name = record["DeveloperName"]
                if developer_name in expected:
                    note = "managed"
                elif developer_name in optional:
                    note = "opt-in — pass platform_servers True to manage it"
                elif developer_name in {n for n, _ in SALESFORCE_MCP_SERVER}:
                    note = "opt-in — pass salesforce_mcp_server True to manage it"
                elif developer_name == CUSTOM_SERVER_DEVELOPER_NAME:
                    note = "custom server (custom_server off; not removed)"
                elif developer_name in {n for n, _ in CORE_HOSTED_PRE_264} - {
                    n for n, _ in CORE_HOSTED
                } and core_hosted(self.api_version) is CORE_HOSTED:
                    note = "pre-264 name; superseded by revenue_revenue_cloud"
                else:
                    note = "UNMANAGED — activated by hand; will not survive a rebuild"
                self.logger.info(
                    f"  {record['MasterLabel']:26} active={record['Active']!s:5} {note}"
                )

        # Each missing row is sent to the task that creates it: configure_mcp_servers cannot
        # create the Salesforce MCP Server rows, and configure_salesforce_mcp_server creates nothing else.
        missing = expected - {record["DeveloperName"] for record in records}
        salesforce_rows = {name for name, _ in SALESFORCE_MCP_SERVER}
        platform_rows = {name for name, _ in PLATFORM_HOSTED}
        for rows, task in ((missing & salesforce_rows, "configure_salesforce_mcp_server"),
                           (missing & platform_rows, "configure_mcp_servers with -o platform_servers True"),
                           (missing - salesforce_rows - platform_rows, "configure_mcp_servers")):
            hosted_missing = sorted(rows & {name for name, _ in wanted})
            other_missing = sorted(rows - set(hosted_missing))
            if hosted_missing:
                # list does not write, so it cannot tell a server the org refuses from one
                # not yet created; ensure tries the create and reports a refusal as NOT OFFERED.
                self.logger.warning(
                    f"Missing {len(hosted_missing)} expected hosted server(s): "
                    f"{', '.join(hosted_missing)} — a hosted server may not be offered to "
                    f"this org. Run {task} to create them; a server the org refuses is "
                    "reported NOT OFFERED and skipped."
                )
            if other_missing:
                self.logger.warning(
                    f"Missing {len(other_missing)} expected server(s): {', '.join(other_missing)}"
                    f" — run {task} (after deploy_post_mcp_custom) to create them."
                )

        server_id = self._custom_server_id()
        if not server_id:
            self.logger.info(
                f"Custom server {CUSTOM_SERVER_DEVELOPER_NAME} does not exist."
            )
            return

        self.logger.info(f"Custom server {CUSTOM_SERVER_DEVELOPER_NAME}  {server_id}")
        tools = self._tooling_query(
            "SELECT Id, ToolName FROM McpServerToolDefinition "
            f"WHERE McpServerId = {soql_quote(server_id)}"
        )
        bindings: Dict[str, List[str]] = {}
        for tool_id, records in self._bindings_by_tool(
            [tool["Id"] for tool in tools]
        ).items():
            bindings[tool_id] = [
                f"{r.get('ApiSource')} {r.get('ApiIdentifier')}" for r in records
            ]
        for tool in tools:
            bound = (
                "; ".join(bindings.get(tool["Id"], []))
                or "NO BINDING — the gateway fails the whole server until this is fixed"
            )
            self.logger.info(f"  {tool['ToolName']:26} {bound}")

    def _report(self):
        self.logger.info(
            f"Summary: created {len(self.created)}  "
            f"already/skipped {len(self.skipped)}  warnings {len(self.warnings)}  "
            f"failed {len(self.failed)}"
        )
        for warning in self.warnings:
            self.logger.warning(f"  WARNING {warning}")
        if self.unavailable:
            self.logger.warning(
                "  NOT OFFERED on this org (the platform rejected the access record; the other "
                "servers were configured): " + ", ".join(self.unavailable)
            )
        for failure in self.failed:
            self.logger.error(f"  FAILED  {failure}")
        if self.failed:
            raise CommandException(
                f"{len(self.failed)} MCP configuration step(s) failed; see the log above."
            )

    # ─── Tooling API plumbing ───────────────────────────────────────────────

    @property
    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def _existing_access(self) -> Dict[str, Dict[str, Any]]:
        return {
            record["DeveloperName"]: record
            for record in self._tooling_query(
                "SELECT Id, DeveloperName, MasterLabel, McpServerId, Active "
                "FROM McpServerAccess"
            )
        }

    def _bindings_by_tool(self, tool_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
        """Bindings keyed by ToolId, queried only for the given tools."""
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        if not tool_ids:
            return grouped
        id_list = ", ".join(soql_quote(tool_id) for tool_id in tool_ids)
        for record in self._tooling_query(
            "SELECT Id, ToolId, ApiSource, ApiIdentifier, Operation "
            f"FROM McpServerToolApiDefinition WHERE ToolId IN ({id_list})"
        ):
            grouped.setdefault(record["ToolId"], []).append(record)
        return grouped

    def _custom_server_id(self) -> Optional[str]:
        records = self._tooling_query(
            "SELECT Id FROM McpServerDefinition "
            f"WHERE DeveloperName = '{CUSTOM_SERVER_DEVELOPER_NAME}'"
        )
        return records[0]["Id"] if records else None

    def _tooling_query(self, soql: str) -> List[Dict[str, Any]]:
        url = f"{self.instance_url}/services/data/v{self.api_version}/tooling/query/"
        response = requests.get(url, headers=self._headers, params={"q": soql})
        if response.status_code >= 400:
            raise CommandException(
                f"Tooling query failed ({response.status_code}): {response.text[:300]}"
            )
        return response.json().get("records", [])

    def _note_would_create(self, label: str):
        """Log and count a simulated create so dry-run totals match the log."""
        self.skipped.append(f"{label} (would create)")
        self.logger.info(f"  would create  {label}")

    def _tooling_update(
        self,
        sobject: str,
        record_id: str,
        body: Dict[str, Any],
        label: str,
        soft_error: Optional[Any] = None,
    ) -> bool:
        """Update a record; ``soft_error`` behaves as in ``_tooling_create``."""
        self._last_soft_error = False
        if self.dry_run:
            self.skipped.append(f"{label} (would update)")
            self.logger.info(f"  would update  {label}")
            return False

        url = (
            f"{self.instance_url}/services/data/v{self.api_version}"
            f"/tooling/sobjects/{sobject}/{record_id}"
        )
        response = requests.patch(url, headers=self._headers, json=body)
        if response.status_code >= 400:
            message = response.text[:200].replace("\n", " ")
            if self._is_soft_error(response.text, soft_error):
                self._last_soft_error = True
                self._warn(f"{label}: {message}")
                return False
            self.failed.append(f"{label}: {message}")
            self.logger.error(f"  FAILED    {label}: {message}")
            return False

        self.created.append(label)
        self.logger.info(f"  updated   {label}  {record_id}")
        return True

    def _tooling_delete(
        self, sobject: str, record_id: str, label: str, on_failure: str
    ) -> bool:
        if self.dry_run:
            self.logger.info(f"  would delete  {label}")
            return False

        url = (
            f"{self.instance_url}/services/data/v{self.api_version}"
            f"/tooling/sobjects/{sobject}/{record_id}"
        )
        response = requests.delete(url, headers=self._headers)
        if response.status_code >= 400:
            message = response.text[:200].replace("\n", " ")
            self.failed.append(f"{on_failure}: {message}")
            self.logger.error(f"  FAILED    {on_failure}: {message}")
            return False

        self.logger.warning(f"  deleted   {label}  {record_id}")
        return True

    @staticmethod
    def _is_soft_error(text: str, soft_error: Optional[Any]) -> bool:
        """True when ``text`` is a list of errors and every one contains ``soft_error`` (a string
        or a tuple of strings). Text that is not an error list, or any other error, stays hard."""
        markers = (soft_error,) if isinstance(soft_error, str) else tuple(soft_error or ())
        try:
            errors = json.loads(text)
        except ValueError:
            return False
        if not markers or not isinstance(errors, list) or not errors:
            return False
        return all(isinstance(e, dict) and any(m in " ".join(map(str, e.values())) for m in markers)
                   for e in errors)

    def _warn(self, message: str):
        self.warnings.append(message)
        self.logger.warning(f"  WARNING   {message}")

    def _tooling_create(
        self,
        sobject: str,
        body: Dict[str, Any],
        label: str,
        soft_error: Optional[Any] = None,
    ) -> Optional[str]:
        """Create a record. A rejection containing ``soft_error`` (a string or a
        tuple of strings) is a warning, not a failure; ``_last_soft_error`` says
        which one happened."""
        self._last_soft_error = False
        if self.dry_run:
            self._note_would_create(label)
            return None

        url = (
            f"{self.instance_url}/services/data/v{self.api_version}"
            f"/tooling/sobjects/{sobject}/"
        )
        response = requests.post(url, headers=self._headers, json=body)
        if response.status_code >= 400:
            message = response.text[:200].replace("\n", " ")
            if self._is_soft_error(response.text, soft_error):
                self._last_soft_error = True
                self._warn(f"{label}: {message}")
                return None
            self.failed.append(f"{label}: {message}")
            self.logger.error(f"  FAILED    {label}: {message}")
            return None

        try:
            record_id = response.json().get("id")
        except (ValueError, AttributeError):
            record_id = None
        if not record_id:
            # A success status with no id is not a record to build on or count.
            message = f"{label}: reply {response.status_code} had no id: {response.text[:200]}"
            self.failed.append(message)
            self.logger.error(f"  FAILED    {message}")
            return None
        self.created.append(label)
        self.logger.info(f"  created   {label}  {record_id}")
        return record_id


class ConfigureSalesforceMcpServer(ConfigureMcpServers):
    """configure_salesforce_mcp_server: ConfigureMcpServers bound to salesforce_mcp_server True, so no
    option can switch it to another write set. A false value is refused before any request; blank is
    unset and keeps the mode."""

    task_options = dict(ConfigureMcpServers.task_options, salesforce_mcp_server={
        "description": "Always true for this task; blank is unset, and any other value is refused.",
        "required": False,
    })

    def _run_task(self):
        given = option_text(self.options.get("salesforce_mcp_server"), "salesforce_mcp_server", TaskOptionsError)
        if given is not None and not option_flag(given, "salesforce_mcp_server", TaskOptionsError):
            raise TaskOptionsError(
                "configure_salesforce_mcp_server always runs with salesforce_mcp_server True; use "
                "configure_mcp_servers for the other servers.")
        self.options["salesforce_mcp_server"] = True
        super()._run_task()


# ─── prepare_mcp steps 1 and 6 ──────────────────────────────────────────────

# The one refusal deploy_post_mcp tolerates, with its two dependents below: on an org
# created on 264.15 or later a new External Client App cannot add the mcp_api scope, so
# the platform refuses this component and rolls the deploy back.
# [Measured: 2026-12-18, 264.15, scratch]
# (skills/mcp-integration/references/salesforce-mcp-server.md)
MCP_SCOPE_COMPONENT = "ExtlClntAppOauthSettings RLM_McpClient_oauth"
MCP_SCOPE_REFUSAL = "You can't add the MCP OAuth scope to this external client app."


# The two components that read those OAuth settings can fail with them in the same
# deploy (either, both or neither).
# [Measured: 2027-01-01, 264.15, scratch, harness build]
MCP_SCOPE_DEPENDENTS = (
    ("ExtlClntAppGlobalOauthSettings RLM_McpClient_glbloauth",
     "doesn't have a valid OAuth settings configuration."),
    ("ExtlClntAppOauthConfigurablePolicies RLM_McpClient_oauthPlcy",
     "The OAuth settings are missing for this external client app."),
)


def mcp_scope_refused(message: str) -> bool:
    """True only when the refusal is on that component and every other component failure is
    one of its two dependents failing for the missing OAuth settings."""
    failures = [f.strip().replace("\u2019", "'") for f in str(message).split("\n\n") if f.strip()]

    def is_refusal(f):
        return f" of {MCP_SCOPE_COMPONENT}:" in f and MCP_SCOPE_REFUSAL in f

    def is_dependent(f):
        return any(f" of {name}:" in f and text in f for name, text in MCP_SCOPE_DEPENDENTS)

    return any(is_refusal(f) for f in failures) and all(
        is_refusal(f) or is_dependent(f) for f in failures
    )


class DeployPostMcp(Deploy):
    """Deploy, except that the mcp_api scope refusal above is a warning, not a failure."""

    def _run_task(self):
        try:
            return super()._run_task()
        except MetadataApiError as e:
            # CCI wraps the component failures in MetadataParseError, so match the text.
            if not mcp_scope_refused(str(e)):
                raise
            self.logger.warning(
                "Nothing in unpackaged/post_mcp deployed, so this org has no RLM_McpClient: "
                "the [Failed] message above is the platform refusing the mcp_api scope on a new "
                "External Client App (an org created on 264.15 or later), and any global OAuth "
                "settings or OAuth policies failure follows from it. The hosted and custom "
                "servers this flow activates have no client app on this org; the Salesforce MCP "
                "Server authenticates a registered agent instead."
            )


class AssignPermissionSetsIfPresent(AssignPermissionSets):
    """assign_permission_sets, except that a name the org has no PermissionSet for is
    logged once and left out. Any assignment failure still fails the task.

    Each name is resolved once to one PermissionSet and assigned by its Id: `ns__Name` is that
    namespace's set (the platform's HeadlessToolkitManage is force__HeadlessToolkitManage), and a
    bare name is the un-namespaced set only. A set of the same Name in any other namespace is
    never assigned. One composite result is required per assignment sent, and every intended
    user and set pair is read back afterwards."""

    def _run_task(self):
        names = self.options["api_names"]
        wanted = {n: tuple(n.split("__", 1)) if "__" in n else (None, n) for n in names}
        quoted = ", ".join(soql_quote(name) for _, name in wanted.values())
        rows = self.sf.query("SELECT Id, Name, NamespacePrefix FROM PermissionSet "
                             f"WHERE IsOwnedByProfile = false AND Name IN ({quoted})")["records"]
        by_key = {(r.get("NamespacePrefix"), r["Name"]): r["Id"] for r in rows}
        self._perm_ids = {by_key[key]: n for n, key in wanted.items() if key in by_key}
        absent = [n for n in names if n not in self._perm_ids.values()]
        if absent:
            self.logger.warning(
                "Not assigned, no such permission set on this org (ns__Name is that namespace's "
                f"set, a bare name the un-namespaced one): {', '.join(absent)}")
        if self._perm_ids:
            super()._run_task()
            self._read_back()

    def _get_perm_ids(self):
        # The superclass re-queries by Name, which would pick up every namespace's set of that Name.
        return self._perm_ids

    def _query_existing_assignments(self):
        self._users = super()._query_existing_assignments()
        return self._users

    def _insert_assignments(self, records_to_insert):
        self._submitted = len(records_to_insert)
        super()._insert_assignments(records_to_insert)

    def _process_composite_results(self, api_results):
        # The superclass checks only the results it is given: one is needed per assignment sent.
        if len(api_results) != self._submitted:
            raise CommandException(
                f"{self._submitted} permission set assignment(s) sent, {len(api_results)} "
                "result(s) returned; the rest are unconfirmed")
        super()._process_composite_results(api_results)

    def _read_back(self):
        """Every intended user and set pair, newly assigned or already held, must be stored."""
        users = [user["Id"] for user in self._users]
        rows = self.sf.query(
            "SELECT AssigneeId, PermissionSetId FROM PermissionSetAssignment WHERE AssigneeId IN "
            f"({', '.join(map(soql_quote, users))}) AND PermissionSetId IN "
            f"({', '.join(map(soql_quote, self._perm_ids))})")["records"]
        held = {(r["AssigneeId"], r["PermissionSetId"]) for r in rows}
        missing = [f"{name} for user {user}" for user in users
                   for perm_id, name in self._perm_ids.items() if (user, perm_id) not in held]
        if missing:
            raise CommandException(
                "Read back after assigning, not held: " + ", ".join(missing))
        # Names the target compared, never an id or username: an explicit user_alias or api_names
        # override retargets both the assignment and this check.
        aliases = self.options.get("user_alias") or []
        who = f"user alias(es) {', '.join(aliases)}" if aliases else "running user"
        self.logger.info(
            f"Read back after assigning: {len(users) * len(self._perm_ids)} user and permission set "
            f"pair(s) held, for {who} and set(s) {', '.join(sorted(self._perm_ids.values()))}")
