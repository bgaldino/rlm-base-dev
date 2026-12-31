#!/usr/bin/env python3
"""What the Connect GET does not show must not be written over, or reported as missing.

The Connect GET of a definition leaves out a field binding when the running user has no access
to the field, and reports a mapped context definition per context mapping, not per node mapping.
The rows are stored all the same. Both apply paths (the CCI task and
``apply_context_plan.py``) run here against one fake that keeps the stored rows apart from what
the GET shows, and that answers writes as the platform did on 264 (API v68.0, 2026-12-24).

Run: python tests/test_context_stored_state.py
"""
import contextlib
import copy
import io
import json
import logging
import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "context-service", "scripts"))

from tasks.rlm_context_service import ManageContextDefinition  # noqa: E402

from cumulusci.core.exceptions import CumulusCIException  # noqa: E402  (after `tasks`: see that module)

from context_service import _client, _payload, _resolve, _stored  # noqa: E402
from context_service._apply import ContextApplier  # noqa: E402
from context_service._mutate import ContextMutator, MutatePreflightError  # noqa: E402
import apply_context_plan  # noqa: E402
import describe_context  # noqa: E402
import diff_context  # noqa: E402
import list_contexts  # noqa: E402
import trace_context  # noqa: E402

from _harness import guard_org_access  # noqa: E402  (tests/ is on sys.path when run directly)

guard_org_access()

DEFINITION = "Ctx"
CONTEXT_ID = "11OCTX"
# context node id -> (name, {attribute: attribute id})
NODES = {
    "11oItem": ("Item", {"Covered": "11nCovered", "Total": "11nTotal", "Status": "11nStatus",
                         "Product": "11nProduct", "Note": "11nNote"}),
    "11oAsset": ("Asset", {"AssetStatus": "11nAssetStatus", "AssetNote": "11nAssetNote",
                           "AssetQuantity": "11nAssetQuantity"}),
}


class Refused(Exception):
    pass


class FakePlatform:
    """The stored rows of one definition, and the answers the platform gives about them."""

    def __init__(self, hidden=(), page_size=None):
        self.hidden = set(hidden)          # field names the running user cannot access
        self.absent = set()                # field names the org does not have
        self.page_size = page_size
        self.writes = []
        self.next_id = 0
        self.unreadable = False            # the stored rows cannot be listed
        self.mappings = {"11jQuote": "QuoteMap", "11jAsset": "AssetMap", "11jCtx": "CtxMap"}
        self.node_mappings = {}
        self.add_node_mapping("11jQuote", "11oItem", "QuoteLineItem", "11bItem", {
            "Covered": [("QuoteLineItem", "Covered_Asset__c")],
            "Total": [("QuoteLineItem", "TotalPrice")],
            "Product": [("QuoteLineItem", "Product2Id"), ("Product2", "Secret__c")],
            "Note": [],
        })
        self.add_node_mapping("11jAsset", "11oAsset", "Asset", "11bAsset", {
            "AssetStatus": [("Asset", "Status")], "AssetNote": [("Asset", "Description")]})

    @classmethod
    def lacking(cls, *fields):
        platform = cls()
        platform.absent = set(fields)
        return platform

    # ---- stored state ---- #

    def new_id(self, prefix):
        self.next_id += 1
        return f"{prefix}{self.next_id}"

    def add_node_mapping(self, mapping_id, node_id, s_object, nm_id, rows):
        self.node_mappings[nm_id] = {
            "mapping": mapping_id, "node": node_id, "object": s_object, "definition": None, "rows": {}}
        for name, hops in rows.items():
            self.node_mappings[nm_id]["rows"][self.new_id("11R")] = {
                "attribute": name, "hops": [(self.new_id("11P"), *hop) for hop in hops], "context": []}

    def row(self, nm_id, attribute):
        return next(r for r in self.node_mappings[nm_id]["rows"].values() if r["attribute"] == attribute)

    def binding(self, nm_id, attribute):
        return [hop[1:] for hop in self.row(nm_id, attribute)["hops"]]

    def content(self):
        """The stored state without the ids a rewrite renews."""
        return {nm_id: (nm["object"], nm["definition"], {
            r["attribute"]: ([h[1:] for h in r["hops"]], r["context"]) for r in nm["rows"].values()})
            for nm_id, nm in self.node_mappings.items()}

    # ---- reads ---- #

    def _hydration(self, hops):
        """The chain as the GET nests it. A hop on a hidden field ends what is shown."""
        if not hops or hops[0][2] in self.hidden | self.absent:
            return []
        hop_id, s_object, field = hops[0]
        return [{"contextAttrHydrationDetailId": hop_id, "sObjectDomain": s_object,
                 "queryAttribute": field, "childDetails": self._hydration(hops[1:])}]

    def detail(self):
        def node_mapping(nm_id, nm):
            name, attributes = NODES[nm["node"]]
            return {
                "contextNodeMappingId": nm_id, "contextNodeName": name, "contextNodeId": nm["node"],
                "sObjectName": nm["object"], "attributeMappings": [{
                    "contextAttributeMappingId": row_id, "contextAttributeId": attributes[r["attribute"]],
                    "contextAttributeName": r["attribute"], "contextInputAttributeName": r["attribute"],
                    "contextAttrHydrationDetailList": self._hydration(r["hops"]),
                    "contextAttrContextHydrationDetailList": copy.deepcopy(r["context"]),
                } for row_id, r in nm["rows"].items()]}

        mappings = []
        for mapping_id, name in self.mappings.items():
            mine = {i: nm for i, nm in self.node_mappings.items() if nm["mapping"] == mapping_id}
            mapping = {"name": name, "contextMappingId": mapping_id, "isDefault": name == "QuoteMap",
                       "contextNodeMappings": [node_mapping(i, nm) for i, nm in mine.items()]}
            definitions = [nm["definition"] for nm in mine.values() if nm["definition"]]
            if definitions:  # one node mapping that has it answers for the whole mapping
                mapping["mappedContextDefinitionName"] = definitions[0]
            mappings.append(mapping)
        nodes = [{"name": name, "contextNodeId": node_id, "childNodes": [], "attributes": [
            {"name": a, "contextAttributeId": i} for a, i in attributes.items()]}
            for node_id, (name, attributes) in NODES.items()]
        nodes[0]["childNodes"] = nodes[1:]  # a read nests every node under its parent
        return {
            "isSuccess": True, "contextDefinitionId": CONTEXT_ID, "developerName": DEFINITION,
            "isActive": True, "contextDefinitionVersionList": [{
                "contextNodes": nodes[:1],
                "contextMappings": mappings}]}

    def soql(self, query):
        ids = set(re.findall(r"'([^']+)'", query))
        if "FROM EntityParticle " in query:
            stored = {hop[2] for nm in self.node_mappings.values() for r in nm["rows"].values() for hop in r["hops"]
                      if hop[1] in ids}
            return [{"QualifiedApiName": {"Product2": "Product2Id"}.get(field, field),
                     "RelationshipName": {"Product2": "Product2"}.get(field)} for field in (stored | {"Name"}) - self.absent]
        if "FROM ContextNodeMapping " in query:
            return [{"Id": i, "MappedContextDefinition": nm["definition"]}
                    for i, nm in self.node_mappings.items() if i in ids]
        if query.startswith("SELECT") and query.rpartition("FROM ")[2].startswith("ContextAttributeMapping "):
            names = ids if "ContextInputAttributeName" in query.partition("WHERE")[2] else None
            out = []
            for nm_id, nm in self.node_mappings.items():
                for row_id, r in nm["rows"].items():
                    if nm_id not in ids or (names and r["attribute"] not in names):
                        continue
                    children = [] if self.unreadable else [
                        {"Id": h[0], "ObjectName": h[1], "QueryAttribute": h[2],
                         "ParentHydrationDetailId": r["hops"][n - 1][0] if n else None}
                        for n, h in enumerate(r["hops"])]
                    out.append({"Id": row_id, "ContextNodeMappingId": nm_id,
                                "ContextInputAttributeName": r["attribute"], "CreatedDate": "2026-12-24",
                                "ContextAttrHydrationDetails": {"records": children} if children else None})
            return out
        return []  # listing ContextAttrHydrationDetail itself returns nothing, whatever is stored

    # ---- writes ---- #

    def _write_rows(self, nm, node_map):
        attributes = {i: a for a, i in NODES[nm["node"]][1].items()}
        for sent in (node_map.get("attributeMappings") or {}).get("contextAttributeMappings", []):
            details = sent.get("hydrationDetails") or {}
            hops, level = [], details.get("contextAttrHydrationDetails")
            while level:
                hops.append((self.new_id("11P"), level[0]["sObjectDomain"], level[0]["queryAttribute"]))
                level = (level[0].get("childDetails") or {}).get("contextAttrHydrationDetails")
            row_id = sent.get("contextAttributeMappingId") or self.new_id("11R")
            # A row that is sent is rewritten from the body; one that is not is kept.
            attribute = attributes.get(sent.get("contextAttributeId")) or nm["rows"][row_id]["attribute"]
            nm["rows"][row_id] = {"attribute": attribute, "hops": hops,
                                  "context": details.get("contextAttrContextHydrationDetails") or []}

    def write(self, method, path, body):
        self.writes.append((method, path, body))
        found = re.fullmatch(r"connect/context-mappings/(\w+)/context-node-mappings", path)
        if found:
            answer = []
            for node_map in body["contextNodeMappings"]:
                unknown = set(node_map) - {"contextNodeId", "contextNodeMappingId", "sObjectName",
                                           "mappedContextNodeId", "attributeMappings"}
                if unknown:
                    raise Refused(f"Unrecognized field {unknown}")
                nm_id = node_map.get("contextNodeMappingId")
                if not nm_id:
                    nm_id = self.new_id("11b")
                    name = NODES[node_map["contextNodeId"]][0]
                    self.add_node_mapping(found[1], node_map["contextNodeId"],
                                          node_map.get("sObjectName") or name, nm_id, {})
                self._write_rows(self.node_mappings[nm_id], node_map)
                answer.append({"contextNodeMappingId": nm_id, "contextNodeId": node_map["contextNodeId"]})
            return {"isSuccess": True, "contextNodeMappings": answer}
        found = re.fullmatch(r"sobjects/ContextNodeMapping/(\w+)", path)
        if found:
            self.node_mappings[found[1]]["definition"] = body["MappedContextDefinition"]
            return {}
        if path == "sobjects/ContextAttrHydrationDetail":
            for nm in self.node_mappings.values():
                if body["ContextAttributeMappingId"] in nm["rows"]:
                    hop = (self.new_id("11P"), body["ObjectName"], body["QueryAttribute"])
                    nm["rows"][body["ContextAttributeMappingId"]]["hops"].append(hop)
                    return {"id": hop[0], "success": True}
        if path == "sobjects/ContextAttributeMapping":
            row_id = self.new_id("11R")
            self.node_mappings[body["ContextNodeMappingId"]]["rows"][row_id] = {
                "attribute": body["ContextInputAttributeName"], "hops": [], "context": []}
            return {"id": row_id, "success": True}
        raise Refused(f"unexpected write {method} {path}")


