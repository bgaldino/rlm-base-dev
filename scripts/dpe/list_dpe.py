#!/usr/bin/env python3
"""List Data Processing Engine definitions in an org (read-only).

Reads the BatchCalcJobDefinitionView sObject, which carries IsActive (the Tooling
BatchCalcJobDefinition has no status field). Platform templates (IsTemplate) are
hidden unless --all is given.

Usage:
    python scripts/dpe/list_dpe.py --target-org <sf_alias_or_username> [--all] [--json]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.dpe import _dpe  # noqa: E402

QUERY = ("SELECT Name, MasterLabel, ProcessType, DefinitionRunMode, IsActive, IsTemplate "
         "FROM BatchCalcJobDefinitionView ORDER BY Name")


def list_definitions(target_org: str, include_templates: bool = False):
    rows = _dpe.soql(QUERY, target_org)
    return [r for r in rows if include_templates or not r.get("IsTemplate")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target-org", required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--all", action="store_true", help="include platform templates")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        rows = list_definitions(args.target_org, args.all)
    except _dpe.DpeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps([{k: v for k, v in r.items() if k != "attributes"} for r in rows], indent=2))
        return 0
    for r in rows:
        print(f"{r['Name']:<60} {r['ProcessType']:<30} {r['DefinitionRunMode']:<9} "
              f"{'Active' if r['IsActive'] else 'Inactive'}")
    print(f"{len(rows)} definition(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
