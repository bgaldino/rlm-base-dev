#!/usr/bin/env python3
"""Unit tests for the runtime Context Service modules (_runtime, _resolve).

Self-contained — no pytest (matches this repo's lightweight test convention; see
tests/skills/context-service/test_context_payload.py). Run from the repo root with base Python:

    python tests/skills/context-service/test_context_runtime.py

Exits 0 when all checks pass, 1 otherwise.

Coverage: the pure body-builders and query-result shaping in ``_runtime`` (no
network), the ``_resolve`` mapping selection, the hydration skeleton, and the
``RuntimeSession`` dry-run contract — the last exercised through a
``FakeTransport`` that records every call as ``(method, path, body, dry_run)`` and
returns canned responses, so no org is touched.
"""
import argparse
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "context-service", "scripts"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

import context_service._runtime as _runtime  # noqa: E402
import context_service._resolve as _resolve  # noqa: E402
import list_context_interfaces as lci  # noqa: E402
import context_session  # noqa: E402
import persist_context_instance  # noqa: E402
from unittest import mock  # noqa: E402



harness = Harness("runtime")
check = harness.check


# --------------------------------------------------------------------------- #
# FakeTransport — records calls, mirrors _apply.Transport.request signature
# --------------------------------------------------------------------------- #

class FakeTransport:
    """Mirror of _apply.Transport for offline tests.

    ``dry_run`` is the bound session flag; ``request`` honors a per-call override
    (``dry_run=None`` inherits, matching the real transport). Records every call;
    ``responses`` maps a path substring → canned return value.
    """

    def __init__(self, dry_run=False, responses=None, soql_results=None):
        self.dry_run = dry_run
        self.logger = lambda *a, **k: None
        self.calls = []
        self.responses = responses or {}
        # ``soql_results`` is a list of per-call return values (each a list of
        # record dicts). Successive ``soql`` calls consume the list in order; the
        # last entry is repeated once exhausted, so a single-element list models a
        # tracker that is already terminal. ``soql_calls`` counts invocations.
        self.soql_results = list(soql_results) if soql_results is not None else None
        self.soql_calls = 0
        self.soql_queries = []

    def request(self, method, path, body=None, *, dry_run=None):
        effective = self.dry_run if dry_run is None else dry_run
        self.calls.append((method, path, body, effective))
        if effective and method not in ("GET", "HEAD"):
            return {}  # transport-layer mutation skip
        # Prefer the most-specific matching needle: the one that appears
        # furthest right in the path, so a broad prefix like "connect/contexts"
        # does not shadow the deeper "connect/contexts/persist-records".
        best = None  # (start_index, needle, resp)
        for needle, resp in self.responses.items():
            idx = path.find(needle)
            if idx >= 0 and (best is None or idx > best[0]):
                best = (idx, needle, resp)
        return best[2] if best else {}

    def sobject(self, method, sobject, record_id=None, body=None, *, dry_run=None):
        effective = self.dry_run if dry_run is None else dry_run
        self.calls.append((method, f"sobjects/{sobject}", body, effective))
        return {}

    def soql(self, query):
        self.soql_calls += 1
        self.soql_queries.append(query)
        if self.soql_results is None:
            return []
        idx = min(self.soql_calls - 1, len(self.soql_results) - 1)
        return self.soql_results[idx]


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

def _detail_with_mappings():
    """A minimal definition detail: one active version, two mappings + nodes."""
    return {
        "contextDefinitionId": "11O000000000001",
        "isActive": True,
        "contextDefinitionVersionList": [
            {
                "isActive": True,
                "contextNodes": [
                    {
                        "name": "Order",
                        "contextNodeId": "11o1",
                        "attributes": [
                            {"name": "Name", "dataType": "STRING"},
                            {"name": "TotalAmount", "dataType": "CURRENCY"},
                            {"name": "IsActive", "dataType": "BOOLEAN"},
                        ],
                        "childNodes": [
                            {
                                "name": "OrderItem",
                                "contextNodeId": "11o2",
                                "attributes": [
                                    {"name": "Quantity", "dataType": "NUMBER"},
                                ],
                                "childNodes": [],
                            }
                        ],
                    }
                ],
                "contextMappings": [
                    {
                        "name": "SalesMapping",
                        "contextMappingId": "11j0001",
                        "isDefault": True,
                        # Node → SObject binding: the node name ("Order") differs
                        # from the mapped SObject ("SalesOrder"); hydration keys on
                        # the SObject name, so the skeleton must emit it.
                        "contextNodeMappings": [
                            {"contextNodeName": "Order", "sObjectName": "SalesOrder"},
                            {"contextNodeName": "OrderItem", "sObjectName": "SalesOrderItem"},
                        ],
                    },
                    {"name": "QuoteMapping", "contextMappingId": "11j0002", "isDefault": False},
                ],
            }
        ],
    }


# --------------------------------------------------------------------------- #
# _resolve — mapping selection
# --------------------------------------------------------------------------- #

def test_resolve_mapping_default():
    detail = _detail_with_mappings()
    def_id, mapping_id = _resolve.resolve_mapping(detail)
    check("default mapping resolves to the isDefault id",
          def_id == "11O000000000001" and mapping_id == "11j0001")


def test_resolve_mapping_by_name():
    detail = _detail_with_mappings()
    _def_id, mapping_id = _resolve.resolve_mapping(detail, "QuoteMapping")
    check("named mapping resolves to the right id", mapping_id == "11j0002")


def test_resolve_mapping_unknown_name_raises():
    detail = _detail_with_mappings()
    try:
        _resolve.resolve_mapping(detail, "NoSuchMapping")
        check("unknown mapping name raises ValueError", False)
    except ValueError as exc:
        check("unknown mapping name raises ValueError", True)
        check("error lists the available mappings",
              "SalesMapping" in str(exc) and "QuoteMapping" in str(exc))


def test_resolve_mapping_no_default_raises():
    detail = _detail_with_mappings()
    for m in detail["contextDefinitionVersionList"][0]["contextMappings"]:
        m["isDefault"] = False
    try:
        _resolve.resolve_mapping(detail)
        check("missing default mapping raises ValueError", False)
    except ValueError:
        check("missing default mapping raises ValueError", True)


# --------------------------------------------------------------------------- #
# _runtime — pure body-builders
# --------------------------------------------------------------------------- #

def test_create_metadata_omits_tagged_data_when_unset():
    md = _runtime.build_create_metadata("11O1", "11j1")
    check("create metadata carries def + mapping ids",
          md == {"contextDefinitionId": "11O1", "mappingId": "11j1"})
    check("taggedData omitted when unset", "taggedData" not in md)


def test_create_metadata_includes_tagged_data_when_set():
    md = _runtime.build_create_metadata("11O1", "11j1", tagged_data=True)
    check("taggedData included when set", md.get("taggedData") is True)


