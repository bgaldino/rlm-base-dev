#!/usr/bin/env python3
"""A context plan apply that fails says what the org is left with, and the same plan can be applied again.

Both apply paths (the CCI task and ``apply_context_plan.py``) create a definition, or add to one, in a fake
org that stores what it is sent. Each request in turn is refused, or gets no answer.

Run: python tests/test_context_apply_failures.py
"""
import contextlib
import io
import json
import logging
import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "context-service", "scripts"))

from tasks.rlm_context_service import ManageContextDefinition  # noqa: E402

from cumulusci.core.exceptions import CumulusCIException  # noqa: E402  (after `tasks`: see that module)

from context_service import _client, _payload  # noqa: E402
from context_service._apply import ContextApplier, _is_the_default_already, verify_plan  # noqa: E402
from context_service._mutate import ContextMutator, MutatePreflightError  # noqa: E402
import apply_context_plan  # noqa: E402

from _harness import guard_org_access  # noqa: E402  (tests/ is on sys.path when run directly)

guard_org_access()

ID = "11OCTX"
ERROR = [{"errorCode": "INVALID_INPUT", "message": "refused here"}]


class Lost(Exception):
    """The request got no answer."""


class Org:
    """One definition, stored as the platform nests it. ``fail_at`` is the index of the write that fails.

    ``how``: "refused" (HTTP 400), "refused in a 200 body", "lost" (stored, but no answer), or an exception.
    """

    def __init__(self, known=True, fail_at=None, how="refused"):
        self.known, self.active, self.fail_at, self.how = known, known, fail_at, how
        self.nodes, self.mappings, self.writes, self.ids = {}, {}, [], 0
        self.timeouts = {}  # the limits that the task sets
        self.lookup = None  # another answer to the lookup by name: (status, body)
        self.listing = None  # another answer to the list of definitions

    def new_id(self, prefix):
        self.ids += 1
        return f"{prefix}{self.ids}"

    # ---- reads ---- #

    def detail(self):
        def node(name):
            n = self.nodes[name]
            return {"name": name, "contextNodeId": n["id"], "tags": [{"name": t} for t in n["tags"]],
                    "attributes": [{"name": a, "contextAttributeId": v["id"], "isTransient": v["transient"],
                                    "attributeTags": [{"name": t} for t in v["tags"]]}
                                   for a, v in n["attributes"].items()],
                    "childNodes": [node(c) for c, v in self.nodes.items() if v["parent"] == n["id"]]}

        return {"isSuccess": True, "contextDefinitionId": ID, "developerName": "Ctx", "isActive": self.active,
                "contextDefinitionVersionList": [{
                    "contextNodes": [node(n) for n, v in self.nodes.items() if not v["parent"]],
                    "contextMappings": [{
                        "name": name, "contextMappingId": m["id"], "isDefault": m["default"], "contextNodeMappings": [{
                            "contextNodeMappingId": nm_id, "contextNodeId": nm["node"], "sObjectName": nm["object"],
                            "contextNodeName": next(n for n, v in self.nodes.items() if v["id"] == nm["node"]),
                            "attributeMappings": [{
                                "contextAttributeMappingId": row_id, "contextAttributeId": row["attribute"],
                                "contextAttributeName": row["name"], "contextInputAttributeName": row["name"],
                                "contextAttrHydrationDetailList": self.chain(row["hops"]),
                                "contextAttrContextHydrationDetailList": row["context"],
                            } for row_id, row in nm["rows"].items()]} for nm_id, nm in m["nodes"].items()]}
                        for name, m in self.mappings.items()]}]}

    def chain(self, hops):
        return [{"contextAttrHydrationDetailId": hops[0][0], "sObjectDomain": hops[0][1],
                 "queryAttribute": hops[0][2], "childDetails": self.chain(hops[1:])}] if hops else []

    def node_mappings(self):
        return {i: nm for m in self.mappings.values() for i, nm in m["nodes"].items()}

    def soql(self, query):
        ids = set(re.findall(r"'([^']+)'", query))
        if "FROM ContextNodeMapping " in query:
            return [{"Id": i, "MappedContextDefinition": nm["definition"]}
                    for i, nm in self.node_mappings().items() if i in ids]
        by_name = "ContextInputAttributeName" in query.partition("WHERE")[2]
        return [{"Id": row_id, "ContextNodeMappingId": nm_id, "ContextInputAttributeName": row["name"],
                 "ContextAttrHydrationDetails": {"records": [
                     {"Id": h[0], "ObjectName": h[1], "QueryAttribute": h[2],
                      "ParentHydrationDetailId": row["hops"][n - 1][0] if n else None}
                     for n, h in enumerate(row["hops"])]}}
                for nm_id, nm in self.node_mappings().items() if nm_id in ids
                for row_id, row in reversed(nm["rows"].items()) if not by_name or row["name"] in ids]  # the newest first

    def get(self, path):
        if path.endswith("/context-transformations"):
            return 200, {"contextDefinitionTransformations": [], "isSuccess": False}
        if path.startswith("connect/context-definitions?") or path == "connect/context-definitions":
            return self.listing or (200, {"contextDefinitionList": [], "isSuccess": True})
        if path == "connect/context-definitions/Ctx" and self.lookup:
            return self.lookup
        if not self.known:
            return 200, {"isSuccess": False, "contextDefinitionId": path.rpartition("/")[2]}
        return 200, self.detail()

    # ---- writes ---- #

    def write(self, method, path, body):
        failing = len(self.writes) == self.fail_at
        self.writes.append((method.upper(), path))
        if failing and isinstance(self.how, BaseException):
            raise self.how
        if failing and self.how == "refused":
            return 400, ERROR
        if failing and isinstance(self.how, tuple):  # the status and the answer; the definition is there afterwards
            self.known = True
            return self.how
        if failing and self.how == "refused in a 200 body":
            return 200, {"isSuccess": False, "message": "refused here"}
        if path == f"connect/context-definitions/{ID}" and body["isActive"] == "true" and not any(
                m["default"] for m in self.mappings.values()):
            return 400, [{"errorCode": "DATA_MAPPING_NOT_FOUND", "message": "no default mapping"}]
        if path.endswith("/ContextAttrHydrationDetail") and any(
                row_id == body["ContextAttributeMappingId"] and row["context"]
                for nm in self.node_mappings().values() for row_id, row in nm["rows"].items()):  # measured on 264
            return 400, [{"errorCode": "INVALID_INPUT", "message": "cannot have both SObject and Context hydration infos"}]
        answer = self.store(method.upper(), path, body)
        if failing:
            raise Lost(path)
        return 200, answer

    def store(self, method, path, body):
        kind = path.rpartition("/")[2]
        if path == "connect/context-definitions":
            self.known, self.active = True, False
            return {"isSuccess": True, "contextDefinitionId": ID}
        if path == f"connect/context-definitions/{ID}":
            self.active = body["isActive"] == "true"
        elif kind == "context-nodes":
            sent, = body["contextNodes"]
            self.nodes[sent["name"]] = {"id": self.new_id("11o"), "parent": sent.get("parentNodeId"),
                                        "tags": [], "attributes": {}}
            return {"isSuccess": True, "contextNodes": [{"contextNodeId": self.nodes[sent["name"]]["id"]}]}
        elif kind == "context-attributes":
            node = next(n for n in self.nodes.values() if n["id"] == path.split("/")[2])
            for a in body["contextAttributes"]:
                node["attributes"][a["name"]] = {"id": self.new_id("11e"), "tags": [], "transient": False}
        elif kind == "context-mappings" and method == "POST":
            for m in body["contextMappings"]:
                self.mappings[m["name"]] = {"id": self.new_id("11j"), "default": False, "nodes": {}}
        elif kind == "context-mappings":
            for m in body["contextMappings"]:
                asked = _payload.as_bool(m.get("isDefault"))
                for stored in self.mappings.values():
                    if stored["id"] == m["contextMappingId"]:
                        stored["description"] = m.get("description", stored.get("description"))
                        stored["default"] = asked  # a PATCH that leaves isDefault out clears it
                    elif asked:
                        stored["default"] = False
        elif kind == "context-tags":
            attributes = {a["id"]: a for n in self.nodes.values() for a in n["attributes"].values()}
            nodes = {n["id"]: n for n in self.nodes.values()}
            for t in body["contextTags"]:
                (attributes.get(t.get("contextAttributeId")) or nodes[t.get("contextNodeId")])["tags"].append(t["name"])
        elif kind == "context-node-mappings":
            return self.store_node_mappings(path.split("/")[2], body["contextNodeMappings"])
        elif path.startswith("sobjects/ContextNodeMapping/"):
            self.node_mappings()[kind]["definition"] = body["MappedContextDefinition"]
        elif path.startswith("sobjects/ContextAttribute/"):
            next(a for n in self.nodes.values() for a in n["attributes"].values()
                 if a["id"] == kind)["transient"] = body["IsTransient"]
        elif kind == "ContextAttributeMapping":
            row_id = self.new_id("11c")
            self.node_mappings()[body["ContextNodeMappingId"]]["rows"][row_id] = {
                "attribute": body["ContextAttributeId"], "name": body["ContextInputAttributeName"],
                "hops": [], "context": []}
            return {"id": row_id, "success": True}
        elif kind == "ContextAttrHydrationDetail":
            row = next(nm["rows"][body["ContextAttributeMappingId"]] for nm in self.node_mappings().values()
                       if body["ContextAttributeMappingId"] in nm["rows"])
            row["hops"].append((self.new_id("11P"), body["ObjectName"], body["QueryAttribute"]))
            return {"id": row["hops"][-1][0], "success": True}
        else:
            raise AssertionError(f"unexpected write {method} {path}")
        return {"isSuccess": True}

    def store_node_mappings(self, mapping_id, sent):
        mapping, answer = next(m for m in self.mappings.values() if m["id"] == mapping_id), []
        for nm in sent:
            nm_id = nm.get("contextNodeMappingId") or self.new_id("11b")
            stored = mapping["nodes"].setdefault(nm_id, {
                "node": nm["contextNodeId"], "object": nm.get("sObjectName"), "definition": None, "rows": {}})
            stored["object"] = nm.get("sObjectName") or stored["object"]
            for row in nm["attributeMappings"]["contextAttributeMappings"]:
                details = row.get("hydrationDetails") or {}
                stored["rows"][row.get("contextAttributeMappingId") or self.new_id("11c")] = {
                    "attribute": row["contextAttributeId"], "name": row["contextInputAttributeName"],
                    "hops": [(self.new_id("11P"), h["sObjectDomain"], h["queryAttribute"])
                             for h in details.get("contextAttrHydrationDetails") or []],
                    "context": details.get("contextAttrContextHydrationDetails") or []}
            answer.append({"contextNodeMappingId": nm_id, "contextNodeId": nm["contextNodeId"]})
        return {"isSuccess": True, "contextNodeMappings": answer}

    def content(self):
        """What is stored, by name and without ids."""
        name = {n["id"]: k for k, n in self.nodes.items()}
        return {
            "active": self.active,
            "nodes": {k: (name.get(n["parent"]), sorted(n["tags"]), {
                a: (v["transient"], sorted(v["tags"])) for a, v in n["attributes"].items()})
                for k, n in self.nodes.items()},
            "mappings": {k: (m["default"], sorted(
                (name[nm["node"]], nm["object"], nm["definition"], sorted(
                    (r["name"], str([h[1:] for h in r["hops"]]), len(r["context"])) for r in nm["rows"].values()))
                for nm in m["nodes"].values())) for k, m in self.mappings.items()}}


