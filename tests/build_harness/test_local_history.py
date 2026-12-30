"""Read-only local history projections for Recent builds."""
import json
from pathlib import Path

import pytest

from scripts.build_harness.tui import local_history


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")


def test_cli_matrix_keeps_scenarios_distinct_and_ignores_raw_logs(tmp_path):
    run = tmp_path / ".harness/runs/example"
    write(run / "run_manifest.json", {"run_id": run.name, "started_at": "2026-01-02T00:00:00Z",
                                      "prepare_steps_signature": [{"step_number": 2}, {"step_number": 5}]})
    write(run / "run_summary.json", {
        "status": "failed", "finished_at": "2026-01-02T00:01:00Z",
        "scenario_results": [
            {"scenario_id": "first", "status": "success", "org_alias": "demo", "org_deleted": True},
            {"scenario_id": "second", "status": "failed", "failed_target": "deploy", "failure_phase": "prepare_step",
             "failed_step": 5, "failure_signature": "private-test-value"},
        ],
    })
    for scenario in ("first", "second"):
        folder = run / "scenarios" / scenario
        write(folder / "scenario_manifest.json", {"org_shape": "ent", "scenario_id": scenario})
        write(folder / "checkpoint.json", {"last_successful_step": 2, "last_successful_target": "flow:setup"})
    write(folder / "step_results.jsonl", {"step_number": 5, "target_name": "deploy", "status": "failed",
                                          "duration_seconds": 2, "tail": ["private-test-value"]})
    rows = local_history.statuses(tmp_path)
    assert len(rows) == 2 and len({r["job_dir"] for r in rows}) == 2
    first, second = sorted(rows, key=lambda r: r["scenario_id"])
    assert first["source"] == "local-cli" and first["status"] == "passed"
    assert first["host_alias"] == "rlm-base__demo" and first["org_deleted"] is True
    assert first["steps"] == first["planned_steps"] == 2
    assert second["steps"] == 1 and second["last_step"] == 5
    assert second["phase"] == "prepare_step" and second["status"] == "failed"
    assert not second["actions"] and second["elapsed_seconds"] is None
    events = local_history.timeline(second, tmp_path)
    assert [e["task"] for e in events] == ["deploy"]
    assert "private-test-value" not in json.dumps([rows, events])


def test_tui_summary_and_sanitized_step_history(tmp_path, monkeypatch):
    folder = tmp_path / ".harness/tui-runs/tui-example"
    write(folder / "run_manifest.json", {"config": {"org_alias": "demo", "org_shape": "dev"}})
    write(folder / "run_summary.json", {"status": "cancelled", "progress": {
        "completed_steps": 2, "total_steps": 4, "elapsed_seconds": 45.5},
        "terminal_event_payload": {"message": "private-test-value"}})
    path = folder / "events.jsonl"
    path.write_text("\n".join(json.dumps(item) for item in [
        {"kind": "command_output", "payload": {"line": "private-test-value", "step_number": 8}},
        {"kind": "step_started", "payload": {"step_number": 1}},
        {"kind": "step_succeeded", "timestamp": "2026-01-01T00:00:00Z",
         "payload": {"step_number": 1, "target_name": "foo", "duration_seconds": 3.2}},
        {"kind": "step_skipped", "payload": {"step_number": 2, "target_name": "bar"}},
        {"kind": "step_failed", "payload": {"step_number": 3, "target_name": "[red]private-test-value"}},
    ]) + "\n{partial")
    with monkeypatch.context() as patch:
        original_open = Path.open

        def guarded_open(self, *args, **kwargs):
            assert self != path, "Recent builds should only open logs on demand"
            return original_open(self, *args, **kwargs)
        patch.setattr(Path, "open", guarded_open)
        row, = local_history.statuses(tmp_path)
    assert row["source"] == "local-tui" and row["status"] == "cancelled"
    assert row["org_alias"] == "demo" and row["org_shape"] == "dev"
    assert row["elapsed_seconds"] == 45.5 and row["steps"] == 2 and row["planned_steps"] == 4
    assert row["events_path"] == str(path) and row["summary_path"] == str(folder / "run_summary.json")
    events = local_history.timeline(row, tmp_path)
    assert [event["status"] for event in events] == ["success", "skipped", "failed"]
    assert events[0]["elapsed_seconds"] == 3.2
    assert "private-test-value" not in json.dumps([row, events])


