"""Tests for scripts.build_harness.tui.app safety behaviors."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import queue
import shlex
import signal
import subprocess
import sys
import time
from threading import Event, Thread, Timer, current_thread, main_thread
from typing import Callable

import pytest
from textual.widgets import Button, RichLog, Static

from scripts.build_harness.harness import execution as entry_signals
from scripts.build_harness.harness import org_identity, scenario_runner
from scripts.build_harness.tui import __main__ as entry
from scripts.build_harness.tui import app, runner
from scripts.build_harness.tui.state import BuildConfig


_ORG_ID, _OTHER_ID = "00D000000000001AAA", "00D000000000002AAA"
_SIGNUP = {"step_number": 0, "org_id": _ORG_ID, "sf_alias": "a-project__demo"}  # what a build reports after the signup


def _answers(command: list[str], *, named: str = _ORG_ID, registered: str = _ORG_ID) -> subprocess.CompletedProcess[str]:
    """A stand-in for the two reads of which org an alias names: the Salesforce CLI's, and CumulusCI's registration."""
    if command[:3] == ["sf", "org", "display"]:
        return subprocess.CompletedProcess(command, 0, json.dumps({"result": {"id": named}}), "")
    assert command[1] == "-c" and "get_org" in command[2], command
    return subprocess.CompletedProcess(command, 0, json.dumps({"live": True, "org_id": registered}), "")


def _stand_in_for_commands(monkeypatch, run: Callable[..., subprocess.CompletedProcess[str]]) -> None:
    """Every command the app would run goes to `run`, those of the harness's own reads of an org's id included."""
    monkeypatch.setattr(subprocess, "run", run)
    for read in ("display_org_id", "check_cci_binding"):  # the suite replaces them by default
        monkeypatch.setattr(scenario_runner, read, getattr(org_identity, read))


def _config(alias: str = "ent-tui-a3f9") -> BuildConfig:
    return BuildConfig(org_shape="ent", org_alias=alias, days=30, flag_overrides={})


async def _until(happened: Callable[[], object], what: str) -> None:
    """Wait for a condition, not for the clock: how long the window needs depends on the machine's load."""
    deadline = time.monotonic() + 20
    while not happened():
        assert time.monotonic() < deadline, f"not within 20 seconds: {what}"
        await asyncio.sleep(0.02)


async def _output_controls(manager: app.BuildManagerApp) -> None:
    await _until(
        lambda: isinstance(manager.screen, app.OutputScreen) and manager.screen.is_mounted
        and manager.screen.query("#stop-button") and manager.screen.query("#exit-button"),
        "the output screen has its buttons",
    )


def _log_lines(output: app.OutputScreen) -> list[str]:
    """What the log shows. It holds back what is written to it until it knows its size, so wait for the lines."""
    return [line.text.strip() for line in output.query_one("#log", RichLog).lines]


def _hold_back_the_buttons(monkeypatch) -> Event:
    """The output screen's button row is not built before the returned event is set."""
    build = Event()

    class SlowRow(app.Horizontal):
        async def on_compose(self) -> None:
            # Textual cannot close a widget that is still being built, so give up when the app ends.
            while self.id == "output-actions" and not build.is_set() and self.app.is_running:
                await asyncio.sleep(0.01)

    monkeypatch.setattr(app, "Horizontal", SlowRow)
    return build


def test_validate_alias_rejects_path_separators_and_traversal() -> None:
    assert app._validate_alias_and_days("../escape", "7") is not None
    assert app._validate_alias_and_days("ent/tui", "7") is not None
    assert app._validate_alias_and_days(r"ent\\tui", "7") is not None


def test_persistent_run_logger_sanitizes_alias_fragment(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / ".harness" / "tui-runs")
    logger = app.PersistentRunLogger(
        config=_config(alias="../unsafe/alias"),
        settings_snapshot={},
        effective_flags={},
    )
    # Run id/path must remain inside the configured output root.
    assert ".." not in logger.run_id
    assert "/" not in logger.run_id
    assert logger.run_dir.resolve().is_relative_to((tmp_path / ".harness" / "tui-runs").resolve())


def test_the_run_files_never_hold_the_org_password(tmp_path, monkeypatch) -> None:
    """Every file of a TUI run, for the row `cci org info` prints. The value is invented."""
    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / "tui-runs")
    logger = app.PersistentRunLogger(config=_config(), settings_snapshot={}, effective_flags={})
    command = tmp_path / "command.py"
    command.write_text("print('  \\x1b[1mpassword\\x1b[0m    Inv3nted#Value!42abc  ')\nraise SystemExit(1)\n")
    result = runner._run_command(
        [sys.executable, str(command)],
        stop_event=Event(),
        emit=logger.record_event,
        phase="materialize_org",
        step_number=0,
        step_label="org_info:demo",
        cwd=tmp_path,
    )
    logger.finalize(
        status="failed", total_steps=1, completed_steps=0, elapsed_seconds=1.0,
        terminal_payload={"failure_signature": result["failure_signature"]},
    )
    files = {path.name: path.read_text(encoding="utf-8") for path in logger.run_dir.iterdir()}
    assert len(files) == 4
    assert not [name for name, text in files.items() if "Inv3nted" in text]
    for name in ("events.jsonl", "command-output.log", "run_summary.json"):
        assert "<redacted>" in files[name], name


def test_stop_and_exit_deletes_only_orgs_created_in_run(monkeypatch) -> None:
    manager = app.BuildManagerApp()
    manager._active_org_alias = "existing-org"
    manager.org_created_in_run = False
    deleted_aliases: list[str] = []
    exits: list[bool] = []
    notices: list[str] = []
    monkeypatch.setattr(manager, "_delete_scratch_org", lambda alias: deleted_aliases.append(alias))
    monkeypatch.setattr(manager, "exit", lambda: exits.append(True))
    monkeypatch.setattr(manager, "notify", lambda message, **_kwargs: notices.append(str(message)))

    manager.stop_and_exit(delete_org=True)

    assert deleted_aliases == []
    assert any("Skipping delete" in message for message in notices)
    assert exits == [True]


