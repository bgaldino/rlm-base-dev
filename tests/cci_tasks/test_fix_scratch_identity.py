#!/usr/bin/env python3
"""Unit tests for tasks.rlm_fix_scratch_identity.FixScratchOrgIdentity.

Self-contained — no pytest required (matches this repo's lightweight test
convention). Run from the repo root with base Python (CumulusCI is not needed;
the task module degrades to stdlib-only when CumulusCI is absent):

    python tests/cci_tasks/test_fix_scratch_identity.py

Exits 0 when all checks pass, 1 otherwise. Covers every branch of the repair
logic: the isScratch flip/no-op decisions, secret + permission handling, the
raise-on-unreadable behavior, and the _run_task summary (clean / repaired /
errors / partial).
"""
import json
import logging
import os
import pathlib
import sys
import tempfile
from types import SimpleNamespace

# Make `tasks` importable regardless of cwd.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, REPO_ROOT)
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

from tasks.rlm_fix_scratch_identity import (  # noqa: E402
    FixScratchOrgIdentity,
    TaskOptionsError,
)



harness = Harness("scratch identity")
check = harness.check


class CapturingHandler(logging.Handler):
    """Collects emitted log messages for summary assertions."""

    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def make_task(options=None, org_config=None):
    """Build a task instance without running CumulusCI's BaseTask.__init__."""
    task = FixScratchOrgIdentity.__new__(FixScratchOrgIdentity)
    handler = CapturingHandler()
    logger = logging.getLogger(f"test.{id(task)}")
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    task.logger = logger
    task.options = options or {}
    task.org_config = org_config
    task._raise = task._raise_on_failure()  # what _init_options sets
    task._captured = handler.messages
    return task


def write_auth(directory, data, mode=0o600, name="u.json"):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.chmod(path, mode)
    return pathlib.Path(path)


# ----------------------------------------------------------------------
# _repair_file: flip / no-op decisions
# ----------------------------------------------------------------------

def test_repair_decisions():
    task = make_task()
    cases = {
        "broken EE scratch flips": (
            {"isScratch": False, "devHubUsername": "dh", "accessToken": "SECRET"}, True),
        "missing isScratch flips": (
            {"devHubUsername": "dh"}, True),
        "already true is no-op": (
            {"isScratch": True, "devHubUsername": "dh"}, False),
        "no devHubUsername left alone": (
            {"isScratch": False}, False),
        "devhub left alone": (
            {"isScratch": False, "devHubUsername": "dh", "isDevHub": True}, False),
        "sandbox left alone": (
            {"isScratch": False, "devHubUsername": "dh", "isSandbox": True}, False),
    }
    for name, (data, expect_change) in cases.items():
        with tempfile.TemporaryDirectory() as d:
            path = write_auth(d, dict(data))
            changed = task._repair_file(path)
            after = json.loads(path.read_text())
            ok = changed == expect_change
            if expect_change:
                ok = ok and after.get("isScratch") is True
            else:
                ok = ok and after.get("isScratch") == data.get("isScratch")
            # secrets must never be dropped
            ok = ok and after.get("accessToken") == data.get("accessToken")
            check(name, ok)


# ----------------------------------------------------------------------
# _repair_file: raises on unreadable / non-JSON / non-object
# ----------------------------------------------------------------------

def test_repair_raises_on_bad_files():
    task = make_task()
    bad = {
        "non-JSON raises": "not json at all",
        "non-object raises": "[1, 2, 3]",
        "undecodable raises": "\udcff",  # not valid UTF-8 when written below
    }
    for name, content in bad.items():
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "u.json")
            with open(path, "wb") as fh:
                fh.write(content.encode("utf-8", errors="surrogateescape"))
            try:
                task._repair_file(pathlib.Path(path))
                check(name, False)
            except RuntimeError:
                check(name, True)


# ----------------------------------------------------------------------
# _atomic_write: permissions forced to 0600
# ----------------------------------------------------------------------

def test_permissions_forced_0600():
    task = make_task()
    for in_mode in (0o700, 0o644, 0o600, 0o666):
        with tempfile.TemporaryDirectory() as d:
            path = write_auth(d, {"isScratch": False, "devHubUsername": "dh"}, mode=in_mode)
            task._repair_file(path)
            final = oct(os.stat(path).st_mode & 0o777)
            check(f"{oct(in_mode)} -> {final} (expect 0o600)", final == "0o600")


# ----------------------------------------------------------------------
# _find_auth_files: locates ~/.sfdx/<username>.json
# ----------------------------------------------------------------------

