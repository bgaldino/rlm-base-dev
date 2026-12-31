"""Lifecycle reporting remains local and independent of the worker and alias."""

from datetime import datetime, timezone
import json
import hashlib

import pytest

from scripts.build_harness.isolated import lifecycle, live, telemetry


@pytest.fixture
def jobdir(tmp_path):
    directory = tmp_path / ("run-" + "1" * 32)
    directory.mkdir(mode=0o700)
    return directory


def test_lease_boundaries_and_partial_history(jobdir, monkeypatch):
    ticks = iter([0, 1, 3, 10, 20, 25])
    monkeypatch.setattr(lifecycle.time, "monotonic", lambda: next(ticks))
    first = lifecycle.Timeline(jobdir, 1)
    for phase in ("admission", "queued", "build", "paused"):
        first.enter(phase)
    assert lifecycle.summary(jobdir, {})["active_seconds"] == 7
    path = jobdir / "lifecycle.jsonl"
    with path.open("ab") as stream:
        stream.write(b'{"phase":')
    second = lifecycle.Timeline(jobdir, 2)
    second.enter("resume")
    second.enter("failed", "scratch_handoff.private_token")
    summary = lifecycle.summary(jobdir, {})
    assert summary["phase"] == "failed"
    assert summary["phases"]["admission"] == 1
    assert summary["phases"]["queued"] == 2
    assert summary["active_seconds"] == 12
    assert summary["latest_attempt_seconds"] == 5
    assert summary["reason"] == "scratch_handoff.Exception"
    assert "private_token" not in path.read_text()
    assert path.stat().st_mode & 0o077 == 0


def test_heartbeat_does_not_claim_log_or_metric_progress(jobdir, monkeypatch):
    monitor = telemetry.Monitor(jobdir, dict(run_id=jobdir.name, scenario_id="small"), lambda _: None)
    monitor.scenario_dir.mkdir(parents=True)
    monitor.log_path.write_text("sensitive private log content")
    monitor.steps_path.write_text(json.dumps({"step_number": 12, "status": "success"}) + "\n")
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    monkeypatch.setattr(telemetry, "_utc", lambda: stamp.isoformat())
    monitor.poll({"ram_mib": 10})
    monkeypatch.setattr(telemetry, "_utc", lambda: datetime.fromtimestamp(stamp.timestamp() + 150, timezone.utc).isoformat())
    monkeypatch.setattr(lifecycle.time, "time", lambda: stamp.timestamp() + 150)
    monitor.poll()
    summary = lifecycle.summary(jobdir, {})
    assert summary["heartbeat_age_seconds"] == 0
    assert summary["metrics_age_seconds"] == summary["activity_age_seconds"] == 150
    assert summary["sample_status"] == "stale"
    assert lifecycle.summary(jobdir, {"metrics_unavailable": True})["sample_status"] == "unavailable"
    assert monitor.summary()["last_step"] == 12
    assert "sensitive" not in monitor.state_path.read_text()


def test_old_job_and_recovery_gap_are_not_invented(jobdir):
    old = lifecycle.summary(jobdir, {"reason": "private_value"})
    assert old["elapsed_seconds"] is None and old["reason"] is None
    assert old["sample_status"] == "unknown" and old["phase"] == "unknown"
    tracked = lifecycle.Timeline(jobdir, 1)
    tracked.enter("admission")
    tracked.enter("monitor")
    lifecycle.Timeline(jobdir, 1).enter("recover")
    summary = lifecycle.summary(jobdir, {})
    assert not summary["timing_complete"]
    assert "monitor" not in summary["phases"]


def test_symlink_is_never_followed(jobdir):
    sink = jobdir.parent / "untouched"
    sink.write_text("private")
    (jobdir / "lifecycle.jsonl").symlink_to(sink)
    lifecycle.Timeline(jobdir, 1).enter("build")
    assert sink.read_text() == "private"
    assert lifecycle.summary(jobdir, {})["phase"] == "unknown"


def test_failed_admission_records_no_sensitive_details(jobdir, monkeypatch):
    helper = jobdir / "source/scripts/build_harness/isolated/host_adoption.py"
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.touch()
    monkeypatch.setenv("HOME", str(jobdir.parent))
    (jobdir / "job.json").write_text("{}")
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live, "validate_job", lambda _: dict(run_id=jobdir.name, sf_alias="test"))
    def reject(_):
        raise ValueError("private_token")
    monkeypatch.setattr(live, "Docker", reject)
    with pytest.raises(ValueError, match="private_token"):
        live.coordinate([jobdir], action="run", context="test", image="test")
    assert lifecycle.summary(jobdir, {})["phase"] == "admission_failed"
    assert "private_token" not in (jobdir / "lifecycle.jsonl").read_text()
    assert not (jobdir / "live.json").exists()


