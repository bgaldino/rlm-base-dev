"""
Schema validation for BRE Expression Set definitions and overlays.

The one validator: the toolkit's commands, the Connect tasks
(``tasks/rlm_expression_set_connect.py``), the deploy task
(``tasks/rlm_deploy_expression_sets.py``) and ``scripts/ai/validate_expression_set.py``
all import it. Pure functions, standard library only. Catches malformed payloads
*before* they reach the org, where the Connect PATCH/POST handler can swallow real
errors into opaque gacks.

Two entry points:
  * ``validate_definition(defn)``  — a full ExpressionSet definition (the shape
    produced by ``export_expression_set`` and consumed by ``import``).
  * ``validate_overlay(overlay)``  — a declarative overlay
    (``addSteps``/``removeSteps``/``updateSteps``/``reorderSteps``/
    ``addVariables``/``removeVariables``) consumed by
    ``apply_expression_set_overlay``.

The enums and field sets below were captured from a live v67.0 export of
``RLM_Price_Distribution_Procedure`` plus POST/Tooling validation messages — see
``docs/references/expression-set-connect-api-reference.md`` for provenance.

No CumulusCI or org imports here on purpose: this module is unit-testable and
reusable from a plain ``python`` invocation.
"""
import re
import html
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set

from . import _overlay  # the module, not a name of it: the two import each other


# ----------------------------------------------------------------------
# Verified schema constants (v67.0 / Release 262)
#
# Enums below are sourced from the generated Connect API OpenAPI spec (the
# closest published spec to v67.0) and cross-checked against live GET exports
# of RLM_DefaultPricingProcedure (92 steps) and RLM_Price_Distribution_Procedure
# (11 steps). The GET output step
# shape matches the INPUT ExpressionSetVersionStepRepresentation exactly
# (flat steps[] with parentStep-by-name; no id/uniqueIdentifier on steps).
# ----------------------------------------------------------------------

# ExpressionSetUsageTypeEnumRepresentation (Revenue Cloud subset documented in
# the expression-sets skill). Unknown values warn (forward-compat) rather than error.
USAGE_TYPES = {
    "DefaultPricing",          # PricingProcedure
    "PricingDiscovery",        # DiscoveryProcedure
    "DefaultRating",           # RatingProcedure
    "RatingDiscovery",         # RatingDiscoveryProcedure
    "ProductQualification",    # QualificationProcedure
    "Constraint",              # Constraint (CML-based, not step graph)
    "Bre",                     # Generic BRE
    "PricingDiscoveryAction",  # Discovery actions
}

# usageTypes under which AssignmentElement steps are permitted.
ASSIGNMENT_USAGE_TYPES = {"DefaultPricing", "PricingDiscovery"}

# ExpsSetStepTypeEnumRepresentation — complete (9 values, OAS-confirmed).
STEP_TYPES = {
    "AdvancedCondition",
    "AdvancedListFilter",
    "Branch",
    "BusinessKnowledgeModel",
    "Condition",
    "DefaultPath",
    "ListFilter",
    "ListGroup",
    "SubExpression",
}

# BusinessKnowledgeModelEnumRepresentation has ~130 values and grows per
# release, so actionType is validated as a WARNING (unknown → warn, not error).
# This is a representative subset of the ones relevant to pricing for log
# context only; it is intentionally NOT exhaustive.
KNOWN_ACTION_TYPES = {
    "AssignmentElement",
    "PricingSettings",
    "DiscountDistributionService",
    "BreakdownLineMapping",
    "ListPrice",
    "DerivedPricing",
    "PriceRevision",
    "Proration",
    "ManualDiscount",
    "VolumeDiscount",
    "VolumeTierDiscount",
    "AttributeDiscount",
    "BundleDiscount",
    "FormulaBasedPricing",
    "SubscriptionPricing",
    "GroupingAndAggregatePricing",
    "RoundingValues",
    "StopPricing",
    "MinimumPrice",
    "PriceGuidance",
    "PriceAdjustmentMatrix",
    "PricingPropagation",
    "CommercePricing",
    "GetOutputsFromDecisionMatrix",
    "GetOutputsFromDecisionTable",
}

# ExpsSetCustomElementParameterTypeEnumRepresentation — complete (5 values).
PARAM_TYPES = {"Formula", "Literal", "Lookup", "Parameter", "PickList"}

# ExpsSetVariableDataTypeEnumRepresentation — complete (14 values, OAS-confirmed).
VARIABLE_DATA_TYPES = {
    "ActionOutput",
    "Boolean",
    "Context",
    "ContextNode",
    "Currency",
    "Date",
    "DateTime",
    "DecisionMatrix",
    "DecisionTable",
    "Numeric",
    "Percent",
    "Sobject",
    "SubExpression",
    "Text",
}

# ExpsSetVariableTypeEnumRepresentation — variable `type` (5 values).
VARIABLE_TYPES = {"Constant", "Formula", "LocalListVariable", "LocalNode", "Variable"}

# ExpressionSetInterfaceSourceTypeEnumRepresentation (11 values).
INTERFACE_SOURCE_TYPES = {
    "Constraint",
    "DiscoveryProcedure",
    "EventOrchestration",
    "GpaCalculationProcedure",
    "IntelligentDecisionStudio",
    "ItServiceManagement",
    "PricingProcedure",
    "QualificationProcedure",
    "RatingDiscoveryProcedure",
    "RatingProcedure",
    "Sample",
}

# ExpsSetResourceInitializationTypeEnumRepresentation (2 values).
RESOURCE_INIT_TYPES = {"Default", "Off"}

# Fields the Connect *output* (GET) emits that are output-only. Their presence on
# an input payload is tolerated by PATCH (full-graph replace) but is worth a
# warning so authors do not hand-maintain them.
OUTPUT_ONLY_TOP_LEVEL = {"id", "error"}

# Required keys per nesting level.
REQUIRED_TOP_LEVEL = {"apiName", "name", "usageType", "versions"}
REQUIRED_VERSION = {"versionNumber", "rank", "steps"}
REQUIRED_STEP = {"name", "sequenceNumber", "stepType"}
REQUIRED_PARAM = {"name", "type"}
REQUIRED_VARIABLE = {"name", "dataType"}

