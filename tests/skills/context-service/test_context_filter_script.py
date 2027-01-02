#!/usr/bin/env python3
"""Offline tests for skills/context-service/scripts/manage_context_filter.py with a fake org.

    python tests/skills/context-service/test_context_filter_script.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "context-service", "scripts"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

import manage_context_filter as mcf  # noqa: E402

harness = Harness("context-filter-script")
check = harness.check


def _raises(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


def test_single_condition():
    c = mcf.build_condition({"attribute": "Status", "operator": "EQUALS", "value": "Active"})
    check("single condition shape", c == {"attribute": "Status", "operator": "EQUALS",
                                          "operands": [{"value": "Active", "type": "STRING"}]})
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
    out = mcf.build_filters_per_node({"Child": {
        "filter": {"attribute": "Status", "operator": "EQUALS", "value": "Active"},
        "sort": [{"attribute": "Amount", "ascending": False}], "limit": 3}})
    n = out["Child"]
    check("limit stringified", n["limit"] == "3")
    check("sort carried", n["orderByConditions"] == [
        {"orderByAttribute": "Amount", "ascending": False, "nullsFirst": False}])
    check("sort without limit rejected", _raises(mcf.build_filters_per_node, {"Child": {
        "sort": [{"attribute": "Amount"}]}}))
    check("empty node rejected", _raises(mcf.build_filters_per_node, {"Child": {}}))
    check("unknown key rejected", _raises(mcf.build_filters_per_node, {"Child": {"where": 1}}))
    check("empty spec rejected", _raises(mcf.build_filters_per_node, {}))
    one = {"attribute": "a", "operator": "EQUALS", "value": "x"}
    for what, body in {
        "a string for 'values'": {"filter": {"attribute": "a", "operator": "IN", "values": "ABC"}},
        "both value and values": {"filter": {**one, "values": ["x"]}},
        "an empty filter beside a limit": {"filter": {}, "limit": 5},
        "a misspelt sort key": {"sort": [{"attribute": "a", "asc": False}], "limit": 5},
        "a condition beside a group": {"filter": {"all": [one], **one}},
        "a misspelt condition key": {"filter": {**one, "typ": "CURRENCY"}},
        "a node that is not an object": [one],
    }.items():
        check(f"{what} is rejected, not dropped", _raises(mcf.build_filters_per_node, {"Child": body}))


def test_roundtrip_compare():
    want = mcf.build_filters_per_node({"Child": {
        "filter": {"attribute": "Amount", "operator": "GT", "value": 5000, "type": "CURRENCY"}, "limit": 3}})
    raw = json.dumps(want).replace('"', "&quot;")
    got = mcf.parse_filters_per_node(raw)
    check("unescapes HTML-escaped GET body", got == want)
    echoed = json.loads(json.dumps(want))
    echoed["Child"]["limit"] = 3
    echoed["Child"]["filterCondition"]["operands"][0]["value"] = 5000.0
    check("limit int / number float compare equal", mcf.same_filters(echoed, want))
    echoed["Child"]["filterCondition"]["operands"][0]["value"] = 4000
    check("different value compares unequal", not mcf.same_filters(echoed, want))


class Org:
    """The Connect resource with its filters by API name; answers are HTML-escaped as the platform's are."""

    def __init__(self, **filters):
        self.filters, self.writes, self.ignore, self.unlisted = dict(filters), [], False, set()

    def get(self, path, org):
        if path.endswith("/context-definitions"):
            return {"contextDefinitionList": [{"developerName": "Ctx", "contextDefinitionId": "11O1", "activeVersionId": "11P1"}]}
        if not path.endswith("/context-filters"):
            wanted = path.rsplit("/", 1)[1]  # one that is not there is an answer too, not an error
            return next(({"isSuccess": True, **f} for f in self.filters.values() if f["contextDefinitionFilterId"] == wanted),
                        {"contextDefinitionFilterId": wanted, "isSuccess": False})
        return {"contextDefinitionFilterList": [f for f in self.filters.values() if f["filterApiName"] not in self.unlisted]}

    def request(self, method, path, body=None, *, target_org, dry_run=False):
        if dry_run:
            return {}
        self.writes.append((method, body))
        if self.ignore:
            return {}
        if method == "DELETE":
            self.filters = {k: v for k, v in self.filters.items() if v["contextDefinitionFilterId"] != path.rsplit("/", 1)[1]}
            return {}
        row = dict(body["filters"][0] if method == "POST" else body)
        row = {k: mcf.html.escape(v) for k, v in row.items()}
        stored = {"contextDefinitionFilterId": "1Tl1", **row}
        if method == "PATCH":
            stored["contextDefinitionFilterId"] = path.rsplit("/", 1)[1]
        self.filters[row["filterApiName"]] = stored
        return {"contextDefinitionFilterList": [stored]}

    def run(self, *argv, spec=None):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(mcf, "connect_get", self.get), mock.patch.object(mcf, "connect_request", self.request):
            if spec is not None:
                path = os.path.join(tmp, "spec.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(spec, fh)
                argv += ("--spec", path)
            try:
                code = mcf.main(["--target-org", "o", "--context", "Ctx", *argv])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue()


SPEC = {"Child": {"filter": {"attribute": "Status", "operator": "EQUALS", "value": "Active"}}}


def _stored(**extra):
    return {"filterApiName": "Old", "filterName": "Shown &amp; named", "description": "Why it is here", "contextDefinitionFilterId": "1Tl9",
            "filtersPerNode": json.dumps(mcf.build_filters_per_node(SPEC)).replace('"', "&quot;"), **extra}


def test_a_refused_update_exits_1():
    org = Org()
    org.run("--create", "New", spec=SPEC)
    stored = org.request
    org.request = lambda method, *a, **k: {**stored(method, *a, **k), **({"isSuccess": False} if method == "PATCH" else {})}
    code, _ = org.run("--update", "New", spec=SPEC)
    check("an update that the org refuses exits 1", code == 1)


def test_create_and_update_commands():
    org = Org()
    code, text = org.run("--create", "New", spec=SPEC)
    check("create posts one filter and reads it back", code == 0 and "read-back matches" in text and org.writes[0][0] == "POST")
    code, _ = org.run("--create", "New", spec=SPEC)
    check("create refuses an existing name", code == 1 and len(org.writes) == 1)
    org = Org()
    org.unlisted.add("New")
    check("a filter that the list omits is read back by id", org.run("--create", "New", spec=SPEC)[0] == 0)
    org = Org()
    org.ignore = True
    check("a create that stored nothing is an error", org.run("--create", "New", spec=SPEC)[0] == 1)
    org = Org()
    real = org.request
    org.request = lambda *a, **k: (real(*a, **k), org.filters.clear())[0]
    code, text = org.run("--create", "New", spec=SPEC)
    check("a filter whose id leads to nothing afterwards is an error in words", code == 1 and "is not in the org" in text, text)
    org = Org(Old=_stored())
    code, _ = org.run("--update", "Old", spec=SPEC)
    sent = org.writes[0][1]
    check("update keeps the display name and the description",
          code == 0 and sent["filterName"] == "Shown & named" and sent["description"] == "Why it is here", repr(sent))
    org.run("--update", "Old", "--label", "Next", "--description", "Other", spec=SPEC)
    check("update takes new ones", (org.writes[1][1]["filterName"], org.writes[1][1]["description"]) == ("Next", "Other"))
    org = Org(Old=_stored())
    org.ignore = True
    code, text = org.run("--update", "Old", "--label", "Next", spec=SPEC)
    check("a label that was not stored is a read-back error", code == 1 and "filterName" in text)
    org = Org(Old=_stored())
    org.ignore = True
    other = {"Child": {"filter": {"attribute": "Status", "operator": "EQUALS", "value": "Closed"}}}
    code, text = org.run("--update", "Old", spec=other)
    check("conditions that were not stored are a read-back error", code == 1 and "filtersPerNode" in text, text)
    check("update of a missing filter gives 1", Org().run("--update", "No", spec=SPEC)[0] == 1)
    org = Org()
    check("--dry-run sends no write", org.run("--create", "New", "--dry-run", spec=SPEC)[0] == 0 and not org.writes)
    check("a bad spec is refused before any call", Org().run("--create", "New", spec={"Child": {"where": 1}})[0] == 2)
    check("a missing --spec is refused", Org().run("--create", "New")[0] == 2)


def test_delete_command():
    org = Org(Old=_stored())
    for extra in ((), ("--dry-run",), ("--dry-run", "--confirm")):
        code, text = org.run("--delete", "Old", *extra)
        check(f"--delete {' '.join(extra)} is a preview and says so",
              code == 0 and not org.writes and "[preview]" in text and "deleted Old" not in text)
    code, text = org.run("--delete", "Old", "--confirm")
    check("--confirm deletes and reads back", code == 0 and "deleted Old" in text and not org.filters)
    org = Org(Old=_stored())
    org.ignore = True
    check("a filter that is still there is an error", org.run("--delete", "Old", "--confirm")[0] == 1)
    org = Org(Old=_stored())
    keep, org.request = org.request, lambda *a, **k: (keep(*a, **k) if k.get("dry_run") else org.unlisted.add("Old")) or {}
    check("one that only the list no longer shows is an error too", org.run("--delete", "Old", "--confirm")[0] == 1)
    org = Org(Old=_stored())
    org.request = lambda *a, **k: org.filters.clear() or {"isSuccess": False, "message": "no"}  # and the read that follows
    code, text = org.run("--delete", "Old", "--confirm")  # is refused in the words for a filter that is gone
    check("a refused delete is an error, whatever the read-back says", code == 1 and "did not delete Old" in text, text)

    org = Org(Old=_stored())
    real = org.request

    def lost(method, *a, **k):
        if method == "DELETE":
            raise mcf.ContextClientError("no reply", body="", returncode=1)
        return real(method, *a, **k)

    org.request = lost
    code, text = org.run("--delete", "Old", "--confirm")
    check("a reply lost on the DELETE is 1, not 2", code == 1 and "no reply" in text, repr((code, text)))
    org, calls = Org(Old=_stored()), []
    org.get = org.request = lambda *a, **k: calls.append(a) or {}
    code, text = org.run("--delete", "Old", "--confirm-delete")
    check("--confirm-delete is a usage error before any call", code == 2 and not calls, repr((code, calls, text)))


def test_read_commands():
    code, text = Org(Old=_stored()).run("--list")
    check("list names the filter and its nodes", code == 0 and "Old" in text and "nodes=Child" in text)
    code, text = Org(Old=_stored()).run("--get", "Old")
    check("get prints readable JSON", code == 0 and '"attribute": "Status"' in text)


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