def test_find_auth_files():
    task = make_task()
    # Path.home() reads HOME on POSIX and USERPROFILE on Windows — set/restore
    # both so the test redirects the home dir portably.
    home_vars = ("HOME", "USERPROFILE")
    saved = {k: os.environ.get(k) for k in home_vars}
    with tempfile.TemporaryDirectory() as home:
        for k in home_vars:
            os.environ[k] = home
        try:
            sfdx = os.path.join(home, ".sfdx")
            os.makedirs(sfdx)
            target = write_auth(sfdx, {"isScratch": True}, name="alice@example.com.json")
            found = task._find_auth_files("alice@example.com")
            check("finds ~/.sfdx/<user>.json", [str(p) for p in found] == [str(target)])
            check("missing user -> empty", task._find_auth_files("nobody@example.com") == [])
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


# ----------------------------------------------------------------------
# _run_task: summary branches
# ----------------------------------------------------------------------

def _run_with_files(files, options=None):
    task = make_task(options=options, org_config=SimpleNamespace(scratch=True, username="u"))
    task._find_auth_files = lambda username: files
    task._run_task()
    return task._captured


def test_run_summary_branches():
    # all clean -> "already correct"
    with tempfile.TemporaryDirectory() as d:
        good = write_auth(d, {"isScratch": True, "devHubUsername": "dh"})
        msgs = _run_with_files([good])
        check("summary: already correct", any("already correct" in m for m in msgs))

    # patched only -> "repaired"
    with tempfile.TemporaryDirectory() as d:
        broken = write_auth(d, {"isScratch": False, "devHubUsername": "dh"})
        msgs = _run_with_files([broken])
        check("summary: repaired", any("identity repaired" in m for m in msgs))

    # errors only -> "NOT verified"
    with tempfile.TemporaryDirectory() as d:
        bad = pathlib.Path(os.path.join(d, "bad.json"))
        bad.write_text("not json")
        msgs = _run_with_files([bad])
        check("summary: NOT verified", any("NOT verified" in m for m in msgs))

    # patched + errors -> "PARTIALLY repaired"
    with tempfile.TemporaryDirectory() as d:
        good = write_auth(d, {"isScratch": False, "devHubUsername": "dh"}, name="g.json")
        bad = pathlib.Path(os.path.join(d, "b.json"))
        bad.write_text("not json")
        msgs = _run_with_files([good, bad])
        check("summary: partial", any("PARTIALLY repaired" in m for m in msgs))


def test_run_gating_and_failure_modes():
    # non-scratch org -> skip
    task = make_task(org_config=SimpleNamespace(scratch=False, username="u"))
    task._run_task()
    check("non-scratch org skipped", any("skipping" in m for m in task._captured))

    # raise_on_failure raises when a file can't be parsed
    with tempfile.TemporaryDirectory() as d:
        bad = pathlib.Path(os.path.join(d, "bad.json"))
        bad.write_text("not json")
        task = make_task(
            options={"raise_on_failure": True},
            org_config=SimpleNamespace(scratch=True, username="u"),
        )
        task._find_auth_files = lambda username: [bad]
        try:
            task._run_task()
            check("raise_on_failure raises", False)
            check("raise_on_failure chains cause", False)
        except TaskOptionsError as exc:
            check("raise_on_failure raises", True)
            # The originating error must be chained (raise ... from exc).
            check("raise_on_failure chains cause", exc.__cause__ is not None)


def test_raise_on_failure_values():
    """todo 488: `-o raise_on_failure False` arrives as the string "False", which read as truthy
    and raised. Blank is the default (False); a list or an unparseable value is refused by name."""

    def outcome(value):
        with tempfile.TemporaryDirectory() as d:
            bad = pathlib.Path(os.path.join(d, "bad.json"))
            bad.write_text("not json")
            task = make_task(
                options={"raise_on_failure": value},
                org_config=SimpleNamespace(scratch=True, username="u"),
            )
            looked = []
            task._find_auth_files = lambda username: looked.append(username) or [bad]
            try:
                task._run_task()
                result = "warned"
            except TaskOptionsError as exc:
                result = "raised" if "bad.json" in str(exc) or exc.__cause__ is not None else str(exc)
            # Every case reaches the auth-file lookup; one that never looks fails here.
            return result if looked else f"never looked: {result}"

    for value in ("False", "false", " false ", "off", "", "  ", None, False, 0):
        check(f"raise_on_failure={value!r} warns and continues", outcome(value) == "warned")
    for value in ("True", " true ", "on", True, 1):
        check(f"raise_on_failure={value!r} raises", outcome(value) == "raised")
    # Refused at init, with an org as well as without one, before any auth file is looked up.
    from unittest import mock
    from tasks import rlm_fix_scratch_identity as mod

    if mod.BaseTask is object:
        print("  (CumulusCI not installed: the _init_options refusal checks are skipped)")
        return
    for org in (SimpleNamespace(scratch=True, username="u"), None):
        for value, needle in ((["true"], "raise_on_failure must be a single value"),
                              ("maybe", "raise_on_failure must be true or false")):
            task = FixScratchOrgIdentity.__new__(FixScratchOrgIdentity)
            task.options = {"raise_on_failure": value}
            task.org_config = org
            looked = []
            task._find_auth_files = lambda username: looked.append(username) or []
            label = f"raise_on_failure={value!r} (org={'yes' if org else 'none'}) is refused at init, naming the option"
            try:
                with mock.patch.object(mod.BaseTask, "_init_options", lambda self, kwargs: None):
                    task._init_options({})
                check(label, False)
            except TaskOptionsError as exc:
                check(label, needle in str(exc) and looked == [])


