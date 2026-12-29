"""Shared stop request and checkpoint helpers for cooperative step-boundary pauses."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from scripts.build_harness.harness.io import load_json

STOP_REQUEST_FILENAME = "stop-request.json"


def attempt_number(value: Optional[Any] = None) -> int:
    """Return a non-negative attempt number, defaulting from the worker environment."""
    raw = os.environ.get("RLM_BUILD_ATTEMPT", "0") if value is None else value
    if isinstance(raw, bool):
        raise ValueError("RLM_BUILD_ATTEMPT must be an integer string")
    try:
        result = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("RLM_BUILD_ATTEMPT must be an integer string") from exc
    if result < 0 or str(result) != str(raw).strip():
        raise ValueError("RLM_BUILD_ATTEMPT must be a non-negative integer string")
    return result


def validate_stop_after_step(value: Any, step_numbers: set[int], *, allow_current: bool = False) -> Any:
    """Validate a configured numbered target or (for live requests) current/null."""
    if value is None and allow_current:
        return None
    if value == "current" and allow_current:
        return value
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("stop_after_step must be an integer step number")
    if value not in step_numbers:
        raise ValueError(f"stop_after_step {value} is not a top-level step number in this flow")
    if step_numbers and value == max(step_numbers):
        raise ValueError("stop_after_step must be before the final top-level step")
    return value


def read_stop_request(path: Path, *, run_id: str, scenario_id: str, attempt: int) -> Optional[Dict[str, Any]]:
    """Read a matching cooperative request; malformed or stale requests are ignored."""
    if not path.exists():
        return None
    try:
        request = load_json(path)
    except (OSError, ValueError):
        return None
    if not isinstance(request, dict):
        return None
    request_attempt = request.get("attempt")
    if (request.get("run_id") != run_id or request.get("scenario_id") != scenario_id
            or isinstance(request_attempt, bool) or not isinstance(request_attempt, int)
            or request_attempt != attempt or "after_step" not in request):
        return None
    after_step = request.get("after_step")
    if after_step is not None and after_step != "current" and (isinstance(after_step, bool) or not isinstance(after_step, int)):
        return None
    return request


def should_pause(target: Any, boundary_step: int) -> bool:
    return target == "current" or (isinstance(target, int) and not isinstance(target, bool) and target == boundary_step)
