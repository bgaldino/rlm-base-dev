#!/usr/bin/env python3
"""
Offline tests for tasks/rlm_mcp.py reconcile and binding-scope logic.

    .venv/bin/python tests/test_rlm_mcp_configure.py

No org needed: the Tooling API is faked by stubbing the task's query/create/update
methods. Covers (1) an existing-but-inactive McpServerAccess is reactivated, not
skipped, (2) a binding on another tool with the same (ApiSource, Operation) does
not make this tool look bound, (3) an access record linked to the wrong server
fails, (4) a missing invocable fails before any write, and (5) a tool whose
binding cannot be created is deleted, because one unbound tool makes the gateway
fail the whole server, (6) an identifier the org does not resolve warns and skips
the tools that depend on it, (7) a binding to a legacy identifier is rebound,
(8) a tool the task does not define is removed if unbound and reported if bound,
(9) the real create/update/delete/report paths, run against a stubbed requests,
including a hosted server the org refuses on create or on reactivation (NOT
OFFERED, not FAILED), (10) `list` wording for a missing hosted server, and (11) the
Salesforce MCP Server steps of prepare_mcp: every step needs `mcp`, the two new steps skip
with `tso` on, and metadata_experts / salesforce_api_context are never activated, and (12) the
read-backs after the writes, against a fake that returns only the rows a query's WHERE clause
matches, each with only the fields it selects.
"""
import logging
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tasks import rlm_mcp  # noqa: E402
from tasks.rlm_mcp import ConfigureMcpServers  # noqa: E402

SERVER_ID = "SRV1"


ACCESS_FIELDS = {"Id", "DeveloperName", "MasterLabel", "McpServerId", "Active"}


def _access_rows(stored, soql, where=True):
    """McpServerAccess rows as the Tooling API returns them: only those the WHERE clause matches
    (`Field IN ('a', 'b')`, matched case-sensitively, unlike SOQL), each carrying only the selected fields (null when the stored row has
    none). A field the object lacks is refused, as the API answers 400."""
    import re
    select, rest = soql.split("SELECT", 1)[1].split(" FROM McpServerAccess", 1)
    fields = [f.strip() for f in select.split(",")]
    assert set(fields) <= ACCESS_FIELDS, f"no such McpServerAccess field: {soql}"
    rows = list(stored)
    clause = rest.strip()
    if clause and where:
        match = re.fullmatch(r"WHERE (\w+) IN \(([^)]*)\)", clause)
        assert match and match.group(1) in ACCESS_FIELDS, soql
        values = re.findall(r"'([^']*)'", match.group(2))
        rows = [r for r in rows if r.get(match.group(1)) in values]
    return [{f: r.get(f) for f in fields} for r in rows]


class FakeTask(ConfigureMcpServers):
    def __init__(self, access=None, tools=None, bindings=None):
        self.logger = logging.getLogger("fake")
        self.dry_run = False
        self.created, self.skipped, self.failed, self.warnings = [], [], [], []
        self.unavailable = []
        self.access = access or []
        self.access_queries = []  # every McpServerAccess query received
        self.apply_where = True  # False: return rows whatever the WHERE says
        self.tools = tools or []
        self.bindings = bindings or []
        self.creates = []  # (sobject, body)
        self.updates = []  # (sobject, id, body)
        self.deletes = []  # (sobject, id)
        self.fail_creates = set()  # sobjects whose create fails
        self.unresolved_creates = False  # binding creates fail as an unknown CONNECT id
        self._last_soft_error = False
        self.project_config = None
        self.flow = None

    def _tooling_query(self, soql):
        if "FROM McpServerAccess" in soql:
            self.access_queries.append(soql)
            return _access_rows(self.access, soql, where=self.apply_where)
        if "FROM McpServerToolDefinition" in soql:
            return self.tools
        if "FROM McpServerToolApiDefinition" in soql:
            # honor the ToolId IN (...) scope like the real API would
            return [b for b in self.bindings if f"'{b['ToolId']}'" in soql]
        raise AssertionError(soql)

    def _tooling_create(self, sobject, body, label, soft_error=None):
        self._last_soft_error = False
        if self.unresolved_creates and soft_error and sobject == "McpServerToolApiDefinition":
            self._last_soft_error = True
            self._warn(label)
            return None
        if sobject in self.fail_creates:
            self.failed.append(label)
            return None
        self.creates.append((sobject, body))
        self.created.append(label)
        new_id = f"NEW{len(self.creates)}"
        if sobject == "McpServerAccess":  # the org stores what was created
            self.access.append(dict(body, Id=new_id))
        return new_id

    def _tooling_update(self, sobject, record_id, body, label, soft_error=None):
        self._last_soft_error = False
        self.updates.append((sobject, record_id, body))
        self.created.append(label)
        for record in self.access if sobject == "McpServerAccess" else ():
            if record["Id"] == record_id:
                record.update(body)
        return True

    fail_deletes = False

    def _tooling_delete(self, sobject, record_id, label, on_failure):
        if self.fail_deletes:
            self.failed.append(on_failure)
            return False
        self.deletes.append((sobject, record_id))
        return True


def test_inactive_hosted_access_is_reactivated():
    t = FakeTask(access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": False}])
    t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")])
    assert t.updates == [("McpServerAccess", "A1", {"Active": True})], t.updates
    assert t.creates == []


def test_missing_hosted_access_is_created_with_the_full_payload():
    t = FakeTask()
    t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER))
    assert t.creates == [("McpServerAccess", {"DeveloperName": n, "MasterLabel": l, "Active": True})
                         for n, l in rlm_mcp.SALESFORCE_MCP_SERVER], t.creates
    t = FakeTask()
    t._ensure_custom_access(SERVER_ID)
    assert t.creates == [("McpServerAccess", {"DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                                              "MasterLabel": rlm_mcp.CUSTOM_SERVER_LABEL,
                                              "Active": True, "McpServerId": SERVER_ID})], t.creates


