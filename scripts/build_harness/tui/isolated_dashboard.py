"""Read-only build review, explicit launch and per-job isolated controls."""
from __future__ import annotations

import asyncio
from contextlib import ExitStack
import json
import math
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.coordinate import Coordinate
from textual.screen import Screen
from textual.widgets import Button, DataTable, Footer, Header, Input, Static

from scripts.build_harness.isolated import launcher, live, spec
from . import local_history
from scripts.build_harness.isolated.live_docker import Docker
from scripts.build_harness.isolated.prune_jobs import discard_draft
from scripts.build_harness.isolated.verification import CHECKS


def _verification_details(plan):
    if not plan:
        return "Verify off · Host identity and readiness checks still run."
    labels = ", ".join(CHECKS[key].label for key in plan["checks"])
    return f"Verify on · {plan['profile']}\nAdditional checks · {labels}"


def prepare_review(drafts, options, cleanup):
    """Freeze once. The final button submits these exact jobs, never the drafts."""
    paths, digests, summaries, flags = [], [], [], []
    for draft in drafts:
        args = dict(draft)
        args["source"] = Path(args["source"]).expanduser()
        if args.get("stop_after_step") is None:
            args.pop("stop_after_step", None)
        directory = spec.prepare_job(jobs_dir=launcher.jobs_root(), **args)
        paths.append(directory)
        digests.append(launcher.digest(directory))
        cleanup.callback(discard_draft, directory, directory.lstat(), digests[-1])
        job = json.loads((directory / "job.json").read_text())
        source = job["source"]
        step = job.get("stop_after_step")
        stop = "Full build"
        if step is not None:
            target = spec.step_names(directory / "source")[step]
            stop = f"Stop after {step} · {target}"
        summaries.append(
            f"{len(paths)}   {job['sf_alias']}\n"
            f"{job['dev_hub']}  ·  {job['scenario_id']} / {job['org_shape']}  ·  {job['days']} days  ·  {stop}\n"
            f"Source   {source['worktree']}  {source.get('branch') or source.get('ref') or ''}  "
            f"{source['commit']}\n"
            f"Local edits   {', '.join(source.get('changed_files', [])) or 'None'}\n"
            f"Excluded   {', '.join(source.get('excluded_directories', [])) or 'None'}\n"
            f"Overrides   {json.dumps({**job['scenario_overrides'], **job['job_overrides']}, sort_keys=True)}\n"
            f"Final flags   {directory / 'effective-flags.yml'}"
        )
        if job.get("runner_digest"):
            summaries[-1] += f"\nOlder revision · using the launcher’s harness ({job['runner_digest'][:12]})"
        flags.append(f"Job {len(paths)} · final settings\n" + (directory / 'effective-flags.yml').read_text().strip())
    checks = live.coordinate(paths, action="check", **options)
    if len(checks) != len(paths) or any(row.get("status") != "ready" for row in checks):
        raise ValueError("Admission did not confirm every job")
    return paths, digests, "\n\n".join([*summaries, *flags])