def test_stringify_data_produces_json_string():
    s = _runtime.stringify_data({"Order": [{"id": "1", "businessObjectType": "Order"}]})
    check("stringify_data returns a str", isinstance(s, str))
    import json as _json
    check("stringify_data round-trips", _json.loads(s)["Order"][0]["id"] == "1")


def test_stringify_data_passes_through_existing_string():
    check("stringify_data trusts a pre-stringified str",
          _runtime.stringify_data('{"a":1}') == '{"a":1}')


def test_create_body_shape():
    body = _runtime.build_create_body("11O1", "11j1", {"Order": []})
    check("create body has metadata + data keys",
          set(body.keys()) == {"metadata", "data"})
    check("create body data is a stringified JSON string",
          isinstance(body["data"], str) and body["data"].startswith("{"))


def test_create_body_context_scope_omitted_by_default():
    body = _runtime.build_create_body("11O1", "11j1", {"Order": []})
    check("contextScope not in metadata when unset",
          "contextScope" not in body["metadata"])


def test_create_body_context_scope_session():
    body = _runtime.build_create_body("11O1", "11j1", {"Order": []}, context_scope="SESSION")
    check("contextScope SESSION in metadata",
          body["metadata"]["contextScope"] == "SESSION")


def test_create_body_context_scope_case_normalized():
    body = _runtime.build_create_body("11O1", "11j1", {"Order": []}, context_scope="session")
    check("contextScope uppercased",
          body["metadata"]["contextScope"] == "SESSION")


def test_update_attributes_body_shape():
    body = _runtime.build_update_attributes_body(
        "CID", [{"dataPath": ["Order"], "attributes": [
            {"attributeName": "RampMode__c", "attributeValue": "RAMP"}]}]
    )
    check("update-attrs body is flat (contextId at top level)",
          body["contextId"] == "CID")
    entry = body["nodePathAndAttributes"][0]
    check("update-attrs nodePath.dataPath preserved",
          entry["nodePath"]["dataPath"] == ["Order"])
    check("update-attrs attribute name/value shape",
          entry["attributes"][0] == {"attributeName": "RampMode__c", "attributeValue": "RAMP"})


def test_write_tags_body_shape():
    body = _runtime.build_write_tags_body(
        "CID", [{"dataPath": [], "tagValues": [
            {"tagName": "PriceTag", "tagValue": "9.99"}]}]
    )
    check("write-tags body carries contextId", body["contextId"] == "CID")
    entry = body["nodePathAndTagValues"][0]
    check("write-tags root dataPath is empty list", entry["nodePath"]["dataPath"] == [])
    check("write-tags tagName/tagValue shape",
          entry["tagValues"][0] == {"tagName": "PriceTag", "tagValue": "9.99"})


def test_persist_body_shape():
    # Flat shape, live-verified v67.0 — NOT wrapped in contextPersistInput (the
    # doc's wrapper is rejected at the parser; the flat form parses).
    body = _runtime.build_persist_body("CID", "11j0002")
    check("persist body is flat contextId + targetMappingId",
          body == {"contextId": "CID", "targetMappingId": "11j0002"})


def test_query_record_body_omits_empty_optionals():
    body = _runtime.build_query_record_body("CID")
    check("query-record body carries only contextId when no optionals",
          body == {"contextId": "CID"})
    body2 = _runtime.build_query_record_body("CID", attributes=["A"], query_path=["Order"])
    check("query-record includes non-empty optionals",
          body2["attributes"] == ["A"] and body2["queryPath"] == ["Order"])


def test_query_tags_body_shape():
    check("query-tags body shape",
          _runtime.build_query_tags_body("CID", ["T1", "T2"])
          == {"contextId": "CID", "tags": ["T1", "T2"]})


# --------------------------------------------------------------------------- #
# _runtime — query-result shaping
# --------------------------------------------------------------------------- #

def test_flatten_query_records_depth():
    result = {
        "queryRecords": [
            {"businessObjectType": "Order", "id": "o1", "childQueryRecords": [
                {"businessObjectType": "OrderItem", "id": "i1", "childQueryRecords": []},
                {"businessObjectType": "OrderItem", "id": "i2"},
            ]},
        ]
    }
    rows = _runtime.flatten_query_records(result)
    check("flatten yields all records", len(rows) == 3)
    check("root row has depth 0", rows[0]["depth"] == 0 and rows[0]["id"] == "o1")
    check("child rows have depth 1", rows[1]["depth"] == 1 and rows[2]["depth"] == 1)
    check("flatten strips childQueryRecords from rows",
          all("childQueryRecords" not in r for r in rows))


def test_decode_compound_fields_parses_stringified():
    record = {"attributesAndValues": {
        "ShippingAddress": '{"city":"SF","state":"CA"}',
        "Name": "Acme",
    }}
    decoded = _runtime.decode_compound_fields(record)
    check("stringified compound value is parsed to a dict",
          decoded["attributesAndValues"]["ShippingAddress"] == {"city": "SF", "state": "CA"})
    check("scalar value is left untouched",
          decoded["attributesAndValues"]["Name"] == "Acme")


def test_decode_compound_fields_leaves_unparseable_raw():
    record = {"attributesAndValues": {"Weird": "{not json"}}
    decoded = _runtime.decode_compound_fields(record)
    check("unparseable pseudo-JSON is left raw",
          decoded["attributesAndValues"]["Weird"] == "{not json")


# --------------------------------------------------------------------------- #
# _runtime — hydration skeleton
# --------------------------------------------------------------------------- #

def test_hydration_skeleton_full_tree():
    skeleton = _runtime.build_hydration_skeleton(_detail_with_mappings())
    check("skeleton keyed by top node name", list(skeleton.keys()) == ["Order"])
    rec = skeleton["Order"][0]
    check("record carries businessObjectType", rec["businessObjectType"] == "Order")
    check("record carries an id placeholder", rec["id"] == "")
    check("string attr placeholder is empty string", rec["Name"] == "")
    check("currency attr placeholder is 0", rec["TotalAmount"] == 0)
    check("boolean attr placeholder is False", rec["IsActive"] is False)
    check("child node is a nested array", isinstance(rec["OrderItem"], list))
    child = rec["OrderItem"][0]
    check("child record carries its businessObjectType + attrs",
          child["businessObjectType"] == "OrderItem" and child["Quantity"] == 0)


def test_hydration_skeleton_node_filter():
    skeleton = _runtime.build_hydration_skeleton(
        _detail_with_mappings(), node_filter=["OrderItem"]
    )
    check("node filter surfaces the requested subtree as top-level",
          list(skeleton.keys()) == ["OrderItem"])
    check("filtered record has the child's attrs",
          skeleton["OrderItem"][0]["Quantity"] == 0)


def test_node_sobject_lookup_from_mapping():
    detail = _detail_with_mappings()
    mapping = detail["contextDefinitionVersionList"][0]["contextMappings"][0]
    lookup = _runtime.node_sobject_lookup(mapping)
    check("node→SObject lookup maps node name to mapped SObject",
          lookup == {"Order": "SalesOrder", "OrderItem": "SalesOrderItem"})
    check("node_sobject_lookup tolerates None mapping",
          _runtime.node_sobject_lookup(None) == {})
    check("node_sobject_lookup tolerates a mapping with no node mappings",
          _runtime.node_sobject_lookup({"name": "X"}) == {})


