"""Tests for scripts.build_harness.harness.execution."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from scripts.build_harness.harness import execution
from scripts.build_harness.harness.execution import (
    INTERRUPT_GRACE_SECONDS,
    ORG_PROBE_TIMEOUT_SECONDS,
    make_run_id,
    probe_org,
    run_command,
    run_command_stream,
    sf_alias_for,
    _parse_project_info_custom,
    verify_project_flags,
)


class TestMakeRunId:
    """``make_run_id`` must return a deterministic format used as directory names."""

    def test_starts_with_run_prefix(self) -> None:
        assert make_run_id().startswith("run-")

    def test_matches_iso_timestamp_pattern(self) -> None:
        rid = make_run_id()
        assert re.fullmatch(r"run-\d{8}T\d{6}Z", rid), f"unexpected format: {rid}"

    def test_consecutive_calls_are_equal_or_increasing(self) -> None:
        a = make_run_id()
        b = make_run_id()
        assert b >= a


def test_run_command_stream_emits_output(tmp_path) -> None:
    lines = []
    result = run_command_stream(
        [sys.executable, "-c", "print('hello-from-stream')"],
        cwd=tmp_path,
        on_line=lines.append,
    )
    assert result["exit_code"] == 0
    assert "hello-from-stream" in lines
    assert "hello-from-stream" in result["tail"]


def test_run_command_stream_honors_stop_event(tmp_path, sigint) -> None:
    stop_event = Event()
    seen = {"count": 0}
    stopped_at = []

    def _on_line(line: str) -> None:
        if "tick-" in line:
            seen["count"] += 1
            if seen["count"] == 1:
                stopped_at.append(time.monotonic())
                stop_event.set()

    result = run_command_stream(
        [
            sys.executable,
            "-c",
            (
                "import time\n"
                "for i in range(600):\n"
                "    print(f'tick-{i}', flush=True)\n"
                "    time.sleep(0.1)\n"
            ),
        ],
        cwd=tmp_path,
        stop_event=stop_event,
        on_line=_on_line,
    )
    assert seen["count"] >= 1
    assert time.monotonic() - stopped_at[0] < 5, "the harness looks for a stop too seldom"
    assert result["exit_code"] != 0


@pytest.fixture
def sigint():
    """Interrupts work as in a terminal, also when pytest was started with SIGINT ignored (``&`` in a script)."""
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, previous)


def _interrupt_once_ready(line: str) -> None:
    if line == "ready":
        signal.raise_signal(signal.SIGINT)


# What a command does until it is stopped. Not one long sleep or wait: Python misses an interrupt that comes just before
# such a call blocks until the call ends, and the stop then takes that long. It ends by itself, should no stop come.
_IDLE = "[time.sleep(0.05) for _ in range(1200)]"

# A step that notes every interrupt it hears and, stopped, takes a moment to put its file back: the seconds in its
# third argument, or less, until the file named by a fourth exists.
_LOAD = f"""
import os, signal, sys, time
plan, heard, cleanup, until = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4:]
def interrupted(*_):
    open(heard, "a").write("x")
    raise KeyboardInterrupt
signal.signal(signal.SIGINT, interrupted)
open(plan, "w").write("token")
try:
    print("ready", flush=True); {_IDLE}
finally:
    deadline = time.monotonic() + cleanup
    while time.monotonic() < deadline and not (until and os.path.exists(until[0])): time.sleep(0.02)
    open(plan, "w").write("clean")
"""


def _cleaning_until(command: list[str], happened: Path) -> list[str]:
    """The step, cleaning up until the file exists, or for 10 seconds: what a test waits for then comes first,
    however slow the machine, and one that never comes, or only with the end of the stop, is still seen."""
    return [*command[:-1], "10", str(happened)]


@pytest.fixture
def load(tmp_path):
    """The step's command, its file, and a function that says how many interrupts it heard."""
    def heard() -> int:
        path = tmp_path / "heard"
        return len(path.read_text(encoding="utf-8")) if path.exists() else 0

    plan = tmp_path / "export.json"
    return [sys.executable, "-c", _LOAD, str(plan), str(tmp_path / "heard"), "0.6"], plan, heard


def _gone(pid: int) -> bool:
    """Whether the process ended. A `ps` that failed has not said so: it fails the test, as an error that no test expects."""
    probe = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    state = probe.stdout.strip()
    if probe.returncode == 0 and state:
        return state.startswith("Z")
    if probe.returncode != 1 or state or probe.stderr.strip():  # no such process: exit 1, and not a word
        pytest.fail(f"ps could not look up process {pid}: exit {probe.returncode}, {probe.stdout!r}, {probe.stderr!r}")
    return True


# It only keeps a broken harness from hanging a test, so it is far longer than the 37 seconds a stop may take.
_HANG_SECONDS = 120


def _wait_until(happened, seconds: float = _HANG_SECONDS) -> bool:
    """Whether it happened in time."""
    deadline = time.monotonic() + seconds
    while not happened() and time.monotonic() < deadline:
        time.sleep(0.02)
    return bool(happened())


@pytest.fixture
def threads(monkeypatch):
    """The harness's own threads, by the name of the function each one runs."""
    started: dict[str, Thread] = {}

    class Recorded(Thread):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            started[kwargs["target"].__name__] = self

    monkeypatch.setattr(execution, "Thread", Recorded)
    return started


@pytest.fixture
def queues(monkeypatch):
    """The queues that the harness made for the command's output. Each counts the lines taken from it one by one."""
    made: list[execution.Queue] = []

    class Kept(execution.Queue):
        def __init__(self) -> None:
            super().__init__()
            self.taken = 0
            made.append(self)

        def get_nowait(self) -> str:
            self.taken += 1
            return super().get_nowait()

    monkeypatch.setattr(execution, "Queue", Kept)
    return made


@pytest.fixture
def group_signals(monkeypatch):
    """Every signal the harness sent to a process group: the group, the signal, whether a process got it, and when.

    Each is really sent, and noted only then: one that is not in the list yet was not sent yet."""
    sent: list[SimpleNamespace] = []
    killpg = os.killpg

    def noted(group: int, number: int) -> None:
        reached = False
        try:
            killpg(group, number)
            reached = True
        finally:
            sent.append(SimpleNamespace(group=group, number=number, reached=reached, at=time.monotonic()))

    monkeypatch.setattr(os, "killpg", noted)
    return sent


def _kills(group_signals, group: int) -> list[bool]:
    """For each kill of the group so far, whether a process got it. Read it right after the harness returned:
    the system may take a moment to end a killed process, but the harness must not leave before it sent the kill."""
    return [sent.reached for sent in group_signals if (sent.group, sent.number) == (group, signal.SIGKILL)]


def _stop_and_wait(stop_event: Event, threads) -> None:
    """From on_line: no further line is reported before the harness has dealt with the stop."""
    stop_event.set()
    threads["_watch_for_stop"].join(timeout=_HANG_SECONDS)
    assert not threads["_watch_for_stop"].is_alive()


def test_an_interrupt_stops_the_command_at_once_and_waits_for_its_cleanup(tmp_path, load, sigint) -> None:
    command, plan, heard = load
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        run_command_stream(command, cwd=tmp_path, on_line=_interrupt_once_ready)
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1
    assert time.monotonic() - started < 15, "the command was told only after a grace period"


def test_the_tui_cancel_lets_the_command_clean_up(tmp_path, load) -> None:
    """The Build Manager stops through the event; a load must take the org's token out of its plan."""
    command, plan, heard = load
    stop_event = Event()
    result = run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=lambda _line: stop_event.set())
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1
    assert result["exit_code"] != 0


def test_more_interrupts_neither_cut_the_cleanup_short_nor_reach_the_command(tmp_path, load, sigint) -> None:
    """The step cleans up until the last one was sent, so all of them come during the stop."""
    command, plan, heard = load
    all_sent, over = tmp_path / "all-sent", Event()

    def repeat() -> None:
        for _ in range(8):
            if over.wait(0.05):  # the stop ended too early: an interrupt now would end pytest itself
                return
            signal.raise_signal(signal.SIGINT)
        all_sent.touch()

    def interrupt(line: str) -> None:
        if line == "ready":
            Thread(target=repeat).start()
            signal.raise_signal(signal.SIGINT)

    with pytest.raises(KeyboardInterrupt):
        try:
            run_command_stream(_cleaning_until(command, all_sent), cwd=tmp_path, on_line=interrupt)
        finally:
            over.set()
    assert all_sent.exists()
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1


def test_an_output_error_stops_the_command_before_the_harness_leaves(tmp_path, load) -> None:
    """A closed terminal fails the harness's own print, and nothing else tells the command to stop."""
    command, plan, heard = load

    def closed(line: str) -> None:
        raise OSError(5, "Input/output error")

    with pytest.raises(OSError):
        run_command_stream(command, cwd=tmp_path, on_line=closed)
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1


def test_a_closing_terminal_interrupts_the_command_only_once(tmp_path, load, sigint) -> None:
    """The print fails first; the wrapper script's interrupt to the harness comes just after.

    The step cleans up until that interrupt was sent, and a little longer: one passed on to it would still reach it."""
    command, plan, heard = load
    sent, over = tmp_path / "sent", Event()
    in_time = []  # asserted below: an error in the thread would not fail the test

    def interrupt() -> None:
        in_time.append(_wait_until(lambda: heard() or over.is_set()))  # the failed print has stopped the step by then
        if over.is_set():  # the stop ended too early: an interrupt now would end pytest itself
            return
        signal.raise_signal(signal.SIGINT)
        over.wait(0.4)
        sent.touch()

    def closed(line: str) -> None:
        if line == "ready":
            Thread(target=interrupt).start()
        raise OSError(5, "Input/output error")

    with pytest.raises(KeyboardInterrupt):  # a stopped run, not a failed one
        try:
            run_command_stream(_cleaning_until(command, sent), cwd=tmp_path, on_line=closed)
        finally:
            over.set()
            assert all(in_time), "the step heard no stop, so the interrupt did not come just after it"
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1