class ReviewScreen(Screen):
    """Creation consent is scoped to a single successful review."""

    BINDINGS = [("escape", "back", "Back")]

    DEFAULT_CSS = """
    ReviewScreen #review-scroll { height: 1fr; border: round $primary; padding: 0 1; }
    ReviewScreen #review-header { height: auto; text-style: bold; }
    ReviewScreen #review-actions { height: auto; }
    ReviewScreen #create-jobs { width: 1fr; }
    """

    def __init__(self, drafts, *, context, image, workers, verification):
        super().__init__()
        self.drafts = drafts
        self.options = dict(context=context, image=image, workers=workers, verification=verification)
        self.paths = []
        self.digests = []
        self._draft_cleanup = ExitStack()
        self._capture = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="wizard-panel"):
            yield Static("Checking isolated builds…", id="review-header")
            with VerticalScroll(id="review-scroll"):
                yield Static("Capturing source and checking Docker, Hub and scratch capacity. No orgs created.",
                             id="review-details", markup=False)
            yield Static("The host creates each scratch org. Only its scratch login goes to the worker.")
            with Horizontal(id="review-actions"):
                yield Button("Back", id="review-back", disabled=True)
                count = len(self.drafts)
                yield Button(f"Create {count} scratch org{'s' if count != 1 else ''}", id="create-jobs",
                             variant="success", disabled=True)
        yield Footer()

    def on_mount(self):
        self.run_worker(self._check())

    async def _check(self):
        header = self.query_one("#review-header", Static)
        try:
            context, image = await asyncio.to_thread(
                Docker.review_defaults, self.options["context"], self.options["image"]
            )
            if not header.is_attached:
                return
            self.options.update(context=context, image=image)
            # A cancelled Textual worker does not stop the underlying thread.
            self._capture = asyncio.create_task(asyncio.to_thread(
                prepare_review, self.drafts, self.options, self._draft_cleanup
            ))
            paths, digests, review = await asyncio.shield(self._capture)
        except Exception as exc:
            await asyncio.to_thread(self._draft_cleanup.close)
            if not header.is_attached:
                return
            self.query_one("#review-back", Button).disabled = False
            header.update("Check failed · no orgs created")
            self.query_one("#review-details", Static).update(str(exc))
            return
        if not header.is_attached:
            return
        self.paths, self.digests = paths, digests
        opts = self.options
        header.update(Text(
            f"Ready  ·  {opts['context']}  ·  {opts['workers']} max running\nImage   {opts['image']}"))
        self.query_one("#review-details", Static).update(_verification_details(opts["verification"]) + "\n\n" + review)
        self.query_one("#create-jobs", Button).disabled = False
        self.query_one("#review-back", Button).disabled = False

    async def on_unmount(self):
        if self._capture is not None:
            await asyncio.gather(self._capture, return_exceptions=True)
        await asyncio.to_thread(self._draft_cleanup.close)

    async def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "review-back" and not event.button.disabled:
            self.app.pop_screen()
        elif event.button.id == "create-jobs" and self.paths and not event.button.disabled:
            event.button.disabled = True
            self.query_one("#review-back", Button).disabled = True
            # Even an unconfirmed submission may have reached the coordinator.
            self._draft_cleanup.pop_all()
            try:
                await asyncio.to_thread(launcher.submit, self.paths, action="run",
                                        reviewed=self.digests, **self.options)
            except Exception as exc:
                self.query_one("#review-header", Static).update(Text(str(exc)))
                self.query_one("#review-back", Button).disabled = False
                return
            self.app.switch_screen(JobsScreen(self.paths))

    def action_back(self):
        button = self.query_one("#review-back", Button)
        if not button.disabled:
            button.press()


def _action(row, operation, step=""):
    path = Path(row["job_dir"])
    current = launcher.status(path)
    required = "stop" if operation == "clear" else operation
    if (required not in current["actions"] or current["attempt"] != row["attempt"]
            or current["host_alias"] != row["host_alias"] or current["run_id"] != row["run_id"]
            or current["status"] != row["status"]):
        raise ValueError("Job changed. Refresh its status before acting.")
    context = current["context"]
    if operation in ("resume", "recover"):
        launcher.submit([path], action=operation, context=context, workers=1)
    elif operation == "open":
        launcher.open_org(path)
    elif operation == "cleanup":
        result = live.coordinate([path], action="cleanup", context=context, workers=1)
        if not result[0].get("disposed_at"):
            raise ValueError("Cleanup could not be confirmed. Check worker status.")
    elif operation == "cancel":
        launcher.cancel(path, context=context)
    elif operation in ("stop", "clear"):
        from scripts.build_harness.isolated.stop import request_stop
        target = int(step) if step.isdecimal() else step or "current"
        request_stop(path, after_step=target, clear=operation == "clear", context=context)


def _duration(seconds):
    if type(seconds) not in (int, float) or seconds < 0 or not math.isfinite(seconds):
        return "—"
    if seconds < 60:
        return f"{seconds:.1f}s" if seconds % 1 else f"{int(seconds)}s"
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02}m" if hours else f"{minutes}m {seconds:02}s"


