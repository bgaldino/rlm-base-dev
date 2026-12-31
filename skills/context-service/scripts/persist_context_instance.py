#!/usr/bin/env python3
r"""Persist a runtime Context Service instance back to SObjects (EXPERIMENTAL).

``POST /connect/contexts/persist-records`` — write the (possibly updated)
attribute values of a hydrated context **instance** back to the SObjects of a
**target** context mapping. Returns a ``referenceId`` (maps to a
``ContextPersistenceEvent``).

⚠️  **EXPERIMENTAL / verify-live (262 / v67.0).** Not build-critical, not wired
into any CCI flow. Auth is delegated to the ``sf`` CLI — no access token is
handled. ``--target-org`` is the SF CLI alias (e.g. ``rlm-base__beta``), never the
CCI alias.

⚠️  **FK caveat.** Per the persistence reference, reference/lookup foreign-key
changes are **not reliably saved** by persist — scalar field updates are the
supported path. This is emitted to stderr on every run.

The ``contextId`` is request-scoped (see the note this prints) — persisting an id
minted by a separate call only works if that instance was created with
``--context-scope SESSION`` (may be gated on some orgs) and you are within contextTtl; a default
REQUEST-scoped id will not resolve here. For a GA single-request lifecycle, drive
create→persist from Apex (``Context.IndustriesContext``) or one Flow.

Target mapping: ``--target-mapping-id`` directly, else ``--developer-name`` /
``--context-definition-id`` [+ ``--target-mapping-name``] resolves it (default
mapping when the name is omitted).

Org access: writes.

Exit codes: 0 the tracker confirmed it, or with ``--no-confirm`` it was sent, or logged by ``--dry-run``; 1 a call
or the persist failed, no ``referenceId`` or ``id`` came back, or the query for the outcome failed, or it had no row,
a job still running or a response that cannot be read, so that it is unknown; 2 wrong options, no such definition or mapping,
no ``sf`` CLI, or no connection or sign-in to the org. A connection or
sign-in lost after a write was sent gives 1. Where the write is the
command's first call to the org, no ``sf`` CLI, connection or sign-in gives 1, not 2.

Usage:
    python3 "<skill_dir>/scripts/persist_context_instance.py" --target-org rlm-base__beta \
        --context-id <uuid> --target-mapping-id 11j...
    python3 "<skill_dir>/scripts/persist_context_instance.py" --target-org rlm-base__beta \
        --context-id <uuid> --developer-name RLM_SalesTransactionContext \
        --target-mapping-name QuoteEntitiesMapping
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
    from context_service._runtime import RuntimeContextClient, response_failure  # noqa: E402
    from context_service._runtime_cli import (  # noqa: E402
        CONTEXT_ID_SCOPE_NOTE,
        EXPERIMENTAL_BANNER,
        add_mapping_source_args,
        print_persist_outcome,
        resolve_mapping_id,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode

FK_CAVEAT = (
    "Persist caveat: reference/lookup foreign-key changes are not reliably saved "
    "by persist-records — only scalar field updates are the supported path. "
    "Confirm FK writes directly on the target SObject."
)


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument("--target-org", action=OneOrg, required=True,
                        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.")
    parser.add_argument("--context-id", required=True,
                        help="Runtime contextId (opaque request-scoped handle).")
    add_mapping_source_args(parser, target_mapping=True)
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Log the intended persist call without mutating the org.")
    parser.add_argument("--json", action="store_true",
                        help="Emit the raw persist response as JSON.")
    parser.add_argument("--no-confirm", action="store_true",
                        help="Skip the AsyncOperationTracker poll (do not wait for "
                             "the async persist outcome; report only the referenceId).")
    parser.add_argument("--poll-seconds", type=float, default=30.0,
                        help="Max seconds to poll AsyncOperationTracker for the "
                             "persist outcome (default 30).")
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    eprint(EXPERIMENTAL_BANNER)
    eprint(CONTEXT_ID_SCOPE_NOTE)
    eprint(FK_CAVEAT)

    try:
        _def_id, target_mapping_id = resolve_mapping_id(
            args, target_org=args.target_org, api_version=args.api_version, target=True
        )
    except ValueError as exc:
        eprint(f"Error: {exc}")
        return 2
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    transport = Transport(target_org=args.target_org, api_version=args.api_version,
                          dry_run=args.dry_run, logger=eprint)
    client = RuntimeContextClient(transport, logger=eprint)

    try:
        result = client.persist_records(
            context_id=args.context_id, target_mapping_id=target_mapping_id
        )
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc, transport)

    if args.dry_run:
        eprint("[dry-run] persist only logged — nothing written.")
        return 0

    # A synchronous semantic failure (isSuccess:false) means the persist was
    # rejected outright — there is no async job to confirm. Fail fast (F4).
    sync_failure = response_failure(result)
    if sync_failure is not None:
        if args.json:
            print(json.dumps({"persist": result}, indent=2, default=str))
        eprint(f"Error: persist returned a failure — {sync_failure}")
        return 1

    result = result if isinstance(result, dict) else {}
    reference_id = result.get("referenceId") or result.get("id")

    # persist-records is async: the referenceId is an AsyncOperationTracker Id,
    # not a success signal. Poll it for the real outcome unless --no-confirm.
    outcome, unknown = None, False
    if reference_id and not args.no_confirm:
        try:
            outcome = client.confirm_persist(
                reference_id, poll_seconds=args.poll_seconds
            )
        except ContextClientError as exc:
            eprint(f"Error: {exc}")
            unknown = True

    if args.json:
        payload = {"persist": result}
        if outcome is not None:
            payload["persist_outcome"] = outcome
        print(json.dumps(payload, indent=2, default=str))
    else:
        print(f"referenceId: {reference_id}" if reference_id
              else json.dumps(result, indent=2))
        if outcome is not None:
            print_persist_outcome(outcome)
        elif reference_id and args.no_confirm:
            eprint("persist outcome: not confirmed (--no-confirm); check "
                   f"AsyncOperationTracker Id={reference_id}.")

    if unknown or (isinstance(outcome, dict) and outcome.get("is_failure") is not False):
        if args.json and outcome is not None:
            print_persist_outcome(outcome)
        return 1
    # A live persist that did not fail synchronously yet returned no referenceId
    # cannot be confirmed — do not report a success we cannot substantiate (F4).
    if not reference_id:
        eprint("Error: persist returned no referenceId; cannot confirm the async "
               "outcome via AsyncOperationTracker.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