def test_status_reads_only_the_requested_local_run(tmp_path, monkeypatch):
    folder = tmp_path / ".harness/tui-runs/tui-target"
    write(folder / "run_manifest.json", {"run_id": "tui-target", "config": {"org_alias": "demo"}})
    write(folder / "run_summary.json", {"status": "success", "progress": {"completed_steps": 2}})
    monkeypatch.setattr(local_history, "statuses", lambda *_args: pytest.fail("full history scan"))

    row = local_history.status("tui-target", root=tmp_path, source="local-tui")
    assert row is not None and row["status"] == "passed" and row["org_alias"] == "demo"


def test_unchanged_status_history_uses_cached_projection(tmp_path, monkeypatch):
    folder = tmp_path / ".harness/tui-runs/tui-cache"
    write(folder / "run_manifest.json", {"run_id": "tui-cache", "config": {"org_alias": "demo"}})
    write(folder / "run_summary.json", {"status": "success", "progress": {"completed_steps": 2}})
    first = local_history.statuses(tmp_path)
    monkeypatch.setattr(local_history, "_metadata", lambda *_args: pytest.fail("unchanged JSON reread"))

    second = local_history.statuses(tmp_path)
    assert second[0]["status"] == first[0]["status"]
    assert second[0]["age_seconds"] >= first[0]["age_seconds"]


@pytest.mark.parametrize("state, expected", [("timeout", "failed"), ("paused", "paused"),
                                              ("resume_blocked", "resume_blocked"), ("nonsense", "incomplete")])
def test_old_summaries_and_incomplete_runs(tmp_path, state, expected):
    run = tmp_path / ".harness/runs/job"
    write(run / "scenarios/demo/checkpoint.json", {"org_alias": "trial", "org_shape": "dev"})
    write(run / "run_summary.json", {"scenario_results": [{"scenario_id": "demo", "status": state}]})
    tui = tmp_path / ".harness/tui-runs"
    (tui / "tui-workspace-123").mkdir(parents=True)
    write(tui / "tui-example/run_manifest.json", {"started_at": "2026-01-01T00:00:00Z"})
    (tui / "tui-example/run_summary.json").write_text("{pending")
    assert {r["source"]: r["status"] for r in local_history.statuses(tmp_path)} == {
        "local-cli": expected, "local-tui": "incomplete"}


def test_rejects_links_and_untrusted_artifact_paths(tmp_path):
    folder = tmp_path / ".harness/tui-runs/tui-example"
    external = tmp_path / "external"
    write(external / "run_summary.json", {"status": "success"})
    write(external / "events.jsonl", {"kind": "step_succeeded", "payload": {"step_number": 1}})
    write(folder / "run_manifest.json", {"config": {"org_alias": "demo"}})
    (folder / "run_summary.json").symlink_to(external / "run_summary.json")
    (folder / "events.jsonl").symlink_to(external / "events.jsonl")
    (folder.parent / "linked").symlink_to(external, target_is_directory=True)
    row, = local_history.statuses(tmp_path)
    assert row["status"] == "incomplete" and not row["summary_path"] and not row["events_path"]
    assert local_history.timeline({**row, "events_path": str(external / "events.jsonl")}, tmp_path) == []
    assert local_history.timeline({**row, "run_id": "../../external", "job_dir": str(external)}, tmp_path) == []
    assert local_history.timeline({**row, "run_id": "linked", "job_dir": str(folder.parent / "linked")}, tmp_path) == []


def test_resume_replaces_stale_summary(tmp_path):
    run = tmp_path / ".harness/runs/demo"
    write(run / "run_summary.json", {"finished_at": "2026-01-01T00:00:00Z",
                                     "scenario_results": [{"scenario_id": "one", "status": "failed"}]})
    write(run / "scenarios/one/scenario_manifest.json", {"mode": "resume", "started_at": "2026-01-01T01:00:00Z"})
    row, = local_history.statuses(tmp_path)
    assert row["status"] == "incomplete" and row["summary_path"] is None
