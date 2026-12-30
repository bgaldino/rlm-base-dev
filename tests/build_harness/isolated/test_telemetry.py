import json
from pathlib import Path

import pytest

from scripts.build_harness.isolated.telemetry import Monitor, watch


RUN = "run-" + "a" * 32


def make_monitor(tmp_path: Path, emit=None):
    job = {"run_id": RUN, "scenario_id": "dev-r1"}
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    (source / "cumulusci.yml").write_text("tasks:\n  validate_setup:\n    class_path: example.ValidateSetup\n  valid_task:\n    class_path: example.Valid\n", encoding="utf-8")
    root = tmp_path / "work" / ".harness" / "runs" / RUN / "scenarios" / "dev-r1"
    root.mkdir(parents=True)
    return Monitor(tmp_path, job, emit or (lambda _: None)), root


def test_streams_only_allowlisted_task_names_and_resumes_without_duplicates(tmp_path):
    output = []
    monitor, root = make_monitor(tmp_path, output.append)
    log = root / "scenario.log"
    log.write_text("[time] COMMAND: cci task run validate_setup\npassword=secret-value\n"
                   "[time] COMMAND: cci task run suspicious_secret\n", encoding="utf-8")
    monitor.poll()
    monitor.poll()
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert [event["task"] for event in events if event["event"] == "task_started"] == ["validate_setup"]
    assert "secret-value" not in (tmp_path / "events.jsonl").read_text()
    assert output == ["Task started: validate_setup"]
    resumed = Monitor(tmp_path, {"run_id": RUN, "scenario_id": "dev-r1"}, output.append)
    resumed.poll()
    assert output == ["Task started: validate_setup"]


def test_partial_lines_and_metrics_are_recorded_safely(tmp_path):
    monitor, root = make_monitor(tmp_path)
    log = root / "scenario.log"
    log.write_bytes(b"Beginning task: valid")
    monitor.poll({"ram_mib": 12, "peak_mib": 18, "oom_kills": 0, "cpu_seconds": 2.5, "secret": "no"})
    assert not (tmp_path / "events.jsonl").exists()
    with log.open("ab") as stream:
        stream.write(b"_task\n")
    monitor.poll()
    assert json.loads((tmp_path / "events.jsonl").read_text())["task"] == "valid_task"
    metric = json.loads((tmp_path / "metrics.jsonl").read_text())
    assert metric["ram_mib"] == 12 and "secret" not in metric


def test_steps_status_and_summary_are_normalized(tmp_path):
    monitor, root = make_monitor(tmp_path)
    (root / "step_results.jsonl").write_text(
        json.dumps({"step_number": 1, "status": "success", "target_name": "safe_task", "duration_seconds": 2.3, "retries_used": 1}) + "\n"
        + json.dumps({"step_number": 2, "status": "failed", "target_name": "x; secret", "duration_seconds": 1, "retries_used": 0}) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "live.json").write_text(json.dumps({"status": "recoverable", "host_alias": "secret"}), encoding="utf-8")
    monitor.poll()
    summary = monitor.summary()
    assert summary["steps"] == 2 and summary["passed"] == 1 and summary["failed"] == 1
    assert summary["status"] == "recoverable" and summary["retries"] == 1 and summary["step_seconds"] == 3.3
    events = (tmp_path / "events.jsonl").read_text()
    assert "secret" not in events
    assert [event["status"] for event in map(json.loads, events.splitlines())
            if event.get("event") == "status"] == ["recoverable"]


def test_rejects_symlinked_artifacts(tmp_path):
    monitor, root = make_monitor(tmp_path)
    target = tmp_path / "outside.log"
    target.write_text("Beginning task: secret_task\n", encoding="utf-8")
    (root / "scenario.log").symlink_to(target)
    monitor.poll()
    assert not (tmp_path / "events.jsonl").exists()


def test_watch_reads_live_status_and_structured_steps(tmp_path, capsys):
    monitor, root = make_monitor(tmp_path)
    (tmp_path / "live.json").write_text(json.dumps({"status": "passed", "run_id": RUN, "scenario_id": "dev-r1"}), encoding="utf-8")
    (root / "step_results.jsonl").write_text(json.dumps({"step_number": 1, "status": "success", "target_name": "safe_task", "duration_seconds": 0.5}) + "\n", encoding="utf-8")
    watch([tmp_path], follow=False, steps=True)
    text = capsys.readouterr().out
    assert "passed" in text and "safe_task" in text and "1/1 passed" in text


def test_rejects_invalid_job_identifiers(tmp_path):
    with pytest.raises(ValueError):
        Monitor(tmp_path, {"run_id": "../secret", "scenario_id": "dev-r1"}, lambda _: None)


