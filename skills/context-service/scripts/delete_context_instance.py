#!/usr/bin/env python3
r"""Evict a runtime context instance, or clear the runtime schema cache (EXPERIMENTAL).

Two mutually-exclusive modes:

* evict — ``DELETE /connect/contexts/{contextId}`` — drop a hydrated runtime
  instance from the cache (frees the ``contextId`` handle).
* clear schema cache — ``--clear-schema-cache --developer-name NAME
  [--mapping-names …]`` → ``DELETE /connect/context-runtime-schema/clear`` — evict
  the cached **runtime schema** for a definition so the next hydration re-reads it
  (use after changing a definition's mappings while testing). Without
  ``--mapping-names`` only the default mapping is cleared. HTTP 204 is not proof: the
  endpoint gives it for a definition name that does not exist too.

⚠️  **EXPERIMENTAL.** The schema cache clear was run live on 264; the instance delete
is verify-live (262 / v67.0). Not build-critical, not wired
into any CCI flow. This is **not** the design-time definition delete — that is
``delete_context.py`` (deactivate / hard-delete a ContextDefinition). This script
only touches the runtime cache. Auth is delegated to the ``sf`` CLI — no access
token is handled. ``--target-org`` is the SF CLI alias (e.g. ``rlm-base__beta``),
never the CCI alias.

Org access: deletes.

Exit codes: 0 the org accepted the call, or ``--dry-run`` logged it; 1 a call failed or the org refused it; 2 wrong options,
no ``sf`` CLI, or no connection or sign-in to the org. A connection or
sign-in lost after a write was sent gives 1. Where the write is the
command's first call to the org, no ``sf`` CLI, connection or sign-in gives 1, not 2.

Usage:
    # evict one instance
    python3 "<skill_dir>/scripts/delete_context_instance.py" \
        --target-org rlm-base__beta --context-id <uuid>

    # clear the cached runtime schema for a definition (its default mapping)
    python3 "<skill_dir>/scripts/delete_context_instance.py" \
        --target-org rlm-base__beta --clear-schema-cache \
        --developer-name RLM_SalesTransactionContext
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
    from context_service._client import ContextClientError, CommandArgumentParser, exit_code, DEFAULT_API_VERSION, OneOrg, eprint, raise_if_refused  # noqa: E402
    from context_service._runtime import RuntimeContextClient  # noqa: E402
    from context_service._runtime_cli import CONTEXT_ID_SCOPE_NOTE, EXPERIMENTAL_BANNER  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument("--target-org", action=OneOrg, required=True,
                        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--context-id",
                      help="Evict this runtime instance (DELETE /connect/contexts/{id}).")
    mode.add_argument("--clear-schema-cache", action="store_true",
                      help="Clear the cached runtime schema of a definition's mappings "
                           "(requires --developer-name; see --mapping-names).")
    parser.add_argument("--developer-name",
                        help="Definition developerName for --clear-schema-cache "
                             "(the contextDefinitionDevlName query param).")
    parser.add_argument("--mapping-names", nargs="+", metavar="NAME",
                        help="Mappings to clear with --clear-schema-cache "
                             "(default: the definition's default mapping only).")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Log the intended delete without mutating the org.")
    parser.add_argument("--json", action="store_true",
                        help="Emit the raw response as JSON.")
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    eprint(EXPERIMENTAL_BANNER)

    if args.clear_schema_cache and not args.developer_name:
        eprint("Error: --clear-schema-cache requires --developer-name "
               "(the definition to evict).")
        return 2

    transport = Transport(target_org=args.target_org, api_version=args.api_version,
                          dry_run=args.dry_run, logger=eprint)
    client = RuntimeContextClient(transport, logger=eprint)

    try:
        if args.clear_schema_cache:
            result = client.clear_runtime_schema(
                context_definition_name=args.developer_name,
                mapping_names=args.mapping_names,
            )
            scope = ", ".join(args.mapping_names or []) or "default mapping"
            done = f"runtime schema cache for '{args.developer_name}' ({scope})"
            note = " HTTP 204 is not proof: read a tag through the mapping in a new context."
        else:
            eprint(CONTEXT_ID_SCOPE_NOTE)
            result = client.delete_instance(args.context_id)
            done = f"instance {args.context_id}"
            note = ""
        raise_if_refused(result, f"clear {done}")
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc, transport)

    if args.dry_run:
        eprint(f"[dry-run] delete of {done} only logged — nothing evicted.")
        return 0

    if args.json:
        print(json.dumps(result if isinstance(result, (dict, list)) else {}, indent=2))
    else:
        eprint(f"Cleared {done}.{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
