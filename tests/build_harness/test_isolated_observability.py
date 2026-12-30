"""Offline Build Manager checks for safe job summaries and per-job details."""

import asyncio
from pathlib import Path

import pytest
from textual.app import App

from scripts.build_harness.tui import isolated_dashboard as dashboard


def job(name="one", **changes):
    row = {
        "run_id": name, "host_alias": name, "job_dir": f"/jobs/{name}", "attempt": 2,
        "status": "failed", "phase": "handoff", "steps": 21, "planned_steps": 37,
        "task": "deploy_example", "failed_task": "deploy_example", "last_step": 22,
        "reason": "harness", "host_verified": True, "verified": False, "disposed": False,
        "stale": False, "age_seconds": 4, "heartbeat_age_seconds": 3,
        "metrics_age_seconds": 23, "activity_age_seconds": 90, "sample_status": "available",
        "elapsed_seconds": 480, "active_seconds": 360, "paused_seconds": 120,
        "latest_attempt_seconds": 30, "signup_seconds": 35, "retry_seconds": 12, "phases": {"checkout": 5}, "step_seconds": 270,
        "ram_mib": 512, "peak_mib": 950, "retries": 1, "actions": ["open", "cleanup"],
        "next_action": "Check deployment settings",
    }
    row.update(changes)
    return row


class Demo(App):
    def on_mount(self):
        self.push_screen(dashboard.JobsScreen())


@pytest.mark.parametrize("size", [(155, 21), (80, 24), (55, 18)])
def test_selecting_details_keeps_outcomes_and_timing_separate(monkeypatch, size):
    calls = []
    selected = job(verification={"profile": "custom", "checks": ["billing_portal"]})
    timeline = [
        dict(attempt=1, step=13, flow="billing", task="publish_community", invocation=1,
             status="skipped", source="cci_log", elapsed_seconds=None),
        dict(attempt=2, step=22, flow="partners", task="publish_community", invocation=1,
             status="unknown", source="cci_log"),
        dict(attempt=2, step=22, flow="partners", task="deploy_example", invocation=1,
             status="failed", source="harness", elapsed_seconds=4),
    ]
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda _: [selected])
    monkeypatch.setattr(dashboard.launcher, "status", lambda _: selected)
    monkeypatch.setattr(dashboard.launcher, "timeline", lambda path: calls.append(path) or timeline, raising=False)
    monkeypatch.setattr(dashboard, "_action", lambda *_: pytest.fail("read-only"))

    async def scenario():
        app = Demo()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            screen = app.screen
            assert not calls
            assert "Check deployment settings" in str(screen.query_one("#jobs-details").content)
            assert "Verify · custom" in str(screen.query_one("#jobs-details").content)
            assert screen.query_one("#job-cleanup").region.right <= size[0]
            assert await pilot.click("#job-details")
            await pilot.pause()
            detail = app.screen
            assert calls == [Path("/jobs/one")]
            assert isinstance(detail, dashboard.JobDetailsScreen)
            text = str(detail.query_one("#detail-summary").content)
            assert "Verify on · custom" in text and "Billing Portal" in text
            for expected in ("Host access verified", "Readiness unverified", "Worker unreleased",
                             "Heartbeat 3s", "Metrics 23s", "Task activity 1m 30s",
                             "Latest attempt 30s", "Paused 2m 00s", "checkout 5s", "Signup 35s", "Retry time 12s"):
                assert expected in text
            table = detail.query_one("#detail-tasks")
            assert table.region.height >= 3
            assert [str(table.get_row_at(i)[2]) for i in range(3)] == ["skipped", "unknown", "failed"]
            assert str(table.get_row_at(1)[4]) == "partners"
            assert str(table.get_row_at(0)[6]) == "—"
            assert await pilot.click("#detail-refresh")
            await pilot.pause()
            assert len(calls) == 2
            assert await pilot.click("#detail-back")
            await pilot.pause()
            assert app.screen is screen

    asyncio.run(scenario())


def test_reorder_preserves_selection_and_new_attempt_invalidates_confirmation(monkeypatch):
    first, second = job(), job("two")
    rows = [first, second]
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda _: rows)
    monkeypatch.setattr(dashboard, "_action", lambda *_: pytest.fail("confirmation required"))

    async def scenario():
        app = Demo()
        async with app.run_test(size=(100, 26)) as pilot:
            await pilot.pause()
            screen = app.screen
            screen.query_one("#jobs-table").move_cursor(row=1)
            await pilot.pause()
            assert await pilot.click("#job-cleanup")
            await pilot.pause()
            assert screen.confirming
            rows.reverse()
            await screen._refresh_jobs()
            await pilot.pause()
            assert screen.selection == "two"
            assert screen.confirming
            rows[0] = job("two", attempt=3)
            await screen._refresh_jobs()
            await pilot.pause()
            assert not screen.confirming
            assert "Press again" not in str(screen.query_one("#jobs-note").content)

    asyncio.run(scenario())