def test_active_hosted_access_is_skipped_and_missing_is_created():
    t = FakeTask(access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": True}])
    t._ensure_hosted(
        [("revenue_revenue_cloud", "revenue-cloud"), ("industries_revenue_cloud_billing", "rcb")]
    )
    assert t.updates == []
    assert [c[1]["DeveloperName"] for c in t.creates] == ["industries_revenue_cloud_billing"]
    assert "revenue-cloud" in t.skipped


def test_inactive_custom_access_is_reactivated():
    t = FakeTask(
        access=[{"Id": "A9", "DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                 "McpServerId": SERVER_ID, "Active": False}]
    )
    t._ensure_custom_access(SERVER_ID)
    assert t.updates == [("McpServerAccess", "A9", {"Active": True})]
    assert t.creates == []


def _tools():
    return [{"Id": "T1", "ToolName": "placeSalesTransaction"}, {"Id": "T2", "ToolName": "cloneSalesTransaction"}]


def test_binding_on_other_tool_does_not_count():
    # Another server's tool already binds CONNECT/placeSalesTransaction.
    other = {
        "Id": "B0", "ToolId": "OTHER", "ApiSource": "CONNECT",
        "ApiIdentifier": "revenue-transactionmanagement", "Operation": "placeSalesTransaction",
    }
    t = FakeTask(tools=_tools(), bindings=[other])
    t._ensure_tools(SERVER_ID)
    created = [b for s, b in t.creates if s == "McpServerToolApiDefinition"]
    assert {b["ToolId"] for b in created} == {"T1", "T2"}, created
    assert t.failed == []


def test_correct_binding_on_this_tool_is_skipped():
    mine = {
        "Id": "B1", "ToolId": "T1", "ApiSource": "CONNECT",
        "ApiIdentifier": "revenue-transactionmanagement", "Operation": "placeSalesTransaction",
    }
    t = FakeTask(tools=_tools(), bindings=[mine])
    t._ensure_tools(SERVER_ID)
    created = [b for s, b in t.creates if s == "McpServerToolApiDefinition"]
    assert [b["ToolId"] for b in created] == ["T2"], created
    assert "binding placeSalesTransaction" in t.skipped


def test_wrong_binding_on_this_tool_fails_rather_than_duplicating():
    wrong = {
        "Id": "B1", "ToolId": "T1", "ApiSource": "CONNECT",
        "ApiIdentifier": "something-else", "Operation": "placeSalesTransaction",
    }
    t = FakeTask(tools=_tools(), bindings=[wrong])
    t._ensure_tools(SERVER_ID)
    assert len(t.failed) == 1 and "placeSalesTransaction" in t.failed[0]
    created = [b for s, b in t.creates if s == "McpServerToolApiDefinition"]
    assert [b["ToolId"] for b in created] == ["T2"]


def test_failed_binding_removes_the_unbound_tool():
    # Existing unbound tools (an earlier run) and new ones take the same path.
    t = FakeTask(tools=_tools())
    t.fail_creates = {"McpServerToolApiDefinition"}
    t._ensure_tools(SERVER_ID)
    assert t.deletes == [("McpServerToolDefinition", "T1"),
                         ("McpServerToolDefinition", "T2")], t.deletes
    assert len(t.failed) == 2, t.failed


def test_unresolved_connect_identifier_warns_and_skips_the_tool():
    t = FakeTask(tools=_tools()[1:])  # clone exists; place is new
    t.warnings = []
    t.unresolved_creates = True
    t._ensure_tools(SERVER_ID)
    assert t.failed == [], t.failed
    assert any("placeSalesTransaction" in w for w in t.warnings), t.warnings
    # the place tool was created, its binding was unresolvable, so it was removed
    assert [d[0] for d in t.deletes] == ["McpServerToolDefinition"], t.deletes
    clone = [b for s, b in t.creates if s == "McpServerToolApiDefinition"]
    assert [b["ToolId"] for b in clone] == ["T2"], clone


def test_unresolved_mark_matches_only_the_unknown_identifier_error():
    unknown = 'No \\"industries-revenue\\" identifier found for source \\"CONNECT\\"'
    bad_op = 'No operation \\"x\\" found for identifier \\"revenue-price\\" from source \\"CONNECT\\"'
    assert rlm_mcp.UNRESOLVED_IDENTIFIER_MARK in unknown
    assert rlm_mcp.UNRESOLVED_IDENTIFIER_MARK not in bad_op


def test_failed_delete_says_the_server_stays_broken():
    t = FakeTask(tools=_tools()[:1])
    t.fail_creates = {"McpServerToolApiDefinition"}
    t.fail_deletes = True
    t._ensure_tools(SERVER_ID)
    assert any("returns 500 for the whole server" in f and "T1" in f for f in t.failed), t.failed


def test_unmanaged_unbound_tool_is_removed_and_a_bound_one_kept():
    stray = [{"Id": "T8", "ToolName": "strayUnbound"}, {"Id": "T9", "ToolName": "strayBound"}]
    keep = {"Id": "B9", "ToolId": "T9", "ApiSource": "CONNECT",
            "ApiIdentifier": "x", "Operation": "y"}
    t = FakeTask(tools=_tools() + stray, bindings=[keep])
    t._ensure_tools(SERVER_ID)
    assert t.deletes == [("McpServerToolDefinition", "T8")], t.deletes
    assert t.failed == [] and any("strayBound" in w for w in t.warnings), (t.failed, t.warnings)


def test_unmanaged_unbound_tool_that_cannot_be_deleted_fails():
    t = FakeTask(tools=_tools() + [{"Id": "T8", "ToolName": "strayUnbound"}])
    t.fail_deletes = True
    t._ensure_tools(SERVER_ID)
    assert any("strayUnbound" in f and "500" in f for f in t.failed), t.failed


def test_unmanaged_unbound_tool_dry_run_deletes_nothing():
    t = FakeTask(tools=_tools() + [{"Id": "T8", "ToolName": "strayUnbound"}])
    t.dry_run = True
    t._ensure_tools(SERVER_ID)
    assert t.deletes == [] and any("would remove" in s for s in t.skipped), t.skipped


def test_dry_run_deletes_nothing():
    t = FakeTask(tools=_tools())
    t.dry_run = True
    t.fail_creates = {"McpServerToolApiDefinition"}
    t._ensure_tools(SERVER_ID)
    assert t.deletes == []


def test_legacy_binding_is_rebound_not_failed():
    legacy = {
        "Id": "B1", "ToolId": "T1", "ApiSource": "CONNECT",
        "ApiIdentifier": "industries-revenue", "Operation": "placeSalesTransaction",
    }
    t = FakeTask(tools=_tools(), bindings=[legacy])
    t._ensure_tools(SERVER_ID)
    assert t.failed == [], t.failed
    assert ("McpServerToolApiDefinition", "B1") in t.deletes, t.deletes
    rebound = [b for s, b in t.creates if s == "McpServerToolApiDefinition" and b["ToolId"] == "T1"]
    assert [b["ApiIdentifier"] for b in rebound] == ["revenue-transactionmanagement"], rebound


def test_legacy_binding_dry_run_changes_nothing():
    legacy = {
        "Id": "B1", "ToolId": "T1", "ApiSource": "CONNECT",
        "ApiIdentifier": "industries-revenue", "Operation": "placeSalesTransaction",
    }
    t = FakeTask(tools=_tools(), bindings=[legacy])
    t.dry_run = True
    t._ensure_tools(SERVER_ID)
    assert t.deletes == [] and t.failed == [], (t.deletes, t.failed)
    assert any("would rebind" in s for s in t.skipped), t.skipped


def _legacy():
    return {"Id": "B1", "ToolId": "T1", "ApiSource": "CONNECT",
            "ApiIdentifier": "industries-revenue", "Operation": "placeSalesTransaction"}


def test_legacy_rebind_whose_create_fails_removes_the_tool():
    t = FakeTask(tools=_tools(), bindings=[_legacy()])
    t.fail_creates = {"McpServerToolApiDefinition"}
    t._ensure_tools(SERVER_ID)
    assert ("McpServerToolApiDefinition", "B1") in t.deletes
    assert ("McpServerToolDefinition", "T1") in t.deletes, t.deletes  # not left unbound


def test_legacy_delete_failure_fails_and_creates_nothing():
    t = FakeTask(tools=_tools()[:1], bindings=[_legacy()])
    t.fail_deletes = True
    t._ensure_tools(SERVER_ID)
    assert len(t.failed) == 1 and "legacy binding" in t.failed[0], t.failed
    assert "unserved" in t.failed[0], t.failed
    assert not [b for s, b in t.creates if b.get("ToolId") == "T1"], t.creates


def test_tools_sharing_an_unresolved_identifier_are_skipped():
    saved = rlm_mcp.CUSTOM_TOOLS
    rlm_mcp.CUSTOM_TOOLS = (
        ("toolA", "CONNECT", "gone-id", "opA"),
        ("toolB", "CONNECT", "gone-id", "opB"),
    )
    try:
        t = FakeTask()
        t.unresolved_creates = True
        t._ensure_tools(SERVER_ID)
    finally:
        rlm_mcp.CUSTOM_TOOLS = saved
    tools_created = [b["ToolName"] for s, b in t.creates if s == "McpServerToolDefinition"]
    assert tools_created == ["toolA"], tools_created
    assert any("toolB skipped" in w for w in t.warnings), t.warnings
    assert t.failed == [], t.failed


class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text

    def json(self):
        import json
        return json.loads(self.text)


class HttpTask(FakeTask):
    """Runs the REAL _tooling_create/_tooling_delete/_report against a stubbed requests."""
    _tooling_create = ConfigureMcpServers._tooling_create
    _tooling_update = ConfigureMcpServers._tooling_update
    _tooling_delete = ConfigureMcpServers._tooling_delete

    def __init__(self, post_response, **kw):
        super().__init__(**kw)
        self.instance_url, self.api_version, self.access_token = "https://x", "68.0", "tok"
        self.post_response = post_response


def _with_requests(task, fn):
    real_post, real_delete = rlm_mcp.requests.post, rlm_mcp.requests.delete
    rlm_mcp.requests.post = lambda url, headers=None, json=None: task.post_response
    rlm_mcp.requests.delete = lambda url, headers=None: _Resp(204, "")
    try:
        return fn()
    finally:
        rlm_mcp.requests.post, rlm_mcp.requests.delete = real_post, real_delete


def _org(task, fn, post=None, patch=None, persist=True):
    """Run fn with requests stubbed as an org. `post` is one reply or {DeveloperName: reply};
    `patch` is one reply. With `persist`, a 2xx write is stored in task.access, as the org would;
    without it, the store stays as it was (a write the org did not keep); a set of DeveloperNames
    keeps only the creates of those names (a body with no DeveloperName is not kept), and keeps no
    PATCH. Bodies go to task.posted."""
    import json as _json
    task.posted, task.patched = [], []

    def do_post(url, headers=None, json=None):
        task.posted.append(json)
        reply = post[json["DeveloperName"]] if isinstance(post, dict) else post  # unmapped: KeyError
        if not url.endswith("/sobjects/McpServerAccess/"):  # a definition is not an access row
            return reply
        keep = (persist if isinstance(persist, bool)
                else "DeveloperName" in json and json["DeveloperName"] in persist)
        if reply.status_code < 400 and keep:
            task.access.append(dict(json, Id=_json.loads(reply.text or "{}").get("id")))
        return reply

    def do_patch(url, headers=None, json=None):
        task.patched.append((url.rsplit("/", 1)[-1], json))
        if patch.status_code < 400 and persist is True:
            for record in task.access:
                if record["Id"] == url.rsplit("/", 1)[-1]:
                    record.update(json)
        return patch

    real = rlm_mcp.requests.post, rlm_mcp.requests.patch
    rlm_mcp.requests.post, rlm_mcp.requests.patch = do_post, do_patch
    try:
        return fn()
    finally:
        rlm_mcp.requests.post, rlm_mcp.requests.patch = real


def test_real_create_unknown_identifier_is_a_warning():
    t = HttpTask(_Resp(400, '[{"message":"No \\"industries-revenue\\" identifier found for '
                            'source \\"CONNECT\\"","errorCode":"FIELD_INTEGRITY_EXCEPTION"}]'))
    out = _with_requests(t, lambda: t._tooling_create(
        "McpServerToolApiDefinition", {}, "binding x", soft_error=rlm_mcp.UNRESOLVED_IDENTIFIER_MARK))
    assert out is None and t._last_soft_error and t.failed == [] and len(t.warnings) == 1
    t._report()  # warnings only: must not raise


def test_real_create_other_rejection_is_a_failure():
    t = HttpTask(_Resp(400, '[{"message":"No operation \\"x\\" found for identifier '
                            '\\"revenue-price\\" from source \\"CONNECT\\""}]'))
    out = _with_requests(t, lambda: t._tooling_create(
        "McpServerToolApiDefinition", {}, "binding x", soft_error=rlm_mcp.UNRESOLVED_IDENTIFIER_MARK))
    assert out is None and not t._last_soft_error and len(t.failed) == 1 and t.warnings == []
    try:
        t._report()
    except Exception:
        pass
    else:
        raise AssertionError("a failure must make _report raise")


def test_real_create_success_resets_the_soft_flag():
    t = HttpTask(_Resp(201, '{"id": "NEW"}'))
    t._last_soft_error = True
    out = _with_requests(t, lambda: t._tooling_create(
        "McpServerToolApiDefinition", {}, "binding x", soft_error=rlm_mcp.UNRESOLVED_IDENTIFIER_MARK))
    assert out == "NEW" and not t._last_soft_error


def test_hosted_server_the_org_does_not_offer_is_reported_and_the_rest_continue():
    disabled = '[{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"}]'
    t = HttpTask(None)
    replies = {"revenue_revenue_cloud": _Resp(400, disabled),
               "industries_revenue_cloud_billing": _Resp(400, disabled),
               "industries_revenue_configurator": _Resp(201, '{"id": "NEW"}')}
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.CORE_HOSTED)), post=replies)
    assert t.unavailable == ["revenue-cloud", "revenue-cloud-billing"], t.unavailable
    assert t.created == ["revenue-configurator"] and t.failed == [], (t.created, t.failed)
    t._report()  # unavailable servers do not fail the build


def _patching(response, fn):
    real_patch = rlm_mcp.requests.patch
    rlm_mcp.requests.patch = lambda url, headers=None, json=None: response
    try:
        return fn()
    finally:
        rlm_mcp.requests.patch = real_patch


