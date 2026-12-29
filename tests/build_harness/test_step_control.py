from __future__ import annotations

import json

import pytest

from scripts.build_harness.harness.step_control import (
    attempt_number, read_stop_request, resolve_stop_target, should_pause, validate_stop_after_step,
)


def test_stop_target_accepts_real_numbers_and_rejects_boolean_or_missing_step() -> None:
    assert validate_stop_after_step(12, {2, 12, 13}) == 12
    with pytest.raises(ValueError, match="integer"):
        validate_stop_after_step(True, {1})
    with pytest.raises(ValueError, match="not a top-level"):
        validate_stop_after_step(3, {2, 12, 13})
    with pytest.raises(ValueError, match="before the final"):
        validate_stop_after_step(13, {2, 12, 13})


def test_attempt_number_uses_worker_environment(monkeypatch) -> None:
    monkeypatch.setenv("RLM_BUILD_ATTEMPT", "3")
    assert attempt_number() == 3
    with pytest.raises(ValueError):
        attempt_number("03")


def test_matching_stop_request_and_pause_target(tmp_path) -> None:
    path = tmp_path / "stop-request.json"
    path.write_text(json.dumps({"run_id": "r1", "scenario_id": "s1", "attempt": 2, "after_step": "current"}))
    assert read_stop_request(path, run_id="r1", scenario_id="s1", attempt=2)["after_step"] == "current"
    assert read_stop_request(path, run_id="r1", scenario_id="s1", attempt=1) is None
    assert should_pause("current", 8)
    assert should_pause(8, 8)
    assert not should_pause(7, 8)


def test_resume_schedule_precedence_and_legacy_pause():
    steps = {2, 4, 6, 9}
    old_pause = {"paused": True, "consumed_stop_after_step": True}
    assert resolve_stop_target(6, steps, checkpoint=old_pause, resume_from=4) == 6
    assert resolve_stop_target(2, steps, checkpoint=old_pause, resume_from=4) is None
    saved = {"stop_after_step": 4}
    assert resolve_stop_target(6, steps, checkpoint=saved, resume_from=4) == 4
    assert resolve_stop_target(6, steps, checkpoint=saved, resume_from=4, clear=True) is None
    assert resolve_stop_target(6, steps, checkpoint={"stop_after_step": None}, resume_from=4) is None
    assert resolve_stop_target(2, steps, checkpoint=saved, resume_from=4, override=6) == 6
    with pytest.raises(ValueError, match="before the resume boundary"):
        resolve_stop_target(6, steps, checkpoint=saved, resume_from=4, override=2)