# Overlay operation keys.
OVERLAY_OPS = {
    "addSteps",
    "removeSteps",
    "updateSteps",
    "reorderSteps",
    "addVariables",
    "removeVariables",
}

# HTML/XML entities the Connect GET serializer emits inside JSON string leaves
# (customElement.parameters[].value, advancedCondition.criteria[].value, formula
# text). Their presence in a payload about to be sent to Connect means it is raw
# GET output that must be HTML-unescaped first (see
# ExpressionSetConnectBase._normalize_html_entities) — otherwise the engine's
# value parser rejects the literal `&quot;`/`&#39;`. Warn so this is caught
# early rather than as an opaque server gack.
_HTML_ENTITY_RE = re.compile(r"&(?:quot|amp|lt|gt|apos|#\d+|#x[0-9a-fA-F]+);")

# Identifier tokenizer for Formula param values and externalDependencies entries.
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _contains_html_entities(value) -> bool:
    return isinstance(value, str) and bool(_HTML_ENTITY_RE.search(value))


class Severity(Enum):
    ERROR = "Error"
    WARNING = "Warning"


@dataclass
class Issue:
    severity: Severity
    location: str
    message: str
    code: Optional[str] = None


@dataclass
class ValidationResult:
    passed: bool = True
    issues: List[Issue] = field(default_factory=list)

    def error(self, location: str, message: str) -> None:
        self.issues.append(Issue(Severity.ERROR, location, message))
        self.passed = False

    def warn(self, location: str, message: str, *, code: Optional[str] = None) -> None:
        self.issues.append(Issue(Severity.WARNING, location, message, code))

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    def merge(self, other: "ValidationResult") -> None:
        self.issues.extend(other.issues)
        if not other.passed:
            self.passed = False

    def format_report(self) -> str:
        if not self.issues:
            return "OK — no issues."
        lines = []
        for issue in self.issues:
            lines.append(f"[{issue.severity.value}] {issue.location}: {issue.message}")
        lines.append(
            f"\n{len(self.errors)} error(s), {len(self.warnings)} warning(s)."
        )
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Shapes: what each field has to be, so that no check meets a value it cannot read
# ----------------------------------------------------------------------

# An object by its keys, ``[shape]`` a list, a type a plain value. Keys not named here are free.
_NAMED = {"name": str}
_CONDITION_SHAPE = {"criteria": [{"sourceFieldName": str}]}
_STEP_SHAPE = {
    "name": str, "stepType": str, "actionType": str, "parentStep": str, "sequenceNumber": int,
    "customElement": {"parameters": [{"name": str, "type": str}]},
    "advancedCondition": _CONDITION_SHAPE,
    "placement": {"afterStep": str, "beforeStep": str, "sequenceNumber": int},
}
_VARIABLE_SHAPE = {"name": str, "dataType": str, "type": str}
_DEFINITION_SHAPE = {
    "usageType": str, "interfaceSourceType": str, "resourceInitializationType": str,
    "versions": [{"apiName": str, "steps": [_STEP_SHAPE], "variables": [_VARIABLE_SHAPE]}],
}
_OVERLAY_SHAPE = {
    "usageType": str,
    "addSteps": [_STEP_SHAPE], "removeSteps": [_NAMED], "updateSteps": [_STEP_SHAPE],
    "reorderSteps": [_NAMED],
    "addVariables": [_VARIABLE_SHAPE], "removeVariables": [_NAMED],
}
# Lists that may be null: a step without a condition, as the Connect GET can return it.
_NULLABLE_LISTS = {"criteria"}


def _shaped(value, shape, result: ValidationResult, location: str = "", key: str = ""):
    """A copy of ``value`` in which every part has its ``shape``.

    A part of another kind is an error that names the place, and is empty in the copy: ``[]``
    for a list, ``None`` for anything else. Null is reported only for a list. A list item
    that is no object stays as it is: the checks report those, each with its own words.
    """
    problem = None
    if isinstance(shape, list):
        if isinstance(value, list):
            return [_shaped(item, shape[0], result, f"{location}[{i}]") if isinstance(item, dict) else item
                    for i, item in enumerate(value)]
        if value is not None or key not in _NULLABLE_LISTS:
            problem = "must be a list."
        value = []
    elif isinstance(shape, dict):
        if isinstance(value, dict):
            prefix = f"{location}." if location else ""
            return {k: _shaped(v, shape[k], result, f"{prefix}{k}", k) if k in shape else v
                    for k, v in value.items()}
        problem = "must be an object."
    elif not isinstance(value, shape) or isinstance(value, bool):
        problem = "must be an integer." if shape is int else "must be a string."
    if problem and (value is not None or isinstance(shape, list)):
        result.error(location, problem)
    return [] if isinstance(shape, list) else (value if problem is None else None)


# ----------------------------------------------------------------------
# Shared step/param/variable checks (used by both definition and overlay)
# ----------------------------------------------------------------------


def _validate_params(
    params: list, location: str, result: ValidationResult
) -> None:
    """Validate a customElement.parameters list.

    Catches duplicate parameter names within a single element — the defect in
    the original map_line_item.json (two ``sectionJsonString9`` entries), which
    silently drops a section mapping.
    """
    seen: Set[str] = set()
    for i, param in enumerate(params):
        ploc = f"{location}.parameters[{i}]"
        if not isinstance(param, dict):
            result.error(ploc, "parameter must be an object.")
            continue
        missing = REQUIRED_PARAM - param.keys()
        if missing:
            result.error(ploc, f"missing required key(s): {sorted(missing)}.")
        ptype = param.get("type")
        if ptype is not None and ptype not in PARAM_TYPES:
            result.error(
                ploc,
                f"invalid param type '{ptype}'. Valid: {sorted(PARAM_TYPES)}.",
            )
        name = param.get("name")
        if name is not None:
            if name in seen:
                result.error(
                    ploc,
                    f"duplicate parameter name '{name}' within the same "
                    "customElement (later value overwrites the earlier — likely "
                    "a copy/paste numbering bug).",
                )
            seen.add(name)
        if _contains_html_entities(param.get("value")):
            result.warn(
                ploc,
                "parameter value contains HTML entities (e.g. &quot;/&#39;) — "
                "this is raw Connect GET output. It must be HTML-unescaped before "
                "PATCH/POST or the engine's value parser rejects it (\"Syntax "
                "error. Found '&'\"). The import/overlay tasks do this "
                "automatically unless normalize_html_entities:false.",
                code="html_entities",
            )