def test_hosted_server_refused_on_reactivation_is_not_offered():
    disabled = '[{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"}]'
    t = HttpTask(None, access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": False}])
    _patching(_Resp(400, disabled), lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == ["revenue-cloud"] and t.failed == [], (t.unavailable, t.failed)
    assert len(t.warnings) == 1 and "reactivate revenue-cloud" in t.warnings[0], t.warnings
    t._report()  # NOT OFFERED does not fail the build


def test_other_reactivation_rejection_still_fails():
    t = HttpTask(None, access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": False}])
    _patching(_Resp(400, '[{"message":"INVALID_FIELD x","errorCode":"INVALID_FIELD"}]'),
              lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == [] and len(t.failed) == 1, (t.unavailable, t.failed)
    # A custom server's reactivation passes no soft marks, so the same refusal fails it.
    t = HttpTask(None, access=[{"Id": "A9", "DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                                "McpServerId": SERVER_ID, "Active": False}])
    disabled = '[{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"}]'
    _patching(_Resp(400, disabled), lambda: t._ensure_custom_access(SERVER_ID))
    assert t.unavailable == [] and len(t.failed) == 1, (t.unavailable, t.failed)


def test_real_reactivation_success_is_counted():
    t = HttpTask(None, access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": False}])
    t._last_soft_error = True
    _org(t, lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]), patch=_Resp(204, ""))
    assert t.created == ["reactivate revenue-cloud"] and t.unavailable == [] and not t._last_soft_error


def test_list_says_a_missing_hosted_server_may_not_be_offered():
    t = FakeTask(access=[])
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._custom_server_id = lambda: None
    t._list_surface([("revenue_revenue_cloud", "revenue-cloud")], want_custom=True)
    hosted = [m for m in lines if "revenue_revenue_cloud" in m]
    assert hosted and "may not be offered" in hosted[0] and "NOT OFFERED" in hosted[0], lines
    custom = [m for m in lines if rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME in m and "Missing" in m]
    assert custom and "may not be offered" not in custom[0], lines


def test_unregistered_hosted_name_fails_rather_than_reading_as_unavailable():
    custom = '[{"message":"McpServerId is required for custom server access records"}]'
    t = HttpTask(_Resp(400, custom))
    _with_requests(t, lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == [] and len(t.failed) == 1


def test_other_hosted_rejection_still_fails():
    t = HttpTask(_Resp(400, '[{"message":"INVALID_FIELD x","errorCode":"INVALID_FIELD"}]'))
    _with_requests(t, lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == [] and len(t.failed) == 1


def test_real_delete_success_and_failure():
    t = HttpTask(None)
    real_delete = rlm_mcp.requests.delete
    try:
        rlm_mcp.requests.delete = lambda url, headers=None: _Resp(204, "")
        assert t._tooling_delete("X", "1", "x", on_failure="boom") is True and t.failed == []
        rlm_mcp.requests.delete = lambda url, headers=None: _Resp(400, "[{\"message\":\"no\"}]")
        assert t._tooling_delete("X", "1", "x", on_failure="boom") is False
        assert len(t.failed) == 1 and t.failed[0].startswith("boom"), t.failed
    finally:
        rlm_mcp.requests.delete = real_delete


def test_real_dry_run_create_and_delete_touch_nothing():
    t = HttpTask(None)
    t.dry_run = True
    t._last_soft_error = True
    assert t._tooling_create("X", {}, "x", soft_error="m") is None and not t._last_soft_error
    assert t._tooling_delete("X", "1", "x", on_failure="f") is False  # requests not stubbed: would raise


def test_hosted_access_linked_to_a_custom_server_fails():
    t = FakeTask(access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud",
                          "McpServerId": "SRV9", "Active": True}])
    t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")])
    assert len(t.failed) == 1 and "SRV9" in t.failed[0], t.failed
    assert t.creates == [] and t.updates == []


def test_custom_access_linked_to_another_definition_fails():
    t = FakeTask(access=[{"Id": "A9", "DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                          "McpServerId": "OLD", "Active": False}])
    t._ensure_custom_access(SERVER_ID)
    assert len(t.failed) == 1 and "OLD" in t.failed[0], t.failed
    assert t.updates == []


def test_custom_access_linked_correctly_is_skipped():
    t = FakeTask(access=[{"Id": "A9", "DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                          "MasterLabel": rlm_mcp.CUSTOM_SERVER_LABEL,
                          "McpServerId": SERVER_ID, "Active": True}])
    t._ensure_custom_access(SERVER_ID)
    assert t.failed == [] and t.updates == [] and t.creates == []


def test_missing_invocable_fails_before_any_write():
    class NoApex(FakeTask):
        def _tooling_query(self, soql):
            if "FROM ApexClass" in soql:
                return []
            return super()._tooling_query(soql)

    t = NoApex()
    try:
        t._preflight_custom()
    except Exception as exc:  # CommandException, or Exception offline
        assert "No records were modified" in str(exc)
    else:
        raise AssertionError("expected the preflight to fail")
    assert t.creates == [] and t.updates == []


def test_run_task_preflights_before_any_hosted_write():
    class Org:
        access_token, instance_url, api_version = "tok", "https://x", "68.0"

    class NoApex(FakeTask):
        def _tooling_query(self, soql):
            if "FROM ApexClass" in soql:
                return []
            return super()._tooling_query(soql)

        def _preflight(self):
            pass

    t = NoApex()  # no access rows, so a hosted write would happen if it ran first
    t.options, t.org_config = {}, Org()
    try:
        t._run_task()
    except Exception as exc:
        assert "No records were modified" in str(exc), exc
    else:
        raise AssertionError("expected the preflight to fail")
    assert t.creates == [] and t.updates == [], (t.creates, t.updates)


def _run_ensure(options, flag):
    """Run _run_task with every phase stubbed, and report whether the custom server ran."""
    class Org:
        access_token, instance_url, api_version = "tok", "https://x", "68.0"

    class Project:
        project__custom__mcp_custom_server = flag

    calls = []

    class T(FakeTask):
        def _preflight(self):
            pass

        def _preflight_custom(self):
            calls.append("preflight_custom")

        def _ensure_hosted(self, wanted):
            calls.append("hosted")

        def _ensure_custom_server(self):
            calls.append("custom")

    t = T()
    t.options, t.org_config, t.project_config = options, Org(), Project()
    t._run_task()
    return calls


def test_custom_server_follows_the_flag_and_the_option_overrides_it():
    assert _run_ensure({}, None) == ["preflight_custom", "hosted", "custom"]  # flag absent: on
    assert _run_ensure({}, True) == ["preflight_custom", "hosted", "custom"]
    assert _run_ensure({}, False) == ["hosted"]
    assert _run_ensure({}, "False") == ["hosted"]  # a -o flag override arrives as a string
    assert _run_ensure({"custom_server": "True"}, False) == ["preflight_custom", "hosted", "custom"]
    assert _run_ensure({"custom_server": "False"}, True) == ["hosted"]


def _run_options(options, flag=None):
    """Run _run_task with every request stubbed to record; return (error text or None, calls, task)."""
    class Org:
        access_token, instance_url = "tok", "https://x"

    class Project:
        project__custom__mcp_custom_server = flag
        project__package__api_version = "68.0"

    calls = []

    class T(FakeTask):
        def _preflight(self):
            calls.append("preflight")

        def _preflight_custom(self):
            calls.append("preflight_custom")

        def _ensure_hosted(self, wanted):
            calls.append(("hosted", len(wanted)))

        def _ensure_custom_server(self):
            calls.append("custom")

        def _list_surface(self, wanted, want_custom):
            calls.append(("list", len(wanted), want_custom))

        def _report(self):
            pass

    t = T()
    t.options, t.org_config, t.project_config = options, Org(), Project()
    try:
        t._run_task()
        return None, calls, t
    except Exception as exc:  # TaskOptionsError, or Exception offline
        return str(exc), calls, t


CORE = len(rlm_mcp.CORE_HOSTED)
ALL = CORE + len(rlm_mcp.PLATFORM_HOSTED)


def test_options_blank_whitespace_and_padded_values():
    # Each case expects the hosted request to be made: an empty `calls` fails it.
    cases = [
        ({}, False, CORE),
        ({"dry_run": None, "platform_servers": None}, False, CORE),
        ({"dry_run": "", "platform_servers": ""}, False, CORE),
        ({"dry_run": "  ", "platform_servers": "  "}, False, CORE),  # whitespace was a raw TypeError
        ({"dry_run": " true ", "platform_servers": " TRUE "}, True, ALL),
        ({"dry_run": "on", "platform_servers": "y"}, True, ALL),  # CumulusCI's vocabulary
        ({"dry_run": 0, "platform_servers": 0}, False, CORE),  # int 0 is a value: False
        ({"dry_run": True, "platform_servers": True}, True, ALL),
    ]
    for options, dry_run, hosted in cases:
        err, calls, t = _run_options(dict(options, custom_server="false"))
        assert err is None, (options, err)
        assert calls == ["preflight", ("hosted", hosted)], (options, calls)
        assert t.dry_run is dry_run, (options, t.dry_run)


def test_options_refused_by_name_before_any_request():
    cases = [
        ({"dry_run": ["true"]}, "dry_run must be a single value"),
        ({"dry_run": "maybe"}, "dry_run must be true or false"),
        ({"platform_servers": ["true"]}, "platform_servers must be a single value"),
        ({"platform_servers": "maybe"}, "platform_servers must be true or false"),
        ({"custom_server": ["false"]}, "custom_server must be a single value"),
        ({"custom_server": "maybe"}, "custom_server must be true or false"),
        ({"operation": ["list"]}, "operation must be a single value"),
        ({"operation": 0}, "operation must be 'ensure' or 'list'"),
        ({"api_version": ["68.0"]}, "api_version must be a single value"),
    ]
    for options, needle in cases:
        err, calls, _ = _run_options(options)
        assert err is not None and needle in err, (options, err)
        assert calls == [], (options, calls)


def test_options_operation_and_custom_server_blank_fall_back():
    err, calls, _ = _run_options({"operation": "  LIST  "})
    assert err is None and calls == ["preflight", ("list", CORE, True)], (err, calls)
    err, calls, _ = _run_options({"operation": "   "})  # blank is the default, ensure
    assert err is None and calls == ["preflight", "preflight_custom", ("hosted", CORE), "custom"], (err, calls)
    # A blank custom_server is unset, so the flag decides; it was a raw TypeError.
    for blank in ("", "  ", None):
        err, calls, _ = _run_options({"custom_server": blank}, flag=False)
        assert err is None and calls == ["preflight", ("hosted", CORE)], (blank, err, calls)
        err, calls, _ = _run_options({"custom_server": blank}, flag=None)
        assert err is None and "custom" in calls, (blank, err, calls)
    err, calls, _ = _run_options({}, flag="maybe")
    assert err is not None and "mcp_custom_server must be true or false" in err and calls == [], (err, calls)


def test_list_labels_a_leftover_custom_server_when_custom_is_off():
    class T(FakeTask):
        def _tooling_query(self, soql):
            if "FROM McpServerAccess" in soql:
                return [{"DeveloperName": rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME,
                         "MasterLabel": rlm_mcp.CUSTOM_SERVER_LABEL, "Active": True}]
            return []

    t = T()
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._list_surface([], want_custom=False)
    row = [m for m in lines if rlm_mcp.CUSTOM_SERVER_LABEL in m]
    assert row and "not removed" in row[0] and "UNMANAGED" not in row[0], lines


def test_list_labels_the_pre_264_record_on_a_264_org():
    class T(FakeTask):
        api_version = "68.0"

        def _tooling_query(self, soql):
            if "FROM McpServerAccess" in soql:
                return [{"DeveloperName": "industries_revenue_cloud",
                         "MasterLabel": "Old RC", "Active": True}]
            return []

    for version, want in (("68.0", True), ("67.0", False)):
        t = T()
        t.api_version = version
        lines = []
        t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                                  "warning": lambda self, m: lines.append(m)})()
        t._list_surface(list(rlm_mcp.core_hosted(version)), want_custom=False)
        row = [m for m in lines if "Old RC" in m]
        assert row, lines
        if want:
            assert "superseded by revenue_revenue_cloud" in row[0] and "UNMANAGED" not in row[0], row
        else:
            assert "managed" in row[0] and "UNMANAGED" not in row[0] and "superseded" not in row[0], row


def test_core_hosted_domain_follows_the_api_version():
    names = lambda v: [n for n, _ in rlm_mcp.core_hosted(v)]
    for v in ("68.0", "68", "69.0", " 68.0 "):
        assert names(v)[0] == "revenue_revenue_cloud", v
    for v in ("66.0", "67.0", "67.9"):
        assert names(v)[0] == "industries_revenue_cloud", v
    assert names("66.0")[1:] == names("68.0")[1:]
    try:
        rlm_mcp.core_hosted("sixty-eight")
    except Exception as exc:
        assert "api_version" in str(exc)
    else:
        raise AssertionError("a non-numeric api_version was accepted")


def test_run_task_wants_the_server_name_of_its_api_version():
    for version, first in (("68.0", "revenue_revenue_cloud"), ("66.0", "industries_revenue_cloud")):
        seen = []

        class T(FakeTask):
            def _preflight(self):
                pass

            def _ensure_hosted(self, wanted):
                seen.append(wanted[0][0])

        t = T()
        t.options = {"api_version": version, "custom_server": "False"}
        t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
        t._report = lambda: None
        t._run_task()
        assert seen == [first], (version, seen)


def test_no_overlay_class_remains():
    assert not hasattr(rlm_mcp, "DeployMcpOverlay")


# ─── Salesforce MCP Server access (prepare_mcp, mcp on and tso off) ──────────

SF_SERVERS = ["platform_headless", "platform_sobject_reads", "industries_pricing_ngp"]
NEVER = ["metadata_experts", "platform_metadata_experts", "salesforce_api_context",
         "platform_salesforce_api_context", "Platform_Metadata_Experts"]


def _prepare_mcp_steps():
    import yaml
    config = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
    return config, config["flows"]["prepare_mcp"]["steps"]


FLAGS = ("mcp", "tso", "mcp_custom_server")


def _runs(step, **flags):
    """Evaluate a step's `when` with exactly these feature flags; reading any other one fails."""
    assert set(flags) == set(FLAGS), flags

    class Project:
        def __getattr__(self, name):
            return flags[name.replace("project__custom__", "")]
    return bool(eval(step["when"], {}, {"project_config": Project()}))


def _merged_options(config, step):
    """The options a step's task runs with: the task's defaults under the step's own."""
    return dict(config["tasks"].get(step.get("task"), {}).get("options", {}), **step.get("options", {}))


def _salesforce_mcp_steps():
    config, steps = _prepare_mcp_steps()
    activate = [s for s in steps.values() if _merged_options(config, s).get("salesforce_mcp_server")]
    assign = [s for s in steps.values()
              if "force__HeadlessToolkitManage" in _merged_options(config, s).get("api_names", [])]
    assert len(activate) == 1 and len(assign) == 1, (activate, assign)
    return activate[0], assign[0]


def test_mcp_is_off_by_default():
    import yaml
    custom = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))["project"]["custom"]
    assert custom["mcp"] is False and custom["tso"] is False, (custom["mcp"], custom["tso"])


def test_prepare_mcp_steps_for_every_flag_combination():
    # The review's table: which steps run for mcp, tso and the custom flag.
    _, steps = _prepare_mcp_steps()
    want = {(True, False, False): {1, 4, 5, 6}, (True, False, True): {1, 2, 3, 4, 5, 6},
            (True, True, False): {1, 4}, (True, True, True): {1, 2, 3, 4}}
    for mcp in (False, True):
        for tso in (False, True):
            for custom in (False, True):
                ran = {int(n) for n, step in steps.items()
                       if _runs(step, mcp=mcp, tso=tso, mcp_custom_server=custom)}
                assert ran == want.get((mcp, tso, custom), set()), (mcp, tso, custom, ran)


def test_prepare_mcp_step_options_as_merged():
    # Step 4 activates the Revenue Cloud servers, step 5 only the three rows (through the bound class).
    config, steps = _prepare_mcp_steps()
    by_number = {int(n): s for n, s in steps.items()}
    four, five = _merged_options(config, by_number[4]), _merged_options(config, by_number[5])
    assert four.get("operation", "ensure") == "ensure" and not four.get("salesforce_mcp_server"), four
    assert not four.get("platform_servers") and "custom_server" not in four, four
    assert five.get("salesforce_mcp_server") is True and five.get("operation", "ensure") == "ensure", five
    assert config["tasks"][by_number[5]["task"]]["class_path"] == "tasks.rlm_mcp.ConfigureSalesforceMcpServer"
    assert _merged_options(config, by_number[6]).get("api_names") == ["force__HeadlessToolkitManage"]
    assert "user_alias" not in _merged_options(config, by_number[6])  # the running user only


def test_prepare_mcp_activation_steps_carry_no_dry_run():
    # A dry_run on an activation step (in the step or the task's defaults) would build an org
    # whose servers were never activated, with the flow passing.
    config, steps = _prepare_mcp_steps()
    classes = {"tasks.rlm_mcp.ConfigureMcpServers", "tasks.rlm_mcp.ConfigureSalesforceMcpServer"}
    activate = {n: s for n, s in steps.items()
                if config["tasks"].get(s.get("task"), {}).get("class_path") in classes}
    assert len(activate) == 2, activate
    for number, step in activate.items():
        assert "dry_run" not in _merged_options(config, step), (number, step)
    # No flow that includes prepare_mcp, directly or through another flow, sets dry_run for
    # either activation task.
    names = {s["task"] for s in activate.values()}
    assert len(names) == 2, names
    _assert_no_dry_run_through_includes(config, names)


def _assert_no_dry_run_through_includes(config, names, target="prepare_mcp"):
    flows = config["flows"]
    seen, pending, includers = {target}, [target], []
    while pending:
        current = pending.pop()
        for flow_name, flow in flows.items():
            for number, step in (flow.get("steps") or {}).items():
                if step.get("flow") == current:
                    includers.append((flow_name, number, step))
                    if flow_name not in seen:
                        seen.add(flow_name)
                        pending.append(flow_name)
    assert includers, "no flow includes prepare_mcp"
    for flow_name, number, step in includers:
        for task_name in names:
            given = (step.get("options") or {}).get(task_name) or {}
            assert "dry_run" not in given, (flow_name, number, task_name, given)


def test_prepare_mcp_runs_no_step_with_mcp_off():
    _, steps = _prepare_mcp_steps()
    for number, step in steps.items():
        assert "when" in step, number
        for tso in (False, True):
            for custom in (False, True):
                assert not _runs(step, mcp=False, tso=tso, mcp_custom_server=custom), number


def test_salesforce_mcp_steps_run_with_mcp_on_and_tso_off():
    for step in _salesforce_mcp_steps():
        for custom in (False, True):  # neither step depends on the custom flag
            assert _runs(step, mcp=True, tso=False, mcp_custom_server=custom), (step, custom)


def test_salesforce_mcp_steps_skip_with_tso_and_mcp_both_on():
    # Owner decision: a Trialforce source org gets neither the three activations nor the
    # HeadlessToolkitManage assignment, even with mcp on.
    activate, assign = _salesforce_mcp_steps()
    for custom in (False, True):
        assert not _runs(activate, mcp=True, tso=True, mcp_custom_server=custom), activate
        assert not _runs(assign, mcp=True, tso=True, mcp_custom_server=custom), assign
    # The steps that predate them still run with tso on (the custom flag on: steps 2-3 need it).
    _, steps = _prepare_mcp_steps()
    others = [s for s in steps.values() if s not in (activate, assign)]
    assert others and all(_runs(s, mcp=True, tso=True, mcp_custom_server=True) for s in others), others


def test_salesforce_mcp_server_option_activates_only_the_three_servers():
    seen = []

    class T(FakeTask):
        def _preflight(self):
            pass

        def _preflight_custom(self):
            seen.append("preflight_custom")

        def _ensure_hosted(self, wanted):
            seen.append([name for name, _ in wanted])

        def _ensure_custom_server(self):
            seen.append("custom")

    for given, ignored in (({"platform_servers": "True", "custom_server": "True"}, True),
                           ({"custom_server": "False"}, True), ({}, False)):
        seen.clear()
        lines = []
        t = T()
        t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                                  "warning": lambda self, m: lines.append(m)})()
        t.options = dict(given, salesforce_mcp_server="True")
        t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
        t._report = lambda: None
        t._run_task()
        assert seen == [SF_SERVERS], (given, seen)
        said = [m for m in lines if "ignored" in m]
        assert len(said) == int(ignored), (given, lines)
        if ignored:
            assert all(name in said[0] for name in given), (given, said)


def test_list_with_salesforce_mcp_server_manages_the_build_servers_too():
    # list reports what configure_mcp_servers manages plus the three rows: the Revenue Cloud
    # servers and the custom server are not UNMANAGED.
    class T(FakeTask):
        def _preflight(self):
            pass

        def _custom_server_id(self):
            return None

    rows = [{"DeveloperName": name, "MasterLabel": name, "Active": True}
            for name in [n for n, _ in rlm_mcp.CORE_HOSTED] + SF_SERVERS
            + [rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME]]
    t = T(access=rows)
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t.options = {"salesforce_mcp_server": "True", "operation": "list"}
    t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
    t._run_task()
    for row in rows:
        line = [m for m in lines if m.strip().startswith(row["MasterLabel"])]
        assert line and "managed" in line[0] and "UNMANAGED" not in line[0], (row, lines)


def test_tso_refuses_the_salesforce_only_ensure_even_as_a_step_4_override():
    # A flow option such as configure_mcp_servers__salesforce_mcp_server=True on step 4 must not
    # activate the three rows on a Trialforce source org; list and dry run still may.
    seen = []

    class T(FakeTask):
        def _preflight(self):
            seen.append("preflight")

        def _ensure_hosted(self, wanted):
            seen.append("hosted")

        def _list_surface(self, wanted, want_custom):
            seen.append("list")

    class Project:
        project__custom__tso = True
        project__custom__mcp_custom_server = False

    def run(options, flow=object()):
        seen.clear()
        t = T()
        t.flow = flow
        t.project_config = Project()
        t.options = options
        t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
        t._report = lambda: None
        try:
            t._run_task()
        except Exception as e:
            return str(e)
        return None

    err = run({"salesforce_mcp_server": "True"})
    assert err and "tso" in err and seen == [], (err, seen)
    assert run({"salesforce_mcp_server": "True", "operation": "list"}) is None and seen == ["preflight", "list"], seen
    assert run({"salesforce_mcp_server": "True", "dry_run": "True"}) is None and "hosted" in seen, seen
    assert run({}) is None and "hosted" in seen, seen  # step 4 as shipped still runs with tso on
    # Run by hand, outside a flow, on an org spun from the template (Quick Rule 9): the project's
    # tso flag does not stop it.
    assert run({"salesforce_mcp_server": "True"}, flow=None) is None and "hosted" in seen, seen


def test_list_sends_missing_platform_rows_to_configure_mcp_servers_with_platform_servers():
    class T(FakeTask):
        def _custom_server_id(self):
            return None

    lines = []
    t = T(access=[{"DeveloperName": n, "MasterLabel": n, "Active": True} for n, _ in rlm_mcp.CORE_HOSTED])
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._list_surface(list(rlm_mcp.CORE_HOSTED) + list(rlm_mcp.PLATFORM_HOSTED), want_custom=False)
    missing = [m for m in lines if m.startswith("Missing")]
    assert len(missing) == 1 and "configure_mcp_servers with -o platform_servers True" in missing[0], lines
    assert all(n in missing[0] for n, _ in rlm_mcp.PLATFORM_HOSTED), lines
    # A missing Revenue Cloud row is not sent to the platform option.
    lines.clear()
    t = T(access=[])
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._list_surface(list(rlm_mcp.CORE_HOSTED), want_custom=False)
    missing = [m for m in lines if m.startswith("Missing")]
    assert missing and all("platform_servers" not in m for m in missing), lines


def test_list_points_each_missing_row_at_the_task_that_creates_it():
    class T(FakeTask):
        def _custom_server_id(self):
            return None

    # Every Salesforce MCP Server row active, the Revenue Cloud rows and the custom server absent.
    t = T(access=[{"DeveloperName": n, "MasterLabel": n, "Active": True} for n in SF_SERVERS])
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._list_surface(list(rlm_mcp.CORE_HOSTED) + list(rlm_mcp.SALESFORCE_MCP_SERVER), want_custom=True)
    missing = [m for m in lines if m.startswith("Missing")]
    assert missing and all("without -o operation list" not in m for m in missing), lines
    assert all("configure_mcp_servers" in m and "configure_salesforce_mcp_server" not in m for m in missing), lines
    assert any(rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME in m for m in missing), lines
    # With the three rows missing too, they are sent to configure_salesforce_mcp_server.
    t = T(access=[])
    lines.clear()
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m)})()
    t._list_surface(list(rlm_mcp.SALESFORCE_MCP_SERVER), want_custom=False)
    missing = [m for m in lines if m.startswith("Missing")]
    assert len(missing) == 1 and "configure_salesforce_mcp_server" in missing[0], lines
    assert all(n in missing[0] for n in SF_SERVERS), lines


