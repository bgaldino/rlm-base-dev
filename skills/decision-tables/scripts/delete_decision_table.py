#!/usr/bin/env python3
"""Delete a BRE Decision Table through Tooling API (DESTRUCTIVE, preview by default).

The command previews by default and requires ``--confirm``. It sends one delete
request and returns platform lifecycle or dependency errors to the caller. Read
the result back with ``list_decision_tables.py``: the table is no longer listed.

Org access: deletes.

Exit codes: 0 deleted or previewed; 1 a call failed or Salesforce refused, or the org has no such table; 2 wrong
options, no ``sf`` CLI, or no connection or sign-in to the org. A connection or sign-in lost after a write was sent
gives 1.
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
    parser.add_argument("--confirm", action="store_true",
                        help="REQUIRED to actually delete. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    preview = not args.confirm
    transport = Transport(args.target_org, api_version=args.api_version,
                          dry_run=preview, logger=eprint)
    eprint(f"Org: {args.target_org}")
    try:
        table_row = resolve_decision_table(transport, args.developer_name)
    except (DecisionTableClientError, ResolveError) as exc:
        return fail_json(args.json, f"Error: {exc}",
                         {"action": "delete", "developerName": args.developer_name,
                          "deleted": False}, code=exit_code(exc, transport))

    record_id = table_row["Id"]
    current = table_row.get("Status")
    eprint(f"\nDelete DecisionTable '{args.developer_name}' ({record_id}), "
           f"currently Status={current}, "
           f"{'PREVIEW' if preview else 'CONFIRM'}")

    try:
        transport.tooling_sobject("DELETE", "DecisionTable", record_id)
    except DecisionTableClientError as exc:
        return fail_json(
            args.json, str(exc),
            {"action": "delete", "developerName": args.developer_name,
             "id": record_id, "deleted": False}, code=exit_code(exc, transport))

    if preview:
        eprint("\n[preview] No deletion performed. Re-run with --confirm to delete.")
    else:
        eprint("\nDeletion complete. Verify with list_decision_tables.py "
               "(the table should no longer appear).")
    if args.json:
        print(json.dumps({"action": "delete", "path": "tooling",
                          "developerName": args.developer_name, "id": record_id,
                          "deleted": not preview, "dryRun": preview},
                         indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
