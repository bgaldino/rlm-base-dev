"""Rows for Recent builds: CLI runs (via the harness) and this TUI's own run records."""
from __future__ import annotations

from pathlib import Path

from scripts.build_harness.harness import history
from scripts.build_harness.harness.config import ROOT
from scripts.build_harness.harness.execution import sf_alias_for

_TUI_STEPS = {"step_succeeded": "success", "step_skipped": "skipped", "step_failed": "failed"}


def _row(record, source):
    """Shape a record like an isolated status row so one table can show both."""
    alias = record["org_alias"]
    started, finished = record["started_at"], record["finished_at"]
    return dict(
        record, source=source, host_alias=sf_alias_for("rlm-base", alias) if alias else "—",
        step_counts={"completed": record["steps"], "total": record["planned_steps"]},
        started_at=started.isoformat() if started else None,
        finished_at=finished.isoformat() if finished else None,
        age_seconds=history.age_seconds(record["updated"]), stale=False, actions=[],
        next_action="View local build details.")


def _tui_record(run):
    """The TUI writes one manifest/summary/event log per run, not per scenario."""
    manifest, summary = history.read_json(run / "run_manifest.json"), history.read_json(run / "run_summary.json")
    if any(doc.get("run_id", run.name) != run.name for doc in (manifest, summary)):
        return None
    config = summary.get("config") or manifest.get("config")
    config = config if isinstance(config, dict) else {}
    if not (summary or config or manifest):
        return None
    progress = summary.get("progress")
    progress = progress if isinstance(progress, dict) else {}
    started = (history.utc(config.get("started_at")) or history.utc(summary.get("started_at"))
               or history.utc(manifest.get("started_at")))
    finished = history.utc(summary.get("finished_at"))
    # A resumed run writes its manifest before replacing the previous summary.
    if started and finished and started > finished:
        summary, finished = {}, None
    status = history.STATES.get(str(summary.get("status")), "incomplete")
    elapsed = history.number(progress.get("elapsed_seconds"))
    if elapsed is None and started and finished:
        elapsed = history.number((finished - started).total_seconds())
    planned = history.number(progress.get("total_steps"))
    steps = planned if status == "passed" and planned else history.number(progress.get("completed_steps")) or 0
    events = run / "events.jsonl"
    updated = finished or started
    stamp = updated.timestamp() if updated else run.stat().st_mtime
    if history.regular_file(events) and not finished:
        stamp = max(stamp, events.lstat().st_mtime)
    phase = summary.get("failure_phase")
    return dict(
        run_id=run.name, scenario_id=None, job_dir=str(run), status=status,
        phase=phase if phase and phase != "none" else status,
        org_alias=config.get("org_alias") or summary.get("org_alias"), org_shape=config.get("org_shape"),
        steps=steps, planned_steps=planned, last_step=history.number(summary.get("failed_step")),
        task=None, failed_task=summary.get("failed_target"), started_at=started, finished_at=finished,
        elapsed_seconds=elapsed, updated=stamp, org_deleted=summary.get("org_deleted") is True,
        summary_path=str(run / "run_summary.json") if summary else None,
        events_path=str(events) if history.regular_file(events) else None)


def _tui_runs(base):
    for run in history.subdirectories(base / "tui-runs"):
        try:
            record = _tui_record(run)
        except OSError:
            continue  # A concurrent prune can remove a run during discovery.
        if record:
            yield record


def statuses(root: Path = ROOT) -> list[dict]:
    """Missing summaries cannot prove a build is still running, so they read as incomplete."""
    base = Path(root).resolve() / ".harness"
    if base.is_symlink():
        return []
    rows = [_row(r, "local-tui") for r in _tui_runs(base)]
    rows += [_row(r, "local-cli") for r in history.run_records(base / "runs")]
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


def status(run_id: str, scenario_id: str | None = None, root: Path = ROOT, *, source: str) -> dict | None:
    """Read one known local job without scanning every run directory."""
    base = Path(root).resolve() / ".harness"
    run_id = history.name(run_id)
    if not run_id or base.is_symlink():
        return None
    if source == "local-tui":
        run = base / "tui-runs" / run_id
        record = _tui_record(run) if run.is_dir() and not run.is_symlink() else None
    elif source == "local-cli":
        record = history.scenario(base / "runs" / run_id, scenario_id or "")
    else:
        return None
    return _row(record, source) if record else None


def timeline(row: dict, root: Path = ROOT) -> list[dict]:
    """Step outcomes only, never raw command output, failure text or credentials."""
    base = Path(root).resolve() / ".harness"
    run_id, scenario_id = history.name(row.get("run_id")), history.name(row.get("scenario_id"))
    if not run_id or base.is_symlink():
        return []
    if row.get("source") == "local-tui":
        folder = base / "tui-runs" / run_id
    elif row.get("source") == "local-cli" and scenario_id:
        folder = base / "runs" / run_id / "scenarios" / scenario_id
    else:
        return []
    if str(folder) != row.get("job_dir") or folder.is_symlink():
        return []
    if row["source"] == "local-cli":
        events = history.step_events(folder)
    else:
        events = _tui_events(folder)
    return [dict(event, source=row["source"]) for event in events]


def _tui_events(run):
    for entry in history.tail_jsonl(run / "events.jsonl"):
        data, status = entry.get("payload"), _TUI_STEPS.get(str(entry.get("kind")))
        if isinstance(data, dict) and status:
            stamp = history.utc(entry.get("timestamp"))
            yield dict(status=status, step=history.number(data.get("step_number")),
                       task=data.get("target_name"), attempt=history.number(data.get("attempt")),
                       elapsed_seconds=history.number(data.get("duration_seconds")),
                       time=stamp.isoformat() if stamp else None)
