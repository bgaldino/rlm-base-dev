from __future__ import annotations

import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

from scripts.build_harness.harness.failure import classify_signature, infer_failure_signature
from scripts.build_harness.harness.io import now_utc
from scripts.build_harness.harness.org_identity import matching_org_ids

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # scripts/, for the shared helper
from sf_errors import sf_error_detail  # noqa: E402


def make_run_id() -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{stamp}"


# How long a stopped command gets to clean up after itself before its process group is killed.
INTERRUPT_GRACE_SECONDS = 30.0
# How long the processes it started get to follow it, once it is gone, before they are killed.
GROUP_EXIT_GRACE_SECONDS = 2.0
# How long to wait for a killed command. Only a process stuck in the kernel takes longer.
KILL_WAIT_SECONDS = 5.0
# A stop ends soon even when the command left more output than the log or the terminal takes in that time.
LINES_REPORTED_AFTER_STOP = 1000

_STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)


def raise_on_stop_signals() -> None:
    """Make a ``kill``, a closing terminal and Ctrl-\\ raise KeyboardInterrupt, as Ctrl-C does.

    By default they end Python at once, and the running command would go on alone, and go on writing
    to the org. For a program's own start-up only: it
    changes the handlers of the whole process.

    SIGINT is set too, because a shell without job control starts ``command &`` with it ignored, and
    the commands of the build would inherit that and never hear a stop. An ignored SIGHUP is
    ``nohup``, which asks for the build to outlive the terminal, so it stays.
    """
    for stop_signal in _STOP_SIGNALS:
        if stop_signal != signal.SIGHUP or signal.getsignal(stop_signal) != signal.SIG_IGN:
            signal.signal(stop_signal, signal.default_int_handler)


@contextmanager
def interrupts_held() -> Iterator[List[int]]:
    """Collect the signals that would interrupt the block, instead of letting them raise in it.

    Only Python handlers are replaced, and only the main thread has them, so elsewhere this does nothing.
    """
    held: List[int] = []
    if threading.current_thread() is not threading.main_thread():
        yield held
        return
    previous = {number: handler for number in _STOP_SIGNALS if callable(handler := signal.getsignal(number))}
    try:
        for number in previous:
            signal.signal(number, lambda caught, _frame: held.append(caught))
        yield held
    finally:
        # Blocked, so that one that comes now cannot raise with only some of the handlers put back.
        signal.pthread_sigmask(signal.SIG_BLOCK, _STOP_SIGNALS)
        for number, handler in previous.items():
            signal.signal(number, handler)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, _STOP_SIGNALS)


def _command_environment(extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """The environment, with the terminal's width in it.

    CumulusCI wraps its messages to the terminal's width, and without one to 80 columns. The command has
    no terminal, and a wrapped message is no longer recognised as one worth a retry.
    """
    environment = dict(os.environ)
    if "COLUMNS" not in environment:
        for descriptor in (0, 1, 2):
            with suppress(OSError):
                columns = os.get_terminal_size(descriptor).columns
                if columns > 0:
                    environment["COLUMNS"] = str(columns)
                    break
    if extra:
        environment.update({str(k): str(v) for k, v in extra.items()})
    return environment


def _signal_group(process: "subprocess.Popen[str]", number: int) -> bool:
    """Signal the command's process group. False when no process in it is left to signal."""
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):  # macOS: PermissionError when only zombies are left
        return False
    return True