def test_two_signals_at_the_same_moment_still_stop_the_command(tmp_path, load, sigint) -> None:
    """Python would raise for one, and for the other at the next line: in the middle of the stop."""
    command, plan, heard = load
    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)

    def both(line: str) -> None:
        if line == "ready":
            signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGINT, signal.SIGTERM])
            os.kill(os.getpid(), signal.SIGINT)
            os.kill(os.getpid(), signal.SIGTERM)
            signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGINT, signal.SIGTERM])

    try:
        with pytest.raises(KeyboardInterrupt):
            run_command_stream(command, cwd=tmp_path, on_line=both)
        assert signal.getsignal(signal.SIGTERM) is signal.default_int_handler
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1


def test_a_process_that_keeps_the_output_open_does_not_hold_up_the_stop(tmp_path, sigint) -> None:
    """It has a session of its own, so the stop does not reach it, and it still has the command's output."""
    script = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen(['sleep', '120'], start_new_session=True)\n"
        f"print(child.pid, flush=True); {_IDLE}\n"
    )
    pids = []
    stop_event = Event()

    def on_line(line: str) -> None:
        if line.isdigit():
            pids.append(int(line))
            stop_event.set()

    started = time.monotonic()
    try:
        run_command_stream([sys.executable, "-c", script], cwd=tmp_path, stop_event=stop_event, on_line=on_line)
        assert time.monotonic() - started < 15
        assert not _gone(pids[0]), "the stop waited until that process had closed the output"
    finally:
        os.kill(pids[0], signal.SIGKILL)


@pytest.mark.parametrize("ignores", [False, True])
def test_a_stop_leaves_no_process_the_command_started(tmp_path, monkeypatch, sigint, group_signals, ignores) -> None:
    """Both hear the interrupt; one that ignores it is killed, though the command itself is gone by then."""
    monkeypatch.setattr("scripts.build_harness.harness.execution.GROUP_EXIT_GRACE_SECONDS", 0.5)
    heard = tmp_path / "child-heard"
    signal_group = execution._signal_group
    in_time = []  # asserted below: the harness would take an error here for a stop that it could not check

    def kill_after_the_note(process, number: int) -> bool:
        if number == signal.SIGKILL:  # a slow child has not noted the interrupt when the grace period ends
            in_time.append(_wait_until(heard.exists, 10))
        return signal_group(process, number)

    monkeypatch.setattr(execution, "_signal_group", kill_after_the_note)
    child = (
        "import signal, sys, time\n"
        f"def interrupted(*_):\n    open({str(heard)!r}, 'w').close()\n    {'return' if ignores else 'sys.exit()'}\n"
        "signal.signal(signal.SIGINT, interrupted)\n"
        "print('up', flush=True)\n"
        "end = time.monotonic() + 30\n"
        "while time.monotonic() < end: time.sleep(0.1)\n"
    )
    command = (
        "import signal, subprocess, sys, time\n"
        "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        f"child = subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.PIPE)\n"
        f"child.stdout.readline(); print(child.pid, flush=True); {_IDLE}\n"
    )
    pids = []

    def interrupt(line: str) -> None:
        if line.isdigit():
            pids.extend([int(line), os.getpgid(int(line))])
            signal.raise_signal(signal.SIGINT)

    with pytest.raises(KeyboardInterrupt):
        run_command_stream([sys.executable, "-c", command], cwd=tmp_path, on_line=interrupt)
    assert all(in_time), "the child had not noted the interrupt 10 seconds after the grace period"
    kills = _kills(group_signals, pids[1])
    assert any(kills) if ignores else kills  # the one that stops may be gone by then
    assert heard.exists()
    assert _wait_until(lambda: _gone(pids[0]), 10)


def test_an_interrupt_while_the_command_starts_does_not_leave_it_running(tmp_path, monkeypatch, sigint) -> None:
    started = []
    popen = subprocess.Popen

    def interrupted_start(*args, **kwargs):
        started.append(popen(*args, **kwargs))
        signal.raise_signal(signal.SIGINT)
        return started[0]

    monkeypatch.setattr("scripts.build_harness.harness.execution.subprocess.Popen", interrupted_start)
    with pytest.raises(KeyboardInterrupt):
        run_command_stream([sys.executable, "-c", f"import time; {_IDLE}"], cwd=tmp_path)
    assert started[0].returncode is not None


@pytest.mark.parametrize("stop", ["INT", "TERM", "HUP", "QUIT"])
@pytest.mark.parametrize("sigint_ignored", [False, True])
def test_a_signal_to_the_harness_alone_is_passed_on(tmp_path, load, stop, sigint_ignored) -> None:
    """``kill <harness pid>``: nothing told the command. SIGINT is ignored when a script starts the harness with ``&``."""
    command, plan, heard = load
    harness = (
        "import sys\nfrom pathlib import Path\n"
        "from scripts.build_harness.harness import execution\n"
        "execution.raise_on_stop_signals()\n"
        f"execution.run_command_stream({command!r}, cwd=Path('.'), on_line=lambda line: print(line, flush=True))\n"
    )

    def dispositions() -> None:
        signal.signal(signal.SIGINT, signal.SIG_IGN if sigint_ignored else signal.SIG_DFL)
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
        signal.signal(signal.SIGQUIT, signal.SIG_DFL)

    process = subprocess.Popen([sys.executable, "-c", harness], cwd=Path(__file__).resolve().parents[2],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, preexec_fn=dispositions)
    assert process.stdout is not None
    assert process.stdout.readline() == "ready\n"
    assert plan.read_text(encoding="utf-8") == "token"
    process.send_signal(getattr(signal, "SIG" + stop))
    _, errors = process.communicate(timeout=_HANG_SECONDS)
    assert "KeyboardInterrupt" in errors
    assert plan.read_text(encoding="utf-8") == "clean"
    assert heard() == 1


@pytest.mark.parametrize("nohup", [False, True])
def test_the_harness_command_sets_the_stop_signals(nohup) -> None:
    """``nohup`` starts it with SIGHUP ignored, and it has to stay ignored."""
    harness = Path(__file__).resolve().parents[2] / "scripts" / "build_harness" / "harness.py"
    script = (
        "import runpy, signal, sys\n"
        f"sys.argv = [{str(harness)!r}, 'profiles']\n"
        f"try:\n    runpy.run_path({str(harness)!r}, run_name='__main__')\nexcept SystemExit:\n    pass\n"
        "names = {signal.default_int_handler: 'raises', signal.SIG_IGN: 'ignored', signal.SIG_DFL: 'default'}\n"
        "print(*[names[signal.getsignal(s)] for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=60,
        preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN if nohup else signal.SIG_DFL),
    )
    assert result.stdout.splitlines()[-1] == f"raises raises {'ignored' if nohup else 'raises'}", result.stderr


def test_the_command_has_a_session_of_its_own_and_no_input(tmp_path) -> None:
    """A command that could read the terminal from there would be suspended, or steal the Build Manager's keys."""
    script = "import os, sys; print(os.getsid(0) == os.getpgrp() == os.getpid(), repr(sys.stdin.read()))"
    reader, writer = os.pipe()
    os.write(writer, b"typed")
    os.close(writer)
    own_input = os.dup(0)
    os.dup2(reader, 0)
    try:
        result = run_command_stream([sys.executable, "-c", script], cwd=tmp_path)
    finally:
        os.dup2(own_input, 0)
        os.close(own_input)
        os.close(reader)
    assert result["tail"] == ["True ''"]


@pytest.mark.parametrize("already_set, expected", [(None, "160"), ("99", "99")])
def test_the_command_learns_the_width_of_the_terminal(tmp_path, monkeypatch, already_set, expected) -> None:
    """Without it CumulusCI wraps at 80 columns, and a wrapped timeout message is not retried any more."""
    monkeypatch.setattr(execution.os, "get_terminal_size", lambda _descriptor: os.terminal_size((160, 50)))
    if already_set:
        monkeypatch.setenv("COLUMNS", already_set)
    else:
        monkeypatch.delenv("COLUMNS", raising=False)
    script = "import os; print(os.environ.get('COLUMNS'))"
    assert run_command_stream([sys.executable, "-c", script], cwd=tmp_path)["tail"] == [expected]


def test_without_a_terminal_the_width_is_left_alone(monkeypatch) -> None:
    def no_terminal(_descriptor):
        raise OSError

    monkeypatch.setattr(execution.os, "get_terminal_size", no_terminal)
    monkeypatch.delenv("COLUMNS", raising=False)
    assert "COLUMNS" not in execution._command_environment()


def test_an_interrupt_during_poll_is_raised_after_it(tmp_path, monkeypatch, load, sigint) -> None:
    """Raised inside, it can leave poll's lock locked: the end of the command is then never seen."""
    command, plan, _heard = load
    poll = subprocess.Popen.poll
    ready, finished = [], []

    def interrupted_poll(process):
        if ready and not finished:
            signal.raise_signal(signal.SIGINT)
            finished.append(True)
        return poll(process)

    monkeypatch.setattr(subprocess.Popen, "poll", interrupted_poll)
    with pytest.raises(KeyboardInterrupt):
        run_command_stream(command, cwd=tmp_path, on_line=ready.append)
    assert finished
    assert plan.read_text(encoding="utf-8") == "clean"


def test_what_the_command_started_gets_a_moment_to_follow_it(tmp_path, monkeypatch, sigint) -> None:
    """It finishes only after the command is gone. The grace period here is long enough for a slow machine."""
    monkeypatch.setattr(execution, "GROUP_EXIT_GRACE_SECONDS", 30)
    done = tmp_path / "done"
    child = (
        "import os, signal, sys, time\n"
        "command = os.getppid()\n"
        "def interrupted(*_):\n"
        "    while os.getppid() == command: time.sleep(0.02)\n"
        f"    time.sleep(0.5); open({str(done)!r}, 'w').close(); sys.exit()\n"
        "signal.signal(signal.SIGINT, interrupted)\n"
        f"print('up', flush=True); {_IDLE}\n"
    )
    command = (
        "import signal, subprocess, sys, time\n"
        f"child = subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.PIPE)\n"
        f"child.stdout.readline(); print('ready', flush=True); {_IDLE}\n"
    )
    stop_event = Event()
    run_command_stream(
        [sys.executable, "-c", command], cwd=tmp_path, stop_event=stop_event,
        on_line=lambda line: stop_event.set() if line == "ready" else None,
    )
    assert done.exists()