_LOCAL = {"local-cli": "Local CLI", "local-tui": "Local TUI"}


def _row_key(row):
    # A single CLI run can contain multiple scenarios.
    return row["job_dir"] if row.get("source") in _LOCAL else row["run_id"]


def _local_summary(row, details):
    lines = [
        f"{_LOCAL[row['source']]}  ·  {row.get('scenario_id') or row['run_id']}  ·  {row['status']}",
        f"CCI alias {row.get('org_alias') or '—'}  ·  Shape {row.get('org_shape') or '—'}  ·  "
        f"Elapsed {_duration(row.get('elapsed_seconds'))}",
    ]
    if row.get("failed_task"):
        lines.append(f"Failed task  ·  {row['failed_task']}")
    if row.get("org_deleted"):
        lines.append("Org deleted")
    if row.get("next_action"):
        lines.append(row["next_action"])
    if details:
        lines.extend([f"Run  ·  {row['run_id']}", f"Started  ·  {row.get('started_at') or '—'}",
                      f"Finished  ·  {row.get('finished_at') or '—'}", row["job_dir"]])
    return "\n".join(lines)


def _overview(row, *, details=False):
    """Keep readiness, worker disposition and login independent, including for old jobs."""
    if row.get("source") in _LOCAL:
        return _local_summary(row, details)
    status = row["status"]
    host = "verified" if row.get("host_verified") else "unverified"
    ready = "verified" if row.get("verified") else "unverified"
    worker = "released" if row.get("disposed") else "unreleased" if row.get("attempt") else "—"
    lines = [
        f"{row['host_alias']}  ·  {status}  ·  Attempt {row.get('attempt') or '—'}  ·  "
        f"Elapsed {_duration(row.get('elapsed_seconds'))}",
        f"Host access {host}  ·  Readiness {ready}  ·  Worker {worker}",
    ]
    if status == "running" and row.get("stop_after_step"):
        target = row["stop_after_step"]
        lines.append("Pause requested after " + ("current step" if target == "current" else f"step {target}"))
    if status == "paused" and row.get("paused_after_step"):
        lines.append(f"Paused after step {row['paused_after_step']}")
    failure = " · ".join(str(item) for item in (row.get("reason"), row.get("failed_task")) if item)
    if failure:
        lines.append(failure)
    if row.get("next_action"):
        lines.append(f"Next  ·  {row['next_action']}")
    if "verification" in row:
        plan = row["verification"]
        if details:
            lines.append(_verification_details(plan))
        else:
            lines.append(f"Verify · {plan['profile']}" if plan else "Verify off")
    return "\n".join(lines)


def _timing_details(row):
    if row.get("source") in _LOCAL:
        return _local_summary(row, True)

    def duration(key):
        return _duration(row.get(key + "_seconds"))

    phases = "  ·  ".join(f"{name} {_duration(seconds)}" for name, seconds in (row.get("phases") or {}).items())
    return "\n".join([
        _overview(row, details=True),
        f"Phase {row.get('phase') or '—'}  ·  Last step {row.get('last_step') or '—'}  ·  "
        f"Last task {row.get('task') or '—'}",
        f"Active {duration('active')}  ·  Paused {duration('paused')}  ·  Latest attempt {duration('latest_attempt')}",
        f"Signup {duration('signup')}  ·  All attempts  ·  Steps {duration('step')}  ·  "
        f"{row.get('retries', 0)} retries  ·  Retry time {duration('retry')}",
        f"Phase totals{' (partial)' if phases and row.get('timing_complete') is False else ''}  ·  {phases or '—'}",
        f"Age  ·  Heartbeat {duration('heartbeat_age')}  ·  Task activity {duration('activity_age')}  ·  "
        f"Metrics {duration('metrics_age')}",
        f"Samples {row.get('sample_status') or '—'}  ·  RAM {row.get('ram_mib') if row.get('ram_mib') is not None else '—'} MiB"
        f"  ·  Peak {row.get('peak_mib') if row.get('peak_mib') is not None else '—'} MiB",
        row["job_dir"],
    ])


