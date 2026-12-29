"""Read-only isolated build setup checks."""

import asyncio

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Collapsible, Footer, Header, Input, Label, Select, Static

from .hubs import authorized_hubs, default_hub
from .pickers import set_picker_options


def _setup_summary(result, hub):
    """Show which pool is full without implying the other one is unavailable."""
    checks = {item["name"]: item for item in result["checks"]}
    capacity = checks["docker_capacity"]
    free, total, occupied = (result[key] for key in ("worker_slots", "worker_total", "worker_occupied"))
    active, daily = result["active_remaining"], result["daily_remaining"]
    limits = []
    if not total:
        limits.append("Docker needs at least 2 CPUs and 4 GiB of memory")
    elif not free:
        limits.append("All workers occupied")
    if not active:
        limits.append("No active scratch org slots")
    if not daily:
        limits.append("Daily signup limit reached")
    text = Text(" · ".join(limits) if limits else "Ready", style="bold")
    text.append("\n\nDocker and image\n", style="bold underline")
    text.append(f"Context  ·  {result['context']}\n"
                f"Image ID  ·  {checks['worker_image']['image_id'][:19]}  ·  Verified\n"
                f"Workers  ·  {free} free of {total}  ·  {occupied} occupied\n"
                f"Resources  ·  {capacity['cpus']} CPUs  ·  {capacity['memory_mib'] / 1024:.1f} GiB memory\n",
                style="not bold")
    text.append(f"\nDev Hub  ·  {hub}\n", style="bold underline")
    text.append(f"Active scratch org slots  ·  {active} remaining\n"
                f"Daily scratch org signups  ·  {daily} remaining", style="not bold")
    return text


class SetupScreen(Screen[None]):
    """Check Docker and a selected Dev Hub without changing settings."""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="setup-panel"):
            yield Static("Check isolated build setup", classes="section-title")
            with VerticalScroll(id="setup-fields"):
                yield Static("Read-only checks for Docker and Dev Hub capacity.")
                yield Label("Dev Hub alias")
                with Horizontal(id="setup-hub-row"):
                    yield Input(id="setup-hub", placeholder="Enter alias")
                    yield Select([], id="setup-hubs", prompt="Loading…", compact=True, disabled=True)
                with Collapsible(title="Advanced Docker settings"):
                    yield Label("Docker context")
                    yield Input(id="setup-context", placeholder="Auto · local Docker")
                    yield Label("Image tag or ID")
                    yield Input(id="setup-image", placeholder="Auto · rlm-base:latest")
                yield Static("Choose a Dev Hub, then select Check.", id="setup-status", markup=False)
            with Horizontal(id="setup-actions"):
                yield Button("Back", id="setup-back")
                yield Button("Check", id="setup-check", variant="primary")
        yield Footer()

    def on_mount(self) -> None:
        for key in ("context", "image"):
            self.query_one(f"#setup-{key}", Input).value = str(self.app.settings.get(f"isolated_{key}", ""))
        self.query_one("#setup-hub", Input).focus()
        self.run_worker(self._load_hubs())

    async def _load_hubs(self):
        field = self.query_one("#setup-hub", Input)
        picker = self.query_one("#setup-hubs", Select)
        hub = await asyncio.to_thread(default_hub)
        if not field.is_attached:
            return
        if hub and not field.value:
            field.value = hub
        hubs = await asyncio.to_thread(authorized_hubs)
        set_picker_options(picker, hubs, "Choose Hub" if hubs else "Enter alias")

    def on_input_changed(self, event: Input.Changed) -> None:
        status = self.query_one_optional("#setup-status", Static)
        if status is not None:
            status.update("Select Check to verify these settings.")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "setup-hubs" and isinstance(event.value, str):
            self.query_one("#setup-hub", Input).value = event.value
            event.select.clear()

    async def _check(self, context: str, image: str, hub: str) -> None:
        status = self.query_one("#setup-status", Static)
        button = self.query_one("#setup-check", Button)
        button.disabled = True
        status.update("Checking Docker, image and Dev Hub…")
        try:
            from ..isolated.launcher import doctor
            from ..isolated.live_docker import DockerError
            try:
                result = await asyncio.to_thread(doctor, context, image, hub)
                message = _setup_summary(result, hub)
            except DockerError:
                message = "Docker check failed. Check the local Docker context, image and available resources."
            except (ValueError, OSError):
                message = "Dev Hub check failed. Check the alias, login and scratch org permissions."
        except ImportError:
            message = "Setup module missing. Restart ./tui-cci from the updated checkout."
        except Exception as exc:
            message = f"Setup check failed ({type(exc).__name__}). Run isolated doctor for details."
        finally:
            if button.is_attached:
                button.disabled = False
        if status.is_attached:
            current = tuple(self.query_one(f"#setup-{name}", Input).value.strip()
                            for name in ("context", "image", "hub"))
            if current != (context, image, hub):
                status.update("Settings changed. Select Check to verify the new selection.")
                return
            status.update(message)
            status.scroll_visible(animate=False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "setup-back":
            self.app.pop_screen()
        elif event.button.id == "setup-check":
            hub = self.query_one("#setup-hub", Input).value.strip()
            if not hub:
                self.query_one("#setup-status", Static).update("Enter or choose a Dev Hub alias.")
                return
            context = self.query_one("#setup-context", Input).value.strip()
            image = self.query_one("#setup-image", Input).value.strip()
            self.run_worker(self._check(context, image, hub), exclusive=True)