def _validate_step(
    step: dict,
    location: str,
    result: ValidationResult,
    usage_type: Optional[str] = None,
    require_sequence: bool = True,
) -> None:
    if not isinstance(step, dict):
        result.error(location, "step must be an object.")
        return
    # Overlay-added steps may omit sequenceNumber: the apply task derives it
    # from the step's `placement`. In a full definition it is required.
    required = REQUIRED_STEP if require_sequence else (REQUIRED_STEP - {"sequenceNumber"})
    missing = required - step.keys()
    if missing:
        result.error(location, f"missing required key(s): {sorted(missing)}.")

    step_type = step.get("stepType")
    if step_type is not None and step_type not in STEP_TYPES:
        result.error(
            location,
            f"invalid stepType '{step_type}'. Valid: {sorted(STEP_TYPES)}.",
        )

    action_type = step.get("actionType")
    if action_type is not None and action_type not in KNOWN_ACTION_TYPES:
        result.warn(
            location,
            f"actionType '{action_type}' is not in the pricing-relevant subset "
            "this validator tracks. The full BusinessKnowledgeModel enum has "
            "~130 values and grows per release, so this is informational only — "
            "not necessarily invalid.",
        )
    if action_type == "AssignmentElement" and usage_type is not None:
        if usage_type not in ASSIGNMENT_USAGE_TYPES:
            result.error(
                location,
                f"actionType 'AssignmentElement' is only available under "
                f"usageType {sorted(ASSIGNMENT_USAGE_TYPES)}, not '{usage_type}'.",
            )

    ce = step.get("customElement")
    if ce is not None:
        _validate_params(ce.get("parameters", []), f"{location}.customElement", result)

    # Warn on HTML entities in expression-bearing fields (raw GET output). These
    # complement the customElement.parameters[].value check above; the engine
    # rejects literal &quot;/&#39; unless they are unescaped before PATCH/POST.
    for fld in ("formula", "conditionExpression", "assignment", "subExpression"):
        if _contains_html_entities(step.get(fld)):
            result.warn(
                f"{location}.{fld}",
                "contains HTML entities (raw GET output); HTML-unescape before "
                "PATCH/POST (handled by the import/overlay tasks unless "
                "normalize_html_entities:false).",
                code="html_entities",
            )
    adv = step.get("advancedCondition")
    if isinstance(adv, dict):
        for ci, crit in enumerate(adv.get("criteria", [])):
            if isinstance(crit, dict) and _contains_html_entities(crit.get("value")):
                result.warn(
                    f"{location}.advancedCondition.criteria[{ci}].value",
                    "contains HTML entities (raw GET output); HTML-unescape "
                    "before PATCH/POST (handled by the import/overlay tasks "
                    "unless normalize_html_entities:false).",
                    code="html_entities",
                )


def _validate_variable(var: dict, location: str, result: ValidationResult) -> None:
    if not isinstance(var, dict):
        result.error(location, "variable must be an object.")
        return
    missing = REQUIRED_VARIABLE - var.keys()
    if missing:
        result.error(location, f"missing required key(s): {sorted(missing)}.")
    data_type = var.get("dataType")
    if data_type is not None and data_type not in VARIABLE_DATA_TYPES:
        result.error(
            location,
            f"invalid variable dataType '{data_type}'. Valid: "
            f"{sorted(VARIABLE_DATA_TYPES)} (NOT Number/Decimal/Double).",
        )
    var_type = var.get("type")
    if var_type is not None and var_type not in VARIABLE_TYPES:
        result.error(
            location,
            f"invalid variable type '{var_type}'. Valid: {sorted(VARIABLE_TYPES)}.",
        )


def _validate_sequence_numbers(
    steps: list, location: str, result: ValidationResult
) -> None:
    """Check top-level step sequenceNumbers are present, unique, contiguous.

    sequenceNumber is scoped PER PARENT: child steps (with a non-null
    parentStep) restart at 1 under each parent. We validate the top-level scope
    (parentStep is None) and each parent's child scope independently.
    """
    by_scope: Dict[Optional[str], List[int]] = {}
    for step in steps:
        if not isinstance(step, dict):
            continue
        scope = step.get("parentStep")
        seq = step.get("sequenceNumber")
        by_scope.setdefault(scope, [])
        if isinstance(seq, int):
            by_scope[scope].append(seq)

    for scope, seqs in by_scope.items():
        scope_label = "top-level" if scope is None else f"children of '{scope}'"
        dupes = {s for s in seqs if seqs.count(s) > 1}
        if dupes:
            result.error(
                location,
                f"duplicate sequenceNumber(s) {sorted(dupes)} among {scope_label} "
                "steps (sequenceNumber must be unique within a parent scope).",
            )
        if seqs:
            expected = set(range(1, len(seqs) + 1))
            actual = set(seqs)
            if actual != expected:
                missing = sorted(expected - actual)
                extra = sorted(actual - expected)
                result.warn(
                    location,
                    f"{scope_label} sequenceNumbers are not contiguous 1..N "
                    f"(missing {missing}, unexpected {extra}). Renumber the "
                    "steps: on 264 the org refused an apply that left a gap in the "
                    "top-level numbers (\"The number N is missing from the sequence\").",
                )


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------


def detect_kind(data) -> str:
    """Return 'overlay' or 'definition' for an arbitrary parsed JSON payload.

    A dict carrying any OVERLAY_OPS key is an overlay; one with a ``versions``
    array is a definition; anything else defaults to overlay (the more common
    author-facing shape).
    """
    if isinstance(data, dict) and data.keys() & OVERLAY_OPS:
        return "overlay"
    if isinstance(data, dict) and "versions" in data:
        return "definition"
    return "overlay"


