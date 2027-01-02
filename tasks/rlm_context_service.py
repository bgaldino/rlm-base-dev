"""
Manage Context Definitions via Context Service (connect) endpoints.

Supports adding context nodes, mappings, and tags to an existing Context Definition.
Payloads are supplied via a JSON plan file to keep the task flexible and
aligned with the Context Service Tooling API contracts.
"""
import json
import os
import sys
from abc import abstractmethod
from typing import Any, Dict, List, Optional

import requests

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import (
    check_address, network_reason, option_flag, option_text, project_api_version, soql_quote, url_path, without_org,
)

from cumulusci.core.keychain import BaseProjectKeychain
from cumulusci.tasks.salesforce import BaseSalesforceTask
from cumulusci.tasks.sfdx import SFDXBaseTask
from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError

# Bootstrap the context-service skill's scripts/ dir onto sys.path so the toolkit's sibling-merge
# helpers resolve when this task module is imported by CCI. Sharing them keeps
# the two context-node-mappings PATCH paths from drifting.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "context-service", "scripts"))
from context_service._apply import (  # noqa: E402  (after the path bootstrap above)
    _connect_rules,
    _existing_node_mapping_children,
    _existing_sobject_hydration,
    _match_traversal,
    _merge_existing_attribute_mappings,
    _node_mapping_id_for,
    _refuse_traversals_from_another_object,
    _row_for_traversal,
    _node_mapping_ids,
    _node_mapping_ids_of_rules,
    _order_nodes_parent_first,
    _keep_default,
    _own_fields,
    _refuse_nodes_with_an_edit,
    _refuse_unknown_parents,
    _refuse_unsafe_rows,
    _record_id,
    _written_node_mapping_ids,
    definitions_to_set,
    not_stored,
    not_stored_text,
    verify_plan,
)
from context_service._client import (  # noqa: E402
    _MUTATION_TIMEOUT, LEFT_INACTIVE, ContextClientError, active_query, is_refusal, listed_definition_id, no_id_text,
    says_no_such_definition, written_text)
from context_service._payload import node_mapping_for, refuse_unreadable_entries  # noqa: E402
from context_service._stored import with_stored_bindings  # noqa: E402
from validate_context_plan import (  # noqa: E402
    PlanResult,
    _validate_mapping_rules,
)

_REQUEST_TIMEOUT = 30  # seconds — prevents hangs on slow networks or CI


class ContextRequestRefused(CumulusCIException):
    """The platform refused or never answered a request, so the plan was not (fully) applied."""

    # The text of the answer, and the parsed body of an HTTP 2xx one, when there was one.
    text = ""
    body = None
    # True when the platform clearly refused, so that what was asked for did not happen.
    answered = False


def _check_mapping_rules(plan: Dict[str, Any]) -> None:
    """Raise for a mapping rule the offline validator rejects, as the script does before it applies.

    Such a rule would be skipped or half applied. Checked before the first request, so a mistake
    in the plan does not stop a run part-way.
    """
    result = PlanResult(path="")
    _validate_mapping_rules(plan, result, str(plan.get("developerName") or plan.get("contextDefinitionId") or "plan"))
    if result.errors:
        raise TaskOptionsError("\n".join(f"{issue.location}: {issue.message}" for issue in result.errors))


