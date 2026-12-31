"""Regression: the CCI context task must not clobber sibling attribute mappings.

``PATCH context-mappings/{id}/context-node-mappings`` rewrites the hydration of
every row it is sent, and on API v67.0 was recorded as deleting the rows it is not
sent (on 264, API v68.0, they were kept). Plans that share a node mapping (the
Approvals, PrmPricing and ConstraintEngineNodeStatus plans all map
SalesTransactionItem on QuoteEntitiesMapping) re-emit each other's rows, complete.

Also covers the task's traversal step (a second apply is a no-op) and requests the
platform refuses, which fail the task.
"""
import json
import logging
import os
import sys
import tempfile
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from tasks.rlm_context_service import ManageContextDefinition  # noqa: E402

from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError  # noqa: E402  (after `tasks`: see that module)

from _harness import guard_org_access  # noqa: E402  (tests/ is on sys.path when run directly)

guard_org_access()

NM_ID = "11bNM0000000001"


def _detail(rows):
    return {
        "contextDefinitionVersionList": [{
            "contextNodes": [{"name": "SalesTransactionItem", "attributes": [
                {"name": "RLM_Approval__c", "contextAttributeId": "11eAttr3"}]}],
            "contextMappings": [{
                "contextMappingId": "11jMAP000000001",
                "name": "QuoteEntitiesMapping",
                "contextNodeMappings": [{
                    "contextNodeMappingId": NM_ID,
                    "contextNodeName": "SalesTransactionItem",
                    "attributeMappings": rows,
                }],
            }],
        }],
    }


def _row(mapping_id, attr_id, name, base_reference=None):
    row = {
        "contextAttributeMappingId": mapping_id,
        "contextAttributeId": attr_id,
        "contextAttributeName": name,
        "contextInputAttributeName": name,
        "dataType": "STRING",
        "sourceObject": "QuoteLineItem",
    }
    if base_reference:
        row["baseReference"] = base_reference
    return row


def _bound(row, field):
    """``row`` bound to a field of the quote line."""
    return {**row, "contextAttrHydrationDetailList": [
        {"contextAttrHydrationDetailId": f"11P{field}", "sObjectDomain": "QuoteLineItem",
         "queryAttribute": field, "childDetails": []}]}


def _stored_rows(detail):
    """The answer to the query for the stored bindings, when the GET hides none of them."""
    def records(entries, parent=None):
        for entry in entries:
            yield {"Id": entry["contextAttrHydrationDetailId"], "ObjectName": entry["sObjectDomain"],
                   "QueryAttribute": entry["queryAttribute"], "ParentHydrationDetailId": parent}
            yield from records(entry["childDetails"], entry["contextAttrHydrationDetailId"])

    return [{"Id": row["contextAttributeMappingId"], "ContextAttrHydrationDetails": {
                "records": list(records(row.get("contextAttrHydrationDetailList") or []))}}
            for mapping in detail["contextDefinitionVersionList"][0]["contextMappings"]
            for node_map in mapping["contextNodeMappings"] for row in node_map["attributeMappings"]]


def _payload(attr_id, name):
    return {
        "contextMappings": [{
            "contextMappingId": "11jMAP000000001",
            "contextNodeMappings": [{
                "contextNodeMappingId": NM_ID,
                "attributeMappings": [{
                    "contextAttributeId": attr_id,
                    "contextInputAttributeName": name,
                }],
            }],
        }],
    }


class NodeMappingSiblingMergeTest(unittest.TestCase):
    def setUp(self):
        self.task = ManageContextDefinition.__new__(ManageContextDefinition)
        self.task.logger = logging.getLogger("test")
        self.patched = []
        self.task._patch_context_node_mappings = (
            lambda mapping_id, node_maps, dry_run: self.patched.append(node_maps)
        )

    def _apply(self, payload, detail):
        self.task._soql = lambda query: _stored_rows(detail)
        self.task._apply_context_mapping_updates("11OCTX", payload, False, detail=detail)

    def _sent_rows(self):
        self.assertEqual(len(self.patched), 1)
        return self.patched[0][0]["attributeMappings"]["contextAttributeMappings"]

    def test_patch_reemits_custom_siblings(self):
        detail = _detail([
            _bound(_row("11cPRM1", "11eAttr1", "PartnerDiscount__c"), "PartnerDiscount__c"),
            _bound(_row("11cCENS", "11eAttr2", "ConstraintEngineNodeStatus__c"), "Status__c"),
        ])
        self._apply(_payload("11eAttr3", "RLM_Approval__c"), detail)
        names = {r.get("contextInputAttributeName") for r in self._sent_rows()}
        self.assertEqual(
            names,
            {"RLM_Approval__c", "PartnerDiscount__c", "ConstraintEngineNodeStatus__c"},
        )
        # Siblings are projected to the PATCH-accepted shape.
        for row in self._sent_rows():
            self.assertNotIn("dataType", row)
            self.assertNotIn("contextAttributeName", row)

    def test_traversal_sibling_keeps_its_second_hop(self):
        row = _row("11cTRV", "11eAttr2", "OpportunityName__c")
        row["contextAttrHydrationDetailList"] = [{
            "contextAttrHydrationDetailId": "11P1", "sObjectDomain": "Quote",
            "queryAttribute": "OpportunityId",
            "childDetails": [{
                "contextAttrHydrationDetailId": "11P2", "sObjectDomain": "Opportunity",
                "queryAttribute": "Name", "childDetails": [],
            }],
        }]
        self._apply(_payload("11eAttr3", "RLM_Approval__c"), _detail([row]))
        sent = next(r for r in self._sent_rows() if r["contextAttributeId"] == "11eAttr2")
        self.assertEqual(sent["hydrationDetails"], {"contextAttrHydrationDetails": [{
            "sObjectDomain": "Quote", "queryAttribute": "OpportunityId",
            "childDetails": {"contextAttrHydrationDetails": [
                {"sObjectDomain": "Opportunity", "queryAttribute": "Name"}]},
        }]})

    def test_reemitted_row_is_not_duplicated(self):
        detail = _detail([_bound(_row("11cAPR", "11eAttr3", "RLM_Approval__c"), "Approval__c")])
        payload = _payload("11eAttr3", "RLM_Approval__c")
        row = payload["contextMappings"][0]["contextNodeMappings"][0]["attributeMappings"][0]
        row["hydrationDetails"] = {
            "contextAttrHydrationDetails": [{"sObjectDomain": "QuoteLineItem", "queryAttribute": "Approval__c"}]}
        row["contextAttributeMappingId"] = "11cAPR"
        self._apply(payload, detail)
        self.assertEqual(len(self._sent_rows()), 1)

    def test_inherited_siblings_are_not_reemitted(self):
        detail = _detail([
            _bound(_row("11cSTD", "11eAttr9", "ListPrice",
                        base_reference="SalesTransactionContext__stdctx/x"), "ListPrice"),
        ])
        self._apply(_payload("11eAttr3", "RLM_Approval__c"), detail)
        names = [r.get("contextInputAttributeName") for r in self._sent_rows()]
        self.assertEqual(names, ["RLM_Approval__c"])


