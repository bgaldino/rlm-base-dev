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

from tasks.rlm_context_service import ManageContextDefinition  # noqa: E402

from cumulusci.core.exceptions import CumulusCIException  # noqa: E402  (after `tasks`: see that module)

from scripts.context_service import _client, _payload  # noqa: E402
from scripts.context_service._apply import ContextApplier, _is_the_default_already  # noqa: E402
from scripts.context_service._mutate import ContextMutator  # noqa: E402
from scripts.context_service.definition import apply_context_plan  # noqa: E402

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
                for row_id, row in nm["rows"].items() if not by_name or row["name"] in ids]

    def get(self, path):
        if path.endswith("/context-transformations"):
            return 200, {"contextDefinitionTransformations": [], "isSuccess": False}
        if path.startswith("connect/context-definitions?") or path == "connect/context-definitions":
            return 200, {"contextDefinitionList": [], "isSuccess": True}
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
        if failing and self.how == "refused in a 200 body":
            return 200, {"isSuccess": False, "message": "refused here"}
        if path == f"connect/context-definitions/{ID}" and body["isActive"] == "true" and not any(
                m["default"] for m in self.mappings.values()):
            return 400, [{"errorCode": "DATA_MAPPING_NOT_FOUND", "message": "no default mapping"}]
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
                next(v for v in self.mappings.values() if v["id"] == m["contextMappingId"])["default"] = True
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
                                             error_codes=[e["errorCode"] for e in answer], body=json.dumps(answer))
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

    def test_a_lookup_that_fails_is_not_read_as_no_such_definition(self):
        for status, code in ((401, "INVALID_SESSION_ID"), (403, "INSUFFICIENT_ACCESS"), (500, "UNKNOWN_EXCEPTION")):
            with self.subTest(status=status):
                org = Org(known=False)
                org.lookup = status, [{"errorCode": code, "message": "no"}]
                log, error = self.apply(org, NEW)
                self.assertIsNotNone(error)
                self.assertIn(code, log)
                self.assertEqual(org.writes, [])
        org = Org(known=False)
        org.lookup = 404, [{"errorCode": "NOT_FOUND", "message": "no"}]
        self.assertIsNone(self.apply(org, NEW)[1])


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
        org = self.existing()
        write = org.write
        org.write = lambda method, path, body: (
            (500, [{"errorCode": "UNKNOWN_EXCEPTION", "message": "x"}]) if body.get("isActive") == "false"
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
        for codes, named in ((["RECORD_UPDATE_FAILED"], 0), (["UNKNOWN_EXCEPTION"], 1), ([], 1)):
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
        transport.request.side_effect = [ERROR, {"isSuccess": False}]
        with self.assertRaisesRegex(_client.ContextClientError, "did not list"):
            ContextApplier(transport, logger=str).resolve_definition_id("Ctx")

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