def validate_definition(defn: dict) -> ValidationResult:
    """Validate a full ExpressionSet definition (export/import shape)."""
    result = ValidationResult()
    if not isinstance(defn, dict):
        result.error("(root)", "definition must be a JSON object.")
        return result
    defn = _shaped(defn, _DEFINITION_SHAPE, result)

    missing = REQUIRED_TOP_LEVEL - defn.keys()
    if missing:
        result.error("(root)", f"missing required key(s): {sorted(missing)}.")

    usage_type = defn.get("usageType")
    if usage_type is not None and usage_type not in USAGE_TYPES:
        result.warn(
            "(root)",
            f"unrecognized usageType '{usage_type}' (known: {sorted(USAGE_TYPES)}).",
        )

    interface_source = defn.get("interfaceSourceType")
    if interface_source is not None and interface_source not in INTERFACE_SOURCE_TYPES:
        result.error(
            "(root)",
            f"invalid interfaceSourceType '{interface_source}'. Valid: "
            f"{sorted(INTERFACE_SOURCE_TYPES)}.",
        )

    resource_init = defn.get("resourceInitializationType")
    if resource_init is not None and resource_init not in RESOURCE_INIT_TYPES:
        result.error(
            "(root)",
            f"invalid resourceInitializationType '{resource_init}'. Valid: "
            f"{sorted(RESOURCE_INIT_TYPES)}.",
        )

    # Output-only fields (emitted by the Connect GET) are tolerated by a PATCH
    # full-graph replace but should not be hand-maintained on an input payload —
    # warn so authors don't carry them by hand (mirrors the version-level 'id'
    # warning below).
    present_output_only = OUTPUT_ONLY_TOP_LEVEL & defn.keys()
    if present_output_only:
        result.warn(
            "(root)",
            f"output-only field(s) {sorted(present_output_only)} present — these are "
            "emitted by the Connect GET output and don't need to be hand-maintained on "
            "an input payload (tolerated by a PATCH full-graph replace; the import task "
            "doesn't require them).",
            code="output_only_fields",
        )

    versions = defn.get("versions")
    if not versions:
        result.error("(root).versions", "must be a non-empty list.")
        return result

    for vi, version in enumerate(versions):
        vloc = f"versions[{vi}]"
        if not isinstance(version, dict):
            result.error(vloc, "version must be an object.")
            continue
        vmissing = REQUIRED_VERSION - version.keys()
        if vmissing:
            result.error(vloc, f"missing required key(s): {sorted(vmissing)}.")

        # The version-level `id` is output-only on a POST-create (a source-org
        # 9QM the server rejects/mis-binds) but required for a PATCH-replace
        # (matches the version in place). The import task strips it on create;
        # warn so a hand-authored create payload is not surprised by it.
        if version.get("id"):
            result.warn(
                vloc,
                "version carries an 'id' — required for a Connect PATCH-replace "
                "but must be omitted on a POST-create (the import task strips it "
                "automatically when creating a new expression set).",
                code="version_id",
            )

        steps = version.get("steps", [])
        step_names = {
            s.get("name") for s in steps if isinstance(s, dict) and s.get("name")
        }
        for si, step in enumerate(steps):
            _validate_step(step, f"{vloc}.steps[{si}]", result, usage_type)
            # parentStep must resolve to a real step.
            if isinstance(step, dict):
                parent = step.get("parentStep")
                if parent is not None and parent not in step_names:
                    result.error(
                        f"{vloc}.steps[{si}]",
                        f"parentStep '{parent}' does not match any step name.",
                    )

        _validate_sequence_numbers(steps, f"{vloc}.steps", result)

        # Pricing procedures must start with a PricingSettings step.
        if usage_type in ASSIGNMENT_USAGE_TYPES:
            top_level = sorted(
                (s for s in steps if isinstance(s, dict) and s.get("parentStep") is None),
                key=lambda s: s.get("sequenceNumber") or 0,
            )
            if top_level and top_level[0].get("actionType") != "PricingSettings":
                result.error(
                    f"{vloc}.steps",
                    "a pricing procedure must start with a PricingSettings step "
                    f"(first step is '{top_level[0].get('name')}' with actionType "
                    f"'{top_level[0].get('actionType')}').",
                )

        seen_var_names: Set[str] = set()
        for vri, var in enumerate(version.get("variables", [])):
            _validate_variable(var, f"{vloc}.variables[{vri}]", result)
            if isinstance(var, dict):
                name = var.get("name")
                if name and name in seen_var_names:
                    result.error(
                        f"{vloc}.variables[{vri}]",
                        f"duplicate variable name '{name}'.",
                    )
                if name:
                    seen_var_names.add(name)

    return result


