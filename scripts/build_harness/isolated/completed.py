"""Inspect completed jobs and explicitly retire a single released scratch org."""
from __future__ import annotations

import hashlib
import json
import time
from contextlib import ExitStack
from pathlib import Path

from . import launcher, live, live_auth, spec
from .readiness import recorded_results


class ReceiptError(ValueError):
    """An operator-facing receipt mismatch with a static, non-sensitive message."""


def _released(directory, stack):
    job = launcher._read_job(directory)
    live._lock(stack, directory / "job.json", "rb")
    state = json.loads(live._inside(directory, "live.json").read_text())
    if (not isinstance(state, dict) or not state.get("disposed_at") or state.get("retained") or state.get("cleanup_pending")
            or not state.get("host_verified") or state.get("status") not in {"passed", "failed"}
            or state.get("run_id") != directory.name or state.get("host_alias") != job["sf_alias"]
            or state.get("job_digest") != hashlib.sha256((directory / "job.json").read_bytes()).hexdigest()):
        raise ReceiptError("Expected a released job with matching verified host identity")
    return job, state


def verify(directory: Path) -> dict:
    """Check the sealed inputs, recorded build results and current host login."""
    directory = directory.absolute()
    with ExitStack() as stack:
        job, state = _released(directory, stack)
        if (state["status"] != "passed" or not state.get("verified") or state.get("org_deleted_at")
                or not isinstance(state.get("readiness"), dict) or state.get("exit_code") != 0 or state.get("readiness", {}).get("index") != "ready"
                or state["readiness"].get("scratch") is not True):
            raise ReceiptError("Job lacks a passing readiness receipt")
        if state.get("source_released"):
            inputs = spec.validate_released_inputs(directory, state)["build_inputs"]
            planned = {int(number): name for number, name in inputs["targets"].items()}
        else:
            spec.validate_job(directory)
            planned = spec.step_names(directory / "source")
        prefix = f"work/.harness/runs/{directory.name}/scenarios/{job['scenario_id']}/"
        manifest = json.loads(live._inside(directory, prefix + "scenario_manifest.json").read_text())
        if not isinstance(manifest, dict) or any(manifest.get(key) != job[key] for key in ("scenario_id", "org_shape", "org_alias", "days", "effective_flags")):
            raise ReceiptError("Executed settings differ from the captured job")
        outcomes = {}
        results = live._inside(directory, prefix + "step_results.jsonl").read_text()
        for row in recorded_results(results):
            if row["step_number"] != 0:
                outcomes[row["step_number"]] = row
        # The last attempt at each step supersedes any earlier failure.
        if (outcomes.keys() != planned.keys() or any(
                row["target_name"] != planned[number] or row["status"] not in {"success", "skipped"}
                for number, row in outcomes.items()) or outcomes[max(planned)]["status"] != "success"):
            raise ReceiptError("Incomplete or unexpected step results")
        if state.get("feature_checks"):
            proof = json.loads(live._inside(directory, ".readback/features.json").read_text())
            if (not isinstance(proof, dict) or proof != state.get("features") or proof.get("status") != "passed"
                    or proof.get("verification") != state.get("verification")):
                raise ReceiptError("Missing or inconsistent feature receipt")
        live_auth.Salesforce(live.host_sf()).verify(job["sf_alias"], state["identity"])
        return dict(run_id=directory.name, host_alias=job["sf_alias"], status="passed",
                    steps=len(outcomes), host_verified=True, disposed_at=state["disposed_at"],
                    verification=state.get("verification"),
                    feature_checks="passed" if state.get("feature_checks") else "not_requested")


def delete_org(directory: Path, confirm_alias: str | None = None) -> dict:
    """Only the exact host-created scratch identity is eligible. Never delete by alias."""
    directory = directory.absolute()
    with ExitStack() as stack:
        job, state = _released(directory, stack)
        alias = job["sf_alias"]
        if confirm_alias is not None and confirm_alias != alias:
            raise ValueError("Confirmation must exactly match the reviewed scratch alias")
        if not state.get("host_create") or state.get("reconciled"):
            raise ValueError("Deletion requires a confirmed original host creation")
        result = dict(run_id=directory.name, host_alias=alias, status="deleted")
        if state.get("org_deleted_at"):
            return result
        host, identity, hub = live.host_sf(), state["identity"], job["dev_hub"]
        username, org_id = identity["username"], identity["org_id"]
        if (live_auth._one_org(host, hub) != state["hub_id"]
                or org_id[:15] == state["hub_id"][:15]):
            raise ValueError("Original Dev Hub or scratch identity changed")

        def hub_status():
            record = live_auth._scratch_record(host, hub, username)
            if (record["ScratchOrg"][:15] != org_id[:15] or record["SignupUsername"] != username
                    or record["DurationDays"] != job["days"]
                    or live_auth._date(record["ExpirationDate"]) != identity["expiration"]):
                raise ValueError("Scratch identity no longer matches the Hub registration")
            return record["Status"]

        status = hub_status()
        if status == "Active":
            live_auth.Salesforce(host).verify(alias, identity)
            if live_auth._one_org(host, username) != org_id:
                raise ValueError("Scratch username no longer matches the verified org")
            if confirm_alias is None:
                return dict(result, status="would_delete", expiration=identity["expiration"])
            live_auth._run(host, ["org", "delete", "scratch", "--target-org", username,
                                  "--no-prompt", "--json"], label="Scratch deletion", timeout=180)
            for _ in range(30):
                status = hub_status()
                if status == "Deleted":
                    break
                time.sleep(2)
        if status != "Deleted":
            raise ValueError("Scratch deletion unconfirmed. Check the original Dev Hub.")
        if confirm_alias is not None:
            live.write_state(directory, dict(state, org_deleted_at=live.stamp()))
        return result