def _stop_command(process: "subprocess.Popen[str]") -> bool:
    """Interrupt the command and everything it started once, then kill what does not stop.

    Returns when the command has cleaned up; False when it had to be killed before it did. Leaving
    earlier would remove the workspace, and tell the caller the build is over, while a step is still
    restoring files in the checkout, or deleting the copy of a data plan that holds the org's token.
    It has to be SIGINT: Python raises KeyboardInterrupt for it and runs its ``finally`` blocks, while
    SIGTERM ends it at once.

    The command runs in a process group of its own (see run_command_stream), so nothing but this
    function signals it. It hears one interrupt, whoever stopped the harness and however often: a
    second one could cut its cleanup short.
    """
    cleaned_up = True
    _signal_group(process, signal.SIGINT)
    try:
        process.wait(timeout=INTERRUPT_GRACE_SECONDS)
        deadline = time.monotonic() + GROUP_EXIT_GRACE_SECONDS
        while _signal_group(process, 0) and time.monotonic() < deadline:
            time.sleep(0.05)
    except subprocess.TimeoutExpired:
        cleaned_up = False
    _signal_group(process, signal.SIGKILL)
    with suppress(subprocess.TimeoutExpired):
        process.wait(timeout=KILL_WAIT_SECONDS)
    return cleaned_up


def _stop_and_report(process: "subprocess.Popen[str]", command: Sequence[str]) -> str:
    """Stop the command. Returns what the stop left behind, for a person to read, or "" for a clean stop."""
    cleaned_up = _stop_command(process)
    lines: List[str] = []
    if not cleaned_up:
        lines.append(
            f"THE STEP DID NOT STOP within {INTERRUPT_GRACE_SECONDS:.0f} seconds, so it could not clean up: "
            f"process {process.pid}, {' '.join(command)}"
        )
        lines.append(
            f"It is STILL RUNNING and may still write to the org. Look at it with: ps -p {process.pid}"
            if process.poll() is None
            else "It was killed, with every process in its group."
        )
        lines.append("It may have left changed files in the checkout: look at `git status` before you commit.")
        # Data loads and extracts run in a temp copy of their plan and delete it at the end (tasks/rlm_sfdmu.py).
        left = []
        for path in sorted(Path(tempfile.gettempdir()).glob("sfdmu_*/export.json")):
            with suppress(OSError):
                if b"accessToken" in path.read_bytes():
                    left.append(path.parent)
        if left:
            lines.append("DELETE these folders, they hold an org's access token (unless a data load is still using them):")
            lines.extend(f"  {path}" for path in left)
    return "\n".join(lines)


_PASSWORD_REDACTED = "<redacted>"
# A row of the table `cci org info` prints: the name in bold, a gap, the value.
_TABLE_ROW = re.compile(r"^(?P<start>\s+(?P<bold>\x1b\[1m)?(?P<name>\w+)(?:[^\w\s]\S*)?\s{2,})(?P<value>\S.*)$")


class _OrgPasswordRedactor:
    """Replaces the value in the ``password`` row of CumulusCI's org table, line by line.

    CumulusCI has no option to leave the row out, and the value is the working password that it
    generated for the org's administrator.

    CumulusCI fits the table to the terminal, so a narrow one folds a long cell onto the next rows:
    the end of the value, below 40 columns the escape code after the name, below about 30 the name
    itself. So a bold name that is only the start of ``password`` counts too (no other name in the
    table starts that way), and the rows after it are redacted whole until the next name or an empty line.
    """

    def __init__(self) -> None:
        self._in_folded_value = False

    def __call__(self, line: str) -> str:
        row = _TABLE_ROW.match(line)
        if row and (row["name"] == "password" or (row["bold"] and "password".startswith(row["name"]))):
            self._in_folded_value = bool(row["bold"])
            return row["start"] + _PASSWORD_REDACTED
        if self._in_folded_value and (not line.strip() or "\x1b[1m" in line):
            self._in_folded_value = False
        if self._in_folded_value:
            return line[: len(line) - len(line.lstrip())] + _PASSWORD_REDACTED
        return line


