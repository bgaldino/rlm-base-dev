#!/usr/bin/env python3
"""Offline unit tests for the expression-sets skill's own toolkit (``skills/expression-sets/scripts/``).

No org, no ``sf`` CLI, no pytest — a plain ``check()`` runner (matching the style
of ``tests/test_expression_set_schema.py``). Exercises the package's OWN pure
modules — ``_graph`` (producer/consumer index + scope + orphans), ``_payload``
(verb-specific field rules + HTML-entity normalization), ``_overlay`` (step /
variable merge), ``_tooling`` (step-label read/derive/apply + Metadata read-only
strip), and ``export_expression_set_overlay.build_overlay`` (the slice-to-overlay
logic) — plus a parity check that the two shipped overlay fixtures still pass the
validator.

These are independent of the CCI task's suite (``tests/test_expression_set_schema.py``),
which tests ``tasks/`` and
the validator's rules (``_schema``) — this file tests the skill's scripts only.

Run:  python tests/skills/expression-sets/test_expression_sets_toolkit.py
Exit: 0 = all pass, 1 = one or more failures.
"""

import importlib.util
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO_ROOT / "skills" / "expression-sets" / "scripts"), str(REPO_ROOT)]
from expression_sets._graph import (  # noqa: E402
    SCOPE_CUSTOM,
    SCOPE_STANDARD,
    SCOPE_VERSION,
    ExpressionSetGraph,
)
from expression_sets._overlay import (  # noqa: E402
    OverlayError,
    add_steps,
    apply_overlay,
    remove_steps,
    renumber_top_level_steps,
)
from expression_sets._payload import (  # noqa: E402
    normalize_html_entities,
    rewrite_version_id,
    strip_readonly_fields,
    unescape_value,
)
from expression_sets._schema import validate_overlay  # noqa: E402
from expression_sets._tooling import (  # noqa: E402
    apply_labels,
    capture_labels,
    derive_labels,
    humanize_name,
    label_drift,
    labels_from_metadata_xml,
    readable_labels,
    relabel_version,
    resolve_esdv,
    restore_labels_after_clobber,
    step_labels,
    strip_metadata_readonly,
)
from export_expression_set_overlay import build_overlay  # noqa: E402

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

harness = Harness("expression sets toolkit")
check = harness.check


def _param(name, value, *, input=False, output=False, ptype="Parameter"):
    """A customElement parameter in the real shape (name + input/output flags)."""
    return {"type": ptype, "name": name, "value": value,
            "input": input, "output": output}


def _sample_definition():
    """A small but realistically-shaped definition (mirrors the fixture param shape)."""
    return {
        "id": "OUTPUT_ONLY_TOP_ID",
        "developerName": "TEST_Proc",
        "versions": [{
            "id": "9QMsourceVERSIONid",
            "apiName": "TEST_Proc_V1",
            "enabled": True,
            "variables": [
                {"name": "Constant_Markup", "dataType": "Numeric", "type": "Constant"},
            ],
            "steps": [
                {"name": "GetPrice", "parentStep": None, "sequenceNumber": 1,
                 "stepType": "BusinessKnowledgeModel",
                 "customElement": {"definition": "LookupTable", "parameters": [
                     _param("out1", "ListPrice", output=True),
                     _param("in1", "RLM_RampMode__c", input=True)]}},
                {"name": "ApplyMarkup", "parentStep": None, "sequenceNumber": 2,
                 "stepType": "BusinessKnowledgeModel",
                 "customElement": {"definition": "Formula", "parameters": [
                     _param("in1", "ListPrice", input=True),
                     _param("in2", "Constant_Markup", input=True),
                     _param("in3", "AppliedDiscount__std", input=True),
                     _param("out1", "NetPrice", output=True),
                     {"type": "Formula", "name": "f", "value": "ListPrice * Constant_Markup"}]}},
                {"name": "DeadStep", "parentStep": None, "sequenceNumber": 3,
                 "stepType": "BusinessKnowledgeModel",
                 "customElement": {"definition": "Formula", "parameters": [
                     _param("out1", "UnusedOut", output=True)]}},
            ],
        }],
    }


# --------------------------------------------------------------------------- #
# _graph
# --------------------------------------------------------------------------- #

def test_graph():
    print("test_graph")
    g = ExpressionSetGraph(_sample_definition())
    check("ListPrice produced by GetPrice", g.produced_by("ListPrice") == ["GetPrice"],
          g.produced_by("ListPrice"))
    check("ListPrice consumed by ApplyMarkup", g.consumed_by("ListPrice") == ["ApplyMarkup"],
          g.consumed_by("ListPrice"))
    check("Constant_Markup scope=version", g.scope("Constant_Markup") == SCOPE_VERSION)
    check("RLM_RampMode__c scope=custom", g.scope("RLM_RampMode__c") == SCOPE_CUSTOM)
    check("NetPrice scope=standard", g.scope("NetPrice") == SCOPE_STANDARD)

    orph = g.orphans()
    check("RLM_RampMode__c consumed-no-producer",
          "RLM_RampMode__c" in orph["consumed_no_producer"], orph["consumed_no_producer"])
    check("RLM_RampMode__c undeclared-custom",
          "RLM_RampMode__c" in orph["undeclared_custom"], orph["undeclared_custom"])
    check("NetPrice + UnusedOut produced-unused",
          set(orph["produced_unused"]) == {"NetPrice", "UnusedOut"}, orph["produced_unused"])
    check("Constant_Markup NOT orphaned (declared version var)",
          "Constant_Markup" not in orph["consumed_no_producer"])

    closure = g.step_closure("ApplyMarkup")
    consumed_names = {c["name"] for c in closure["consumes"]}
    check("ApplyMarkup closure produces NetPrice", closure["produces"] == ["NetPrice"])
    check("ApplyMarkup closure consumes ListPrice+Constant_Markup",
          {"ListPrice", "Constant_Markup"} <= consumed_names, consumed_names)

    # ordered_steps: flat execution order — top-level by sequenceNumber, a
    # parent's children nested right after it.
    og = ExpressionSetGraph({"versions": [{"apiName": "V", "variables": [], "steps": [
        {"name": "B", "parentStep": None, "sequenceNumber": 2, "customElement": {"parameters": []}},
        {"name": "A", "parentStep": None, "sequenceNumber": 1, "customElement": {"parameters": []}},
        {"name": "A_kid2", "parentStep": "A", "sequenceNumber": 2, "customElement": {"parameters": []}},
        {"name": "A_kid1", "parentStep": "A", "sequenceNumber": 1, "customElement": {"parameters": []}},
    ]}]})
    order = [s["name"] for s in og.ordered_steps()]
    check("ordered_steps nests children after parent in sequence order",
          order == ["A", "A_kid1", "A_kid2", "B"], order)


# --------------------------------------------------------------------------- #
# _payload
# --------------------------------------------------------------------------- #

def test_payload():
    print("test_payload")
    defn = _sample_definition()

    # PATCH shape: top-level id stripped, version id KEPT.
    patched = strip_readonly_fields(defn, for_create=False)
    check("PATCH strips top-level id", "id" not in patched)
    check("PATCH keeps version id", patched["versions"][0].get("id") == "9QMsourceVERSIONid")
    check("strip does not mutate input", "id" in defn)

    # POST-create shape: version id ALSO stripped.
    created = strip_readonly_fields(defn, for_create=True)
    check("POST strips top-level id", "id" not in created)
    check("POST strips version id", "id" not in created["versions"][0])

    # developerName (SObject field) → folded into apiName (Connect field) + dropped;
    # the Connect API rejects developerName with JSON_PARSER_ERROR.
    dev_only = {"developerName": "RLM_Foo", "versions": []}
    folded = strip_readonly_fields(dev_only)
    check("developerName folded into apiName", folded.get("apiName") == "RLM_Foo")
    check("developerName dropped after fold", "developerName" not in folded)
    # apiName wins when both present.
    both = strip_readonly_fields({"apiName": "RLM_Api", "developerName": "RLM_Dev", "versions": []})
    check("apiName preserved over developerName", both.get("apiName") == "RLM_Api")
    check("developerName dropped when apiName present", "developerName" not in both)

    # rewrite_version_id → target id (PATCH path).
    rw = rewrite_version_id(deepcopy(patched), "9QMtargetVERSIONid")
    check("rewrite sets target version id", rw["versions"][0]["id"] == "9QMtargetVERSIONid")

    # HTML-entity normalization inverts a GET-escaped value.
    escaped = {"a": "x &quot;y&quot; &#39;z&#39; &amp; w"}
    un = normalize_html_entities(escaped)
    check("normalize unescapes entities", un["a"] == 'x "y" \'z\' & w', un["a"])
    check("normalize(enabled=False) is a no-op",
          normalize_html_entities(escaped, enabled=False) == escaped)
    check("unescape_value recurses lists/dicts",
          unescape_value({"l": ["&amp;", {"k": "&lt;"}]}) == {"l": ["&", {"k": "<"}]})
    check("normalize does not mutate input", escaped["a"] == "x &quot;y&quot; &#39;z&#39; &amp; w")


# --------------------------------------------------------------------------- #
# _overlay
# --------------------------------------------------------------------------- #

def test_overlay():
    print("test_overlay")
    steps = [
        {"name": "A", "parentStep": None, "sequenceNumber": 1},
        {"name": "B", "parentStep": None, "sequenceNumber": 2},
        {"name": "C", "parentStep": None, "sequenceNumber": 3},
    ]

    # add after B → sequence 3, C bumps to 4.
    added = add_steps(deepcopy(steps), [{"name": "NEW", "placement": {"afterStep": "B"}}])
    seq = {s["name"]: s["sequenceNumber"] for s in added}
    check("add afterStep places at target+1", seq["NEW"] == 3, seq)
    check("add afterStep bumps later step", seq["C"] == 4, seq)

    # add before A → sequence 1, everything shifts up.
    before = add_steps(deepcopy(steps), [{"name": "PRE", "placement": {"beforeStep": "A"}}])
    bseq = {s["name"]: s["sequenceNumber"] for s in before}
    check("add beforeStep places at target", bseq["PRE"] == 1, bseq)
    check("add beforeStep shifts A", bseq["A"] == 2, bseq)

    # An overlay 'label' rides along for the Tooling relabel but must NEVER reach
    # the Connect step payload (Connect rejects it → JSON_PARSER_ERROR).
    labelled = add_steps(deepcopy(steps),
                         [{"name": "LBL", "label": "My Label",
                           "placement": {"afterStep": "A"}}])
    new_step = next(s for s in labelled if s["name"] == "LBL")
    check("overlay label stripped from Connect step", "label" not in new_step, new_step)
    check("overlay placement stripped from Connect step", "placement" not in new_step)

    # remove B → renumber contiguous.
    removed = remove_steps(deepcopy(steps), [{"name": "B"}])
    rseq = {s["name"]: s["sequenceNumber"] for s in removed}
    check("remove drops B", "B" not in rseq)
    check("remove renumbers contiguous", rseq == {"A": 1, "C": 2}, rseq)

    # renumber_top_level_steps leaves children alone.
    with_child = [
        {"name": "P", "parentStep": None, "sequenceNumber": 5},
        {"name": "K", "parentStep": "P", "sequenceNumber": 9},
    ]
    rn = renumber_top_level_steps(deepcopy(with_child))
    m = {s["name"]: s["sequenceNumber"] for s in rn}
    check("renumber sets top-level to 1", m["P"] == 1, m)
    check("renumber leaves child seq untouched", m["K"] == 9, m)

    # updateSteps on a missing target raises.
    raised = False
    try:
        apply_overlay(_sample_definition(), {"updateSteps": [{"name": "NOPE", "x": 1}]})
    except OverlayError:
        raised = True
    check("updateSteps missing target raises", raised)

    # full apply_overlay round trip: add a variable + a step.
    result = apply_overlay(_sample_definition(), {
        "addVariables": [{"name": "Constant_New", "dataType": "Numeric", "type": "Constant"}],
        "addSteps": [{"name": "Extra", "parentStep": None,
                      "customElement": {"definition": "Formula", "parameters": [
                          _param("out1", "ExtraOut", output=True)]},
                      "placement": {"afterStep": "ApplyMarkup"}}],
    })
    v = result["versions"][0]
    names = {s["name"] for s in v["steps"]}
    var_names = {x["name"] for x in v["variables"]}
    check("apply_overlay adds step", "Extra" in names)
    check("apply_overlay adds variable", "Constant_New" in var_names)
    check("apply_overlay does not mutate source",
          "Extra" not in {s["name"] for s in _sample_definition()["versions"][0]["steps"]})


# --------------------------------------------------------------------------- #
# export_expression_set_overlay.build_overlay
# --------------------------------------------------------------------------- #

def test_build_overlay():
    print("test_build_overlay")
    defn = _sample_definition()

    # Slicing ApplyMarkup pulls its version dep (Constant_Markup), no custom.
    ov = build_overlay(defn, ["ApplyMarkup"], after="GetPrice")
    check("slice sets placement.afterStep",
          ov["addSteps"][0]["placement"] == {"afterStep": "GetPrice"})
    check("slice emits version dep as addVariables",
          [v["name"] for v in ov.get("addVariables", [])] == ["Constant_Markup"])
    check("slice ApplyMarkup has no externalDependencies",
          "externalDependencies" not in ov, ov.get("externalDependencies"))
    check("sliced ApplyMarkup overlay validates", validate_overlay(ov).passed,
          validate_overlay(ov).format_report())

    # Slicing GetPrice pulls the custom ref into externalDependencies.customFields.
    ov2 = build_overlay(defn, ["GetPrice"])
    check("slice GetPrice emits custom ref under externalDependencies.customFields",
          (ov2.get("externalDependencies") or {}).get("customFields") == ["RLM_RampMode__c"],
          ov2.get("externalDependencies"))
    check("sliced GetPrice overlay validates", validate_overlay(ov2).passed,
          validate_overlay(ov2).format_report())

    # Missing step name raises.
    raised = False
    try:
        build_overlay(defn, ["NoSuchStep"])
    except Exception:
        raised = True
    check("build_overlay missing step raises", raised)

    # --- addVariables ↔ step-output collision ---------------------------------
    # A step's OUTPUT variable is materialized implicitly from its section-output
    # param; declaring that same name in addVariables double-registers it and the
    # live apply fails INVALID_INPUT "a context variable with the name … already
    # exists." The validator must catch this at authoring time.
    collide = {
        "addSteps": [{"name": "SumStep", "stepType": "BusinessKnowledgeModel",
                      "customElement": {"parameters": [
                          _param("section-0-output", "TotalCost__c", output=True)]}}],
        "addVariables": [{"name": "TotalCost__c", "dataType": "Numeric",
                          "type": "Constant"}],
    }
    res = validate_overlay(collide)
    check("addVariables colliding with a step output is an error",
          not res.passed, res.format_report())
    check("collision error names the offending variable",
          any("TotalCost__c" in e.message for e in res.errors),
          res.format_report())
    # Same overlay WITHOUT the redundant addVariables entry validates cleanly.
    ok = {"addSteps": collide["addSteps"]}
    check("step output alone (no addVariables) validates",
          validate_overlay(ok).passed, validate_overlay(ok).format_report())
    # A genuine input Constant that is NOT any step's output is still allowed.
    input_const = {
        "addSteps": collide["addSteps"],
        "addVariables": [{"name": "Constant_Markup", "dataType": "Numeric",
                          "type": "Constant"}],
    }
    check("input Constant not produced by a step is allowed",
          validate_overlay(input_const).passed,
          validate_overlay(input_const).format_report())
    # A Formula step's output (formula-section-N-output) collides the same way.
    fcollide = {
        "addSteps": [{"name": "PctStep", "stepType": "BusinessKnowledgeModel",
                      "customElement": {"parameters": [
                          _param("formula-section-0-output", "MarginPct__c", output=True),
                          {"type": "Formula", "name": "f", "value": "A / B"}]}}],
        "addVariables": [{"name": "MarginPct__c", "dataType": "Numeric",
                          "type": "Constant"}],
    }
    check("formula step output colliding with addVariables is an error",
          not validate_overlay(fcollide).passed,
          validate_overlay(fcollide).format_report())


# --------------------------------------------------------------------------- #
# _graph Mermaid rendering
# --------------------------------------------------------------------------- #

def test_mermaid():
    print("test_mermaid")
    g = ExpressionSetGraph(_sample_definition())

    # --- node_kind: the finer display taxonomy over scope -----------------
    check("node_kind Constant_Markup=constant", g.node_kind("Constant_Markup") == "constant",
          g.node_kind("Constant_Markup"))
    check("node_kind RLM_RampMode__c=custom", g.node_kind("RLM_RampMode__c") == "custom")
    check("node_kind AppliedDiscount__std=std", g.node_kind("AppliedDiscount__std") == "std")
    check("node_kind NetPrice=context (bare standard)", g.node_kind("NetPrice") == "context",
          g.node_kind("NetPrice"))
    # A non-Constant version variable is 'variable', not 'constant'.
    gv = ExpressionSetGraph({"versions": [{"apiName": "V", "variables": [
        {"name": "LocalTmp", "type": "Variable", "dataType": "Numeric"}], "steps": [
        {"name": "S", "parentStep": None, "sequenceNumber": 1, "customElement": {
            "parameters": [_param("i", "LocalTmp", input=True)]}}]}]})
    check("node_kind non-Constant version var=variable", gv.node_kind("LocalTmp") == "variable",
          gv.node_kind("LocalTmp"))

    # --- flow view --------------------------------------------------------
    flow = g.to_mermaid_flow(title="TEST_Proc")
    check("flow starts with flowchart TD", flow.startswith("flowchart TD"), flow[:40])
    check("flow chains top-level steps in sequence order",
          "s_GetPrice --> s_ApplyMarkup" in flow and "s_ApplyMarkup --> s_DeadStep" in flow, flow)
    check("flow emits every step node",
          all(f"s_{n}[" in flow for n in ("GetPrice", "ApplyMarkup", "DeadStep")), flow)
    check("flow emits the step classDef", "classDef step" in flow, flow)
    check("flow legend has ONLY the step kind (no var kinds)",
          "classDef custom" not in flow and "classDef context" not in flow, flow)
    check("flow is deterministic", g.to_mermaid_flow(title="TEST_Proc") == flow)

    # Labels: readable label shown over the API name; label==name / no-label show name only.
    lflow = g.to_mermaid_flow(labels={"GetPrice": "Get Price", "ApplyMarkup": "ApplyMarkup"})
    check("flow label shown over api name",
          "Get Price<br/><small>GetPrice</small>" in lflow, lflow)
    check("flow label==name collapses to name (no <small>)",
          "ApplyMarkup<br/><small>" not in lflow, lflow)

    # A step with children (a ListGroup) becomes a subgraph CONTAINING them, and
    # the group box — not the parent node — participates in the top-level chain.
    child_defn = _sample_definition()
    child_defn["versions"][0]["steps"] += [
        {"name": "Kid2", "parentStep": "ApplyMarkup", "sequenceNumber": 2,
         "stepType": "BusinessKnowledgeModel", "customElement": {"parameters": []}},
        {"name": "Kid1", "parentStep": "ApplyMarkup", "sequenceNumber": 1,
         "stepType": "AdvancedListFilter", "customElement": {"parameters": []}},
    ]
    cflow = ExpressionSetGraph(child_defn).to_mermaid_flow()
    check("parent with children becomes a subgraph", 'subgraph sg_ApplyMarkup["ApplyMarkup"]' in cflow, cflow)
    check("subgraph declares top-to-bottom direction", "direction TB" in cflow, cflow)
    check("every subgraph is balanced with an end",
          cflow.count("subgraph ") == len([l for l in cflow.splitlines() if l.strip() == "end"]), cflow)
    check("children rendered as nodes inside", "s_Kid1[" in cflow and "s_Kid2[" in cflow, cflow)
    check("children chained in sequenceNumber order (Kid1 seq1 → Kid2 seq2)",
          "s_Kid1 --> s_Kid2" in cflow, cflow)
    # The group id (not the plain parent node) carries the top-level chain.
    check("top chain enters the group box, not the raw parent node",
          "s_GetPrice --> sg_ApplyMarkup" in cflow, cflow)
    check("top chain exits the group box to the next top-level step",
          "sg_ApplyMarkup --> s_DeadStep" in cflow, cflow)
    check("no dashed child edge remains", "-. child .->" not in cflow, cflow)
    check("group box is tinted with a style line", "style sg_ApplyMarkup fill:" in cflow, cflow)

    # A ListGroup whose only child is itself a ListGroup nests recursively.
    nested_defn = _sample_definition()
    nested_defn["versions"][0]["steps"] += [
        {"name": "Outer", "parentStep": None, "sequenceNumber": 4, "stepType": "ListGroup",
         "customElement": {"parameters": []}},
        {"name": "Inner", "parentStep": "Outer", "sequenceNumber": 1, "stepType": "ListGroup",
         "customElement": {"parameters": []}},
        {"name": "Leaf", "parentStep": "Inner", "sequenceNumber": 1,
         "stepType": "BusinessKnowledgeModel", "customElement": {"parameters": []}},
    ]
    nflow = ExpressionSetGraph(nested_defn).to_mermaid_flow()
    check("nested groups produce nested subgraphs",
          "subgraph sg_Outer[" in nflow and "subgraph sg_Inner[" in nflow, nflow)
    check("nested leaf rendered inside", "s_Leaf[" in nflow, nflow)

    # --- deps view: kind-shaped, kind-classed nodes -----------------------
    deps = g.to_mermaid_deps(title="TEST_Proc")
    check("deps starts with flowchart LR", deps.startswith("flowchart LR"), deps[:40])
    check("deps draws producer edge (step > var)", 's_GetPrice -->|">"| v_ListPrice' in deps, deps)
    check("deps draws consumer edge (var < step)", 'v_ListPrice -->|"<"| s_ApplyMarkup' in deps, deps)
    # Kind classes (finer than scope): constant / custom / std / context.
    check("deps classes version constant", "class v_Constant_Markup constant;" in deps, deps)
    check("deps classes custom ref", "class v_RLM_RampMode__c custom;" in deps, deps)
    check("deps classes __std field as std", "class v_AppliedDiscount__std std;" in deps, deps)
    check("deps classes bare standard as context", "class v_NetPrice context;" in deps, deps)
    # Kind shapes: constant hexagon {{ }}, __std subroutine [[ ]], context stadium ([ ]).
    check("constant node uses hexagon shape", 'v_Constant_Markup{{"Constant_Markup"}}' in deps, deps)
    check("__std node uses subroutine shape",
          'v_AppliedDiscount__std[["AppliedDiscount__std"]]' in deps, deps)
    check("context node uses stadium shape", 'v_NetPrice(["NetPrice"])' in deps, deps)
    check("custom node uses cylinder shape", 'v_RLM_RampMode__c[("RLM_RampMode__c")]' in deps, deps)
    # Legend lists only kinds actually drawn (custom present here; variable absent).
    check("deps legend includes drawn kinds", "classDef constant" in deps and "classDef std" in deps, deps)
    check("deps legend omits undrawn 'variable' kind", "classDef variable" not in deps, deps)
    check("deps is deterministic", g.to_mermaid_deps(title="TEST_Proc") == deps)

    # deps step labels too.
    ldeps = g.to_mermaid_deps(labels={"GetPrice": "Get Price"})
    check("deps step label shown over api name",
          "Get Price<br/><small>GetPrice</small>" in ldeps, ldeps)

    # --- deps scoped to one step's neighborhood ---------------------------
    scoped = g.to_mermaid_deps(only_steps={"ApplyMarkup"})
    check("scoped marks the focus step", "◆ focus" in scoped, scoped)
    check("scoped keeps the producer-neighbor (GetPrice via ListPrice)",
          "s_GetPrice[" in scoped, scoped)
    check("scoped excludes unrelated step (DeadStep)", "s_DeadStep[" not in scoped, scoped)
    check("scoped excludes unrelated var (UnusedOut)", "v_UnusedOut" not in scoped, scoped)

    # --- empty version renders without crashing --------------------------
    empty = ExpressionSetGraph({"versions": [{"apiName": "V", "steps": [], "variables": []}]})
    check("empty flow renders placeholder", "no steps" in empty.to_mermaid_flow(), empty.to_mermaid_flow())
    check("empty deps renders placeholder", "no variable references" in empty.to_mermaid_deps())

    # --- label with a double-quote is escaped -----------------------------
    q_defn = _sample_definition()
    q_defn["versions"][0]["steps"][0]["name"] = 'Say "hi"'
    qflow = ExpressionSetGraph(q_defn).to_mermaid_flow()
    check("double-quote in label is escaped", '#quot;hi#quot;' in qflow, qflow)


# --------------------------------------------------------------------------- #
# _tooling — step-label read / derive / apply (Tooling Metadata; pure half)
# --------------------------------------------------------------------------- #

def _sample_metadata():
    """A Tooling-Metadata-shaped blob: steps carry `label`; `urls` is read-only.

    Mirrors the live shape (v67.0): a readable label, a spaceless run-on whose
    label == name (Connect-clobbered drift), and a step with no label at all.
    """
    return {
        "urls": {"metadata": "/services/data/v67.0/tooling/…"},  # read-only
        "label": "Sample Procedure",
        "steps": [
            {"name": "MapContextTags", "label": "Map Context Tags", "sequenceNumber": 1},
            {"name": "ApplyHeaderPriceOverride", "label": "ApplyHeaderPriceOverride",
             "sequenceNumber": 2},                                  # drift: label == name
            {"name": "Uplift", "sequenceNumber": 3},                # drift: no label
        ],
    }