# ---- the two ways a plan is applied ---- #

class Transport:
    """What ``ContextApplier`` and ``ContextMutator`` use in place of the sf CLI."""

    def __init__(self, platform, dry_run=False, logger=None):
        self.platform, self.dry_run, self.logger = platform, dry_run, logger or (lambda *a, **k: None)

    def request(self, method, path, body=None, *, dry_run=None):
        if method == "GET":
            return self.platform.detail()
        return self._write(method, path, body)

    def sobject(self, method, sobject, record_id=None, body=None, *, dry_run=None):
        return self._write(method, f"sobjects/{sobject}" + (f"/{record_id}" if record_id else ""), body)

    def _write(self, method, path, body):
        return {} if self.dry_run else self.platform.write(method.lower(), path, body)

    def soql(self, query, tooling=False):
        assert tooling == ("FROM EntityParticle " in query)  # a plain query leaves out fields without access
        return self.platform.soql(query)


def run_script(platform, plan, dry_run=False, verify=False):
    lines = []
    result = ContextApplier(Transport(platform, dry_run, lines.append)).apply_plan(
        plan, context_id=CONTEXT_ID, verify=verify)
    if verify:
        with contextlib.redirect_stderr(io.StringIO()) as printed:
            apply_context_plan._render_verification(result["verification"])
        lines.append(printed.getvalue())
    return "\n".join(lines)


class _Response:
    def __init__(self, body, status=200):
        self.status_code, self.ok, self.text = status, status < 400, json.dumps(body)

    def json(self):
        return json.loads(self.text)


def run_task(platform, plan, dry_run=False, verify=False, create=False):
    def request(method, url, **kwargs):
        path = url.split("/v68.0/")[1]
        if method != "get":
            try:
                return _Response(platform.write(method, path, kwargs["json"]))
            except Refused as refused:
                return _Response([{"errorCode": "JSON_PARSER_ERROR", "message": str(refused)}], 400)
        if path == "tooling/query":
            return _Response({"records": platform.soql(kwargs["params"]["q"]), "done": True})
        if not path.startswith("query"):
            return _Response(platform.detail())
        if "FROM EntityParticle " in str(kwargs.get("params")):
            raise AssertionError("a plain query leaves out fields without access")
        # A long answer comes in pages, each naming the next.
        start, _, query = unquote(path.partition("query/")[2]).partition("|")
        query = query or kwargs["params"]["q"]
        records = platform.soql(query)
        end = int(start or 0) + (platform.page_size or len(records) or 1)
        page = {"records": records[int(start or 0):end], "done": end >= len(records)}
        if not page["done"]:
            page["nextRecordsUrl"] = f"/services/data/v68.0/query/{end}|{query}"
        return _Response(page)

    task = ManageContextDefinition.__new__(ManageContextDefinition)
    task.logger = logging.getLogger("test.stored")
    task.instance_url, task.access_token, task.api_version = "https://x", "t", "68.0"
    task._prep_runtime = lambda: None
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    task.logger.addHandler(handler)
    task.logger.setLevel(logging.INFO)
    task.logger.propagate = False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plan.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(plan, handle)
            task.options = {"plan_file": path, "context_definition_id": CONTEXT_ID,
                            "dry_run": dry_run, "verify": verify}
            with mock.patch("tasks.rlm_context_service.requests.request", request):
                if create:  # the steps that follow the POST of a new definition
                    task._run_create_flow(CONTEXT_ID, DEFINITION, plan, dry_run=False, activate=False, verify=False)
                else:
                    task._run_task()
    except _client.ContextClientError as error:  # the scripts' own; FAILURES would take it for the task's failure
        raise AssertionError("the task let the scripts' error out") from error
    finally:
        task.logger.removeHandler(handler)
    return out.getvalue()


PATHS = {"task": run_task, "script": run_script}
FAILURES = (CumulusCIException, _client.ContextClientError)


def field_rule(attribute, field, **more):
    return {"mappingName": "QuoteMap", "contextNode": "Item", "contextAttribute": attribute,
            "sObject": "QuoteLineItem", "sObjectField": field, **more}


def context_rule(node, attribute, source_node, source_attribute, mapping="CtxMap"):
    return {"mappingName": mapping, "contextNode": node, "contextAttribute": attribute,
            "mappingType": "CONTEXT", "sourceContextNode": source_node,
            "sourceContextAttribute": source_attribute}


def plan(*rules):
    return {"developerName": DEFINITION, "mappingRules": list(rules)}


def on_each_path(cases):
    """One TestCase per path from ``cases``, whose tests apply a plan with ``self.apply``."""
    for name, run in PATHS.items():
        globals()[f"{cases.__name__}_{name}"] = type(
            f"{cases.__name__}_{name}", (cases, unittest.TestCase),
            {"apply": staticmethod(run), "__module__": __name__})
    return cases