def test_hydration_skeleton_uses_mapped_sobject_name():
    # THE live-verified fix: businessObjectType must be the mapped SObject name
    # (e.g. Quote/SalesOrder), NOT the context node name — a node-name
    # businessObjectType hydrates zero records.
    detail = _detail_with_mappings()
    mapping = detail["contextDefinitionVersionList"][0]["contextMappings"][0]
    skeleton = _runtime.build_hydration_skeleton(detail, mapping=mapping)
    rec = skeleton["Order"][0]
    check("array key stays the node name", list(skeleton.keys()) == ["Order"])
    check("businessObjectType is the mapped SObject, not the node name",
          rec["businessObjectType"] == "SalesOrder")
    child = rec["OrderItem"][0]
    check("child businessObjectType is the child's mapped SObject",
          child["businessObjectType"] == "SalesOrderItem")
    check("child array key stays the child node name", "OrderItem" in rec)


def test_hydration_skeleton_falls_back_to_node_name_without_mapping():
    # No mapping (or a node absent from the mapping) → node name, documented as
    # non-hydrating; build_hydration_data.py always resolves a mapping.
    detail = _detail_with_mappings()
    skeleton = _runtime.build_hydration_skeleton(detail)  # no mapping
    check("no-mapping skeleton falls back to node name for businessObjectType",
          skeleton["Order"][0]["businessObjectType"] == "Order")


# --------------------------------------------------------------------------- #
# _runtime — build_from_record_skeleton (id-only, --from-record)
# --------------------------------------------------------------------------- #

def test_from_record_skeleton_is_id_only_with_mapped_sobject():
    # id-only payload: just id + mapped businessObjectType, no placeholders, no
    # child arrays — the runtime hydrates children server-side (live-verified).
    detail = _detail_with_mappings()
    mapping = detail["contextDefinitionVersionList"][0]["contextMappings"][0]
    skeleton, err = _runtime.build_from_record_skeleton(
        detail, root_id="0Q0xxx", mapping=mapping
    )
    check("from-record returns no error for a single-top-node def", err is None)
    check("from-record keyed by the node name", list(skeleton.keys()) == ["Order"])
    rec = skeleton["Order"][0]
    check("from-record record has exactly id + businessObjectType",
          set(rec.keys()) == {"id", "businessObjectType"})
    check("from-record id is the supplied root id", rec["id"] == "0Q0xxx")
    check("from-record businessObjectType is the mapped SObject name",
          rec["businessObjectType"] == "SalesOrder")
    check("from-record emits no child array", "OrderItem" not in rec)


def test_from_record_skeleton_falls_back_to_node_name_without_mapping():
    detail = _detail_with_mappings()
    skeleton, err = _runtime.build_from_record_skeleton(detail, root_id="0Q0xxx")
    check("from-record without mapping still builds", err is None)
    check("from-record businessObjectType falls back to node name",
          skeleton["Order"][0]["businessObjectType"] == "Order")


def test_from_record_skeleton_single_node_needs_no_node_name():
    detail = _detail_with_mappings()  # one top-level node
    skeleton, err = _runtime.build_from_record_skeleton(detail, root_id="X")
    check("single top node auto-selected without --node", err is None and skeleton)


def test_from_record_skeleton_multi_node_requires_node_name():
    detail = _detail_with_mappings()
    # add a second top-level node so selection is ambiguous
    version = detail["contextDefinitionVersionList"][0]
    version["contextNodes"].append({"name": "Asset", "attributes": [], "childNodes": []})
    skeleton, err = _runtime.build_from_record_skeleton(detail, root_id="X")
    check("ambiguous top nodes → error, no skeleton", skeleton is None and err)
    check("ambiguity error names --node and lists the nodes",
          "--node" in err and "Order" in err and "Asset" in err)
    # naming the node resolves it
    picked, err2 = _runtime.build_from_record_skeleton(
        detail, root_id="X", node_name="Asset"
    )
    check("naming the node resolves the ambiguity",
          err2 is None and list(picked.keys()) == ["Asset"])


def test_from_record_skeleton_unknown_node_name_errors():
    detail = _detail_with_mappings()
    skeleton, err = _runtime.build_from_record_skeleton(
        detail, root_id="X", node_name="Nope"
    )
    check("unknown --node → error, no skeleton", skeleton is None and err)
    check("unknown-node error lists the available top nodes", "Order" in err)


# --------------------------------------------------------------------------- #
# _runtime — RuntimeContextClient / dry-run contract
# --------------------------------------------------------------------------- #

def test_query_record_forces_execution_and_encodes_children():
    t = FakeTransport(dry_run=True, responses={"query-record": {"isSuccess": True}})
    client = _runtime.RuntimeContextClient(t)
    result = client.query_record(context_id="CID", children=False)
    check("query-record returns the canned response under dry-run",
          result == {"isSuccess": True})
    method, path, body, dry = t.calls[-1]
    check("query-record is POSTed", method == "POST")
    check("query-record forces dry_run=False (read always executes)", dry is False)
    check("query-record encodes children=false in the path", "children=false" in path)
    check("query-record body carries the contextId", body["contextId"] == "CID")


def test_query_tags_leaner_path():
    t = FakeTransport(dry_run=False)
    client = _runtime.RuntimeContextClient(t)
    client.query_tags(context_id="CID", tags=["T1"], leaner=True)
    _method, path, _body, dry = t.calls[-1]
    check("leaner tag read hits query-tags-leaner", path.endswith("query-tags-leaner"))
    check("tag read forces dry_run=False", dry is False)


def test_clear_runtime_schema_url_encodes_params():
    t = FakeTransport(dry_run=False)
    client = _runtime.RuntimeContextClient(t)
    client.clear_runtime_schema(
        context_definition_name="RLM Sales & Ctx", mapping_names=["A B", "C"]
    )
    method, path, _body, _dry = t.calls[-1]
    check("clear-schema is a DELETE", method == "DELETE")
    check("clear-schema sends the definition as contextDefinitionDevlName, URL-encoded (space+&)",
          "?contextDefinitionDevlName=RLM%20Sales%20%26%20Ctx&" in path)
    check("clear-schema does not send contextDefinitionName, which the endpoint refuses",
          "contextDefinitionName=" not in path)
    check("clear-schema joins + encodes mapping names",
          "contextMappingNames=A%20B%2CC" in path)


def test_get_interface_url_encodes_name():
    t = FakeTransport(dry_run=False)
    client = _runtime.RuntimeContextClient(t)
    client.get_definition_interface("My Interface")
    _method, path, _body, dry = t.calls[-1]
    check("interface GET encodes the name", "My%20Interface" in path)
    check("interface GET forces dry_run=False", dry is False)


