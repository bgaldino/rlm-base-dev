#!/usr/bin/env python3
"""List, read, create, update and delete saved Context Definition filters.

A saved filter (``ContextDefinitionFilter``) trims what a context returns by node:
conditions, one sort and a limit. DocGen applies one per template (``ContextFilterName``)
*before* any DPE transformation. The Connect resource is
``/connect/context-definitions/{id}/context-filters`` (GET, POST) and ``.../{filterId}``
(GET, PATCH, DELETE); see ``skills/data-processing-engine/references/context-service-transforms.md``
-> *Context filters* for the measured behavior.

``--spec`` is JSON keyed by context node name (read from a file, or ``-`` for stdin)::

    {"Child": {
        "filter": {"all": [
            {"attribute": "Status",  "operator": "EQUALS", "value": "Active"},
            {"attribute": "Amount", "operator": "GT_EQ", "value": 5000, "type": "CURRENCY"}]},
        "sort":  [{"attribute": "Amount", "ascending": false}],
        "limit": 3}}

``filter`` is one condition, ``{"all": [...]}`` (AND) or ``{"any": [...]}`` (OR); groups nest.
``type`` is the attribute's data type (default ``STRING``) and must match it; numbers go in as
JSON numbers. ``"values": [...]`` replaces ``value`` for ``IN``. Operators seen to work:
EQUALS, NOT_EQUALS, IN, GT, GT_EQ, LT, LT_EQ. A condition on the root node gates the whole document.

Writes are read back from the org and compared; a mismatch exits 1.

Usage:
    python scripts/context_service/definition/manage_context_filter.py \\
        --target-org <sf_alias_or_username> --context <DeveloperName> --list
    ... --get <FilterApiName>
    ... --create <FilterApiName> --spec spec.json [--description TEXT]
    ... --update <FilterApiName> --spec spec.json
    ... --delete <FilterApiName>
    ... --dry-run      # print the request; send nothing
"""

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.context_service._client import (  # noqa: E402
    ContextClientError,
    connect_get,
    connect_request,
    definition_developer_name,
    eprint,
    normalize_definition_list,
)

_ROOT_KEYS = {"filter", "sort", "limit"}


def build_condition(node: Dict[str, Any]) -> Dict[str, Any]:
    """Compile one spec condition (single, ``all`` or ``any``) into the filter JSON."""
    if "all" in node or "any" in node:
        key = "all" if "all" in node else "any"
        if "all" in node and "any" in node:
            raise ValueError("a group takes either 'all' or 'any', not both")
        kids = node[key]
        if not isinstance(kids, list) or not kids:
            raise ValueError(f"'{key}' needs a non-empty list of conditions")
        return {"composite": True, "logicalOperator": "AND" if key == "all" else "OR",
                "underlyingConditions": [build_condition(k) for k in kids]}
    for req in ("attribute", "operator"):
        if not node.get(req):
            raise ValueError(f"condition missing '{req}': {node}")
    typ = str(node.get("type", "STRING")).upper()
    if "values" in node:
        operands = [{"value": v, "type": typ} for v in node["values"]]
    elif "value" in node:
        operands = [{"value": node["value"], "type": typ}]
    else:
        raise ValueError(f"condition needs 'value' or 'values': {node}")
    return {"attribute": node["attribute"], "operator": node["operator"], "operands": operands}