def test_soft_marker_beside_a_hard_error_still_fails():
    # Each returned error is classified: one soft error beside a refusal is a failure.
    mixed = ('[{"message":"INVALID_FIELD x","errorCode":"INVALID_FIELD"},'
             '{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"}]')
    t = HttpTask(_Resp(400, mixed))
    _with_requests(t, lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == [] and len(t.failed) == 1, (t.unavailable, t.failed)
    t = HttpTask(None, access=[{"Id": "A1", "DeveloperName": "revenue_revenue_cloud", "Active": False}])
    _patching(_Resp(400, mixed), lambda: t._ensure_hosted([("revenue_revenue_cloud", "revenue-cloud")]))
    assert t.unavailable == [] and len(t.failed) == 1, (t.unavailable, t.failed)
    # Two soft errors, or text that is not an error list, keep their meaning.
    soft = ('[{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"},'
            '{"message":"x isn\'t available to your org"}]')
    assert ConfigureMcpServers._is_soft_error(soft, rlm_mcp.HOSTED_UNAVAILABLE_MARKS)
    assert not ConfigureMcpServers._is_soft_error("FUNCTIONALITY_NOT_ENABLED", rlm_mcp.HOSTED_UNAVAILABLE_MARKS)


def test_no_prepare_mcp_step_ignores_failure():
    # Step 6 tolerates only an org without the set (below), not every failure.
    config, steps = _prepare_mcp_steps()
    assert [n for n, s in steps.items() if s.get("ignore_failure")] == [], steps
    _, assign = _salesforce_mcp_steps()
    assert config["tasks"][assign["task"]]["class_path"] == "tasks.rlm_mcp.AssignPermissionSetsIfPresent"


class _Sf:
    """Stub of CCI's simple_salesforce client for AssignPermissionSets. A perm is a name, or a
    (name, namespace) pair; `held` is the Ids the running user holds. A row carries only the
    fields the query selects, and only the names it asks for."""
    def __init__(self, perms, results, held=(), persist=True):
        self.perms = [p if isinstance(p, tuple) else (p, None) for p in perms]
        self.results, self.held, self.posted = results, list(held), []
        self.persist, self.queries = persist, []

    def query(self, soql):
        import re
        self.queries.append(soql)
        if "FROM PermissionSet " in soql:
            fields = [f.strip() for f in soql.split("SELECT", 1)[1].split(" FROM ", 1)[0].split(",")]
            rows = [{"Id": f"0PS{i}", "Name": n, "NamespacePrefix": ns}
                    for i, (n, ns) in enumerate(self.perms) if f"'{n}'" in soql]
            records = [{f: r[f] for f in fields} for r in rows]
        elif "FROM User" in soql and "Username = 'u@example.com'" in soql:
            held = {"records": [{"PermissionSetId": i} for i in self.held]} if self.held else None
            records = [{"Id": "005U", "PermissionSetAssignments": held}]
        elif "FROM PermissionSetAssignment " in soql:
            ids = lambda field: re.search(field + r" IN \(([^)]*)\)", soql).group(1)
            records = [{"AssigneeId": "005U", "PermissionSetId": i} for i in self.held
                       if "'005U'" in ids("AssigneeId") and f"'{i}'" in ids("PermissionSetId")]
        elif "FROM User" in soql:
            records = []  # any other user: none
        else:
            raise AssertionError(soql)
        return {"totalSize": len(records), "records": records}

    def restful(self, path, method=None, data=None):
        import json
        self.posted.append(data)
        if self.persist:
            self.held += [r["PermissionSetId"] for r, res in zip(json.loads(data)["records"], self.results)
                          if res.get("success")]
        return self.results


def _assign_task(sf, name="force__HeadlessToolkitManage"):
    # prepare_mcp step 6 names the platform's set with its namespace.
    t = rlm_mcp.AssignPermissionSetsIfPresent.__new__(rlm_mcp.AssignPermissionSetsIfPresent)
    t.options = {"api_names": [name], "user_alias": []}
    t.org_config = type("O", (), {"username": "u@example.com"})()
    t.sf = sf
    t.lines = []
    t.logger = type("L", (), {"info": lambda self, m: t.lines.append(("info", m)),
                              "warning": lambda self, m: t.lines.append(("warning", m))})()
    return t


def test_headless_toolkit_absent_warns_once_and_goes_on():
    sf = _Sf(perms=[], results=[])
    t = _assign_task(sf)
    t._run_task()
    warned = [m for level, m in t.lines if level == "warning"]
    assert len(warned) == 1 and "HeadlessToolkitManage" in warned[0], t.lines
    assert sf.posted == [], sf.posted


def test_headless_toolkit_present_but_refused_fails_the_step():
    refused = [{"success": False, "errors": [{"message": "No license seat available"}]}]
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=refused)
    t = _assign_task(sf)
    try:
        t._run_task()
    except Exception as e:
        assert "were saved" in str(e), e
    else:
        raise AssertionError("an assignment refusal must fail the step")
    assert len(sf.posted) == 1, sf.posted


