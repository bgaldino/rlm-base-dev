#!/usr/bin/env python3
"""Unit tests for the context-service skill's validate_context_plan.py.

Self-contained — no pytest required (matches this repo's lightweight test
convention; see tests/test_expression_set_schema.py). Run from the repo root
with base Python:

    python tests/skills/context-service/test_context_plan_validator.py

Exits 0 when all checks pass, 1 otherwise. Covers the offline lint gate the
project relies on pre-merge (AGENTS.md: "must be 0 errors"): the dataType /
fieldType / mappingType enums, the scoped ``__c`` custom-name rule (skipped for
create-new plans), the per-node / total / referenced-definition limits, the
banned ``primaryDomainObject`` key, the traversal INFO signal, and the
``nodeName`` (attribute) vs ``contextNode`` (mapping rule) key-name asymmetry
that is an easy authoring trip.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "context-service", "scripts"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

import validate_context_plan as V  # noqa: E402
from validate_context_plan import (  # noqa: E402
    LIMIT_ATTRS_PER_NODE,
    LIMIT_REFERENCED_DEFINITIONS,
    LIMIT_TOTAL_ATTRS,
    PlanResult,
    Severity,
)



# ----------------------------------------------------------------------
# Harness
# ----------------------------------------------------------------------

harness = Harness("validator")
check = harness.check


def _validate(plan):
    """Run the per-plan rule set over a plan dict and return the PlanResult."""
    result = PlanResult(path="<test>")
    V._validate_plan_object(plan, result, "test")
    return result


def _errors(result):
    return [i.message for i in result.errors]


def _warnings(result):
    return [i.message for i in result.warnings]


def _infos(result):
    return [i.message for i in result.issues if i.severity is Severity.INFO]


def _has(messages, substring):
    return any(substring in m for m in messages)


# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------

def _minimal_extend_plan():
    """A minimal additive plan onto a standard/extended base (not create-new)."""
    return {
        "developerName": "RLM_SalesTransactionContext",
        "contextAttributesByName": [
            {
                "nodeName": "SalesTransaction",
                "name": "RampMode__c",
                "dataType": "STRING",
                "fieldType": "INPUTOUTPUT",
            }
        ],
        "mappingRules": [
            {
                "mappingName": "QuoteEntitiesMapping",
                "contextNode": "SalesTransaction",
                "contextAttribute": "RampMode__c",
                "mappingType": "SOBJECT",
                "sObject": "Quote",
                "sObjectField": "RLM_RampMode__c",
            },
            {
                "mappingName": "OrderEntitiesMapping",
                "contextNode": "SalesTransaction",
                "contextAttribute": "RampMode__c",
                "mappingType": "SOBJECT",
                "sObject": "Order",
                "sObjectField": "RLM_RampMode__c",
            },
        ],
    }


def _clone(plan):
    return json.loads(json.dumps(plan))


# ----------------------------------------------------------------------
# Tests — happy path
# ----------------------------------------------------------------------

def test_minimal_extend_plan_passes():
    r = _validate(_minimal_extend_plan())
    check("minimal additive plan validates with 0 errors", not r.errors)


def test_committed_plans_pass():
    """The plans shipped in datasets/context_plans/ must lint with 0 errors."""
    from pathlib import Path

    manifests = V.discover_manifests(include_archive=False)
    check("at least one committed manifest discovered", len(manifests) > 0)
    for m in manifests:
        r = V.validate_manifest(Path(m))
        check(f"committed manifest lints clean: {Path(m).parent.name}", not r.errors)


def test_mapping_sections_in_the_wrong_shape_error():
    for section, value, wanted in (
            ("contextMappingUpdates", [{"name": "M"}], "contextMappingUpdates must be an object"),
            ("contextMappings", {"contextMappings": {"name": "M"}}, "contextMappings must be an object"),
            ("contextMappings", {"contextMappings": [{"description": "x"}]}, "entry must be an object with a name"),
            ("contextMappingUpdates", {"contextMappings": ["M"]}, "entry must be an object")):
        r = _validate({**_minimal_extend_plan(), section: value})
        check(f"{section} {json.dumps(value)} errors", _has(_errors(r), wanted))
    r = _validate({**_minimal_extend_plan(), "contextMappings": {"contextMappings": [{"name": "M"}]},
                   "contextMappingUpdates": {"contextMappings": [{"contextMappingId": "11j1", "isDefault": True}]}})
    check("both sections in the right shape pass", not r.errors)


def test_nested_mapping_sections_in_the_wrong_shape_error():
    node, row = {"contextNodeName": "N"}, {"contextAttributeName": "A"}
    for value, wanted in (
            (node, "contextNodeMappings must be a list"),
            ({"contextNodeMappings": node}, "contextNodeMappings must be a list"),
            (["N"], "contextNodeMappings[0] must be an object"),
            ([{**node, "attributeMappings": row}], "attributeMappings must be a list"),
            ([{**node, "attributeMappings": {"contextAttributeMappings": row}}], "attributeMappings must be a list"),
            ([{**node, "attributeMappings": ["A"]}], "attributeMappings[0] must be an object")):
        for section in ("contextMappings", "contextMappingUpdates"):
            entry = {"name": "M", "contextNodeMappings": value}
            r = _validate({**_minimal_extend_plan(), section: {"contextMappings": [entry]}})
            check(f"{section} {json.dumps(value)} errors", _has(_errors(r), wanted))
    for value in ([], [{**node, "attributeMappings": [row]}],
                  {"contextNodeMappings": [{**node, "attributeMappings": {"contextAttributeMappings": [row]}}]}):
        r = _validate({**_minimal_extend_plan(),
                       "contextMappingUpdates": {"contextMappings": [{"name": "M", "contextNodeMappings": value}]}})
        check(f"nested {json.dumps(value)} passes", not r.errors)


def test_one_attribute_mapped_twice_from_one_object_errors():
    rule = {"mappingName": "M", "contextNode": "N", "contextAttribute": "A__c", "sObject": "Quote", "sObjectField": "F"}
    for second, refused in (({**rule, "sObject": "quote", "sObjectField": "G"}, True),
                            ({**rule, "sObject": "Order"}, False),
                            ({**rule, "mappingName": "Other"}, False),
                            ({**rule, "contextNode": "Other"}, False)):
        r = _validate({**_minimal_extend_plan(), "mappingRules": [rule, second]})
        check(f"a second rule {json.dumps(second)} {'errors' if refused else 'passes'}",
              _has(_errors(r), "more than once") == refused)


SOURCE_KEYS = {"SOBJECT": ("sObject", "sObjectField", "childSObject", "childSObjectField"),
               "CONTEXT": ("sourceContextNode", "sourceContextAttribute")}


def _conflicting_bindings(manifests):
    """``(rules read, conflicts)``: each attribute that the mapping rules bind to different sources.

    The order of the applies could decide which source stays, and a run can end with success either way.
    """
    first, conflicts, read = {}, [], 0
    for manifest in manifests:
        loaded = json.loads(manifest.read_text())
        for entry in loaded.get("contexts") or [loaded]:
            plan = dict(entry)
            if entry.get("planFile"):
                plan = {**json.loads((manifest.parent / entry["planFile"]).read_text()), **entry}
            for rule in plan.get("mappingRules") or []:
                read += 1
                where = (plan["developerName"], rule["mappingName"], rule["contextNode"], rule["contextAttribute"])
                kind = (rule.get("mappingType") or "SOBJECT").upper()
                source = {key: rule[key] for key in SOURCE_KEYS[kind] if rule.get(key)}
                if kind == "SOBJECT" and "sObjectField" not in source:
                    continue  # maps the attribute but binds it to nothing, so it has no source to compare
                other_plan, other = first.setdefault(where, (manifest.parent.name, source))
                # Salesforce matches object and field names whatever their case.
                if {k: v.casefold() for k, v in source.items()} != {k: v.casefold() for k, v in other.items()}:
                    conflicts.append("{}, mapping {}, node {}, attribute {}: ".format(*where)
                                     + f"{other_plan} binds {other}, {manifest.parent.name} binds {source}")
    return read, conflicts


def test_shipped_plans_agree_on_shared_attributes():
    # archive/ is left out: no flow applies its plans, and they are kept as they were.
    read, conflicts = _conflicting_bindings(V.discover_manifests(include_archive=False))
    check("the shipped plans hold mapping rules to compare", read > 0)
    check("no two shipped plans bind one attribute to different sources: " + ("; ".join(conflicts) or "none"),
          not conflicts)


def test_conflicting_plans_are_named():
    import tempfile
    from pathlib import Path

    def bind(field, attribute="Partner__c"):
        return {"mappingName": "QuoteMap", "contextNode": "Header", "contextAttribute": attribute,
                "sObject": "Quote", "sObjectField": field}

    def conflicts_of(**plans):
        with tempfile.TemporaryDirectory() as tmp:
            manifests = []
            for name, (definition, rules) in plans.items():
                folder = Path(tmp) / name
                folder.mkdir()
                (folder / "plan.json").write_text(json.dumps({"mappingRules": rules}))
                manifests.append(folder / "manifest.json")
                manifests[-1].write_text(json.dumps(
                    {"contexts": [{"developerName": definition, "planFile": "plan.json"}]}))
            return _conflicting_bindings(manifests)

    read, conflicts = conflicts_of(One=("Ctx", [bind("PartnerId")]), Two=("Ctx", [bind("Other__c")]))
    check("two plans with different sources are one conflict", (read, len(conflicts)) == (2, 1))
    check("the conflict names both plans, the place and both sources",
          all(word in conflicts[0] for word in ("One", "Two", "Ctx", "QuoteMap", "Header", "Partner__c",
                                                "PartnerId", "Other__c")))
    same = {**bind("partnerid"), "mappingType": "SOBJECT"}
    check("the same source passes, whatever its case or a spelled-out default type",
          conflicts_of(One=("Ctx", [bind("PartnerId")]), Two=("Ctx", [same])) == (2, []))
    no_field = {key: value for key, value in bind("x").items() if key != "sObjectField"}
    check("a rule without a field has no source, so it is no conflict in either order",
          conflicts_of(One=("Ctx", [no_field]), Two=("Ctx", [bind("Other__c")])) == (2, [])
          and conflicts_of(One=("Ctx", [bind("Other__c")]), Two=("Ctx", [no_field])) == (2, []))
    context = {**no_field, "mappingType": "CONTEXT", "sourceContextNode": "Asset", "sourceContextAttribute": "A__c"}
    check("a CONTEXT rule is compared by its source node and attribute alone",
          conflicts_of(One=("Ctx", [context]), Two=("Ctx", [{**context, "mappedContextDefinitionName": "Ctx"}])) == (2, [])
          and len(conflicts_of(One=("Ctx", [context]), Two=("Ctx", [bind("Other__c")]))[1]) == 1
          and len(conflicts_of(One=("Ctx", [context]),
                               Two=("Ctx", [{**context, "sourceContextAttribute": "B__c"}]))[1]) == 1)
    check("another definition or another attribute is no conflict",
          conflicts_of(One=("Ctx", [bind("PartnerId")]), Two=("Ctx2", [bind("Other__c")]),
                       Three=("Ctx", [bind("Other__c", "Else__c")])) == (3, []))
    check("no plans means no rules read, which the shipped-plan test refuses", _conflicting_bindings([]) == (0, []))


# ----------------------------------------------------------------------
# Tests — enums
# ----------------------------------------------------------------------

def test_bad_datatype_errors():
    p = _clone(_minimal_extend_plan())
    p["contextAttributesByName"][0]["dataType"] = "Bogus"
    r = _validate(p)
    check("invalid dataType errors", _has(_errors(r), "invalid dataType 'Bogus'"))


def test_bad_fieldtype_errors():
    p = _clone(_minimal_extend_plan())
    p["contextAttributesByName"][0]["fieldType"] = "Nope"
    r = _validate(p)
    check("invalid fieldType errors", _has(_errors(r), "invalid fieldType 'Nope'"))


def test_bad_mappingtype_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0]["mappingType"] = "WEIRD"
    r = _validate(p)
    check("invalid mappingType errors", _has(_errors(r), "invalid mappingType 'WEIRD'"))


# ----------------------------------------------------------------------
# Tests — __c suffix rule (scoped: extend base yes, create-new no)
# ----------------------------------------------------------------------

def test_missing_c_suffix_on_extend_errors():
    p = _clone(_minimal_extend_plan())
    p["contextAttributesByName"][0]["name"] = "RampMode"  # no __c
    r = _validate(p)
    check(
        "custom attr on extended base without __c errors",
        _has(_errors(r), "should end with '__c'"),
    )


def test_missing_c_suffix_on_create_new_ok():
    p = _clone(_minimal_extend_plan())
    p["create"] = True
    p["label"] = "My Custom Context"
    p["contextAttributesByName"][0]["name"] = "RampMode"  # no __c, but create-new
    r = _validate(p)
    check(
        "create-new plan exempts the __c suffix rule",
        not _has(_errors(r), "should end with '__c'"),
    )


def test_stdctx_suffix_is_not_flagged():
    p = _clone(_minimal_extend_plan())
    p["contextAttributesByName"][0]["name"] = "SomeInherited__stdctx"
    r = _validate(p)
    check(
        "a __stdctx-suffixed name is not flagged as needing __c",
        not _has(_errors(r), "should end with '__c'"),
    )


# ----------------------------------------------------------------------
# Tests — key-name asymmetry (nodeName vs contextNode)
# ----------------------------------------------------------------------

def test_attribute_uses_nodeName_not_node():
    p = _clone(_minimal_extend_plan())
    del p["contextAttributesByName"][0]["nodeName"]
    p["contextAttributesByName"][0]["node"] = "SalesTransaction"  # wrong key
    r = _validate(p)
    check(
        "attribute keyed on 'node' errors (must be 'nodeName')",
        _has(_errors(r), "attribute missing required 'nodeName'"),
    )


def test_mapping_rule_uses_contextNode_not_nodeName():
    p = _clone(_minimal_extend_plan())
    del p["mappingRules"][0]["contextNode"]
    p["mappingRules"][0]["nodeName"] = "SalesTransaction"  # wrong key for a rule
    r = _validate(p)
    check(
        "mapping rule keyed on 'nodeName' errors (must be 'contextNode')",
        _has(_errors(r), "mapping rule missing required 'contextNode'"),
    )


# ----------------------------------------------------------------------
# Tests — limits
# ----------------------------------------------------------------------

def test_total_attr_limit_errors():
    p = _clone(_minimal_extend_plan())
    # spread across many nodes so the per-node limit is not what trips first
    p["contextAttributesByName"] = [
        {"nodeName": f"Node{i // LIMIT_ATTRS_PER_NODE}", "name": f"A{i}__c",
         "dataType": "STRING", "fieldType": "INPUTOUTPUT"}
        for i in range(LIMIT_TOTAL_ATTRS + 1)
    ]
    r = _validate(p)
    check(
        "exceeding the total attribute limit errors",
        _has(_errors(r), "exceeding the total limit"),
    )


def test_per_node_attr_limit_errors():
    p = _clone(_minimal_extend_plan())
    p["contextAttributesByName"] = [
        {"nodeName": "SalesTransaction", "name": f"A{i}__c",
         "dataType": "STRING", "fieldType": "INPUTOUTPUT"}
        for i in range(LIMIT_ATTRS_PER_NODE + 1)
    ]
    r = _validate(p)
    check(
        "exceeding the per-node attribute limit errors",
        _has(_errors(r), "exceeding the per-node limit"),
    )


def test_referenced_definition_limit_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"] = [
        {
            "mappingName": f"CtxMap{i}",
            "contextNode": "SalesTransaction",
            "contextAttribute": "RampMode__c",
            "mappingType": "CONTEXT",
            "sourceContextNode": "N",
            "sourceContextAttribute": "A",
            "mappedContextDefinitionName": f"RLM_Ref{i}Context",
        }
        for i in range(LIMIT_REFERENCED_DEFINITIONS + 1)
    ]
    r = _validate(p)
    check(
        "exceeding the referenced-definition limit errors",
        _has(_errors(r), "exceeding the limit"),
    )


# ----------------------------------------------------------------------
# Tests — banned keys, required keys, traversal signal
# ----------------------------------------------------------------------

def test_banned_primary_domain_object_errors():
    for banned in ("primaryDomainObject", "primaryObject"):
        p = _clone(_minimal_extend_plan())
        p[banned] = "Quote"
        r = _validate(p)
        check(
            f"banned key '{banned}' errors",
            _has(_errors(r), f"'{banned}' is not accepted"),
        )


def test_missing_developer_name_errors():
    p = _clone(_minimal_extend_plan())
    del p["developerName"]
    r = _validate(p)
    check(
        "missing developerName errors",
        _has(_errors(r), "missing required 'developerName'"),
    )


def test_sobject_rule_missing_sobject_errors():
    p = _clone(_minimal_extend_plan())
    del p["mappingRules"][0]["sObject"]
    r = _validate(p)
    check(
        "SOBJECT rule without sObject errors",
        _has(_errors(r), "SOBJECT rule missing required 'sObject'"),
    )


def test_traversal_rule_emits_info_signal():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0]["childSObject"] = "Product2"
    p["mappingRules"][0]["childSObjectField"] = "ProductCode"
    r = _validate(p)
    check(
        "relationship-traversal rule emits the SObject-REST INFO note",
        _has(_infos(r), "relationship-traversal rule"),
    )


def test_traversal_child_field_without_child_object_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0]["childSObjectField"] = "ProductCode"  # no childSObject
    r = _validate(p)
    check(
        "childSObjectField without childSObject errors",
        _has(_errors(r), "traversal rule missing 'childSObject'"),
    )


def test_traversal_child_field_without_first_hop_field_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0].update(childSObject="Product2", childSObjectField="ProductCode")
    del p["mappingRules"][0]["sObjectField"]
    r = _validate(p)
    check(
        "childSObjectField without sObjectField errors",
        _has(_errors(r), "traversal rule missing 'sObjectField'"),
    )


def test_traversal_child_object_without_child_field_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0]["childSObject"] = "Product2"  # no childSObjectField
    r = _validate(p)
    check(
        "childSObject without childSObjectField errors",
        _has(_errors(r), "traversal rule missing 'childSObjectField'"),
    )


# ----------------------------------------------------------------------
# Tests — hierarchy hydration mappings
# ----------------------------------------------------------------------

def _child_sobject_plan():
    return {
        "create": True,
        "developerName": "TestDocGenContext",
        "label": "Test DocGen Context",
        "contextNodeDefinitions": [
            {"name": "Quote"},
            {"name": "Line", "parentNodeName": "Quote"},
        ],
        "mappingRules": [
            {
                "mappingName": "QuoteMapping",
                "contextNode": "Line",
                "contextAttribute": "ProductName",
                "mappingType": "SOBJECT",
                "sObject": "QuoteLineItem",
                "sObjectField": "Name",
            },
            {
                "mappingName": "QuoteMapping",
                "contextNode": "Line",
                "contextAttribute": "ParentReference",
                "mappingType": "SOBJECT",
                "sObject": "QuoteLineItem",
                "sObjectField": "QuoteId",
            },
        ],
    }


def test_sobject_mapped_child_requires_parent_reference():
    p = _child_sobject_plan()
    p["mappingRules"] = p["mappingRules"][:1]
    r = _validate(p)
    check(
        "SObject-mapped child without ParentReference errors",
        _has(_errors(r), "must map its auto-created ParentReference"),
    )


def test_sobject_mapped_child_parent_reference_passes():
    r = _validate(_child_sobject_plan())
    check(
        "SObject-mapped child with ParentReference mapping validates",
        not _has(_errors(r), "ParentReference"),
    )


def test_second_mapping_group_needs_its_own_parent_reference():
    """One group's ParentReference must not vouch for a sibling group.

    The translator applies rules per (mappingName, nodeId, sObject), so a
    second mapping over the same child node hydrates independently.
    """
    p = _child_sobject_plan()
    p["mappingRules"].append({
        "mappingName": "SecondMapping",
        "contextNode": "Line",
        "contextAttribute": "ProductCode",
        "mappingType": "SOBJECT",
        "sObject": "QuoteLineItem",
        "sObjectField": "ProductCode",
    })
    r = _validate(p)
    check(
        "second mapping over the same child node needs its own ParentReference",
        _has(_errors(r), "mapping 'SecondMapping'"),
    )


def test_second_sobject_group_needs_its_own_parent_reference():
    p = _child_sobject_plan()
    p["mappingRules"].append({
        "mappingName": "QuoteMapping",
        "contextNode": "Line",
        "contextAttribute": "AdjustmentAmount",
        "mappingType": "SOBJECT",
        "sObject": "QuoteLineItemAdjustment",
        "sObjectField": "Amount",
    })
    r = _validate(p)
    check(
        "second sObject on the same child node needs its own ParentReference",
        _has(_errors(r), "sObject 'QuoteLineItemAdjustment'"),
    )


def test_each_mapping_group_with_parent_reference_passes():
    p = _child_sobject_plan()
    p["mappingRules"].extend([
        {
            "mappingName": "SecondMapping",
            "contextNode": "Line",
            "contextAttribute": "ProductCode",
            "mappingType": "SOBJECT",
            "sObject": "QuoteLineItem",
            "sObjectField": "ProductCode",
        },
        {
            "mappingName": "SecondMapping",
            "contextNode": "Line",
            "contextAttribute": "ParentReference",
            "mappingType": "SOBJECT",
            "sObject": "QuoteLineItem",
            "sObjectField": "QuoteId",
        },
    ])
    r = _validate(p)
    check(
        "every mapping group carrying its own ParentReference validates",
        not _has(_errors(r), "ParentReference"),
    )


# ----------------------------------------------------------------------
# Tests — Quote/Order lens parity
# ----------------------------------------------------------------------

def test_quote_only_custom_attribute_errors():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"] = p["mappingRules"][:1]  # drop the Order rule
    r = _validate(p)
    check(
        "custom attribute mapped on Quote only errors",
        _has(_errors(r), "SalesTransaction.RampMode__c is mapped on QuoteEntitiesMapping but not"),
    )


def test_order_rule_without_sobject_field_satisfies_parity():
    p = _clone(_minimal_extend_plan())
    del p["mappingRules"][1]["sObjectField"]
    r = _validate(p)
    check(
        "Order rule with no sObjectField satisfies parity",
        not _has(_errors(r), "OrderEntitiesMapping"),
    )


def test_parity_is_per_node_and_attribute():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][1]["contextNode"] = "SalesTransactionItem"  # same attribute, other node
    r = _validate(p)
    check(
        "an Order rule on a different node does not satisfy parity",
        _has(_errors(r), "SalesTransaction.RampMode__c is mapped on QuoteEntitiesMapping but not"),
    )


def test_quote_only_standard_attribute_is_not_flagged():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"] = [dict(p["mappingRules"][0], contextAttribute="QuoteAccount")]
    r = _validate(p)
    check(
        "standard (non-__c) attribute mapped on Quote only is not flagged",
        not _has(_errors(r), "OrderEntitiesMapping"),
    )


def test_malformed_attribute_does_not_crash_parity():
    p = _clone(_minimal_extend_plan())
    p["mappingRules"][0]["contextAttribute"] = ["RampMode__c"]  # unhashable, not a string
    r = _validate(p)
    check(
        "non-string contextAttribute does not crash the parity rule",
        not _has(_errors(r), "OrderEntitiesMapping"),
    )


def test_create_new_plan_skips_parity():
    p = _clone(_minimal_extend_plan())
    p["create"] = True
    p["label"] = "Test"
    p["mappingRules"] = p["mappingRules"][:1]
    r = _validate(p)
    check(
        "create-new plans are exempt from the parity rule",
        not _has(_errors(r), "OrderEntitiesMapping"),
    )


def test_without_a_clone_and_without_an_argument_it_ends_cleanly():
    scripts = os.path.dirname(os.path.abspath(V.__file__))
    with tempfile.TemporaryDirectory() as tmp:
        lone, cwd = os.path.join(tmp, "a", "context-service", "scripts"), os.path.join(tmp, "empty")
        shutil.copytree(scripts, lone, ignore=shutil.ignore_patterns("__pycache__"))
        os.mkdir(cwd)
        run = subprocess.run([sys.executable, os.path.join(lone, "validate_context_plan.py")],
                             cwd=cwd, capture_output=True, text=True, timeout=60)
        check("a copied skill without a clone finds no manifest and exits 1",
              run.returncode == 1 and "No manifests found" in run.stdout and not run.stderr,
              repr((run.returncode, run.stdout, run.stderr[-300:])))


def test_a_skill_copied_to_a_shallow_folder_can_be_loaded():
    with open(V.__file__, encoding="utf-8") as fh:
        source = fh.read()
    path, loaded = sys.path[:], {"__name__": V.__name__, "__file__": "/context-service/scripts/validate_context_plan.py"}
    try:
        exec(compile(source, loaded["__file__"], "exec"), loaded)
        problem = None
    except IndexError as exc:
        problem = exc
    finally:
        sys.path[:] = path
    check("a folder with fewer parents than a clone is no IndexError", problem is None, repr(problem))


# ----------------------------------------------------------------------

def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
