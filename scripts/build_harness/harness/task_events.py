"""Per-scenario task observations. Never copy log text or option values into events."""

from __future__ import annotations

import json
import os
import re
import time
from functools import wraps
from pathlib import Path

from .config import Step
from .io import now_utc


_NAME = re.compile(r"[a-z][a-z0-9_]{0,79}")
EVENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
# Rich's CCI console may omit a repeated timestamp. Match execution lines only,
# never the list of scheduled tasks printed before the flow starts.
_PREFIX = r"^\s*(?:\[\d\d/\d\d/\d\d \d\d:\d\d:\d\d\]\s*)?"
_COLOR = re.compile(r"\x1b\[[0-9;]*m")
_LINE = re.compile(
    _PREFIX +
    r"(?:(Running task:|Skipping task:|Exception in task)\s+([a-z][a-z0-9_]{0,79}(?:\.[a-z][a-z0-9_]{0,79})*)\s*$"
    r"|Skipping task\s+([a-z][a-z0-9_]{0,79})\s+\(skipped(?: unless\b|\s*$))"
)
# Rich may wrap before a long name or before the conditional skip marker.
# Keep only a recognized prefix for one more line, never arbitrary log text.
_WRAPPED = re.compile(
    _PREFIX + r"(Running task:|Skipping task:|Exception in task|Skipping task(?: [a-z][a-z0-9_]{0,79})?)\s*$"
)


def _steps(cci: dict, flow: str):
    flows = cci.get("flows") or {}
    entry = flows.get(flow) if isinstance(flows, dict) else None
    steps = entry.get("steps") if isinstance(entry, dict) else None
    if isinstance(steps, dict):
        yield from (step for step in steps.values() if isinstance(step, dict))


def declared_names(cci: dict) -> set[str]:
    """Allow declared tasks, flows and built-ins referenced by the captured project."""
    names = set()
    for section in ("tasks", "flows"):
        declarations = cci.get(section) if isinstance(cci, dict) else None
        if not isinstance(declarations, dict):
            continue
        for name in declarations:
            if not isinstance(name, str) or not _NAME.fullmatch(name):
                continue
            names.add(name)
            if section == "flows":
                for step in _steps(cci, name):
                    for ref in (step.get("flow"), step.get("task")):
                        if isinstance(ref, str) and _NAME.fullmatch(ref):
                            names.add(ref)
    return names


def flow_tasks(cci: dict, flow: str) -> set[str]:
    """Include referenced built-in tasks even if they have no project-level definition."""
    seen, allowed = set(), set()
    pending = [flow]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        for step in _steps(cci, name):
            if isinstance(step.get("flow"), str):
                pending.append(step["flow"])
            if isinstance(step.get("task"), str) and _NAME.fullmatch(step["task"]):
                allowed.add(step["task"])
    return allowed


def _best_effort(method):
    """Stop observing after an instrumentation error, while preserving interrupts."""
    @wraps(method)
    def observe(self, *args, **kwargs):
        if self.disabled:
            return
        try:
            return method(self, *args, **kwargs)
        except Exception:
            self.disabled = True
    return observe


