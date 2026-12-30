from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from scripts.build_harness.harness.io import load_json, load_jsonl, now_utc, write_json

# The CCI task stamp_git_commit logs one line ``RLM_BUILD_STAMP <compact json payload>`` and, when
# RLM_BUILD_STAMP_OUT is set, writes the same payload to that file. The file is the source; the line
# is a best-effort fallback: Rich may wrap a long line across several tail entries, in which case it
# does not parse and the verdict is ``unverified``.
_STAMP_LINE_PREFIX = "RLM_BUILD_STAMP "

OrgReader = Callable[[str], Optional[Dict[str, Any]]]


def parse_stamp_line(line: str) -> Optional[Dict[str, Any]]:
    """The payload dict from one ``RLM_BUILD_STAMP {json}`` line, else ``None``."""
    stripped = line.strip()
    position = stripped.find(_STAMP_LINE_PREFIX)
    if position < 0:
        return None
    try:
        payload = json.loads(stripped[position + len(_STAMP_LINE_PREFIX):])
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def parse_stamp_from_lines(lines: List[str]) -> Optional[Dict[str, Any]]:
    """The last stamp payload among ``lines``, else ``None``."""
    for line in reversed(lines):
        payload = parse_stamp_line(str(line))
        if payload is not None:
            return payload
    return None