def _delete(monkeypatch, *, returncode: int = 0, stdout: str = "") -> tuple[list[list[str]], app.BuildManagerApp, list[str]]:
    """Run the app's own delete with a stand-in for its command. Returns the command, the app and its notices."""
    manager = app.BuildManagerApp()
    commands: list[list[str]] = []
    notices: list[str] = []

    def run(command, **_kwargs):
        if command[:3] != ["cci", "org", "scratch_delete"]:
            return _answers(command)
        commands.append(command)
        return subprocess.CompletedProcess(command, returncode, stdout, "")

    _stand_in_for_commands(monkeypatch, run)
    monkeypatch.setattr(manager, "notify", lambda message, **_kwargs: notices.append(str(message)))
    manager.org_not_deleted, manager.created_org_id = "demo", _ORG_ID
    manager._delete_scratch_org("demo")
    manager._drain_events(everything=True)
    return commands, manager, notices


needs_cumulusci = pytest.mark.skipif(
    importlib.util.find_spec("cumulusci") is None, reason="needs CumulusCI, for its own delete command")
_run_process = subprocess.run  # the tests replace the app's


def _with_cumulusci(code: str, *arguments: str) -> str:
    """What the code prints, in a process of its own: importing CumulusCI empties the path of our `tasks` package."""
    code = f"import inspect, sys\nfrom cumulusci.cli.org import org_scratch_delete as command\n{code}"
    return _run_process([sys.executable, "-c", code, *arguments], capture_output=True, text=True, check=True).stdout


def test_the_delete_command_is_the_one_cumulusci_has(monkeypatch) -> None:
    commands, manager, notices = _delete(monkeypatch)
    assert commands == [["cci", "org", "scratch_delete", "demo"]]
    assert manager.org_not_deleted == ""
    assert notices == ["Deleted scratch org 'demo'."]


@needs_cumulusci
def test_cumulusci_accepts_the_delete_command(monkeypatch) -> None:
    """Parsed by the real command's own parameters. Nothing runs: no keychain and no org."""
    (argv,), _, _ = _delete(monkeypatch)
    parse = "print(command.name, command.make_context(command.name, sys.argv[1:]).params)"
    printed = _with_cumulusci(parse, *argv[3:])
    assert printed.startswith(argv[2] + " ") and "'demo'" in printed


@needs_cumulusci
def test_a_delete_that_cumulusci_could_not_do_is_not_reported_as_done(monkeypatch) -> None:
    """It prints the error and exits with 0. Its own code prints it here, for an org that is a stand-in."""
    printed = _with_cumulusci("""
class runtime:
    class keychain:
        class get_org:
            scratch = True
            def __init__(self, name): pass
            def delete_org(self): raise RuntimeError("Failed to delete scratch org")
inspect.unwrap(command.callback)(runtime, "demo")
""")
    _, manager, notices = _delete(monkeypatch, stdout=printed)
    assert manager.org_not_deleted == "demo"
    assert manager.not_deleted_reason == "Failed to delete scratch org"
    assert notices == ["Could not confirm that 'demo' was deleted: Failed to delete scratch org"]


def test_a_delete_that_cumulusci_skipped_is_not_reported_as_done(monkeypatch) -> None:
    """Its own record of the org can be missing after a signup that worked."""
    _, manager, notices = _delete(monkeypatch, stdout="Skipping org deletion: the scratch org does not exist.")
    assert manager.org_not_deleted == "demo"
    assert len(notices) == 1 and notices[0].startswith("Could not confirm that 'demo' was deleted: CumulusCI has no record")


@pytest.mark.parametrize("columns", [22, 27, 80])
def test_a_skipped_delete_is_recognised_at_any_terminal_width(monkeypatch, cumulusci_skips_the_delete, columns) -> None:
    """CumulusCI wraps its log lines, also inside a word, at the width it is given."""
    monkeypatch.setenv("COLUMNS", str(columns))
    manager = app.BuildManagerApp()
    monkeypatch.setattr(manager, "notify", lambda *_args, **_kwargs: None)
    _stand_in_for_commands(monkeypatch, lambda command, **kwargs: (
        _run_process(cumulusci_skips_the_delete, **kwargs) if command[0] == "cci" else _answers(command)))
    manager.org_not_deleted, manager.created_org_id = "demo", _ORG_ID
    manager._delete_scratch_org("demo")
    manager._drain_events(everything=True)
    assert manager.org_not_deleted == "demo"
    assert manager.not_deleted_reason.startswith("CumulusCI has no record")


@pytest.mark.parametrize("matched", [True, False])
@pytest.mark.parametrize("alias", ["demo", "demo blue", "demo #blue"])
def test_the_suggested_delete_commands_name_the_whole_org(monkeypatch, capsys, alias, matched) -> None:
    def run(manager: app.BuildManagerApp) -> None:
        manager.org_not_deleted = alias
        manager.org_created_in_run, manager.delete_check_matched = True, matched
        manager.created_org_id, manager.created_sf_alias = _ORG_ID, f"a-project__{alias}"

    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    entry.main()
    commands = [line.split(": ", 1)[1] for line in capsys.readouterr().err.splitlines()[1:]]
    assert [shlex.split(command, comments=True) for command in commands] == ([
        ["cci", "org", "scratch_delete", alias],
        ["sf", "org", "delete", "scratch", "--target-org", f"a-project__{alias}"],
    ] if matched else [["sf", "org", "display", "--target-org", f"a-project__{alias}"]])