def validate_overlay(overlay: dict, *, target_known: bool = False) -> ValidationResult:
    """Validate a declarative overlay payload.

    ``target_known``: the caller judges the groups on the target version itself, so leave out
    the warning about an added group that looks incomplete.
    """
    result = ValidationResult()
    if not isinstance(overlay, dict):
        result.error("(root)", "overlay must be a JSON object.")
        return result
    overlay = _shaped(overlay, _OVERLAY_SHAPE, result)

    present_ops = overlay.keys() & OVERLAY_OPS
    if not present_ops:
        result.warn(
            "(root)",
            f"overlay has no operation keys ({sorted(OVERLAY_OPS)}) — it is a no-op.",
        )

    # Determine usageType context if the overlay declares it (optional).
    usage_type = overlay.get("usageType")

    add_steps = overlay.get("addSteps", [])
    added_names: Set[str] = set()
    for i, step in enumerate(add_steps):
        loc = f"addSteps[{i}]"
        _validate_step(step, loc, result, usage_type, require_sequence=False)
        if isinstance(step, dict):
            name = step.get("name")
            if name in added_names:
                result.error(loc, f"duplicate added step name '{name}'.")
            added_names.add(name)
            placement = step.get("placement")
            if placement is not None:
                keys = placement.keys() & {"afterStep", "beforeStep", "sequenceNumber"}
                if len(keys) > 1:
                    result.error(
                        f"{loc}.placement",
                        f"specify only one of afterStep/beforeStep/sequenceNumber "
                        f"(found {sorted(keys)}).",
                    )

    for op in ("removeSteps", "updateSteps", "reorderSteps"):
        for i, item in enumerate(overlay.get(op, [])):
            if not isinstance(item, dict) or not item.get("name"):
                result.error(f"{op}[{i}]", "must be an object with a 'name'.")
            if op == "reorderSteps" and isinstance(item, dict):
                if not isinstance(item.get("sequenceNumber"), int) or isinstance(item["sequenceNumber"], bool):
                    result.error(
                        f"{op}[{i}]",
                        "reorderSteps entry requires an integer sequenceNumber.",
                    )
            if op == "updateSteps" and isinstance(item, dict) and "placement" in item:
                result.error(
                    f"{op}[{i}].placement",
                    "updateSteps cannot use placement; use reorderSteps.",
                )

    added_var_names: Set[str] = set()
    # The variables the added steps write. The platform makes a step's output variable
    # from its `section-N-output` / `formula-section-N-output` param, so an overlay that
    # declares the same name is refused.
    step_produced: Set[str] = set()
    for st in add_steps:
        step_produced |= _step_all_refs(st)[1]
    for i, var in enumerate(overlay.get("addVariables", [])):
        _validate_variable(var, f"addVariables[{i}]", result)
        if isinstance(var, dict):
            name = var.get("name")
            if name and name in added_var_names:
                result.error(
                    f"addVariables[{i}]",
                    f"duplicate added variable name '{name}'.",
                )
            if name and name in step_produced:
                result.error(
                    f"addVariables[{i}]",
                    f"variable '{name}' is already produced as a step output "
                    f"by an addSteps entry (via its section output param). A step "
                    f"writes to a context tag, or its output is made by the platform, "
                    f"so the platform refuses the declaration (for a context tag: \"A "
                    f"context variable with the name {name} already exists\"). "
                    f"addVariables is for input Constants only.",
                )
            if name:
                added_var_names.add(name)

    for i, entry in enumerate(overlay.get("removeVariables", [])):
        if isinstance(entry, str):
            if not entry:
                result.error(
                    f"removeVariables[{i}]", "variable name must be non-empty."
                )
        elif isinstance(entry, dict):
            if not entry.get("name"):
                result.error(
                    f"removeVariables[{i}]",
                    "object entry requires a non-empty 'name'.",
                )
        else:
            result.error(
                f"removeVariables[{i}]",
                "must be a string name or an object with a 'name'.",
            )

    if not target_known:
        _warn_incomplete_added_groups(overlay, result)
    _validate_external_dependencies(overlay.get("externalDependencies"), result)
    _warn_undeclared_external_dependencies(overlay, result)
    _validate_labels_block(overlay.get("labels"), result)
    _validate_step_labels(overlay, result)

    return result


def _validate_labels_block(labels, result: "ValidationResult") -> None:
    """Validate the optional top-level ``labels`` block: a ``{name: label}`` map.

    Readable step labels the overlay ships for the post-PATCH Tooling relabel
    (Connect has no label field). Both keys and values must be strings; anything
    else is an error so a malformed labels block fails the overlay rather than
    silently dropping a label.
    """
    if labels is None:
        return
    if not isinstance(labels, dict):
        result.error("labels", "must be an object of {step name: label}.")
        return
    bad = sorted(
        k for k, v in labels.items()
        if not isinstance(k, str) or not isinstance(v, str)
    )
    if bad:
        result.error(
            "labels",
            f"every entry must be a string name → string label; bad entr(ies): {bad}.",
        )


def _validate_step_labels(overlay: dict, result: "ValidationResult") -> None:
    """Validate the optional per-step ``label`` on ``addSteps``/``updateSteps``.

    Like the ``labels`` block, a per-step label is overlay-only (stripped from the
    Connect payload) and feeds the post-PATCH relabel, which keeps string labels
    only. A non-string label is an error rather than a silently dropped label.
    """
    for operation in ("addSteps", "updateSteps"):
        steps = overlay.get(operation)
        if not isinstance(steps, list):
            continue  # a non-list operation is already reported by validate_overlay
        for i, step in enumerate(steps):
            if isinstance(step, dict) and "label" in step and not isinstance(step["label"], str):
                result.error(
                    f"{operation}[{i}].label",
                    f"must be a string; got {type(step['label']).__name__}.",
                )


# Suffixes that mark a reference as a CUSTOM, org-specific external dependency
# the overlay cannot ship in addVariables (custom fields / relationships). These
# may not exist in a target org and — for fields a step consumes — must be mapped
# into the bound ContextDefinition before the overlay applies, so they belong in
# the overlay's `externalDependencies` block.
#
# NOTE: `__std` and no-suffix names are STANDARD fields shipped with the standard
# context definitions (they are NOT custom) — they are established context, not an
# external dependency the overlay must declare.
_CUSTOM_REF_SUFFIXES = ("__c", "__r")


def _is_custom_ref(name: str) -> bool:
    return isinstance(name, str) and name.endswith(_CUSTOM_REF_SUFFIXES)


def _validate_external_dependencies(deps, result: "ValidationResult") -> None:
    """Validate the optional ``externalDependencies`` block shape.

    Schema (all optional, all lists of strings except ``note``)::

        "externalDependencies": {
          "customFields":  ["SalesTransaction_Hospitals__c (mapped into <ctx>)", ...],
          "contextNodes":  ["<custom ContextDefinition node>", ...],
          "contextFields": ["ItemProductCode", ...],
          "note": "free text"
        }

    The name is deliberate: these are dependencies **external** to the overlay —
    things it does NOT create, in contrast to ``addVariables`` (which it does).
    They are what the target org must already have for the overlay to apply:
    custom fields/relationships, custom ContextDefinition nodes, and the context
    mappings that expose them. The block is declarative metadata: the apply task
    ignores it; the validator checks its shape and uses it to suppress the
    undeclared-dependency warning below.
    """
    if deps is None:
        return
    if not isinstance(deps, dict):
        result.error("externalDependencies", "must be an object.")
        return
    allowed = {"customFields", "contextNodes", "contextFields", "note"}
    extra = set(deps) - allowed
    if extra:
        result.warn(
            "externalDependencies",
            f"unknown key(s) {sorted(extra)}; recognized keys are {sorted(allowed)}.",
        )
    for key in ("customFields", "contextNodes", "contextFields"):
        val = deps.get(key)
        if val is None:
            continue
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            result.error(f"externalDependencies.{key}", "must be a list of strings.")
    if "note" in deps and not isinstance(deps["note"], str):
        result.error("externalDependencies.note", "must be a string.")