def test_dedicated_exception_type():
    # The CumulusCI-absent fallback must be a distinct type, not bare Exception,
    # so `except TaskOptionsError` catches only intended failures.
    check("TaskOptionsError is not bare Exception", TaskOptionsError is not Exception)
    check("TaskOptionsError subclasses Exception", issubclass(TaskOptionsError, Exception))


def test_atomic_write_cleanup_on_chmod_failure():
    # If os.fchmod raises before os.fdopen takes ownership of the descriptor,
    # _atomic_write must still re-raise and leave no stray temp file behind.
    if not hasattr(os, "fchmod"):
        check("atomic_write cleanup on fchmod failure (skipped: no fchmod)", True)
        return
    original_fchmod = os.fchmod

    def boom(*args, **kwargs):
        raise OSError("simulated fchmod failure")

    with tempfile.TemporaryDirectory() as d:
        path = write_auth(d, {"isScratch": False, "devHubUsername": "dh"})
        os.fchmod = boom
        try:
            raised = False
            try:
                FixScratchOrgIdentity._atomic_write(path, {"isScratch": True})
            except OSError:
                raised = True
            leftover = [f for f in os.listdir(d) if f.startswith(".rlm_auth_")]
            check("atomic_write re-raises on fchmod failure", raised)
            check("atomic_write leaves no temp file", leftover == [])
        finally:
            os.fchmod = original_fchmod


def test_find_auth_files_glob_safe():
    # A username with glob metacharacters ("[") must be matched literally in the
    # recursive ~/.sf scan, not interpreted as a glob char-class.
    task = make_task()
    home_vars = ("HOME", "USERPROFILE")
    saved = {k: os.environ.get(k) for k in home_vars}
    user = "weird[name]@example.com"
    with tempfile.TemporaryDirectory() as home:
        for k in home_vars:
            os.environ[k] = home
        try:
            sf_sub = os.path.join(home, ".sf", "orgs")
            os.makedirs(sf_sub)
            target = write_auth(sf_sub, {"isScratch": True}, name=f"{user}.json")
            found = [str(p) for p in task._find_auth_files(user)]
            check("glob-safe: finds user with '[' in name", str(target) in found)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_atomic_write_without_fchmod():
    # Simulate a platform without os.fchmod (e.g. Windows): the os.chmod path
    # must still restrict perms to 0600 (before writing) and write correctly.
    task = make_task()
    had_fchmod = hasattr(os, "fchmod")
    saved = os.fchmod if had_fchmod else None
    if had_fchmod:
        delattr(os, "fchmod")
    try:
        with tempfile.TemporaryDirectory() as d:
            path = write_auth(d, {"isScratch": False, "devHubUsername": "dh"}, mode=0o644)
            task._repair_file(path)
            final = oct(os.stat(path).st_mode & 0o777)
            data = json.loads(path.read_text())
            check("no-fchmod path -> 0o600", final == "0o600")
            check("no-fchmod path writes isScratch=true", data.get("isScratch") is True)
    finally:
        if had_fchmod:
            os.fchmod = saved


def main():
    return harness.run_groups(groups=[
        test_repair_decisions,
        test_repair_raises_on_bad_files,
        test_permissions_forced_0600,
        test_find_auth_files,
        test_find_auth_files_glob_safe,
        test_run_summary_branches,
        test_run_gating_and_failure_modes,
        test_raise_on_failure_values,
        test_dedicated_exception_type,
        test_atomic_write_cleanup_on_chmod_failure,
        test_atomic_write_without_fchmod,
    ])


if __name__ == "__main__":
    sys.exit(main())
