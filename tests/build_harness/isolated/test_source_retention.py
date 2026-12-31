"""Successful isolated builds retain trusted verification inputs without a clone."""

import hashlib
import json
from unittest.mock import Mock

import pytest

from scripts.build_harness.isolated import completed, launcher, live, live_auth, spec
from tests.build_harness.isolated.test_spec import prepare


def _build(checkout, monkeypatch, *, include_local=False):
    if include_local:
        (checkout / "uncommitted.txt").write_text("private edits")
    directory = prepare(checkout, include_local=include_local)
    job = spec.validate_job(directory)
    state = dict(run_id=directory.name, owner="test", host_alias=job["sf_alias"],
                 host_verified=True, host_create=True, verified=True, dispatched=True,
                 status="verifying", context="test", source_commit=job["source"]["commit"],
                 identity={"org_id": "scratch"}, readiness={"index": "ready", "scratch": True},
                 job_digest=hashlib.sha256((directory / "job.json").read_bytes()).hexdigest(),
                 exit_code=0, attempt=1)
    monkeypatch.setenv("HOME", str(checkout.parent))
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live_auth.Salesforce, "verify", lambda *args: None)
    worker = Mock()
    build = live.Build(directory, job, worker, ["fake"], state, checkout.parent, None, 30)
    build.monitor = Mock()
    evidence = directory / "work/.harness/runs" / directory.name / "scenarios/small"
    evidence.mkdir(parents=True)
    (evidence / "scenario_manifest.json").write_text(json.dumps(job))
    (evidence / "step_results.jsonl").write_text(json.dumps(
        dict(step_number=1, target_name="validate_setup", status="success")) + "\n")
    event = dict(schema_version=1, run_id=directory.name, scenario_id="small", sequence=1,
                 attempt=1, step=1, invocation=1, retry=0, event="task_result", source="harness",
                 status="success", task="validate_setup", flow="prepare_rlm_org",
                 time="2026-01-01T00:00:00+00:00")
    (evidence / "task-events.jsonl").write_text(json.dumps(event) + "\n")
    return build, evidence


def test_verified_release_preserves_replay_timeline_and_verification(checkout, monkeypatch, capsys):
    from scripts.build_harness.isolated.telemetry import logs
    build, evidence = _build(checkout, monkeypatch)
    path = build.directory
    assert (path / "runner").exists()
    build.cleanup()
    assert not (path / "source").exists() and not (path / "runner").exists()
    assert (checkout / "cumulusci.yml").exists()
    assert launcher.status(path)["status"] == "passed"
    assert launcher.timeline(path)[0]["task"] == "validate_setup"
    events = [dict(event="task_started", task="validate_setup"),
              dict(event="step_result", step=1, target="validate_setup", status="success"),
              dict(event="task_started", task="untrusted_name")]
    (path / "events.jsonl").write_text("".join(
        json.dumps(dict(row, time="2026-01-01T00:00:00+00:00")) + "\n" for row in events))
    logs([path], follow=False)
    output = capsys.readouterr().out
    assert "started validate_setup" in output and "step 1 success validate_setup" in output
    assert "untrusted_name" not in output
    with (evidence / "step_results.jsonl").open("a") as log:
        log.write(json.dumps(dict(phase="stop_control", step_number=1, status="rejected",
                                  target_name="stop_request")) + "\n")
    assert completed.verify(path)["steps"] == 1
    for action in ("run", "cleanup"):
        result = live.coordinate([path], action=action, context="test", image="image")
        assert result[0]["status"] == "passed"
    with pytest.raises(ValueError):
        live.coordinate([path], action="resume", context="test", image="image")
    with pytest.raises(ValueError, match="Missing independent source"):
        spec.validate_job(path)
    (evidence / "step_results.jsonl").write_text(json.dumps(
        dict(step_number=1, target_name="another_task", status="success")))
    with pytest.raises(ValueError, match="step results"):
        completed.verify(path)


@pytest.mark.parametrize("name", ["scenario.json", "effective-flags.yml", "job.json"])
def test_compaction_preserves_input_checks(checkout, monkeypatch, name):
    build, _ = _build(checkout, monkeypatch)
    build.cleanup()
    path = build.directory / name
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError):
        completed.verify(build.directory)


@pytest.mark.parametrize("kind", ["edits", "failed", "changed"])
def test_retain_irreplaceable_or_unverified_inputs(checkout, monkeypatch, kind):
    build, _ = _build(checkout, monkeypatch, include_local=kind == "edits")
    if kind == "failed":
        build.state.update(verified=False, exit_code=10)
    if kind == "changed":
        (build.directory / "source/after_review.txt").write_text("inspect me")
    build.cleanup()
    assert (build.directory / "source").is_dir() and (build.directory / "runner").is_dir()
    if kind == "edits":
        assert (build.directory / "source/uncommitted.txt").read_text() == "private edits"
        assert completed.verify(build.directory)["status"] == "passed"


def test_partial_source_removal_does_not_invalidate_durable_receipts(checkout, monkeypatch):
    build, _ = _build(checkout, monkeypatch)
    original_remove = live.shutil.rmtree

    def fail_runner(path):
        if path == build.directory / "runner":
            raise PermissionError
        original_remove(path)

    fail_runner.avoids_symlink_attacks = True
    with monkeypatch.context() as patch:
        patch.setattr(live.shutil, "rmtree", fail_runner)
        build.cleanup()
    assert not (build.directory / "source").exists()
    assert (build.directory / "runner").is_dir()
    assert completed.verify(build.directory)["status"] == "passed"
    assert launcher.timeline(build.directory)[0]["task"] == "validate_setup"


def test_missing_disposal_receipt_cannot_authorize_replay(checkout, monkeypatch):
    build, _ = _build(checkout, monkeypatch)
    build.cleanup()
    live.write_state(build.directory, dict(build.state, disposed_at=None))
    with pytest.raises(ValueError, match="source release"):
        live.coordinate([build.directory], action="run", context="test", image="image")
