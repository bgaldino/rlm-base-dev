"""The launch screen must work even without Docker or an authenticated Hub."""
import asyncio

import pytest

from scripts.build_harness.isolated import launcher
from scripts.build_harness.tui import app


def test_centered_choices_and_opt_in_setup(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "default_hub", lambda: "test-hub")

    def doctor(context, image, hub):
        calls.append((context, image, hub))
        return dict(context=context, worker_slots=2, active_remaining=4, daily_remaining=7)

    monkeypatch.setattr(launcher, "doctor", doctor)

    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(188, 54)) as pilot:
            screen = manager.screen
            assert manager.title == "RLM Build Manager"
            assert manager.focused.id == "local-runner"
            for width, height in ((188, 54), (100, 30), (80, 24), (55, 18)):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                left, right = (screen.query_one("#" + key).region for key in ("local-runner", "isolated-runner"))
                assert abs(left.x + right.right - width) <= 2
                assert left.y == right.y and left.right <= right.x
                assert screen.query_one("#setup-result").region.bottom < height
                assert screen.query_one("#check-setup").region.y >= left.bottom
                for button, caption in (("check-setup", "setup-result"), ("home-recent", "recent-info")):
                    action = screen.query_one("#" + button).region
                    hint = screen.query_one("#" + caption).region
                    assert abs(action.center[0] - hint.center[0]) <= 1 and hint.y >= action.bottom
            await pilot.press("right")
            assert manager.focused.id == "isolated-runner"
            await pilot.press("left")
            assert manager.focused.id == "local-runner"
            assert not calls
            manager.settings.update(isolated_context="engine", isolated_image="image")
            assert await pilot.click("#check-setup")
            await manager.workers.wait_for_complete()
            assert calls == [("engine", "image", "test-hub")]
            assert "2 free workers" in str(screen.query_one("#setup-result").content)
            await pilot.pause()
            assert screen.query_one("#setup-result").region.bottom <= height - 2

    asyncio.run(scenario())


@pytest.mark.parametrize("slots,active,daily", [(0, 3, 8), (3, 0, 8), (3, 4, 0)])
def test_zero_capacity_is_not_reported_ready(monkeypatch, slots, active, daily):
    monkeypatch.setattr(app, "default_hub", lambda: "hub")
    monkeypatch.setattr(launcher, "doctor", lambda *_: dict(
        context="local", worker_slots=slots, active_remaining=active, daily_remaining=daily))
    assert "No capacity" in app._check_isolated_setup({})


def test_no_default_hub_is_actionable(monkeypatch):
    monkeypatch.setattr(app, "default_hub", lambda: "")
    monkeypatch.setattr(launcher, "doctor", lambda *_: pytest.fail("No Hub selected"))
    assert "choose a Hub" in app._check_isolated_setup({})


def test_setup_import_failure_allows_retry(monkeypatch):
    def unavailable(*args):
        raise ImportError("sensitive details")
    monkeypatch.setattr(app, "_check_isolated_setup", unavailable)

    async def check():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(100, 30)) as pilot:
            assert await pilot.click("#check-setup")
            await manager.workers.wait_for_complete()
            message = str(manager.screen.query_one("#setup-result").content)
            assert "Restart ./tui-cci" in message and "sensitive" not in message
            assert not manager.screen.query_one("#check-setup").disabled
    asyncio.run(check())
