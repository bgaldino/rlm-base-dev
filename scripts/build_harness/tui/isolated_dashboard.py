"""Read-only build review, explicit launch and per-job isolated controls."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import subprocess

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, DataTable, Footer, Header, Input, Static

from scripts.build_harness.isolated import launcher, live, spec
from scripts.build_harness.isolated.live_docker import Docker


def prepare_review(drafts, options):
    """Freeze once. The final button submits these exact jobs, never the drafts."""
    paths, summaries, flags = [], [], []
    for draft in drafts:
        args = dict(draft)
        args["source"] = Path(args["source"]).expanduser()
        if args.get("stop_after_step") is None:
            args.pop("stop_after_step", None)
        directory = spec.prepare_job(jobs_dir=launcher.jobs_root(), **args)
        paths.append(directory)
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
        flags.append(f"Job {len(paths)} · final settings\n" + (directory / 'effective-flags.yml').read_text().strip())
    digests = [launcher.digest(d) for d in paths]
    checks = live.coordinate(paths, action="check", **options)
    if len(checks) != len(paths) or any(row.get("status") != "ready" for row in checks):
        raise ValueError("Admission did not confirm every job")
    return paths, digests, "\n\n".join([*summaries, *flags])


class ReviewScreen(Screen):
    """Creation consent is scoped to a single successful review."""

    DEFAULT_CSS = """
    ReviewScreen #review-scroll { height: 1fr; border: round $primary; padding: 0 1; }
    ReviewScreen #review-header { height: auto; text-style: bold; }
    ReviewScreen #review-actions { height: auto; }
    ReviewScreen #create-jobs { width: 1fr; }
    """

    def __init__(self, drafts, *, context, image, workers, verify_features):
        super().__init__()
        self.drafts = drafts
        self.options = dict(context=context, image=image, workers=workers, verify_rlm=verify_features)
        self.paths = []
        self.digests = []

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="wizard-panel"):
            yield Static("Checking isolated builds…", id="review-header")
            with VerticalScroll(id="review-scroll"):
                yield Static("Capturing source and checking Docker, Hub and scratch capacity. No orgs created.",
                             id="review-details", markup=False)
            yield Static("Only launch trusted code. Each worker receives its selected Dev Hub login.")
            with Horizontal(id="review-actions"):
                yield Button("Back", id="review-back")
                count = len(self.drafts)
                yield Button(f"Create {count} scratch org{'s' if count != 1 else ''}", id="create-jobs",
                             variant="success", disabled=True)
        yield Footer()

    def on_mount(self):
        self.run_worker(self._check())

    async def _check(self):
        try:
            context, image = await asyncio.to_thread(
                Docker.review_defaults, self.options["context"], self.options["image"]
            )
            self.options.update(context=context, image=image)
            paths, digests, review = await asyncio.to_thread(prepare_review, self.drafts, self.options)
        except Exception as exc:
            self.query_one("#review-header", Static).update("Check failed · no orgs created")
            self.query_one("#review-details", Static).update(str(exc))
            return
        self.paths, self.digests = paths, digests
        opts = self.options
        self.query_one("#review-header", Static).update(Text(
            f"Ready  ·  {opts['context']}  ·  {opts['workers']} max running  ·  "
            f"Feature checks {'on' if opts['verify_rlm'] else 'off'}\nImage   {opts['image']}"))
        self.query_one("#review-details", Static).update(review)
        self.query_one("#create-jobs", Button).disabled = False

    async def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "review-back":
            self.app.pop_screen()
        elif event.button.id == "create-jobs" and self.paths and not event.button.disabled:
            event.button.disabled = True
            self.query_one("#review-back", Button).disabled = True
            try:
                await asyncio.to_thread(launcher.submit, self.paths, action="run",
                                        reviewed=self.digests, **self.options)
            except Exception as exc:
                self.query_one("#review-header", Static).update(Text(str(exc)))
                self.query_one("#review-back", Button).disabled = False
                return
            self.app.switch_screen(JobsScreen(self.paths))


def _action(row, operation, step=""):
    path = Path(row["job_dir"])
    current = launcher.status(path)
    if (operation not in current["actions"] or current["attempt"] != row["attempt"]
            or current["host_alias"] != row["host_alias"]):
        raise ValueError("Job changed. Refresh its status before acting.")
    context = current["context"]
    if operation in ("resume", "recover"):
        launcher.submit([path], action=operation, context=context, workers=1)
    elif operation == "open":
        state = json.loads((path / "live.json").read_text())
        host = live.host_sf()
        live.Salesforce(host).verify(row["host_alias"], state["identity"])
        result = subprocess.run([*host, "org", "open", "--target-org", row["host_alias"]],
                                cwd="/", capture_output=True, timeout=90)
        if result.returncode:
            raise ValueError("Could not open the verified host alias")
    elif operation == "cleanup":
        result = live.coordinate([path], action="cleanup", context=context, workers=1)
        if not result[0].get("disposed_at"):
            raise ValueError("Cleanup could not be confirmed. Check worker status.")
    elif operation == "cancel":
        launcher.cancel(path, context=context)
    elif operation == "stop":
        from scripts.build_harness.isolated.stop import request_stop
        if step not in ("", "clear") and (not step.isdecimal() or int(step) < 1):
            raise ValueError("Choose a positive step number or leave blank for current")
        request_stop(path, after_step=int(step) if step.isdecimal() else "current", clear=step == "clear")


class JobsScreen(Screen):
    """Selecting a row never starts, resumes or deletes any job."""

    DEFAULT_CSS = """
    JobsScreen #jobs-table { height: 1fr; min-height: 4; }
    JobsScreen #jobs-details { height: auto; max-height: 7; }
    JobsScreen Horizontal { height: auto; }
    JobsScreen Button { min-width: 8; width: 1fr; }
    JobsScreen #stop-step { width: 2fr; }
    JobsScreen #jobs-note { height: auto; color: $warning; }
    """

    def __init__(self, paths=()):
        super().__init__()
        self.paths = list(paths)
        self.rows = {}
        self.selection = None
        self.busy = False
        self.refreshing = False
        self.confirming = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="output-panel"):
            yield Static("Isolated builds   ·   Closing this view leaves submitted jobs running.")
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
                for action, label in (("open", "Open org"), ("recover", "Recover"), ("resume", "Resume"),
                                      ("cleanup", "Release worker")):
                    yield Button(label, id=f"job-{action}", disabled=True)
        yield Footer()

    def on_mount(self):
        self.query_one(DataTable).add_columns("Salesforce alias", "State", "Steps", "Last task")
        self.set_interval(3, self._refresh_jobs)
        self._buttons()
        self.run_worker(self._refresh_jobs())

    async def _refresh_jobs(self):
        if self.refreshing or self.busy:
            return
        self.refreshing = True
        try:
            rows = await asyncio.to_thread(launcher.statuses, self.paths)
            if not self.is_mounted:
                return
            table = self.query_one(DataTable)
            self.rows = {r["run_id"]: r for r in rows}
            if self.selection not in self.rows:
                self.selection = next(iter(self.rows), None)
            table.clear()
            for row in rows:
                table.add_row(Text(row["host_alias"]), row["status"] + (" · stale" if row["stale"] else ""),
                              f"{row['steps']}/{row['planned_steps'] or '?'}", row["task"] or "—",
                              key=row["run_id"])
            if rows:
                table.move_cursor(row=list(self.rows).index(self.selection))
            self._buttons()
        except (OSError, ValueError) as exc:
            self.rows.clear()
            self.confirming = None
            self.query_one(DataTable).clear()
            self._buttons()
            self.query_one("#jobs-note", Static).update(str(exc))
        finally:
            self.refreshing = False

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        # Table refresh can queue a transient highlight on the first row.
        index = self.query_one(DataTable).cursor_row
        if 0 <= index < len(self.rows):
            selected = list(self.rows)[index]
            if self.selection != selected:
                self.confirming = None
                self.query_one("#jobs-note", Static).update("")
                self.query_one("#stop-step", Input).value = ""
            self.selection = selected
            self._buttons()

    def _buttons(self):
        row = self.rows.get(self.selection)
        actions = row["actions"] if row else []
        for action in ("stop", "clear", "cancel", "cleanup", "resume", "recover", "open"):
            self.query_one(f"#job-{action}", Button).disabled = (
                self.busy or ("stop" if action == "clear" else action) not in actions)
        detail = "No isolated jobs found."
        if row:
            detail = (f"{row['host_alias']}   ·   {row['status']}   ·   Updated {row['age_seconds']}s ago"
                      f"   ·   Host access {'verified' if row['host_verified'] else 'pending'}\n"
                      f"Steps {row['step_seconds']:.0f}s   ·   {row['retries']} retries   ·   "
                      f"RAM {row['ram_mib'] or '—'} MiB   ·   Peak {row['peak_mib'] or '—'} MiB\n"
                      f"{row['job_dir']}")
            if row["status"] == "running" and row.get("stop_after_step"):
                target = row["stop_after_step"]
                detail += "\nPause requested after " + ("current step" if target == "current" else f"step {target}")
            if row["reason"]:
                detail += f"\n{row['reason']}"
            if row.get("paused_after_step") and row["status"] == "paused":
                detail += f"\nPaused after step {row['paused_after_step']}"
        self.query_one("#jobs-details", Static).update(detail)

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
        step = self.query_one("#stop-step", Input).value.strip() if action == "stop" else ""
        if action == "clear":
            action, step = "stop", "clear"
        note = self.query_one("#jobs-note", Static)
        key = (row["run_id"], row["attempt"], action, step)
        if action in ("cleanup", "stop", "resume", "cancel") and self.confirming != key:
            self.confirming = key
            message = {"cancel": "Cancel this queued job before scratch creation.",
                       "cleanup": "Release worker and lose resume capability. The org stays available.",
                       "resume": "Resume writes on this same scratch org.",
                       "stop": "Clear pending stop." if step == "clear" else
                               f"Pause after {('step ' + step) if step else 'the current step'}. Keep the org."}
            note.update(f"{row['host_alias']} · {message[action]} Press again to confirm.")
            return
        self.confirming = None
        self.busy = True
        self._buttons()
        note.update("Working…")
        try:
            await asyncio.to_thread(_action, row, action, step)
            note.update("Request sent. Wait for the harness to confirm." if action == "stop" else "Action submitted.")
        except Exception as exc:
            note.update(str(exc))
        finally:
            self.busy = False
            await self._refresh_jobs()