def test_session_dry_run_issues_no_mutations():
    t = FakeTransport(dry_run=True)
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        attribute_updates=[{"dataPath": [], "attributes": [
            {"attributeName": "A", "attributeValue": "1"}]}],
        do_query=True,
        persist_target_mapping_id="11j2",
    )
    # Only the create POST should have been attempted (and skipped by the
    # transport); everything downstream is skipped because no contextId exists.
    check("dry-run session reports created=False", summary["created"] is False)
    check("dry-run session has no contextId", summary["context_id"] is None)
    check("dry-run session did not delete", summary["deleted"] is False)
    non_get = [c for c in t.calls if c[0] not in ("GET", "HEAD")]
    check("dry-run issued only the (skipped) create POST, no persist/query/delete",
          len(non_get) == 1 and non_get[0][1] == _runtime.ep.CONTEXTS_COLLECTION)


def test_session_reuse_existing_id_queries_but_does_not_delete():
    t = FakeTransport(dry_run=False, responses={"query-record": {"isSuccess": True}})
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(existing_context_id="REUSED", do_query=True)
    check("reused session keeps the supplied contextId", summary["context_id"] == "REUSED")
    check("reused session did not create", summary["created"] is False)
    check("reused session did not auto-delete the instance", summary["deleted"] is False)
    check("reused session ran the query", summary.get("query") == {"isSuccess": True})
    deletes = [c for c in t.calls if c[0] == "DELETE"]
    check("reused session issued no DELETE", not deletes)


def test_session_create_then_delete_live_path():
    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"contextId": "NEW", "isSuccess": True}},
    )
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
    )
    check("live session captures the created contextId", summary["context_id"] == "NEW")
    check("live session reports created=True", summary["created"] is True)
    check("live session auto-deleted the instance", summary["deleted"] is True)
    deletes = [c for c in t.calls if c[0] == "DELETE"]
    check("live session issued exactly one DELETE", len(deletes) == 1)


# --------------------------------------------------------------------------- #
# _runtime — persist async confirmation (AsyncOperationTracker poll)
# --------------------------------------------------------------------------- #

def _tracker(status, response=None, tid="16P0"):
    return {"Id": tid, "Status": status, "Response": response,
            "JobType": "ContextPersistence"}


def test_persist_tracker_soql_is_id_lookup_and_escaped():
    soql = _runtime.build_persist_tracker_soql("16P'x")
    check("tracker SOQL selects from AsyncOperationTracker",
          "FROM AsyncOperationTracker" in soql)
    check("tracker SOQL is a direct Id lookup", "WHERE Id = '" in soql)
    check("tracker SOQL escapes the single quote in the referenceId",
          "16P\\'x" in soql)


def test_decode_persist_response_json_vs_error_string():
    parsed = _runtime.decode_persist_response('{"savedNodes": {"a": 1}}')
    check("JSON Response is parsed to a dict",
          isinstance(parsed, dict) and parsed["savedNodes"] == {"a": 1})
    raw = _runtime.decode_persist_response("An unexpected error occurred. ErrorId: 1")
    check("plain-string Response is left raw", raw == "An unexpected error occurred. ErrorId: 1")
    check("None Response passes through", _runtime.decode_persist_response(None) is None)


def _persist_exits(row, answer=None, *more):
    """The exit codes of the two persist commands when the tracker query returns ``row``."""
    answer = {"referenceId": "0XX1"} if answer is None else answer
    codes = []
    for module, argv in ((persist_context_instance, ["--poll-seconds", "0"]),
                         (context_session, ["--persist", "--keep", "--persist-poll-seconds", "0", *more])):
        t = FakeTransport(dry_run=False, responses={"persist-records": answer})
        t.soql = lambda *_a, **_k: [row] if row else []
        with mock.patch.object(module, "Transport", return_value=t), \
                mock.patch.object(module, "resolve_mapping_id", return_value=("11O1", "11j2")):
            codes.append(module.main(["--target-org", "x", "--context-id", "C", "--target-mapping-id", "11j2", *argv]))
    return codes


def test_a_persist_exits_0_only_when_its_outcome_is_known_good():
    good = '{"savedNodes": {"Order": ["x"]}, "skippedNodes": [], "errorNodes": {}}'
    for label, row, code in (("confirmed", _tracker("Completed", good), 0), ("no row", None, 1),
                             ("still running", _tracker("InProgress", None), 1),
                             ("answer cut off", _tracker("Completed", good[:40]), 1)):
        check(f"persist outcome, {label}: exit {code}", _persist_exits(row) == [code, code])


def test_a_completed_persist_whose_answer_carries_a_refusal_is_a_failure():
    for answer in ('{"success": false, "savedNodes": {}, "errorNodes": {}}', '{"isSuccess": false, "message": "the reason"}',
                   '{"errorCode": "X"}', '[{"errorCode": "X", "message": "the reason"}]'):
        summary = _runtime.summarize_persist_tracker(_tracker("Completed", answer))
        check(f"a Completed row that answers {answer} is a failure, both commands exit 1",
              summary["is_failure"] is True and _persist_exits(_tracker("Completed", answer)) == [1, 1])
    check("an answer without a marker is none",
          _runtime.summarize_persist_tracker(_tracker("Completed", '{"isSuccess": true, "errorNodes": {}}'))["is_failure"] is False)
    check("a missing answer stays unconfirmed",
          _runtime.summarize_persist_tracker(_tracker("Completed", None))["is_failure"] is None)


def test_a_persist_whose_answer_is_cut_off_is_reported_as_not_confirmed():
    import contextlib, io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        _persist_exits(_tracker("Completed", '{"savedNodes": {"Order"'))
    check("both persist commands say not confirmed, and neither says OK",
          (err.getvalue().count("persist outcome: not confirmed (status=Completed"), "persist outcome: OK" in err.getvalue())
          == (2, False))


def test_an_unpolled_persist_without_a_reference_id_exits_1():
    check("no referenceId exits 1, polled or not", _persist_exits(None, {"isSuccess": True}, "--no-confirm-persist") == [1, 1])
    for answer in (None, [], "text"):
        for module, argv in ((persist_context_instance, ["--no-confirm"]), (context_session, ["--persist", "--no-confirm-persist"])):
            code = _exit_and_output(module, ["--context-id", "C", "--target-mapping-id", "11j1", *argv], persist_records=answer)[0]
            check(f"{module.__name__}: an unpolled persist answered with {answer!r} exits 1", code == 1)
    import contextlib, io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        _persist_exits(None, {"isSuccess": False, "message": "the reason"}, "--no-confirm-persist")
    check("a refused persist shows the org's reason", "Semantic failure in persist_records: the reason" in err.getvalue())
    check("with one, an unpolled persist exits 0", _persist_exits(None, None, "--no-confirm-persist")[1] == 0)