def test_the_grace_period_that_ships_gives_what_the_command_started_a_second(tmp_path, sigint, group_signals) -> None:
    """The test above sets a period of its own. A slow machine makes this one longer, never shorter."""
    command = (
        "import signal, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN);"
        " print(flush=True); time.sleep(30)'], stdout=subprocess.PIPE)\n"
        f"child.stdout.readline(); print('ready', flush=True); {_IDLE}\n"
    )
    stop_event = Event()
    run_command_stream(
        [sys.executable, "-c", command], cwd=tmp_path, stop_event=stop_event,
        on_line=lambda line: stop_event.set() if line == "ready" else None,
    )
    command_gone = next(sent for sent in group_signals if sent.number == 0)  # the harness looks for what is left
    kill = next(sent for sent in group_signals if sent.number == signal.SIGKILL)
    assert kill.reached, "the child was gone before its time was up, so this measured nothing"
    assert kill.at - command_gone.at >= 1


_DEAF_LOAD = (
    "import signal, sys, time\n"
    "signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
    "open(sys.argv[1], 'w').write('accessToken')\n"
    "print('ready', flush=True); time.sleep(30)\n"
)


def _plan_copy(tmp_path, monkeypatch):
    """Where a data load keeps its export.json, in a temp folder of this test's own."""
    monkeypatch.setattr(execution.tempfile, "tempdir", str(tmp_path / "tmp"))
    plan = tmp_path / "tmp" / "sfdmu_load_x1" / "export.json"
    plan.parent.mkdir(parents=True)
    return plan


def test_the_data_tasks_name_their_temp_folders_as_the_report_expects() -> None:
    """Read, not imported: the task needs CumulusCI."""
    task = (Path(__file__).resolve().parents[2] / "tasks" / "rlm_sfdmu.py").read_text(encoding="utf-8")
    prefixes = re.findall(r'(?:mkdtemp\(prefix=|_PREFIX = )"(\w+)"', task)
    assert len(prefixes) >= 3
    assert all(prefix.startswith("sfdmu_") for prefix in prefixes)


@pytest.mark.parametrize("stopped_by", ["event", "interrupt"])
def test_a_stop_that_was_not_clean_says_so_and_names_the_file(tmp_path, monkeypatch, sigint, stopped_by) -> None:
    """Nobody may take a killed data load for a clean stop: its plan copy still holds the org's token."""
    monkeypatch.setattr("scripts.build_harness.harness.execution.INTERRUPT_GRACE_SECONDS", 0.5)
    plan = _plan_copy(tmp_path, monkeypatch)
    stop_event = Event()
    lines = []

    def on_line(line: str) -> None:
        lines.append(line)
        if line == "ready":
            stop_event.set()
            if stopped_by == "interrupt":
                signal.raise_signal(signal.SIGINT)

    command = [sys.executable, "-c", _DEAF_LOAD, str(plan)]
    if stopped_by == "event":
        warning = run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=on_line)["stop_warning"]
    else:
        with pytest.raises(KeyboardInterrupt) as caught:
            run_command_stream(command, cwd=tmp_path, on_line=on_line)
        warning = "\n".join(getattr(caught.value, "__notes__", [])) or "\n".join(lines)
    for text in (warning, "\n".join(lines)):
        assert "THE STEP DID NOT STOP" in text
        assert "It was killed" in text
        assert text.split("DELETE these")[1].splitlines()[1].endswith(f"  {plan.parent}")


def test_a_stop_reports_a_process_it_could_not_end(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(execution, "_stop_command", lambda _process: False)
    process = SimpleNamespace(pid=4711, poll=lambda: None)
    report = execution._stop_and_report(process, ["cci", "flow", "run", "x"])
    assert "STILL RUNNING" in report
    assert "ps -p 4711" in report


def test_a_process_that_cannot_be_ended_is_reported_at_once(tmp_path, monkeypatch, load) -> None:
    """Waiting for its end would hide the report for as long as it is true."""
    command, _plan, _heard = load
    monkeypatch.setattr(execution, "_stop_command", lambda _process: False)
    stop_event = Event()
    lines = []

    def on_line(line: str) -> None:
        lines.append(line)
        stop_event.set()

    result = run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=on_line)
    pid = int(result["stop_warning"].split("process ")[1].split(",")[0])
    try:
        assert not _gone(pid)
        assert "STILL RUNNING" in "\n".join(lines)
        assert result["exit_code"] != 0
    finally:
        os.kill(pid, signal.SIGKILL)


def test_the_whole_report_is_in_the_log_when_the_terminal_is_gone(tmp_path, monkeypatch, sigint) -> None:
    monkeypatch.setattr("scripts.build_harness.harness.execution.INTERRUPT_GRACE_SECONDS", 0.5)
    plan = _plan_copy(tmp_path, monkeypatch)

    def closed(*_args, **_kwargs) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr("builtins.print", closed)
    with pytest.raises(OSError):
        run_command(tmp_path, [sys.executable, "-c", _DEAF_LOAD, str(plan)], tmp_path / "scenario.log")
    log = (tmp_path / "scenario.log").read_text(encoding="utf-8")
    assert "THE STEP DID NOT STOP" in log
    assert log.split("DELETE these")[1].splitlines()[1].endswith(f"  {plan.parent}")


def test_a_clean_stop_reports_nothing(tmp_path, monkeypatch, load) -> None:
    """Not even another build's load, whose copy is there because it is still running."""
    command, _plan, _heard = load
    _plan_copy(tmp_path, monkeypatch).write_text('{"orgs": [{"accessToken": "x"}]}', encoding="utf-8")
    stop_event = Event()
    result = run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=lambda _line: stop_event.set())
    assert result["stop_warning"] == ""


def test_a_command_that_does_not_stop_is_killed_with_what_it_started(tmp_path, monkeypatch, sigint, group_signals) -> None:
    """Killed, not terminated: a command that ignores every signal it can must not outlast the harness."""
    monkeypatch.setattr("scripts.build_harness.harness.execution.INTERRUPT_GRACE_SECONDS", 0.5)
    script = (
        "import signal, subprocess, time\n"
        "signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "child = subprocess.Popen(['sleep', '30'])\n"
        "print(child.pid, flush=True); time.sleep(30)\n"
    )
    pids = []

    def interrupt(line: str) -> None:
        if line.isdigit():
            pids.extend([int(line), os.getpgid(int(line))])
            signal.raise_signal(signal.SIGINT)

    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        run_command_stream([sys.executable, "-c", script], cwd=tmp_path, on_line=interrupt)
    assert any(_kills(group_signals, pids[1]))
    assert time.monotonic() - started < 10
    assert _wait_until(lambda: _gone(pids[0]), 10)


def _outlived_by(survivor: str) -> str:
    """A command that starts this one in a session of its own: it survives the stop, and holds the output open."""
    return (
        "import subprocess, sys, time\ntry:\n"
        f"    subprocess.Popen([sys.executable, '-c', {survivor!r}], start_new_session=True); {_IDLE}\n"
        "except KeyboardInterrupt: pass  # a traceback would count as output too"
    )


# For such a survivor: it waits until the test made the file.
_WAIT_FOR = (
    "import os, time\ndef wait_for(happened):\n"
    f"    for _ in range({_HANG_SECONDS * 50}): os.path.exists(happened) or time.sleep(0.02)\n"
)


# It ends by itself, so that a test fails when the stop does not work, instead of hanging.
_FLOOD = "import time; end = time.monotonic() + 20\nwhile time.monotonic() < end: print('x' * 60, flush=True)"


def _stop_a_flood(tmp_path, script: str, on_line, *, once=lambda: True, threads=None) -> tuple[dict, float]:
    """The result of a command that was told to stop while it printed, and the seconds that the stop took.

    The stop is sent at the first line, when `once` holds; with `threads`, nothing more is reported until the
    harness has dealt with it."""
    stop_event, stopped_at = Event(), []

    def stop_then_report(line: str) -> None:
        if not stopped_at:
            assert _wait_until(once)
            stopped_at.append(time.monotonic())
            if threads is None:
                stop_event.set()
            else:
                _stop_and_wait(stop_event, threads)
        on_line(line)

    result = run_command_stream(
        [sys.executable, "-c", script], cwd=tmp_path, stop_event=stop_event, on_line=stop_then_report
    )
    return result, time.monotonic() - stopped_at[0]


def _number_left_out(lines: list[str]) -> int:
    """How many lines of output the harness says it left out."""
    return sum(int(line.split()[1]) for line in lines if "left out here" in line)


@pytest.mark.parametrize("script", [
    _FLOOD,
    f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {_FLOOD!r}])",  # it outlives its parent
])
def test_output_without_end_does_not_hold_up_the_stop(tmp_path, sigint, script) -> None:
    lines: list[str] = []
    # A little slower than the command prints, as a log and a terminal are.
    result, seconds = _stop_a_flood(tmp_path, script, lambda line: (lines.append(line), time.sleep(0.0001)))
    assert seconds < 10
    assert result["stop_warning"] == ""
    assert any(line.startswith("[harness] Stopping") for line in lines)


def test_a_stop_leaves_out_most_of_the_output_that_still_waits(tmp_path, sigint, threads) -> None:
    """Else the stop takes as long as the log needs for all of it. The end is kept: it says how the step stopped."""
    printed = tmp_path / "printed"
    script = (
        "import time\ntry:\n    for number in range(60_000): print('row', number)\n"
        f"    print(end='', flush=True); open({str(printed)!r}, 'w').close(); {_IDLE}\n"
        "except KeyboardInterrupt: print('cleaned up')\n"
    )
    lines: list[str] = []
    result, seconds = _stop_a_flood(tmp_path, script, lines.append, once=printed.exists, threads=threads)
    assert seconds < 20
    left_out = [line for line in lines if "left out here" in line]
    assert _number_left_out(lines) > 30_000
    assert _number_left_out(lines) + sum(line.startswith("row") for line in lines) == 60_000
    assert "cleaned up" in lines[lines.index(left_out[0]):]
    assert "cleaned up" in result["tail"]