def test_tooling():
    print("test_tooling")

    md = _sample_metadata()

    # step_labels: one entry per named step, None preserved.
    labels = step_labels(md)
    check("step_labels maps name→label", labels.get("MapContextTags") == "Map Context Tags")
    check("step_labels keeps None label", labels.get("Uplift") is None, labels)
    check("step_labels has all 3 steps", len(labels) == 3, labels)

    # label_drift: label missing OR == name.
    drift = label_drift(md)
    check("drift flags label==name", "ApplyHeaderPriceOverride" in drift, drift)
    check("drift flags missing label", "Uplift" in drift, drift)
    check("drift excludes good label", "MapContextTags" not in drift, drift)

    # readable_labels: the complement — steps a Connect PATCH would reset.
    readable = readable_labels(md)
    check("readable is the drift complement", readable == ["MapContextTags"], readable)

    # humanize_name: underscores + camelCase split; lossy on lowercase run-ons.
    check("humanize underscores", humanize_name("Map_Context_Tags") == "Map Context Tags")
    check("humanize camelCase", humanize_name("ApplyHeaderPriceOverride") == "Apply Header Price Override")
    check("humanize acronym boundary", humanize_name("ESVName") == "ESV Name",
          humanize_name("ESVName"))
    check("humanize lossy on lowercase run-on",
          humanize_name("applyheaderdiscount") == "applyheaderdiscount")
    check("humanize empty is safe", humanize_name("") == "")

    # derive_labels: only_drift touches only the drift steps.
    derived = derive_labels(md, only_drift=True)
    check("derive covers only drift names",
          set(derived) == {"ApplyHeaderPriceOverride", "Uplift"}, set(derived))
    check("derive humanizes the drift step",
          derived["ApplyHeaderPriceOverride"] == "Apply Header Price Override", derived)
    all_derived = derive_labels(md, only_drift=False)
    check("derive only_drift=False covers all", len(all_derived) == 3, all_derived)

    # apply_labels: returns new blob + changed list; skips no-ops/blanks; no mutation.
    new_md, changed = apply_labels(md, {
        "ApplyHeaderPriceOverride": "Apply Header Price Override",  # real change
        "MapContextTags": "Map Context Tags",                       # no-op (already)
        "Uplift": "",                                               # blank → skipped
        "NoSuchStep": "Ignored",                                    # absent → skipped
    })
    changed_labels = step_labels(new_md)
    check("apply changes the drift step",
          changed_labels["ApplyHeaderPriceOverride"] == "Apply Header Price Override")
    check("apply reports only real change", changed == ["ApplyHeaderPriceOverride"], changed)
    check("apply skips blank label", changed_labels["Uplift"] is None, changed_labels)
    check("apply does not mutate input",
          step_labels(md)["ApplyHeaderPriceOverride"] == "ApplyHeaderPriceOverride")

    # strip_metadata_readonly: drops `urls`, keeps everything else; no mutation.
    stripped = strip_metadata_readonly(md)
    check("strip drops urls", "urls" not in stripped)
    check("strip keeps steps", len(stripped.get("steps", [])) == 3)
    check("strip does not mutate input", "urls" in md)


# --------------------------------------------------------------------------- #
# _tooling — label PRESERVATION (capture / restore / metadata-XML / relabel core)
# --------------------------------------------------------------------------- #

class _StatefulTransport:
    """A fake Transport that keeps ExpressionSetVersion.IsActive + Tooling Metadata
    state, enough to drive the full relabel deactivate→PATCH→reactivate cycle
    offline (no org, no sf). Duck-types _client.Transport: connect/get/sobject/soql
    + dry_run/logger.
    """

    def __init__(self, *, esdv_id="9QBx", version_api_name="TEST_V1",
                 metadata=None, is_active=True, raise_on_patch=False,
                 persist_patch=True):
        self.esdv_id = esdv_id
        self.version_api_name = version_api_name
        self.metadata = metadata if metadata is not None else _sample_metadata()
        self.is_active = is_active
        self.raise_on_patch = raise_on_patch
        self.persist_patch = persist_patch
        self.dry_run = False
        self.logger = lambda *a, **k: None
        self.patched_metadata_count = 0
        self.last_tooling_query = None

    def connect(self, method, path, body=None, **kw):
        if "tooling/query" in path:
            from urllib.parse import unquote
            self.last_tooling_query = unquote(path.split("q=", 1)[-1])
            return {"records": [{"Id": self.esdv_id,
                                 "DeveloperName": self.version_api_name,
                                 "VersionNumber": 1}]}
        if "tooling/sobjects/" in path:
            if method == "GET":
                return {"Metadata": self.metadata}
            if method == "PATCH":
                if self.raise_on_patch:
                    from expression_sets._tooling import ToolingError
                    raise ToolingError("metadata patch boom")
                if self.persist_patch:
                    self.metadata = (body or {}).get("Metadata", self.metadata)
                self.patched_metadata_count += 1
                return {}
        return {}

    def get(self, path):
        return {}

    def sobject(self, method, sobject, record_id=None, body=None, **kw):
        if sobject == "ExpressionSetVersion" and method == "PATCH":
            self.is_active = bool((body or {}).get("IsActive"))
        return {}

    def soql(self, query):
        if "FROM ProcedurePlanOption" in query:
            return []  # no cascade in the fake
        if "FROM ExpressionSetVersion" in query:
            row = {"Id": "9QMv", "ApiName": self.version_api_name,
                   "IsActive": self.is_active, "VersionNumber": 1}
            return [row]
        if "FROM ExpressionSet " in query:
            return [{"Id": "9QLx", "ResourceInitializationType": "Off"}]
        if "FROM ExpressionSetDefinition" in query:
            return [{"DeveloperName": "TEST"}]
        return []