def test_a_refusal_in_any_form_is_a_failure():
    for answer in ({"contextId": "C", "isSuccess": False}, {"contextId": "C", "success": False},
                   {"contextId": "C", "errorCode": "X"}, [{"errorCode": "X", "message": "m"}]):
        check(f"response_failure reports {answer}", bool(_runtime.response_failure(answer)))
    check("an answer without a refusal is none", _runtime.response_failure({"contextId": "C"}) is None)
    mixed = [[{"errorCode": "NESTED"}], "text", {"errorCode": "X", "message": "the reason"}]
    check("a list of mixed entries gives the reason of the refused object", _runtime.response_failure(mixed) == "the reason")


def test_skip_lint_with_validate_only_is_refused():
    import apply_context_plan
    try:
        code = apply_context_plan.main(["--target-org", "x", "--plan-file", __file__, "--skip-lint", "--validate-only"])
    except SystemExit as stop:
        code = stop.code
    check("--skip-lint with --validate-only exits 2", code == 2)
    check("the help says so", "2 wrong options (also ``--skip-lint`` with\n``--validate-only``)" in apply_context_plan.__doc__
          and "exit code is 0" not in apply_context_plan.__doc__)


def test_a_contexts_entry_that_is_no_object_is_refused():
    import json, pathlib, tempfile
    import diff_context
    with tempfile.TemporaryDirectory() as tmp:
        plan = pathlib.Path(tmp, "plan.json")
        plan.write_text(json.dumps({"contexts": [{"developerName": "A"}, "B"]}))
        try:
            diff_context._load_plan_models(plan)
            refused = False
        except ValueError:
            refused = True
    check("diff and patch refuse a contexts entry that is not an object", refused)


def test_summarize_persist_success():
    row = _tracker("Completed", '{"savedNodes": {"Order": ["x"]}, "skippedNodes": [], "errorNodes": {}}')
    s = _runtime.summarize_persist_tracker(row)
    check("terminal Completed is_terminal", s["is_terminal"] is True)
    check("clean Completed is_failure False", s["is_failure"] is False)
    check("saved nodes decoded", s["saved"] == {"Order": ["x"]})


def test_summarize_persist_dirty_completed_is_failure():
    # The documented dirty-persist signature: Status=Completed but errorNodes set.
    row = _tracker("Completed",
                   '{"savedNodes": {}, "skippedNodes": [], '
                   '"errorNodes": {"0Q0": "Unable to create/update fields"}}')
    s = _runtime.summarize_persist_tracker(row)
    check("Completed-with-errorNodes is a failure", s["is_failure"] is True)
    check("errorNodes surfaced", "0Q0" in (s["errors"] or {}))


def test_summarize_persist_failure_status_with_error_string():
    row = _tracker("Failure", "An unexpected error occurred. ErrorId: 12345")
    s = _runtime.summarize_persist_tracker(row)
    check("Failure status is_failure True", s["is_failure"] is True)
    check("raw error string preserved", s["raw_response"].startswith("An unexpected"))


def test_summarize_persist_nonterminal_is_undecided():
    s = _runtime.summarize_persist_tracker(_tracker("InProgress"))
    check("InProgress is not terminal", s["is_terminal"] is False)
    check("non-terminal is_failure is None (undecided)", s["is_failure"] is None)


def test_summarize_persist_missing_row():
    s = _runtime.summarize_persist_tracker(None)
    check("missing tracker row → found False", s["found"] is False)
    check("missing tracker row → is_failure None", s["is_failure"] is None)


def test_confirm_persist_polls_until_terminal():
    # First poll: InProgress; second: Completed. Poller must keep going.
    t = FakeTransport(dry_run=False, soql_results=[
        [_tracker("InProgress")],
        [_tracker("Completed", '{"savedNodes": {}, "skippedNodes": [], "errorNodes": {}}')],
    ])
    client = _runtime.RuntimeContextClient(t)
    sleeps = []
    outcome = client.confirm_persist("16P0", poll_seconds=10, interval_seconds=2,
                                     sleep=sleeps.append)
    check("poller ran two SOQL queries (InProgress then Completed)", t.soql_calls == 2)
    check("poller slept once between polls", sleeps == [2])
    check("final outcome is terminal Completed", outcome["status"] == "Completed")
    check("final outcome is not a failure", outcome["is_failure"] is False)


def test_confirm_persist_times_out_nonterminal():
    t = FakeTransport(dry_run=False, soql_results=[[_tracker("InProgress")]])
    client = _runtime.RuntimeContextClient(t)
    outcome = client.confirm_persist("16P0", poll_seconds=0, interval_seconds=1,
                                     sleep=lambda s: None)
    check("timed-out poll reports timed_out", outcome["timed_out"] is True)
    check("timed-out poll is not terminal", outcome["is_terminal"] is False)


def test_confirm_persist_no_reference_id():
    t = FakeTransport(dry_run=False)
    client = _runtime.RuntimeContextClient(t)
    outcome = client.confirm_persist("")
    check("empty referenceId → not found, no SOQL run",
          outcome["found"] is False and t.soql_calls == 0)


def test_session_persist_confirms_and_flags_failure():
    # Create ok, persist returns a referenceId, tracker says Failure → the session
    # must record persist_outcome with is_failure True.
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "persist-records": {"referenceId": "16PZ"},
        },
        soql_results=[[_tracker("Failure", "boom", tid="16PZ")]],
    )
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        persist_target_mapping_id="11j2",
        persist_poll_seconds=0,
    )
    check("session captured the persist referenceId",
          summary["persist"]["referenceId"] == "16PZ")
    check("session confirmed the persist outcome via tracker",
          summary.get("persist_outcome", {}).get("found") is True)
    check("session flags the persist as a failure",
          summary["persist_outcome"]["is_failure"] is True)


def test_session_persist_confirm_can_be_disabled():
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "persist-records": {"referenceId": "16PZ"},
        },
        soql_results=[[_tracker("Failure", "boom", tid="16PZ")]],
    )
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        persist_target_mapping_id="11j2",
        confirm_persist=False,
    )
    check("confirm_persist=False runs no tracker SOQL", t.soql_calls == 0)
    check("confirm_persist=False records no persist_outcome",
          "persist_outcome" not in summary)


def test_session_create_isSuccess_false_aborts():
    # A create returning isSuccess:false must abort — no query/persist/delete.
    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"isSuccess": False, "contextId": "GHOST"}},
    )
    client = _runtime.RuntimeContextClient(t)
    session = _runtime.RuntimeSession(client)
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        do_query=True,
        persist_target_mapping_id="11j2",
    )
    check("create isSuccess:false sets create_failed", summary.get("create_failed") is True)
    check("create isSuccess:false does not report created", summary["created"] is False)
    check("create isSuccess:false runs no query", summary.get("query") is None)
    check("create isSuccess:false runs no persist", summary.get("persist") is None)
    non_get = [c for c in t.calls if c[0] not in ("GET", "HEAD")]
    check("create isSuccess:false issues only the create POST (no persist/delete)",
          len(non_get) == 1)