@on_each_path
class HiddenSiblingTest:
    """An apply writes one attribute of a node mapping that holds bindings the user cannot see."""

    PLAN = plan(field_rule("Status", "Status__c"))

    def test_a_binding_the_get_hides_is_kept_and_named(self):
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        log = self.apply(platform, self.PLAN)
        self.assertEqual(platform.binding("11bItem", "Covered"), [("QuoteLineItem", "Covered_Asset__c")])
        self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Status__c")])
        self.assertRegex(log, "Covered.*QuoteLineItem.Covered_Asset__c.*not show")

    def test_a_traversal_whose_second_hop_is_hidden_keeps_both_hops(self):
        platform = FakePlatform(hidden={"Secret__c"})
        log = self.apply(platform, self.PLAN)
        self.assertEqual(platform.binding("11bItem", "Product"),
                         [("QuoteLineItem", "Product2Id"), ("Product2", "Secret__c")])
        self.assertRegex(log, "Product.*Product2.Secret__c.*not show")

    def test_the_row_left_alone_is_not_in_the_body(self):
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        self.apply(platform, self.PLAN)
        (_, _, body), = platform.writes
        sent = body["contextNodeMappings"][0]["attributeMappings"]["contextAttributeMappings"]
        self.assertEqual({r["contextInputAttributeName"] for r in sent}, {"Status", "Total", "Product"})
        for row in sent:
            self.assertTrue(row.get("hydrationDetails"), f"{row} would lose what it is bound to")

    def test_with_access_nothing_is_warned_about(self):
        platform = FakePlatform()
        log = self.apply(platform, self.PLAN)
        self.assertEqual(platform.binding("11bItem", "Covered"), [("QuoteLineItem", "Covered_Asset__c")])
        self.assertNotIn("not show", log)

    def test_a_second_apply_changes_nothing(self):
        for hidden in ((), ("Covered_Asset__c", "Status__c", "Secret__c")):
            platform = FakePlatform(hidden=hidden)
            self.apply(platform, self.PLAN)
            before = platform.content()
            self.apply(platform, self.PLAN)
            self.assertEqual(platform.content(), before)

    def test_an_apply_that_cannot_read_the_stored_bindings_writes_nothing(self):
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        platform.unreadable = True
        with self.assertRaisesRegex(FAILURES, "stored"):
            self.apply(platform, self.PLAN)
        self.assertEqual(platform.writes, [])

    def own_row(self, platform, attribute="Covered", node_mapping="11bItem", before=(), **more):
        """Apply a plan whose own ``contextMappingUpdates`` names an existing row."""
        row_id = next(i for i, r in platform.node_mappings["11bItem"]["rows"].items() if r["attribute"] == attribute)
        row = {"contextAttributeMappingId": row_id, "contextAttributeId": f"11n{attribute}",
               "contextInputAttributeName": attribute, **more}
        return self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
            *before, {"name": "QuoteMap", "contextNodeMappings": [
                {"contextNodeMappingId": node_mapping, "contextNodeId": "11oItem", "sObjectName": "QuoteLineItem",
                 "attributeMappings": [row]}]}]}})

    def test_a_plans_own_row_without_a_binding_is_refused_when_one_is_stored(self):
        empty = {"hydrationDetails": {"contextAttrHydrationDetails": []}}  # a hidden binding, re-shaped
        by_attribute = {"contextAttributeMappingId": None}  # names the attribute, not its row
        for hidden, more in (((), {}), ({"Covered_Asset__c"}, {}), ({"Covered_Asset__c"}, empty),
                             ({"Covered_Asset__c"}, by_attribute),
                             ({"Covered_Asset__c"}, {"contextAttributeId": None}),
                             ({"Covered_Asset__c"}, {"hydrationDetails": {"contextAttrHydrationDetails": [{}]}}),
                             ({"Covered_Asset__c"}, {"hydrationDetails": {"contextAttrHydrationDetails": [None]}}),
                             ({"Covered_Asset__c"}, {"hydrationDetails": {"contextAttrHydrationDetails": {
                                 "sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}}})):
            platform = FakePlatform(hidden=hidden)
            with self.subTest(hidden=hidden, more=more):
                with self.assertRaisesRegex(FAILURES, "Covered.*QuoteLineItem.Covered_Asset__c"):
                    self.own_row(platform, **more)
                self.assertEqual(platform.writes, [])

    def test_a_row_whose_two_ids_name_different_rows_is_refused(self):
        # Sent, it would give one attribute the other's row, and the other would lose its own.
        other = {"hydrationDetails": {"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]}}
        for row_of, attribute in (("Note", "Covered"), ("Covered", "Total"), ("Covered", "Status")):  # Status: unmapped
            for binding in ({}, other):
                platform = FakePlatform(hidden={"Covered_Asset__c"})
                row_id = next(i for i, r in platform.node_mappings["11bItem"]["rows"].items()
                              if r["attribute"] == row_of)
                with self.subTest(row_of=row_of, attribute=attribute, binding=binding):
                    with self.assertRaisesRegex(FAILURES, f"{row_id}.*11n{attribute}"):
                        self.own_row(platform, row_of, contextAttributeId=f"11n{attribute}", **binding)
                    self.assertEqual(platform.writes, [])

    def test_an_id_that_the_definition_read_does_not_have_is_refused(self):
        # Such as its 15-character form: what it is bound to cannot be looked up.
        other_row, other_attribute = {"contextAttributeMappingId": "11Rother"}, {"contextAttributeId": "11nOther"}
        first = {"name": "AssetMap", "contextNodeMappings": [{  # fine by itself, and written first
            "contextNodeMappingId": "11bAsset", "contextNodeId": "11oAsset", "sObjectName": "Asset",
            "mappedContextNodeId": "11oItem"}]}
        for name, more in (("11bOther", {"node_mapping": "11bOther"}), ("11Rother", other_row),
                           ("11nOther", other_attribute), ("11Rother", {**other_row, **other_attribute}),
                           ("11nOther", {"contextAttributeMappingId": None, **other_attribute}),
                           ("no id", {"contextAttributeMappingId": None, "contextAttributeId": None})):
            platform = FakePlatform(hidden={"Covered_Asset__c"})
            with self.subTest(more=more):
                with self.assertRaisesRegex(FAILURES, name):
                    self.own_row(platform, before=[first], **more)
                self.assertEqual(platform.writes, [])

    def test_an_id_in_another_form_is_not_matched(self):
        # 15 characters, or another letter case: two ids can differ in the case of one letter only.
        binding = {"hydrationDetails": {"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]}}
        for change in (str.swapcase, lambda i: i[:15]):
            for what in ("row", "attribute", "node_mapping"):
                platform = FakePlatform(hidden={"Covered_Asset__c"})
                long_id = {"row": "11R00000000000aAAA", "attribute": "11n00000000000aAAA",
                           "node_mapping": "11b00000000000aAAA"}
                rows = platform.node_mappings["11bItem"]["rows"]
                rows[long_id["row"]] = rows.pop(next(i for i, r in rows.items() if r["attribute"] == "Covered"))
                platform.node_mappings[long_id["node_mapping"]] = platform.node_mappings["11bItem"]
                del platform.node_mappings["11bItem"]
                sent = {**long_id, what: change(long_id[what])}
                attributes = {**NODES["11oItem"][1], "Covered": long_id["attribute"]}
                with self.subTest(what=what, sent=sent[what]), \
                        mock.patch.dict(NODES, {"11oItem": ("Item", attributes)}), \
                        self.assertRaisesRegex(FAILURES, f"{sent[what]}.*do not show"):
                    self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
                        {"name": "QuoteMap", "contextNodeMappings": [
                            {"contextNodeMappingId": sent["node_mapping"], "contextNodeId": "11oItem",
                             "sObjectName": "QuoteLineItem", "attributeMappings": [
                                 {"contextAttributeMappingId": sent["row"], "contextAttributeId": sent["attribute"],
                                  "contextInputAttributeName": "Covered", **binding}]}]}]}})
                self.assertEqual(platform.writes, [])

    def test_a_list_with_and_without_node_mapping_ids_is_refused(self):
        # It would go out as one PATCH, with the entry that has no id unchecked.
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        with self.assertRaisesRegex(FAILURES, "without a contextNodeMappingId.*QuoteMap"):
            self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
                {"name": "QuoteMap", "contextNodeMappings": [
                    {"contextNodeMappingId": "11bItem", "contextNodeId": "11oItem", "sObjectName": "QuoteLineItem"},
                    {"contextNodeId": "11oItem", "sObjectName": "QuoteLineItem", "attributeMappings": [
                        {"contextAttributeId": "11nCovered", "contextInputAttributeName": "Covered"}]}]}]}})
        self.assertEqual(platform.writes, [])

    def test_a_context_mapping_that_reads_back_without_node_mappings_does_not_matter(self):
        platform = FakePlatform()
        read = platform.detail

        def detail():
            answer = read()
            answer["contextDefinitionVersionList"][0]["contextMappings"].append(
                {"name": "Shell", "contextMappingId": "11jShell", "contextNodeMappings": None})
            return answer

        platform.detail = detail
        self.apply(platform, self.PLAN)
        self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Status__c")])

    def test_a_plans_own_row_that_replaces_a_hidden_binding_is_named(self):
        # As copied from a read that shows the first of two hops.
        first = {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Product2Id"}
        second = {"sObjectDomain": "Product2", "queryAttribute": "Secret__c"}
        both = {**first, "childDetails": {"contextAttrHydrationDetails": [second]}}
        for sent, said in ((first, True), (both, False)):
            platform = FakePlatform(hidden={"Secret__c"})
            with self.subTest(sent=sent):
                log = self.own_row(platform, "Product", hydrationDetails={"contextAttrHydrationDetails": [sent]})
                self.assertEqual("Replacing the binding of Product" in log, said)
                self.assertEqual(said, len(platform.binding("11bItem", "Product")) == 1)

    def test_a_row_that_gives_only_its_row_id_names_the_hidden_binding_it_replaces(self):
        log = self.own_row(FakePlatform(hidden={"Covered_Asset__c"}), contextAttributeId=None,
                           hydrationDetails={"contextAttrHydrationDetails": [
                               {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]})
        self.assertRegex(log, "Replacing the binding of Covered.*QuoteLineItem.Covered_Asset__c")

    def test_a_row_for_a_mapped_attribute_without_its_row_id_is_refused(self):
        # The platform refuses it, or adds a second row for the attribute (measured on 264).
        same = {"contextAttributeMappingId": None, "hydrationDetails": {"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Covered_Asset__c"}]}}
        for attribute, more in (("Covered", same), ("Covered", {**same, "contextInputAttributeName": None}),
                                ("Note", {"contextAttributeMappingId": None})):  # Note's row is bound to nothing
            platform = FakePlatform(hidden={"Covered_Asset__c"})
            row_id = next(i for i, r in platform.node_mappings["11bItem"]["rows"].items() if r["attribute"] == attribute)
            with self.subTest(attribute=attribute, more=more):
                with self.assertRaisesRegex(
                        FAILURES, rf"{attribute} on ContextNodeMapping 11bItem \(QuoteMap/Item\).*{row_id}.*mappingRules"):
                    self.own_row(platform, attribute, **more)
                self.assertEqual(platform.writes, [])

    def test_for_an_inherited_row_it_says_to_leave_the_row_out(self):
        platform = FakePlatform()
        read = platform.detail

        def detail():
            answer = read()
            for row in answer["contextDefinitionVersionList"][0]["contextMappings"][0]["contextNodeMappings"][0][
                    "attributeMappings"]:
                row["baseReference"] = "/Base__stdctx/mapping/QuoteMap"
            return answer

        platform.detail = detail
        with self.assertRaisesRegex(FAILURES, "Total .*inherited from the standard definition: leave yours out"):
            self.own_row(platform, "Total", contextAttributeMappingId=None)
        self.assertEqual(platform.writes, [])

    def test_a_rule_for_the_same_attribute_finds_the_row_itself(self):
        # So two plans, or one plan twice, can name one attribute; the last binding stays.
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        rows = len(platform.node_mappings["11bItem"]["rows"])
        for field in ("Other__c", "Other__c", "Third__c"):
            self.apply(platform, plan(field_rule("Covered", field)))
            self.assertEqual(platform.binding("11bItem", "Covered"), [("QuoteLineItem", field)])
        self.assertEqual(len(platform.node_mappings["11bItem"]["rows"]), rows)

    def test_a_row_with_its_id_or_for_an_unmapped_attribute_is_sent(self):
        binding = {"hydrationDetails": {"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]}}
        first = {"contextAttributeMappingId": None, "contextAttributeId": "11nStatus",
                 "contextInputAttributeName": "Status"}
        for more in ({}, first):  # both ids of the stored row; an attribute that has no row yet
            with self.subTest(more=more):
                platform = FakePlatform()
                self.own_row(platform, **binding, **more)
                self.assertEqual(len(platform.writes), 1)

    def test_an_attribute_of_a_child_node_can_be_mapped_for_the_first_time(self):
        platform = FakePlatform()
        self.apply(platform, plan({"mappingName": "AssetMap", "contextNode": "Asset", "sObject": "Asset",
                                   "contextAttribute": "AssetQuantity", "sObjectField": "Quantity"}))
        self.assertEqual(platform.binding("11bAsset", "AssetQuantity"), [("Asset", "Quantity")])

    def test_a_plans_own_row_with_a_binding_is_written(self):
        platform = FakePlatform()
        self.own_row(platform, hydrationDetails={"contextAttrHydrationDetails": [
            {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]})
        self.assertEqual(platform.binding("11bItem", "Covered"), [("QuoteLineItem", "Other__c")])

    def test_a_stored_read_that_comes_in_pages_is_read_to_the_end(self):
        platform = FakePlatform(hidden={"Secret__c"}, page_size=1)
        run_task(platform, self.PLAN)
        self.assertEqual(len(platform.binding("11bItem", "Product")), 2)


@on_each_path
class HiddenTraversalRuleTest:
    """A traversal rule for an attribute that is bound already, to fields the user cannot see."""

    def rule(self, **more):
        return plan({**field_rule("Product", "Product2Id", childSObject="Product2",
                                  childSObjectField="Secret__c"), **more})

    def test_hops_that_are_stored_are_not_added_again(self):
        for hidden in ({"Secret__c"}, {"Product2Id"}):
            platform = FakePlatform(hidden=hidden)
            self.apply(platform, self.rule())
            self.assertEqual(platform.writes, [])

    def test_another_hidden_binding_is_not_added_to(self):
        platform, log = FakePlatform(hidden={"Secret__c", "Product2Id"}), ""
        try:
            log = self.apply(platform, self.rule(childSObjectField="Name"))
        except _client.ContextClientError as error:
            log = str(error)
        self.assertEqual(platform.writes, [])
        self.assertIn("Product2.Secret__c", log)


@on_each_path
class MappedDefinitionTest:
    """A context-to-context rule points its node mapping at the definition it reads from."""

    BOTH = plan(context_rule("Item", "Status", "Asset", "AssetStatus"),
                context_rule("Asset", "AssetStatus", "Item", "Total"))

    def definitions(self, platform):
        return {NODES[nm["node"]][0]: nm["definition"] for nm in platform.node_mappings.values()
                if nm["mapping"] == "11jCtx"}

    def sets(self, platform):
        return [w for w in platform.writes if w[1].startswith("sobjects/ContextNodeMapping/")]

    def test_a_new_node_mapping_has_it_after_the_first_apply(self):
        platform = FakePlatform()
        self.apply(platform, self.BOTH)
        self.assertEqual(self.definitions(platform), {"Item": DEFINITION, "Asset": DEFINITION})

    def test_a_second_apply_writes_nothing(self):
        platform = FakePlatform()
        self.apply(platform, self.BOTH)
        platform.writes.clear()
        self.apply(platform, self.BOTH)
        self.assertEqual(platform.writes, [])

    def test_a_node_mapping_without_it_is_repaired_when_another_on_the_mapping_has_it(self):
        platform = FakePlatform()
        self.apply(platform, self.BOTH)
        missing = next(i for i, nm in platform.node_mappings.items()
                       if nm["mapping"] == "11jCtx" and nm["node"] == "11oAsset")
        platform.node_mappings[missing]["definition"] = None
        platform.writes.clear()
        self.apply(platform, self.BOTH)
        self.assertEqual(self.definitions(platform), {"Item": DEFINITION, "Asset": DEFINITION})
        self.assertEqual(len(platform.writes), 1)

    def test_several_rules_on_one_node_mapping_set_it_once(self):
        two = plan(context_rule("Asset", "AssetStatus", "Item", "Total"),
                   context_rule("Asset", "AssetNote", "Item", "Covered"))
        platform = FakePlatform()
        self.apply(platform, two)
        self.assertEqual(len(self.sets(platform)), 1)
        nm_id = self.sets(platform)[0][1].rpartition("/")[2]
        platform.node_mappings[nm_id]["definition"] = None
        platform.writes.clear()
        self.apply(platform, two)
        self.assertEqual(len(platform.writes), 1)

    def test_another_definition_is_left_in_place_with_a_warning(self):
        platform = FakePlatform()
        self.apply(platform, self.BOTH)
        nm = next(nm for nm in platform.node_mappings.values() if nm["mapping"] == "11jCtx")
        nm["definition"] = "Other__stdctx"
        platform.writes.clear()
        log = self.apply(platform, self.BOTH)
        self.assertEqual(platform.writes, [])
        self.assertIn("Other__stdctx", log)

    def test_a_rule_that_was_not_applied_does_not_set_it(self):
        # The source does not exist, so the quote's own node mapping is not mapped from a context.
        platform = FakePlatform()
        with self.assertRaises(FAILURES) as raised:
            self.apply(platform, plan(
                context_rule("Item", "Total", "Asset", "Mistyped", mapping="QuoteMap"),
                context_rule("Item", "Status", "Asset", "Mistyped", mapping="QuoteMap")), verify=True)
        self.assertEqual(platform.writes, [])
        # It names the rules, and does not ask for a definition that does not belong there.
        self.assertRegex(str(raised.exception), "Asset.Mistyped, which the rule for Item.Total in QuoteMap reads")
        self.assertIn("the mapping of Item.Status in QuoteMap", str(raised.exception))
        self.assertNotIn("MappedContextDefinition", str(raised.exception))

    def own_name(self, **answer):
        """Apply a plan whose own ``contextMappingUpdates`` names the definition of a new node mapping."""
        platform = FakePlatform()
        write = platform.write
        platform.write = lambda m, p, b: {**write(m, p, b), **answer}
        self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
            {"name": "CtxMap", "mappedContextDefinitionName": "Other__stdctx", "contextNodeMappings": [
                {"contextNodeId": "11oAsset", "sObjectName": "Asset", "attributeMappings": [
                    {"contextAttributeId": "11nAssetStatus", "contextInputAttributeName": "AssetStatus"}]}]}]}})
        return self.definitions(platform)

    def test_a_definition_the_plan_names_is_set_on_a_new_node_mapping(self):
        self.assertEqual(self.own_name(), {"Asset": "Other__stdctx"})

    def test_an_answer_without_the_new_id_is_not_passed_over(self):
        with self.assertRaisesRegex(FAILURES, "MappedContextDefinition"):
            self.own_name(contextNodeMappings=[])

    def test_a_dry_run_names_the_definition_it_would_set_on_an_existing_node_mapping(self):
        platform = FakePlatform()
        updates = {"contextMappings": [{
            "name": "AssetMap", "mappedContextDefinitionName": "Other__stdctx", "contextNodeMappings": [
                {"contextNodeMappingId": "11bAsset", "contextNodeId": "11oAsset", "sObjectName": "Asset",
                 "mappedContextNodeId": "11oItem"}]}]}
        log = self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": updates}, dry_run=True)
        self.assertEqual(platform.writes, [])
        self.assertRegex(log, "MappedContextDefinition=Other__stdctx on ContextNodeMapping 11bAsset")

    def test_a_dry_run_writes_nothing_and_does_not_fail(self):
        platform = FakePlatform()
        self.apply(platform, self.BOTH, dry_run=True)
        self.assertEqual(platform.writes, [])


