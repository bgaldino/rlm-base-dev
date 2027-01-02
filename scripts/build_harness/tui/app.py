"""Textual application for the RLM Build Manager."""

from __future__ import annotations

import asyncio
import json
import queue
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import traceback
from contextlib import suppress
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Checkbox, Collapsible, DataTable, Footer, Header, Input, Label, RichLog, Static

from scripts.build_harness.harness.config import compose_flags, org_command_root
from scripts.build_harness.harness.execution import INTERRUPT_GRACE_SECONDS, interrupts_held
from scripts.build_harness.harness.failure import scratch_delete_environment, scratch_delete_outcome
from scripts.build_harness.harness.io import now_utc
from scripts.build_harness.harness.scenario_runner import scratch_delete_blocked
from scripts.build_harness.tui.runner import ROOT as REPO_ROOT
from scripts.build_harness.tui.runner import load_tui_config, run_build
from scripts.build_harness.tui.form_scroll import FormScroll
from scripts.build_harness.tui.pickers import HubField
from scripts.build_harness.tui.flag_editor import FlagEditorScreen
from scripts.build_harness.tui.state import BuildConfig, OrgShape, PrepareStepView, RunEvent, RunEventKind
from scripts.build_harness.tui.widgets.progress_format import format_step_label

DEFAULT_SETTINGS_FILE = Path(__file__).with_name("settings.json")
LOCAL_SETTINGS_FILE = Path(__file__).with_name("settings.local.json")
# One compact-layout threshold for the whole app: BuildManagerApp sets the `compact` class
# on itself, and app.tcss keys every screen's compact rules off it.
COMPACT_LAYOUT_WIDTH = 100
COMPACT_LAYOUT_HEIGHT = 28
TUI_RUNS_ROOT = REPO_ROOT / ".harness" / "tui-runs"
CCI_UI_COMMAND_TIMEOUT_SECONDS = 60
# With more events than this waiting, output lines are counted, not shown, so that the window keeps up.
MAX_LINES_BEHIND = 2000
RUN_RESULTS = {RunEventKind.RUN_SUCCEEDED, RunEventKind.RUN_FAILED, RunEventKind.RUN_CANCELLED}
STOPPING_MESSAGE = (
    "Stopping the running step so that it can clean up. This ends when it is done, usually within a few "
    f"seconds. A step that has not ended after {INTERRUPT_GRACE_SECONDS:.0f} seconds is killed."
)
CLEANUP_MESSAGE = "Finishing the last build's cleanup. Deleting its scratch org can take a few minutes."


def _path_safe_alias_fragment(alias: str) -> str:
    """Normalize aliases for filesystem-safe run id fragments."""
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "-", alias).strip("-")
    return normalized or "org"


def _validate_alias_and_days(alias: str, days_raw: str) -> Optional[str]:
    if not alias:
        return "Org alias is required."
    if len(alias) > 60:
        return "Org alias must be 60 chars or fewer."
    if alias in {".", ".."} or "/" in alias or "\\" in alias or ".." in alias:
        return "Org alias cannot include path separators or traversal segments."
    try:
        days = int(days_raw)
    except ValueError:
        return "Days must be an integer."
    if days < 1 or days > 30:
        return "Days must be between 1 and 30."
    return None


def _generate_default_alias(shape_name: str) -> str:
    """Generate a valid, low-collision scratch alias."""
    normalized_shape = re.sub(r"[^a-z0-9-]", "-", shape_name.lower()).strip("-")
    normalized_shape = re.sub(r"-{2,}", "-", normalized_shape) or "org"
    alias_prefix = f"{normalized_shape}-tui"
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    suffix = "".join(secrets.choice(alphabet) for _ in range(4))
    return f"{alias_prefix}-{suffix}"[:60]


def _load_tui_settings() -> Dict[str, object]:
    """Load settings.json defaults with optional local override precedence."""
    combined: Dict[str, object] = {}
    for path in (DEFAULT_SETTINGS_FILE, LOCAL_SETTINGS_FILE):
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(payload, dict):
            combined.update(payload)
    return combined


def _save_tui_settings(settings: Dict[str, object]) -> Optional[str]:
    """Persist local TUI settings and return an error message on failure."""
    try:
        LOCAL_SETTINGS_FILE.write_text(f"{json.dumps(settings, indent=2)}\n", encoding="utf-8")
    except OSError as exc:
        return str(exc)
    return None


def _parse_theme_mode(settings: Dict[str, object]) -> str:
    raw = str(settings.get("theme_mode", "auto")).strip().lower()
    return raw if raw in {"auto", "light", "dark"} else "auto"


def _parse_bool_setting(settings: Dict[str, object], key: str, default: bool = True) -> bool:
    raw = settings.get(key, default)
    if isinstance(raw, bool):
        return raw
    normalized = str(raw).strip().lower()
    if normalized in {"0", "false", "no", "off"}:
        return False
    if normalized in {"1", "true", "yes", "on"}:
        return True
    return default


def _safe_git_sha() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


class PersistentRunLogger:
    """Write TUI run artifacts to disk for later comparison/debugging."""

    def __init__(
        self,
        *,
        config: BuildConfig,
        settings_snapshot: Dict[str, object],
        effective_flags: Dict[str, Any],
    ) -> None:
        self._lock = threading.Lock()
        self._closed = False
        self._config = config
        self._effective_flags = dict(effective_flags)
        self._started_at = now_utc()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        # Append a short random suffix so two runs started in the same second
        # with the same alias get distinct run_ids (and distinct run_dirs)
        # instead of silently colliding under the second-granularity timestamp.
        suffix = secrets.token_hex(3)
        self.run_id = f"tui-{stamp}-{_path_safe_alias_fragment(config.org_alias)}-{suffix}"
        self.run_dir = TUI_RUNS_ROOT / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)

        self.events_path = self.run_dir / "events.jsonl"
        self.output_path = self.run_dir / "command-output.log"
        self.summary_path = self.run_dir / "run_summary.json"
        self.manifest_path = self.run_dir / "run_manifest.json"

        manifest = {
            "run_id": self.run_id,
            "source": "tui",
            "started_at": self._started_at,
            "repo_root": str(REPO_ROOT),
            "git_sha": _safe_git_sha(),
            "config": {
                "org_shape": config.org_shape,
                "org_alias": config.org_alias,
                "days": config.days,
                "flag_overrides": dict(config.flag_overrides),
                "effective_flags": dict(self._effective_flags),
            },
            "settings": dict(settings_snapshot),
        }
        self.manifest_path.write_text(f"{json.dumps(manifest, indent=2)}\n", encoding="utf-8")

    def record_event(self, event: RunEvent) -> None:
        payload: Dict[str, Any] = {
            "timestamp": now_utc(),
            "kind": event.kind.value,
            "payload": event.payload,
        }
        with self._lock:
            if self._closed:
                return
            with self.events_path.open("a", encoding="utf-8") as handle:
                handle.write(f"{json.dumps(payload, sort_keys=True)}\n")
            if event.kind == RunEventKind.COMMAND_OUTPUT:
                line = str(event.payload.get("line", ""))
                if line:
                    with self.output_path.open("a", encoding="utf-8") as handle:
                        handle.write(f"{line}\n")

    def finalize(
        self,
        *,
        status: str,
        total_steps: int,
        completed_steps: int,
        elapsed_seconds: float,
        terminal_payload: Dict[str, object],
    ) -> None:
        with self._lock:
            if self._closed:
                return
            summary = {
                "run_id": self.run_id,
                "status": status,
                "started_at": self._started_at,
                "finished_at": now_utc(),
                "config": {
                    "org_shape": self._config.org_shape,
                    "org_alias": self._config.org_alias,
                    "days": self._config.days,
                    "flag_overrides": dict(self._config.flag_overrides),
                    "effective_flags": dict(self._effective_flags),
                },
                "progress": {
                    "completed_steps": completed_steps,
                    "total_steps": total_steps,
                    "elapsed_seconds": round(elapsed_seconds, 3),
                },
                "terminal_event_payload": terminal_payload,
                "artifacts": {
                    "events": self.events_path.name,
                    "command_output": self.output_path.name,
                    "manifest": self.manifest_path.name,
                },
            }
            self.summary_path.write_text(f"{json.dumps(summary, indent=2)}\n", encoding="utf-8")
            self._closed = True