def run_command_stream(
    command: Sequence[str],
    *,
    cwd: Path,
    stop_event: Optional[Event] = None,
    on_line: Optional[Callable[[str], None]] = None,
    on_detached: Optional[Callable[[], None]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Run a command, streaming output lines to callbacks while collecting tail.

    The one place where the harness and the TUI read a build's output, so the org password is
    redacted here, before a line reaches a log, a terminal, the tail or a failure signature.

    Stop signals are held from before the command starts until it is gone, so however many arrive and
    whenever, none can end the harness while the command runs on. They stop the command, as
    `stop_event` does, and KeyboardInterrupt follows once it has cleaned up.
    """
    result: Dict[str, Any] = {}
    with interrupts_held() as held:
        try:
            result = _stream(
                command,
                cwd=cwd,
                stopping=lambda: bool(held) or (stop_event is not None and stop_event.is_set()),
                on_line=on_line,
                on_detached=on_detached,
                env=env,
            )
        except Exception as exc:
            if not held:
                raise
            # The terminal that closed, or the `tee` that ended, with the same stop.
            result["stop_warning"] = "\n".join(getattr(exc, "__notes__", []))
    if held:
        interrupt = KeyboardInterrupt()
        _add_warning(interrupt, result["stop_warning"])
        raise interrupt
    return result


def _add_warning(exc: BaseException, warning: str) -> None:
    """Show the warning again after the traceback, as the last thing on the screen."""
    if warning and hasattr(exc, "add_note"):  # Python 3.11
        exc.add_note(warning)


def _report_lines(text: str, on_line: Optional[Callable[[str], None]]) -> None:
    """Each line by itself: `on_line` writes the log before the terminal, and the terminal may be gone."""
    if on_line is not None:
        for line in text.splitlines():
            with suppress(Exception):
                on_line(f"[harness] {line}")


def _stream(
    command: Sequence[str],
    *,
    cwd: Path,
    stopping: Callable[[], bool],
    on_line: Optional[Callable[[str], None]],
    on_detached: Optional[Callable[[], None]],
    env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    started = time.monotonic()
    tail = deque(maxlen=250)
    command_list = list(command)
    line_queue: "Queue[str]" = Queue()
    reader_done = Event()
    force_detached = False
    stop_warning: Optional[str] = None
    stop_lock = threading.Lock()
    stop_started, stop_ended, finished = Event(), Event(), Event()
    stop_announced = False
    taken_late: List[str] = []

    def _read_stdout(stdout: Any) -> None:
        redact = _OrgPasswordRedactor()
        try:
            for raw_line in stdout:
                line_queue.put(redact(raw_line.rstrip("\n")))
                if finished.is_set():  # nobody takes them any more; put first, so that none slips in between
                    line_queue.queue.clear()
        finally:
            reader_done.set()

    def _drain() -> bool:
        """Report the lines that wait now, not those that come meanwhile: a command can print faster than this.

        From the end of a stop on, the lines are left to _report_end, also one that was being taken as it ended."""
        waiting = line_queue.qsize()
        for _ in range(waiting):
            line = line_queue.get_nowait()
            if stop_ended.is_set():
                taken_late.append(line)
                return False
            tail.append(line)
            _announce_stop()
            if on_line is not None:
                on_line(line)
        return waiting > 0

    def _report_end() -> None:
        """Report the last lines that wait after a stop, and how many others do.

        All are taken at once. What survives a stop may print on, and taken one by one the lines can come faster
        than they go: the stop would then last longer the more of them wait."""
        with line_queue.mutex:
            waiting = taken_late + list(line_queue.queue)
            line_queue.queue.clear()
            finished.set()  # what comes from here on is not reported, so the reader need not keep it
        left_out = max(0, len(waiting) - LINES_REPORTED_AFTER_STOP)
        tail.extend(waiting)
        del waiting[:left_out]
        _announce_stop()
        if left_out:
            _report_lines(f"{left_out} lines of output left out here, to end the stop.", on_line)
        if on_line is not None:
            for line in waiting:
                on_line(line)

    try:
        process = subprocess.Popen(
            command_list,
            cwd=str(cwd),
            # The command cannot read the terminal from a session of its own, so a prompt
            # gets an end of file instead of waiting for an answer nobody can give.
            stdin=subprocess.DEVNULL,
            env=_command_environment(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",  # a byte that is no text must not end the reader: the command would block on a full pipe
            bufsize=1,
            # A process group of its own: a stop then reaches the harness alone, which passes
            # it on once, to everything the command started (see _stop_command).
            start_new_session=True,
        )
    except FileNotFoundError:
        signature = f"Command not found: {command_list[0]}"
        if on_line is not None:
            on_line(signature)
        return {
            "duration_seconds": 0.0,
            "exit_code": 127,
            "failure_signature": signature,
            "tail": [],
            "stop_warning": "",
        }

    def _announce_stop() -> None:
        nonlocal stop_announced
        if stop_started.is_set() and not stop_announced:
            stop_announced = True
            _report_lines(f"Stopping: waiting up to {INTERRUPT_GRACE_SECONDS:.0f} seconds for the step to clean up.", on_line)

    def _stop() -> None:
        nonlocal stop_warning
        with stop_lock:
            if stop_warning is None:
                stop_started.set()
                try:
                    stop_warning = _stop_and_report(process, command_list)
                except Exception as exc:  # in the thread nobody would see it, and "" means a clean stop
                    stop_warning = (
                        f"THE STOP COULD NOT BE CHECKED: {exc!r}. The step may still run, and may have left changed files\n"
                        f"in the checkout, or a data plan with an org's access token in {tempfile.gettempdir()}/sfdmu_*."
                    )
                finally:
                    stop_ended.set()

    def _watch_for_stop() -> None:
        while not finished.wait(0.05):
            if stopping():
                if process.poll() is None or not reader_done.is_set():  # what it started may still run, and print
                    _stop()
                stop_ended.set()  # also when only output is left to report
                return

    # A thread of its own: reporting a line can take long, or wait for a terminal that takes no output.
    watcher = Thread(target=_watch_for_stop, daemon=True)
    try:
        assert process.stdout is not None
        Thread(target=_read_stdout, args=(process.stdout,), daemon=True).start()
        watcher.start()
        last_output_at = time.monotonic()
        while True:
            drained_any = _drain()
            _announce_stop()
            if (drained_any or stop_started.is_set()) and not stop_ended.is_set():
                last_output_at = time.monotonic()
            if stop_ended.is_set():
                if process.poll() is None:  # not even a kill ended it, and the warning says so
                    break
                reader_done.wait(1.0)  # the end of its output; what survives the stop may print on for longer
            if process.poll() is not None:
                if reader_done.is_set():
                    break
                if time.monotonic() - last_output_at > 1.0:
                    # Something the command started still has its output open. The reader is left to it:
                    # closing the output here would wait for that process to end.
                    force_detached = True
                    if on_detached is not None:
                        on_detached()
                    break
            if not drained_any:
                time.sleep(0.05)
        _drain()
        if stop_ended.is_set():
            _report_end()
    except BaseException as exc:
        if process.poll() is None:
            stop_started.set()
            with suppress(BaseException):  # whatever the callback raises now, stop the command and pass on the first error
                _announce_stop()
        _stop()
        with suppress(BaseException):
            _report_lines(stop_warning or "", on_line)
        _add_warning(exc, stop_warning or "")
        raise
    finally:
        # What survives a stop may hold the output open, and the reader with it, for as long as it likes.
        finished.set()
        line_queue.queue.clear()
        if watcher.is_alive():  # not when it could not be started
            watcher.join()
    _report_lines(stop_warning or "", on_line)

    exit_code = process.returncode if process.returncode is not None else -signal.SIGKILL
    signature = infer_failure_signature(list(tail))
    if force_detached and exit_code == 0 and not signature:
        signature = "process exited with stdout detached"
    return {
        "duration_seconds": round(time.monotonic() - started, 3),
        "exit_code": int(exit_code),
        "failure_signature": signature,
        "tail": list(tail)[-20:],
        "stop_warning": stop_warning or "",
    }


def run_command(
    root: Path,
    command: Sequence[str],
    log_path: Path,
    print_prefix: str = "",
    cwd: Optional[Path] = None,
    emit_output: bool = True,
    on_line: Optional[Callable[[str], None]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    started_at = now_utc()
    # Line by line, also into a file or a pipe: a build that is being watched must not look dead.
    with log_path.open("a", encoding="utf-8", buffering=1) as log_handle:
        log_handle.write(f"\n[{started_at}] COMMAND: {' '.join(command)}\n")

        def _handle_line(line: str) -> None:
            log_handle.write(f"{line}\n")
            if on_line is not None:
                on_line(line)
            if emit_output:
                print(f"{print_prefix}{line}" if print_prefix else line, flush=True)

        stream_result = run_command_stream(
            command,
            cwd=(cwd or root),
            on_line=_handle_line,
            **({"env": env} if env else {}),
        )

    duration = float(stream_result["duration_seconds"])
    exit_code = int(stream_result["exit_code"])
    signature_line = str(stream_result["failure_signature"]) if exit_code != 0 else ""

    return {
        "started_at": started_at,
        "finished_at": now_utc(),
        "duration_seconds": duration,
        "exit_code": exit_code,
        "failure_signature": signature_line,
        "failure_class": classify_signature(signature_line) if exit_code != 0 else "none",
        "tail": list(stream_result.get("tail", [])),
    }


ORG_PROBE_TIMEOUT_SECONDS = 45

_GONE_ORG_STATUSES = {"expired", "deleted"}


def sf_alias_for(project_name: str, alias: str) -> str:
    """The Salesforce CLI alias CumulusCI gives a scratch org (`<project>__<alias>`)."""
    return f"{project_name}__{alias}"


def _gone_detail(org: Dict[str, Any], sf_alias: str) -> Optional[str]:
    """Why an `sf` org record is no longer usable, or None when it still is.

    Trusts only the status that `sf` itself reports (Expired or Deleted, or
    `isExpired`). `expirationDate` is deliberately not compared with today's date:
    ScratchOrgInfo.ExpirationDate carries no time zone, and a live org must never be
    declared gone on its last day (`missing` blocks resume).
    """
    status = str(org.get("status") or "")
    if status.lower() in _GONE_ORG_STATUSES:
        return f"Org `{sf_alias}` has status {status}."
    if org.get("isExpired") is True:
        return f"Org `{sf_alias}` is expired."
    return None


def _local_org_record(root: Path, sf_alias: str, timeout: float) -> Optional[Dict[str, Any]]:
    """Find the org in `sf org list --all --skip-connection-status --json`.

    Matches the alias, any entry of an `aliases` list, or the username. Not
    local-only: `--skip-connection-status` skips only the per-org connection check of
    non-scratch orgs. plugin-org's `processScratchOrgs` still queries ScratchOrgInfo on
    the dev hub for every scratch org (read from plugin-org 7.0.13 `orgListUtil.js`),
    and that query is what supplies `status`, `isExpired` and `expirationDate`. When
    the hub cannot be queried, scratch orgs are dropped from the list, so an absent org
    is not evidence that the org is gone. Needs no CumulusCI.

    Returns the org record, `{}` when the list was read and no entry matches, or
    None when the list could not be read.
    """
    try:
        result = subprocess.run(
            ["sf", "org", "list", "--all", "--skip-connection-status", "--json"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        payload = json.loads(result.stdout or "")
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError, ValueError):
        return None
    org_result = payload.get("result") if isinstance(payload, dict) else None
    if result.returncode != 0 or not isinstance(org_result, dict):
        return None
    for group in org_result.values():
        if not isinstance(group, list):
            continue
        for org in group:
            if not isinstance(org, dict):
                continue
            names = {org.get("alias"), org.get("username")}
            aliases = org.get("aliases")
            if isinstance(aliases, list):
                names.update(a for a in aliases if isinstance(a, str))
            if sf_alias in names:
                return org
    return {}


def _authenticated_call_failure(root: Path, sf_alias: str, timeout: float) -> Optional[Dict[str, str]]:
    """Run one query as the org, or say why it failed. None means the call worked.

    `sf org display` reads the local authorization, so it still reports an org whose
    token was revoked: the failure would surface only at the first org call of the
    resumed step. One `SELECT Id FROM Organization` uses the token (refreshing it if
    needed). Measured 2026-11-30 on a scratch org after its Salesforce CLI OAuth grant
    was revoked: display still exited 0 and the query failed with "expired
    access/refresh token". On a healthy org the query took about 4 seconds, about as
    long as display.
    """
    try:
        result = subprocess.run(
            ["sf", "data", "query", "--query", "SELECT Id FROM Organization", "--target-org", sf_alias, "--json"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"state": "timeout", "detail": f"A query as `{sf_alias}` did not finish within {timeout:g}s."}
    except (OSError, ValueError) as exc:  # ValueError includes UnicodeDecodeError
        return {"state": "error", "detail": f"A query as `{sf_alias}` could not run or be read: {exc!r}"}
    if result.returncode == 0:
        return None
    try:
        payload = json.loads(result.stdout or "")
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        message = str(payload.get("message") or "").strip().replace("\n", " ")
        cause = f"{payload.get('name') or result.returncode}: {message}"
    else:
        cause = f"exited {result.returncode} without JSON output. {sf_error_detail(result)}".strip()
    return {
        "state": "error",
        "detail": (
            f"`sf org display` found `{sf_alias}`, but a query as it failed: {cause.rstrip('. ')}. "
            "If its token was revoked or has expired, log in to the org again under the same alias."
        ),
    }


def probe_org(
    root: Path,
    sf_alias: str,
    *,
    timeout: float = ORG_PROBE_TIMEOUT_SECONDS,
    authenticate: bool = True,
) -> Dict[str, str]:
    """Check that a scratch org is still usable, without any CumulusCI call.

    Runs `sf org display --target-org <sf_alias> --json`, then, when that finds a usable
    org, one query as the org (`_authenticated_call_failure`). `authenticate=False` skips
    the query, for a caller that only needs to know whether the org is `missing`: the query
    never gives that state. Unlike `cci org info`, it
    cannot reach CumulusCI's expired-org recreation (`check_org_expired`), and it took
    1-3 seconds where `cci org info` took 9-27 seconds on the same org. When display
    fails for any reason other than an unknown alias (an expired org can fail on its
    token refresh), `sf org list --all --skip-connection-status` is consulted. That list
    is not network-free (it reads each scratch org's status from the dev hub), so it can
    cost a second timeout. Only positive evidence gives `missing`: display reporting an
    unknown alias, or a list record that is Expired, Deleted or `isExpired`. An alias absent from the
    list, or an unreadable list, leaves the state `error` (unknown).

    Returns {"state": ..., "detail": ...} where state is one of:
      present - `sf` does not report the org Expired, Deleted or `isExpired`, and a query as it succeeds;
                the result also carries `org_id` (the displayed Organization.Id) when `sf` gave a valid one
      missing - no authorization for the alias, or `sf` reports the org Expired, Deleted or `isExpired`
                (never decided from `expirationDate` and today's date)
      timeout - the probe (display or the query) did not finish in time; the org's state is unknown
      error   - the probe could not run, its output was unreadable, or the query failed
                (for example a revoked token); the org may still exist
    """
    if not root.is_dir():
        return {"state": "error", "detail": f"Working directory does not exist: {root}"}
    try:
        result = subprocess.run(
            ["sf", "org", "display", "--target-org", sf_alias, "--json"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"state": "timeout", "detail": f"`sf org display` for `{sf_alias}` did not finish within {timeout:g}s."}
    except FileNotFoundError:
        return {"state": "error", "detail": "Command not found: sf"}
    except (OSError, ValueError) as exc:  # ValueError includes UnicodeDecodeError
        return {"state": "error", "detail": f"`sf org display` could not run or be read: {exc!r}"}

    try:
        payload = json.loads(result.stdout or "")
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        failure = f"`sf org display` exited {result.returncode} without JSON output. {sf_error_detail(result)}".strip()
    elif result.returncode == 0:
        org = payload.get("result")
        if not isinstance(org, dict):
            return {"state": "error", "detail": "`sf org display` returned no org record."}
        gone = _gone_detail(org, sf_alias)
        if gone:
            return {"state": "missing", "detail": gone}
        failure = _authenticated_call_failure(root, sf_alias, timeout) if authenticate else None
        if failure:
            return failure
        # The alias names whichever org it was last given to: callers compare this
        # Organization.Id with the one recorded at signup before acting on the org.
        present = {"state": "present", "detail": ""}
        if matching_org_ids(org.get("id")):
            present["org_id"] = org["id"]
        return present
    elif payload.get("name") == "NamedOrgNotFoundError":
        return {"state": "missing", "detail": f"No authorization found for `{sf_alias}`."}
    else:
        message = str(payload.get("message") or "").strip().replace("\n", " ")
        failure = f"`sf org display` failed: {payload.get('name') or result.returncode}: {message}"

    local = _local_org_record(root, sf_alias, timeout)
    if local is not None:
        if not local:
            return {"state": "error", "detail": f"`{sf_alias}` is not in `sf org list` (the dev hub may be unreachable). {failure}"}
        gone = _gone_detail(local, sf_alias)
        if gone:
            return {"state": "missing", "detail": f"{gone} {failure}"}
    return {"state": "error", "detail": failure}


_CUSTOM_KEY_LINE = re.compile(r"^([A-Za-z_][\w.-]*):(?:\s+(.*))?$")


@dataclass(frozen=True)
class PreflightFailure:
    """Why the workspace preflight failed, and whether a retry could change it."""

    message: str
    failure_class: str

    def __str__(self) -> str:
        return self.message


def _parse_project_info_custom(output: str) -> Tuple[Dict[str, str], Set[str]]:
    """Read the top-level `custom:` block of `cci project info`.

    Returns (flags, ambiguous): flag name -> text, and the names that appeared more than
    once with different values.

    The output looks like YAML but is not (a value such as `Sandbox orgs: ` breaks a
    YAML parser), so read the block by indentation: one `name: value` line per flag
    directly under `custom:`; deeper lines (lists, mappings) are not flags.

    CumulusCI prints a multi-line string value's continuation lines as they are, which
    can be at column 0 or indented. Lines that are not shaped like `key: value` or `key:`
    are ignored, and a column-0 line ends the block only when it is shaped like a
    top-level key. A continuation that is itself shaped like `key: value` cannot be told
    from a flag: it is read as one, and if it repeats a real flag with another value the
    name is reported in `ambiguous` rather than guessed.
    """
    flags: Dict[str, str] = {}
    ambiguous: Set[str] = set()
    in_block = False
    block_indent: Optional[int] = None
    for line in output.splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            if line.rstrip() == "custom:":
                in_block, block_indent = True, None
            elif _CUSTOM_KEY_LINE.match(line):
                in_block = False
            continue
        if not in_block:
            continue
        if block_indent is None:
            block_indent = indent
        if indent != block_indent:
            continue
        match = _CUSTOM_KEY_LINE.match(line.strip())
        if not match:
            continue
        name, value = match.group(1), (match.group(2) or "").strip()
        if name in flags and flags[name] != value:
            ambiguous.add(name)
        else:
            flags.setdefault(name, value)
    return flags, ambiguous


_WORKTREE_HINT = (
    "Start the harness from a regular clone or a registered git worktree. "
    "Check the worktree registration with `git worktree list` and unset any CUMULUSCI_REPO_ROOT override."
)


def verify_project_flags(
    project_root: Path,
    effective_flags: Dict[str, Any],
    *,
    timeout: float = 60,
) -> Optional[PreflightFailure]:
    """Check that CumulusCI, run from ``project_root``, loads the scenario's flags.

    Every ``when:`` check in a flow, including those of the nested flows' tasks, is
    evaluated against the ``project.custom`` that CumulusCI itself loaded. The
    harness writes the scenario's flags into the workspace's generated
    ``cumulusci.yml``, but CumulusCI takes as its project root the first folder
    upward from the working directory whose ``.git`` is a directory. If it skips
    the workspace, CumulusCI can load another checkout's defaults and silently skip every
    task whose flag the scenario turned on. `cci project info` prints the
    ``project.custom`` CumulusCI loaded, read-only and without an org.

    Two checks, because each catches a different case:

    1. ``project_root/.git`` must be a directory and no environment override
       may redirect CCI. A wrong root can pass the flag comparison when the scenario's
       overrides happen to equal the enclosing checkout's defaults, yet CumulusCI would
       still take that checkout's ``tasks/`` and ``robot/`` results.
    2. ``cci project info`` must print the scenario's boolean flags. This catches a
       project root that resolves to some other checkout with other defaults, however
       it came about.

    Returns None when both pass, otherwise a ``PreflightFailure`` (``message`` and
    ``failure_class``): ``deterministic`` for what is wrong with the setup,
    ``transient`` only for a ``cci`` timeout, which is the only class that keeps resume
    recommended. A ``cci`` that cannot run, or exits non-zero (whatever its text says), is
    ``deterministic``.
    """
    if not (project_root / ".git").is_dir():
        return PreflightFailure(
            f"{project_root} has no `.git` directory, so CumulusCI would not take it as the project root "
            "and would build with another checkout's tasks and flag defaults. " + _WORKTREE_HINT,
            "deterministic",
        )
    if os.environ.get("CUMULUSCI_AUTO_DETECT") and (
        os.environ.get("CUMULUSCI_REPO_ROOT") or os.environ.get("HEROKU_TEST_RUN_ID")
    ):
        return PreflightFailure(
            "CUMULUSCI_AUTO_DETECT would override the generated project root. "
            "Unset it before starting the harness.",
            "deterministic",
        )
    try:
        result = subprocess.run(
            ["cci", "project", "info"],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return PreflightFailure(
            f"`cci project info` did not finish within {timeout:g}s in {project_root}; cannot confirm the scenario flags: {exc!r}",
            "transient",
        )
    except (FileNotFoundError, OSError) as exc:
        # `cci` is missing or not executable: a retry cannot change that.
        return PreflightFailure(
            f"Could not run `cci project info` in {project_root} to confirm the scenario flags: {exc!r}",
            "deterministic",
        )
    if result.returncode != 0:
        # `cci project info` reads local files and makes no org call, so a non-zero exit
        # is a fault in the setup, never a passing network or platform condition. Matching
        # a transient pattern in its text would misread e.g. `KeyError: 'org_timeout'`.
        detail = infer_failure_signature((result.stderr or result.stdout or "").splitlines())
        return PreflightFailure(
            f"`cci project info` exited {result.returncode} in {project_root}; cannot confirm the scenario flags."
            + (f" {detail}" if detail else ""),
            "deterministic",
        )
    custom, ambiguous = _parse_project_info_custom(result.stdout or "")
    if not custom:
        has_block = any(line.rstrip() == "custom:" for line in (result.stdout or "").splitlines())
        what = "no flags under `custom:`" if has_block else "no `custom:` block"
        return PreflightFailure(f"`cci project info` printed {what}; cannot confirm the scenario flags.", "deterministic")

    # `when:` expressions read boolean flags; the rest of project.custom (the
    # `rlm_*_api_names`, `ps_*` and `dt_*` lists) is data, which `cci project info`
    # prints as a bare key over indented items.
    checked = {name: wanted for name, wanted in effective_flags.items() if isinstance(wanted, bool)}
    if not checked:
        return PreflightFailure(
            "The scenario has no boolean flags to check against `cci project info`; cannot confirm them.", "deterministic"
        )
    mismatches = []
    for name, wanted in checked.items():
        if name in ambiguous:
            mismatches.append(f"{name}: scenario {wanted!r}, but `cci project info` printed it more than once with different values")
        elif name not in custom:
            mismatches.append(f"{name}: scenario {wanted!r}, absent from CumulusCI's project.custom")
        elif custom[name] != str(wanted):
            mismatches.append(f"{name}: scenario {wanted!r}, CumulusCI loaded {custom[name]!r}")
    if not mismatches:
        return None
    return PreflightFailure(
        "CumulusCI did not load the scenario's flags from the generated workspace, so `when:` checks "
        "inside flows would skip tasks the scenario enables. Mismatches: "
        + "; ".join(mismatches)
        + ". "
        + _WORKTREE_HINT,
        "deterministic",
    )