def test_label_preservation():
    print("test_label_preservation")
    from expression_sets._lifecycle import LifecycleEngine
    from expression_sets._overlay import overlay_labels

    # --- labels_from_metadata_xml: read {name: label} from shipped metadata ----
    xml_path = (REPO_ROOT / "force-app" / "main" / "default" / "expressionSetDefinition"
                / "RLM_DefaultRatingProcedure.expressionSetDefinition-meta.xml")
    if xml_path.exists():
        m = labels_from_metadata_xml(xml_path.read_text(encoding="utf-8"))
        check("xml maps step name→label",
              m.get("AttributeBasedRateDiscount") == "Attribute-Based Rate Discount", m)
        # nested <parameters><name> tags must NOT leak in as step keys.
        check("xml ignores nested parameter names", "AttributeValue" not in m, list(m)[:5])
        check("xml found all 4 labeled steps", len(m) == 4, len(m))
    # malformed XML → ToolingError (caught by the CLI loader as a ValueError).
    try:
        labels_from_metadata_xml("<not-valid")
        check("xml raises on bad input", False)
    except Exception as exc:
        check("xml raises ToolingError on bad input", exc.__class__.__name__ == "ToolingError", exc)

    # --- overlay_labels: top-level block + per-step label, per-step wins -------
    ov = {
        "addSteps": [
            {"name": "NewStepA", "label": "New Step A"},          # per-step
            {"name": "NewStepB"},                                  # none here
        ],
        "labels": {"NewStepB": "New Step B", "NewStepA": "OVERRIDDEN"},
    }
    ol = overlay_labels(ov)
    check("overlay per-step label wins over top-level", ol.get("NewStepA") == "New Step A", ol)
    check("overlay top-level label picked up", ol.get("NewStepB") == "New Step B", ol)
    check("overlay_labels empty when none", overlay_labels({"addSteps": [{"name": "X"}]}) == {})

    # --- resolve_esdv: prefer the STABLE (es_def_id, VersionNumber) key ---------
    # The ESDV DeveloperName is rewritten in place by a Connect full-graph PATCH
    # (live-verified), so the auto-restore path must resolve by the parent
    # definition id + version number, NOT the ApiName/DeveloperName.
    tq = _StatefulTransport()
    resolve_esdv(tq, es_def_id="9QAx", version_number=2)
    check("resolve_esdv(es_def_id) queries ExpressionSetDefinitionId",
          "ExpressionSetDefinitionId = '9QAx'" in tq.last_tooling_query, tq.last_tooling_query)
    check("resolve_esdv pins VersionNumber when given",
          "VersionNumber = 2" in tq.last_tooling_query, tq.last_tooling_query)
    tq2 = _StatefulTransport()
    resolve_esdv(tq2, version_api_name="TEST_V1")
    check("resolve_esdv(version_api_name) falls back to DeveloperName",
          "DeveloperName = 'TEST_V1'" in tq2.last_tooling_query, tq2.last_tooling_query)
    try:
        resolve_esdv(_StatefulTransport())
        check("resolve_esdv requires an identifier", False)
    except Exception as exc:
        check("resolve_esdv no-id raises ToolingError",
              exc.__class__.__name__ == "ToolingError", exc)

    # --- capture_labels: snapshot the readable labels a PATCH would clobber ----
    t = _StatefulTransport(metadata=_sample_metadata())
    captured = capture_labels(t, "TEST_V1")
    check("capture returns only readable labels",
          captured == {"MapContextTags": "Map Context Tags"}, captured)
    check("capture no-version returns {}", capture_labels(t, None) == {})
    # Stable-key capture: resolves via es_def_id even with no version_api_name.
    ts = _StatefulTransport(metadata=_sample_metadata())
    cap_stable = capture_labels(ts, None, es_def_id="9QAx", version_number=1)
    check("capture via es_def_id (no ApiName) still reads labels",
          cap_stable == {"MapContextTags": "Map Context Tags"}, cap_stable)
    check("capture via es_def_id used the stable query",
          "ExpressionSetDefinitionId = '9QAx'" in ts.last_tooling_query, ts.last_tooling_query)

    # --- relabel_version: the shared deactivate→Tooling PATCH→reactivate core --
    t2 = _StatefulTransport(metadata=_sample_metadata(), is_active=True)
    engine = LifecycleEngine(t2, logger=lambda *a, **k: None)
    esv = {"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True}
    res = relabel_version(
        engine, es_def_id="9QAx", esv=esv,
        name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
    )
    check("relabel_version reports the changed step",
          res["changed"] == ["ApplyHeaderPriceOverride"], res)
    check("relabel_version wrote the metadata once", t2.patched_metadata_count == 1,
          t2.patched_metadata_count)
    check("relabel_version left version reactivated", t2.is_active is True, t2.is_active)
    check("relabel_version persisted the label",
          step_labels(t2.metadata)["ApplyHeaderPriceOverride"] == "Apply Header Price Override")
    # A PATCH that returns success but fails verification must raise a toolkit error
    # the CLI catches, not a bare RuntimeError traceback.
    t2verify = _StatefulTransport(metadata=_sample_metadata(), is_active=True,
                                  persist_patch=False)
    engine2verify = LifecycleEngine(t2verify, logger=lambda *a, **k: None)
    try:
        relabel_version(
            engine2verify, es_def_id="9QAx",
            esv={"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True},
            name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
        )
        check("relabel_version verification failure raises", False)
    except Exception as exc:
        check("relabel_version verification failure raises ToolingError",
              exc.__class__.__name__ == "ToolingError", exc)
    check("relabel_version reactivates after verification failure",
          t2verify.is_active is True, t2verify.is_active)
    # A relabel is a label-only Tooling Metadata PATCH — non-corrupting. When the
    # PATCH FAILS the version must still be REACTIVATED (a cosmetic relabel failure
    # must never take a live procedure offline), and the failure must still raise.
    t2b = _StatefulTransport(metadata=_sample_metadata(), is_active=True,
                             raise_on_patch=True)
    engine2b = LifecycleEngine(t2b, logger=lambda *a, **k: None)
    raised2b = False
    try:
        relabel_version(
            engine2b, es_def_id="9QAx",
            esv={"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True},
            name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
        )
    except Exception:
        raised2b = True
    check("relabel_version reactivates version even on PATCH failure",
          t2b.is_active is True, t2b.is_active)
    check("relabel_version still raises on PATCH failure", raised2b)
    # ...but a version that started INACTIVE (we never deactivated it) must NOT be
    # spuriously activated by a failed relabel — reactivate-on-failure only restores
    # versions this engine took down.
    t2c = _StatefulTransport(metadata=_sample_metadata(), is_active=False,
                             raise_on_patch=True)
    engine2c = LifecycleEngine(t2c, logger=lambda *a, **k: None)
    try:
        relabel_version(
            engine2c, es_def_id="9QAx",
            esv={"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": False},
            name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
        )
    except Exception:
        pass
    check("relabel_version does NOT activate an already-inactive version on failure",
          t2c.is_active is False, t2c.is_active)
    # A name matching no step is a silent no-op (safe for auto-restore).
    t3 = _StatefulTransport(metadata=_sample_metadata())
    engine3 = LifecycleEngine(t3, logger=lambda *a, **k: None)
    res3 = relabel_version(engine3, es_def_id="9QAx",
                           esv={"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True},
                           name_to_label={"GhostStep": "Nope"})
    check("relabel_version no-op on unknown name", res3["changed"] == [], res3)
    check("relabel_version no PATCH on no-op", t3.patched_metadata_count == 0)

    # --- restore_labels_after_clobber: re-applies, non-fatal on failure --------
    t4 = _StatefulTransport(metadata=_sample_metadata(), is_active=True)
    engine4 = LifecycleEngine(t4, logger=lambda *a, **k: None)
    r4 = restore_labels_after_clobber(
        engine4, es_id="9QLx", es_def_id="9QAx", version_api_name="TEST_V1",
        name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
    )
    check("restore reports ok", r4["ok"] is True, r4)
    check("restore lists changed step", r4["changed"] == ["ApplyHeaderPriceOverride"], r4)
    check("restore leaves version ACTIVE on success", t4.is_active is True, t4.is_active)
    # A draft (inactive) target — an overlay aimed at --version <draft> — is
    # relabelled in place and must NOT be activated by the restore cycle.
    t4d = _StatefulTransport(metadata=_sample_metadata(), is_active=False)
    engine4d = LifecycleEngine(t4d, logger=lambda *a, **k: None)
    r4d = restore_labels_after_clobber(
        engine4d, es_id="9QLx", es_def_id="9QAx", version_api_name="TEST_V1",
        name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
    )
    check("restore relabels an inactive draft", r4d["changed"] == ["ApplyHeaderPriceOverride"], r4d)
    check("restore leaves an inactive draft INACTIVE", t4d.is_active is False, t4d.is_active)
    # Empty map / no version → silent success, nothing written.
    t5 = _StatefulTransport()
    engine5 = LifecycleEngine(t5, logger=lambda *a, **k: None)
    r5 = restore_labels_after_clobber(engine5, es_id="9QLx", es_def_id="9QAx",
                                      version_api_name="TEST_V1", name_to_label={})
    check("restore empty map is a no-op ok", r5 == {"ok": True, "changed": [], "error": None})
    check("restore empty map writes nothing", t5.patched_metadata_count == 0)
    # A Tooling PATCH failure must NOT raise — the Connect mutation already
    # succeeded, so restore reports ok=False and logs how to fix, never throws.
    # CRUCIALLY it must also leave the version REACTIVATED: a cosmetic label PATCH
    # is non-corrupting, so a restore failure must not leave a live procedure
    # offline (regression guard for the "silent success can leave a version
    # deactivated" bug — the caller keys its exit code off ok=False too).
    logs6 = []
    t6 = _StatefulTransport(metadata=_sample_metadata(), raise_on_patch=True,
                            is_active=True)
    t6.target_org = "org-alias"  # the --target-org the run used
    plain_soql = t6.soql
    t6.soql = lambda q, *a, **k: ([{"DeveloperName": "TEST"}]
                                  if "FROM ExpressionSetDefinition" in q
                                  else plain_soql(q, *a, **k))
    engine6 = LifecycleEngine(t6, logger=lambda *a, **k: None)
    r6 = restore_labels_after_clobber(
        engine6, es_id="9QLx", es_def_id="9QAx", version_api_name="TEST_V1",
        # "RemovedStep" was captured before the PATCH but the version no longer has it.
        name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override",
                       "RemovedStep": "Removed Step"},
        logger=logs6.append,
    )
    check("restore swallows PATCH failure (ok=False, no raise)", r6["ok"] is False, r6)
    check("restore surfaces the error string", bool(r6.get("error")), r6)
    check("restore leaves version ACTIVE after a failed label PATCH",
          t6.is_active is True, t6.is_active)
    check("restore logs a fix hint on failure",
          any("relabel_expression_set.py" in m for m in logs6), logs6)
    import re as _re
    hint = next((m for m in logs6 if "relabel_expression_set.py" in m), "")
    found = _re.search(r"relabel_expression_set\.py --target-org org-alias "
                       r"--expression-set TEST --version TEST_V1 --labels-file (\S+) "
                       r"--no-cascade --confirm", hint)
    saved = json.loads(Path(found.group(1)).read_text()) if found else None
    check("the fix hint is a complete relabel command on the run's org and set (no "
          "--no-activate for an active version), its file holding only steps the "
          "version still has",
          saved == {"ApplyHeaderPriceOverride": "Apply Header Price Override"}, hint)
    if found:
        Path(found.group(1)).unlink()

    # The same failure on an inactive version adds --no-activate, so running the
    # command does not switch the draft on.
    logs8 = []
    t8 = _StatefulTransport(metadata=_sample_metadata(), raise_on_patch=True,
                            is_active=False)
    t8.target_org = "org-alias"
    restore_labels_after_clobber(
        LifecycleEngine(t8, logger=lambda *a, **k: None), es_id="9QLx",
        es_def_id="9QAx", version_api_name="TEST_V1",
        name_to_label={"ApplyHeaderPriceOverride": "Apply Header Price Override"},
        logger=logs8.append)
    hint8 = next((m for m in logs8 if "relabel_expression_set.py" in m), "")
    found8 = _re.search(r"--version TEST_V1 --labels-file (\S+) --no-activate "
                        r"--no-cascade --confirm",
                        hint8)
    check("a failed restore on an inactive version prints --no-activate",
          found8 is not None and t8.is_active is False, hint8)
    if found8:
        Path(found8.group(1)).unlink()

    # --no-activate: the toggled version is skipped, with a command that restores
    # its surviving labels and keeps it inactive.
    from expression_sets._tooling import restore_version_labels
    logs7 = []
    t7 = _StatefulTransport(metadata=_sample_metadata(), is_active=False)
    t7.target_org = "org-alias"
    engine7 = LifecycleEngine(t7, logger=logs7.append)
    r7 = restore_version_labels(
        engine7, [("TEST_V1", "9QMv", {"ApplyHeaderPriceOverride": "Apply Header",
                                       "RemovedStep": "Removed Step"})],
        es_id="9QLx", es_def_id="9QAx", skip_version_id="9QMv")
    skip_hint = next((m for m in logs7 if "relabel_expression_set.py" in m), "")
    found7 = _re.search(r"--target-org org-alias --expression-set \S+ --version TEST_V1 "
                        r"--labels-file (\S+) --no-activate --no-cascade --confirm",
                        skip_hint)
    check("a version skipped under --no-activate gets a runnable relabel command that "
          "keeps it inactive, with only its surviving steps",
          r7["skipped"] is True and found7 is not None
          and json.loads(Path(found7.group(1)).read_text())
          == {"ApplyHeaderPriceOverride": "Apply Header"}, skip_hint)
    if found7:
        Path(found7.group(1)).unlink()

    # A preview patched nothing: no file and no command for the skipped version.
    logs9 = []
    t9 = _StatefulTransport(metadata=_sample_metadata(), is_active=False)
    t9.dry_run = True
    import tempfile as _tempfile
    before = set(Path(_tempfile.gettempdir()).glob("relabel-TEST_V1-*.json"))
    r9 = restore_version_labels(
        LifecycleEngine(t9, logger=logs9.append),
        [("TEST_V1", "9QMv", {"ApplyHeaderPriceOverride": "Apply Header"})],
        es_id="9QLx", es_def_id="9QAx", skip_version_id="9QMv")
    after = set(Path(_tempfile.gettempdir()).glob("relabel-TEST_V1-*.json"))
    check("a preview skip prints no relabel command and writes no labels file",
          r9["skipped"] is True and after == before
          and not any("relabel_expression_set.py" in m for m in logs9), logs9)


# --------------------------------------------------------------------------- #
# CLI boundary — a FAILED label restore must be surfaced (exit code + JSON)
# --------------------------------------------------------------------------- #

class _FakeEngine:
    """A no-op LifecycleEngine stand-in so a mutator's main() can run its
    orchestration without an org. run_mutation does nothing (it is the real
    Connect PATCH the test isn't exercising), so this isolates the ONE thing
    under test: the post-mutation label-restore wiring at the CLI boundary."""

    pending_wait = None

    def __init__(self, *a, **k):
        self.log = lambda *a, **k: None

    def get_definition(self, es_id):
        return {"versions": [
            {"apiName": "TEST_V1", "versionNumber": 1, "steps": [], "variables": []},
            {"apiName": "TEST_V2", "versionNumber": 2, "steps": [], "variables": []}]}

    def ensure_resource_initialization_type(self, *a, **k):
        return None

    def run_mutation(self, *a, **k):
        return None

    def patch_definition(self, *a, **k):
        return {}

    def post_definition(self, *a, **k):
        return {"id": "9QLx"}


def _patch(module, **names):
    """Temporarily set module attributes; returns a restore() callable."""
    saved = {k: getattr(module, k) for k in names}
    for k, v in names.items():
        setattr(module, k, v)
    return lambda: [setattr(module, k, v) for k, v in saved.items()]


_TOOLING_NAMES = ("capture_labels", "restore_labels_after_clobber")


BOOK = "01s000000000001AAA"  # a price book id for headless runs: the header must carry one


def _patch_cli(module, **names):
    """_patch for a mutator CLI: label capture/restore are looked up in _tooling
    (by its capture_version_labels/restore_version_labels), so patch them there."""
    import expression_sets._tooling as tooling_mod
    tooling = {k: names.pop(k) for k in _TOOLING_NAMES if k in names}
    undo_cli, undo_tooling = _patch(module, **names), _patch(tooling_mod, **tooling)
    return lambda: (undo_cli(), undo_tooling())


def _passing_validation():
    from expression_sets._schema import ValidationResult
    return ValidationResult()


def test_cli_restore_boundary():
    """A failed label restore must exit non-zero (and surface labelRestore) — never
    print plain success over a version whose labels are stale. End-to-end guard for
    the "silent success can leave a version deactivated" wiring in both mutators."""
    print("test_cli_restore_boundary")
    import apply_expression_set_overlay as apply_mod
    import import_expression_set as import_mod

    fail_restore = lambda *a, **k: {"ok": False, "changed": [], "error": "patch boom"}
    ok_restore = lambda *a, **k: {"ok": True, "changed": ["S"], "error": None}

    class _EmptyPostPatchEngine:
        def get_definition(self, es_id):
            return {"versions": []}

    try:
        apply_mod._verify(_EmptyPostPatchEngine(), "9QLx", {}, None, {"versions": []})
        check("apply _verify empty versions raises", False)
    except Exception as exc:
        check("apply _verify empty versions raises LifecycleError",
              exc.__class__.__name__ == "LifecycleError", exc)

    with tempfile.TemporaryDirectory() as td:
        overlay_path = Path(td) / "ov.json"
        overlay_path.write_text(json.dumps(
            {"addSteps": [{"name": "S", "stepType": "BusinessKnowledgeModel"}]}))
        import_path = Path(td) / "imp.json"
        import_path.write_text(json.dumps(
            {"apiName": "TEST", "versions": [{"apiName": "TEST_V1", "steps": [],
                                              "variables": []}]}))

        # ---- apply_expression_set_overlay -------------------------------
        undo = _patch_cli(
            apply_mod,
            LifecycleEngine=_FakeEngine,
            Transport=lambda **k: None,
            resolve_expression_set_id=lambda *a, **k: "9QLx",
            resolve_definition_id=lambda *a, **k: "9QAx",
            resolve_version_by_es_id=lambda *a, **k: {
                "Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True, "VersionNumber": 1},
            validate_overlay_against_definition=lambda *a, **k: _passing_validation(),
            apply_overlay=lambda *a, **k: {
                "versions": [{"apiName": "TEST_V1", "steps": [], "variables": []}]},
            validate_definition=lambda *a, **k: _passing_validation(),
            normalize_html_entities=lambda p, **k: p,
            strip_readonly_fields=lambda p, **k: p,
            capture_labels=lambda *a, **k: {"GetPrice": "Get Price"},
            list_versions=lambda *a, **k: [
                {"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True, "VersionNumber": 1}],
        )
        try:
            u = _patch_cli(apply_mod, restore_labels_after_clobber=fail_restore)
            rc = apply_mod.main(["--target-org", "x", "--expression-set", "TEST",
                                 "--overlay", str(overlay_path), "--confirm"])
            u()
            check("apply: failed restore → exit 1", rc == 1, rc)

            u = _patch_cli(apply_mod, restore_labels_after_clobber=ok_restore)
            rc_ok = apply_mod.main(["--target-org", "x", "--expression-set", "TEST",
                                    "--overlay", str(overlay_path), "--confirm"])
            u()
            check("apply: successful restore → exit 0", rc_ok == 0, rc_ok)

            u = _patch_cli(apply_mod, restore_labels_after_clobber=fail_restore)
            rc_np = apply_mod.main(["--target-org", "x", "--expression-set", "TEST",
                                    "--overlay", str(overlay_path), "--confirm",
                                    "--no-preserve-labels"])
            u()
            check("apply: --no-preserve-labels → exit 0 (no restore attempted)",
                  rc_np == 0, rc_np)

            # --version <draft>: the PATCH relabels BOTH versions, so both are
            # restored; the overlay's own labels go only to the edited draft.
            labelled_path = Path(td) / "ov_labels.json"
            labelled_path.write_text(json.dumps({
                "addSteps": [{"name": "S", "stepType": "BusinessKnowledgeModel",
                              "label": "New S"}]}))
            restores = []

            def record_restore(engine, **kw):
                restores.append((kw["version_api_name"], dict(kw["name_to_label"])))
                return {"ok": True, "changed": sorted(kw["name_to_label"]), "error": None}

            u = _patch_cli(
                apply_mod, restore_labels_after_clobber=record_restore,
                list_versions=lambda *a, **k: [
                    {"Id": "9QMv", "ApiName": "TEST_V1", "Name": "Test V1",
                     "IsActive": True, "VersionNumber": 1},
                    {"Id": "9QMd", "ApiName": "TEST_V2", "Name": "Test V2",
                     "IsActive": False, "VersionNumber": 2}],
                # The PATCH sends both versions, each under its own name.
                apply_overlay=lambda *a, **k: {"versions": [
                    {"apiName": "TEST_V1", "name": "Test V1", "steps": [], "variables": []},
                    {"apiName": "TEST_V2", "name": "Test V2", "steps": [],
                     "variables": []}]},
                capture_labels=lambda t, api, *a, **k: {"GetPrice": f"Get Price {api}"},
            )
            rc_draft = apply_mod.main(["--target-org", "x", "--expression-set", "TEST",
                                       "--overlay", str(labelled_path), "--version",
                                       "TEST_V2", "--confirm"])
            u()
            check("apply --version draft: exit 0", rc_draft == 0, rc_draft)
            check("apply --version draft: every version's labels restored",
                  restores == [
                      ("TEST_V1", {"GetPrice": "Get Price TEST_V1"}),
                      ("TEST_V2", {"GetPrice": "Get Price TEST_V2", "S": "New S"})],
                  restores)
        finally:
            undo()

        # ---- import_expression_set (replace path) -----------------------
        undo = _patch_cli(
            import_mod,
            LifecycleEngine=_FakeEngine,
            Transport=lambda **k: None,
            resolve_expression_set_id=lambda *a, **k: "9QLx",
            resolve_definition_id=lambda *a, **k: "9QAx",  # found → replace mode
            resolve_version_by_es_id=lambda *a, **k: {
                "Id": "9QMv", "ApiName": "TEST_V1", "Name": "TEST", "IsActive": True,
                "VersionNumber": 1},
            validate_definition=lambda *a, **k: _passing_validation(),
            capture_labels=lambda *a, **k: {"GetPrice": "Get Price"},
            strip_readonly_fields=lambda p, **k: p,
            rewrite_version_id=lambda p, vid: p,
            normalize_html_entities=lambda p, **k: p,
            list_versions=lambda *a, **k: [
                {"Id": "9QMv", "ApiName": "TEST_V1", "IsActive": True, "VersionNumber": 1}],
        )
        try:
            u = _patch_cli(import_mod, restore_labels_after_clobber=fail_restore)
            rc = import_mod.main(["--target-org", "x", "--input-file",
                                  str(import_path), "--confirm"])
            u()
            check("import: failed restore → exit 1", rc == 1, rc)

            u = _patch_cli(import_mod, restore_labels_after_clobber=ok_restore)
            rc_ok = import_mod.main(["--target-org", "x", "--input-file",
                                     str(import_path), "--confirm"])
            u()
            check("import: successful restore → exit 0", rc_ok == 0, rc_ok)

            # A replace PATCH relabels every version of the set, not only the
            # active-first one: each version's labels are captured and restored.
            restores = []

            def record_restore(engine, **kw):
                restores.append((kw["version_api_name"], dict(kw["name_to_label"])))
                return {"ok": True, "changed": sorted(kw["name_to_label"]), "error": None}

            u = _patch_cli(
                import_mod, restore_labels_after_clobber=record_restore,
                list_versions=lambda *a, **k: [
                    {"Id": "9QMv", "ApiName": "TEST_V1", "Name": "TEST", "IsActive": True,
                     "VersionNumber": 1},
                    {"Id": "9QMd", "ApiName": "TEST_V2", "Name": "TEST draft",
                     "IsActive": False, "VersionNumber": 2}],
                capture_labels=lambda t, api, *a, **k: {"GetPrice": f"Get Price {api}"},
            )
            rc_multi = import_mod.main(["--target-org", "x", "--input-file",
                                        str(import_path), "--confirm"])
            u()
            check("import: multi-version exit 0", rc_multi == 0, rc_multi)
            check("import: every version's labels restored",
                  restores == [("TEST_V1", {"GetPrice": "Get Price TEST_V1"}),
                               ("TEST_V2", {"GetPrice": "Get Price TEST_V2"})],
                  restores)

            # A version chain (an upgraded org: the importer targets the executing v40, the
            # payload is TEST_V1) is refused before ANY write (todo pack 172): no
            # ResourceInitializationType alignment, no mutation, no restore — in
            # preview as well as with --confirm.
            calls = []

            class _RecordingEngine(_FakeEngine):
                def ensure_resource_initialization_type(self, *a, **k):
                    calls.append("rit")

                def run_mutation(self, *a, **k):
                    calls.append("mutation")

            def record_restore(engine, **kw):
                calls.append("restore")
                return {"ok": True, "changed": [], "error": None}

            for confirm in (["--confirm"], []):
                u = _patch_cli(
                    import_mod, LifecycleEngine=_RecordingEngine,
                    restore_labels_after_clobber=record_restore,
                    list_versions=lambda *a, **k: [dict(v) for v in UPGRADED_VERSIONS],
                    resolve_version_by_es_id=lambda *a, **k: dict(UPGRADED_VERSIONS[3]),
                )
                rc_multi = import_mod.main(["--target-org", "x", "--input-file",
                                            str(import_path), *confirm])
                u()
                mode = "confirm" if confirm else "preview"
                check(f"import ({mode}): multi-version set refused → exit 1",
                      rc_multi == 1, rc_multi)
                check(f"import ({mode}): nothing written before the refusal",
                      calls == [], calls)
        finally:
            undo()


def test_export_overlay_with_labels():
    """export_expression_set_overlay --with-labels joins the sliced steps' readable
    labels (Tooling-only) into a top-level 'labels' block, keeping ONLY the sliced
    steps' labels — the label-capture output path (previously untested)."""
    print("test_export_overlay_with_labels")
    import export_expression_set_overlay as exp_mod

    defn = _sample_definition()
    defn["versions"][0]["versionNumber"] = 1
    # The org carries readable labels for several steps; only the SLICED one should
    # ride into the overlay's labels block.
    all_labels = {"GetPrice": "Get Price", "ApplyMarkup": "Apply Markup",
                  "DeadStep": "Dead Step"}

    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / "ov.json"
        undo = _patch(
            exp_mod,
            resolve_expression_set_id=lambda *a, **k: "9QLx",
            resolve_definition_id_by_es_id=lambda *a, **k: "9QAx",
            resolve_target_row=lambda *a, **k: {"ApiName": "TEST_Proc_V1",
                                                "VersionNumber": 1},
            fetch_definition=lambda *a, **k: defn,
            Transport=lambda **k: None,
            capture_labels=lambda *a, **k: dict(all_labels),
        )
        try:
            rc = exp_mod.main([
                "--target-org", "x", "--developer-name", "TEST_Proc",
                "--step", "GetPrice", "--with-labels", "--out", str(out_path)])
        finally:
            undo()
        check("export --with-labels exits 0", rc == 0, rc)
        written = json.loads(out_path.read_text())
        check("export --with-labels emits a labels block",
              written.get("labels") == {"GetPrice": "Get Price"}, written.get("labels"))
        check("export --with-labels drops non-sliced steps' labels",
              "ApplyMarkup" not in written.get("labels", {}), written.get("labels"))


def test_version_selection_never_takes_the_first():
    """Every tool that picks a version without being told one resolves the executing
    version, and finds the GET's block by VersionNumber (its apiName can be a stale
    clone name); a single version is used as is; several with nothing named refuse
    (todo pack 172, final round)."""
    print("test_version_selection_never_takes_the_first")
    import io
    from contextlib import redirect_stdout

    import diff_expression_set as diff_mod
    import trace_expression_set as trace_mod
    from expression_sets._graph import ExpressionSetGraph
    from expression_sets._guards import select_version
    from expression_sets._overlay import apply_overlay
    from export_expression_set_overlay import build_overlay

    base = _sample_definition()["versions"][0]
    draft = dict(deepcopy(base), apiName="P_V1", versionNumber=1,
                 steps=[s for s in base["steps"] if s["name"] != "GetPrice"])
    running = dict(deepcopy(base), apiName="P_OLD_CLONE", versionNumber=2)  # stale name
    chain = dict(_sample_definition(), versions=[draft, running])  # draft first

    check("select_version: by VersionNumber despite a stale apiName",
          select_version(chain["versions"], "P_V2", 2) is chain["versions"][1])
    check("select_version: by apiName when no number is given",
          select_version(chain["versions"], "P_V1") is chain["versions"][0])
    check("select_version: several versions and nothing to match gives None",
          select_version(chain["versions"]) is None
          and select_version(chain["versions"], "P_V9", 9) is None)
    check("select_version: a one-version GET gives its only version when none is named",
          select_version([running]) is running)
    check("select_version: a name or number matching nothing is None even on a "
          "one-version GET (a typo never edits another version)",
          select_version([running], "P_TYPO", 7) is None
          and select_version([running], "P_TYPO") is None)

    edited = apply_overlay(chain, {"updateSteps": [{"name": "GetPrice",
                                                    "description": "x"}]},
                           version_api_name="P_V2", version_number=2)
    check("apply_overlay edits the block whose VersionNumber matches (stale apiName)",
          next(s for s in edited["versions"][1]["steps"]
               if s["name"] == "GetPrice").get("description") == "x")
    try:
        ExpressionSetGraph(chain, None)
        graph_error = None
    except ValueError as exc:
        graph_error = exc
    check("the graph refuses to pick a version of several when none is named",
          graph_error is not None)
    try:
        build_overlay(chain, ["GetPrice"])
        build_error = None
    except Exception as exc:  # noqa: BLE001 -- the test inspects what was raised
        build_error = exc
    check("build_overlay refuses to pick a version of several when none is named",
          build_error is not None and "name the source version" in str(build_error))

    row = {"ApiName": "P_V2", "VersionNumber": 2}  # the executing version's sObject row
    common = dict(resolve_expression_set_id=lambda *a, **k: "9QLx",
                  fetch_definition=lambda *a, **k: deepcopy(chain),
                  resolve_target_row=lambda es_id, name=None, **k: (
                      {"ApiName": name} if name else dict(row)))

    out = io.StringIO()
    undo = _patch(trace_mod, **common)
    try:
        with redirect_stdout(out):
            rc = trace_mod.main(["--target-org", "x", "--developer-name", "P", "--json"])
    finally:
        undo()
    traced = json.loads(out.getvalue() or "{}")
    check("trace defaults to the executing version, found by VersionNumber",
          rc == 0 and traced.get("version") == "P_OLD_CLONE", (rc, traced))

    # A stale name that repeats the draft's apiName: still the executing block.
    dup_chain = dict(chain, versions=[draft, dict(running, apiName="P_V1")])
    out = io.StringIO()
    undo = _patch(trace_mod, **dict(common,
                                    fetch_definition=lambda *a, **k: deepcopy(dup_chain)))
    try:
        with redirect_stdout(out):
            rc = trace_mod.main(["--target-org", "x", "--developer-name", "P", "--json"])
    finally:
        undo()
    traced = json.loads(out.getvalue() or "{}")
    check("trace traces the executing block by number even when its stale name repeats "
          "the draft's",
          rc == 0 and traced.get("steps") == len(running["steps"])
          and len(running["steps"]) != len(draft["steps"]), (rc, traced))

    import describe_expression_set as desc_mod
    out = io.StringIO()
    undo = _patch(desc_mod, **common)
    try:
        with redirect_stdout(out):
            rc = desc_mod.main(["--target-org", "x", "--developer-name", "P", "--json"])
    finally:
        undo()
    described = json.loads(out.getvalue() or "{}")
    check("describe finds the executing version by VersionNumber despite a stale name",
          rc == 0 and any(s.get("name") == "GetPrice"
                          for s in described.get("steps", [])), described)
    labelled = dict(chain, versions=[draft, dict(running, enabled=True)])
    out = io.StringIO()
    undo = _patch(desc_mod, **dict(common, _fetch_labels=lambda *a, **k: {},
                                   fetch_definition=lambda *a, **k: deepcopy(labelled)))
    try:
        with redirect_stdout(out):
            desc_mod.main(["--target-org", "x", "--developer-name", "P", "--labels"])
    finally:
        undo()
    check("describe's relabel command names the version's real ApiName, not the GET's "
          "stale clone name",
          "--version P_V2 " in out.getvalue() and "P_OLD_CLONE --auto" not in out.getvalue(),
          out.getvalue())

    with tempfile.TemporaryDirectory() as td:
        two_file = Path(td) / "two.json"
        two_file.write_text(json.dumps(chain))
        one_file = Path(td) / "one.json"
        one_file.write_text(json.dumps(dict(chain, versions=[running])))
        logs = []
        undo = _patch(diff_mod, eprint=logs.append, **common)
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                rc_org = diff_mod.main(["--developer-name", "P", "--target-org", "x",
                                        "--right-file", str(one_file), "--json"])
            org_vs_file = json.loads(out.getvalue() or "{}")
            rc_refused = diff_mod.main(["--left-file", str(two_file),
                                        "--right-file", str(one_file)])
            out = io.StringIO()
            with redirect_stdout(out):
                rc_named = diff_mod.main(["--left-file", str(two_file), "--left-version",
                                          "P_V1", "--right-file", str(one_file), "--json"])
            named = json.loads(out.getvalue() or "{}")
        finally:
            undo()
        check("diff: an org side uses the executing version (no difference from it)",
              rc_org == 0 and org_vs_file.get("diff", {}).get("addedSteps") == [],
              org_vs_file)
        check("diff: a file side with several versions and no --left-version is refused",
              rc_refused == 1 and any("--left-version" in m for m in logs), logs)
        check("diff: --left-version picks that version of a multi-version file",
              rc_named == 0 and named["diff"]["addedSteps"] == ["GetPrice"], named)


def test_read_tools_default_to_the_executing_version():
    """describe and export_overlay default to the executing version, not the GET's
    first, which on a multi-version set can be a draft (todo pack 172)."""
    print("test_read_tools_default_to_the_executing_version")
    import io
    from contextlib import redirect_stdout

    import describe_expression_set as desc_mod
    import export_expression_set_overlay as exp_mod

    draft = deepcopy(_sample_definition()["versions"][0])
    draft.update(apiName="TEST_Proc_V1", versionNumber=1, enabled=False,
                 steps=[s for s in draft["steps"] if s["name"] != "GetPrice"])
    running = deepcopy(_sample_definition()["versions"][0])
    running.update(apiName="TEST_Proc_V2", versionNumber=2, enabled=True)
    defn = dict(_sample_definition(), versions=[draft, running])  # GET order: draft first
    common = dict(resolve_expression_set_id=lambda *a, **k: "9QLx",
                  fetch_definition=lambda *a, **k: deepcopy(defn),
                  # The named version's row, else the executing one (V2).
                  resolve_target_row=lambda es_id, name=None, **k: (
                      {"ApiName": name, "VersionNumber": int(name[-1])} if name
                      else {"ApiName": "TEST_Proc_V2", "VersionNumber": 2}))

    out = io.StringIO()
    undo = _patch(desc_mod, **common)
    try:
        with redirect_stdout(out):
            rc = desc_mod.main(["--target-org", "x", "--developer-name", "TEST_Proc",
                                "--json"])
    finally:
        undo()
    described = json.loads(out.getvalue())
    check("describe defaults to the executing version (GetPrice exists only there)",
          rc == 0 and any(s.get("name") == "GetPrice"
                          for s in described.get("steps", [])), described)

    # describe --labels: the relabel hint keeps an inactive version inactive, and is
    # described in words when the version's state is unknown.
    def describe_labels(version_name, state):
        target = deepcopy(defn)
        for v in target["versions"]:
            v.pop("enabled", None)
            if v["apiName"] == version_name and state is not None:
                v["enabled"] = state
        out = io.StringIO()
        undo = _patch(desc_mod, **dict(
            common, fetch_definition=lambda *a, **k: deepcopy(target),
            _fetch_labels=lambda *a, **k: {}))  # every step drifts
        try:
            with redirect_stdout(out):
                desc_mod.main(["--target-org", "x", "--developer-name", "TEST_Proc",
                               "--version", version_name, "--labels"])
        finally:
            undo()
        return out.getvalue()

    inactive = describe_labels("TEST_Proc_V1", False)
    check("describe --labels on an inactive version prints --no-activate --no-cascade",
          "relabel_expression_set.py --target-org x --expression-set TEST_Proc --version "
          "TEST_Proc_V1 --auto --no-activate --no-cascade --confirm" in inactive, inactive)
    unknown = describe_labels("TEST_Proc_V1", None)
    check("describe --labels with the version's state unknown prints no command",
          "relabel_expression_set.py --target-org" not in unknown
          and "Set readable labels with relabel_expression_set.py." in unknown, unknown)

    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / "ov.json"
        undo = _patch(exp_mod, **common)
        try:
            rc = exp_mod.main(["--target-org", "x", "--developer-name", "TEST_Proc",
                               "--step", "GetPrice", "--out", str(out_path)])
        finally:
            undo()
        check("export_overlay slices from the executing version, not the draft first",
              rc == 0 and out_path.exists()
              and any(s.get("name") == "GetPrice"
                      for s in json.loads(out_path.read_text()).get("addSteps", [])), rc)


# --------------------------------------------------------------------------- #
# Shipped fixtures still validate (the skill's validator)
# --------------------------------------------------------------------------- #

def test_overlay_content_verification():
    import contextlib
    import io
    import apply_expression_set_overlay as cli
    from expression_sets._schema import overlay_step_content_errors
    step = {"name": "Formula", "sequenceNumber": 1, "customElement": {"parameters": [
        {"name": "formula", "type": "Formula", "value": 'IF(x < 2, 1, 0)'},
        {"name": "result", "value": "NetPrice"}]}}
    version = {"apiName": "TEST_V1", "steps": [step]}
    definition = {"versions": [version]}
    changed = deepcopy(step)
    changed["customElement"]["parameters"][0]["value"] = "777"
    try:
        add_steps(deepcopy(version["steps"]), [changed])
        check("conflicting addSteps rejects changed formula", False)
    except OverlayError as exc:
        check("conflicting addSteps directs to updateSteps", "updateSteps" in str(exc))
    equal = deepcopy(step)
    equal["customElement"]["parameters"][0]["value"] = 'IF(x &lt; 2, 1, 0)'
    equal["customElement"]["parameters"].reverse()
    check("matching addSteps tolerates GET encoding and parameter order",
          len(add_steps(deepcopy(version["steps"]), [equal])) == 1)

    anchor = {"name": "Anchor", "sequenceNumber": 1}
    added = {"name": "Added", "sequenceNumber": 1, "placement": {"afterStep": "Anchor"}}
    once = add_steps([deepcopy(anchor)], [added])
    check("add replay ignores overwritten top-level sequence", add_steps(deepcopy(once), [added]) == once)
    shared = [{"name": "First", "placement": {"afterStep": "Anchor"}},
              {"name": "Second", "placement": {"afterStep": "Anchor"}}]
    shared_once = add_steps([deepcopy(anchor)], shared)
    check("shared-anchor batch is replayable", add_steps(deepcopy(shared_once), shared) == shared_once)
    before = {"steps": [{"name": "Anchor", "sequenceNumber": 1}, {"name": "Added", "sequenceNumber": 2}]}
    after = {"steps": [{"name": "Anchor", "sequenceNumber": 2}, {"name": "Added", "sequenceNumber": 1}]}
    ignored_shift = deepcopy(after)
    ignored_shift["steps"][0]["sequenceNumber"] = 1
    check("verification detects ignored sibling sequence shift", bool(overlay_step_content_errors(
        {"reorderSteps": [{"name": "Added", "sequenceNumber": 1}]}, after, ignored_shift)))

    expected = {"apiName": "TEST_V1", "steps": [changed]}
    for operation in ("addSteps", "updateSteps"):
        ov = {operation: [changed]}
        errors = overlay_step_content_errors(ov, expected, version)
        check(operation + " rejects stale formula despite presence",
              any("formula" in e for e in errors), errors)
        check(operation + " accepts independently matching content",
              not overlay_step_content_errors(ov, expected, expected))
    for label, steps in (("missing", []), ("duplicate", [changed, changed])):
        check(label + " touched step fails", bool(overlay_step_content_errors(
            {"updateSteps": [changed]}, expected, {"steps": steps})))
    check("removed step still present fails", bool(overlay_step_content_errors(
        {"removeSteps": [{"name": "Formula"}]}, {"steps": []}, version)))
    check("explicit remove then re-add verifies final state", not overlay_step_content_errors(
        {"removeSteps": [{"name": "Formula"}], "addSteps": [changed]}, expected, expected))

    # Exact name-set checks must work in both directions, including an empty
    # expected graph and overlays whose edits only concern variables.
    extra_cases = [
        ({"updateSteps": [{"name": "Formula"}]}, {"steps": [{"name": "Formula"}]},
         {"steps": [{"name": "Formula"}, {"name": "Unexpected"}]}),
        ({"removeSteps": [{"name": "Removed"}]}, {"steps": []},
         {"steps": [{"name": "Unexpected"}]}),
        ({"addVariables": [{"name": "Variable"}]}, {"steps": [{"name": "Formula"}]},
         {"steps": [{"name": "Formula"}, {"name": "Unexpected"}]}),
    ]
    for index, (overlay, wanted, stored) in enumerate(extra_cases):
        errors = overlay_step_content_errors(overlay, wanted, stored)
        check(f"unexpected stored step fails case {index}",
              any("unexpected step 'Unexpected'" in error for error in errors))
        check(f"matching graph passes case {index}",
              not overlay_step_content_errors(overlay, wanted, wanted))
        class ExtraStepEngine:
            def get_definition(self, _): return {"versions": [dict(stored, apiName="TEST_V1")]}
            def log(self, _): pass
        try:
            cli._verify(ExtraStepEngine(), "9QLx", overlay, "TEST_V1",
                        {"versions": [dict(wanted, apiName="TEST_V1")]})
            check(f"CLI rejects unexpected step case {index}", False)
        except cli.LifecycleError as exc:
            check(f"CLI rejects unexpected step case {index}", "unexpected step" in str(exc))

    # Several versions and a name that matches none: refused, never the first.
    two = {"versions": [dict(version, apiName="TEST_V1", versionNumber=1),
                        dict(version, apiName="TEST_V2", versionNumber=2)]}

    class Engine:
        def get_definition(self, _): return two
        def log(self, _): pass
    try:
        cli._verify(Engine(), "9QLx", {}, "missing", two)
        check("verification refuses wrong-version fallback", False)
    except cli.LifecycleError:
        check("verification refuses wrong-version fallback", True)

    # A stale clone name in the GET: the version is matched by VersionNumber.
    stale = {"versions": [dict(version, apiName="TEST_V1", versionNumber=1),
                          dict(version, apiName="OLD_CLONE_NAME", versionNumber=2)]}

    class StaleEngine:
        def get_definition(self, _): return stale
        def log(self, _): pass
    try:
        cli._verify(StaleEngine(), "9QLx", {}, "TEST_V2", stale, version_number=2)
        check("verification matches the GET's version by VersionNumber despite a stale "
              "apiName", True)
    except cli.LifecycleError as exc:
        check("verification matches the GET's version by VersionNumber despite a stale "
              "apiName", False, exc)
    try:
        cli._verify(Engine(), "9QLx", {"updateSteps": [changed]}, "TEST_V1",
                    {"versions": [expected]})
        check("CLI read-back rejects stale stored formula", False)
    except cli.LifecycleError as exc:
        check("CLI read-back rejects stale stored formula", "formula" in str(exc))

    calls = []
    class PreflightEngine(_FakeEngine):
        def get_definition(self, _): return definition
        def run_mutation(self, **kwargs): calls.append("mutation")
        def ensure_resource_initialization_type(self, *a): calls.append("write")
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "overlay.json"
        path.write_text(json.dumps({"addSteps": [changed]}))
        undo = _patch(cli, LifecycleEngine=PreflightEngine, Transport=lambda **k: None,
                      resolve_expression_set_id=lambda *a, **k: "9QLx",
                      resolve_definition_id=lambda *a, **k: "9QAx",
                      resolve_version_by_es_id=lambda *a, **k: {"ApiName": "TEST_V1"},
                      list_versions=lambda *a, **k: [
                          {"Id": "9QMx", "ApiName": "TEST_V1", "VersionNumber": 1, "IsActive": True, "Rank": 1}],
                      validate_overlay_against_definition=lambda *a: _passing_validation())
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                rc = cli.main(["--target-org", "x", "--expression-set", "TEST",
                               "--overlay", str(path), "--confirm"])
        finally:
            undo()
        check("conflicting CLI add fails before mutation or lifecycle writes", rc == 1 and not calls)
        check("conflicting CLI add fails because the step exists with other content",
              "'Formula' already exists with different content" in err.getvalue(), err.getvalue())


def test_empty_description_reads_back_null():
    # build_step fills description "" on an added step; the Connect GET returns
    # null for it. The verifier must treat that as a match, while a real
    # description that reads back null still fails.
    from expression_sets._overlay import build_step
    from expression_sets._schema import overlay_step_content_errors as verify
    sent = build_step({"name": "Added", "stepType": "ListGroup"})
    stored = dict(sent, description=None)
    described = dict(sent, description="Real description")
    check("empty description read back as null verifies",
          not verify({}, {"steps": [sent]}, {"steps": [stored]}))
    check("explicit empty description read back as null verifies",
          not verify({}, {"steps": [dict(sent, description="")]}, {"steps": [stored]}))
    check("real description read back as null still fails",
          bool(verify({}, {"steps": [described]}, {"steps": [stored]})))


def test_shipped_fixtures():
    print("test_shipped_fixtures")
    overlays_dir = REPO_ROOT / "datasets" / "expression_set_overlays"
    for name in ("discount_distribution.json", "map_line_item.json"):
        path = overlays_dir / name
        if not path.exists():
            check(f"{name} present", False, "fixture missing")
            continue
        result = validate_overlay(json.loads(path.read_text(encoding="utf-8")))
        check(f"{name} validates clean", result.passed, result.format_report())


class _PlanTransport:
    """Fake Transport with one ExpressionSetVersion and its procedure plans.

    Enough to drive run_mutation's cascade and failure paths offline. ``plans``
    maps ProcedurePlanDefinitionVersion Id -> IsActive.
    """

    target_org = "org-alias"  # the --target-org a real Transport carries

    def __init__(self, *, plans, esv_active=True, fail_plan_reactivate=False,
                 esv_reads_active=False, fail_plan_ids=(), fail_esv_reactivate=False,
                 esv_reactivate_error="version reactivate boom"):
        self.plans = dict(plans)
        self.esv_active = esv_active
        self.fail_plan_reactivate = fail_plan_reactivate
        self.fail_plan_ids = set(fail_plan_ids)
        self.fail_esv_reactivate = fail_esv_reactivate
        self.esv_reactivate_error = esv_reactivate_error
        self.fail_esv_deactivate = False
        self.fail_plan_deactivate_ids = set()
        # Ids whose state reads return no row.
        self.missing_ids = set()
        # Plan reactivations to fail before they start succeeding.
        self.plan_reactivate_failures_left = 0
        # Models a stale read of false while the version is really active.
        self.esv_reads_inactive = False
        # Simulates a deactivation PATCH that lands while reads still say active,
        # so wait_for_version_state times out.
        self.esv_reads_active = esv_reads_active
        self.dry_run = False
        self.logger = lambda *a, **k: None

    def connect(self, method, path, body=None, **kw):
        return {}

    def get(self, path):
        return {}

    def sobject(self, method, sobject, record_id=None, body=None, **kw):
        active = bool((body or {}).get("IsActive"))
        if sobject == "ExpressionSetVersion":
            if not active and self.fail_esv_deactivate:
                raise RuntimeError("version deactivate boom")
            if not active:
                self.esv_reads_inactive = False
            if active and self.fail_esv_reactivate:
                raise RuntimeError(self.esv_reactivate_error)
            self.esv_active = active
            if active:
                # A real transition ends the stale read.
                self.esv_reads_active = False
        elif sobject == "ProcedurePlanDefinitionVersion":
            if active and (self.fail_plan_reactivate or record_id in self.fail_plan_ids):
                raise RuntimeError(f"plan reactivate boom {record_id}")
            if active and self.plan_reactivate_failures_left:
                self.plan_reactivate_failures_left -= 1
                raise RuntimeError(f"plan reactivate blip {record_id}")
            if not active and record_id in self.fail_plan_deactivate_ids:
                raise RuntimeError(f"plan deactivate boom {record_id}")
            self.plans[record_id] = active
        return {}

    def soql(self, query):
        if "FROM ProcedurePlanOption" in query:
            return [{"Id": f"opt{i}",
                     "ProcedurePlanSection": {"ProcedurePlanVersionId": vid}}
                    for i, vid in enumerate(sorted(self.plans))]
        if "FROM ProcedurePlanDefinitionVersion" in query:
            vid = query.split("Id = '", 1)[1].split("'", 1)[0]
            if vid in self.missing_ids:
                return []
            return [{"Id": vid, "IsActive": self.plans[vid]}]
        if "FROM ExpressionSetVersion" in query:
            if "9QMv" in self.missing_ids:
                return []
            if self.esv_reads_inactive:
                return [{"Id": "9QMv", "IsActive": False}]
            return [{"Id": "9QMv", "IsActive": self.esv_active or self.esv_reads_active}]
        return []


def test_failed_mutation_keeps_plans_online():
    """Pack 170: a failed PATCH must not leave the procedure plan deactivated."""
    print("test_failed_mutation_keeps_plans_online")
    from expression_sets._lifecycle import LifecycleEngine

    def boom():
        raise RuntimeError("PATCH boom")

    def run(t, logs, **kw):
        engine = LifecycleEngine(t, logger=logs.append, poll_interval_seconds=1)
        try:
            engine.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                                mutate=boom, cascade=True, verb="Import", **kw)
        except RuntimeError as exc:
            return exc
        return None

    # Failed PATCH: the version stays off (it may be half-written), but the plan
    # this run cascaded off is restored, and the failure still raises.
    logs = []
    t = _PlanTransport(plans={"1Cv1": True})
    exc = run(t, logs, activate_after=True)
    check("failed PATCH still raises", exc is not None and "boom" in str(exc), exc)
    check("failed PATCH leaves the expression-set version deactivated",
          t.esv_active is False, t.esv_active)
    check("failed PATCH reactivates the cascaded procedure plan",
          t.plans == {"1Cv1": True}, t.plans)
    # Round 13: no activation command for a version a failed PATCH may have
    # half-written.
    check("health report names the inactive version without an activation command",
          any("ExpressionSetVersion 9QMv: no command" in m for m in logs)
          and not any("--record-id 9QMv" in m for m in logs), logs)
    check("no plan-offline warning when every plan is active",
          not any("inactive procedure plan is skipped" in m for m in logs), logs)

    # An inactive plan version this run did not deactivate may be an intentional
    # draft, or one an earlier failed run left off (the old message said
    # "(none)"). It is left as found and listed for inspection, with no restore
    # command, so nobody activates an unintended version (PR #491 review).
    logs2 = []
    t2 = _PlanTransport(plans={"1Cv1": True, "1Cv2": False})
    run(t2, logs2, activate_after=True)
    check("a plan this run did not deactivate is left as found",
          t2.plans == {"1Cv1": True, "1Cv2": False}, t2.plans)
    check("health report lists another inactive plan version for inspection",
          any("1Cv2" in m and "check which version should be active" in m
              for m in logs2), logs2)
    check("health report gives no restore command for a plan it did not take down",
          not any("--record-id 1Cv2" in m for m in logs2), logs2)

    # activate_after=False is an explicit request to leave things off.
    logs3 = []
    t3 = _PlanTransport(plans={"1Cv1": True})
    run(t3, logs3, activate_after=False)
    check("activate_after=False leaves the cascaded plan off after a failure",
          t3.plans == {"1Cv1": False}, t3.plans)
    check("activate_after=False still reports the inactive plan",
          any("ProcedurePlanDefinitionVersion 1Cv1" in m for m in logs3), logs3)
    check("health report warns that an inactive plan prices wrongly",
          any("inactive procedure plan is skipped" in m for m in logs3), logs3)

    # PR #491 review: a successful mutation whose plan reactivation fails used to
    # raise from inside `finally`, skipping the health report. It must still
    # name the plan with a restore command, then raise the reactivation error.
    logs5 = []
    t5 = _PlanTransport(plans={"1Cv1": True}, fail_plan_reactivate=True)
    engine5 = LifecycleEngine(t5, logger=logs5.append, poll_interval_seconds=1)
    raised5 = None
    try:
        engine5.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                             mutate=lambda: None, activate_after=True, cascade=True)
    except RuntimeError as exc:
        raised5 = exc
    check("a failed plan reactivation after a successful mutation still raises",
          raised5 is not None and "plan reactivate boom" in str(raised5), raised5)
    check("a failed plan reactivation still prints the health report",
          any("--record-id 1Cv1" in m for m in logs5), logs5)

    # PR #491 review round 2: the version PATCH lands but its confirmation poll
    # times out, after the plan was cascaded off. Nothing was written, so the
    # plan must be restored, and the failure must still raise.
    logs6 = []
    t6 = _PlanTransport(plans={"1Cv1": True}, esv_reads_active=True)
    engine6 = LifecycleEngine(t6, logger=logs6.append, max_wait_seconds=0,
                              poll_interval_seconds=1)
    ran = []
    raised6 = None
    try:
        engine6.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                             mutate=lambda: ran.append(1), activate_after=True,
                             cascade=True)
    except Exception as exc:
        raised6 = exc
    check("an unconfirmed version deactivation raises", raised6 is not None, raised6)
    check("the mutation never ran", ran == [], ran)
    check("an unconfirmed version deactivation restores the cascaded plan",
          t6.plans == {"1Cv1": True}, t6.plans)
    check("an unconfirmed version deactivation says nothing was written",
          any("failed before the mutation ran" in m for m in logs6), logs6)
    # PR #491 review round 4: the stale read that timed the poll out must not
    # let the idempotent setter skip the reactivation PATCH.
    check("an unconfirmed version deactivation really reactivates the version",
          t6.esv_active is True, t6.esv_active)

    # Round 5: a rejected forced reactivation must not be "confirmed" by the same
    # stale read that triggered recovery; it has to propagate.
    logs10 = []
    t10 = _PlanTransport(plans={"1Cv1": True}, esv_reads_active=True,
                         fail_esv_reactivate=True)
    engine10 = LifecycleEngine(t10, logger=logs10.append, max_wait_seconds=0,
                               poll_interval_seconds=1)
    raised10 = None
    try:
        engine10.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=lambda: None, activate_after=True, cascade=True)
    except Exception as exc:
        raised10 = exc
    check("a rejected forced reactivation propagates despite a stale active read",
          raised10 is not None and "version reactivate boom" in str(raised10), raised10)
    check("a rejected forced reactivation is not logged as taken as active",
          not any("taking it as active" in m for m in logs10), logs10)
    check("plans are still restored after a rejected forced reactivation",
          t10.plans == {"1Cv1": True}, t10.plans)
    # ...but the platform's own "already enabled" rejection does prove it is active.
    t11 = _PlanTransport(plans={}, fail_esv_reactivate=True,
                         esv_reactivate_error="An enabled Expression Set Version cannot be updated/deleted.")
    engine11 = LifecycleEngine(t11, logger=lambda *a, **k: None)
    try:
        engine11.set_version_active("9QMv", True, force=True)
        ok11 = True
    except Exception:
        ok11 = False
    check("a forced PATCH rejected as already enabled is accepted", ok11)

    # Round 6: a failed PATCH that still applied `enabled: true` leaves a
    # half-written version active. It must be turned off before the plans come
    # back, or pricing routes to it.
    t12 = _PlanTransport(plans={"1Cv1": True})

    def patch_reenables_then_fails():
        t12.esv_active = True
        raise RuntimeError("PATCH boom")
    engine12 = LifecycleEngine(t12, logger=lambda *a, **k: None, poll_interval_seconds=1)
    try:
        engine12.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=patch_reenables_then_fails, activate_after=True,
                              cascade=True)
    except Exception:
        pass
    check("a version a failed PATCH re-enabled is turned off again",
          t12.esv_active is False, t12.esv_active)
    check("the plans are restored once the version is confirmed off",
          t12.plans == {"1Cv1": True}, t12.plans)
    # Round 7: the read right after the failed PATCH can still say false while
    # the version is active; the deactivation must be forced, not skipped.
    t15 = _PlanTransport(plans={"1Cv1": True})

    def patch_reenables_with_stale_read():
        t15.esv_active = True
        t15.esv_reads_inactive = True
        raise RuntimeError("PATCH boom")
    engine15 = LifecycleEngine(t15, logger=lambda *a, **k: None, poll_interval_seconds=1)
    try:
        engine15.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=patch_reenables_with_stale_read, activate_after=True,
                              cascade=True)
    except Exception:
        pass
    check("a re-enabled version behind a stale false read is really turned off",
          t15.esv_active is False, t15.esv_active)
    # If it can't be confirmed off, the plans stay off and the error says so.
    logs13 = []
    t13 = _PlanTransport(plans={"1Cv1": True})

    def patch_reenables_and_sticks():
        t13.esv_active = True
        t13.fail_esv_deactivate = True
        raise RuntimeError("PATCH boom")
    engine13 = LifecycleEngine(t13, logger=logs13.append, poll_interval_seconds=1)
    raised13 = None
    try:
        engine13.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=patch_reenables_and_sticks, activate_after=True,
                              cascade=True)
    except Exception as exc:
        raised13 = exc
    check("plans stay off when the version can't be confirmed off",
          t13.plans == {"1Cv1": False}, t13.plans)
    check("the combined error reports the failed recovery",
          raised13 is not None and "recovery also failed" in str(raised13), raised13)
    check("the log explains why the plans stayed off",
          any("could route pricing to it" in m for m in logs13), logs13)
    # Round 9: the report says to deactivate the unconfirmed version first.
    check("the report says to deactivate the unconfirmed version first",
          any("NOT confirmed inactive" in m for m in logs13)
          and not any("Restore the plan before reading" in m for m in logs13), logs13)
    # A plan restore failure after a failed PATCH reaches the raised error.
    t14 = _PlanTransport(plans={"1Cv1": True}, fail_plan_ids={"1Cv1"})
    engine14 = LifecycleEngine(t14, logger=lambda *a, **k: None, poll_interval_seconds=1)
    raised14 = None
    try:
        engine14.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=boom, activate_after=True, cascade=True)
    except Exception as exc:
        raised14 = exc
    check("a plan restore failure after a failed PATCH is in the raised error",
          raised14 is not None and "recovery also failed" in str(raised14)
          and "1Cv1" in str(raised14), raised14)

    # Round 8: the cascade turns 1Cv1 off, fails on 1Cv2 and can't roll 1Cv1
    # back. The partial IDs must still reach recovery and the health report.
    logs16 = []
    t16 = _PlanTransport(plans={"1Cv1": True, "1Cv2": True}, fail_plan_ids={"1Cv1"})
    t16.fail_plan_deactivate_ids = {"1Cv2"}
    t16.target_org = "org-alias"  # the --target-org the run used
    engine16 = LifecycleEngine(t16, logger=logs16.append, poll_interval_seconds=1)
    raised16 = None
    try:
        engine16.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=boom, activate_after=True, cascade=True)
    except Exception as exc:
        raised16 = exc
    check("a failed cascade rollback still raises", raised16 is not None, raised16)
    check("a plan the failed cascade left off gets a restore command, on the run's org",
          any("ProcedurePlanDefinitionVersion 1Cv1" in m and "IsActive=true" in m
              and "--target-org org-alias " in m for m in logs16), logs16)
    check("nothing was written, so the report doesn't warn of a half-written version",
          any("Restore the plan before reading" in m for m in logs16)
          and not any("NOT confirmed inactive" in m for m in logs16), logs16)
    # Without a known org the restore step is described, not printed.
    logs16b = []
    t16b = _PlanTransport(plans={"1Cv1": True, "1Cv2": True}, fail_plan_ids={"1Cv1"})
    t16b.fail_plan_deactivate_ids = {"1Cv2"}
    t16b.target_org = None
    try:
        LifecycleEngine(t16b, logger=logs16b.append, poll_interval_seconds=1).run_mutation(
            es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True}, mutate=boom,
            activate_after=True, cascade=True)
    except Exception:  # noqa: BLE001 -- the report is what is checked
        pass
    check("with no org known, the restore step is described in words, no command",
          any("ProcedurePlanDefinitionVersion 1Cv1: set IsActive true" in m
              for m in logs16b)
          and not any("sf data update" in m for m in logs16b), logs16b)
    # A transient rollback failure is retried by recovery, so the plan comes back.
    t17 = _PlanTransport(plans={"1Cv1": True, "1Cv2": True})
    t17.fail_plan_deactivate_ids = {"1Cv2"}
    t17.plan_reactivate_failures_left = 1
    engine17 = LifecycleEngine(t17, logger=lambda *a, **k: None, poll_interval_seconds=1)
    try:
        engine17.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=boom, activate_after=True, cascade=True)
    except Exception:
        pass
    check("recovery retries a plan the failed cascade rollback left off",
          t17.plans == {"1Cv1": True, "1Cv2": True}, t17.plans)
    # The delete path retries it the same way.
    t18 = _PlanTransport(plans={"1Cv1": True, "1Cv2": True})
    t18.fail_plan_deactivate_ids = {"1Cv2"}
    t18.plan_reactivate_failures_left = 1
    engine18 = LifecycleEngine(t18, logger=lambda *a, **k: None, poll_interval_seconds=1)
    try:
        engine18.delete_expression_set(es_id="9QAx", es_def_id="9QAx",
                                       esv={"Id": "9QMv", "IsActive": True},
                                       api_name="ES")
    except Exception:
        pass
    check("delete rollback retries a plan the failed cascade left off",
          t18.plans == {"1Cv1": True, "1Cv2": True}, t18.plans)

    # Round 10: a failed PATCH that re-enables the version is turned off even
    # with no plans to restore, under cascade=False or activate_after=False,
    # and when the version was off before the run.
    for label, plans, kw, was_active in (
        ("with no referencing plans", {}, {"cascade": True, "activate_after": True}, True),
        ("under cascade=False", {"1Cv1": True}, {"cascade": False, "activate_after": True}, True),
        ("under activate_after=False", {"1Cv1": True}, {"cascade": True, "activate_after": False}, True),
        ("when it was off before the run", {}, {"cascade": True, "activate_after": True}, False),
    ):
        t19 = _PlanTransport(plans=plans, esv_active=was_active)

        def reenable(t19=t19):
            t19.esv_active = True
            raise RuntimeError("PATCH boom")
        engine19 = LifecycleEngine(t19, logger=lambda *a, **k: None, poll_interval_seconds=1)
        try:
            engine19.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": was_active},
                                  mutate=reenable, **kw)
        except Exception:
            pass
        check(f"a version a failed PATCH re-enabled is turned off {label}",
              t19.esv_active is False, t19.esv_active)
    # If it can't be turned off, the report flags it even with no plans involved.
    logs20 = []
    t20 = _PlanTransport(plans={})

    def reenable_and_stick20():
        t20.esv_active = True
        t20.fail_esv_deactivate = True
        raise RuntimeError("PATCH boom")
    engine20 = LifecycleEngine(t20, logger=logs20.append, poll_interval_seconds=1)
    try:
        engine20.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                              mutate=reenable_and_stick20, activate_after=True, cascade=True)
    except Exception:
        pass
    check("an unconfirmed version is flagged even with no plans involved",
          any("NOT confirmed inactive" in m for m in logs20)
          and not any("are active" in m for m in logs20), logs20)

    # Round 11: a record whose state read returns no row is reported as
    # unknown, never as active.
    for label, missing in (("plan", {"1Cv1"}), ("version", {"9QMv"})):
        logs21 = []
        t21 = _PlanTransport(plans={"1Cv1": True})
        t21.missing_ids = missing
        engine21 = LifecycleEngine(t21, logger=logs21.append, poll_interval_seconds=1)
        engine21.report_procedure_health("9QAx", "9QMv", taken_down=["1Cv1"],
                                         version_taken_down=True)
        check(f"a {label} with no state row is reported as unknown, not active",
              any("could not read the state" in m and next(iter(missing)) in m
                  for m in logs21)
              and not any("are active" in m for m in logs21), logs21)
    # A plan this run took down is read even if no option references it any more.
    logs22 = []
    t22 = _PlanTransport(plans={"1Cv1": False})
    engine22 = LifecycleEngine(t22, logger=logs22.append, poll_interval_seconds=1)
    t22.soql_orig = t22.soql
    t22.soql = lambda q: [] if "FROM ProcedurePlanOption" in q else t22.soql_orig(q)
    engine22.report_procedure_health("9QAx", "9QMv", taken_down=["1Cv1"],
                                     version_taken_down=False)
    check("a plan this run took down is reported even when no longer referenced",
          any("--record-id 1Cv1" in m for m in logs22), logs22)

    # Round 12: version off before the run, plan active; the failed PATCH
    # re-enables the version and it can't be turned off. The plan must not keep
    # routing pricing to it, and gets a restore command.
    logs23 = []
    t23 = _PlanTransport(plans={"1Cv1": True}, esv_active=False)

    def reenable_and_stick23():
        t23.esv_active = True
        t23.fail_esv_deactivate = True
        raise RuntimeError("PATCH boom")
    engine23 = LifecycleEngine(t23, logger=logs23.append, poll_interval_seconds=1)
    try:
        engine23.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": False},
                              mutate=reenable_and_stick23, activate_after=True, cascade=True)
    except Exception:
        pass
    check("an active plan is taken off when an unconfirmed version can't be turned off",
          t23.plans == {"1Cv1": False}, t23.plans)
    check("the plan it took off gets a restore command",
          any("--record-id 1Cv1" in m for m in logs23), logs23)

    # Round 13: the emergency shutdown keeps the plans it turned off even when
    # another plan fails, and names them for restore.
    logs24 = []
    t24 = _PlanTransport(plans={"1Cv1": True, "1Cv2": True}, esv_active=False)
    t24.fail_plan_deactivate_ids = {"1Cv1"}

    def reenable_and_stick24():
        t24.esv_active = True
        t24.fail_esv_deactivate = True
        raise RuntimeError("PATCH boom")
    engine24 = LifecycleEngine(t24, logger=logs24.append, poll_interval_seconds=1)
    try:
        engine24.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": False},
                              mutate=reenable_and_stick24, activate_after=True, cascade=True)
    except Exception:
        pass
    check("the emergency shutdown doesn't roll back a plan it turned off",
          t24.plans == {"1Cv1": True, "1Cv2": False}, t24.plans)
    check("the plan it turned off gets a restore command",
          any("--record-id 1Cv2" in m for m in logs24), logs24)

    # Round 4: a failed version reactivation must not stop the plan restore.
    logs7 = []
    t7 = _PlanTransport(plans={"1Cv1": True}, fail_esv_reactivate=True)
    engine7 = LifecycleEngine(t7, logger=logs7.append, poll_interval_seconds=1)
    raised7 = None
    try:
        engine7.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                             mutate=lambda: None, activate_after=True, cascade=True)
    except Exception as exc:
        raised7 = exc
    check("a failed version reactivation still raises",
          raised7 is not None and "version reactivate boom" in str(raised7), raised7)
    check("a failed version reactivation still restores the plans",
          t7.plans == {"1Cv1": True}, t7.plans)

    # Round 4: one failing plan must not stop the later ones.
    logs8 = []
    t8 = _PlanTransport(plans={"1Cv1": True, "1Cv2": True}, fail_plan_ids={"1Cv1"})
    engine8 = LifecycleEngine(t8, logger=logs8.append, poll_interval_seconds=1)
    raised8 = None
    try:
        engine8.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                             mutate=lambda: None, activate_after=True, cascade=True)
    except Exception as exc:
        raised8 = exc
    check("one failing plan does not stop the next from being reactivated",
          t8.plans.get("1Cv2") is True, t8.plans)
    check("the failing plan is named in the raised error",
          raised8 is not None and "1Cv1" in str(raised8), raised8)
    check("the failing plan gets a restore command",
          any("--record-id 1Cv1" in m for m in logs8), logs8)

    # Round 4: a version that was already inactive is reported as such, not as
    # "all active", and gets no restore command.
    logs9 = []
    t9 = _PlanTransport(plans={"1Cv1": True}, esv_active=False)
    engine9 = LifecycleEngine(t9, logger=logs9.append, poll_interval_seconds=1)
    try:
        engine9.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": False},
                             mutate=boom, activate_after=True, cascade=True)
    except Exception:
        pass
    check("an already-inactive version is not reported as active",
          not any("are active" in m for m in logs9), logs9)
    check("an already-inactive version is reported as it was before the run",
          any("as it was before this run" in m for m in logs9), logs9)
    check("an already-inactive version gets no restore command",
          not any("--record-id 9QMv" in m for m in logs9), logs9)

    # Success path is unchanged and prints no health report.
    logs4 = []
    t4 = _PlanTransport(plans={"1Cv1": True})
    engine4 = LifecycleEngine(t4, logger=logs4.append, poll_interval_seconds=1)
    engine4.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                         mutate=lambda: None, activate_after=True, cascade=True)
    check("successful mutation reactivates version and plan",
          t4.esv_active is True and t4.plans == {"1Cv1": True}, (t4.esv_active, t4.plans))
    check("successful mutation prints no health report",
          not any("Procedure health" in m or "WARNING" in m for m in logs4), logs4)