def test_the_command_is_stopped_while_the_terminal_takes_no_output(tmp_path, sigint) -> None:
    pid, gone, stop_event = [], [], Event()

    def on_line(line: str) -> None:
        if pid:
            return
        pid.append(int(line))
        stop_event.set()  # and now the terminal is blocked, until the command is gone
        deadline = time.monotonic() + 10
        while not _gone(pid[0]) and time.monotonic() < deadline:
            time.sleep(0.05)
        gone.append(_gone(pid[0]))

    script = f"import os, time; print(os.getpid(), flush=True); {_IDLE}"
    run_command_stream([sys.executable, "-c", script], cwd=tmp_path, stop_event=stop_event, on_line=on_line)
    assert gone == [True]


def test_a_stop_after_the_command_ended_leaves_out_output_too(tmp_path, threads) -> None:
    pid = tmp_path / "pid"
    script = f"import os\nopen({str(pid)!r}, 'w').write(str(os.getpid()))\nfor number in range(20_000): print('row', number)"
    lines: list[str] = []

    def ended() -> bool:
        """The command is gone, and all of its output has been read."""
        return not threads["_read_stdout"].is_alive() and _gone(int(pid.read_text(encoding="utf-8")))

    result, seconds = _stop_a_flood(tmp_path, script, lines.append, once=ended, threads=threads)
    assert seconds < 10
    assert result["exit_code"] == 0
    reported = 1 + execution.LINES_REPORTED_AFTER_STOP  # the first one came before the stop
    assert sum(line.startswith("row") for line in lines) == reported
    assert _number_left_out(lines) == 20_000 - reported
    assert lines[-1] == "row 19999"


@pytest.mark.parametrize("limit", [0, execution.LINES_REPORTED_AFTER_STOP])
def test_output_left_out_at_the_very_end_is_counted_too(tmp_path, monkeypatch, sigint, threads, queues, limit) -> None:
    """A process in a session of its own survives the stop and prints on, faster than a busy machine takes its lines.

    So they are not taken one by one: the stop would last longer the more of them wait. The takes are counted, not
    the seconds, which depend on the machine."""
    monkeypatch.setattr(execution, "LINES_REPORTED_AFTER_STOP", limit)
    returned = tmp_path / "returned"
    numbers = (
        "import os, time; end = time.monotonic() + 20; number = 0\n"
        "while time.monotonic() < end and not os.path.exists('returned'): print(number, flush=True); number += 1"
    )
    lines: list[str] = []
    try:
        result, _seconds = _stop_a_flood(
            tmp_path, _outlived_by(numbers), lines.append, once=lambda: queues[0].qsize() > limit, threads=threads
        )
    finally:
        returned.touch()
    threads["_read_stdout"].join(timeout=_HANG_SECONDS)
    assert not threads["_read_stdout"].is_alive()  # so that process is gone
    assert queues[0].taken < 10
    printed = int(result["tail"][-1]) + 1  # when the harness left
    left_out = _number_left_out(lines)
    assert left_out > 0
    assert lines == [
        "0",  # the stop came with it
        "[harness] Stopping: waiting up to 30 seconds for the step to clean up.",
        f"[harness] {left_out} lines of output left out here, to end the stop.",
        *map(str, range(printed - limit, printed)),
    ]
    assert 1 + left_out + limit == printed


@pytest.mark.parametrize("limit", [0, execution.LINES_REPORTED_AFTER_STOP])
def test_a_line_taken_while_the_stop_ends_counts_as_waiting(tmp_path, monkeypatch, threads, limit) -> None:
    """The stop ends after the harness decided to take the second line, and before it has it."""
    monkeypatch.setattr(execution, "LINES_REPORTED_AFTER_STOP", limit)
    stop_event, takes = Event(), []

    class StopsDuringTheSecondTake(execution.Queue):
        def get_nowait(self) -> str:
            takes.append(None)
            if len(takes) == 2:
                threads["_read_stdout"].join(timeout=_HANG_SECONDS)  # all of the output waits
                _stop_and_wait(stop_event, threads)
            return super().get_nowait()

    monkeypatch.setattr(execution, "Queue", StopsDuringTheSecondTake)
    lines: list[str] = []
    command = [sys.executable, "-c", "for number in range(4000): print(number)"]
    run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=lines.append)
    assert [line for line in lines if "Stopping" not in line] == [  # there is something to stop until the command is gone
        "0",
        f"[harness] {3999 - limit} lines of output left out here, to end the stop.",
        *map(str, range(4000 - limit, 4000)),
    ]


@pytest.mark.parametrize("limit", [0, execution.LINES_REPORTED_AFTER_STOP])
def test_a_line_printed_just_before_the_last_ones_are_taken_counts_too(tmp_path, monkeypatch, threads, limit) -> None:
    """Were the lines counted before the queue is locked, one that comes in between would be one over the limit."""
    monkeypatch.setattr(execution, "LINES_REPORTED_AFTER_STOP", limit)

    class OneMoreBeforeTheLock(execution.Queue):
        """Its own lock, as the harness sees it: a line gets in while the harness waits for it."""
        def __init__(self) -> None:
            super().__init__()
            self._lock, self.mutex = self.mutex, self

        def __enter__(self) -> None:
            self.put("4000")
            self._lock.acquire()

        def __exit__(self, *_exc) -> None:
            self._lock.release()

        def qsize(self) -> int:  # reading the size is not what is meant, and takes the lock as well
            return len(self.queue)

    monkeypatch.setattr(execution, "Queue", OneMoreBeforeTheLock)
    lines: list[str] = []
    script = "for number in range(4000): print(number)"
    _stop_a_flood(tmp_path, script, lines.append, once=lambda: not threads["_read_stdout"].is_alive(), threads=threads)
    assert [line for line in lines if "Stopping" not in line] == [
        "0",
        f"[harness] {4000 - limit} lines of output left out here, to end the stop.",
        *map(str, range(4001 - limit, 4001)),
    ]


def test_output_after_the_stop_is_redacted_and_let_go(tmp_path, sigint, threads, queues) -> None:
    """It comes from a process that survives the stop and holds the output open. The password is the last line.

    More comes while the last lines are reported, and after that: nobody takes it, so it must not be kept."""
    row = _ORG_TABLE.splitlines()[3]
    burst = f"print(*range(4999), {row!r}, sep='\\n', flush=True)"
    bursts = "; ".join(f"wait_for({happened!r}); {burst}" for happened in ("stopped", "reporting", "returned"))
    survivor = f"{_WAIT_FOR}print('ready', flush=True); {bursts}"
    lines: list[str] = []
    meanwhile = []  # asserted below: the harness lets no error out of its own lines

    def on_line(line: str) -> None:
        lines.append(line)
        if line == "ready":
            (tmp_path / "stopped").touch()
            assert _wait_until(lambda: queues[0].qsize() == 5000)
        if "left out here" in line:  # the first of the last lines
            (tmp_path / "reporting").touch()
            # It counts every line that was ever put. Only the last one may not have been let go yet.
            meanwhile.append(_wait_until(lambda: queues[0].unfinished_tasks == 10_001) and queues[0].qsize() <= 1)

    try:
        result, _seconds = _stop_a_flood(tmp_path, _outlived_by(survivor), on_line, threads=threads)
        waiting = queues[0].qsize()
    finally:
        for happened in ("stopped", "reporting", "returned"):
            (tmp_path / happened).touch()
    threads["_read_stdout"].join(timeout=_HANG_SECONDS)
    assert not threads["_read_stdout"].is_alive()
    assert meanwhile == [True]
    assert (waiting, queues[0].qsize()) == (0, 0)
    masked = row.replace(_PASSWORD, "<redacted>")
    assert lines[-1001:] == ["[harness] 4000 lines of output left out here, to end the stop.", *map(str, range(4000, 4999)), masked]
    assert result["tail"][-2:] == ["4998", masked]
    assert result["failure_signature"] == masked.strip()


def test_a_failed_log_lets_go_of_the_output_too(tmp_path, sigint, threads, queues) -> None:
    """The caller may live on for long, and so may what survives the stop and holds the output open."""
    burst = "print(*range(5000), sep='\\n', flush=True)"
    survivor = f"{_WAIT_FOR}print('ready', flush=True); {burst}; wait_for('returned'); {burst}"

    def full(line: str) -> None:
        assert _wait_until(lambda: queues[0].qsize() == 5000)
        raise OSError(28, "No space left on device")

    try:
        with pytest.raises(OSError, match="No space left"):
            run_command_stream([sys.executable, "-c", _outlived_by(survivor)], cwd=tmp_path, on_line=full)
        waiting = queues[0].qsize()
    finally:
        (tmp_path / "returned").touch()
    threads["_read_stdout"].join(timeout=_HANG_SECONDS)
    assert not threads["_read_stdout"].is_alive()
    assert (waiting, queues[0].qsize()) == (0, 0)


def test_a_log_that_fails_again_neither_leaves_the_command_running_nor_hides_the_first_error(tmp_path, monkeypatch, sigint) -> None:
    """It fails on the harness's own lines too: the one before the stop, and the report after it."""
    monkeypatch.setattr(execution, "INTERRUPT_GRACE_SECONDS", 0.5)
    script = f"import os, signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); print(os.getpid(), flush=True); {_IDLE}"
    pids, own_lines = [], []
    first = OSError(28, "No space left on device")

    def failing(line: str) -> None:
        if line.isdigit():
            pids.append(int(line))
            raise first
        own_lines.append(line)
        raise KeyboardInterrupt

    try:
        with pytest.raises(BaseException) as raised:
            run_command_stream([sys.executable, "-c", script], cwd=tmp_path, on_line=failing)
        assert _gone(pids[0])
    finally:
        if not _gone(pids[0]):
            os.kill(pids[0], signal.SIGKILL)
    assert raised.value is first
    assert "Stopping" in own_lines[0] and "DID NOT STOP" in own_lines[1]