def _declared_external_dependency_tokens(overlay: dict) -> Set[str]:
    """Identifier tokens named anywhere in the overlay's externalDependencies block.

    A declaration entry is free text (e.g. ``"Foo__c (mapped into Bar)"``); we
    extract the identifier-like tokens so a reference counts as declared if its
    name appears in any entry.
    """
    deps = overlay.get("externalDependencies")
    if not isinstance(deps, dict):
        return set()
    tokens: Set[str] = set()
    for key in ("customFields", "contextNodes", "contextFields"):
        entries = deps.get(key)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, str):
                tokens.update(_IDENTIFIER_RE.findall(entry))
    return tokens


def _warn_undeclared_external_dependencies(
    overlay: dict, result: "ValidationResult"
) -> None:
    """Warn when addSteps reference a custom field/node not in `externalDependencies`.

    A custom reference (``__c``/``__r``/custom context node) that an added step
    CONSUMES cannot be shipped by the overlay (it is not a version variable) —
    the target org must already define it, mapped into the bound
    ContextDefinition. If it is not produced by an added step and not named in
    the overlay's `externalDependencies`, warn so the author documents it. This
    turns a silent apply-time-only failure (the field is missing in the target)
    into an authoring-time prompt.

    Standard fields (``__std`` / no suffix) are shipped with the standard context
    definitions, so they are NOT flagged — only genuinely custom references are.
    """
    add_steps = overlay.get("addSteps", [])
    produced: Set[str] = set()
    for st in add_steps:
        _, p = _step_all_refs(st)
        produced |= p
    declared = _declared_external_dependency_tokens(overlay)
    add_var_names = {
        v.get("name")
        for v in overlay.get("addVariables", [])
        if isinstance(v, dict)
    }
    flagged: Set[str] = set()
    for st in add_steps:
        consumed, _ = _step_all_refs(st)
        for name in consumed:
            if not _is_custom_ref(name):
                continue
            if name in produced or name in declared or name in add_var_names:
                continue
            flagged.add(name)
    if flagged:
        result.warn(
            "externalDependencies",
            f"addSteps consume custom reference(s) {sorted(flagged)} that the "
            f"overlay cannot create (not version variables). The target org must "
            f"already define them — custom fields must be mapped into the bound "
            f"ContextDefinition. Declare them in an `externalDependencies` block "
            f"(customFields/contextNodes) to document the requirement and "
            f"silence this warning.",
        )


def step_content_differences(expected, actual, path="step"):
    """Compare requested fields, allowing GET-only fields and named-list ordering.

    HTML entities are transport encoding, not formula changes, and an empty
    string reads back as null (e.g. a step ``description``), so the two compare
    equal. Missing non-empty fields, changed values, missing/extra list members
    and duplicate names fail.
    Overlay-only placement/label keys must be removed by the caller.
    """
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [path]
        return [p for key, value in expected.items()
                for p in step_content_differences(value, actual.get(key), f"{path}.{key}")]
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return [path]
        if expected and all(isinstance(v, dict) and v.get("name") for v in expected):
            names = [v["name"] for v in expected]
            got = {v.get("name"): v for v in actual if isinstance(v, dict)}
            if len(set(names)) != len(names) or len(got) != len(actual) or set(got) != set(names):
                return [path]
            return [p for value in expected for p in step_content_differences(
                value, got[value["name"]], f"{path}[{value['name']}]")]
        return [p for i, (want, got) in enumerate(zip(expected, actual))
                for p in step_content_differences(want, got, f"{path}[{i}]")]
    if isinstance(expected, str) and isinstance(actual, str):
        expected, actual = html.unescape(expected), html.unescape(actual)
    if path.endswith(".description") and expected in ("", None) and actual in ("", None):
        return []
    return [] if expected == actual else [path]


def existing_step_differences(step_def, existing):
    """Compare an add replay, excluding metadata and computed top-level sequence."""
    requested = {k: v for k, v in step_def.items() if k not in ("placement", "label")}
    if not step_def.get("parentStep"):
        requested.pop("sequenceNumber", None)
    return step_content_differences(requested, existing)


def overlay_step_content_errors(overlay, expected_version, actual_version):
    """Check the final step graph against the merged payload, plus removals."""
    errors = []
    expected = {s["name"]: s for s in expected_version.get("steps", [])}
    actual = actual_version.get("steps", [])
    # A full-graph PATCH must preserve exactly this set of step names, even
    # for a variable-only overlay or removal of the last step.
    for step in actual:
        name = step.get("name")
        if name not in expected:
            errors.append(f"unexpected step '{name}' is present in the target version")
    for name in sorted(expected):
        matches = [s for s in actual if s.get("name") == name]
        if len(matches) != 1 or name not in expected:
            errors.append(f"step '{name}' must occur exactly once in the target version")
            continue
        errors.extend(step_content_differences(expected[name], matches[0], f"step[{name}]"))
    for step in overlay.get("removeSteps", []):
        name = step["name"]
        if name not in expected and any(s.get("name") == name for s in actual):
            errors.append(f"removed step '{name}' is still present")
    return errors