# An upgraded org's RLM_DefaultPricingProcedure version chain (todo packs 172/175):
# three versions active at once; the highest-numbered active one (v40) executes.
UPGRADED_VERSIONS = [
    {"Id": "9QM1", "ApiName": "RLM_DefaultPricingProcedure_V1",
     "VersionNumber": 1, "IsActive": True},
    {"Id": "9QM2", "ApiName": "RLM_DefaultPricingProcedure_RLM_Rev_Mgmt_Def_and_Promo_Price_Proc_v20",
     "VersionNumber": 2, "IsActive": False},
    {"Id": "9QM3", "ApiName": "RLM_DefaultPricingProcedure_RLM_Rev_Mgmt_Def_and_Partner_Price_Proc_v30",
     "VersionNumber": 3, "IsActive": True},
    {"Id": "9QMv", "ApiName": "RLM_DefaultPricingProcedure_RLM_Rev_Mgmt_Def_Partner_Price_and_Ramp_v40",
     "VersionNumber": 4, "IsActive": True},
]

_RAMP_PARENT = "Applyupliftstorampedsubscriptionsitemsduringamendment"


def _formula_metadata(child="CompoundUplift", formula="ItemUnitPrice * 1"):
    """A Tooling Metadata blob shaped like v40: the ramp-uplift ListGroup with a
    filter child (no formula) and a formula child, plus an unrelated formula step."""
    return {
        "steps": [
            {"name": "Getbaseprices", "stepType": "BusinessKnowledgeModel"},
            {"name": _RAMP_PARENT, "stepType": "ListGroup"},
            {"name": "Filterrampedlines", "parentStep": _RAMP_PARENT,
             "stepType": "AdvancedListFilter"},
            {"name": child, "parentStep": _RAMP_PARENT, "stepType": "BusinessKnowledgeModel",
             "customElement": {"parameters": [
                 {"name": "selectedFunction", "value": "Get"},
                 {"name": "formula-section-0-input", "value": formula, "type": "Formula"},
                 {"name": "formula-section-1-input", "value": "S1", "type": "Formula"}]}},
            {"name": "Calculatemargin", "stepType": "BusinessKnowledgeModel",
             "customElement": {"parameters": [
                 {"name": "formula-section-0-input", "value": "A - B", "type": "Formula"}]}},
        ],
        "urls": {"self": "x"},
    }


