#!/usr/bin/env python3
"""List Context Definitions in an org (read-only).

GETs ``connect/context-definitions`` and prints one row per definition:
developerName, active version number, isActive, isUpgradeAvailable.

Auth is delegated to the sf CLI (see _client.py) — no tokens are handled here.

Org access: reads.

Exit codes: 0 listed; 1 a call failed; 2 wrong options, no ``sf`` CLI, or no connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/list_contexts.py" --target-org rlm-base__beta
    python3 "<skill_dir>/scripts/list_contexts.py" --target-org rlm-base__beta --json

Note: the exact GET response shape (field names, includeInactive/includeUpgrade
query params) is pinned to Release 262 / API v67.0 and should be re-verified
against a live org — this is a "verify-live" tool for its GET behavior.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from context_service._client import (  # noqa: E402
        ContextClientError,
        CommandArgumentParser,
        exit_code,
        DEFAULT_API_VERSION,
        OneOrg,
        active_version,
        connect_get,
        definition_developer_name,
        eprint,
        listed_definitions,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode


def _row(defn: dict) -> dict:
    version = active_version(defn)
    return {
        "developerName": definition_developer_name(defn),
        "activeVersion": version.get("versionNumber")
        or version.get("contextDefinitionVersionNumber"),
        "isActive": defn.get("isActive")
        if defn.get("isActive") is not None
        else version.get("isActive"),
        "isUpgradeAvailable": defn.get("isUpgradeAvailable"),
    }


def main(argv=None) -> int:
    parser = CommandArgumentParser(description=__doc__)
    parser.add_argument(
        "--target-org",
        action=OneOrg, required=True,
        help="SF CLI alias or username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    parser.add_argument(
        "--api-version", default=DEFAULT_API_VERSION,
        help=f"Salesforce API version (default {DEFAULT_API_VERSION})."
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit machine-readable JSON."
    )
    args = parser.parse_args(argv)
    eprint(f"Org: {args.target_org}")

    # includeInactive/includeUpgrade surface inactive defs + upgrade availability.
    path = "connect/context-definitions?includeInactive=true&includeUpgrade=true"
    try:
        definitions = listed_definitions(connect_get(path, args.target_org, args.api_version))
    except ContextClientError as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    rows = [_row(d) for d in definitions]

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    if not rows:
        print("No context definitions returned.")
        return 0

    rows = sorted(rows, key=lambda r: (r["developerName"] or ""))
    name_w = max(len("DeveloperName"), *(len(r["developerName"] or "?") for r in rows))

    def _fmt(v, dash="-"):
        # None means the field was absent from the response (unknown), which is
        # distinct from a genuine False — render it as a dash, not "False".
        if v is None:
            return dash
        if isinstance(v, str):
            return v
        return str(bool(v)) if isinstance(v, bool) else str(v)

    header = f"{'DeveloperName':<{name_w}}  {'ActiveVer':>9}  {'Active':<6} {'Upgrade':<7}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{(row['developerName'] or '?'):<{name_w}}  "
            f"{_fmt(row['activeVersion']):>9}  "
            f"{_fmt(row['isActive']):<6} "
            f"{_fmt(row['isUpgradeAvailable']):<7}"
        )
    print(f"\n{len(rows)} definition(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