def validate_overlay_against_definition(
    overlay: dict, definition: dict, version_api_name: Optional[str] = None
) -> ValidationResult:
    """Cross-check overlay placement/reorder targets against a live definition.

    Verifies that every placement.afterStep/beforeStep and reorderSteps/
    updateSteps/removeSteps target names actually exist in the target version,
    so a typo'd target fails locally instead of mid-PATCH. An overlay without an
    error so far is then merged as the apply merges it, and the merged steps are
    judged: the groups, and the names that ``addVariables`` declares.
    """
    result = validate_overlay(overlay, target_known=True)
    if not isinstance(overlay, dict):
        return result
    # validate_overlay has reported the shapes of the overlay, and validate_definition
    # those of a definition: here only the readable copies count.
    overlay = _shaped(overlay, _OVERLAY_SHAPE, ValidationResult())
    definition = _shaped(definition, _DEFINITION_SHAPE, ValidationResult()) or {}
    blocks = [v for v in definition.get("versions", []) if isinstance(v, dict)]
    # The named version; a one-version definition gives its only version when none
    # is named. A name that matches nothing, or several and none named: unresolved.
    version = next((v for v in blocks
                    if version_api_name and v.get("apiName") == version_api_name), None)
    if version is None and len(blocks) == 1 and not version_api_name:
        version = blocks[0]
    if not version:
        result.error("(definition)", "could not resolve target version for overlay.")
        return result

    existing = {
        s.get("name")
        for s in version.get("steps", [])
        if isinstance(s, dict) and s.get("name")
    }
    # A placement target is valid if it pre-exists in the version OR is an
    # earlier addSteps entry in THIS overlay: _add_steps processes addSteps in
    # array order and appends as it goes, so a later step can legitimately be
    # placed afterStep/beforeStep a sibling added earlier in the same overlay
    # (e.g. chaining ListGroup blocks one after another). Checking only against
    # the pre-existing steps would reject every chained-placement overlay.
    added_so_far: Set[str] = set()
    for i, step in enumerate(overlay.get("addSteps", [])):
        placement = step.get("placement") if isinstance(step, dict) else None
        if isinstance(placement, dict):
            for key in ("afterStep", "beforeStep"):
                target = placement.get(key)
                if target and target not in existing and target not in added_so_far:
                    result.error(
                        f"addSteps[{i}].placement.{key}",
                        f"target step '{target}' not found in version "
                        f"'{version.get('apiName')}' or in an earlier addSteps "
                        f"entry.",
                    )
        if isinstance(step, dict) and step.get("name"):
            added_so_far.add(step["name"])
    for op in ("removeSteps", "updateSteps", "reorderSteps"):
        for i, item in enumerate(overlay.get(op, [])):
            name = item.get("name") if isinstance(item, dict) else None
            if name and name not in existing:
                result.error(
                    f"{op}[{i}]",
                    f"step '{name}' not found in version "
                    f"'{version.get('apiName')}'.",
                )

    after = _steps_after(overlay, version) if result.passed else None
    if after is not None:
        _check_groups_stay_valid(overlay, version, after, result)
        _check_declared_outputs(overlay, version, after, result)
    _warn_unresolved_step_variable_refs(overlay, version, result)
    return result


_FILTER_TYPES = ("AdvancedListFilter", "ListFilter")


def _group_problem(kind: Optional[str], children: Dict[str, tuple]) -> "Optional[tuple[str, str]]":
    """What the platform refuses in a group of step type ``kind``: (problem, its own words), or None.

    ``children`` is {name: (parent, step type, sequence number)}. The words were measured on 264
    for a ``ListGroup``; each refusal left the version inactive. If the type of a step cannot be
    read, only the empty case is judged; if a number cannot, or two are the same, the order is
    not. The empty case also covers a parent of another type (``ListBranch``): that was not
    measured and is a precaution.
    """
    if not children:
        return "without a step", "can not be empty."
    types = [step[1] for step in children.values()]
    if kind != "ListGroup" or not all(types):
        return None
    filters = [t in _FILTER_TYPES for t in types]
    if not any(filters):
        return "without a list filter", "Select list filter as the first element in list group."
    if all(filters) and len(filters) == 1:
        return "with only a list filter", "can't be the last or the only step element"
    if sum(filters) > 1:
        return "with more than one list filter", "can not have more than 1 List Filter step inside it."
    numbers = [step[2] for step in children.values()]
    if not all(isinstance(n, int) for n in numbers) or len(set(numbers)) < len(numbers):
        return None
    if not filters[numbers.index(min(numbers))]:
        return "with a step before its list filter", "Select list filter as the first element in list group."
    missing = sorted(set(range(1, len(numbers) + 1)) - set(numbers))
    if missing:
        return "with a gap in its sequence numbers", f"The number {missing[0]} is missing from the sequence."
    return None


def _children(steps: Dict[str, tuple], group: str) -> Dict[str, tuple]:
    return {name: step for name, step in steps.items() if step[0] == group}


def _step_places(steps: list) -> Dict[str, tuple]:
    """{name: (parent, step type, sequence number)}; the first step of a name counts."""
    out: Dict[str, tuple] = {}
    for st in steps:
        if isinstance(st, dict) and st.get("name"):
            out.setdefault(st["name"], (st.get("parentStep"), st.get("stepType"), st.get("sequenceNumber")))
    return out


def _warn_incomplete_added_groups(overlay: dict, result: "ValidationResult") -> None:
    """Warn when a group and the children the overlay adds do not make a group the platform accepts.

    A warning, as the overlay alone does not show whether the target already has the group and
    its other steps: ``validate_overlay_against_definition`` knows, and refuses it. A group that
    ``updateSteps`` moves a step into is not judged: the type of that step is not in the overlay.
    """
    add_steps = overlay.get("addSteps", [])
    steps = _step_places([{**_overlay._STEP_DEFAULTS, **step} for step in add_steps if isinstance(step, dict)])
    filled = {step.get("parentStep") for step in overlay.get("updateSteps", []) if isinstance(step, dict)}
    for i, step in enumerate(add_steps):
        if not isinstance(step, dict) or step.get("stepType") != "ListGroup" or not step.get("name"):
            continue
        problem = None if step["name"] in filled else _group_problem("ListGroup", _children(steps, step["name"]))
        if problem:
            result.warn(
                f"addSteps[{i}]",
                f"adds group '{step['name']}' {problem[0]}. Unless the target version already "
                f"has the rest, the platform rejects it (\"{problem[1]}\"). A list group needs one "
                f"list filter as its first step and a step after it, numbered from 1.",
            )


def _steps_after(overlay: dict, version: dict) -> Optional[list]:
    """The steps of ``version`` after the overlay, from the toolkit's own merge; None if it cannot be merged.

    The apply runs the same merge before it writes, and says there why it cannot be made.
    """
    steps = [{key: value for key, value in step.items() if value is not None}
             for step in version.get("steps", []) if isinstance(step, dict)]
    silent = logging.Logger("expression_sets.check", logging.CRITICAL + 1)
    try:
        return _overlay.apply_overlay({"versions": [{"steps": steps}]}, overlay, logger=silent)["versions"][0]["steps"]
    except _overlay.OverlayError:
        return None