def test_event_replay_does_not_emit_raw_log_or_unrecognized_fields(tmp_path, capsys):
    from scripts.build_harness.isolated.telemetry import logs

    monitor, root = make_monitor(tmp_path)
    (tmp_path / "job.json").write_text(json.dumps(monitor.job))
    (root / "scenario.log").write_text("Beginning task: valid_task\nforce://secret\n")
    monitor.poll()
    with monitor.events_path.open("a") as out:
        out.write(json.dumps({"event": "task_started", "time": "2026-01-01T00:00:00Z",
                              "task": "sensitive", "message": "private"}) + "\n")
    logs([tmp_path], follow=False)
    text = capsys.readouterr().out
    assert "valid_task" in text
    assert not any(k in text for k in ("secret", "sensitive", "private"))


def test_watch_and_logs_use_phase_only_instead_of_launcher_summary(tmp_path, monkeypatch, capsys):
    from scripts.build_harness.isolated import launcher, telemetry

    job_dir = tmp_path / RUN
    job_dir.mkdir(mode=0o700)
    monitor = Monitor(job_dir, {"run_id": RUN, "scenario_id": "dev-r1"}, lambda _: None)
    root = monitor.scenario_dir
    root.mkdir(parents=True)
    job = {**monitor.job, "sf_alias": "rlm__demo", "org_shape": "dev"}
    (job_dir / "job.json").write_text(json.dumps(job))
    (job_dir / "live.json").write_text(json.dumps({"run_id": RUN, "host_alias": "rlm__demo",
                                                     "status": "running", "dispatched": True}))
    (monitor.events_path).write_text(json.dumps({"event": "status", "status": "running",
                                                  "time": "2026-01-01T00:00:00Z"}) + "\n")
    calls = []
    original_phase = launcher.phase
    monkeypatch.setattr(launcher, "phase", lambda directory, **kwargs: calls.append(directory) or
                        original_phase(directory, **kwargs))
    monkeypatch.setattr(launcher, "status", lambda *_: pytest.fail("heavy status must not be called"))
    summaries = []
    original_summary = Monitor.summary
    monkeypatch.setattr(Monitor, "summary", lambda self: summaries.append(self.directory) or
                        original_summary(self))

    watch([job_dir], follow=False, steps=False)
    assert calls == [job_dir]
    assert summaries == [job_dir]
    capsys.readouterr()
    calls.clear()
    summaries.clear()
    telemetry.logs([job_dir], follow=False)

    assert calls == [job_dir]
    assert summaries == []


def test_summary_counts_last_result_per_step_across_resume(tmp_path):
    monitor, root = make_monitor(tmp_path)
    (root / "step_results.jsonl").write_text("".join(
        json.dumps({"step_number": 2, "status": status, "duration_seconds": 2.5}) + "\n"
        for status in ["failed", "success"]))
    result = monitor.summary()
    assert result["steps"] == result["passed"] == 1
    assert result["failed"] == 0 and result["step_seconds"] == 5


def test_drain_detached_log_backlog_in_bounded_chunks(tmp_path, monkeypatch):
    from scripts.build_harness.isolated import telemetry

    monkeypatch.setattr(telemetry, "_MAX_READ", 32)
    output = []
    monitor, root = make_monitor(tmp_path, output.append)
    (root / "scenario.log").write_text("Running task: valid_task\n" * 10)
    monitor.poll({"ram_mib": 10})
    assert len(output) == 1
    monitor.drain()
    assert len(output) == 10
    assert json.loads(monitor.metrics_path.read_text())["activity"] == "valid_task"
    assert not any("Running task:" in line for line in output)


def test_poll_handles_untrusted_rows_and_unusual_yaml_indentation(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "cumulusci.yml").write_text("tasks:\n    my_custom_task: {}\n")
    monitor = Monitor(tmp_path, dict(run_id="run-" + "a"*32, scenario_id="demo"), lambda _: None)
    monitor.scenario_dir.mkdir(parents=True)
    monitor.log_path.write_text("Beginning task: my_custom_task\n")
    monitor.steps_path.write_text(
        'null\n[]\n{"status":[],"step_number":2}\n{"status":"failed","step_number":true}\n'
        '{"status":"success","step_number":3}\n{"status":"failed",'
    )
    monitor.poll()
    first = monitor.summary()
    assert first["steps"] == 1 and first["last_activity"] == "my_custom_task"
    with monitor.steps_path.open("a") as out:
        out.write('"step_number":4}\n')
    monitor.poll()
    assert monitor.summary()["steps"] == 2
    assert monitor.events_path.read_text().count("step_result") == 2


def test_monitor_with_missing_source_and_malformed_state(tmp_path):
    monitor, root = make_monitor(tmp_path)
    (tmp_path / "source/cumulusci.yml").rename(tmp_path / "work/cumulusci.yml")
    monitor.state_path.write_text("[]")
    (tmp_path / "live.json").write_text("[]")
    (root / "scenario.log").write_text("Running task: valid_task\n")
    output = []
    Monitor(tmp_path, monitor.job, output.append).poll()
    assert output == []