def _posted_ids(sf):
    import json
    return [r["PermissionSetId"] for body in sf.posted for r in json.loads(body)["records"]]


def test_headless_toolkit_held_beside_a_same_named_set_inserts_nothing():
    # The platform's set (namespace force) is held; another package's set of the same Name is not
    # the one meant, so nothing is inserted.
    sf = _Sf(perms=[("HeadlessToolkitManage", "force"), ("HeadlessToolkitManage", "acme")],
             results=[], held=["0PS0"])
    t = _assign_task(sf)
    t._run_task()
    assert _posted_ids(sf) == [], sf.posted
    # Resolved to the platform's set, found already held, not reported absent.
    assert t._perm_ids == {"0PS0": "force__HeadlessToolkitManage"}, t._perm_ids
    warned = [m for level, m in t.lines if level == "warning"]
    assert len(warned) == 1 and "already assigned" in warned[0] and "005U" in warned[0], t.lines


def test_headless_toolkit_only_another_packages_set_warns_and_assigns_nothing():
    sf = _Sf(perms=[("HeadlessToolkitManage", "acme")], results=[])
    t = _assign_task(sf)
    t._run_task()
    warned = [m for level, m in t.lines if level == "warning"]
    assert len(warned) == 1 and "HeadlessToolkitManage" in warned[0], t.lines
    assert sf.posted == [], sf.posted


def test_headless_toolkit_platform_set_is_assigned_by_its_id():
    import json
    ok = [{"success": True, "id": "0Pa1"}]
    sf = _Sf(perms=[("HeadlessToolkitManage", "acme"), ("HeadlessToolkitManage", "force")], results=ok)
    _assign_task(sf)._run_task()
    # The running user (the stub finds a user only by the configured username) gets the set's Id.
    assert [json.loads(b)["records"] for b in sf.posted] == [[{
        "attributes": {"type": "PermissionSetAssignment"}, "AssigneeId": "005U",
        "PermissionSetId": "0PS1"}]], sf.posted
    users = [q for q in sf.queries if "FROM User" in q]
    assert len(users) == 1 and "Username = 'u@example.com'" in users[0], users