def test_a_session_ends_at_a_create_refused_in_any_form():
    for refusal in ({"isSuccess": False}, {"success": False}, {"errorCode": "X"}):
        t = FakeTransport(responses={"connect/contexts": {"contextId": "GHOST", **refusal},
                                     "persist-records": {"referenceId": "16P0"}})
        with mock.patch.object(context_session, "Transport", return_value=t), \
                mock.patch.object(context_session, "resolve_mapping_id", return_value=("11O1", "11j1")):
            code = context_session.main(["--target-org", "x", "--context-definition-id", "11O1", "--mapping-id", "11j1",
                                         "--target-mapping-id", "11j1", "--data", '{"Order": []}',
                                         "--query", "--persist", "--no-confirm-persist", "--keep"])
        check(f"a create refused with {refusal} ends the session after that call, exit 1", (code, len(t.calls)) == (1, 1))


def test_a_session_sends_no_persist_after_a_refused_step():
    import contextlib, io
    refused = {"success": False, "message": "the reason"}
    steps = {"attributes": ["--update-attr", "-", "A", "1"], "write-through-tags": ["--write-tag", "-", "T", "1"],
             "query-record": ["--query"]}
    for path, argv in steps.items():
        for answer, code_wanted, persists in ((refused, 1, 0), ({"isSuccess": True}, 0, 1)):
            t = FakeTransport(responses={path: answer, "persist-records": {"referenceId": "16P0"}})
            err = io.StringIO()
            with contextlib.redirect_stderr(err), mock.patch.object(context_session, "Transport", return_value=t), \
                    mock.patch.object(context_session, "resolve_mapping_id", return_value=("11O1", "11j1")):
                code = context_session.main(["--target-org", "x", "--context-id", "C", "--target-mapping-id", "11j1",
                                             *argv, "--persist", "--no-confirm-persist"])
            sent = sum("persist-records" in str(call) for call in t.calls)
            said = err.getvalue().count("persist not sent")
            check(f"{path} answered {answer}: exit {code_wanted}, {persists} persist sent, said in {1 - persists} line",
                  (code, sent, said) == (code_wanted, persists, 1 - persists))


def _exit_and_output(module, argv, **responses):
    """(exit code, stdout, stderr) of a runtime command whose calls get ``responses``; ``_`` in a key stands for ``-``."""
    import contextlib, io
    t = FakeTransport(responses={path.replace("_", "-"): answer for path, answer in responses.items()})
    t.logger = lambda text: print(text, file=sys.stderr)
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(module, "Transport", return_value=t), contextlib.redirect_stdout(out), \
            mock.patch.object(module, "resolve_mapping_id", return_value=("11O1", "11j1"), create=True), \
            contextlib.redirect_stderr(err):
        code = module.main(["--target-org", "x", *argv])
    return code, out.getvalue(), err.getvalue()


def test_a_query_answered_with_a_refused_list_or_no_object_exits_1():
    import json
    import query_context_instance as query
    refused = [{"errorCode": "X", "message": "the reason"}]
    for label, module, argv in (("record query", query, []), ("record query --json", query, ["--json"]),
                                ("tag query", query, ["--tags", "T"]), ("session query", context_session, ["--query"])):
        run = lambda answer: _exit_and_output(module, ["--context-id", "C", *argv], query_record=answer, query_tags=answer)
        code, out, err = run(refused)
        check(f"{label}: a refused list exits 1 and is shown", code == 1 and "the reason" in err and json.dumps(refused, indent=2) in out)
        check(f"{label}: the message names no flag that the answer lacks", "isSuccess" not in err)
        check(f"{label}: null, a list and a text exit 1", [run(answer)[0] for answer in (None, [], "text")] == [1, 1, 1])
        check(f"{label}: an object exits 0", run({"isSuccess": True, "queryRecords": []})[0] == 0)


def test_the_other_runtime_commands_show_the_reason_of_a_refused_list():
    import create_context_instance as create
    refused = [{"errorCode": "X", "message": "the reason"}]
    for module, argv in ((create, ["--context-definition-id", "11O1", "--mapping-id", "11j1", "--data", "{}"]),
                         (persist_context_instance, ["--context-id", "C", "--target-mapping-id", "11j1"]), (lci, [])):
        code, _, err = _exit_and_output(module, argv, contexts=refused, context_definition_interfaces=refused)
        check(f"{module.__name__}: a refused list exits 1 with its reason", code == 1 and "the reason" in err)
        if module is lci:
            continue
        for marker in ({"success": False}, {"errorCode": "X"}):
            answer = {"contextId": "C", "referenceId": "0XX1", "message": "the reason", **marker}
            code, _, err = _exit_and_output(module, argv + ["--no-confirm"] * (module is persist_context_instance),
                                            contexts=answer)
            check(f"{module.__name__}: a handle with {marker} exits 1 with its reason", code == 1 and "the reason" in err)


def _exit_on_sf_answer(module, argv, answer, *, http_error=False):
    """(exit code, stdout, stderr) of a runtime command on the real Transport, ``sf`` printing ``answer``."""
    import contextlib, io, json, subprocess
    done = subprocess.CompletedProcess(["sf"], int(http_error), stdout=json.dumps(answer), stderr="")
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(_runtime._client, "_run_sf", return_value=done), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(["--target-org", "x", *argv])
    return code, out.getvalue(), err.getvalue()


# The three answer shapes below are as an org sent them; the values are invented.

def test_a_measured_unknown_interface_answer_exits_1():
    import json
    answer = {"contextDefinitionInterfaceNodeTagList": [], "isSuccess": False}
    for argv in (["--interface", "Nothing"], ["--interface", "Nothing", "--json"]):
        code, _, err = _exit_on_sf_answer(lci, argv, answer)
        check(f"interface refusal with no message and no errorCode {argv}: exit 1, the answer shown",
              code == 1 and json.dumps(answer) in err)


def test_a_measured_unknown_tag_answer_exits_1():
    import query_context_instance as query
    reason = ("ContextCoreRuntimeServiceAPIException: "
              "ContextModificationException: "
              "Invalid tag attribute name key: [Nope__c]")
    for label, flags, text in (("tags", [], reason),
                               ("leaner tags", ["--leaner"], "java.lang.RuntimeException: " + reason)):
        code, _, err = _exit_on_sf_answer(query, ["--context-id", "C", "--tags", "Nope__c", *flags],
                                          [{"errorCode": "UNKNOWN_EXCEPTION", "message": text}], http_error=True)
        check(f"{label}, an HTTP error list: exit 1, the answer shown",
              code == 1 and "UNKNOWN_EXCEPTION" in err and text in err)


def test_a_measured_record_query_answer_exits_0():
    import json
    import query_context_instance as query
    record = {"attributesAndValues": {"Name__c": "a value"}, "businessObjectType": "Account",
              "childBusinessObjectTypes": [], "contextDataRecordId": "record-1", "currentState": "UPDATED",
              "lastUpdatedTimeStamp": "2000-01-01T00:00:00.000Z"}
    answer = {"contextId": "C", "isDone": True, "isSuccess": True,
              "queryRecords": [{"childQueryRecords": [{"childQueryRecords": [], "record": record}]}]}
    for argv in ([], ["--json"]):
        code, out, err = _exit_on_sf_answer(query, ["--context-id", "C", *argv], answer)
        check(f"record one level down {argv}: exit 0, no error", code == 0 and "Error" not in err)
        if argv:
            check("record one level down --json: the answer is shown as it came", json.loads(out) == answer)


