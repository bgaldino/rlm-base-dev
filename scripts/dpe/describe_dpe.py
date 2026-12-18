#!/usr/bin/env python3
"""Print a Data Processing Engine definition's nodes and wiring (read-only).

Retrieves the definition's Metadata API XML to a temp dir and prints each node
with the nodes it reads, so the dataflow can be followed top to bottom.

Usage:
    python scripts/dpe/describe_dpe.py --target-org <sf_alias_or_username> --name Create_Usage_Summary_v4
    python scripts/dpe/describe_dpe.py --target-org <sf_alias_or_username> --name <name> --json
    python scripts/dpe/describe_dpe.py --file path/to/X.batchCalcJobDefinition     # offline
"""

import argparse
import xml.etree.ElementTree as ET
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.dpe import _dpe  # noqa: E402


def describe(xml_text: str) -> str:
    s = _dpe.summarize_definition(xml_text)
    lines = [f"status: {s['status'] or '?'}   processType: {s['processType'] or '?'}",
             f"{len(s['nodes'])} node(s)"]
    for n in s["nodes"]:
        src = f" <- {', '.join(n['sources'])}" if n["sources"] else ""
        lines.append(f"  [{n['kind']}] {n['name']}{src}" + (f"  ({n['detail']})" if n["detail"] else ""))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target-org", help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--name", help="definition API name")
    ap.add_argument("--file", help="a local .batchCalcJobDefinition file (no org needed)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.file:
            text = Path(args.file).read_text(encoding="utf-8")
        elif args.target_org and args.name:
            found = _dpe.retrieve_definition(args.name, args.target_org, _dpe.scratch_dir())
            if not found:
                print(f"ERROR: no BatchCalcJobDefinition '{args.name}' in {args.target_org}", file=sys.stderr)
                return 1
            text = found.read_text(encoding="utf-8")
        else:
            ap.error("give --file, or --target-org with --name")
        print(json.dumps(_dpe.summarize_definition(text), indent=2) if args.json else describe(text))
    except (_dpe.DpeError, OSError, ValueError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
