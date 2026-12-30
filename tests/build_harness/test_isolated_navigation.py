"""Additional headless navigation and dashboard regressions for isolated builds."""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from pathlib import Path
import pytest

from scripts.build_harness.tui import hubs, isolated_dashboard, isolated_wizard
from scripts.build_harness.tui.app import BuildManagerApp


def _git(cwd: Path, *args: str) -> None:
    result = subprocess.run(["git", *args], cwd=cwd,
                            check=False, capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)


def _profile_json(*ids: str) -> str:
    return json.dumps({"scenarios": [{"scenario_id": item} for item in ids]})


def test_profile_choices_follow_ref_and_only_use_checked_local_edits(tmp_path) -> None:
    from scripts.build_harness.isolated.source import load_profiles

    source = tmp_path / "checkout"
    source.mkdir()
    _git(source, "init", "-q")
    _git(source, "config", "user.email", "test@example.invalid")
    _git(source, "config", "user.name", "test")
    target = source / "scripts/build_harness/scenarios.json"
    target.parent.mkdir(parents=True)
    target.write_text(_profile_json("ent-default", "small-dev"))
    _git(source, "add", "scripts/build_harness/scenarios.json")
    _git(source, "commit", "-qm", "initial profiles")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=source, check=True,
                            text=True, capture_output=True).stdout.strip()
    target.write_text(_profile_json("local-only"))

    assert load_profiles(source, commit, include_local=False) == ["ent-default", "small-dev"]
    assert load_profiles(source, commit, include_local=True) == ["local-only"]

    target.unlink()
    target.symlink_to("../../../../outside.json")
    with pytest.raises(ValueError, match="symlink"):
        load_profiles(source, commit, include_local=True)


def test_profile_dropdown_updates_manual_field_and_missing_profile_is_reported(monkeypatch) -> None:
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda source, ref, local: ["ent-default", "small-dev"])

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(140, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause(0.5)
            screen = manager.screen
            picker = screen.query_one("#profile-list")
            assert picker.disabled is False
            assert picker._options
            picker.value = "small-dev"
            await pilot.pause()
            assert screen.query_one("#scenario-input").value == "small-dev"
            screen.query_one("#hub-input").value = "hub-main"
            screen.query_one("#context-input").value = "desktop"
            screen.query_one("#image-input").value = "sha256:test"
            screen.query_one("#scenario-input").value = "missing-profile"
            await pilot.click("#review-button")
            await pilot.pause()
            assert "missing from the selected source" in str(screen.query_one("#isolated-error").content)
            assert manager.focused.id == "scenario-input"

    asyncio.run(scenario())


def test_profile_dropdown_discards_stale_source_load(monkeypatch) -> None:
    started, newer, release = threading.Event(), threading.Event(), threading.Event()
    monkeypatch.setattr(isolated_wizard, "PROFILE_REFRESH_DELAY", 0.01)

    def profiles(_source, ref, _local):
        if ref == "older":
            started.set()
            assert release.wait(5)
            return ["stale-profile"]
        if ref == "newer":
            newer.set()
        return [f"profile-{ref or 'head'}"]

    monkeypatch.setattr(isolated_wizard, "load_profiles", profiles)

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(140, 32)) as pilot:
            await pilot.click("#isolated-runner")
            screen = manager.screen
            ref = screen.query_one("#ref-input")
            try:
                ref.value = "older"
                assert await asyncio.to_thread(started.wait, 5)
                ref.value = "newer"
                assert await asyncio.to_thread(newer.wait, 5)
            finally:
                release.set()
            await manager.workers.wait_for_complete()
            picker = screen.query_one("#profile-list")
            assert [label for label, _value in picker._options if label] == ["profile-newer"]

    asyncio.run(scenario())


@pytest.fixture(autouse=True)
def isolated_cli_reads_are_offline(monkeypatch):
    monkeypatch.setattr(hubs, "_sf_rows", lambda *_args: [])