@pytest.mark.parametrize("target,expected", [(1, None), (2, 2)])
def test_paused_resume_clears_only_consumed_target(jobdir, monkeypatch, target, expected):
    monkeypatch.setenv("HOME", str(jobdir.parent))
    job = dict(run_id=jobdir.name, sf_alias="demo", scenario_id="small", stop_after_step=1)
    state = dict(job_digest=hashlib.sha256(b"{}").hexdigest(), run_id=jobdir.name, host_alias="demo",
                 context="vm", status="paused", attempt=1, host_verified=True, exit_code=4,
                 owner="demo", dispatched=True, stop_after_step=target, stop_origin="command")
    (jobdir / "job.json").write_text("{}")
    (jobdir / "live.json").write_text(json.dumps(state))
    scenario = jobdir / "work/.harness/runs" / jobdir.name / "scenarios/small"
    scenario.mkdir(parents=True)
    (scenario / "checkpoint.json").write_text('{"paused":true,"resume_from_step":2,"consumed_stop_after_step":true}')
    hook = jobdir / "source/scripts/build_harness/harness/step_control.py"
    hook.parent.mkdir(parents=True)
    hook.touch()
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live, "validate_job", lambda _: job)
    monkeypatch.setattr(live, "step_names", lambda _: {1: "first", 2: "next", 3: "last"})
    monkeypatch.setattr(live, "Docker", lambda _: None)
    def execute(self, *args):
        return {"status": "passed", "stop": self.state["stop_after_step"], "origin": self.state["stop_origin"]}
    monkeypatch.setattr(live.Build, "execute", execute)
    result, = live.coordinate([jobdir], action="resume", context="vm")
    assert result == {"status": "passed", "stop": expected, "origin": "cleared" if expected is None else "command"}


@pytest.mark.parametrize("checkpoint", [{"failed_step": 8}, {"last_successful_step": 7}])
def test_failed_resume_rejects_stale_pause_before_dispatch(jobdir, monkeypatch, checkpoint):
    monkeypatch.setenv("HOME", str(jobdir.parent))
    job = dict(run_id=jobdir.name, sf_alias="demo", scenario_id="small")
    state = dict(job_digest=hashlib.sha256(b"{}").hexdigest(), run_id=jobdir.name, host_alias="demo",
                 context="vm", status="failed", attempt=1, host_verified=True, exit_code=10,
                 owner="demo", dispatched=True, stop_after_step=5, stop_origin="command")
    (jobdir / "job.json").write_text("{}")
    (jobdir / "live.json").write_text(json.dumps(state))
    scenario = jobdir / "work/.harness/runs" / jobdir.name / "scenarios/small"
    scenario.mkdir(parents=True)
    (scenario / "checkpoint.json").write_text(json.dumps(checkpoint))
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live, "validate_job", lambda _: job)
    monkeypatch.setattr(live, "Docker", lambda _: None)
    with pytest.raises(live.ResumeBlockedError, match="before the resume boundary"):
        live.coordinate([jobdir], action="resume", context="vm", stop_after_step=5)
    assert json.loads((jobdir / "live.json").read_text()) == state
    monkeypatch.setattr(live.Build, "execute", lambda self, *args: {"status": "passed", "args": args})
    result, = live.coordinate([jobdir], action="resume", context="vm")
    assert result["args"][1:3] == (None, True)


def test_superseded_attempts_are_counted_once_and_missing_splits_are_unknown(jobdir):
    monitor = telemetry.Monitor(jobdir, dict(run_id=jobdir.name, scenario_id="small"), lambda _: None)
    monitor.scenario_dir.mkdir(parents=True)
    rows = [
        dict(phase="org_create", step_number=0, duration_seconds=2),
        dict(phase="org_materialize", step_number=0, duration_seconds=8),
        dict(step_number=1, status="failed", duration_seconds=10, retries_used=1),
    ]
    monitor.steps_path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert monitor.summary()["retry_seconds"] is None
    rows.append(dict(step_number=1, status="success", duration_seconds=6, retries_used=1, retry_seconds=2))
    monitor.steps_path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    monitor.metrics_path.write_text(json.dumps({"ram_mib": "secret", "time": "secret", "peak_mib": 22}))
    summary = monitor.summary()
    assert summary["signup_seconds"] == 10
    assert summary["step_seconds"] == 16
    assert summary["retry_seconds"] == 12
    assert summary["metrics"] == {"peak_mib": 22}


def test_a_refused_retry_is_not_counted_as_retry_time(jobdir):
    monitor = telemetry.Monitor(jobdir, dict(run_id=jobdir.name, scenario_id="small"), lambda _: None)
    monitor.scenario_dir.mkdir(parents=True)
    rows = [
        dict(phase="prepare_step", step_number=2, status="failed", duration_seconds=7, retries_used=0,
             retry_seconds=0.0),
        dict(phase="org_binding", step_number=2, status="failed", duration_seconds=0.0, retries_used=0),
    ]
    monitor.steps_path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    summary = monitor.summary()
    assert summary["failed"] == 1 and summary["retries"] == 0
    assert summary["step_seconds"] == 7 and summary["retry_seconds"] == 0