# ---- the two paths ---- #

def run_task(org, *plans, dry_run=False):
    """The task's log, and the exception it ended with, or None."""
    def request(method, url, **kwargs):
        path = url.split("/v68.0/")[1]
        org.timeouts.setdefault("read" if method == "get" else "write", set()).add(kwargs["timeout"])
        if path == "query":
            status, body = 200, {"records": org.soql(kwargs["params"]["q"]), "done": True}
        elif method == "get":
            status, body = org.get(path)
        else:
            try:
                status, body = org.write(method, path, kwargs["json"])
            except Lost as lost:
                raise requests.ReadTimeout(f"timed out: {lost}") from lost
        response = requests.Response()
        response.status_code, response._content = status, json.dumps(body).encode()
        return response

    task = ManageContextDefinition.__new__(ManageContextDefinition)
    task.logger, out = logging.getLogger("test.failures"), io.StringIO()
    task.instance_url, task.access_token, task.api_version = "https://x", "t", "68.0"
    task._prep_runtime = lambda: None
    handler = logging.StreamHandler(out)
    task.logger.addHandler(handler)
    task.logger.setLevel(logging.INFO)
    task.logger.propagate = False
    error = None
    try:
        with tempfile.TemporaryDirectory() as tmp, mock.patch("tasks.rlm_context_service.requests.request", request):
            path = os.path.join(tmp, "plan.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"contexts": list(plans)}, handle)
            task.options = {"plan_file": path, "dry_run": dry_run}
            task._run_task()
    except (CumulusCIException, KeyboardInterrupt) as exc:
        error = exc
    finally:
        task.logger.removeHandler(handler)
    return f"{out.getvalue()}\n{error or ''}", error


def run_script(org, *plans, dry_run=False):
    """What the script prints, and the exception or exit code it ended with, or None."""
    def connect(method, path, body=None, **kwargs):
        if path.startswith("query?"):
            return {"records": org.soql(parse_qs(urlparse(path).query)["q"][0]), "done": True}
        if kwargs.get("dry_run") and method != "GET":
            return {}
        try:
            status, answer = org.get(path.lstrip("/")) if method == "GET" else org.write(method, path, body)
        except Lost as lost:
            raise _client.ContextClientError(f"timed out: {lost}") from lost
        if status >= 400:
            raise _client.ContextClientError(f"{method} {path} failed: {answer}",
                                             error_codes=[e["errorCode"] for e in answer if "errorCode" in e],
                                             body=json.dumps(answer))
        return answer

    argv = ["--target-org", "x", "--skip-lint", *(["--dry-run"] if dry_run else [])]
    if any(p.get("deactivateBefore") for p in plans):  # the script does not read it from the plan
        argv.append("--deactivate-before")
    out, error = io.StringIO(), None
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(out), \
            mock.patch.object(_client, "connect_request", connect):
        path = os.path.join(tmp, "plan.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"contexts": list(plans)}, handle)
        try:
            error = apply_context_plan.main([*argv, "--plan-file", path]) or None
        except KeyboardInterrupt as exc:
            error = exc
    return out.getvalue(), error


def on_each_path(cases):
    for name, run in (("task", run_task), ("script", run_script)):
        globals()[f"{cases.__name__}_{name}"] = type(
            f"{cases.__name__}_{name}", (cases, unittest.TestCase), {"apply": staticmethod(run), "__module__": __name__})
    return cases


NEW = {
    "developerName": "Ctx", "create": True, "activate": True,
    "contextMappingUpdates": {"contextMappings": [{"name": "QuoteMap", "isDefault": True}]},
    "contextNodeDefinitions": [{"name": "Quote"}, {"name": "Line", "parentNodeName": "Quote"}],
    "contextMappings": {"contextMappings": [{"name": "QuoteMap"}, {"name": "CtxMap"}]},
    "contextAttributesByName": [
        {"nodeName": "Quote", "name": "Total"}, {"nodeName": "Quote", "name": "Account", "isTransient": True},
        {"nodeName": "Line", "name": "Quantity"}],
    "mappingRules": [
        {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Total",
         "sObject": "Quote", "sObjectField": "TotalPrice"},
        {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Account",
         "sObject": "Quote", "sObjectField": "AccountId", "childSObject": "Account", "childSObjectField": "Name"},
        {"mappingName": "QuoteMap", "contextNode": "Line", "contextAttribute": "Quantity",
         "sObject": "QuoteLineItem", "sObjectField": "Quantity"},
        {"mappingName": "CtxMap", "contextNode": "Line", "contextAttribute": "Quantity", "mappingType": "CONTEXT",
         "sourceContextNode": "Quote", "sourceContextAttribute": "Total"}],
    "contextTagsByName": [{"nodeName": "Quote", "name": "QuoteTag"},
                          {"nodeName": "Line", "attributeName": "Quantity", "name": "QuantityTag"}],
}
MORE = {**{k: v for k, v in NEW.items() if k != "create"}, "deactivateBefore": True}


class TimeoutTest(unittest.TestCase):
    def test_the_task_waits_longer_for_a_write_than_for_a_read(self):
        org = Org(known=False)
        self.assertIsNone(run_task(org, NEW)[1])
        self.assertEqual(org.timeouts, {"read": {30}, "write": {600}})


@on_each_path
class CreateFlowTest:
    def created(self):
        org = Org(known=False)
        log, error = self.apply(org, NEW)
        self.assertIsNone(error, log)
        return org

    def test_a_child_that_the_plan_names_before_its_parent_is_stored_under_it(self):
        org = Org(known=False)
        log, error = self.apply(org, {**NEW, "contextNodeDefinitions": NEW["contextNodeDefinitions"][::-1]})
        self.assertIsNone(error, log)
        self.assertEqual(org.content()["nodes"]["Line"][0], "Quote")

    def test_a_parent_that_does_not_exist_fails_the_run(self):
        org = self.created()
        log, error = self.apply(org, {
            "developerName": "Ctx", "contextNodeDefinitions": [{"name": "Third", "parentNodeName": "Mistyped"}]})
        self.assertIsNotNone(error)
        self.assertIn("neither in the definition nor in the plan: Third under Mistyped", log)
        self.assertNotIn("Third", org.nodes)
        log, error = self.apply(org, {
            "developerName": "Ctx", "contextNodeDefinitions": [{"name": "Third", "parentNodeName": "Quote"}]})
        self.assertIsNone(error, log)
        self.assertEqual(org.content()["nodes"]["Third"][0], "Quote")

    def test_a_bad_parent_on_an_existing_node_is_refused_before_a_new_node_is_written(self):
        org = self.created()
        org.writes.clear()
        log, error = self.apply(org, {"developerName": "Ctx", "contextNodeDefinitions": [
            {"name": "Line", "parentNodeName": "Mistyped"}, {"name": "Third"}]})
        self.assertIsNotNone(error)
        self.assertIn("neither in the definition nor in the plan: Line under Mistyped", log)
        self.assertEqual(org.writes, [])

    def test_no_entry_after_a_failed_one_is_applied(self):
        org = self.created()
        org.writes.clear()
        log, error = self.apply(org, {"developerName": "Ctx", "contextNodeDefinitions": [
            {"name": "Third", "parentNodeName": "Mistyped"}]},
            {"developerName": "Ctx", "activate": True, "contextNodeDefinitions": [{"name": "Fourth"}]})
        self.assertIsNotNone(error)
        self.assertEqual(org.writes, [])
        if self.apply is run_script:  # the task stops by raising, and names no entry
            self.assertEqual(error, 1)
            self.assertIn("Not attempted after that failure: entry 2 (Ctx)", log)

    def test_a_node_that_is_under_another_parent_fails_the_run(self):
        org = self.created()
        misplaced = {"developerName": "Ctx", "contextNodeDefinitions": [
            {"name": "Third"}, {"name": "Line", "parentNodeName": "Third"}]}
        log, error = self.apply(org, misplaced)
        self.assertIsNotNone(error)
        self.assertIn("Missing: node Line under Third (it is elsewhere", log)
        result = _payload.plan_verification(org.detail(), misplaced)
        self.assertEqual((result["misplaced_nodes"], result["ok"]), (["Line under Third"], False))

    def test_a_new_extension_can_hang_a_node_under_an_inherited_one(self):
        org = Org(known=False)
        org.nodes["Base"] = {"id": "11oBase", "parent": None, "tags": [], "attributes": {}}
        log, error = self.apply(org, {
            "developerName": "Ctx", "create": True, "baseReference": "Base__stdctx",
            "contextNodeDefinitions": [{"name": "Child", "parentNodeName": "Base"}]})
        self.assertIsNone(error, log)
        self.assertEqual(org.content()["nodes"]["Child"][0], "Base")

    def test_an_entry_that_would_be_skipped_is_refused_before_a_write(self):
        org = self.created()
        org.writes.clear()
        for section, bad in (("contextAttributesByName", [{"node": "Quote", "name": "New"}]),
                             ("contextAttributesByName", ["New"]),
                             ("contextTagsByName", [{"node": "Quote", "name": "New"}]),
                             ("contextTagsByName", [{"nodeName": "Quote", "tagName": "New"}]),
                             ("contextMappings", {"contextMappings": ["New"]}),
                             ("contextMappings", {"contextMappings": [{"title": "New"}]}),
                             ("contextMappingUpdates", [{"name": "CtxMap", "isDefault": True}]),
                             ("contextMappingUpdates", {"contextMappings": ["CtxMap"]}),
                             ("contextNodeDefinitions", [{"nodeName": "New"}]),
                             ("contextNodeDefinitions", {"contextNodes": [{"name": "New"}]})):
            with self.subTest(section=section, bad=bad):
                log, error = self.apply(org, {**MORE, section: bad})
                self.assertIsNotNone(error)
                self.assertIn(section, log)
                self.assertEqual(org.writes, [])

    def test_a_dry_run_warns_of_an_unknown_parent(self):
        org = self.created()
        org.writes.clear()
        for parent in ("Mistyped", "Quote"):
            log, error = self.apply(org, {"developerName": "Ctx", "contextNodeDefinitions": [
                {"name": "Third", "parentNodeName": parent}]}, dry_run=True)
            self.assertIsNone(error, log)
            self.assertEqual("refuses it unless the base or an earlier entry adds it" in log, parent == "Mistyped", log)
        self.assertEqual(org.writes, [])

    def test_the_dry_run_of_a_create_warns_of_a_parent_that_the_plan_lacks(self):
        for parent in ("Mistyped", "Quote"):
            log, error = self.apply(Org(known=False), {
                "developerName": "Ctx", "create": True, "contextNodeDefinitions": [
                    {"name": "Quote"}, {"name": "Line", "parentNodeName": parent}]}, dry_run=True)
            self.assertIsNone(error, log)
            self.assertEqual("refuses it unless the base or an earlier entry adds it" in log, parent == "Mistyped", log)

    def test_a_definition_that_the_org_does_not_return_fails_the_run(self):
        org = self.created()
        get, org.writes = org.get, []
        org.get = lambda path: (
            (200, {"isSuccess": False, "errorMessage": "x"}) if path == f"connect/context-definitions/{ID}" else get(path))
        log, error = self.apply(org, {"contextDefinitionId": ID, "developerName": "Ctx", "contextTagsByName": [
            {"nodeName": "Quote", "name": "New"}]})
        self.assertIsNotNone(error)
        self.assertRegex(log, "did not return|was refused")

    def test_a_parent_whose_creation_returns_no_id_fails_before_its_child(self):
        org = Org(known=False)
        write, detail = org.write, org.detail
        org.write = lambda method, path, body: (
            (200, {"isSuccess": True}) if "contextNodes" in (body or {}) else write(method, path, body))
        log, error = self.apply(org, NEW)
        self.assertIsNotNone(error)
        self.assertRegex(log, "Line.*root")
        self.assertEqual(org.nodes, {})

    def test_parents_that_form_a_circle_fail_before_a_node_is_written(self):
        org = self.created()
        org.writes.clear()
        log, error = self.apply(org, {"developerName": "Ctx", "contextNodeDefinitions": [
            {"name": "A", "parentNodeName": "B"}, {"name": "B", "parentNodeName": "A"}]})
        self.assertIsNotNone(error)
        self.assertEqual(org.writes, [])

    def test_a_new_definition_holds_the_whole_plan(self):
        content = self.created().content()
        self.assertTrue(content["active"])
        self.assertEqual(content["nodes"], {
            "Quote": (None, ["QuoteTag"], {"Total": (False, []), "Account": (True, [])}),
            "Line": ("Quote", [], {"Quantity": (False, ["QuantityTag"])})})
        _, nodes = content["mappings"]["QuoteMap"]
        self.assertEqual([(n, [r[0] for r in rows]) for n, _, _, rows in nodes],
                         [("Line", ["Quantity"]), ("Quote", ["Account", "Total"])])

    def test_the_same_plan_again_adds_nothing(self):
        for again in (NEW, MORE):
            org = self.created()
            content = org.content()
            log, error = self.apply(org, again)
            self.assertIsNone(error, log)
            self.assertEqual(org.content(), content)

    def test_a_plan_that_names_the_current_default_mapping_runs_on_an_active_definition(self):
        org = self.created()
        content = org.content()
        log, error = self.apply(org, {"developerName": "Ctx", "activate": True, "contextMappingUpdates": {
            "contextMappings": [{"name": "QuoteMap", "isDefault": True}]}})
        self.assertIsNone(error, log)
        self.assertEqual(org.content(), content)

    def test_each_write_refused_in_turn_fails_and_the_same_plan_finishes_it(self):
        whole = self.created()
        for index, (method, path) in enumerate(whole.writes):
            for how in ("refused", "refused in a 200 body"):
                with self.subTest(write=f"{index} {method} {path}", how=how):
                    org = Org(known=False, fail_at=index, how=how)
                    log, error = self.apply(org, NEW)
                    self.assertIsNotNone(error)
                    self.assertIn("refused here", log)
                    self.assertFalse(org.active)
                    self.assertEqual(len(org.writes), index + 1, "it went on after the refusal")
                    self.assertEqual("Already written by this run" in log, index > 0)
                    org.fail_at = None
                    log, error = self.apply(org, NEW)
                    self.assertIsNone(error, log)
                    self.assertEqual(org.content(), whole.content())

    def test_the_writes_that_were_made_are_named_once(self):
        org = Org(known=False, fail_at=4)
        log, _ = self.apply(org, NEW)
        self.assertIn(
            f"Already written by this run: POST connect/context-definitions, POST connect/context-definitions/{ID}"
            f"/context-nodes (2 times), POST connect/context-definitions/{ID}/context-mappings.", log)

    def test_a_node_that_is_not_there_afterwards_is_named(self):
        org = Org(known=False)
        self.assertIsNone(self.apply(org, NEW)[1])
        store = org.store
        org.store = lambda method, path, body: (
            {"isSuccess": True, "contextNodes": [{"contextNodeId": "11oGone"}]}
            if path.endswith("/context-nodes") else store(method, path, body))
        log, error = self.apply(org, {"developerName": "Ctx", "contextNodeDefinitions": [{"name": "Third"}]})
        self.assertIsNotNone(error)
        self.assertIn("Missing: node Third", log)

    def test_an_answer_without_the_id_of_the_new_definition_is_a_failure(self):
        org = Org(known=False)
        store = org.store
        org.store = lambda method, path, body: {} if path == "connect/context-definitions" else store(method, path, body)
        log, error = self.apply(org, NEW)
        self.assertIsNotNone(error, log)
        self.assertEqual(len(org.writes), 1)

    def test_a_second_plan_in_an_unreadable_shape_stops_the_run_before_the_first_one_is_applied(self):
        for section in ({"contextMappingUpdates": [{"name": "QuoteMap"}]},
                        {"contextMappings": {"contextMappings": [{"description": "no name"}]}},
                        {"contextMappingUpdates": {"contextMappings": [
                            {"name": "QuoteMap", "contextNodeMappings": {"contextNodeName": "Quote"}}]}},
                        {"contextMappingUpdates": {"contextMappings": [{"name": "QuoteMap", "contextNodeMappings": [
                            {"contextNodeName": "Quote", "attributeMappings": {"contextAttributeName": "A"}}]}]}},
                        {"mappingRules": [NEW["mappingRules"][0]] * 2}):
            with self.subTest(section=section):
                org = Org(known=False)
                log, error = self.apply(org, NEW, {"developerName": "Other", **section})
                self.assertIsNotNone(error)
                self.assertIn(next(iter(section)), log)
                self.assertEqual(org.writes, [])

    def test_the_last_of_two_defaults_in_one_plan_stays(self):
        org = Org(known=False)
        self.assertIsNone(self.apply(org, NEW)[1])
        updates = [{"name": name, "isDefault": True} for name in ("CtxMap", "QuoteMap")]
        log, error = self.apply(org, {**MORE, "contextMappingUpdates": {"contextMappings": updates}})
        self.assertIsNone(error, log)
        self.assertEqual({k: m["default"] for k, m in org.mappings.items()}, {"QuoteMap": True, "CtxMap": False})

    def test_a_default_that_an_earlier_entry_of_the_plan_clears_is_set_again(self):
        for first in ({"description": "edited"}, {"isDefault": False}):
            for activate in (False, True):
                with self.subTest(first=first, activate=activate):
                    org = Org(known=False)
                    self.assertIsNone(self.apply(org, NEW)[1])
                    updates = [{"name": "QuoteMap", **first}, {"name": "QuoteMap", "isDefault": True}]
                    log, error = self.apply(
                        org, {**MORE, "activate": activate, "contextMappingUpdates": {"contextMappings": updates}})
                    self.assertIsNone(error, log)
                    self.assertTrue(org.mappings["QuoteMap"]["default"], log)
                    self.assertEqual(org.active, activate)

    def quote_node(self, org):
        """The node mapping of Quote in QuoteMap, as a plan sends it to add nothing."""
        (nm_id, nm), = [(i, nm) for i, nm in org.mappings["QuoteMap"]["nodes"].items() if nm["object"] == "Quote"]
        return [{"contextNodeMappingId": nm_id, "contextNodeId": nm["node"], "sObjectName": "Quote",
                 "mappedContextNodeId": None, "attributeMappings": []}]

    def edit_mappings(self, updates, activate=False):
        """The org after a plan sends these updates to the inactive definition, whose default is QuoteMap."""
        org = Org(known=False)
        self.assertIsNone(self.apply(org, NEW)[1])
        for update in updates:
            if update.get("contextNodeMappings"):  # "list" or "wrapper": the node mapping that is there already
                nodes = self.quote_node(org)
                update["contextNodeMappings"] = (
                    nodes if update["contextNodeMappings"] == "list" else {"contextNodeMappings": nodes})
        log, error = self.apply(org, {"developerName": "Ctx", "deactivateBefore": True, "activate": activate,
                                      "contextMappingUpdates": {"contextMappings": updates}})
        self.assertIsNone(error, log)
        return {name: (m["default"], m.get("description")) for name, m in org.mappings.items()}

    def test_an_edit_of_the_default_mapping_keeps_the_default_unless_it_says_otherwise(self):
        # A PATCH of the mapping that leaves isDefault out clears it.
        for nodes in ({}, {"contextNodeMappings": []}, {"contextNodeMappings": {"contextNodeMappings": []}},
                      {"contextNodeMappings": "list"}, {"contextNodeMappings": "wrapper"}):
            for says, default in (({}, True), ({"isDefault": None}, True), ({"isDefault": True}, True),
                                  ({"isDefault": False}, False)):
                with self.subTest(nodes=nodes, says=says):
                    after = self.edit_mappings([{"name": "QuoteMap", "description": "edited", **says, **nodes}],
                                               activate=default)
                    self.assertEqual(after, {"QuoteMap": (default, "edited"), "CtxMap": (False, None)})

    def test_an_edit_of_a_mapping_that_is_not_the_default_does_not_make_it_the_default(self):
        edit = {"description": "edited"}
        for updates, default in (([{"name": "CtxMap", **edit}], "QuoteMap"),
                                 ([{"name": "CtxMap", "isDefault": True}, {"name": "QuoteMap", **edit}], "CtxMap"),
                                 ([{"name": "QuoteMap", "isDefault": False}, {"name": "QuoteMap", **edit}], None)):
            with self.subTest(updates=updates):
                after = self.edit_mappings(updates)
                self.assertEqual([name for name, (is_default, _) in after.items() if is_default],
                                 [default] if default else [])

    def test_an_entry_that_asks_for_node_mappings_alone_sends_no_edit_of_the_mapping(self):
        # An active definition refuses such an edit.
        for more in ({}, {"mappedContextDefinitionName": "Ctx"}, {"isDefault": True}):
            with self.subTest(more=more):
                org = Org(known=False)
                self.assertIsNone(self.apply(org, NEW)[1])
                before = len(org.writes)
                log, error = self.apply(org, {"developerName": "Ctx", "contextMappingUpdates": {"contextMappings": [
                    {"name": "QuoteMap", "contextNodeMappings": self.quote_node(org), **more}]}})
                self.assertIsNone(error, log)
                self.assertTrue(org.mappings["QuoteMap"]["default"], log)
                self.assertTrue(org.active)
                self.assertIn("context-node-mappings", str(org.writes[before:]))

    def test_an_entry_with_node_mappings_and_an_edit_is_refused_on_an_active_definition(self):
        # The platform would take the node mappings and then refuse the edit.
        for edit in ({"description": "edited"}, {"isDefault": False}):
            for new in (False, True):
                with self.subTest(edit=edit, new=new):
                    org = Org(known=False)
                    self.assertIsNone(self.apply(org, NEW)[1])
                    nodes = self.quote_node(org)
                    if new:
                        org.mappings["QuoteMap"]["nodes"].pop(nodes[0].pop("contextNodeMappingId"))
                    before = len(org.writes)
                    log, error = self.apply(org, {
                        "developerName": "Ctx", "contextTagsByName": [{"nodeName": "Line", "name": "Later"}],
                        "contextMappingUpdates": {"contextMappings": [
                            {"name": "QuoteMap", "contextNodeMappings": nodes, **edit}]}})
                    self.assertIsNotNone(error, log)
                    self.assertEqual(org.writes[before:], [], log)
                    self.assertIn("Deactivate it first", log)
                    self.assertIn("QuoteMap", log)
        log, error = self.apply(org, {"developerName": "Ctx", "deactivateBefore": True, "contextMappingUpdates": {
            "contextMappings": [{"name": "QuoteMap", "contextNodeMappings": nodes, "description": "edited"}]}}, dry_run=True)
        self.assertIsNone(error, log)  # a preview of a run that deactivates it first

    def test_a_lookup_that_fails_is_not_read_as_no_such_definition(self):
        for status, code in ((401, "INVALID_SESSION_ID"), (403, "INSUFFICIENT_ACCESS"), (500, "UNKNOWN_EXCEPTION")):
            with self.subTest(status=status):
                org = Org(known=False)
                org.lookup = status, [{"errorCode": code, "message": "no"}]
                log, error = self.apply(org, NEW)
                self.assertIsNotNone(error)
                self.assertIn(code, log)
                self.assertEqual(org.writes, [])
        stub = {"isSuccess": False, "contextDefinitionId": "Ctx"}
        for answer in ({"isSuccess": False, "message": "no"}, {**stub, "errorCode": "UNKNOWN_EXCEPTION"},
                       {**stub, "contextDefinitionId": "Other"}, {"isSuccess": True}, {}):
            with self.subTest(answer=answer):  # a 200 that does not say there is none
                org = Org(known=False)
                org.lookup = 200, answer
                log, error = self.apply(org, NEW)
                self.assertIsNotNone(error)
                self.assertEqual(org.writes, [])
        for status in (403, 404, 500):
            with self.subTest(status=status):  # the stub means "there is none" only in a successful response
                org = Org(known=False)
                org.lookup = status, {**stub, "message": "no"}
                log, error = self.apply(org, NEW)
                self.assertIsNotNone(error)
                self.assertEqual(org.writes, [])
        none, denied = {"errorCode": "NOT_FOUND", "message": "no"}, {"errorCode": "INSUFFICIENT_ACCESS", "message": "no"}
        for status in (200, 404):
            for answer in ([none, denied], [denied, none], [none, {"message": "no"}], [denied], []):
                with self.subTest(status=status, answer=answer):  # says something else too, or nothing
                    org = Org(known=False)
                    org.lookup = status, answer
                    log, error = self.apply(org, NEW)
                    self.assertIsNotNone(error)
                    self.assertEqual(org.writes, [])
            for answer in ([none], [none, none]):
                with self.subTest(status=status, answer=answer):
                    org = Org(known=False)
                    org.lookup = status, answer
                    log, error = self.apply(org, NEW)
                    self.assertIsNone(error, log)
                    self.assertIn(("POST", "connect/context-definitions"), org.writes)

    def test_a_create_refused_for_more_than_one_reason_stops_the_run(self):
        first = {"developerName": "Ctx", "create": True, "allow_skip_if_unavailable": True,
                 "contextNodeDefinitions": [{"name": "Quote"}]}
        for status in (200, 400):
            for code in ("DUPLICATE_VALUE", "UNKNOWN_EXCEPTION"):
                for other in ({"errorCode": "INSUFFICIENT_ACCESS"}, {"message": "no"}):
                    for answer in ([{"errorCode": code}, other], [other, {"errorCode": code}]):
                        with self.subTest(status=status, answer=answer):
                            org = Org(known=False, fail_at=0, how=(status, answer))
                            log, error = self.apply(org, first, {**first, "contextNodeDefinitions": [{"name": "Line"}]})
                            self.assertIsNotNone(error, log)
                            self.assertEqual(org.writes, [("POST", "connect/context-definitions")], log)

    def test_which_answers_to_the_list_and_the_lookup_find_a_definition(self):
        """One node is added to what is found; when nothing certain is found, nothing is written."""
        def listed(refused=False, **row):
            return 200, {"isSuccess": not refused, "contextDefinitionList": [{"developerName": "Ctx", **row}]}

        found = None  # the definition itself
        none, denied = (404, [{"errorCode": "NOT_FOUND"}]), (403, [{"errorCode": "INSUFFICIENT_ACCESS"}])
        lost = 200, [{"errorCode": "UNKNOWN_EXCEPTION"}]
        for name, listing, lookup, ends in (
                ("a row with an id needs no lookup", listed(contextDefinitionId=ID), denied, "used"),
                ("a row without an id is looked up", listed(), found, "used"),
                ("a row without an id, and a lookup that says none", listed(), none, "refused"),
                ("a row without an id, and a refused lookup", listed(), denied, "refused"),
                ("a refused list is not read", listed(refused=True, contextDefinitionId="11OOTHER"), found, "used"),
                ("a refused list and a refused lookup", listed(refused=True, contextDefinitionId=ID), denied, "refused"),
                ("a refused list and a lookup that says none", (400, ERROR), none, "refused"),
                ("an error list and a lookup that says none", lost, none, "refused"),
                ("a refused list and a lookup that finds it", (400, ERROR), found, "used"),
                ("an empty list and a lookup that says none", None, none, "created")):
            with self.subTest(name):
                org = Org(known=ends != "created")
                org.listing, org.lookup = listing, lookup
                log, error = self.apply(org, {
                    "developerName": "Ctx", "create": True, "contextNodeDefinitions": [{"name": "Quote"}]})
                created = ("POST", "connect/context-definitions")
                node = ("POST", f"connect/context-definitions/{ID}/context-nodes")
                self.assertEqual(org.writes, {"used": [node], "refused": [], "created": [created, node]}[ends], log)
                self.assertEqual(error is not None, ends == "refused", log)


@on_each_path
class TwoNodeMappingsTest:
    """One context mapping has two node mappings for the node Quote, one for each object, as a standard definition has."""

    def org(self, first=(), second=()):
        """``first`` and ``second``: the attribute rows of the two, as name -> hops."""
        org = Org(known=False)
        self.assertIsNone(self.apply(org, NEW)[1])
        mapping, quote = org.mappings["QuoteMap"], org.nodes["Quote"]
        mapping["nodes"] = {
            nm_id: {"node": quote["id"], "object": s_object, "definition": None, "rows": {
                f"11c{nm_id}{name}": {"attribute": quote["attributes"][name]["id"], "name": name, "context": [],
                                      "hops": [(org.new_id("11P"), *hop) for hop in hops]}
                for name, hops in dict(rows).items()}}
            for nm_id, s_object, rows in (("11bFIRST", "Quote", first), ("11bSECOND", "Cache", second))}
        org.writes.clear()
        return org

    def stored(self, org):
        nodes = org.mappings["QuoteMap"]["nodes"]
        self.assertEqual([nm["object"] for nm in nodes.values()], ["Quote", "Cache"])
        return {nm_id: {row["name"]: [h[1:] for h in row["hops"]] for row in nm["rows"].values()}
                for nm_id, nm in org.mappings["QuoteMap"]["nodes"].items()}

    TRAVERSAL = NEW["mappingRules"][1]
    HOPS = [("Quote", "AccountId"), ("Account", "Name")]

    def test_a_traversal_that_the_second_one_holds_is_not_written_again(self):
        # Earlier versions of both paths wrote to the last one.
        for first in ({}, {"Account": []}, {"Account": self.HOPS[:1]}):
            with self.subTest(first=first):
                org = self.org(first, {"Account": self.HOPS})
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [self.TRAVERSAL]})
                self.assertIsNone(error, log)
                self.assertEqual(org.writes, [])

    def test_a_row_bound_from_the_object_of_the_rule_is_taken_where_it_is(self):
        org = self.org({}, {"Account": self.HOPS[:1]})
        log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [self.TRAVERSAL]})
        self.assertIsNone(error, log)
        self.assertEqual(self.stored(org), {"11bFIRST": {}, "11bSECOND": {"Account": self.HOPS}})

    def test_a_rule_is_written_to_the_one_for_its_object(self):
        cache = {"mappingName": "QuoteMap", "contextNode": "Quote", "sObject": "Cache"}
        rules = [{**cache, "contextAttribute": "Total", "sObjectField": "Sum"},
                 {**cache, "contextAttribute": "Account", "sObjectField": "AccountId",
                  "childSObject": "Account", "childSObjectField": "Name"}]
        first = {"Total": [("Quote", "TotalPrice")], "Account": self.HOPS}
        for second in ({}, {"Total": [], "Account": []}):
            with self.subTest(second=second):
                org = self.org(first, second)
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": rules})
                self.assertIsNone(error, log)
                self.assertEqual(self.stored(org), {"11bFIRST": first, "11bSECOND": {
                    "Total": [("Cache", "Sum")], "Account": [("Cache", "AccountId"), ("Account", "Name")]}})

    def test_a_simple_rule_does_not_send_its_object_to_the_other_one(self):
        # A traversal from Quote that an earlier version stored there does not make it one for Quote.
        cache = {"Account": self.HOPS, "Total": [("Cache", "Sum")]}
        org = self.org({}, cache)
        log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [
            {"mappingName": "QuoteMap", "contextNode": "Quote", "sObject": "Quote",
             "contextAttribute": "Account", "sObjectField": "AccountId"}]})
        self.assertIsNone(error, log)
        self.assertEqual(self.stored(org), {"11bFIRST": {"Account": [("Quote", "AccountId")]}, "11bSECOND": cache})

    CONTEXT = {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Total", "mappingType": "CONTEXT",
               "sourceContextNode": "Line", "sourceContextAttribute": "Quantity"}

    def test_a_context_rule_goes_to_the_one_that_is_bound_from_a_context(self):
        for first in ({}, {"Total": []}, {"Total": [("Quote", "TotalPrice")]}):
            for definition in ("Ctx", None):
                with self.subTest(first=first, definition=definition):
                    org = self.org(first, {"Total": []})
                    second = org.mappings["QuoteMap"]["nodes"]["11bSECOND"]
                    second["rows"]["11c11bSECONDTotal"]["context"] = [{"queryAttribute": "x"}]
                    second["definition"] = definition
                    log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [self.CONTEXT]})
                    self.assertIsNone(error, log)
                    self.assertEqual(len(org.writes), 0 if definition else 1)
                    self.assertEqual(second["definition"], "Ctx")
                    result = verify_plan(org.detail(), {"developerName": "Ctx", "mappingRules": [self.CONTEXT]}, org.soql)
                    self.assertTrue(result["ok"], result)
                    second["definition"] = None
                    result = verify_plan(org.detail(), {"developerName": "Ctx", "mappingRules": [self.CONTEXT]}, org.soql)
                    self.assertEqual(result["mapped_definition_gaps"], ["QuoteMap/Quote"])

    def test_two_for_the_same_object_each_keep_their_rows(self):
        org = self.org({"Account": []}, {"Total": []})
        nodes = org.mappings["QuoteMap"]["nodes"]
        nodes["11bSECOND"]["object"] = "Quote"
        rule = {"mappingName": "QuoteMap", "contextNode": "Quote", "sObject": "Quote"}
        log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [
            {**rule, "contextAttribute": "Total", "sObjectField": "TotalPrice"},
            {**rule, "contextAttribute": "Account", "sObjectField": "AccountId"}]})
        self.assertIsNone(error, log)
        self.assertEqual([[(row["name"], row["hops"][0][2]) for row in nm["rows"].values()] for nm in nodes.values()],
                         [[("Account", "AccountId")], [("Total", "TotalPrice")]])

    def test_each_of_two_rules_for_one_attribute_is_checked(self):
        rule = {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Total"}
        rules = [{**rule, "sObject": "Quote", "sObjectField": "TotalPrice"}, {**rule, "sObject": "Cache", "sObjectField": "Sum"}]
        for order in (rules, rules[::-1]):
            org = self.org({"Total": []}, {"Total": [("Cache", "Sum")]})
            store = org.store
            org.store = lambda method, path, body: {} if "context-node-mappings" in path else store(method, path, body)
            with self.subTest(first=order[0]["sObject"]):
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": order})
                self.assertIsNotNone(error)
                self.assertIn("the binding of Quote.Total in QuoteMap, which is mapped but bound to nothing", log)
                org = self.org({}, {"Total": [("Cache", "Sum")]})
                result = verify_plan(org.detail(), {"mappingRules": order}, org.soql)
                self.assertEqual(result["missing_rules"], [("QuoteMap", "Quote", "Total")])

    def test_the_other_one_is_no_mismatch(self):
        org = self.org({"Total": [("Quote", "TotalPrice")]}, {"Total": [("Cache", "Sum")]})
        rule = {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Total"}
        for s_object, field in (("Quote", "TotalPrice"), ("Cache", "Sum")):
            result = verify_plan(org.detail(), {"mappingRules": [{**rule, "sObject": s_object, "sObjectField": field}]}, org.soql)
            self.assertEqual((result["binding_mismatches"], len(result["matched_rules"]), result["ok"]), ([], 1, True))

    def test_add_mapping_finds_the_row_on_the_second_one(self):
        for first in ({}, {"Total": []}, {"Total": [("Quote", "TotalPrice")]}):
            with self.subTest(first=first):
                org = self.org(first, {"Total": [("Cache", "Sum")]})
                plan = ContextMutator(mock.Mock(soql=org.soql, dry_run=False), logger=str).plan_add_mapping(
                    org.detail(), "Total", "QuoteMap", "Sum")
                self.assertTrue(plan["noop"])

    def test_add_mapping_asks_for_the_object(self):
        def plan(org, field):
            return ContextMutator(mock.Mock(soql=org.soql, dry_run=False), logger=str).plan_add_mapping(
                org.detail(), "Total", "QuoteMap", field)

        for first, second in (({}, {}), ({"Total": [("Quote", "TotalPrice")]}, {}), ({}, {"Total": []})):
            org = self.org(first, second)
            with self.subTest(first=first, second=second):
                with self.assertRaisesRegex(MutatePreflightError, "more than one node mapping, for Quote, Cache.*Object.Field"):
                    plan(org, "Sum")
                with self.assertRaisesRegex(MutatePreflightError, "no node mapping for Order, only for Quote, Cache"):
                    plan(org, "Order.Sum")
                change = plan(org, "cache.Sum")
                self.assertEqual((change["node_mapping_id"], change["sObject"], change["field"], change["noop"], change["repair"]),
                                 ("11bSECOND", "Cache", "Sum", False, bool(second)))
        org.mappings["QuoteMap"]["nodes"]["11bFIRST"]["object"] = None
        with self.assertRaisesRegex(MutatePreflightError, r"for \(none\), Cache"):
            plan(org, "Sum")
        with self.assertRaisesRegex(MutatePreflightError, "No field given"):
            plan(org, "Cache.")
        org = self.org({}, {"Total": []})
        org.mappings["QuoteMap"]["nodes"]["11bSECOND"]["rows"]["11c11bSECONDTotal"]["context"] = [{"queryAttribute": "x"}]
        with self.assertRaisesRegex(MutatePreflightError, "is mapped from a context"):
            plan(org, "Cache.Sum")
        org = self.org({"Total": [("Quote", "TotalPrice")]}, {})
        self.assertTrue(plan(org, "Quote.TotalPrice")["noop"])
        del org.mappings["QuoteMap"]["nodes"]["11bSECOND"]
        with self.assertRaisesRegex(MutatePreflightError, "already bound to Quote.TotalPrice"):
            plan(org, "Sum")

    def test_a_traversal_looks_at_the_bound_one_of_two_rows(self):
        for s_object, hops, stored in (("Quote", self.HOPS[:1], self.HOPS), ("Quote", [("Quote", "OwnerId")], [("Quote", "OwnerId")]),
                                       ("Order", [("Quote", "AccountId")], [("Quote", "AccountId")])):
            with self.subTest(s_object=s_object, hops=hops):
                org = self.org({"Account": hops})
                nodes = org.mappings["QuoteMap"]["nodes"]
                del nodes["11bSECOND"]
                rows = nodes["11bFIRST"]["rows"]
                rows["11cNEW"] = {**rows["11c11bFIRSTAccount"], "hops": []}
                self.apply(org, {"developerName": "Ctx", "mappingRules": [{**self.TRAVERSAL, "sObject": s_object}]})
                self.assertEqual([[h[1:] for h in r["hops"]] for r in rows.values()], [stored, []])
                if stored == self.HOPS:  # nor at a newer one that is bound to something else
                    row = rows["11c11bFIRSTAccount"]
                    row["hops"], rows["11cNEW"]["hops"] = row["hops"][:1], [("11Pother", "Quote", "OwnerId")]
                    self.apply(org, {"developerName": "Ctx", "mappingRules": [self.TRAVERSAL]})
                    self.assertEqual([h[1:] for h in row["hops"]], self.HOPS)

    def test_a_stored_traversal_passes_again(self):
        for s_object, hidden in (("Order", False), ("Order", True), ("QUOTE", False)):
            with self.subTest(s_object=s_object, hidden=hidden):
                org = self.org({"Account": [("Quote" if s_object != "Order" else s_object, "AccountId"), ("Account", "Name")]})
                nodes = org.mappings["QuoteMap"]["nodes"]
                del nodes["11bSECOND"]
                read = org.detail
                if hidden:
                    def without():
                        detail = read()
                        for mapping in detail["contextDefinitionVersionList"][0]["contextMappings"]:
                            for node_map in mapping["contextNodeMappings"]:
                                for row in node_map["attributeMappings"]:
                                    row["contextAttrHydrationDetailList"] = []
                        return detail
                    org.detail = without
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [{**self.TRAVERSAL, "sObject": s_object}]})
                self.assertIn("Traversal hydration already exists for Account", log)
                self.assertEqual(org.writes, [])
                if hidden:  # by the platform, because a field is missing, which the check after the writes says
                    self.assertIn("Missing: the field Order.AccountId and Account.Name", log)
                else:
                    self.assertIsNone(error, log)

    def test_a_new_traversal_ignores_the_case_of_the_object(self):
        org = self.org()
        del org.mappings["QuoteMap"]["nodes"]["11bSECOND"]
        log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [{**self.TRAVERSAL, "sObject": "QUOTE"}]})
        self.assertIsNone(error, log)

    def test_a_second_row_for_the_attribute_on_one_node_mapping(self):
        total, account = NEW["mappingRules"][0], self.TRAVERSAL
        full, half = self.HOPS, self.HOPS[:1]
        for rule, first, second in ((total, [[("Quote", "TotalPrice")], []], []), (account, [full, []], []), (account, [[], full], []),
                                    (account, [full, half], []), (account, [full, [("Quote", "OwnerId")]], []),
                                    (account, [half], [[], full])):
            with self.subTest(rule=rule["contextAttribute"], first=first, second=second):
                org, name = self.org(), rule["contextAttribute"]
                nodes = org.mappings["QuoteMap"]["nodes"].values()
                for nm, rows in zip(nodes, (first, second)):
                    nm["rows"] = {org.new_id("11c"): {
                        "attribute": org.nodes["Quote"]["attributes"][name]["id"], "name": name, "context": [],
                        "hops": [(org.new_id("11P"), *hop) for hop in hops]} for hops in rows}
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [rule]})
                self.assertIsNone(error, log)
                self.assertEqual([len(nm["rows"]) for nm in nodes], [len(first), len(second)])
                self.assertEqual([[[h[1:] for h in r["hops"]] for r in nm["rows"].values()] for nm in nodes], [first, second])

    def test_another_object_for_the_only_one_is_refused(self):
        # The platform accepts it (measured on 264): no row bound from the old object is sent, so it sees none.
        for rows in ({}, {"Total": []}):
            org = self.org({}, {})
            nodes = org.mappings["QuoteMap"]["nodes"]
            del nodes["11bSECOND"]
            nodes["11bFIRST"]["rows"] = {f"11c{n}": {"attribute": org.nodes["Quote"]["attributes"][n]["id"], "name": n, "context": [], "hops": h}
                                         for n, h in rows.items()}
            with self.subTest(rows=rows):
                rule = {"mappingName": "QuoteMap", "contextNode": "Quote", "sObject": "Order",
                        "contextAttribute": "Account", "sObjectField": "AccountId"}
                for more in ({}, {"childSObject": "Account", "childSObjectField": "Name"}):
                    log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [{**rule, **more}]})
                    self.assertIsNotNone(error)
                    self.assertIn("names sObject Order for ContextNodeMapping 11bFIRST (QuoteMap/Quote), which is one for Quote", log)
                    self.assertEqual(org.writes, [])

    def test_a_traversal_for_an_attribute_that_is_mapped_from_a_context_fails(self):
        for s_object, text in (("Quote", "cannot have both SObject and Context"), ("Order", "None of these traversal rules was written")):
            org = self.org({"Account": []}, {})
            nodes = org.mappings["QuoteMap"]["nodes"]
            del nodes["11bSECOND"]
            row = nodes["11bFIRST"]["rows"]["11c11bFIRSTAccount"]
            row["context"] = [{"queryAttribute": "x"}]
            with self.subTest(s_object=s_object):
                log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [{**self.TRAVERSAL, "sObject": s_object}]})
                self.assertIsNotNone(error)
                self.assertIn(text, log)
                self.assertEqual((len(org.writes), row["hops"]), (int(s_object == "Quote"), []))

    def test_add_mapping_sees_a_binding_that_the_read_hides(self):
        org = self.org({"Total": []}, {"Total": [("Cache", "Sum")]})
        detail = org.detail()
        for mapping in detail["contextDefinitionVersionList"][0]["contextMappings"]:
            for node_map in mapping["contextNodeMappings"]:
                for row in node_map["attributeMappings"]:
                    row["contextAttrHydrationDetailList"] = []
        plan = ContextMutator(mock.Mock(soql=org.soql, dry_run=False), logger=str).plan_add_mapping(
            detail, "Total", "QuoteMap", "Sum")
        self.assertTrue(plan["noop"])

    def test_rules_for_both_go_to_both(self):
        rule = {"mappingName": "QuoteMap", "contextNode": "Quote", "contextAttribute": "Total"}
        org = self.org()
        log, error = self.apply(org, {"developerName": "Ctx", "mappingRules": [
            {**rule, "sObject": "Quote", "sObjectField": "TotalPrice"},
            {**rule, "contextAttribute": "Account", "sObject": "Cache", "sObjectField": "AccountId"}]})
        self.assertIsNone(error, log)
        self.assertEqual(self.stored(org), {
            "11bFIRST": {"Total": [("Quote", "TotalPrice")]}, "11bSECOND": {"Account": [("Cache", "AccountId")]}})