def test_job_editor_keyboard_switch_keeps_text_and_routes_validation(monkeypatch) -> None:
    monkeypatch.setattr(hubs, "default_hub", lambda: "hub-main")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: ["hub-main", "hub-alt"])

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(115, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            # Parallel rows can be selected with the keyboard after entering a value.
            await pilot.pause()
            await pilot.click("#add-button")
            await pilot.pause()
            screen.query_one("#source-input").value = "/tmp/second-source"
            screen.query_one("#hub-input").value = "hub-alt"
            table = screen.query_one("#isolated-jobs")
            table.focus()
            await pilot.press("up")
            await pilot.pause()
            assert screen.selected == 0
            assert screen.query_one("#hub-input").value == "hub-main"
            await pilot.press("down")
            await pilot.pause()
            assert screen.selected == 1
            assert screen.query_one("#source-input").value == "/tmp/second-source"
            assert screen.query_one("#hub-input").value == "hub-alt"

            screen.query_one("#overrides-input").value = "not-json"
            await pilot.click("#review-button")
            await pilot.pause()
            assert str(screen.query_one("#isolated-error").content).startswith("Job 2")
            assert manager.focused.id == "overrides-input"

    asyncio.run(scenario())


def test_review_keeps_validation_message_when_switching_to_invalid_job(monkeypatch) -> None:
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda *_: ["ent-default"])
    monkeypatch.setattr(isolated_wizard, "check_host_alias", lambda alias: alias)

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(140, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            screen.query_one("#hub-input").value = "hub-main"
            await pilot.click("#add-button")
            await pilot.pause()
            screen.selected = 0
            screen.query_one("#isolated-jobs").move_cursor(row=0)
            screen.drafts[0]["host_alias"] = None
            screen.drafts[1]["host_alias"] = None
            screen.drafts[1]["dev_hub"] = ""
            screen._load_row()
            screen.query_one("#alias-input").value = ""
            await pilot.click("#review-button")
            await pilot.pause()
            assert screen.selected == 1
            assert "Job 2" in str(screen.query_one("#isolated-error").content)
            assert "Dev Hub" in str(screen.query_one("#isolated-error").content)

    asyncio.run(scenario())


def _status(run_id: str, alias: str, actions: list[str]) -> dict:
    return {
        "run_id": run_id, "host_alias": alias, "status": "queued", "stale": False,
        "steps": 0, "planned_steps": 14, "task": "", "age_seconds": 2,
        "host_verified": False, "step_seconds": 0, "retries": 0, "ram_mib": None,
        "peak_mib": None, "job_dir": f"/private/jobs/{run_id}", "reason": "",
        "paused_after_step": None, "actions": actions, "attempt": 1,
    }


def test_dashboard_selects_jobs_and_requires_confirmation_before_cancel(monkeypatch) -> None:
    rows = [_status("run-a", "sf-a", ["cancel"]), _status("run-b", "sf-b", ["resume"])]
    monkeypatch.setattr(isolated_dashboard.launcher, "statuses", lambda paths: rows)

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            manager.push_screen(isolated_dashboard.JobsScreen())
            await pilot.pause()
            screen = manager.screen
            assert "sf-a" in str(screen.query_one("#jobs-details").content)
            await pilot.click("#job-cancel")
            await pilot.pause()
            assert "Press again to confirm" in str(screen.query_one("#jobs-note").content)
            table = screen.query_one("#jobs-table")
            table.move_cursor(row=1)
            await pilot.pause()
            assert "sf-b" in str(screen.query_one("#jobs-details").content)
            assert screen.query_one("#job-resume").disabled is False
            assert screen.query_one("#job-cancel").disabled is True

    asyncio.run(scenario())


def test_dashboard_refresh_error_is_visible_and_keeps_actions_disabled(monkeypatch) -> None:
    def fail(_paths):
        raise ValueError("status unavailable")

    monkeypatch.setattr(isolated_dashboard.launcher, "statuses", fail)

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(100, 28)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            manager.push_screen(isolated_dashboard.JobsScreen())
            await pilot.pause()
            screen = manager.screen
            assert str(screen.query_one("#jobs-note").content) == "status unavailable"
            assert screen.query_one("#job-open").disabled
            assert "No isolated jobs found" in str(screen.query_one("#jobs-details").content)

    asyncio.run(scenario())


def test_review_requires_successful_check_and_explicit_create(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults", lambda context, image: (context, image))
    checked = []
    submitted = []
    path = tmp_path / "run-test"
    monkeypatch.setattr(isolated_dashboard, "prepare_review",
                        lambda drafts, options, cleanup: (checked.append((drafts, options)) or ([path], ["digest"], "Review details")))
    monkeypatch.setattr(isolated_dashboard.launcher, "submit",
                        lambda paths, **options: submitted.append((paths, options)))
    monkeypatch.setattr(isolated_dashboard.launcher, "statuses", lambda paths: [])

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            manager.push_screen(isolated_dashboard.ReviewScreen(
                [{"scenario_id": "ent-default"}], context="desktop", image="sha256:test",
                workers=1, verification=None))
            await pilot.pause()
            screen = manager.screen
            assert len(checked) == 1
            assert checked[0][1]["verification"] is None
            assert "Verify off" in str(screen.query_one("#review-details").content)
            assert screen.query_one("#create-jobs").disabled is False
            assert not submitted
            assert await pilot.click("#create-jobs")
            await pilot.pause(0.1)
            assert len(submitted) == 1
            assert submitted[0][0] == [path]
            assert submitted[0][1]["verification"] is None

    asyncio.run(scenario())


def test_review_check_failure_never_enables_create(monkeypatch) -> None:
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults", lambda context, image: (context, image))
    def reject(*_args):
        raise ValueError("Hub capacity unavailable")

    monkeypatch.setattr(isolated_dashboard, "prepare_review", reject)

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            manager.push_screen(isolated_dashboard.ReviewScreen(
                [{"scenario_id": "ent-default"}], context="desktop", image="sha256:test",
                workers=1, verification=None))
            await pilot.pause()
            screen = manager.screen
            assert "Check failed" in str(screen.query_one("#review-header").content)
            assert "Hub capacity unavailable" in str(screen.query_one("#review-details").content)
            assert screen.query_one("#create-jobs").disabled

    asyncio.run(scenario())


def test_escape_returns_from_review_and_preserves_wizard(monkeypatch) -> None:
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults", lambda context, image: (context, image))
    monkeypatch.setattr(isolated_dashboard, "prepare_review",
                        lambda *_args: ([], [], "Review details"))

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            wizard = manager.screen
            manager.push_screen(isolated_dashboard.ReviewScreen(
                [{"scenario_id": "ent-default"}], context="desktop", image="sha256:test",
                workers=1, verification=None))
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert manager.screen is wizard

    asyncio.run(scenario())


def test_jobs_dashboard_reports_malformed_status_rows(monkeypatch) -> None:
    monkeypatch.setattr(isolated_dashboard.launcher, "statuses", lambda _paths: [{"run_id": "broken"}])

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            manager.push_screen(isolated_dashboard.JobsScreen())
            await pilot.pause()
            screen = manager.screen
            assert "host_alias" in str(screen.query_one("#jobs-note").content)
            assert screen.query_one("#jobs-table").row_count == 0

    asyncio.run(scenario())


def test_keyboard_help_describes_navigation_and_uses_exit(monkeypatch) -> None:
    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            # The key panel lists active bindings even when hidden from the footer.
            bindings = {key: active.binding for key, active in manager.screen.active_bindings.items()}
            assert {key: bindings[key].description for key in ("up", "down", "left", "right")} == {
                "up": "Previous control",
                "down": "Next control",
                "left": "Previous button",
                "right": "Next button",
            }
            for key in ("ctrl+x", "escape", "ctrl+q"):
                assert bindings[key].description == "Exit"
                assert "quit" not in bindings[key].tooltip.lower()
            assert bindings["ctrl+x"].action == bindings["escape"].action == "safe_exit"
            assert bindings["ctrl+q"].action == "quit" and bindings["ctrl+q"].priority
            commands = {cmd.title: cmd.help for cmd in manager.get_system_commands(manager.screen)}
            assert "Exit" in commands and "Quit" not in commands
            notices = []
            monkeypatch.setattr(manager, "notify", lambda message, *, title: notices.append((title, message)))
            manager.action_help_quit()
            assert notices[0][0] == "Exit" and "Ctrl+X" in notices[0][1]
            await pilot.press("right", "enter")
            await pilot.pause()
            manager.screen.query_one("#isolated-jobs").focus()
            await pilot.pause()
            assert manager.screen.active_bindings["enter"].binding.action == "select_cursor"

    asyncio.run(scenario())


@pytest.mark.parametrize("key", ["enter", "space"])
def test_enter_and_space_press_a_focused_home_button(monkeypatch, key) -> None:
    monkeypatch.setattr(hubs, "default_hub", lambda: "hub-main")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: ["hub-main"])

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 32)) as pilot:
            await pilot.press("right")
            await pilot.pause()
            assert manager.focused.id == "isolated-runner"
            await pilot.press(key)
            await pilot.pause()
            screen = manager.screen
            assert isinstance(screen, isolated_wizard.IsolatedWizardScreen)
            # Space stays text in a field and never presses a button from a table.
            field = screen.query_one("#alias-input")
            field.focus()
            await pilot.pause()
            field.value = ""
            await pilot.press("a", "space")
            await pilot.pause()
            assert field.value == "a " and manager.screen is screen
            table = screen.query_one("#isolated-jobs")
            table.focus()
            await pilot.pause()
            assert "space" not in screen.active_bindings or not manager.check_action("press_focused", ())
            assert screen.active_bindings["enter"].binding.action == "select_cursor"
            await pilot.press("space")
            await pilot.pause()
            assert manager.screen is screen and manager.focused is table

    asyncio.run(scenario())
