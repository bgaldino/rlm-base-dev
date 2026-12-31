"""Local TUI Dev Hub selection and fixed wizard action layout."""

from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Input, Select

from scripts.build_harness.tui import hubs, app


@pytest.mark.parametrize("size", [(155, 36), (90, 18)])
def test_local_step_two_hub_defaults_selection_and_manual_entry(monkeypatch, size):
    monkeypatch.setattr(hubs, "default_hub", lambda: "hub-default")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: ["hub-default", "hub-secondary"])

    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=size) as pilot:
            await pilot.click("#local-runner")
            await pilot.pause()
            step_one_actions = manager.screen.query_one("#wizard-actions")
            step_one_footer = manager.screen.query_one("Footer")
            assert step_one_actions.region.height > 0
            assert step_one_actions.region.bottom <= step_one_footer.region.y
            await pilot.click("#next-button")
            await pilot.pause()
            screen = manager.screen
            hub = screen.query_one("#hub-input", Input)
            assert hub.value == "hub-default"
            picker = screen.query_one("#hub-list", Select)
            picker.value = "hub-secondary"
            await pilot.pause()
            assert hub.value == "hub-secondary"
            hub.value = "typed-hub"
            await pilot.pause()
            assert hub.value == "typed-hub"

            actions = screen.query_one("#wizard-actions")
            footer = screen.query_one("Footer")
            assert actions.region.height > 0
            assert actions.region.bottom <= footer.region.y

    asyncio.run(scenario())