def _building(
    manager: app.BuildManagerApp, *, cleanup_seconds: float, created_org: bool = False, warning: str = "", org_id: str = _ORG_ID
) -> list[str]:
    """Give the app a running build whose step takes a moment to clean up. Returns what happened, in order."""
    happened: list[str] = []
    manager._active_org_alias = "demo"

    def run() -> None:
        manager._stop_event.wait(30)
        time.sleep(cleanup_seconds)
        if created_org:
            manager._event_queue.put(runner.RunEvent(
                kind=runner.RunEventKind.COMMAND_FINISHED,
                payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
            manager._event_queue.put(runner.RunEvent(
                kind=runner.RunEventKind.STEP_SUCCEEDED, payload={**_SIGNUP, "org_id": org_id}))
        manager.stop_warning = warning
        manager._event_queue.put(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={}))
        happened.append("step cleaned up")

    manager._delete_scratch_org = lambda alias: happened.append(f"deleted {alias}")
    manager._runner_thread = Thread(target=run, daemon=True)
    manager._runner_thread.start()
    return happened


@pytest.mark.parametrize("button, deleted", [("keep-exit-button", []), ("delete-exit-button", ["deleted demo"])])
def test_leaving_a_running_build_waits_for_its_step_and_then_obeys_the_choice(button, deleted) -> None:
    """The step still cleans up, and is still using the org, after the stop. A failure must not delete a kept org."""
    async def scenario() -> tuple[list[str], str, bool]:
        manager = app.BuildManagerApp()
        async with manager.run_test() as pilot:
            happened = _building(manager, cleanup_seconds=1.0, created_org=True)
            manager.action_safe_exit()
            await pilot.pause()
            await pilot.click(f"#{button}")
            await pilot.pause()
            assert happened == []
            message = str(manager.screen.query_one("#exit-confirm-message", Static).render())
            disabled = all(item.disabled for item in manager.screen.query(Button))
            while manager.is_running and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
        return happened, message, disabled

    deadline = time.monotonic() + 20
    happened, message, disabled = asyncio.run(scenario())
    assert happened == ["step cleaned up", *deleted]
    assert "Stopping the running step" in message
    assert disabled


def test_leaving_after_an_unclean_stop_shows_what_is_left_before_the_window_closes() -> None:
    warning = "THE STEP DID NOT STOP: process 4711, /plans/export.json [x]"

    async def scenario() -> None:
        manager = app.BuildManagerApp()
        async with manager.run_test() as pilot:
            _building(manager, cleanup_seconds=0.2, warning=warning)
            manager.action_safe_exit()
            await pilot.pause()
            await pilot.click("#keep-exit-button")
            message = manager.screen.query_one("#exit-confirm-message", Static)
            while "4711" not in str(message.render()) and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
            assert str(message.render()) == warning
            assert manager.is_running
            assert [item.id for item in manager.screen.query(Button) if item.display] == ["leave-button"]
            await pilot.pause()
            await pilot.click("#leave-button")
            while manager.is_running and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
            assert not manager.is_running

    deadline = time.monotonic() + 20
    asyncio.run(scenario())


@pytest.mark.parametrize("warning", ["", "THE STEP DID NOT STOP"])
def test_stop_build_says_that_it_is_stopping_and_how_it_ended(monkeypatch, warning) -> None:
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        stop_event.wait(20)
        time.sleep(1.0)
        if warning:
            emit(runner.RunEvent(kind=runner.RunEventKind.STOP_WARNING, payload={"message": warning}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_CANCELLED, payload={}))
        return 130

    async def scenario() -> tuple[str, bool, str]:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            button = manager.screen.query_one("#stop-button", Button)
            shown = manager.screen.query_one("#run-status", Static)
            await _until(lambda: str(shown.render()).startswith("Running"), "the window shows that the run began")
            button.press()
            await _until(lambda: button.disabled, "the stop is under way")
            stopping = str(shown.render()), button.disabled
            banner = manager.screen.query_one("#run-banner", Static)
            deadline = time.monotonic() + 20
            while not banner.has_class("banner-visible") and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
            return (*stopping, str(banner.render()))

    monkeypatch.setattr(app, "run_build", run_build)
    status, disabled, banner = asyncio.run(scenario())
    assert status == "Stopping"
    assert disabled
    assert banner.startswith("BUILD CANCELLED")
    assert ("NOT CLEANLY" in banner) == bool(warning)


def _flood(manager: app.BuildManagerApp, seconds: float) -> None:
    """Put output lines in the app's queue faster than the window can show them."""
    line = runner.RunEvent(kind=runner.RunEventKind.COMMAND_OUTPUT, payload={"line": "x" * 60})
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        for _ in range(500):
            manager._event_queue.put(line)
        time.sleep(0.001)


def test_the_window_keeps_up_with_a_step_that_prints_without_pause(monkeypatch) -> None:
    """Else no key or button works, Stop Build included, for as long as the step prints."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        until = time.monotonic() + 8
        while not stop_event.is_set() and time.monotonic() < until:
            _flood(manager, 0.1)
        stopped.append(stop_event.is_set())
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_CANCELLED, payload={}))
        return 130

    async def scenario() -> tuple[float, str]:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            await asyncio.sleep(1)  # for the lines to pile up
            manager.screen.query_one("#stop-button", Button).press()
            pressed = time.monotonic()
            banner = manager.screen.query_one("#run-banner", Static)
            while not banner.has_class("banner-visible") and time.monotonic() < pressed + 20:
                await asyncio.sleep(0.05)
            seconds = time.monotonic() - pressed
            await _until(lambda: _log_lines(manager.screen), "the log shows its lines")
            return seconds, "\n".join(_log_lines(manager.screen))

    stopped: list[bool] = []
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    seconds, shown = asyncio.run(scenario())
    assert stopped == [True]
    assert seconds < 10
    assert "lines of output are not shown here" in shown


@pytest.mark.parametrize("button", ["exit-button", "stop-button", "ctrl+q"])
def test_the_end_of_a_run_counts_though_the_window_has_not_shown_it_yet(monkeypatch, button) -> None:
    """Leaving at once must still delete the failed build's org, and `Stop Build` must not skip the result."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                             payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
        ready.wait(20)
        _flood(manager, 0.5)
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={}))
        return 10

    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.delete_org_on_failure = True
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            ready.set()
            manager._runner_thread.join()  # blocks the window too, so the failure is certain to wait
            output = manager.screen
            if button == "ctrl+q":
                await manager.action_quit()
            else:
                output.on_button_pressed(Button.Pressed(output.query_one(f"#{button}", Button)))
            if button == "stop-button":
                assert manager.screen is output
                banner = output.query_one("#run-banner", Static)
                deadline = time.monotonic() + 20
                while not banner.has_class("banner-visible") and time.monotonic() < deadline:
                    await asyncio.sleep(0.05)
                assert str(banner.render()) == "BUILD FAILED"
        manager.stop_run_and_wait()  # as the program does
        assert deleted == ["demo"]
        assert manager.org_not_deleted == "demo"  # the stand-in for the delete never says that it worked
        assert manager.org_created_in_run  # so the terminal can say how to delete it

    deleted: list[str] = []
    ready = Event()
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    monkeypatch.setattr(manager, "_delete_scratch_org", deleted.append)
    asyncio.run(scenario())