def _intended_payload(scenario_dir: Path, stamp_event: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the build meant to stamp: build_stamp.json, else the log line in the event tail."""
    stamp_file = scenario_dir / "build_stamp.json"
    if stamp_file.exists():
        try:
            payload = load_json(stamp_file)
        except (OSError, ValueError):
            payload = None
        if isinstance(payload, dict):
            return payload
    tail = (stamp_event or {}).get("tail")
    if isinstance(tail, list):
        return parse_stamp_from_lines([str(line) for line in tail])
    return None


def read_latest_stamp(org_alias: str, sf_alias: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """``Latest`` as read from the org (JSON shape of ``read --json``); ``None`` when it cannot be read.

    ``org_alias`` is the CCI alias. ``sf_alias`` is the sf CLI alias the runner derived for it;
    without one, ``rlm-base__<alias>`` is assumed.
    """
    from scripts.build_stamp import read_stamps

    try:
        stamps = read_stamps(sf_alias or f"rlm-base__{org_alias}", "Latest")
    except Exception:  # noqa: BLE001 - an unreadable org never fails a run
        return None
    return stamps[0].to_json_obj() if stamps else None


def read_org_records(org_alias: str, sf_alias: Optional[str] = None) -> Optional[Dict[str, Dict[str, Any]]]:
    """Every stamp record in the org by record name (JSON shape of ``read --json``); ``None`` if unreadable."""
    from scripts.build_stamp import read_stamps

    try:
        stamps = read_stamps(sf_alias or f"rlm-base__{org_alias}", "all")
    except Exception:  # noqa: BLE001 - an unreadable org never fails a run
        return None
    return {s.record_name: s.to_json_obj() for s in stamps}


def _history_name(intended: Optional[Dict[str, Any]]) -> Optional[str]:
    """The history record the stamp meant to write, by the same rule the writer uses."""
    if not intended:
        return None
    from scripts.build_stamp import BuildStamp, history_name

    try:
        return history_name(BuildStamp.from_payload(intended))
    except Exception:  # noqa: BLE001
        return None


def _redact_flags(flags: Dict[str, Any]) -> Dict[str, Any]:
    """The flags as the org stamp records them: secret-looking keys, URLs and paths redacted."""
    from scripts.build_stamp.collect import flags_from_custom

    return flags_from_custom(flags)


def _verdict(intended: Optional[Dict[str, Any]], org: Optional[Dict[str, Any]]) -> str:
    if intended is None or org is None:
        return "unverified"
    from scripts.build_stamp import compare

    try:
        return compare(intended, org)
    except Exception:  # noqa: BLE001
        return "unverified"


def write_build_provenance(
    run_dir: Path,
    scenario_dir: Path,
    scenario_id: str,
    org_alias: str,
    org_shape: str,
    effective_flags: Dict[str, Any],
    read_org: Optional[OrgReader] = None,
    sf_alias: Optional[str] = None,
) -> None:
    run_manifest_path = run_dir / "run_manifest.json"
    run_manifest = load_json(run_manifest_path) if run_manifest_path.exists() else {}

    checkpoint_path = scenario_dir / "checkpoint.json"
    checkpoint = load_json(checkpoint_path) if checkpoint_path.exists() else {}

    step_results_path = scenario_dir / "step_results.jsonl"
    step_events = load_jsonl(step_results_path)
    stamp_event = next(
        (
            event
            for event in reversed(step_events)
            if event.get("phase") == "prepare_step" and event.get("target_name") == "stamp_git_commit"
        ),
        None,
    )

    # A verdict already reached for this same stamp event stands: regenerating the report later
    # (org expired, intended file gone) must not turn a match or mismatch into "unverified".
    prior_final = None
    # Keep the org stamp already read for this same stamp event. The org may be deleted or expired
    # by now, or a later stamp may have overwritten Latest; neither changes what this build wrote.
    # A resume that runs the stamp step again has a new recorded_at, so it is read afresh.
    provenance_path = scenario_dir / "build_provenance.json"
    if stamp_event is not None and provenance_path.exists():
        try:
            prior = load_json(provenance_path).get("stamp_git_commit")
        except (OSError, ValueError, AttributeError):
            prior = None
        if (
            isinstance(prior, dict)
            and prior.get("recorded_at") == stamp_event.get("recorded_at")
        ):
            if (prior.get("read_back") in ("match", "mismatch") and prior.get("intended") is not None
                    and "history_checked" in prior):
                prior_final = prior
            elif prior.get("org") is not None:
                read_org = lambda _alias, _prior=prior["org"]: _prior  # noqa: E731

    intended = _intended_payload(scenario_dir, stamp_event)
    org_stamp: Optional[Dict[str, Any]] = None
    history_stamp: Optional[Dict[str, Any]] = None
    history_checked = False
    if prior_final is not None:
        intended = prior_final.get("intended")
        org_stamp = prior_final.get("org")
        history_stamp = prior_final.get("history")
        history_checked = bool(prior_final.get("history_checked"))
        verdict = prior_final["read_back"]
    else:
        if stamp_event is not None and org_alias:
            try:
                if read_org is None:
                    records = read_org_records(org_alias, sf_alias)
                    if records is not None:
                        org_stamp = records.get("Latest")
                        if org_stamp is None and intended is not None:
                            org_stamp = {}  # readable org, no Latest: a definite mismatch, not unread
                        name = _history_name(intended)
                        history_checked = name is not None
                        history_stamp = records.get(name) if name else None
                else:
                    org_stamp = read_org(org_alias)
            except Exception:  # noqa: BLE001 - never fail the run on the read
                org_stamp = None
        verdict = _verdict(intended, org_stamp)
        if history_checked and verdict == "match":
            # The task writes the history record and Latest together; both must hold the stamp.
            verdict = _verdict(intended, history_stamp) if history_stamp is not None else "mismatch"
    stamp_summary = {
        "attempted": stamp_event is not None,
        "event_status": stamp_event.get("status") if stamp_event else None,
        "duration_seconds": stamp_event.get("duration_seconds") if stamp_event else None,
        "failure_signature": stamp_event.get("failure_signature") if stamp_event else None,
        "failure_class": stamp_event.get("failure_class") if stamp_event else None,
        "recorded_at": stamp_event.get("recorded_at") if stamp_event else None,
        "intended": intended,
        "org": org_stamp,
        "history": history_stamp,
        "history_checked": history_checked,
        "read_back": verdict,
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
        "effective_flags": _redact_flags(effective_flags),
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
    run_dir: Path, run_summary: Dict[str, Any], read_org: Optional[OrgReader] = None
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
            read_org=read_org,
            run_dir=run_dir,
            scenario_dir=scenario_dir,
            scenario_id=str(scenario_id),
            org_alias=scenario_result.get("org_alias", scenario_manifest.get("org_alias", "")),
            org_shape=scenario_manifest.get("org_shape", ""),
            effective_flags=effective_flags if isinstance(effective_flags, dict) else {},
            sf_alias=scenario_manifest.get("sf_alias") or None,
        )
