"""Read-only projections of this checkout's local CLI and TUI build artifacts."""
from __future__ import annotations

import json
import re
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts.build_harness.harness.config import ROOT
from scripts.build_harness.harness.execution import sf_alias_for

_STATES = {"success": "passed", "passed": "passed", "failed": "failed", "paused": "paused",
           "resume_blocked": "resume_blocked", "cancelled": "cancelled", "timeout": "failed"}
_TUI_STEPS = {"step_succeeded": "success", "step_skipped": "skipped", "step_failed": "failed"}
_STATUS_CACHE: dict[str, tuple[tuple, list[dict]]] = {}


def _name(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w.@+-][\w.:@+-]{0,199}", value) else None


def _number(value):
    return value if type(value) in (float, int) and 0 <= value < 1e12 else None


def _utc(value):
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo:
                return parsed.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def _directories(path):
    try:
        if not path.is_symlink() and path.is_dir():
            for child in path.iterdir():
                if _name(child.name) and not child.is_symlink() and child.is_dir():
                    yield child
    except OSError:
        return


def _signature(run: Path, *, tui: bool) -> tuple:
    """Stat only files that affect the status projection; unchanged history stays parsed."""
    paths = [run / "run_manifest.json", run / "run_summary.json"]
    if tui:
        paths.append(run / "events.jsonl")
    else:
        paths.extend(path for folder in _directories(run / "scenarios")
                     for path in (folder / "scenario_manifest.json", folder / "checkpoint.json",
                                  folder / "step_results.jsonl"))
    values = []
    for path in paths:
        info = _file(path)
        values.append((str(path), info.st_mtime_ns, info.st_size) if info else (str(path), None, None))
    return tuple(values)


def _file(path):
    try:
        info = path.lstat()
        return info if stat.S_ISREG(info.st_mode) else None
    except OSError:
        return None


def _metadata(path):
    info = _file(path)
    if info and info.st_size <= 256 * 1024:
        try:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, RecursionError):
            pass
    return {}


def _row(run, folder, manifest, summary, result, *, tui):
    config = (summary.get("config") or manifest.get("config")) if tui else _metadata(folder / "scenario_manifest.json")
    config = config if isinstance(config, dict) else {}
    checkpoint = {} if tui else _metadata(folder / "checkpoint.json")
    if not (result or config or checkpoint or (tui and manifest)):
        return None

    progress = summary.get("progress") if tui else None
    progress = progress if isinstance(progress, dict) else {}
    alias = _name(config.get("org_alias") or result.get("org_alias") or checkpoint.get("org_alias"))
    started = _utc(config.get("started_at")) or _utc(summary.get("started_at")) or _utc(manifest.get("started_at"))
    finished = _utc(summary.get("finished_at"))
    # A resumed scenario writes a fresh manifest before replacing its previous summary.
    if started and finished and started > finished:
        result, finished = {}, None
    status = _STATES.get(str(result.get("status")), "incomplete")
    if not result and checkpoint.get("paused") is True and config.get("mode") != "resume":
        status = "paused"
    elapsed = _number(progress.get("elapsed_seconds"))
    # CLI summary timestamps span the entire matrix. Never attribute those to one scenario.
    if not tui and len(summary.get("scenario_results") or []) != 1:
        finished = None
    if elapsed is None and started and finished:
        elapsed = _number((finished - started).total_seconds())

    plan = manifest.get("prepare_steps_signature")
    plan = plan if isinstance(plan, list) else []
    planned = _number(progress.get("total_steps")) if tui else len(plan) or None
    last = _number(checkpoint.get("last_successful_step"))
    steps = _number(progress.get("completed_steps")) or 0
    if not tui and last is not None:
        steps = sum(isinstance(item, dict) and (_number(item.get("step_number")) or 1e12) <= last for item in plan)
    if status == "passed" and planned:
        steps = planned
    events_path = folder / ("events.jsonl" if tui else "step_results.jsonl")
    events = _file(events_path)
    summary_path = run / "run_summary.json"
    updated = finished or _utc(checkpoint.get("updated_at")) or started
    timestamp = updated.timestamp() if updated else folder.stat().st_mtime
    if events and not finished:
        timestamp = max(timestamp, events.st_mtime)
    phase = _name(result.get("failure_phase"))
    return dict(source="local-tui" if tui else "local-cli", run_id=run.name, job_dir=str(folder),
                scenario_id=None if tui else folder.name, org_alias=alias,
                host_alias=sf_alias_for("rlm-base", alias) if alias else "—",
                org_shape=_name(config.get("org_shape") or checkpoint.get("org_shape")),
                status=status, phase=phase if phase and phase != "none" else status,
                steps=steps, planned_steps=planned, last_step=_number(result.get("failed_step")) or last,
                step_counts={"completed": steps, "total": planned},
                task=_name(checkpoint.get("last_successful_target")), failed_task=_name(result.get("failed_target")),
                started_at=started.isoformat() if started else None, finished_at=finished.isoformat() if finished else None,
                elapsed_seconds=elapsed, updated=timestamp, age_seconds=max(0, time.time() - timestamp),
                stale=False, actions=[], org_deleted=result.get("org_deleted") is True,
                summary_path=str(summary_path) if summary and result else None,
                events_path=str(events_path) if events else None, next_action="View local build details.")