class ManageContextDefinition(SFDXBaseTask, BaseSalesforceTask):
    # For the message of a run that fails: the definitions it deactivated and has not activated again
    # (one whose deactivation got no answer too), and the writes it made.
    _deactivated_ids: tuple = ()
    _deactivate_first = False  # what the current plan asks
    _written: tuple = ()

    task_options = {
        "access_token": {
            "description": "The access token for the org. Defaults to the project default",
        },
        "context_definition_id": {
            "description": "ContextDefinitionId to modify.",
            "required": False,
        },
        "developer_name": {
            "description": "DeveloperName of the context definition (used to lookup context_definition_id).",
            "required": False,
        },
        "plan_file": {
            "description": "Path to JSON plan with context-nodes/mappings/tags payloads.",
            "required": True,
        },
        "activate": {
            "description": "If true, activate the context definition after updates. Blank or unset falls back to the plan's activate field (false when absent); a list or a value that isn't true or false is refused.",
            "required": False,
        },
        "dry_run": {
            "description": "If true, only logs intended API calls. Blank or unset is the default (false); a list or a value that isn't true or false is refused.",
            "required": False,
        },
        "deactivate_before": {
            "description": "If true, deactivate context definition before updates. Blank or unset falls back to the plan's deactivateBefore field (false when absent); a list or a value that isn't true or false is refused.",
            "required": False,
        },
        "validate_only": {
            "description": "If true, only validates the plan against the context definition. Blank or unset is the default (false); a list or a value that isn't true or false is refused.",
            "required": False,
        },
        "translate_plan": {
            "description": "If true, translate mappingRules into contextMappingUpdates. Blank or unset is the default (true); a list or a value that isn't true or false is refused.",
            "required": False,
        },
        "verify": {
            "description": "If true, log verification details after updates. Blank or unset is the default (false); a list or a value that isn't true or false is refused.",
            "required": False,
        },
    }

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        self.env = self._get_env()

    def _load_keychain(self):
        if not hasattr(self, "keychain") or not self.keychain:
            keychain_class = self.get_keychain_class() or BaseProjectKeychain
            keychain_key = self.get_keychain_key() if keychain_class.encrypted else None
            self.keychain = keychain_class(
                self.project_config or self.universal_config, keychain_key
            )
            if self.project_config:
                self.project_config.keychain = self.keychain

    def _prep_runtime(self):
        self._load_keychain()
        self.access_token = self.options.get(
            "access_token", self.org_config.access_token
        )
        self.instance_url = self.options.get(
            "instance_url", self.org_config.instance_url
        )
        self.api_version = project_api_version(self.project_config, TaskOptionsError)

    # Task options, read through soql_utils.option_flag: None, blank or whitespace is the default,
    # padded text is read, and a list or a value outside CumulusCI's vocabulary is refused by name.
    # (It was `str(v).lower() in {"1", "true", "yes"}`: " true ", "on" and "y" read false.)
    # Plan-file fields (create, activate, deactivateBefore, isTransient, isDefault) keep their own
    # parsing: they are plan data, not task options.
    def _flag(self, name: str, default: bool = False) -> bool:
        return option_flag(self.options.get(name), name, TaskOptionsError, default)

    def _flag_or_plan(self, name: str, plan_value: Any) -> bool:
        """The task option when it is set (not None or blank); otherwise the plan's own value."""
        if option_text(self.options.get(name), name, TaskOptionsError) is None:
            return str(plan_value if plan_value is not None else "").lower() in {"1", "true", "yes"}
        return self._flag(name)

    def _validate_flags(self) -> None:
        """Refuse a bad boolean option before the plan file is read or any request is made."""
        for name, default in (("dry_run", False), ("validate_only", False), ("translate_plan", True), ("verify", False)):
            self._flag(name, default)
        for name in ("activate", "deactivate_before"):
            self._flag_or_plan(name, None)

    def _run_task(self):
        self._validate_flags()
        self._prep_runtime()
        plan_file = self.options.get("plan_file")
        if not plan_file or not os.path.isfile(plan_file):
            raise TaskOptionsError(f"plan_file not found: {plan_file}")

        with open(plan_file, "r", encoding="utf-8") as handle:
            plan = json.load(handle)
        if not isinstance(plan, dict):
            raise TaskOptionsError("plan_file must contain a JSON object")

        plans = [plan]
        if isinstance(plan.get("contexts"), list):
            plans = []
            for context_plan in plan["contexts"]:
                if not isinstance(context_plan, dict):
                    raise TaskOptionsError("Each contexts entry must be an object")
                if "planFile" in context_plan:
                    plan_path = os.path.join(os.path.dirname(plan_file), context_plan["planFile"])
                    with open(plan_path, "r", encoding="utf-8") as nested:
                        nested_plan = json.load(nested)
                    if not isinstance(nested_plan, dict):
                        raise TaskOptionsError(f"planFile must contain a JSON object: {plan_path}")
                    context_plan = {**nested_plan, **context_plan}
                plans.append(context_plan)

        # Every context's entries and rules, before the first context is changed.
        for context_plan in plans:
            try:
                refuse_unreadable_entries(context_plan)
            except ValueError as error:
                raise TaskOptionsError(str(error)) from error
        if self._flag("translate_plan", True):
            for context_plan in plans:
                _check_mapping_rules(context_plan)
        try:
            for context_plan in plans:
                self._run_plan_for_context(context_plan)
        except (ContextRequestRefused, TaskOptionsError) as error:
            state = self._state_after_failure()
            if not state:
                raise
            raise type(error)(f"{error}\n{state}") from error
        except BaseException:  # Ctrl-C too
            if self._state_after_failure():
                self.logger.error(self._state_after_failure())
            raise

    def _state_after_failure(self) -> str:
        """What a failed run had written, and which definitions it may have left inactive; "" for neither."""
        lines = [written_text(list(self._written))]
        if self._deactivated_ids:
            lines.append(
                f"This run deactivated {', '.join(self._deactivated_ids)} and has not confirmed "
                "activating it again; check that it is active: "
                + "; ".join(active_query(i) for i in self._deactivated_ids)
            )
        return "\n".join(line for line in lines if line)

    def _run_plan_for_context(self, plan: Dict[str, Any]):
        # Every boolean option, before this context's first request.
        dry_run = self._flag("dry_run")
        validate_only = self._flag("validate_only")
        activate = self._flag_or_plan("activate", plan.get("activate"))
        if not activate and str(plan.get("activate") or "").lower() in {"1", "true", "yes"}:
            self.logger.warning("Activation skipped: the plan says activate: true, but the task option activate: false wins")
        verify = self._flag("verify")
        deactivate_before = self._flag_or_plan("deactivate_before", plan.get("deactivateBefore", "false"))
        self._deactivate_first = deactivate_before
        translate_plan = self._flag("translate_plan", True)
        context_id = self.options.get("context_definition_id") or plan.get("contextDefinitionId")
        developer_name = self.options.get("developer_name") or plan.get("developerName")
        if not context_id:
            if not developer_name:
                raise TaskOptionsError("context_definition_id or developer_name is required")
            context_id = self._resolve_context_definition_id(developer_name)
            if not context_id:
                create = str(plan.get("create", "false")).lower() in {"1", "true", "yes"}  # plan field
                if create:
                    if validate_only:
                        # No existing definition to validate against — log and skip creation.
                        self.logger.info(
                            "validate_only=true: context definition '%s' does not exist; skipping creation.",
                            developer_name,
                        )
                        return
                    context_id = self._create_context_definition_record(plan, dry_run)
                    if not context_id and not dry_run:
                        raise TaskOptionsError(f"Failed to create context definition: {developer_name}")
                    self.logger.info("Created ContextDefinitionId: %s", context_id or "dry-run")
                    self._run_create_flow(context_id or "dry-run-id", developer_name, plan, dry_run, activate, verify)
                    return
                raise TaskOptionsError(f"Unable to resolve context definition for {developer_name}. Set 'create: true' in the plan to create it.")

        self.logger.info(f"Using ContextDefinitionId: {context_id}")

        self._validate_plan(context_id, plan)
        if validate_only:
            self.logger.info("Validation only; skipping API updates.")
            return

        if deactivate_before and self._is_context_active(context_id):
            self._set_context_active(context_id, False, dry_run)

        # Snapshot before changes; re-fetch after mutations for accurate verification.
        detail = self._fetch_context_definition(context_id)

        # Create nodes from contextNodeDefinitions if present (supports updating a definition
        # that was created empty or needs new nodes added). Must run before attributes and
        # mapping rules, which require nodes to already exist.
        # Filter out nodes that already exist so re-runs are idempotent.
        if plan.get("contextNodeDefinitions"):
            existing_names = self._collect_node_names(detail)
            if not dry_run:
                # Before the existing nodes are filtered out: a bad parent on one stops the new ones too.
                try:
                    _refuse_unknown_parents(plan["contextNodeDefinitions"], existing_names)
                except ValueError as error:
                    raise TaskOptionsError(str(error)) from error
            new_node_defs = [
                nd for nd in plan["contextNodeDefinitions"]
                if isinstance(nd, dict) and nd.get("name") not in existing_names
            ]
            if new_node_defs:
                self._create_context_nodes_hierarchical(context_id, new_node_defs, dry_run, existing_detail=detail)
                detail = self._fetch_context_definition(context_id)

        # Create mapping entities before attributes so translate_plan mapping rules can resolve IDs.
        if plan.get("contextMappings"):
            filtered = self._filter_existing_mappings(context_id, plan["contextMappings"])
            if filtered:
                self._post_context_mappings(context_id, filtered, dry_run)
            detail = self._fetch_context_definition(context_id)

        if plan.get("contextAttributesByName"):
            resolved_attrs = self._resolve_context_attributes_by_name(context_id, plan["contextAttributesByName"])
            if resolved_attrs:
                self._post_context_attributes(context_id, {"contextAttributes": resolved_attrs}, dry_run)
                detail = self._fetch_context_definition(context_id)
            if self._sync_context_attribute_properties(context_id, plan["contextAttributesByName"], dry_run):
                detail = self._fetch_context_definition(context_id)

        if translate_plan and plan.get("mappingRules"):
            if not isinstance(detail, dict):
                detail = {}
            # Apply SOBJECT mappings first so context-to-context mapping can reference the new ids.
            rules = plan.get("mappingRules") or []
            sobject_rules = []
            context_rules = []
            for rule in rules:
                if not isinstance(rule, dict):
                    continue
                if (rule.get("mappingType") or "SOBJECT").upper() == "CONTEXT":
                    context_rules.append(rule)
                else:
                    sobject_rules.append(rule)

            if sobject_rules:
                # Traversal rules are bound by _apply_traversal_hydration; the Connect write takes
                # one only to create its node mapping.
                traversal_rules = [r for r in sobject_rules if r.get("childSObjectField")]
                patch_rules = _connect_rules(sobject_rules, detail)
                if patch_rules:
                    translated = self._translate_mapping_rules(patch_rules, detail)
                    if translated:
                        resolved_updates = self._resolve_context_mapping_ids(detail, translated)
                        if resolved_updates:
                            self._apply_context_mapping_updates(context_id, resolved_updates, dry_run, detail=detail)
                            detail = self._fetch_context_definition(context_id)
                if traversal_rules:
                    self._apply_traversal_hydration(traversal_rules, detail, dry_run)
                    detail = self._fetch_context_definition(context_id)

            if context_rules:
                translated = self._translate_mapping_rules(context_rules, detail)
                if translated:
                    resolved_updates = self._resolve_context_mapping_ids(detail, translated)
                    if resolved_updates:
                        self._apply_context_mapping_updates(context_id, resolved_updates, dry_run, detail=detail)
                        detail = self._fetch_context_definition(context_id)
                self._point_at_definition(context_rules, detail, developer_name, dry_run)

        if plan.get("contextMappingUpdates"):
            resolved_updates = self._resolve_context_mapping_ids(detail, plan["contextMappingUpdates"])
            if resolved_updates:
                plan["contextMappingUpdates"] = resolved_updates

        if plan.get("contextNodes"):
            self._post_context_nodes(context_id, plan["contextNodes"], dry_run)
        # contextMappings already handled above (before attributes) to ensure
        # mapping IDs are available for translate_plan mapping rules; skip here.
        if plan.get("contextMappingUpdates"):
            self._apply_context_mapping_updates(context_id, plan["contextMappingUpdates"], dry_run, detail=detail)
        if plan.get("contextTagsByName"):
            resolved = self._resolve_tags_by_name(context_id, plan["contextTagsByName"])
            if resolved:
                self._post_context_tags(context_id, {"contextTags": resolved}, dry_run)
        if plan.get("contextTags"):
            self._post_context_tags(context_id, plan["contextTags"], dry_run)

        if verify:
            detail = self._fetch_context_definition(context_id)
            self._log_verification(detail, plan)
        self._check_stored(context_id, plan, translate_plan, dry_run)

        if activate:
            self._activate_context_definition(context_id, dry_run)
        elif context_id in self._deactivated_ids:
            self.logger.warning(LEFT_INACTIVE.format(context_id))

    def _check_stored(self, context_id: str, plan: Dict[str, Any], translate_plan: bool, dry_run: bool) -> None:
        """Fail when something the plan names is not in the org after all writes.

        A name that does not resolve is skipped with a warning on the way, and the platform can accept a rule on a
        field that is not deployed, so neither would fail the task.
        """
        if dry_run:
            return
        missing = self._stored(
            not_stored, self._fetch_context_definition(context_id), plan, self._soql, translate_plan)
        if missing:
            raise ContextRequestRefused(not_stored_text(context_id, missing))

    def _create_context_definition_record(self, plan: Dict[str, Any], dry_run: bool) -> Optional[str]:
        """POST to connect/context-definitions to create a new context definition.

        Required plan fields: developerName, label (or name).
        Optional plan fields: startDate, contextTtl, description.
        Use 'createPayload' in the plan to pass additional/override fields directly.
        """
        url, headers = self._build_url_and_headers("connect/context-definitions")
        raw_name = plan.get("label") or plan.get("name") or plan.get("developerName") or ""
        # The name field must be alphanumeric only (API rejects spaces and special chars).
        api_name = "".join(c for c in raw_name if c.isalnum())
        payload: Dict[str, Any] = {
            "name": api_name,
            "developerName": plan.get("developerName"),
        }
        # 'primaryDomainObject' is not accepted by the context-definitions create endpoint
        # (returns JSON_PARSER_ERROR). Omit it; the API does not require it for create.
        for field in ("description", "startDate", "contextTtl", "baseReference",
                      "contextType"):
            if plan.get(field) is not None:
                payload[field] = plan[field]
        if isinstance(plan.get("createPayload"), dict):
            payload.update(plan["createPayload"])
        self.logger.info("Creating context definition: %s", payload.get("developerName"))
        response = self._make_request("post", url, headers=headers, json=payload, dry_run=dry_run)
        if isinstance(response, dict):
            ctx_id = response.get("contextDefinitionId") or response.get("id")
            if ctx_id:
                return ctx_id
            self.logger.warning("Create response missing contextDefinitionId: %s", self._shown(response))
        return None

    def _run_create_flow(
        self,
        context_id: str,
        developer_name: Optional[str],
        plan: Dict[str, Any],
        dry_run: bool,
        activate: bool,
        verify: bool,
    ):
        """Ordered setup flow for a newly created context definition.

        Creates nodes → creates mapping entities → re-fetches → posts attributes
        → applies mapping rules → posts tags → activates.
        This ordering ensures IDs are available at each step.
        """
        translate_plan = self._flag("translate_plan", True)

        # 1. Create nodes. contextNodeDefinitions supports an optional 'parentNodeName' reference
        #    so parent nodes can be specified before child nodes in the list.
        node_defs = plan.get("contextNodeDefinitions")
        if node_defs:
            # An extension has the nodes of its base from the start: a parent can be one of them.
            self._create_context_nodes_hierarchical(
                context_id, node_defs, dry_run,
                existing_detail=None if dry_run else self._fetch_context_definition(context_id))
        elif plan.get("contextNodes"):
            self._post_context_nodes(context_id, plan["contextNodes"], dry_run)

        # 2. Create context mapping entities. In dry_run there is no definition to filter against.
        if plan.get("contextMappings"):
            filtered = (
                plan["contextMappings"] if dry_run
                else self._filter_existing_mappings(context_id, plan["contextMappings"])
            )
            if filtered:
                self._post_context_mappings(context_id, filtered, dry_run)

        # 3. Re-fetch so subsequent steps have node/mapping/attribute IDs.
        # In dry_run the context doesn't exist in the org — skip network calls.
        if dry_run:
            return
        detail = self._fetch_context_definition(context_id)

        # 4. Post attributes by name (nodes now exist in the org).
        if plan.get("contextAttributesByName"):
            resolved_attrs = self._resolve_context_attributes_by_name(context_id, plan["contextAttributesByName"])
            if resolved_attrs:
                self._post_context_attributes(context_id, {"contextAttributes": resolved_attrs}, dry_run)
                detail = self._fetch_context_definition(context_id)
            if self._sync_context_attribute_properties(context_id, plan["contextAttributesByName"], dry_run):
                detail = self._fetch_context_definition(context_id)

        # 5. Apply mapping rules (all IDs now available).
        if translate_plan and plan.get("mappingRules"):
            rules = plan.get("mappingRules", [])
            sobject_rules = [r for r in rules if isinstance(r, dict) and (r.get("mappingType") or "SOBJECT").upper() != "CONTEXT"]
            context_rules = [r for r in rules if isinstance(r, dict) and (r.get("mappingType") or "SOBJECT").upper() == "CONTEXT"]
            if sobject_rules:
                translated = self._translate_mapping_rules(sobject_rules, detail)
                if translated:
                    resolved = self._resolve_context_mapping_ids(detail, translated)
                    if resolved:
                        self._apply_context_mapping_updates(context_id, resolved, dry_run, detail=detail)
                        detail = self._fetch_context_definition(context_id)
                # The write above maps a traversal's attribute without hydration; add the hops.
                traversal_rules = [r for r in sobject_rules if r.get("childSObjectField")]
                if traversal_rules:
                    self._apply_traversal_hydration(traversal_rules, detail, dry_run)
                    detail = self._fetch_context_definition(context_id)
            if context_rules:
                translated = self._translate_mapping_rules(context_rules, detail)
                if translated:
                    resolved = self._resolve_context_mapping_ids(detail, translated)
                    if resolved:
                        self._apply_context_mapping_updates(context_id, resolved, dry_run, detail=detail)
                        detail = self._fetch_context_definition(context_id)
                self._point_at_definition(context_rules, detail, developer_name, dry_run)

        # Also handle explicit contextMappingUpdates if specified.
        if plan.get("contextMappingUpdates"):
            resolved_updates = self._resolve_context_mapping_ids(detail, plan["contextMappingUpdates"])
            if resolved_updates:
                self._apply_context_mapping_updates(context_id, resolved_updates, dry_run, detail=detail)

        # 6. Post tags.
        if plan.get("contextTagsByName"):
            resolved = self._resolve_tags_by_name(context_id, plan["contextTagsByName"])
            if resolved:
                self._post_context_tags(context_id, {"contextTags": resolved}, dry_run)
        if plan.get("contextTags"):
            self._post_context_tags(context_id, plan["contextTags"], dry_run)

        # 7. Verify.
        if verify:
            detail = self._fetch_context_definition(context_id)
            self._log_verification(detail, plan)
        self._check_stored(context_id, plan, translate_plan, dry_run)

        # 8. Activate.
        if activate:
            self._activate_context_definition(context_id, dry_run)

    def _create_context_nodes_hierarchical(
        self, context_id: str, node_defs: list, dry_run: bool, existing_detail: Optional[Dict[str, Any]] = None
    ):
        """Create context nodes one at a time, resolving parentNodeName references.

        Each node_def may contain 'parentNodeName' (a node of this list, in any order,
        or of ``existing_detail``; another one is refused before a write). The node ID captured from the creation response is
        used as 'parentNodeId' for subsequent child nodes.

        Pass ``existing_detail`` (a fetched context definition response) to pre-populate
        the name→ID map from already-existing nodes so child nodes can be correctly
        parented to nodes that were created in a previous run.
        """
        node_id_by_name: Dict[str, str] = {}
        # Pre-populate from existing nodes so parentNodeName references work when adding
        # child nodes beneath parents that already exist in the context definition.
        if existing_detail:
            versions = existing_detail.get("contextDefinitionVersionList", []) if isinstance(existing_detail, dict) else []
            nodes = versions[0].get("contextNodes", []) if versions else []

            def _index_nodes(node_list):
                for node in node_list or []:
                    if not isinstance(node, dict):
                        continue
                    name = node.get("name")
                    nid = node.get("contextNodeId")
                    if name and nid:
                        node_id_by_name[name] = nid
                    child_container = node.get("childNodes", {})
                    children = (
                        child_container.get("contextNodes", [])
                        if isinstance(child_container, dict)
                        else (child_container or [])
                    )
                    _index_nodes(children)

            _index_nodes(nodes)
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-nodes"
        )
        try:
            node_defs = _order_nodes_parent_first(node_defs, known_parents=set(node_id_by_name))
            if not dry_run:
                _refuse_unknown_parents(node_defs, set(node_id_by_name))
        except ValueError as error:
            raise TaskOptionsError(str(error)) from error
        batch_names = {n.get("name") for n in node_defs}
        for node_def in node_defs:
            node_name = node_def.get("name")
            if not node_name:
                raise TaskOptionsError(
                    f"contextNodeDefinitions entry is missing required 'name': {node_def}"
                )
            parent_name = node_def.get("parentNodeName")
            # Only pass fields the context-nodes API accepts; label is not a valid field.
            node_payload = {"name": node_name}
            if parent_name:
                parent_id = node_id_by_name.get(parent_name)
                if parent_id:
                    node_payload["parentNodeId"] = parent_id
                elif dry_run:
                    if parent_name not in batch_names:
                        self.logger.warning(
                            "Parent node '%s' of '%s' is not in this entry of the plan: a real run refuses it unless the "
                            "base or an earlier entry adds it.",
                            parent_name, node_name)
                else:
                    raise CumulusCIException(
                        f"The answer to the creation of node '{parent_name}' has no id, so '{node_name}' would be "
                        "stored as a root instead of under it.")
            self.logger.info("Creating context node: %s", node_name)
            response = self._make_request(
                "post", url, headers=headers,
                json={"contextNodes": [node_payload]}, dry_run=dry_run,
            )
            # Capture node ID from response for child-node parent references.
            if isinstance(response, dict) and node_name:
                created = response.get("contextNodes", [])
                if created and isinstance(created[0], dict):
                    node_id = created[0].get("contextNodeId")
                    if node_id:
                        node_id_by_name[node_name] = node_id
                        continue
                # Fallback: re-fetch the definition to find the node ID.
                if not dry_run:
                    detail = self._fetch_context_definition(context_id)

                    def _find_node_id(nodes, name):
                        for n in nodes or []:
                            if not isinstance(n, dict):
                                continue
                            if n.get("name") == name:
                                return n.get("contextNodeId")
                            child_container = n.get("childNodes", {})
                            children = child_container.get("contextNodes", []) if isinstance(child_container, dict) else (child_container or [])
                            found = _find_node_id(children, name)
                            if found:
                                return found
                        return None

                    versions = detail.get("contextDefinitionVersionList", [])
                    top_nodes = versions[0].get("contextNodes", []) if versions else []
                    node_id = _find_node_id(top_nodes, node_name)
                    if node_id:
                        node_id_by_name[node_name] = node_id

    def _build_url_and_headers(self, endpoint: str):
        url = f"{self.instance_url}/services/data/v{self.api_version}/{endpoint}"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        return url, headers

    def _shown(self, answer: Any, url: Optional[str] = None) -> str:
        """What the org answered, without the values that name the org: the log is kept."""
        return without_org(answer, getattr(self, "org_config", None), url or getattr(self, "instance_url", None))

    def _make_request(self, method, url, dry_run=False, record=True, **kwargs) -> Any:
        """Send one request and return its parsed body; raise ``ContextRequestRefused`` if refused.

        Every caller relies on the raise: a refusal that is only logged lets a build step pass
        with nothing applied. A write is remembered for the message of a run that fails later, unless
        ``record`` is false.
        """
        # No org identifier in a log line or a raised message: the host is the org's instance address, a
        # caller logs what is raised here, and the log is kept.
        path = url_path(url)
        if dry_run:
            self.logger.info(f"[dry-run] {method.upper()} {path} {kwargs.get('json')}")
            return {}
        check_address(method, url, ContextRequestRefused)
        # Creating an extension takes longer than the limit for a read (about 40 s on a 264 scratch org).
        kwargs.setdefault("timeout", _REQUEST_TIMEOUT if method == "get" else _MUTATION_TIMEOUT)
        try:
            response = requests.request(method, url, **kwargs)
        except requests.RequestException as error:
            reason = network_reason(error, url, getattr(self, "org_config", None))
            # from None: the chained error's text names the host, and a traceback is kept in the log too.
            raise ContextRequestRefused(f"{method.upper()} {path} failed: {reason}") from None
        body = None
        if response.ok:
            try:
                body = response.json() if response.text else {}
                if not is_refusal(body):
                    if record and method != "get":
                        self._written += (f"{method.upper()} {url.partition(f'/v{self.api_version}/')[2]}",)
                    return body
            except requests.JSONDecodeError:
                pass  # not an answer of this API: refused below, with its text
        refused = ContextRequestRefused(
            f"{method.upper()} {path} was refused (HTTP {response.status_code}): {self._shown(response.text, url)}"
        )
        refused.text, refused.body = response.text, body
        refused.answered = 400 <= response.status_code < 500 or body is not None
        raise refused

    def _resolve_context_definition_id(self, developer_name: str) -> Optional[str]:
        url, headers = self._build_url_and_headers("connect/context-definitions")
        try:
            context_id = listed_definition_id(self._make_request("get", url, headers=headers), developer_name)
            if context_id == "":
                raise ContextRequestRefused(no_id_text(developer_name))
        except ContextRequestRefused as refused:
            self.logger.warning("Cannot list context definitions; looking up '%s' directly. %s", developer_name, refused)
            context_id = self._resolve_context_definition_id_fallback(developer_name)
            if not context_id:
                # Not the same as "does not exist": the caller would create a duplicate.
                raise
            return context_id
        return context_id or self._resolve_context_definition_id_fallback(developer_name)

    def _resolve_context_definition_id_fallback(self, developer_name: str) -> Optional[str]:
        url, headers = self._build_url_and_headers(f"connect/context-definitions/{developer_name}")
        try:
            response = self._make_request("get", url, headers=headers)
        except ContextRequestRefused as refused:
            # ``body`` is only set for a successful response
            if says_no_such_definition(refused.text, developer_name, successful=refused.body is not None):
                return None
            raise
        context_id = response.get("contextDefinitionId") if isinstance(response, dict) else None
        if not context_id:
            raise ContextRequestRefused(
                f"The lookup of context definition {developer_name} neither returned it nor said there is none: "
                f"{self._shown(response)}")
        return context_id

    def _post_context_nodes(self, context_id: str, payload: Dict[str, Any], dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-nodes"
        )
        self._make_request("post", url, headers=headers, json=payload, dry_run=dry_run)

    def _post_context_mappings(self, context_id: str, payload: Dict[str, Any], dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-mappings"
        )
        self._make_request("post", url, headers=headers, json=payload, dry_run=dry_run)

    def _post_context_tags(self, context_id: str, payload: Dict[str, Any], dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-tags"
        )
        self._make_request("post", url, headers=headers, json=payload, dry_run=dry_run)

    def _post_context_attributes(self, context_id: str, payload: Dict[str, Any], dry_run: bool):
        if not isinstance(payload, dict):
            return
        attributes = payload.get("contextAttributes") or []
        if not isinstance(attributes, list):
            return

        by_node = {}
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
            url, headers = self._build_url_and_headers(
                f"connect/context-nodes/{node_id}/context-attributes"
            )
            self._make_request(
                "post",
                url,
                headers=headers,
                json={"contextAttributes": attrs},
                dry_run=dry_run,
            )

    def _patch_context_mappings(self, context_id: str, payload: Dict[str, Any], dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-mappings"
        )
        def strip_none(value):
            if isinstance(value, dict):
                cleaned = {k: strip_none(v) for k, v in value.items() if v is not None}
                return {k: v for k, v in cleaned.items() if v is not None}
            if isinstance(value, list):
                return [strip_none(v) for v in value if v is not None]
            return value

        if isinstance(payload, dict) and isinstance(payload.get("contextMappings"), list):
            for mapping in payload["contextMappings"]:
                if not isinstance(mapping, dict):
                    continue
                mapping.pop("name", None)
                self._make_request(
                    "patch",
                    url,
                    headers=headers,
                    json={"contextMappings": [strip_none(mapping)]},
                    dry_run=dry_run,
                )
            return
        if isinstance(payload, dict):
            payload.pop("name", None)
        self._make_request(
            "patch",
            url,
            headers=headers,
            json={"contextMappings": [strip_none(payload)]},
            dry_run=dry_run,
        )

    def _post_context_node_mappings(self, context_mapping_id: str, node_mappings: list, dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-mappings/{context_mapping_id}/context-node-mappings"
        )
        self.logger.info(
            "Posting %s context node mapping(s) to %s",
            len(node_mappings),
            context_mapping_id,
        )
        return self._make_request(
            "post",
            url,
            headers=headers,
            json={"contextNodeMappings": node_mappings},
            dry_run=dry_run,
        )

    def _patch_context_node_mappings(self, context_mapping_id: str, node_mappings: list, dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"connect/context-mappings/{context_mapping_id}/context-node-mappings"
        )
        self.logger.info(
            "Patching %s context node mapping(s) to %s",
            len(node_mappings),
            context_mapping_id,
        )
        return self._make_request(
            "patch",
            url,
            headers=headers,
            json={"contextNodeMappings": node_mappings},
            dry_run=dry_run,
        )

    def _normalize_attribute_mappings(self, node_map: Dict[str, Any]):
        if not isinstance(node_map, dict):
            return node_map
        attribute_mappings = node_map.get("attributeMappings")
        if isinstance(attribute_mappings, list):
            node_map = {**node_map, "attributeMappings": {"contextAttributeMappings": attribute_mappings}}
        return node_map

    def _apply_context_mapping_updates(
        self,
        context_id: str,
        payload: Dict[str, Any],
        dry_run: bool,
        detail: Optional[Dict[str, Any]] = None,
    ):
        """Apply mapping updates; node mappings go to the context-node-mappings endpoint.

        On API v67.0 that endpoint's PATCH was recorded as replacing a node
        mapping's whole ``contextAttributeMappings`` list, so a sibling row the
        payload omitted was silently deleted; on 264 (API v68.0) omitted rows were
        kept (see ``skills/context-service/scripts/context_service/_apply.py``). Several plans share a node
        mapping (e.g. PrmPricing, ConstraintEngineNodeStatus and Approvals on
        SalesTransactionItem), so with ``detail`` supplied, existing bound custom
        siblings not re-emitted are merged back into the PATCH, which is right
        under both. A sibling whose stored binding the definition read does not
        show is left out, with a warning; that is safe where omitted rows are kept.
        An id that ``detail`` does not have is refused before any of these updates is written.
        """
        if not isinstance(payload, dict):
            return
        mappings = payload.get("contextMappings")
        if not isinstance(mappings, list):
            return
        if detail:
            detail = self._stored(with_stored_bindings, detail, self._soql, _node_mapping_ids(mappings))
        self._stored(_refuse_unsafe_rows, mappings, detail)
        if not self._deactivate_first:
            self._stored(_refuse_nodes_with_an_edit, mappings, detail)
        existing_children = _existing_node_mapping_children(detail)

        # Split mapping updates: node mappings handled via context-node-mappings endpoint.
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
                    node_map = self._normalize_attribute_mappings(node_map)
                    if not isinstance(node_map, dict):
                        continue
                    node_map = _merge_existing_attribute_mappings(
                        node_map, existing_children, logger=self.logger.info, warn=self.logger.warning
                    )
                    normalized.append(node_map)
                if normalized:
                    self.logger.info(
                        "Applying %s node mapping(s) for mappingId=%s",
                        len(normalized),
                        context_mapping_id,
                    )
                    # POST if no ids; PATCH if ids provided.
                    if any(m.get("contextNodeMappingId") for m in normalized):
                        answer = self._patch_context_node_mappings(context_mapping_id, normalized, dry_run)
                    else:
                        answer = self._post_context_node_mappings(context_mapping_id, normalized, dry_run)
                    # A plan's own mappedContextDefinitionName is set via the ContextNodeMapping
                    # sObject REST API: the Connect write has no property for it.
                    mapped_ctx_def = mapping.get("mappedContextDefinitionName")
                    if mapped_ctx_def:
                        for node_mapping_id in self._stored(_written_node_mapping_ids, normalized, answer, dry_run):
                            self._set_mapped_context_definition(node_mapping_id, mapped_ctx_def, dry_run)
                mapping = _own_fields(mapping)
                if not mapping:
                    continue
            remaining.append(mapping)

        if remaining:
            self._patch_context_mappings(context_id, {"contextMappings": _keep_default(remaining, detail)}, dry_run)

    def _resolve_context_mapping_ids(self, detail: Dict[str, Any], payload: Dict[str, Any]):
        if not isinstance(payload, dict):
            return payload
        mappings = payload.get("contextMappings")
        if not isinstance(mappings, list):
            return payload
        if not isinstance(detail, dict):
            return payload
        versions = detail.get("contextDefinitionVersionList", [])
        mapping_list = versions[0].get("contextMappings", []) if versions else []
        index = {m.get("name"): m for m in mapping_list if isinstance(m, dict) and m.get("name")}
        changed = False
        resolved = []
        for mapping in mappings:
            if not isinstance(mapping, dict):
                resolved.append(mapping)
                continue
            if not mapping.get("contextMappingId") and mapping.get("name") in index:
                mapping = {**mapping, "contextMappingId": index[mapping["name"]].get("contextMappingId")}
                changed = True
            resolved.append(mapping)
        if not changed:
            return payload
        return {**payload, "contextMappings": resolved}

    def _fetch_context_definition(self, context_id: str) -> Dict[str, Any]:
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}"
        )
        response = self._make_request("get", url, headers=headers)
        if isinstance(response, list):
            if len(response) == 1 and isinstance(response[0], dict):
                return response[0]
            self.logger.warning("Unexpected list response for context definition; skipping validation.")
            return {}
        return response or {}

    def _set_mapped_context_definition(self, node_mapping_id: str, developer_name: str, dry_run: bool = False):
        """Set MappedContextDefinition on a ContextNodeMapping sObject record.

        The Connect write that creates a node mapping refuses the property, so we update the
        sObject directly via the REST API.
        """
        url, headers = self._build_url_and_headers(
            f"sobjects/ContextNodeMapping/{node_mapping_id}"
        )
        payload = {"MappedContextDefinition": developer_name}
        self.logger.info(
            "Setting MappedContextDefinition=%s on ContextNodeMapping %s",
            developer_name,
            node_mapping_id,
        )
        self._make_request("patch", url, headers=headers, json=payload, dry_run=dry_run)

    def _point_at_definition(
        self, context_rules: List[Dict[str, Any]], detail: Dict[str, Any], developer_name: Optional[str], dry_run: bool
    ):
        """Set MappedContextDefinition on the CONTEXT rules' node mappings that have none."""
        name = developer_name or detail.get("developerName") or detail.get("contextDefinitionId")
        to_set, notes = self._stored(definitions_to_set, context_rules, detail, name, self._soql)
        for note in notes:
            self.logger.warning(note)
        for node_mapping_id in to_set:
            self._set_mapped_context_definition(node_mapping_id, name, dry_run)

    def _soql(self, query: str, tooling: bool = False) -> List[Dict[str, Any]]:
        """Every record a query returns, from all pages of the answer. Runs in a dry run too."""
        url, headers = self._build_url_and_headers("tooling/query" if tooling else "query")
        params: Optional[Dict[str, str]] = {"q": query}
        records: List[Dict[str, Any]] = []
        while url:
            page = self._make_request("get", url, headers=headers, **({"params": params} if params else {}))
            page = page if isinstance(page, dict) else {}
            records.extend(page.get("records") or [])
            url, params = page.get("nextRecordsUrl"), None
            url = url and f"{self.instance_url}{url}"
        return records

    def _stored(self, function, *args):
        """Call a helper shared with the scripts; what it refuses fails this task."""
        try:
            return function(*args)
        except ContextClientError as error:
            raise ContextRequestRefused(str(error)) from error

    def _apply_traversal_hydration(
        self, rules: List[Dict[str, Any]], detail: Dict[str, Any], dry_run: bool
    ) -> None:
        """Create ContextAttributeMapping + ContextAttrHydrationDetail for relationship-traversal
        mapping rules entirely via the SObject REST API.

        Re-runs are idempotent: if the ContextAttributeMapping already has both hops, we skip
        without touching anything; if it has the rule's first hop alone, we add the second; if it
        is bound to anything else, we leave it and log a warning naming both. A request the
        platform refuses, or a create that returns no id, raises. Existing hydration is read from ``detail``
        (the Connect GET), completed from the stored rows, because the GET can leave a hop out
        (``_stored.with_stored_bindings``).

        Two chained ContextAttrHydrationDetail records are created per rule:
          parent: source SObject + relationship field (e.g. Quote.Account)
          child:  target SObject + field, linked via ParentHydrationDetailId (e.g. Account.Name)
        """
        _, attr_index = self._collect_context_indexes(detail, {})
        detail = self._stored(with_stored_bindings, detail, self._soql, _node_mapping_ids_of_rules(detail, rules))
        self._stored(_refuse_traversals_from_another_object, detail, rules)
        existing_hydration = _existing_sobject_hydration(detail)

        for rule in rules:
            attr_name = rule.get("contextAttribute")
            mapping_name = rule.get("mappingName")
            node_name = rule.get("contextNode")
            s_object = rule.get("sObject")
            s_object_field = rule.get("sObjectField")
            child_s_object = rule.get("childSObject")
            child_s_object_field = rule.get("childSObjectField")
            if not all([attr_name, mapping_name, node_name, s_object, s_object_field, child_s_object, child_s_object_field]):
                continue

            node_mapping_id = _node_mapping_id_for(detail, rule)
            if not node_mapping_id:
                self.logger.warning(
                    "Cannot resolve node mapping for %s (mapping=%s, node=%s); skipping%s",
                    attr_name, mapping_name, node_name,
                    " (a dry run creates none; a real run binds it if it creates one)" if dry_run else "",
                )
                continue

            # Query the existing ContextAttributeMapping for this attribute on this node mapping:
            # the same attribute name can be mapped elsewhere, in this definition or another.
            soql = (
                f"SELECT Id,CreatedDate FROM ContextAttributeMapping "
                f"WHERE ContextNodeMappingId={soql_quote(node_mapping_id)} "
                f"AND ContextInputAttributeName={soql_quote(attr_name)} ORDER BY CreatedDate DESC"
            )
            existing_mappings = self._soql(soql)

            if existing_mappings:
                keeper_id = _row_for_traversal(
                    [row["Id"] for row in existing_mappings], existing_hydration,
                    s_object, s_object_field, child_s_object, child_s_object_field)
            else:
                # No ContextAttributeMapping yet — create one via SObject API.
                attr_id = attr_index.get((node_name, attr_name))
                if not attr_id:
                    self.logger.warning(
                        "Cannot create ContextAttributeMapping for %s: attr_id unresolved", attr_name
                    )
                    continue
                cam_url, cam_headers = self._build_url_and_headers("sobjects/ContextAttributeMapping")
                cam_resp = self._make_request(
                    "post", cam_url, headers=cam_headers,
                    json={
                        "ContextNodeMappingId": node_mapping_id,
                        "ContextAttributeId": attr_id,
                        "ContextInputAttributeName": attr_name,
                    },
                    dry_run=dry_run,
                )
                if dry_run:
                    continue
                keeper_id = self._created_id(cam_resp, "ContextAttributeMapping", attr_name)

            hd_url, hd_headers = self._build_url_and_headers("sobjects/ContextAttrHydrationDetail")
            existing = existing_hydration.get(keeper_id)
            if existing:
                state, info = _match_traversal(
                    existing, s_object, s_object_field, child_s_object, child_s_object_field
                )
                if state == "present":
                    self.logger.info(
                        "Traversal hydration already exists for %s; skipping", attr_name
                    )
                    continue
                if state == "different":
                    self.logger.warning("Not changing %s: %s", attr_name, info)
                    continue
                parent_id = info
                self.logger.info(
                    "Adding the missing second hop for %s: %s.%s",
                    attr_name, child_s_object, child_s_object_field,
                )
            else:
                # Insert parent + child ContextAttrHydrationDetail records.
                self.logger.info(
                    "Creating traversal hydration for %s: %s.%s → %s.%s",
                    attr_name, s_object, s_object_field, child_s_object, child_s_object_field,
                )
                parent_resp = self._make_request(
                    "post", hd_url, headers=hd_headers,
                    json={"ContextAttributeMappingId": keeper_id, "ObjectName": s_object, "QueryAttribute": s_object_field},
                    dry_run=dry_run,
                )
                if dry_run:
                    continue
                parent_id = self._created_id(parent_resp, "first-hop ContextAttrHydrationDetail", attr_name)
            child_resp = self._make_request(
                "post", hd_url, headers=hd_headers,
                json={
                    "ContextAttributeMappingId": keeper_id,
                    "ObjectName": child_s_object,
                    "QueryAttribute": child_s_object_field,
                    "ParentHydrationDetailId": parent_id,
                },
                dry_run=dry_run,
            )
            if not dry_run:
                self._created_id(child_resp, "second-hop ContextAttrHydrationDetail", attr_name)

    def _created_id(self, response: Any, what: str, attr_name: str) -> str:
        """The id of a row a traversal rule just created; without one the rule is not applied."""
        record_id = _record_id(response)
        if not record_id:
            raise ContextRequestRefused(
                f"No id returned for the {what} of {attr_name}, so its traversal is not bound: {self._shown(response)}"
            )
        return record_id

    def _is_context_active(self, context_id: str) -> bool:
        detail = self._fetch_context_definition(context_id)
        if not isinstance(detail, dict):
            return False
        if detail.get("isActive") is not None or detail.get("active") is not None:
            return bool(detail.get("isActive") or detail.get("active"))
        versions = detail.get("contextDefinitionVersionList", [])
        if versions and isinstance(versions[0], dict):
            return bool(versions[0].get("isActive"))
        return False

    def _warn_linked_transformations(self, context_id: str):
        """Name the DPE definitions that a deactivation takes down with the context definition.

        A definition without links answers ``isSuccess`` false, with an empty list. An answer without the list is refused.
        """
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}/context-transformations"
        )
        try:
            answer = self._make_request("get", url, headers=headers)
        except ContextRequestRefused as exc:
            if not isinstance(exc.body, dict) or "contextDefinitionTransformations" not in exc.body:
                raise
            answer = exc.body
        if not isinstance(answer, dict) or not isinstance(answer.get("contextDefinitionTransformations"), list):
            raise ContextRequestRefused(
                f"GET {url_path(url)} answered without the list of linked definitions: {self._shown(answer)}")
        names = [t.get("name") for t in answer["contextDefinitionTransformations"]]
        if names:
            self.logger.warning(
                f"Linked DPE definitions: {', '.join(names)}. Deactivating makes them inactive, and activating "
                "the context again does not bring them back."
            )

    def _set_context_active(self, context_id: str, is_active: bool, dry_run: bool):
        if not is_active:
            self._warn_linked_transformations(context_id)
        url, headers = self._build_url_and_headers(
            f"connect/context-definitions/{context_id}"
        )
        payload = {"isActive": "true" if is_active else "false"}
        before = self._deactivated_ids
        if not is_active and not dry_run:
            self._deactivated_ids += (context_id,)  # also when the answer is lost
        try:
            self._make_request("patch", url, headers=headers, json=payload, dry_run=dry_run, record=False)
        except ContextRequestRefused as refused:
            if refused.answered:
                self._deactivated_ids = before  # it is as it was
            raise
        if is_active:
            self._deactivated_ids = tuple(i for i in self._deactivated_ids if i != context_id)

    def _collect_context_indexes(self, detail: Dict[str, Any], plan: Dict[str, Any]):
        if not isinstance(detail, dict):
            return {}, {}
        versions = detail.get("contextDefinitionVersionList", [])
        mappings = versions[0].get("contextMappings", []) if versions else []

        node_index = {}
        attr_index = {}

        for mapping in mappings or []:
            if not isinstance(mapping, dict):
                continue
            for node_map in mapping.get("contextNodeMappings") or []:
                if not isinstance(node_map, dict):
                    continue
                node_name = node_map.get("contextNodeName")
                node_id = node_map.get("contextNodeId")
                if node_name:
                    node_index[node_name] = node_id
                for attr in node_map.get("attributeMappings", []) or []:
                    if not isinstance(attr, dict):
                        continue
                    attr_name = attr.get("contextAttributeName")
                    attr_id = attr.get("contextAttributeId")
                    if node_name and attr_name:
                        attr_index[(node_name, attr_name)] = attr_id

        context_nodes = versions[0].get("contextNodes", []) if versions else []

        def walk(nodes):
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                node_id = node.get("contextNodeId")
                node_name = node.get("name")
                if node_name and node_id:
                    node_index.setdefault(node_name, node_id)
                attrs_container = node.get("attributes", {})
                if isinstance(attrs_container, list):
                    attrs = attrs_container
                else:
                    if not isinstance(attrs_container, dict):
                        attrs_container = {}
                    attrs = attrs_container.get("contextAttributes", [])
                for attr in attrs or []:
                    if not isinstance(attr, dict):
                        continue
                    attr_name = attr.get("name")
                    attr_id = attr.get("contextAttributeId")
                    if node_name and attr_name and attr_id:
                        attr_index.setdefault((node_name, attr_name), attr_id)
                child_nodes_container = node.get("childNodes", {})
                if isinstance(child_nodes_container, list):
                    child_nodes = child_nodes_container
                else:
                    if not isinstance(child_nodes_container, dict):
                        child_nodes_container = {}
                    child_nodes = child_nodes_container.get("contextNodes", [])
                walk(child_nodes)

        walk(context_nodes)

        # Include attributes from plan contextNodes so validation passes for newly added attributes.
        plan_nodes = plan.get("contextNodes")
        if isinstance(plan_nodes, dict):
            plan_nodes_list = plan_nodes.get("contextNodes", [])
        else:
            plan_nodes_list = []
        for node in plan_nodes_list:
            node_name = node.get("name")
            if node_name:
                node_index.setdefault(node_name, None)
            attrs_container = node.get("attributes", {})
            if isinstance(attrs_container, list):
                attrs = attrs_container
            else:
                if not isinstance(attrs_container, dict):
                    attrs_container = {}
                attrs = attrs_container.get("contextAttributes", [])
            for attr in attrs:
                attr_name = attr.get("name")
                if node_name and attr_name:
                    attr_index.setdefault((node_name, attr_name), None)

        for attr in plan.get("contextAttributesByName", []) or []:
            if not isinstance(attr, dict):
                continue
            node_name = attr.get("nodeName")
            attr_name = attr.get("name")
            if node_name and attr_name:
                node_index.setdefault(node_name, None)
                attr_index.setdefault((node_name, attr_name), None)

        return node_index, attr_index

    def _validate_plan(self, context_id: str, plan: Dict[str, Any]):
        try:
            detail = self._fetch_context_definition(context_id)
            if not isinstance(detail, dict):
                self.logger.warning("Unexpected context definition response; skipping node/attribute validation.")
                detail = {}
            node_index, attr_index = self._collect_context_indexes(detail, plan)

            def check_mapping(mapping_name, node_name, attr_name):
                if node_name not in node_index:
                    self.logger.warning(f"[plan] Mapping {mapping_name}: node '{node_name}' not found.")
                if attr_name and (node_name, attr_name) not in attr_index:
                    self.logger.warning(
                        f"[plan] Mapping {mapping_name}: attribute '{node_name}.{attr_name}' not found."
                    )

            mapping_updates = plan.get("contextMappingUpdates", {})
            if isinstance(mapping_updates, dict):
                mapping_updates_list = mapping_updates.get("contextMappings", [])
            else:
                self.logger.warning("contextMappingUpdates must be an object; skipping mapping validation.")
                mapping_updates_list = []
            for mapping in mapping_updates_list:
                if not isinstance(mapping, dict):
                    continue
                mapping_name = mapping.get("name") or "<unnamed>"
                node_maps = mapping.get("contextNodeMappings", {})
                if isinstance(node_maps, dict):
                    node_maps = node_maps.get("contextNodeMappings", [])
                for node_map in node_maps or []:
                    if not isinstance(node_map, dict):
                        continue
                    node_name = node_map.get("contextNode")
                    attr_maps = node_map.get("contextAttributeMappings", [])
                    if isinstance(attr_maps, dict):
                        attr_maps = attr_maps.get("contextAttributeMappings", [])
                    for attr_map in attr_maps or []:
                        if not isinstance(attr_map, dict):
                            continue
                        attr_name = attr_map.get("contextAttribute")
                        check_mapping(mapping_name, node_name, attr_name)

            for rule in plan.get("mappingRules", []):
                mapping_name = rule.get("mappingName") or "<unnamed>"
                node_name = rule.get("contextNode")
                attr_name = rule.get("contextAttribute")
                check_mapping(mapping_name, node_name, attr_name)
        except Exception as exc:
            self.logger.error(
                "Plan validation failed: %s (plan=%s, context=%s, updates=%s)",
                exc,
                type(plan).__name__,
                type(detail).__name__ if 'detail' in locals() else "n/a",
                type(plan.get("contextMappingUpdates")).__name__ if isinstance(plan, dict) else "n/a",
            )
            raise

    def _resolve_tags_by_name(self, context_id: str, tag_specs: Any):
        if not isinstance(tag_specs, list):
            raise TaskOptionsError("contextTagsByName must be a list")
        detail = self._fetch_context_definition(context_id)
        versions = detail.get("contextDefinitionVersionList", [])
        if not versions:
            self.logger.warning("No contextDefinitionVersionList found; cannot resolve tags by name.")
            return []
        nodes = versions[0].get("contextNodes", [])

        node_index = {}
        attr_index = {}
        node_tag_index = {}
        attr_tag_index = {}

        def walk(node_list):
            for node in node_list or []:
                if not isinstance(node, dict):
                    continue
                node_id = node.get("contextNodeId")
                node_name = node.get("name")
                if node_id and node_name:
                    node_index[node_name] = node_id
                attrs_container = node.get("attributes", {})
                if isinstance(attrs_container, list):
                    attrs = attrs_container
                else:
                    if not isinstance(attrs_container, dict):
                        attrs_container = {}
                    attrs = attrs_container.get("contextAttributes", [])
                for attr in attrs or []:
                    attr_id = attr.get("contextAttributeId")
                    attr_name = attr.get("name")
                    if attr_id and node_name and attr_name:
                        attr_index[(node_name, attr_name)] = attr_id
                        tags = attr.get("attributeTags") or attr.get("tags") or []
                        if isinstance(tags, list):
                            attr_tag_index[(node_name, attr_name)] = {
                                t.get("name") for t in tags if isinstance(t, dict) and t.get("name")
                            }
                tags = node.get("tags") or []
                if isinstance(tags, list) and node_name:
                    node_tag_index[node_name] = {
                        t.get("name") for t in tags if isinstance(t, dict) and t.get("name")
                    }
                child_nodes_container = node.get("childNodes", {})
                if isinstance(child_nodes_container, list):
                    child_nodes = child_nodes_container
                else:
                    if not isinstance(child_nodes_container, dict):
                        child_nodes_container = {}
                    child_nodes = child_nodes_container.get("contextNodes", [])
                walk(child_nodes)

        walk(nodes)

        resolved = []
        for spec in tag_specs:
            if not isinstance(spec, dict):
                continue
            tag_name = spec.get("name")
            node_name = spec.get("nodeName")
            attr_name = spec.get("attributeName")
            if not tag_name or not node_name:
                continue
            if attr_name:
                attr_id = attr_index.get((node_name, attr_name))
                if not attr_id:
                    self.logger.warning(f"Attribute tag not resolved: {node_name}.{attr_name}")
                    continue
                existing = attr_tag_index.get((node_name, attr_name), set())
                if tag_name in existing:
                    continue
                resolved.append({"contextAttributeId": attr_id, "name": tag_name})
            else:
                node_id = node_index.get(node_name)
                if not node_id:
                    self.logger.warning(f"Node tag not resolved: {node_name}")
                    continue
                existing = node_tag_index.get(node_name, set())
                if tag_name in existing:
                    continue
                resolved.append({"contextNodeId": node_id, "name": tag_name})
        return resolved

    def _resolve_context_attributes_by_name(self, context_id: str, attr_specs: Any):
        if not isinstance(attr_specs, list):
            raise TaskOptionsError("contextAttributesByName must be a list")
        detail = self._fetch_context_definition(context_id)
        versions = detail.get("contextDefinitionVersionList", []) if isinstance(detail, dict) else []
        nodes = versions[0].get("contextNodes", []) if versions else []

        node_index = {}
        attr_index = {}

        def walk_nodes(node_list):
            for node in node_list or []:
                if not isinstance(node, dict):
                    continue
                node_id = node.get("contextNodeId")
                node_name = node.get("name")
                if node_name and node_id:
                    node_index[node_name] = node_id
                attrs_container = node.get("attributes", {})
                if isinstance(attrs_container, list):
                    attrs = attrs_container
                else:
                    if not isinstance(attrs_container, dict):
                        attrs_container = {}
                    attrs = attrs_container.get("contextAttributes", [])
                for attr in attrs or []:
                    if not isinstance(attr, dict):
                        continue
                    attr_name = attr.get("name")
                    attr_id = attr.get("contextAttributeId")
                    if node_name and attr_name and attr_id:
                        attr_index[(node_name, attr_name)] = attr_id
                child_nodes_container = node.get("childNodes", {})
                if isinstance(child_nodes_container, list):
                    child_nodes = child_nodes_container
                else:
                    if not isinstance(child_nodes_container, dict):
                        child_nodes_container = {}
                    child_nodes = child_nodes_container.get("contextNodes", [])
                walk_nodes(child_nodes)

        walk_nodes(nodes)

        resolved = []
        for spec in attr_specs:
            if not isinstance(spec, dict):
                continue
            node_name = spec.get("nodeName")
            if not node_name or node_name not in node_index:
                self.logger.warning(f"Context node not resolved for attribute add: {node_name}")
                continue
            attr_name = spec.get("name")
            if attr_name and (node_name, attr_name) in attr_index:
                continue
            attr_payload = {
                "contextNodeId": node_index[node_name],
                "name": attr_name,
                "dataType": spec.get("dataType", "STRING"),
                "fieldType": spec.get("fieldType", "INPUTOUTPUT"),
            }
            if "isTransient" in spec:
                attr_payload["isTransient"] = self._as_bool(spec.get("isTransient"))
            resolved.append(attr_payload)
        return resolved

    def _sync_context_attribute_properties(
        self, context_id: str, attr_specs: Any, dry_run: bool
    ) -> bool:
        """Patch mutable properties on existing context attributes.

        The create path is idempotent and skips attributes that already exist, so
        changes such as isTransient need a separate update path for reruns.
        """
        if not isinstance(attr_specs, list):
            raise TaskOptionsError("contextAttributesByName must be a list")

        detail = self._fetch_context_definition(context_id)
        versions = detail.get("contextDefinitionVersionList", []) if isinstance(detail, dict) else []
        nodes = versions[0].get("contextNodes", []) if versions else []
        attr_index: Dict[tuple, Dict[str, Any]] = {}

        def walk_nodes(node_list):
            for node in node_list or []:
                if not isinstance(node, dict):
                    continue
                node_name = node.get("name")
                attrs_container = node.get("attributes", {})
                if isinstance(attrs_container, list):
                    attrs = attrs_container
                else:
                    if not isinstance(attrs_container, dict):
                        attrs_container = {}
                    attrs = attrs_container.get("contextAttributes", [])
                for attr in attrs or []:
                    if not isinstance(attr, dict):
                        continue
                    attr_name = attr.get("name")
                    attr_id = attr.get("contextAttributeId")
                    if node_name and attr_name and attr_id:
                        attr_index[(node_name, attr_name)] = attr
                child_nodes_container = node.get("childNodes", {})
                if isinstance(child_nodes_container, list):
                    child_nodes = child_nodes_container
                else:
                    if not isinstance(child_nodes_container, dict):
                        child_nodes_container = {}
                    child_nodes = child_nodes_container.get("contextNodes", [])
                walk_nodes(child_nodes)

        walk_nodes(nodes)

        changed = False
        for spec in attr_specs:
            if not isinstance(spec, dict) or "isTransient" not in spec:
                continue
            attr = attr_index.get((spec.get("nodeName"), spec.get("name")))
            if not attr:
                continue
            desired = self._as_bool(spec.get("isTransient"))
            current = attr.get("isTransient")
            if current is None:
                current = attr.get("IsTransient")
            if self._as_bool(current) == desired:
                continue
            attr_id = attr.get("contextAttributeId")
            self.logger.info(
                "Updating ContextAttribute %s.%s IsTransient=%s",
                spec.get("nodeName"),
                spec.get("name"),
                desired,
            )
            self._patch_context_attribute(attr_id, {"IsTransient": desired}, dry_run)
            changed = True
        return changed

    def _patch_context_attribute(self, context_attribute_id: str, payload: Dict[str, Any], dry_run: bool):
        url, headers = self._build_url_and_headers(
            f"sobjects/ContextAttribute/{context_attribute_id}"
        )
        self._make_request("patch", url, headers=headers, json=payload, dry_run=dry_run)

    @staticmethod
    def _as_bool(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        if isinstance(value, (int, float)):
            return value != 0
        return str(value).lower() in {"1", "true", "yes"}

    def _translate_mapping_rules(self, mapping_rules, detail):
        if not isinstance(mapping_rules, list):
            raise TaskOptionsError("mappingRules must be a list")

        if not isinstance(detail, dict):
            return None

        _versions = detail.get("contextDefinitionVersionList", [])
        _version0_mappings = _versions[0].get("contextMappings", []) if _versions else []

        mapping_index = {}
        for mapping in _version0_mappings:
            if isinstance(mapping, dict) and mapping.get("name"):
                mapping_index[mapping["name"]] = mapping

        node_index, attr_index = self._collect_context_indexes(detail, {})

        # Build parent_node_id_by_node_name so child node mappings can set mappedContextNodeId.
        # CS DocGen requires this on child node mappings to resolve repeating-section records.
        parent_node_id_by_node_name: Dict[str, str] = {}
        def _collect_parent_ids(nodes_list, parent_id=None):
            for node in nodes_list if isinstance(nodes_list, list) else []:
                name = node.get("name")
                nid = node.get("contextNodeId")
                if parent_id and name:
                    parent_node_id_by_node_name[name] = parent_id
                child_container = node.get("childNodes", {})
                children = (
                    child_container if isinstance(child_container, list)
                    else child_container.get("contextNodes", []) if isinstance(child_container, dict)
                    else []
                )
                _collect_parent_ids(children, nid)
        for _v in _versions[:1]:
            _collect_parent_ids(_v.get("contextNodes", []))

        def find_attr_mapping_id(node_name, attr_name):
            for mapping in _version0_mappings:
                if not isinstance(mapping, dict):
                    continue
                for node_map in mapping.get("contextNodeMappings", []) or []:
                    if node_map.get("contextNodeName") != node_name:
                        continue
                    for attr_map in node_map.get("attributeMappings", []) or []:
                        if attr_map.get("contextAttributeName") == attr_name:
                            return attr_map.get("contextAttributeMappingId")
            return None

        # Group attribute mappings by (mappingId, nodeId, node mapping, sObject) so all attributes for the
        # same node land in a single node-mapping POST rather than one per rule (which causes
        # DUPLICATE_VALUE errors when the node mapping already exists from the first rule).
        grouped: Dict[tuple, Dict] = {}
        for rule in mapping_rules:
            if not isinstance(rule, dict):
                continue
            mapping_name = rule.get("mappingName")
            node_name = rule.get("contextNode")
            attr_name = rule.get("contextAttribute")
            if not mapping_name or not node_name or not attr_name:
                continue

            mapping_meta = mapping_index.get(mapping_name)
            if not mapping_meta:
                self.logger.warning(f"Mapping not found for rule: {mapping_name}")
                continue
            mapping_id = mapping_meta.get("contextMappingId")
            if not mapping_id:
                self.logger.warning(f"Mapping id not found for rule: {mapping_name}")
                continue

            node_map_meta = node_mapping_for(mapping_meta, rule)
            node_id = (node_map_meta or {}).get("contextNodeId") or node_index.get(node_name)
            if not node_id:
                self.logger.warning(f"Context node id not found for rule: {mapping_name} -> {node_name}")
                continue

            attr_id = attr_index.get((node_name, attr_name))
            if not attr_id:
                self.logger.warning(
                    f"Context attribute id not found for rule: {mapping_name} -> {node_name}.{attr_name}"
                )
                continue

            attr_mapping_id = None
            existing_input_name = None
            if node_map_meta:
                for attr_map in node_map_meta.get("attributeMappings", []) or []:
                    if attr_map.get("contextAttributeName") == attr_name:
                        attr_mapping_id = attr_map.get("contextAttributeMappingId")
                        existing_input_name = attr_map.get("contextInputAttributeName")
                        break

            mapping_type = (rule.get("mappingType") or "SOBJECT").upper()
            requested_input = rule.get("sObjectField")
            if mapping_type != "CONTEXT" and attr_name == "TransactionType":
                self.logger.info(
                    f"Skipping TransactionType mapping update for {mapping_name} -> {node_name}"
                )
                continue
            if mapping_type == "CONTEXT":
                # The node mapping's MappedContextDefinition is set apart: see _point_at_definition.
                if attr_mapping_id and (requested_input is None or requested_input == existing_input_name):
                    self.logger.info(
                        f"Skipping existing attribute mapping for {mapping_name} -> {node_name}.{attr_name}"
                    )
                    continue
                if attr_mapping_id and requested_input and requested_input != existing_input_name:
                    self.logger.warning(
                        f"Existing attribute mapping differs for {mapping_name} -> {node_name}.{attr_name}; skipping update."
                    )
                    continue
            else:
                if attr_mapping_id and (not requested_input or rule.get("childSObjectField")):
                    # Nothing to bind here, and the platform clears the binding of a row re-sent
                    # without hydration. Left out, the row keeps what it has.
                    self.logger.info(
                        f"Leaving existing attribute mapping for {mapping_name} -> {node_name}.{attr_name}"
                    )
                    continue
                # For SOBJECT mappings, allow updates to align with desired hydration details.
                if attr_mapping_id and requested_input == existing_input_name:
                    self.logger.info(
                        f"Updating existing attribute mapping for {mapping_name} -> {node_name}.{attr_name}"
                    )
            # For SOBJECT mappings, contextInputAttributeName should remain the context attribute name.
            context_attribute_mapping = {
                "contextAttributeId": attr_id,
                "contextInputAttributeName": attr_name,
            }
            mapped_context_node_id = None
            if mapping_type == "CONTEXT":
                source_node = rule.get("sourceContextNode")
                source_attr = rule.get("sourceContextAttribute")
                source_node_id = node_index.get(source_node)
                source_attr_id = attr_index.get((source_node, source_attr))
                source_attr_mapping_id = find_attr_mapping_id(source_node, source_attr)
                if not source_node_id or not source_attr_id or not source_attr_mapping_id:
                    self.logger.warning(
                        f"Context source not resolved for rule: {mapping_name} -> {source_node}.{source_attr}"
                    )
                    continue
                context_attribute_mapping["contextInputAttributeName"] = attr_name
                context_attribute_mapping["hydrationDetails"] = {
                    "contextAttrContextHydrationDetails": [
                        {
                            "queryAttribute": source_attr_id,
                            "parentAttributeMappingId": source_attr_mapping_id,
                        }
                    ]
                }
                mapped_context_node_id = source_node_id
            else:
                if rule.get("sObject") and rule.get("sObjectField"):
                    hydration_entry: Dict[str, Any] = {
                        "sObjectDomain": rule.get("sObject"),
                        "queryAttribute": rule.get("sObjectField"),
                    }
                    if not rule.get("childSObjectField"):
                        # Simple field mapping — include hydration in the PATCH payload.
                        # Traversal rules (childSObjectField set) are handled separately via
                        # _apply_traversal_hydration (SObject REST), not in this PATCH.
                        context_attribute_mapping["hydrationDetails"] = {
                            "contextAttrHydrationDetails": [hydration_entry]
                        }
            if attr_mapping_id:
                context_attribute_mapping["contextAttributeMappingId"] = attr_mapping_id

            # An existing node mapping has its object: a rule that leaves it out belongs with the others.
            s_object = rule.get("sObject") or (node_map_meta or {}).get("sObjectName")
            group_key = (
                mapping_id, node_id, (node_map_meta or {}).get("contextNodeMappingId"), (s_object or "").casefold())
            if group_key not in grouped:
                # For child nodes, derive mappedContextNodeId from the hierarchy so that CS
                # DocGen can resolve repeating-section records (e.g. QuoteLineItems for Line).
                effective_mapped_node_id = mapped_context_node_id or parent_node_id_by_node_name.get(node_name)
                grouped[group_key] = {
                    "contextMappingId": mapping_id,
                    "contextNodeMappings": {
                        "contextNodeMappings": [
                            {
                                "contextNodeId": node_id,
                                "contextNodeMappingId": (node_map_meta or {}).get("contextNodeMappingId"),
                                "sObjectName": rule.get("sObject"),
                                "mappedContextNodeId": effective_mapped_node_id,
                                "attributeMappings": {
                                    "contextAttributeMappings": []
                                },
                            }
                        ]
                    },
                }
            entry = grouped[group_key]["contextNodeMappings"]["contextNodeMappings"][0]
            entry["sObjectName"] = entry["sObjectName"] or rule.get("sObject")
            entry["attributeMappings"]["contextAttributeMappings"].append(context_attribute_mapping)

        updates = list(grouped.values())
        if not updates:
            return None
        return {"contextMappings": updates}

    def _collect_node_names(self, detail: Dict[str, Any]) -> set:
        """Return the set of all node names present in a context definition detail response."""
        names: set = set()
        versions = detail.get("contextDefinitionVersionList", []) if isinstance(detail, dict) else []
        nodes = versions[0].get("contextNodes", []) if versions else []

        def walk(node_list):
            for node in node_list or []:
                if not isinstance(node, dict):
                    continue
                name = node.get("name")
                if name:
                    names.add(name)
                child_container = node.get("childNodes", {})
                children = (
                    child_container.get("contextNodes", [])
                    if isinstance(child_container, dict)
                    else (child_container or [])
                )
                walk(children)

        walk(nodes)
        return names

    def _filter_existing_mappings(self, context_id: str, payload: Dict[str, Any]):
        detail = self._fetch_context_definition(context_id)
        if not isinstance(detail, dict):
            return payload
        _versions = detail.get("contextDefinitionVersionList", [])
        existing = {
            mapping.get("name")
            for mapping in (_versions[0].get("contextMappings", []) if _versions else [])
            if isinstance(mapping, dict)
        }
        if not isinstance(payload, dict):
            return payload
        mappings = payload.get("contextMappings")
        if not isinstance(mappings, list):
            return payload
        filtered = [m for m in mappings if isinstance(m, dict) and m.get("name") not in existing]
        if not filtered:
            return None
        return {**payload, "contextMappings": filtered}

    def _log_verification(self, detail: Dict[str, Any], plan: Dict[str, Any]):
        """Log how the definition compares with the plan (``_apply.verify_plan``)."""
        if not isinstance(detail, dict):
            self.logger.warning("Verification skipped: context definition response not a dict.")
            return
        versions = detail.get("contextDefinitionVersionList", [])
        if not versions or not isinstance(versions[0], dict):
            self.logger.warning("Verification skipped: missing contextDefinitionVersionList.")
            return
        result = self._stored(verify_plan, detail, plan, self._soql)
        if result["matched_rules"]:
            self.logger.info("Verification: mapping rules applied:")
            for item in result["matched_rules"]:
                self.logger.info(json.dumps(item))
        for text in result["hidden_bindings"]:
            self.logger.info("Verification: %s", text)
        for node, attribute, mapping, sobject in result["hydration_gaps"]:
            self.logger.warning(
                "Verification: missing hydration detail for %s.%s in %s (sObject=%s)",
                node, attribute, mapping, sobject,
            )
        for item in result["binding_mismatches"]:
            self.logger.warning("Verification: binding differs from the plan: %s", json.dumps(item))
        if result["mapped_definition_gaps"]:
            self.logger.warning(
                "Verification: MappedContextDefinition NOT set to this definition: %s",
                ", ".join(result["mapped_definition_gaps"]),
            )
        if result["missing_rules"]:
            self.logger.warning("Verification: mapping rules missing:")
            for key in result["missing_rules"]:
                self.logger.warning(json.dumps({"mapping": key[0], "node": key[1], "contextAttribute": key[2]}))
        for key, what in (("found_attrs", "attributes present"), ("found_tags", "tags present")):
            if result[key]:
                self.logger.info("Verification: %s: %s", what, ", ".join(result[key]))
        for key, what in (
            ("missing_attrs", "attributes"), ("missing_tags", "tags"), ("missing_nodes", "nodes"),
            ("misplaced_nodes", "parents of nodes"),
            ("missing_mappings", "context mappings"),
            ("default_mapping_gaps", "context mappings not set as default"),
        ):
            if result[key]:
                self.logger.warning("Verification: missing: %s: %s", what, ", ".join(result[key]))

    def _activate_context_definition(self, context_id: str, dry_run: bool):
        self._set_context_active(context_id, True, dry_run)

    @abstractmethod
    def get_keychain_class(self):
        pass

    @abstractmethod
    def get_keychain_key(self):
        pass