@on_each_path
class VerifyTest:
    def test_a_stored_binding_the_get_hides_is_not_reported_as_missing(self):
        platform = FakePlatform(hidden={"Status__c"})
        log = self.apply(platform, plan(field_rule("Status", "Status__c")), verify=True)
        self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Status__c")])
        self.assertNotIn("missing hydration detail", log)
        self.assertRegex(log, "Item.Status in QuoteMap.*QuoteLineItem.Status__c.*not show")

    def test_a_binding_to_a_field_that_does_not_exist_fails_the_run(self):
        # The platform accepts it, and stores the attribute bound to nothing (measured on 264).
        for verify in (False, True):
            platform = FakePlatform()
            write = platform.write

            def drop(method, path, body):
                answer = write(method, path, body)
                platform.row("11bItem", "Status")["hops"] = []
                return answer

            platform.write = drop
            with self.subTest(verify=verify), self.assertRaisesRegex(
                    FAILURES, r"Missing: the binding of Item.Status in QuoteMap.*QuoteLineItem\.Status__c.*exist"):
                self.apply(platform, plan(field_rule("Status", "Status__c")), verify=verify)

    def test_a_name_that_does_not_resolve_fails_the_run(self):
        # Each is skipped with a warning on the way; the rest of the plan is written.
        good = field_rule("Status", "Status__c")
        for more, named in (
                ({"mappingRules": [good, {**good, "mappingName": "Mistyped"}]}, "context mapping Mistyped"),
                ({"mappingRules": [good, {**good, "contextNode": "Mistyped"}]}, "the mapping of Mistyped.Status"),
                ({"mappingRules": [good, {**good, "contextAttribute": "Mistyped"}]}, "the mapping of Item.Mistyped"),
                ({"contextAttributesByName": [{"nodeName": "Mistyped", "name": "A"}]}, "attribute Mistyped.A"),
                ({"contextTagsByName": [{"nodeName": "Mistyped", "name": "T"}]}, "tag Mistyped:T"),
                ({"contextTagsByName": [{"nodeName": "Item", "attributeName": "Mistyped", "name": "T"}]},
                 "tag Item.Mistyped:T")):
            platform = FakePlatform()
            with self.subTest(named=named):
                with self.assertRaisesRegex(FAILURES, f"does not hold all that the plan names. Missing: .*{named}"):
                    self.apply(platform, {**plan(good), **more})
                self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Status__c")])

    def test_a_tag_of_a_node_is_looked_for_on_the_node(self):
        tags = {**plan(), "contextTagsByName": [{"nodeName": "Item", "name": "ItemTag"}]}
        platform = FakePlatform()
        read = platform.detail
        platform.write = lambda method, path, body: {"isSuccess": True}  # the tag does not take effect
        with self.assertRaisesRegex(FAILURES, "Missing: tag Item:ItemTag"):
            self.apply(platform, tags)

        def detail():
            answer = read()
            for node in answer["contextDefinitionVersionList"][0]["contextNodes"]:
                if node["name"] == "Item":
                    node["tags"] = [{"name": "ItemTag"}]
            return answer

        platform.detail = detail
        self.apply(platform, tags)

    def test_a_dry_run_does_not_ask_for_what_it_did_not_write(self):
        platform = FakePlatform()
        self.apply(platform, plan(field_rule("Status", "Status__c")), dry_run=True)
        self.assertEqual(platform.writes, [])

    def test_a_rule_that_is_skipped_on_purpose_is_not_missing(self):
        platform = FakePlatform()
        attributes = {**NODES["11oItem"][1], "TransactionType": "11nTransactionType"}
        with mock.patch.dict(NODES, {"11oItem": ("Item", attributes)}):
            self.apply(platform, plan(field_rule("TransactionType", "Type"), field_rule("Status", "Status__c")))
        self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Status__c")])

    def test_a_traversal_that_holds_only_its_first_hop_fails_the_run(self):
        platform = FakePlatform()
        write = platform.write

        def drop(method, path, body):
            answer = write(method, path, body)
            row = platform.row("11bItem", "Status")
            row["hops"] = row["hops"][:1]
            return answer

        platform.write = drop
        rule = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        with self.assertRaisesRegex(FAILURES, r"second hop of Item\.Status in QuoteMap .*Product2Id -> Product2\.Family"):
            self.apply(platform, plan(rule))

    def test_a_stored_binding_to_a_field_the_org_lacks_fails_the_run(self):
        platform = FakePlatform.lacking("Nope__c")
        rule = field_rule("Status", "Nope__c")
        for _ in range(2):  # the second run finds the row and leaves it
            with self.assertRaisesRegex(FAILURES, r"the field QuoteLineItem\.Nope__c, which Item\.Status in QuoteMap is mapped to\. "):
                self.apply(platform, plan(rule))
        hop = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Nope__c"}
        with self.assertRaisesRegex(FAILURES, r"Product2\.Nope__c, which Item\.Status in QuoteMap is mapped to \(.*attr-mapping 'QuoteMap/Item\.Status'\)"):
            self.apply(FakePlatform.lacking("Nope__c"), plan(hop))

    def test_a_field_without_access_is_not_reported_as_missing(self):
        self.apply(FakePlatform(hidden={"Hidden__c"}), plan(field_rule("Status", "Hidden__c")))
        for first in ("Product2Id", "Product2"):  # the field, or its relationship name
            with self.subTest(first=first):
                self.apply(FakePlatform(hidden={"Family"}), plan(
                    {**field_rule("Status", first), "childSObject": "Product2", "childSObjectField": "Family"}))

    def test_a_hidden_relationship_name_as_the_field_to_bind_is_reported_as_missing(self):
        # The fixture hides the binding, so the catalog is asked. On 264 the two names tried were shown: see the next test.
        hop = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Product2"}
        for rule, named in ((field_rule("Status", "Product2"), r"QuoteLineItem\.Product2"), (hop, r"Product2\.Product2")):
            with self.subTest(named=named):
                with self.assertRaisesRegex(FAILURES, rf"the field {named}, which Item\.Status in QuoteMap"):
                    self.apply(FakePlatform(hidden={"Product2"}), plan(rule))

    def test_a_relationship_name_in_a_binding_that_the_read_shows_is_not_looked_up(self):
        hop = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Product2"}
        for rule in (field_rule("Status", "Product2"), hop):
            with self.subTest(rule=rule):
                platform = FakePlatform()
                soql, asked = platform.soql, []
                platform.soql = lambda query: asked.append(query) or soql(query)
                self.apply(platform, plan(rule))
                self.assertEqual([q for q in asked if "EntityParticle" in q], [])

    def test_a_field_without_a_relationship_name_does_not_make_one_named_none(self):
        # Every org has fields whose RelationshipName is null, such as Name.
        for first in ("None", "none", "Nope"):
            rule = {**field_rule("Status", first), "childSObject": "Product2", "childSObjectField": "Family"}
            with self.subTest(first=first):
                with self.assertRaisesRegex(FAILURES, rf"the field QuoteLineItem\.{first}, which Item\.Status in QuoteMap"):
                    self.apply(FakePlatform.lacking(first), plan(rule))

    def test_a_rule_that_names_no_field_asks_nothing_of_a_hidden_binding(self):
        no_field = {k: v for k, v in field_rule("Total", "").items() if k != "sObjectField"}
        for rule in (no_field, context_rule("Item", "Total", "Asset", "AssetStatus", mapping="QuoteMap")):
            with self.subTest(rule=rule):
                self.apply(FakePlatform(hidden={"TotalPrice"}), plan(rule))

    def test_with_two_node_mappings_for_a_node_a_traversal_is_stored_on_the_first(self):
        rule = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        hops = [("QuoteLineItem", "Product2Id"), ("Product2", "Family")]
        for hidden in (set(), {"Family"}, {"Product2Id"}):
            with self.subTest(hidden=hidden):
                platform = FakePlatform(hidden=hidden)
                platform.add_node_mapping("11jQuote", "11oItem", "QuoteLineItem", "11bSecond", {})
                self.apply(platform, plan(rule))
                self.assertEqual(platform.binding("11bItem", "Status"), hops)
                self.assertEqual(platform.node_mappings["11bSecond"]["rows"], {})

    def test_a_second_node_mapping_with_half_the_traversal_does_not_fail_the_run(self):
        platform = FakePlatform()
        platform.add_node_mapping("11jQuote", "11oItem", "QuoteLineItem", "11bSecond", {
            "Product": [("QuoteLineItem", "Product2Id")]})
        self.apply(platform, plan(
            {**field_rule("Product", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Secret__c"}))
        self.assertEqual(platform.writes, [])

    def test_an_empty_row_does_not_hide_that_another_node_mapping_has_half_a_traversal(self):
        platform = FakePlatform()
        platform.row("11bItem", "Product")["hops"].pop()
        platform.add_node_mapping("11jQuote", "11oItem", "QuoteLineItem", "11bSecond", {"Product": []})
        rule = {**field_rule("Product", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Secret__c"}
        result = _payload.plan_verification(platform.detail(), plan(rule))
        self.assertEqual([r["contextAttribute"] for r in result["half_bound"]], ["Product"])

    def test_an_input_only_rule_does_not_answer_for_the_second_hop_of_a_traversal(self):
        # Both rules belong to the row of the second node mapping, which holds the first hop alone.
        traversal = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        input_only = {k: v for k, v in field_rule("Status", "", sObject="Cache").items() if k != "sObjectField"}
        for keeps, rules in ((False, (traversal,)), (False, (traversal, input_only)), (False, (input_only, traversal)),
                             (True, (traversal, input_only)), (True, (input_only, traversal)), (True, (input_only,))):
            platform = FakePlatform()
            platform.add_node_mapping("11jQuote", "11oItem", "Cache", "11bCache", {
                "Status": [("QuoteLineItem", "Product2Id")]})
            write = platform.write

            def drop(method, path, body):
                answer = write(method, path, body)
                row = platform.row("11bCache", "Status")
                row["hops"] = row["hops"][:1]
                return answer

            platform.write = write if keeps else drop
            with self.subTest(keeps=keeps, rules=[r["sObject"] for r in rules]):
                if keeps:
                    self.apply(platform, plan(*rules))
                    continue
                with self.assertRaisesRegex(FAILURES, r"second hop of Item\.Status in QuoteMap .*-> Product2\.Family"):
                    self.apply(platform, plan(*rules))
                self.assertEqual([path for _, path, _ in platform.writes], ["sobjects/ContextAttrHydrationDetail"])

    def test_a_second_row_with_the_whole_traversal_answers_for_the_half_one(self):
        platform = FakePlatform()
        platform.node_mappings["11bItem"]["rows"][platform.new_id("11R")] = {
            "attribute": "Product", "hops": [(platform.new_id("11P"), "QuoteLineItem", "Product2Id")], "context": []}
        rule = {**field_rule("Product", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Secret__c"}
        for _ in range(2):  # the half row last, then first
            self.assertEqual(_payload.plan_verification(platform.detail(), plan(rule))["half_bound"], [])
            rows = platform.node_mappings["11bItem"]["rows"]
            platform.node_mappings["11bItem"]["rows"] = dict(reversed(list(rows.items())))

    def two_rows(self, *rows):
        """A platform whose node mapping has these rows for Status, each as its hops."""
        platform = FakePlatform()
        for hops in rows:
            platform.node_mappings["11bItem"]["rows"][platform.new_id("11R")] = {
                "attribute": "Status", "hops": [(platform.new_id("11P"), *hop) for hop in hops], "context": []}
        return platform

    def test_only_a_row_with_the_requested_chain_answers_for_another_row(self):
        first, second, other = ("QuoteLineItem", "Product2Id"), ("Product2", "Family"), ("QuoteLineItem", "Status__c")
        traversal = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        for rule, lacking, chain, section in ((traversal, [first], [first, second], "half_bound"),
                                              (traversal, [], [first, second], "unbound"),
                                              (field_rule("Status", "Product2Id"), [], [first], "unbound")):
            for answer, reported in ((chain, []), ([other], [rule]), ([first, ("Product2", "Name")], [rule])):
                for rows in ((lacking, answer), (answer, lacking)):
                    with self.subTest(rows=rows, rule=rule):
                        result = _payload.plan_verification(self.two_rows(*rows).detail(), plan(rule))
                        self.assertEqual(result[section], reported)

    def test_an_unrelated_row_does_not_hide_a_second_hop_that_was_not_stored(self):
        first, other = [("QuoteLineItem", "Product2Id")], [("QuoteLineItem", "Status__c")]
        rule = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        for rows in ((first, other), (other, first)):
            platform = self.two_rows(*rows)
            write = platform.write

            def drop(method, path, body):
                answer = write(method, path, body)
                for row in platform.node_mappings["11bItem"]["rows"].values():
                    row["hops"] = row["hops"][:1]
                return answer

            platform.write = drop
            with self.subTest(rows=rows):
                with self.assertRaisesRegex(FAILURES, r"second hop of Item\.Status in QuoteMap .*-> Product2\.Family"):
                    self.apply(platform, {**plan(rule), "activate": True})
                self.assertEqual([path for _, path, _ in platform.writes], ["sobjects/ContextAttrHydrationDetail"])

    def test_context_rules_of_one_node_mapping_may_name_its_object_or_not(self):
        for first, second in (({}, {"sObject": "quotelineitem"}), ({"sObject": "QuoteLineItem"}, {})):
            with self.subTest(first=first, second=second):
                platform = FakePlatform()
                platform.node_mappings["11bItem"]["rows"].clear()
                self.apply(platform, plan(
                    {**context_rule("Item", "Total", "Asset", "AssetStatus", mapping="QuoteMap"), **first},
                    {**context_rule("Item", "Note", "Asset", "AssetNote", mapping="QuoteMap"), **second}))
                self.assertTrue(platform.row("11bItem", "Total")["context"])
                self.assertTrue(platform.row("11bItem", "Note")["context"])
                sent = [nm for _, path, body in platform.writes if path.endswith("context-node-mappings")
                        for nm in body["contextNodeMappings"]]
                self.assertEqual([nm["sObjectName"].casefold() for nm in sent], ["quotelineitem"])

    def test_with_two_node_mappings_for_a_node_the_check_reads_the_one_that_was_written(self):
        platform = FakePlatform(hidden={"Hidden__c"})
        platform.add_node_mapping("11jQuote", "11oItem", "Quote", "11bSecond", {})
        self.apply(platform, plan(field_rule("Status", "Hidden__c")))
        self.assertEqual(platform.binding("11bItem", "Status"), [("QuoteLineItem", "Hidden__c")])
        platform = FakePlatform()
        platform.add_node_mapping("11jQuote", "11oItem", "Quote", "11bSecond", {})
        self.apply(platform, plan(context_rule("Item", "Status", "Asset", "AssetStatus", mapping="QuoteMap")))
        self.assertEqual({i: platform.node_mappings[i]["definition"] for i in ("11bItem", "11bSecond")},
                         {"11bItem": DEFINITION, "11bSecond": None})

    def test_a_read_without_a_version_fails_the_run(self):
        platform = FakePlatform()
        platform.detail = lambda: {"isSuccess": True, "contextDefinitionId": CONTEXT_ID, "contextDefinitionVersionList": []}
        with self.assertRaisesRegex(FAILURES, "no version of the definition"):
            self.apply(platform, {"developerName": DEFINITION, "contextTagsByName": [{"nodeName": "Item", "name": "T"}]})

    def test_the_name_in_a_raw_update_is_only_a_label(self):
        platform = FakePlatform()
        read = platform.detail
        platform.detail = lambda: {**read(), "isActive": False}
        platform.write = lambda method, path, body: {"isSuccess": True}
        self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
            {"name": "Quote entities", "contextMappingId": "11jQuote", "isDefault": True}]}})

    def test_a_binding_on_either_of_two_node_mappings_answers_the_rule(self):
        platform = FakePlatform()
        platform.add_node_mapping("11jQuote", "11oItem", "Quote", "11bSecond", {"Total": []})
        # The rule goes to the first one, where the binding is stored; the row on the second is bound to nothing.
        platform.write = lambda method, path, body: {"isSuccess": True}
        self.apply(platform, plan(field_rule("Total", "TotalPrice")))

    def test_an_attribute_that_is_bound_to_something_else_does_not_fail_the_run(self):
        # It is left as it was, with a warning: another plan or a user may have bound it.
        platform = FakePlatform()
        before = platform.content()
        self.apply(platform, plan(context_rule("Item", "Total", "Asset", "AssetStatus", mapping="QuoteMap")))
        self.assertEqual(platform.content(), before)

    def test_a_context_rule_is_not_reported_as_missing_a_field(self):
        platform = FakePlatform()
        log = self.apply(platform, plan(context_rule("Asset", "AssetStatus", "Item", "Total")), verify=True)
        self.assertNotIn("missing hydration detail", log)
        self.assertNotIn("MappedContextDefinition NOT", log)

    def test_a_node_mapping_that_does_not_name_its_definition_is_reported(self):
        platform = FakePlatform()
        write = platform.write

        def ignore(method, path, body):
            return {} if path.startswith("sobjects/ContextNodeMapping/") else write(method, path, body)

        platform.write = ignore
        with self.assertRaisesRegex(FAILURES, "Missing: the MappedContextDefinition of CtxMap/Asset"):
            self.apply(platform, plan(context_rule("Asset", "AssetStatus", "Item", "Total")))

    def test_a_node_mapping_that_names_another_definition_is_reported(self):
        platform = FakePlatform()
        rules = plan(context_rule("Asset", "AssetStatus", "Item", "Total"))
        self.apply(platform, rules)
        next(nm for nm in platform.node_mappings.values() if nm["mapping"] == "11jCtx")["definition"] = "Other"
        self.assertRegex(self.apply(platform, rules, verify=True),
                         r"MappedContextDefinition NOT.*CtxMap/Asset \(it is Other\)")

    def test_a_context_rule_whose_row_is_bound_to_nothing_is_reported(self):
        platform = FakePlatform()
        rules = plan(context_rule("Asset", "AssetStatus", "Item", "Total"))
        self.apply(platform, rules)
        nm_id = next(i for i, nm in platform.node_mappings.items() if nm["mapping"] == "11jCtx")
        platform.row(nm_id, "AssetStatus")["context"] = []
        with self.assertRaisesRegex(FAILURES, r"the binding of Asset.AssetStatus in CtxMap.*asks for Item\.Total"):
            self.apply(platform, rules)

    def test_what_differs_from_the_plan_is_reported(self):
        platform = FakePlatform()
        platform.write = lambda method, path, body: {}  # nothing takes effect
        log = self.apply(platform, plan(field_rule("Total", "ListPrice")), verify=True)
        self.assertRegex(log, "(?s)(binding differs from the plan|binding MISMATCH).*Total")
        with self.assertRaisesRegex(FAILURES, "Missing: context mapping Absent"):
            self.apply(platform, {"developerName": DEFINITION, "contextMappings": {
                "contextMappings": [{"name": "Absent"}]}})


@on_each_path
class UnsafePayloadTest:
    """What is refused before the first of the mapping updates is written."""

    def refused(self, platform, plan_, *named):
        with self.assertRaises(FAILURES) as raised:
            self.apply(platform, plan_)
        for text in named:
            self.assertIn(text, str(raised.exception))
        self.assertEqual(platform.writes, [])

    @staticmethod
    def entry(attribute, node="Item", **more):
        node_id = {"Item": "11oItem", "Asset": "11oAsset"}[node]
        return {"contextNodeMappingId": f"11b{node}", "contextNodeId": node_id,
                "sObjectName": "QuoteLineItem", "attributeMappings": [{
                    "contextAttributeId": f"11n{attribute}", "contextInputAttributeName": attribute,
                    "hydrationDetails": {"contextAttrHydrationDetails": [
                        {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}]}, **more}]}

    @staticmethod
    def updates(*mappings):
        return {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
            {"name": "QuoteMap", "contextNodeMappings": node_maps} for node_maps in mappings]}}

    def test_two_entries_for_one_node_mapping(self):
        # Each is filled up from the same read, so the second would send back what the first replaced.
        status, other = self.entry("Status"), self.entry("Status")
        for mappings in (([status, other],), ([status], [other])):
            with self.subTest(entries=[len(m) for m in mappings]):
                self.refused(FakePlatform(), self.updates(*mappings), "more than one entry", "11bItem", "QuoteMap/Item")

    def test_rules_for_one_node_mapping_with_different_objects(self):
        self.refused(FakePlatform(), plan(field_rule("Status", "Status__c"),
                                          {**field_rule("Total", "Amount"), "sObject": "Quote"}),
                     "more than one entry", "QuoteMap/Item", "same sObject")

    def test_one_attribute_twice(self):
        entry = self.entry("Status")
        entry["attributeMappings"] *= 2
        self.refused(FakePlatform(), self.updates([entry]), "11nStatus", "more than once")
        self.refused(FakePlatform(), plan(field_rule("Status", "A__c"), field_rule("Status", "B__c")),
                     "Item.Status", "more than once")

    def test_two_traversal_rules_for_one_attribute(self):
        # These are bound after the node-mapping write, so the check of its rows does not see them.
        rule = {**field_rule("Status", "Product2Id"), "childSObject": "Product2", "childSObjectField": "Family"}
        self.refused(FakePlatform(), plan(rule, {**rule, "sObject": "quotelineitem"}),
                     "QuoteMap/Item.Status", "more than once")

    def test_a_new_node_mapping_is_checked_as_an_existing_one_is(self):
        def new(attribute, **more):
            return {**self.entry(attribute, **more), "contextNodeMappingId": None}
        twice = new("Status")
        twice["attributeMappings"] *= 2
        one = {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}
        for entry, named in ((twice, ("11nStatus", "more than once")),
                             (new("AssetQuantity"), ("11nAssetQuantity", "node Asset")),
                             (new("Status", hydrationDetails=[one]), ("11nStatus", "must be an object that holds lists"))):
            with self.subTest(named=named):
                self.refused(FakePlatform(), self.updates([entry]), *named)

    def test_the_ids_of_a_new_node_mapping_are_checked_before_any_is_written(self):
        """A valid new node mapping comes first, in an entry of its own: it would stay if the second were refused later."""
        def new(node="11oItem", *rows):
            return {"contextNodeId": node, "sObjectName": "QuoteLineItem", "attributeMappings": [
                {**self.entry("Status")["attributeMappings"][0], "contextAttributeMappingId": None,
                 "contextAttributeId": i} for i in rows]}

        def apply(platform, second, **more):
            for name in ("M1", "M2"):
                platform.mappings[f"11j{name}"] = name
            return self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
                {"name": "M1", "contextNodeMappings": [new("11oItem", "11nStatus")]},
                {"name": "M2", "contextNodeMappings": [second]}]}}, **more)

        for second, named in ((new("11oItem", "11nStatu"), "ContextAttribute 11nStatu on"),
                              (new("11oItem", "11nGone"), "ContextAttribute 11nGone on"),
                              (new("11oItem", "11nStatus", "11nStatu"), "ContextAttribute 11nStatu on"),
                              (new("11oItem", None), "an attribute mapping with no id"),
                              (new("11oIte", "11nStatus"), "ContextNode 11oIte"),
                              (new("11oGone"), "ContextNode 11oGone")):
            for dry_run in (False, True):
                platform = FakePlatform()
                with self.subTest(named=named, dry_run=dry_run):
                    with self.assertRaisesRegex(FAILURES, f"{named}.*None of these mapping updates was sent"):
                        apply(platform, second, dry_run=dry_run)
                    self.assertEqual(platform.writes, [])
        for second in (new("11oItem", "11nStatus", "11nTotal"), new("11oAsset", "11nAssetStatus"), new("11oItem")):
            platform = FakePlatform()
            with self.subTest(second=second):
                apply(platform, second)
                self.assertEqual(len(platform.writes), 2)

    def test_the_ids_of_a_new_node_mapping_are_not_checked_without_a_definition_to_read(self):
        platform = FakePlatform()  # as in a dry run that would create the definition
        platform.detail = lambda: {"isSuccess": True, "contextDefinitionId": CONTEXT_ID, "contextDefinitionVersionList": []}
        entry = {**self.entry("Status"), "contextNodeMappingId": None}
        self.apply(platform, {"developerName": DEFINITION, "contextMappingUpdates": {"contextMappings": [
            {"contextMappingId": "11jQuote", "contextNodeMappings": [entry]}]}}, dry_run=True)

    def test_an_attribute_of_another_node(self):
        self.refused(FakePlatform(), self.updates([self.entry("AssetQuantity")]),
                     "11nAssetQuantity", "QuoteMap/Item", "node Asset")

    def test_either_of_two_node_mappings_on_one_node_can_be_updated(self):
        # Some standard definitions map one node twice in one context mapping.
        for nm_id in ("11bItem", "11bSecond"):
            platform = FakePlatform()
            platform.add_node_mapping("11jQuote", "11oItem", "QuoteLineItem", "11bSecond", {})
            entry = {**self.entry("Status"), "contextNodeMappingId": nm_id}
            with self.subTest(node_mapping=nm_id):
                self.apply(platform, self.updates([entry]))
                self.assertEqual(platform.binding(nm_id, "Status"), [("QuoteLineItem", "Other__c")])

    def test_hydration_details_that_hold_no_list(self):
        one = {"sObjectDomain": "QuoteLineItem", "queryAttribute": "Other__c"}
        for details in ({"contextAttrHydrationDetails": one}, [one], "Other__c"):
            with self.subTest(details=details):
                self.refused(FakePlatform(), self.updates([self.entry("Status", hydrationDetails=details)]),
                             "11nStatus", "must be an object that holds lists")