class TaskEvents:
    """One writer per scenario. A subprocess result verifies only its direct target."""

    def __init__(self, path: Path, run_id: str, scenario_id: str, attempt: int, cci: dict,
                 parent_flow: str = "prepare_rlm_org"):
        self.path = path
        self.cci = cci
        self.parent_flow = parent_flow
        self.identity = dict(schema_version=1, run_id=run_id, scenario_id=scenario_id, attempt=attempt)
        self.disabled = not (EVENT_ID.fullmatch(run_id) and EVENT_ID.fullmatch(scenario_id))
        self.allowed = set()
        self.sequence = 0
        self.partial = False
        self.active = None
        self.pending = None
        self.invocation = 0
        self.flow = parent_flow
        self.source = "harness"
        self.step = 0
        self.retry = 0
        self.started = 0.0
        if not self.disabled:
            self._restore()

    @_best_effort
    def _restore(self):
        # One scan per launch, never rescan scenario.log or replay old events.
        try:
            if self.path.is_symlink() or (self.path.exists() and not self.path.is_file()):
                self.disabled = True
                return
            with self.path.open("rb") as stream:
                for line in stream:
                    self.partial = not line.endswith(b"\n")
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and type(row.get("sequence")) is int:
                        self.sequence = max(self.sequence, row["sequence"])
        except FileNotFoundError:
            pass
        except OSError:
            self.disabled = True

    def _emit(self, event, task, status, **details):
        if self.disabled or not _NAME.fullmatch(task) or not _NAME.fullmatch(self.flow):
            return
        self.sequence += 1
        row = dict(self.identity, sequence=self.sequence, time=now_utc(), source=self.source,
                   step=self.step, flow=self.flow, task=task, invocation=self.invocation,
                   retry=self.retry, event=event, status=status, **details)
        # A cut-off JSON record cannot consume the first event of a resume.
        data = ("\n" if self.partial else "") + json.dumps(row, separators=(",", ":")) + "\n"
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
            self.partial = False
        except OSError:
            # Monitoring must never change a build's result or retry policy.
            self.disabled = True

    def _select(self, step: Step, retry: int):
        self.pending = None
        if not retry:
            self.invocation = 0
        self.step = step.step_number
        self.retry = retry
        self.source = "harness"
        self.flow = self.parent_flow
        self.allowed = set()

    @_best_effort
    def skip(self, step: Step):
        self._select(step, 0)
        self.invocation = 1
        self._emit("task_decision", step.target_name, "skipped", reason="condition_false")

    @_best_effort
    def begin(self, step: Step, retry: int):
        self._select(step, retry)
        if step.target_type == "flow":
            self.flow = step.target_name
            self.source = "cci_log"
            self.allowed = flow_tasks(self.cci, self.flow)
        else:
            self._start(step.target_name)

    def _start(self, name: str):
        self.invocation += 1
        self.active = name
        self.started = time.monotonic()
        self._emit("task_started", name, "running")

    @_best_effort
    def observe(self, line: str):
        if self.disabled or not self.allowed:
            return
        pending, self.pending = self.pending, None
        if not pending and "task" not in line:
            return
        if "\x1b" in line:
            line = _COLOR.sub("", line)
        match = _LINE.match(f"{pending} {line.lstrip()}") if pending else None
        if not match:
            match = _LINE.match(line)
        if not match:
            if wrapped := _WRAPPED.match(line):
                self.pending = wrapped.group(1)
            return
        marker, name, conditional = match.groups()
        name = name or conditional
        if marker == "Exception in task":
            # CCI reports the qualified flow path only for exceptions.
            name = name.rsplit(".", 1)[-1]
        if name not in self.allowed:
            return
        if marker == "Exception in task":
            if self.active == name:
                self._emit("task_result", name, "failed", reason="task_exception",
                           elapsed_seconds=round(time.monotonic() - self.started, 3))
                self.active = None
            return
        self.finish(None)
        if marker == "Running task:":
            self._start(name)
        else:
            self.invocation += 1
            self._emit("task_decision", name, "skipped",
                       reason="condition_false" if conditional else "explicit_skip")

    @_best_effort
    def finish(self, exit_code: int | None):
        self.pending = None
        if self.active is None:
            return
        if self.source == "harness" and exit_code is not None:
            self._emit("task_result", self.active, "success" if exit_code == 0 else "failed",
                       elapsed_seconds=round(time.monotonic() - self.started, 3))
        elif self.source == "cci_log":
            # Measure the interval between observations. A marker or parent
            # exit is not an authoritative result for this nested invocation.
            self._emit("task_interval", self.active, "observed",
                       elapsed_seconds=round(time.monotonic() - self.started, 3))
        else:
            self._emit("task_result", self.active, "unknown", reason="no_result")
        self.active = None