def test_events_wait_for_the_output_screen_to_build_its_controls(monkeypatch) -> None:
    """Else a build whose first event comes before the buttons ends the app."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        for line in ("first", "second", "third"):
            emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_OUTPUT, payload={"line": line}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={"message": "the end"}))
        return 10

    async def scenario() -> list[str]:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            output = manager.screen
            await _until(lambda: output.query("#log"), "the screen is built in part")
            manager._runner_thread.join()
            assert not output.query("#stop-button")
            manager._drain_events()  # as the app's timer does
            assert manager._event_queue.qsize() == 5
            build.set()
            await _until(lambda: output.query("#run-banner.banner-visible"), "the result is shown")
            await _until(lambda: len(_log_lines(output)) >= 5, "the log shows the five events")
            return _log_lines(output)

    build = _hold_back_the_buttons(monkeypatch)
    monkeypatch.setattr(app, "run_build", run_build)
    started, *rest = asyncio.run(scenario())
    assert started.startswith("Build started")
    assert rest == ["first", "second", "third", "the end"]


def test_stop_build_counts_though_the_window_has_not_shown_that_the_run_began(monkeypatch) -> None:
    """And what the build did before the stop, shown after it, does not make it look like it still runs."""
    def run_build(*, config, stop_event, emit) -> int:
        begin.wait(20)
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.STEP_STARTED,
                             payload={"step_number": 1, "target_type": "flow", "target_name": "prepare_core"}))
        began.set()
        stopped.append(stop_event.wait(20))
        cleaned_up.wait(20)
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_CANCELLED, payload={}))
        return 130

    async def scenario() -> str:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            output = manager.screen
            begin.set()
            assert began.wait(20)  # blocks the window too, so the event is certain to wait
            assert manager.has_events_waiting()
            button = output.query_one("#stop-button", Button)
            output.on_button_pressed(Button.Pressed(button))
            await _until(lambda: not manager.has_events_waiting(), "the window has handled the events")
            assert output.step_views[1].status == "running"
            assert str(output.query_one("#run-status", Static).render()) == "Stopping"
            assert button.disabled
            cleaned_up.set()
            await _until(lambda: output.query("#run-banner.banner-visible"), "the result is shown")
            assert not button.disabled
            return str(output.query_one("#run-banner", Static).render())

    begin, began, cleaned_up = Event(), Event(), Event()
    stopped: list[bool] = []
    monkeypatch.setattr(app, "run_build", run_build)
    assert asyncio.run(scenario()) == "BUILD CANCELLED"
    assert stopped == [True]


@pytest.mark.parametrize("key", ["ctrl+x", "ctrl+q"])
def test_leaving_before_the_output_screen_is_built_still_deletes_the_failed_org(monkeypatch, key) -> None:
    """The key waits for the screen too. The events that wait say that this run created the org."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                             payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={}))
        return 10

    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            output = manager.screen
            await _until(lambda: output.query("#log"), "the screen is built in part")
            manager._runner_thread.join()
            manager.simulate_key(key)
            manager._drain_events()  # as the app's timer does
            assert manager._event_queue.qsize() == 3
            build.set()
            await _until(lambda: not manager.is_running, "the app ends")
        manager.stop_run_and_wait()  # as the program does
        assert deleted == ["demo"]

    deleted: list[str] = []
    build = _hold_back_the_buttons(monkeypatch)
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    monkeypatch.setattr(manager, "_delete_scratch_org", deleted.append)
    asyncio.run(scenario())


def _fails_after_creating_the_org(*, config, stop_event, emit) -> int:
    emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
    emit(runner.RunEvent(kind=runner.RunEventKind.STEP_SKIPPED, payload={
        "step_number": 1, "target_type": "flow", "target_name": "prepare_core", "completed_steps": 1}))
    emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                         payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
    emit(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={}))
    return 10


def _start_a_build_that_has_failed(manager: app.BuildManagerApp) -> None:
    """Without a pause, so that the output screen is not built and every event waits."""
    manager.persistent_logging_enabled = False
    manager.delete_org_on_failure = True
    manager.selected_shape, manager.alias = "ent", "demo"
    manager.start_build_and_show_output()
    manager._runner_thread.join()
    assert manager._event_queue.qsize() == 4
    assert not manager.screen.is_mounted


@pytest.mark.parametrize("key", ["ctrl+x", "ctrl+q"])
def test_a_key_from_before_the_output_screen_still_deletes_the_failed_org(monkeypatch, key) -> None:
    """Ctrl+Q runs before the screen has a single widget, so the events have nowhere to be shown.

    Ctrl+X goes to the screen itself, which handles it once it is built.
    """
    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)) as pilot:
            await pilot.pause()
            manager.simulate_key(key)
            _start_a_build_that_has_failed(manager)
            await _until(lambda: not manager.is_running, "the app ends")

    deleted: list[str] = []
    monkeypatch.setattr(app, "run_build", _fails_after_creating_the_org)
    manager = app.BuildManagerApp()
    monkeypatch.setattr(manager, "_delete_scratch_org", deleted.append)
    asyncio.run(scenario())
    manager.stop_run_and_wait()  # as the program does
    assert deleted == ["demo"]
    assert manager._completed_steps == 1  # for the run's summary file