class AddMappingTest(unittest.TestCase):
    """``mutate_context.py --add-mapping`` on an attribute bound to a field the user cannot see."""

    def plan(self, field):
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        return ContextMutator(Transport(platform)).plan_add_mapping(
            platform.detail(), "Item.Covered", "QuoteMap", field)

    def test_the_same_field_is_already_bound(self):
        self.assertTrue(self.plan("Covered_Asset__c")["noop"])

    def test_a_traversal_that_starts_at_the_field_is_a_conflict_not_a_no_op(self):
        platform = FakePlatform()
        with self.assertRaisesRegex(MutatePreflightError, r"QuoteLineItem\.Product2Id -> Product2\.Secret__c"):
            ContextMutator(Transport(platform)).plan_add_mapping(
                platform.detail(), "Item.Product", "QuoteMap", "Product2Id")

    def test_letter_case_is_not_another_field(self):
        self.assertTrue(self.plan("covered_asset__C")["noop"])

    def test_another_field_is_a_conflict_not_a_repair(self):
        with self.assertRaisesRegex(MutatePreflightError, "Covered_Asset__c"):
            self.plan("Other__c")


class ReaderTest(unittest.TestCase):
    """The read-only scripts say what is stored, and that the GET hides it."""

    def output(self, module, *argv):
        platform, out = FakePlatform(hidden={"Covered_Asset__c"}), io.StringIO()
        with mock.patch.object(module, "connect_get", lambda *a, **k: platform.detail()), \
                mock.patch.object(_client, "soql_query", lambda q, **k: platform.soql(q)), \
                contextlib.redirect_stdout(out):
            self.assertEqual(module.main(["--target-org", "x", "--id", CONTEXT_ID, *argv]), 0)
        return out.getvalue()

    def test_describe_names_the_field_and_marks_it(self):
        line = next(x for x in self.output(describe_context).splitlines() if "Covered (in=" in x)
        self.assertRegex(line, r"QuoteLineItem\.Covered_Asset__c.*not shown")

    def test_trace_finds_the_field_and_marks_it(self):
        self.assertRegex(self.output(trace_context, "--field", "Covered_Asset__c"),
                         r"QuoteMap: QuoteLineItem\.Covered_Asset__c.*not shown")

    def test_a_standard_definition_is_said_to_have_no_stored_rows(self):
        detail = {"contextDefinitionId": "SalesTransactionContext__stdctx", "contextDefinitionVersionList": [{
            "contextMappings": [{"contextNodeMappings": [{
                "contextNodeMappingId": "SalesTransactionContext__stdctx/version/QuoteEntitiesMapping/Item",
                "attributeMappings": [{"contextAttributeName": "Status"}]}]}]}]}
        err = io.StringIO()
        with mock.patch.object(_client, "soql_query", side_effect=AssertionError("queried")), \
                contextlib.redirect_stderr(err):
            self.assertEqual(_stored.show_stored_bindings(detail, "x", "68.0"), detail)
        self.assertIn("standard definition", err.getvalue())

    def test_diff_compares_what_is_stored(self):
        platform = FakePlatform(hidden={"Covered_Asset__c"})
        with mock.patch.object(diff_context, "connect_get", lambda *a, **k: platform.detail()), \
                mock.patch.object(_client, "soql_query", lambda q, **k: platform.soql(q)):
            model = diff_context._fetch_model(DEFINITION, "x", "68.0", {DEFINITION: CONTEXT_ID})
        self.assertEqual(model["mappings"]["QuoteMap"]["nodes"]["Item"]["attributes"]["Covered"]["hydration"],
                         ["QuoteLineItem.Covered_Asset__c"])


