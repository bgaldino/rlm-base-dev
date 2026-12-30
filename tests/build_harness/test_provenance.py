"""Provenance comes from the recorded attempt, even after cleanup or a later deploy."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.build_harness.harness.io import append_jsonl, load_json, write_json
from scripts.build_harness.harness.provenance import write_all_build_provenance

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "build_stamp"


def _report(run_dir):
    with patch("subprocess.run", side_effect=AssertionError("report must be offline")):
        write_all_build_provenance(run_dir, {"scenario_results": [{"scenario_id": "s"}]})
    return load_json(run_dir / "scenarios/s/build_provenance.json")


@pytest.mark.parametrize("verdict", ["match", "mismatch", "unverified"])
def test_preserve_the_task_verdict_and_raw_evidence_on_regeneration(tmp_path, verdict):
    scenario = tmp_path / "scenarios/s"
    scenario.mkdir(parents=True)
    write_json(scenario / "scenario_manifest.json", {
        "org_alias": "example", "effective_flags": {"billing": False, "api-key": "secret"},
    })
    latest = load_json(FIXTURES / "v2_row.json")
    name = "B20261119023015_abc1234d"
    history = dict(latest, DeveloperName=name)
    if verdict == "mismatch":
        latest["RLM_Commit__c"] = None  # The task's verdict is copied, never recomputed from the rows.
    if verdict == "unverified":
        latest = history = None
    receipt = {"intended": load_json(FIXTURES / "v2_payload.json"), "records": [name, "Latest"],
               "org": latest, "history": history, "read_back": verdict,
               "diffs": [] if verdict == "match" else ["test failure"]}
    events = scenario / "step_results.jsonl"
    append_jsonl(events, {"phase": "prepare_step", "target_name": "stamp_git_commit",
                          "recorded_at": "first", "status": "success", "stamp_receipt": receipt})
    first = _report(tmp_path)
    stamp = first["stamp_git_commit"]
    assert stamp["attempted"] and stamp["event_status"] == "success"
    for key, value in receipt.items():
        assert stamp[key] == value
    assert first["effective_flags"] == {"billing": False}
    assert "secret" not in json.dumps(first)
    append_jsonl(events, {"phase": "cleanup", "target_name": "scratch_delete"})
    assert _report(tmp_path)["stamp_git_commit"] == stamp

    # A later attempt failed before the task ran. Neither a stale file nor the previous
    # receipt, successful log line or saved report belongs to this attempt.
    write_json(scenario / "build_stamp.json", receipt["intended"])
    append_jsonl(events, {"phase": "prepare_step", "target_name": "stamp_git_commit",
                          "recorded_at": "second", "status": "failed",
                          "tail": ["RLM_BUILD_STAMP " + json.dumps(receipt)]})
    new = _report(tmp_path)["stamp_git_commit"]
    assert new["recorded_at"] == "second" and new["read_back"] == "unverified"
    assert new["intended"] is new["org"] is new["history"] is None


def test_snapshot_has_no_full_build_attempt(tmp_path):
    scenario = tmp_path / "scenarios/s"
    scenario.mkdir(parents=True)
    append_jsonl(scenario / "step_results.jsonl",
                 {"phase": "prepare_step", "target_name": "stamp_snapshot_org"})
    stamp = _report(tmp_path)["stamp_git_commit"]
    assert not stamp["attempted"] and stamp["read_back"] == "not_attempted"


def test_an_attempt_with_no_result_event_replaces_the_old_match(tmp_path):
    scenario = tmp_path / "scenarios/s"
    scenario.mkdir(parents=True)
    events = scenario / "step_results.jsonl"
    receipt = {"intended": {"x": 1}, "records": ["Latest"], "read_back": "match", "diffs": []}
    append_jsonl(events, {"phase": "stamp_attempt", "target_name": "stamp_git_commit"})
    append_jsonl(events, {"phase": "prepare_step", "target_name": "stamp_git_commit",
                          "recorded_at": "first", "status": "success", "stamp_receipt": receipt})
    assert _report(tmp_path)["stamp_git_commit"]["read_back"] == "match"
    # A new attempt began and has no result: the old match cannot stand in for it.
    append_jsonl(events, {"phase": "stamp_attempt", "target_name": "stamp_git_commit"})
    stamp = _report(tmp_path)["stamp_git_commit"]
    assert stamp["interrupted_attempt"] is True and stamp["read_back"] == "unverified"
    assert stamp["intended"] is None
    # Its result event ends the interruption; leftover files never matter.
    write_json(scenario / "build_stamp_old.json", {})
    append_jsonl(events, {"phase": "prepare_step", "target_name": "stamp_git_commit",
                          "recorded_at": "second", "status": "success",
                          "stamp_receipt": dict(receipt, read_back="mismatch", diffs=["d"])})
    stamp = _report(tmp_path)["stamp_git_commit"]
    assert stamp["interrupted_attempt"] is False and stamp["read_back"] == "mismatch"


def test_a_step_its_when_skipped_is_not_an_attempt(tmp_path):
    scenario = tmp_path / "scenarios/s"
    scenario.mkdir(parents=True)
    append_jsonl(scenario / "step_results.jsonl",
                 {"phase": "prepare_step", "target_name": "stamp_git_commit", "status": "skipped"})
    stamp = _report(tmp_path)["stamp_git_commit"]
    assert not stamp["attempted"] and stamp["event_status"] == "skipped"
    assert stamp["read_back"] == "not_attempted"
