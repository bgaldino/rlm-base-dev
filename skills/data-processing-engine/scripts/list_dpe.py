#!/usr/bin/env python3
"""List an org's Data Processing Engine definitions, active or not (read-only).

Reads BatchCalcJobDefinitionView, which carries IsActive; the Tooling API object BatchCalcJobDefinition has no
status field. Platform templates (IsTemplate) are left out unless --all is given.

Org access: reads.

Exit codes: 0 listed; 1 the query failed; 2 wrong options, no sf CLI, or no connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/list_dpe.py" --target-org <sf_alias_or_username> [--all] [--json]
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
    from dpe._client import DpeError, OneOrg, exit_code, soql  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

QUERY = ("SELECT Name, MasterLabel, ProcessType, DefinitionRunMode, ExecutionPlatformType, IsActive, IsTemplate "
         "FROM BatchCalcJobDefinitionView ORDER BY Name")


def list_definitions(target_org, include_templates=False):
    return [r for r in soql(QUERY, target_org) if include_templates or not r.get("IsTemplate")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--all", action="store_true", help="include platform templates")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        rows = list_definitions(args.target_org, args.all)
    except DpeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exit_code(exc)
    if args.json:
        print(json.dumps([{k: v for k, v in r.items() if k != "attributes"} for r in rows], indent=2))
        return 0
    for r in rows:
        print(f"{r['Name']:<60} {r.get('ProcessType') or '-':<30} {r.get('DefinitionRunMode') or '-':<9} "
              f"{r.get('ExecutionPlatformType') or '-':<5} {'Active' if r.get('IsActive') else 'Inactive'}")
    print(f"{len(rows)} definition(s) in {args.target_org}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