def test_import_guards():
    """_guards: executing_version and import_target_refusal over an upgraded org's version
    chain (refused) and an active+draft set (proceeds when the payload names the
    target) — todo pack 172."""
    print("test_import_guards")
    from expression_sets._guards import executing_version, import_target_refusal

    running = executing_version(UPGRADED_VERSIONS)
    check("no Rank read: the highest-numbered ACTIVE version executes (v40, not v1 or v30)",
          running and running["Id"] == "9QMv", running)
    check("no active version → no executing version",
          executing_version([dict(v, IsActive=False) for v in UPGRADED_VERSIONS]) is None)

    # Measured on 264 (2026-11-24/25) by invoking disposable sets directly, 3/3 each.
    from datetime import datetime, timezone
    from expression_sets._guards import rank_order_warning, VERSION_FIELDS
    now = datetime(2026, 11, 25, tzinfo=timezone.utc)

    def probe(*specs):
        """(ApiName, VersionNumber, Rank, CreatedDate) → active version rows."""
        return [{"Id": f"9QM{i}", "ApiName": a, "VersionNumber": n, "Rank": r,
                 "CreatedDate": c, "IsActive": True}
                for i, (a, n, r, c) in enumerate(specs)]

    t1, t2 = "2026-11-24T23:52:00.000+0000", "2026-11-25T00:02:14.000+0000"
    t3 = "2026-11-25T00:02:32.000+0000"
    rank_a = probe(("A_V1", 1, 2, t1), ("A_V2", 2, 1, t1))
    check("measured TK226_RankA: Rank 2 (v1) runs over Rank 1 (v2)",
          executing_version(rank_a, now)["ApiName"] == "A_V1")
    warn = rank_order_warning(rank_a, now) or ""
    check("…noted: it is not the highest-numbered version",
          "highest VersionNumber" in warn and "A_V2" in warn, warn)
    mix = probe(("M_V1", 1, 1, t1), ("M_V2", 2, None, t1))
    check("measured TK226_RankMix: a numeric Rank runs over a null one",
          executing_version(mix, now)["ApiName"] == "M_V1")
    null_pair = [dict(r, Id=i) for r, i in zip(
        probe(("N_V1", 1, None, t1), ("N_V2", 2, None, t1)), ("9QMxt", "9QMxu"))]
    check("measured TK226_RankNull: null Ranks, same deploy → the first created (v1) runs",
          executing_version(null_pair, now)["ApiName"] == "N_V1")
    order = probe(("O_V2", 2, None, t2), ("O_V1", 1, None, t3))
    check("measured TK226_RankOrder: null Ranks → the earliest created runs (v2, created "
          "before v1), not the lower VersionNumber",
          executing_version(order, now)["ApiName"] == "O_V2")
    warn = rank_order_warning(order, now) or ""
    check("…noted as measured, without calling it unverified",
          "earliest created" in warn and "measured" in warn and "unverified" not in warn,
          warn)
    equal = probe(("E_V1", 1, 5, t3), ("E_V2", 2, 5, t2))
    warn = rank_order_warning(equal, now) or ""
    check("equal numeric Ranks (refused by the platform): earliest created, flagged unmeasured",
          executing_version(equal, now)["ApiName"] == "E_V2"
          and "refuses" in warn and "not measured" in warn, warn)
    check("rows read without a Rank field keep the highest-numbered fallback",
          executing_version([{k: v for k, v in r.items() if k != "Rank"} for r in rank_a],
                            now)["ApiName"] == "A_V2")
    ranked = [dict(v, Rank=v["VersionNumber"]) for v in UPGRADED_VERSIONS]
    ranked[0]["Rank"] = 9
    windowed = [dict(v) for v in UPGRADED_VERSIONS]
    windowed[3]["StartDateTime"] = "2027-01-01T00:00:00.000+0000"
    windowed[2]["EndDateTime"] = "2026-01-01T00:00:00Z"
    check("a version whose window does not cover now is not a candidate",
          executing_version(windowed, now)["Id"] == "9QM1")
    ends_now = [dict(UPGRADED_VERSIONS[0], EndDateTime="2026-11-24T00:00:00.000+0000")]
    check("EndDateTime is when a version becomes inactive: now == end is outside",
          executing_version(ends_now, now) is None)
    try:
        executing_version([dict(UPGRADED_VERSIONS[0], StartDateTime="24/11/2026")], now)
        bad_date = None
    except ValueError as exc:
        bad_date = exc
    check("an unreadable date raises instead of being treated as an open window",
          bad_date is not None and "24/11/2026" in str(bad_date), bad_date)

    # The mutators' default target (resolve_version_by_es_id) uses the same resolver.
    import expression_sets._resolve as resolve_mod
    seen, logs = [], []
    undo = _patch(resolve_mod, _query=lambda soql, **k: (seen.append(soql), ranked)[1])
    try:
        chosen = resolve_mod.resolve_version_by_es_id("9QLx", target_org="x",
                                                      logger=logs.append)
        undo_bad = _patch(resolve_mod, _query=lambda soql, **k: [
            dict(UPGRADED_VERSIONS[0], StartDateTime="garbage")])
        try:
            resolve_mod.resolve_version_by_es_id("9QLx", target_org="x", logger=logs.append)
            bad = None
        except resolve_mod.ResolveError as exc:
            bad = exc
        finally:
            undo_bad()
    finally:
        undo()
    check("resolve_version_by_es_id targets the executing version by Rank",
          chosen["Id"] == "9QM1" and "Rank" in seen[0], (chosen, seen))
    check("…warning that several are active and that Rank and VersionNumber disagree",
          any("operating on RLM_DefaultPricingProcedure_V1, the executing one" in m
              for m in logs) and any("highest VersionNumber" in m for m in logs), logs)
    check("…and an unreadable date is a ResolveError", bad is not None, bad)

    from expression_sets._guards import target_version_warning
    expired = [dict(v, EndDateTime="2026-01-01T00:00:00Z") for v in UPGRADED_VERSIONS]
    logs = []
    undo = _patch(resolve_mod, _query=lambda soql, **k: [dict(v) for v in expired])
    try:
        chosen = resolve_mod.resolve_version_by_es_id("9QLx", target_org="x",
                                                      logger=logs.append)
    finally:
        undo()
    check("no active version covers now: the fallback is not called the executing one",
          any("none is running" in m and "not the executing version" in m for m in logs)
          and not any("the executing one" in m for m in logs), logs)
    check("one active, running version needs no target warning",
          target_version_warning("9QLx", [UPGRADED_VERSIONS[0]], UPGRADED_VERSIONS[0],
                                 UPGRADED_VERSIONS[0]) is None)
    check("a single running version gives no Rank warning",
          rank_order_warning(UPGRADED_VERSIONS[:1], now) is None)
    check("the version queries select Rank and the date window",
          all(f in VERSION_FIELDS for f in ("Rank", "StartDateTime", "EndDateTime")))

    # The import rule, one check per row measured on 264: TK172_Chain (2026-11-24)
    # and TK172_ChainD (2026-11-25), V1 an inactive draft, V2 the active target.
    # Then the guard-only rows, which the importer refuses before the platform sees
    # them.
    def payload(*versions):
        return {"apiName": "TK172_Chain",
                "versions": [{"apiName": a, "name": n} for a, n in versions]}

    def chain(v1_label):
        return [{"Id": "9QMa", "ApiName": "TK172_Chain_V1", "Name": v1_label,
                 "IsActive": False, "VersionNumber": 1},
                {"Id": "9QMb", "ApiName": "TK172_Chain_V2", "Name": "TK172 Chain",
                 "IsActive": True, "VersionNumber": 2}]

    shared, distinct = chain("TK172 Chain"), chain("TK172 Chain V1 draft")
    pv1, pv2 = ("TK172_Chain_V1", "TK172 Chain"), ("TK172_Chain_V2", "TK172 Chain")
    pv1_distinct = ("TK172_Chain_V1", "TK172 Chain V1 draft")
    # TK172_Chain's versions were deployed under one label; "renamed" is V1's Name
    # changed by an sObject update (the label the GET returns stayed shared).
    # TK172_ChainD's versions were deployed with their own labels (2026-11-25).
    own = [{"Id": "9QMc", "ApiName": "TK172_ChainD_V1", "Name": "TK172 ChainD V1",
            "IsActive": False, "VersionNumber": 1},
           {"Id": "9QMe", "ApiName": "TK172_ChainD_V2", "Name": "TK172 ChainD V2",
            "IsActive": True, "VersionNumber": 2}]
    od1, od2 = ("TK172_ChainD_V1", "TK172 ChainD V1"), ("TK172_ChainD_V2", "TK172 ChainD V2")
    rows = [
        ("shared labels, payload V1 then V2", shared, payload(pv1, pv2), "carries 2 versions"),
        ("shared labels, payload V2 then V1", shared, payload(pv2, pv1), "carries 2 versions"),
        ("V1 renamed, payload V2 then V1 (V1 renamed in it)", distinct,
         payload(pv2, pv1_distinct), "carries 2 versions"),
        ("V1 renamed, payload V2 only", distinct, payload(pv2), None),
        ("shared labels, payload V2 only", shared, payload(pv2), "share the label"),
        ("own labels, payload V2 only", own, payload(od2), None),
    ]
    for label, versions, body, expected_text in rows:
        msg = import_target_refusal(versions[1]["ApiName"].rsplit("_", 1)[0], versions,
                                    versions[1], body)
        check(f"measured row — {label}: "
              + ("proceeds" if expected_text is None else "refused"),
              msg is None if expected_text is None else expected_text in (msg or ""), msg)
    msg = import_target_refusal("TK172_ChainD", own, own[1], payload(od1, od2)) or ""
    check("guard-only row — own labels, payload V1 then V2: refused, saying the platform's "
          "response to it is not measured",
          "carries 2 versions" in msg and "not measured" in msg, msg)
    msg = import_target_refusal("TK172_Chain", shared, shared[1], payload(pv2)) or ""
    check("the refusal names the condition, cites the measurement, points to "
          "set_step_formula.py and says nothing was written",
          "TK172_Chain_V1 share the label" in msg and "2026-11-24" in msg
          and "set_step_formula.py" in msg and "Nothing was written" in msg, msg)

    # Upgraded org: every version carried the same label; the importer targeted v40.
    ramp = [dict(v, Name="RLM Revenue Management Default Pricing Procedure")
            for v in UPGRADED_VERSIONS]
    v1, v40 = ramp[0], ramp[3]
    label = "RLM Revenue Management Default Pricing Procedure"
    msg = import_target_refusal("RLM_DefaultPricingProcedure", ramp, v40,
                                payload((v1["ApiName"], label))) or ""
    check("upgraded org: a _V1 payload against the executing v40 is refused as a rebind",
          "rebinding" in msg and "_V1 (v1, active)" in msg and "v20 (v2)" in msg, msg)
    check("upgraded org: a payload for v40 is refused too (its label is shared)",
          "share the label" in (import_target_refusal(
              "RLM_DefaultPricingProcedure", ramp, v40,
              payload((v40["ApiName"], label))) or ""))

    single = [dict(v1)]
    check("a single-version set is never refused here (even on a name mismatch)",
          import_target_refusal("X", single, single[0], payload(("Other", "x"))) is None)
    check("an empty version list is not refused",
          import_target_refusal("X", [], {}, payload(("A", "a"))) is None)

    draft = [{"Id": "9QMa", "ApiName": "X_V1", "Name": "X", "IsActive": True,
              "VersionNumber": 1},
             {"Id": "9QMd", "ApiName": "X_V2", "Name": "X draft", "IsActive": False,
              "VersionNumber": 2}]
    check("active+draft, distinct labels: a one-version payload for the active target proceeds",
          import_target_refusal("X", draft, draft[0], payload(("X_V1", "X"))) is None)
    check("active+draft, distinct labels: a payload without a name uses the target's label",
          import_target_refusal("X", draft, draft[0],
                                {"versions": [{"apiName": "X_V1"}]}) is None)
    rebind = import_target_refusal("X", draft, draft[0], payload(("X_V2", "X draft"))) or ""
    check("active+draft: a payload for the draft is refused as a rebind onto X_V1",
          "payload's version is X_V2" in rebind and "X_V1 (v1)" in rebind, rebind)
    check("a payload version without apiName is refused on a multi-version set",
          "(no apiName)" in (import_target_refusal("X", draft, draft[0],
                                                    {"versions": [{}]}) or ""))
    loose = [dict(draft[0]), dict(draft[1], Name="  x ")]
    check("labels are compared ignoring case and spacing (fail closed)",
          "share the label" in (import_target_refusal(
              "X", loose, loose[0], payload(("X_V1", "X"))) or ""))
    unlabelled = [{k: v for k, v in r.items() if k != "Name"} for r in draft]
    check("no label on the payload or the org row: refused, naming the missing label",
          "carries a label" in (import_target_refusal(
              "X", unlabelled, unlabelled[0], {"versions": [{"apiName": "X_V1"}]}) or ""))
    check("a non-dict payload entry still counts as a version (refused as two)",
          "carries 2 versions" in (import_target_refusal(
              "X", draft, draft[0], {"versions": [None, {"apiName": "X_V1"}]}) or ""))
    check("payload versions that are not a list: refused as zero versions",
          "carries 0 versions" in (import_target_refusal(
              "X", draft, draft[0], {"versions": "X_V1"}) or ""))
    shared_draft = [dict(draft[0]), dict(draft[1], Name="X")]
    check("active+draft with a shared label: refused even for the target",
          "share the label" in (import_target_refusal(
              "X", shared_draft, shared_draft[0], payload(("X_V1", "X"))) or ""))


class _FormulaTransport(_PlanTransport):
    """_PlanTransport plus the Tooling ESDV record set_step_formula edits.

    The Tooling PATCH is refused while the version is active, as the platform
    refuses it (INVALID_ID_FIELD: LatestVersionSnapshotId not found).
    """

    def __init__(self, *, metadata, versions=None, store_formula=None, patch_error=None, **kw):
        super().__init__(**kw)
        self.metadata = metadata
        self.versions = [dict(v) for v in (versions or UPGRADED_VERSIONS)]
        self.store_formula = store_formula
        self.patch_error = patch_error
        self.events = []

    def connect(self, method, path, body=None, **kw):
        if self.dry_run and method != "GET":
            self.events.append(("dry-run", method))
            return {}
        if path.startswith("tooling/query"):
            self.events.append(("esdv-query", path))
            return {"records": [{"Id": "9QBv", "DeveloperName": "x", "VersionNumber": 4}]}
        if method == "GET":
            return {"Metadata": deepcopy(self.metadata)}
        self.events.append(("tooling-patch", self.esv_active))
        from expression_sets._client import ExpressionSetClientError
        if self.esv_active:
            raise ExpressionSetClientError("INVALID_ID_FIELD: LatestVersionSnapshotId not found")
        if self.patch_error:
            raise ExpressionSetClientError(self.patch_error)
        if "urls" in body["Metadata"]:
            raise RuntimeError("urls must be stripped")
        self.metadata = deepcopy(body["Metadata"])
        if self.store_formula is not None:
            for step in self.metadata["steps"]:
                for p in (step.get("customElement") or {}).get("parameters") or []:
                    if p["name"] == "formula-section-0-input" and step["name"] == "CompoundUplift":
                        p["value"] = self.store_formula
        return {}

    def sobject(self, method, sobject, record_id=None, body=None, **kw):
        if self.dry_run:
            self.events.append(("dry-run", sobject))
            return {}
        return super().sobject(method, sobject, record_id, body, **kw)


def _run_set_formula(transport, argv):
    import set_step_formula as mod
    from expression_sets._lifecycle import LifecycleEngine

    logs = []

    def make_transport(**kw):
        transport.dry_run = kw.get("dry_run", False)
        return transport

    undo = _patch(
        mod, Transport=make_transport, eprint=logs.append,
        LifecycleEngine=lambda t, **k: LifecycleEngine(t, logger=logs.append,
                                                       max_wait_seconds=0, poll_interval_seconds=1),
        resolve_expression_set_id=lambda *a, **k: "9QLx",
        resolve_definition_id=lambda *a, **k: "9QAx",
        list_versions=lambda *a, **k: [dict(v) for v in transport.versions],
    )
    try:
        rc = mod.main(["--target-org", "x", "--expression-set", "RLM_DefaultPricingProcedure",
                       *argv])
    finally:
        undo()
    return rc, logs


def test_set_step_formula():
    """set_step_formula.py: executing-version default, step selection, lifecycle,
    read-back and plan checks (todo pack 172)."""
    print("test_set_step_formula")
    import set_step_formula as mod

    # ---- pure helpers -------------------------------------------------
    check("default target is the executing version (v40)",
          mod.select_target_version(UPGRADED_VERSIONS)["Id"] == "9QMv")
    ranked = [dict(v, Rank=1) for v in UPGRADED_VERSIONS]
    ranked[0]["Rank"] = 2
    check("the default target follows Rank (the shared resolver), not VersionNumber",
          mod.select_target_version(ranked)["Id"] == "9QM1")
    check("an explicit version name wins",
          mod.select_target_version(UPGRADED_VERSIONS, "RLM_DefaultPricingProcedure_V1")["Id"]
          == "9QM1")
    for label, args in (("an unknown version name", (UPGRADED_VERSIONS, "Nope")),
                        ("no active version and no name",
                         ([dict(v, IsActive=False) for v in UPGRADED_VERSIONS],))):
        try:
            mod.select_target_version(*args)
            check(f"{label} raises", False)
        except mod.StepFormulaError:
            check(f"{label} raises", True)
    table = mod.version_table(UPGRADED_VERSIONS, UPGRADED_VERSIONS[0])
    check("version table marks the executing and the target version",
          table[0].endswith("<- target") and table[3].endswith("<- executes")
          and len(table) == 4, table)

    md = _formula_metadata()
    path, step = mod.locate_step(md, parent_step=_RAMP_PARENT)
    check("--parent-step picks the formula child, skipping the filter child",
          step["name"] == "CompoundUplift" and path == "Metadata.steps[3]", (path, step))
    check("--parent-step finds a renamed child the same way",
          mod.locate_step(_formula_metadata(child="Uplift"),
                          parent_step=_RAMP_PARENT)[1]["name"] == "Uplift")
    check("--step selects by name",
          mod.locate_step(md, step="Calculatemargin")[0] == "Metadata.steps[4]")
    check("--section selects another formula parameter",
          mod.locate_step(md, parent_step=_RAMP_PARENT,
                          param_name=mod.formula_parameter_name(1))[1]["name"] == "CompoundUplift")
    nested = {"steps": [{"name": "Outer", "steps": [
        {"name": "Inner", "customElement": {"parameters": [
            {"name": "formula-section-0-input", "value": "1"}]}}]}]}
    check("the step search is recursive",
          mod.locate_step(nested, step="Inner")[0] == "Metadata.steps[0].steps[0]")
    dup = {"steps": md["steps"] + [dict(md["steps"][3], name="Second")]}
    for label, kwargs, metadata in (
            ("an unknown step", {"step": "Nope"}, md),
            ("a step without the formula parameter", {"step": "Getbaseprices"}, md),
            ("a parent with no formula child", {"parent_step": "Getbaseprices"}, md),
            ("a parent with two formula children", {"parent_step": _RAMP_PARENT}, dup),
            ("both --step and --parent-step", {"step": "A", "parent_step": "B"}, md)):
        try:
            mod.locate_step(metadata, **kwargs)
            check(f"{label} raises", False)
        except mod.StepFormulaError:
            check(f"{label} raises", True)
    new = mod.with_formula(md, "CompoundUplift", "formula-section-0-input", "777")
    check("with_formula sets only the target parameter",
          mod.current_formula(new, "CompoundUplift", "formula-section-0-input") == "777"
          and mod.current_formula(new, "CompoundUplift", "formula-section-1-input") == "S1"
          and mod.current_formula(new, "Calculatemargin", "formula-section-0-input") == "A - B")
    check("with_formula does not mutate its input",
          mod.current_formula(md, "CompoundUplift", "formula-section-0-input")
          == "ItemUnitPrice * 1")
    check("plans active before and not confirmed active after are reported",
          mod.plans_left_inactive({"A": True, "B": True, "C": False, "D": True},
                                  {"A": True, "B": False, "C": False, "D": None})
          == ["B", "D"])

    parent = ["--parent-step", _RAMP_PARENT]

    # ---- --show is read-only -------------------------------------------
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True})
    rc, logs = _run_set_formula(t, [*parent, "--show"])
    check("--show exits 0 and writes nothing",
          rc == 0 and not any(e[0] in ("tooling-patch", "dry-run") for e in t.events), t.events)
    check("--show prints the executing version's current formula",
          any("'ItemUnitPrice * 1'" in m for m in logs)
          and any("Partner_Price_and_Ramp_v40" in m and "executes, target" in m for m in logs),
          logs)
    rc_bad, _ = _run_set_formula(t, [*parent, "--show", "--formula", "1"])
    check("--show with --formula is a usage error", rc_bad == 2, rc_bad)
    rc_none, _ = _run_set_formula(t, [*parent])
    check("no --formula and no --show is a usage error", rc_none == 2, rc_none)

    # ---- preview writes nothing -------------------------------------------
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True})
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777"])
    check("preview exits 0", rc == 0, logs)
    check("preview performs no write",
          t.metadata == _formula_metadata() and t.plans == {"1Cv1": True}
          and t.esv_active is True and not any(e[0] == "tooling-patch" for e in t.events),
          t.events)
    check("preview still logs the lifecycle it would run",
          ("dry-run", "PATCH") in t.events and ("dry-run", "ProcedurePlanDefinitionVersion")
          in t.events, t.events)

    # ---- confirm: deactivate → PATCH → reactivate, read-back passes -------
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True, "1Cv2": False})
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm"])
    check("confirm exits 0 when the read-back matches", rc == 0, logs)
    check("the formula landed on the executing version's step",
          mod.current_formula(t.metadata, "CompoundUplift", "formula-section-0-input") == "777")
    check("the Tooling PATCH ran while the version was inactive",
          ("tooling-patch", False) in t.events, t.events)
    check("the version and the active plan are reactivated; the inactive plan is left as found",
          t.esv_active is True and t.plans == {"1Cv1": True, "1Cv2": False}, (t.esv_active, t.plans))
    check("a plan already inactive before the run is warned about",
          any("already inactive" in m and "1Cv2" in m for m in logs), logs)
    check("the success line reports the read-back",
          any("live == intended: True" in m for m in logs), logs)

    # ---- a formula already in place is a no-op -----------------------------
    t = _FormulaTransport(metadata=_formula_metadata(formula="777"), plans={"1Cv1": True})
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm"])
    check("an unchanged formula writes nothing and exits 0",
          rc == 0 and not any(e[0] == "tooling-patch" for e in t.events)
          and t.plans == {"1Cv1": True}, t.events)

    # ---- read-back mismatch exits 1 -----------------------------------------
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True},
                          store_formula="something else")
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm"])
    check("a read-back mismatch exits 1", rc == 1, logs)
    check("the mismatch names the live value",
          any("FAILED read-back" in m and "'something else'" in m for m in logs), logs)

    # ---- a rejected PATCH reactivates (atomic Tooling write) and exits 1 ----
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True},
                          patch_error="FIELD_INTEGRITY_EXCEPTION")
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm"])
    check("a rejected PATCH exits 1", rc == 1, logs)
    check("a rejected PATCH leaves the version and the plan active",
          t.esv_active is True and t.plans == {"1Cv1": True}, (t.esv_active, t.plans))
    check("a rejected PATCH leaves the stored formula unchanged",
          mod.current_formula(t.metadata, "CompoundUplift", "formula-section-0-input")
          == "ItemUnitPrice * 1")

    # ---- a plan the run could not restore exits 1 with its restore command ---
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True},
                          fail_plan_reactivate=True)
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm"])
    check("a plan left inactive fails the run", rc == 1 and t.plans["1Cv1"] is False, logs)
    check("the plan left inactive gets a restore command",
          any("--record-id 1Cv1" in m for m in logs), logs)

    # ---- an inactive explicit target stays inactive -------------------------
    versions = [dict(v) for v in UPGRADED_VERSIONS]
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True},
                          versions=versions, esv_active=False)
    t.versions[3]["IsActive"] = False  # v40 is "9QMv"; make it an inactive draft
    rc, logs = _run_set_formula(t, [*parent, "--formula", "777", "--confirm",
                                    "--version-api-name", versions[3]["ApiName"]])
    check("an inactive target is edited in place and left inactive",
          rc == 0 and t.esv_active is False and t.plans == {"1Cv1": True}
          and mod.current_formula(t.metadata, "CompoundUplift", "formula-section-0-input")
          == "777", (rc, logs))
    check("editing a non-executing version warns that pricing is unaffected",
          any("is not the executing version" in m for m in logs), logs)


def test_null_rank_guard():
    """An active version with a null Rank cannot be reactivated through the API
    ("Enter a valid rank to enable …", measured on 264): every deactivate → mutate →
    reactivate path refuses it before any write (todo pack 172)."""
    print("test_null_rank_guard")
    import set_step_formula as sf_mod
    from expression_sets._guards import null_rank_reactivation_refusal, script_path
    from expression_sets._lifecycle import LifecycleEngine, LifecycleError
    from expression_sets._tooling import relabel_version

    null_active = {"Id": "9QMv", "ApiName": "X_V1", "IsActive": True, "Rank": None}
    msg = null_rank_reactivation_refusal(null_active, True) or ""
    check("an active null-Rank version that would be reactivated is refused, naming the "
          "cause and the remedy",
          "Enter a valid rank" in msg and "Nothing was written" in msg
          and "could not turn it back on" in msg and "cannot be updated/deleted" in msg
          and "X_V1" in msg, msg)
    # A command is printed only when every value is known and it is safe: the Rank
    # is a choice, so it is described; deactivate/activate carry --no-cascade.
    check("without the org and set, the Rank remedy is described, with no command",
          "python" not in msg and "sf data update" not in msg and "<" not in msg
          and "deactivate X_V1 with activate_expression_set.py --deactivate --no-cascade"
          in msg and "set a numeric Rank" in msg and "refuses equal Ranks" in msg, msg)
    filled = null_rank_reactivation_refusal(null_active, True, target_org="o",
                                            es_api_name="X") or ""
    activate = (f"python3 {script_path('activate_expression_set.py')} --target-org "
                "o --expression-set X --version X_V1 {} --no-cascade --confirm")
    check("with the org and set, deactivate and activate are complete --no-cascade "
          "commands, and the Rank is described, not printed",
          activate.format("--deactivate") in filled and activate.format("--activate")
          in filled and "sf data update" not in filled and "Rank=" not in filled, filled)
    check("with no alternative given, no run-without-activation option is named",
          "--no-activate" not in msg and "activate_after" not in msg, msg)
    from expression_sets._guards import (
        NO_ACTIVATION_CCI_APPLY, NO_ACTIVATION_CCI_IMPORT, NO_ACTIVATION_CLI,
        null_rank_delete_refusal)
    for alternative, option in ((NO_ACTIVATION_CLI, "--no-activate"),
                                (NO_ACTIVATION_CCI_APPLY, "-o activate_after_apply false"),
                                (NO_ACTIVATION_CCI_IMPORT, "-o activate_after_import false")):
        text = null_rank_reactivation_refusal(null_active, True, alternative) or ""
        check(f"the alternative names the caller's real option ({option})",
              option in text, text)
    delete_msg = null_rank_delete_refusal(null_active, target_org="o",
                                          es_api_name="X") or ""
    check("the delete refusal's alternative is a complete --no-cascade deactivate command",
          "deactivate it first (" + activate.format("--deactivate") + ")" in delete_msg,
          delete_msg)
    draft_msg = null_rank_reactivation_refusal(dict(null_active, IsActive=False), True) or ""
    check("a null-Rank draft the run would activate is refused too, the Rank described",
          "fail to activate it" in draft_msg and "set a numeric Rank" in draft_msg
          and "python" not in draft_msg, draft_msg)

    # relabel_expression_set: refused before any write, naming its own --no-activate.
    import relabel_expression_set as relabel_mod
    relabels, rlogs = [], []
    undo = _patch(relabel_mod, Transport=lambda **k: None,
                  LifecycleEngine=lambda *a, **k: None, eprint=rlogs.append,
                  resolve_expression_set_id=lambda *a, **k: "9QLx",
                  resolve_definition_id=lambda *a, **k: "9QAx",
                  _resolve_target_version=lambda *a, **k: dict(null_active, VersionNumber=1),
                  resolve_esdv=lambda *a, **k: {"Id": "9QBx"},
                  fetch_metadata=lambda *a, **k: {},
                  step_labels=lambda md: {"S": "S"},
                  relabel_version=lambda *a, **k: relabels.append(k))
    try:
        rc = relabel_mod.main(["--target-org", "x", "--expression-set", "X",
                               "--set", "S=New S", "--confirm"])
    finally:
        undo()
    check("relabel refuses a null-Rank active version before any write, offering "
          "--no-activate",
          rc == 1 and relabels == []
          and any("Enter a valid rank" in m and "--no-activate" in m
                  and "--target-org x --expression-set X --version X_V1" in m
                  and "<alias>" not in m for m in rlogs),
          (rc, rlogs))
    for label, esv, activate_after in (
            ("a numeric Rank", dict(null_active, Rank=1), True),
            ("a row read without Rank", {k: v for k, v in null_active.items() if k != "Rank"},
             True),
            ("a draft that stays a draft", dict(null_active, IsActive=False), False),
            ("no reactivation requested", null_active, False)):
        check(f"not refused: {label}", null_rank_reactivation_refusal(esv, activate_after) is None)

    # activate_expression_set: --activate refused up front; --deactivate warns.
    import activate_expression_set as act_mod

    def run_activate(flag, esv):
        t = _PlanTransport(plans={"1Cv1": True}, esv_active=bool(esv["IsActive"]))
        logs = []
        undo = _patch(act_mod, Transport=lambda **k: t, eprint=logs.append,
                      resolve_expression_set_id=lambda *a, **k: "9QLx",
                      resolve_definition_id=lambda *a, **k: "9QAx",
                      resolve_version_by_es_id=lambda *a, **k: dict(esv))
        try:
            rc = act_mod.main(["--target-org", "x", "--expression-set", "X", flag,
                               "--confirm"])
        finally:
            undo()
        return rc, logs, t

    rc, logs, t = run_activate("--activate", dict(null_active, IsActive=False))
    check("activate --activate refuses a null-Rank version before any write",
          rc == 1 and t.esv_active is False and any("Enter a valid rank" in m for m in logs)
          and not any("--no-activate" in m for m in logs)
          and any("set a numeric Rank" in m and "<" not in m for m in logs),
          (rc, logs))
    rc, logs, t = run_activate("--deactivate", null_active)
    check("activate --deactivate on a null-Rank version warns that it is one-way",
          rc == 0 and t.esv_active is False
          and any("cannot be turned back on" in m for m in logs), (rc, logs))

    # delete_expression_set (whole set): the rollback after a failed DELETE would
    # reactivate, so an active null-Rank version is refused up front.
    import delete_expression_set as del_mod
    t = _PlanTransport(plans={"1Cv1": True})
    logs = []
    undo = _patch(del_mod, Transport=lambda **k: t, eprint=logs.append,
                  resolve_expression_set_id=lambda *a, **k: "9QLx",
                  resolve_definition_id=lambda *a, **k: "9QAx",
                  resolve_version_by_es_id=lambda *a, **k: dict(null_active))
    try:
        rc = del_mod.main(["--target-org", "x", "--expression-set", "X", "--confirm"])
    finally:
        undo()
    check("delete refuses a whole set whose active version has no Rank, before any write",
          rc == 1 and t.esv_active is True and t.plans == {"1Cv1": True}
          and any("Delete refused" in m and "deactivate it first" in m
                  and "--target-org x --expression-set X --version X_V1 --deactivate" in m
                  and "<alias>" not in m and "<name>" not in m for m in logs),
          (rc, logs))

    t = _PlanTransport(plans={"1Cv1": True})
    calls = []
    try:
        LifecycleEngine(t, logger=lambda *a: None).run_mutation(
            es_def_id="9QAx", esv=null_active, mutate=lambda: calls.append("mutate"),
            activate_after=True, cascade=True)
        raised = None
    except LifecycleError as exc:
        raised = exc
    check("run_mutation refuses it before cascading, deactivating or mutating",
          raised is not None and calls == [] and t.plans == {"1Cv1": True}
          and t.esv_active is True, (raised, calls, t.plans, t.esv_active))

    # relabel: the shared relabel core runs the same cycle.
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True})
    engine = LifecycleEngine(t, logger=lambda *a: None)
    try:
        relabel_version(engine, es_def_id="9QAx",
                        esv=dict(null_active, VersionNumber=4),
                        name_to_label={"Getbaseprices": "Get base prices"})
        raised = None
    except LifecycleError as exc:
        raised = exc
    check("relabel refuses a null-Rank active version before any write",
          raised is not None and not any(e[0] == "tooling-patch" for e in t.events)
          and t.plans == {"1Cv1": True} and t.esv_active is True, (raised, t.events))

    # The lifecycle's own check fills the commands with the transport's org and the
    # set's DeveloperName, read from the definition.
    class _NamedTransport:
        target_org = "org-alias"
        dry_run = False

        def soql(self, query):
            return ([{"DeveloperName": "X_Set"}]
                    if "FROM ExpressionSetDefinition" in query else [])

    try:
        LifecycleEngine(_NamedTransport(), logger=lambda *a: None).run_mutation(
            es_def_id="9QAx", esv=null_active, mutate=lambda: None, activate_after=True,
            cascade=True)
        backstop = ""
    except LifecycleError as exc:
        backstop = str(exc)
    check("the lifecycle refusal's commands carry the run's org and the set's name",
          "activate_expression_set.py --target-org org-alias --expression-set X_Set "
          "--version X_V1 --deactivate --no-cascade --confirm" in backstop
          and "sf data update" not in backstop, backstop)

    # set_step_formula: the executing (default) target has a null Rank.
    versions = [dict(v) for v in UPGRADED_VERSIONS]
    for v in versions:
        v["Rank"] = None
    t = _FormulaTransport(metadata=_formula_metadata(), plans={"1Cv1": True},
                          versions=versions)
    rc, logs = _run_set_formula(t, ["--parent-step", _RAMP_PARENT, "--formula", "777",
                                    "--confirm", "--version-api-name",
                                    versions[3]["ApiName"]])
    check("set_step_formula refuses a null-Rank active target before any write (exit 1)",
          rc == 1 and not any(e[0] == "tooling-patch" for e in t.events)
          and t.plans == {"1Cv1": True} and t.esv_active is True
          and any("Enter a valid rank" in m for m in logs), (rc, t.events, logs))
    check("set_step_formula's refusal prints commands filled with its org and set",
          any("activate_expression_set.py --target-org x --expression-set "
              "RLM_DefaultPricingProcedure --version" in m and "--no-cascade" in m
              and "<" not in m for m in logs), logs)
    rc, logs = _run_set_formula(t, ["--parent-step", _RAMP_PARENT, "--show",
                                    "--version-api-name", versions[3]["ApiName"]])
    check("--show still reads a null-Rank version", rc == 0, logs)


