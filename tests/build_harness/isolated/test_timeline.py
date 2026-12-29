"""Round trip the harness task writer through the CLI and the dashboard reader."""
import json
from pathlib import Path

import pytest

from scripts.build_harness.harness.config import Step, load_cci
from scripts.build_harness.harness.task_events import TaskEvents
from scripts.build_harness.isolated import launcher
from scripts.build_harness.isolated.__main__ import main


@pytest.fixture
def job(tmp_path: Path):
    directory = tmp_path / ("run-" + "d" * 32)
    directory.mkdir(mode=0o700)
    job = dict(run_id=directory.name, scenario_id="enterprise", sf_alias="demo", planned_steps=37)
    state = dict(run_id=directory.name, host_alias="demo", attempt=2, status="failed", reason="harness",
                 host_verified=True, exit_code=1)
    (directory / "job.json").write_text(json.dumps(job))
    (directory / "live.json").write_text(json.dumps(state))
    config = directory / "source/cumulusci.yml"
    config.parent.mkdir()
    config.write_text("""flows:
  prepare_rlm_org:
    steps:
      13: {flow: prepare_billing}
      22: {flow: prepare_prm}
  prepare_billing:
    steps:
      1: {task: deploy_post_billing_portal}
      2: {task: publish_community}
  prepare_prm:
    steps:
      1: {task: deploy_post_prm}
      2: {task: publish_community}
""")
    scenario = directory / "work/.harness/runs" / directory.name / "scenarios/enterprise"
    scenario.mkdir(parents=True)
    (scenario / "checkpoint.json").write_text('{"resume_from_step": 22}')
    return directory, scenario / "task-events.jsonl", load_cci(config)


def test_round_trip_repeated_task_attempt_and_failure(job, capsys):
    directory, path, config = job
    assert launcher.timeline(directory) == []
    for attempt in (1, 2):
        writer = TaskEvents(path, directory.name, "enterprise", attempt, config)
        writer.begin(Step(13, "flow", "prepare_billing", None), 0)
        writer.observe("Skipping task deploy_post_billing_portal (skipped unless")
        writer.observe("Running task: publish_community")
        writer.finish(0)
        writer.begin(Step(22, "flow", "prepare_prm", None), 0)
        writer.observe("Running task: deploy_post_prm")
        writer.observe("Exception in task deploy_post_prm")
        writer.finish(1)
    rows = launcher.timeline(directory)
    assert [r["status"] for r in rows] == ["skipped", "observed", "failed"] * 2
    assert [r["attempt"] for r in rows] == [1] * 3 + [2] * 3
    assert main(["timeline", str(directory), "--attempt", "2", "--step", "13", "--task", "publish_community"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"run_id": directory.name, "has_evidence": True, "tasks": [rows[4]]}
    ]
    result = launcher.status(directory)
    assert result["failed_task"] == "deploy_post_prm"
    assert result["host_verified"] and not result["verified"]
    assert "prerequisites" in result["next_action"]
    assert result["active_seconds"] is None


def test_unsanitized_stale_and_partial_events_never_reach_details(job):
    directory, path, config = job
    writer = TaskEvents(path, directory.name, "enterprise", 1, config)
    writer.begin(Step(13, "flow", "prepare_billing", None), 0)
    writer.observe("Running task: publish_community")
    first = json.loads(path.read_text())
    secret = "private_value"
    invalid = [{"task": secret}, {"attempt": True}, {"elapsed_seconds": secret},
               {"flow": secret}, {"run_id": secret}, {"scenario_id": secret},
               {"source": secret}, {"status": secret}, {"time": secret}, {"event": secret},
               {"schema_version": 2}, {"event": "task_result", "status": "success"}]
    with path.open("a") as stream:
        for index, change in enumerate(invalid, 2):
            stream.write(json.dumps({**first, "invocation": index, **change}) + "\n")
        stream.write(json.dumps({**first, "reason": secret, "options": secret}) + "\n")
        stream.write(json.dumps({**first, "invocation": 99}))
    rows = launcher.timeline(directory)
    assert len(rows) == 1 and rows[0]["status"] == "unknown"
    assert secret not in json.dumps(rows)
    renamed = path.rename(path.with_suffix(".old"))
    path.symlink_to(renamed)
    assert launcher.timeline(directory) == []
