"""Read bounded, structured task evidence without consulting private console logs."""
from __future__ import annotations

from datetime import datetime
import json
from functools import lru_cache

from scripts.build_harness.harness.config import load_cci
from scripts.build_harness.harness.task_events import declared_names

from .fsutil import regular
from .spec import validate_released_inputs

_OUTCOMES = {
    "task_started": {"running"},
    "task_result": {"success", "failed", "unknown"},
    "task_decision": {"skipped"},
    "task_interval": {"observed"},
}


@lru_cache(maxsize=32)
def _names(config, size, modified):
    """Read names from the immutable source only, never the worker's scratch files."""
    return declared_names(load_cci(config))


def known_task_names(directory, state):
    if state.get("source_released"):
        job = validate_released_inputs(directory, state)
        return set(job["build_inputs"]["names"])
    config = directory / "source/cumulusci.yml"
    if not regular(config) or not config.is_file():
        return set()
    stat = config.stat()
    return _names(config, stat.st_size, stat.st_mtime_ns)


def _read(row, monitor, names):
    """Revalidate worker data and select only fields the display needs."""
    if not isinstance(row, dict) or type(row.get("schema_version")) is not int or row["schema_version"] != 1:
        return None
    if row.get("run_id") != monitor.run_id or row.get("scenario_id") != monitor.scenario_id:
        return None
    if any(type(row.get(key)) is not int or not 0 <= row[key] < 10**9
           for key in ("sequence", "attempt", "step", "invocation", "retry")):
        return None
    if (not isinstance(row.get("event"), str) or not isinstance(row.get("status"), str)
            or row["status"] not in _OUTCOMES.get(row["event"], ())
            or row.get("source") not in ("harness", "cci_log")):
        return None
    if row["source"] == "cci_log" and row["status"] == "success":
        return None
    if row["event"] == "task_interval" and (row["source"] != "cci_log" or row.get("elapsed_seconds") is None):
        return None
    if not all(isinstance(row.get(key), str) and row[key] in names for key in ("task", "flow")):
        return None
    try:
        instant = datetime.fromisoformat(row["time"])
    except (KeyError, TypeError, ValueError):
        return None
    if instant.tzinfo is None:
        return None
    duration = row.get("elapsed_seconds")
    if duration is not None and (type(duration) not in (int, float) or not 0 <= duration < 10**9):
        return None
    reason = row.get("reason")
    if reason not in ("condition_false", "explicit_skip", "task_exception", "no_result"):
        reason = None
    return dict(time=instant.isoformat(), reason=reason, retry=row["retry"], attempt=row["attempt"], step=row["step"],
                flow=row["flow"], task=row["task"], invocation=row["invocation"],
                status=row["status"], source=row["source"], elapsed_seconds=duration)


def read_timeline(monitor, state):
    """Fold start and end events per invocation. Missing outcomes stay unknown."""
    path = monitor.scenario_dir / "task-events.jsonl"
    if not regular(path) or not path.is_file():
        return []
    names = known_task_names(monitor.directory, state)
    rows = {}
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if len(line) > 4096 or not line.endswith("\n"):
                continue
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                continue
            row = _read(event, monitor, names)
            if not row:
                continue
            key = tuple(row[k] for k in ("attempt", "step", "flow", "task", "retry", "invocation"))
            previous = rows.get(key)
            if previous and previous["status"] not in {"running", "unknown"}:
                continue
            rows[key] = row
    for row in rows.values():
        if row["status"] == "running" and (
                state.get("status") != "running" or row["attempt"] != state.get("attempt")):
            row["status"] = "unknown"
    return list(rows.values())