def statuses(root: Path = ROOT) -> list[dict]:
    """Read bounded metadata only. Missing summaries cannot prove a build is still running."""
    base = Path(root).resolve() / ".harness"
    if base.is_symlink():
        return []
    rows = []
    seen = set()
    for tui, name in ((True, "tui-runs"), (False, "runs")):
        for run in _directories(base / name):
            cache_key = str(run)
            seen.add(cache_key)
            signature = _signature(run, tui=tui)
            cached = _STATUS_CACHE.get(cache_key)
            if cached and cached[0] == signature:
                for item in cached[1]:
                    row = dict(item)
                    row["age_seconds"] = max(0, time.time() - row["updated"])
                    rows.append(row)
                continue
            manifest = _metadata(run / "run_manifest.json")
            summary = _metadata(run / "run_summary.json")
            if any(doc.get("run_id", run.name) != run.name for doc in (manifest, summary)):
                continue
            results = summary.get("scenario_results", [])
            if not isinstance(results, list):
                continue
            scenarios = {_name(item.get("scenario_id")): item for item in results if isinstance(item, dict)}
            run_rows = []
            for folder in ([run] if tui else _directories(run / "scenarios")):
                try:
                    result = summary if tui else scenarios.get(folder.name, {})
                    row = _row(run, folder, manifest, summary, result, tui=tui)
                    if row:
                        rows.append(row)
                        run_rows.append(row)
                except OSError:
                    continue  # A concurrent prune can remove a scenario during discovery.
            _STATUS_CACHE[cache_key] = signature, run_rows
    for key in set(_STATUS_CACHE) - seen:
        del _STATUS_CACHE[key]
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


def status(run_id: str, scenario_id: str | None = None, root: Path = ROOT, *, source: str) -> dict | None:
    """Read one known local job without scanning every run directory."""
    run_id = _name(run_id)
    if not run_id or run_id in (".", ".."):
        return None
    base = Path(root).resolve() / ".harness"
    if base.is_symlink():
        return None
    if source == "local-tui":
        run = base / "tui-runs" / run_id
        folder = run
        tui = True
    elif source == "local-cli":
        scenario_id = _name(scenario_id)
        if not scenario_id or scenario_id in (".", ".."):
            return None
        run = base / "runs" / run_id
        folder = run / "scenarios" / scenario_id
        tui = False
    else:
        return None
    parents = (base / ("tui-runs" if tui else "runs"), run, folder)
    if any(path.is_symlink() for path in parents) or not run.is_dir() or not folder.is_dir():
        return None
    manifest = _metadata(run / "run_manifest.json")
    summary = _metadata(run / "run_summary.json")
    if any(doc.get("run_id", run.name) != run.name for doc in (manifest, summary)):
        return None
    results = summary.get("scenario_results", [])
    if not isinstance(results, list):
        return None
    result = summary if tui else next(
        (item for item in results if isinstance(item, dict) and item.get("scenario_id") == scenario_id), {})
    try:
        return _row(run, folder, manifest, summary, result, tui=tui)
    except OSError:
        return None


def timeline(row: dict, root: Path = ROOT) -> list[dict]:
    """Project step outcomes only, never raw command output, failure text or credentials."""
    base = Path(root).resolve() / ".harness"
    run_id = _name(row.get("run_id"))
    scenario = _name(row.get("scenario_id"))
    if not run_id or run_id in (".", ".."):
        return []
    tui = row.get("source") == "local-tui"
    if tui:
        path = base / "tui-runs" / run_id / "events.jsonl"
    elif row.get("source") == "local-cli" and scenario and scenario not in (".", ".."):
        path = base / "runs" / run_id / "scenarios" / scenario / "step_results.jsonl"
    else:
        return []
    if str(path.parent) != row.get("job_dir") or any(p.is_symlink() for p in path.parents) or not _file(path):
        return []
    events = []
    try:
        with path.open("rb") as stream:
            # A TUI stream can include very large subprocess logs. Bound the detail view.
            stream.seek(max(0, stream.seek(0, 2) - 8 * 1024 * 1024))
            for line in stream:
                if len(line) > 128 * 1024 or (tui and b'"step_' not in line):
                    continue
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(entry, dict):
                    continue
                data = entry.get("payload") if tui else entry
                status = _TUI_STEPS.get(str(entry.get("kind"))) if tui else entry.get("status")
                if not isinstance(data, dict) or status not in ("success", "skipped", "failed"):
                    continue
                stamp = _utc(entry.get("timestamp" if tui else "recorded_at"))
                events.append(dict(status=status, step=_number(data.get("step_number")),
                                   task=_name(data.get("target_name")), attempt=_number(data.get("attempt")),
                                   elapsed_seconds=_number(data.get("duration_seconds")),
                                   source=row["source"], time=stamp.isoformat() if stamp else None))
    except OSError:
        return []
    return events
