# GENERATED COPY of scripts/usage_tools_check.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""Check that an org holds what starts the usage orchestration, before any Apex is sent.

`qb_usage.py orchestrate` and the `rate` command of the `txn-data-harness` skill both send
anonymous Apex that calls `RLM_UsageOrchestrationController.startOrchestration(<flow>)`.
On an org without that class the Apex does not compile, and the error names an unknown
type, not what is missing or where it comes from. When the flow cannot be started, the
class answers only that the orchestration could not be started.

`usage_tools_problems` runs the two reads that the `usage-tools` need in
`config/org_needs.json` stands for (the queries a skill's `references/org-needs.md` lists) and
returns one plain sentence for each thing a read did not find: the class, or the flow.
A read shows what the running user can see, so each sentence says "was not found" and
allows that the user may not be able to see it.

Three cases are reported on stderr and leave nothing in the list, so the caller carries on
and the command then behaves as it did before this check existed:

- a read that fails ("could not check"): it is not counted either way;
- a flow that is there with no active version: whether the class can still start it for
  the running user has not been measured, so this is a warning, not a stop;
- a flow name with a namespace prefix (`ns__Flow`) that the read does not find: whether
  `FlowDefinitionView.ApiName` carries the prefix has not been verified, so this is a
  warning too.

Reads only (`sf data query`). Stdlib only. Import it by its plain name, with ``scripts/`` on
``sys.path`` (``scripts/ai/check_helper_imports.py`` says why).
"""
from __future__ import annotations

import subprocess
import sys
from typing import Callable, List, Optional

from sf_errors import parse_sf_json, sf_error_detail
from soql_literal import soql_quote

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
    there and usable: a read that failed, a flow with no active version, and a namespaced
    flow name the read did not find are reported on stderr and leave nothing in the list.
    """
    problems: List[str] = []
    rows = _records(org, f"SELECT Name FROM ApexClass WHERE Name = {soql_quote(USAGE_CLASS)}",
                    env, run)
    if rows is not None and not rows:
        problems.append(
            f"no Apex class {USAGE_CLASS} was found in this org (it is not there, or this "
            f"user cannot see it). This command calls it. {_PROJECT} deploys it with its "
            f"optional tools bundle ({USAGE_CLASS_SOURCE}).")
    rows = _records(org, "SELECT ApiName, IsActive FROM FlowDefinitionView "
                         f"WHERE ApiName = {soql_quote(flow)}", env, run)
    if rows is not None:
        source = (f" {_PROJECT} deploys it with its core metadata ({DEFAULT_FLOW_SOURCE})."
                  if flow == DEFAULT_FLOW else "")
        if not rows and "__" in flow:
            print(f"  warning: no flow {flow} was found in this org. Whether this read sees "
                  "a namespaced flow by that name has not been verified, so the command "
                  "carries on.", file=sys.stderr)
        elif not rows:
            problems.append(f"no flow {flow} was found in this org (it is not there, or this "
                            f"user cannot see it). This command starts it.{source}")
        elif not any(row.get("IsActive") is True for row in rows if isinstance(row, dict)):
            print(f"  warning: the flow {flow} has no active version in this org, so it "
                  "may not start.", file=sys.stderr)
    return problems
