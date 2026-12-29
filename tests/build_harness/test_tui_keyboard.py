"""The keyboard can navigate Build Manager without bypassing review."""

import asyncio

import pytest
from textual.widgets import Button, DataTable, Input, Select

from scripts.build_harness.tui import app, isolated_dashboard, isolated_wizard
from scripts.build_harness.tui.state import OrgShape


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(isolated_wizard, "default_hub", lambda: "test-hub")
    monkeypatch.setattr(isolated_wizard, "authorized_hubs", lambda: ["test-hub", "other"])
    monkeypatch.setattr(app, "default_hub", lambda: "test-hub")
    monkeypatch.setattr(app, "authorized_hubs", lambda: ["test-hub", "other"])
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda *_: ["ent-default"])
    monkeypatch.setattr(app, "load_tui_config", lambda: (
        [OrgShape(name=name, config_file=f"{name}.json", days=7) for name in ("ent", "dev")],
        {"tax": True, "billing": False}, {}, [("Features", ["tax", "billing"])], {},
    ))
    monkeypatch.setattr(isolated_dashboard.launcher, "submit", lambda *_args, **_kwargs: pytest.fail("submission"))


def test_runner_buttons_table_and_local_flag_controls():
    async def check():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(120, 30)) as pilot:
            await pilot.press("right")
            assert manager.focused.id == "isolated-runner"
            await pilot.press("left", "space")
            await pilot.pause()
            assert isinstance(manager.screen, app.OrgSelectionScreen)
            assert manager.focused.id == "shape-table"
            await pilot.press("down", "enter")
            await pilot.pause()
            assert manager.selected_shape == "dev"
            assert isinstance(manager.screen, app.AliasDaysScreen)
            await pilot.click("#next-button")
            await pilot.pause()
            assert isinstance(manager.screen, app.FlagOverridesScreen)
            manager.screen.query_one("#flag-state-tax", Button).focus()
            await pilot.press("down", "space")
            await pilot.pause()
            assert manager.focused.id == "flag-state-billing"
            assert manager.focused.label == "● ON"
            assert isinstance(manager.screen, app.FlagOverridesScreen)
            await pilot.press("up", "enter")
            await pilot.pause()
            assert manager.screen.query_one("#flag-state-tax", Button).label == "○ OFF"
            assert isinstance(manager.screen, app.FlagOverridesScreen)

    asyncio.run(check())


def test_form_arrows_keep_input_and_select_semantics():
    async def check():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.press("right", "enter")
            await pilot.pause()
            screen = manager.screen
            assert isinstance(screen, isolated_wizard.IsolatedWizardScreen)
            hub = screen.query_one("#hub-input", Input)
            hub.focus()
            await pilot.press("end", "space", "a", "left", "b", "right", "enter")
            assert hub.value == "test-hub ba"
            assert manager.screen is screen
            await pilot.press("tab")
            assert manager.focused.id == "hub-list"
            await pilot.press("down")
            await pilot.pause()
            assert screen.query_one("#hub-list", Select).expanded
            await pilot.press("escape")
            await pilot.pause()
            assert manager.screen is screen
            hub.focus()
            await pilot.press("up")
            assert manager.focused.id == "include-local"
            await pilot.press("space")
            assert manager.focused.value is True
            await pilot.press("enter")
            assert manager.focused.value is False
            await pilot.press("up")
            assert manager.focused.id == "ref-input"
            await pilot.press("down", "down")
            assert manager.focused.id == "hub-input"

    asyncio.run(check())


def test_jobs_table_selects_settings_without_review_or_launch():
    async def check():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            await pilot.press("right", "enter")
            await pilot.pause()
            screen = manager.screen
            await pilot.click("#add-button")
            await pilot.pause()
            table = screen.query_one("#isolated-jobs", DataTable)
            table.focus()
            await pilot.press("up", "enter")
            await pilot.pause()
            assert manager.screen is screen and screen.selected == 0
            assert manager.focused.id == "source-input"

    asyncio.run(check())


def test_dashboard_enter_opens_read_only_details(monkeypatch):
    row = dict(run_id="demo", host_alias="demo", job_dir="/test/demo", status="prepared",
               stale=False, actions=[], steps=0, planned_steps=37, attempt=None)
    monkeypatch.setattr(isolated_dashboard.launcher, "statuses", lambda *_: [row])
    monkeypatch.setattr(isolated_dashboard.launcher, "status", lambda *_: row)
    monkeypatch.setattr(isolated_dashboard.launcher, "timeline", lambda *_: [], raising=False)
    monkeypatch.setattr(isolated_dashboard, "_action", lambda *_: pytest.fail("write"))

    async def check():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            manager.push_screen(isolated_dashboard.JobsScreen())
            await pilot.pause()
            manager.screen.query_one(DataTable).focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(manager.screen, isolated_dashboard.JobDetailsScreen)
            await pilot.press("ctrl+r", "escape")
            await pilot.pause()
            assert isinstance(manager.screen, isolated_dashboard.JobsScreen)
            await pilot.press("ctrl+r", "ctrl+d")
            await pilot.pause()
            assert isinstance(manager.screen, isolated_dashboard.JobDetailsScreen)
            await pilot.press("escape", "escape")
            await pilot.pause()
            assert isinstance(manager.screen, app.RunnerChoiceScreen)

    asyncio.run(check())
