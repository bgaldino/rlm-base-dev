"""Write attempt-scoped cooperative stop requests for an isolated worker."""

from __future__ import annotations

import json
from pathlib import Path

from ..harness.step_control import STOP_REQUEST_FILENAME, validate_stop_after_step
from .fsutil import atomic_write_json, load_json, regular
from .spec import attempt_marker, step_names, supports_step_control, validate_job


def request_stop(directory: Path, *, after_step: int | str = "current", clear: bool = False,
                 context: str | None = None) -> dict:
    """Atomically request current/numeric boundary stop or clear the request.

    A request is accepted only while the exact isolated attempt is running.
    The harness performs the final race check at its next top-level boundary.
    """
    directory = Path(directory).resolve(strict=True)
    job = validate_job(directory)
    if not supports_step_control(directory, job):
        raise ValueError("Captured revision does not support cooperative boundary stops")
    if type(clear) is not bool or (clear and after_step != "current"):
        raise ValueError("Use either clear or one after-step value")
    if clear:
        target = None
    elif after_step == "current":
        target = "current"
    elif type(after_step) is int and after_step > 0:
        validate_stop_after_step(after_step, set(step_names(directory / "source")))
        target = after_step
    else:
        raise ValueError("after_step must be 'current' or a positive integer")
    state_path = directory / "live.json"
    if state_path.is_symlink() or not state_path.is_file():
        raise ValueError("No active isolated build")
    state = load_json(state_path) or {}
    attempt = state.get("attempt")
    if state.get("run_id") != job["run_id"] or state.get("status") != "running" or type(attempt) is not int:
        raise ValueError("Stop requests require a running isolated attempt")
    if context is not None and state.get("context") != context:
        raise ValueError("Docker context does not match this isolated job")
    exit_marker = attempt_marker(directory, attempt, "exit")
    if exit_marker.exists() or exit_marker.is_symlink():
        raise ValueError("Worker attempt has already exited")
    scenario_dir = directory / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    if scenario_dir.resolve() != scenario_dir or scenario_dir.is_symlink() or not scenario_dir.is_dir():
        raise ValueError("Harness scenario has not started")
    steps_path = scenario_dir / "step_results.jsonl"
    if target is not None and target != "current" and regular(steps_path) and steps_path.is_file():
        completed = []
        for line in steps_path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except (ValueError, TypeError):
                continue
            if isinstance(row, dict) and row.get("status") in ("success", "skipped") and type(row.get("step_number")) is int:
                completed.append(row["step_number"])
        if completed and target <= max(completed):
            raise ValueError(f"Step {target} has already passed")
    request = {"run_id": job["run_id"], "scenario_id": job["scenario_id"],
               "attempt": attempt, "after_step": target}
    atomic_write_json(scenario_dir / STOP_REQUEST_FILENAME, request)
    return {"run_id": job["run_id"], "attempt": attempt, "status": "stop_requested",
            "after_step": target}