def test_overlay_multi_version():
    """Todo pack 172, live round 3 (264, 2026-11-25): an overlay sends every version.
    It succeeded when each version carried its own name and was rejected on the
    version-name collision when two carried one; with no version named it edited the
    GET's first (draft) version while the lifecycle cycled the executing one."""
    print("test_overlay_multi_version")
    from expression_sets._guards import version_name_collision_refusal
    import apply_expression_set_overlay as apply_mod

    def org(v1_name, v2_name):
        return [{"Id": "9QM1", "ApiName": "C_V1", "Name": v1_name, "VersionNumber": 1,
                 "IsActive": False, "Rank": 1},
                {"Id": "9QM2", "ApiName": "C_V2", "Name": v2_name, "VersionNumber": 2,
                 "IsActive": True, "Rank": 2}]

    def sent(*names):
        return {"versions": [{"apiName": f"C_V{i}", "name": n, "versionNumber": i}
                             for i, n in enumerate(names, start=1)]}

    rows = (
        # (label, org rows, payload, refused) -- the first three are the live rows.
        ("a1: org Names distinct by an sObject rename, GET names shared",
         org("C draft", "C"), sent("C", "C"), True),
        ("a2: org Names and GET names shared", org("C", "C"), sent("C", "C"), True),
        ("a3: each version deployed with its own label", org("C V1", "C V2"),
         sent("C V1", "C V2"), False),
        ("names differing only in case and spacing", org("C V1", "C V2"),
         sent("c  v1", "C V1"), True),
        ("a one-version payload carrying another version's Name", org("C", "C"),
         {"versions": [{"apiName": "C_V2", "name": "C"}]}, True),
        ("a payload version with no name", org("C V1", "C V2"),
         {"versions": [{"apiName": "C_V1"}, {"apiName": "C_V2", "name": "C V2"}]}, True),
        ("a single-version set", org("C", "C")[:1], sent("C"), False),
    )
    for label, versions, payload, refused in rows:
        msg = version_name_collision_refusal("C", versions, payload)
        check(f"overlay name guard: {label} -> {'refused' if refused else 'allowed'}",
              bool(msg) == refused, msg)
    msg = version_name_collision_refusal("C", org("C draft", "C"), sent("C", "C"))
    check("the refusal names the collision, the measurement and nothing written",
          "C_V1 and C_V2 both carry the name 'C'" in msg and "C_V1 carries the name 'C', "
          "which C_V2 holds" in msg and "2026-11-25" in msg and "Nothing was written" in msg,
          msg)

    # The CLI: default target and the refusal before any write.
    with tempfile.TemporaryDirectory() as td:
        overlay_path = Path(td) / "ov.json"
        overlay_path.write_text(json.dumps({"updateSteps": [{"name": "S", "description": "x"}]}))
        targets, writes, numbers = [], [], []

        class _RecordingEngine(_FakeEngine):
            def ensure_resource_initialization_type(self, *a, **k):
                writes.append("resourceInitializationType")

            def run_mutation(self, *a, **k):
                writes.append("run_mutation")

        def run(org_rows, payload, extra=()):
            targets.clear()
            numbers.clear()
            writes.clear()
            logs = []

            def record_apply(definition, overlay, version_api_name=None,
                             version_number=None, **k):
                targets.append(version_api_name)
                numbers.append(version_number)
                return payload

            undo = _patch_cli(
                apply_mod, LifecycleEngine=_RecordingEngine, Transport=lambda **k: None,
                eprint=logs.append,
                resolve_expression_set_id=lambda *a, **k: "9QLx",
                resolve_definition_id=lambda *a, **k: "9QAx",
                resolve_version_by_es_id=lambda *a, **k: dict(org_rows[1]),
                validate_overlay_against_definition=lambda *a, **k: _passing_validation(),
                apply_overlay=record_apply,
                validate_definition=lambda *a, **k: _passing_validation(),
                normalize_html_entities=lambda p, **k: p,
                list_versions=lambda *a, **k: [dict(r) for r in org_rows],
                capture_labels=lambda *a, **k: {},
            )
            try:
                rc = apply_mod.main(["--target-org", "x", "--expression-set", "C",
                                     "--overlay", str(overlay_path), "--confirm", *extra])
            finally:
                undo()
            return rc, logs

        rc, logs = run(org("C V1", "C V2"), sent("C V1", "C V2"))
        check("overlay with no version edits the executing version, not the GET's first",
              rc == 0 and targets and set(targets) == {"C_V2"}
              and writes == ["resourceInitializationType", "run_mutation"], (rc, targets, logs))
        check("overlay selects the GET's block by the executing version's VersionNumber "
              "(the GET's apiName can be a stale clone name)",
              numbers and set(numbers) == {2}, numbers)
        rc, logs = run(org("C V1", "C V2"), sent("C V1", "C V2"), ("--version", "C_V1"))
        check("an explicit non-executing version is edited, with a warning",
              rc == 0 and set(targets) == {"C_V1"}
              and any("C_V2 is the executing version" in m for m in logs), (rc, logs))
        rc, logs = run(org("C draft", "C"), sent("C", "C"))
        check("overlay refuses colliding version names before any write",
              rc == 1 and writes == [] and any("both carry the name" in m for m in logs),
              (rc, writes, logs))
        unranked = org("C V1", "C V2")
        unranked[1]["Rank"] = None
        rc, logs = run(unranked, sent("C V1", "C V2"))
        check("overlay: a null-Rank refusal names the run's org, the set and "
              "--no-activate, before any write",
              rc == 1 and writes == []
              and any("--target-org x --expression-set C --version C_V2" in m
                      and "--no-activate" in m and "<alias>" not in m for m in logs),
              (rc, writes, logs))
        both_active = [dict(r, IsActive=True) for r in org("C V1", "C V2")]
        rc, logs = run(both_active, sent("C V1", "C V2"))
        check("overlay refuses before any write while another version is active",
              rc == 1 and writes == []
              and any("rewrite C_V1 while active" in m and "set_step_formula.py" in m
                      and "activate_expression_set.py --target-org x --expression-set C "
                      "--version C_V1 --deactivate --no-cascade --confirm" in m
                      for m in logs),
              (rc, writes, logs))

    from expression_sets._guards import other_active_versions_refusal
    two = org("C V1", "C V2")
    check("other-active guard: an inactive draft beside the target is allowed",
          other_active_versions_refusal("C", two, two[1]) is None)
    check("other-active guard: a single active version is allowed",
          other_active_versions_refusal("C", two[1:], two[1]) is None)
    three = two + [{"Id": "9QM3", "ApiName": "C_V3", "Name": "C V3", "VersionNumber": 3,
                    "IsActive": True, "Rank": 3}]
    msg = other_active_versions_refusal("C", three, three[2], target_org="o") or ""
    check("other-active guard: names each other active version with a deactivate "
          "command that leaves the procedure plans on, and only those",
          "rewrite C_V2 while active" in msg and "--target-org o --expression-set C "
          "--version C_V2 --deactivate --no-cascade --confirm" in msg
          and "--version C_V1" not in msg and "Nothing was written" in msg
          and "backdated or future-dated" in msg, msg)
    words = other_active_versions_refusal("C", three, three[2]) or ""
    check("other-active guard: without the org, the step is described, no command",
          "deactivate C_V2 with activate_expression_set.py --deactivate --no-cascade"
          in words and "python" not in words, words)


def test_row_lock_retry():
    """Todo pack 226: the toolkit's sObject writes retry UNABLE_TO_LOCK_ROW like the
    CCI task's PATCH (4 attempts, waits 2/4/6 s); anything else raises at once."""
    print("test_row_lock_retry")
    from expression_sets._client import ExpressionSetClientError
    from expression_sets._lifecycle import LifecycleEngine

    lock = ExpressionSetClientError(
        "sf api request PATCH 'sobjects/ProcedurePlanDefinitionVersion/1Cv1' failed "
        "for org 'x' [UNABLE_TO_LOCK_ROW]:\n[{\"errorCode\": \"UNABLE_TO_LOCK_ROW\"}]",
        error_codes=["UNABLE_TO_LOCK_ROW"])

    from expression_sets._engine import is_row_lock
    check("a parsed UNABLE_TO_LOCK_ROW code is a row lock",
          is_row_lock(ExpressionSetClientError("PATCH failed", error_codes=["UNABLE_TO_LOCK_ROW"])))
    check("a lock wrapped in another code's message is a row lock (retried)",
          is_row_lock(ExpressionSetClientError(
              "CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY: UNABLE_TO_LOCK_ROW, unable to obtain "
              "exclusive access to this record",
              error_codes=["CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY"])))
    check("an error without parsed codes is matched by its text",
          is_row_lock(RuntimeError("UNABLE_TO_LOCK_ROW: unable to obtain exclusive access")))
    check("an error with no lock anywhere is not a row lock",
          not is_row_lock(ExpressionSetClientError(
              "INVALID_FIELD boom", error_codes=["INVALID_FIELD"])))

    import expression_sets._lifecycle as lifecycle_mod
    waits_seen = []
    real_time = lifecycle_mod.time
    lifecycle_mod.time = type("T", (), {"sleep": staticmethod(waits_seen.append)})
    try:
        LifecycleEngine(_PlanTransport(plans={})).sleep(3)
    finally:
        lifecycle_mod.time = real_time
    check("engine.sleep resolves time.sleep at call time", waits_seen == [3], waits_seen)

    class _LockTransport(_PlanTransport):
        def __init__(self, failures, error=lock, **kw):
            super().__init__(**kw)
            self.failures, self.error, self.attempts = failures, error, 0

        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            if sobject == "ProcedurePlanDefinitionVersion":
                self.attempts += 1
                if self.failures:
                    self.failures -= 1
                    raise self.error
            return super().sobject(method, sobject, record_id, body, **kw)

    def engine(t, logs, waits):
        e = LifecycleEngine(t, logger=logs.append, poll_interval_seconds=1)
        e.sleep = waits.append
        return e

    logs, waits = [], []
    t = _LockTransport(2, plans={"1Cv1": False})
    engine(t, logs, waits).cascade_reactivate_procedure_plans(["1Cv1"])
    check("two row locks, then the write lands",
          t.plans == {"1Cv1": True} and t.attempts == 3 and waits == [2, 4], (t.plans, waits))
    check("each retry is logged",
          sum("Row lock on ProcedurePlanDefinitionVersion/1Cv1" in m for m in logs) == 2, logs)

    logs, waits = [], []
    t = _LockTransport(9, plans={"1Cv1": False})
    try:
        engine(t, logs, waits).cascade_reactivate_procedure_plans(["1Cv1"])
        raised = None
    except Exception as exc:  # noqa: BLE001
        raised = exc
    check("a lock on all four attempts fails the write, after waits 2/4/6",
          raised is not None and "UNABLE_TO_LOCK_ROW" in str(raised)
          and t.attempts == 4 and waits == [2, 4, 6], (raised, t.attempts, waits))

    logs, waits = [], []
    t = _LockTransport(1, error=ExpressionSetClientError("INVALID_FIELD boom"),
                       plans={"1Cv1": False})
    try:
        engine(t, logs, waits).cascade_reactivate_procedure_plans(["1Cv1"])
        raised = None
    except Exception as exc:  # noqa: BLE001
        raised = exc
    check("any other error is not retried",
          raised is not None and t.attempts == 1 and waits == [], (t.attempts, waits))

    # In the lifecycle: a plan briefly locked during the post-PATCH reactivation
    # is restored rather than left offline.
    logs, waits = [], []
    t = _LockTransport(0, plans={"1Cv1": True})
    e = engine(t, logs, waits)
    t.failures = 0

    def lock_next_plan_write():
        t.failures = 1
    e.run_mutation(es_def_id="9QAx", esv={"Id": "9QMv", "IsActive": True},
                   mutate=lock_next_plan_write, activate_after=True, cascade=True)
    check("a row lock on the plan reactivation is retried and the plan comes back",
          t.plans == {"1Cv1": True} and t.esv_active is True and waits == [2],
          (t.plans, t.esv_active, waits))

    # With no sleep passed, the engine helpers look time.sleep up when they wait,
    # so a patched time.sleep applies.
    import time as _time
    from expression_sets import _engine
    slept, calls = [], []
    real_sleep = _time.sleep
    _time.sleep = slept.append
    try:
        def locked_once():
            calls.append(1)
            if len(calls) == 1:
                raise lock
            return "ok"
        result = _engine.retry_on_row_lock(locked_once, what="x",
                                           emit=lambda level, msg: None)
    finally:
        _time.sleep = real_sleep
    check("retry_on_row_lock's default sleep is time.sleep at call time",
          result == "ok" and slept == [2], (result, slept))


def test_client_auth_hint():
    """The alias/auth hint appears only when auth can be the cause (todo 227)."""
    import subprocess
    from expression_sets import _client

    def failure(stdout, stderr=""):
        original = _client._run_sf
        _client._run_sf = lambda args, *, input_text=None, timeout=None: subprocess.CompletedProcess(
            ["sf"], 1, stdout=stdout, stderr=stderr)
        try:
            _client.connect_request("GET", "connect/x", target_org="rlm-base__t")
        except _client.ExpressionSetClientError as exc:
            return str(exc)
        finally:
            _client._run_sf = original
        return ""

    payload = failure(json.dumps([{"errorCode": "INVALID_INPUT", "message": "Specify a valid data type"}]))
    check("payload error keeps its code and detail", "[INVALID_INPUT]" in payload and "valid data type" in payload, payload)
    check("payload error carries no auth hint", "sf org login web" not in payload, payload)
    session = failure(json.dumps([{"errorCode": "INVALID_SESSION_ID", "message": "Session expired"}]))
    check("expired session keeps the auth hint", "sf org login web --alias rlm-base__t" in session, session)
    header = failure(json.dumps([{"errorCode": "INVALID_AUTH_HEADER", "message": "bad header"}]))
    check("invalid auth header keeps the auth hint", "sf org login web" in header, header)
    mixed = failure(json.dumps([{"errorCode": "INVALID_INPUT", "message": "x"},
                                {"errorCode": "INVALID_SESSION_ID", "message": "y"}]))
    check("an auth code alongside a payload code keeps the hint", "sf org login web" in mixed, mixed)
    cli = failure("", stderr="No authorization information found for rlm-base__t.")
    check("CLI-level failure (no error code) keeps the auth hint", "sf org login web" in cli and "No authorization" in cli, cli)

    # No sf on PATH: the login command names the org the call targeted.
    real_run = subprocess.run

    def missing(*a, **k):
        raise FileNotFoundError("sf")

    subprocess.run = missing
    try:
        _client._run_sf(["api", "request", "rest", "/x", "--target-org", "rlm-base__t"])
        not_found = ""
    except _client.ExpressionSetClientError as exc:
        not_found = str(exc)
    finally:
        subprocess.run = real_run
    check("sf not found: the login command names the call's org",
          "sf org login web --alias rlm-base__t" in not_found, not_found)

    # relabel_command: complete either way (labels file, or --auto when none).
    from expression_sets._guards import relabel_command, script_path
    check("relabel_command with no labels file is a complete --auto command",
          relabel_command(target_org="o", es_api_name="S", version_api_name="S_V1")
          == f"python3 {script_path('relabel_expression_set.py')} --target-org o "
             "--expression-set S --version S_V1 --auto --no-cascade --confirm")
    check("relabel_command prints nothing when the org or set is unknown",
          relabel_command(es_api_name="S") is None
          and relabel_command(target_org="o") is None)


def test_printed_commands_name_the_scripts_real_place():
    import os
    import shlex
    import shutil
    from expression_sets._guards import script_path
    scripts, before = REPO_ROOT / "skills" / "expression-sets" / "scripts", os.getcwd()
    name = "relabel_expression_set.py"
    with tempfile.TemporaryDirectory() as td:
        lone = Path(td).resolve() / "my skills" / "scripts"
        (lone / "expression_sets").mkdir(parents=True)
        shutil.copy(scripts / "expression_sets" / "_guards.py", lone / "expression_sets")
        spec = importlib.util.spec_from_file_location("lone_guards", lone / "expression_sets" / "_guards.py")
        lone_guards = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lone_guards)
        try:
            os.chdir(REPO_ROOT)
            check("from the repository, a command names its script from there",
                  script_path(name) == f"skills/expression-sets/scripts/{name}" and (REPO_ROOT / script_path(name)).is_file(),
                  script_path(name))
            os.chdir(td)
            check("from elsewhere, in full", script_path(name) == shlex.quote(str(scripts / name)), script_path(name))
            os.chdir(before)
            check("a skill in a folder with a blank gives a path that a shell takes as one word",
                  lone_guards.script_path(name) == f"'{lone / name}'", lone_guards.script_path(name))
        finally:
            os.chdir(before)


def test_headless_pricing_inputs():
    """build_pricing_data defaults, end dates, and line_results parsing."""
    print("test_headless_pricing_inputs")
    from expression_sets._client import ExpressionSetClientError
    from run_headless_pricing import (
        build_pricing_data, end_date_for_term, line_results)
    check("end date = start + term - 1 day (Annual)",
          end_date_for_term("2026-11-26", 1, "Annual") == "2027-11-25")
    check("end date handles Months and a short month",
          end_date_for_term("2026-01-31", 1, "Months") == "2026-02-27")
    data = build_pricing_data(
        {"lines": [{"Product": "p", "SubscriptionTerm": 3, "SubscriptionTermUnit": "Annual"}]},
        pricebook="01s", currency="USD", start_date="2026-11-26")
    st = data["SalesTransaction"]
    line = st["SalesTransactionItem"][0]
    check("header and line carry Pricebook and CurrencyIsoCode",
          st["Pricebook"] == line["Pricebook"] == "01s"
          and st["CurrencyIsoCode"] == line["CurrencyIsoCode"] == "USD")
    check("end date is start + term - 1 day, as a date-time",
          line["EndDate"] == "2029-11-25T00:00:00.000Z"
          and line["StartDate"] == "2026-11-26T00:00:00.000Z", line)
    check("period boundary and item source defaulted",
          line["PeriodBoundary"] == "Anniversary" and line["SalesTransactionItemSource"])
    res = line_results([{"outputValues": {"pricingResult": json.dumps(
        {"NetUnitPrice": [{"value": 5, "dataPath": "CTX_QuoteLineItem_2"}]})}}])
    check("line results read from the JSON string", res and res[0]["NetUnitPrice"] == 5)
    live = line_results([{"outputValues": {"pricingResult": {"NetUnitPrice": [
        {"value": 7, "dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_3"]},
        {"value": 5, "dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_2"]}]}}}])
    check("live shape: dataPath is a list; lines come back in payload order",
          [r["NetUnitPrice"] for r in live] == [5, 7], live)
    try:
        build_pricing_data(
            {"lines": [{"Product": "p", "SubscriptionTerm": 1,
                        "SubscriptionTermUnit": "Weeks"}]},
            pricebook="01s", currency="USD", start_date="2026-11-26")
        err = None
    except ExpressionSetClientError as exc:
        err = str(exc)
    check("an unsupported term unit is a clear error, not a late proration failure",
          err and "EndDate" in err and "Weeks" in err, err)
    for pricebook, currency, key in (("01s", None, "CurrencyIsoCode"), (None, "USD", "Pricebook")):
        try:
            build_pricing_data({"lines": [{"Product": "p"}]}, pricebook=pricebook, currency=currency,
                               start_date="2026-11-26")
            err = None
        except ExpressionSetClientError as exc:
            err = str(exc)
        check(f"a header left with no {key} is refused",
              err and err.startswith(f"The header has no {key}:"), err)