class TraversalHydrationRerunTest(unittest.TestCase):
    """A second apply of a traversal rule finds the hydration that exists.

    A SOQL list of ContextAttrHydrationDetail returns no rows even when hydration
    exists, so the fake org below returns none for it, only as child records.
    """

    RULE = {
        "mappingName": "QuoteEntitiesMapping", "contextNode": "SalesTransactionItem",
        "contextAttribute": "OpportunityName__c", "sObject": "Quote",
        "sObjectField": "OpportunityId", "childSObject": "Opportunity",
        "childSObjectField": "Name",
    }

    def setUp(self):
        self.task = ManageContextDefinition.__new__(ManageContextDefinition)
        self.task.logger = logging.getLogger("test")
        self.posts = []
        self.task._build_url_and_headers = lambda path: (path, {})
        self.task._make_request = self._request

    def _request(self, method, url, headers=None, json=None, params=None, dry_run=False):
        if method == "get":
            query = params["q"]
            if "ContextAttrHydrationDetails" in query:
                return {"records": _stored_rows(self.detail)}
            # Only this node mapping has the row; an unscoped query finds it too.
            other_node = "ContextNodeMappingId=" in query and NM_ID not in query
            found = "FROM ContextAttributeMapping" in query and not other_node
            return {"records": [{"Id": "11cTRV"}] if found else []}
        self.posts.append((url, json))
        return {"id": f"new{len(self.posts)}"}

    def _run(self, hydration):
        row = _row("11cTRV", "11eAttr2", "OpportunityName__c")
        row["contextAttrHydrationDetailList"] = hydration
        self.detail = _detail([row])
        self.task._apply_traversal_hydration([self.RULE], self.detail, False)

    @staticmethod
    def _first_hop(child_details):
        return {"contextAttrHydrationDetailId": "11P1", "sObjectDomain": "Quote",
                "queryAttribute": "OpportunityId", "childDetails": child_details}

    def test_both_hops_present_is_a_no_op(self):
        self._run([self._first_hop([{
            "contextAttrHydrationDetailId": "11P2", "sObjectDomain": "Opportunity",
            "queryAttribute": "Name", "childDetails": []}])])
        self.assertEqual(self.posts, [])

    def test_missing_second_hop_is_added_to_the_existing_first(self):
        self._run([self._first_hop([])])
        self.assertEqual(self.posts, [("sobjects/ContextAttrHydrationDetail", {
            "ContextAttributeMappingId": "11cTRV", "ObjectName": "Opportunity",
            "QueryAttribute": "Name", "ParentHydrationDetailId": "11P1"})])

    def test_a_different_binding_is_left_alone_with_a_warning(self):
        hop = dict(self._first_hop([]), queryAttribute="Description")
        with self.assertLogs("test", "WARNING") as logs:
            self._run([hop])
        self.assertEqual(self.posts, [])
        self.assertIn("Quote.Description", logs.output[0])
        self.assertIn("Quote.OpportunityId -> Opportunity.Name", logs.output[0])

    def test_same_attribute_on_another_mapping_gets_its_own_binding(self):
        # The row found for one mapping must not answer for another: the Order
        # rule would be skipped as "already exists" and stay unbound.
        row = _row("11cTRV", "11eAttr2", "OpportunityName__c")
        row["contextAttrHydrationDetailList"] = [self._first_hop([{
            "contextAttrHydrationDetailId": "11P2", "sObjectDomain": "Opportunity",
            "queryAttribute": "Name", "childDetails": []}])]
        detail = _detail([row])
        detail["contextDefinitionVersionList"][0]["contextMappings"].append({
            "contextMappingId": "11jMAP000000002", "name": "OrderEntitiesMapping",
            "contextNodeMappings": [{"contextNodeMappingId": "11bNM0000000002",
                                     "contextNodeName": "SalesTransactionItem",
                                     "attributeMappings": []}]})
        rule = dict(self.RULE, mappingName="OrderEntitiesMapping")
        self.detail = detail
        self.task._apply_traversal_hydration([rule], detail, False)
        self.assertEqual(len(self.posts), 3)
        self.assertEqual(self.posts[0], ("sobjects/ContextAttributeMapping", {
            "ContextNodeMappingId": "11bNM0000000002", "ContextAttributeId": "11eAttr2",
            "ContextInputAttributeName": "OpportunityName__c"}))

    def test_a_binding_with_a_second_entry_or_child_is_not_the_rules_binding(self):
        name = {"contextAttrHydrationDetailId": "11P2", "sObjectDomain": "Opportunity",
                "queryAttribute": "Name", "childDetails": []}
        stage = dict(name, contextAttrHydrationDetailId="11P3", queryAttribute="StageName")
        for extra, hydration in (
                ("Opportunity.StageName", [self._first_hop([name, stage])]),
                ("Quote.Status", [self._first_hop([name]), dict(
                    self._first_hop([]), queryAttribute="Status")])):
            with self.subTest(extra=extra), self.assertLogs("test", "WARNING") as logs:
                self._run(hydration)
                self.assertIn(extra, logs.output[0])
        self.assertEqual(self.posts, [])

    def test_no_hydration_creates_both_hops(self):
        self._run([])
        self.assertEqual([body["ObjectName"] for _, body in self.posts],
                         ["Quote", "Opportunity"])
        self.assertEqual(self.posts[1][1]["ParentHydrationDetailId"], "new1")


