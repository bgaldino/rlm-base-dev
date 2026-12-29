"""Per-job feature flag editor for isolated builds."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import yaml
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Input, Label, Static

from scripts.build_harness.harness.config import load_default_flags
from .runner import parse_flag_comments


def load_flag_context(draft: dict[str, Any]) -> dict[str, Any]:
    """Resolve inherited flags from the selected source using trusted host parsers."""
    # Import the narrow data reader lazily to keep this screen independent of wizard startup.
    from .isolated_wizard import read_source_file

    source, ref, local = draft["source"], draft.get("ref"), bool(draft.get("include_local"))
    cci_bytes = read_source_file(source, ref, local, "cumulusci.yml")
    scenarios_bytes = read_source_file(source, ref, local, "scripts/build_harness/scenarios.json")
    try:
        cci = yaml.safe_load(cci_bytes)
        scenarios_doc = json.loads(scenarios_bytes)
    except (yaml.YAMLError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not parse selected build configuration: {exc}") from exc
    defaults = load_default_flags(cci)
    if not all(isinstance(name, str) for name in defaults):
        raise ValueError("Selected project.custom flags must use text names.")
    if any(not re.fullmatch(r"[A-Za-z0-9_]+", name) for name in defaults):
        raise ValueError("Selected project.custom has an unsafe flag name.")
    bool_flags = {name: value for name, value in defaults.items() if type(value) is bool}
    scenarios = scenarios_doc.get("scenarios") if isinstance(scenarios_doc, dict) else None
    matches = [item for item in scenarios or [] if isinstance(item, dict)
               and item.get("scenario_id") == draft.get("scenario_id")]
    if len(matches) != 1:
        raise ValueError(f"Expected one selected profile named {draft.get('scenario_id')!r}; found {len(matches)}.")
    preset = matches[0].get("flag_overrides", {})
    if not isinstance(preset, dict):
        raise ValueError("Selected profile flag_overrides must be a mapping.")
    baseline = {**defaults, **preset}
    raw = draft.get("overrides", {})
    try:
        overrides = json.loads(raw or "{}") if isinstance(raw, str) else dict(raw or {})
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError("Existing flag overrides are not valid JSON. Cancel and correct the advanced JSON first.") from exc
    if not isinstance(overrides, dict):
        raise ValueError("Existing flag overrides must be a JSON object.")
    for name, value in preset.items():
        if name in bool_flags and type(value) is not bool:
            raise ValueError(f"Profile override {name} must be true or false.")
    for name, value in overrides.items():
        if name in bool_flags and type(value) is not bool:
            raise ValueError(f"Boolean flag override {name} must be true or false.")
    effective = {**baseline, **overrides}
    descriptions_grouped, descriptions = parse_flag_comments(cci_bytes.decode("utf-8"), bool_flags)
    editable = {name for _, names in descriptions_grouped for name in names}
    return {
        "baseline": {key: value for key, value in baseline.items() if key in editable},
        "values": {key: bool(effective.get(key, False)) for key in bool_flags if key in editable},
        "non_boolean": {key: value for key, value in overrides.items() if key not in editable},
        "groups": descriptions_grouped,
        "descriptions": descriptions,
    }


class IsolatedFlagsScreen(Screen[dict[str, Any] | None]):
    """Shared searchable flag editor; local mode keeps wizard Back/Start actions."""

    DEFAULT_CSS = """
    IsolatedFlagsScreen #flags-panel { height: 1fr; border: heavy $primary; padding: 1; }
    IsolatedFlagsScreen #flag-search { height: 3; }
    IsolatedFlagsScreen #flag-list { height: 1fr; border: round $primary; padding: 0 1; }
    IsolatedFlagsScreen .flag-group { height: auto; text-style: bold; color: $accent; margin-top: 1; }
    IsolatedFlagsScreen .flag-row { height: auto; min-height: 2; }
    IsolatedFlagsScreen .flag-state { width: 12; min-width: 12; }
    IsolatedFlagsScreen .flag-name { width: 24; min-width: 18; }
    IsolatedFlagsScreen .flag-description { width: 1fr; color: $text-muted; }
    IsolatedFlagsScreen #flag-summary { height: auto; max-height: 3; }
    IsolatedFlagsScreen #flag-actions { height: auto; margin-top: 1; }
    IsolatedFlagsScreen #flag-actions Button { width: 1fr; min-width: 10; }
    IsolatedFlagsScreen .flag-state.flag-on { background: $primary; color: $text; text-style: bold; }
    IsolatedFlagsScreen.compact #flags-panel { padding: 0 1; }
    IsolatedFlagsScreen.compact #flag-actions { margin-top: 0; }
    IsolatedFlagsScreen.compact #flag-search { height: 1; border: none; }
    IsolatedFlagsScreen.compact .flag-row { min-height: 1; margin-bottom: 0; }
    IsolatedFlagsScreen.compact .flag-state { height: 1; border: none; }
    IsolatedFlagsScreen.compact .flag-group { margin-top: 0; }
    IsolatedFlagsScreen.small .flag-name { width: 1fr; min-width: 0; }
    IsolatedFlagsScreen.small .flag-state { width: 10; min-width: 10; }
    IsolatedFlagsScreen #flag-content { height: auto; }
    IsolatedFlagsScreen.narrow .flag-description { display: none; }
    IsolatedFlagsScreen.narrow .flag-name { width: 1fr; min-width: 0; }
    IsolatedFlagsScreen.small #flags-panel { padding: 0; }
    IsolatedFlagsScreen.small #flag-search { height: 1; }
    IsolatedFlagsScreen.small #flag-summary { height: 1; }
    IsolatedFlagsScreen.small .flag-group { display: none; }
    IsolatedFlagsScreen.small .flag-row { min-height: 1; }
    IsolatedFlagsScreen.small #flag-actions { height: 3; }
    IsolatedFlagsScreen.small #flag-actions Button { min-width: 8; padding: 0; }
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, draft: dict[str, Any] | None = None, *,
                 data: dict[str, Any] | None = None, local: bool = False) -> None:
        super().__init__()
        self.draft = dict(draft or {})
        self.local = local
        self._provided_data = data
        self.data: dict[str, Any] | None = None
        self.values: dict[str, bool] = {}
        self._flag_widgets: dict[str, tuple[Horizontal, Button]] = {}
        self._group_widgets: dict[str, tuple[Static, list[str]]] = {}

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="flags-panel"):
            title = "Step 3 of 4: Runtime Flag Overrides" if self.local else f"Feature flags · {self.draft.get('scenario_id', '')}"
            yield Static(title, classes="section-title")
            yield Static("Loading the selected profile and project defaults…", id="flag-summary")
            yield Input(placeholder="Search flags", id="flag-search")
            with VerticalScroll(id="flag-list"):
                yield Vertical(id="flag-content")
            with Horizontal(id="flag-actions"):
                if self.local:
                    yield Button("Back", id="flag-back")
                else:
                    yield Button("Cancel", id="flag-cancel")
                yield Button("Reset overrides", id="flag-reset", disabled=True)
                yield Button("Start Build" if self.local else "Apply",
                             id="flag-start" if self.local else "flag-apply",
                             variant="success", disabled=True)
        yield Footer()

    def on_mount(self) -> None:
        self.set_class(self.size.width < 95 or self.size.height < 27, "compact")
        self.set_class(self.size.width < 62, "small")
        self.set_class(self.size.width < 95, "narrow")
        if self._provided_data is not None:
            self.data = self._provided_data
            self.values = dict(self.data["values"])
            self.query_one("#flag-summary", Static).update("Toggle flags to set runtime-only overrides.")
            self.query_one("#flag-reset", Button).disabled = False
            self.query_one("#flag-start" if self.local else "#flag-apply", Button).disabled = False
            self._render_flags()
        else:
            self.run_worker(self._load())

    def on_resize(self) -> None:
        self.set_class(self.size.width < 95 or self.size.height < 27, "compact")
        self.set_class(self.size.width < 62, "small")
        self.set_class(self.size.width < 95, "narrow")

    async def _load(self) -> None:
        summary = self.query_one("#flag-summary", Static)
        try:
            data = await asyncio.to_thread(load_flag_context, self.draft)
        except Exception as exc:
            if summary.is_attached:
                summary.update(str(exc))
            return
        if not summary.is_attached:
            return
        self.data = data
        self.values = dict(data["values"])
        summary.update(
            f"Inherited profile flags and project defaults. Other overrides retained: "
            f"{', '.join(data['non_boolean']) if data['non_boolean'] else 'none'}."
        )
        self.query_one("#flag-reset", Button).disabled = False
        self.query_one("#flag-apply", Button).disabled = False
        self._render_flags()

    def _render_flags(self) -> None:
        if self.data is None:
            return
        query = self.query_one("#flag-search", Input).value.strip().casefold()
        content = self.query_one("#flag-content", Vertical)
        if not self._flag_widgets:
            for group, names in self.data["groups"]:
                heading = Static(group, classes="flag-group", markup=False)
                content.mount(heading)
                self._group_widgets[group] = (heading, names)
                for name in names:
                    state = self.values[name]
                    button = Button("● ON" if state else "○ OFF", id=f"flag-state-{name}",
                                    classes="flag-state flag-on" if state else "flag-state flag-off")
                    row = Horizontal(button, Label(name, classes="flag-name"),
                                     Static(self.data["descriptions"].get(name, ""),
                                            classes="flag-description", markup=False),
                                     classes="flag-row", id=f"flag-row-{name}")
                    content.mount(row)
                    self._flag_widgets[name] = (row, button)
        any_visible = False
        for name, (row, button) in self._flag_widgets.items():
            visible = query in name.casefold() or query in self.data["descriptions"].get(name, "").casefold()
            row.display = visible
            any_visible = any_visible or visible
            state = self.values[name]
            button.label = "● ON" if state else "○ OFF"
            button.set_class(state, "flag-on")
            button.set_class(not state, "flag-off")
        for heading, names in self._group_widgets.values():
            heading.display = any(self._flag_widgets[name][0].display for name in names)
        empty = self.query_one("#no-matching-flags", Static) if self.query("#no-matching-flags") else None
        if empty is None:
            empty = Static("No matching flags.", id="no-matching-flags", markup=False)
            content.mount(empty)
        empty.display = not any_visible

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "flag-search" and self.data is not None:
            self._render_flags()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "flag-cancel":
            self.dismiss(None)
        elif button_id == "flag-reset" and self.data is not None:
            self.values = dict(self.data["baseline"])
            self._render_flags()
        elif button_id in {"flag-apply", "flag-start"} and self.data is not None:
            result = dict(self.data["non_boolean"])
            baseline = self.data["baseline"]
            result.update({name: value for name, value in self.values.items() if value != baseline.get(name, False)})
            self.dismiss(result)
        elif button_id == "flag-back":
            self.dismiss(None)
        elif button_id.startswith("flag-state-"):
            name = button_id.removeprefix("flag-state-")
            if name in self.values:
                self.values[name] = not self.values[name]
                self._render_flags()
