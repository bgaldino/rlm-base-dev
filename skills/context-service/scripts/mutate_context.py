#!/usr/bin/env python3
r"""Mutate one Context Definition artifact in place.

Live-proven, for one-off **granular** edits to an **existing** definition — flip
an attribute's ``IsTransient``, re-designate the default context mapping, add /
remove a single tag, or bind one attribute to an SObject field. The org-*build*
path for context changes is a plan
applied by ``cci task run manage_context_definition`` (or
``apply_context_plan.py`` for a whole plan); use this when you want to change one
artifact rather than re-apply a plan. It runs on the ``sf``-CLI transport —
**no access token is ever handled** (``--target-org`` is the *SF CLI* alias,
e.g. ``rlm-base__beta``, never the CCI alias). It is **not** wired into
``cumulusci.yml`` or any flow.

Safety model (see ``_mutate.py``, all live-verified on v67.0):
  * **Op-specific inheritance guard.** ``set-transient`` and ``remove-tag``
    refuse an inherited (standard-base) artifact; ``set-default-mapping`` and
    ``add-tag`` legitimately target inherited mappings/attributes.
  * **Op-specific active-state guard (the add/mutate/delete asymmetry).** The
    pure inserts (``add-tag``, ``add-mapping``) apply on an active version;
    ``set-transient`` / ``set-default-mapping`` (modifies) and ``remove-tag``
    (a delete) are blocked while active and need ``--deactivate-first``.
  * **No-op detection.** Setting a value that already holds is reported and
    skipped, not re-PATCHed; the definition is not deactivated for it.
  * **Preview by default.** Without ``--confirm`` every op prints the planned
    change and exits (dry-run) — nothing is mutated.

Ops (mutually exclusive):
  --set-transient NODE.ATTR {true|false}   Flip an attribute's IsTransient.
  --set-default-mapping NAME               Designate the default context mapping.
  --add-tag NODE.ATTR TAGNAME              Add a tag to an attribute (custom __c,
                                           definition-unique name).
  --add-mapping NODE.ATTR MAPPING FIELD    Bind an attribute to an SObject field
                                           on an existing node mapping (granular,
                                           sibling-safe insert; runs while active).
                                           FIELD is Object.Field where the mapping
                                           has two node mappings for the node.
  --remove-tag TAGNAME                     Remove a custom tag (delete; blocked
                                           while active — use --deactivate-first).

Org access: deletes.

Exit codes: 0 done, nothing to do, or previewed; 1 refused, a call failed, or no such definition; 2 wrong options,
no ``sf`` CLI, or no connection or sign-in to the org. A connection or
sign-in lost after a write was sent gives 1.

Examples
--------
    # preview flipping a custom attribute to transient (no mutation)
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext \
        --set-transient SalesTransactionItem.RampMode__c true

    # actually set it — set-transient MODIFIES an existing attribute, which
    # OP_RULES blocks while the version is active (RECORD_UPDATE_FAILED), so
    # deactivate first and reactivate after
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext \
        --set-transient SalesTransactionItem.RampMode__c true \
        --deactivate-first --reactivate --confirm

    # re-designate the default mapping — a PATCH to an existing mapping, also
    # blocked while active; deactivate first and reactivate after
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_QuoteDocGenContext \
        --set-default-mapping QuoteEntitiesMapping \
        --deactivate-first --reactivate --confirm

    # add a custom tag alias to an attribute
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext \
        --add-tag SalesTransactionItem.RampMode__c RampModeAlias__c --confirm

    # bind a header attribute to a Quote field on the SalesTransaction root node
    # (granular, sibling-safe — the fix for applying an additive mapping to a
    #  root node; the node-mapping PATCH path tripped the shape guard). Runs while
    #  the definition is active.
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext \
        --add-mapping SalesTransaction.TotalCost__c QuoteEntitiesMapping RLM_TotalCost__c \
        --confirm

    # remove a custom tag (a delete — deactivate first, then reactivate)
    python3 "<skill_dir>/scripts/mutate_context.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext \
        --remove-tag RampModeAlias__c --deactivate-first --reactivate --confirm
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from context_service._apply import Transport  # noqa: E402
    from context_service._client import (  # noqa: E402
        ContextClientError,
        CommandArgumentParser,
        exit_code,
        DEFAULT_API_VERSION,
        LEFT_INACTIVE,
        OneOrg,
        eprint,
        warn_linked_transformations,
    )
    from context_service._mutate import ContextMutator, MutatePreflightError, OP_RULES  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def _clean(summary):
    """Drop internal (``_``-prefixed) keys before emitting."""
    if isinstance(summary, dict):
        return {k: v for k, v in summary.items() if not k.startswith("_")}
    return summary


def _as_bool(text: str) -> bool:
    v = str(text).strip().lower()
    if v in ("true", "1", "yes", "y"):
        return True
    if v in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError(f"expected true/false, got '{text}'")


def _describe_plan(change):
    """Human-readable one-liner for a planned single change."""
    op = change["op"]
    if op == "set-transient":
        return (f"set-transient {change['target']}: {change['from']} -> {change['to']}"
                + ("  (no-op)" if change["noop"] else ""))
    if op == "set-default-mapping":
        prev = change["from_default"]
        return (f"set-default-mapping -> {change['target']}"
                + (f"  (was: {prev})" if prev and prev != change['target'] else "")
                + ("  (no-op, already default)" if change["noop"] else ""))
    if op == "add-tag":
        return (f"add-tag '{change['tag']}' -> {change['target']}"
                + ("  (no-op, already present)" if change["noop"] else ""))
    if op == "add-mapping":
        suffix = ""
        if change["noop"]:
            suffix = f"  (no-op, already bound: {change['existing_binding']})"
        elif change.get("repair"):
            suffix = ("  (repair: existing mapping missing source field; "
                      "adding hydration detail only)")
        return (f"add-mapping {change['target']} -> "
                f"{change['sObject']}.{change['field']} "
                f"(mapping '{change['mapping']}')" + suffix)
    return op


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument("--target-org", action=OneOrg, required=True,
                        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.")
    ident = parser.add_mutually_exclusive_group(required=True)
    ident.add_argument("--developer-name", help="DeveloperName of the definition.")
    ident.add_argument("--context-definition-id", help="ContextDefinitionId.")

    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--set-transient", nargs=2, metavar=("NODE.ATTR", "BOOL"),
                    help="Flip an attribute's IsTransient (true|false).")
    op.add_argument("--set-default-mapping", metavar="NAME",
                    help="Designate NAME as the default context mapping.")
    op.add_argument("--add-tag", nargs=2, metavar=("NODE.ATTR", "TAGNAME"),
                    help="Add a tag to an attribute (custom __c, definition-unique).")
    op.add_argument("--add-mapping", nargs=3,
                    metavar=("NODE.ATTR", "MAPPING", "SOBJECT_FIELD"),
                    help="Bind an attribute to an SObject field on an existing node "
                         "mapping (granular, sibling-safe insert; runs while active). Give "
                         "Object.Field where the mapping has two node mappings for the node.")
    op.add_argument("--remove-tag", metavar="TAGNAME",
                    help="Remove a custom tag (a delete; blocked while active).")

    parser.add_argument("--deactivate-first", action="store_true",
                        help="Deactivate before the op (required for --remove-tag on an "
                             "active definition). Linked DPE definitions become "
                             "inactive too: deploy each one again.")
    parser.add_argument("--reactivate", action="store_true",
                        help="Reactivate the definition after the op, also after one that "
                             "failed (pairs with --deactivate-first).")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually perform the mutation. Without it, the op only "
                             "PREVIEWS the planned change (no mutation).")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit the result summary as JSON.")
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    eprint("mutate_context.py — one granular in-place edit. The org-build path for "
           "context changes is a plan via manage_context_definition.")

    # Resolve the op name for the guards.
    if args.set_transient:
        op_name = "set-transient"
    elif args.set_default_mapping:
        op_name = "set-default-mapping"
    elif args.add_tag:
        op_name = "add-tag"
    elif args.add_mapping:
        op_name = "add-mapping"
    else:
        op_name = "remove-tag"

    preview = not args.confirm
    transport = Transport(
        target_org=args.target_org, api_version=args.api_version,
        dry_run=preview, logger=eprint,
    )
    mut = ContextMutator(transport, logger=eprint)

    try:
        context_id = args.context_definition_id
        if not context_id:
            context_id = mut.resolve_definition_id(args.developer_name)
            if not context_id:
                eprint(f"Error: no context definition found with developerName "
                       f"'{args.developer_name}' in org '{args.target_org}'.")
                return 1
        detail = mut.fetch_detail(context_id)
        active = mut.is_active(detail)
        eprint(f"Definition {context_id} — active={active}, op={op_name}")

        # ---- plan (pure; also runs the inheritance guard) ---------------- #
        remove_plan = None
        if op_name == "set-transient":
            node_attr, val = args.set_transient
            change = mut.plan_set_transient(detail, node_attr, _as_bool(val))
            eprint("\nPlanned change:\n  " + _describe_plan(change))
        elif op_name == "set-default-mapping":
            change = mut.plan_set_default_mapping(detail, args.set_default_mapping)
            eprint("\nPlanned change:\n  " + _describe_plan(change))
        elif op_name == "add-tag":
            node_attr, tag = args.add_tag
            change = mut.plan_add_tag(detail, node_attr, tag)
            eprint("\nPlanned change:\n  " + _describe_plan(change))
            eprint("  note: " + change["_note"])
        elif op_name == "add-mapping":
            node_attr, mapping_name, sobject_field = args.add_mapping
            change = mut.plan_add_mapping(detail, node_attr, mapping_name, sobject_field)
            eprint("\nPlanned change:\n  " + _describe_plan(change))
            eprint("  note: " + change["_note"])
        else:  # remove-tag
            remove_plan = mut.plan_remove_tag(detail, context_id, args.remove_tag)
            eprint(f"\nPlanned change:\n  remove-tag '{args.remove_tag}' "
                   f"({len(remove_plan)} artifact(s), child→parent):")
            for art in remove_plan:
                eprint(f"    - {art['kind']:12s} {art['name']}  (id={art['id']})")

        # An op that changes nothing needs no deactivation, which would take the linked DPE definitions down.
        noop = remove_plan is None and change["noop"]
        deactivate = active and args.deactivate_first and not noop
        # In a preview also without --deactivate-first, when the confirmed run then needs it.
        needs_inactive = active and OP_RULES[op_name]["requires_inactive"] and not noop
        if deactivate or (preview and needs_inactive):
            warn_linked_transformations(transport, context_id)

        # ---- preview stops here ------------------------------------------ #
        if preview:
            hint = ""
            if needs_inactive and not args.deactivate_first:
                hint = f" (and --deactivate-first, since {op_name} is blocked while active)"
            eprint(f"\n[preview] No mutation performed. Re-run with --confirm{hint}.")
            return 0

        # ---- active-state guard (op-specific) ---------------------------- #
        if not noop:
            detail = mut.guard_active_state(
                op_name, detail, context_id=context_id,
                auto_deactivate=args.deactivate_first)
        # Belt-and-suspenders: honor --deactivate-first for in-place ops too.
        if deactivate and mut.is_active(detail):
            mut.deactivate(context_id)
            detail = mut.fetch_detail(context_id)

        # ---- execute ----------------------------------------------------- #
        if op_name == "set-transient":
            summary = mut.execute_set_transient(change)
        elif op_name == "set-default-mapping":
            summary = mut.execute_set_default_mapping(context_id, detail, change)
        elif op_name == "add-tag":
            summary = mut.execute_add_tag(context_id, change)
        elif op_name == "add-mapping":
            summary = mut.execute_add_mapping(change)
        else:  # remove-tag
            summary = mut.execute_remove_tag(remove_plan)

        # ---- optional reactivate ----------------------------------------- #
        if args.reactivate and args.deactivate_first and not (noop and active):
            mut.activate(context_id)
            summary["reactivated"] = True
        elif deactivate:
            eprint(LEFT_INACTIVE.format(context_id))

        summary["context_id"] = context_id
        eprint(f"\nDone. {json.dumps(_clean(summary))}")
        if args.json:
            print(json.dumps(_clean(summary), indent=2))
        return 0

    except MutatePreflightError as exc:
        eprint(f"\nRefused: {exc}")
        mut.after_failure(args.reactivate)
        return 1
    except ContextClientError as exc:
        eprint(f"\nFAILED: {exc}")
        mut.after_failure(args.reactivate)
        return exit_code(exc, transport)
    except (ValueError, argparse.ArgumentTypeError) as exc:
        eprint(f"\nFAILED: {exc}")
        mut.after_failure(args.reactivate)
        return 1 if getattr(transport, "wrote", False) else 2
    except BaseException:  # Ctrl-C too
        mut.after_failure(args.reactivate)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
