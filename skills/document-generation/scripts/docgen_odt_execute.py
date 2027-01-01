"""
Execute an ODT (Extract or Transform) via the OmniStudio REST API.

Uses the public OmniStudio REST endpoint:
  POST /services/data/v68.0/omnistudio/dataraptor/<ODTName>

This endpoint accepts standard OAuth (no Lightning session required),
making it suitable for CLI-based testing, CI validation, and agent
automation. Works for both Extract and Transform ODTs. An ODT of any
other type is refused, because running it could write to the org.

Org access: reads.

Exit codes: 0 the ODT ran and answered; 1 the org holds no ODT of that name, its type could not be told, or the
call failed; 2 wrong options, an input file that cannot be used, an ODT of another type, no `sf` CLI, or an org
that cannot be read.

Usage (Extract — queries org data):
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch --json

Usage (Transform — reshapes JSON input):
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" <odt_name> --input extract_output.json --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalTransform --input /tmp/extract.json --target-org dev-scratch

Pipeline (Extract → Transform):
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" MyExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch --json > /tmp/e.json
  python3 "<skill_dir>/scripts/docgen_odt_execute.py" MyTransform --input /tmp/e.json --target-org dev-scratch

Options:
  --json      Output raw JSON response (for piping to jq or other tools)
  --count     Show only record counts per output array (quick validation)
  --field     Filter output to show only specific output fields
  --input     JSON file to use as request body (for Transform testing)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _odt_cli import OdtArgumentParser, OneOrg, check_org, refusal_detail, run_query, stop  # noqa: E402
    from _soql import soql_escape  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


# The values of OmniDataTransform.Type that only read the org. A Load mapper, for one, writes.
RUNNABLE_TYPES = ("Extract", "Transform")


def fail(message):
    """Exit 1 with one line on stderr: the work failed."""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def read_input(path):
    """The request body in the file. Exit 2 with one line when it cannot be used."""
    try:
        with open(path) as f:
            return json.load(f)
    except OSError:
        stop(f"the input file is missing or cannot be read: {path}")
    except ValueError:
        stop(f"the input file is not JSON: {path}")


def check_type(odt_name, org):
    """Return only when every ODT of that name has a type that only reads; otherwise exit, and nothing is run."""
    rows = run_query(f"SELECT Id, Type FROM OmniDataTransform WHERE Name = '{soql_escape(odt_name)}'", org)
    if rows is None:
        sys.exit(1)  # run_query printed the line
    if not rows:
        fail(f"ODT {odt_name!r} not found")
    if any("Type" not in row for row in rows):
        fail(f"the type of ODT {odt_name!r} could not be told, so it was not run")
    if any(row["Type"] not in RUNNABLE_TYPES for row in rows):
        stop(f"ODT {odt_name!r} has a type other than {' or '.join(RUNNABLE_TYPES)}, so it was not run")


def is_refusal_list(data):
    """Whether an answer is a refusal: a non-empty list of objects whose `errorCode` is non-empty text."""
    return isinstance(data, list) and bool(data) and all(
        isinstance(row, dict) and isinstance(row.get("errorCode"), str) and row["errorCode"] for row in data)


def execute_odt(odt_name, body, org, api_version="v68.0"):
    """Execute an ODT (Extract or Transform) via REST API and return the parsed JSON response.

    The body is {"Id": "0Q0XXXXXXXXXXXXAAA"} for an Extract, the JSON to reshape for a Transform.
    Exit 1 with one line when there is no response to return. Of what the CLI answered, that line shows at most the
    codes and fields that `refusal_detail` gives.
    """
    endpoint = f"/services/data/{api_version}/omnistudio/dataraptor/{quote(odt_name, safe='')}"

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(body, f)
            tmp_path = f.name

        try:
            result = subprocess.run(
                [
                    "sf", "api", "request", "rest",
                    "--method", "POST",
                    "--body", f"@{tmp_path}",
                    endpoint,
                    "--target-org", org,
                ],
                capture_output=True, text=True,
            )
            data = json.loads(result.stdout) if result.returncode == 0 else None
        except OSError:
            fail("the Salesforce CLI could not be started")
        except ValueError:
            fail("the ODT's answer is not JSON")
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    if result.returncode != 0:
        try:
            answer = json.loads(result.stdout)
        except ValueError:
            answer = None
        fail(f"the call that runs the ODT failed{refusal_detail(answer)}")
    if data is None:
        fail("the ODT answered null")
    if is_refusal_list(data):
        fail(f"the call that runs the ODT failed{refusal_detail(data)}")
    return data


def count_arrays(data):
    """Count entries in each array-like structure in the response."""
    counts = {}
    if isinstance(data, list):
        counts["(root)"] = len(data)
        if data and isinstance(data[0], dict):
            for key, val in data[0].items():
                if isinstance(val, list):
                    lengths = [len(item.get(key, [])) for item in data
                               if isinstance(item, dict) and isinstance(item.get(key), list)]
                    counts[key] = f"{sum(lengths)} total across {len(lengths)} parents"
    elif isinstance(data, dict):
        for key, val in data.items():
            if isinstance(val, list):
                counts[key] = len(val)
    return counts


def filter_fields(data, fields):
    """Filter response to show only specified output fields."""
    if isinstance(data, list):
        return [{k: v for k, v in item.items() if k in fields}
                for item in data if isinstance(item, dict)]
    elif isinstance(data, dict):
        return {k: v for k, v in data.items() if k in fields}
    return data


def print_summary(data, odt_name, record_id):
    """Print a human-readable summary of the ODT execution result."""
    print(f"ODT: {odt_name}")
    print(f"Record: {record_id}")
    print(f"Status: OK")

    if isinstance(data, list):
        print(f"Result: {len(data)} entries")
        if data and isinstance(data[0], dict):
            fields = sorted(data[0].keys())
            print(f"Fields ({len(fields)}): {', '.join(fields)}")

            for key in fields:
                val = data[0].get(key)
                if isinstance(val, list) and val:
                    sub_fields = sorted(val[0].keys()) if isinstance(val[0], dict) else []
                    total = sum(len(item.get(key, [])) for item in data
                                if isinstance(item, dict) and isinstance(item.get(key), list))
                    print(f"  {key}: {total} nested entries")
                    if sub_fields:
                        print(f"    Sub-fields: {', '.join(sub_fields)}")

            print(f"\nSample (first entry):")
            sample = data[0]
            for k, v in sorted(sample.items()):
                if isinstance(v, list):
                    print(f"  {k}: [{len(v)} items]")
                elif isinstance(v, str) and len(v) > 80:
                    print(f"  {k}: {v[:77]}...")
                else:
                    print(f"  {k}: {v}")
        elif data:
            print(f"  (non-object entries: {type(data[0]).__name__})")

    elif isinstance(data, dict):
        print(f"Result: single object with {len(data)} keys")
        for k, v in sorted(data.items()):
            if isinstance(v, list):
                print(f"  {k}: [{len(v)} items]")
            else:
                print(f"  {k}: {v}")


def main():
    parser = OdtArgumentParser(description=__doc__)
    parser.add_argument("odt_name", help="ODT Name (not Id)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--record-id", help="Record Id to extract (e.g., Quote Id)")
    group.add_argument("--input", dest="input_file",
                       help="JSON file to use as request body (for Transform testing)")
    parser.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="Output raw JSON response")
    parser.add_argument("--count", action="store_true",
                        help="Show only record counts per array")
    parser.add_argument("--field", action="append", dest="fields",
                        help="Filter output to specific fields (repeatable)")
    # argparse renders %(default)s itself, so the version lives in exactly one place
    # on this line. Spelling it twice left the help text a release behind: a version
    # inside a longer string is not a quoted literal, so the bump script's `python`
    # rule structurally cannot reach it, and the help contradicted the default. No
    # version named in this comment either, for the same reason.
    parser.add_argument("--api-version", default="v68.0",
                        help="Salesforce API version (default: %(default)s)")
    args = parser.parse_args()
    version = re.fullmatch(r"v?([0-9]{2}\.[0-9])", args.api_version)
    if not version:
        stop(f"--api-version is two digits, a dot and one digit, such as {parser.get_default('api_version')}")

    body = {"Id": args.record_id} if args.input_file is None else read_input(args.input_file)
    check_org(args.target_org)
    check_type(args.odt_name, args.target_org)
    data = execute_odt(args.odt_name, body, args.target_org, f"v{version[1]}")

    if args.fields:
        data = filter_fields(data, set(args.fields))

    source = args.record_id or args.input_file
    if args.json_output:
        print(json.dumps(data, indent=2))
    elif args.count:
        counts = count_arrays(data)
        print(f"ODT: {args.odt_name}  Source: {source}")
        if not counts:
            print(f"  Result: empty or scalar")
        for key, count in counts.items():
            print(f"  {key}: {count}")
    else:
        print_summary(data, args.odt_name, source)

    sys.exit(0)


if __name__ == "__main__":
    main()
