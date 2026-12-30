from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from scripts.build_harness.harness.io import load_json, load_jsonl, now_utc, write_json
from scripts.build_stamp.collect import flags_from_custom


def write_build_provenance(
    run_dir: Path,
    scenario_dir: Path,
    scenario_id: str,
    org_alias: str,
    org_shape: str,
    effective_flags: Dict[str, Any],
) -> None:
    run_manifest_path = run_dir / "run_manifest.json"
    run_manifest = load_json(run_manifest_path) if run_manifest_path.exists() else {}

    checkpoint_path = scenario_dir / "checkpoint.json"
    checkpoint = load_json(checkpoint_path) if checkpoint_path.exists() else {}

    step_results_path = scenario_dir / "step_results.jsonl"
    step_events = load_jsonl(step_results_path)
    # The report reads events only. The last stamp event is either a result, or an attempt that
    # never got one (interrupted): an older verdict never stands in for it.
    last = next((e for e in reversed(step_events)
                 if e.get("target_name") == "stamp_git_commit"
                 and e.get("phase") in ("prepare_step", "stamp_attempt")), None)
    interrupted = last is not None and last.get("phase") == "stamp_attempt"
    stamp_event = None if interrupted else last
    # The task read both records right after deploy, so a report never needs a live org.
    event = stamp_event or {}
    receipt = event.get("stamp_receipt") or {}
    attempted = interrupted or (stamp_event is not None and stamp_event.get("status") != "skipped")
    stamp_summary = {
        "attempted": attempted,
        "interrupted_attempt": interrupted,
        "event_status": event.get("status"),
        "duration_seconds": event.get("duration_seconds"),
        "failure_signature": event.get("failure_signature"),
        "failure_class": event.get("failure_class"),
        "recorded_at": event.get("recorded_at"),
        "intended": receipt.get("intended"),
        "org": receipt.get("org"),
        "history": receipt.get("history"),
        "records": receipt.get("records", []),
        "diffs": receipt.get("diffs", []),
        "read_back": receipt.get("read_back", "unverified") if attempted else "not_attempted",
    }

    provenance = {
        "generated_at": now_utc(),
        "run_id": run_dir.name,
        "scenario_id": scenario_id,
        "org_alias": org_alias,
        "org_shape": org_shape,
        "run_manifest": {
            "git_sha": run_manifest.get("git_sha"),
            "started_at": run_manifest.get("started_at"),
            "command": run_manifest.get("command"),
            "snapshot": run_manifest.get("snapshot"),
            "selected_scenarios": run_manifest.get("selected_scenarios"),
        },
        "effective_flags": flags_from_custom(effective_flags),
        "checkpoint": {
            "last_successful_step": checkpoint.get("last_successful_step"),
            "last_successful_target": checkpoint.get("last_successful_target"),
            "failed_step": checkpoint.get("failed_step"),
            "failed_target": checkpoint.get("failed_target"),
            "updated_at": checkpoint.get("updated_at"),
        },
        "stamp_git_commit": stamp_summary,
    }
    write_json(scenario_dir / "build_provenance.json", provenance)


def write_all_build_provenance(
    run_dir: Path, run_summary: Dict[str, Any]
) -> None:
    for scenario_result in run_summary.get("scenario_results", []):
        scenario_id = scenario_result.get("scenario_id")
        if not scenario_id:
            continue
        scenario_dir = run_dir / "scenarios" / str(scenario_id)
        if not scenario_dir.exists():
            continue
        scenario_manifest_path = scenario_dir / "scenario_manifest.json"
        scenario_manifest = load_json(scenario_manifest_path) if scenario_manifest_path.exists() else {}
        effective_flags = scenario_manifest.get("effective_flags", {})
        write_build_provenance(
            run_dir=run_dir,
            scenario_dir=scenario_dir,
            scenario_id=str(scenario_id),
            org_alias=scenario_result.get("org_alias", scenario_manifest.get("org_alias", "")),
            org_shape=scenario_manifest.get("org_shape", ""),
            effective_flags=effective_flags if isinstance(effective_flags, dict) else {},
        )