def test_an_exit_while_the_output_screen_is_being_built_is_not_a_crash(monkeypatch) -> None:
    """Textual builds no more controls once the app is ending, but it still says that the screen is mounted."""
    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)):
            _start_a_build_that_has_failed(manager)
            output = manager.screen
            await _until(lambda: output.query("#log"), "the screen is built in part")
            manager.exit()  # what the app's signal handler calls
            build.set()
            await _until(lambda: not manager.is_running, "the app ends")

    build = _hold_back_the_buttons(monkeypatch)
    monkeypatch.setattr(app, "run_build", _fails_after_creating_the_org)
    manager = app.BuildManagerApp()
    asyncio.run(scenario())  # which raises the error of a crash
    assert manager.return_code == 0


@pytest.mark.parametrize("end, code", [("crash", 1), ("kill", 0)])
def test_what_waits_when_the_app_ends_abruptly_still_counts(monkeypatch, capsys, end, code) -> None:
    """The failed build's org is deleted, and a crash is not reported as success."""
    class BrokenRow(app.Horizontal):
        def on_compose(self) -> None:
            if self.id == "output-actions" and end == "crash":
                raise RuntimeError("no buttons today")

    async def scenario(pilot) -> None:
        _start_a_build_that_has_failed(pilot.app)
        if end == "kill":
            pilot.app.exit()  # what the app's signal handler calls
        await _until(lambda: not pilot.app.is_running, "the app ends")

    deleted: list[str] = []
    run = app.BuildManagerApp.run
    monkeypatch.setattr(app, "Horizontal", BrokenRow)
    monkeypatch.setattr(app, "run_build", _fails_after_creating_the_org)
    monkeypatch.setattr(app.BuildManagerApp, "run", lambda manager: run(
        manager, headless=True, size=(140, 50), auto_pilot=scenario))
    monkeypatch.setattr(app.BuildManagerApp, "_delete_scratch_org", lambda _manager, alias: deleted.append(alias))
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    exit_code = entry.main()
    assert deleted == ["demo"]
    assert exit_code == code
    printed = capsys.readouterr().err
    assert "Could not confirm that 'demo' was deleted" in printed  # the stand-in for the delete never says that it worked


def test_a_result_that_comes_as_the_window_finds_nothing_waiting_is_the_only_one(monkeypatch) -> None:
    """The build ends between the look at its events and the look at its thread."""
    class EndsTheBuildWhenEmpty(queue.Queue):
        def get_nowait(self):
            try:
                return super().get_nowait()
            except queue.Empty:
                if began.is_set():
                    end.set()
                    manager._runner_thread.join()
                raise

    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        began.set()
        end.wait(20)
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_SUCCEEDED, payload={}))
        return 0

    async def scenario() -> str:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            output = manager.screen
            await _until(lambda: output.query("#run-banner.banner-visible"), "the result is shown")
            await _until(lambda: not manager.has_events_waiting(), "the window has handled the events")
            return str(output.query_one("#run-banner", Static).render())

    began, end = Event(), Event()
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    manager._event_queue = EndsTheBuildWhenEmpty()
    assert asyncio.run(scenario()) == "BUILD SUCCEEDED"


