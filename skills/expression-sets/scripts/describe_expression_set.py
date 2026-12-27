#!/usr/bin/env python3
r"""Pretty-print one BRE Expression Set: version → steps → params/variables (read-only).

Renders the Connect GET in **execution order** — steps sorted by their
per-parent ``sequenceNumber``, children nested under their ``parentStep`` — NOT
the alphabetical order the Connect GET serializes top-level steps in. This is the
human-readable companion to ``export_expression_set.py`` (which dumps raw JSON)
and the structural companion to ``trace_expression_set.py`` (which shows the
variable-dependency graph).

For each step it shows: sequence, name, stepType, action type (from
``customElement.definition``), and — with ``--params`` — the input/output/formula
parameters and any ``advancedCondition`` filter criteria. Version variables are
listed with their dataType.

The Connect GET this reads has **no ``label`` field** — the readable UI title of
each step lives only in the Tooling ``ExpressionSetDefinitionVersion.Metadata``.
Pass ``--labels`` to join those in (one extra Tooling GET): each step then prints
its readable label above the ``name``, and steps whose label is missing or equal
to the spaceless name (the fingerprint of a Connect-created / Connect-clobbered
step) are flagged as drift. See ``metadata-vs-connect.md`` → *Step names vs.
labels*.

Auth is delegated to the ``sf`` CLI (see ``_client.py``) — no tokens handled
here. ``--target-org`` is the *SF CLI* alias, never the CCI alias. Read-only.

Org access: reads.

Exit codes: 0 printed, also when ``--labels`` could not read the labels, which a warning says; 1 another call failed,
or the org has no such set or version; 2 wrong options, no ``sf`` CLI, or no connection or sign-in to the org.

Usage
-----
    python3 "<skill_dir>/scripts/describe_expression_set.py" \
        --target-org rlm-base__beta \
        --developer-name RLM_DefaultPricingProcedure

    # with full parameter detail per step
    python3 "<skill_dir>/scripts/describe_expression_set.py" \
        --target-org rlm-base__beta \
        --developer-name RLM_DefaultPricingProcedure --params

    # join readable Tooling labels + flag label drift
    python3 "<skill_dir>/scripts/describe_expression_set.py" \
        --target-org rlm-base__beta \
        --developer-name RLM_DefaultPricingProcedure --labels
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from expression_sets._client import (  # noqa: E402
        DEFAULT_API_VERSION,
        ExpressionSetClientError,
        Transport,
        eprint,
        exit_code,
    )
    from expression_sets._guards import relabel_command, select_version  # noqa: E402
    from expression_sets._options import OneOrg  # noqa: E402
    from expression_sets._payload import unescape_value  # noqa: E402
    from expression_sets._resolve import (  # noqa: E402
        ResolveError,
        resolve_definition_id_by_es_id,
        resolve_expression_set_id,
        resolve_target_row,
    )
    from expression_sets._tooling import (  # noqa: E402
        ToolingError,
        fetch_metadata,
        resolve_esdv,
        step_labels,
    )
    from export_expression_set import fetch_definition  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def _pick_version(definition: dict, row: Dict[str, Any]) -> dict:
    """The GET's block for ``row`` (an ExpressionSetVersion row): by VersionNumber,
    then ApiName (the GET can serve a stale clone name); a one-version GET gives
    its only version."""
    versions = definition.get("versions") or []
    if not versions:
        return {}
    version = select_version(versions, row.get("ApiName"), row.get("VersionNumber"))
    if version is None:
        raise ExpressionSetClientError(
            f"Version '{row.get('ApiName')}' (v{row.get('VersionNumber')}) not found "
            "in the definition."
        )
    return version


def _action_type(step: dict) -> str:
    ce = step.get("customElement") or {}
    return ce.get("definition") or ce.get("elementSubType") or step.get("stepType") or "?"


def _order_steps(steps: List[dict]) -> List[dict]:
    """Return steps as a flat list in execution order (parents, then children).

    Top-level steps (``parentStep is None``) are ordered by sequenceNumber; each
    parent's children follow it, ordered by their own per-parent sequenceNumber.
    Steps whose parent is missing are appended last so nothing is dropped.
    """
    children: Dict[str, List[dict]] = {}
    top: List[dict] = []
    for s in steps:
        parent = s.get("parentStep")
        if parent:
            children.setdefault(parent, []).append(s)
        else:
            top.append(s)
    top.sort(key=lambda s: s.get("sequenceNumber", 0))
    for kids in children.values():
        kids.sort(key=lambda s: s.get("sequenceNumber", 0))

    ordered: List[dict] = []
    seen = set()

    def emit(step: dict, depth: int):
        name = step.get("name")
        if name in seen:
            return
        seen.add(name)
        step["_depth"] = depth
        ordered.append(step)
        for child in children.get(name, []):
            emit(child, depth + 1)

    for s in top:
        emit(s, 0)
    # Any orphaned children (parent name not present) — surface, don't drop.
    for s in steps:
        if s.get("name") not in seen:
            s["_depth"] = 0
            ordered.append(s)
    return ordered


def _fetch_labels(
    version: dict, es_id: str, target_org: str, api_version: str
) -> Optional[Dict[str, Optional[str]]]:
    """Join Tooling step labels for a version, keyed by step ``name``.

    Resolves the Tooling ``ExpressionSetDefinitionVersion`` by the **stable**
    ``ExpressionSetDefinitionId`` (9QA, from the runtime ``es_id``) + the Connect
    ``versionNumber`` — NOT the ESDV ``DeveloperName``, which a Connect PATCH
    rewrites in place, so a set that has ever been Connect-mutated (including one
    whose labels were just auto-restored) would otherwise resolve 0 rows. Falls back
    to the ``apiName``/``DeveloperName`` lookup only if the 9QA can't be resolved.
    Returns ``None`` (and warns) if the Tooling read fails — labels are an enrichment,
    never a reason to fail a read-only describe.
    """
    transport = Transport(target_org=target_org, api_version=api_version, logger=eprint)
    version_api_name = version.get("apiName")
    version_number = version.get("versionNumber")
    try:
        es_def_id = None
        try:
            es_def_id = resolve_definition_id_by_es_id(
                es_id, target_org=target_org, api_version=api_version
            )
        except ResolveError as exc:
            if not version_api_name:
                eprint(f"Warning: cannot resolve definition for labels ({exc}); "
                       "showing names only.")
                return None
            eprint(f"Warning: falling back to unstable ApiName label lookup ({exc}).")
        esdv = resolve_esdv(
            transport, es_def_id=es_def_id, version_number=version_number,
            version_api_name=version_api_name,
        )
        metadata = fetch_metadata(transport, esdv["Id"])
    except (ExpressionSetClientError, ToolingError) as exc:
        eprint(f"Warning: could not read Tooling labels ({exc}); showing names only.")
        return None
    return step_labels(metadata)


def _print_params(step: dict, indent: str):
    ce = step.get("customElement") or {}
    for p in ce.get("parameters") or []:
        if not isinstance(p, dict):
            continue
        ptype = p.get("type") or "?"
        io = p.get("dataType") or p.get("parameterType") or ""
        name = p.get("name") or p.get("leftOperand") or "?"
        val = p.get("value")
        val_s = f" = {unescape_value(val)}" if val not in (None, "") else ""
        print(f"{indent}  · [{ptype}] {name}{(' ' + io) if io else ''}{val_s}")
    ac = step.get("advancedCondition") or {}
    for c in ac.get("criteria") or []:
        if isinstance(c, dict) and c.get("sourceFieldName"):
            print(f"{indent}  ? filter: {c.get('sourceFieldName')} "
                  f"{c.get('operator') or ''} {unescape_value(c.get('value', ''))}".rstrip())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    ident = parser.add_mutually_exclusive_group(required=True)
    ident.add_argument("--developer-name", help="ExpressionSetDefinition DeveloperName.")
    ident.add_argument("--expression-set-id", help="Runtime ExpressionSet Id (prefix 9QL).")
    parser.add_argument("--version", dest="version_api_name",
                        help="Version apiName to describe (default: the executing "
                             "version).")
    parser.add_argument("--params", action="store_true",
                        help="Show each step's parameters and filter criteria.")
    parser.add_argument("--labels", action="store_true",
                        help="Join readable step labels from the Tooling API "
                             "(Connect has none) and flag label==name drift.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true",
                        help="Emit the ordered step list as JSON.")
    args = parser.parse_args(argv)

    try:
        es_id = args.expression_set_id
        if not es_id:
            es_id = resolve_expression_set_id(
                args.developer_name,
                target_org=args.target_org, api_version=args.api_version,
            )
        definition = fetch_definition(es_id, args.target_org, args.api_version)
        # The named version, else the one that executes; never the GET's first
        # (which can be a draft on a multi-version set).
        row = resolve_target_row(es_id, args.version_api_name,
                                 target_org=args.target_org,
                                 api_version=args.api_version, logger=eprint)
        version = _pick_version(definition, row)
    except (ExpressionSetClientError, ResolveError) as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    steps = [s for s in (version.get("steps") or []) if isinstance(s, dict)]
    variables = [v for v in (version.get("variables") or []) if isinstance(v, dict)]
    ordered = _order_steps(steps)

    # Tooling label join (opt-in): the Connect GET has no `label`; enrich from
    # the Tooling Metadata. A step is "drift" when its label is missing or equals
    # the spaceless name (Connect-created / Connect-clobbered).
    # Labels that could not be read say nothing about drift.
    labels: Optional[Dict[str, Optional[str]]] = None
    if args.labels:
        labels = _fetch_labels(version, es_id, args.target_org, args.api_version)

    def _drift(step_name):
        if labels is None:
            return None
        label = labels.get(step_name)
        return not label or label == step_name

    if args.json:
        payload = {
            "developerName": definition.get("developerName") or definition.get("apiName"),
            "version": version.get("apiName"),
            "isActive": version.get("enabled") or version.get("isActive"),
            "steps": [
                {"sequenceNumber": s.get("sequenceNumber"), "name": s.get("name"),
                 "parentStep": s.get("parentStep"), "stepType": s.get("stepType"),
                 "actionType": _action_type(s), "depth": s.get("_depth", 0),
                 **({"label": (labels or {}).get(s.get("name")),
                     "labelDrift": _drift(s.get("name"))} if args.labels else {})}
                for s in ordered
            ],
            "variables": [{"name": v.get("name"), "dataType": v.get("dataType")}
                          for v in variables],
        }
        if args.labels:
            payload["labelDriftCount"] = (
                None if labels is None else sum(1 for s in ordered if _drift(s.get("name"))))
        print(json.dumps(payload, indent=2))
        return 0

    name = definition.get("developerName") or definition.get("apiName") or es_id
    active = version.get("enabled")
    if active is None:
        active = version.get("isActive")
    print(f"{name}  —  version {version.get('apiName')}  "
          f"({'ACTIVE' if active else 'inactive'})")
    print(f"  {len(steps)} step(s), {len(variables)} variable(s)\n")

    for s in ordered:
        depth = s.get("_depth", 0)
        indent = "    " + "  " * depth
        seq = s.get("sequenceNumber", "?")
        marker = "└─ " if depth else ""
        step_name = s.get("name")
        if labels is not None:
            label = labels.get(step_name)
            drift = " ⚠ no label" if _drift(step_name) else ""
            shown = label if (label and label != step_name) else step_name
            print(f"{indent}{marker}[{seq}] {shown}{drift}")
            print(f"{indent}{'   ' if depth else ''}     name: {step_name}  "
                  f"<{s.get('stepType')}/{_action_type(s)}>")
        else:
            print(f"{indent}{marker}[{seq}] {step_name}  "
                  f"<{s.get('stepType')}/{_action_type(s)}>")
        if args.params:
            _print_params(s, indent)

    if labels is not None:
        drifted = [s.get("name") for s in ordered if _drift(s.get("name"))]
        if drifted:
            print(f"\n  ⚠ {len(drifted)} step(s) have no readable label "
                  f"(label missing or == name): {', '.join(drifted)}")
            # Relabelling cycles the version; keep an inactive one inactive. When its
            # state is unknown the step is described rather than printed.
            # --version is the sObject row's real ApiName: the GET block's apiName
            # can be a stale clone name, which relabel would not find. A name with no
            # sObject row (no VersionNumber) gets no command.
            enabled = version.get("enabled", version.get("isActive"))
            command = relabel_command(
                target_org=args.target_org,
                es_api_name=args.developer_name or definition.get("apiName"),
                version_api_name=row.get("ApiName"),
                no_activate=enabled is False
            ) if (isinstance(enabled, bool) and row.get("ApiName")
                  and row.get("VersionNumber") is not None) else None
            print("    Set readable labels with relabel_expression_set.py"
                  + (", for example best-effort labels derived from the step names: "
                     + command if command else "."))
        else:
            print(f"\n  ✓ all {len(ordered)} step(s) have a readable label.")

    if variables:
        print("\n  Variables:")
        for v in sorted(variables, key=lambda x: x.get("name") or ""):
            transient = " transient" if v.get("isTransient") else ""
            print(f"    - {v.get('name')} [{v.get('dataType')}{transient}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
