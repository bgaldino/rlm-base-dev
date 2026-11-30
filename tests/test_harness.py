#!/usr/bin/env python3
"""Mechanism tests for tests/_harness.py, the shared check() aggregator.

Each case writes a small suite to a temp directory, runs it in a subprocess with this directory
on its path, and checks the exit status and the outcome line. Every case is a way a hand-rolled
copy once reported a broken run as a pass. Run directly: `python tests/test_harness.py`.
"""
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from _harness import Harness  # noqa: E402

harness = Harness("shared harness mechanism", expected=43)
check = harness.check


def run_suite(body):
    """Run `body` as a suite that imports _harness; return (exit status, combined output)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "suite.py")
        with open(path, "w") as fh:
            fh.write("import os, sys\nsys.path.insert(0, %r)\nfrom _harness import Harness\n" % HERE)
            fh.write(textwrap.dedent(body))
        proc = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout + proc.stderr


def expect(label, body, status, *needles):
    code, out = run_suite(body)
    check(f"{label}: exits {status}", code == status, f"exit {code}; output:\n{out}")
    for needle in needles:
        check(f"{label}: says {needle!r}", needle in out, out)


def test_passing_and_failing_runs():
    expect("all pass", """
        h = Harness("demo")
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 0, "2/2 checks passed.")
    expect("one failure", """
        h = Harness("demo")
        def test_a(): h.check("one", True); h.check("two", False, "why")
        sys.exit(h.run_groups(globals()))
    """, 1, "1 FAILED: two", "[FAIL] two — why")


def test_raising_groups_are_results():
    expect("a group raises", """
        h = Harness("demo")
        def test_a(): h.check("before", True); raise ValueError("boom")
        def test_b(): h.check("later group still ran", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "test_a ran without raising", "later group still ran", "ValueError: boom")
    expect("a group calls sys.exit(0)", """
        h = Harness("demo")
        def test_a(): h.check("before", True); sys.exit(0)
        sys.exit(h.run_groups(globals()))
    """, 1, "test_a ran without raising", "SystemExit")


def test_runs_that_never_finish_are_aborted():
    expect("a driver raises before finish", """
        h = Harness("demo")
        h.check("one", True)
        raise RuntimeError("driver broke")
    """, 1, "ABORTED", "1 check(s) registered")
    expect("an early sys.exit(0)", """
        h = Harness("demo")
        h.check("one", True)
        sys.exit(0)
    """, 1, "ABORTED")
    expect("a bare finish() on a failing run", """
        h = Harness("demo")
        h.check("one", False)
        h.finish()
    """, 1, "1 FAILED: one")
    expect("a sys.exit(0) before any check", """
        h = Harness("demo")
        sys.exit(0)
    """, 1, "ABORTED", "0 check(s) registered")
    expect("a __main__ guard that never runs", """
        h = Harness("demo")
        def test_a(): h.check("one", True)
        if __name__ == "main":
            sys.exit(h.run_groups(globals()))
    """, 1, "ABORTED")
    expect("manual finish passes", """
        h = Harness("demo")
        h.check("one", True)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")


def test_checks_after_the_summary_void_it():
    expect("a passing check after finish", """
        h = Harness("demo")
        h.check("one", True)
        code = h.finish()
        h.check("late", True)
        sys.exit(code)
    """, 1, "CHECKS AFTER THE SUMMARY: 1", "VOID")
    expect("a failing check after finish", """
        h = Harness("demo")
        h.check("one", True)
        code = h.finish()
        h.check("late", False)
        sys.exit(code)
    """, 1, "1 of them failed: late")


def test_empty_and_miscounted_runs():
    expect("zero checks", """
        h = Harness("demo")
        sys.exit(h.run_groups(globals()))
    """, 1, "NO CHECKS RAN")
    expect("expected count too high", """
        h = Harness("demo", expected=3)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 2 registered, expected exactly 3")
    expect("expected count too low", """
        h = Harness("demo", expected=1)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 2 registered, expected exactly 1")
    expect("a loop whose data went empty", """
        h = Harness("demo", expected=3)
        CASES = []
        def test_a():
            h.check("fixed", True)
            for case in CASES:
                h.check(case, True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 1 registered")
    expect("exact expected count passes", """
        h = Harness("demo", expected=2)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 0, "2/2 checks passed.")


def test_output_errors_cannot_turn_a_failure_into_a_pass():
    expect("a raising flush in the summary of a failing run", """
        class Broken:
            def __init__(self, real): self.real = real
            def write(self, s): return self.real.write(s)
            def flush(self): raise OSError("flush failed")
        h = Harness("demo")
        h.check("one", False)
        sys.stdout = Broken(sys.__stdout__)
        code = h.finish()
        sys.stdout = sys.__stdout__
        sys.exit(code)
    """, 1)
    expect("a raising flush in the exit hook", """
        class Broken:
            def __init__(self, real): self.real = real
            def write(self, s): return self.real.write(s)
            def flush(self): raise OSError("flush failed")
        h = Harness("demo")
        h.check("one", True)
        sys.stdout = Broken(sys.__stdout__)
        sys.exit(0)
    """, 1)


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
