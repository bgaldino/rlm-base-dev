#!/usr/bin/env python3
"""Print a Data Processing Engine definition's nodes, what each reads and what it does (read-only).

Give a file for an offline look, or an org and a name: the definition's metadata is then retrieved to a temporary
folder, which is removed again.

Org access: reads.

Exit codes: 0 printed; 1 the org has no such definition, a call failed, or the file is not a definition;
2 wrong options, no sf CLI, or no connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/describe_dpe.py" --file <Name>.batchCalcJobDefinition
    python3 "<skill_dir>/scripts/describe_dpe.py" --target-org <sf_alias_or_username> --name <Name> [--json]
"""

import argparse
import json
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from dpe._client import DpeError, OneOrg, exit_code, live_state, retrieve_definition, summarize_definition  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def describe(xml_text: str) -> str:
    s = summarize_definition(xml_text)
    lines = [f"status: {s['status'] or '?'}   processType: {s['processType'] or '?'}   "
             f"runMode: {s['runMode'] or '?'}   platform: {s['platform'] or '?'}", f"{len(s['nodes'])} node(s)"]
    for n in s["nodes"]:
        src = f" <- {', '.join(n['sources'])}" if n["sources"] else ""
        lines.append(f"  [{n['kind']}] {n['name']}{src}" + (f"  ({n['detail']})" if n["detail"] else ""))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--name", help="definition API name")
    ap.add_argument("--file", help="a local definition file; no org needed")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if bool(args.file) == bool(args.target_org and args.name):
        ap.error("give --file, or --target-org with --name")
    try:
        if args.file:
            text = Path(args.file).read_text(encoding="utf-8")
        else:
            text = None
            if live_state(args.name, args.target_org) is not None:
                with tempfile.TemporaryDirectory(prefix="dpe_") as tmp:
                    text = retrieve_definition(args.name, args.target_org, Path(tmp))
            if text is None:
                raise DpeError(f"{args.target_org} has no definition '{args.name}' that can be retrieved.")
        print(json.dumps(summarize_definition(text), indent=2) if args.json else describe(text))
    except (DpeError, OSError, ValueError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exit_code(exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