def _check_groups_stay_valid(overlay: dict, version: dict, steps_after: list, result: "ValidationResult") -> None:
    """Reject an overlay that adds a group the platform refuses, or makes one of an existing group.

    The platform refuses the PATCH and leaves the version inactive, so catch it before any
    deactivation. A group that the overlay does not touch is not judged.
    """
    before, after = _step_places(version.get("steps", [])), _step_places(steps_after)
    removed = {i["name"] for i in overlay.get("removeSteps", [])}
    for group, (_, kind, _) in after.items():
        kind_before = before[group][1] if group in before and group not in removed else ""
        if kind == kind_before and _children(after, group) == _children(before, group):
            continue
        if kind != kind_before and kind != "ListGroup":  # new, or no group any more
            continue
        problem = _group_problem(kind, _children(after, group))
        if not problem:
            continue
        need = "one list filter as the first step and a step after it, numbered from 1"
        why = f'the platform rejects it ("{problem[1]}")'
        if kind != "ListGroup":
            need, why = "a step", "the platform rejects an empty list group"
        result.error(
            "steps after the overlay",
            f"leaves group '{group}' {problem[0]}; {why} and leaves the version inactive. "
            f"Keep, move in or add {need}, or leave out the group '{group}' too.",
        )


def _check_declared_outputs(overlay: dict, version: dict, steps_after: list, result: "ValidationResult") -> None:
    """Reject an ``addVariables`` name that a step of the target version writes after the overlay.

    Measured on 264 for type ``Variable``: "A context variable with the name <name> already
    exists", and the version is left inactive. A name the version declares itself is not judged:
    the org has taken it. Nor is a local variable, whose declaration for the output of a step
    that the target already has was not measured.
    """
    produced: Dict[str, str] = {}
    for step in steps_after:
        for name in _step_all_refs(step)[1]:
            produced.setdefault(name, step.get("name"))
    declared = {v.get("name") for v in version.get("variables", []) if isinstance(v, dict)}
    for i, var in enumerate(overlay.get("addVariables", [])):
        name = var.get("name") if isinstance(var, dict) else None
        if name in produced and name not in declared and var.get("type") not in ("LocalListVariable", "LocalNode"):
            result.error(
                f"addVariables[{i}]",
                f"variable '{name}' is written by step '{produced[name]}' of version "
                f"'{version.get('apiName')}'; the platform rejects the declaration (\"A context variable "
                f"with the name {name} already exists\") and leaves the version inactive. Leave it out: "
                f"a step can read the name without it.",
            )


def _step_variable_refs(step: dict) -> "tuple[Set[str], Set[str]]":
    """Return (consumed, produced) variable names a step references.

    A reference is a ``customElement.parameters[]`` entry with ``type: Parameter``
    (the variable name is its ``value``) or an
    ``advancedCondition.criteria[].sourceFieldName``. ``input`` params (and filter
    criteria) are consumed; ``output`` params are produced.
    """
    consumed: Set[str] = set()
    produced: Set[str] = set()
    if not isinstance(step, dict):
        return consumed, produced
    ce = step.get("customElement") or {}
    for p in ce.get("parameters") or []:
        if not isinstance(p, dict) or p.get("type") != "Parameter":
            continue
        val = p.get("value")
        if not val or not isinstance(val, str):
            continue
        if p.get("input"):
            consumed.add(val)
        if p.get("output"):
            produced.add(val)
    ac = step.get("advancedCondition") or {}
    for c in ac.get("criteria") or []:
        if isinstance(c, dict) and c.get("sourceFieldName"):
            consumed.add(c["sourceFieldName"])
    return consumed, produced


def _step_all_refs(step: dict) -> "tuple[Set[str], Set[str]]":
    """Like ``_step_variable_refs`` but also harvests identifier tokens from
    ``Formula``-type params.

    A FormulaBasedPricing step references fields inside an expression string
    (e.g. ``"SalesTransaction_Hospitals__c - ItemStartQuantity"``), not as
    discrete Parameter params. For external-dependency detection a formula's tokens are
    treated as consumed; its ``output`` param is produced. Returns
    (consumed, produced).
    """
    consumed, produced = _step_variable_refs(step)
    if not isinstance(step, dict):
        return consumed, produced
    ce = step.get("customElement") or {}
    for p in ce.get("parameters") or []:
        if not isinstance(p, dict) or p.get("type") != "Formula":
            continue
        # Formula params are inputs; tokenize identifier-like names.
        consumed.update(_IDENTIFIER_RE.findall(str(p.get("value", ""))))
    return consumed, produced


def _warn_unresolved_step_variable_refs(
    overlay: dict, version: dict, result: "ValidationResult"
) -> None:
    """Warn when an addSteps step consumes a variable nothing in the target can
    supply.

    An added step's consumed variable is *satisfied* when the name is:
      * shipped in the overlay's ``addVariables``,
      * a version-level variable already declared in the target, or
      * produced (output) by one of the overlay's own added steps, or
      * already referenced by an existing target step (proving the bound
        ``ContextDefinition`` supplies it — `__std` fields / context tags).

    Anything else has no producer in that target: applying the overlay there
    references an undefined variable. This is a **warning** (not an error)
    because the cross-check cannot prove a context binding won't supply a name
    it has simply never been asked for — but in practice an unresolved name is
    the missing-version-variable class (e.g. a `Constant_*` the source org had
    but the target lacks), so it is worth surfacing before a non-atomic PATCH.
    """
    add_steps = overlay.get("addSteps", [])

    target_vars = {
        v.get("name")
        for v in version.get("variables", [])
        if isinstance(v, dict) and v.get("name")
    }
    target_refs: Set[str] = set()
    for s in version.get("steps", []):
        c, p = _step_variable_refs(s)
        target_refs |= c | p

    add_var_names = {
        v.get("name")
        for v in overlay.get("addVariables", [])
        if isinstance(v, dict) and v.get("name")
    }
    overlay_produced: Set[str] = set()
    for st in add_steps:
        _, p = _step_variable_refs(st)
        overlay_produced |= p

    satisfied = target_vars | target_refs | add_var_names | overlay_produced
    for i, st in enumerate(add_steps):
        consumed, _ = _step_variable_refs(st)
        unresolved = sorted(n for n in consumed if n not in satisfied)
        if unresolved:
            result.warn(
                f"addSteps[{i}]",
                f"step '{st.get('name')}' references variable(s) {unresolved} "
                f"that are not in the overlay's addVariables, not declared in "
                f"target version '{version.get('apiName')}', not produced by an "
                f"added step, and not used by any existing step. If these are "
                f"version-level variables (e.g. a Constant_*), ship them in "
                f"addVariables; if they are context-resolved (__std fields / "
                f"context tags), confirm the target binds the right "
                f"ContextDefinition.",
            )