@on_each_path
class InactiveTest:
    """Whatever ends a run after a deactivation, it says that the definition may be inactive."""

    NOTE = "This run deactivated 11OCTX and "

    def existing(self, **more):
        org = Org(known=False)
        self.assertIsNone(self.apply(org, NEW)[1])
        org.writes.clear()
        org.nodes["Line"]["tags"], org.nodes["Quote"]["tags"] = [], []  # so that there is something to write
        for key, value in more.items():
            setattr(org, key, value)
        return org

    def test_a_deactivation_that_is_refused_leaves_nothing_inactive(self):
        for how in ("refused", "refused in a 200 body"):
            org = self.existing(fail_at=0, how=how)
            log, error = self.apply(org, MORE)
            self.assertIsNotNone(error)
            self.assertNotIn(self.NOTE, log)
            self.assertTrue(org.active)

    def test_a_deactivation_that_ends_in_a_server_error_may_have_gone_through(self):
        for status, code in ((500, "UNKNOWN_EXCEPTION"), (503, "SERVER_UNAVAILABLE")):
            with self.subTest(code=code):
                org = self.existing()
                write = org.write
                org.write = lambda method, path, body: (
                    (status, [{"errorCode": code, "message": "x"}]) if body.get("isActive") == "false"
                    else write(method, path, body))
                log, error = self.apply(org, MORE)
                self.assertIsNotNone(error)
                self.assertEqual(log.count(self.NOTE), 1)
                self.assertNotIn("Already written", log)

    def test_a_deactivation_is_not_in_the_list_of_writes(self):
        org = self.existing(fail_at=1)
        log, error = self.apply(org, MORE)
        self.assertIsNotNone(error)
        self.assertNotIn("Already written", log)

    def test_a_deactivation_without_an_answer_may_have_gone_through(self):
        org = self.existing(fail_at=0, how="lost")
        log, error = self.apply(org, MORE)
        self.assertIsNotNone(error)
        self.assertEqual(log.count(self.NOTE), 1)
        self.assertIn("SELECT IsActive FROM ContextDefinitionVersion WHERE ContextDefinitionId = '11OCTX'", log)
        self.assertFalse(org.active)

    def test_a_write_that_fails_or_is_stopped_after_it(self):
        for how in ("refused", "lost", KeyboardInterrupt()):
            with self.subTest(how=how):
                org = self.existing(fail_at=1, how=how)
                log, error = self.apply(org, MORE)
                self.assertIsNotNone(error)
                self.assertEqual(log.count(self.NOTE), 1)
                self.assertFalse(org.active)

    def test_a_mistake_in_the_plan_that_shows_after_it(self):
        org = self.existing()
        log, error = self.apply(org, {**MORE, "contextNodeDefinitions": [{"name": "Third", "parentNodeName": "Mistyped"}]})
        self.assertIsNotNone(error)
        self.assertEqual(log.count(self.NOTE), 1)

    def test_a_plan_that_is_not_wholly_stored_is_not_activated(self):
        org = self.existing()
        log, error = self.apply(org, {**MORE, "contextTagsByName": [{"nodeName": "Mistyped", "name": "T"}]})
        self.assertIsNotNone(error)
        self.assertIn("Missing: tag Mistyped:T", log)
        self.assertEqual(log.count(self.NOTE), 1)
        self.assertFalse(org.active)

    def test_a_run_that_was_not_asked_to_activate_says_so(self):
        org = self.existing()
        log, error = self.apply(org, {**MORE, "activate": False})
        self.assertIsNone(error, log)
        self.assertRegex(log, "11OCTX is INACTIVE")
        org = self.existing()
        log, error = self.apply(org, MORE)
        self.assertIsNone(error, log)
        self.assertNotIn("INACTIVE", log)
        self.assertTrue(org.active)