def test_a_failed_log_waits_for_the_watcher(tmp_path, monkeypatch, load, threads) -> None:
    """The watcher asks the caller whether to stop, and must not ask any more once the caller has the error.

    It is in the middle of that question here until a moment after the stop."""
    command, _plan, _heard = load
    asked, stopped = Event(), Event()
    stop_and_report = execution._stop_and_report

    def noted(*args) -> str:
        try:
            return stop_and_report(*args)
        finally:
            stopped.set()

    def slow_answer() -> bool:
        asked.set()
        stopped.wait(_HANG_SECONDS)
        time.sleep(0.3)
        return False

    def closed(line: str) -> None:
        assert asked.wait(_HANG_SECONDS)
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(execution, "_stop_and_report", noted)
    with pytest.raises(OSError, match="Input/output error"):
        run_command_stream(command, cwd=tmp_path, stop_event=SimpleNamespace(is_set=slow_answer), on_line=closed)
    assert not threads["_watch_for_stop"].is_alive()


def test_a_thread_that_cannot_start_is_the_error_the_caller_gets(tmp_path, monkeypatch, sigint, group_signals) -> None:
    """And not one about waiting for the watcher, which never ran."""
    running = tmp_path / "running"

    class CannotStart(Thread):
        def start(self) -> None:
            assert _wait_until(running.exists)
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr(execution, "Thread", CannotStart)
    with pytest.raises(RuntimeError, match="can't start new thread"):
        run_command_stream([sys.executable, "-c", f"import time; open({str(running)!r}, 'w').close(); {_IDLE}"], cwd=tmp_path)
    assert group_signals[0].number == signal.SIGINT  # the command was stopped all the same


def test_the_end_of_the_output_is_read_after_a_stop_during_a_slow_line(tmp_path, monkeypatch, sigint, threads) -> None:
    """The command is gone once the log has taken the line, and what it printed last is still being read."""
    logged = Event()

    class ReadsLate(execution._OrgPasswordRedactor):
        def __call__(self, line: str) -> str:
            if line == "cleaned up":
                logged.wait(_HANG_SECONDS)
                time.sleep(0.3)
            return super().__call__(line)

    def slow_log(line: str) -> None:
        if line == "ready":
            time.sleep(1.1)  # longer than the harness waits for output that somebody else keeps open
            logged.set()

    monkeypatch.setattr(execution, "_OrgPasswordRedactor", ReadsLate)
    script = f"import time\ntry: print('ready', flush=True); {_IDLE}\nexcept KeyboardInterrupt: print('cleaned up')"
    result, _seconds = _stop_a_flood(tmp_path, script, slow_log, threads=threads)
    assert result["tail"] == ["ready", "cleaned up"]


def test_a_stop_that_could_not_be_checked_does_not_count_as_clean(tmp_path, monkeypatch, load) -> None:
    def broken(process, *_args) -> str:
        os.killpg(process.pid, signal.SIGKILL)
        raise RuntimeError("no such luck")

    monkeypatch.setattr(execution, "_stop_and_report", broken)
    command, _plan, _heard = load
    stop_event = Event()
    result = run_command_stream(command, cwd=tmp_path, stop_event=stop_event, on_line=lambda _line: stop_event.set())
    assert "COULD NOT BE CHECKED" in result["stop_warning"]
    assert "no such luck" in result["stop_warning"]


def test_all_output_is_reported_when_nobody_stops_the_command(tmp_path) -> None:
    lines: list[str] = []
    run_command_stream([sys.executable, "-c", "for number in range(50_000): print(number)"], cwd=tmp_path, on_line=lines.append)
    assert lines == [str(number) for number in range(50_000)]


def test_output_that_is_not_utf_8_is_reported_and_read_to_its_end(tmp_path, capsys) -> None:
    """A reader that fails on it reports no more, and a command that prints more than a pipe holds then waits for good.

    The password has such a byte in it too. The alarm ends the command, should nobody read its output."""
    row = _ORG_TABLE.splitlines()[3]
    first = b"caf\xe9\n" + row.encode().replace(b"#", b"\xff") + b"\n\n"
    script = (
        f"import signal, sys; signal.alarm(30); out = sys.stdout.buffer; out.write({first!r})\n"
        "for number in range(50_000): out.write(b'%d\\n' % number)\n"
        "out.flush(); sys.exit(7)"
    )
    log = tmp_path / "scenario.log"
    lines: list[str] = []
    result = run_command(tmp_path, [sys.executable, "-c", script], log, on_line=lines.append)
    expected = ["caf\N{REPLACEMENT CHARACTER}", row.replace(_PASSWORD, "<redacted>"), "", *map(str, range(50_000))]
    assert result["exit_code"] == 7
    assert lines == expected
    assert log.read_text(encoding="utf-8").splitlines()[-len(expected):] == expected
    assert capsys.readouterr().out.splitlines() == expected


def test_the_grace_period_is_the_documented_one() -> None:
    """Long enough for a data load to clean up, short enough to wait for. The guide says 30."""
    assert INTERRUPT_GRACE_SECONDS == 30


def test_a_stop_says_at_once_that_it_waits(tmp_path, load) -> None:
    """A person who sees nothing for 30 seconds reaches for `kill -9`.

    The harness interrupts the step from one thread and prints the line from another, in no fixed order. So the
    step here cleans up only once the line was read: a line that comes with the end of the stop, or never, finds
    the step cleaned up, and a slow machine does not."""
    command, plan, _heard = load
    line_seen = tmp_path / "line-seen"
    stopping = "[harness] Stopping: waiting up to 30 seconds for the step to clean up."
    seen = []
    stop_event = Event()

    def on_line(line: str) -> None:
        seen.append((line, plan.read_text(encoding="utf-8")))
        stop_event.set()
        if line == stopping:
            line_seen.touch()

    run_command_stream(_cleaning_until(command, line_seen), cwd=tmp_path, stop_event=stop_event, on_line=on_line)
    assert (stopping, "token") in seen
    assert plan.read_text(encoding="utf-8") == "clean"


