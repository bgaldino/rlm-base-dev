#!/usr/bin/env python3
"""Run an active Data Processing Engine definition and wait for its job (its writebacks change org data).

Without --confirm it prints the request and sends nothing. It ends well only when the BatchJob is Completed, and
prints the parts that failed. That is not the check of the data: query the records the writebacks target afterwards.
A Context Service definition cannot run this way; it needs the context instance that document generation creates.

A writeback can insert, update or delete records: look at the definition with describe_dpe.py first.

Org access: deletes.

Exit codes: 0 Completed, previewed, or the inputs were listed; 1 the run was refused, ended in another Status or did
not end in time; 2 wrong options, no sf CLI, or no connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/run_dpe.py" --target-org <sf_alias_or_username> --name <Name> --list-inputs
    python3 "<skill_dir>/scripts/run_dpe.py" --target-org <sf_alias_or_username> --name <Name> \\
        [--input <variable>=<value> ...] [--timeout 300] --confirm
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
    from dpe._client import (  # noqa: E402
        ACTION, DpeError, OneOrg, check_name, exit_code, failed_parts, poll_batch_job, rest)
finally:
    sys.dont_write_bytecode = _no_bytecode


def list_inputs(name, target_org):
    """The input variables of an active definition, from GET on its action."""
    return rest("GET", f"{ACTION}/{check_name(name)}", target_org).get("inputs") or []


def start(name: str, inputs: dict, target_org: str) -> str:
    """Start the run; the BatchJob Id."""
    answer = rest("POST", f"{ACTION}/{check_name(name)}", target_org, {"inputs": [inputs]})
    first = answer[0] if isinstance(answer, list) and answer else answer
    job_id = (first.get("outputValues") or {}).get("batchJobId") if isinstance(first, dict) and first.get("isSuccess") else None
    if not job_id:
        raise DpeError(f"The run was not accepted: {json.dumps(first)[:600]}", body="refused")
    return job_id


def key_value(text: str):
    key, sep, value = text.partition("=")
    if not sep or not key:
        raise argparse.ArgumentTypeError("must be <variable>=<value>")
    return key, value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--name", required=True, help="definition API name")
    ap.add_argument("--input", action="append", default=[], type=key_value, metavar="VARIABLE=VALUE")
    ap.add_argument("--timeout", type=int, default=300, help="seconds to wait for the job (default 300)")
    ap.add_argument("--list-inputs", action="store_true", help="list the definition's input variables and stop")
    ap.add_argument("--confirm", action="store_true", help="run it; without this the request is only printed")
    args = ap.parse_args(argv)
    try:
        if args.list_inputs:
            for i in list_inputs(args.name, args.target_org):
                print(f"{i.get('name')}  {i.get('type')}  {'required' if i.get('required') else 'optional'}")
            return 0
        inputs = dict(args.input)
        if not args.confirm:
            print(f"[preview] {args.target_org}: POST {ACTION}/{check_name(args.name)} {json.dumps({'inputs': [inputs]})}")
            print("Pass --confirm to run it.")
            return 0
        job_id = start(args.name, inputs, args.target_org)
        print(f"BatchJob {job_id} started in {args.target_org}")
        job = poll_batch_job(job_id, args.target_org, timeout_s=args.timeout)
        print(f"Status: {job['Status']}  input: {job.get('TotalInputRecordCount')}  processed: {job.get('TotalProcessedRecordCount')}")
        if job.get("ErrorDescription"):
            print(f"Error: {job['ErrorDescription']}")
        for part in failed_parts(job_id, args.target_org):
            print(f"  part {part['Id']} {part['Status']}: {part.get('ErrorDescription')}")
        return 0 if job["Status"] == "Completed" else 1
    except DpeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if "action name" in str(exc).lower():
            print("Only an active definition can run; list_dpe.py shows which are.", file=sys.stderr)
        if "access to run the data processing engine" in str(exc):
            print("An on-demand run needs the permission set RunDpeDefinitionsOnDemand.", file=sys.stderr)
        return exit_code(exc)


if __name__ == "__main__":
    sys.exit(main())
