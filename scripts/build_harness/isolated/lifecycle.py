"""Safe coordinator phase history. Observations never control recovery or worker ownership."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .telemetry import _RUN, _load_json, _regular

_TERMINAL = {"passed", "failed", "paused", "recoverable", "cleanup_failed",
             "not_started", "cancelled", "admission_failed"}
_PHASES = _TERMINAL | {
    "admission", "queued", "checkout", "container_start", "hub_login", "harness_launch",
    "monitor", "signup", "build", "missing_launch_marker", "worker_connection",
    "signup_evidence", "scratch_identity", "scratch_handoff", "readiness", "feature_checks",
    "before_cleanup", "worker_cleanup", "post_cleanup_verification", "checkout_cleanup",
    "recover", "resume", "cleanup", "signup_queue", "scratch_adoption", "signup_reconciliation",
}
_ERRORS = {"DockerError", "SalesforceError", "TimeoutError", "RuntimeError", "ValueError",
           "OSError", "InterruptedError", "FileNotFoundError", "PermissionError", "Exception"}


def safe_reason(reason):
    """Do not expose CLI errors or exception names supplied by third-party code."""
    if not isinstance(reason, str):
        return None
    if reason in {"harness", "preflight", "scratch-signup-rejected", "admission_failed", "retained_worker"}:
        return reason
    phase, _, error = reason.partition(".")
    if phase in _PHASES:
        return phase + "." + (error if error in _ERRORS else "Exception")
    return None


def _timestamp(text):
    if isinstance(text, str):
        try:
            stamp = datetime.fromisoformat(text)
            if stamp.tzinfo is not None:
                return stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def _history(directory):
    path = directory / "lifecycle.jsonl"
    if not _regular(path) or not path.is_file():
        return
    try:
        with path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n") or len(line) > 2048:
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if (isinstance(row, dict) and row.get("schema_version") == 1
                        and row.get("run_id") == directory.name
                        and type(row.get("sequence")) is int and type(row.get("attempt")) is int
                        and isinstance(row.get("phase"), str) and row["phase"] in _PHASES
                        and _timestamp(row.get("time")) is not None):
                    yield row
    except OSError:
        return


class Timeline:
    """One writer per job lease. No raw Salesforce, CLI, metadata or log fields."""

    def __init__(self, directory, attempt):
        self.directory = directory
        self.attempt = attempt
        self.sequence = max((r["sequence"] for r in _history(directory)), default=0)
        self.phase = None
        self.started = None

    def enter(self, phase, reason=None):
        if phase == self.phase or phase not in _PHASES or not _RUN.fullmatch(self.directory.name):
            return
        now = time.monotonic()
        self.sequence += 1
        row = dict(schema_version=1, run_id=self.directory.name, attempt=self.attempt,
                   source="coordinator", event="phase", sequence=self.sequence, phase=phase,
                   time=datetime.now(timezone.utc).isoformat(), reason=safe_reason(reason))
        if self.started is not None:
            row.update(previous=self.phase, previous_seconds=round(max(0, now - self.started), 3))
        self.phase, self.started = phase, now
        path = self.directory / "lifecycle.jsonl"
        if not _regular(path):
            return
        try:
            # A failed observer must not interrupt a signup, handoff or worker cleanup.
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a+b") as stream:
                size = stream.seek(0, os.SEEK_END)
                if size:
                    stream.seek(-1, os.SEEK_END)
                    if stream.read(1) != b"\n":
                        stream.write(b"\n")
                stream.write(json.dumps(row, separators=(",", ":")).encode() + b"\n")
        except OSError:
            pass

    def close_pending(self):
        # Called before the job lease is released if admission raised.
        if self.phase == "admission":
            self.enter("admission_failed", "admission_failed")


def summary(directory: Path, state: dict, *, coordinator_active: bool = False) -> dict:
    """Report wall time and measured coordinator time. Detached gaps stay unassigned."""
    directory = Path(directory)
    now = time.time()
    pulse = _load_json(directory / ".telemetry_state.json") or {}
    if pulse.get("run_id") != directory.name:
        pulse = {}

    def age(key):
        then = _timestamp(pulse.get(key))
        return max(0, int(now - then)) if then is not None else None

    metric_age = age("sampled_at")
    unavailable = state.get("metrics_unavailable") is True
    sample_status = ("unavailable" if unavailable else "unknown" if metric_age is None
                     else "stale" if metric_age > 90 else "available")
    result = dict(phase="unknown", reason=safe_reason(state.get("reason")),
                  heartbeat_age_seconds=age("heartbeat_at"), metrics_age_seconds=metric_age,
                  activity_age_seconds=age("activity_at"), sample_status=sample_status,
                  sample_reason="counters_unavailable" if unavailable else None,
                  elapsed_seconds=None, active_seconds=None, paused_seconds=None,
                  latest_attempt_seconds=None, phases={}, timing_complete=False)
    rows = list(_history(directory))
    if not rows:
        return result
    last = rows[-1]
    phase = last["phase"]
    start = _timestamp(rows[0]["time"])
    finish = _timestamp(last["time"])
    complete = rows[0]["phase"] == "admission" and rows[0]["sequence"] == 1
    phases, attempts = Counter(), Counter()
    for before, after in zip(rows, rows[1:]):
        key = before["phase"]
        seconds = after.get("previous_seconds")
        if after["sequence"] != before["sequence"] + 1:
            complete = False
            continue
        if key == "paused":
            seconds = _timestamp(after["time"]) - _timestamp(before["time"])
        elif key in _TERMINAL or after.get("previous") != key:
            complete = False
            continue
        if type(seconds) not in (int, float) or not 0 <= seconds < 1e12:
            complete = False
            continue
        phases[key] += seconds
        if key not in {"admission", "queued", "paused"}:
            attempts[before["attempt"]] += seconds

    # While running, count only observed time. A crashed monitor cannot accrue
    # active time indefinitely. A deliberate pause continues until resume.
    if phase not in _TERMINAL or phase == "paused":
        pulse_at = _timestamp(pulse.get("heartbeat_at")) or finish
        # The coordinator holds the job lock while blocked in the Salesforce CLI.
        # Its last log heartbeat can predate a long template signup.
        waiting = coordinator_active and phase in {"signup_queue", "signup", "signup_reconciliation"}
        end = now if waiting or phase in {"paused", "queued"} else max(finish, min(now, pulse_at))
        seconds = max(0, end - finish)
        phases[phase] += seconds
        if phase not in {"admission", "queued", "paused"}:
            attempts[last["attempt"]] += seconds
        finish = now
    result.update(phase=phase, reason=result["reason"] or safe_reason(last.get("reason")),
                  elapsed_seconds=round(max(0, finish - start), 3),
                  active_seconds=round(sum(attempts.values()), 3),
                  paused_seconds=round(phases.get("paused", 0), 3),
                  latest_attempt_seconds=round(attempts[last["attempt"]], 3),
                  phases={k: round(v, 3) for k, v in phases.items()},
                  timing_complete=complete and finish >= start)
    return result
