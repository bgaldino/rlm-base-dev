#!/usr/bin/env python3
"""Mechanism tests for tests/_harness.py, the shared check() aggregator.

Each case writes a small suite to a temp directory, runs it in a subprocess with this directory
on its path, and checks the exit status and the outcome line. The accounting cases are ways a
hand-rolled copy once reported a broken run as a pass; the others hold that no suite reaches an org.
Run directly: `python tests/test_harness.py`.
"""
import ast
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from _harness import Harness  # noqa: E402

harness = Harness("shared harness mechanism", expected=103)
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


def test_run_tests_counts_each_assert_test_once():
    expect("assert tests that pass", """
        h = Harness("demo")
        def test_a(): assert 1 + 1 == 2
        def test_b(): pass
        sys.exit(h.run_tests(globals()))
    """, 0, "2/2 checks passed.", "[PASS] test_a")
    expect("a failed assert", """
        h = Harness("demo")
        def test_a(): assert 1 + 1 == 2
        def test_b(): assert 1 == 2, "one is not two"
        sys.exit(h.run_tests(globals()))
    """, 1, "1 FAILED: test_b", "AssertionError: one is not two")
    expect("a test exiting 0", """
        h = Harness("demo")
        def test_a(): sys.exit(0)
        def test_b(): pass
        sys.exit(h.run_tests(globals()))
    """, 1, "1 FAILED: test_a")
    expect("no tests", """
        h = Harness("demo")
        sys.exit(h.run_tests(globals()))
    """, 1, "NO CHECKS RAN")


def test_equal_compares_and_names_both_values():
    expect("equal passes on a match", """
        h = Harness("demo")
        h.equal("same", [1, 2], [1, 2])
        sys.exit(h.finish())
    """, 0, "[PASS] same")
    expect("equal fails on a mismatch", """
        h = Harness("demo")
        h.equal("different", 1, 2)
        sys.exit(h.finish())
    """, 1, "[FAIL] different — got 1, want 2")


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
    expect("a failure and a wrong count are both reported", """
        h = Harness("demo", expected=3)
        def test_a(): h.check("one", True); h.check("two", False)
        sys.exit(h.run_groups(globals()))
    """, 1, "1 FAILED: two", "CHECK COUNT: 2 registered, expected exactly 3")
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


# --- No suite reaches an org --------------------------------------------------------------------
# With the guard broken, these cases start the programs in `temp-x`, which only write down that they
# ran: first on the PATH, and outside the folder that counts as temporary. A machine-wide `zshenv` can
# still put the real CLI first for zsh, so a shell command here is never more than `sf --version`.
PROGRAMS = """
import subprocess, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
def program(folder, name):
    path = os.path.join(HERE, folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("#!/bin/sh\\necho %s-%s ran\\n" % (folder, name))
    os.chmod(path, 0o755)
    return path
for name in ("sf", "sfdx", "cci"):
    program("temp-x", name)
stand_in = program("temp", "sf")  # and `temp-x` is a folder beside it whose name begins alike
tempfile.tempdir = os.path.dirname(stand_in)
outside = os.path.join(HERE, "temp-x")
os.environ["PATH"] = outside + os.pathsep + os.environ["PATH"]
os.environ["ZDOTDIR"] = HERE  # else zsh reads ~/.zshenv, which may put the real one first
os.environ.pop("BASH_ENV", None)  # the same for bash
def caught(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except AssertionError:
        print("refused")
"""


def expect_guarded(label, body, status, *needles):
    expect(label, PROGRAMS + textwrap.dedent(body), status, *needles)


def test_a_real_org_cli_is_refused():
    for name in ("sf", "sfdx", "cci"):
        code, out = run_suite(PROGRAMS + textwrap.dedent(f"""
            h = Harness("demo")
            def test_a(): caught(subprocess.run, ["{name}", "--version"]); h.check("exits 1", True)
            sys.exit(h.run_groups(globals()))
        """))
        check(f"a real {name}, the error caught: the run fails and names the test and the call",
              code == 1 and f"1 FAILED: no org access: test_a would run ['{name}', '--version']" in out, out)
        check(f"a real {name} does not run", f"temp-x-{name} ran" not in out, out)
    expect_guarded("a call after the summary", """
        h = Harness("demo")
        h.check("one", True)
        code = h.finish()
        caught(subprocess.run, ["sf"])
        sys.exit(code)
    """, 1, "ORG ACCESS REFUSED: no test would run ['sf']", "put a stand-in for the program into a temporary folder")