def test_headless_toolkit_a_local_set_of_the_same_name_is_not_assigned():
    # force__HeadlessToolkitManage is the platform's set only; an un-namespaced set of that Name
    # is someone else's.
    sf = _Sf(perms=[("HeadlessToolkitManage", None)], results=[])
    t = _assign_task(sf)
    t._run_task()
    warned = [m for level, m in t.lines if level == "warning"]
    assert len(warned) == 1 and "force__HeadlessToolkitManage" in warned[0], t.lines
    assert sf.posted == [], sf.posted


def test_a_bare_name_is_the_un_namespaced_set_only():
    # A bare name never falls back to a namespaced set, the platform's included.
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[])
    t = _assign_task(sf, name="HeadlessToolkitManage")
    t._run_task()
    assert sf.posted == [], sf.posted
    assert len([m for level, m in t.lines if level == "warning"]) == 1, t.lines
    ok = [{"success": True, "id": "0Pa1"}]
    sf = _Sf(perms=[("HeadlessToolkitManage", "force"), ("HeadlessToolkitManage", None)], results=ok)
    _assign_task(sf, name="HeadlessToolkitManage")._run_task()
    assert _posted_ids(sf) == ["0PS1"], sf.posted


# ─── deploy_post_mcp on an org that refuses the mcp_api scope ────────────────

REFUSAL = "You can't add the MCP OAuth scope to this external client app."


def _failure_xml(failures):
    """A checkDeployStatus response with one componentFailures entry per (type, name, problem)."""
    from xml.sax.saxutils import escape
    entries = "".join(
        f"<componentFailures><created>true</created><deleted>false</deleted>"
        f"<componentType>{kind}</componentType><fullName>{name}</fullName>"
        f"<problem>{escape(problem)}</problem><problemType>Error</problemType></componentFailures>"
        for kind, name, problem in failures)
    return (f"<?xml version='1.0' encoding='UTF-8'?><soapenv:Envelope "
            f"xmlns:soapenv='http://schemas.xmlsoap.org/soap/envelope/'><soapenv:Body><result>"
            f"<details>{entries}</details><done>true</done><status>Failed</status>"
            f"</result></soapenv:Body></soapenv:Envelope>").encode()


def _deploy_with(failures):
    """Run DeployPostMcp over CCI's real ApiDeploy response handling, so the error reaches the
    task wrapped the way a live deploy wraps it."""
    from unittest import mock
    from cumulusci.salesforce_api.metadata import ApiDeploy
    config, _ = _prepare_mcp_steps()
    assert config["tasks"]["deploy_post_mcp"]["class_path"] == "tasks.rlm_mcp.DeployPostMcp"
    t = rlm_mcp.DeployPostMcp.__new__(rlm_mcp.DeployPostMcp)
    t.lines = []
    t.logger = type("L", (), {"info": lambda self, m: t.lines.append(("info", m)),
                              "warning": lambda self, m: t.lines.append(("warning", m)),
                              "error": lambda self, m: t.lines.append(("error", m))})()
    api = ApiDeploy.__new__(ApiDeploy)
    api.task, api.status, api.check_num = t, None, 1
    response = type("R", (), {"content": _failure_xml(failures), "text": ""})()
    with mock.patch.object(ApiDeploy, "_get_response", lambda self: response), \
            mock.patch.object(rlm_mcp.Deploy, "_run_task", lambda self: api()):
        t._run_task()
    return t


def test_deploy_post_mcp_scope_refusal_warns_and_continues():
    for text in (REFUSAL, REFUSAL.replace("'", "\u2019")):
        t = _deploy_with([("ExtlClntAppOauthSettings", "RLM_McpClient_oauth", text)])
        warned = [m for level, m in t.lines if level == "warning"]
        assert len(warned) == 1 and "RLM_McpClient" in warned[0], t.lines
        # Nothing in the bundle deployed, the servers this flow activates have no client app,
        # and the Failed line CCI logged just above is this refusal.
        for said in ("post_mcp", "no client app", "Failed"):
            assert said in warned[0], (said, warned[0])


# The live deploy refusal on a 264.15 org: the scope refusal, and the two components that
# read the OAuth settings failing because those settings were refused.
GLOBAL_OAUTH = ("ExtlClntAppGlobalOauthSettings", "RLM_McpClient_glbloauth",
                "The external client app configured in your global OAuth Settings doesn't have a "
                "valid OAuth settings configuration.")
OAUTH_POLICIES = ("ExtlClntAppOauthConfigurablePolicies", "RLM_McpClient_oauthPlcy",
                  "The OAuth settings are missing for this external client app. Configure the "
                  "OAuth settings and try again.")


def test_deploy_post_mcp_scope_refusal_with_its_two_dependent_failures_warns():
    refusal = ("ExtlClntAppOauthSettings", "RLM_McpClient_oauth", REFUSAL)
    t = _deploy_with([refusal, GLOBAL_OAUTH, OAUTH_POLICIES])
    warned = [m for level, m in t.lines if level == "warning"]
    assert len(warned) == 1 and "RLM_McpClient" in warned[0], t.lines


def test_deploy_post_mcp_dependent_failures_without_the_refusal_still_fail():
    from cumulusci.salesforce_api.exceptions import MetadataApiError
    oauth = ("ExtlClntAppOauthSettings", "RLM_McpClient_oauth")
    for failures in (
        [GLOBAL_OAUTH, OAUTH_POLICIES],
        [oauth + ("Invalid callback URL.",), GLOBAL_OAUTH, OAUTH_POLICIES],
        [oauth + (REFUSAL,), GLOBAL_OAUTH[:2] + ("Invalid OAuth policy.",)],
    ):
        try:
            _deploy_with(failures)
        except MetadataApiError:
            continue
        raise AssertionError(f"must fail: {failures}")


def test_deploy_post_mcp_other_failures_still_fail():
    from cumulusci.salesforce_api.exceptions import MetadataApiError
    oauth = ("ExtlClntAppOauthSettings", "RLM_McpClient_oauth")
    for failures in (
        [oauth + ("Invalid callback URL.",)],
        [("ExternalClientApplication", "RLM_McpClient", REFUSAL)],
        [oauth + (REFUSAL,), ("ExternalClientApplication", "RLM_McpClient", "Required field is missing.")],
    ):
        try:
            _deploy_with(failures)
        except MetadataApiError:
            continue
        raise AssertionError(f"must fail: {failures}")


def test_never_activated_servers_cannot_enter_the_activation_list():
    # Whatever reaches _ensure_hosted, a metadata_experts or salesforce_api_context name is
    # dropped with a log line: not created, and an inactive record is not reactivated.
    wanted = [(name, name) for name in NEVER] + [("platform_headless", "headless")]
    inactive = [{"Id": f"X{i}", "DeveloperName": name, "Active": False} for i, name in enumerate(NEVER)]
    for access in ([], inactive):
        t = FakeTask(access=access)
        lines = []
        t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                                  "warning": lambda self, m: lines.append(m)})()
        t._ensure_hosted(wanted)
        assert [c[1]["DeveloperName"] for c in t.creates] == ["platform_headless"], t.creates
        assert t.updates == [], t.updates
        for name in NEVER:
            assert any(name in m and "never activated" in m for m in lines), (name, lines)
    for name, _ in rlm_mcp.SALESFORCE_MCP_SERVER + rlm_mcp.PLATFORM_HOSTED + rlm_mcp.CORE_HOSTED:
        assert not rlm_mcp.never_activated(name), name


def test_salesforce_mcp_server_not_offered_is_reported_and_offered_is_activated():
    disabled = '[{"message":"This feature is not enabled","errorCode":"FUNCTIONALITY_NOT_ENABLED"}]'
    t = HttpTask(None)
    replies = {"platform_headless": _Resp(201, '{"id": "NEW1"}'),
               "platform_sobject_reads": _Resp(201, '{"id": "NEW2"}'),
               "industries_pricing_ngp": _Resp(400, disabled)}
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)), post=replies)
    labels = dict(rlm_mcp.SALESFORCE_MCP_SERVER)
    assert t.posted == [{"DeveloperName": n, "MasterLabel": l, "Active": True}
                        for n, l in rlm_mcp.SALESFORCE_MCP_SERVER], t.posted
    assert t.created == [labels["platform_headless"], labels["platform_sobject_reads"]], t.created
    assert t.unavailable == [labels["industries_pricing_ngp"]] and t.failed == [], (t.unavailable, t.failed)
    t._report()  # not offered does not fail the build


UNREGISTERED = '[{"message":"McpServerId is required for custom server access records"}]'


def test_salesforce_mcp_server_unregistered_on_this_org_is_not_offered():
    # A 264 patch before 264.15 does not register these names, so the create is read as a
    # custom server; for these rows only, that is NOT OFFERED, not a failed build.
    t = HttpTask(_Resp(400, UNREGISTERED))
    _with_requests(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)))
    labels = [label for _, label in rlm_mcp.SALESFORCE_MCP_SERVER]
    assert t.unavailable == labels and t.failed == [], (t.unavailable, t.failed)
    t._report()  # must not raise


def test_unregistered_reply_on_another_hosted_row_still_fails():
    for row in rlm_mcp.CORE_HOSTED + rlm_mcp.PLATFORM_HOSTED:
        t = HttpTask(_Resp(400, UNREGISTERED))
        _with_requests(t, lambda: t._ensure_hosted([row]))
        assert t.unavailable == [] and len(t.failed) == 1, (row, t.unavailable, t.failed)



# ─── Read-back after the writes (steps 4 and 5: McpServerAccess; step 6: assignments) ──

def _sf_rows(active=True, server=None):
    return [{"Id": f"A{i}", "DeveloperName": n, "MasterLabel": l, "Active": active, "McpServerId": server}
            for i, (n, l) in enumerate(rlm_mcp.SALESFORCE_MCP_SERVER)]


def _raises(fn):
    try:
        fn()
    except Exception as e:  # CommandException, or Exception offline
        return str(e)
    return None


def test_creates_the_org_did_not_keep_fail_the_task():
    t = HttpTask(None)
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)),
         post=_Resp(201, '{"id": "NEW"}'), persist=False)
    assert len(t.failed) == 3 and all("read back" in f for f in t.failed), t.failed
    assert _raises(t._report), "a row missing after its create must fail the task"


def test_patches_that_left_rows_inactive_fail_the_task():
    t = HttpTask(None, access=_sf_rows(active=False))
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)),
         patch=_Resp(204, ""), persist=False)
    assert len(t.patched) == 3 and len(t.failed) == 3, (t.patched, t.failed)
    assert all("inactive" in f for f in t.failed), t.failed


