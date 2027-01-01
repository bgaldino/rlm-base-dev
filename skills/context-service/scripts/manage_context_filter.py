#!/usr/bin/env python3
"""List, read, create, update and delete the saved filters of a Context Definition.

A saved filter trims what a context returns, by node: conditions, a sort and a limit. DocGen applies the one that a
template names (``ContextFilterName``), before any transformation. The rules and the measured operators are in
``skills/context-service/references/context-filters.md``.

``--spec`` is JSON keyed by context node name (a file, or ``-`` for stdin)::

    {"QuoteLine": {
        "filter": {"all": [
            {"attribute": "ProductType", "operator": "EQUALS", "value": "Recurring"},
            {"attribute": "Amount", "operator": "GT_EQ", "value": 5000, "type": "CURRENCY"}]},
        "sort":  [{"attribute": "Amount", "ascending": false}],
        "limit": 3}}

``filter`` is one condition, ``{"all": [...]}`` (AND) or ``{"any": [...]}`` (OR); groups nest. ``type`` is the
attribute's data type (default ``STRING``) and must match it; numbers go in as JSON numbers. ``"values": [...]``
replaces ``value`` for ``IN``.

``--update`` replaces the conditions and keeps the display name and the description unless you give new ones. Each write
is read back and compared.

Org access: deletes.

Exit codes: 0 done, listed or previewed; 1 a call failed, no such filter, or the read-back differs; 2 wrong options,
an unusable --spec, no ``sf`` CLI, or no connection or sign-in to the org. A connection or
sign-in lost after a write was sent gives 1. ``--create`` and ``--update`` are done when a later GET of the filter
matches what was asked; the body of the PATCH's own answer is not read.

Usage:
    python3 "<skill_dir>/scripts/manage_context_filter.py" \\
        --target-org <sf_alias_or_username> --context <DeveloperName> --list
    ... --get <FilterApiName>
    ... --create <FilterApiName> --spec spec.json [--label TEXT] [--description TEXT]
    ... --update <FilterApiName> --spec spec.json [--label TEXT] [--description TEXT]
    ... --delete <FilterApiName> --confirm     # without it, a preview
    ... --dry-run      # only read: print the request of a create or update, or the preview of a delete
"""