class CreateFlowTest(unittest.TestCase):
    """The script's create flow shares its mapping step with the additive one; the task's does not."""

    def test_a_new_node_mapping_has_its_definition(self):
        platform = FakePlatform()
        run_task(platform, plan(context_rule("Asset", "AssetStatus", "Item", "Total")), create=True)
        self.assertEqual([nm["definition"] for nm in platform.node_mappings.values()
                          if nm["mapping"] == "11jCtx"], [DEFINITION])


class StoredReadTest(unittest.TestCase):
    """The reads that both paths share."""

    def test_many_ids_are_asked_for_in_several_queries(self):
        asked = []

        def soql(query):
            ids = re.findall(r"'([^']+)'", query)
            asked.append(len(ids))
            return [{"Id": i, "MappedContextDefinition": None} for i in ids]

        self.assertEqual(len(_stored.mapped_definitions([f"11b{n}" for n in range(450)], soql)), 450)
        self.assertEqual(sum(asked), 450)
        self.assertLessEqual(max(asked), 200)

    def test_a_node_mapping_that_cannot_be_read_is_an_error(self):
        with self.assertRaisesRegex(_client.ContextClientError, "11bGone"):
            _stored.mapped_definitions(["11bGone"], lambda query: [])

    def test_an_attribute_mapping_with_no_stored_row_is_an_error(self):
        # Even one the GET shows as unbound: the binding may be hidden.
        with self.assertRaisesRegex(_client.ContextClientError, "Note"):
            _stored.with_stored_bindings(FakePlatform().detail(), lambda query: [])

    def test_letter_case_is_not_a_difference(self):
        platform = FakePlatform()

        def soql(query):
            rows = platform.soql(query)
            for hop in (h for r in rows for h in (r["ContextAttrHydrationDetails"] or {}).get("records", [])):
                hop["QueryAttribute"] = hop["QueryAttribute"].upper()
            return rows

        self.assertEqual(_stored.with_stored_bindings(platform.detail(), soql), platform.detail())