def test_the_stop_line_reaches_a_log_and_a_redirected_output_during_the_wait(tmp_path, load) -> None:
    """The step cleans up only once both files hold the line, for the reason given in the test above."""
    command, plan, _heard = load
    line_seen = tmp_path / "line-seen"
    harness = (
        "from pathlib import Path\nfrom scripts.build_harness.harness import execution\n"
        "execution.raise_on_stop_signals()\n"
        f"execution.run_command(Path('.'), {_cleaning_until(command, line_seen)!r}, Path({str(tmp_path / 'scenario.log')!r}))\n"
    )
    log, output = tmp_path / "scenario.log", tmp_path / "output"
    with output.open("w") as stdout:
        process = subprocess.Popen([sys.executable, "-c", harness], cwd=Path(__file__).resolve().parents[2],
                                   stdout=stdout, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + _HANG_SECONDS
    # "ready" comes from inside the block that cleans up.
    while not (log.exists() and "ready" in log.read_text(encoding="utf-8").splitlines()) and time.monotonic() < deadline:
        time.sleep(0.05)
    process.send_signal(signal.SIGTERM)
    while time.monotonic() < deadline:
        # The plan is read last: "token" then says that the step was still cleaning up.
        seen = ["Stopping: waiting" in path.read_text(encoding="utf-8") for path in (log, output)]
        still_cleaning = plan.read_text(encoding="utf-8") == "token"
        if all(seen) or not still_cleaning:
            break
        time.sleep(0.05)
    line_seen.touch()
    process.wait(timeout=_HANG_SECONDS)
    assert seen == [True, True]
    assert still_cleaning


def test_a_step_that_ended_by_itself_is_not_waited_for(tmp_path) -> None:
    """The terminal went away while the step's last output was shown: there is nothing to stop."""
    lines = []
    terminal_gone = OSError(5, "Input/output error")
    pid = tmp_path / "pid"
    script = f"import os; open({str(pid)!r}, 'w').write(str(os.getpid())); print('last')"

    def closed(line: str) -> None:
        lines.append(line)
        if line == "last":
            assert _wait_until(lambda: _gone(int(pid.read_text(encoding="utf-8"))))  # the step ends meanwhile
            raise terminal_gone

    with pytest.raises(OSError) as raised:
        run_command_stream([sys.executable, "-c", script], cwd=tmp_path, on_line=closed)
    assert raised.value is terminal_gone  # and not an error of the wait above: a failed `ps` is an OSError too
    assert lines == ["last"]


def test_run_command_can_suppress_stdout(tmp_path, capsys) -> None:
    log_path = tmp_path / "scenario.log"
    run_command(
        tmp_path,
        [sys.executable, "-c", "print('hidden-line')"],
        log_path,
        emit_output=False,
    )
    captured = capsys.readouterr()
    assert "hidden-line" not in captured.out
    assert "hidden-line" in log_path.read_text(encoding="utf-8")


# An invented value, as long as a generated one. The rows are as `cci org info` prints them (CumulusCI 4.11.0).
_PASSWORD = "Inv3nted#Value!42abc"
_BOLD, _RESET = "\x1b[1m", "\x1b[0m"
_ORG_TABLE = f"""\
  Org: demo
 ────────────────────────────────────────────────────────────────────────────
  {_BOLD}org_type{_RESET}               Enterprise Edition
  {_BOLD}password{_RESET}               {_PASSWORD}
  {_BOLD}scratch{_RESET}                True
  {_BOLD}set_password{_RESET}           True
  {_BOLD}username{_RESET}               test-demo@example.com

Org expires on Mon Jan 25 21:19:37 2027
"""


def _pieces_in(text: str, value: str = _PASSWORD, size: int = 5) -> list[str]:
    """Every run of ``size`` characters of the value that the text holds: a folded value is not whole."""
    return [value[i : i + size] for i in range(len(value) - size + 1) if value[i : i + size] in text]


def _script(tmp_path: Path, code: str) -> list[str]:
    """A command that runs the code from a file: the log also holds the command, which must not hold the value."""
    path = tmp_path / "command.py"
    path.write_text(f"import sys\nsys.stdout.reconfigure(encoding='utf-8')\n{code}\n", encoding="utf-8")
    return [sys.executable, str(path)]


def test_the_log_never_holds_the_org_password(tmp_path, capsys) -> None:
    log_path = tmp_path / "scenario.log"
    result = run_command(tmp_path, _script(tmp_path, f"print({_ORG_TABLE!r})"), log_path)
    output = log_path.read_text(encoding="utf-8").split("\n", 2)[2]  # After the line that names the command.
    assert output == _ORG_TABLE.replace(_PASSWORD, "<redacted>") + "\n"
    assert not _pieces_in(capsys.readouterr().out)
    assert not _pieces_in("\n".join(result["tail"]))


def test_a_failure_signature_never_holds_the_org_password(tmp_path) -> None:
    """The signature is the last line when no line names an error, and it goes into the run's JSON files."""
    row = _ORG_TABLE.splitlines()[3]
    result = run_command(tmp_path, _script(tmp_path, f"print({row!r}); sys.exit(1)"), tmp_path / "log")
    assert result["failure_signature"].endswith("<redacted>")


def test_a_password_written_in_two_parts_is_redacted(tmp_path) -> None:
    row = _ORG_TABLE.splitlines()[3]
    code = (
        "import time\n"
        f"sys.stdout.write({row[:-9]!r}); sys.stdout.flush(); time.sleep(0.3)\n"
        f"sys.stdout.write({row[-9:]!r})\n"  # No newline at the end either.
    )
    lines: list[str] = []
    run_command_stream(_script(tmp_path, code), cwd=tmp_path, on_line=lines.append)
    assert lines == [row.replace(_PASSWORD, "<redacted>")]


@pytest.mark.parametrize(
    "rows",
    [
        # 44 columns: the value goes on in the next row.
        [f"  {_BOLD}password{_RESET}       Inv3nted#Value!42ab  ", "                       c                    "],
        # 30 columns: so does the name's escape code.
        [f"  {_BOLD}password\x1b   Inv3nted#Val  ", "  [0m           ue!42abc      "],
        # 24 columns: so does the name, and the value takes three rows.
        [f"  {_BOLD}passwo   Inv3nted  ", f"  rd{_RESET}       #Value!4  ", "              2abc      "],
    ],
    ids=["value", "escape-code", "name"],
)
def test_a_password_folded_by_a_narrow_terminal_is_redacted(tmp_path, rows) -> None:
    before = f"  {_BOLD}org_type{_RESET}   Edition  "
    after = [f"  {_BOLD}scratch{_RESET}   True  ", "             folded  ", "", "    indented output"]
    text = "\n".join([before, *rows, *after])
    lines: list[str] = []
    run_command_stream(_script(tmp_path, f"print({text!r})"), cwd=tmp_path, on_line=lines.append)
    assert len(lines) == 1 + len(rows) + len(after)
    assert lines[0] == before
    assert lines[-len(after):] == after, "the redaction went on past the password's rows"
    folded = "".join(line.strip() for line in lines[1:-len(after)])
    assert folded.count("<redacted>") == len(rows)
    assert not any(piece in folded for piece in ("Inv3", "#Val", "ue!4", "2abc", "c "))


def test_the_redaction_ends_with_the_table(tmp_path) -> None:
    """The password as the last row, and the name without its bold code."""
    for name in (f"{_BOLD}password{_RESET}", "password"):
        text = f"  {name}    {_PASSWORD}  \n        \nOrg expires on Mon Jan 25\n    next line"
        lines: list[str] = []
        run_command_stream(_script(tmp_path, f"print({text!r})"), cwd=tmp_path, on_line=lines.append)
        assert lines == [f"  {name}    <redacted>", "        ", "Org expires on Mon Jan 25", "    next line"]


def test_a_long_line_does_not_hold_up_the_build(tmp_path) -> None:
    """A pattern that backtracks over one long indented word would take minutes here."""
    lines: list[str] = []
    started = time.monotonic()
    run_command_stream(_script(tmp_path, "print('  ' + 'a' * 300_000)"), cwd=tmp_path, on_line=lines.append)
    assert len(lines[0]) == 300_002
    assert time.monotonic() - started < 10


@pytest.mark.skipif(importlib.util.find_spec("cumulusci") is None, reason="needs CumulusCI, for its own table")
@pytest.mark.parametrize("columns", [200, 80, 44, 40, 30, 24])
def test_the_table_cumulusci_prints_is_redacted(tmp_path, monkeypatch, columns) -> None:
    """The rows above are copies; this one fails when CumulusCI changes how it prints the table."""
    monkeypatch.setenv("COLUMNS", str(columns))
    code = (
        "import click\nfrom rich.console import Console\nfrom cumulusci.cli.ui import CliTable\n"
        f"pairs = [('org_type', 'Edition'), ('password', {_PASSWORD!r}), ('scratch', 'True')]\n"
        "rows = [[click.style(key, bold=True), value] for key, value in pairs]\n"
        "Console().print(CliTable([['Org: demo', '']] + rows))\n"
    )
    log_path = tmp_path / "scenario.log"
    result = run_command(tmp_path, _script(tmp_path, code), log_path, emit_output=False)
    text = log_path.read_text(encoding="utf-8").split("\n", 2)[2]
    assert result["exit_code"] == 0, text
    assert "<redacted>" in text
    assert not _pieces_in(text, size=4)
    assert "Edition" in text and "True" in text


@pytest.mark.parametrize(
    "line",
    [
        f"  {_BOLD}set_password{_RESET}            True      ",
        "    Generating scratch org user password with command: sf org   ",
        "    password. Avoid sharing or logging this output as it        ",
        "    Running task: set_scratch_org_password",
        f"  {_BOLD}package{_RESET}   demo",
    ],
)
def test_other_lines_that_name_a_password_are_kept(tmp_path, line) -> None:
    lines: list[str] = []
    text = f"{line}\n    next line"
    run_command_stream(_script(tmp_path, f"print({text!r})"), cwd=tmp_path, on_line=lines.append)
    assert lines == [line, "    next line"]


def _fake_sf(monkeypatch, *, stdout="", returncode=0, stderr="", raises=None, list_payload=None, query=None):
    """Fake `subprocess.run`: `sf org display` gets the given outcome; `sf org list` gets list_payload.

    `sf data query` gets `query` when given: a (stdout, returncode) pair, or an exception to raise.
    Without it the query succeeds.
    """
    calls = []

    class _Result:
        pass

    def _run(command, **kwargs):
        calls.append((command, kwargs))
        result = _Result()
        if command[:3] == ["sf", "data", "query"]:
            if isinstance(query, BaseException):
                raise query
            result.stdout, result.returncode = query if query is not None else ('{"status": 0, "result": {}}', 0)
            result.stderr = ""
            return result
        if command[:3] == ["sf", "org", "list"]:
            result.returncode, result.stderr = (0, "") if list_payload is not None else (1, "")
            result.stdout = json.dumps(list_payload) if list_payload is not None else ""
            return result
        if raises is not None:
            raise raises
        result.stdout, result.returncode, result.stderr = stdout, returncode, stderr
        return result

    monkeypatch.setattr("scripts.build_harness.harness.execution.subprocess.run", _run)
    return calls


def test_sf_alias_for_joins_project_and_alias() -> None:
    assert sf_alias_for("rlm-base", "demo") == "rlm-base__demo"


def test_probe_org_present_uses_sf_not_cci(tmp_path, monkeypatch) -> None:
    payload = json.dumps({"status": 0, "result": {"status": "Active", "expirationDate": "2026-11-30"}})
    calls = _fake_sf(monkeypatch, stdout=payload)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "present"
    command, kwargs = calls[0]
    assert command[:3] == ["sf", "org", "display"]
    assert "cci" not in command
    assert kwargs["timeout"] == ORG_PROBE_TIMEOUT_SECONDS
    query, query_kwargs = calls[1]
    assert query[:3] == ["sf", "data", "query"]
    assert query[query.index("--target-org") + 1] == "rlm-base__demo"
    assert query_kwargs["timeout"] == ORG_PROBE_TIMEOUT_SECONDS


_ACTIVE_DISPLAY = json.dumps({"status": 0, "result": {"status": "Active"}})


def test_probe_org_revoked_token_is_error_not_present(tmp_path, monkeypatch) -> None:
    # Measured 2026-11-30: after the CLI's OAuth grant was revoked, `sf org display`
    # still exited 0 and the first query failed with this error.
    refused = json.dumps({"status": 1, "name": "Error", "message": "Unable to refresh session due to: Error authenticating with the refresh token due to: expired access/refresh token"})
    _fake_sf(monkeypatch, stdout=_ACTIVE_DISPLAY, query=(refused, 1))
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "expired access/refresh token" in result["detail"]
    assert "log in to the org again" in result["detail"]


def test_probe_org_query_timeout_is_timeout(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout=_ACTIVE_DISPLAY, query=subprocess.TimeoutExpired(cmd=["sf"], timeout=45))
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "timeout"
    assert "45" in result["detail"]


def test_probe_org_query_unparseable_output_is_error(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout=_ACTIVE_DISPLAY, query=("not json", 1))
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "without JSON output" in result["detail"]


def test_probe_org_without_authenticate_skips_the_query(tmp_path, monkeypatch) -> None:
    calls = _fake_sf(monkeypatch, stdout=_ACTIVE_DISPLAY, query=("not json", 1))
    assert probe_org(tmp_path, "rlm-base__demo", authenticate=False)["state"] == "present"
    assert not any(c[:3] == ["sf", "data", "query"] for c, _ in calls)


def test_probe_org_gone_org_skips_the_query(tmp_path, monkeypatch) -> None:
    calls = _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": {"status": "Expired"}}))
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"
    assert not any(c[:3] == ["sf", "data", "query"] for c, _ in calls)


def test_probe_org_timeout_is_not_missing(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, raises=subprocess.TimeoutExpired(cmd=["sf"], timeout=45))
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "timeout"
    assert "45" in result["detail"]


def test_probe_org_not_found_is_missing(tmp_path, monkeypatch) -> None:
    payload = json.dumps({"status": 2, "name": "NamedOrgNotFoundError", "message": "No authorization"})
    _fake_sf(monkeypatch, stdout=payload, returncode=2)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


@pytest.mark.parametrize("status", ["Expired", "Deleted"])
def test_probe_org_expired_or_deleted_status_is_missing(tmp_path, monkeypatch, status) -> None:
    _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": {"status": status}}))
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


@pytest.mark.parametrize("expiration", ["2026-11-20", "2020-01-01", "2026-11-24", "2999-01-01"])
def test_probe_org_never_decides_from_expiration_date(tmp_path, monkeypatch, expiration) -> None:
    # ScratchOrgInfo.ExpirationDate has no time zone: a live org on its last day (or
    # one whose date looks past) must not be declared gone from the date alone.
    payload = json.dumps({"status": 0, "result": {"status": "Active", "expirationDate": expiration}})
    _fake_sf(monkeypatch, stdout=payload)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "present"


def test_probe_org_other_failure_is_error_not_missing(tmp_path, monkeypatch) -> None:
    payload = json.dumps({"status": 1, "name": "GenericTimeoutError", "message": "socket hang up"})
    _fake_sf(monkeypatch, stdout=payload, returncode=1)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "GenericTimeoutError" in result["detail"]


def test_probe_org_unparseable_output_is_error(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout="not json", stderr="boom", returncode=1)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "boom" in result["detail"], result


def test_probe_org_unparseable_output_reports_the_json_message_not_the_update_notice(tmp_path, monkeypatch) -> None:
    # A notice ahead of the JSON makes stdout unparseable; stderr holds only the update notice,
    # which the old `stderr or stdout` tail reported in place of the cause.
    envelope = json.dumps({"status": 1, "name": "INVALID_FIELD", "message": "No such column 'Bogus__c'"})
    _fake_sf(monkeypatch, stdout="Warning: x\n" + envelope,
             stderr="›   Warning: @salesforce/cli update available from 2.158.5 to 2.160.0.", returncode=1)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "No such column 'Bogus__c'" in result["detail"], result
    assert "update available" not in result["detail"], result


def test_probe_org_missing_sf_binary_is_error(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, raises=FileNotFoundError())
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


_FAILED_DISPLAY = json.dumps({"status": 1, "name": "RefreshTokenError", "message": "expired access/refresh token"})


def _org_list(*orgs):
    return {"status": 0, "result": {"scratchOrgs": list(orgs), "nonScratchOrgs": []}}


def test_probe_org_display_failure_with_locally_expired_org_is_missing(tmp_path, monkeypatch) -> None:
    listing = _org_list({"alias": "rlm-base__demo", "isExpired": True, "status": "Deleted", "expirationDate": "2026-11-13"})
    calls = _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=listing)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "missing"
    assert "RefreshTokenError" in result["detail"]
    commands = [c for c, _ in calls]
    assert ["sf", "org", "list", "--all", "--skip-connection-status", "--json"] in commands
    assert not any(c[0] == "cci" for c in commands)


