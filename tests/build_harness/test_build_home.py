"""The launch screen and setup check work without live Docker or Salesforce."""
import asyncio

import pytest
from textual.widgets import Input

from scripts.build_harness.isolated import launcher
from scripts.build_harness.tui import hubs, app


def result(slots, active, daily):
    return dict(worker_slots=slots, worker_total=4, worker_occupied=4-slots,
                active_remaining=active, daily_remaining=daily, context="local",
                checks=[dict(name="docker_capacity", cpus=8, memory_mib=16384),
                        dict(name="worker_image", image_id="sha256:12345678901234567890")])


def test_setup_page_and_recheck(monkeypatch):
    calls = []
    monkeypatch.setattr(hubs, "default_hub", lambda: "test-hub")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: ["test-hub", "other-hub"])
    def doctor(context, image, hub):
        calls.append((context, image, hub))
        return result(2, 4, 7)
    monkeypatch.setattr(launcher, "doctor", doctor)

    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            assert not calls
            manager.settings.update(isolated_context="engine", isolated_image="image")
            assert await pilot.click("#check-setup")
            await manager.workers.wait_for_complete()
            assert manager.screen.query_one("#setup-hub", Input).value == "test-hub"
            assert not calls
            assert await pilot.click("#setup-check")
            await manager.workers.wait_for_complete()
            assert calls == [("engine", "image", "test-hub")]
            assert "2 free of 4" in str(manager.screen.query_one("#setup-status").content)
            manager.screen.query_one("#setup-hub", Input).value = "manual-hub"
            assert await pilot.click("#setup-check")
            await manager.workers.wait_for_complete()
            assert calls[-1] == ("engine", "image", "manual-hub")
            assert await pilot.click("#setup-back")
            assert manager.screen.query_one("#home-recent")
    asyncio.run(scenario())


@pytest.mark.parametrize("slots,active,daily", [(0, 3, 8), (3, 0, 8), (3, 4, 0)])
def test_zero_capacity_is_not_reported_ready(monkeypatch, slots, active, daily):
    monkeypatch.setattr(hubs, "default_hub", lambda: "hub")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: [])
    monkeypatch.setattr(launcher, "doctor", lambda *_: result(slots, active, daily))
    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            await pilot.click("#check-setup")
            await manager.workers.wait_for_complete()
            await pilot.click("#setup-check")
            await manager.workers.wait_for_complete()
            text = str(manager.screen.query_one("#setup-status").content)
            assert "Ready" not in text and "Docker and image" in text and "Dev Hub" in text
            assert f"{slots} free of 4" in text and f"{4-slots} occupied" in text
            assert ("All workers occupied" if not slots else "No active scratch org slots" if not active
                    else "Daily signup limit reached") in text
    asyncio.run(scenario())


def test_missing_hub_and_error_are_safe(monkeypatch):
    monkeypatch.setattr(hubs, "default_hub", lambda: "")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: [])
    def fail(*_):
        raise ValueError("Dev Hub alias is not authorized")
    monkeypatch.setattr(launcher, "doctor", fail)
    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(55, 18)) as pilot:
            await pilot.click("#check-setup")
            await manager.workers.wait_for_complete()
            await pilot.click("#setup-check")
            assert "Enter or choose" in str(manager.screen.query_one("#setup-status").content)
            manager.screen.query_one("#setup-hub", Input).value = "hub"
            manager.screen.query_one("#setup-check").press()
            await pilot.pause()
            await manager.workers.wait_for_complete()
            status = str(manager.screen.query_one("#setup-status").content)
            assert "Dev Hub check failed" in status and "Dev Hub alias is not authorized" in status
            assert not manager.screen.query_one("#setup-check").disabled
    asyncio.run(scenario())



def test_home_layout_and_navigation_before_any_setup(monkeypatch):
    monkeypatch.setattr(launcher, "doctor", lambda *args: pytest.fail("unexpected setup check"))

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
    asyncio.run(scenario())


@pytest.mark.parametrize("size,compact", [((80, 24), True), ((99, 40), True), ((120, 27), True),
                                          ((120, 28), False), ((100, 40), False), ((120, 40), False)])
def test_compact_class_is_set_by_the_app_alone(size, compact):
    async def scenario():
        manager = app.BuildManagerApp()
        async with manager.run_test(size=size) as pilot:
            await pilot.pause()
            assert manager.has_class("compact") is compact
            # No screen keeps its own threshold class.
            assert not any(c.startswith("compact") for c in manager.screen.classes)
            await pilot.resize_terminal(*(120, 40) if compact else (80, 24))
            await pilot.pause()
            assert manager.has_class("compact") is (not compact)
    asyncio.run(scenario())