class NewNodeMappingTraversalTest(unittest.TestCase):
    """A traversal rule can be the only rule for a node mapping that does not exist yet.

    The node-mapping write creates it, with the attribute mapped but not bound; the traversal
    step must follow in the same run.
    """

    def _writes(self, run):
        task = ManageContextDefinition.__new__(ManageContextDefinition)
        task.logger = logging.getLogger("test")
        task.options = {"context_definition_id": "11OCTX"}
        rule = dict(TraversalHydrationRerunTest.RULE)
        before = _detail([])
        before["contextDefinitionVersionList"][0]["contextMappings"][0]["contextNodeMappings"] = []
        before["contextDefinitionVersionList"][0]["contextNodes"] = [{
            "name": rule["contextNode"], "contextNodeId": "11oN", "attributes": [
                {"name": rule["contextAttribute"], "contextAttributeId": "11eAttr2"}]}]
        after = _detail([_row("11cTRV", "11eAttr2", rule["contextAttribute"])])
        state = {"detail": before}
        writes = []

        def request(method, url, headers=None, json=None, params=None, dry_run=False):
            if method == "get":
                if "ContextAttrHydrationDetails" in params["q"]:
                    return {"records": _stored_rows(state["detail"])}
                bound = state["detail"] is after
                return {"records": [{"Id": "11cTRV"}] if bound else []}
            writes.append((url, json))
            if url.endswith("context-node-mappings"):
                state["detail"] = after
            elif url.endswith("ContextAttrHydrationDetail"):
                row = after["contextDefinitionVersionList"][0]["contextMappings"][0][
                    "contextNodeMappings"][0]["attributeMappings"][0]
                row.setdefault("contextAttrHydrationDetailList", []).append({
                    "contextAttrHydrationDetailId": f"new{len(writes)}", "sObjectDomain": json["ObjectName"],
                    "queryAttribute": json["QueryAttribute"], "childDetails": []})
            return {"id": f"new{len(writes)}"}

        task._build_url_and_headers = lambda path: (path, {})
        task._make_request = request
        task._fetch_context_definition = lambda cid: state["detail"]
        run(task, {"mappingRules": [rule]})
        self.assertIs(state["detail"], after)
        return [(body["ObjectName"], body["QueryAttribute"]) for url, body in writes
                if url == "sobjects/ContextAttrHydrationDetail"]

    def test_a_created_definition_gets_both_hops(self):
        hops = self._writes(lambda task, plan: task._run_create_flow(
            "11OCTX", "Ctx", plan, dry_run=False, activate=False, verify=False))
        self.assertEqual(hops, [("Quote", "OpportunityId"), ("Opportunity", "Name")])

    def test_an_existing_definition_gets_both_hops(self):
        hops = self._writes(lambda task, plan: task._run_plan_for_context(plan))
        self.assertEqual(hops, [("Quote", "OpportunityId"), ("Opportunity", "Name")])


    def test_a_dry_run_says_that_a_real_run_can_bind_it(self):
        plan = {"mappingRules": [{
            "mappingName": "New", "contextNode": "Quote", "contextAttribute": "Trav", "sObject": "Quote",
            "sObjectField": "OpportunityId", "childSObject": "Opportunity", "childSObjectField": "Name"}]}
        with self.assertLogs("test.refused", "WARNING") as logs:
            _run_task(plan, _FakeOrg(), context_definition_id="11OCTX", dry_run=True)
        self.assertRegex("\n".join(logs.output), "Trav.*real run")


