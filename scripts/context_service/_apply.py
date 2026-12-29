#!/usr/bin/env python3
"""Orchestration sequencer for the Context Service mutation scripts.

Holds the **parity-critical ordering** that ``tasks/rlm_context_service.py``
uses to apply a plan (``_run_plan_for_context`` / ``_run_create_flow``), but
built on the standalone ``sf``-CLI transport (``_client``) and the pure payload
library (``_payload``) instead of CumulusCI internals. No ``cumulusci`` import.

Transport is injected via a small :class:`Transport` adapter so the ordering can
be unit-tested with a fake (no org). The default adapter binds ``_client`` to a
target org / api version / dry-run flag.

Endpoint paths come from ``_endpoints`` (confirmed against the public Context
Service REST reference). SObject-REST-only operations (MappedContextDefinition,
IsTransient, traversal hydration) go through ``Transport.sobject`` /
``Transport.soql``.
"""

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import _client
from . import _endpoints as ep
from . import _payload
from ._client import Transport  # re-exported here for back-compat with callers
from ._stored import (
    NOT_SHOWN,
    describe_hydration,
    mapped_definitions,
    not_shown_text,
    with_stored_bindings,
)

# Error codes that mean the platform did not do what was asked. After any other, a server error for one, it may have.
_REFUSALS = re.compile(r"REFUSED|RECORD_UPDATE_FAILED|NOT_FOUND|REQUEST_LIMIT_EXCEEDED|UNABLE_TO_LOCK_ROW|JSON_PARSER_ERROR"
                       r"|API_DISABLED_FOR_ORG|INVALID_\w+|INSUFFICIENT_ACCESS\w*")


# --------------------------------------------------------------------------- #
# Orchestrator
# --------------------------------------------------------------------------- #

