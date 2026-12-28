#!/usr/bin/env python3
"""Queue a full or incremental BRE Decision Table refresh (mutating, preview by default).

The command uses the standard ``refreshDecisionTable`` action. Refresh is
asynchronous, previews by default, and requires ``--confirm`` to write.
Versioned CSV tables also require ``--version-number``.

⚠ In Release 264 the request does not fix the type that runs: without
``--incremental`` the platform chooses full or incremental itself (org preference
``AutoSelectRefreshDT``), and it does not consult ``isIncrementalSyncEnabled``. So
completion is the later of ``LastSyncDate`` and ``LastIncrementalSyncDate``: read
both back with ``describe_decision_table.py``.

Org access: writes.

Exit codes: 0 queued or previewed, which does not say that the refresh finished; 1 a call failed, Salesforce refused,
or the org has no such table; 2 wrong options, no ``sf`` CLI, or no connection or sign-in to the org. A connection or
sign-in lost after a write was sent gives 1.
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
    from decision_tables._client import (  # noqa: E402
        DEFAULT_API_VERSION,
        DecisionTableClientError,
        Transport,
        eprint,
        exit_code,
        fail_json,
    )
    from decision_tables._lifecycle import LifecycleEngine, LifecycleError  # noqa: E402
    from decision_tables._options import OneOrg  # noqa: E402
    from decision_tables._resolve import (  # noqa: E402
        ResolveError,
        resolve_decision_table,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias or username; not a CCI org alias.",
    )
    parser.add_argument("--developer-name", required=True,
                        help="DecisionTable DeveloperName (case-sensitive).")
    parser.add_argument("--incremental", action="store_true",
                        help="Request an incremental refresh (changed rows only). Without "
                             "it, Release 264 chooses full or incremental itself.")
    # Kept so existing invocations still parse. It overrode a refusal on
    # isIncrementalSyncEnabled=false that Release 264 made wrong (issue #587).
    parser.add_argument("--allow-disabled-incremental", action="store_true",
                        help="No effect; kept for compatibility (issue #587).")
    parser.add_argument("--version-number", type=int,
                        help="Optional VersionNumber to refresh a specific version.")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually invoke the refresh. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    preview = not args.confirm
    transport = Transport(args.target_org, api_version=args.api_version,
                          dry_run=preview, logger=eprint)
    eprint(f"Org: {args.target_org}")
    engine = LifecycleEngine(transport, logger=eprint)

    # Resolve for a clearer error than a bare action failure, and to echo status.
    try:
        table_row = resolve_decision_table(transport, args.developer_name)
    except (DecisionTableClientError, ResolveError) as exc:
        return fail_json(args.json, f"Error: {exc}",
                         {"action": "refresh", "developerName": args.developer_name}, code=exit_code(exc, transport))

    # The REQUESTED mode, kept as "full"/"incremental" for JSON consumers. Without
    # --incremental no incremental is requested and, in Release 264, the platform
    # chooses the type, which the log line says.
    mode = "incremental" if args.incremental else "full"
    shown = "incremental requested" if args.incremental else "no incremental requested; the platform chooses the type"
    eprint(f"\nRefresh DecisionTable '{args.developer_name}' ({table_row.get('Id')}), "
           f"mode={shown}, LastSyncDate={table_row.get('LastSyncDate') or 'never'}, "
           f"LastIncrementalSyncDate={table_row.get('LastIncrementalSyncDate') or 'never'}, "
           f"{'PREVIEW' if preview else 'CONFIRM'}")
    eprint("Note: asynchronous; completion is the later of LastSyncDate and "
           "LastIncrementalSyncDate, not the returned 'Queued' status. Full-refresh "
           "limits are 40 Standard and 60 Advanced per org/hour; CSV uses "
           "the Advanced pool.")

    # No isIncrementalSyncEnabled gate. This used to refuse --incremental on a
    # table with the flag false; Release 264 does not consult the flag (issue #587).

    try:
        outcome = engine.refresh(
            args.developer_name,
            incremental=args.incremental,
            version_number=args.version_number,
        )
    except (DecisionTableClientError, LifecycleError) as exc:
        return fail_json(args.json, f"FAILED: {exc}",
                         {"action": "refresh", "developerName": args.developer_name,
                          "id": table_row.get("Id"), "mode": mode}, code=exit_code(exc, transport))

    summary = {"action": "refresh", "developerName": args.developer_name,
               "id": table_row.get("Id"), "mode": mode,
               "result": outcome, "dryRun": preview}
    if preview:
        eprint("\n[preview] No refresh invoked. Re-run with --confirm to invoke.")
    elif outcome.get("isSuccess") is False:
        return fail_json(
            args.json,
            f"FAILED: Salesforce rejected the refresh "
            f"(isSuccess=false, status={outcome.get('status')!r}).",
            summary,
        )
    elif outcome.get("isSuccess") is None:
        return fail_json(
            args.json,
            f"FAILED: Salesforce returned no isSuccess value for the refresh "
            f"(status={outcome.get('status')!r}).",
            summary,
        )
    else:
        status = outcome.get("status")
        if status == "Queued":
            eprint(f"\nRefresh queued (isSuccess=true, status=Queued). Re-check "
                   f"the later of LastSyncDate and LastIncrementalSyncDate with "
                   f"describe_decision_table.py to confirm the "
                   f"sync landed.")
        elif status is None:
            # isSuccess=true but the action reported no Status. The POST already
            # fired, so the refresh was accepted — don't fail conservatively and
            # mislead the user into thinking nothing was queued. Treat as a soft
            # success and point them at the async completion signal.
            eprint(f"\nRefresh accepted (isSuccess=true, no status reported). "
                   f"Re-check the later of LastSyncDate and LastIncrementalSyncDate with "
                   f"describe_decision_table.py to "
                   f"confirm the sync landed.")
        else:
            return fail_json(
                args.json,
                f"FAILED: Salesforce returned isSuccess=true but refresh status "
                f"{status!r}, not 'Queued'.",
                summary,
            )
    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