def test_the_program_that_would_run_decides():
    expect_guarded("a stand-in in the temporary folder, by path and by either PATH", """
        h = Harness("demo")
        temp = dict(os.environ, PATH=os.path.dirname(stand_in))
        runs = [subprocess.run([stand_in], capture_output=True), subprocess.run(["sf"], env=temp, capture_output=True)]
        os.environ["PATH"] = temp["PATH"]
        runs.append(subprocess.run(["sf"], capture_output=True))
        h.check("all ran", all(r.stdout == b"temp-sf ran\\n" for r in runs), runs)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")
    expect_guarded("a stand-in on this process's PATH, the real one on the PATH it is given", """
        h = Harness("demo")
        real = dict(os.environ)
        os.environ["PATH"] = os.path.dirname(stand_in)
        caught(subprocess.run, ["sf"], env=real)
        sys.exit(h.finish())
    """, 1, "refused")
    expect_guarded("a link in the temporary folder to the real one", """
        h = Harness("demo")
        os.remove(stand_in)
        os.symlink(os.path.join(outside, "sf"), stand_in)
        caught(subprocess.run, [stand_in])
        sys.exit(h.finish())
    """, 1, "refused")
    expect_guarded("an sf that is not installed", """
        h = Harness("demo")
        caught(subprocess.run, ["sf"], env={"PATH": os.path.join(HERE, "nowhere")})
        sys.exit(h.finish())
    """, 1, "refused")
    expect_guarded("an sf that is not installed, on a PATH that is only partly the test's own", """
        h = Harness("demo")
        caught(subprocess.run, ["sf"], env={"PATH": os.path.join(HERE, "temp", "empty") + ":" + os.path.join(HERE, "nowhere")})
        sys.exit(h.finish())
    """, 1, "refused")
    expect_guarded("an sf that the test's own PATH leaves out", """
        h = Harness("demo")
        try:
            subprocess.run(["sf"], env={"PATH": os.path.join(HERE, "temp", "empty")})
        except FileNotFoundError:
            h.check("not found", True)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")
    expect_guarded("a stand-in through a shell", """
        h = Harness("demo")
        os.environ["PATH"] = os.path.dirname(stand_in)
        run = subprocess.run("sf --version | cat", shell=True, capture_output=True, env=dict(os.environ, PATH=os.environ["PATH"] + ":/bin"))
        h.check("ran", b"temp-sf ran" in run.stdout, run)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")
    expect_guarded("the real one through a shell", """
        h = Harness("demo")
        for shell in ("sh", "bash", "zsh"):
            caught(subprocess.run, "cd . && sf --version", shell=True, executable="/bin/" + shell)
        sys.exit(h.finish())
    """, 1, "refused", "3 FAILED: no org access")
    expect_guarded("another program", """
        h = Harness("demo")
        h.check("ran", subprocess.run([sys.executable, "-c", "pass"]).returncode == 0)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")


def test_a_connection_is_refused():
    expect("a connection and a name lookup, the errors caught", """
        import socket
        h = Harness("demo")
        def test_a():
            for call in (lambda: socket.socket().connect(("127.0.0.1", 9)),
                         lambda: socket.create_connection(("localhost", 9))):
                try: call()
                except AssertionError: pass
        sys.exit(h.run_groups(globals()))
    """, 1, "2 FAILED", "test_a would connect to ('127.0.0.1', 9)", "test_a would look up localhost")


def test_a_suite_without_a_harness_is_guarded():
    suite = """
        from _harness import guard_org_access
        guard_org_access()
        class T(unittest.TestCase):
            def test_a(self): {}
        unittest.main()
    """
    expect_guarded("unittest, the error caught", suite.format('caught(subprocess.run, ["sf"])'), 1,
                   "OK", "ORG ACCESS REFUSED: test_a would run ['sf']")
    expect_guarded("unittest, a stand-in", suite.format("subprocess.run([stand_in])"), 0, "OK")
    expect_guarded("the conftest.py that pytest loads for every suite", f"""
        import runpy
        runpy.run_path({os.path.join(HERE, "conftest.py")!r})
        caught(subprocess.run, ["sf"])
    """, 1, "ORG ACCESS REFUSED")


# --- New suites use the shared harness (todo 568) -------------------------------------------------
# Every suite in tests/ and in its area folders, at any depth, either imports `Harness`, or hands itself to a test framework in its
# `__main__` (`pytest.main`, or `unittest.main` for a unittest TestCase suite). A suite that does
# none of these keeps its own accounting, which is how the hand-rolled copies drifted. Every suite
# that predated the rule has migrated, so there is no exemption list: a suite outside these models
# fails here.

# Folders directly under tests/ the guard does not walk, each with its reason. Every other folder is walked
# at every depth, so a new area folder, or a folder inside one, is guarded without an edit here.
UNGUARDED_FOLDERS = {
    "build_harness": "pytest collects the folder as a whole",
    "txn_data_harness": "pytest collects the folder as a whole",
    "data": "holds no Python suites",
    "fixtures": "holds no Python suites",
    "jest": "holds no Python suites",
}


def suite_model(path):
    """'harness', 'pytest', 'unittest' or 'other' for a suite, read from its AST."""
    tree = ast.parse(open(path).read())
    if any(isinstance(n, ast.ImportFrom) and n.module == "_harness" and any(a.name == "Harness" for a in n.names)
           for n in ast.walk(tree)):
        return "harness"
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "main"
           and isinstance(n.func.value, ast.Name) and n.func.value.id == "pytest"
           for n in ast.walk(tree)):
        return "pytest"
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "main"
           and isinstance(n.func.value, ast.Name) and n.func.value.id == "unittest"
           for n in ast.walk(tree)):
        return "unittest"
    return "other"