import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from context_service._client import (  # noqa: E402
        raise_if_refused,
        ContextClientError,
        CommandArgumentParser,
        exit_code,
        OneOrg,
        connect_get,
        connect_request,
        raise_if_refused,
        definition_developer_name,
        eprint,
        normalize_definition_list,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode

_ROOT_KEYS = {"filter", "sort", "limit"}
_CONDITION_KEYS = {"attribute", "operator", "value", "values", "type"}
_SORT_KEYS = {"attribute", "ascending", "nullsFirst"}


def _only(obj: Any, allowed: set, what: str) -> None:
    """Refuse what would otherwise be dropped without a word."""
    if not isinstance(obj, dict):
        raise ValueError(f"{what} must be an object: {obj!r}")
    extra = set(obj) - allowed
    if extra:
        raise ValueError(f"{what}: unknown keys {sorted(extra)}")


def build_condition(node: Dict[str, Any]) -> Dict[str, Any]:
    """Compile one spec condition (single, ``all`` or ``any``) into the filter JSON."""
    _only(node, _CONDITION_KEYS | {"all", "any"}, "condition")
    if "all" in node or "any" in node:
        key = "all" if "all" in node else "any"
        if "all" in node and "any" in node:
            raise ValueError("a group takes either 'all' or 'any', not both")
        _only(node, {key}, f"'{key}' group")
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
        if "value" in node or not isinstance(node["values"], list) or not node["values"]:
            raise ValueError(f"'values' must be a non-empty list, without 'value': {node}")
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
        _only(body, _ROOT_KEYS, f"node {nodename}")
        node: Dict[str, Any] = {}
        if "filter" in body:
            node["filterCondition"] = build_condition(body["filter"])
        if body.get("sort"):
            if "limit" not in body:
                raise ValueError(f"node {nodename}: a sort needs a limit (use a high one to keep all rows)")
            for s in body["sort"]:
                _only(s, _SORT_KEYS, f"node {nodename}: sort")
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
    raise ContextClientError(f"no active context definition {context!r} (a deactivated one is not listed)")


def _base(ctx_id: str) -> str:
    return f"connect/context-definitions/{ctx_id}/context-filters"


def list_filters(ctx_id: str, org: str) -> List[Dict[str, Any]]:
    return connect_get(_base(ctx_id), org).get("contextDefinitionFilterList", [])


def find_filter(ctx_id: str, org: str, api_name: str) -> Optional[Dict[str, Any]]:
    return next((f for f in list_filters(ctx_id, org) if f.get("filterApiName") == api_name), None)


def save(ctx: Dict[str, Any], org: str, name: str, existing: Optional[Dict[str, Any]], want: Dict[str, Any],
         label: Optional[str], description: Optional[str], dry_run: bool) -> str:
    """Create or update one filter and read it back; one line on the outcome."""
    ctx_id, old = ctx["contextDefinitionId"], existing or {}
    version = ctx.get("activeVersionId") or old.get("contextDefinitionVersionId")
    if not version:
        raise ContextClientError("the definition has no active version, which a new filter needs")
    body = {"filterApiName": name, "filterName": label or html.unescape(old.get("filterName") or name),
            "contextDefinitionVersionId": version, "filtersPerNode": json.dumps(want)}
    text = description if description is not None else html.unescape(old.get("description") or "")
    if text or old.get("description"):
        body["description"] = text
    filter_id = old.get("contextDefinitionFilterId")
    if existing:
        raise_if_refused(connect_request("PATCH", f"{_base(ctx_id)}/{filter_id}", body, target_org=org, dry_run=dry_run),
                         f"update the filter {name}")
    else:
        answer = connect_request("POST", _base(ctx_id), {"filters": [body]}, target_org=org, dry_run=dry_run)
        filter_id = next((f.get("contextDefinitionFilterId") for f in answer.get("contextDefinitionFilterList") or []), None)
    if dry_run:
        return f"[preview] {name}: no write was sent"
    if not filter_id:
        raise ContextClientError(f"read-back: the org gave no id for {name}")
    # By id: after writes at the same time the list can omit a filter until the next write.
    got = connect_get(f"{_base(ctx_id)}/{filter_id}", org)
    if not got.get("filtersPerNode"):
        raise ContextClientError(f"read-back: {name} is not in the org")
    differs = [k for k in ("filterName", "description") if html.unescape(got.get(k) or "") != body.get(k, "")]
    if not same_filters(parse_filters_per_node(got["filtersPerNode"]), want):
        differs.append("filtersPerNode")
    if differs:
        raise ContextClientError(f"read-back: {', '.join(differs)} of {name} differ from what was sent")
    return f"{'updated' if existing else 'created'} {name} in {org}: read-back matches"


def main(argv=None) -> int:
    p = CommandArgumentParser(description=__doc__)
    p.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username, NOT the CCI alias.")
    p.add_argument("--context", required=True, help="ContextDefinition DeveloperName or id.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--get", metavar="API_NAME")
    g.add_argument("--create", metavar="API_NAME")
    g.add_argument("--update", metavar="API_NAME")
    g.add_argument("--delete", metavar="API_NAME")
    p.add_argument("--spec", help="Spec JSON file, or '-' for stdin (create, update).")
    p.add_argument("--label", help="Display name (create, update).")
    p.add_argument("--description", help="Description (create, update).")
    p.add_argument("--confirm", action="store_true", help="REQUIRED to delete; without it --delete only previews.")
    p.add_argument("--dry-run", action="store_true", help="Change nothing: print the request of a create or update, or the preview of a delete.")
    a = p.parse_args(argv)
    org, want = a.target_org, None
    if a.create or a.update:
        if not a.spec:
            p.error("--create and --update need --spec")
        try:
            want = build_filters_per_node(json.loads(sys.stdin.read() if a.spec == "-" else Path(a.spec).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            p.error(f"--spec: {exc}")
    eprint(f"Org: {org}")
    wrote = False  # a write was sent, whatever came of it; the reads before it show a missing sign-in
    try:
        ctx = _resolve(a.context, org)
        ctx_id = ctx["contextDefinitionId"]
        if a.list:
            for f in list_filters(ctx_id, org):
                print(f"{f['filterApiName']}\t{f['contextDefinitionFilterId']}\t"
                      f"nodes={','.join(parse_filters_per_node(f['filtersPerNode']))}")
            return 0
        name = a.get or a.create or a.update or a.delete
        existing = find_filter(ctx_id, org, name)
        if a.create and existing:
            raise ContextClientError(f"filter {name!r} already exists; use --update")
        if not a.create and not existing:
            raise ContextClientError(f"no filter {name!r} in {a.context}")
        if a.get:
            print(json.dumps(parse_filters_per_node(existing["filtersPerNode"]), indent=2))
        elif a.delete:
            if a.dry_run or not a.confirm:
                print(f"[preview] would delete {name} from {a.context} in {org}. Pass --confirm to delete it.")
                return 0
            by_id = f"{_base(ctx_id)}/{existing['contextDefinitionFilterId']}"
            wrote = True
            raise_if_refused(connect_request("DELETE", by_id, target_org=org), f"delete {name}")
            # By id, since the list can omit a stored filter. A filter that is gone answers isSuccess false.
            if connect_get(by_id, org).get("isSuccess") is not False:
                raise ContextClientError(f"read-back: {name} is still in the org")
            print(f"deleted {name} from {a.context} in {org}")
        else:
            wrote = not a.dry_run
            print(save(ctx, org, name, existing, want, a.label, a.description, a.dry_run))
        return 0
    except (ContextClientError, ValueError) as exc:
        eprint(f"ERROR: {exc}")
        return exit_code(exc) if isinstance(exc, ContextClientError) and not wrote else 1


if __name__ == "__main__":
    sys.exit(main())
