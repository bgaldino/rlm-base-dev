"""Opt-in isolated job configuration for the existing Build Manager."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import subprocess
from pathlib import Path
from typing import Any

from textual.app import ComposeResult
from textual.content import Content
from textual.coordinate import Coordinate
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual import on
from textual.widgets import Button, Checkbox, Collapsible, DataTable, Footer, Header, Input, Label, Select, Static

from scripts.build_harness.tui.runner import ROOT as REPO_ROOT
from scripts.build_harness.tui.hubs import authorized_hubs, default_hub
from scripts.build_harness.tui.pickers import set_picker_options
from scripts.build_harness.isolated import verification
from scripts.build_harness.isolated.spec import check_host_alias
from scripts.build_harness.isolated.source import _git, _resolve_commit


_PROFILE_PATH = "scripts/build_harness/scenarios.json"


def read_source_file(source: str | Path, ref: str | None, include_local: bool, relative_path: str) -> bytes:
    """Read one known data file without executing code from the selected checkout."""
    if relative_path not in {_PROFILE_PATH, "cumulusci.yml"}:
        raise ValueError("Unexpected build configuration path.")
    root = Path(source).expanduser().resolve(strict=True)
    commit, _branch = _resolve_commit(root, ref or None)
    tree_entry = _git(root, "ls-tree", commit, "--", relative_path).stdout.decode("utf-8", "replace").strip()
    if not tree_entry:
        raise ValueError("Selected source has no configuration file.")
    mode = tree_entry.split(maxsplit=1)[0]
    if mode not in {"100644", "100755"}:
        raise ValueError("Configuration file must be a regular file, not a symlink.")
    payload = _git(root, "show", f"{commit}:{relative_path}").stdout

    if include_local:
        local_path = root / relative_path
        cursor = root
        for part in relative_path.split("/"):
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError("Local configuration path contains a symlink.")
        diff_status = _git(root, "diff", "--quiet", "HEAD", "--", relative_path, check=False).returncode
        if diff_status not in {0, 1}:
            raise ValueError("Could not check local build profile edits.")
        changed = diff_status == 1
        untracked = bool(_git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", relative_path).stdout)
        if changed or untracked:
            if not local_path.is_file():
                raise ValueError("Local configuration file is missing or is not a regular file.")
            payload = local_path.read_bytes()

    return payload


def load_profiles(source: str | Path, ref: str | None = None, include_local: bool = False) -> list[str]:
    """Read scenario names from a selected commit without importing source code."""
    payload = read_source_file(source, ref, include_local, _PROFILE_PATH)
    try:
        document = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not read build profiles: {exc}") from exc
    rows = document.get("scenarios") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Build profile file must contain a scenarios list.")
    names = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("scenario_id"), str):
            name = row["scenario_id"]
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@+-]*", name):
                names.append(name)
    return sorted(set(names), key=str.casefold)


class StateToggle(Checkbox):
    """Keep checkbox input and keyboard behavior, with legible text in both states."""

    def render(self) -> Content:
        state = "● ON " if self.value else "○ OFF"
        return Content.assemble((state, "bold"), "  ", self.label).stylize_before(
            self.get_visual_style("toggle--label")
        )


def _new_alias() -> str:
    return f"iso-{secrets.token_hex(6)}"


def new_draft() -> dict[str, Any]:
    """Return the conservative single-job default used by the isolated wizard."""
    return {
        "host_alias": _new_alias(), "source": str(REPO_ROOT), "ref": None, "include_local": False,
        "scenario_id": "ent-default", "dev_hub": "", "days": 7,
        "shape": None, "overrides": {}, "stop_after_step": None,
    }


def parse_overrides(raw: str) -> dict[str, Any]:
    value = json.loads(raw or "{}")
    if not isinstance(value, dict):
        raise ValueError("Flag overrides must be a JSON object.")
    if any(not isinstance(key, str) or type(item) not in (bool, int, float, str) for key, item in value.items()):
        raise ValueError("Each override must be a string, number, or boolean.")
    return value


class IsolatedWizardScreen(Screen[None]):
    """Configure one isolated job, with optional parallel rows sharing worker settings."""

    def __init__(self) -> None:
        super().__init__()
        self.drafts = [new_draft()]
        self.selected = 0
        self.default_hub = ""
        self._profiles_by_source: dict[tuple[str, str | None, bool], list[str]] = {}
        self._profile_generation = 0
        self._profile_timer = None
        self._verification_error = ""
        try:
            self._verification_profiles = verification.profiles()
        except ValueError as exc:
            self._verification_profiles = {}
            self._verification_error = str(exc)

    BINDINGS = [("ctrl+r", "review", "Check and review")]

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="isolated-panel"):
            with Horizontal(id="isolated-columns"):
                with Vertical(id="job-sidebar"):
                    yield Static("Jobs", classes="column-title")
                    yield DataTable(id="isolated-jobs", cursor_type="row", show_header=False)
                    with Horizontal(id="parallel-options"):
                        yield Label("Max running (1–4)", id="workers-label")
                        yield Input(id="workers-input", type="integer")
                    with Horizontal(id="job-tools"):
                        yield Button("Add", id="add-button")
                        yield Button("Duplicate", id="duplicate-button")
                        yield Button("Remove", id="remove-button")
                with Vertical(id="job-editor"):
                    yield Static(id="settings-title", classes="column-title")
                    with VerticalScroll(id="isolated-fields"):
                        yield Static("Build the latest commit in this folder. Change it only to use another worktree.",
                                     id="source-help")
                        yield self._field("Project folder", "source-input", placeholder=str(REPO_ROOT))
                        yield self._field("Branch or commit", "ref-input", placeholder="Current branch")
                        yield StateToggle("Include uncommitted edits", id="include-local")
                        with Horizontal(classes="job-field"):
                            yield Label("Dev Hub *")
                            yield Input(id="hub-input", placeholder="Enter alias")
                            yield Select([], id="hub-list", prompt="Loading…", compact=True, disabled=True)
                        with Horizontal(classes="job-field"):
                            yield Label("Build profile *")
                            yield Input("ent-default", id="scenario-input")
                            yield Select([], id="profile-list", prompt="Load profiles", compact=True, disabled=True)
                        yield self._field("Org alias", "alias-input", placeholder="Generate at review")
                        yield self._field("Org shape", "shape-input", placeholder="Use profile default")
                        yield self._field("Days *", "days-input", value="7", numeric=True)
                        yield self._field("Stop after step", "stop-input", placeholder="Use profile default", numeric=True)
                        yield Button("Edit flag overrides", id="edit-flags")
                        with Collapsible(title="Advanced flag JSON", id="flag-json"):
                            yield self._field("Overrides", "overrides-input", value="{}",
                                              placeholder='{"large_stx": true}')
                        yield Static("Shared by all jobs", classes="column-title")
                        yield StateToggle("Verify", id="verify")
                        with Horizontal(classes="job-field"):
                            yield Label("Verify profile")
                            choices = [(name, name) for name in self._verification_profiles]
                            if choices:
                                choices.append(("Custom", "custom"))
                            yield Select(choices, id="verify-profile", compact=True, disabled=True,
                                         allow_blank=not choices, prompt="Unavailable",
                                         value=verification.DEFAULT if choices else Select.NULL)
                        yield Static(id="verify-help", markup=False)
                        with Vertical(id="verify-checks"):
                            for key, check in verification.CHECKS.items():
                                label = check.label
                                yield Checkbox(label, id=f"verify-{key}", compact=True)
                        with Collapsible(title="Advanced Docker settings", id="docker-options"):
                            yield self._field("Docker context", "context-input", placeholder="Auto · local Docker")
                            yield self._field("Image ID", "image-input", placeholder="Auto · rlm-base:latest")
            yield Static("", id="isolated-error", markup=False)
            with Horizontal(id="isolated-actions"):
                yield Button("Back", id="back-button")
                yield Button("Recent builds", id="recent-button")
                yield Button("Check and review", id="review-button", variant="success")
        yield Footer()

    @staticmethod
    def _field(label, name, value="", placeholder="", numeric=False):
        return Horizontal(Label(label), Input(value, id=name, placeholder=placeholder,
                                             type="integer" if numeric else "text"), classes="job-field")

    def on_mount(self) -> None:
        self._update_verification()
        table = self.query_one(DataTable)
        table.add_columns("Job", "Profile / Hub")
        settings = self.app.settings
        for key in ("context", "image"):
            self.query_one(f"#{key}-input", Input).value = str(settings.get(f"isolated_{key}", ""))
        self._refresh_rows()
        self._load_row()
        self._adapt_layout()
        self.query_one("#hub-input", Input).focus()
        self.run_worker(self._load_hubs())

    async def _load_hubs(self):
        field = self.query_one("#hub-input", Input)
        picker = self.query_one("#hub-list", Select)
        self.default_hub = await asyncio.to_thread(default_hub)
        if not field.is_attached:
            return
        if self.default_hub:
            for draft in self.drafts:
                if not draft["dev_hub"]:
                    draft["dev_hub"] = self.default_hub
            if not field.value:
                field.value = self.default_hub
            self._refresh_rows()
        options = await asyncio.to_thread(authorized_hubs)
        set_picker_options(picker, options, "Choose Hub" if options else "Enter alias")

    def on_select_changed(self, event: Select.Changed):
        if event.select.id == "hub-list" and isinstance(event.value, str):
            self.query_one("#hub-input", Input).value = event.value
            event.select.clear()
            self._error("")
        elif event.select.id == "profile-list" and isinstance(event.value, str):
            self.query_one("#scenario-input", Input).value = event.value
            event.select.clear()
            self._error("")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "overrides-input" and self.is_mounted:
            try:
                count = str(len(parse_overrides(event.value)))
            except ValueError:
                count = "invalid JSON"
            self.query_one("#edit-flags", Button).label = f"Edit flag overrides ({count})"
        if event.input.id in {"source-input", "ref-input"} and self.is_mounted:
            self._schedule_profile_refresh()
        if event.input.id in {"scenario-input", "hub-input", "shape-input"} and self.is_mounted:
            table = self.query_one(DataTable)
            if table.row_count:
                self._save_row()
                table.update_cell_at(Coordinate(self.selected, 1), self._row_text(self.drafts[self.selected]),
                                     update_width=True)

    @on(Checkbox.Changed, "#include-local")
    def include_local_changed(self, _event: Checkbox.Changed) -> None:
        if self.is_mounted:
            self._schedule_profile_refresh()

    @on(Checkbox.Changed, "#verify")
    @on(Checkbox.Changed, "#verify-checks Checkbox")
    @on(Select.Changed, "#verify-profile")
    def _update_verification(self) -> None:
        enabled = self.query_one("#verify", Checkbox).value
        picker = self.query_one("#verify-profile", Select)
        picker.disabled = not enabled or bool(self._verification_error)
        custom = enabled and picker.value == "custom"
        self.query_one("#verify-checks").display = custom
        help_text = "Host identity and readiness checks always run."
        if enabled and self._verification_error:
            help_text = self._verification_error
        elif custom:
            help_text = "Select one or more additional checks."
        elif enabled:
            checks = self._verification_profiles[picker.value]["checks"]
            help_text = "Additional checks · " + ", ".join(verification.CHECKS[key].label for key in checks)
        self.query_one("#verify-help", Static).update(help_text)
        self._error("")

    def _verification_plan(self):
        if not self.query_one("#verify", Checkbox).value:
            return None
        if self._verification_error:
            raise ValueError(self._verification_error)
        name = self.query_one("#verify-profile", Select).value
        if name == "custom":
            selected = [key for key in verification.CHECKS if self.query_one(f"#verify-{key}", Checkbox).value]
            if not selected:
                raise ValueError("Select one or more verification checks.")
            return verification.plan("custom", selected)
        return self._verification_profiles[name]

    def _schedule_profile_refresh(self) -> None:
        self._profile_generation += 1
        generation = self._profile_generation
        if self.is_mounted:
            picker = self.query_one("#profile-list", Select)
            picker.disabled = True
            picker.prompt = "Loading…"
        if self._profile_timer is not None:
            self._profile_timer.stop()
        self._profile_timer = self.set_timer(0.35, lambda: self.run_worker(self._load_profiles(generation)))

    async def _load_profiles(self, generation: int) -> None:
        # A screen can still be mounted while its children are being removed.
        picker = self.query_one_optional("#profile-list", Select)
        if picker is None or not picker.is_attached or generation != self._profile_generation:
            return
        source = self.query_one("#source-input", Input).value.strip() or str(REPO_ROOT)
        ref = self.query_one("#ref-input", Input).value.strip() or None
        include_local = self.query_one("#include-local", Checkbox).value
        key = (source, ref, include_local)
        try:
            options = await asyncio.to_thread(load_profiles, source, ref, include_local)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            options, error = [], True
        else:
            error = False
        prompt = "Choose profile" if options else ("Profiles unavailable" if error else "No profiles found")
        if generation != self._profile_generation or not set_picker_options(picker, options, prompt):
            return
        if error:
            self._profiles_by_source.pop(key, None)
        else:
            self._profiles_by_source[key] = options

    def on_resize(self) -> None:
        if self.is_mounted:
            self._adapt_layout()

    def _adapt_layout(self) -> None:
        self.set_class(self.size.width < 94, "stacked")
        self.set_class(self.size.height < 28 or self.size.width < 94, "compact-form")
        self.set_class(self.size.width < 64, "small-form")

    def _refresh_rows(self) -> None:
        self.query_one("#parallel-options").display = len(self.drafts) > 1
        workers = self.query_one("#workers-input", Input)
        workers.placeholder = f"Auto ({min(len(self.drafts), 4)})"
        if len(self.drafts) == 1:
            workers.value = ""
        table = self.query_one(DataTable)
        table.clear()
        for index, draft in enumerate(self.drafts):
            table.add_row(f"Job {index + 1}", self._row_text(draft), key=str(index))
        table.move_cursor(row=self.selected)
        self.query_one("#remove-button", Button).disabled = len(self.drafts) == 1

    @staticmethod
    def _row_text(draft):
        from rich.text import Text
        return Text(f"{draft['shape'] or draft['scenario_id']} · {draft['dev_hub'] or 'Choose Hub'}")

    def _save_row(self) -> None:
        def value(name):
            return self.query_one(f"#{name}-input", Input).value.strip()
        self.drafts[self.selected].update(
            source=value("source") or str(REPO_ROOT), ref=value("ref") or None,
            include_local=self.query_one("#include-local", Checkbox).value,
            scenario_id=value("scenario"), dev_hub=value("hub"), host_alias=value("alias") or None,
            days=value("days"), shape=value("shape") or None, overrides=value("overrides"),
            stop_after_step=value("stop") or None,
        )

    def _load_row(self) -> None:
        draft = self.drafts[self.selected]
        self.query_one("#settings-title", Static).update(
            f"Job {self.selected + 1} settings   ·   * Required, others optional"
        )
        for name, key in (("source", "source"), ("ref", "ref"), ("scenario", "scenario_id"),
                          ("hub", "dev_hub"), ("alias", "host_alias"), ("days", "days"), ("shape", "shape"),
                          ("overrides", "overrides"), ("stop", "stop_after_step")):
            value = draft[key]
            field = self.query_one(f"#{name}-input", Input)
            field.value = json.dumps(value) if isinstance(value, dict) else str(value or "")
            field.cursor_position = 0
        self.query_one("#include-local", Checkbox).value = draft["include_local"]
        self.query_one("#isolated-fields").scroll_home(animate=False)
        if self.is_mounted:
            self._schedule_profile_refresh()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        table = self.query_one(DataTable)
        row = table.cursor_row
        if row != self.selected and 0 <= row < len(self.drafts):
            self._save_row()
            self.selected = row
            self._load_row()
            self._error("")

    def _error(self, message, field=None):
        self.query_one("#isolated-error", Static).update(message)
        if field:
            if field == "overrides":
                self.query_one("#flag-json", Collapsible).collapsed = False
            widget = self.query_one(f"#{field}-input", Input)
            # Do one scroll after layout, without competing with animated focus.
            widget.focus(scroll_visible=False)
            widget.scroll_visible(animate=False)

    def action_review(self):
        self._save_row()
        prepared = []
        aliases = set()
        for index, draft in enumerate(self.drafts):
            days = draft["days"]
            step = draft["stop_after_step"]
            try:
                overrides = parse_overrides(draft["overrides"]) if isinstance(draft["overrides"], str) else draft["overrides"]
            except ValueError:
                overrides = None
            alias = draft["host_alias"]
            alias_error = ""
            if alias:
                try:
                    check_host_alias(alias)
                except ValueError as exc:
                    alias_error = str(exc)
                if alias.casefold() in aliases:
                    alias_error = "Choose a different org alias for each job."
                aliases.add(alias.casefold())
            profile_key = (draft["source"], draft["ref"], draft["include_local"])
            known_profiles = self._profiles_by_source.get(profile_key)
            for invalid, field, message in (
                (not draft["dev_hub"], "hub", "Enter the Dev Hub alias used by your Salesforce CLI."),
                (bool(alias_error), "alias", alias_error),
                (not draft["scenario_id"], "scenario", "Enter a build profile such as ent-default."),
                (known_profiles is not None and draft["scenario_id"] not in known_profiles,
                 "scenario", f"Profile {draft['scenario_id']} is missing from the selected source. Choose a listed profile."),
                (not str(days).isdecimal() or not 1 <= int(days) <= 30, "days", "Choose 1–30 days."),
                (step is not None and (not str(step).isdecimal() or int(step) < 1), "stop", "Choose a positive step number."),
                (overrides is None, "overrides", 'Enter JSON flags such as {"large_stx": true}.'),
            ):
                if invalid:
                    if self.selected != index:
                        self.selected = index
                        self.query_one(DataTable).move_cursor(row=index)
                        self._load_row()
                    self._error(f"Job {index + 1} · {message}", field)
                    return
            prepared.append(dict(draft, days=int(days), stop_after_step=int(step) if step else None, overrides=overrides))
        workers = self.query_one("#workers-input", Input).value or str(min(len(prepared), 4))
        if not workers.isdecimal() or not 1 <= int(workers) <= 4:
            self._error("Choose between 1 and 4 workers.", "workers")
            return
        context = self.query_one("#context-input", Input).value.strip()
        image = self.query_one("#image-input", Input).value.strip()
        try:
            plan = self._verification_plan()
        except ValueError as exc:
            self._error(str(exc))
            self.query_one("#verify" if self._verification_error else "#verify-checks Checkbox").focus()
            return
        self._error("")
        from .isolated_dashboard import ReviewScreen
        self.app.push_screen(ReviewScreen(prepared, context=context, image=image, workers=min(int(workers), len(prepared)),
                                         verification=plan))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button = event.button.id
        if button == "back-button":
            self.app.pop_screen()
        elif button == "edit-flags":
            from .isolated_flags import IsolatedFlagsScreen
            self._save_row()
            draft = self.drafts[self.selected]

            def apply_flags(result):
                if result is not None:
                    draft["overrides"] = result
                    self.query_one("#overrides-input", Input).value = json.dumps(result, sort_keys=True)
                    self._error("")

            self.app.push_screen(IsolatedFlagsScreen(draft.copy()), apply_flags)
        elif button == "recent-button":
            from .isolated_dashboard import JobsScreen
            self.app.push_screen(JobsScreen())
        elif button == "review-button":
            self.action_review()
        elif button in {"add-button", "duplicate-button", "remove-button"}:
            self._save_row()
            if button == "add-button":
                self.drafts.append(dict(new_draft(), dev_hub=self.default_hub))
                self.selected = len(self.drafts) - 1
            elif button == "duplicate-button":
                self.drafts.insert(self.selected + 1, dict(self.drafts[self.selected], host_alias=_new_alias()))
                self.selected += 1
            elif len(self.drafts) > 1:
                self.drafts.pop(self.selected)
                self.selected = min(self.selected, len(self.drafts) - 1)
            self._refresh_rows()
            self._load_row()
            self._error("")