def guarded_suites(root):
    """The suites the guard reads, as paths under `root`: each test_*.py in `root` and at any depth under it,
    except in a folder directly under `root` that UNGUARDED_FOLDERS names (with everything inside it).
    A folder that cannot be listed raises: a guard that skipped it would pass without reading its suites."""
    def refuse(error):
        raise error

    found, at_root = [], True
    for folder, subfolders, names in os.walk(root, onerror=refuse):
        if at_root:
            subfolders[:] = [d for d in subfolders if d not in UNGUARDED_FOLDERS]
            at_root = False
        found += [os.path.relpath(os.path.join(folder, n), root)
                  for n in names if n.startswith("test_") and n.endswith(".py")]
    return sorted(found)


def test_the_guard_reads_area_folders():
    with tempfile.TemporaryDirectory() as tmp:
        for rel in ("test_root.py", "area/test_in_area.py", "area/helper.py", "area/deeper/test_deeper.py",
                    "area/fixtures/test_named_like_unguarded.py", "build_harness/test_collected.py",
                    "build_harness/isolated/test_collected_deeper.py", "fixtures/test_data.py"):
            path = os.path.join(tmp, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        got = guarded_suites(tmp)
        got_from_path = guarded_suites(pathlib.Path(tmp))
        try:
            unlisted = guarded_suites(os.path.join(tmp, "no_such_folder"))
        except OSError:
            unlisted = "raised"
    want = sorted(["test_root.py", os.path.join("area", "test_in_area.py"),
                   os.path.join("area", "deeper", "test_deeper.py"),
                   os.path.join("area", "fixtures", "test_named_like_unguarded.py")])
    check("the guard reads test_*.py in tests/ and at any depth in its folders (a folder inside an area folder is "
          "read whatever its name), and not a file of another name or anything under an unguarded folder",
          got == want, repr(got))
    check("the guard reads the same suites when its root is a pathlib.Path", got_from_path == want, repr(got_from_path))
    check("a folder the guard cannot list raises, so the guard cannot pass without reading it",
          unlisted == "raised", repr(unlisted))


def test_new_suites_use_the_shared_harness():
    suites = guarded_suites(HERE)
    models = {n: suite_model(os.path.join(HERE, n)) for n in suites}
    new_other = [n for n in suites if models[n] == "other"]
    check("every suite in tests/ and its area folders imports Harness from tests/_harness.py or hands itself to a "
          "framework (a __main__ that calls pytest.main or unittest.main); give a new suite "
          "`from _harness import Harness`",
          not new_other, ", ".join(new_other))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
