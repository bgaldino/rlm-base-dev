"""Read-only projection of ``.harness/runs/`` (CLI runs) into per-scenario records.

This module owns the on-disk format the harness writes, so a format change is
made here and tested beside the writer. The TUI's own ``tui-runs/`` format is
projected by ``tui/local_history.py``.
"""
from __future__ import annotations

import json
import re
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

# Status words the harness writes in run_summary.json -> the words shown to users.
STATES = {"success": "passed", "passed": "passed", "failed": "failed", "paused": "paused",
          "resume_blocked": "resume_blocked", "cancelled": "cancelled", "timeout": "failed"}
# Step logs can include very large subprocess output, so only the tail is read.
TAIL_BYTES = 8 * 1024 * 1024
_NAME = re.compile(r"[\w.@+-][\w.:@+-]{0,199}")


def name(value):
    """A run or scenario id that is safe to use as a single path component."""
    ok = isinstance(value, str) and _NAME.fullmatch(value) and value not in (".", "..")
    return value if ok else None


def number(value):
    return value if type(value) in (float, int) and 0 <= value < 1e12 else None


def utc(value):
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo:
                return parsed.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def regular_file(path):
    """lstat of a regular file (never a link), else None."""
    try:
        info = path.lstat()
        return info if stat.S_ISREG(info.st_mode) else None
    except OSError:
        return None


def read_json(path):
    if regular_file(path):
        try:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, RecursionError):
            pass
    return {}


def subdirectories(path):
    try:
        if not path.is_symlink() and path.is_dir():
            return [child for child in path.iterdir()
                    if name(child.name) and not child.is_symlink() and child.is_dir()]
    except OSError:
        pass
    return []


def tail_jsonl(path):
    """Yield decoded JSON objects from the end of a log, skipping partial lines."""
    if not regular_file(path):
        return
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, stream.seek(0, 2) - TAIL_BYTES))
            for line in stream:
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(entry, dict):
                    yield entry
    except OSError:
        return


def _scenario(run, folder, manifest, summary):
    result = next((item for item in summary.get("scenario_results") or []
                   if isinstance(item, dict) and item.get("scenario_id") == folder.name), {})
    config = read_json(folder / "scenario_manifest.json")
    checkpoint = read_json(folder / "checkpoint.json")
    if not (result or config or checkpoint):
        return None
    started = utc(config.get("started_at")) or utc(summary.get("started_at")) or utc(manifest.get("started_at"))
    finished = utc(summary.get("finished_at"))
    # A resumed scenario writes its manifest before replacing the previous summary.
    if started and finished and started > finished:
        result, finished = {}, None
    # Summary timestamps span the whole matrix, never one scenario.
    if len(summary.get("scenario_results") or []) != 1:
        finished = None
    status = STATES.get(str(result.get("status")), "incomplete")
    if not result and checkpoint.get("paused") is True and config.get("mode") != "resume":
        status = "paused"
    plan = manifest.get("prepare_steps_signature")
    plan = plan if isinstance(plan, list) else []
    last = number(checkpoint.get("last_successful_step"))
    steps = 0
    if last is not None:
        steps = sum(isinstance(item, dict) and (number(item.get("step_number")) or 1e12) <= last for item in plan)
    planned = len(plan) or None
    if status == "passed" and planned:
        steps = planned
    events = folder / "step_results.jsonl"
    updated = finished or utc(checkpoint.get("updated_at")) or started
    stamp = updated.timestamp() if updated else folder.stat().st_mtime
    if regular_file(events) and not finished:
        stamp = max(stamp, events.lstat().st_mtime)
    phase = result.get("failure_phase")
    return dict(
        run_id=run.name, scenario_id=folder.name, job_dir=str(folder), status=status,
        phase=phase if phase and phase != "none" else status,
        org_alias=config.get("org_alias") or result.get("org_alias") or checkpoint.get("org_alias"),
        org_shape=config.get("org_shape") or checkpoint.get("org_shape"),
        steps=steps, planned_steps=planned, last_step=number(result.get("failed_step")) or last,
        task=checkpoint.get("last_successful_target"), failed_task=result.get("failed_target"),
        started_at=started, finished_at=finished,
        elapsed_seconds=number((finished - started).total_seconds()) if started and finished else None,
        updated=stamp, org_deleted=result.get("org_deleted") is True,
        summary_path=str(run / "run_summary.json") if summary and result else None,
        events_path=str(events) if regular_file(events) else None)


def scenario(run, scenario_id):
    """One scenario's record, or None when the run is missing, foreign or unreadable."""
    folder = run / "scenarios" / scenario_id
    manifest, summary = read_json(run / "run_manifest.json"), read_json(run / "run_summary.json")
    if (not name(scenario_id) or run.is_symlink() or not folder.is_dir() or folder.is_symlink()
            or any(doc.get("run_id", run.name) != run.name for doc in (manifest, summary))
            or not isinstance(summary.get("scenario_results", []), list)):
        return None
    try:
        return _scenario(run, folder, manifest, summary)
    except OSError:
        return None  # A concurrent prune can remove a scenario mid-read.


def run_records(runs_dir):
    """Every scenario record under ``runs_dir``, newest first."""
    rows = []
    for run in subdirectories(runs_dir):
        for folder in subdirectories(run / "scenarios"):
            row = scenario(run, folder.name)
            if row:
                rows.append(row)
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


def step_events(folder):
    """Step outcomes only. Raw command output and failure text are never projected."""
    for entry in tail_jsonl(folder / "step_results.jsonl"):
        if entry.get("status") in ("success", "skipped", "failed"):
            stamp = utc(entry.get("recorded_at"))
            yield dict(status=entry["status"], step=number(entry.get("step_number")),
                       task=entry.get("target_name"), attempt=number(entry.get("attempt")),
                       elapsed_seconds=number(entry.get("duration_seconds")),
                       time=stamp.isoformat() if stamp else None)


def age_seconds(updated):
    return max(0, time.time() - updated)