class UnboundRuleTest(unittest.TestCase):
    """A rule that names no field maps the attribute; it says nothing about an existing binding.

    The platform clears the binding of a row re-sent without hydration (measured on 264,
    API v68.0, 2026-12-24).
    """

    RULE = {"mappingName": "QuoteEntitiesMapping", "contextNode": "SalesTransactionItem",
            "contextAttribute": "Total__c", "sObject": "QuoteLineItem"}

    def setUp(self):
        self.task = ManageContextDefinition.__new__(ManageContextDefinition)
        self.task.logger = logging.getLogger("test")
        self.row = _row("11cTOT", "11eTot", "Total__c")
        self.row["contextAttrHydrationDetailList"] = [
            {"contextAttrHydrationDetailId": "11P1", "sObjectDomain": "QuoteLineItem",
             "queryAttribute": "TotalPrice", "childDetails": []}]
        self.detail = _detail([self.row, dict(_row("11cQty", "11eQty", "Quantity__c"))])
        node_map = self.detail["contextDefinitionVersionList"][0]["contextMappings"][0]["contextNodeMappings"][0]
        node_map["contextNodeId"] = "11oI"

    def test_a_mapped_attribute_is_not_sent_again(self):
        self.assertIsNone(self.task._translate_mapping_rules([self.RULE], self.detail))

    def test_a_traversal_rule_does_not_send_a_mapped_attribute_unbound(self):
        # The create flow translates traversal rules too, and the traversal step binds them.
        rule = dict(self.RULE, sObjectField="Product2Id", childSObject="Product2", childSObjectField="Name")
        self.assertIsNone(self.task._translate_mapping_rules([rule], self.detail))

    def test_the_binding_survives_a_patch_for_another_attribute(self):
        other = dict(self.RULE, contextAttribute="Quantity__c", sObjectField="Quantity")
        payload = self.task._translate_mapping_rules([self.RULE, other], self.detail)
        patched = []
        self.task._patch_context_node_mappings = lambda mapping_id, maps, dry_run: patched.extend(maps)
        self.task._soql = lambda query: _stored_rows(self.detail)
        self.task._apply_context_mapping_updates("11OCTX", payload, False, detail=self.detail)
        rows = {r["contextInputAttributeName"]: r
                for r in patched[0]["attributeMappings"]["contextAttributeMappings"]}
        self.assertEqual(rows["Total__c"].get("hydrationDetails"), {"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "TotalPrice"}]})

    def test_an_attribute_that_is_not_mapped_yet_is_mapped(self):
        # Shipped plans rely on it (an Order mapping with no field to read).
        node_map = self.detail["contextDefinitionVersionList"][0]["contextMappings"][0]["contextNodeMappings"][0]
        node_map["attributeMappings"] = []
        self.detail["contextDefinitionVersionList"][0]["contextNodes"] = [
            {"name": "SalesTransactionItem", "contextNodeId": "11oI",
             "attributes": [{"name": "Total__c", "contextAttributeId": "11eTot"}]}]
        payload = self.task._translate_mapping_rules([self.RULE], self.detail)
        sent = payload["contextMappings"][0]["contextNodeMappings"]["contextNodeMappings"][0]
        self.assertEqual(sent["attributeMappings"]["contextAttributeMappings"],
                         [{"contextAttributeId": "11eTot", "contextInputAttributeName": "Total__c"}])


class FlowSnapshotTest(unittest.TestCase):
    """What the additive and create flows hand to the merge."""

    def setUp(self):
        self.task = ManageContextDefinition.__new__(ManageContextDefinition)
        self.task.logger = logging.getLogger("test")
        self.task._check_stored = lambda *a: None  # the snapshots below are only a version number

    def _snapshot_given_to_later_updates(self, run):
        # The merge re-sends siblings from the snapshot it is given. One taken
        # before the traversal step has the row without its hydration, and a row
        # re-sent without hydration loses it.
        self.task.options = {"context_definition_id": "11OCTX"}
        self.task._translate_mapping_rules = lambda *a, **k: None
        self.task._validate_plan = lambda *a: None
        state = {"version": 0}
        self.task._fetch_context_definition = lambda cid: dict(state)
        self.task._apply_traversal_hydration = (
            lambda rules, detail, dry_run: state.update(version=1))
        self.task._resolve_context_mapping_ids = lambda detail, payload: payload
        seen = []
        self.task._apply_context_mapping_updates = (
            lambda cid, payload, dry_run, detail=None: seen.append(detail["version"]))
        run({"mappingRules": [TraversalHydrationRerunTest.RULE],
             "contextMappingUpdates": {"contextMappings": []}})
        return seen

    def test_additive_traversal_step_uses_a_snapshot_from_after_the_patch(self):
        # The PATCH re-sends a half-bound sibling, which replaces its first hop;
        # the second hop must hang off the new one, not the one read before.
        self.task.options = {"context_definition_id": "11OCTX"}
        self.task._validate_plan = lambda *a: None
        state = {"version": 0}
        self.task._fetch_context_definition = lambda cid: dict(state)
        self.task._translate_mapping_rules = lambda *a, **k: {"contextMappings": []}
        self.task._resolve_context_mapping_ids = lambda detail, payload: payload
        self.task._apply_context_mapping_updates = (
            lambda *a, **k: state.update(version=1))
        seen = []
        self.task._apply_traversal_hydration = (
            lambda rules, detail, dry_run: seen.append(detail["version"]))
        traversal = TraversalHydrationRerunTest.RULE
        plain = {k: v for k, v in traversal.items() if not k.startswith("child")}
        self.task._run_plan_for_context({"mappingRules": [plain, traversal]})
        self.assertEqual(seen, [1])

    def test_additive_flow_uses_a_fresh_snapshot(self):
        self.assertEqual(
            self._snapshot_given_to_later_updates(self.task._run_plan_for_context), [1])

    def test_create_flow_uses_a_fresh_snapshot(self):
        self.assertEqual(self._snapshot_given_to_later_updates(
            lambda plan: self.task._run_create_flow(
                "11OCTX", "Ctx", plan, dry_run=False, activate=False, verify=False)), [1])


class _Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self.ok = status < 400
        self.text = "" if body is None else json.dumps(body)

    def json(self):
        return json.loads(self.text)


ERRORS = [{"errorCode": "RECORD_UPDATE_FAILED", "message": "Cannot modify an active context definition"}]
REFUSALS = {
    "an HTTP error": lambda: _Response(ERRORS, 400),
    "an error list in a 200 body": lambda: _Response(ERRORS),
    "isSuccess false in a 200 body": lambda: _Response({"isSuccess": False}),
    "success false in a 200 body": lambda: _Response({"success": False, "errors": ERRORS}),
    "a failed entry in a 200 list": lambda: _Response([{"isSuccess": True}, {"isSuccess": False}]),
}


class _FakeOrg:
    """Answers the task's HTTP requests, and refuses the one at index ``refuse_at``.

    It stores what is written, which the task reads back at the end.
    """

    def __init__(self, refuse_at=None, refusal=None, active=True, known=True):
        self.refuse_at, self.refusal, self.active, self.known = refuse_at, refusal, active, known
        self.calls = []
        self.context_rows = []  # what the CONTEXT rule's write maps
        self.nodes, self.attributes, self.tags, self.shells, self.definition = [], [], [], [], None
        self.rows = {"Total": _row("11cTotal", "11eTotal", "Total")}

    def request(self, method, url, **kwargs):
        path = url.split("/v68.0/")[1]
        self.calls.append((method, path))
        if len(self.calls) - 1 == self.refuse_at:
            return self.refusal()
        if path.endswith("/context-transformations"):  # what an org answers for a definition without links
            return _Response({"contextDefinitionTransformations": [], "isSuccess": False})
        if method == "get":
            if path == "query":
                query = kwargs["params"]["q"]
                if "FROM ContextNodeMapping " in query:
                    return _Response({"records": [{"Id": "11bC", "MappedContextDefinition": self.definition}]})
                return _Response({"records": _stored_rows(self.detail())
                                  if "ContextAttrHydrationDetails" in query else []})
            if path == "connect/context-definitions":
                return _Response({"contextDefinitionList": [], "isSuccess": True})
            if not self.known or path.endswith("dry-run-id"):
                return _Response({"contextDefinitionVersionList": [], "isSuccess": False,
                                  "contextDefinitionId": path.rpartition("/")[2]})
            return _Response(self.detail())
        new_id = f"new{len(self.calls)}"
        self.store(method, path, kwargs["json"], new_id)
        if path == "connect/context-definitions/11OCTX" and method == "patch":
            self.active = kwargs["json"]["isActive"] == "true"
        if path == "connect/context-mappings/11jC/context-node-mappings":
            self.context_rows = [{**_row("11cCtx", "11eCtx", "Ctx"),
                                  "contextAttrContextHydrationDetailList": [{"queryAttribute": "11eTotal"}]}]
        if path.startswith("sobjects/"):
            if method == "patch":
                return _Response(None, 204)
            return _Response({"id": new_id, "success": True, "errors": []}, 201)
        return _Response({"isSuccess": True, "contextDefinitionId": "11OCTX"})

    def store(self, method, path, body, new_id):
        kind = path.rpartition("/")[2]
        if kind == "context-nodes":
            self.nodes += [n["name"] for n in body["contextNodes"]]
        elif kind == "context-attributes":
            self.attributes += [a["name"] for a in body["contextAttributes"]]
        elif kind == "context-tags":
            self.tags += [t for t in body["contextTags"] if t.get("contextNodeId")]
        elif kind == "context-mappings" and method == "post":
            self.shells += [m["name"] for m in body["contextMappings"]]
        elif path == "connect/context-mappings/11jM/context-node-mappings":
            for sent in body["contextNodeMappings"][0]["attributeMappings"]["contextAttributeMappings"]:
                name = sent["contextInputAttributeName"]
                self.rows[name] = _row(f"11c{name}", sent["contextAttributeId"], name)
                for hop in (sent.get("hydrationDetails") or {}).get("contextAttrHydrationDetails", []):
                    self.rows[name] = _bound(self.rows[name], hop["queryAttribute"])
        elif kind == "ContextAttributeMapping":
            name = body["ContextInputAttributeName"]
            self.rows[name] = _row(new_id, body["ContextAttributeId"], name)
        elif kind == "ContextAttrHydrationDetail":
            row = next(r for r in self.rows.values() if r["contextAttributeMappingId"] == body["ContextAttributeMappingId"])
            hop = {"contextAttrHydrationDetailId": new_id, "sObjectDomain": body["ObjectName"],
                   "queryAttribute": body["QueryAttribute"], "childDetails": []}
            hops = row.setdefault("contextAttrHydrationDetailList", [])
            (hops[0]["childDetails"] if body.get("ParentHydrationDetailId") else hops).append(hop)
        elif path == "sobjects/ContextNodeMapping/11bC":
            self.definition = body["MappedContextDefinition"]

    def detail(self):
        def attrs(*names):
            return [{"name": n, "contextAttributeId": f"11e{n}", "isTransient": False} for n in names]

        return {
            "isSuccess": True, "contextDefinitionId": "11OCTX", "isActive": self.active,
            "contextDefinitionVersionList": [{
                "contextNodes": [
                    {"name": "Quote", "contextNodeId": "11oQ", "tags": self.tags,
                     "attributes": attrs("Plain", "Trav", "Ctx", "Total", *self.attributes),
                     "childNodes": [{"name": n, "contextNodeId": f"11o{n}"} for n in self.nodes]}],
                "contextMappings": [
                    {"name": "M", "contextMappingId": "11jM", "contextNodeMappings": [
                        {"contextNodeMappingId": NM_ID, "contextNodeName": "Quote",
                         "contextNodeId": "11oQ", "sObjectName": "Quote",
                         "attributeMappings": list(self.rows.values())}]},
                    {"name": "C", "contextMappingId": "11jC", "contextNodeMappings": [
                        {"contextNodeMappingId": "11bC", "contextNodeName": "Quote",
                         "contextNodeId": "11oQ", "attributeMappings": self.context_rows}]},
                    *({"name": n, "contextMappingId": f"11j{n}", "contextNodeMappings": []} for n in self.shells),
                ]}],
        }


# Every kind of request the additive flow sends, except the POST that creates a node mapping
# (NewNodeMappingTraversalTest). The create flow has its own POST for the definition (LookupByNameTest).
FULL_PLAN = {
    "contextNodeDefinitions": [{"name": "Line", "parentNodeName": "Quote"}],
    "contextMappings": {"contextMappings": [{"name": "New"}]},
    "contextAttributesByName": [
        {"nodeName": "Quote", "name": "Added"},
        {"nodeName": "Quote", "name": "Total", "isTransient": True}],
    "mappingRules": [
        {"mappingName": "M", "contextNode": "Quote", "contextAttribute": "Plain",
         "sObject": "Quote", "sObjectField": "Name"},
        {"mappingName": "M", "contextNode": "Quote", "contextAttribute": "Trav",
         "sObject": "Quote", "sObjectField": "OpportunityId",
         "childSObject": "Opportunity", "childSObjectField": "Name"},
        {"mappingName": "C", "contextNode": "Quote", "contextAttribute": "Ctx",
         "mappingType": "CONTEXT", "sourceContextNode": "Quote", "sourceContextAttribute": "Total"}],
    "contextMappingUpdates": {"contextMappings": [{"name": "M", "description": "x"}]},
    "contextNodes": {"contextNodes": [{"name": "Other"}]},
    "contextTagsByName": [{"name": "T", "nodeName": "Quote"}],
    "contextTags": {"contextTags": [{"name": "U"}]},
    "deactivateBefore": True,
    "activate": True,
}


def _run_task(plan, org, **options):
    """Run the task against ``org`` through its real request path; return its log messages."""
    task = ManageContextDefinition.__new__(ManageContextDefinition)
    task.logger = logging.getLogger("test.refused")
    task.instance_url, task.access_token, task.api_version = "https://x", "t", "68.0"
    task._prep_runtime = lambda: None
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "plan.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(plan, handle)
        task.options = {"plan_file": path, **options}
        with mock.patch("tasks.rlm_context_service.requests.request", org.request):
            task._run_task()


class ActivationSkippedTest(unittest.TestCase):
    """The task option wins over the plan's ``activate``; the log says so when that leaves activation out."""

    def test_the_log_says_when_the_option_overrides_the_plan(self):
        for wanted, option, said in ((True, False, True), (True, "false", True), (True, None, False),
                                     (1, False, True), ("yes", False, True),
                                     (False, False, False), (True, True, False)):
            with self.subTest(plan=wanted, option=option):
                org = _FakeOrg()
                with self.assertLogs("test.refused", "INFO") as logs:
                    logging.getLogger("test.refused").info("start")
                    _run_task({**FULL_PLAN, "activate": wanted}, org, context_definition_id="11OCTX", activate=option)
                lines = [line for line in logs.output if "Activation skipped" in line]
                self.assertEqual(len(lines), int(said), logs.output)
                if said:
                    self.assertIn("task option activate: false", lines[0])


class RefusedRequestTest(unittest.TestCase):
    """A request the platform refuses fails the task: a build step must not pass with nothing applied."""

    def test_an_accepted_plan_passes_and_sends_every_kind_of_write(self):
        org = _FakeOrg()
        _run_task(FULL_PLAN, org, context_definition_id="11OCTX")
        writes = [call for call in org.calls if call[0] != "get"]
        self.assertEqual(writes, [
            ("patch", "connect/context-definitions/11OCTX"),
            ("post", "connect/context-definitions/11OCTX/context-nodes"),
            ("post", "connect/context-definitions/11OCTX/context-mappings"),
            ("post", "connect/context-nodes/11oQ/context-attributes"),
            ("patch", "sobjects/ContextAttribute/11eTotal"),
            ("patch", "connect/context-mappings/11jM/context-node-mappings"),
            ("post", "sobjects/ContextAttributeMapping"),
            ("post", "sobjects/ContextAttrHydrationDetail"),
            ("post", "sobjects/ContextAttrHydrationDetail"),
            ("patch", "connect/context-mappings/11jC/context-node-mappings"),
            ("patch", "sobjects/ContextNodeMapping/11bC"),
            ("post", "connect/context-definitions/11OCTX/context-nodes"),
            ("patch", "connect/context-definitions/11OCTX/context-mappings"),
            ("post", "connect/context-definitions/11OCTX/context-tags"),
            ("post", "connect/context-definitions/11OCTX/context-tags"),
            ("patch", "connect/context-definitions/11OCTX"),
        ])

    def test_each_request_refused_in_turn_fails_the_task(self):
        accepted = _FakeOrg()
        _run_task(FULL_PLAN, accepted, context_definition_id="11OCTX")
        for index, (method, path) in enumerate(accepted.calls):
            for shape, refusal in REFUSALS.items():
                with self.subTest(request=f"{method} {path}", index=index, shape=shape):
                    org = _FakeOrg(refuse_at=index, refusal=refusal)
                    with self.assertRaises(CumulusCIException) as raised:
                        _run_task(FULL_PLAN, org, context_definition_id="11OCTX")
                    self.assertIn(f"{method.upper()} ", str(raised.exception))
                    self.assertIn(path, str(raised.exception))
                    self.assertEqual(len(org.calls), index + 1, "the task went on after the refusal")

    def test_a_traversal_write_that_returns_no_id_fails_the_task(self):
        accepted = _FakeOrg()
        _run_task(FULL_PLAN, accepted, context_definition_id="11OCTX")
        steps = [i for i, (method, path) in enumerate(accepted.calls)
                 if method == "post" and path.startswith("sobjects/")]
        self.assertEqual(len(steps), 3)
        for index in steps:
            with self.subTest(index=index):
                org = _FakeOrg(refuse_at=index, refusal=lambda: _Response({}))
                with self.assertRaisesRegex(CumulusCIException, "(?s)Trav.*deactivated 11OCTX and"):
                    _run_task(FULL_PLAN, org, context_definition_id="11OCTX")

    def test_a_refusal_after_deactivating_says_the_definition_is_inactive(self):
        org = _FakeOrg(refuse_at=6, refusal=REFUSALS["an HTTP error"])
        with self.assertRaisesRegex(CumulusCIException, "deactivated 11OCTX and has not"):
            _run_task(FULL_PLAN, org, context_definition_id="11OCTX")
        self.assertFalse(org.active)
        org = _FakeOrg(refuse_at=6, refusal=REFUSALS["an HTTP error"])
        with self.assertRaises(CumulusCIException) as raised:
            _run_task({**FULL_PLAN, "deactivateBefore": False}, org, context_definition_id="11OCTX")
        self.assertNotIn("deactivated", str(raised.exception))

    def test_a_lost_connection_says_that_the_definition_is_inactive(self):
        def lost():
            raise requests.ConnectionError("reset")

        org = _FakeOrg(refuse_at=6, refusal=lost)
        with self.assertRaisesRegex(CumulusCIException, "(?s)GET .*reset.*deactivated 11OCTX and"):
            _run_task(FULL_PLAN, org, context_definition_id="11OCTX")

    def test_an_answer_that_is_not_json_names_the_request_and_the_inactive_definition(self):
        def page():
            response = requests.Response()
            response.status_code, response._content = 200, b"<html>maintenance</html>"
            return response

        org = _FakeOrg(refuse_at=6, refusal=page)
        with self.assertRaisesRegex(
                CumulusCIException, "(?s)GET .*11OCTX.*HTTP 200.*maintenance.*deactivated 11OCTX and"):
            _run_task(FULL_PLAN, org, context_definition_id="11OCTX")

    def test_a_refusal_names_every_definition_the_run_left_inactive(self):
        contexts = [{"contextDefinitionId": f"11OCTX{n}", "deactivateBefore": True} for n in "AB"]
        contexts[1]["contextTags"] = {"contextTags": [{"name": "U"}]}
        calls = _FakeOrg()
        _run_task({"contexts": contexts}, calls)
        tag = next(i for i, call in enumerate(calls.calls) if call[1].endswith("context-tags"))
        with self.assertRaisesRegex(CumulusCIException, "deactivated 11OCTXA, 11OCTXB and"):
            _run_task({"contexts": contexts}, _FakeOrg(refuse_at=tag, refusal=REFUSALS["an HTTP error"]))


class IncompleteRuleTest(unittest.TestCase):
    """A rule the offline validator rejects is refused before the first request, not part-way or silently."""

    TRAV = {"mappingName": "M", "contextNode": "Quote", "contextAttribute": "Trav",
            "sObject": "Quote", "sObjectField": "OpportunityId",
            "childSObject": "Opportunity", "childSObjectField": "Name"}
    PLAIN = {k: v for k, v in TRAV.items() if not k.startswith("child")}

    def _refused(self, rule, names, **options):
        org = _FakeOrg()
        with self.assertRaisesRegex(TaskOptionsError, f"mappingRules.0.*{names}"):
            _run_task({"mappingRules": [rule], "deactivateBefore": True}, org,
                      context_definition_id="11OCTX", **options)
        self.assertEqual(org.calls, [])

    def test_a_traversal_rule_missing_a_part_is_refused(self):
        for key in ("sObject", "sObjectField", "childSObject", "childSObjectField"):
            with self.subTest(missing=key):
                self._refused({k: v for k, v in self.TRAV.items() if k != key}, key)

    def test_a_field_without_its_object_is_refused(self):
        self._refused({k: v for k, v in self.PLAIN.items() if k != "sObject"}, "sObject")

    def test_a_rule_that_does_not_say_what_it_maps_is_refused(self):
        for key in ("mappingName", "contextNode", "contextAttribute"):
            with self.subTest(missing=key):
                self._refused({k: v for k, v in self.PLAIN.items() if k != key}, key)

    def test_an_unknown_mapping_type_is_refused(self):
        self._refused(dict(self.PLAIN, mappingType="SOBJET"), "SOBJET")

    def test_a_context_rule_without_its_source_is_refused(self):
        rule = {"mappingName": "C", "contextNode": "Quote", "contextAttribute": "Ctx", "mappingType": "CONTEXT",
                "sourceContextNode": "Quote", "sourceContextAttribute": "Total"}
        for key in ("sourceContextNode", "sourceContextAttribute"):
            with self.subTest(missing=key):
                self._refused({k: v for k, v in rule.items() if k != key}, key)

    def test_validate_only_refuses_it_too(self):
        self._refused({k: v for k, v in self.PLAIN.items() if k != "sObject"}, "sObject", validate_only=True)

    def test_every_context_of_a_manifest_is_checked_before_the_first_is_applied(self):
        bad = {k: v for k, v in self.PLAIN.items() if k != "sObject"}
        org = _FakeOrg()
        with self.assertRaises(TaskOptionsError):
            _run_task({"contexts": [
                {"contextDefinitionId": "11OCTX", "contextTags": {"contextTags": [{"name": "U"}]}},
                {"contextDefinitionId": "11OCTX", "mappingRules": [bad]}]}, org)
        self.assertEqual(org.calls, [])

    def test_rules_that_are_not_applied_are_not_checked(self):
        rule = {k: v for k, v in self.PLAIN.items() if k != "sObject"}
        _run_task({"mappingRules": [rule]}, _FakeOrg(), context_definition_id="11OCTX", translate_plan=False)

    def test_a_rule_without_a_field_is_accepted(self):
        rule = {k: v for k, v in self.PLAIN.items() if k != "sObjectField"}
        _run_task({"mappingRules": [rule]}, _FakeOrg(), context_definition_id="11OCTX")


class LookupByNameTest(unittest.TestCase):
    """Looking a definition up by name: "no such definition" is an answer, not a refusal."""

    PLAN = {"developerName": "Ctx", "create": True,
            "contextMappings": {"contextMappings": [{"name": "M"}]}}

    def test_an_unknown_name_is_created(self):
        org = _FakeOrg(known=False)
        with mock.patch.object(ManageContextDefinition, "_run_create_flow"):
            _run_task(self.PLAN, org)
        self.assertIn(("post", "connect/context-definitions"), org.calls)

    def test_a_dry_run_create_still_passes(self):
        org = _FakeOrg(known=False)
        _run_task(self.PLAN, org, dry_run=True)
        self.assertEqual([call for call in org.calls if call[0] != "get"], [])

    def test_a_failed_lookup_by_name_is_not_read_as_no_such_definition(self):
        for status in (401, 403, 500):
            for options in ({}, {"validate_only": True}):
                with self.subTest(status=status, options=options):
                    org = _FakeOrg(refuse_at=1, refusal=lambda: _Response(ERRORS, status), known=False)
                    with self.assertRaisesRegex(CumulusCIException, f"HTTP {status}"):
                        _run_task(self.PLAN, org, **options)
                    self.assertEqual(len(org.calls), 2)

    def test_a_404_for_the_name_is_no_such_definition(self):
        none = [{"errorCode": "NOT_FOUND", "message": "The requested resource does not exist"}]
        org = _FakeOrg(refuse_at=1, refusal=lambda: _Response(none, 404), known=False)
        with mock.patch.object(ManageContextDefinition, "_run_create_flow"):
            _run_task(self.PLAN, org)
        self.assertIn(("post", "connect/context-definitions"), org.calls)

    def test_a_refused_list_falls_back_to_the_lookup_by_name(self):
        org = _FakeOrg(refuse_at=0, refusal=REFUSALS["an HTTP error"])
        _run_task({"developerName": "Ctx"}, org)
        self.assertEqual(org.calls[1], ("get", "connect/context-definitions/Ctx"))

    def test_a_refused_list_is_not_read_as_no_such_definition(self):
        org = _FakeOrg(refuse_at=0, refusal=REFUSALS["an HTTP error"], known=False)
        with self.assertRaisesRegex(CumulusCIException, "RECORD_UPDATE_FAILED"):
            _run_task(self.PLAN, org)
        self.assertNotIn(("post", "connect/context-definitions"), org.calls)


if __name__ == "__main__":
    unittest.main()
