"""Offline coverage for the shared local and isolated flag editor."""

from __future__ import annotations

import asyncio

from scripts.build_harness.tui.app import BuildManagerApp, FlagOverridesScreen


def _manager():
    manager = BuildManagerApp()
    manager.flag_groups = [("Billing", ["billing_portal_deploy", "billing"])]
    manager.bool_flags = {"billing_portal_deploy": False, "billing": True}
    manager.flag_comments = {
        "billing_portal_deploy": "Deploy the billing portal",
        "billing": "Enable billing services",
    }
    manager.flag_overrides = {"billing": False}
    return manager


def test_local_editor_search_reset_and_start_returns_only_runtime_overrides():
    async def scenario():
        manager = _manager()
        results = []
        async with manager.run_test(size=(120, 32)) as pilot:
            manager.push_screen(FlagOverridesScreen(manager), results.append)
            await pilot.pause()
            screen = manager.screen
            assert screen.query_one("#flag-start").label == "Start Build"
            assert screen.query_one("#flag-back")
            assert screen.query_one("#flag-actions").region.bottom <= 29
            search = screen.query_one("#flag-search")
            search.value = "portal"
            await pilot.pause()
            assert screen.query_one("#flag-row-billing_portal_deploy").display
            assert not screen.query_one("#flag-row-billing").display
            await pilot.click("#flag-state-billing_portal_deploy")
            search.value = ""
            await pilot.pause()
            assert screen.query_one("#flag-state-billing_portal_deploy").label == "● ON"
            await pilot.click("#flag-reset")
            assert screen.query_one("#flag-state-billing_portal_deploy").label == "○ OFF"
            await pilot.click("#flag-start")
            await pilot.pause()
            assert results == [{}]

    asyncio.run(scenario())


def test_local_back_does_not_submit_or_change_saved_overrides():
    async def scenario():
        manager = _manager()
        results = []
        async with manager.run_test(size=(100, 28)) as pilot:
            manager.push_screen(FlagOverridesScreen(manager), results.append)
            await pilot.pause()
            await pilot.click("#flag-state-billing_portal_deploy")
            await pilot.click("#flag-back")
            await pilot.pause()
            assert results == [None]
            assert manager.flag_overrides == {"billing": False}

    asyncio.run(scenario())