def test_probe_org_real_expired_org_error_shape_is_missing(tmp_path, monkeypatch) -> None:
    # Measured 2026-11-24: `sf org display` on a deleted scratch org exits 2 with
    # DomainNotFoundError, not NamedOrgNotFoundError; `sf org list --all` marks it Deleted.
    display = json.dumps({"status": 2, "name": "DomainNotFoundError", "message": "The org cannot be found"})
    listing = _org_list({"alias": "rlm-base__demo", "isExpired": True, "status": "Deleted", "expirationDate": "2026-11-13"})
    _fake_sf(monkeypatch, stdout=display, returncode=2, list_payload=listing)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


def test_probe_org_display_failure_with_past_expiration_in_list_stays_error(tmp_path, monkeypatch) -> None:
    listing = _org_list({"alias": "rlm-base__demo", "isExpired": False, "status": "Active", "expirationDate": "2026-11-20"})
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=listing)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


def test_probe_org_display_failure_with_alias_absent_from_list_stays_error(tmp_path, monkeypatch) -> None:
    # plugin-org drops scratch orgs from the list when the dev hub cannot be queried, so
    # absence is not evidence the org is gone.
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=_org_list({"alias": "other"}))
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "not in `sf org list`" in result["detail"]


def test_probe_org_dns_failure_with_live_org_under_other_alias_stays_error(tmp_path, monkeypatch) -> None:
    display = json.dumps({"status": 2, "name": "DomainNotFoundError", "message": "getaddrinfo ENOTFOUND"})
    listing = _org_list({"alias": "something-else", "username": "u@example.test", "status": "Active"})
    _fake_sf(monkeypatch, stdout=display, returncode=2, list_payload=listing)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


@pytest.mark.parametrize(
    "record",
    [
        {"alias": "other", "aliases": ["x", "rlm-base__demo"], "status": "Deleted", "isExpired": True},
        {"alias": "other", "username": "rlm-base__demo", "status": "Deleted", "isExpired": True},
    ],
)
def test_probe_org_list_matches_aliases_list_and_username(tmp_path, monkeypatch, record) -> None:
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=_org_list(record))
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


def test_probe_org_display_failure_with_live_org_in_list_stays_error(tmp_path, monkeypatch) -> None:
    listing = _org_list({"alias": "rlm-base__demo", "isExpired": False, "expirationDate": "2026-11-30", "status": "Active"})
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=listing)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


def test_probe_org_display_failure_with_unreadable_list_stays_error(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=None)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


def test_probe_org_isexpired_in_display_result_is_missing(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": {"status": "Active", "isExpired": True}}))
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


def test_probe_org_unhashable_aliases_entries_do_not_crash(tmp_path, monkeypatch) -> None:
    listing = _org_list({"alias": "other", "aliases": [["x"], {"a": 1}, None, "rlm-base__demo"], "status": "Deleted"})
    _fake_sf(monkeypatch, stdout=_FAILED_DISPLAY, returncode=1, list_payload=listing)
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "missing"


@pytest.mark.parametrize("raises", [PermissionError("denied"), OSError("boom"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), ValueError("v")])
def test_probe_org_os_and_decode_errors_are_error_not_a_crash(tmp_path, monkeypatch, raises) -> None:
    _fake_sf(monkeypatch, raises=raises)
    result = probe_org(tmp_path, "rlm-base__demo")
    assert result["state"] == "error"
    assert "Command not found" not in result["detail"]


def test_probe_org_missing_working_directory_is_not_reported_as_missing_sf(tmp_path, monkeypatch) -> None:
    calls = _fake_sf(monkeypatch, raises=FileNotFoundError())
    result = probe_org(tmp_path / "gone", "rlm-base__demo")
    assert result["state"] == "error"
    assert "Working directory does not exist" in result["detail"]
    assert calls == []


@pytest.mark.parametrize("result", [None, [], "Active"])
def test_probe_org_non_dict_result_is_error(tmp_path, monkeypatch, result) -> None:
    _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": result}))
    assert probe_org(tmp_path, "rlm-base__demo")["state"] == "error"


def test_probe_timeout_is_well_below_two_minutes() -> None:
    assert 10 < ORG_PROBE_TIMEOUT_SECONDS <= 45


@pytest.fixture
def workspace(tmp_path):
    """A workspace root whose `.git` entry is a directory, as in a regular clone."""
    (tmp_path / ".git").mkdir()
    return tmp_path


def _fake_cci_project_info(monkeypatch, *, output="", returncode=0, raises=None, stderr=""):
    calls = []

    class _Result:
        pass

    def _run(command, **kwargs):
        calls.append((command, kwargs))
        if raises is not None:
            raise raises
        result = _Result()
        result.returncode, result.stdout, result.stderr = returncode, output, stderr
        return result

    monkeypatch.setattr("scripts.build_harness.harness.execution.subprocess.run", _run)
    return calls


def _render_recursive(data, indent=0):
    """Mirror of `cumulusci/cli/project.py::render_recursive` without click styling (piped output)."""
    pad = " " * indent
    lines = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, (bytes, str)):
                lines.append(f"{pad}- {item}")
            else:
                lines.append(f"{pad}-")
                lines.extend(_render_recursive(item, indent + 4))
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (list, dict)):
                lines.append(f"{pad}{key}:")
                lines.extend(_render_recursive(value, indent + 4))
            else:
                lines.append(f"{pad}{key}: {value}")
    return lines


def _project_info(custom):
    return "\n".join(
        _render_recursive({"name": "rlm-base", "git": {"push_prefix_sandbox": "Sandbox orgs: "}, "custom": custom, "tail": "x"})
    ) + "\n"


def test_verify_project_flags_passes_with_list_flags_in_effective_flags(workspace, monkeypatch) -> None:
    effective = {"large_stx": True, "clm": False, "ps_large_stx": ["RLM_A", "RLM_B"], "large_stx_dataset": "datasets/x", "unset": None}
    calls = _fake_cci_project_info(monkeypatch, output=_project_info(effective))
    assert verify_project_flags(workspace, effective) is None
    assert calls[0][0] == ["cci", "project", "info"]
    assert calls[0][1]["cwd"] == str(workspace)


def test_verify_project_flags_passes_on_the_real_project_custom(workspace, monkeypatch) -> None:
    from scripts.build_harness.harness.config import CCI_FILE, compose_flags, load_cci, load_default_flags

    defaults = load_default_flags(load_cci(CCI_FILE))
    assert any(isinstance(v, list) for v in defaults.values()), "expected list-valued flags in project.custom"
    effective = compose_flags(defaults, {"large_stx": True, "mcp": True})
    _fake_cci_project_info(monkeypatch, output=_project_info(effective))
    assert verify_project_flags(workspace, effective) is None
    # CumulusCI loading the repo defaults instead (another project root) is reported.
    _fake_cci_project_info(monkeypatch, output=_project_info(defaults))
    message = verify_project_flags(workspace, effective)
    assert message is not None and "large_stx" in message.message and "mcp" in message.message