def build_filters_per_node(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Compile the whole spec into the ``filtersPerNode`` object (not yet stringified)."""
    if not isinstance(spec, dict) or not spec:
        raise ValueError("spec must be a non-empty object keyed by node name")
    out: Dict[str, Any] = {}
    for nodename, body in spec.items():
        extra = set(body) - _ROOT_KEYS
        if extra:
            raise ValueError(f"node {nodename}: unknown keys {sorted(extra)}")
        node: Dict[str, Any] = {}
        if body.get("filter"):
            node["filterCondition"] = build_condition(body["filter"])
        if body.get("sort"):
            if "limit" not in body:
                raise ValueError(f"node {nodename}: a sort needs a limit (use a high one to keep all rows)")
            node["orderByConditions"] = [
                {"orderByAttribute": s["attribute"], "ascending": bool(s.get("ascending", True)),
                 "nullsFirst": bool(s.get("nullsFirst", False))} for s in body["sort"]]
        if "limit" in body:
            node["limit"] = str(body["limit"])
        if not node:
            raise ValueError(f"node {nodename}: give at least a filter, sort or limit")
        out[nodename] = node
    return out


def parse_filters_per_node(raw: str) -> Dict[str, Any]:
    """Parse ``filtersPerNode`` as returned by GET (a JSON string, HTML-escaped)."""
    return json.loads(html.unescape(raw))


def _norm(obj: Any) -> Any:
    """Canonical form for comparison: limits as strings, numbers as floats."""
    if isinstance(obj, dict):
        return {k: (str(v) if k == "limit" else _norm(v)) for k, v in obj.items()
                if not (k == "composite" and v is False)}
    if isinstance(obj, list):
        return [_norm(v) for v in obj]
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return float(obj)
    return obj


def same_filters(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return _norm(a) == _norm(b)


def _resolve(context: str, org: str) -> Dict[str, Any]:
    for d in normalize_definition_list(connect_get("/connect/context-definitions", org)):
        if definition_developer_name(d) == context or d.get("contextDefinitionId") == context:
            return d
    raise ContextClientError(f"context definition {context!r} not found")


def _base(ctx_id: str) -> str:
    return f"connect/context-definitions/{ctx_id}/context-filters"


def list_filters(ctx_id: str, org: str) -> List[Dict[str, Any]]:
    return connect_get(_base(ctx_id), org).get("contextDefinitionFilterList", [])


def find_filter(ctx_id: str, org: str, api_name: str) -> Optional[Dict[str, Any]]:
    return next((f for f in list_filters(ctx_id, org) if f.get("filterApiName") == api_name), None)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--target-org", required=True,
                   help="SF CLI alias or username - NOT the CCI alias.")
    p.add_argument("--context", required=True, help="ContextDefinition DeveloperName (or 11O id).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--get", metavar="API_NAME")
    g.add_argument("--create", metavar="API_NAME")
    g.add_argument("--update", metavar="API_NAME")
    g.add_argument("--delete", metavar="API_NAME")
    p.add_argument("--spec", help="Spec JSON file, or '-' for stdin (create/update).")
    p.add_argument("--description")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    org = a.target_org
    try:
        d = _resolve(a.context, org)
        ctx_id = d["contextDefinitionId"]
        if a.list:
            for f in list_filters(ctx_id, org):
                nodes = ",".join(parse_filters_per_node(f["filtersPerNode"]))
                print(f"{f['filterApiName']}\t{f['contextDefinitionFilterId']}\tnodes={nodes}")
            return 0
        name = a.get or a.create or a.update or a.delete
        existing = find_filter(ctx_id, org, name)
        if a.get:
            if not existing:
                eprint(f"no filter {name!r}")
                return 1
            print(json.dumps(parse_filters_per_node(existing["filtersPerNode"]), indent=2))
            return 0
        if a.delete:
            if not existing:
                eprint(f"no filter {name!r}")
                return 1
            connect_request("DELETE", f"{_base(ctx_id)}/{existing['contextDefinitionFilterId']}",
                            target_org=org, dry_run=a.dry_run)
            if not a.dry_run and find_filter(ctx_id, org, name):
                eprint("read-back: filter still present after DELETE")
                return 1
            print(f"deleted {name}")
            return 0
        if not a.spec:
            p.error("--spec is required for create/update")
        spec = json.load(sys.stdin if a.spec == "-" else open(a.spec))
        want = build_filters_per_node(spec)
        if a.create and existing:
            eprint(f"filter {name!r} already exists; use --update")
            return 1
        if a.update and not existing:
            eprint(f"no filter {name!r}; use --create")
            return 1
        version = d.get("activeVersionId") or (existing or {}).get("contextDefinitionVersionId")
        if not version:
            eprint("definition has no active version id; activate it or pass an existing filter")
            return 1
        body = {"filterApiName": name, "filterName": name, "contextDefinitionVersionId": version,
                "filtersPerNode": json.dumps(want)}
        if a.description:
            body["description"] = a.description
        if a.create:
            connect_request("POST", _base(ctx_id), {"filters": [body]}, target_org=org, dry_run=a.dry_run)
        else:
            connect_request("PATCH", f"{_base(ctx_id)}/{existing['contextDefinitionFilterId']}", body,
                            target_org=org, dry_run=a.dry_run)
        if a.dry_run:
            return 0
        got = find_filter(ctx_id, org, name)
        if not got or not same_filters(parse_filters_per_node(got["filtersPerNode"]), want):
            eprint("read-back: stored filter differs from what was sent")
            return 1
        print(f"{'created' if a.create else 'updated'} {name} ({got['contextDefinitionFilterId']}): read-back matches")
        return 0
    except (ContextClientError, ValueError, OSError) as exc:
        eprint(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
