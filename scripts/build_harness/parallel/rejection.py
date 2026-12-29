"""Release a refused signup only when independent evidence rules out a login."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from .live_auth import SalesforceError, _one_org, _query, _run


def _instance_error(directory, job):
    scenario = directory / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    steps, log = scenario / "step_results.jsonl", scenario / "scenario.log"
    if any(p.resolve() != p for p in (steps, log)):
        return False
    rows = [json.loads(line) for line in steps.read_text().splitlines() if line]
    if len(rows) < 2 or any(not isinstance(r, dict) or r.get("step_number") != 0 for r in rows):
        return False
    if any(r.get("status") != "success" or r.get("phase") not in {"preflight", "org_create"}
           for r in rows[:-1]):
        return False
    last = rows[-1]
    if (last.get("phase"), last.get("target_name"), last.get("status")) != ("org_materialize", "org_info", "failed"):
        return False
    # CCI wraps JSON strings at terminal width. Match the CLI command, structured
    # error code and the corresponding Salesforce message, never a generic failure.
    message = " ".join(log.read_text(errors="replace").split())
    if '"commandName": "OrgCreateScratch"' not in message:
        return False
    return (('"code": "INVALID_SIGNUP_OPTION"' in message
             and re.search(r"The provided Instance [A-Za-z0-9_-]+ doesn't exist or is unreachable", message))
            or ('"code": "INVALID_FIELD"' in message
                and "No such column 'Instance' on sobject of type ScratchOrgInfo" in message))


def _only_hub(worker, hub_id):
    auth = _run(worker, ["org", "list", "auth", "--json"], label="Worker logins")["result"]
    aliases = _run(worker, ["alias", "list", "--json"], label="Worker aliases")["result"]
    if not all(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
               for rows in (auth, aliases)):
        return False
    login, alias = auth[0], aliases[0]
    return (login.get("orgId") == hub_id and alias.get("alias") == "build-hub"
            and isinstance(login.get("username"), str) and bool(login["username"])
            and alias.get("value") == login["username"])


def confirmed_rejection(directory, job, state, host, worker):
    """A busy Hub or an inconclusive check keeps the worker available for recovery."""
    if (state.get("attempt") != 1 or not state.get("dispatched") or not state.get("exit_code")
            or state.get("status") != "verifying" or state.get("identity")
            or state.get("host_verified") or state.get("import_started")):
        return None
    try:
        if not _instance_error(directory, job):
            return None
        start = datetime.fromisoformat(state["launch_time"])
        now = datetime.now(timezone.utc)
        if start.tzinfo is None or start > now:
            return None
        since = (start.astimezone(timezone.utc) - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hub = job["dev_hub"]
        if _one_org(host, hub) != state["hub_id"] or not _only_hub(worker, state["hub_id"]):
            return None
        recent = _query(host, hub, f"SELECT Id FROM ScratchOrgInfo WHERE CreatedDate >= {since} LIMIT 1",
                        label="Recent Hub signups")
        if not recent:
            return "scratch-signup-rejected"
    except (SalesforceError, ValueError, OSError, TypeError, KeyError, OverflowError):
        return None
    return None