class ContextApplier:
    """Apply an additive context plan (or create a new definition) to an org.

    Mirrors ``ManageContextDefinition._run_plan_for_context`` /
    ``_run_create_flow``.
    """

    def __init__(self, transport: Transport, logger: Callable[..., None] = None):
        self.t = transport
        self.log = logger or transport.logger
        self.dry_run = transport.dry_run
        # Set by ``apply_plan`` from its ``deactivate_before`` kwarg; consulted
        # by ``_guard_active_for_patch`` at each hazard point (see P2 in
        # .claude/plans/context-service-followup-fixes.md).
        self._deactivate_first = False
        self._left_inactive: List[str] = []  # what this run deactivated and has not activated again
        self._written: List[str] = []  # what this run wrote, activation aside

    # ---- writes ----------------------------------------------------------- #

    def _write(self, method: str, path: str, body: Any) -> Any:
        """One write; a failure that the org reports in an HTTP 200 answer raises like any other."""
        return self._accepted(f"{method} {path}", self.t.request(method, path, body))

    def _write_record(self, method: str, sobject: str, record_id: Optional[str], body: Dict[str, Any]) -> Any:
        return self._accepted(f"{method} sobjects/{sobject}", self.t.sobject(method, sobject, record_id, body))

    def _accepted(self, what: str, answer: Any) -> Any:
        if _client.is_refusal(answer):
            codes = [e["errorCode"] for e in (answer if isinstance(answer, list) else [answer])
                     if isinstance(e, dict) and e.get("errorCode")]
            raise _client.ContextClientError(f"The org refused {what}: {answer}", error_codes=codes or ["REFUSED"],
                                             body=json.dumps(answer), returncode=0)
        if not self.dry_run:
            self._written.append(what)
        return answer

    # ---- definition resolution / creation -------------------------------- #

    def resolve_definition_id(self, developer_name: str) -> Optional[str]:
        """Find a definition id by developerName (list, then direct lookup).

        None means that the org said there is no such definition. Any other failure raises: the caller would
        create a second definition, or report that there is none.
        """
        not_listed = None
        try:
            resp = self.t.request("GET", f"{ep.DEFINITION_COLLECTION}?includeInactive=true")
            listed = _client.listed_definition_id(resp, developer_name)
            if listed:
                return listed
            if listed == "":
                not_listed = _client.ContextClientError(_client.no_id_text(developer_name))
        except _client.ContextClientError as exc:
            not_listed = exc
        context_id = self._look_up_definition_id(developer_name)
        if not context_id and not_listed:
            raise not_listed
        return context_id

    def _look_up_definition_id(self, developer_name: str) -> Optional[str]:
        """The direct lookup, which answers an unknown name with a stub."""
        try:
            direct = self.t.request(
                "GET", ep.DEFINITION_ITEM.format(context_definition_id=developer_name)
            )
        except _client.ContextClientError as exc:
            if _client.says_no_such_definition(exc.body, developer_name, successful=False):
                return None
            raise
        if not _client.is_refusal(direct) and isinstance(direct, dict) and direct.get("contextDefinitionId"):
            return direct["contextDefinitionId"]
        if _client.says_no_such_definition(direct, developer_name, successful=True):
            return None
        raise _client.ContextClientError(
            f"The lookup of context definition {developer_name} neither returned it nor said there is none: {direct}")

    def create_definition(self, plan: Dict[str, Any]) -> Optional[str]:
        """POST a create payload; recover the id on DUPLICATE_VALUE alone (with HTTP 200: skip).

        Mirrors ``_create_context_definition_record`` +
        ``ExtendStandardContext._recover_context_id`` (DUPLICATE_VALUE) and the
        ``allow_skip_if_unavailable`` UNKNOWN_EXCEPTION skip.
        """
        payload = _payload.build_create_payload(plan)
        self.log(f"Creating context definition: {payload.get('developerName')}")
        try:
            resp = self._write("POST", ep.DEFINITION_COLLECTION, payload)
        except _client.ContextClientError as exc:
            code = _client.only_error_code(exc.body)
            if code == "UNKNOWN_EXCEPTION":
                # Base context not provisioned on this edition.
                if _payload.as_bool(plan.get("allow_skip_if_unavailable")):
                    self.log(
                        f"Base context definition not available for "
                        f"'{plan.get('developerName')}'; skipping "
                        f"(allow_skip_if_unavailable)."
                    )
                    return None
                raise
            if code == "DUPLICATE_VALUE" and exc.returncode == 0:  # in an HTTP 200 body
                self.log(f"Context definition '{plan.get('developerName')}' already exists; skipping this entry.")
                return None
            if code == "DUPLICATE_VALUE":
                self.log(
                    f"Context definition '{plan.get('developerName')}' already "
                    f"exists; recovering id."
                )
                context_id = self.resolve_definition_id(plan.get("developerName"))
                if context_id:
                    return context_id
            raise
        if self.dry_run:
            return "dry-run-id"
        if isinstance(resp, dict):
            ctx_id = resp.get("contextDefinitionId") or resp.get("id")
            if ctx_id:
                return ctx_id
        raise _client.ContextClientError(
            f"The answer to creating {payload.get('developerName')} has no contextDefinitionId: {resp}")

    def fetch_detail(self, context_id: str) -> Dict[str, Any]:
        resp = self.t.request(
            "GET", ep.DEFINITION_ITEM.format(context_definition_id=context_id)
        )
        if _client.is_refusal(resp):
            raise _client.ContextClientError(f"The org did not return context definition {context_id}: {resp}")
        if isinstance(resp, list):
            return resp[0] if len(resp) == 1 and isinstance(resp[0], dict) else {}
        return resp or {}

    # ---- low-level writers (port of the task's _post_* / _patch_* ) ------- #

    def _create_nodes_hierarchical(
        self, context_id: str, node_defs: List[Dict[str, Any]],
        existing_detail: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Port of ``_create_context_nodes_hierarchical`` (parent-first, capture ids).

        Node POSTs are topologically ordered so an in-plan parent is always
        created — and its id captured — before any child that references it.
        Without this, a plan that declared a child *before* its parent (which
        the offline validator accepts — it only checks the parent name exists
        somewhere) would POST the child with no ``parentNodeId``, silently
        creating it as a root. If, in a real apply, an in-plan parent's id is
        still unresolved after ordering + re-fetch, that is a genuine failure
        and we raise rather than mis-root the child. A parent that is neither in
        this batch nor in ``existing_detail`` (where an inherited one is) is
        refused before a node is written. Dry-run POSTs never return ids, so
        the parent link is expected to be absent there — logged, never raised.
        """
        node_id_by_name: Dict[str, str] = {}
        if existing_detail:
            node_id_by_name.update(_index_node_ids(existing_detail))
        path = ep.NODE_COLLECTION.format(context_definition_id=context_id)
        ordered_defs = _order_nodes_parent_first(
            node_defs, known_parents=set(node_id_by_name)
        )
        if not self.dry_run:
            _refuse_unknown_parents(ordered_defs, set(node_id_by_name))
        batch_names = {
            n.get("name") for n in ordered_defs
            if isinstance(n, dict) and n.get("name")
        }
        for node_def in ordered_defs:
            if not isinstance(node_def, dict):
                continue
            node_name = node_def.get("name")
            if not node_name:
                raise ValueError(f"contextNodeDefinitions entry missing 'name': {node_def}")
            node_payload = {"name": node_name}
            parent_name = node_def.get("parentNodeName")
            if parent_name:
                parent_id = node_id_by_name.get(parent_name)
                if parent_id:
                    node_payload["parentNodeId"] = parent_id
                elif parent_name in batch_names and not self.dry_run:
                    # Parent is declared in this plan but its id never
                    # resolved — POSTing now would silently create a root and
                    # corrupt the hierarchy. Fail loudly instead.
                    raise _client.ContextClientError(
                        f"Cannot link node '{node_name}' to its declared parent "
                        f"'{parent_name}': the parent was not created successfully "
                        f"(no contextNodeId captured). Aborting to avoid silently "
                        f"creating '{node_name}' as a root."
                    )
                else:
                    self.log(f"Parent node '{parent_name}' of '{node_name}' has no id yet: this is a dry run."
                             + ("" if parent_name in batch_names else " This entry of the plan does not have it: a real "
                                "run refuses it unless the base or an earlier entry adds it."))
            self.log(f"Creating context node: {node_name}")
            resp = self._write("POST", path, {"contextNodes": [node_payload]})
            if self.dry_run:
                continue
            node_id = _first_created_node_id(resp)
            if node_id:
                node_id_by_name[node_name] = node_id
                continue
            # Fallback: re-fetch to locate the node id.
            detail = self.fetch_detail(context_id)
            found = _index_node_ids(detail).get(node_name)
            if found:
                node_id_by_name[node_name] = found

    def _post_mapping_shells(self, context_id: str, filtered: Dict[str, Any]) -> None:
        self._write(
            "POST", ep.MAPPING_COLLECTION.format(context_definition_id=context_id), filtered
        )

    def _post_attributes(self, attributes: List[Dict[str, Any]]) -> None:
        """Port of ``_post_context_attributes``: group by node id, POST per node."""
        by_node: Dict[str, List[Dict[str, Any]]] = {}
        for attr in attributes:
            if not isinstance(attr, dict):
                continue
            node_id = attr.get("contextNodeId")
            if not node_id:
                continue
            by_node.setdefault(node_id, []).append(
                {k: v for k, v in attr.items() if k != "contextNodeId"}
            )
        for node_id, attrs in by_node.items():
            self._write(
                "POST", ep.ATTRIBUTE_COLLECTION.format(context_node_id=node_id),
                {"contextAttributes": attrs},
            )

    def _post_tags(self, context_id: str, tags: List[Dict[str, Any]]) -> None:
        self._write(
            "POST", ep.TAG_COLLECTION.format(context_definition_id=context_id),
            {"contextTags": tags},
        )

    def _sync_transient(self, updates: List[Dict[str, Any]]) -> None:
        for u in updates:
            self.log(f"Updating ContextAttribute {u['node_name']}.{u['name']} "
                     f"IsTransient={u['is_transient']}")
            self._write_record(
                "PATCH", ep.SOBJECT_CONTEXT_ATTRIBUTE, u["context_attribute_id"],
                {"IsTransient": u["is_transient"]},
            )

    def _apply_mapping_updates(
        self, context_id: str, payload: Dict[str, Any],
        detail: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Port of ``_apply_context_mapping_updates``: split node mappings out to
        the context-node-mappings endpoint; set MappedContextDefinition via
        sObject REST; PATCH the remainder via context-mappings.

        **Siblings on the PATCH branch:** Connect
        ``PATCH context-mappings/{id}/context-node-mappings`` with a
        ``contextAttributeMappings`` list that omits sibling rows was recorded on
        API v67.0 (2026-07-04) as silently deleting them. That was not reproduced
        on 264 (API v68.0, 2026-12-24), where omitted siblings were kept, on
        active and inactive versions, but a row that *is* sent has its hydration
        rewritten from the body.

        So before issuing the PATCH we look up the existing
        ``contextAttributeMappings`` for each target node mapping in the supplied
        ``detail`` snapshot and merge the bound siblings we did not re-emit back into
        the payload, complete. A sibling whose stored binding the GET does not show
        is left out, with a warning, which keeps it where omitted rows are kept (264,
        measured). An id that ``detail`` does not have is refused before any of
        these updates is written (:func:`_refuse_unsafe_rows`), so callers must thread
        the current ``detail`` snapshot in.

        The POST branch (new node mappings) is unaffected; the platform has no
        siblings to lose.
        """
        if not isinstance(payload, dict):
            return
        mappings = payload.get("contextMappings")
        if not isinstance(mappings, list):
            return
        stored = with_stored_bindings(detail, self.t.soql, _node_mapping_ids(mappings)) if detail else None
        _refuse_unsafe_rows(mappings, stored)
        if not self._deactivate_first:
            _refuse_nodes_with_an_edit(mappings, detail)
        existing_children = _existing_node_mapping_children(stored)
        remaining = []
        for mapping in mappings:
            if not isinstance(mapping, dict):
                continue
            context_mapping_id = mapping.get("contextMappingId")
            node_maps = mapping.get("contextNodeMappings")
            if context_mapping_id and node_maps is not None:
                if isinstance(node_maps, dict):
                    node_maps = node_maps.get("contextNodeMappings", [])
                normalized = []
                for node_map in node_maps or []:
                    node_map = _payload.normalize_attribute_mappings(node_map)
                    if isinstance(node_map, dict):
                        node_map = _merge_existing_attribute_mappings(
                            node_map, existing_children, logger=self.log
                        )
                        normalized.append(node_map)
                if normalized:
                    nm_path = ep.NODE_MAPPING_COLLECTION.format(
                        context_mapping_id=context_mapping_id
                    )
                    verb = "PATCH" if any(m.get("contextNodeMappingId") for m in normalized) else "POST"
                    body = {"contextNodeMappings": normalized}
                    # Pre-flight shape check — logs any client-catchable
                    # ``JSON_PARSER_ERROR: Unrecognized field`` or
                    # ``INVALID_DEFINITION: Invalid mapping for given context``
                    # class before we hit the wire. Log-only by design: the
                    # primary builder (``_payload.translate_mapping_rules``)
                    # and the projection helper are the sources of truth; a
                    # flag here means either has drifted from the accept-shape.
                    # Root-node ids let the validator exempt a root mapping's
                    # legitimately-null mappedContextNodeId. Only derivable from
                    # a real detail snapshot; without one, pass None so the check
                    # is skipped rather than risk the false positive (matches the
                    # "no detail supplied -> no new guards" contract above).
                    root_node_ids = (
                        _payload.collect_root_node_ids(detail) if detail else None
                    )
                    violations = validate_node_mapping_patch_shape(
                        body, require_node_shell=(verb == "PATCH"),
                        root_node_ids=root_node_ids,
                    )
                    for v in violations:
                        self.log(
                            f"[shape-check] {verb} node-mappings: {v['path']} — "
                            f"{v['rule']}"
                        )
                    # A shape violation on a PATCH is fatal, not advisory: the
                    # endpoint rewrites every row it is sent, and we have *already*
                    # folded the existing sibling attribute-mappings into ``body``
                    # via ``_merge_existing_attribute_mappings``. A body that has
                    # drifted from the accept-shape could change those siblings, so
                    # refuse to send it and surface the drift instead. POST has no
                    # siblings to lose and the platform
                    # rejects a bad POST loudly, so those stay log-only.
                    if verb == "PATCH" and violations:
                        summary = "; ".join(
                            f"{v['path']}: {v['rule']}" for v in violations
                        )
                        raise _client.ContextClientError(
                            f"Refusing destructive node-mapping PATCH for "
                            f"mappingId={context_mapping_id}: payload failed the "
                            f"accept-shape pre-flight ({len(violations)} "
                            f"violation(s)). The builder or projection has drifted "
                            f"from the PATCH accept-shape; sending it could silently "
                            f"drop sibling attribute-mappings. Violations: {summary}"
                        )
                    self.log(f"{verb} {len(normalized)} node mapping(s) for "
                             f"mappingId={context_mapping_id}")
                    answer = self._write(verb, nm_path, body)
                    mapped_ctx_def = mapping.get("mappedContextDefinitionName")
                    if mapped_ctx_def:
                        for nm_id in _written_node_mapping_ids(normalized, answer, self.dry_run):
                            self._set_mapped_context_definition(nm_id, mapped_ctx_def)
                mapping = _own_fields(mapping)
                if not mapping:
                    continue
            remaining.append(mapping)
        # Only when nothing else is sent: an earlier entry can move the default.
        if remaining and all(_is_the_default_already(mapping, detail) for mapping in remaining):
            self.log(f"{remaining[0].get('name') or remaining[0]['contextMappingId']} is the default mapping already; "
                     "skipping.")
            remaining = []
        if remaining:
            # The remaining branch is a Connect PATCH against
            # context-definitions/{id}/context-mappings — BLOCKED on active
            # (P2 matrix, live-verified 2026-07-04). Guard before mutating.
            self._guard_active_for_patch(
                context_id, detail or {}, "patch context-mappings (metadata)"
            )
            self._patch_context_mappings(context_id, _keep_default(remaining, detail))

    def _patch_context_mappings(self, context_id: str, mappings: List[Dict[str, Any]]) -> None:
        path = ep.MAPPING_COLLECTION.format(context_definition_id=context_id)
        for mapping in mappings:
            if not isinstance(mapping, dict):
                continue
            mapping = {k: v for k, v in mapping.items() if k != "name"}
            self._write("PATCH", path, {"contextMappings": [_payload.strip_none(mapping)]})

    def _set_mapped_context_definition(self, node_mapping_id: str, developer_name: str) -> None:
        self.log(f"Setting MappedContextDefinition={developer_name} on "
                 f"ContextNodeMapping {node_mapping_id}")
        self._write_record(
            "PATCH", ep.SOBJECT_CONTEXT_NODE_MAPPING, node_mapping_id,
            {"MappedContextDefinition": developer_name},
        )

    def _apply_traversal_hydration(
        self, rules: List[Dict[str, Any]], detail: Dict[str, Any]
    ) -> None:
        """Create ContextAttributeMapping + chained ContextAttrHydrationDetail rows
        for relationship-traversal mapping rules, via SObject REST.

        A rule whose two hops already exist writes nothing. Existing hydration is
        read from ``detail`` (the Connect GET), completed from the stored rows
        (``_stored.with_stored_bindings``). A binding that has the rule's
        first hop and nothing under it gets only the missing second hop. A binding to
        anything else is left as it is, and the run raises, naming both.

        The ContextAttributeMapping row is found with one SOQL probe, which is:
          * **node-scoped** — the ContextAttributeMapping probe matches on
            ``ContextInputAttributeName`` *and* ``ContextNodeMappingId``, so a
            same-named attribute on another node/definition can't be mistaken for
            this one and bind hydration to the wrong mapping;
          * **batched** — one ``IN (...)`` query up front instead of one probe per
            rule (the per-rule reads dominated idempotent re-runs);
          * **escaped** — plan-authored ``attr_name`` values go through
            ``_client.soql_literal`` so a stray quote yields a valid literal, not
            malformed SOQL.
        """
        _, attr_index = _payload.collect_context_indexes(detail, {})
        # A hop the GET does not show is stored all the same, and must not be added again.
        detail = with_stored_bindings(detail, self.t.soql, _node_mapping_ids_of_rules(detail, rules))
        _refuse_traversals_from_another_object(detail, rules)

        # Resolve each usable rule to its keys once. A rule whose node mapping
        # can't be resolved is misconfigured for this definition (we could
        # neither scope a match nor create the row), so skip it with a log.
        prepared: List[Dict[str, Any]] = []
        for rule in rules:
            attr_name = rule.get("contextAttribute")
            mapping_name = rule.get("mappingName")
            node_name = rule.get("contextNode")
            s_object = rule.get("sObject")
            s_object_field = rule.get("sObjectField")
            child_s_object = rule.get("childSObject")
            child_s_object_field = rule.get("childSObjectField")
            if not all([attr_name, mapping_name, node_name, s_object, s_object_field,
                        child_s_object, child_s_object_field]):
                continue
            node_mapping_id = _node_mapping_id_for(detail, rule)
            if not node_mapping_id:
                self.log(f"Cannot resolve node mapping for {attr_name} "
                         f"(mapping={mapping_name}, node={node_name}); skipping"
                         + (" (a dry run creates none; a real run binds it if it creates one)."
                            if self.dry_run else "."))
                continue
            prepared.append({
                "attr_name": attr_name, "node_mapping_id": node_mapping_id,
                "attr_id": attr_index.get((node_name, attr_name)),
                "s_object": s_object, "s_object_field": s_object_field,
                "child_s_object": child_s_object,
                "child_s_object_field": child_s_object_field,
            })
        if not prepared:
            return

        # One batched probe for existing ContextAttributeMapping rows, keyed by
        # (attr_name, node_mapping_id), the most recent one first.
        attr_names = sorted({p["attr_name"] for p in prepared})
        nm_ids = sorted({p["node_mapping_id"] for p in prepared})
        cam_by_key: Dict[tuple, List[str]] = {}
        for row in self.t.soql(
            f"SELECT Id,CreatedDate,ContextInputAttributeName,ContextNodeMappingId "
            f"FROM ContextAttributeMapping "
            f"WHERE ContextInputAttributeName IN ({_soql_in(attr_names)}) "
            f"AND ContextNodeMappingId IN ({_soql_in(nm_ids)}) "
            f"ORDER BY CreatedDate DESC"
        ):
            key = (row.get("ContextInputAttributeName"), row.get("ContextNodeMappingId"))
            if row.get("Id"):
                cam_by_key.setdefault(key, []).append(row["Id"])
        existing_hydration = _existing_sobject_hydration(detail)

        # Resolve a keeper ContextAttributeMapping id for each rule, creating the
        # row when absent (creation is per-record; it can't be batched here).
        # A POST that should have succeeded but returns NO ID (the CAM create, or
        # either hydration-detail create below) is a SILENT DROP unless surfaced:
        # the run would otherwise report success while the traversal hydration is
        # missing, discoverable only by a later `--verify`. Accumulate those
        # transient-failure rules and raise a summary at the end (mirrors
        # _mutate.execute_add_mapping, which raises on the same
        # ContextAttrHydrationDetail no-id class). We keep going per-rule so one
        # hiccup does not abort the remaining (recoverable) rules; the summary is
        # "re-run to repair" precisely because these are retryable.
        #
        # An unresolved attr_id is a DIFFERENT class — the plan names an attribute
        # not in this definition (a deterministic authoring error, not a retryable
        # POST failure) — so it is logged and skipped as before, NOT added to
        # `dropped` (a re-run would not fix it, and it must not trip the retry msg).
        dropped: List[str] = []
        conflicts: List[str] = []
        for p in prepared:
            keeper_id = _row_for_traversal(
                cam_by_key.get((p["attr_name"], p["node_mapping_id"])) or [], existing_hydration,
                p["s_object"], p["s_object_field"], p["child_s_object"], p["child_s_object_field"])
            if not keeper_id:
                if not p["attr_id"]:
                    self.log(f"Cannot create ContextAttributeMapping for {p['attr_name']}: "
                             f"attr_id unresolved")
                    p["keeper_id"] = None
                    continue
                cam_resp = self._write_record(
                    "POST", ep.SOBJECT_CONTEXT_ATTRIBUTE_MAPPING, None,
                    {
                        "ContextNodeMappingId": p["node_mapping_id"],
                        "ContextAttributeId": p["attr_id"],
                        "ContextInputAttributeName": p["attr_name"],
                    },
                )
                keeper_id = None if self.dry_run else _record_id(cam_resp)
                if not keeper_id and not self.dry_run:
                    self.log(f"Failed to create ContextAttributeMapping for {p['attr_name']}")
                    dropped.append(p["attr_name"])
            p["keeper_id"] = keeper_id

        if any(p.get("keeper_id") for p in prepared):
            for p in prepared:
                keeper_id = p.get("keeper_id")
                if not keeper_id:
                    continue  # already recorded in `dropped` above (or dry-run)
                existing = existing_hydration.get(keeper_id)
                if existing:
                    state, info = _match_traversal(
                        existing, p["s_object"], p["s_object_field"],
                        p["child_s_object"], p["child_s_object_field"])
                    if state == "present":
                        self.log(f"Traversal hydration already exists for {p['attr_name']}; skipping")
                        continue
                    if state == "different":
                        self.log(f"Not changing {p['attr_name']}: {info}")
                        if not self.dry_run:
                            conflicts.append(f"{p['attr_name']}: {info}")
                        continue
                    parent_id = info
                    self.log(f"Adding the missing second hop for {p['attr_name']}: "
                             f"{p['child_s_object']}.{p['child_s_object_field']}")
                else:
                    self.log(f"Creating traversal hydration for {p['attr_name']}: "
                             f"{p['s_object']}.{p['s_object_field']} -> "
                             f"{p['child_s_object']}.{p['child_s_object_field']}")
                    parent_resp = self._write_record(
                        "POST", ep.SOBJECT_CONTEXT_ATTR_HYDRATION_DETAIL, None,
                        {"ContextAttributeMappingId": keeper_id, "ObjectName": p["s_object"],
                         "QueryAttribute": p["s_object_field"]},
                    )
                    if self.dry_run:
                        continue
                    parent_id = _record_id(parent_resp)
                    if not parent_id:
                        self.log(f"Failed to get parent hydration detail id for {p['attr_name']}")
                        dropped.append(p["attr_name"])
                        continue
                child_resp = self._write_record(
                    "POST", ep.SOBJECT_CONTEXT_ATTR_HYDRATION_DETAIL, None,
                    {"ContextAttributeMappingId": keeper_id, "ObjectName": p["child_s_object"],
                     "QueryAttribute": p["child_s_object_field"], "ParentHydrationDetailId": parent_id},
                )
                if not self.dry_run and not _record_id(child_resp):
                    self.log(f"Failed to create child hydration detail for {p['attr_name']}")
                    dropped.append(p["attr_name"])

        # Surface any silently-dropped rules: the caller must not report success
        # while traversal hydration is missing or differs from the rule. (dry-run
        # populates neither list.)
        problems = []
        if dropped:
            names = ", ".join(sorted(set(dropped)))
            problems.append(
                f"Failed to create traversal hydration for {len(set(dropped))} rule(s): "
                f"{names}. These rules were left without hydration; re-run apply to "
                f"repair (existing rows are skipped idempotently)."
            )
        if conflicts:
            problems.append(
                f"{len(conflicts)} traversal rule(s) differ from the binding the attribute "
                f"already has, which was left as it is: {'; '.join(conflicts)}."
            )
        if problems:
            raise _client.ContextClientError(" ".join(problems))

    def _set_active(self, context_id: str, is_active: bool) -> None:
        """Activate / deactivate a definition (PATCH isActive).

        Live-confirmed platform constraint: deactivation returns
        ``RECORD_UPDATE_FAILED`` when the definition is referenced by an
        Expression Set (e.g. a pricing procedure or DocGen template). We
        re-raise with an actionable note rather than swallowing it, matching the
        CCI task (which lets the error bubble).
        """
        new = not is_active and not self.dry_run and context_id not in self._left_inactive
        if new:
            self._left_inactive.append(context_id)  # also when the answer is lost
        try:
            answer = self.t.request(
                "PATCH", ep.DEFINITION_ITEM.format(context_definition_id=context_id),
                {"isActive": "true" if is_active else "false"},
            )
            if _client.is_refusal(answer):
                raise _client.ContextClientError(f"the org refused to set isActive of {context_id}: {answer}",
                                                 error_codes=["REFUSED"])
        except _client.ContextClientError as exc:
            if new and exc.error_codes and all(_REFUSALS.fullmatch(code) for code in exc.error_codes):
                self._left_inactive.remove(context_id)  # refused: it is as it was
            if not is_active and exc.has_error_code("RECORD_UPDATE_FAILED"):
                raise _client.ContextClientError(
                    f"Cannot deactivate context definition {context_id}: it is "
                    f"referenced by an Expression Set (pricing procedure / DocGen "
                    f"template). Detach or deactivate the referencing Expression "
                    f"Set first, or apply this plan on an org where the definition "
                    f"is not yet wired. Original error:\n{exc}",
                    error_codes=exc.error_codes, body=exc.body, returncode=exc.returncode,
                ) from exc
            raise
        if is_active and context_id in self._left_inactive:
            self._left_inactive.remove(context_id)

    def after_failure(self, reactivate: bool = False) -> None:
        """Say what a failed run had written, and which definitions it may have left inactive.

        With ``reactivate``, first try to activate those.
        """
        if self._written:
            self.log(_client.written_text(self._written))
        for context_id in list(self._left_inactive):
            try:
                if reactivate:
                    self._set_active(context_id, True)
                    self.log(f"Definition {context_id} was activated again.")
                    continue
            except (_client.ContextClientError, KeyboardInterrupt) as exc:
                self.log(f"Activating it again failed: {str(exc) or type(exc).__name__}")
            self.log(f"This run deactivated {context_id} and did not activate it again; check whether it is active: "
                     f"{_client.active_query(context_id)}")

    def _is_active(self, detail: Dict[str, Any]) -> bool:
        return _definition_is_active(detail)

    def _guard_active_for_patch(self, context_id: str, detail: Dict[str, Any],
                                op_label: str) -> Dict[str, Any]:
        """Deactivate (or refuse) before a mutation that the platform blocks on
        an active version.

        Applied at exactly the two apply-path hazard surfaces the P2 matrix
        classifies as **BLOCKED on active**:

          * ``_sync_transient`` — SObject REST PATCH ``ContextAttribute.IsTransient``
          * ``_ensure_default_mapping`` / ``_patch_context_mappings`` — Connect
            PATCH ``context-definitions/{id}/context-mappings``

        Other surfaces reached from ``_run_additive_flow`` are safe on active:
        ``_apply_traversal_hydration`` (POST), ``_apply_tags`` (POST),
        ``_set_mapped_context_definition`` (SObject REST PATCH, allowed on
        active), and any POST of a new artifact. ``_apply_mapping_updates``'s
        PATCH branch is allowed on active too, but it rewrites every row it is
        sent (and on API v67.0 was recorded as deleting omitted ones), active or
        not; ``_merge_existing_attribute_mappings`` covers that.

        If already inactive: no-op, returns ``detail`` unchanged.
        If active and ``deactivate_first`` opted in: deactivates, refetches, logs.
        If active and not opted in: raises with an actionable message.

        Apply's trigger is *flag-gated* (``self._deactivate_first``); the shared
        body in :func:`_client.guard_active` handles the refuse-or-deactivate
        mechanics. Deactivation goes through ``_set_active(context_id, False)``.
        """
        return _client.guard_active(
            detail, context_id=context_id, auto_deactivate=self._deactivate_first,
            is_active_fn=self._is_active,
            deactivate_fn=lambda cid: self._set_active(cid, False),
            fetch_detail_fn=self.fetch_detail, dry_run=self.dry_run, logger=self.log,
            exception_type=_client.ContextClientError,
            refuse_message=(
                f"Definition {context_id} is ACTIVE, and '{op_label}' modifies an "
                f"existing artifact — the platform blocks that on an active version "
                f"(\"Cannot modify/delete an active context definition\"). Re-apply "
                f"with deactivate_before=True (apply_context_plan.py: --deactivate-before). Note: "
                f"deactivation is itself blocked while an Expression Set references "
                f"this definition; detach the reference first if that happens."
            ),
            deactivate_message=(
                f"Definition {context_id} is active; deactivating before "
                f"'{op_label}' (deactivate_before=True)."
            ),
        )

    def _has_default_mapping(self, detail: Dict[str, Any]) -> bool:
        """True if any contextMapping on the active version is flagged default."""
        for mapping in _iter_context_mappings(detail):
            if _payload.as_bool(mapping.get("isDefault") or mapping.get("default")):
                return True
        return False

    def _set_default_mapping(self, context_id: str, mapping_name: str,
                             detail: Dict[str, Any]) -> bool:
        """Flag ``mapping_name`` as the default context mapping (isDefault:true).

        Port of ``ExtendStandardContext._process_version_list`` /
        ``_update_context_mappings``: a version cannot activate without a default
        mapping (``DATA_MAPPING_NOT_FOUND``), so this must run before activation
        on a freshly-created definition. Returns True if the mapping was found
        and the PATCH was issued. Live-confirmed on API v67.0.
        """
        mapping_id = None
        for mapping in _iter_context_mappings(detail):
            if mapping.get("name") == mapping_name:
                mapping_id = mapping.get("contextMappingId")
                break
        if not mapping_id:
            self.log(f"Default mapping '{mapping_name}' not found among the "
                     f"definition's mappings; cannot set it as default.")
            return False
        self.log(f"Setting '{mapping_name}' as the default context mapping.")
        self._write(
            "PATCH", ep.MAPPING_COLLECTION.format(context_definition_id=context_id),
            {"contextMappings": [
                {"contextMappingId": mapping_id, "isDefault": "true", "name": mapping_name}
            ]},
        )
        return True

    def _ensure_default_mapping(self, context_id: str, plan: Dict[str, Any],
                                detail: Dict[str, Any]) -> None:
        """Ensure a default mapping is set before activation.

        Uses the plan's ``defaultMapping`` if provided; otherwise, if the
        definition already has a default flagged, does nothing. Skips silently
        under dry-run (the detail is a live read, but the PATCH is a mutation).
        """
        if self.dry_run:
            # detail reflects the live pre-state; only warn if clearly missing.
            if plan.get("defaultMapping") and not self._has_default_mapping(detail):
                self.log(f"[dry-run] would set default mapping "
                         f"'{plan['defaultMapping']}' before activation.")
            return
        if self._has_default_mapping(detail):
            return
        mapping_name = plan.get("defaultMapping")
        if not mapping_name:
            self.log("No default mapping set and plan has no 'defaultMapping'; "
                     "activation may fail with DATA_MAPPING_NOT_FOUND.")
            return
        self._set_default_mapping(context_id, mapping_name, detail)

    # ---- the sequencer ---------------------------------------------------- #

    def apply_plan(
        self, plan: Dict[str, Any], *,
        context_id: Optional[str] = None,
        developer_name: Optional[str] = None,
        translate_plan: bool = True,
        activate: Optional[bool] = None,
        deactivate_before: bool = False,
        verify: bool = False,
    ) -> Dict[str, Any]:
        """Apply one plan. Returns a summary dict (``context_id``, ``created``,
        ``verification`` if verify)."""
        if translate_plan:  # the mapping rules are only applied then
            try:
                _payload.refuse_rules_given_twice(plan)
            except ValueError as error:
                raise _client.ContextClientError(str(error)) from error
        developer_name = developer_name or plan.get("developerName")
        if activate is None:
            activate = _payload.as_bool(plan.get("activate"))
        # Latch for the run so hazard-point guards (_guard_active_for_patch)
        # see the same setting the caller passed.
        self._deactivate_first = bool(deactivate_before)
        created = False

        if not context_id:
            context_id = plan.get("contextDefinitionId")
        if not context_id:
            if not developer_name:
                raise ValueError("context_definition_id or developer_name is required")
            context_id = self.resolve_definition_id(developer_name)

        if not context_id:
            if _payload.as_bool(plan.get("create")):
                context_id = self.create_definition(plan)
                created = True
                if context_id is None:
                    # skipped (allow_skip_if_unavailable) or dry-run miss
                    return {"context_id": None, "created": False, "skipped": True}
                self.log(f"Created ContextDefinitionId: {context_id}")
                return self._run_create_flow(
                    context_id, developer_name, plan,
                    translate_plan=translate_plan, activate=activate, verify=verify,
                    created=created,
                )
            raise ValueError(
                f"Unable to resolve context definition for {developer_name}. "
                f"Set 'create: true' in the plan to create it."
            )

        self.log(f"Using ContextDefinitionId: {context_id}")
        return self._run_additive_flow(
            context_id, developer_name, plan,
            translate_plan=translate_plan, activate=activate,
            deactivate_before=deactivate_before, verify=verify,
        )

    def _run_additive_flow(self, context_id, developer_name, plan, *,
                           translate_plan, activate, deactivate_before, verify):
        if deactivate_before:
            pre = self.fetch_detail(context_id)
            if self._is_active(pre):
                _client.warn_linked_transformations(self.t, context_id)
                self._set_active(context_id, False)

        detail = self.fetch_detail(context_id)

        if plan.get("contextNodeDefinitions"):
            if not self.dry_run:
                # Before the existing nodes are filtered out: a bad parent on one stops the new ones too.
                _refuse_unknown_parents(plan["contextNodeDefinitions"], _payload.collect_node_names(detail))
            new_defs = _payload.filter_new_nodes(plan["contextNodeDefinitions"], detail)
            if new_defs:
                self._create_nodes_hierarchical(context_id, new_defs, existing_detail=detail)
                detail = self.fetch_detail(context_id)

        if plan.get("contextMappings"):
            filtered = _payload.filter_existing_mappings(plan["contextMappings"], detail)
            if filtered:
                self._post_mapping_shells(context_id, filtered)
            detail = self.fetch_detail(context_id)

        if plan.get("contextAttributesByName"):
            resolved_attrs = _payload.resolve_attributes_by_name(
                plan["contextAttributesByName"], detail, logger=self.log
            )
            if resolved_attrs:
                self._post_attributes(resolved_attrs)
                detail = self.fetch_detail(context_id)
            transient = _payload.transient_updates(plan["contextAttributesByName"], detail)
            if transient:
                # SObject PATCH IsTransient is BLOCKED on active (P2 matrix,
                # live-verified 2026-07-04); guard before mutating.
                detail = self._guard_active_for_patch(
                    context_id, detail, "sync IsTransient on ContextAttribute"
                )
                self._sync_transient(transient)
                detail = self.fetch_detail(context_id)

        if translate_plan and plan.get("mappingRules"):
            detail = self._apply_mapping_rules(context_id, developer_name, plan, detail)

        if plan.get("contextMappingUpdates"):
            resolved = _payload.resolve_context_mapping_ids(detail, plan["contextMappingUpdates"])
            self._apply_mapping_updates(context_id, resolved, detail=detail)

        self._apply_tags(context_id, plan, detail)

        result = {"context_id": context_id, "created": False}
        self._check_stored(context_id, plan, translate_plan)
        if verify:
            result["verification"] = self._verification(context_id, plan)
        if activate:
            # Guard against DATA_MAPPING_NOT_FOUND if the def has no default
            # mapping yet (only acts when the plan supplies defaultMapping and
            # none is already flagged).
            pre_active = self.fetch_detail(context_id)
            if plan.get("defaultMapping") and not self._has_default_mapping(pre_active):
                # Connect PATCH context-mappings is BLOCKED on active (P2 matrix);
                # guard before setting isDefault.
                pre_active = self._guard_active_for_patch(
                    context_id, pre_active, "set default context mapping"
                )
            self._ensure_default_mapping(context_id, plan, pre_active)
            self._set_active(context_id, True)
        elif context_id in self._left_inactive:
            self.log(_client.LEFT_INACTIVE.format(context_id))
        return result

    def _run_create_flow(self, context_id, developer_name, plan, *,
                         translate_plan, activate, verify, created):
        node_defs = plan.get("contextNodeDefinitions")
        if node_defs:
            # An extension has the nodes of its base from the start: a parent can be one of them.
            self._create_nodes_hierarchical(
                context_id, node_defs, existing_detail=None if self.dry_run else self.fetch_detail(context_id))
        elif plan.get("contextNodes"):
            self._write(
                "POST", ep.NODE_COLLECTION.format(context_definition_id=context_id),
                plan["contextNodes"],
            )
        if plan.get("contextMappings"):
            # A fresh def has nothing to filter against — post every shell as-is.
            # (The additive flow filters via _payload.filter_existing_mappings;
            # the create flow has no existing mappings to exclude.)
            self._post_mapping_shells(context_id, plan["contextMappings"])
        if self.dry_run:
            return {"context_id": context_id, "created": created, "dry_run": True}
        detail = self.fetch_detail(context_id)

        if plan.get("contextAttributesByName"):
            resolved_attrs = _payload.resolve_attributes_by_name(
                plan["contextAttributesByName"], detail, logger=self.log
            )
            if resolved_attrs:
                self._post_attributes(resolved_attrs)
                detail = self.fetch_detail(context_id)
            transient = _payload.transient_updates(plan["contextAttributesByName"], detail)
            if transient:
                # SObject PATCH IsTransient is BLOCKED on active (P2 matrix).
                # A fresh create is inactive so this is a no-op on the normal
                # path, but build_create_payload allow-lists `isActive` and
                # `sourceDefinitionId` (clone of an active def), so a create can
                # reach here active — guard exactly as the additive flow does.
                detail = self._guard_active_for_patch(
                    context_id, detail, "sync IsTransient on ContextAttribute"
                )
                self._sync_transient(transient)
                detail = self.fetch_detail(context_id)

        if translate_plan and plan.get("mappingRules"):
            detail = self._apply_mapping_rules(context_id, developer_name, plan, detail)

        if plan.get("contextMappingUpdates"):
            resolved = _payload.resolve_context_mapping_ids(detail, plan["contextMappingUpdates"])
            self._apply_mapping_updates(context_id, resolved, detail=detail)

        self._apply_tags(context_id, plan, detail)

        result = {"context_id": context_id, "created": created}
        self._check_stored(context_id, plan, translate_plan)
        if verify:
            result["verification"] = self._verification(context_id, plan)
        if activate:
            # A freshly-created definition cannot activate without a default
            # mapping (DATA_MAPPING_NOT_FOUND). Mirror ExtendStandardContext:
            # flag the plan's defaultMapping before flipping isActive.
            self._ensure_default_mapping(context_id, plan, self.fetch_detail(context_id))
            self._set_active(context_id, True)
        return result

    def _apply_mapping_rules(self, context_id, developer_name, plan, detail):
        """SOBJECT (simple + traversal) then CONTEXT rules, in the task's order."""
        rules = plan.get("mappingRules") or []
        sobject_rules, context_rules = [], []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            if (rule.get("mappingType") or "SOBJECT").upper() == "CONTEXT":
                context_rules.append(rule)
            else:
                sobject_rules.append(rule)

        if sobject_rules:
            traversal_rules = [r for r in sobject_rules if r.get("childSObjectField")]
            patch_rules = _connect_rules(sobject_rules, detail)
            if patch_rules:
                translated = _payload.translate_mapping_rules(patch_rules, detail, logger=self.log)
                if translated:
                    resolved = _payload.resolve_context_mapping_ids(detail, translated)
                    self._apply_mapping_updates(context_id, resolved, detail=detail)
                    detail = self.fetch_detail(context_id)
            if traversal_rules:
                self._apply_traversal_hydration(traversal_rules, detail)
                detail = self.fetch_detail(context_id)

        if context_rules:
            translated = _payload.translate_mapping_rules(context_rules, detail, logger=self.log)
            if translated:
                resolved = _payload.resolve_context_mapping_ids(detail, translated)
                self._apply_mapping_updates(context_id, resolved, detail=detail)
                detail = self.fetch_detail(context_id)
            self._point_at_definition(context_rules, detail, developer_name)
        return detail

    def _point_at_definition(self, context_rules, detail, developer_name) -> None:
        """Set ``MappedContextDefinition`` on the CONTEXT rules' node mappings that have none."""
        name = developer_name or detail.get("developerName") or detail.get("contextDefinitionId")
        to_set, notes = definitions_to_set(context_rules, detail, name, self.t.soql)
        for note in notes:
            self.log(note)
        for nm_id in to_set:
            self._set_mapped_context_definition(nm_id, name)

    def _check_stored(self, context_id, plan, translate_plan) -> None:
        """Raise when something the plan names is not in the definition after all writes."""
        if self.dry_run:
            return
        missing = not_stored(self.fetch_detail(context_id), plan, self.t.soql, translate_plan)
        if missing:
            raise _client.ContextClientError(not_stored_text(context_id, missing))

    def _verification(self, context_id, plan) -> Dict[str, Any]:
        """Compare the plan with what the definition holds now, hidden bindings included."""
        return verify_plan(self.fetch_detail(context_id), plan, self.t.soql)

    def _apply_tags(self, context_id, plan, detail):
        if plan.get("contextTagsByName"):
            resolved = _payload.resolve_tags_by_name(
                plan["contextTagsByName"], detail, logger=self.log
            )
            if resolved:
                self._post_tags(context_id, resolved)
        if plan.get("contextTags"):
            tags = plan["contextTags"]
            if isinstance(tags, dict):
                tags = tags.get("contextTags", [])
            if tags:
                self._post_tags(context_id, tags)


# --------------------------------------------------------------------------- #
# Module helpers
# --------------------------------------------------------------------------- #

def _iter_context_mappings(detail: Dict[str, Any]):
    """Yield each contextMapping dict on the (single) version.

    ContextDefinitionVersion is a 1:1 singleton with its definition (live-verified
    v67.0: a second version is rejected MAX_LIMIT_EXCEEDED; deactivate/reactivate
    bumps VersionNumber in place), so ``versions[0]`` and the active version are
    always the same record.
    """
    if not isinstance(detail, dict):
        return
    versions = detail.get("contextDefinitionVersionList", [])
    mappings = versions[0].get("contextMappings", []) if versions else []
    for mapping in mappings or []:
        if isinstance(mapping, dict):
            yield mapping


def _own_fields(update: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a mapping update asks of the mapping itself, apart from its node mappings; None when it asks nothing."""
    own = {k: v for k, v in update.items()
           if v is not None and k not in ("contextNodeMappings", "mappedContextDefinitionName")}
    return own if set(own) - {"name", "contextMappingId"} else None


def _keep_default(updates: List[Any], detail: Optional[Dict[str, Any]]) -> List[Any]:
    """The mapping updates, with ``isDefault`` added for the mapping that is the default when the update is sent.

    A PATCH that leaves it out clears the default. An update that sets ``isDefault`` itself stays as it is.
    """
    default = next((m.get("contextMappingId") for m in _iter_context_mappings(detail or {})
                    if _payload.as_bool(m.get("isDefault"))), None)
    kept = []
    for update in updates:
        if isinstance(update, dict) and update.get("contextMappingId"):
            is_default = update["contextMappingId"] == default
            if update.get("isDefault") is None:
                update = {**update, "isDefault": True} if is_default else update
            elif _payload.as_bool(update["isDefault"]):
                default = update["contextMappingId"]
            elif is_default:
                default = None
        kept.append(update)
    return kept


def _definition_is_active(detail: Any) -> bool:
    # ``isActive`` comes back from the API as a real bool OR the strings
    # "true"/"false"; a raw ``bool("false")`` is ``True``, so an inactive
    # definition would read as active and misfire the delete/mutate guards.
    # Normalize through ``_payload.as_bool`` (the package's bool-or-string
    # coercion) at every read.
    if not isinstance(detail, dict):
        return False
    if detail.get("isActive") is not None or detail.get("active") is not None:
        return _payload.as_bool(detail.get("isActive")) or \
            _payload.as_bool(detail.get("active"))
    versions = detail.get("contextDefinitionVersionList", [])
    if versions and isinstance(versions[0], dict):
        return _payload.as_bool(versions[0].get("isActive"))
    return False


def _refuse_nodes_with_an_edit(mappings: List[Any], detail: Any) -> None:
    """Raise for an entry on an active definition that has node mappings and an edit of the mapping itself.

    The platform takes the first and refuses the second, so half of the entry would be stored.
    """
    for mapping in mappings if _definition_is_active(detail) else []:
        own = _own_fields(mapping) if _node_maps(mapping) else None
        if own and not _is_the_default_already(own, detail):
            raise _client.ContextClientError(
                f"The entry for {mapping.get('name') or mapping.get('contextMappingId')} in contextMappingUpdates has "
                f"node mappings and also edits {', '.join(sorted(set(own) - {'name', 'contextMappingId'}))}, which the "
                f"platform refuses on an active definition. None of these mapping updates was sent. Deactivate it first "
                f"(task: deactivate_before, script: --deactivate-before), or take the edit out into a plan of its own.")


def _is_the_default_already(update: Any, detail: Optional[Dict[str, Any]]) -> bool:
    """Whether a mapping update only makes the current default mapping the default, as a second run of a plan does."""
    return (isinstance(update, dict) and set(update) <= {"name", "contextMappingId", "isDefault"}
            and _payload.as_bool(update.get("isDefault"))
            and any(m.get("contextMappingId") == update.get("contextMappingId") and _payload.as_bool(m.get("isDefault"))
                    for m in _iter_context_mappings(detail or {})))


def _mapped_nodes(detail: Dict[str, Any]) -> set:
    """The ``(mapping_name, node_name)`` of every node mapping."""
    return {(m.get("name") or m.get("title"), n.get("contextNodeName"))
            for m in _iter_context_mappings(detail) for n in m.get("contextNodeMappings") or []
            if isinstance(n, dict) and n.get("contextNodeMappingId")}


def _node_mapping_id_for(detail: Dict[str, Any], rule: Dict[str, Any]) -> Optional[str]:
    """The id of the node mapping that ``rule`` belongs to (:func:`_payload.node_mapping_for`), or None."""
    for mapping in _iter_context_mappings(detail):
        if (mapping.get("name") or mapping.get("title")) == rule.get("mappingName"):
            return (_payload.node_mapping_for(mapping, rule) or {}).get("contextNodeMappingId")
    return None


def _node_mapping_ids_of_rules(detail: Dict[str, Any], rules: List[Dict[str, Any]]) -> set:
    """The ids of all node mappings for the nodes that ``rules`` name, also where a mapping has two for one node."""
    named = {(r.get("mappingName"), r.get("contextNode")) for r in rules}
    return {n["contextNodeMappingId"] for m in _iter_context_mappings(detail) for n in m.get("contextNodeMappings") or []
            if isinstance(n, dict) and n.get("contextNodeMappingId")
            and (m.get("name") or m.get("title"), n.get("contextNodeName")) in named}


def _node_mapping_ids(mappings: List[Any]) -> set:
    """The ids of the existing node mappings that a ``contextMappings`` payload writes to."""
    return {n["contextNodeMappingId"] for mapping in mappings for n in _node_maps(mapping)
            if n.get("contextNodeMappingId")}


def _node_maps(mapping: Any) -> List[Dict[str, Any]]:
    """The node mappings of one ``contextMappings`` entry, bare or in the PATCH's wrapper."""
    node_maps = mapping.get("contextNodeMappings") if isinstance(mapping, dict) else None
    if isinstance(node_maps, dict):
        node_maps = node_maps.get("contextNodeMappings")
    return [n for n in node_maps or [] if isinstance(n, dict)]


def _attribute_rows(node_map: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The attribute rows of a node mapping, bare or in the PATCH's wrapper."""
    rows = node_map.get("attributeMappings")
    if isinstance(rows, dict):
        rows = rows.get("contextAttributeMappings")
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _sends_a_binding(row: Dict[str, Any]) -> bool:
    details = row.get("hydrationDetails")
    return isinstance(details, dict) and any(
        isinstance(entry, dict) and entry.get("queryAttribute")
        for entries in details.values() if isinstance(entries, list) for entry in entries)


def _other_object_text(new: str, nm_id: str, label: str, old: str, not_sent: str) -> str:
    return (f"The plan names sObject {new} for ContextNodeMapping {nm_id} ({label}), which is one for {old}. None of these "
            f"{not_sent}. Correct the plan, or delete the node mapping first with "
            f"delete_context.py --delete-artifact node-mapping.")


def _refuse_traversals_from_another_object(detail: Dict[str, Any], rules: List[Dict[str, Any]]) -> None:
    """Raise if a traversal rule would bind an attribute from another object than the one of its node mapping.

    ``detail`` is the definition read with its stored bindings. SObject REST stores such a row, and from then on the
    platform refuses every field rule for the node mapping. An attribute that is bound to a field already is left as it
    is, or gets its second hop, so it is not looked at here.
    """
    for rule in rules:
        for mapping in _iter_context_mappings(detail):
            if (mapping.get("name") or mapping.get("title")) != rule.get("mappingName"):
                continue
            node_map = _payload.node_mapping_for(mapping, rule) or {}
            old, new = node_map.get("sObjectName"), rule.get("sObject")
            if old and new and old.casefold() != new.casefold() and not any(
                    row.get("contextAttrHydrationDetailList") for row in node_map.get("attributeMappings") or []
                    if isinstance(row, dict) and row.get("contextAttributeName") == rule.get("contextAttribute")):
                raise _client.ContextClientError(_other_object_text(
                    new, node_map.get("contextNodeMappingId"), f"{rule['mappingName']}/{rule.get('contextNode')}", old,
                    "traversal rules was written"))


def _refuse_unsafe_rows(mappings: List[Any], detail: Optional[Dict[str, Any]]) -> None:
    """Raise if a payload's row would clear a stored binding or map an attribute twice, or if that cannot be told.

    ``detail`` is the definition read with its stored bindings. The node mapping, row and attribute ids that the
    payload gives, and the ``contextNodeId`` of a new node mapping, must be ones that the read has, in the same form:
    there is no matching of other forms, because a row that is not recognised would be sent
    without a check. A row for an attribute that is mapped must give the id of its row, or the platform may
    add a second one. The row and attribute id of one row must also belong together, and the
    attribute to the node of the node mapping. An existing node mapping may stand in the payload once:
    each entry is filled up from this same read, so a second one would undo the first. It keeps its object: the
    platform refuses another one when it sees a row bound from the old one, but a row that is not sent it does not see.
    """
    existing = _existing_node_mapping_children(detail)
    nodes, attributes = _payload.collect_context_indexes(detail)
    node_of_attribute = {i: node for (node, _), i in attributes.items()}
    readable = bool(_payload._version0(detail or {}))  # not in a dry run that would create the definition
    # By id, because one mapping can have two node mappings for one node.
    node_of_mapping = {
        n["contextNodeMappingId"]: (m.get("name") or m.get("title") or "?", n.get("contextNodeName") or "?")
        for m in _iter_context_mappings(detail or {}) for n in m.get("contextNodeMappings") or []
        if isinstance(n, dict) and n.get("contextNodeMappingId")}
    object_of = {n["contextNodeMappingId"]: n.get("sObjectName")
                 for m in _iter_context_mappings(detail or {}) for n in m.get("contextNodeMappings") or []
                 if isinstance(n, dict) and n.get("contextNodeMappingId")}

    def unknown(what: str) -> None:
        raise _client.ContextClientError(
            f"The plan names {what}, which the nodes and mappings in the definition read do not show, so what it "
            f"is bound to cannot be told. None of these mapping updates was sent. Use the id exactly as the read "
            f"returns it, for a mapped attribute the one under attributeMappings.")

    for mapping in mappings:
        # New ones go out as a POST, which cannot touch a row that exists; a mix would be a PATCH.
        if len({bool(n.get("contextNodeMappingId")) for n in _node_maps(mapping)}) > 1:
            raise _client.ContextClientError(
                f"The plan lists node mappings with and without a contextNodeMappingId in one entry for "
                f"{mapping.get('name') or mapping.get('contextMappingId')}. None of these mapping updates was "
                f"sent. Give the new node mappings an entry of their own.")

    node_of_id = {i: node for node, i in {**nodes, **_index_node_ids(detail or {})}.items()}
    seen = set()
    for mapping, node_map in ((m, n) for m in mappings for n in _node_maps(m)):
        nm_id = node_map.get("contextNodeMappingId")
        if nm_id:
            if nm_id not in existing:
                unknown(f"ContextNodeMapping {nm_id}")
            mapping_name, node = node_of_mapping.get(nm_id, ("?", "?"))
            where = f"ContextNodeMapping {nm_id}"
        else:  # a new one: it has no stored rows, but its own can be wrong in the same ways
            mapping_name = mapping.get("name") or mapping.get("contextMappingId")
            node = node_of_id.get(node_map.get("contextNodeId"))
            where = "the new node mapping"
            if readable and not node and node_map.get("contextNodeId"):
                unknown(f"ContextNode {node_map['contextNodeId']} on a new node mapping for {mapping_name}")
        label = f"{mapping_name}/{node or node_map.get('contextNodeId')}"
        if nm_id in seen:
            raise _client.ContextClientError(
                f"The plan has more than one entry for ContextNodeMapping {nm_id} ({label}), and the second would "
                f"undo the first. None of these mapping updates was sent. Put its attributes in one entry; mapping "
                f"rules for one node of one mapping must name the same sObject.")
        if nm_id:
            seen.add(nm_id)
        old, new = object_of.get(nm_id), node_map.get("sObjectName")
        if old and new and old.casefold() != new.casefold():
            raise _client.ContextClientError(_other_object_text(new, nm_id, label, old, "mapping updates was sent"))
        attributes_seen = set()
        by_row = {r.get("contextAttributeMappingId"): r for r in existing.get(nm_id, [])}
        by_attribute = {r.get("contextAttributeId"): r for r in existing.get(nm_id, [])}
        for row in _attribute_rows(node_map):
            row_id, attribute_id = row.get("contextAttributeMappingId"), row.get("contextAttributeId")
            if (nm_id or readable) and not row_id and not attribute_id:
                unknown(f"an attribute mapping with no id on {where}")
            if row_id and row_id not in by_row:
                unknown(f"ContextAttributeMapping {row_id} on ContextNodeMapping {nm_id}")
            if (nm_id or readable) and attribute_id and attribute_id not in node_of_attribute:
                unknown(f"ContextAttribute {attribute_id} on {where}")
            if row_id and attribute_id and by_row[row_id].get("contextAttributeId") != attribute_id:
                raise _client.ContextClientError(
                    f"The plan sends ContextAttributeMapping {row_id} on ContextNodeMapping {nm_id} with "
                    f"ContextAttribute {attribute_id}, but that row maps "
                    f"{by_row[row_id].get('contextAttributeName')} ({by_row[row_id].get('contextAttributeId')}). "
                    f"None of these mapping updates was sent. Give the row's own attribute id, or "
                    f"leave the row id out if the attribute has no row yet.")
            if node and node_of_attribute.get(attribute_id, node) != node:
                raise _client.ContextClientError(
                    f"The plan sends ContextAttribute {attribute_id} on {where} ({label}), but it "
                    f"is an attribute of node {node_of_attribute[attribute_id]}. None of these mapping updates was sent.")
            current = by_row.get(row_id) or by_attribute.get(attribute_id)
            if current and not row_id:
                raise _client.ContextClientError(_no_row_id_text(current, nm_id, label))
            sent_attribute = attribute_id or (current or {}).get("contextAttributeId")
            if sent_attribute and sent_attribute in attributes_seen:
                raise _client.ContextClientError(
                    f"The plan sends ContextAttribute {sent_attribute} on {where} ({label}) more "
                    f"than once. None of these mapping updates was sent. Leave one row or rule for it.")
            attributes_seen.add(sent_attribute)
            if current and _binding_of(current) and not _sends_a_binding(row):
                hops = current.get("contextAttrHydrationDetailList")
                raise _client.ContextClientError(
                    f"The plan sends {current.get('contextAttributeName')} on ContextNodeMapping {nm_id} without "
                    f"a binding in hydrationDetails, which would clear its binding to "
                    f"{describe_hydration(hops) if hops else 'another context'}. None of these mapping updates "
                    f"was sent. Add the binding to that row, or leave the row out.")
            details = row.get("hydrationDetails")
            if details is not None and not (isinstance(details, dict) and all(
                    isinstance(entries, list) for entries in details.values() if entries is not None)):
                raise _client.ContextClientError(
                    f"The hydrationDetails that the plan sends for ContextAttribute {sent_attribute} on "
                    f"{where} ({label}) must be an object that holds lists, such as "
                    f"{{\"contextAttrHydrationDetails\": [...]}}; it is {details}. None of these mapping updates was sent.")


def _no_row_id_text(current: Dict[str, Any], nm_id: str, label: str) -> str:
    """Why a plan's own row for a mapped attribute is refused when it leaves out the row's id, and what to do."""
    hops = current.get("contextAttrHydrationDetailList")
    bound = (f", bound to {describe_hydration(hops)}" if hops
             else ", bound to another context" if _binding_of(current) else "")
    todo = ("The row is inherited from the standard definition: leave yours out."
            if _is_inherited_row(current) else
            "Write the binding as a rule in mappingRules, which finds the row itself, or, in a plan for this org only, "
            "give the row's id.")
    return (f"The plan sends {current.get('contextAttributeName')} on ContextNodeMapping {nm_id} ({label}) without a "
            f"contextAttributeMappingId, but the attribute already has row "
            f"{current.get('contextAttributeMappingId')}{bound}, and the platform may add a second one. None of these "
            f"mapping updates was sent. {todo}")


def _binding_of(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The ``hydrationDetails`` that the PATCH takes for a row of the definition read."""
    return _project_attribute_mapping_for_patch(row).get("hydrationDetails")


def _written_node_mapping_ids(node_maps: List[Dict[str, Any]], answer: Any, dry_run: bool) -> List[str]:
    """The ids of the node mappings just written; a new one's id is in the platform's answer.

    A dry run creates none, so it gets those of the existing ones.
    """
    answered = {
        n.get("contextNodeId"): n.get("contextNodeMappingId")
        for n in (answer.get("contextNodeMappings") if isinstance(answer, dict) else None) or []
        if isinstance(n, dict)
    }
    ids = [n.get("contextNodeMappingId") or answered.get(n.get("contextNodeId")) for n in node_maps]
    if dry_run:
        return [i for i in ids if i]
    if not all(ids):
        raise _client.ContextClientError(
            "The platform returned no id for a new node mapping, so its MappedContextDefinition "
            "is not set. Set it on that ContextNodeMapping record with SObject REST; the same plan "
            "would try to add the node mapping again.")
    return ids


def _mapped_from_a_context(detail: Dict[str, Any]) -> set:
    """``(contextNodeMappingId, contextAttributeName)`` of every row that reads from a context."""
    return {
        (nm_id, row.get("contextAttributeName"))
        for nm_id, rows in _existing_node_mapping_children(detail).items()
        for row in rows if row.get("contextAttrContextHydrationDetailList")
    }


def definitions_to_set(
    context_rules: List[Dict[str, Any]], detail: Dict[str, Any], name: str, soql,
) -> Tuple[List[str], List[str]]:
    """``(ids, notes)``: the CONTEXT rules' node mappings without a ``MappedContextDefinition``,
    and what to log about the others.

    Decided per node mapping from the stored rows. The Connect write that creates a node mapping
    has no property for it, and the GET shows one node mapping's value for its whole context
    mapping (measured on 264, API v68.0, 2026-12-24). A rule counts only when its attribute is
    mapped from a context now: one that was skipped says nothing about its node mapping.
    """
    from_context = _mapped_from_a_context(detail)
    label_by_id: Dict[str, str] = {}
    notes = []
    for rule in context_rules:
        key = (rule.get("mappingName"), rule.get("contextNode"))
        nm_id = _node_mapping_id_for(detail, rule)
        if (nm_id, rule.get("contextAttribute")) in from_context:
            label_by_id[nm_id] = "/".join(key)
        else:
            notes.append(f"{key[0]}/{key[1]}.{rule.get('contextAttribute')} is not mapped from a context "
                         f"(a dry run maps nothing), so MappedContextDefinition={name} is not set for it.")
    stored = mapped_definitions(label_by_id, soql)
    accepted = {name, detail.get("developerName"), detail.get("contextDefinitionId")}
    notes += [
        f"{label_by_id[i]} already maps from context definition {value}, not {name}; left as it is."
        for i, value in stored.items() if value and value not in accepted
    ]
    return [i for i, value in stored.items() if not value], sorted(set(notes))


def verify_plan(detail: Dict[str, Any], plan: Dict[str, Any], soql) -> Dict[str, Any]:
    """``_payload.plan_verification`` against what the definition stores, not only what the GET shows."""
    rules = [r for r in plan.get("mappingRules") or [] if isinstance(r, dict)]
    detail = with_stored_bindings(detail, soql, _node_mapping_ids_of_rules(detail, rules))
    result = _payload.plan_verification(detail, plan)
    from_context = _mapped_from_a_context(detail)
    context_ids = {
        nm_id: f"{r.get('mappingName')}/{r.get('contextNode')}"
        for r in rules if (r.get("mappingType") or "").upper() == "CONTEXT"
        for nm_id in [_node_mapping_id_for(detail, r)] if (nm_id, r.get("contextAttribute")) in from_context
    }
    stored = mapped_definitions(context_ids, soql)
    accepted = {plan.get("developerName"), detail.get("developerName"), detail.get("contextDefinitionId")}
    result["mapped_definition_gaps"] = sorted(
        label + (f" (it is {stored[i]})" if stored[i] else "")
        for i, label in context_ids.items() if not stored[i] or stored[i] not in accepted)
    result["ok"] = result["ok"] and not result["mapped_definition_gaps"]
    return result


def not_stored(detail: Dict[str, Any], plan: Dict[str, Any], soql, translate_plan: bool = True) -> List[str]:
    """What the plan names and the definition does not hold after the writes, one text each.

    A name that does not resolve is skipped on the way, and the platform can accept a rule on a field that does not
    exist: it stores the binding, which the definition read then leaves out, or binds the attribute to nothing. So
    neither shows in an answer. A binding to something else than
    the plan asks is not listed (it was left as it is on purpose), nor are the raw ``contextNodes``, ``contextTags``
    and ``contextMappingUpdates`` blocks, which name what they write by id, nor the default mapping, which can be set
    after this.
    """
    rules = [r for r in plan.get("mappingRules") or [] if isinstance(r, dict)] if translate_plan else []
    # translate_mapping_rules skips these on purpose.
    rules = [r for r in rules if r.get("contextAttribute") != "TransactionType"
             or (r.get("mappingType") or "").upper() == "CONTEXT"]
    if not _payload._version0(detail):
        return ["the whole plan, because the read returned no version of the definition"]
    result = verify_plan(detail, {**plan, "mappingRules": rules, "contextMappingUpdates": None}, soql)
    attributes = _payload.collect_context_indexes(detail)[1]
    no_source = {
        f"attribute {source[0]}.{source[1]}, which the rule for {r.get('contextNode')}.{r.get('contextAttribute')} "
        f"in {r.get('mappingName')} reads"
        for r in rules if (r.get("mappingType") or "").upper() == "CONTEXT"
        for source in [(r.get("sourceContextNode"), r.get("sourceContextAttribute"))] if source not in attributes}

    # A rule that names no field, or a source attribute instead, asks nothing of a hidden binding.
    hidden = [r for r in result["hidden"] if r.get("sObject") and r.get("sObjectField")]
    no_field = _fields_the_org_lacks(hidden, soql)

    def place(rule: Dict[str, Any]) -> str:
        return f"{rule.get('contextNode')}.{rule.get('contextAttribute')} in {rule.get('mappingName')}"

    def delete_command(rule: Dict[str, Any]) -> str:
        return ("delete_context.py --delete-artifact attr-mapping "
                f"'{rule.get('mappingName')}/{rule.get('contextNode')}.{rule.get('contextAttribute')}'")

    def source(rule: Dict[str, Any]) -> str:
        if (rule.get("mappingType") or "").upper() == "CONTEXT":
            return f"{rule.get('sourceContextNode')}.{rule.get('sourceContextAttribute')}"
        text = f"{rule.get('sObject')}.{rule.get('sObjectField')}"
        if rule.get("childSObjectField"):
            text += f" -> {rule.get('childSObject')}.{rule['childSObjectField']}"
        return f"{text}; does every field exist in the org?"

    return (
        [f"node {name}" for name in result["missing_nodes"]]
        + [f"node {label} (it is elsewhere, and an apply does not move a node: delete it first with "
           "delete_context.py --delete-artifact node, or correct parentNodeName)" for label in result["misplaced_nodes"]]
        + [f"context mapping {name}" for name in result["missing_mappings"]]
        + [f"attribute {name}" for name in result["missing_attrs"]]
        + [f"tag {name}" for name in result["missing_tags"]]
        + sorted(no_source)
        + [f"the mapping of {node}.{attribute} in {mapping}" for mapping, node, attribute in result["missing_rules"]]
        + [f"the binding of {place(r)}, which is mapped but bound to nothing (the plan asks for {source(r)}"
           + (f"; an apply leaves this row alone, so delete it first with {delete_command(r)}"
              if (r.get("mappingType") or "").upper() == "CONTEXT" else "") + ")" for r in result["unbound"]]
        + [f"the second hop of {place(r)} (the plan asks for {source(r)})" for r in result["half_bound"]]
        + [f"the field {' and '.join(fields)}, which {place(r)} is mapped to"
           + (" (an apply does not replace a traversal: to correct the plan, delete the mapping first with "
              f"{delete_command(r)})" if r.get("childSObjectField") else "")
           for r, fields in zip(hidden, no_field) if fields]
        + [f"the MappedContextDefinition of {label}" for label in result["mapped_definition_gaps"]
           if not label.endswith(")")]
    )


def _fields_the_org_lacks(rules: List[Dict[str, Any]], soql) -> List[List[str]]:
    """For each rule, the fields it names that do not exist in the org.

    Asks the Tooling API for ``EntityParticle``, which also lists the fields that the running user has no access
    to and the parts of an address, unlike ``FieldDefinition``. The caller passes only rules whose binding the
    definition read hides. For those, a relationship name will do as the first hop of a traversal, and nowhere else.
    """
    # (object, field, whether a relationship name will do)
    named = [[(str(r.get("sObject")), str(r.get("sObjectField")), bool(r.get("childSObjectField")))]
             + ([(str(r.get("childSObject")), str(r["childSObjectField"]), False)] if r.get("childSObjectField") else [])
             for r in rules]
    fields_of, relationships_of = set(), set()
    for s_object in sorted({s_object for fields in named for s_object, _, _ in fields}):
        for r in soql(f"SELECT QualifiedApiName, RelationshipName FROM EntityParticle WHERE "
                      f"EntityDefinition.QualifiedApiName = '{_client.soql_literal(s_object)}'", tooling=True):
            for names, name in ((fields_of, r.get("QualifiedApiName")), (relationships_of, r.get("RelationshipName"))):
                if name:  # most fields have no relationship name
                    names.add((s_object, str(name).casefold()))
    return [[f"{s_object}.{field}" for s_object, field, relationship in fields
             if (s_object, field.casefold()) not in (fields_of | relationships_of if relationship else fields_of)]
            for fields in named]


def not_stored_text(context_id: str, missing: List[str]) -> str:
    return (f"After this run, context definition {context_id} does not hold all that the plan names. Missing: "
            + "; ".join(missing) + ". Deploy what the org lacks, such as the field, or correct the plan or take that "
            "entry out of it, then apply it again.")


def _connect_rules(
    sobject_rules: List[Dict[str, Any]], detail: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """The SObject rules that go in the Connect node-mapping write.

    A traversal rule is bound by :meth:`ContextApplier._apply_traversal_hydration`, which
    needs the node mapping to exist. So one whose node mapping does not exist yet goes in
    the write too, which creates the node mapping with the attribute mapped but not bound.
    """
    existing = _mapped_nodes(detail)
    return [
        r for r in sobject_rules
        if not r.get("childSObjectField")
        or (r.get("mappingName"), r.get("contextNode")) not in existing
    ]


def _soql_in(values) -> str:
    """Render an escaped, quoted comma list for a SOQL ``IN (...)`` clause."""
    return ", ".join(f"'{_client.soql_literal(v)}'" for v in values)


def _index_node_ids(detail: Dict[str, Any]) -> Dict[str, str]:
    """name -> contextNodeId across the whole node tree."""
    out: Dict[str, str] = {}
    versions = detail.get("contextDefinitionVersionList", []) if isinstance(detail, dict) else []
    nodes = versions[0].get("contextNodes", []) if versions else []

    def walk(node_list):
        for node in node_list or []:
            if not isinstance(node, dict):
                continue
            name, nid = node.get("name"), node.get("contextNodeId")
            if name and nid:
                out[name] = nid
            child = node.get("childNodes", {})
            children = child.get("contextNodes", []) if isinstance(child, dict) else (child or [])
            walk(children)

    walk(nodes)
    return out


def _order_nodes_parent_first(
    node_defs: List[Dict[str, Any]], known_parents: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """Topologically sort node defs so a parent is always POSTed before its child.

    The API's node POST captures ids as it goes and links a child to its parent
    by the id captured earlier in the loop; a child declared *before* its parent
    in the plan would otherwise be created as a root (silent hierarchy
    corruption) even though the validator passed — it only checks the parent
    name exists *somewhere* in the plan, not that it precedes the child.

    ``known_parents`` are names already resolvable outside this batch (existing
    org nodes, or a base a plan extends): a node whose ``parentNodeName`` is in
    that set has no in-batch dependency. Nodes without a name, without a parent,
    or with a parent not declared in this batch (and not known) keep their
    original relative position. Raises ``ValueError`` on a parent cycle.
    """
    known = known_parents or set()
    remaining = [n for n in node_defs if isinstance(n, dict)]
    by_name = {n.get("name"): n for n in remaining if n.get("name")}
    ordered: List[Dict[str, Any]] = []
    placed: set = set()

    def deps_satisfied(node: Dict[str, Any]) -> bool:
        parent = node.get("parentNodeName")
        # No parent, a parent from outside the batch, or a parent
        # already placed in this batch → ready to POST now.
        return (
            not parent
            or (parent not in by_name and parent not in placed)
            or parent in placed
            or parent in known
        )

    while remaining:
        progressed = False
        for node in list(remaining):
            if deps_satisfied(node):
                ordered.append(node)
                remaining.remove(node)
                name = node.get("name")
                if name:
                    placed.add(name)
                progressed = True
        if not progressed:
            cyclic = [n.get("name") for n in remaining]
            raise ValueError(
                "contextNodeDefinitions contain a parent cycle or unresolvable "
                f"parent chain among nodes: {cyclic}"
            )
    return ordered


def _refuse_unknown_parents(node_defs: List[Dict[str, Any]], known: set) -> None:
    """Raise ``ValueError`` when a parent is neither in the definition nor in the plan.

    Its node would be stored as a root, and no later apply moves a node.
    """
    names = known | {n.get("name") for n in node_defs}
    unknown = [f"{n.get('name')} under {n['parentNodeName']}" for n in node_defs
               if n.get("parentNodeName") and n["parentNodeName"] not in names]
    if unknown:
        raise ValueError(
            "contextNodeDefinitions name a parent that is neither in the definition nor in the plan: "
            f"{', '.join(unknown)}. No node was written. Correct parentNodeName, then apply the plan again.")


def _first_created_node_id(resp: Any) -> Optional[str]:
    if isinstance(resp, dict):
        created = resp.get("contextNodes", [])
        if created and isinstance(created[0], dict):
            return created[0].get("contextNodeId")
    return None


def _record_id(resp: Any) -> Optional[str]:
    if isinstance(resp, dict):
        return resp.get("id") or resp.get("Id")
    return None


def _existing_node_mapping_children(
    detail: Optional[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Index existing ``attributeMappings`` rows by ``contextNodeMappingId``.

    Used by ``_apply_mapping_updates`` to re-emit sibling rows on a PATCH (see
    :func:`_merge_existing_attribute_mappings`). Every node mapping of ``detail`` is
    a key, one without rows too.

    The GET response returns ``attributeMappings`` as a bare list of rows
    (``{contextAttributeName, contextAttributeId, contextAttributeMappingId,
    ...}``). The outgoing PATCH shape wraps that list under
    ``attributeMappings.contextAttributeMappings`` (see
    :func:`_payload.normalize_attribute_mappings`); the merge below handles
    both.
    """
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not isinstance(detail, dict):
        return out
    for mapping in _iter_context_mappings(detail):
        for node_map in mapping.get("contextNodeMappings", []) or []:
            if not isinstance(node_map, dict):
                continue
            nm_id = node_map.get("contextNodeMappingId")
            if not nm_id:
                continue
            out[nm_id] = _attribute_rows(node_map)
    return out


def _existing_sobject_hydration(
    detail: Optional[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """``contextAttributeMappingId`` -> its first-hop hydration entries (GET shape).

    Rows with no SObject hydration are left out.
    """
    return {
        row["contextAttributeMappingId"]: row["contextAttrHydrationDetailList"]
        for rows in _existing_node_mapping_children(detail).values()
        for row in rows
        if row.get("contextAttributeMappingId") and row.get("contextAttrHydrationDetailList")
    }


def _match_traversal(
    existing: List[Dict[str, Any]],
    s_object: str, s_object_field: str, child_s_object: str, child_s_object_field: str,
) -> Tuple[str, str]:
    """Compare an attribute's existing hydration with a traversal rule.

    Returns ``("present", "")`` when both hops match; ``("first_hop_only", <id of
    that hop>)`` when the rule's first hop stands alone, which is what an earlier
    version of the sibling merge left behind; otherwise ``("different", <message
    naming both bindings>)``.
    """
    hop = existing[0]
    current = describe_hydration(existing)
    first = f"{s_object}.{s_object_field}"
    wanted = f"{first} -> {child_s_object}.{child_s_object_field}"
    if current.casefold() == wanted.casefold():
        return "present", ""
    if current.casefold() == first.casefold() and hop.get("contextAttrHydrationDetailId"):
        return "first_hop_only", hop["contextAttrHydrationDetailId"]
    return "different", f"it is bound to {current}, the rule asks for {wanted}"


def _row_for_traversal(row_ids: List[str], existing_hydration: Dict[str, List[Dict[str, Any]]], *hops: str) -> Optional[str]:
    """The one of ``row_ids`` to look at for a traversal: the row that has its ``hops``, or else its first hop, or else
    another binding, or else the first row; None without rows."""
    states = ["present", "first_hop_only", "different"]
    return min(row_ids, default=None, key=lambda i: states.index(
        _match_traversal(existing_hydration[i], *hops)[0]) if existing_hydration.get(i) else len(states))


def _merge_existing_attribute_mappings(
    node_map: Dict[str, Any],
    existing_by_nm_id: Dict[str, List[Dict[str, Any]]],
    *, logger: Callable[..., None] = None, warn: Callable[..., None] = None,
) -> Dict[str, Any]:
    """Merge omitted, bound sibling attribute mappings back into ``node_map``.

    Rationale: on API v67.0 (recorded 2026-07-04) the Connect endpoint
    ``PATCH context-mappings/{id}/context-node-mappings`` replaced the whole
    ``attributeMappings.contextAttributeMappings`` child collection: a row that
    existed on the org but was absent from the outgoing payload was **silently
    deleted**. This was not reproduced on 264 (API v68.0, 2026-12-24), where an
    omitted row was kept but a sent row had its hydration rewritten from the body.
    Re-sending the siblings is right under both, provided each goes out complete; leaving
    out the hidden and the unbound ones is safe only where omitted rows are kept (264, measured).
    So a sibling goes out only with a binding the GET shows in full. One with a stored
    binding that the GET hides (:data:`_stored.NOT_SHOWN`) stays out, named to ``warn``,
    and one that is bound to nothing stays out too: a row sent without hydration loses
    whatever it is bound to.
    To keep the PATCH non-destructive we merge sibling rows from
    the current ``detail`` snapshot back onto the payload — matching on
    ``contextAttributeMappingId`` first, then on
    ``(contextAttributeId, contextAttributeName)`` for rows the caller
    re-emitted with fresh keys.

    ``node_map`` is expected in the outgoing (post-``normalize_attribute_mappings``)
    shape — ``{attributeMappings: {contextAttributeMappings: [ ... ]}}``. New
    (POST) node mappings — no ``contextNodeMappingId`` — are returned unchanged.
    Every other one is in the index, and none of its rows would clear a binding or leaves out
    the id of a row that the attribute has: :func:`_refuse_unsafe_rows` ran first.
    """
    nm_id = node_map.get("contextNodeMappingId")
    if not nm_id:
        return node_map
    existing = existing_by_nm_id[nm_id]
    inner = _attribute_rows(node_map)
    stored = {s.get("contextAttributeMappingId"): s for s in existing}
    for row in inner:
        current = stored.get(row.get("contextAttributeMappingId"))
        if current and current.get(NOT_SHOWN) and _binding_of(row) != _binding_of(current):
            (warn or logger or (lambda message: None))(
                f"Replacing the binding of {current.get('contextAttributeName')} on ContextNodeMapping {nm_id}, "
                f"as the plan says: it was bound to {not_shown_text(current[NOT_SHOWN])}.")
    outgoing_ids = {a.get("contextAttributeMappingId")
                    for a in inner if a.get("contextAttributeMappingId")}
    outgoing_keys = {
        (a.get("contextAttributeId"),
         a.get("contextAttributeName") or a.get("contextInputAttributeName"))
        for a in inner
        if a.get("contextAttributeId")
        or a.get("contextAttributeName")
        or a.get("contextInputAttributeName")
    }
    added = 0
    skipped_inherited = 0
    for sibling in existing:
        sib_id = sibling.get("contextAttributeMappingId")
        sib_key = (
            sibling.get("contextAttributeId"),
            sibling.get("contextAttributeName") or sibling.get("contextInputAttributeName"),
        )
        if sib_id and sib_id in outgoing_ids:
            continue
        if sib_key != (None, None) and sib_key in outgoing_keys:
            continue
        # Skip *inherited* siblings — they belong to the standard base
        # (``baseReference`` points into ``…__stdctx/…``). Re-emitting an
        # inherited mapping on the child definition raises
        # ``INVALID_INPUT: "An Inherited mapping for ContextAttribute X
        # already exists. Create custom mappings for attributes that do not
        # have inherited attribute mappings."`` (live-verified on a scratch org
        # against an extended standard context definition).
        # The base already carries these; nothing to preserve on the child.
        if _is_inherited_row(sibling):
            skipped_inherited += 1
            continue
        if sibling.get(NOT_SHOWN):
            (warn or logger or (lambda message: None))(
                f"Leaving {sibling.get('contextAttributeName')} on ContextNodeMapping {nm_id} as it is: "
                f"it is bound to {not_shown_text(sibling[NOT_SHOWN])}.")
            continue
        # Project to fields the PATCH endpoint accepts. The GET shape carries
        # response-only fields (``baseReference``, ``dataType``, ``sourceObject``,
        # …) that the Connect PATCH rejects with JSON_PARSER_ERROR. Live-verified
        # on a scratch org.
        projected = _project_attribute_mapping_for_patch(sibling)
        if not projected.get("hydrationDetails"):
            continue
        inner.append(projected)
        added += 1
    if logger is not None and (added or skipped_inherited):
        parts = []
        if added:
            parts.append(f"preserving {added} custom sibling(s)")
        if skipped_inherited:
            parts.append(f"skipping {skipped_inherited} inherited sibling(s) "
                         f"(already carried by base)")
        logger(f"Non-destructive PATCH on ContextNodeMapping {nm_id}: "
               + ", ".join(parts) + ".")
    merged = dict(node_map)
    merged["attributeMappings"] = {"contextAttributeMappings": inner}
    return merged


def _is_inherited_row(row: Dict[str, Any]) -> bool:
    """Return True if this attribute-mapping row came from the standard base.

    Inherited attribute mappings carry a ``baseReference`` path pointing into
    ``…__stdctx/…`` (i.e. the standard context base the current definition
    extends). Re-emitting these on the child raises
    ``INVALID_INPUT: "An Inherited mapping for ContextAttribute X already
    exists. Create custom mappings for attributes that do not have inherited
    attribute mappings."`` — live-verified on a scratch org.
    """
    if not isinstance(row, dict):
        return False
    ref = row.get("baseReference") or ""
    return isinstance(ref, str) and "__stdctx/" in ref


# Fields the Connect ``context-node-mappings`` PATCH endpoint accepts on each
# child ``contextAttributeMapping``. The GET response carries additional
# response-only fields (``baseReference``, ``contextAttributeName``,
# ``parentNodeMappingId``, ``dataType``, ``sourceObject``, ``mappedContextTag``,
# …) that the same endpoint rejects with ``JSON_PARSER_ERROR: Unrecognized
# field``. Live-verified on a scratch org.
#
# Notably, ``contextAttributeName`` is a response-only mirror of the writable
# ``contextInputAttributeName`` — the primary builder in
# ``_payload.translate_mapping_rules`` only emits the latter. Sending the
# former back gets ``JSON_PARSER_ERROR: Unrecognized field "contextAttributeName"``.
_ATTR_MAPPING_PATCH_FIELDS = frozenset({
    "contextAttributeMappingId",
    "contextAttributeId",
    "contextInputAttributeName",
    "mappedContextAttributeName",
    "mappedContextTagName",
    "isKey",
    "isValue",
    "sequence",
    # NOTE: ``mappedField`` is the SObject REST / ``ATTR_MAPPING_COLLECTION``
    # shape — the Connect ``context-node-mappings`` PATCH endpoint rejects it
    # with ``JSON_PARSER_ERROR: Unrecognized field``. Live-verified 2026-07-04.
    # SObject-domain field mapping on this endpoint goes through
    # ``hydrationDetails.contextAttrHydrationDetails[{sObjectDomain,queryAttribute}]``
    # (see ``_payload.translate_mapping_rules`` at ~L710).
})

# The GET also flattens hydration into two response-side lists — SObject-domain
# hydration under ``contextAttrHydrationDetailList`` and CONTEXT-mapping-source
# hydration under ``contextAttrContextHydrationDetailList``. The PATCH expects
# them nested under ``hydrationDetails`` with only the writable sub-fields per
# entry — the primary builder emits ``sObjectDomain`` + ``queryAttribute`` for
# the sobject side and ``queryAttribute`` + ``parentAttributeMappingId`` for
# the context side (``_payload.translate_mapping_rules``). All other entry
# fields (``baseReference``, ``contextAttrHydrationDetailId``,
# ``mappedAttributeDataTypeInfo``, …) are response-only. ``childDetails``, a
# traversal's next hop, is accepted but in another shape: see
# ``_project_sobject_hydration_entry``.
_SOBJECT_HYDRATION_ENTRY_FIELDS = frozenset({"sObjectDomain", "queryAttribute"})
_CONTEXT_HYDRATION_ENTRY_FIELDS = frozenset({
    "queryAttribute", "parentAttributeMappingId",
})


def _project_sobject_hydration_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Return one SObject hydration entry in the shape the PATCH accepts.

    A relationship traversal nests its next hop under ``childDetails``. The GET
    returns that as a list; the PATCH takes it wrapped, as
    ``{"contextAttrHydrationDetails": [...]}``, and refuses a bare list or a
    single object with ``JSON_PARSER_ERROR`` (measured on 264, API v68.0,
    2026-12-24). The platform rewrites a re-sent row's hydration from the body, so
    leaving the hop out deletes it. An entry with no next hop gets no
    ``childDetails`` key.
    """
    projected = {k: v for k, v in entry.items() if k in _SOBJECT_HYDRATION_ENTRY_FIELDS}
    children = entry.get("childDetails") or []
    if isinstance(children, dict):  # already in the PATCH shape
        children = children.get("contextAttrHydrationDetails") or []
    children = [
        _project_sobject_hydration_entry(c) for c in children if isinstance(c, dict)
    ]
    if children:
        projected["childDetails"] = {"contextAttrHydrationDetails": children}
    return projected


def _project_attribute_mapping_for_patch(row: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of ``row`` restricted to keys the PATCH endpoint accepts.

    Response-only fields on the GET (``baseReference``, ``contextAttributeName``,
    ``parentNodeMappingId``, ``dataType``, ``sourceObject``, …) would raise
    ``JSON_PARSER_ERROR: Unrecognized field`` on the PATCH. Hydration lists on
    the GET are flat top-level fields (``contextAttrHydrationDetailList`` /
    ``contextAttrContextHydrationDetailList``); the PATCH expects them nested
    under ``hydrationDetails.contextAttrHydrationDetails`` /
    ``contextAttrContextHydrationDetails`` with only the writable sub-fields
    per entry, a traversal's second hop included — so we re-shape here.
    """
    projected: Dict[str, Any] = {
        k: v for k, v in row.items() if k in _ATTR_MAPPING_PATCH_FIELDS
    }

    sobj_hyd = row.get("contextAttrHydrationDetailList") or []
    ctx_hyd = row.get("contextAttrContextHydrationDetailList") or []

    # Also accept an already-nested ``hydrationDetails`` shape (defensive — we
    # may be re-projecting a row that a previous merge left in the nested
    # form). Merge both sources.
    nested = row.get("hydrationDetails") or {}
    if isinstance(nested, dict):
        sobj_hyd = sobj_hyd + (nested.get("contextAttrHydrationDetails") or [])
        ctx_hyd = ctx_hyd + (nested.get("contextAttrContextHydrationDetails") or [])

    hydration: Dict[str, Any] = {}
    if sobj_hyd:
        hydration["contextAttrHydrationDetails"] = [
            _project_sobject_hydration_entry(entry)
            for entry in sobj_hyd
            if isinstance(entry, dict)
        ]
    if ctx_hyd:
        hydration["contextAttrContextHydrationDetails"] = [
            {k: v for k, v in entry.items() if k in _CONTEXT_HYDRATION_ENTRY_FIELDS}
            for entry in ctx_hyd
            if isinstance(entry, dict)
        ]
    if hydration:
        projected["hydrationDetails"] = hydration

    return projected


# --------------------------------------------------------------------------- #
# Pre-flight shape validator for the Connect node-mapping PATCH
# --------------------------------------------------------------------------- #

# Node-mapping shell fields required by the Connect PATCH ``context-mappings/
# {id}/context-node-mappings`` endpoint. Omitting any raises the generic
# ``INVALID_DEFINITION: "Invalid mapping for given context"`` — which does not
# name the missing field. Detecting client-side saves a round-trip.
#
# This check asks for all three on **every** node mapping (root or child). That is
# stricter than the platform in one case: a PATCH of CONTEXT rows without
# ``sObjectName`` was accepted (measured on 264, API v68.0, 2026-12-24).
_NODE_MAPPING_PATCH_REQUIRED = frozenset({
    "contextNodeId",
    "contextNodeMappingId",
    "sObjectName",
})

# ``mappedContextNodeId`` is required (non-null) only for a **child** node
# mapping — it points at the parent node. A **root** node mapping legitimately
# carries ``mappedContextNodeId: null`` (no parent to point at); flagging that
# as a violation is a false positive that fatally refuses a valid additive
# root-node PATCH. Live-verified 2026-07-08 against ``RLM_SalesTransactionContext``:
# its ``SalesTransaction`` root mapping stores ``mappedContextNodeId: null``.
# The validator therefore requires it only when told (via ``root_node_ids``)
# that a node is *not* a root; absent that knowledge it stays silent rather than
# risk the false positive. See ``docs/references/context-service-patch-shapes.md``.
_NODE_MAPPING_MAPPED_NODE_FIELD = "mappedContextNodeId"

# Response-only fields — if the caller re-emits them the platform raises
# ``JSON_PARSER_ERROR: Unrecognized field "<name>"``. Catch them here first.
_ATTR_MAPPING_RESPONSE_ONLY = frozenset({
    "baseReference", "contextAttributeName", "parentNodeMappingId",
    "dataType", "sourceObject", "mappedContextTag",
    "contextAttrHydrationDetailList",           # flat GET shape
    "contextAttrContextHydrationDetailList",    # flat GET shape
    "mappedField",                              # SObject REST shape
})


def validate_node_mapping_patch_shape(
    payload: Dict[str, Any], *, require_node_shell: bool = True,
    root_node_ids: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """Pre-flight validate a payload destined for
    ``PATCH connect/context-mappings/{id}/context-node-mappings``.

    Returns a list of violations, each as
    ``{"path": <str>, "rule": <str>, "offending": <value>}``. An empty list
    means the shape is likely acceptable to the platform on shape grounds
    (semantic validity — mappings actually existing, no many-to-one, active
    version, etc. — is out of scope for this checker; those errors come back
    from the platform).

    Purpose: catch the common ``JSON_PARSER_ERROR: Unrecognized field`` and
    ``INVALID_DEFINITION: Invalid mapping for given context`` classes before
    the round-trip. These are the two error classes the P2 live-probe
    iteratively surfaced. Live-verified rules per
    ``docs/references/context-service-patch-shapes.md``.

    Rules enforced:
    - Every ``contextNodeMappings`` entry with a ``contextNodeMappingId``
      (PATCH intent) must carry the three structural shell fields
      (:data:`_NODE_MAPPING_PATCH_REQUIRED`: ``contextNodeId``,
      ``contextNodeMappingId``, ``sObjectName``), unless ``require_node_shell``
      is False.
    - ``mappedContextNodeId`` is required (non-null) only for a **child** node
      mapping, not a root one — a root mapping legitimately stores
      ``mappedContextNodeId: null``. It is enforced only for nodes the caller
      identifies as non-root via ``root_node_ids`` (the set of root
      ``contextNodeId`` values, e.g. from
      :func:`_payload.collect_root_node_ids`). When ``root_node_ids`` is
      ``None`` the check is skipped entirely to avoid the false positive that
      would fatally refuse a valid additive root-node PATCH.
    - Every ``contextAttributeMappings`` row must not carry any key in
      :data:`_ATTR_MAPPING_RESPONSE_ONLY` (project via
      :func:`_project_attribute_mapping_for_patch` first).
    - Hydration must be nested under ``hydrationDetails`` — flat top-level
      ``contextAttrHydrationDetailList`` / ``contextAttrContextHydrationDetailList``
      on an attribute-mapping row is caught by the response-only rule above.

    Pure function; no network. Safe to call in dry-run / test paths.
    """
    violations: List[Dict[str, Any]] = []

    def flag(path: str, rule: str, offending: Any = None) -> None:
        violations.append({"path": path, "rule": rule, "offending": offending})

    if not isinstance(payload, dict):
        flag("<root>", "payload must be a dict", type(payload).__name__)
        return violations

    node_maps = payload.get("contextNodeMappings")
    if not isinstance(node_maps, list):
        flag("contextNodeMappings", "must be a list", type(node_maps).__name__)
        return violations

    for i, nm in enumerate(node_maps):
        nm_path = f"contextNodeMappings[{i}]"
        if not isinstance(nm, dict):
            flag(nm_path, "must be a dict", type(nm).__name__)
            continue
        nm_id = nm.get("contextNodeMappingId")
        if require_node_shell and nm_id:
            for key in _NODE_MAPPING_PATCH_REQUIRED:
                if not nm.get(key):
                    flag(
                        f"{nm_path}.{key}",
                        "required for PATCH — omitting yields "
                        "INVALID_DEFINITION: 'Invalid mapping for given context'",
                        nm.get(key),
                    )
            # mappedContextNodeId: required only for a *child* node mapping.
            # A root node legitimately has null here, so only enforce it when
            # the caller has told us this node is non-root.
            if root_node_ids is not None:
                node_id = nm.get("contextNodeId")
                is_root = node_id in root_node_ids if node_id else False
                if not is_root and not nm.get(_NODE_MAPPING_MAPPED_NODE_FIELD):
                    flag(
                        f"{nm_path}.{_NODE_MAPPING_MAPPED_NODE_FIELD}",
                        "required for a child node-mapping PATCH — omitting yields "
                        "INVALID_DEFINITION: 'Invalid mapping for given context' "
                        "(root nodes are exempt; theirs is legitimately null)",
                        nm.get(_NODE_MAPPING_MAPPED_NODE_FIELD),
                    )
        attr_maps = nm.get("attributeMappings")
        if isinstance(attr_maps, dict):
            inner = attr_maps.get("contextAttributeMappings")
            inner_path = f"{nm_path}.attributeMappings.contextAttributeMappings"
        elif isinstance(attr_maps, list):
            inner = attr_maps  # backward compat — bare list
            inner_path = f"{nm_path}.attributeMappings"
        else:
            continue
        if not isinstance(inner, list):
            continue
        for j, row in enumerate(inner):
            row_path = f"{inner_path}[{j}]"
            if not isinstance(row, dict):
                flag(row_path, "must be a dict", type(row).__name__)
                continue
            offenders = [k for k in row.keys() if k in _ATTR_MAPPING_RESPONSE_ONLY]
            for offender in offenders:
                flag(
                    f"{row_path}.{offender}",
                    "response-only field — rejected by PATCH with "
                    "JSON_PARSER_ERROR: Unrecognized field. Project via "
                    "_project_attribute_mapping_for_patch first.",
                    row.get(offender),
                )

    return violations