def test_recover_needs_a_second_press_and_shows_for_unresolved_signup(monkeypatch):
    row = job(actions=["recover_signup"])
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda _: [row])
    calls = []
    monkeypatch.setattr(dashboard, "_action", lambda *args: calls.append(args) or "Action submitted.")

    async def scenario():
        app = Demo()
        async with app.run_test(size=(100, 26)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert not screen.query_one("#job-recover").disabled
            assert await pilot.click("#job-recover")
            await pilot.pause()
            assert not calls and "release this worker" in str(screen.query_one("#jobs-note").content)
            screen.query_one("#job-recover").press()
            for _ in range(50):
                await pilot.pause(0.05)
                if calls:
                    break
            assert calls, (screen.confirming, str(screen.query_one("#jobs-note").content), screen.busy)
            assert calls[0][1] == "recover"

    asyncio.run(scenario())


def test_older_job_and_missing_or_changed_history(monkeypatch):
    legacy = job()
    for key in ("phase", "phases", "elapsed_seconds", "heartbeat_age_seconds", "verified", "signup_seconds", "retry_seconds"):
        legacy.pop(key)
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda _: [legacy])
    monkeypatch.setattr(dashboard.launcher, "status", lambda _: legacy)
    monkeypatch.setattr(dashboard.launcher, "timeline", lambda _: [], raising=False)

    async def scenario():
        app = Demo()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await pilot.click("#job-details")
            await pilot.pause()
            assert "No recorded task history" in str(app.screen.query_one("#detail-note").content)
            for missing in ("Heartbeat —", "Signup —", "Retry time —"):
                assert missing in str(app.screen.query_one("#detail-summary").content)
            monkeypatch.setattr(dashboard.launcher, "status", lambda _: job("wrong"))
            await pilot.click("#detail-refresh")
            await pilot.pause()
            assert "Could not read" in str(app.screen.query_one("#detail-note").content)

    asyncio.run(scenario())


def test_combined_history_preserves_scenario_identity_and_is_read_only(monkeypatch):
    isolated = job("worker", updated=4)
    local = [job("same-run", job_dir=f"/runs/same-run/scenarios/{scenario}",
                 scenario_id=scenario, org_alias="cci-" + scenario, updated=updated,
                 source=source, status="passed", actions=[])
             for scenario, updated, source in (("first", 3, "local-cli"), ("second", 1, "local-cli"),
                                               ("tui", 2, "local-tui"))]
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda paths: [isolated])
    monkeypatch.setattr(dashboard.local_history, "statuses", lambda: local)
    monkeypatch.setattr(dashboard.local_history, "status",
                        lambda run_id, scenario_id, *, source: next(
                            row for row in local if row["run_id"] == run_id
                            and row["scenario_id"] == scenario_id and row["source"] == source))
    calls = []
    monkeypatch.setattr(dashboard.local_history, "timeline", lambda row: calls.append(row["job_dir"]) or [])
    monkeypatch.setattr(dashboard.launcher, "status", lambda *_: pytest.fail("local path passed to isolated"))
    monkeypatch.setattr(dashboard, "_action", lambda *_: pytest.fail("local row action"))

    async def scenario():
        app = App()
        async with app.run_test(size=(100, 24)) as pilot:
            screen = dashboard.JobsScreen(include_local=True)
            app.push_screen(screen)
            await pilot.pause()
            table = screen.query_one("#jobs-table")
            assert table.row_count == 4
            assert [str(table.get_row_at(i)[0]) for i in range(4)] == [
                "Isolated", "Local CLI", "Local TUI", "Local CLI"]
            assert not screen.query_one("#job-cleanup").disabled
            table.move_cursor(row=3)
            await pilot.pause()
            assert screen.selection == local[1]["job_dir"]
            assert "cci-second" in str(screen.query_one("#jobs-details").content)
            assert "Worker" not in str(screen.query_one("#jobs-details").content)
            for action in ("cleanup", "resume", "open", "stop", "cancel", "recover"):
                assert screen.query_one("#job-" + action).disabled
            assert await pilot.click("#job-details")
            await pilot.pause()
            assert calls == [local[1]["job_dir"]]
            assert "cci-second" in str(app.screen.query_one("#detail-summary").content)
            await pilot.press("escape")
            await pilot.pause()
            local[1]["updated"] = 10
            await screen._refresh_jobs()
            await pilot.pause()
            assert screen.selection == local[1]["job_dir"] and table.cursor_row == 0
    asyncio.run(scenario())


def test_unchanged_dashboard_refresh_updates_in_place(monkeypatch):
    rows = [job("stable")]
    monkeypatch.setattr(dashboard.launcher, "statuses", lambda _paths: rows)
    monkeypatch.setattr(dashboard.local_history, "statuses", lambda: [])

    async def scenario():
        app = Demo()
        async with app.run_test(size=(100, 24)) as pilot:
            screen = dashboard.JobsScreen(include_local=True)
            app.push_screen(screen)
            await pilot.pause()
            table = screen.query_one("#jobs-table")
            clear_calls = []
            table.clear = lambda: clear_calls.append(True)
            await screen._refresh_jobs()
            assert clear_calls == []
            assert table.row_count == 1

    asyncio.run(scenario())


def test_local_details_uses_single_row_lookup(monkeypatch):
    row = job("tui-one", source="local-tui", org_alias="local", scenario_id=None)
    monkeypatch.setattr(dashboard.local_history, "statuses",
                        lambda: pytest.fail("full history scan"))
    monkeypatch.setattr(dashboard.local_history, "status", lambda *args, **kwargs: row)
    monkeypatch.setattr(dashboard.local_history, "timeline", lambda _row: [])

    found, events = dashboard.JobDetailsScreen(row)._read()
    assert found is row and events == []
