#!/usr/bin/env python3
"""What a context definition stores that the Connect GET of it does not show.

Two parts of the stored state do not come back from
``GET connect/context-definitions/{id}`` (measured on 264, API v68.0, 2026-12-24):

* a **field binding** is left out when the running user has no access to a field it names, and
  one was left out for an administrator and shown later without having changed. The
  attribute mapping comes back with an empty ``contextAttrHydrationDetailList``, like one that
  is bound to nothing, or without the hop that names the field;
* a node mapping's **MappedContextDefinition** is reported once per *context mapping*, as soon
  as any of its node mappings has one.

Both can be read with SOQL: the bindings as the child records of ``ContextAttributeMapping`` (a
list of ``ContextAttrHydrationDetail`` itself returns no rows), the definition on
``ContextNodeMapping``. A caller that writes must decide from these, not from the GET alone.

``soql`` is any callable that takes a query and returns every record of the answer.
"""

import copy
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import _client

Soql = Callable[[str], List[Dict[str, Any]]]

#: Set on an attribute mapping whose stored binding the GET does not show in full; the value
#: describes the stored binding (``QuoteLineItem.Covered_Asset__c``).
NOT_SHOWN = "bindingNotShown"

_IDS_PER_QUERY = 200  # an IN list travels in the URL


def not_shown_text(binding: str) -> str:
    return (f"{binding}, which the definition read does not show "
            f"(does the running user have access to every field it names?)")


def describe_hydration(entries: List[Dict[str, Any]]) -> str:
    """``Quote.OpportunityId -> Opportunity.Name`` for GET-shape hydration entries.

    Every entry and every child is named, so a binding with more than the one chain a
    rule can ask for never reads as equal to it.
    """
    def one(entry: Dict[str, Any]) -> str:
        text = f"{entry.get('sObjectDomain')}.{entry.get('queryAttribute')}"
        children = entry.get("childDetails") or []
        return f"{text} -> {describe_hydration(children)}" if children else text

    return " and ".join(one(entry) for entry in entries)


def with_stored_bindings(
    detail: Dict[str, Any], soql: Soql, node_mapping_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Return ``detail`` with every attribute mapping's binding as it is stored.

    Covers the given node mappings, or all of them. A binding the GET shows in full is left as
    it came; any other is filled in, in the GET's shape, and marked :data:`NOT_SHOWN`. Raises
    when the stored rows do not account for what the GET shows, because an empty binding could
    then be a hidden one.
    """
    wanted = None if node_mapping_ids is None else set(node_mapping_ids)
    detail = copy.deepcopy(detail)
    rows: Dict[str, List[Dict[str, Any]]] = {}
    for mapping in _client.active_version(detail).get("contextMappings") or []:
        for node_map in (mapping.get("contextNodeMappings") if isinstance(mapping, dict) else None) or []:
            nm_id = node_map.get("contextNodeMappingId") if isinstance(node_map, dict) else None
            # A standard definition is addressed by path and has no rows in the org.
            if not nm_id or "/" in nm_id or (wanted is not None and nm_id not in wanted):
                continue
            attr_maps = node_map.get("attributeMappings") or []
            if isinstance(attr_maps, dict):
                attr_maps = attr_maps.get("contextAttributeMappings") or []
            if attr_maps:
                rows[nm_id] = [a for a in attr_maps if isinstance(a, dict)]
    if not rows:
        return detail

    stored: Dict[str, List[Dict[str, Any]]] = {}
    for record in _by_ids(
        soql, "SELECT Id, (SELECT Id, ObjectName, QueryAttribute, ParentHydrationDetailId "
              "FROM ContextAttrHydrationDetails) FROM ContextAttributeMapping "
              "WHERE ContextNodeMappingId IN", rows,
    ):
        stored[record.get("Id")] = _hydration_tree(record.get("ContextAttrHydrationDetails"))

    unaccounted = []
    for attr_map in (row for node_rows in rows.values() for row in node_rows):
        shown = attr_map.get("contextAttrHydrationDetailList") or []
        entries = stored.get(attr_map.get("contextAttributeMappingId"))
        if entries is None or not _paths(shown) <= _paths(entries):
            unaccounted.append(str(attr_map.get("contextAttributeName")))
        elif _paths(shown) != _paths(entries):
            attr_map["contextAttrHydrationDetailList"] = entries
            attr_map[NOT_SHOWN] = describe_hydration(entries)
    if unaccounted:
        raise _client.ContextClientError(
            f"Cannot tell what is bound: the stored attribute mappings do not match the "
            f"definition read for {', '.join(sorted(unaccounted)[:10])}"
            f"{' and others' if len(unaccounted) > 10 else ''}. The definition may have changed "
            f"during the run, or the running user cannot query ContextAttributeMapping."
        )
    return detail


def show_stored_bindings(detail: Dict[str, Any], target_org: str, api_version: str) -> Dict[str, Any]:
    """:func:`with_stored_bindings` for a read-only script: warns on stderr when it cannot tell."""
    if str(detail.get("contextDefinitionId") or "").endswith("__stdctx"):
        _client.eprint("Note: a standard definition stores no rows in the org, so a binding to a field this user "
                       "has no access to may show as not bound.")
    try:
        return with_stored_bindings(
            detail, lambda query: _client.soql_query(query, target_org=target_org, api_version=api_version))
    except _client.ContextClientError as error:
        _client.eprint(f"Warning: an attribute shown as not bound may be bound: {error}")
        return detail


def mapped_definitions(node_mapping_ids: Iterable[str], soql: Soql) -> Dict[str, Optional[str]]:
    """``contextNodeMappingId`` -> its stored ``MappedContextDefinition`` (None when empty)."""
    ids = sorted(set(node_mapping_ids))
    found = {
        record.get("Id"): record.get("MappedContextDefinition") for record in _by_ids(
            soql, "SELECT Id, MappedContextDefinition FROM ContextNodeMapping WHERE Id IN", ids)
    }
    missing = [i for i in ids if i not in found]
    if missing:
        raise _client.ContextClientError(
            f"Cannot read the stored MappedContextDefinition of ContextNodeMapping {', '.join(missing)}.")
    return found


def _by_ids(soql: Soql, select: str, ids: Iterable[str]) -> Iterable[Dict[str, Any]]:
    ids = sorted(ids)
    for start in range(0, len(ids), _IDS_PER_QUERY):
        quoted = ", ".join(f"'{_client.soql_literal(i)}'" for i in ids[start:start + _IDS_PER_QUERY])
        yield from soql(f"{select} ({quoted})")


def _hydration_tree(children: Any) -> List[Dict[str, Any]]:
    """The child records of one attribute mapping, nested as the GET nests them."""
    records = (children or {}).get("records") or []

    def under(parent_id: Optional[str]) -> List[Dict[str, Any]]:
        return [{
            "contextAttrHydrationDetailId": r.get("Id"), "sObjectDomain": r.get("ObjectName"),
            "queryAttribute": r.get("QueryAttribute"), "childDetails": under(r.get("Id")),
        } for r in records if r.get("ParentHydrationDetailId") == parent_id]

    return under(None)


def _paths(entries: List[Dict[str, Any]], above: Tuple[str, ...] = ()) -> set:
    """Every hop as the chain that leads to it, so that order and letter case do not count."""
    out = set()
    for entry in entries:
        path = above + (f"{entry.get('sObjectDomain')}.{entry.get('queryAttribute')}".casefold(),)
        out |= {path} | _paths(entry.get("childDetails") or [], path)
    return out