def test_session_evicts_created_instance_when_lifecycle_step_raises():
    # A post-create step (query) raises. The instance THIS session created must
    # still be evicted (DELETE issued) and the original error must propagate.
    class BoomClient(_runtime.RuntimeContextClient):
        def query_record(self, **kwargs):
            raise _runtime._client.ContextClientError("query blew up")

    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"contextId": "NEW", "isSuccess": True}},
    )
    client = BoomClient(t)
    session = _runtime.RuntimeSession(client)
    raised = False
    msg = ""
    try:
        session.run(
            create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                         "data": {"Order": []}},
            do_query=True,
        )
    except _runtime._client.ContextClientError as exc:
        raised = True
        msg = str(exc)
    check("the original lifecycle error propagates", raised and "query blew up" in msg)
    deletes = [c for c in t.calls if c[0] == "DELETE"]
    check("the created instance was still evicted (DELETE issued)", len(deletes) == 1)


def test_session_does_not_evict_reused_instance_when_step_raises():
    # On a reused (supplied) id the session did not create, a mid-lifecycle
    # failure must NOT delete the caller's instance.
    class BoomClient(_runtime.RuntimeContextClient):
        def query_record(self, **kwargs):
            raise _runtime._client.ContextClientError("query blew up")

    t = FakeTransport(dry_run=False)
    client = BoomClient(t)
    session = _runtime.RuntimeSession(client)
    raised = False
    try:
        session.run(existing_context_id="REUSED", do_query=True)
    except _runtime._client.ContextClientError:
        raised = True
    check("reused-id lifecycle error still propagates", raised)
    deletes = [c for c in t.calls if c[0] == "DELETE"]
    check("reused instance is NOT deleted on failure", not deletes)


def test_session_cleanup_failure_does_not_mask_lifecycle_error():
    # Both the lifecycle step AND the eviction raise. The ORIGINAL lifecycle
    # error must win; the cleanup failure is recorded, not raised.
    class BoomClient(_runtime.RuntimeContextClient):
        def query_record(self, **kwargs):
            raise _runtime._client.ContextClientError("original failure")

        def delete_instance(self, context_id):
            raise _runtime._client.ContextClientError("cleanup failure")

    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"contextId": "NEW", "isSuccess": True}},
    )
    client = BoomClient(t)
    session = _runtime.RuntimeSession(client)
    msg = ""
    try:
        session.run(
            create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                         "data": {"Order": []}},
            do_query=True,
        )
    except _runtime._client.ContextClientError as exc:
        msg = str(exc)
    check("the original lifecycle error is preserved (not the cleanup error)",
          "original failure" in msg)


def test_session_keep_instance_skips_eviction_on_failure():
    # With keep_instance=True, a mid-lifecycle failure must not delete the
    # instance (the caller asked to keep it).
    class BoomClient(_runtime.RuntimeContextClient):
        def query_record(self, **kwargs):
            raise _runtime._client.ContextClientError("query blew up")

    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"contextId": "NEW", "isSuccess": True}},
    )
    client = BoomClient(t)
    session = _runtime.RuntimeSession(client)
    try:
        session.run(
            create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                         "data": {"Order": []}},
            do_query=True,
            keep_instance=True,
        )
    except _runtime._client.ContextClientError:
        pass
    deletes = [c for c in t.calls if c[0] == "DELETE"]
    check("keep_instance=True issues no DELETE even on failure", not deletes)


# --------------------------------------------------------------------------- #
# _runtime — response_failure (semantic-failure classifier, F4)
# --------------------------------------------------------------------------- #
# Grounding: the Context Service runtime Connect endpoints return HTTP 200 with a
# body-level ``isSuccess`` boolean; a false value is a *semantic* failure the HTTP
# transport does not raise on (confirmed against the create / query-record /
# persist-records REST references and live-verified on the pilot org). The helper
# is deliberately LENIENT — only an explicit ``isSuccess is False`` is a failure,
# so a valid read shape that omits the flag (or a non-dict body) is never blocked.

def test_response_failure_isSuccess_false_returns_message():
    msg = _runtime.response_failure({"isSuccess": False, "message": "bad payload"})
    check("isSuccess:false with a message returns that message", msg == "bad payload")


def test_response_failure_prefers_message_then_errorMessage():
    # message wins over errorMessage when both present …
    both = _runtime.response_failure(
        {"isSuccess": False, "message": "m", "errorMessage": "e"}
    )
    check("message field is preferred", both == "m")
    # … and errorMessage is the fallback when message is absent.
    only_err = _runtime.response_failure({"isSuccess": False, "errorMessage": "e"})
    check("errorMessage is the fallback", only_err == "e")


def test_response_failure_isSuccess_false_no_message_has_default():
    msg = _runtime.response_failure({"isSuccess": False})
    check("isSuccess:false with no message yields a non-empty default", bool(msg))
    check("default message mentions isSuccess:false", "isSuccess:false" in msg)


def test_response_failure_absent_flag_is_not_a_failure():
    # A valid read/response that simply omits the flag must NOT be flagged (lenient
    # by design — do not block valid shapes).
    check("absent isSuccess is not a failure",
          _runtime.response_failure({"queryRecords": []}) is None)


def test_response_failure_true_flag_is_not_a_failure():
    check("isSuccess:true is not a failure",
          _runtime.response_failure({"isSuccess": True}) is None)


def test_response_failure_non_dict_is_not_a_failure():
    check("None is not a failure", _runtime.response_failure(None) is None)
    check("a list is not a failure", _runtime.response_failure([1, 2]) is None)
    check("a string is not a failure", _runtime.response_failure("ok") is None)


# --------------------------------------------------------------------------- #
# _runtime — RuntimeSession semantic-failure collection (F4)
# --------------------------------------------------------------------------- #

def _live_create_session():
    """A live (non-dry) session whose create returns a usable contextId."""
    t = FakeTransport(
        dry_run=False,
        responses={"connect/contexts": {"contextId": "NEW", "isSuccess": True}},
    )
    return t, _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))


def test_session_update_isSuccess_false_is_semantic_failure():
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "attributes": {"isSuccess": False, "message": "attr rejected"},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        attribute_updates=[{"dataPath": [], "attributes": [
            {"attributeName": "A", "attributeValue": "1"}]}],
    )
    failures = summary.get("semantic_failures") or []
    check("update-attributes isSuccess:false is collected",
          any(f["step"] == "update_attributes" for f in failures))
    check("collected update failure carries the message",
          any(f["message"] == "attr rejected" for f in failures))
    # The failure is recorded, NOT raised — the created instance is still evicted.
    check("session still evicted the created instance despite the failure",
          summary["deleted"] is True)


