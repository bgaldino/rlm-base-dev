"""Check that an org holds what starts the usage orchestration, before any Apex is sent.

`qb_usage.py orchestrate` and `python -m scripts.txn_data_harness.cli rate` both send
anonymous Apex that calls `RLM_UsageOrchestrationController.startOrchestration(<flow>)`.
On an org without that class the Apex does not compile, and the error names an unknown
type, not what is missing or where it comes from. When the flow cannot be started, the
class answers only that the orchestration could not be started.

`usage_tools_problems` runs the two reads that the `usage-tools` need in
`config/org_needs.json` stands for (the queries a skill's Org needs block prints) and
returns one plain sentence for each thing that is not in the org: the class, or the flow.

Two cases are reported on stderr and leave nothing in the list, so the caller carries on
and the command then behaves as it did before this check existed:

- a read that fails ("could not check"): it is not counted either way;
- a flow that is there with no active version: whether the class can still start it for
  the running user has not been measured, so this is a warning, not a stop.

Reads only (`sf data query`). Stdlib only.
"""
from __future__ import annotations

import subprocess
import sys
from typing import Callable, List, Optional

from scripts.sf_errors import parse_sf_json, sf_error_detail
from scripts.soql_literal import soql_quote

# Both names are checked against config/org_needs.json by tests/test_qb_usage_orchestrate.py.
USAGE_CLASS = "RLM_UsageOrchestrationController"
USAGE_CLASS_SOURCE = "unpackaged/post_utils"
DEFAULT_FLOW = "RLM_OrchestrateUsageManagement"
DEFAULT_FLOW_SOURCE = "force-app"

_PROJECT = "Revenue Cloud Base Foundations"


def _records(org: str, soql: str, env: Optional[dict],
             run: Optional[Callable]) -> Optional[list]:
    """The rows `soql` returned, or None when the read itself failed (after saying so)."""
    run = run or subprocess.run  # looked up at call time, so a test can replace it
    try:
        proc = run(["sf", "data", "query", "-q", soql, "--target-org", org, "--json"],
                   capture_output=True, text=True, env=env)
    except OSError as exc:  # sf is not installed or cannot be run
        print(f"  could not check ({soql[:60]}): {exc}", file=sys.stderr)
        return None
    payload = parse_sf_json(proc.stdout)
    result = payload.get("result") if isinstance(payload, dict) else None
    rows = result.get("records") if isinstance(result, dict) else None
    if proc.returncode != 0 or not isinstance(rows, list):
        print(f"  could not check ({soql[:60]}): {sf_error_detail(proc, limit=200)}",
              file=sys.stderr)
        return None
    return rows


def usage_tools_problems(org: str, flow: str = DEFAULT_FLOW, *, env: Optional[dict] = None,
                         run: Optional[Callable] = None) -> List[str]:
    """One sentence for each thing the usage orchestration calls that `org` does not hold.

    An empty list means nothing was found missing. That is not proof that all of it is
    there and usable: a read that failed, and a flow with no active version, are reported
    on stderr and leave nothing in the list.
    """
    problems: List[str] = []
    rows = _records(org, f"SELECT Name FROM ApexClass WHERE Name = {soql_quote(USAGE_CLASS)}",
                    env, run)
    if rows is not None and not rows:
        problems.append(
            f"this org has no Apex class {USAGE_CLASS}, which this command calls. "
            f"{_PROJECT} deploys it with its optional tools bundle ({USAGE_CLASS_SOURCE}).")
    rows = _records(org, "SELECT ApiName, IsActive FROM FlowDefinitionView "
                         f"WHERE ApiName = {soql_quote(flow)}", env, run)
    if rows is not None:
        source = (f" {_PROJECT} deploys it with its core metadata ({DEFAULT_FLOW_SOURCE})."
                  if flow == DEFAULT_FLOW else "")
        if not rows:
            problems.append(f"this org has no flow {flow}, which this command starts.{source}")
        elif not any(row.get("IsActive") is True for row in rows if isinstance(row, dict)):
            print(f"  warning: the flow {flow} has no active version in this org, so it "
                  "may not start.", file=sys.stderr)
    return problems

