"""Shared check() aggregator for the top-level script suites (`python tests/<name>.py`).

A suite that records results with `check()` is deliberately not collected by pytest (see
`pyproject.toml`): its checks never raise, so under pytest its `test_*` functions would false-pass.
An assert-style suite run by `run_tests` raises on failure, so pytest may run it too. Each suite
used to carry its own copy of the aggregator. This module is the one copy, so a fix to how a
run is counted reaches every suite that imports it.

Usage, in a suite whose `test_*` functions are its check groups:

    from _harness import Harness

    harness = Harness("payload/model")
    check = harness.check

    def test_something():
        check("a label", 1 + 1 == 2)

    if __name__ == "__main__":
        sys.exit(harness.run_groups(globals()))

A suite whose `test_*` functions use plain `assert` ends with `sys.exit(harness.run_tests(globals()))`:
each test is then one check, passing when it returns.

A suite whose checks compare a value with an expected one can bind `check = harness.equal`
(`check(label, got, want)`). A suite that calls its groups itself ends with `sys.exit(harness.finish())` instead. (If it calls
`finish()` without passing the status on, a failed run still exits 1: the exit hook enforces it.)

What it guarantees. Each of these is a failure an earlier hand-rolled copy reported as a pass:
- A group that raises, including `SystemExit(0)`, is recorded as a failed check and the run goes
  on to the other groups, so a raise neither stops the accounting nor reads as success.
- A run that never reaches `finish()` (an exception outside the groups, a stray `sys.exit`, a
  `__main__` guard that never runs) is reported as ABORTED by an exit hook registered when the
  Harness is created, and the process exits 1. So a suite module must create its Harness only
  when it is meant to run, as every suite here does (none is imported by another). `os._exit` skips every exit hook,
  so nothing here can catch it; don't call it from a suite.
- A run with zero checks fails: an empty run proves nothing.
- `expected=N` makes the count exact, in both directions. It is opt-in, because only a suite that
  keeps the number current can use it. A loop whose data goes empty drops checks without failing
  any, and only a count catches that.
- A `check()` after `finish()` voids the summary that was already printed, and the process exits 1.
- The exit hook uses `os._exit`, because `sys.exit` inside an exit hook does not change the
  process status. The status is decided before any output, and forced in a `finally`, so an
  output error can't turn a failure into exit 0.
- The summary never prints a success verdict next to a failure. A failing run lists its failed
  checks and, when the count is also wrong, says so on a second line: a change that broke one
  check and silenced another must show both.
"""
from __future__ import annotations

import atexit
import os
import sys
import traceback
from typing import Callable, Dict, Iterable, List, Optional, Tuple