def test_session_query_isSuccess_false_is_semantic_failure():
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "query-record": {"isSuccess": False, "message": "query rejected"},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        do_query=True,
    )
    failures = summary.get("semantic_failures") or []
    check("query-record isSuccess:false is collected",
          any(f["step"] == "query_record" for f in failures))


def test_session_write_tags_isSuccess_false_is_semantic_failure():
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "write-through-tags": {"isSuccess": False, "message": "tag rejected"},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        tag_writes=[{"dataPath": [], "tagValues": [
            {"tagName": "T", "tagValue": "v"}]}],
    )
    failures = summary.get("semantic_failures") or []
    check("write-through-tags isSuccess:false is collected",
          any(f["step"] == "write_through_tags" for f in failures))


def test_session_persist_isSuccess_false_is_semantic_failure():
    # A synchronous persist rejection (isSuccess:false, no referenceId) → semantic
    # failure on the persist step.
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "persist-records": {"isSuccess": False, "message": "persist rejected"},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        persist_target_mapping_id="11j2",
        persist_poll_seconds=0,
    )
    failures = summary.get("semantic_failures") or []
    check("persist isSuccess:false is collected as a semantic failure",
          any(f["step"] == "persist_records"
              and "persist rejected" in f["message"] for f in failures))


def test_session_live_persist_missing_reference_id_is_failure():
    # A live persist that did NOT fail synchronously but returned no referenceId
    # cannot be confirmed via AsyncOperationTracker → recorded as a failure so the
    # tool never reports an unconfirmable success (F4).
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            # persist returns 200 with no referenceId and no isSuccess:false
            "persist-records": {"isSuccess": True},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        persist_target_mapping_id="11j2",
        persist_poll_seconds=0,
    )
    failures = summary.get("semantic_failures") or []
    check("missing referenceId on a live persist is a semantic failure",
          any(f["step"] == "persist_records"
              and "referenceId" in f["message"] for f in failures))
    check("no AsyncOperationTracker SOQL ran without a referenceId", t.soql_calls == 0)


def test_session_clean_run_has_no_semantic_failures():
    # A fully clean lifecycle must not populate semantic_failures at all.
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "attributes": {"isSuccess": True},
            "query-record": {"isSuccess": True, "queryRecords": []},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        attribute_updates=[{"dataPath": [], "attributes": [
            {"attributeName": "A", "attributeValue": "1"}]}],
        do_query=True,
    )
    check("clean run records no semantic_failures", "semantic_failures" not in summary)


def test_session_missing_reference_id_not_double_counted_on_sync_failure():
    # When persist ALSO returns isSuccess:false (a sync failure), the missing-
    # referenceId branch must not add a second, redundant failure for the same step.
    t = FakeTransport(
        dry_run=False,
        responses={
            "connect/contexts": {"contextId": "NEW", "isSuccess": True},
            "persist-records": {"isSuccess": False, "message": "persist rejected"},
        },
    )
    session = _runtime.RuntimeSession(_runtime.RuntimeContextClient(t))
    summary = session.run(
        create_spec={"context_definition_id": "11O1", "mapping_id": "11j1",
                     "data": {"Order": []}},
        persist_target_mapping_id="11j2",
        persist_poll_seconds=0,
    )
    persist_failures = [f for f in (summary.get("semantic_failures") or [])
                        if f["step"] == "persist_records"]
    check("a sync-failed persist yields exactly one persist_records failure",
          len(persist_failures) == 1)


# --------------------------------------------------------------------------- #
# list_context_interfaces — response normalization (_rows, _count_interface_tags)
# --------------------------------------------------------------------------- #

def test_lci_rows_from_metadata_list_shape():
    # The live v67.0 list shape: a wrapper keyed contextDefinitionInterfaceMetadataList.
    response = {
        "contextDefinitionInterfaceMetadataList": [
            {"interfaceName": "DemoContextInterface", "version": 63.1},
            {"interfaceName": "StandaloneBillingContextInterface", "version": 64.6},
        ]
    }
    rows = lci._rows(response)
    check("list-shape rows are unwrapped from the metadata-list key", len(rows) == 2)
    check("list-shape rows carry interfaceName",
          rows[0]["interfaceName"] == "DemoContextInterface")


def test_lci_rows_from_singular_by_name_shape():
    # The by-name GET nests the row under the singular key + a node-tag tree.
    response = {
        "contextDefinitionInterfaceMetadata": {
            "developerName": "DemoContextInterface", "version": 63.1
        },
        "contextDefinitionInterfaceNodeTagList": [],
    }
    rows = lci._rows(response)
    check("by-name row is unwrapped from the singular key", len(rows) == 1)
    check("by-name row carries developerName",
          rows[0]["developerName"] == "DemoContextInterface")


def test_lci_rows_bare_list_and_unknown_envelope():
    check("a bare list passes through", len(lci._rows([{"name": "X"}, {"name": "Y"}])) == 2)
    check("an unrecognized envelope without a name yields no bogus row",
          lci._rows({"someWrapper": {"nested": 1}}) == [])
    check("a bare interface row (has a name) is wrapped",
          len(lci._rows({"interfaceName": "Solo"})) == 1)


def test_lci_count_interface_tags_recurses():
    response = {
        "contextDefinitionInterfaceNodeTagList": [
            {
                "name": "Root",
                "attributeTags": [{"name": "a1"}, {"name": "a2"}],
                "childNodeTags": [
                    {"name": "Child", "attributeTags": [{"name": "a3"}]},
                ],
            },
        ]
    }
    counts = lci._count_interface_tags(response)
    check("interface node-tag count includes nested nodes", counts == (2, 3))
    check("no node-tag list → None (e.g. the list endpoint)",
          lci._count_interface_tags({"contextDefinitionInterfaceMetadataList": []}) is None)


def test_session_default_scope():
    import context_session as cs
    A = argparse.Namespace
    base = dict(context_scope=None, query=False, persist=False, update_attr=None, write_tag=None, keep=False)
    check("no later step keeps scope unset", cs.effective_scope(A(**base)) is None)
    check("--query defaults to SESSION", cs.effective_scope(A(**{**base, "query": True})) == "SESSION")
    check("--persist defaults to SESSION", cs.effective_scope(A(**{**base, "persist": True})) == "SESSION")
    check("--update-attr defaults to SESSION",
          cs.effective_scope(A(**{**base, "update_attr": [["-", "a", "b"]]})) == "SESSION")
    check("--write-tag defaults to SESSION",
          cs.effective_scope(A(**{**base, "write_tag": [["-", "t", "v"]]})) == "SESSION")
    check("--keep defaults to SESSION", cs.effective_scope(A(**{**base, "keep": True})) == "SESSION")
    check("explicit REQUEST is kept",
          cs.effective_scope(A(**{**base, "query": True, "context_scope": "REQUEST"})) == "REQUEST")


# --------------------------------------------------------------------------- #

def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
