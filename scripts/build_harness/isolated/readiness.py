"""Read back the build's actual table set and catalog index in the worker."""

from datetime import datetime
import json
import re
import time

from . import spec


# The harness discards cci_project after success. Recreate the same flag context
# in a throwaway directory. Do not infer table names from the checkout defaults.
_TABLES = """
import json, os, sys, tempfile
from pathlib import Path
from scripts.build_harness.harness.config import load_cci, prepare_scenario_project_root
from tasks.rlm_wait_for_org_readiness import refreshed_tables
from cumulusci.cli.runtime import CliRuntime
root = Path.cwd()
manifest = json.loads(Path(sys.argv[1]).read_text())
with tempfile.TemporaryDirectory(dir=root / '.harness') as tmp:
    project = prepare_scenario_project_root(root, Path(tmp), load_cci(root/'cumulusci.yml'),
                                            manifest['effective_flags'], manifest['org_shape'])
    os.chdir(project)
    runtime = CliRuntime()
    org = runtime.keychain.get_org(manifest['org_alias'])
    if not (org.scratch and org.created and not org.expired):
        raise ValueError('Missing active scratch registration')
    print(json.dumps({'username': org.username,
                      'tables': refreshed_tables(runtime.project_config, org)}))
    os.chdir(root)
"""


def _date(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_tables(names, rows, start):
    """Return False for an in-flight refresh.

    Same rules as ``wait_for_org_readiness`` (tasks/rlm_wait_for_org_readiness.py): a
    table missing from the org or not Active is skipped, as the refresh task skips it
    (all skipped fails), and ``CompletedWithWarnings`` counts as finished. Failed rows,
    a failure reason and a sync that predates the build still fail.
    """
    expected = {name.casefold() for name in names}
    if {r["DeveloperName"].casefold() for r in rows} - expected or len(rows) != len({r["DeveloperName"].casefold() for r in rows}):
        raise ValueError("Decision table set mismatch")
    active = [r for r in rows if r["Status"] == "Active"]
    if not active:
        raise ValueError("No active decision table to confirm")
    pending = False
    for row in active:
        status = row["RefreshStatus"]
        if row["RefreshFailureReason"] or not status or status == "Failed":
            raise ValueError("Decision table refresh unsuccessful")
        if status not in {"Completed", "CompletedWithWarnings"}:
            pending = True
            continue
        sync = [_date(row[k]) for k in ("LastSyncDate", "LastIncrementalSyncDate") if row[k]]
        if not sync or max(sync) <= start:
            raise ValueError("Decision table sync predates build")
    return not pending


def recorded_results(text):
    """Control requests can follow a successful step without replacing its result."""
    for line in text.splitlines():
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError("Invalid step result record")
        # A stamp_attempt row only marks that an attempt began; the step's own row still follows it.
        if row.get("phase") not in {"stop_control", "stamp_attempt"}:
            yield row


def ordered_outcomes(rows, planned):
    """Return the passing row for each planned step, which must appear once, in plan order.

    A failed row may precede the passing row for the same step, since a resume
    repeats the step that failed. A duplicated, reversed or extra row fails.
    A failed org-binding row records a step, or a retry of it, that was refused before it ran, under
    a refusal target rather than the step's task, so it is skipped like step 0;
    the step's own passing row is still required.
    """
    order = sorted(planned)
    position, outcomes = 0, {}
    for row in rows:
        number = row.get("step_number")
        if number == 0 or (row.get("phase") == "org_binding" and row.get("status") == "failed"):
            continue
        if (type(number) is not int or position >= len(order) or number != order[position]
                or row.get("target_name") != planned[number]):
            raise ValueError("Step results are out of order")
        if row.get("status") in {"success", "skipped"}:
            outcomes[number] = row
            position += 1
        elif row.get("status") != "failed":
            raise ValueError("Unexpected step result status")
    if not order or position != len(order) or outcomes[order[-1]]["status"] != "success":
        raise ValueError("Incomplete step results")
    return outcomes


def step_outcomes(text, planned):
    """Apply the receipt rule to a raw ``step_results.jsonl``: each planned step once, in order.

    Release (``read_back``) and the separate ``verify`` command both call this, so a
    build cannot be released on results that verify would later reject.
    """
    return ordered_outcomes(recorded_results(text), planned)


def read_back(docker, directory, job, owner, identity, planned=None):
    """``planned`` maps step number to target name; it defaults to the captured source's plan."""
    scenario = f".harness/runs/{job['run_id']}/scenarios/{job['scenario_id']}"
    work = directory / "work"

    def artifact(name):
        path = work / scenario / name
        if path.resolve() != path:
            raise ValueError("Unsafe harness output path")
        return path.read_text()

    manifest = json.loads(artifact("scenario_manifest.json"))
    for key in ("scenario_id", "org_shape", "org_alias", "days", "effective_flags"):
        if manifest[key] != job[key]:
            raise ValueError("Scenario manifest differs from job")
    if planned is None:
        planned = spec.step_names(directory / "source")
    outcomes = step_outcomes(artifact("step_results.jsonl"), planned)
    last = outcomes[max(outcomes)]
    if last.get("target_name") != "wait_for_org_readiness" or last.get("status") != "success":
        raise ValueError("No final readiness result")
    # A resumed run can reuse tables refreshed during an earlier attempt.
    first = work / ".harness/attempt-1.started"
    if first.resolve() != first:
        raise ValueError("Unexpected start marker")
    start = _date(first.read_text().strip())
    result = docker.exec(job, owner, ["bash", "-c",
                         'exec /opt/pipx/venvs/cumulusci/bin/python - "$1"', "read",
                         scenario + "/scenario_manifest.json"], data=_TABLES, timeout=600)
    info = json.loads(result.strip().splitlines()[-1])
    names = info["tables"]
    if info["username"] != identity["username"] or not all(re.fullmatch(r"\w+", n) for n in names):
        raise ValueError("Unexpected scratch registration or table name")
    if names:
        soql = ("SELECT DeveloperName, Status, RefreshStatus, RefreshFailureReason, "
                "LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE DeveloperName IN ('"
                + "','".join(names) + "')")
        deadline = time.monotonic() + 600
        while True:
            response = json.loads(docker.exec(job, owner, [
                "sf", "data", "query", "--target-org", job.get("worker_sf_alias", job["sf_alias"]), "-q", soql, "--json"], timeout=600))
            if check_tables(names, response["result"]["records"], start):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("Decision tables still refreshing")
            time.sleep(30)
    docker.exec(job, owner, ["bash", "-c",
                'exec cci task run check_search_index_readiness --org "$1" -o strict true',
                "check", job["org_alias"]], timeout=600)
    return {"tables": len(names), "index": "ready", "scratch": True}