class JobDetailsScreen(Screen):
    """Explicit read-only snapshot. Refreshing cannot switch to another job."""

    DEFAULT_CSS = """
    JobDetailsScreen #detail-panel { padding: 0 1; }
    JobDetailsScreen #detail-scroll { height: 2fr; min-height: 4; }
    JobDetailsScreen #detail-tasks { height: 3fr; min-height: 3; }
    JobDetailsScreen #detail-note { height: auto; max-height: 2; color: $accent; }
    JobDetailsScreen Horizontal { height: auto; }
    JobDetailsScreen Button { width: 1fr; }
    """

    BINDINGS = [("escape", "back", "Back"), ("ctrl+r", "refresh_details", "Refresh")]

    def __init__(self, row):
        super().__init__()
        self.job = row

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="detail-panel"):
            with VerticalScroll(id="detail-scroll"):
                yield Static(_timing_details(self.job), id="detail-summary", markup=False)
            yield Static("Reading task history…", id="detail-note", markup=False)
            yield DataTable(id="detail-tasks", cursor_type="row")
            with Horizontal():
                yield Button("Back", id="detail-back")
                yield Button("Refresh", id="detail-refresh")
        yield Footer()

    def on_mount(self):
        self.query_one(DataTable).add_columns("Attempt", "Step", "Outcome", "Task", "Flow", "Call",
                                             "Duration", "Source", "Observed UTC")
        self.run_worker(self._reload())

    def _read(self):
        if self.job.get("source") in _LOCAL:
            row = local_history.status(self.job["run_id"], self.job.get("scenario_id"),
                                       source=self.job["source"])
            if row is None or _row_key(row) != _row_key(self.job):
                raise ValueError("Local run no longer available")
            return row, local_history.timeline(row)
        path = Path(self.job["job_dir"])
        row = launcher.status(path)
        if row["run_id"] != self.job["run_id"] or row["host_alias"] != self.job["host_alias"]:
            raise ValueError("Job identity changed")
        return row, launcher.timeline(path)

    async def _reload(self):
        button = self.query_one("#detail-refresh", Button)
        note = self.query_one("#detail-note", Static)
        table = self.query_one(DataTable)
        button.disabled = True
        try:
            row, timeline = await asyncio.to_thread(self._read)
            if not table.is_attached:
                return
            self.query_one("#detail-summary", Static).update(_timing_details(row))
            table.clear()
            for event in timeline:
                table.add_row(*(Text(str(event.get(key) or "—")) for key in
                                ("attempt", "step", "status", "task", "flow", "invocation")),
                              _duration(event.get("elapsed_seconds")), Text(event.get("source") or "—"),
                              Text(event.get("time") or "—"))
            if timeline:
                table.move_cursor(row=len(timeline) - 1)
                if row.get("source") in _LOCAL:
                    note.update("Local step history · Read only · Showing the latest 8 MiB of events.")
                else:
                    note.update("Observed times span log markers. Unknown means no result was recorded. Refresh for new events.")
            else:
                note.update("No recorded task history for this build.")
        except (OSError, ValueError, KeyError, TypeError):
            table.clear()
            note.update("Could not read the job history. Refresh to try again.")
        finally:
            button.disabled = False

    def action_refresh_details(self):
        self.query_one("#detail-refresh", Button).press()

    def action_back(self):
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "detail-back":
            self.action_back()
        elif event.button.id == "detail-refresh" and not event.button.disabled:
            self.run_worker(self._reload())


