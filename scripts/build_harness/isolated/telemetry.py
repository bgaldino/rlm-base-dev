"""Safe, local-only telemetry for isolated harness jobs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Callable, Any

_RUN = re.compile(r"^run-[0-9a-f]{32}$")
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_SCENARIO = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
_TASK_PATTERNS = (
    re.compile(r"(?:Beginning|Running) task:\s*([a-z][a-z0-9_]{0,79})\b"),
    re.compile(r"COMMAND:\s*cci\s+task\s+run\s+([a-z][a-z0-9_]{0,79})\b"),
    re.compile(r"COMMAND:\s*cci\s+flow\s+run\s+([a-z][a-z0-9_]{0,79})\b"),
)
_STATUSES = {"queued", "starting", "running", "verifying", "recoverable", "failed", "paused", "passed", "cleanup_failed"}
_MAX_READ = 256 * 1024


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _regular(path: Path) -> bool:
    """Require every existing component to be a non-symlink; never follow links."""
    try:
        absolute = path.absolute()
        current = Path(absolute.anchor)
        for part in absolute.parts[1:]:
            current = current / part
            if current.is_symlink():
                return False
        return True
    except OSError:
        return False


def _number(value):
    # Keep corrupt or untrusted artifacts out of displays, including NaN/Infinity.
    return type(value) in (float, int) and 0 <= value < 1e15


def _append(path: Path, row: dict[str, Any]) -> None:
    if not _regular(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")


class Monitor:
    """Poll one job's safe live progress. ``directory`` is the job directory."""

    def __init__(self, directory: Path, job: dict, emit: Callable[[str], None], *, summary_only=False):
        self.directory = Path(directory).absolute()
        self.job = dict(job)
        self.emit = emit
        self.run_id = self.job.get("run_id")
        if not isinstance(self.run_id, str) or not _RUN.fullmatch(self.run_id):
            raise ValueError("job.run_id must be a run-<32 hex> identifier")
        self.scenario_id = self.job.get("scenario_id")
        if not isinstance(self.scenario_id, str) or not _SCENARIO.fullmatch(self.scenario_id):
            raise ValueError("job.scenario_id must be a safe identifier")
        self.scenario_dir = self.directory / "work" / ".harness" / "runs" / self.run_id / "scenarios" / self.scenario_id
        self.log_path = self.scenario_dir / "scenario.log"
        self.steps_path = self.scenario_dir / "step_results.jsonl"
        self.events_path = self.directory / "events.jsonl"
        self.metrics_path = self.directory / "metrics.jsonl"
        self.state_path = self.directory / ".telemetry_state.json"
        self._offset = 0
        self._partial = b""
        self._log_identity: tuple[int, int] | None = None
        self._last_step_line = 0
        self._last_status: str | None = None
        self._last_activity: str | None = None
        self._last_warning: str | None = None
        self._sampled_at = self._activity_at = None
        self._known_tasks = set() if summary_only else self._load_known_tasks()
        if not summary_only:
            self._restore()

    def _load_known_tasks(self) -> set[str]:
        """Read declared CCI names from the job's source snapshot, if present."""
        candidates = (self.directory / "source" / "cumulusci.yml",
                      self.directory / "work" / "cumulusci.yml",
                      self.scenario_dir / "cci_project" / "cumulusci.yml")
        names: set[str] = set()
        for path in candidates:
            if not _regular(path):
                continue
            try:
                in_declarations = False
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if re.match(r"^(tasks|flows):\s*$", line):
                        in_declarations = True
                        continue
                    if line and not line.startswith("#") and not line[0].isspace():
                        in_declarations = False
                    match = re.match(r"^  ([a-z][a-z0-9_]{0,79}):\s*$", line) if in_declarations else None
                    if match:
                        names.add(match.group(1))
            except OSError:
                continue
        return names

    def _restore(self) -> None:
        if not _regular(self.state_path):
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if data.get("run_id") == self.run_id:
                self._offset = max(0, int(data.get("offset", 0)))
                self._last_step_line = max(0, int(data.get("step_line", 0)))
                self._last_status = data.get("status")
                for name in ("sampled_at", "activity_at"):
                    value = data.get(name)
                    if isinstance(value, str):
                        try:
                            setattr(self, "_" + name, datetime.fromisoformat(value).isoformat())
                        except ValueError:
                            pass
                if data.get("activity") in self._known_tasks:
                    self._last_activity = data["activity"]
                dev, ino = data.get("device"), data.get("inode")
                if isinstance(dev, int) and isinstance(ino, int):
                    self._log_identity = (dev, ino)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    def _save(self) -> None:
        if not _regular(self.state_path):
            return
        temporary = self.state_path.with_name(self.state_path.name + ".tmp")
        try:
            # If a line is incomplete, reread it after reattach. Never persist raw
            # log fragments because they can contain credentials or personal data.
            persisted_offset = self._offset - len(self._partial)
            state = json.dumps({"run_id": self.run_id, "offset": max(0, persisted_offset),
                                "step_line": self._last_step_line, "status": self._last_status,
                                "activity": self._last_activity, "heartbeat_at": _utc(),
                                "sampled_at": self._sampled_at, "activity_at": self._activity_at,
                                "device": self._log_identity[0] if self._log_identity else None,
                                "inode": self._log_identity[1] if self._log_identity else None})
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(state)
            os.replace(temporary, self.state_path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _read_log(self) -> None:
        if not _regular(self.log_path):
            return
        try:
            stat = self.log_path.stat()
            identity = (stat.st_dev, stat.st_ino)
            if identity != self._log_identity or stat.st_size < self._offset:
                self._offset, self._partial, self._log_identity = 0, b"", identity
            with self.log_path.open("rb") as stream:
                stream.seek(self._offset)
                chunk = stream.read(_MAX_READ)
                self._offset = stream.tell()
        except OSError:
            return
        if chunk:
            self._activity_at = _utc()
        data = self._partial + chunk
        lines = data.split(b"\n")
        self._partial = lines.pop()[-4096:]
        for raw in lines:
            # Decode only enough to match known, harmless progress markers.
            line = raw[:4096].decode("utf-8", "ignore")
            for pattern in _TASK_PATTERNS:
                match = pattern.search(line)
                if match:
                    name = match.group(1)
                    if name not in self._known_tasks:
                        continue
                    self._last_activity = name
                    row = {"time": _utc(), "event": "task_started", "task": name, "log_end": self._offset}
                    _append(self.events_path, row)
                    self.emit(f"Task started: {name}")
                    break

    def _read_steps(self) -> None:
        if not _regular(self.steps_path):
            return
        try:
            with self.steps_path.open("r", encoding="utf-8", errors="replace") as stream:
                for index, line in enumerate(stream, 1):
                    if index <= self._last_step_line:
                        continue
                    try:
                        row = json.loads(line)
                    except (ValueError, TypeError):
                        break
                    self._last_step_line = index
                    step = row.get("step_number")
                    status = row.get("status")
                    target = row.get("target_name")
                    if not isinstance(target, str) or not _NAME.fullmatch(target):
                        target = None
                    if status not in {"success", "failed", "skipped"} or not isinstance(step, int) or step <= 0:
                        continue
                    event = {"time": _utc(), "event": "step_result", "step": step if isinstance(step, int) else None,
                             "status": status, "target": target,
                             "duration_seconds": round(float(row.get("duration_seconds", 0)), 2)
                             if isinstance(row.get("duration_seconds", 0), (int, float)) else None,
                             "retries": int(row.get("retries_used", 0)) if isinstance(row.get("retries_used", 0), int) else 0}
                    self._activity_at = event["time"]
                    _append(self.events_path, event)
                    self.emit(f"Step {step}: {status}" + (f" ({target})" if target else ""))
        except OSError:
            return

    def poll(self, metrics: dict | None = None) -> None:
        """Read bounded progress and append sanitized metric samples."""
        self._read_log()
        self._read_steps()
        live_path = self.directory / "live.json"
        if _regular(live_path):
            try:
                live = json.loads(live_path.read_text(encoding="utf-8"))
                status = live.get("status")
                if status in _STATUSES and status != self._last_status:
                    self._last_status = status
                    _append(self.events_path, {"time": _utc(), "event": "status", "status": status})
                    self.emit(f"Status: {status}")
            except (OSError, ValueError, TypeError):
                pass
        if metrics is not None:
            safe = {"time": _utc()}
            for key in ("ram_mib", "peak_mib", "oom_kills", "cpu_seconds"):
                value = metrics.get(key)
                if _number(value):
                    safe[key] = round(value, 2) if isinstance(value, float) else value
            if len(safe) > 1:
                if self._last_activity:
                    safe["activity"] = self._last_activity
                _append(self.metrics_path, safe)
                self._sampled_at = safe["time"]
        if self._last_status == "running":
            self._warn_if_stale()
        self._save()

    def drain(self) -> None:
        """Replay any backlog from a detached build after its exit marker."""
        if not _regular(self.log_path) or not self.log_path.is_file():
            return
        end = self.log_path.stat().st_size
        while self._offset < end:
            before = self._offset
            self._read_log()
            if self._offset <= before:
                break
        self._save()

    def _warn_if_stale(self) -> None:
        now = time.time()
        try:
            log_age = int(now - self.log_path.stat().st_mtime) if _regular(self.log_path) else None
        except OSError:
            log_age = None
        metric_age = None
        if self._sampled_at:
            metric_age = max(0, int(now - datetime.fromisoformat(self._sampled_at).timestamp()))
        warning = "log_stale" if log_age is not None and log_age > 180 else None
        if warning is None and metric_age is not None and metric_age > 90:
            warning = "metrics_stale"
        if warning and warning != self._last_warning:
            self._last_warning = warning
            _append(self.events_path, {"time": _utc(), "event": "warning", "kind": warning})
            self.emit("Warning: log idle over 3 minutes" if warning == "log_stale" else "Warning: resource metrics are stale")
        elif warning is None:
            self._last_warning = None

    def summary(self) -> dict:
        """Return safe totals from structured artifacts only."""
        outcomes = {}
        last_step = None
        signup = []
        last_durations = {}
        superseded = []
        retries = 0
        duration = 0.0
        if _regular(self.steps_path):
            try:
                with self.steps_path.open(encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        try:
                            row = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(row, dict):
                            continue
                        step = row.get("step_number")
                        seconds = row.get("duration_seconds")
                        if row.get("phase") in ("org_create", "org_materialize"):
                            signup.append(seconds)
                        if row.get("status") not in ("success", "failed", "skipped") or type(step) is not int or step <= 0:
                            continue
                        last_step = step
                        outcomes[step] = row["status"]
                        count = row.get("retries_used", 0)
                        retries += count if type(count) is int and count > 0 else 0
                        duration += seconds if _number(seconds) else 0
                        # A resumed step supersedes *all* tries of its previous
                        # row. Only its latest row needs a separate retry split.
                        if step in last_durations:
                            superseded.append(last_durations[step][0])
                        retry_seconds = row.get("retry_seconds") if count else 0
                        if not _number(seconds) or not _number(retry_seconds) or retry_seconds > seconds:
                            retry_seconds = None
                        last_durations[step] = (seconds, retry_seconds)
            except OSError:
                pass
        sample = {}
        if _regular(self.metrics_path):
            try:
                with self.metrics_path.open(encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        try:
                            data = json.loads(line)
                            if not isinstance(data, dict):
                                continue
                            sample = {k: data[k] for k in ("ram_mib", "peak_mib", "oom_kills", "cpu_seconds")
                                      if _number(data.get(k))}
                            if isinstance(data.get("time"), str):
                                sample["time"] = datetime.fromisoformat(data["time"]).isoformat()
                        except ValueError:
                            continue
            except OSError:
                sample = {}
        if _regular(self.events_path):
            try:
                with self.events_path.open(encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if (isinstance(event, dict) and event.get("event") == "task_started"
                                and isinstance(event.get("task"), str) and _NAME.fullmatch(event["task"])):
                            self._last_activity = event["task"]
            except OSError:
                pass
        superseded.extend(prior for _, prior in last_durations.values())
        total = len(outcomes)
        passed, failed, skipped = (list(outcomes.values()).count(s) for s in ("success", "failed", "skipped"))
        return {"scenario_id": self.scenario_id, "status": self._last_status or "unknown",
                "steps": total, "last_step": last_step, "passed": passed, "failed": failed, "skipped": skipped,
                "retries": retries, "step_seconds": round(duration, 2),
                "retry_seconds": round(sum(superseded), 3) if total and all(map(_number, superseded)) else None,
                "signup_seconds": round(sum(signup), 3) if signup and all(map(_number, signup)) else None,
                "last_activity": self._last_activity, "metrics": sample}


def _load_json(path: Path) -> dict | None:
    if not _regular(path):
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _display_status(directory: Path, state: dict) -> str:
    """Use the launcher's lease-aware state for current, queued and detached jobs."""
    if _RUN.fullmatch(directory.name) and (directory / "job.json").is_file():
        from .launcher import status
        return status(directory)["status"]
    return state.get("status") if state.get("status") in _STATUSES else "unknown"


def watch(directories: list[Path], follow: bool, steps: bool) -> None:
    """Print local status and summaries from run artifacts; never probes services."""
    from . import lifecycle

    while True:
        active = False
        print(datetime.now(timezone.utc).strftime("%H:%M:%S UTC   Isolated build status"))
        for directory in directories:
            directory = Path(directory).absolute()
            live = _load_json(directory / "live.json") or {}
            job = _load_json(directory / "job.json") or {}
            if not job:
                job = {"run_id": live.get("run_id"), "scenario_id": live.get("scenario_id")}
            status = _display_status(directory, live)
            active |= status in {"queued", "starting", "running", "verifying"}
            name = job.get("org_shape", "")
            alias = live.get("host_alias", job.get("sf_alias", ""))
            detail = f" {name} {alias}" if (isinstance(name, str) and _SCENARIO.fullmatch(name)
                      and isinstance(alias, str) and re.fullmatch(r"[A-Za-z0-9_.@+-]+", alias)) else ""
            print(f"{directory.name}{detail}: {status}")
            try:
                monitor = Monitor(directory, job, lambda _: None, summary_only=True)
                summary = monitor.summary()
                timing = lifecycle.summary(directory, live)
                if timing["phase"] != "unknown":
                    heartbeat = timing["heartbeat_age_seconds"]
                    age = "unknown" if heartbeat is None else f"{heartbeat}s ago"
                    print(f"  Phase {timing['phase']} · elapsed {timing['elapsed_seconds']:.0f}s · "
                          f"active {timing['active_seconds']:.0f}s · heartbeat {age} · "
                          f"metrics {timing['sample_status']}")
                total = live.get("planned_steps", summary["steps"])
                if type(total) is not int:
                    total = summary["steps"]
                print(f"  Steps {summary['passed']}/{total} passed, retries {summary['retries']}, "
                      f"elapsed step time {summary['step_seconds']:.1f}s")
                if summary["last_activity"]:
                    print(f"  Last task: {summary['last_activity']}")
                sample = summary["metrics"]
                if sample:
                    print("  Resources: RAM %s/%s MiB; CPU %s s; OOM kills %s" %
                          tuple(sample.get(key, "-") for key in ("ram_mib", "peak_mib", "cpu_seconds", "oom_kills")))
                if status == "running" and _regular(monitor.log_path) and monitor.log_path.is_file():
                    log_age = max(0, int(time.time() - monitor.log_path.stat().st_mtime))
                    print(f"  Log idle: {log_age}s" + ("  WARNING: no log writes for over 3 minutes" if log_age > 180 else ""))
                if status == "running" and sample.get("time"):
                    try:
                        age = max(0, int(time.time() - datetime.fromisoformat(sample["time"]).timestamp()))
                        if age > 90:
                            print(f"  WARNING: resource sample is {age}s old")
                    except (ValueError, TypeError):
                        pass
                if steps and _regular(monitor.steps_path) and monitor.steps_path.is_file():
                    for line in monitor.steps_path.read_text(encoding="utf-8", errors="replace").splitlines():
                        try:
                            row = json.loads(line)
                        except ValueError:
                            continue
                        target = row.get("target_name")
                        target = target if isinstance(target, str) and _NAME.fullmatch(target) else "-"
                        step = row.get("step_number")
                        status = row.get("status")
                        if isinstance(step, int) and step > 0 and status in {"success", "failed", "skipped"}:
                            print(f"  {step}: {status} {target}")
            except (ValueError, OSError):
                print("  No readable run summary yet")
        print(flush=True)
        if not follow or not active:
            return
        time.sleep(10)


def _event_text(row, known):
    """Reconstruct only recognized fields. Never copy an arbitrary log message."""
    kind = row.get("event")
    if kind == "status" and row.get("status") in _STATUSES:
        return row["status"]
    if kind == "warning" and row.get("kind") in ("log_stale", "metrics_stale"):
        return row["kind"]
    if kind == "task_started" and row.get("task") in known:
        return f"started {row['task']}"
    if (kind == "step_result" and type(row.get("step")) is int
            and row.get("status") in ("success", "failed", "skipped")):
        name = row.get("target")
        result = f"step {row['step']} {row['status']}"
        if name in known:
            result += f" {name}"
        if isinstance(row.get("duration_seconds"), (float, int)):
            result += f" {row['duration_seconds']:.1f}s"
        return result
    return None


def logs(directories: list[Path], follow: bool) -> None:
    """Replay and optionally follow the coordinator's safe event stream."""
    monitors = []
    for directory in directories:
        root = directory.resolve(strict=True)
        job = _load_json(root / "job.json")
        if not job:
            raise ValueError("Missing prepared job")
        monitors.append(Monitor(root, job, lambda _: None))
    positions = {}
    while True:
        lines = []
        active = False
        for monitor in monitors:
            path = monitor.events_path
            state = _load_json(monitor.directory / "live.json") or {}
            active |= _display_status(monitor.directory, state) in {"queued", "starting", "running", "verifying"}
            if not _regular(path) or not path.is_file():
                continue
            with path.open("rb") as fp:
                fp.seek(positions.get(path, 0))
                while True:
                    line = fp.readline()
                    if not line.endswith(b"\n"):
                        break
                    positions[path] = fp.tell()
                    try:
                        row = json.loads(line)
                        when = datetime.fromisoformat(row["time"]).astimezone(timezone.utc)
                        message = _event_text(row, monitor._known_tasks)
                    except (TypeError, KeyError, ValueError):
                        continue
                    if message:
                        label = f"{monitor.scenario_id}/{monitor.run_id[-12:]}"
                        lines.append((when, label, message))
        for when, label, message in sorted(lines, key=lambda row: row[0]):
            print(f"{when:%H:%M:%SZ} [{label}] {message}", flush=True)
        if not follow or not active:
            return
        time.sleep(2)
