#!/usr/bin/env python3
"""Offline tests for scripts/context_service/definition/manage_context_filter.py (pure builders).

    python tests/test_context_filter_script.py
"""
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "tests"))
from _harness import Harness  # noqa: E402

import scripts.context_service.definition.manage_context_filter as mcf  # noqa: E402

harness = Harness("context-filter-script")
check = harness.check


def _raises(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


def test_single_condition():
    c = mcf.build_condition({"attribute": "Stage", "operator": "EQUALS", "value": "Closed Won"})
    check("single condition shape", c == {"attribute": "Stage", "operator": "EQUALS",
                                          "operands": [{"value": "Closed Won", "type": "STRING"}]})
    c = mcf.build_condition({"attribute": "Amount", "operator": "GT_EQ", "value": 5000, "type": "currency"})
    check("typed numeric operand uppercased, number kept",
          c["operands"] == [{"value": 5000, "type": "CURRENCY"}])
    c = mcf.build_condition({"attribute": "Category", "operator": "IN", "values": ["A", "B"]})
    check("IN takes several operands", len(c["operands"]) == 2)


def test_composites():
    c = mcf.build_condition({"all": [
        {"attribute": "a", "operator": "EQUALS", "value": "x"},
        {"any": [{"attribute": "b", "operator": "EQUALS", "value": "y"},
                 {"attribute": "c", "operator": "EQUALS", "value": "z"}]}]})
    check("all -> AND composite", c["composite"] is True and c["logicalOperator"] == "AND")
    inner = c["underlyingConditions"][1]
    check("nested any -> OR composite", inner["logicalOperator"] == "OR" and inner["composite"] is True)
    check("empty group rejected", _raises(mcf.build_condition, {"all": []}))
    check("all+any rejected", _raises(mcf.build_condition, {"all": [{}], "any": [{}]}))
    check("missing value rejected", _raises(mcf.build_condition, {"attribute": "a", "operator": "EQUALS"}))


def test_filters_per_node():
    out = mcf.build_filters_per_node({"Deal": {
        "filter": {"attribute": "Stage", "operator": "EQUALS", "value": "Closed Won"},
        "sort": [{"attribute": "Amount", "ascending": False}], "limit": 3}})
    n = out["Deal"]
    check("limit stringified", n["limit"] == "3")
    check("sort carried", n["orderByConditions"] == [
        {"orderByAttribute": "Amount", "ascending": False, "nullsFirst": False}])
    check("sort without limit rejected", _raises(mcf.build_filters_per_node, {"Deal": {
        "sort": [{"attribute": "Amount"}]}}))
    check("empty node rejected", _raises(mcf.build_filters_per_node, {"Deal": {}}))
    check("unknown key rejected", _raises(mcf.build_filters_per_node, {"Deal": {"where": 1}}))
    check("empty spec rejected", _raises(mcf.build_filters_per_node, {}))


def test_roundtrip_compare():
    want = mcf.build_filters_per_node({"Deal": {
        "filter": {"attribute": "Amount", "operator": "GT", "value": 5000, "type": "CURRENCY"}, "limit": 3}})
    raw = json.dumps(want).replace('"', "&quot;")
    got = mcf.parse_filters_per_node(raw)
    check("unescapes HTML-escaped GET body", got == want)
    echoed = json.loads(json.dumps(want))
    echoed["Deal"]["limit"] = 3
    echoed["Deal"]["filterCondition"]["operands"][0]["value"] = 5000.0
    check("limit int / number float compare equal", mcf.same_filters(echoed, want))
    echoed["Deal"]["filterCondition"]["operands"][0]["value"] = 4000
    check("different value compares unequal", not mcf.same_filters(echoed, want))


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