class OrgSelectionScreen(Screen[None]):
    """Wizard step 1: choose org shape."""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="wizard-panel"):
            yield Static("Step 1 of 4: Select Scratch Org Shape", classes="section-title")
            yield DataTable(id="shape-table")
            with Horizontal(id="wizard-actions"):
                yield Button("Back", id="back-button")
                yield Button("Next", id="next-button", variant="success")
                yield Static("", id="layout-indicator")
                yield Static("", id="actions-spacer")
                yield Button("Exit", id="exit-button", variant="error")
        yield Footer()

    def on_data_table_row_selected(self, _event: DataTable.RowSelected) -> None:
        self.query_one("#next-button", Button).press()

    def on_mount(self) -> None:
        table = self.query_one("#shape-table", DataTable)
        table.cursor_type = "row"
        table.add_columns("shape", "config_file", "default_days")
        default_row = 0
        for idx, shape in enumerate(self.app.org_shapes):
            if shape.name == self.app.default_org_shape:
                default_row = idx
            table.add_row(shape.name, shape.config_file, str(shape.days), key=shape.name)
        table.move_cursor(row=default_row, column=0)
        self._apply_responsive_layout()

    def on_resize(self, _: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        table = self.query_one("#shape-table", DataTable)
        actions = self.query_one("#wizard-actions", Horizontal)
        indicator = self.query_one("#layout-indicator", Static)
        compact = self.app.is_compact_layout() and self.app.size.height >= 24
        actions.set_class(compact, "wizard-actions-compact")
        indicator.update("Compact Layout")
        indicator.set_class(compact, "layout-indicator-visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "exit-button":
            self.app.exit()
            return
        if event.button.id == "back-button":
            self.app.switch_screen(RunnerChoiceScreen())
            return
        if event.button.id != "next-button":
            return
        table = self.query_one("#shape-table", DataTable)
        row_index = table.cursor_row
        if row_index is None:
            self.notify("Select an org shape first.", severity="warning")
            return
        row = table.get_row_at(row_index)
        self.app.selected_shape = str(row[0])
        selected = next((shape for shape in self.app.org_shapes if shape.name == self.app.selected_shape), None)
        if selected:
            self.app.alias = _generate_default_alias(selected.name)
            self.app.days = selected.days
        self.app.push_screen(AliasDaysScreen())


class RunnerChoiceScreen(Screen[None]):
    """Choose a runner, check isolated setup or return to previous jobs."""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="wizard-panel"):
            with Vertical(id="build-home"):
                yield Static("RLM Build Manager", classes="section-title")
                with Horizontal(classes="home-row"):
                    yield Button("Local build", id="local-runner", variant="primary")
                    yield Button("Isolated build", id="isolated-runner", variant="success")
                with Horizontal(classes="home-row", id="build-options"):
                    yield Static("Build one org in this checkout with local CCI. No Docker needed.")
                    yield Static("Build one or more orgs in Docker. Choose source, flags and Hub per job.")
                with Horizontal(classes="home-row"):
                    yield Button("Check setup", id="check-setup")
                    yield Button("Isolated builds", id="home-recent")
                    yield Button("Exit", id="exit-button")
                with Horizontal(classes="home-row", id="home-info"):
                    yield Static("Check Docker and Dev Hub capacity.", id="setup-result", markup=False)
                    yield Static("See isolated builds on this computer.", id="recent-info")
                    yield Static("Isolated builds keep running.", id="exit-info")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "exit-button":
            self.app.exit()
        elif event.button.id == "local-runner":
            self.app.load_local_configuration()
        elif event.button.id == "isolated-runner":
            from .isolated_wizard import IsolatedWizardScreen
            self.app.push_screen(IsolatedWizardScreen())
        elif event.button.id == "check-setup":
            from .setup_screen import SetupScreen
            self.app.push_screen(SetupScreen())
        elif event.button.id == "home-recent":
            from .isolated_dashboard import JobsScreen
            self.app.push_screen(JobsScreen())


class AliasDaysScreen(Screen[None]):
    """Wizard step 2: set alias and days."""

    BINDINGS = [("escape", "back", "Back")]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="wizard-panel"):
            yield Static("Step 2 of 4: Alias and Scratch Duration", classes="section-title")
            with FormScroll(id="alias-days-fields"):
                yield Label("Org alias")
                yield Input(id="alias-input", placeholder="e.g. dev-myfeature")
                yield Label("Scratch org days")
                yield Input(id="days-input")
                yield Label("Dev Hub")
                yield HubField(self.app.dev_hub, id="local-hub-field")
                yield Static("", id="alias-days-error")
            with Horizontal(id="wizard-actions"):
                yield Button("Back", id="back-button")
                yield Button("Next", id="next-button", variant="success")
                yield Static("", id="layout-indicator")
                yield Static("", id="actions-spacer")
                yield Button("Exit", id="exit-button", variant="error")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#alias-input", Input).value = self.app.alias
        self.query_one("#days-input", Input).value = str(self.app.days)
        self._apply_responsive_layout()

    def action_back(self) -> None:
        self.app.pop_screen()

    def on_resize(self, _: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        actions = self.query_one("#wizard-actions", Horizontal)
        indicator = self.query_one("#layout-indicator", Static)
        compact = self.app.is_compact_layout() and self.app.size.height >= 24
        actions.set_class(compact, "wizard-actions-compact")
        indicator.update("Compact Layout")
        indicator.set_class(compact, "layout-indicator-visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "exit-button":
            self.app.exit()
            return
        if event.button.id == "back-button":
            self.app.pop_screen()
            return
        if event.button.id != "next-button":
            return

        alias = self.query_one("#alias-input", Input).value.strip()
        days_raw = self.query_one("#days-input", Input).value.strip()
        error = _validate_alias_and_days(alias, days_raw)
        if error:
            self.query_one("#alias-days-error", Static).update(error)
            return

        dev_hub = self.query_one("#hub-input", Input).value.strip()
        if not dev_hub:
            self.query_one("#alias-days-error", Static).update("Dev Hub alias is required.")
            return

        self.app.alias = alias
        self.app.days = int(days_raw)
        self.app.dev_hub = dev_hub
        self.app.push_screen(FlagOverridesScreen(self.app), self._flags_done)

    def _flags_done(self, overrides: Dict[str, bool] | None) -> None:
        if overrides is None:
            return
        self.app.flag_overrides = overrides
        self.app.start_build_and_show_output()


class FlagOverridesScreen(FlagEditorScreen):
    """Local wizard adapter for the shared searchable flag editor."""

    def __init__(self, manager) -> None:
        baseline = dict(manager.bool_flags)
        super().__init__(
            heading="Step 3 of 4: Runtime Flag Overrides",
            cancel=("Back", "flag-back"),
            submit=("Start Build", "flag-start"),
            data={
                "baseline": baseline,
                "values": {**baseline, **manager.flag_overrides},
                "non_boolean": {},
                "groups": manager.flag_groups,
                "descriptions": dict(manager.flag_comments),
            },
        )


class OutputScreen(Screen[None]):
    """Wizard step 4: execution output with live progress."""

    def __init__(self, *, config: BuildConfig) -> None:
        super().__init__()
        self.config = config
        self.step_views: Dict[int, PrepareStepView] = {}
        self._step_column_keys: tuple[object, ...] = ()
        self._running_step_started_at: Dict[int, float] = {}

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="output-panel"):
            yield Static("Step 4 of 4: Build Output", classes="section-title")
            yield Static("Starting...", id="run-status")
            yield Static(self._format_run_config(self.config), id="run-config")
            yield Static("", id="run-banner")
            yield Static("Total Elapsed: 0.0s", id="elapsed")
            yield Static("Current: startup", id="current-step")
            yield DataTable(id="step-table")
            yield RichLog(id="log", wrap=True, highlight=True, markup=False)
            with Horizontal(id="output-actions"):
                yield Button("Stop Build", id="stop-button", variant="warning")
                yield Button("Open Org", id="open-org-button")
                yield Static("", id="layout-indicator")
                yield Static("", id="actions-spacer")
                yield Button("Exit", id="exit-button", variant="error")
        yield Footer()

    def on_mount(self) -> None:
        if self.app.return_code is not None:
            return  # the app is ending, and Textual has left out the controls that were not built yet
        table = self.query_one("#step-table", DataTable)
        table.cursor_type = "row"
        self._step_column_keys = table.add_columns("step", "target", "status", "duration", "detail")
        self.set_interval(0.2, self._refresh_elapsed)
        self._apply_responsive_layout()
        self._set_stop_button_mode(is_running=True)

    def on_resize(self, _: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        table = self.query_one("#step-table", DataTable)
        log = self.query_one("#log", RichLog)
        banner = self.query_one("#run-banner", Static)
        actions = self.query_one("#output-actions", Horizontal)
        indicator = self.query_one("#layout-indicator", Static)
        compact = self.app.is_compact_layout()
        banner_height = 3 if banner.has_class("banner-visible") else 0
        available = max(6, self.app.size.height - 20 - banner_height)
        table_height = min(12, max(3, available // 3))
        log_height = available - table_height
        if log_height < 3:
            deficit = 3 - log_height
            table_height = max(3, table_height - deficit)
            log_height = available - table_height
        table.styles.height = table_height
        log.styles.height = log_height
        actions.set_class(compact, "wizard-actions-compact")
        indicator.update("Compact Layout")
        indicator.set_class(compact, "layout-indicator-visible")

    def _refresh_elapsed(self) -> None:
        sampled_now = time.monotonic()
        elapsed = self.app.elapsed_seconds(sampled_now=sampled_now)
        self.query_one("#elapsed", Static).update(f"Total Elapsed: {self._format_duration(elapsed)}")
        self._refresh_running_step_durations(sampled_now=sampled_now)

    @staticmethod
    def _format_duration(seconds_total: float) -> str:
        if seconds_total < 60:
            return f"{seconds_total:.1f}s"
        minutes = int(seconds_total // 60)
        seconds = int(seconds_total % 60)
        return f"{minutes}m {seconds:02d}s"

    @staticmethod
    def _format_run_config(config: BuildConfig) -> str:
        return f"Org Shape: {config.org_shape} | Alias: {config.org_alias} | Days: {config.days}"

    def _refresh_running_step_durations(self, *, sampled_now: float) -> None:
        if not self._running_step_started_at or len(self._step_column_keys) < 4:
            return
        table = self.query_one("#step-table", DataTable)
        duration_key = self._step_column_keys[3]
        for step_number, started_at in list(self._running_step_started_at.items()):
            view = self.step_views.get(step_number)
            if view is None or view.status != "running":
                self._running_step_started_at.pop(step_number, None)
                continue
            elapsed = max(0.0, sampled_now - started_at)
            view.duration_seconds = elapsed
            try:
                table.update_cell(f"step-{step_number}", duration_key, self._format_duration(elapsed))
            except Exception:
                continue

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "exit-button":
            self.app.action_safe_exit()
            return
        if event.button.id == "stop-button":
            if self.app.is_building():
                self.app.request_stop()
                event.button.disabled = True
                self.query_one("#run-status", Static).update("Stopping")
                self.query_one("#log", RichLog).write(STOPPING_MESSAGE)
                return
            if self.app.is_run_active():
                self.app.notify(CLEANUP_MESSAGE)
                return
            if self.app.has_events_waiting():
                return  # the window shows the result in a moment
            self.app.start_new_build_flow()
            return
        if event.button.id == "open-org-button":
            self.app.open_org_in_browser(self.config.org_alias)
            return

    def handle_event(self, event: RunEvent) -> None:
        log = self.query_one("#log", RichLog)
        status = self.query_one("#run-status", Static)
        current = self.query_one("#current-step", Static)
        table = self.query_one("#step-table", DataTable)
        payload = event.payload

        if event.kind == RunEventKind.RUN_STARTED:
            status.update(self.app.status_label_running())
            log.write(
                f"Build started: shape={self.config.org_shape} alias={self.config.org_alias} days={self.config.days}"
            )
            return

        if event.kind == RunEventKind.COMMAND_STARTED:
            current.update(f"Current: {payload.get('step_label', 'command')}")
            log.write(f"$ {payload.get('command', '')}")
            return

        if event.kind == RunEventKind.COMMAND_OUTPUT:
            line = payload.get("line", "")
            if line:
                log.write(str(line))
            return

        if event.kind in {
            RunEventKind.STEP_STARTED,
            RunEventKind.STEP_SKIPPED,
            RunEventKind.STEP_SUCCEEDED,
            RunEventKind.STEP_FAILED,
        }:
            self._handle_step_event(event.kind, payload, table, current, status)
            return

        if event.kind == RunEventKind.RUN_SUCCEEDED:
            status.update(self.app.status_label_success())
            log.write(str(payload.get("message", "Build completed.")))
            self._show_run_banner("BUILD SUCCEEDED", "banner-success")
            self._set_stop_button_mode(is_running=False)
            return

        if event.kind == RunEventKind.RUN_FAILED:
            status.update("Failed")
            failure = payload.get("failure_signature", "")
            message = payload.get("message", "Run failed.")
            log.write(f"{message} :: {failure}" if failure else str(message))
            traceback_text = str(payload.get("traceback", "")).strip()
            if traceback_text:
                for line in traceback_text.splitlines():
                    log.write(line)
            self._show_run_banner("BUILD FAILED", "banner-failed")
            self._set_stop_button_mode(is_running=False)
            return

        if event.kind == RunEventKind.RUN_CANCELLED:
            status.update("Cancelled")
            log.write(str(payload.get("message", "Run cancelled.")))
            if self.app.stop_warning:  # its text is in the output already
                self._show_run_banner("BUILD CANCELLED, BUT NOT CLEANLY: READ THE END OF THE OUTPUT", "banner-failed")
            else:
                self._show_run_banner("BUILD CANCELLED", "banner-cancelled")
            self._set_stop_button_mode(is_running=False)
            return

    def _handle_step_event(
        self,
        kind: RunEventKind,
        payload: Dict[str, object],
        table: DataTable,
        current: Static,
        status: Static,
    ) -> None:
        if kind == RunEventKind.STEP_STARTED:
            step_number = int(payload["step_number"])
            self._running_step_started_at[step_number] = time.monotonic()
            self._upsert_step(
                table,
                PrepareStepView(
                    step_number=step_number,
                    target_type=str(payload["target_type"]),
                    target_name=str(payload["target_name"]),
                    when=payload.get("when"),
                    status="running",
                ),
            )
            current.update(
                f"Current: {format_step_label(int(payload['step_number']), str(payload['target_type']), str(payload['target_name']))}"
            )
            status.update(self.app.status_label_running())
            return

        step_number = int(payload["step_number"])
        if kind == RunEventKind.STEP_SKIPPED:
            self._upsert_step(
                table,
                PrepareStepView(
                    step_number=step_number,
                    target_type=str(payload["target_type"]),
                    target_name=str(payload["target_name"]),
                    when=payload.get("when"),
                    status="skipped",
                    detail="when=false",
                ),
            )
            self._set_step_status(table, step_number, "skipped", 0.0, "when=false")
            status.update(self.app.status_label_running())
            return

        if kind == RunEventKind.STEP_SUCCEEDED:
            duration = float(payload.get("duration_seconds", 0.0))
            self._set_step_status(table, step_number, "success", duration, "")
            status.update(self.app.status_label_running())
            return

        if kind == RunEventKind.STEP_FAILED:
            duration = float(payload.get("duration_seconds", 0.0))
            detail = str(payload.get("failure_signature", "failed"))
            self._set_step_status(table, step_number, "failed", duration, detail)

    def _upsert_step(self, table: DataTable, view: PrepareStepView) -> None:
        if view.step_number in self.step_views:
            self._set_step_status(table, view.step_number, view.status, view.duration_seconds, view.detail)
            return
        self.step_views[view.step_number] = view
        table.add_row(
            str(view.step_number),
            f"{view.target_type}:{view.target_name}",
            view.status,
            f"{view.duration_seconds:.1f}s",
            view.detail,
            key=f"step-{view.step_number}",
        )
        self._scroll_step_table_to_bottom(table)

    def _scroll_step_table_to_bottom(self, table: DataTable) -> None:
        if table.row_count <= 0:
            return
        try:
            table.move_cursor(row=table.row_count - 1, column=0)
        except Exception:
            return

    def _show_run_banner(self, text: str, style_class: str) -> None:
        banner = self.query_one("#run-banner", Static)
        banner.update(text)
        banner.set_class(True, "banner-visible")
        banner.set_class(style_class == "banner-success", "banner-success")
        banner.set_class(style_class == "banner-failed", "banner-failed")
        banner.set_class(style_class == "banner-cancelled", "banner-cancelled")
        self._apply_responsive_layout()

    def _set_stop_button_mode(self, *, is_running: bool) -> None:
        button = self.query_one("#stop-button", Button)
        open_org_button = self.query_one("#open-org-button", Button)
        open_org_button.disabled = is_running
        if is_running:
            button.label = "Stop Build"
            button.disabled = False
            button.set_class(False, "new-build-button")
            return
        button.label = "Start New Build"
        button.disabled = False
        button.set_class(True, "new-build-button")

    def _set_step_status(
        self,
        table: DataTable,
        step_number: int,
        status: str,
        duration_seconds: float,
        detail: str,
    ) -> None:
        view = self.step_views.get(step_number)
        if view is None:
            return
        key = f"step-{step_number}"
        view.status = status
        view.duration_seconds = duration_seconds
        view.detail = detail
        if status != "running":
            self._running_step_started_at.pop(step_number, None)
        if len(self._step_column_keys) < 5:
            return
        status_key = self._step_column_keys[2]
        duration_key = self._step_column_keys[3]
        detail_key = self._step_column_keys[4]
        try:
            table.update_cell(key, status_key, status)
            table.update_cell(key, duration_key, f"{duration_seconds:.1f}s")
            table.update_cell(key, detail_key, detail)
        except Exception:
            # Keep run alive even if table state drifts during long-running updates.
            return


class ExitConfirmScreen(Screen[None]):
    """Prompt for optional scratch delete when exiting an active run."""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="wizard-panel"):
            yield Static("Build In Progress", classes="section-title")
            yield Static(
                "A build is still running. Exit now and optionally delete the scratch org?",
                id="exit-confirm-message",
            )
            with Horizontal(id="wizard-actions"):
                yield Button("Back", id="back-button")
                yield Static("", id="layout-indicator")
                yield Static("", id="actions-spacer")
                yield Button("Keep Org and Exit", id="keep-exit-button", variant="warning")
                yield Button("Delete Org and Exit", id="delete-exit-button", variant="error")
                yield Button("Exit", id="leave-button", variant="primary")
        yield Footer()

    def show_stop_warning(self, warning: str) -> None:
        """The step has ended, but not cleanly: only leaving is left, once the person has read why that matters."""
        self.query_one(".section-title", Static).update("The Build Did Not Stop Cleanly")
        self.query_one("#exit-confirm-message", Static).update(Text(warning))
        for button in self.query(Button):
            button.display = button.id == "leave-button"
            button.disabled = not button.display

    def on_mount(self) -> None:
        self.query_one("#leave-button", Button).display = False
        self._apply_responsive_layout()

    def on_resize(self, _: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        actions = self.query_one("#wizard-actions", Horizontal)
        indicator = self.query_one("#layout-indicator", Static)
        compact = self.app.is_compact_layout()
        actions.set_class(compact, "wizard-actions-compact")
        indicator.update("Compact Layout")
        indicator.set_class(compact, "layout-indicator-visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back-button":
            self.app.pop_screen()
            self.app.clean_up_failed_build()  # if it failed while the question was open
            return
        if event.button.id == "leave-button":
            self.app.exit()
            return
        if event.button.id in {"keep-exit-button", "delete-exit-button"}:
            for button in self.query(Button):
                button.disabled = True
            self.query_one("#exit-confirm-message", Static).update(STOPPING_MESSAGE)
            self.app.stop_and_exit(delete_org=event.button.id == "delete-exit-button")


class BuildManagerApp(App[None]):
    """Interactive terminal application to create and build scratch orgs."""

    TITLE = "RLM Build Manager"
    SUB_TITLE = "Scratch Org + prepare_rlm_org"
    BINDINGS = [
        ("ctrl+x", "safe_exit", "Exit"),
        ("escape", "safe_exit", "Exit"),
        Binding("ctrl+q", "quit", "Exit", show=False, priority=True,
                tooltip="Exit the app and return to the command prompt."),
        # Widgets keep their own arrows (text cursor, table rows, menus); only an
        # unhandled arrow moves focus. Enter uses each widget's defaults. Textual's
        # Button binds Enter only, so Space presses a focused button here; a text
        # field still types the space and a table keeps its own keys.
        Binding("space", "press_focused", "Press button", show=False),
        *(Binding(key, f"navigate('{key}')", description, show=False)
          for key, description in (
              ("up", "Previous control"),
              ("down", "Next control"),
              ("left", "Previous button"),
              ("right", "Next button"),
          )),
    ]
    CSS_PATH = "app.tcss"

    def __init__(self) -> None:
        super().__init__()
        self.org_shapes: List[OrgShape] = []
        self.bool_flags: Dict[str, bool] = {}
        self.default_flags: Dict[str, object] = {}
        self.flag_groups: List[tuple[str, List[str]]] = []
        self.flag_comments: Dict[str, str] = {}
        self.settings: Dict[str, object] = {}
        self.persistent_logging_enabled: bool = True
        self.delete_org_on_failure: bool = True
        self.theme_mode: str = "auto"
        self.default_org_shape: str = ""
        self.selected_shape: str = ""
        self.alias: str = ""
        self.days: int = 1
        self.dev_hub: str = ""
        self.flag_overrides: Dict[str, bool] = {}

        self._event_queue: "queue.Queue[RunEvent]" = queue.Queue()
        self._lines_not_shown = 0
        self._stop_event = threading.Event()
        self._runner_thread: Optional[threading.Thread] = None  # the build, and after it the delete of its org
        self._run_started_monotonic: Optional[float] = None
        self._run_finished_monotonic: Optional[float] = None
        self._completed_steps = 0
        self._total_steps = 0
        self._running_step_numbers: set[int] = set()
        self._output_screen: Optional[OutputScreen] = None
        self._run_logger: Optional[PersistentRunLogger] = None
        self._run_logger_lock = threading.Lock()
        self._active_org_alias: str = ""
        self.org_created_in_run = False  # the last build: kept after its result, for the terminal
        self.created_org_id = self.created_sf_alias = ""  # of that org, as they were at signup
        self.delete_check_matched = False  # whether the alias still named that org when its delete was due
        self._exiting = False
        self._exit_org_alias = ""  # the org the exit screen asks about
        self.org_not_deleted = ""  # for the terminal, when the app ends: the last build's org, if it should be gone and is not
        self.org_kept = ""  # for the terminal too: the org that the person chose to keep
        self.not_deleted_reason = ""  # what CumulusCI said about it, if it was asked
        self.stop_warning = ""  # what the last stop left behind; "" when it was clean

    def on_mount(self) -> None:
        # A kill or a closed terminal quits the app, and __main__ then stops the build. An ignored
        # SIGHUP is nohup, which asks to outlive the terminal.
        loop = asyncio.get_running_loop()
        for stop_signal in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
            if signal.getsignal(stop_signal) != signal.SIG_IGN:
                loop.add_signal_handler(stop_signal, self.exit)
        self.settings = _load_tui_settings()
        default_shape_raw = str(self.settings.get("default_org_shape", "")).strip()
        self.theme_mode = _parse_theme_mode(self.settings)
        self.persistent_logging_enabled = _parse_bool_setting(self.settings, "persistent_logging", True)
        self.delete_org_on_failure = _parse_bool_setting(self.settings, "delete_org_on_failure", True)
        self._apply_theme_mode()
        self._apply_compact_class()

        self.set_interval(0.2, self._drain_events)
        self.push_screen(RunnerChoiceScreen())

    def check_action(self, action, parameters):
        if action == "press_focused":
            return isinstance(self.focused, Button) and not self.focused.disabled
        if action != "navigate":
            return super().check_action(action, parameters)
        focus = self.focused
        if not focus or self.screen.is_modal:
            return False
        key, = parameters
        if key in ("left", "right"):
            return isinstance(focus, Button) and isinstance(focus.parent, Horizontal)
        return True

    def action_press_focused(self) -> None:
        """Space activates the focused button, as Enter does."""
        self.focused.press()

    def action_navigate(self, key: str) -> None:
        """Move focus among controls with the arrows a focused widget did not use."""
        focus = self.focused
        if key in ("left", "right"):
            siblings = [item for item in self.screen.focus_chain
                        if item.parent is focus.parent and isinstance(item, Button)]
            if focus in siblings:
                offset = 1 if key == "right" else -1
                siblings[(siblings.index(focus) + offset) % len(siblings)].focus()
        else:
            move = self.screen.focus_next if key == "down" else self.screen.focus_previous
            move("Input, Checkbox, Button, CollapsibleTitle, DataTable")

    def load_local_configuration(self) -> None:
        """Load local CCI settings only after the user chooses the local workflow."""
        try:
            shapes, bool_flags, default_flags, flag_groups, flag_comments = load_tui_config()
        except Exception as exc:
            self.notify(f"Could not load local build settings: {exc}", severity="error", timeout=10)
            return
        self.org_shapes = shapes
        self.bool_flags = bool_flags
        self.default_flags = default_flags
        self.flag_groups = flag_groups
        self.flag_comments = flag_comments
        default_shape_raw = str(self.settings.get("default_org_shape", "")).strip()
        known_shapes = {shape.name for shape in shapes}
        self.default_org_shape = default_shape_raw if default_shape_raw in known_shapes else ""
        self.switch_screen(OrgSelectionScreen())

    def _apply_theme_mode(self) -> None:
        self.set_class(False, "theme-light")
        self.set_class(False, "theme-dark")
        if self.theme_mode == "light":
            self.set_class(True, "theme-light")
            return
        if self.theme_mode == "dark":
            self.set_class(True, "theme-dark")
            return
        is_dark_mode = "-dark-mode" in self.classes or "dark" in self.pseudo_classes
        self.set_class(True, "theme-dark" if is_dark_mode else "theme-light")

    def is_compact_layout(self) -> bool:
        """Width half of the compact threshold, for stacking buttons; see `_apply_compact_class`."""
        return self.size.width < COMPACT_LAYOUT_WIDTH

    def _apply_compact_class(self, size=None) -> None:
        size = size or self.size
        self.set_class(size.width < COMPACT_LAYOUT_WIDTH or size.height < COMPACT_LAYOUT_HEIGHT, "compact")

    def on_resize(self, event: events.Resize) -> None:
        self._apply_compact_class(event.size)

    def start_build_and_show_output(self) -> None:
        if self._runner_thread and self._runner_thread.is_alive():
            return
        if not self.selected_shape:
            self.notify("No org shape selected.", severity="error")
            return
        error = _validate_alias_and_days(self.alias.strip(), str(self.days))
        if error:
            self.notify(error, severity="error")
            return

        self._run_started_monotonic = None
        self._run_finished_monotonic = None
        self._completed_steps = 0
        self._total_steps = 0
        self._running_step_numbers.clear()
        self._stop_event.clear()
        self.stop_warning = ""
        self.org_not_deleted = self.not_deleted_reason = ""  # this build may use the name again
        self.org_created_in_run = False
        self.created_org_id = self.created_sf_alias = ""
        self.delete_check_matched = False
        with self._run_logger_lock:
            self._run_logger = None

        config = BuildConfig(
            org_shape=self.selected_shape,
            org_alias=self.alias.strip(),
            days=self.days,
            flag_overrides=dict(self.flag_overrides),
            dev_hub=self.dev_hub.strip(),
        )
        effective_flags = compose_flags(self.default_flags, self.flag_overrides)
        if self.persistent_logging_enabled:
            try:
                with self._run_logger_lock:
                    self._run_logger = PersistentRunLogger(
                        config=config,
                        settings_snapshot=self.settings,
                        effective_flags=effective_flags,
                    )
            except Exception as exc:
                self.notify(f"Failed to initialize persistent run logging: {exc}", severity="warning")
                with self._run_logger_lock:
                    self._run_logger = None

        output = OutputScreen(config=config)
        self._output_screen = output
        self.push_screen(output)
        self._active_org_alias = config.org_alias

        has_result = threading.Event()

        def _emit(event: RunEvent) -> None:
            if event.kind == RunEventKind.STOP_WARNING:
                self.stop_warning = str(event.payload["message"])
            try:
                _record(event)
            finally:  # the window gets the event even if the thread is ended while it logs it
                self._event_queue.put(event)
                if event.kind in RUN_RESULTS:
                    has_result.set()

        def _record(event: RunEvent) -> None:
            logger: Optional[PersistentRunLogger]
            with self._run_logger_lock:
                logger = self._run_logger
            if logger is not None:
                try:
                    logger.record_event(event)
                except Exception as exc:
                    self._event_queue.put(
                        RunEvent(
                            kind=RunEventKind.COMMAND_OUTPUT,
                            payload={
                                "phase": "logger",
                                "step_number": -1,
                                "line": f"[harness] persistent log write failed: {exc}",
                            },
                        )
                    )
                    with self._run_logger_lock:
                        if self._run_logger is logger:
                            self._run_logger = None

        def _runner() -> None:
            failure = {
                "message": "Build runner stopped unexpectedly before completion.",
                "failure_signature": "runner_thread_exited_without_terminal_event",
            }
            try:
                run_build(config=config, stop_event=self._stop_event, emit=_emit)
            except Exception as exc:
                failure = {
                    "message": "Build runner crashed with an unexpected exception.",
                    "failure_signature": str(exc),
                    "traceback": traceback.format_exc(),
                }
                if has_result.is_set():
                    line = f"[harness] error after the build's result, which stands: {exc!r}"
                    _emit(RunEvent(kind=RunEventKind.COMMAND_OUTPUT, payload={"line": line}))
            finally:
                if not has_result.is_set():
                    _emit(RunEvent(kind=RunEventKind.RUN_FAILED, payload=failure))

        self._runner_thread = threading.Thread(target=_runner, daemon=True)
        self._runner_thread.start()

    def request_stop(self) -> None:
        self._stop_event.set()

    def is_run_active(self) -> bool:
        return self._runner_thread is not None and self._runner_thread.is_alive()

    def is_building(self) -> bool:
        """False once the build's result is known, though its thread may still tidy up for a moment."""
        return self.is_run_active() and self._run_finished_monotonic is None

    def has_events_waiting(self) -> bool:
        return not self._event_queue.empty()

    def stop_run_and_wait(self) -> None:
        """For use after the app ended: stop a build that is still running and wait for its step to clean up.

        Then handle what the window had not: a failed build may still have its org to delete.
        """
        with interrupts_held():
            building = self.is_building()
            if building:
                self.request_stop()
            self._join_runner_thread(STOPPING_MESSAGE if building else CLEANUP_MESSAGE)
            self._drain_events(everything=True)
            self.clean_up_failed_build()  # if it failed while the exit screen was open, and no choice was made
            self._join_runner_thread(CLEANUP_MESSAGE)
            self._drain_events(everything=True)

    def _join_runner_thread(self, message: str) -> None:
        if self.is_run_active():
            with suppress(OSError):  # the terminal may be gone
                print(message, file=sys.stderr, flush=True)
            self._runner_thread.join()

    def stop_and_exit(self, *, delete_org: bool) -> None:
        """Stop the build, then exit. The app stays responsive while the running step cleans up."""
        if self._exiting:
            return
        self._exiting = True
        # Not _active_org_alias: it is cleared if the run ends while the exit screen is open.
        self.org_not_deleted = self._exit_org_alias if delete_org else ""
        self.org_kept = "" if delete_org else self._exit_org_alias
        self.request_stop()
        self._after_runner_thread(partial(self._finish_exit, delete_org=delete_org))

    def _after_runner_thread(self, then: Callable[[], None]) -> None:
        if not self.is_run_active():
            then()
            return

        def _wait() -> None:
            self._runner_thread.join()
            if self.is_running:
                with suppress(RuntimeError):  # it ended just now
                    self.call_from_thread(then)

        threading.Thread(target=_wait, daemon=True).start()

    def _finish_exit(self, *, delete_org: bool) -> None:
        self._drain_events(everything=True)  # whether this run created the org may only be known now
        if delete_org and self._active_org_alias and self.org_created_in_run:
            self._start_delete(self._active_org_alias)
        elif delete_org and self._active_org_alias:
            self.notify(
                f"Skipping delete for '{self._active_org_alias}': org was not created in this run.",
                severity="warning",
            )
        self._after_runner_thread(self._leave)

    def _leave(self) -> None:
        self._drain_events(everything=True)  # how the delete went
        if self.stop_warning and isinstance(self.screen, ExitConfirmScreen):
            self.screen.show_stop_warning(self.stop_warning)
            return
        self.exit()

    def action_safe_exit(self) -> None:
        if self._exiting:
            if self.stop_warning and not self.is_run_active():  # it is on the screen, and stays in the terminal
                self.exit()
            return
        if self.is_building():
            self._exit_org_alias = self._active_org_alias
            self.push_screen(ExitConfirmScreen())
            return
        self._drain_events(everything=True)  # a failed build may still have its org to delete
        self.exit()

    async def action_quit(self) -> None:
        """Ctrl+Q."""
        if not self.is_building():
            self._drain_events(everything=True)
        await super().action_quit()

    def action_help_quit(self) -> None:
        """Use the same wording as the Exit button when Ctrl+C isn't copying text."""
        self.notify("Press [b]Ctrl+X[/b] to exit the app.", title="Exit")

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        """Register custom app actions in the command palette."""
        for command in super().get_system_commands(screen):
            if command.title == "Quit":
                command = SystemCommand("Exit", "Exit the app and return to the command prompt.", self.action_quit)
            yield command
        yield SystemCommand(
            "Set Default Org",
            "Persist the highlighted/current org shape as default",
            self.action_set_default_org,
        )

    def action_set_default_org(self) -> None:
        org_shape = self._get_current_org_shape_for_default()
        if not org_shape:
            self.notify(
                "No org shape available to set. Go to Step 1 and highlight an org shape.",
                severity="warning",
            )
            return
        self.default_org_shape = org_shape
        self.settings["default_org_shape"] = org_shape
        error = _save_tui_settings(self.settings)
        if error:
            self.notify(f"Failed to save default org shape: {error}", severity="error")
            return
        self.notify(f"Default org shape set to '{org_shape}'.")

    def _get_current_org_shape_for_default(self) -> Optional[str]:
        screen = self.screen
        if isinstance(screen, OrgSelectionScreen):
            table = screen.query_one("#shape-table", DataTable)
            row_index = table.cursor_row
            if row_index is not None:
                row = table.get_row_at(row_index)
                return str(row[0])
        if self.selected_shape:
            return self.selected_shape
        return None

    def elapsed_seconds(self, *, sampled_now: Optional[float] = None) -> float:
        if self._run_started_monotonic is None:
            return 0.0
        if self._run_finished_monotonic is not None:
            return max(0.0, self._run_finished_monotonic - self._run_started_monotonic)
        now = sampled_now if sampled_now is not None else time.monotonic()
        return now - self._run_started_monotonic

    def start_new_build_flow(self) -> None:
        """Return from output screen to step 1 for a fresh run."""
        if self.is_run_active():
            return
        self._drain_events(everything=True)  # else they would count for the next run
        self._lines_not_shown = 0
        self._output_screen = None
        self._active_org_alias = ""
        with self._run_logger_lock:
            self._run_logger = None
        self._run_started_monotonic = None
        self._run_finished_monotonic = None
        self._completed_steps = 0
        self._total_steps = 0
        self._running_step_numbers.clear()
        self.flag_overrides = {}
        self.selected_shape = ""
        self.alias = ""

        # Discard the completed local wizard down to its shape selection.
        while len(self.screen_stack) > 1 and not isinstance(self.screen, (OrgSelectionScreen, RunnerChoiceScreen)):
            self.pop_screen()

    def status_label_running(self) -> str:
        if self._stop_event.is_set():  # the events from before the stop may come after it
            return "Stopping"
        running_numerator = self._completed_steps + len(self._running_step_numbers)
        if self._total_steps > 0:
            running_numerator = min(running_numerator, self._total_steps)
        return f"Running ({running_numerator}/{self._total_steps})"

    def status_label_success(self) -> str:
        return f"Success ({self._completed_steps}/{self._total_steps})"

    def _drain_events(self, *, everything: bool = False) -> None:
        """Handle the events that wait, for a moment only: a step can print faster than the window shows it.

        `everything` handles them all, for when the run is over and its output screen is being left. It
        shows none of them: that screen may not be built yet, or be gone.
        """
        output = None if everything else self._output_screen
        if output is not None and not output.is_mounted:
            return  # it is still building its controls: the events wait, in order, for the next tick
        until = time.monotonic() + 0.1
        while everything or time.monotonic() < until:
            try:
                event = self._event_queue.get_nowait()
            except queue.Empty:
                return
            if event.kind == RunEventKind.COMMAND_OUTPUT and (everything or self._event_queue.qsize() > MAX_LINES_BEHIND):
                self._lines_not_shown += 1
                continue
            if self._lines_not_shown and output is not None:
                output.query_one("#log", RichLog).write(
                    f"[harness] {self._lines_not_shown} lines of output are not shown here, for this window to keep up."
                )
            self._lines_not_shown = 0
            if event.kind == RunEventKind.RUN_STARTED:
                self._run_started_monotonic = time.monotonic()
                self._run_finished_monotonic = None
                self._total_steps = int(event.payload.get("total_steps", 0))
                self._completed_steps = 0
                self._running_step_numbers.clear()
            if event.kind == RunEventKind.STEP_STARTED:
                step_number = int(event.payload.get("step_number", -1))
                if step_number > 0:
                    self._running_step_numbers.add(step_number)
            if event.kind in {RunEventKind.STEP_SKIPPED, RunEventKind.STEP_SUCCEEDED, RunEventKind.STEP_FAILED}:
                step_number = int(event.payload.get("step_number", -1))
                if step_number > 0:
                    self._running_step_numbers.discard(step_number)
            if event.kind in {RunEventKind.STEP_SKIPPED, RunEventKind.STEP_SUCCEEDED}:
                self._completed_steps = int(event.payload.get("completed_steps", 0))
            if event.kind == RunEventKind.COMMAND_FINISHED:
                phase = str(event.payload.get("phase", ""))
                step_number = int(event.payload.get("step_number", -1))
                exit_code = int(event.payload.get("exit_code", 1))
                if phase == "create_org" and step_number == 0 and exit_code == 0:
                    self.org_created_in_run = True
            if event.kind == RunEventKind.STEP_SUCCEEDED and "org_id" in event.payload:
                self.created_org_id = str(event.payload["org_id"])
                self.created_sf_alias = str(event.payload["sf_alias"])
            if event.kind == RunEventKind.ORG_DELETE_FINISHED:
                self._handle_delete_finished(**event.payload)
            if event.kind in RUN_RESULTS:
                if self._run_finished_monotonic is not None:
                    continue  # the first result counts
                self._run_finished_monotonic = time.monotonic()
                status = {
                    RunEventKind.RUN_SUCCEEDED: "success",
                    RunEventKind.RUN_FAILED: "failed",
                    RunEventKind.RUN_CANCELLED: "cancelled",
                }[event.kind]
                self._finalize_run_logger(status=status, terminal_payload=event.payload)
                if event.kind == RunEventKind.RUN_FAILED and self.org_created_in_run:
                    self.clean_up_failed_build()
                elif not self._exiting:
                    self._active_org_alias = ""
            if output is not None:
                output.handle_event(event)

    def _finalize_run_logger(self, *, status: str, terminal_payload: Dict[str, object]) -> None:
        with self._run_logger_lock:
            logger = self._run_logger
            self._run_logger = None
        if logger is None:
            return
        elapsed = self.elapsed_seconds()
        try:
            logger.finalize(
                status=status,
                total_steps=self._total_steps,
                completed_steps=self._completed_steps,
                elapsed_seconds=elapsed,
                terminal_payload=terminal_payload,
            )
        except Exception as exc:
            self.notify(f"Failed to finalize persistent run log: {exc}", severity="warning")

    def clean_up_failed_build(self) -> None:
        """Delete the org of a build that failed, or say that it is kept. Once: the alias is cleared with it.

        Not while the exit screen is open, nor after a choice there: that choice decides about the org.
        """
        alias = self._active_org_alias
        asking = self.is_running and any(isinstance(screen, ExitConfirmScreen) for screen in self.screen_stack)
        if not alias or self._run_finished_monotonic is None or asking or self._exiting:
            return
        self._active_org_alias = ""
        if self.delete_org_on_failure:
            self.notify(f"Build failed. Cleaning up scratch org '{alias}'...", severity="warning")
            self.org_not_deleted = alias  # the notice of a failed delete is gone in seconds
            self._start_delete(alias)
        else:
            self.notify(f"Build failed. Scratch org '{alias}' preserved for inspection.", severity="warning")

    def _start_delete(self, alias: str) -> None:
        """Delete the build's org once its thread has ended. It can take minutes, and the window stays usable."""
        build = self._runner_thread

        def _delete() -> None:
            if build is not None:
                build.join()
            self._delete_scratch_org(alias)

        self._runner_thread = threading.Thread(target=_delete, daemon=True)
        self._runner_thread.start()

    def _delete_scratch_org(self, alias: str) -> None:
        """For the runner thread. How it went comes as an event."""
        try:
            with org_command_root(REPO_ROOT) as project:
                blocked = scratch_delete_blocked(project, project, alias, self.created_sf_alias, self.created_org_id)
        except Exception as exc:
            blocked = f"Scratch deletion skipped: {exc}"
        if blocked is not None:
            self._put_delete_finished(alias, "blocked", blocked)
            return
        result = self._run_cci_ui_command(
            ["cci", "org", "scratch_delete", alias],
            action_label=f"scratch_delete for {alias}",
            env=scratch_delete_environment(),
        )
        if result is None:  # which has been said
            self._put_delete_finished(alias, "unanswered", "")
            return

        printed = f"{result.stdout or ''}\n{result.stderr or ''}".splitlines()
        self._put_delete_finished(alias, *scratch_delete_outcome(result.returncode, printed))

    def _put_delete_finished(self, alias: str, outcome: str, reason: str) -> None:
        self._event_queue.put(RunEvent(
            kind=RunEventKind.ORG_DELETE_FINISHED, payload={"alias": alias, "outcome": outcome, "reason": reason}))

    def _handle_delete_finished(self, *, alias: str, outcome: str, reason: str) -> None:
        self.not_deleted_reason = reason
        self.delete_check_matched = outcome != "blocked"
        if outcome == "deleted":
            self._exit_org_alias = self.org_not_deleted = ""
            self.notify(f"Deleted scratch org '{alias}'.")
            return
        if outcome == "unanswered":
            return
        self.notify(
            f"Could not confirm that '{alias}' was deleted: {reason}", severity="warning", markup=False
        )

    def open_org_in_browser(self, alias: str) -> None:
        alias = alias.strip()
        if not alias:
            self.notify("No org alias available to open.", severity="warning")
            return
        result = self._run_cci_ui_command(
            ["cci", "org", "browser", alias],
            action_label=f"org browser for {alias}",
        )
        if result is None:
            return

        if result.returncode == 0:
            self.notify(f"Opened org '{alias}' in browser.")
            return

        combined = (result.stdout or "") + "\n" + (result.stderr or "")
        lines = [line.strip() for line in combined.splitlines() if line.strip()]
        tail = lines[-1] if lines else ""
        message = f"org browser failed for '{alias}'"
        if tail:
            message = f"{message}: {tail}"
        self.notify(message, severity="warning")

    def _run_cci_ui_command(
        self,
        command: List[str],
        *,
        action_label: str,
        env: Optional[Dict[str, str]] = None,
    ) -> Optional[subprocess.CompletedProcess[str]]:
        try:
            with org_command_root(REPO_ROOT) as project:
                return subprocess.run(
                    command,
                    cwd=str(project),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=CCI_UI_COMMAND_TIMEOUT_SECONDS,
                )
        except subprocess.TimeoutExpired:
            self.notify(
                f"{action_label} timed out after {CCI_UI_COMMAND_TIMEOUT_SECONDS}s.",
                severity="warning",
            )
            return None
        except Exception as exc:  # pragma: no cover
            self.notify(f"Failed to run {action_label}: {exc}", severity="error")
            return None

