#!/usr/bin/env python3
r"""Run a full runtime Context Service lifecycle in one process (EXPERIMENTAL).

**Primary CLI entry point** for exercising the runtime half of Context Service.
It sequences the lifecycle from one Python process:

    create (or reuse --context-id)
      → update-attributes  (--update-attr, repeatable)
      → write-through-tags (--write-tag, repeatable)
      → query-record       (--query)
      → persist-records    (--persist)
      → delete/evict        (unless --keep or reusing --context-id)

⚠️  Scoping: each step above is a
separate ``sf api request``, so a runtime ``contextId`` created with the default
REQUEST scope will not survive to the query/persist steps. To chain create →
use → persist across those calls the instance must be SESSION-scoped: this
script defaults to SESSION whenever --query, --persist, --update-attr,
--write-tag or --keep is given (SESSION scope may be gated on some orgs: the SessionScopeContext
permission, shipped with ContextServicePilot; Instance Reuse is a separate setting),
or reuse an existing instance via ``--context-id``. For a GA
single-request lifecycle, drive it from Apex (``Context.IndustriesContext``) or a
single Flow instead.

⚠️  **EXPERIMENTAL / verify-live (262 / v67.0).** Not build-critical, not wired
into any CCI flow. Auth is delegated to the ``sf`` CLI — no access token is
handled. ``--target-org`` is the SF CLI alias (e.g. ``rlm-base__beta``), never the
CCI alias.

Dry-run contract: mutations (create/update/write/persist/delete) only log; the
read step (query-record) still executes when it has a real ``contextId``. Under
``--dry-run`` create is not performed, so there is no ``contextId`` and the
dependent steps are skipped with a log line (unless you pass ``--context-id``).

NODEPATH arguments (``--update-attr`` / ``--write-tag``) are a dot-joined path
of **record IDs** from root to target (e.g. ``0Q0...quoteId`` for a root record,
``0Q0...quoteId.0QL...lineId`` for a child). Use ``-`` or ``""`` for the root
node when no specific record targeting is needed (silently returns success but
does not mutate the value — node-name paths behave identically).

Org access: writes.

Exit codes: 0 every step was sent and none is known to have failed, or ``--dry-run`` logged them; 1 a call or a step
failed, or the outcome of the persist is not confirmed; 2 wrong options, unusable records, no such definition or mapping, no ``sf`` CLI, or no connection or sign-in
to the org. A connection or sign-in lost after a write was sent gives 1. Where the write is the
command's first call to the org, no ``sf`` CLI, connection or sign-in gives 1, not 2.

Usage:
    # hydrate from a file, query the result, persist to the same mapping.
    # SESSION scope is selected whenever a later step follows create:
    # each step is a separate `sf api request`, and a REQUEST-scoped contextId
    # does not survive across CLI calls (see the note above), so
    # the downstream query/persist would fail under it.
    python3 "<skill_dir>/scripts/context_session.py" --target-org rlm-base__beta \
        --developer-name RLM_SalesTransactionContext --data-file /tmp/records.json \
        --query --persist --target-mapping-name QuoteEntitiesMapping

    # operate on an existing (reuse-enabled) instance: set an attr, then query
    python3 "<skill_dir>/scripts/context_session.py" --target-org rlm-base__beta \
        --context-id <uuid> --update-attr SalesTransactionItem RampMode__c RAMP --query
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from context_service._apply import Transport  # noqa: E402
    from context_service._client import ContextClientError, CommandArgumentParser, exit_code, DEFAULT_API_VERSION, OneOrg, eprint  # noqa: E402
    from context_service._resolve import fetch_detail, resolve_definition_id  # noqa: E402
    from context_service._runtime import RuntimeContextClient, RuntimeSession  # noqa: E402
    from context_service._runtime_cli import (  # noqa: E402
        CONTEXT_ID_SCOPE_NOTE,
        EXPERIMENTAL_BANNER,
        add_data_args,
        add_mapping_source_args,
        load_records,
        print_persist_outcome,
        resolve_mapping_id,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode


def _parse_data_path(nodepath: str):
    """A dot-joined NODEPATH → a dataPath list ('' or '-' → root, i.e. [])."""
    if nodepath in ("", "-"):
        return []
    return nodepath.split(".")


def _group_by_path(triples, value_keys):
    """Group repeatable (nodepath, name, value) triples into per-dataPath entries.

    ``value_keys`` = ("attributeName", "attributeValue") for attrs, or
    ("tagName", "tagValue") for tags; the list key is chosen by the caller.
    """
    grouped = {}
    order = []
    for nodepath, name, value in triples or []:
        key = nodepath
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append({value_keys[0]: name, value_keys[1]: value})
    return order, grouped


def _build_attribute_updates(update_attrs):
    order, grouped = _group_by_path(update_attrs, ("attributeName", "attributeValue"))
    return [{"dataPath": _parse_data_path(p), "attributes": grouped[p]} for p in order]


def _build_tag_writes(write_tags):
    order, grouped = _group_by_path(write_tags, ("tagName", "tagValue"))
    return [{"dataPath": _parse_data_path(p), "tagValues": grouped[p]} for p in order]


def _fetch_shared_detail(args):
    """Resolve the definition id and GET its detail **once**, for reuse across
    both the source (hydrate) and target (persist) mapping resolution.

    Fetching here and passing the result to both ``resolve_mapping_id`` calls
    collapses up to four GETs (a resolve + fetch per call) into one and
    guarantees source and target resolve against the **same** definition
    snapshot. Returns ``None`` when no definition source was supplied — the
    direct ``--mapping-id`` path needs no detail, and any genuinely missing
    source is reported by ``resolve_mapping_id`` with its actionable message.
    Raises ``ValueError`` on an unresolvable definition (→ exit 2);
    ``ContextClientError`` bubbles (→ exit 1).
    """
    context_definition_id = args.context_definition_id
    if not context_definition_id:
        if not args.developer_name:
            return None
        context_definition_id = resolve_definition_id(
            args.developer_name, target_org=args.target_org, api_version=args.api_version
        )
        if not context_definition_id:
            raise ValueError(
                f"No context definition found with developerName '{args.developer_name}' "
                f"in org '{args.target_org}'."
            )
    detail = fetch_detail(
        context_definition_id, target_org=args.target_org, api_version=args.api_version
    )
    if not detail:
        raise ValueError(
            f"Empty detail for context definition '{context_definition_id}'."
        )
    return detail


# Flags that need the contextId to survive across separate calls (single source for the
# default-scope rule and the --context-scope help text).
SESSION_TRIGGER_FLAGS = ("query", "persist", "update_attr", "write_tag", "keep")


def _flag_name(dest):
    return "--" + dest.replace("_", "-")


def effective_scope(args):
    """Scope for the create body. Later steps run as separate `sf api request` calls, so a
    REQUEST-scoped contextId is gone by then (query-record fails RECORD_NOT_FOUND); default to
    SESSION whenever a later step is requested (or --keep, which is only useful across calls) and the caller did not choose a scope."""
    if args.context_scope:
        return args.context_scope
    later = any(getattr(args, d) for d in SESSION_TRIGGER_FLAGS)
    return "SESSION" if later else None


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument("--target-org", action=OneOrg, required=True,
                        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.")
    # Create source (mapping + records) OR reuse an existing instance.
    add_mapping_source_args(parser)
    add_data_args(parser)
    parser.add_argument("--tagged-data", choices=["true", "false"],
                        help="Set metadata.taggedData on create (omitted when unset).")
    parser.add_argument("--context-scope", choices=["REQUEST", "SESSION"],
                        help="Set metadata.contextScope on create. SESSION lets "
                             "the contextId survive "
                             "across separate CLI calls (subject to contextTtl). "
                             "Defaults to SESSION when any of "
                             + ", ".join(_flag_name(d) for d in SESSION_TRIGGER_FLAGS)
                             + " is given, else REQUEST "
                             "(request-local, ~15 s). Pass REQUEST to force it.")
    parser.add_argument("--context-id",
                        help="Operate on an existing instance (skip create; also skips "
                             "the auto-delete at the end).")
    # Mutations during the session.
    parser.add_argument("--update-attr", nargs=3, action="append",
                        metavar=("NODEPATH", "NAME", "VALUE"),
                        help="Set an attribute (repeatable). NODEPATH is dot-joined "
                             "record IDs ('-' for root). Only record-ID paths "
                             "actually mutate values; node names silently no-op.")
    parser.add_argument("--write-tag", nargs=3, action="append",
                        metavar=("NODEPATH", "TAG", "VALUE"),
                        help="Write a tag value (repeatable). NODEPATH is dot-joined "
                             "('-' for root).")
    # Reads / persist.
    parser.add_argument("--query", action="store_true",
                        help="query-record the instance and include it in the summary.")
    parser.add_argument("--no-children", action="store_true",
                        help="query-record with children=false.")
    parser.add_argument("--persist", action="store_true",
                        help="persist-records to a target mapping (needs --target-mapping-id "
                             "or --target-mapping-name).")
    parser.add_argument("--target-mapping-id",
                        help="Target ContextMapping id for --persist (prefix 11j).")
    parser.add_argument("--target-mapping-name",
                        help="Target mapping name for --persist (resolved against the "
                             "definition; default mapping if omitted).")
    parser.add_argument("--no-confirm-persist", action="store_true",
                        help="Skip the AsyncOperationTracker poll after --persist "
                             "(do not wait for the async outcome; a missing "
                             "referenceId still fails the run).")
    parser.add_argument("--persist-poll-seconds", type=float, default=30.0,
                        help="Max seconds to poll AsyncOperationTracker for the "
                             "persist outcome (default 30).")
    parser.add_argument("--keep", action="store_true",
                        help="Do not evict the created instance at the end.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Log intended mutations; run only reads (per the dry-run contract).")
    parser.add_argument("--json", action="store_true",
                        help="Emit the full session summary as JSON.")
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    eprint(EXPERIMENTAL_BANNER)
    eprint(CONTEXT_ID_SCOPE_NOTE)

    transport = Transport(target_org=args.target_org, api_version=args.api_version,
                          dry_run=args.dry_run, logger=eprint)
    client = RuntimeContextClient(transport, logger=eprint)
    session = RuntimeSession(client, logger=eprint)

    # Fetch the definition detail ONCE and reuse it for both the source (hydrate)
    # and target (persist) mapping resolution — otherwise each resolve_mapping_id
    # call re-resolves the id and re-GETs the detail (up to 4 GETs on
    # --developer-name --persist), and source/target could resolve against
    # different snapshots. Only needed when at least one side resolves by
    # name/default (a direct --mapping-id / --target-mapping-id needs no detail);
    # None otherwise leaves resolve_mapping_id to fetch as before.
    shared_detail = None
    need_source = (not args.context_id) and not args.mapping_id
    need_target = args.persist and not args.target_mapping_id
    if need_source or need_target:
        try:
            shared_detail = _fetch_shared_detail(args)
        except ValueError as exc:
            eprint(f"Error: {exc}")
            return 2
        except ContextClientError as exc:
            eprint(f"Error: {exc}")
            return exit_code(exc)

    # Build the create spec unless reusing an existing instance.
    create_spec = None
    if not args.context_id:
        try:
            records = load_records(args)
        except ValueError as exc:
            eprint(f"Error: {exc}")
            return 2
        if records is None:
            eprint("Error: no records supplied and no --context-id. Pass "
                   "--data-file / --data, or --context-id to reuse an instance.")
            return 2
        try:
            _def_id, mapping_id = resolve_mapping_id(
                args, target_org=args.target_org, api_version=args.api_version,
                detail=shared_detail,
            )
            context_definition_id = args.context_definition_id or _def_id
            if not context_definition_id:
                eprint("Error: --mapping-id also requires --context-definition-id "
                       "(or --developer-name) for the create body.")
                return 2
        except ValueError as exc:
            eprint(f"Error: {exc}")
            return 2
        except ContextClientError as exc:
            eprint(f"Error: {exc}")
            return exit_code(exc)
        tagged_data = None if args.tagged_data is None else (args.tagged_data == "true")
        create_spec = {
            "context_definition_id": context_definition_id,
            "mapping_id": mapping_id,
            "data": records,
            "tagged_data": tagged_data,
            "context_scope": effective_scope(args),
        }

    # Resolve the persist target mapping up front (so a bad name fails before create).
    persist_target_mapping_id = None
    if args.persist:
        try:
            _def_id, persist_target_mapping_id = resolve_mapping_id(
                args, target_org=args.target_org, api_version=args.api_version,
                target=True, detail=shared_detail,
            )
        except ValueError as exc:
            eprint(f"Error: {exc}")
            return 2
        except ContextClientError as exc:
            eprint(f"Error: {exc}")
            return exit_code(exc)

    query_spec = {"children": not args.no_children} if args.query else None

    try:
        summary = session.run(
            create_spec=create_spec,
            existing_context_id=args.context_id,
            attribute_updates=_build_attribute_updates(args.update_attr),
            tag_writes=_build_tag_writes(args.write_tag),
            do_query=args.query,
            query_spec=query_spec,
            persist_target_mapping_id=persist_target_mapping_id,
            confirm_persist=not args.no_confirm_persist,
            persist_poll_seconds=args.persist_poll_seconds,
            keep_instance=args.keep,
        )
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc, transport)

    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    else:
        eprint(
            f"Session: created={summary.get('created')} "
            f"context_id={summary.get('context_id')} "
            f"deleted={summary.get('deleted')}"
            + (" [dry-run]" if summary.get("dry_run") else "")
        )
        if summary.get("query") is not None:
            print(json.dumps(summary["query"], indent=2))
        if summary.get("persist") is not None:
            persist = summary["persist"] or {}
            ref = persist.get("referenceId") if isinstance(persist, dict) else None
            eprint(f"persist referenceId: {ref}" if ref else f"persist: {persist}")
            outcome = summary.get("persist_outcome")
            if isinstance(outcome, dict):
                print_persist_outcome(outcome)
    # A confirmed persist failure is a non-zero exit — the tool exists to catch
    # exactly this, so it must not report success on a dirty persist.
    outcome = summary.get("persist_outcome")
    if isinstance(outcome, dict) and outcome.get("is_failure") is not False:
        if args.json:
            print_persist_outcome(outcome)
        return 1
    if summary.get("create_failed"):
        return 1
    persist = summary.get("persist")
    if args.no_confirm_persist and isinstance(persist, dict) and not summary.get("dry_run") \
            and not (persist.get("referenceId") or persist.get("id")):
        eprint("Error: persist returned no referenceId; its outcome cannot be looked up.")
        return 1
    # Any semantic (isSuccess:false) failure on update/tag/query/persist, or a
    # polled persist that returned no referenceId, is a non-zero exit (F4).
    failures = summary.get("semantic_failures")
    if failures:
        for f in failures:
            eprint(f"Semantic failure in {f.get('step')}: {f.get('message')}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