class SoqlQueryTest(unittest.TestCase):
    def test_every_page_of_an_answer_is_read(self):
        pages = {"query?q=": {"records": [1], "done": False, "nextRecordsUrl": "/services/data/v68.0/query/01g-1"},
                 "query/01g-1": {"records": [2], "done": True}}

        def request(method, path, body=None, **kwargs):
            return next(page for prefix, page in pages.items() if path.startswith(prefix))

        with mock.patch.object(_client, "connect_request", request):
            self.assertEqual(_client.soql_query("SELECT Id FROM X", target_org="x"), [1, 2])

    def test_a_refused_query_is_not_read_as_no_rows(self):
        refused = [{"errorCode": "INVALID_SESSION_ID", "message": "no"}]
        with mock.patch.object(_client, "connect_request", lambda *a, **k: refused):
            with self.assertRaisesRegex(_client.ContextClientError, "INVALID_SESSION_ID"):
                _client.soql_query("SELECT Id FROM X", target_org="x")

    def test_a_refused_list_is_not_read_as_no_definition_of_that_name(self):
        refused = [{"errorCode": "INVALID_SESSION_ID", "message": "no"}]
        with mock.patch.object(_client, "connect_request", lambda *a, **k: refused):
            for read in (lambda: _resolve.resolve_definition_id("Ctx", target_org="x"),
                         lambda: diff_context._definition_index("x", "68.0")):
                with self.assertRaisesRegex(_client.ContextClientError, "INVALID_SESSION_ID"):
                    read()
            with contextlib.redirect_stderr(io.StringIO()) as printed:
                self.assertEqual(list_contexts.main(["--target-org", "x"]), 1)
            self.assertIn("INVALID_SESSION_ID", printed.getvalue())

    def test_a_listed_row_is_the_definition_only_with_an_id_in_an_accepted_answer(self):
        row = {"developerName": "Ctx"}
        for answer, says in (({"isSuccess": True, "contextDefinitionList": [row]}, "without an id"),
                             ({"isSuccess": False, "contextDefinitionList": [{**row, "contextDefinitionId": "11O"}]},
                              "did not list")):
            with self.subTest(says=says), mock.patch.object(_client, "connect_request", lambda *a, **k: answer):
                with self.assertRaisesRegex(_client.ContextClientError, says):
                    _resolve.resolve_definition_id("Ctx", target_org="x")
        for answer, expected in (({"contextDefinitionList": [row, {**row, "contextDefinitionId": "11O"}]}, "11O"),
                                 ({"contextDefinitionList": []}, None)):
            with self.subTest(expected=expected), mock.patch.object(_client, "connect_request", lambda *a, **k: answer):
                self.assertEqual(_resolve.resolve_definition_id("Ctx", target_org="x"), expected)


if __name__ == "__main__":
    unittest.main()
