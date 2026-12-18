#!/usr/bin/env python3
"""Run an active Data Processing Engine definition and wait for it (writes to the org).

POSTs ``actions/custom/dataProcessingEngineAction/<name>``, then polls BatchJob to a
terminal Status and prints any failed BatchJobPart. Exit 0 only for ``Completed``.
The definition's writebacks change org data: read the target records back afterwards.
Without --confirm this only prints the request.

Usage:
    python scripts/dpe/run_dpe.py --target-org <sf_alias_or_username> --name <definition> \\
        [--input key=value ...] [--timeout 300] --confirm
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.dpe import _dpe  # noqa: E402


def build_body(name: str, inputs: dict) -> dict:
    return {"inputs": [inputs]} if inputs else {"inputs": [{}]}


def _n(v):
    return "-" if v is None else v


def start(name: str, inputs: dict, target_org: str) -> str:
    resp = _dpe.rest("POST", f"actions/custom/dataProcessingEngineAction/{_dpe.check_name(name)}",
                     target_org, build_body(name, inputs))
    first = resp[0] if isinstance(resp, list) and resp else resp
    if not isinstance(first, dict) or not first.get("isSuccess"):
        raise _dpe.DpeError(f"Run was not accepted: {str(first)[:600]}")
    job_id = (first.get("outputValues") or {}).get("batchJobId")
    if not job_id:
        raise _dpe.DpeError(f"No batchJobId in the response: {str(first)[:600]}")
    return job_id


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target-org", required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--input", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--inputs", action="store_true", help="list the definition's input variables and exit")
    ap.add_argument("--confirm", action="store_true", help="actually run it")
    args = ap.parse_args(argv)
    try:
        inputs = dict(i.split("=", 1) for i in args.input)
    except ValueError:
        ap.error("--input must be KEY=VALUE")
    try:
        _dpe.check_name(args.name)
        if args.inputs:
            for i in _dpe.action_inputs(args.name, args.target_org):
                print(f"{i['name']}  {i['type']}  {'required' if i['required'] else 'optional'}")
            return 0
        if not args.confirm:
            print(f"[preview] POST actions/custom/dataProcessingEngineAction/{args.name} {build_body(args.name, inputs)}")
            print("Pass --confirm to run it.")
            return 0
        job_id = start(args.name, inputs, args.target_org)
        print(f"BatchJob {job_id} submitted; polling...")
        job = _dpe.poll_batch_job(job_id, args.target_org, timeout_s=args.timeout)
        print(f"Status: {job['Status']}  input={_n(job.get('TotalInputRecordCount'))} "
              f"processed={_n(job.get('TotalProcessedRecordCount'))}")
        if job.get("ErrorDescription"):
            print(f"ErrorDescription: {job['ErrorDescription']}")
        for part in _dpe.failed_parts(job_id, args.target_org):
            print(f"  part {part['Id']} {part['Status']}: {part.get('ErrorDescription')}")
        return 0 if job["Status"] == "Completed" else 2
    except _dpe.DpeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if "not found" in str(exc).lower():
            print("Only an ACTIVE definition is invocable; check scripts/dpe/list_dpe.py.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
