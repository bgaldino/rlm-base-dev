"""Write attempt-scoped cooperative stop requests for an isolated worker."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from scripts.build_harness.harness.step_control import STOP_REQUEST_FILENAME

from .spec import step_names, validate_job


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def request_stop(directory: Path, *, after_step: int | str = "current", clear: bool = False,
                 context: str | None = None) -> dict:
    """Atomically request current/numeric boundary stop or clear the request.

    A request is accepted only while the exact isolated attempt is running.
    The harness performs the final race check at its next top-level boundary.
    """
    directory = Path(directory).resolve(strict=True)
    job = validate_job(directory)
    hook = directory / "source/scripts/build_harness/harness/step_control.py"
    if not hook.is_file() or hook.is_symlink():
        raise ValueError("Captured revision does not support cooperative boundary stops")
    if type(clear) is not bool or (clear and after_step != "current"):
        raise ValueError("Use either clear or one after-step value")
    if clear:
        target = None
    elif after_step == "current":
        target = "current"
    elif type(after_step) is int and after_step > 0:
        if after_step not in step_names(directory / "source"):
            raise ValueError(f"Step {after_step} is not a top-level prepare_rlm_org step")
        target = after_step
    else:
        raise ValueError("after_step must be 'current' or a positive integer")
    state_path = directory / "live.json"
    if state_path.is_symlink() or not state_path.is_file():
        raise ValueError("No active isolated build")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    attempt = state.get("attempt")
    if state.get("run_id") != job["run_id"] or state.get("status") != "running" or type(attempt) is not int:
        raise ValueError("Stop requests require a running isolated attempt")
    if context is not None and state.get("context") != context:
        raise ValueError("Docker context does not match this isolated job")
    exit_marker = directory / "work/.harness" / f"attempt-{attempt}.exit"
    if exit_marker.exists() or exit_marker.is_symlink():
        raise ValueError("Worker attempt has already exited")
    scenario_dir = directory / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    if scenario_dir.resolve() != scenario_dir or scenario_dir.is_symlink() or not scenario_dir.is_dir():
        raise ValueError("Harness scenario has not started")
    steps_path = scenario_dir / "step_results.jsonl"
    if target is not None and target != "current" and steps_path.is_file():
        completed = []
        for line in steps_path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except (ValueError, TypeError):
                continue
            if row.get("status") in {"success", "skipped"} and type(row.get("step_number")) is int:
                completed.append(row["step_number"])
        if completed and target <= max(completed):
            raise ValueError(f"Step {target} has already passed")
    request = {"run_id": job["run_id"], "scenario_id": job["scenario_id"],
               "attempt": attempt, "after_step": target}
    _atomic_json(scenario_dir / STOP_REQUEST_FILENAME, request)
    return {"run_id": job["run_id"], "attempt": attempt, "status": "stop_requested",
            "after_step": target}