def test_headless_response_failures():
    """A failed or partial action fails the run (exit 1), with or without --json."""
    print("test_headless_response_failures")
    import io
    import contextlib
    import run_headless_pricing as hp
    line = {"NetUnitPrice": [{"value": 5, "dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_1"]}]}

    def resp(**item):
        return [dict({"isSuccess": True, "outputValues": {"pricingResult": line}}, **item)]
    check("a clean response has no problems", hp.response_problems(resp()) == [])
    check("isSuccess=false is a problem",
          bool(hp.response_problems(resp(isSuccess=False))))
    check("action errors are a problem",
          bool(hp.response_problems(resp(errors=[{"message": "boom"}]))))
    check("pricingProcessErrors with partial results is a problem", bool(
        hp.response_problems([{"isSuccess": True, "outputValues": {
            "pricingResult": line, "pricingProcessErrors": '["bad line"]'}}])))
    check("an empty response is a problem", bool(hp.response_problems([])))
    # Entry shape as read from a live response: one entry per line, with the line's
    # dataPath, isSuccess true and no errors on the entry, and a JSON `value`.
    failed = json.dumps({"success": False, "lineItemId": "HEADLESS_LINE_1", "id": "HEADLESS_LINE_1",
                         "error": {"errorCode": "END_DATE_MISSING", "message": "Specify an end date."}})
    ok_wf = json.dumps({"success": True, "lineItemId": "HEADLESS_LINE_2", "id": "HEADLESS_LINE_2"})
    wf_resp = [{"isSuccess": True, "errors": None, "outputValues": {
        "pricingProcessErrors": "[]",
        "pricingResult": dict(line, PriceWaterFall=[
            {"dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_2"], "isSuccess": True,
             "errors": [], "value": failed},
            {"dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_3"], "isSuccess": True,
             "errors": [], "value": ok_wf}])}}]
    wf_problems = hp.response_problems(wf_resp)
    check("a line failed in the price waterfall is a problem although isSuccess is true",
          len(wf_problems) == 1 and "END_DATE_MISSING" in wf_problems[0]
          and "HEADLESS_LINE_1" in wf_problems[0], wf_problems)
    check("a waterfall with only successful lines is clean", hp.response_problems(
        [{"isSuccess": True, "outputValues": {"pricingResult": dict(
            line, PriceWaterFall=[{"value": ok_wf}])}}]) == [])
    def one(entries):
        return hp.response_problems([{"isSuccess": True, "outputValues": {
            "pricingResult": dict(line, PriceWaterFall=entries)}}])
    check("one entry as a single object (not a list) is read", bool(one({"value": failed})))
    check("the problem line carries the price waterfall prefix",
          one([{"value": failed}])[0].startswith("price waterfall: line HEADLESS_LINE_1: END_DATE_MISSING"))
    check("a value already parsed to an object is read", bool(one([{"value": json.loads(failed)}])))
    check("a failed entry with no error or id still fails, named plainly",
          one([{"value": json.dumps({"success": False})}]) == ["price waterfall: line ?: failed"])
    check("an entry whose value is not JSON is skipped, not a crash", one([{"value": "not json"}]) == [])
    check("a value with no success key counts as clean", one([{"value": json.dumps({"id": "x"})}]) == [])
    check("the same failure repeated is reported once", len(one([{"value": failed}, {"value": failed}])) == 1)
    check("a pricingResult passed as a JSON string is read too", any("END_DATE_MISSING" in m for m in hp.response_problems(
        [{"isSuccess": True, "outputValues": {"pricingResult": json.dumps(
            dict(line, PriceWaterFall=[{"value": failed}]))}}])))
    failed2 = json.dumps({"success": False, "lineItemId": "HEADLESS_LINE_2",
                          "error": {"errorCode": "OTHER_CODE"}})
    two = one([{"value": failed}, {"value": failed2}])
    check("two different failed lines are both reported", len(two) == 2
          and "HEADLESS_LINE_1" in two[0] and "HEADLESS_LINE_2" in two[1], two)
    err_only = {"lineItemId": "L1", "error": {"errorCode": "E"}}
    check("an error with no success key fails", one([{"value": json.dumps(err_only)}])
          == ["price waterfall: line L1: E"])
    check("an error fails even with success true",
          bool(one([{"value": json.dumps(dict(err_only, success=True))}])))
    check('success "false" as a string fails',
          bool(one([{"value": json.dumps({"lineItemId": "L1", "success": "false"})}])))
    check("success null with no error is clean",
          one([{"value": json.dumps({"lineItemId": "L1", "success": None, "error": None})}]) == [])
    check("an entry with isSuccess false and errors fails, named by its dataPath",
          one([{"dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_1"], "isSuccess": False,
                "errors": [{"errorCode": "E", "message": "m"}], "value": None}])
          == ["price waterfall: line CTX_QuoteLineItem_1: E: m"])
    check("a numeric errorCode is read, not a crash",
          one([{"value": json.dumps({"lineItemId": "L1", "success": False,
                                     "error": {"errorCode": 500, "message": "m"}})}])
          == ["price waterfall: line L1: 500: m"])
    check("an empty error object on a success value is not a failure", one([{"value": json.dumps(
        {"lineItemId": "L1", "success": True, "error": {"errorCode": None, "message": None}})}]) == [])
    check("an empty errors list on an entry is not a failure",
          one([{"dataPath": ["Q", "CTX_QuoteLineItem_1"], "errors": [{}], "value": ok_wf}]) == [])
    check("an entry with isSuccess false alone fails",
          one([{"dataPath": ["Q", "CTX_QuoteLineItem_1"], "isSuccess": False, "errors": [],
                "value": ok_wf}]) == ["price waterfall: line HEADLESS_LINE_2: failed"])
    check("an entry with errors alone fails",
          one([{"dataPath": ["Q", "CTX_QuoteLineItem_1"], "isSuccess": True,
                "errors": [{"errorCode": "E"}], "value": None}])
          == ["price waterfall: line CTX_QuoteLineItem_1: E"])
    check("statusCode names the error when errorCode is absent",
          one([{"value": json.dumps({"lineItemId": "L1", "success": False,
                                     "error": {"statusCode": "S"}})}]) == ["price waterfall: line L1: S"])
    check("entries naming no line at all warn that none are covered", "0 of 1" in " ".join(
        hp.waterfall_warnings([{"isSuccess": True, "outputValues": {"pricingResult": dict(
            line, PriceWaterFall=[{"value": json.dumps({"success": True})}])}}])))
    check("a list-valued lineItemId is a name, not a crash", hp.waterfall_warnings(
        [{"isSuccess": True, "outputValues": {"pricingResult": dict(line, PriceWaterFall=[
            {"value": json.dumps({"lineItemId": ["a"], "success": True})}])}}]) == [])
    two_entries = [{"isSuccess": True, "outputValues": {"pricingResult": dict(
        dict(line, ListPrice=[{"value": 1, "dataPath": ["Q", "CTX_QuoteLineItem_2"]}]),
        PriceWaterFall=[
            {"dataPath": ["Q", "CTX_QuoteLineItem_1"], "value": json.dumps({"success": True})},
            {"dataPath": ["Q", "CTX_QuoteLineItem_1"], "value": json.dumps({"success": True})}])}}]
    check("two entries for one line (no ids) cover one line, not two",
          "1 of 2" in " ".join(hp.waterfall_warnings(two_entries)))
    check("a waterfall section sent as a JSON string is read",
          bool(one(json.dumps([{"value": failed}]))))
    check("a pricingResult that is not JSON is no line results, not a crash",
          hp.response_problems([{"isSuccess": True, "outputValues": {"pricingResult": "oops"}}])
          == ["no line results"])
    check("no waterfall is a warning, not a problem", hp.response_problems(resp()) == []
          and len(hp.waterfall_warnings(resp())) == 1)
    two_lines = dict(line, ListPrice=[{"value": 1, "dataPath": ["CTX_Quote_1", "CTX_QuoteLineItem_2"]}])
    part = [{"isSuccess": True, "outputValues": {"pricingResult": dict(
        two_lines, PriceWaterFall=[{"value": ok_wf}])}}]
    check("a waterfall naming fewer lines than were priced is a warning",
          hp.response_problems(part) == [] and "1 of 2" in " ".join(hp.waterfall_warnings(part)))
    check("a waterfall covering every priced line has no warning", hp.waterfall_warnings(
        [{"isSuccess": True, "outputValues": {"pricingResult": dict(
            line, PriceWaterFall=[{"value": ok_wf}])}}]) == [])

    class _T:
        def __init__(self, *a, **k):
            pass

        def connect(self, *a, **k):
            return RESPONSE[0]
    RESPONSE = [resp(isSuccess=False)]
    with tempfile.TemporaryDirectory() as td:
        req = Path(td) / "r.json"
        req.write_text(json.dumps({"lines": [{"Product": "p", "ProductSellingModel": "m"}]}))
        undo = _patch_cli(hp, Transport=_T,
                          resolve_context_ids=lambda t, *ids: ("cd", "cm"))
        try:
            for extra in ([], ["--json"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK,
                                  "--request", str(req)] + extra)
                check(f"a failed action exits 1 {extra}", rc == 1, rc)
            RESPONSE[0] = wf_resp
            for extra in ([], ["--json"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK,
                                  "--request", str(req)] + extra)
                check(f"a line failed in the price waterfall exits 1 {extra}", rc == 1, rc)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK,
                              "--request", str(req), "--json"])
            check("--json: the failure goes to stderr and stdout stays one JSON document",
                  rc == 1 and "FAILED: price waterfall: line HEADLESS_LINE_1: END_DATE_MISSING"
                  in err.getvalue() and "FAILED" not in out.getvalue()
                  and json.loads(out.getvalue()) == wf_resp, err.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
            check("plain: the failure goes to stderr, the line results to stdout",
                  rc == 1 and "FAILED: price waterfall" in err.getvalue()
                  and "FAILED" not in out.getvalue() and "line 1:" in out.getvalue())
            undo_problems = _patch_cli(hp, response_problems=lambda r: ["org says\nsecond line"])
            err = io.StringIO()
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
            finally:
                undo_problems()
            failed = [x for x in err.getvalue().splitlines() if "org says" in x or "second line" in x]
            check("a reported failure with a line break prints as one FAILED line",
                  rc == 1 and failed == ["FAILED: org says\\nsecond line"], err.getvalue())
            full = [{"isSuccess": True, "outputValues": {"pricingResult": dict(
                line, PriceWaterFall=[{"value": ok_wf.replace("LINE_2", "LINE_1")}])}}]
            RESPONSE[0] = full
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
            check("a good response with a full waterfall exits 0 and prints no FAILED or WARNING",
                  rc == 0 and err.getvalue() == "" and "line 1:" in out.getvalue(), err.getvalue())
            RESPONSE[0] = resp()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK,
                              "--request", str(req), "--json"])
            check("a clean run exits 0", rc == 0, rc)
            check("a clean run with no waterfall warns on stderr only",
                  "WARNING: no readable price waterfall" in err.getvalue()
                  and "FAILED" not in err.getvalue() and "WARNING" not in out.getvalue())
            RESPONSE[0] = [{"isSuccess": False, "outputValues": {"pricingResult": line}}]
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
            check("a failed run still prints the WARNING for an uncovered waterfall",
                  "WARNING" in err.getvalue() and "FAILED" in err.getvalue(), err.getvalue())
            RESPONSE[0] = resp()
        finally:
            undo()


def test_headless_bad_request_shapes():
    """A request file of the wrong shape exits 2 with one Error line, not a traceback."""
    print("test_headless_bad_request_shapes")
    import io
    import contextlib
    import run_headless_pricing as hp

    class _T:
        def __init__(self, *a, **k):
            raise AssertionError("no org call for a bad request")
    undo = _patch_cli(hp, Transport=_T)
    try:
        with tempfile.TemporaryDirectory() as td:
            req = Path(td) / "r.json"
            cases = {
                "a list": [1], "null": None, "lines not a list": {"lines": 5},
                "a line that is not an object": {"lines": [1]}, "header not an object": {"header": 5},
                "a non-numeric term with Months": {"lines": [
                    {"SubscriptionTerm": "abc", "SubscriptionTermUnit": "Months"}]},
                "an empty object as lines": {"lines": {}},
                "an empty list as header": {"header": []},
                "a number as the unit": {"lines": [
                    {"SubscriptionTerm": 12, "SubscriptionTermUnit": 12}]},
                "a fractional term": {"lines": [
                    {"SubscriptionTerm": 1.5, "SubscriptionTermUnit": "Annual"}]},
                "a term that runs past year 9999": {"lines": [
                    {"SubscriptionTerm": 200000, "SubscriptionTermUnit": "Months"}]},
                "an infinite term": {"lines": [
                    {"SubscriptionTerm": 1e999, "SubscriptionTermUnit": "Months"}]},
                "a term too large for a float": {"lines": [
                    {"SubscriptionTerm": 10 ** 400, "SubscriptionTermUnit": "Months"}]},
                "a negative term": {"lines": [
                    {"SubscriptionTerm": -12, "SubscriptionTermUnit": "Months"}]},
                "a start in year 1 with a negative term": {"lines": [
                    {"StartDate": "0002-01-01", "SubscriptionTerm": -12,
                     "SubscriptionTermUnit": "Months"}]},
                "a list as the term": {"lines": [
                    {"SubscriptionTerm": [1], "SubscriptionTermUnit": "Annual"}]},
            }
            for name, body in cases.items():
                req.write_text(json.dumps(body))
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
                msg = err.getvalue().strip().splitlines()
                check(f"{name}: exit 2 with one Error line", rc == 2 and len(msg) == 1
                      and msg[0].startswith("Error:"), (rc, msg))
            for ok_body in ({}, {"header": None, "lines": None}, {"lines": [{"Product": "p"}]},
                            {"lines": [{"SubscriptionTerm": 2.0, "SubscriptionTermUnit": "Annual"}]}):
                req.write_text(json.dumps(ok_body))
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    try:
                        hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req)])
                    except AssertionError:
                        pass  # reached the transport: the shape was accepted
                check(f"a valid request {list(ok_body)} is not rejected",
                      "Error:" not in err.getvalue(), err.getvalue())
            req.write_text(json.dumps({"lines": [
                {"SubscriptionTerm": 1, "SubscriptionTermUnit": "Annual"}]}))
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = hp.main(["--target-org", "x", "--procedure", "P",
                                  "--pricebook", BOOK, "--request", str(req),
                              "--start-date", "not-a-date"])
            msg = err.getvalue().strip().splitlines()
            check("a bad --start-date with a term: exit 2 with one Error line",
                  rc == 2 and len(msg) == 1 and msg[0].startswith("Error:"), (rc, msg))
    finally:
        undo()


def test_headless_context_id_overrides():
    """Each explicit context id is kept; only the missing one is looked up."""
    print("test_headless_context_id_overrides")
    import run_headless_pricing as hp

    class _T:
        def __init__(self):
            self.queries = []

        def soql(self, q):
            self.queries.append(q)
            if "FROM ContextDefinition " in q:
                return [{"Id": "cdFound"}]
            return [{"Id": "cmFound", "Title": "QuoteEntitiesMapping"}]
    t = _T()
    check("both given: no lookup",
          hp.resolve_context_ids(t, "cd1", "cm1") == ("cd1", "cm1") and not t.queries)
    check("mapping given: definition looked up, mapping kept",
          hp.resolve_context_ids(_T(), None, "cm1") == ("cdFound", "cm1"))
    t = _T()
    check("definition given: its mapping looked up",
          hp.resolve_context_ids(t, "cd1") == ("cd1", "cmFound")
          and "'cd1'" in t.queries[-1] and len(t.queries) == 1)
    check("neither given: both looked up", hp.resolve_context_ids(_T()) == ("cdFound", "cmFound"))


def test_headless_fills_selling_model():
    """A line without ProductSellingModel prices to 0 with no failure, so the helper
    fills it from the org, or stops with exit 2 when it finds none or several."""
    print("test_headless_fills_selling_model")
    import io
    import contextlib
    import run_headless_pricing as hp
    import sf_rest
    from urllib.parse import quote
    from expression_sets._client import ExpressionSetClientError

    def invalid_field(q, column):
        """The error the client raises for a refused column: the formatter's text with the
        request path, and the org's reply, whose message echoes the query too."""
        body = json.dumps([{"errorCode": "INVALID_FIELD", "message": (
            f"\n{q}\n^\nERROR at Row:1:Column:40\nNo such column '{column}' on entity "
            "'PricebookEntry'. If you are attempting to use a custom field, be sure to append "
            "the '__c' after the custom field name.")}])
        return ExpressionSetClientError(
            sf_rest.failure_text("GET", f"query?q={quote(q)}", "x", ["INVALID_FIELD"], body, False),
            error_codes=["INVALID_FIELD"], body=body, returncode=1)

    def sid(prefix, tag):  # a synthetic 18-character id with a real key prefix
        return f"{prefix}SYN{tag:0>9}AAA"

    pb, pb2 = sid("01s", "BOOK1"), sid("01s", "BOOK2")
    prod_a, prod_b, prod_c = sid("01t", "PRODA"), sid("01t", "PRODB"), sid("01t", "PRODC")
    prod_d = sid("01t", "PRODD")
    annual, monthly, evergreen = sid("0jP", "TERMANN"), sid("0jP", "TERMMON"), sid("0jP", "EVERGRN")
    check("synthetic ids are 18 characters", all(len(i) == 18 for i in (pb, prod_a, annual)))

    def entry(tag, product, book, currency, model, name=None, active=True):
        row = {"Id": sid("01u", tag), "Product2Id": product, "Pricebook2Id": book,
               "CurrencyIsoCode": currency, "ProductSellingModelId": model, "IsActive": active}
        if name:
            row["ProductSellingModel"] = {"Id": model, "Name": name}
        return row

    # Product A: one active model in pb and USD (others in EUR, in pb2, inactive); B: two; C: none.
    entries = [
        entry("PBEA1", prod_a, pb, "USD", annual, "Term Annual"),
        entry("PBEA2", prod_a, pb, "EUR", evergreen, "Evergreen Monthly"),
        entry("PBEA3", prod_a, pb2, "USD", monthly, "Term Monthly"),
        entry("PBEAOFF", prod_a, pb, "USD", evergreen, "Evergreen Monthly", active=False),
        entry("PBEB1", prod_b, pb, "USD", annual, "Term Annual"),
        entry("PBEB2", prod_b, pb, "USD", monthly, "Term Monthly"),
        entry("PBECNOPSM", prod_c, pb, "USD", None),
        entry("PBEDOFF", prod_d, pb, "USD", annual, "Term Annual", active=False),
    ]

    class _T:
        multi_currency = True
        refused = None  # a column the org refuses

        def __init__(self, *a, **k):
            self.queries = []
            made.append(self)

        def soql(self, q):
            if "FROM ContextDefinition " in q:
                return [{"Id": "cd1"}]
            if "FROM ContextMapping" in q:
                return [{"Id": "cm1", "Title": "QuoteEntitiesMapping"}]
            self.queries.append(q)
            if self.refused and self.refused in q:
                raise invalid_field(q, self.refused)
            if "CurrencyIsoCode" in q and not self.multi_currency:
                raise invalid_field(q, "CurrencyIsoCode")
            rows = entries if self.multi_currency else [
                {k: v for k, v in e.items() if k != "CurrencyIsoCode"}
                for e in entries if e["CurrencyIsoCode"] == "USD"]
            # Only the selected columns come back, as from the org, so a column dropped from a SELECT shows.
            cols = [c.strip() for c in q.split("SELECT ", 1)[1].split(" FROM ", 1)[0].split(",")]

            def project(found):  # a relationship path returns only its field inside the relationship
                out = []
                for e in found:
                    row = {}
                    for c in cols:
                        rel, _, field = c.partition(".")
                        if field and isinstance(e.get(rel), dict):
                            row.setdefault(rel, {})[field] = e[rel].get(field)
                        elif not field and c in e:
                            row[c] = e[c]
                    out.append(row)
                return out
            if "FROM PricebookEntry WHERE Id IN" in q:  # SOQL matches a 15- or 18-character id
                return project([e for e in rows if f"'{e['Id'][:15]}" in q])
            if "FROM PricebookEntry" in q:  # the query's own filters, so dropping one shows
                return project([e for e in rows if f"'{e['Product2Id']}'" in q
                                and (e["IsActive"] or "IsActive = true" not in q)
                                and (e["ProductSellingModelId"] or "ProductSellingModelId != null" not in q)])
            raise AssertionError(q)

    class _Single(_T):
        multi_currency = False

    class _Unrelated(_T):  # a refused column that is not CurrencyIsoCode
        refused = "ProductSellingModel.Name"

    made = []

    def run(lines, transport=_T, header=None, args=("--pricebook", pb), items=False):
        with tempfile.TemporaryDirectory() as td:
            req = Path(td) / "r.json"
            req.write_text(json.dumps({"lines": lines} if header is None
                                      else {"header": header, "lines": lines}))
            out, err = io.StringIO(), io.StringIO()
            undo = _patch_cli(hp, Transport=transport)
            try:
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                    rc = hp.main(["--target-org", "x", "--procedure", "P", "--request", str(req),
                                  *args, "--print-request"])
            finally:
                undo()
        sent = None
        if rc == 0:
            sent = json.loads(json.loads(out.getvalue())["inputs"][0]["pricingData"])
            sent = (sent["SalesTransaction"] if items is None else
                    [x if items else x.get("ProductSellingModel")
                     for x in sent["SalesTransaction"]["SalesTransactionItem"]])
        return rc, sent, err.getvalue()

    one = _T().soql(f"SELECT Id, ProductSellingModel.Name FROM PricebookEntry WHERE Id IN "
                    f"('{sid('01u', 'PBEA1')}')")
    check("the fake returns exactly the selected columns, a relationship path only its field",
          one == [{"Id": sid("01u", "PBEA1"), "ProductSellingModel": {"Name": "Term Annual"}}], one)
    kept = sid("0jP", "KEPT")
    rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEB2")},
                         {"PricebookEntry": sid("01u", "PBEB2")[:15]},
                         {"Product": prod_a},
                         {"Product": prod_b, "ProductSellingModel": kept}])
    check("the model comes from the line's entry (15 or 18 characters), else the product's one "
          "entry in the line's book and currency; a model on the line is kept",
          rc == 0 and sent == [monthly, monthly, annual, kept], (rc, sent, err))
    rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEB2")},
                         {"PricebookEntry": sid("01u", "PBEB2"), "Product": prod_b[:15]}], items=True)
    check("a line with only an entry is sent with the entry's Product (priced 0 without it); "
          "a Product on the line is kept",
          rc == 0 and [x.get("Product") for x in sent] == [prod_b, prod_b[:15]], (rc, sent, err))
    rc, sent, err = run([{"Product": prod_a}, {"PricebookEntry": sid("01u", "PBEB2")}], _Single)
    check("a single-currency org (no PricebookEntry.CurrencyIsoCode): the product's one model "
          "in the book is found without the currency",
          rc == 0 and sent == [annual, monthly] and not err, (rc, sent, err))
    rc, sent, err = run([{"Product": sid("01t", "NONE")}], _Single)
    check("a single-currency org: the no-entry message names the book, not a currency it did not use",
          rc == 2 and f"in price book {pb}; set" in err, (rc, err))
    rc, sent, err = run([{"Product": prod_a, "CurrencyIsoCode": "US\nD"},
                         {"Product": prod_a, "CurrencyIsoCode": "US\r\nD"}])
    errs = err.strip().splitlines()
    check("a line break in an echoed value is escaped: one physical line per diagnostic",
          rc == 2 and len(errs) == 2 and "US\\nD" in errs[0] and "US\\r\\nD" in errs[1], (rc, err))
    rc, sent, err = run([{"Product": prod_a, "CurrencyIsoCode": f"US{c}D"}
                         for c in ("\u2028", "\u2029", "\x85", "\x0b")])
    errs = err.strip().splitlines()
    check("a Unicode line or paragraph separator, NEL or vertical tab in an echoed value is escaped too",
          rc == 2 and len(errs) == 4 and all(e.startswith(f"Error: Line {n}: ")
                                             for n, e in enumerate(errs, start=1)), (rc, err))
    del made[:]
    rc, sent, err = run([{"Product": prod_a}], _Unrelated)
    product_queries = [q for q in made[0].queries if "Product2Id IN" in q]
    check("an INVALID_FIELD naming another column (the echoed query names CurrencyIsoCode too): "
          "one product query, no retry without the currency, and it fails",
          rc == 1 and len(product_queries) == 1 and "CurrencyIsoCode" in product_queries[0]
          and "No such column 'ProductSellingModel.Name'" in err, (rc, made[0].queries, err))
    check("a query failure prints as one line", len(err.strip().splitlines()) == 1, err)
    del made[:]
    empty = (None, "", False, 0, [], {})
    bad = ([{"PricebookEntry": sid("01u", "PBEA1"), "Product": prod_a, "Pricebook": pb, key: v}
            for key in ("PricebookEntry", "Product", "Pricebook") for v in empty]
           + [{"Product": prod_a, "CurrencyIsoCode": v} for v in empty])
    rc, sent, err = run(bad)
    errs = err.strip().splitlines()
    keys = [k for k in ("PricebookEntry", "Product", "Pricebook", "CurrencyIsoCode") for _ in empty]
    check("a key on the line that is null, empty, false, 0, [] or {} is refused with exit 2, its line "
          "and key, before any query; only an omitted key is left out",
          rc == 2 and made and not made[0].queries and len(errs) == len(bad)
          and all(e.startswith(f"Error: Line {n}: {k} ") for n, (k, e) in enumerate(zip(keys, errs), 1)),
          (rc, err, made and made[0].queries))
    rc, sent, err = run([{"Product": prod_a}, {"Product": prod_a, "CurrencyIsoCode": "USD"}],
                        header={"CurrencyIsoCode": "EUR"})
    check("a line without its own currency takes the header's: its model is the one in that currency",
          rc == 0 and sent == [evergreen, annual], (rc, sent, err))
    rc, sent, err = run([{"Product": prod_a}, {"Product": prod_a, "Pricebook": pb}],
                        header={"Pricebook": pb2}, items=True)
    check("a line without its own price book takes the header's over --pricebook, and is sent with it",
          rc == 0 and [x["ProductSellingModel"] for x in sent] == [monthly, annual]
          and [x["Pricebook"] for x in sent] == [pb2, pb], (rc, sent, err))
    for args in ((), ("--pricebook", pb)):
        rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEA1")}], header={"Pricebook": pb2}, args=args)
        check(f"an explicit entry is compared with the header's price book, not --pricebook {args}",
              rc == 2 and f"Pricebook2Id is {pb}, the line's Pricebook {pb2}" in err, (rc, err))
    for value in (None, "", 5, {}):
        del made[:]
        rc, sent, err = run([{"Product": prod_a, "Pricebook": pb},
                             {"Product": prod_a, "ProductSellingModel": kept, "Pricebook": pb}],
                            header={"Pricebook": value}, args=())
        check(f"a header price book of {value!r} and no --pricebook: exit 2 before any query, naming "
              "--pricebook, even when every line has its own",
              rc == 2 and err.strip().splitlines() == [
                  "Error: The header has no Pricebook: set Pricebook on the header or pass --pricebook."]
              and made == [], (rc, err, [t.queries for t in made]))
    for flag, args in (("--currency", ("--pricebook", pb, "--currency", "")),
                       ("--pricebook", ("--pricebook", ""))):
        del made[:]
        rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEA2")}], args=args)
        check(f"{flag} given as an empty string: exit 2 before any query, naming {flag}",
              rc == 2 and err.strip().splitlines() == [
                  f"Error: {flag} is empty; pass a value or leave {flag} out."]
              and made == [], (rc, err, [t.queries for t in made]))
    for value in (None, "", 5, {}):
        rc, sent, err = run([{"Product": prod_a, "ProductSellingModel": kept}, {"Product": prod_a}],
                            header={"Pricebook": value, "CurrencyIsoCode": value},
                            args=("--pricebook", pb2), items=True)
        check(f"a header price book and currency of {value!r}: the lines take --pricebook and --currency",
              rc == 0 and [x["Pricebook"] for x in sent] == [pb2, pb2]
              and [x["CurrencyIsoCode"] for x in sent] == ["USD", "USD"]
              and sent[1]["ProductSellingModel"] == monthly, (rc, sent, err))
        _, body, _ = run([{"Product": prod_a, "ProductSellingModel": kept}],
                         header={"Pricebook": value, "CurrencyIsoCode": value}, args=("--pricebook", pb2),
                         items=None)
        check(f"a header price book and currency of {value!r} are sent as --pricebook and --currency",
              body and body["Pricebook"] == pb2 and body["CurrencyIsoCode"] == "USD", body)
    del made[:]
    rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEA1")}, {"Product": prod_a},
                         {"Product": prod_a, "ProductSellingModel": kept}], args=())
    check("no price book on the header or --pricebook: one Error line naming --pricebook, exit 2 "
          "before any query",
          rc == 2 and err.strip().splitlines() == [
              "Error: The header has no Pricebook: set Pricebook on the header or pass --pricebook."]
          and made == [], (rc, err, [t.queries for t in made]))
    del made[:]
    bad = [{"Product": "{ProductId}"}, {"Product": {"Id": prod_a}}, {"PricebookEntry": "01u}"},
           {"Product": prod_a, "Pricebook": pb[:15] + "extra"}, {"Product": prod_a + "\n"}]
    try:
        rc, sent, err = run(bad)
    except Exception as exc:  # noqa: BLE001 - the failure this check is for
        rc, err = f"raised {exc!r}", ""
    errs = err.strip().splitlines()
    check("an id that is not 15 or 18 letters and digits (a placeholder, an object, a brace, extra "
          "text after a book id, a line break) stops with exit 2 and its line, before any query",
          rc == 2 and made and not made[0].queries and len(errs) == 5
          and all(e.startswith(f"Error: Line {n}: ") and "is not a record id" in e
                  for n, e in enumerate(errs, start=1))
          and "Line 4: Pricebook" in errs[3], (rc, err, made and made[0].queries))
    rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEDOFF")},
                         {"PricebookEntry": sid("01u", "PBEA1"), "Product": prod_b},
                         {"PricebookEntry": sid("01u", "PBEA3")},
                         {"PricebookEntry": sid("01u", "PBEA2")},
                         {"PricebookEntry": sid("01u", "PBEA1"), "Product": prod_a[:15]}])
    errs = err.strip().splitlines()
    check("an entry that is inactive or names another product, price book or currency than the line "
          "stops with exit 2 and one Error line per line; a matching entry passes",
          rc == 2 and len(errs) == 4
          and all(e.startswith(f"Error: Line {n}: PricebookEntry ") for n, e in zip((1, 2, 3, 4), errs))
          and "inactive" in errs[0] and f"Product2Id is {prod_a}, the line's Product {prod_b}" in errs[1]
          and f"Pricebook2Id is {pb2}, the line's Pricebook {pb}" in errs[2]
          and "CurrencyIsoCode is EUR, the line's USD" in errs[3], (rc, err))
    rc, sent, err = run([{"PricebookEntry": sid("01u", "PBEA3")}], _Single)
    check("a single-currency org: an entry in another price book stops too",
          rc == 2 and err.startswith("Error: Line 1:") and "Pricebook2Id" in err
          and "CurrencyIsoCode" not in err, (rc, err))
    for name, line, words in (
            ("a product with two models", {"Product": prod_b},
             ("2 selling models", "Term Annual", "Term Monthly")),
            ("a product with no entry in the book and currency", {"Product": sid("01t", "NONE")},
             ("no active PricebookEntry",)),
            ("an entry with no model", {"PricebookEntry": sid("01u", "PBECNOPSM")},
             ("has no ProductSellingModel",)),
            ("an entry the org does not have", {"PricebookEntry": sid("01u", "MISSING")},
             ("no PricebookEntry",)),
            ("a line with neither entry nor product", {"Quantity": 1}, ("no ProductSellingModel",))):
        rc, sent, err = run([line])
        lines = err.strip().splitlines()
        check(f"{name}: exit 2 with one Error line naming the cause",
              rc == 2 and len(lines) == 1 and lines[0].startswith("Error: Line 1:")
              and all(w in lines[0] for w in words), (rc, err))


