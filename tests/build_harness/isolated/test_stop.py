import json

import pytest

from scripts.build_harness.isolated.spec import prepare_job
from scripts.build_harness.isolated.stop import request_stop


@pytest.fixture(scope="module")
def project_steps():
    return {1: "validate_setup", 3: "final_task"}


def _job(checkout, tmp_path):
    directory = prepare_job(checkout, tmp_path / "jobs", scenario_id="small", dev_hub="hub")
    scenario = directory / "work/.harness/runs" / directory.name / "scenarios/small"
    scenario.mkdir(parents=True)
    (directory / "live.json").write_text(json.dumps({
        "run_id": directory.name, "status": "running", "attempt": 2, "context": "desktop",
    }))
    return directory, scenario


def test_dynamic_stop_is_attempt_scoped_and_atomic(checkout, tmp_path):
    directory, scenario = _job(checkout, tmp_path)
    result = request_stop(directory, context="desktop", after_step="current")
    assert result == {"run_id": directory.name, "attempt": 2, "status": "stop_requested", "after_step": "current"}
    assert json.loads((scenario / "stop-request.json").read_text()) == {
        "run_id": directory.name, "scenario_id": "small", "attempt": 2, "after_step": "current",
    }
    request_stop(directory, context="desktop", clear=True)
    assert json.loads((scenario / "stop-request.json").read_text())["after_step"] is None


def test_dynamic_stop_rejects_context_late_and_passed_step(checkout, tmp_path):
    directory, scenario = _job(checkout, tmp_path)
    with pytest.raises(ValueError, match="final"):
        request_stop(directory, after_step=3)
    with pytest.raises(ValueError, match="context"):
        request_stop(directory, context="other")
    with pytest.raises(ValueError, match="top-level"):
        request_stop(directory, after_step=2)
    (scenario / "step_results.jsonl").write_text(json.dumps({"step_number": 1, "status": "success"}) + "\n")
    with pytest.raises(ValueError, match="already passed"):
        request_stop(directory, after_step=1)
    (directory / "work/.harness/attempt-2.exit").write_text("0\n")
    with pytest.raises(ValueError, match="already exited"):
        request_stop(directory)


def test_dynamic_stop_uses_captured_runner_on_legacy_revision(checkout, tmp_path, git):
    hook = checkout / "scripts/build_harness/harness/step_control.py"
    hook.unlink()
    # Capture a new revision so the source digest covers the absent hook.
    git(checkout, "add", "-A")
    git(checkout, "commit", "-qm", "legacy")
    directory, _ = _job(checkout, tmp_path)
    assert not (directory / "source/scripts/build_harness/harness/step_control.py").exists()
    assert request_stop(directory)["status"] == "stop_requested"
    (directory / "runner/harness/step_control.py").unlink()
    with pytest.raises(ValueError, match="runner changed"):
        request_stop(directory)