def _run_to_its_result(
    monkeypatch, manager: app.BuildManagerApp, run_build, *, ended_after: str = ""
) -> tuple[list[str], str, str, list[str]]:
    """Run a stand-in build. Returns the results it queued, the banner, the log and the deleted orgs."""
    class Recorded(queue.Queue):
        def put(self, event, *args, **kwargs) -> None:
            if event.kind in app.RUN_RESULTS:
                results.append(str(event.kind))
            super().put(event, *args, **kwargs)
            if event.kind == ended_after:
                raise SystemExit

    async def scenario() -> tuple[str, str]:
        async with manager.run_test(size=(140, 50)):
            manager.delete_org_on_failure = True
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            output = manager.screen
            manager._runner_thread.join()  # so that every event waits
            await _until(lambda: output.is_mounted and not manager.has_events_waiting(), "the events are handled")
            await _until(lambda: _log_lines(output), "the log shows its lines")
            return str(output.query_one("#run-banner", Static).render()), "\n".join(_log_lines(output))

    results: list[str] = []
    deleted: list[str] = []
    monkeypatch.setattr(app, "run_build", run_build)
    monkeypatch.setattr(manager, "_delete_scratch_org", deleted.append)
    manager._event_queue = Recorded()
    shown = asyncio.run(scenario())
    manager.stop_run_and_wait()  # as the program does
    return results, *shown, deleted


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_result_still_counts_when_the_thread_is_ended_while_it_logs_it(monkeypatch, tmp_path) -> None:
    def record_event(_logger, event) -> None:
        if event.kind == runner.RunEventKind.RUN_FAILED:
            raise SystemExit

    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / "tui-runs")
    monkeypatch.setattr(app.PersistentRunLogger, "record_event", record_event)
    results, banner, _, deleted = _run_to_its_result(
        monkeypatch, app.BuildManagerApp(), _fails_after_creating_the_org)
    assert results == ["run_failed"]
    assert banner == "BUILD FAILED"
    assert deleted == ["demo"]


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_the_first_result_of_a_run_is_the_one_that_counts(monkeypatch, tmp_path) -> None:
    """The thread is ended right after it gave the result, so it reports a missing one too."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                             payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_SUCCEEDED, payload={}))
        return 0

    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / "tui-runs")
    results, banner, shown, deleted = _run_to_its_result(
        monkeypatch, app.BuildManagerApp(), run_build, ended_after="run_succeeded")
    assert results == ["run_succeeded", "run_failed"]
    assert banner == "BUILD SUCCEEDED"
    assert "stopped unexpectedly" not in shown
    assert deleted == []


def test_an_error_after_the_result_does_not_change_the_result(monkeypatch, tmp_path) -> None:
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                             payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_SUCCEEDED, payload={}))
        raise OSError("the workspace is still there")

    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / "tui-runs")
    results, banner, shown, deleted = _run_to_its_result(monkeypatch, app.BuildManagerApp(), run_build)
    assert results == ["run_succeeded"]
    assert banner == "BUILD SUCCEEDED"
    assert "which stands: OSError" in shown
    assert deleted == []


def test_a_build_that_ends_without_a_result_is_shown_as_failed(monkeypatch) -> None:
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        return 0

    async def scenario() -> tuple[str, list[str]]:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _output_controls(manager)
            output = manager.screen
            await _until(lambda: output.query("#run-banner.banner-visible"), "the result is shown")
            await _until(lambda: len(_log_lines(output)) >= 2, "the log shows both events")
            return str(output.query_one("#run-banner", Static).render()), _log_lines(output)

    monkeypatch.setattr(app, "run_build", run_build)
    banner, shown = asyncio.run(scenario())
    assert banner == "BUILD FAILED"
    assert "runner_thread_exited_without_terminal_event" in "".join(shown)


def test_an_output_screen_that_cannot_be_built_ends_the_app_with_the_error(monkeypatch) -> None:
    """Not an empty window that waits for good. `__main__` then stops the build, as after any crash."""
    class BrokenRow(app.Horizontal):
        def on_compose(self) -> None:
            if self.id == "output-actions":
                raise RuntimeError("no buttons today")

    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        stopped.append(stop_event.wait(20))
        return 130

    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.start_build_and_show_output()
            await _until(lambda: not manager.is_running, "the app ends")

    stopped: list[bool] = []
    monkeypatch.setattr(app, "Horizontal", BrokenRow)
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    with pytest.raises(RuntimeError, match="no buttons today"):
        asyncio.run(scenario())
    manager.stop_run_and_wait()
    assert stopped == [True]


def test_the_buttons_while_a_finished_build_tidies_up(monkeypatch) -> None:
    """Its result is on the screen, but its thread still runs."""
    def run_build(*, config, stop_event, emit) -> int:
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_SUCCEEDED, payload={}))
        tidied.wait(20)
        return 0

    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)) as pilot:
            manager.persistent_logging_enabled = False
            manager.selected_shape, manager.alias = "ent", "demo"
            manager.org_not_deleted = "demo"  # of the build before
            manager.start_build_and_show_output()
            assert manager.org_not_deleted == ""  # this one has the same name
            await _output_controls(manager)
            output = manager.screen
            await _until(lambda: output.query("#run-banner.banner-visible"), "the result is shown")
            button = output.query_one("#stop-button", Button)
            output.on_button_pressed(Button.Pressed(button))
            assert not button.disabled
            assert not manager._stop_event.is_set()
            manager.action_safe_exit()  # nothing to ask about: the build is over
            await pilot.pause()
            assert not isinstance(manager.screen, app.ExitConfirmScreen)
            tidied.set()

    tidied = Event()
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    asyncio.run(scenario())


def test_what_a_finished_run_left_waiting_does_not_reach_the_next_one() -> None:
    async def scenario() -> None:
        manager = app.BuildManagerApp()
        async with manager.run_test():
            _flood(manager, 0.3)
            manager._event_queue.put(runner.RunEvent(kind=runner.RunEventKind.RUN_CANCELLED, payload={}))
            manager.org_not_deleted, manager.org_created_in_run = "demo", True
            manager.start_new_build_flow()
            assert (manager.org_not_deleted, manager.org_created_in_run) == ("demo", True)  # for someone who leaves now
            assert manager._event_queue.empty()
            assert manager._lines_not_shown == 0

    asyncio.run(scenario())


def test_the_exit_button_asks_about_the_org_of_the_build_that_runs() -> None:
    """The button and the keys go the same way, so a failed delete is reported for the right org."""
    async def scenario() -> str:
        manager = app.BuildManagerApp()
        async with manager.run_test() as pilot:
            manager._exit_org_alias = "the org of an earlier build"
            _building(manager, cleanup_seconds=0)
            await manager.push_screen(app.OutputScreen(config=BuildConfig(org_shape="ent", org_alias="demo", days=1)))
            await pilot.pause()
            manager.screen.query_one("#exit-button", Button).press()
            await pilot.pause()
            assert isinstance(manager.screen, app.ExitConfirmScreen)
            manager._stop_event.set()
            return manager._exit_org_alias

    assert asyncio.run(scenario()) == "demo"


@pytest.mark.parametrize(
    "why", ["quit again", "the build ended first", "the delete failed", "the delete timed out", "never created", "deleted"])
def test_the_terminal_says_when_the_org_was_not_deleted(monkeypatch, capsys, why) -> None:
    ran: list[list[str]] = []

    def run(manager: app.BuildManagerApp) -> None:
        async def scenario() -> None:
            async with manager.run_test() as pilot:
                created_later = why not in ("the build ended first", "never created")
                ran.append(_building(manager, cleanup_seconds=1.5, created_org=created_later))
                del manager._delete_scratch_org  # the real one, with its command faked below
                manager.action_safe_exit()
                await pilot.pause()
                if why == "the build ended first":  # while the person was still reading the question
                    for kind, payload in (
                        (runner.RunEventKind.COMMAND_FINISHED, {"phase": "create_org", "step_number": 0, "exit_code": 0}),
                        (runner.RunEventKind.STEP_SUCCEEDED, _SIGNUP),
                        (runner.RunEventKind.RUN_SUCCEEDED, {}),
                    ):
                        manager._event_queue.put(runner.RunEvent(kind=kind, payload=payload))
                    manager._drain_events(everything=True)
                manager.stop_and_exit(delete_org=True)
                if why == "quit again":
                    await pilot.press("ctrl+q")
                end = time.monotonic() + 20
                while manager.is_running and time.monotonic() < end:
                    await asyncio.sleep(0.05)

        asyncio.run(scenario())

    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    _stand_in_for_commands(monkeypatch, lambda command, **_kwargs: _answers(command))
    monkeypatch.setattr(app.BuildManagerApp, "_run_cci_ui_command", lambda _manager, command, **_kwargs: (
        None if why == "the delete timed out" else
        subprocess.CompletedProcess(command, 1 if why == "the delete failed" else 0, "", "Error: no such org")))
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    assert entry.main() == 0
    assert ran == [["step cleaned up"]]
    printed = capsys.readouterr().err
    assert ("Could not confirm that 'demo' was deleted" in printed) == (why != "deleted")
    assert ("was deleted: Error: no such org" in printed) == (why == "the delete failed")
    # The name may be another org's: the one that kept this run from creating its own.
    assert ("was deleted: this run did not create it" in printed) == (why == "never created")
    checked = why in ("the delete failed", "the delete timed out")
    assert ("scratch_delete" in printed) == ("sf org delete" in printed) == checked
    unchecked = why in ("quit again", "the build ended first")  # so nothing says which org the alias names now
    assert (f"Its Organization.Id is {_ORG_ID}." in printed) == ("sf org display" in printed) == unchecked


_NOW = {  # what the alias names when the delete is due, and what is said when no delete is sent
    "this build's org": ({}, ""),
    "another org": ({"named": _OTHER_ID}, f"names Organization.Id `{_OTHER_ID}`, not `{_ORG_ID}` this build signed up."),
    "another org for CumulusCI": ({"registered": _OTHER_ID}, f"names Organization.Id `{_OTHER_ID}`, not `{_ORG_ID}`."),
    "no answer": (None, f"names Organization.Id `unavailable`, not `{_ORG_ID}` this build signed up."),
    "no id recorded": ({}, "no Organization.Id was recorded for `demo` at signup."),
}


@pytest.mark.parametrize("path", ["the build failed", "the build failed after the window closed", "Delete Org and Exit"])
@pytest.mark.parametrize("now", _NOW)
def test_only_the_org_this_build_signed_up_is_deleted(monkeypatch, capsys, path, now) -> None:
    """The alias may have been given to another org during a long build. The window stays usable meanwhile."""
    named, why_not = _NOW[now]
    deletes: list[list[str]] = []
    on_the_windows_thread: list[bool] = []

    def command_result(command, **_kwargs):
        on_the_windows_thread.append(current_thread() is main_thread())
        if command[:3] == ["sf", "org", "display"]:
            assert command[4] == "a-project__demo"  # as at signup, whatever the project file says now
        time.sleep(0.1)  # longer than a program that does not wait for it
        if command[:3] == ["cci", "org", "scratch_delete"]:
            deletes.append(command)
            return subprocess.CompletedProcess(command, 0, "", "")
        if named is None:
            raise subprocess.TimeoutExpired(command, 45)
        return _answers(command, **named)

    def run(manager: app.BuildManagerApp) -> None:
        async def scenario() -> None:
            async with manager.run_test() as pilot:
                manager.delete_org_on_failure = True
                _building(manager, cleanup_seconds=0, created_org=True, org_id="" if now == "no id recorded" else _ORG_ID)
                del manager._delete_scratch_org  # the real one
                if path == "the build failed":
                    manager._stop_event.set()
                    await _until(lambda: not manager.is_building() and not manager.is_run_active()
                                 and not manager.has_events_waiting(), "the failure is handled")
                    manager.action_safe_exit()
                elif path == "the build failed after the window closed":
                    manager.exit()  # what the app's signal handler calls
                else:
                    manager.action_safe_exit()
                    await pilot.pause()
                    manager.stop_and_exit(delete_org=True)
                await _until(lambda: not manager.is_running, "the app ends")

        asyncio.run(scenario())

    _stand_in_for_commands(monkeypatch, command_result)
    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    assert entry.main() == 0
    printed = capsys.readouterr().err
    assert deletes == ([] if why_not else [["cci", "org", "scratch_delete", "demo"]])
    assert not any(on_the_windows_thread)
    assert ("Could not confirm that 'demo' was deleted: Scratch deletion skipped: " in printed) == bool(why_not)
    assert why_not in printed
    assert (f"Its Organization.Id is {_ORG_ID}." in printed) == (bool(why_not) and now != "no id recorded")
    assert "delete it with" not in printed and "sf org delete" not in printed


_CHECKED_DELETE = [["sf", "org"], [sys.executable, "-c"], ["cci", "org"]]


@pytest.mark.parametrize("choice, cleanup, org_id, sent", [
    ("keep-exit-button", True, _ORG_ID, []),
    ("keep-exit-button", True, "", []),  # the signup gave no readable id
    ("delete-exit-button", True, _ORG_ID, _CHECKED_DELETE),
    ("delete-exit-button", False, _ORG_ID, _CHECKED_DELETE),
    ("back-button", True, _ORG_ID, _CHECKED_DELETE),
    ("ctrl+q", True, _ORG_ID, _CHECKED_DELETE),
])
def test_the_choice_on_the_exit_screen_decides_about_a_build_that_fails_meanwhile(
    monkeypatch, capsys, choice, cleanup, org_id, sent
) -> None:
    """Nothing is read or deleted while the question is open. Without a choice the cleanup then runs as usual."""
    commands: list[list[str]] = []

    def command_result(command, **_kwargs):
        commands.append(command[:2])
        return subprocess.CompletedProcess(command, 0, "", "") if command[0] == "cci" else _answers(command)

    def run(manager: app.BuildManagerApp) -> None:
        async def scenario() -> None:
            async with manager.run_test(size=(140, 50)) as pilot:
                manager.delete_org_on_failure = cleanup
                _building(manager, cleanup_seconds=0, created_org=True, org_id=org_id)
                del manager._delete_scratch_org  # the real one
                manager.action_safe_exit()
                await _until(lambda: isinstance(manager.screen, app.ExitConfirmScreen) and manager.screen.is_mounted,
                             "the question is shown")
                manager._stop_event.set()  # the build ends by itself
                await _until(lambda: not manager.is_building() and not manager.is_run_active()
                             and not manager.has_events_waiting(), "the failure is handled")
                assert commands == []
                if choice == "ctrl+q":
                    await manager.action_quit()
                else:
                    await pilot.click(f"#{choice}")
                if choice == "back-button":
                    await _until(lambda: len(commands) == 3, "the cleanup runs")
                    manager.action_safe_exit()
                await _until(lambda: not manager.is_running, "the app ends")

        asyncio.run(scenario())

    monkeypatch.setattr(org_identity, "cci_python", lambda: sys.executable)
    _stand_in_for_commands(monkeypatch, command_result)
    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    assert entry.main() == 0
    assert commands == sent
    printed = capsys.readouterr().err
    assert ("Kept scratch org 'demo', as you chose." in printed) == (choice == "keep-exit-button")
    assert ("No Organization.Id was recorded for it." in printed) == (not org_id)
    assert "Could not confirm" not in printed


def test_a_build_does_not_use_the_org_id_of_the_build_before(monkeypatch) -> None:
    """Its signup fails after the alias is registered, so it has no id of its own."""
    def run_build(*, config, stop_event, emit) -> int:
        builds.append(config.org_alias)
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_STARTED, payload={"total_steps": 1}))
        emit(runner.RunEvent(kind=runner.RunEventKind.COMMAND_FINISHED,
                             payload={"phase": "create_org", "step_number": 0, "exit_code": 0}))
        if len(builds) == 1:
            emit(runner.RunEvent(kind=runner.RunEventKind.STEP_SUCCEEDED, payload={
                **_SIGNUP, "target_type": "org", "target_name": "materialize"}))
            emit(runner.RunEvent(kind=runner.RunEventKind.RUN_SUCCEEDED, payload={}))
            return 0
        emit(runner.RunEvent(kind=runner.RunEventKind.RUN_FAILED, payload={}))
        return 9

    async def scenario() -> None:
        async with manager.run_test(size=(140, 50)):
            manager.persistent_logging_enabled = False
            manager.delete_org_on_failure = True
            for number in (1, 2):
                manager.selected_shape, manager.alias = "ent", "demo"
                manager.start_build_and_show_output()
                await _output_controls(manager)
                await _until(lambda: len(builds) == number and not manager.is_building() and not manager.is_run_active()
                             and not manager.has_events_waiting(), "the build's result is handled")
                if number == 1:
                    assert manager.created_org_id == _ORG_ID
                    manager.start_new_build_flow()

    builds: list[str] = []
    commands: list[list[str]] = []
    _stand_in_for_commands(monkeypatch, lambda command, **_kwargs: commands.append(command) or _answers(command))
    monkeypatch.setattr(app, "run_build", run_build)
    manager = app.BuildManagerApp()
    asyncio.run(scenario())
    manager.stop_run_and_wait()
    assert builds == ["demo", "demo"]
    assert commands == []
    assert "no Organization.Id was recorded" in manager.not_deleted_reason


def test_nothing_overtakes_a_delete_that_runs(monkeypatch, capsys) -> None:
    """No new build may take the alias meanwhile, and the program ends after the delete, knowing how it went."""
    def run_build(*, config, stop_event, emit) -> int:
        _fails_after_creating_the_org(config=config, stop_event=stop_event, emit=lambda event: (
            emit(runner.RunEvent(kind=runner.RunEventKind.STEP_SUCCEEDED, payload=_SIGNUP))
            if event.kind == runner.RunEventKind.RUN_FAILED else None, emit(event)))
        return 10

    def command_result(command, **_kwargs):
        if command[:3] != ["cci", "org", "scratch_delete"]:
            return _answers(command)
        deleting.set()
        assert left.wait(20)
        return subprocess.CompletedProcess(command, 0, "", "")

    def run(manager: app.BuildManagerApp) -> None:
        async def scenario() -> None:
            async with manager.run_test(size=(140, 50)):
                monkeypatch.setattr(manager, "notify", lambda message, **_kwargs: notices.append(str(message)))
                manager.persistent_logging_enabled = False
                manager.delete_org_on_failure = True
                manager.selected_shape, manager.alias = "ent", "demo"
                manager.start_build_and_show_output()
                await _output_controls(manager)
                output = manager.screen
                await _until(lambda: deleting.is_set() and output.query("#run-banner.banner-visible"), "the delete runs")
                output.query_one("#stop-button", Button).press()  # "Start New Build" by now
                await _until(lambda: app.CLEANUP_MESSAGE in notices, "the button says why not")
                assert manager.screen is output
                await manager.action_quit()
            left.set()

        asyncio.run(scenario())

    deleting, left = Event(), Event()
    notices: list[str] = []
    _stand_in_for_commands(monkeypatch, command_result)
    monkeypatch.setattr(app, "run_build", run_build)
    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    monkeypatch.setattr(entry_signals, "raise_on_stop_signals", lambda: None)
    assert entry.main() == 0
    assert notices[-1] == "Deleted scratch org 'demo'."
    assert "Could not confirm" not in capsys.readouterr().err


@pytest.mark.parametrize("stop", ["quit", signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT])
def test_the_program_does_not_end_before_the_running_step_has(monkeypatch, capsys, stop) -> None:
    """Ctrl+Q, a kill or a closed terminal: the build is a daemon thread and would end with the program."""
    ran: list[list[str]] = []
    impatient = Timer(0.3, os.kill, [os.getpid(), signal.SIGTERM])

    def run(manager: app.BuildManagerApp) -> None:
        async def scenario() -> None:
            async with manager.run_test() as pilot:
                ran.append(_building(manager, cleanup_seconds=1.0, warning="THE STEP DID NOT STOP"))
                if stop == "quit":
                    await pilot.press("ctrl+q")
                else:
                    os.kill(os.getpid(), stop)
                end = time.monotonic() + 20
                while manager.is_running and time.monotonic() < end:
                    await asyncio.sleep(0.05)
                assert not manager.is_running

        asyncio.run(scenario())
        impatient.start()  # a second one, during the wait

    monkeypatch.setattr(app.BuildManagerApp, "run", run)
    stops = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
    previous = {number: signal.signal(number, signal.SIG_DFL) for number in stops}
    try:
        assert entry.main() == 0
    finally:
        impatient.cancel()
        if impatient.ident is not None:
            impatient.join()  # its signal must not land after the handlers are put back
        for number, handler in previous.items():
            signal.signal(number, handler)
    assert ran == [["step cleaned up"]]
    printed = capsys.readouterr().err
    assert "Stopping the running step" in printed
    assert "THE STEP DID NOT STOP" in printed
