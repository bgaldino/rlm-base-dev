#!/usr/bin/env python3
r"""Describe one Context Definition in detail (read-only) — the "understand mapping" tool.

GETs a definition via the Connect API and pretty-prints the version-centric
structure: definition -> active version -> nodes -> attributes -> mappings ->
node mappings -> hydration.

Auth is delegated to the sf CLI (see _client.py) — no tokens are handled here.

Org access: reads.

Exit codes: 0 shown; 1 a call failed or no such definition; 2 wrong options, no ``sf`` CLI, or no
connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/describe_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext
    python3 "<skill_dir>/scripts/describe_context.py" --target-org rlm-base__beta \
        --id 0tc... --json

Note: the exact GET response shape is pinned to Release 262 / API v67.0 and
should be re-verified against a live org — this is a "verify-live" tool for its
GET behavior. The parsing mirrors tasks/rlm_context_service.py, which reads the
same endpoint.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from context_service import _model  # noqa: E402
    from context_service._client import (  # noqa: E402
        ContextClientError,
        CommandArgumentParser,
        exit_code,
        DEFAULT_API_VERSION,
        OneOrg,
        active_version,
        connect_get,
        is_refusal,
        definition_developer_name,
        eprint,
        iter_nodes,
        node_attributes,
    )
    from context_service._resolve import resolve_definition_id  # noqa: E402
    from context_service._stored import NOT_SHOWN, show_stored_bindings  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def _resolve_id(developer_name: str, target_org: str, api_version: str):
    """Resolve a definition id from a developerName (thin wrapper on _resolve).

    Delegates to the canonical ``_resolve.resolve_definition_id`` so describe
    resolves ids exactly as ``apply``/``delete`` do — includeInactive=true, the
    shared normalizer/name reader, AND the ``contextDefinitionId or id`` fallback
    (a list-endpoint variant that returns the id under ``id`` used to make
    describe report "not found" while apply resolved it fine).
    """
    return resolve_definition_id(
        developer_name, target_org=target_org, api_version=api_version
    )


def _print_human(defn: dict):
    version = active_version(defn)
    is_active = defn.get("isActive")
    if is_active is None:
        is_active = version.get("isActive")
    print(f"Context Definition: {definition_developer_name(defn) or defn.get('name') or '?'}")
    print(f"  id:        {defn.get('contextDefinitionId')}")
    print(f"  isActive:  {is_active if is_active is not None else '(unknown)'}")
    print(f"  versions:  {len(defn.get('contextDefinitionVersionList') or [])}")
    if defn.get("isUpgradeAvailable") is not None:
        print(f"  upgrade:   {defn.get('isUpgradeAvailable')}")

    # Nodes + attributes.
    print("\nNodes / attributes:")
    nodes = version.get("contextNodes") or []
    if not nodes:
        print("  (none)")
    for node, depth in iter_nodes(nodes):
        indent = "  " + "  " * depth
        print(f"{indent}- {node.get('name')} (id={node.get('contextNodeId')})")
        for attr in node_attributes(node):
            if not isinstance(attr, dict):
                continue
            print(
                f"{indent}    * {attr.get('name')} "
                f"[{attr.get('dataType')}/{attr.get('fieldType')}]"
                + (" transient" if attr.get("isTransient") else "")
            )

    # Mappings -> node mappings -> hydration.
    print("\nMappings:")
    mappings = version.get("contextMappings") or []
    if not mappings:
        print("  (none)")
    for mapping in mappings:
        if not isinstance(mapping, dict):
            continue
        default = " [default]" if mapping.get("isDefault") in (True, "true") else ""
        print(f"  - {mapping.get('name')}{default} (id={mapping.get('contextMappingId')})")
        for node_map in mapping.get("contextNodeMappings") or []:
            if not isinstance(node_map, dict):
                continue
            sobj = node_map.get("sObjectName")
            print(
                f"      node={node_map.get('contextNodeName')}"
                + (f" -> {sobj}" if sobj else "")
            )
            for attr_map in node_map.get("attributeMappings") or []:
                if not isinstance(attr_map, dict):
                    continue
                hydration = attr_map.get("contextAttrHydrationDetailList") or []
                hy = ""
                if hydration:
                    # Delegate hop rendering to the canonical flattener: the live
                    # GET names the source object `sObjectDomain` (not `objectName`),
                    # and a relationship traversal nests the terminal source field
                    # under `childDetails` — `_hydration_hops` reads both correctly
                    # so a traversal renders `QuoteLineItem.Product2 -> Product2.ProductCode`
                    # instead of `?.ProductCode`.
                    parts = []
                    for h in hydration:
                        if not isinstance(h, dict):
                            continue
                        parts.extend(_model._hydration_hops(h, sobj))
                    if parts:
                        hy = f"  <= {', '.join(parts)}"
                    if attr_map.get(NOT_SHOWN):
                        hy += "  (stored; not shown by the Connect GET)"
                print(
                    f"          {attr_map.get('contextAttributeName')} "
                    f"(in={attr_map.get('contextInputAttributeName')}){hy}"
                )


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument(
        "--target-org",
        action=OneOrg, required=True,
        help="SF CLI alias or username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--developer-name", help="DeveloperName of the definition.")
    group.add_argument("--id", dest="context_id", help="ContextDefinitionId.")
    parser.add_argument(
        "--api-version", default=DEFAULT_API_VERSION,
        help=f"Salesforce API version (default {DEFAULT_API_VERSION})."
    )
    parser.add_argument("--json", action="store_true", help="Emit raw normalized JSON; a binding the GET leaves out is added and marked bindingNotShown.")
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    try:
        context_id = args.context_id
        if not context_id:
            context_id = _resolve_id(
                args.developer_name, args.target_org, args.api_version
            )
            if not context_id:
                eprint(
                    f"Error: no context definition found with developerName "
                    f"'{args.developer_name}' in org '{args.target_org}'."
                )
                return 1
        defn = connect_get(
            f"connect/context-definitions/{context_id}", args.target_org, args.api_version
        )
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    if isinstance(defn, list):
        defn = defn[0] if defn and isinstance(defn[0], dict) else {}
    if not isinstance(defn, dict) or not defn:
        eprint("Error: empty or unexpected response for the context definition.")
        return 1
    if is_refusal(defn):  # an unknown id is answered with HTTP 200
        eprint(f"Error: the org returned no context definition '{context_id}': {json.dumps(defn)[:500]}")
        return 1
    defn = show_stored_bindings(defn, args.target_org, args.api_version)

    if args.json:
        print(json.dumps(defn, indent=2))
        return 0

    _print_human(defn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