def test_create_reply_without_an_id_fails():
    t = HttpTask(None)
    _org(t, lambda: t._ensure_hosted([("platform_headless", "headless")]), post=_Resp(201, "{}"))
    assert t.failed and t.created == [], (t.failed, t.created)
    # Any create: a definition with no id in its reply is not made.
    t = HttpTask(None)
    _org(t, lambda: t._tooling_create("McpServerDefinition", {"DeveloperName": "D"}, "definition D"),
         post=_Resp(201, "{}"))
    assert len(t.failed) == 1 and "no id" in t.failed[0] and t.created == [], (t.failed, t.created)


def test_read_back_fails_a_duplicate_or_a_row_linked_to_a_server():
    for stored in ([dict(r, Id="D" + r["Id"]) for r in _sf_rows()] + _sf_rows(),  # each twice
                   _sf_rows(server="SRV9")):  # hosted rows linked to a server
        t = HttpTask(None)
        _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)),
             post=_Resp(201, '{"id": "NEW"}'), persist=False)
        t.failed.clear()
        t.access = stored
        lines = []
        t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                                  "warning": lambda self, m: lines.append(m),
                                  "error": lambda self, m: lines.append(m)})()
        t._read_back_access({n: (l, None) for n, l in rlm_mcp.SALESFORCE_MCP_SERVER})
        assert len(t.failed) == 3, (stored, t.failed)
        # A failed read-back never also logs the passing line.
        assert not any("access record(s), each stored once" in m for m in lines), lines


def test_read_back_passes_hosted_rows_active_with_no_server_link():
    # Measured on a 264 org: the three GA rows read back Active with McpServerId null.
    t = HttpTask(None)
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m),
                              "error": lambda self, m: lines.append(m)})()
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)), post=_Resp(201, '{"id": "NEW"}'))
    assert t.failed == [] and len(t.access) == 3, (t.failed, t.access)
    # A passing read-back says so, so a run's log shows that it ran.
    passed = [m for m in lines if "read back 3 access record(s)" in m]
    assert passed and all(n in passed[0] for n, _ in rlm_mcp.SALESFORCE_MCP_SERVER), lines
    t._report()


def test_custom_access_create_the_org_did_not_keep_fails():
    # Step 4 shares the access path, so its custom access row is read back too.
    t = HttpTask(None)
    _org(t, lambda: t._ensure_custom_access(SERVER_ID), post=_Resp(201, '{"id": "NEW"}'), persist=False)
    assert len(t.failed) == 1 and "read back" in t.failed[0], t.failed
    t = HttpTask(None)
    _org(t, lambda: t._ensure_custom_access(SERVER_ID), post=_Resp(201, '{"id": "NEW"}'))
    assert t.failed == [], t.failed


def _read_back_with(stored, expected):
    """_read_back_access against `stored` rows; returns (failures, log lines)."""
    t = HttpTask(None, access=stored)
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m),
                              "error": lambda self, m: lines.append(m)})()
    t._read_back_access(expected)
    return t.failed, lines


SF_EXPECTED = {n: (l, None) for n, l in rlm_mcp.SALESFORCE_MCP_SERVER}


def _assert_scoped_read_back(task, expected):
    """One read-back query, scoped by WHERE DeveloperName IN exactly the expected names."""
    assert len(task.access_queries) == 1, task.access_queries
    query = task.access_queries[0]
    assert " WHERE DeveloperName IN (" in query, query
    import re
    names = set(re.findall(r"'([^']*)'", query.split(" WHERE ", 1)[1]))
    assert names == set(expected), (names, set(expected))


def test_read_back_fails_one_missing_row_among_good_ones():
    t = HttpTask(None, access=_sf_rows()[:2])
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m),
                              "error": lambda self, m: lines.append(m)})()
    t._read_back_access(SF_EXPECTED)
    _assert_scoped_read_back(t, SF_EXPECTED)
    failed = t.failed
    assert len(failed) == 1 and "industries_pricing_ngp is 0 records" in failed[0], failed
    assert not any("each stored once" in m for m in lines), lines


def test_read_back_fails_a_wrong_non_null_hosted_link():
    rows = _sf_rows()
    rows[1]["McpServerId"] = "SRV9"
    failed, _ = _read_back_with(rows, SF_EXPECTED)
    assert len(failed) == 1 and "platform_sobject_reads" in failed[0], failed
    assert "linked to server SRV9, expected none" in failed[0], failed


def test_read_back_fails_a_wrong_custom_link():
    name = rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME
    row = {"Id": "A9", "DeveloperName": name, "MasterLabel": rlm_mcp.CUSTOM_SERVER_LABEL,
           "Active": True, "McpServerId": "OLD"}
    failed, _ = _read_back_with([row], {name: ("custom", SERVER_ID)})
    assert len(failed) == 1 and f"linked to server OLD, expected {SERVER_ID}" in failed[0], failed
    # The right link passes, so the check reads the stored value, not its presence.
    failed, _ = _read_back_with([dict(row, McpServerId=SERVER_ID)], {name: ("custom", SERVER_ID)})
    assert failed == [], failed


def test_read_back_ignores_rows_of_other_names():
    # The fake skips the WHERE here, so the task's own name filter is what is tested.
    other = [dict(r, DeveloperName="x_" + r["DeveloperName"]) for r in _sf_rows()]
    t = HttpTask(None, access=other)
    t.apply_where = False
    t._read_back_access(SF_EXPECTED)
    failed = t.failed
    assert len(failed) == 3 and all("0 records" in f for f in failed), failed


def _run_ensure_against_org(options, keep):
    """Run _run_task to its end against a stubbed org whose creates of `keep` (DeveloperNames)
    are stored; the custom server's definition and tools exist. Returns the error or None."""
    class T(HttpTask):
        def _preflight(self):
            pass

        def _preflight_custom(self):
            pass

        def _custom_server_id(self):
            return SERVER_ID

        def _ensure_tools(self, server_id):
            pass

    t = T(None)
    t.options = options
    t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
    return _org(t, lambda: _raises(t._run_task), post=_Resp(201, '{"id": "NEW"}'), persist=keep), t


def test_run_task_fails_when_a_read_back_fails():
    # Through the task's own exit: a failed read-back must make the task fail.
    names = [n for n, _ in rlm_mcp.SALESFORCE_MCP_SERVER]
    err, t = _run_ensure_against_org({"salesforce_mcp_server": "True"}, keep=set(names[:2]))
    assert err and "1 MCP configuration step(s) failed" in err, err
    assert t.failed == ["pricing-ngp: read back after the write, access industries_pricing_ngp is "
                        "0 records"], t.failed
    err, t = _run_ensure_against_org({"salesforce_mcp_server": "True"}, keep=set(names))
    assert err is None and t.failed == [], (err, t.failed)


def test_run_task_reads_back_the_hosted_batch_and_the_custom_row():
    # Step 4 writes the hosted rows, then the custom row: each batch is read back.
    hosted = {n for n, _ in rlm_mcp.CORE_HOSTED}
    custom = rlm_mcp.CUSTOM_SERVER_DEVELOPER_NAME
    options = {"custom_server": "True"}
    for keep, missing in ((hosted, custom), ({custom}, sorted(hosted)[0])):
        err, t = _run_ensure_against_org(options, keep=keep)
        assert err and any(missing in f and "read back" in f for f in t.failed), (keep, err, t.failed)
        if keep == {custom}:  # every hosted row is reported, not just the first
            for name in hosted:
                assert any(name in f and "read back" in f for f in t.failed), (name, t.failed)
    err, t = _run_ensure_against_org(options, keep=hosted | {custom})
    assert err is None and t.failed == [], (err, t.failed)
    # Each read-back is scoped to exactly its batch's names.
    import re
    read_backs = [q for q in t.access_queries if " WHERE " in q]
    assert all(" WHERE DeveloperName IN (" in q for q in read_backs), read_backs
    scopes = [set(re.findall(r"'([^']*)'", q.split(" WHERE ", 1)[1])) for q in read_backs]
    assert scopes == [hosted, {custom}], scopes


def test_toolkit_assignment_with_no_composite_result_fails():
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[])
    err = _raises(_assign_task(sf)._run_task)
    assert err and "result" in err, err


def test_toolkit_assignment_with_a_truncated_composite_result_fails():
    sf = _Sf(perms=[("HeadlessToolkitManage", "force"), ("Other", None)],
             results=[{"success": True, "id": "0Pa1"}])
    t = _assign_task(sf)
    t.options["api_names"] = ["force__HeadlessToolkitManage", "Other"]
    err = _raises(t._run_task)
    assert err and "result" in err, err


def test_toolkit_assignment_with_a_surplus_composite_result_fails():
    ok = {"success": True, "id": "0Pa1"}
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[ok, dict(ok, id="0Pa2")])
    err = _raises(_assign_task(sf)._run_task)
    assert err and "1 permission set assignment(s) sent, 2 result(s)" in err, err


class _SfReturning(_Sf):
    """_Sf whose PermissionSetAssignment read-back returns exactly `rows`, as an org might.
    It ignores the query's WHERE, so the rows it returns reach the task's own pair check."""
    def __init__(self, rows, **kw):
        super().__init__(**kw)
        self.read_back_rows = rows

    def query(self, soql):
        if "FROM PermissionSetAssignment " in soql:
            self.queries.append(soql)
            return {"totalSize": len(self.read_back_rows), "records": self.read_back_rows}
        return super().query(soql)


def test_toolkit_assignment_read_back_needs_the_user_and_set_pair():
    # 0PS0 is the platform's set and 005U the running user; each row matches only one of them.
    ok = [{"success": True, "id": "0Pa1"}]
    for rows in ([{"AssigneeId": "005X", "PermissionSetId": "0PS0"}],  # another user only
                 [{"AssigneeId": "005U", "PermissionSetId": "0PS9"}],  # another set only
                 [{"AssigneeId": "005X", "PermissionSetId": "0PS0"},
                  {"AssigneeId": "005U", "PermissionSetId": "0PS9"}]):  # both, never the pair
        sf = _SfReturning(rows, perms=[("HeadlessToolkitManage", "force")], results=ok)
        err = _raises(_assign_task(sf)._run_task)
        assert err and "not held" in err and "005U" in err, (rows, err)
    sf = _SfReturning([{"AssigneeId": "005U", "PermissionSetId": "0PS0"}],
                      perms=[("HeadlessToolkitManage", "force")], results=ok)
    assert _raises(_assign_task(sf)._run_task) is None


def test_toolkit_assignment_success_that_changed_no_holding_fails():
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[{"success": True, "id": "0Pa1"}],
             persist=False)
    err = _raises(_assign_task(sf)._run_task)
    assert err and "HeadlessToolkitManage" in err and "005U" in err, err