def test_verify_project_flags_reports_flags_cci_reads_from_another_root(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": False, "mcp": False, "clm": False}))
    message = verify_project_flags(workspace, {"large_stx": True, "mcp": True, "clm": False})
    assert "large_stx: scenario True, CumulusCI loaded 'False'" in message.message
    assert "mcp: scenario True" in message.message
    assert "clm" not in message.message
    assert "git worktree" in message.message


def test_verify_project_flags_compares_exactly_not_case_insensitively(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": "true"}))
    assert "large_stx" in verify_project_flags(workspace, {"large_stx": True}).message


def test_verify_project_flags_reports_a_flag_absent_from_the_output(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output=_project_info({"other": True}))
    assert "large_stx: scenario True, absent" in verify_project_flags(workspace, {"large_stx": True}).message


def test_verify_project_flags_ignores_non_boolean_values_and_none(workspace, monkeypatch) -> None:
    # A None-valued flag must not vacuously pass: only booleans are checked, and a run
    # whose flags contain none to check fails instead of passing on nothing.
    _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": True}))
    assert verify_project_flags(workspace, {"large_stx": True, "unset": None}) is None
    message = verify_project_flags(workspace, {"unset": None, "names": ["a"]})
    assert message is not None and "no boolean flags" in message.message


def test_verify_project_flags_fails_without_a_custom_block(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output="name: rlm-base\ngit:\n    prefix: x\n")
    assert "no `custom:` block" in verify_project_flags(workspace, {"large_stx": True}).message


def test_verify_project_flags_names_an_empty_custom_block(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output="name: rlm-base\ncustom:\ngit:\n    prefix: x\n")
    message = verify_project_flags(workspace, {"large_stx": True}).message
    assert "no flags under `custom:`" in message
    assert "no `custom:` block" not in message


def test_verify_project_flags_fails_when_cci_cannot_report(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, returncode=1)
    assert "cci project info" in verify_project_flags(workspace, {"large_stx": True}).message
    _fake_cci_project_info(monkeypatch, raises=FileNotFoundError())
    assert "cci project info" in verify_project_flags(workspace, {"large_stx": True}).message
    _fake_cci_project_info(monkeypatch, raises=subprocess.TimeoutExpired(cmd=["cci"], timeout=60))
    assert "cci project info" in verify_project_flags(workspace, {"large_stx": True}).message


def test_parse_project_info_custom_reads_flags_and_blanks_list_keys() -> None:
    output = (
        "name: rlm-base\n"
        "git:\n"
        "    push_prefix_sandbox: Sandbox orgs: \n"
        "custom:\n"
        "    clm: False\n"
        "    large_stx: True\n"
        "    ps_list:\n"
        "        - one\n"
        "        - two\n"
        "    mcp: True\n"
        "tail: x\n"
    )
    flags, ambiguous = _parse_project_info_custom(output)
    assert flags == {"clm": "False", "large_stx": "True", "ps_list": "", "mcp": "True"}
    assert ambiguous == set()


def test_parse_project_info_custom_ignores_multiline_string_continuations() -> None:
    output = (
        "custom:\n"
        "    large_stx: True\n"
        "    notes: first line\n"
        "    continued text with: a colon\n"
        "    clm: False\n"
        "    URL: https://example.test/x\n"
        "tail: x\n"
    )
    parsed, _ = _parse_project_info_custom(output)
    assert parsed["large_stx"] == "True" and parsed["clm"] == "False"
    assert "continued text with" not in parsed  # not shaped like `key: value`
    # A continuation shaped like `key: value` is indistinguishable from a flag and is
    # read as one; this is the parser's limit (only checked boolean names matter).
    assert parsed["URL"] == "https://example.test/x"


def test_parse_project_info_custom_reads_real_cci_output_fixture() -> None:
    fixture = Path(__file__).parent / "fixtures" / "cci_project_info.txt"
    parsed, ambiguous = _parse_project_info_custom(fixture.read_text(encoding="utf-8"))
    assert ambiguous == set()
    assert parsed["billing"] == "True" and parsed["qbrix"] == "False" and parsed["mcp"] == "False"
    assert parsed["locale"] == "en_US"
    assert parsed["rlm_psl_api_names"] == "" and parsed["rlm_ai_psg_api_names"] == ""
    assert "BREDesigner" not in parsed and "dependencies" not in parsed and "name" not in parsed


def test_verify_project_flags_accepts_real_cci_output_fixture(workspace, monkeypatch) -> None:
    fixture = Path(__file__).parent / "fixtures" / "cci_project_info.txt"
    _fake_cci_project_info(monkeypatch, output=fixture.read_text(encoding="utf-8"))
    assert verify_project_flags(workspace, {"billing": True, "mcp": False, "list_flag": ["x"]}) is None
    message = verify_project_flags(workspace, {"mcp": True})
    assert message is not None and "mcp: scenario True, CumulusCI loaded 'False'" in message.message


def test_verify_project_flags_rejects_root_override_even_when_flags_match(workspace, monkeypatch) -> None:
    monkeypatch.setenv("CUMULUSCI_AUTO_DETECT", "1")
    monkeypatch.setenv("CUMULUSCI_REPO_ROOT", str(workspace.parent))
    calls = _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": True}))
    message = verify_project_flags(workspace, {"large_stx": True})
    assert message is not None and "CUMULUSCI_AUTO_DETECT" in message.message
    assert message.failure_class == "deterministic"
    assert calls == []


def test_verify_project_flags_rejects_raw_worktree_file_even_when_flags_match(tmp_path, monkeypatch) -> None:
    # A worktree's `.git` is a file; flags equal to the enclosing checkout's defaults
    # would pass the comparison, but CumulusCI still takes that checkout's tasks/.
    (tmp_path / ".git").write_text("gitdir: /elsewhere/.git/worktrees/w\n", encoding="utf-8")
    calls = _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": True}))
    message = verify_project_flags(tmp_path, {"large_stx": True})
    assert message is not None and ".git" in message.message and "worktree" in message.message
    assert message.failure_class == "deterministic"
    assert calls == [], "the git check must come before running cci"


def test_verify_project_flags_fails_when_there_is_no_git_entry(tmp_path, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": True}))
    assert verify_project_flags(tmp_path, {"large_stx": True}) is not None


def test_parse_project_info_custom_survives_column_zero_continuations() -> None:
    # Real `cci project info` output prints a multi-line string value's continuation
    # lines at column 0 (see _render_recursive); they must not end the custom: block.
    custom = {"large_stx": True, "notes": "first line\nsecond line at column zero\nthird", "clm": False, "mcp": True}
    output = _project_info(custom)
    assert "\nsecond line at column zero\n" in output, "the mirror must print the continuation at column 0"
    flags, ambiguous = _parse_project_info_custom(output)
    assert flags["large_stx"] == "True" and flags["clm"] == "False" and flags["mcp"] == "True"
    assert ambiguous == set()


def test_verify_project_flags_passes_after_a_column_zero_continuation(workspace, monkeypatch) -> None:
    effective = {"large_stx": True, "notes": "a\nb at zero", "clm": False}
    _fake_cci_project_info(monkeypatch, output=_project_info(effective))
    assert verify_project_flags(workspace, effective) is None


def test_parse_project_info_custom_reports_a_flag_repeated_with_another_value() -> None:
    output = (
        "custom:\n"
        "    notes: first line\n"
        "    clm: False\n"
        "    mcp: True\n"
        "    clm: True\n"
        "tail: x\n"
    )
    flags, ambiguous = _parse_project_info_custom(output)
    assert ambiguous == {"clm"}
    assert flags["mcp"] == "True"


def test_verify_project_flags_refuses_an_ambiguous_flag(workspace, monkeypatch) -> None:
    output = "custom:\n    clm: False\n    note: x\n    clm: True\nz: 1\n"
    _fake_cci_project_info(monkeypatch, output=output)
    failure = verify_project_flags(workspace, {"clm": False})
    assert failure is not None and "more than once" in failure.message
    assert failure.failure_class == "deterministic"


@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({"raises": subprocess.TimeoutExpired(cmd=["cci"], timeout=60)}, "transient"),
        ({"raises": FileNotFoundError()}, "deterministic"),
        ({"raises": PermissionError()}, "deterministic"),
        ({"returncode": 1}, "deterministic"),
        ({"returncode": 1, "stderr": "ConnectionError: connection reset by peer"}, "deterministic"),
        ({"returncode": 1, "stderr": "ValueError: invalid literal for int(): 14290"}, "deterministic"),
        ({"returncode": 1, "stderr": "KeyError: 'org_timeout'"}, "deterministic"),
        ({"returncode": 1, "stderr": "HTTP 503 Service Unavailable"}, "deterministic"),
        ({"returncode": 1, "stderr": "Traceback (most recent call last):\nKeyError: 'x'"}, "deterministic"),
        ({"returncode": 1, "stderr": "something unrecognised"}, "deterministic"),
    ],
)
def test_verify_project_flags_failure_classes(workspace, monkeypatch, kwargs, expected) -> None:
    _fake_cci_project_info(monkeypatch, **kwargs)
    failure = verify_project_flags(workspace, {"large_stx": True})
    assert failure.failure_class == expected
    assert failure.failure_class in {"transient", "deterministic"}, "no preflight failure is left `unknown`"


def test_verify_project_flags_wrong_flags_are_deterministic(workspace, monkeypatch) -> None:
    _fake_cci_project_info(monkeypatch, output=_project_info({"large_stx": False}))
    assert verify_project_flags(workspace, {"large_stx": True}).failure_class == "deterministic"


def test_probe_org_present_reports_the_displayed_org_id(tmp_path, monkeypatch) -> None:
    _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": {"status": "Active", "id": "00D000000000001AAA"}}))
    assert probe_org(tmp_path, "rlm-base__demo", authenticate=False)["org_id"] == "00D000000000001AAA"
    _fake_sf(monkeypatch, stdout=json.dumps({"status": 0, "result": {"status": "Active", "id": "TOKEN-CANARY"}}))
    assert "org_id" not in probe_org(tmp_path, "rlm-base__demo", authenticate=False)