class LeftInactiveTest(unittest.TestCase):
    def test_a_tooling_query_goes_to_the_tooling_api(self):
        for tooling, path in ((False, "query?q=SELECT%20Id"), (True, "tooling/query?q=SELECT%20Id")):
            with mock.patch.object(_client, "connect_request", return_value={"records": [{"Id": "1"}]}) as asked:
                rows = _client.Transport("alias", "68.0", False, str).soql("SELECT Id", tooling=tooling)
            self.assertEqual((asked.call_args.args[1], rows), (path, [{"Id": "1"}]))

    def test_only_an_update_that_does_nothing_else_is_skipped_for_the_current_default(self):
        detail = {"contextDefinitionVersionList": [{"contextMappings": [
            {"contextMappingId": "11j1", "isDefault": True}, {"contextMappingId": "11j2", "isDefault": False}]}]}
        for update, skipped in (({"contextMappingId": "11j1", "isDefault": "true"}, True),
                                ({"contextMappingId": "11j1", "isDefault": True, "description": "x"}, False),
                                ({"contextMappingId": "11j1", "isDefault": False}, False),
                                ({"contextMappingId": "11j2", "isDefault": True}, False)):
            with self.subTest(update=update):
                self.assertEqual(_is_the_default_already(update, detail), skipped)

    def test_an_add_mapping_that_fails_halfway_names_what_it_wrote(self):
        said = []
        transport = mock.Mock(dry_run=False)
        transport.sobject.side_effect = [{"id": "11R1", "success": True}, {"success": False, "errors": ["no"]}]
        mutator = ContextMutator(transport, logger=said.append)
        with self.assertRaises(_client.ContextClientError):
            mutator.execute_add_mapping({"op": "add-mapping", "target": "Item.A", "mapping": "M", "noop": False, "attribute_id": "11n1",
                                         "node_mapping_id": "11b1", "sObject": "Quote", "field": "Name"})
        mutator.after_failure(False)
        self.assertRegex("\n".join(said), r"Already written by this run: POST sobjects/ContextAttributeMapping\.")

    def test_which_answers_leave_the_state_open(self):
        for codes, named in ((["RECORD_UPDATE_FAILED"], 0), (["INVALID_SESSION_ID"], 0), (["UNABLE_TO_LOCK_ROW"], 0), (["INSUFFICIENT_ACCESS_OR_READONLY"], 0),
                             (["UNKNOWN_EXCEPTION"], 1), (["SERVER_UNAVAILABLE"], 1), ([], 1),
                             (["RECORD_UPDATE_FAILED", "SERVER_UNAVAILABLE"], 1)):
            said = []
            transport = mock.Mock(dry_run=False)
            transport.request.side_effect = _client.ContextClientError("no", error_codes=codes)
            applier = ContextApplier(transport, logger=said.append)
            with self.subTest(codes=codes), self.assertRaises(_client.ContextClientError):
                applier._set_active(ID, False)
            applier.after_failure()
            self.assertEqual(len(said), named, said)

    def test_an_activation_refused_in_any_200_body_raises(self):
        for answer in ({"isSuccess": False}, {"success": False}, ERROR):
            transport = mock.Mock(dry_run=False)
            transport.request.return_value = answer
            with self.subTest(answer=answer), self.assertRaises(_client.ContextClientError):
                ContextApplier(transport, logger=str)._set_active(ID, True)

    def test_a_refused_list_is_not_read_as_no_such_definition(self):
        transport = mock.Mock(dry_run=False)
        transport.request.side_effect = [ERROR, {"isSuccess": False, "contextDefinitionId": "Ctx"}]
        with self.assertRaisesRegex(_client.ContextClientError, "did not list"):
            ContextApplier(transport, logger=str).resolve_definition_id("Ctx")

    def test_a_create_refused_for_one_reason_is_recovered_or_skipped(self):
        for code, plan, ends in (("DUPLICATE_VALUE", {}, ID), ("UNKNOWN_EXCEPTION", {"allow_skip_if_unavailable": True}, None)):
            answer = [{"errorCode": code}]
            raised = _client.ContextClientError("no", error_codes=[code], body=json.dumps(answer))
            for refusal, ends in ((answer, None), (raised, ends)):  # with HTTP 200, a duplicate is skipped
                transport = mock.Mock(dry_run=False)
                transport.request.side_effect = [
                    refusal, {"contextDefinitionList": [{"developerName": "Ctx", "contextDefinitionId": ID}]}]
                with self.subTest(refusal=refusal):
                    self.assertEqual(ContextApplier(transport, logger=str).create_definition(
                        {"developerName": "Ctx", **plan}), ends)

    def test_a_duplicate_reported_with_http_200_writes_nothing_on_the_existing_definition(self):
        org = Org(known=False, fail_at=0, how=(200, [{"errorCode": "DUPLICATE_VALUE"}]))
        log, error = run_script(org, {"developerName": "Ctx", "create": True, "contextNodeDefinitions": [{"name": "Quote"}]})
        self.assertIsNone(error, log)
        self.assertIn("already exists", log)
        self.assertEqual(org.writes, [("POST", "connect/context-definitions")], log)

    def test_a_preview_that_fails_wrote_nothing(self):
        said = []
        transport = mock.Mock(dry_run=True)
        applier = ContextApplier(transport, logger=said.append)
        applier._write("POST", "somewhere", {})
        applier.after_failure()
        self.assertEqual(said, [])

    def test_a_second_deactivation_that_is_refused_does_not_clear_the_first(self):
        said = []
        transport = mock.Mock(dry_run=False)
        transport.request.return_value = {"isSuccess": True}
        applier = ContextApplier(transport, logger=said.append)
        applier._set_active(ID, False)
        transport.request.side_effect = _client.ContextClientError("no", error_codes=["RECORD_UPDATE_FAILED"])
        with self.assertRaises(_client.ContextClientError):
            applier._set_active(ID, False)
        applier.after_failure()
        self.assertEqual(len([line for line in said if ID in line and "did not activate" in line]), 1, said)


if __name__ == "__main__":
    unittest.main()