class JobsScreen(Screen):
    """Selecting a row never starts, resumes or deletes any job."""

    BINDINGS = [
        ("escape", "back", "Back"),
        ("ctrl+d", "open_row", "Details"),
        ("ctrl+r", "refresh_jobs", "Refresh"),
    ]

    def action_back(self):
        self.query_one("#jobs-back", Button).press()

    async def action_refresh_jobs(self):
        await self._refresh_jobs()

    DEFAULT_CSS = """
    JobsScreen #jobs-table { height: 1fr; min-height: 4; }
    JobsScreen #jobs-details { height: auto; max-height: 6; }
    JobsScreen Horizontal { height: auto; }
    JobsScreen Button { min-width: 8; width: 1fr; }
    JobsScreen #stop-step { width: 2fr; }
    JobsScreen #jobs-note { height: auto; max-height: 3; color: $warning; }
    JobsScreen.compact #output-panel { padding: 0 1; border: none; }
    JobsScreen.compact Button, JobsScreen.compact Input { padding: 0; border: none; height: 1; min-width: 7; }
    JobsScreen.compact #job-cleanup { width: 14; }
    """

    def __init__(self, paths=(), *, include_local=False):
        super().__init__()
        self.paths = list(paths)
        self.include_local = include_local and not self.paths
        self.rows = {}
        self._display_order = []
        self._display_cells = {}
        self.selection = None
        self.busy = False
        self.refreshing = False
        self.confirming = None
        self.generation = 0

    def action_open_row(self):
        self.query_one("#job-details", Button).press()

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="output-panel"):
            yield Static("Recent builds   ·   Local history for this checkout and isolated jobs on this computer."
                         if self.include_local else "Isolated builds   ·   Closing this view leaves submitted jobs running.")
            yield DataTable(id="jobs-table", cursor_type="row")
            yield Static("Looking for jobs…", id="jobs-details", markup=False)
            yield Static("", id="jobs-note", markup=False)
            with Horizontal():
                yield Input(placeholder="After step # (blank = current)", id="stop-step")
                yield Button("Stop after", id="job-stop", variant="warning")
                yield Button("Clear stop", id="job-clear")
                yield Button("Cancel queued", id="job-cancel")
            with Horizontal():
                yield Button("Back", id="jobs-back")
                yield Button("Details", id="job-details", disabled=True)
                for action, label in (("open", "Open org"), ("recover", "Recover"), ("resume", "Resume"),
                                      ("cleanup", "Release worker")):
                    yield Button(label, id=f"job-{action}", disabled=True)
        yield Footer()

    def on_mount(self):
        self.on_resize()
        self.query_one(DataTable).add_columns("Runner", "Org alias", "State", "Steps", "Phase", "Elapsed",
                                              "Attempt", "Last task", "Heartbeat age", "Updated ago")
        self.set_interval(3, self._refresh_jobs)
        self._buttons()
        self.run_worker(self._refresh_jobs())

    def on_resize(self):
        self.set_class(self.size.height < 27 or self.size.width < 100, "compact")

    def _reset_confirmation(self):
        self.confirming = None
        self.query_one("#jobs-note", Static).update("")
        self.query_one("#stop-step", Input).value = ""

    async def _refresh_jobs(self):
        if self.refreshing or self.busy or self.app.screen is not self:
            return
        table = self.query_one_optional(DataTable)
        if table is None or not table.is_attached:
            return
        self.refreshing = True
        generation = self.generation
        try:
            rows = await asyncio.to_thread(launcher.statuses, self.paths)
            if self.include_local:
                local = await asyncio.to_thread(local_history.statuses)
                rows = sorted([*rows, *local], key=lambda row: row.get("updated") or 0, reverse=True)
            if not table.is_attached or generation != self.generation:
                return
            previous = self.rows.get(self.selection)
            self.rows = {_row_key(r): r for r in rows}
            if self.selection not in self.rows:
                self.selection = next(iter(self.rows), None)
            current = self.rows.get(self.selection)
            if previous and (not current or any(previous.get(key) != current.get(key)
                    for key in ("run_id", "attempt", "status", "actions", "host_alias", "stop_after_step"))):
                self._reset_confirmation()
            rendered = []
            for row in rows:
                runner = _LOCAL.get(row.get("source"))
                alias = row.get("org_alias") if runner else row["host_alias"]
                rendered.append((_row_key(row), (
                    runner or "Isolated", Text(alias or "—"),
                    row["status"] + (" · stale" if row["stale"] else ""),
                    f"{row['steps']}/{row['planned_steps'] or '?'}", Text(row.get("phase") or "—"),
                    _duration(row.get("elapsed_seconds")), str(row.get("attempt") or "—"),
                    Text(row.get("failed_task") or row.get("task") or "—"),
                    _duration(row.get("heartbeat_age_seconds")), _duration(row.get("age_seconds")),
                )))
            order = [key for key, _cells in rendered]
            if order != self._display_order:
                table.clear()
                self._display_order = order
                self._display_cells = {}
                for key, cells in rendered:
                    table.add_row(*cells, key=key)
                    self._display_cells[key] = cells
            else:
                for row_index, (key, cells) in enumerate(rendered):
                    previous_cells = self._display_cells.get(key, ())
                    for column, cell in enumerate(cells):
                        if column >= len(previous_cells) or cell != previous_cells[column]:
                            table.update_cell_at(Coordinate(row_index, column), cell)
                    self._display_cells[key] = cells
            if rows:
                table.move_cursor(row=list(self.rows).index(self.selection))
            self._buttons()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if not table.is_attached or generation != self.generation:
                return
            self.rows.clear()
            self._reset_confirmation()
            table.clear()
            self._display_order = []
            self._display_cells = {}
            self._buttons()
            self.query_one("#jobs-note", Static).update(str(exc))
        finally:
            self.refreshing = False
            if generation != self.generation and not self.busy and table.is_attached:
                self.run_worker(self._refresh_jobs())

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        # Table refresh can queue a transient highlight on the first row.
        index = self.query_one(DataTable).cursor_row
        if not self.busy and 0 <= index < len(self.rows):
            selected = list(self.rows)[index]
            if self.selection != selected:
                self._reset_confirmation()
            self.selection = selected
            self._buttons()

    def _buttons(self):
        row = self.rows.get(self.selection)
        actions = row["actions"] if row and row.get("source") not in _LOCAL else []
        for action in ("stop", "clear", "cancel", "cleanup", "resume", "recover", "open"):
            self.query_one(f"#job-{action}", Button).disabled = (
                self.busy or ("stop" if action == "clear" else action) not in actions)
        self.query_one("#job-details", Button).disabled = self.busy or not row
        self.query_one("#jobs-back", Button).disabled = self.busy
        self.query_one("#stop-step", Input).disabled = self.busy or "stop" not in actions
        self.query_one(DataTable).disabled = self.busy
        empty = "No builds found." if self.include_local else "No isolated jobs found."
        self.query_one("#jobs-details", Static).update(_overview(row) if row else empty)

    async def on_button_pressed(self, event: Button.Pressed):
        if self.busy:
            return
        if event.button.id == "jobs-back":
            self.app.pop_screen()
            return
        row = self.rows.get(self.selection)
        if not row or event.button.disabled:
            return
        action = event.button.id.removeprefix("job-")
        if action == "details":
            self._reset_confirmation()
            self.app.push_screen(JobDetailsScreen(row))
            return
        if row.get("source") in _LOCAL:
            return
        step = self.query_one("#stop-step", Input).value.strip() if action == "stop" else ""
        note = self.query_one("#jobs-note", Static)
        key = (row["run_id"], row["attempt"], action, step)
        if action in ("cleanup", "stop", "clear", "resume", "cancel") and self.confirming != key:
            self.confirming = key
            message = {"cancel": "Cancel this queued job before scratch creation.",
                       "cleanup": "Release worker and lose resume capability. The org stays available.",
                       "resume": "Resume writes on this same scratch org.",
                       "clear": "Clear pending stop.",
                       "stop": f"Pause after {('step ' + step) if step else 'the current step'}. Keep the org."}
            note.update(f"{row['host_alias']} · {message[action]} Press again to confirm.")
            return
        self.confirming = None
        self.busy = True
        self.generation += 1
        self._buttons()
        note.update("Working…")
        try:
            await asyncio.to_thread(_action, row, action, step)
            note.update("Request sent. Wait for the harness to confirm." if action in ("stop", "clear") else "Action submitted.")
        except Exception as exc:
            note.update(str(exc))
        finally:
            self.busy = False
            await self._refresh_jobs()