class Harness:
    def __init__(self, name: str, expected: Optional[int] = None) -> None:
        self.name = name
        self.expected = expected
        self.results: List[Tuple[str, bool]] = []
        self.finished_at: Optional[int] = None
        self.status: Optional[int] = None
        self._hooked = False
        # Registered now, not at the first check: a suite that stops before any check (a typo
        # in its __main__ guard, an early sys.exit) must still fail rather than exit 0 silent.
        self._hook()

    def _hook(self) -> None:
        if not self._hooked:
            self._hooked = True
            atexit.register(self._at_exit)

    def check(self, label: str, condition, detail: str = "") -> bool:
        """Record one result and print it. Returns the result as a bool."""
        self._hook()
        ok = bool(condition)
        self.results.append((label, ok))
        suffix = f" — {detail}" if (detail and not ok) else ""
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}{suffix}")
        return ok

    def equal(self, label: str, got, want) -> bool:
        """`check()` for an expected value: passes when `got == want`; a failure names both."""
        return self.check(label, got == want, f"got {got!r}, want {want!r}")

    def run_groups(self, namespace: Optional[Dict[str, object]] = None,
                   groups: Optional[Iterable[Callable[[], None]]] = None) -> int:
        """Run each group, then `finish()`. Returns the exit status.

        Give the suite's `globals()` to run every callable named `test_*` in name order, or an
        explicit list of callables to run them in that order.
        """
        self._hook()
        if groups is None:
            groups = [v for k, v in sorted((namespace or {}).items())
                      if k.startswith("test_") and callable(v)]
        groups = list(groups)
        print(f"Running {len(groups)} {self.name} test groups...\n")
        for group in groups:
            label = getattr(group, "__name__", repr(group))
            try:
                group()
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - a raising group is a result
                traceback.print_exc()
                self.check(f"{label} ran without raising", False, f"{type(exc).__name__}: {exc}")
        print()
        return self.finish()

    def run_tests(self, namespace: Optional[Dict[str, object]] = None,
                  tests: Optional[Iterable[Callable[[], None]]] = None) -> int:
        """Run assert-style tests, then `finish()`. Returns the exit status.

        Each test is one check, named after the function: it passes when the test returns and fails
        when it raises (a failed `assert`, any other exception, or `SystemExit`). Use it for a suite
        whose `test_*` functions assert rather than call `check()`; `run_groups` records only the
        failures of such a suite, so its passing tests would count as zero checks. Takes the suite's
        `globals()` or an explicit list, like `run_groups`.
        """
        self._hook()
        if tests is None:
            tests = [v for k, v in sorted((namespace or {}).items())
                     if k.startswith("test_") and callable(v)]
        tests = list(tests)
        print(f"Running {len(tests)} {self.name} tests...\n")
        for test in tests:
            label = getattr(test, "__name__", repr(test))
            try:
                test()
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - a raising test is a failed check
                traceback.print_exc()
                self.check(label, False, f"{type(exc).__name__}: {exc}")
            else:
                self.check(label, True)
        print()
        return self.finish()

    def finish(self) -> int:
        """Close the accounting and print the outcome. Returns 0 only for a valid pass."""
        self._hook()
        total = len(self.results)
        failures = [label for label, ok in self.results if not ok]
        miscounted = self.expected is not None and total != self.expected
        status = 1 if (total == 0 or failures or miscounted) else 0
        self.finished_at = total
        self.status = status
        try:
            passed = total - len(failures)
            if total == 0:
                print("NO CHECKS RAN: an empty run proves nothing.")
            else:
                # Failures and a wrong count are both reported: a change that breaks one rule and
                # silences another would otherwise show only the break.
                if failures:
                    print(f"{passed}/{total} checks passed. {len(failures)} FAILED: {', '.join(failures)}")
                if miscounted:
                    print(f"CHECK COUNT: {total} registered, expected exactly {self.expected}. Fewer "
                          "means a check was removed or a loop's data went empty; more means checks "
                          "were added without raising `expected`.")
                if not (failures or miscounted):
                    print(f"{passed}/{total} checks passed.")
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:  # noqa: BLE001 - output is best-effort; the status is not
            pass
        return status

    def _at_exit(self) -> None:
        if self.finished_at is not None and len(self.results) == self.finished_at:
            if self.status:
                # A failed run whose status was not passed to sys.exit: enforce it.
                try:
                    sys.stdout.flush()
                    sys.stderr.flush()
                finally:
                    os._exit(1)
            return
        try:
            if self.finished_at is None:
                print(f"\nABORTED: the {self.name} run stopped before its summary — "
                      f"{len(self.results)} check(s) registered. A partial run proves nothing.")
            else:
                late = self.results[self.finished_at:]
                failed = [label for label, ok in late if not ok]
                print(f"\nCHECKS AFTER THE SUMMARY: {len(late)} check(s) registered after it was "
                      "printed, so THE SUMMARY ABOVE IS VOID"
                      + (f"; {len(failed)} of them failed: {', '.join(failed)}" if failed else "")
                      + ". Move them before `finish()`.")
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            os._exit(1)