def test_toolkit_assignment_read_back_passes_when_the_org_kept_it():
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[{"success": True, "id": "0Pa1"}])
    t = _assign_task(sf)
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m),
                              "error": lambda self, m: lines.append(m)})()
    t._run_task()
    assert any("FROM PermissionSetAssignment WHERE" in q for q in sf.queries), sf.queries
    assert any("Read back after assigning: 1 user and permission set pair(s) held" in m
               for m in lines), lines


def _lines_of(t):
    lines = []
    t.logger = type("L", (), {"info": lambda self, m: lines.append(m),
                              "warning": lambda self, m: lines.append(m),
                              "error": lambda self, m: lines.append(m)})()
    return lines


def test_toolkit_assignment_passing_line_names_the_running_user_and_the_set():
    # The line names what it compared: "running user" (or the aliases passed) and the set's API
    # name, never a user or record id or a username.
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[{"success": True, "id": "0Pa1"}])
    t = _assign_task(sf)
    lines = _lines_of(t)
    t._run_task()
    passed = [m for m in lines if m.startswith("Read back after assigning:")]
    assert passed == ["Read back after assigning: 1 user and permission set pair(s) held, for "
                      "running user and set(s) force__HeadlessToolkitManage"], lines
    assert not any(s in passed[0] for s in ("005U", "0PS0", "0Pa1", "u@example.com")), passed
    # An explicit user_alias override is what was compared, so the line names that alias.
    sf = _SfReturning([{"AssigneeId": "005A", "PermissionSetId": "0PS0"}],
                      perms=[("HeadlessToolkitManage", "force")], results=[])
    real_query = sf.query
    sf.query = lambda soql: ({"totalSize": 1, "records": [{"Id": "005A", "PermissionSetAssignments": {
        "records": [{"PermissionSetId": "0PS0"}]}}]} if "FROM User" in soql and "Alias IN ('ops')" in soql
        else real_query(soql))
    t = _assign_task(sf)
    t.options["user_alias"] = ["ops"]
    lines = _lines_of(t)
    t._run_task()
    passed = [m for m in lines if m.startswith("Read back after assigning:")]
    assert passed and passed[0].endswith("for user alias(es) ops and set(s) force__HeadlessToolkitManage"), lines
    assert "005A" not in passed[0], passed


def test_toolkit_assignment_already_held_is_read_back_on_a_rerun():
    # A rerun: the pair is already held, so nothing is sent, but the pair is still read back.
    perms = [("HeadlessToolkitManage", "force")]
    sf = _Sf(perms=perms, results=[], held=["0PS0"])
    t = _assign_task(sf)
    lines = _lines_of(t)
    t._run_task()
    assert sf.posted == [], sf.posted
    assert [q for q in sf.queries if "FROM PermissionSetAssignment " in q], sf.queries
    assert any(m.startswith("Read back after assigning: 1 ") for m in lines), lines
    # The holding is gone by the read-back: the rerun fails.
    sf = _SfReturning([], perms=perms, results=[], held=["0PS0"])
    err = _raises(_assign_task(sf)._run_task)
    assert sf.posted == [] and err and "not held" in err, (sf.posted, err)


def test_toolkit_assignment_failed_read_back_logs_no_passing_line():
    sf = _Sf(perms=[("HeadlessToolkitManage", "force")], results=[{"success": True, "id": "0Pa1"}],
             persist=False)
    t = _assign_task(sf)
    lines = _lines_of(t)
    err = _raises(t._run_task)
    assert err and "not held" in err, err
    assert not any("pair(s) held" in m for m in lines), lines


def test_access_already_active_is_read_back_on_a_rerun():
    # A rerun: all three rows are already active, so nothing is written, but they are read back.
    t = HttpTask(None, access=_sf_rows())
    lines = _lines_of(t)
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)), post={}, patch=None)
    assert t.posted == [] and t.patched == [] and t.failed == [], (t.posted, t.patched, t.failed)
    assert len(t.access_queries) == 2, t.access_queries
    assert any("read back 3 access record(s)" in m for m in lines), lines
    # A row is gone between the first read and the read-back: the rerun fails.

    class Vanishing(HttpTask):
        def _tooling_query(self, soql):
            rows = super()._tooling_query(soql)
            if len(self.access_queries) == 1:
                self.access = [r for r in self.access if r["DeveloperName"] != "platform_headless"]
            return rows

    t = Vanishing(None, access=_sf_rows())
    lines = _lines_of(t)
    _org(t, lambda: t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER)), post={}, patch=None)
    assert t.posted == [] and len(t.access_queries) == 2, (t.posted, t.access_queries)
    assert t.failed == ["headless: read back after the write, access platform_headless is 0 records"], t.failed
    assert not any("each stored once" in m for m in lines), lines


def test_dry_preview_of_an_active_row_logs_no_comparison():
    t = FakeTask(access=_sf_rows())
    t.dry_run = True
    lines = _lines_of(t)
    t._ensure_hosted(list(rlm_mcp.SALESFORCE_MCP_SERVER))
    assert len(t.access_queries) == 1, t.access_queries
    assert not any("read back" in m for m in lines), lines
    assert t.creates == [] and t.updates == [] and t.failed == [], (t.creates, t.updates, t.failed)


def test_fake_org_refuses_an_unmapped_or_nameless_create():
    # The fake answers a create only for a DeveloperName it was given a reply for; anything else
    # raises, so a test cannot pass on a reply it never set up.
    for body in ({"DeveloperName": "unmapped"}, {"MasterLabel": "no name"}):
        t = HttpTask(None)
        try:
            _org(t, lambda: t._tooling_create("McpServerAccess", body, "x"),
                 post={"platform_headless": _Resp(201, '{"id": "NEW"}')})
        except KeyError:
            pass
        else:
            raise AssertionError(f"the fake answered a create it had no reply for: {body}")
        assert t.access == [] and t.created == [], (body, t.access, t.created)



# ─── configure_salesforce_mcp_server is bound to the three rows ──────────────

def _named_task_run(task_name, overrides, tso=True, flow=True):
    """Run the cumulusci.yml task's class with its options merged under `overrides`, as CCI merges
    runtime options over task defaults, with the tso flag and in a flow step or not. Returns
    (error or None, calls)."""
    import importlib
    config, _ = _prepare_mcp_steps()
    entry = config["tasks"][task_name]
    module, cls = entry["class_path"].rsplit(".", 1)
    base = getattr(importlib.import_module(module), cls)
    calls = []

    class T(FakeTask, base):
        def _preflight(self):
            calls.append("preflight")

        def _preflight_custom(self):
            calls.append("preflight_custom")

        def _ensure_hosted(self, wanted):
            calls.append(("hosted", [n for n, _ in wanted]))

        def _ensure_custom_server(self):
            calls.append("custom")

        def _report(self):
            pass

    t = T()
    t.options = dict(entry.get("options", {}), **overrides)
    t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
    t.project_config = type("P", (), {"project__custom__mcp_custom_server": False,
                                      "project__custom__tso": tso})()
    t.flow = object() if flow else None
    try:
        t._run_task()
    except Exception as e:
        return str(e), calls
    return None, calls


def test_salesforce_only_task_refuses_an_override_to_another_write_set():
    for value in (False, "false", "0"):
        err, calls = _named_task_run("configure_salesforce_mcp_server", {"salesforce_mcp_server": value})
        assert err and "always runs with salesforce_mcp_server True" in err and calls == [], (value, err, calls)
    # Blank is unset, so the task keeps its one mode: in a tso flow, refused like the default.
    for value in ("", "  ", None):
        err, calls = _named_task_run("configure_salesforce_mcp_server", {"salesforce_mcp_server": value})
        assert err and "tso" in err and calls == [], (value, err, calls)


def test_salesforce_only_task_refuses_a_false_value_outside_a_tso_flow():
    # The task's own refusal, not the tso one: with tso off, and run by hand outside a flow.
    for tso, flow in ((False, True), (False, False), (True, False)):
        for value in (False, "false", "0"):
            err, calls = _named_task_run("configure_salesforce_mcp_server",
                                         {"salesforce_mcp_server": value}, tso=tso, flow=flow)
            assert err and "always runs with salesforce_mcp_server True" in err, (tso, flow, value, err)
            assert "refused in a flow step with the tso flag on" not in err and calls == [], (tso, flow, value, err, calls)


def test_salesforce_only_task_writes_only_the_three_rows_whatever_else_is_passed():
    import importlib
    config, _ = _prepare_mcp_steps()
    module, cls = config["tasks"]["configure_salesforce_mcp_server"]["class_path"].rsplit(".", 1)
    base = getattr(importlib.import_module(module), cls)
    for overrides in ({"salesforce_mcp_server": "  "}, {"custom_server": "True", "platform_servers": "True"}):
        t = type("T", (FakeTask, base), {"_preflight": lambda self: None, "_report": lambda self: None})()
        t.options = dict(config["tasks"]["configure_salesforce_mcp_server"]["options"], **overrides)
        t.org_config = type("O", (), {"access_token": "x", "instance_url": "https://i"})()
        t._run_task()  # no flow: tso does not stop it
        assert [b["DeveloperName"] for _, b in t.creates] == SF_SERVERS, (overrides, t.creates)


def test_configure_mcp_servers_keeps_the_opt_in_option():
    err, calls = _named_task_run("configure_mcp_servers", {"salesforce_mcp_server": "True", "dry_run": "True"})
    assert err is None and calls == ["preflight", ("hosted", SF_SERVERS)], (err, calls)
    err, calls = _named_task_run("configure_mcp_servers", {})
    assert err is None and calls == ["preflight", ("hosted", [n for n, _ in rlm_mcp.CORE_HOSTED])], (err, calls)



def test_toolkit_queries_in_docs_filter_the_platform_namespace():
    # Another package's HeadlessToolkitManage is not the platform's: a documented check that reads
    # the set must filter namespace force, unless it only lists the namespaces (SELECT NamespacePrefix).
    import re
    found = []
    for path in sorted((REPO / "skills").rglob("*.md")) + sorted((REPO / "docs").rglob("*.md")):
        text = " ".join(path.read_text(encoding="utf-8").split())
        for soql in re.findall(r"SELECT [^\"`]*?'HeadlessToolkitManage'[^\"`]*", text):
            if re.match(r"SELECT NamespacePrefix FROM PermissionSet ", soql):
                continue
            found.append((path.relative_to(REPO).as_posix(), soql))
            assert "NamespacePrefix = 'force'" in soql, (path, soql)
    assert found, "no documented HeadlessToolkitManage query found"


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

if __name__ == "__main__":
    sys.exit(Harness("rlm mcp configure").run_tests(globals()))
