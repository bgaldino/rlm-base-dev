#!/usr/bin/env python3
"""Activate a BRE Decision Table (mutating, preview by default).

SObject-backed tables use Tooling status. CSV-backed tables activate their
unambiguous file-import version through Connect. The command polls asynchronous
activation to a terminal state and requires ``--confirm`` to write.

Org access: writes.

Exit codes: 0 active, already active, or previewed; 1 refused, a call failed, the org has no such table, or the wait
ran out; 2 wrong options, no ``sf`` CLI, or no connection or sign-in to the org. A connection or sign-in lost after a
write was sent gives 1.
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
    from decision_tables._resolve import ResolveError, resolve_decision_table  # noqa: E402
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
    parser.add_argument("--max-wait", type=int, default=90,
                        help="Seconds to poll past ActivationInProgress (default 90).")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually activate. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    preview = not args.confirm
    transport = Transport(args.target_org, api_version=args.api_version,
                          dry_run=preview, logger=eprint)
    eprint(f"Org: {args.target_org}")
    engine = LifecycleEngine(transport, logger=eprint, max_wait_seconds=args.max_wait)

    try:
        table_row = resolve_decision_table(transport, args.developer_name)
    except (DecisionTableClientError, ResolveError) as exc:
        return fail_json(args.json, f"Error: {exc}",
                         {"action": "activate", "developerName": args.developer_name}, code=exit_code(exc, transport))

    record_id = table_row["Id"]
    current = table_row.get("Status")
    eprint(f"\nActivate DecisionTable '{args.developer_name}' ({record_id}), "
           f"currently Status={current}, {'PREVIEW' if preview else 'CONFIRM'}")

    if current == "Active":
        eprint("Table already Active; nothing to do.")
    else:
        try:
            engine.activate(record_id)
        except (DecisionTableClientError, LifecycleError) as exc:
            return fail_json(args.json, f"FAILED: {exc}",
                             {"action": "activate", "developerName": args.developer_name,
                              "id": record_id}, code=exit_code(exc, transport))

    if preview:
        eprint("\n[preview] No mutation performed. Re-run with --confirm to apply.")
    if args.json:
        print(json.dumps({"action": "activate", "developerName": args.developer_name,
                          "id": record_id, "dryRun": preview}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
