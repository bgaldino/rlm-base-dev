#!/usr/bin/env python3
"""List BRE Decision Tables through Tooling API, grouped by usageType (read-only).

Org access: reads.

Exit codes: 0 listed, also when nothing matches; 1 a call failed; 2 wrong options, no ``sf`` CLI, or no connection or
sign-in to the org.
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
    )
    from decision_tables._options import OneOrg  # noqa: E402
    from decision_tables._resolve import list_decision_tables  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def _print_grouped(rows):
    if not rows:
        print("(no decision tables found)")
        return
    by_usage = {}
    for r in rows:
        by_usage.setdefault(r.get("UsageType") or "(none)", []).append(r)
    print(f"{len(rows)} decision table(s), {len(by_usage)} usageType(s):\n")
    for usage in sorted(by_usage):
        group = by_usage[usage]
        print(f"  {usage}  ({len(group)})")
        for r in sorted(group, key=lambda x: x.get("DeveloperName") or ""):
            status = r.get("Status") or "-"
            src = r.get("SourceObject") or "-"
            # Both stamps: Release 264 can run a full request as incremental, which
            # moves only LastIncrementalSyncDate, so lastSync alone looks stale (#587).
            synced = r.get("LastSyncDate") or "never"
            incr = r.get("LastIncrementalSyncDate") or "never"
            print(f"    - {r.get('DeveloperName')}   status={status}   "
                  f"source={src}   lastSync={synced}   lastIncrSync={incr}   id={r.get('Id')}")
        print()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias or username; not a CCI org alias.",
    )
    parser.add_argument("--status", help="Filter by Status (Active / Inactive / Draft).")
    parser.add_argument("--usage-type", help="Filter by UsageType (e.g. DefaultPricing).")
    parser.add_argument(
        "--developer-name",
        help="Filter to one or more DecisionTable DeveloperNames (comma-separated).",
    )
    parser.add_argument("--limit", type=int, help="Cap the number of rows returned.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit rows as JSON.")
    args = parser.parse_args(argv)

    transport = Transport(args.target_org, api_version=args.api_version)
    eprint(f"Org: {args.target_org}")
    try:
        rows = list_decision_tables(
            transport,
            status=args.status,
            usage_type=args.usage_type,
            developer_name=args.developer_name,
            limit=args.limit,
        )
    except DecisionTableClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    _print_grouped(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