def test_overlay_group_emptied_precheck():
    """An overlay may not take the last step out of a group unless the group goes too."""
    print("test_overlay_group_emptied_precheck")
    from expression_sets._schema import validate_overlay_against_definition
    version = {"apiName": "V1", "steps": [
        {"name": "G", "stepType": "ListGroup"},
        {"name": "A", "parentStep": "G"}, {"name": "B", "parentStep": "G"}]}
    definition = {"versions": [version]}
    bad = validate_overlay_against_definition(
        {"removeSteps": [{"name": "A"}, {"name": "B"}]}, definition, "V1")
    check("removing every child of a group is refused", not bad.passed)
    ok = validate_overlay_against_definition(
        {"removeSteps": [{"name": "A"}]}, definition, "V1")
    check("removing one child is allowed", ok.passed)
    ok2 = validate_overlay_against_definition(
        {"removeSteps": [{"name": "G"}, {"name": "A"}, {"name": "B"}]}, definition, "V1")
    check("removing the group with its children is allowed", ok2.passed)


def test_preview_log_prefix():
    """A dry-run transport marks lifecycle log lines with [preview]."""
    print("test_preview_log_prefix")
    from expression_sets._lifecycle import LifecycleEngine

    class _T:
        dry_run = True
        target_org = "o"
        logger = staticmethod(lambda m, *a, **k: seen.append(m))
    seen = []
    LifecycleEngine(_T()).log("PATCHed expression set X.")
    check("a preview marks lifecycle lines", seen == ["[preview] PATCHed expression set X."], seen)


def test_import_labels_block():
    """A 'labels' block in the import file labels a clone after create and layers
    onto the target version on replace; it never reaches the Connect body."""
    print("test_import_labels_block")
    import import_expression_set as import_mod
    from expression_sets._payload import payload_labels, strip_readonly_fields
    from expression_sets._resolve import ResolveError
    check("payload_labels keeps string pairs only",
          payload_labels({"labels": {"A": "Alpha", "B": 1, "C": ""}}) == {"A": "Alpha"})
    check("labels is stripped from the Connect body",
          "labels" not in strip_readonly_fields({"apiName": "X", "labels": {"A": "a"}}))
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "clone.json"
        path.write_text(json.dumps({
            "apiName": "CLONE", "labels": {"GetPrice": "Get Price"},
            "versions": [{"apiName": "CLONE_V1", "steps": [], "variables": []}]}))
        calls = []

        def record(engine, **kw):
            calls.append((kw["version_api_name"], dict(kw["name_to_label"])))
            return {"ok": True, "changed": sorted(kw["name_to_label"]), "error": None}

        state = {"created": False}

        class _CreateEngine(_FakeEngine):
            def post_definition(self, *a, **k):
                state["created"] = True
                return {"id": "9QLn"}

        def resolve_def(*a, **k):
            if not state["created"]:
                raise ResolveError("not found")
            return "9QAn"

        undo = _patch_cli(
            import_mod, LifecycleEngine=_CreateEngine, Transport=lambda **k: None,
            resolve_definition_id=resolve_def,
            resolve_version_by_es_id=lambda *a, **k: {
                "Id": "9QMn", "ApiName": "CLONE_V1", "IsActive": True, "VersionNumber": 1},
            validate_definition=lambda *a, **k: _passing_validation(),
            restore_labels_after_clobber=record)
        try:
            rc = import_mod.main(["--target-org", "x", "--input-file", str(path),
                                  "--confirm"])
            check("create: exit 0", rc == 0, rc)
            check("create: the labels block is applied to the new version",
                  calls == [("CLONE_V1", {"GetPrice": "Get Price"})], calls)
            calls.clear()
            state["created"] = False
            rc = import_mod.main(["--target-org", "x", "--input-file", str(path),
                                  "--confirm", "--no-preserve-labels"])
            check("create --no-preserve-labels applies nothing", rc == 0 and not calls, calls)
        finally:
            undo()


def test_submit_wait_split():
    """--no-wait submits without polling reactivation; activate --wait confirms it."""
    print("test_submit_wait_split")
    import contextlib
    import io
    from expression_sets._lifecycle import LifecycleEngine
    import expression_sets._tooling as tooling_mod
    import activate_expression_set as act_mod
    import import_expression_set as import_mod

    ESV = {"Id": "9QMv", "IsActive": True, "ApiName": "X_V1"}

    def run(*, stale_read, **kw):
        """run_mutation over the fake transport; ``stale_read`` makes the version
        read inactive after it is switched back on (activation still pending)."""
        t = _PlanTransport(plans={"1Cv1": True})
        waits, logs = [], []
        engine = LifecycleEngine(t, logger=logs.append, max_wait_seconds=0,
                                 poll_interval_seconds=1)
        engine.wait_for_version_state = lambda vid, active: waits.append(active)
        engine.definition_name = lambda _id: "X_Set"

        def mutate():
            t.esv_reads_inactive = stale_read
        engine.run_mutation(es_def_id="9QAx", esv=dict(ESV), mutate=mutate,
                            activate_after=True, cascade=True, **kw)
        return t, waits, engine, logs

    t, waits, engine, logs = run(stale_read=True)
    check("default waits for deactivation and reactivation", waits == [False, True], waits)
    check("default: plans back on, nothing pending", t.plans["1Cv1"] is True
          and engine.pending_wait is None)

    t, waits, engine, logs = run(stale_read=True, wait_reactivation=False)
    check("--no-wait waits for the deactivation only", waits == [False], waits)
    check("--no-wait still reactivates the cascaded plans", t.plans["1Cv1"] is True, t.plans)
    cmd = (engine.pending_wait or {}).get("command", "")
    check("--no-wait prints the wait command (no plan ids)",
          "--expression-set X_Set --version X_V1 --wait" in cmd and "--plans" not in cmd, cmd)
    check("--no-wait logs the submit", any(m.startswith("Submitted:") for m in logs), logs)

    t, waits, engine, logs = run(stale_read=False, wait_reactivation=False)
    check("--no-wait with the version already active takes the normal path",
          waits == [False, True] and engine.pending_wait is None
          and not any("Submitted" in m for m in logs), (waits, logs))

    # confirm_or_defer: a deactivation is never deferred.
    t = _PlanTransport(plans={})
    engine = LifecycleEngine(t, logger=lambda *a, **k: None, max_wait_seconds=0)
    waits = []
    engine.wait_for_version_state = lambda vid, active: waits.append(active)
    engine.confirm_or_defer("9QAx", dict(ESV), active=False, defer=True)
    check("a deactivation waits even under --no-wait; nothing pending",
          waits == [False] and engine.pending_wait is None, waits)

    # Label hint under --no-wait reactivates; under --no-activate it keeps it off.
    seen = []

    def fake_hint(engine, **kw):
        seen.append(kw["no_activate"])
        return "<relabel command>"
    for deferred, flag in ((True, "--no-wait"), (False, "--no-activate")):
        logs = []
        eng = type("E", (), {"dry_run": False, "log": staticmethod(logs.append)})()
        undo = _patch(tooling_mod, relabel_hint=fake_hint)
        try:
            res = tooling_mod.restore_version_labels(
                eng, [("X_V1", "9QMv", {"A": "a"})], es_id="9QLx", es_def_id="9QAx",
                skip_version_id="9QMv", deferred_wait=deferred)
        finally:
            undo()
        check(f"skip hint names {flag}", res["skipped"] and flag in logs[0]
              and (deferred or "keep it inactive" in logs[0]), logs)
    check("hint reactivates under --no-wait, stays inactive under --no-activate",
          seen == [False, True], seen)

    # Import create path: --no-activate --no-wait waits for the (inactive) state.
    calls, created, looked_up = [], [], []

    def resolve_def(*a, **k):
        from expression_sets._resolve import ResolveError
        if not created:
            raise ResolveError("not found")
        looked_up.append(True)
        return "9QAn"

    class _CreateEngine(_FakeEngine):
        def post_definition(self, *a, **k):
            created.append(True)
            return {"id": "9QLn"}

        def set_version_active(self, *a, **k):
            calls.append(("set", a[1]))

        def confirm_or_defer(self, es_def_id, esv, *, active, defer, name=None):
            calls.append(("confirm", active, defer))

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "c.json"
        path.write_text(json.dumps({"apiName": "C", "versions": [
            {"apiName": "C_V1", "steps": [], "variables": []}]}))
        undo = _patch_cli(
            import_mod, LifecycleEngine=_CreateEngine, Transport=lambda **k: None,
            resolve_definition_id=resolve_def,
            resolve_version_by_es_id=lambda *a, **k: {
                "Id": "9QMn", "ApiName": "C_V1", "IsActive": True, "VersionNumber": 1},
            validate_definition=lambda *a, **k: _passing_validation())
        try:
            rc = import_mod.main(["--target-org", "x", "--input-file", str(path),
                                  "--confirm", "--no-activate", "--no-wait"])
        finally:
            undo()
    check("create --no-activate --no-wait asks for an inactive version (engine waits it)",
          rc == 0 and ("confirm", False, True) in calls and ("set", False) in calls,
          (rc, calls))
    check("create makes no definition lookup after the POST just to print a command",
          not looked_up, looked_up)
    # activate --wait: success; timeout exits 1 with the state; argparse rejections.
    def run_wait(esv_active, extra, *, found=True):
        t = _PlanTransport(plans={}, esv_active=esv_active)
        logs = []

        def make_engine(tr, **k):
            k.pop("logger", None)
            e = LifecycleEngine(tr, logger=logs.append, **k)
            e.sleep = lambda _s: None
            return e
        undo = _patch(act_mod, Transport=lambda **k: t, eprint=logs.append,
                      LifecycleEngine=make_engine,
                      resolve_expression_set_id=lambda *a, **k: "9QLx",
                      resolve_version_by_es_id=lambda *a, **k: {"Id": "9QMv",
                                                                "ApiName": "X_V1"})
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = act_mod.main(["--target-org", "x", "--expression-set", "X", "--wait",
                                   *extra])
        finally:
            undo()
        return rc, logs, out.getvalue()

    rc, logs, _ = run_wait(True, [])
    check("--wait: active version, exit 0", rc == 0, rc)
    rc, logs, _ = run_wait(False, ["--timeout", "2"])
    check("--wait timeout: exit 1 with the state reached",
          rc == 1 and any("State reached: IsActive=False" in m for m in logs), (rc, logs))
    rc, logs, out = run_wait(False, ["--timeout", "2", "--json"])
    res = json.loads(out)
    check("--wait --json failure names the version and its state",
          res.get("ok") is False and res.get("version") == "X_V1"
          and res.get("versionId") == "9QMv" and res.get("versionIsActive") is False, res)
    rc, logs, out = run_wait(True, ["--version", "Nope", "--json"])
    check("--wait: unknown version exits 1 and still prints the JSON result",
          rc == 1 and json.loads(out).get("ok") is False, (rc, out))
    for label, argv in (("--timeout with --activate", ["--activate", "--timeout", "5"]),
                        ("--confirm with --wait", ["--wait", "--confirm"]),
                        ("--no-cascade with --wait", ["--wait", "--no-cascade"])):
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                act_mod.main(["--target-org", "x", "--expression-set", "X", *argv])
            rc = 0
        except SystemExit as exc:
            rc = exc.code
        check(f"{label} is a usage error", rc == 2, (rc, err.getvalue()))


def test_command_contract():
    """Every command: its help, its org option, and exit code 2 when nothing can be done for want of `sf` or a sign-in."""
    import contextlib
    import importlib
    import io
    import subprocess
    from expression_sets import _client
    named, by_set = ["--developer-name", "S"], ["--expression-set", "S"]
    commands = {  # command: (the other options it needs, its org access)
        "list_expression_sets": ([], "reads"),
        "describe_expression_set": (named, "reads"),
        "trace_expression_set": (named, "reads"),
        "export_expression_set": (named, "reads"),
        "export_expression_set_overlay": (named + ["--step", "A"], "reads"),
        "diff_expression_set": (named, "reads"),
        "run_headless_pricing": (["--procedure", "S", "--request", "REQUEST"], "reads"),
        "activate_expression_set": (by_set + ["--activate"], "writes"),
        "apply_expression_set_overlay": (by_set + ["--overlay", "OVERLAY"], "deletes"),
        "relabel_expression_set": (by_set + ["--auto"], "writes"),
        "set_step_formula": (by_set + ["--step", "A", "--formula", "1"], "writes"),
        "delete_expression_set": (by_set, "deletes"),
        "import_expression_set": (["--input-file", "DEFINITION"], "deletes"),
    }
    files = {"REQUEST": {"header": {"Pricebook": "01sSYN000000000AAA"},
                         "lines": [{"Product": "01tSYN000000000AAA"}]}, "OVERLAY": {"removeSteps": ["A"]},
             "DEFINITION": {"apiName": "S", "name": "S", "usageType": "DefaultPricing", "versions": [
                 {"apiName": "S_V1", "rank": 1, "versionNumber": 1, "steps": []}]}}
    folder = Path(_client.__file__).parents[1]
    check("the contract test knows every command",
          set(commands) == {p.stem for p in folder.glob("[a-z]*.py")}, sorted(commands))

    def run(module, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = module.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def answer(stdout="", stderr="", code=1):
        return lambda args, **k: calls.append(args) or subprocess.CompletedProcess(["sf"], code, stdout, stderr)

    def missing(args, **k):
        try:
            raise FileNotFoundError("sf")
        except FileNotFoundError as exc:
            raise _client.ExpressionSetClientError("The 'sf' CLI was not found on PATH.") from exc

    unknown = "Error (NamedOrgNotFoundError): Parsing --target-org\n\tNo authorization information found for o."
    failures = {  # what sf does: (the stand-in, the exit code). It prints what the org answers on stdout, else nothing.
        "no sf": (missing, 2),
        "no sign-in for the org": (answer(stderr=unknown), 2),
        "a sign-in that cannot be renewed": (answer(stderr="Error (1): Unable to refresh session due to: x"), 2),
        "an org that has expired": (answer(stderr="Error (ERROR_HTTP_420): HTTP response contains html content."), 2),
        "no network": (answer(stderr="Error (1): getaddrinfo ENOTFOUND x"), 2),
        "a session that the org refuses": (answer('[{"errorCode": "INVALID_SESSION_ID", "message": "x"}]'), 2),
        "a refused query": (answer('[{"errorCode": "INVALID_FIELD", "message": "Unable to refresh session"}]'), 1),
        "an answer that is no JSON": (answer("<html>Service Unavailable</html>"), 1),
    }
    with tempfile.TemporaryDirectory() as td:
        for name, content in files.items():
            (Path(td) / name).write_text(json.dumps(content))
        for command, (options, access) in commands.items():
            module = importlib.import_module(command)
            options = [str(Path(td) / o) if o in files else o for o in options]
            calls = []
            code, out, _ = run(module, "--help")
            check(f"{command}: --help prints the whole docstring",
                  code == 0 and module.__doc__.strip() in out, code)
            check(f"{command}: says its org access and its exit codes",
                  f"\nOrg access: {access}.\n" in out and "\nExit codes: 0 " in out)
            org_options = ["--target-org"] + ["--right-org"] * (command == "diff_expression_set")
            for option in org_options:
                rest = options if option == "--target-org" else options + ["--target-org", "o"]
                for problem, orgs in (("more than once", ["o", "p"]), ("blank", [" "]), ("blank", [""])):
                    with _swapped(_client, "_run_sf", answer(stderr=unknown)):
                        code, _, err = run(module, *rest, *[a for org in orgs for a in (option, org)])
                    check(f"{command}: {option} {orgs} is refused before any call",
                          code == 2 and f"{option} is" in err and problem in err and not calls, (code, err[-200:]))
            for what, (stand_in, expected) in failures.items():
                with _swapped(_client, "_run_sf", stand_in):
                    code, _, err = run(module, *options, "--target-org", "o")
                check(f"{command}: {what} gives {expected}", code == expected and err, (code, err[-200:]))
            if access != "reads":  # 2 says that nothing was done
                sent = _client.Transport("o")
                sent.wrote = True
                with _swapped(_client, "_run_sf", missing), _swapped(module, "Transport", lambda *a, **k: sent):
                    code = run(module, *options, "--target-org", "o")[0]
                check(f"{command}: a sign-in lost after a write gives 1", code == 1, code)

    # What counts as a write that was sent.
    lost = _client.ExpressionSetClientError(unknown, returncode=1)
    from expression_sets._lifecycle import LifecycleEngine
    for dry_run, expected in ((True, 2), (False, 1)):
        t = _client.Transport("o", dry_run=dry_run, logger=lambda *a: None)
        engine = LifecycleEngine(t, logger=lambda *a, **k: None)
        # The version's state is read, then every call fails, the recovery's too.
        state = iter([answer('{"done": true, "records": [{"Id": "9QM", "IsActive": true}]}', code=0)])
        with _swapped(_client, "_run_sf", lambda args, **k: next(state, answer(stderr=unknown))(args, **k)):
            try:
                engine.run_mutation(es_def_id="9QA", esv={"Id": "9QM", "IsActive": True, "Rank": 1},
                                    mutate=_raiser(lost), activate_after=True, cascade=False)
                error = None
            except Exception as exc:
                error = exc
        check(f"a {'preview' if dry_run else 'run'} whose sign-in is lost midway gives {expected}",
              "recovery also failed" in str(error) and _client.exit_code(error, t) == expected, repr(error))
    for method in ("POST", "PATCH", "DELETE"):
        for call in ("connect", "sobject"):
            for dry_run, code in ((False, 1), (True, 2)):
                t = _client.Transport("o", dry_run=dry_run, logger=lambda *a: None)
                with _swapped(_client, "_run_sf", answer(code=0)):
                    t.get("x")
                    t.connect("GET", "x")
                    before = _client.exit_code(lost, t)
                    getattr(t, call)(method, "x", body={})
                check(f"{call} {method} {'previewed' if dry_run else 'sent'}, then a lost sign-in gives {code}",
                      before == 2 and _client.exit_code(lost, t) == code, before)

    import diff_expression_set as diff
    code, _, err = run(diff, "--left-file", "/no/such/file", "--right-file", "/no/such/file")
    check("diff: a file that cannot be read gives 2", code == 2 and "No such file" in err, (code, err))
    with tempfile.TemporaryDirectory() as td:
        for content, expected, says in (({}, 2, "holds no version"), ({"versions": [{}, {}]}, 1, "has 2 versions")):
            side = Path(td) / "side.json"
            side.write_text(json.dumps(content))
            code, _, err = run(diff, "--left-file", str(side), "--right-file", str(side))
            check(f"diff: a file that {says} gives {expected}", code == expected and says in err, (code, err))
        array = Path(td) / "array.json"
        array.write_text("[1]")
        for command, options in (("apply_expression_set_overlay", by_set + ["--overlay", str(array)]),
                                 ("import_expression_set", ["--input-file", str(array)]),
                                 ("relabel_expression_set", by_set + ["--labels-file", td]),
                                 ("relabel_expression_set", by_set + ["--from-metadata", td])):
            code, _, err = run(importlib.import_module(command), *options, "--target-org", "o")
            check(f"{command}: a file it cannot use gives 2 ({options[-2]})", code == 2 and "Error: " in err, (code, err))

    import list_expression_sets as lister
    refused = _client.ExpressionSetClientError("x", error_codes=["INVALID_FIELD"], body="[]", returncode=1)
    with _swapped(lister, "list_expression_sets", lambda **k: [{"id": "9QL", "developerName": "S"}]):
        for exc, expected in ((refused, 1), (lost, 2)):
            with _swapped(lister, "list_versions", _raiser(exc)):
                code, out, err = run(lister, "--target-org", "o", "--versions", "--json")
            check(f"list: versions that cannot be read give {expected}, not an empty list",
                  code == expected and not out and "versions of S" in err, (code, out, err))
        rows = [{"VersionNumber": 2, "ApiName": "S_V2", "IsActive": True}, {"VersionNumber": 1, "ApiName": "S_V1"}]
        with _swapped(lister, "list_versions", lambda *a, **k: rows):
            code, out, _ = run(lister, "--target-org", "o", "--versions")
        check("list --versions prints each version", code == 0 and "v2: S_V2 [ACTIVE]\n        v1: S_V1\n" in out, out)

    import activate_expression_set as activate
    with _swapped(_client, "_run_sf", missing):
        code = run(activate, "--target-org", "o", *by_set, "--wait")[0]
    check("activate --wait: no sf gives 2", code == 2, code)

    import export_expression_set as export
    with _swapped(export, "fetch_definition", lambda *a: {"apiName": "S"}), \
            _swapped(export, "resolve_expression_set_id", lambda *a, **k: "9QL"), \
            _swapped(export, "resolve_definition_id", _raiser(lost)):
        code = run(export, "--target-org", "o", *named, "--with-labels")[0]
    check("export: a sign-in lost before the labels gives 2", code == 2, code)

    from expression_sets import _tooling
    import describe_expression_set, trace_expression_set
    graph = SimpleNamespace(version_api_name="S_V1", version_number=1)
    for module, version, none in ((describe_expression_set, {"apiName": "S_V1"}, None), (trace_expression_set, graph, {})):
        with _swapped(module, "resolve_definition_id_by_es_id", _raiser(lost)), contextlib.redirect_stderr(io.StringIO()) as err:
            labels = module._fetch_labels(version, "9QL", "o", "68.0")
        check(f"{module.__name__}: labels that cannot be read are a warning",
              labels == none and "could not read Tooling labels" in err.getvalue(), err.getvalue())

    block = {"apiName": "S_V1", "enabled": True, "steps": [{"name": "A", "sequenceNumber": 1}]}
    unlabeled = {"steps": [{"name": "A"}]}
    with _swapped(describe_expression_set, "fetch_definition", lambda *a: {"apiName": "S", "versions": [block]}), \
            _swapped(describe_expression_set, "resolve_target_row",
                     lambda *a, **k: {"ApiName": "S_V1", "VersionNumber": 1}):
        for what, read, count in (("cannot be read", _raiser(refused), None),
                                  ("are missing", lambda *a, **k: _tooling.step_labels(unlabeled), 1)):
            with _swapped(describe_expression_set, "resolve_definition_id_by_es_id", lambda *a, **k: "9QA"), \
                    _swapped(describe_expression_set, "resolve_esdv", lambda *a, **k: {"Id": "9QB"}), \
                    _swapped(describe_expression_set, "fetch_metadata", read), \
                    _swapped(describe_expression_set, "step_labels", lambda metadata: metadata):
                options = ("--target-org", "o", "--expression-set-id", "9QL", "--labels")
                code, out, _ = run(describe_expression_set, *options)
                found = json.loads(run(describe_expression_set, *options, "--json")[1])
            check(f"describe: labels that {what} are {'no' if count is None else 'a'} drift",
                  code == 0 and ("relabel_expression_set.py" in out) is bool(count) and ("no label" in out) is bool(count)
                  and found["labelDriftCount"] == count and found["steps"][0]["labelDrift"] is (count and True),
                  (code, out, found))


def _raiser(exc):
    def fail(*a, **k):
        raise exc
    return fail


@contextmanager
def _swapped(module, name, value):
    undo = _patch(module, **{name: value})
    try:
        yield
    finally:
        undo()


def main():
    for fn in (test_graph, test_payload, test_overlay, test_tooling,
               test_label_preservation, test_failed_mutation_keeps_plans_online,
               test_cli_restore_boundary,
               test_export_overlay_with_labels, test_build_overlay, test_mermaid,
               test_read_tools_default_to_the_executing_version,
               test_version_selection_never_takes_the_first,
               test_overlay_content_verification, test_empty_description_reads_back_null,
               test_shipped_fixtures, test_client_auth_hint,
               test_import_guards, test_set_step_formula, test_null_rank_guard,
               test_overlay_multi_version, test_row_lock_retry,
               test_printed_commands_name_the_scripts_real_place,
               test_headless_pricing_inputs, test_headless_response_failures,
               test_headless_bad_request_shapes,
               test_headless_context_id_overrides,
               test_headless_fills_selling_model,
               test_overlay_group_emptied_precheck,
               test_preview_log_prefix, test_import_labels_block,
               test_submit_wait_split, test_command_contract):
        fn()
    return harness.finish()


if __name__ == "__main__":
    raise SystemExit(main())
