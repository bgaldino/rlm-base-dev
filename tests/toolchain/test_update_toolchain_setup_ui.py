#!/usr/bin/env python3
"""update-toolchain.sh step 8 creates `.venv-ui` in the main checkout, and only there.

This runs the script's own step-8 block, from `TUI_SEEN=0` to the `TUI venv:` log line, under bash
with `set -euo pipefail`, in a throwaway git repository that holds the real installer
(tasks/setup_ui_utils.py and what it imports). The installer runs for real under `python -S`, which
has no site-packages, so it also fails here if it ever needs more than the standard library. No
network, no Playwright and no browser: the throwaway requirements.txt is empty, CHROME_BINARY is
set, so no browser is downloaded, and the script that `--check` starts is a stand-in. `refresh_venv`
is a stand-in too, which only prints what it was called with, except in the tests of a rebuild: they
run the script's own, on environments that hold a stand-in for Playwright. Stdlib only.

Run with: python tests/toolchain/test_update_toolchain_setup_ui.py
"""
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tasks import setup_ui_utils as utils  # noqa: E402

SCRIPT = REPO / "scripts" / "bash" / "update-toolchain.sh"
# /bin/bash first: on macOS it is bash 3.2, which the script has to run under.
BASH = shutil.which("bash", path="/bin:/usr/bin") or "bash"
INSTALLER = ("tasks/setup_ui_utils.py", "scripts/ai/gate_python.py", "scripts/__init__.py", "scripts/build_harness/__init__.py",
             "scripts/build_harness/harness/__init__.py", "scripts/build_harness/harness/failure.py")
# What a run may not inherit from the shell that starts this test.
UNSET = ("CHROME_BINARY", utils.PYTHON_VARIABLE, "PIP_REQUIRE_VIRTUALENV", "PYTHONPATH", "PYTHONHOME",
         "PYTHONPYCACHEPREFIX")  # its environments' bytecode stays in their own folders, which the cleanup removes


def step8():
    m = re.search(r'^TUI_SEEN=0\n.*?^log "TUI venv:[^\n]*\n', SCRIPT.read_text(encoding="utf-8"), re.M | re.S)
    if not m:
        raise AssertionError('step 8, from `TUI_SEEN=0` to `log "TUI venv:`, not found in update-toolchain.sh')
    return m.group(0)


def rebuild_functions():
    """The script's venv_home, venv_in_use, venv_base and refresh_venv."""
    m = re.search(r"^venv_home\(\) .*?^refresh_venv\(\) \{\n.*?^\}\n", SCRIPT.read_text(encoding="utf-8"), re.M | re.S)
    if not m:
        raise AssertionError("venv_home() to refresh_venv() not found in update-toolchain.sh")
    return m.group(0)


OVERRIDE = ("When RLM_SETUP_UI_PYTHON is set, the Document Builder and Revenue Insights steps use that interpreter instead, "
            "and this command needs it unset.")
# The script's own functions up to refresh_venv, which is then replaced.
STAND_IN = rebuild_functions() + 'refresh_venv() { VENV_REBUILT=0; printf "REFRESH %s: %s\\n" "$2" "$1"; }\n'


def step7():
    m = re.search(r'^GATE_FAILED=""\n.*?^\[ -z "\$GATE_FAILED" \] \|\| warn[^\n]*\n', SCRIPT.read_text(encoding="utf-8"), re.M | re.S)
    if not m:
        raise AssertionError('step 7, from `GATE_FAILED=""` to its warning, not found in update-toolchain.sh')
    return m.group(0)


def failed_steps(out):
    return [line for line in out.splitlines() if line.startswith("FAIL_LATER")]


def warnings(out):
    return [line for line in out.splitlines() if line.startswith("WARN")]


def reporting_functions():
    """The script's log to finish_run: how a failed step is recorded and how the run ends."""
    m = re.search(r"^log\(\) .*?^finish_run\(\) \{\n.*?^\}\n", SCRIPT.read_text(encoding="utf-8"), re.M | re.S)
    if not m:
        raise AssertionError("log() to finish_run() not found in update-toolchain.sh")
    return m.group(0)


def step9():
    return SCRIPT.read_text(encoding="utf-8").split('\nlog "Running validate_setup"\n')[1]


class UpdateToolchainSetupUi(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {k: v for k, v in os.environ.items() if k not in UNSET and not k.startswith("GIT_")}
        self.env.update(CHROME_BINARY="/stand-in", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.repo = self.tmp / "main checkout"  # a space, as a real path can have
        for name in INSTALLER:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / name, self.repo / name)
        (self.repo / "scripts" / "setup_ui").mkdir()
        self.requirements("# nothing to install\n")
        self.check_says("Playwright 1.0, browser 2.0", 0)
        self.python = self.tmp / "python"
        self.python.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')
        self.python.chmod(0o755)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, check=True, capture_output=True, timeout=60)

    def requirements(self, text):
        (self.repo / "scripts" / "setup_ui" / "requirements.txt").write_text(text)

    def check_says(self, text, code):
        """The script that check_setup_ui starts with --check."""
        (self.repo / "scripts" / "setup_ui" / "enable_document_builder.py").write_text(
            f"import sys\nprint({text!r})\nsys.exit({code})\n")

    def run_step(self, checkout=None, refresh=STAND_IN, failures=0, **env):
        """Run step 8 as the copy of the script in ``checkout`` (default: the main one) does. ``failures``
        is how many steps it must record as failed."""
        prelude = ("set -euo pipefail\n"
                   f'REPO_ROOT="{checkout or self.repo}"\nPY_TARGET_BIN="{self.python}"\nPY_TARGET=3.13.99\n'
                   'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
                   'fail_later() { printf "FAIL_LATER %s\\n" "$*"; }\n'
                   'notice_later() { printf "NOTICE %s\\n" "$*"; }\n'
                   + refresh)
        # From another folder: the script is started from anywhere.
        proc = subprocess.run([BASH, "-c", prelude + step8() + "echo WENT ON\n"], cwd=self.tmp,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(proc.stdout.endswith("WENT ON\n"), proc.stdout)
        self.assertEqual(len(failed_steps(proc.stdout)), failures, proc.stdout)
        return proc.stdout

    def state(self):
        with mock.patch.dict(os.environ, self.env, clear=True):
            return utils.check_setup_ui(self.repo)[0]

    def test_a_missing_one_is_created_in_the_main_checkout(self):
        out = self.run_step()
        self.assertEqual(self.state(), utils.READY)
        self.assertIn("LOG Browser setup venv: Playwright 1.0, browser 2.0\n", out)
        self.assertIn("browser setup venv: 1 found", out)
        self.assertNotIn("WARN", out)

    def test_none_is_created_over_a_link_to_nothing(self):
        """With real Git: the path it lists and the one the installer names for the main checkout are the same."""
        (self.repo / ".venv-ui").symlink_to(self.tmp / "removed")
        out = self.run_step()
        self.assertNotIn("creating", out)
        self.assertIn("browser setup venv: 0 found, links not counted,", out)
        self.assertEqual(os.readlink(self.repo / ".venv-ui"), str(self.tmp / "removed"))

    def test_none_is_created_when_the_variable_names_another_interpreter(self):
        out = self.run_step(**{utils.PYTHON_VARIABLE: "/other/.venv-ui/bin/python"})
        self.assertFalse((self.repo / ".venv-ui").exists())
        said = [line for line in out.splitlines() if utils.PYTHON_VARIABLE in line]
        self.assertEqual(len(said), 1, out)
        self.assertIn("this checkout uses $RLM_SETUP_UI_PYTHON (/other/.venv-ui/bin/python)", said[0])
        self.assertNotIn("WARN", out)

    def test_none_is_created_in_another_worktree(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        self.run_step()
        self.assertTrue((self.repo / ".venv-ui").is_dir())
        self.assertFalse((other / ".venv-ui").exists())

    def test_started_from_a_worktree_it_is_the_main_checkout_that_gets_one(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        out = self.run_step(other)
        self.assertFalse((other / ".venv-ui").exists())
        self.assertEqual(self.state(), utils.READY)
        self.assertIn("browser setup venv: 1 found", out)
        # The worktree then uses that one.
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(utils.setup_ui_python(other), self.repo / ".venv-ui" / "bin" / "python")

    def test_a_clone_with_its_git_data_elsewhere_gets_its_own(self):
        separate = self.tmp / "separate"
        (self.tmp / "metadata").mkdir()
        self.git("clone", "-q", "--separate-git-dir", str(self.tmp / "metadata" / "store"), str(self.repo), str(separate))
        out = self.run_step(separate)
        self.assertTrue((separate / ".venv-ui" / "bin" / "python").exists(), out)
        self.assertFalse((self.tmp / "metadata" / ".venv-ui").exists())
        self.assertFalse((self.repo / ".venv-ui").exists())
        self.assertNotIn("WARN", out)

    def test_when_git_does_not_answer_none_is_created_anywhere(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin" / "git").write_text("#!/bin/sh\nexit 1\n")
        (self.tmp / "bin" / "git").chmod(0o755)
        for checkout in (other, self.repo):
            out = self.run_step(checkout, PATH=f"{self.tmp / 'bin'}{os.pathsep}{self.env['PATH']}")
            self.assertFalse((other / ".venv-ui").exists())
            self.assertFalse((self.repo / ".venv-ui").exists())
            self.assertEqual(len(warnings(out)), 1, out)
            self.assertIn("run there: cci task run validate_setup -o auto_fix_ui true", warnings(out)[0])

    def test_a_failed_install_is_one_failed_step_and_leaves_nothing_that_looks_ready(self):
        self.requirements("-r not-there.txt\n")
        out = self.run_step(failures=1)
        failed = failed_steps(out)
        self.assertNotIn("WARN", out)
        self.assertIn("not-there.txt", failed[0])  # the reason, from pip
        self.assertIn(f"{OVERRIDE} To try again, in {self.repo}: cci task run validate_setup -o auto_fix_ui true", failed[0])
        self.assertIn("browser setup venv: 0 found", out)
        self.assertEqual(self.state(), utils.MISSING)
        self.assertFalse((self.repo / ".venv-ui").exists())

    def run_to_the_end(self, refresh=STAND_IN, step9_exit=0, **env):
        """Run steps 8 and 9 with the script's own warn, fail_later and finish_run, from another folder. ``cci`` is a
        stand-in that exits with ``step9_exit``, writes each argument in brackets to the file ``cci-calls``, one call to a
        line, and the folder it was run in to ``cci-folder``."""
        (self.tmp / "bin").mkdir(exist_ok=True)
        (self.tmp / "bin" / "cci").write_text(f'#!/bin/sh\n{{ printf "[%s]" "$@"; echo; }} >> "{self.tmp / "cci-calls"}"\npwd -P > "{self.tmp / "cci-folder"}"\nexit {step9_exit}\n')
        (self.tmp / "bin" / "cci").chmod(0o755)
        text = (f'set -euo pipefail\nREPO_ROOT="{self.repo}"\nPY_TARGET_BIN="{self.python}"\nPY_TARGET=3.13.99\nGATE_FAILED=""\n'
                + reporting_functions() + refresh + step8() + step9())
        return subprocess.run([BASH, "-c", text], cwd=self.tmp, capture_output=True, text=True, timeout=300,
                              env={**self.env, "PATH": f"{self.tmp / 'bin'}{os.pathsep}{self.env['PATH']}", **env})

    def test_a_failed_install_ends_the_script_in_failure_with_the_command_to_run(self):
        """Step 9 passes, so the exit code is the failed install's."""
        for requirements, code in (("-r not-there.txt\n", 1), ("# nothing to install\n", 0)):
            with self.subTest(requirements):
                self.requirements(requirements)
                proc = self.run_to_the_end()
                self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
                self.assertEqual("Done." in proc.stdout, code == 0)
                if code:
                    last = [line for line in proc.stderr.splitlines() if line][-2:]
                    self.assertIn(f"To try again, in {self.repo}: cci task run validate_setup -o auto_fix_ui true", last[0])
                    self.assertIn("1 step(s) failed", last[1])

    def test_step_9_requires_playwright_and_installs_nothing(self):
        """It is the task as cumulusci.yml defines it: no option is given, so a missing one fails."""
        self.run_to_the_end()
        self.assertEqual((self.tmp / "cci-calls").read_text(), "[task][run][validate_setup]\n")

    def test_step_9_runs_in_the_checkout_that_holds_the_script(self):
        """The script is started from anywhere, and ``cci`` takes its project from the folder it is run in."""
        self.run_to_the_end()
        self.assertEqual((self.tmp / "cci-folder").read_text(), f"{self.repo}\n")

    def test_the_old_one_of_a_stopped_repair_is_left_and_named(self):
        old = self.repo / ".venv-ui.old"
        old.mkdir()
        (old / "mark").write_text("the only one")
        out = self.run_step(failures=1)
        failed = failed_steps(out)
        self.assertNotIn("WARN", out)
        self.assertIn(f"{old} is there without a {self.repo / '.venv-ui'}", failed[0])
        self.assertIn("Rename it back to .venv-ui, or remove it", failed[0])
        self.assertFalse((self.repo / ".venv-ui").exists())
        self.assertEqual((old / "mark").read_text(), "the only one")

    def test_one_whose_browser_does_not_start_stays_and_is_named(self):
        venv = self.repo / ".venv-ui"
        for code, step in ((1, "the Document Builder and Revenue Insights steps stop and say how to repair it"), (3, "the Document Builder step runs its Robot suite and the Revenue Insights step changes nothing, each with a warning")):
            with self.subTest(code):
                shutil.rmtree(venv, ignore_errors=True)
                self.check_says("the browser did not start", code)
                out = self.run_step(failures=1)
                failed = failed_steps(out)
                self.assertNotIn("WARN", out)
                self.assertIn("the browser did not start", failed[0])
                self.assertIn(f"{venv} stays there; with it, {step}.", failed[0])
                self.assertIn(f"python3 -m tasks.setup_ui_utils '{self.repo}'", failed[0])
                self.assertIn(f"rm -rf '{venv}'", failed[0])
                self.assertTrue((venv / "bin" / "python").exists())
                self.assertEqual(self.state(), utils.BROKEN if code == 1 else utils.MISSING)

    def test_the_ones_that_exist_are_refreshed_and_not_installed_again(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        for checkout in (self.repo, other):
            (checkout / ".venv-ui").mkdir()
        (other / ".harness" / "tui-venv").mkdir(parents=True)
        out = self.run_step()
        self.assertEqual([line for line in out.splitlines() if line.startswith("REFRESH")], [
            f"REFRESH Browser setup venv: {self.repo}/.venv-ui",
            f"REFRESH TUI venv: {other}/.harness/tui-venv",
            f"REFRESH Browser setup venv: {other}/.venv-ui"])
        self.assertEqual(list((self.repo / ".venv-ui").iterdir()), [])
        self.assertNotIn("creating", out)
        self.assertIn("TUI venv: 1 found, browser setup venv: 2 found", out)

    def rebuild(self, *checkouts, run=None, before_the_pin=(), **env):
        """Run step 8 (or ``run``) with the script's own refresh_venv, where each of ``checkouts`` has an
        environment on an older Python. The package in it is a stand-in whose ``install`` writes a file inside
        itself for a browser, and only when it is told to use that place. ``--check`` looks for that file.
        The checkouts in ``before_the_pin`` are at a revision without scripts/setup_ui/requirements.txt."""
        wheel = self.tmp / "playwright-1.0-py3-none-any.whl"
        info = "playwright-1.0.dist-info"
        with zipfile.ZipFile(wheel, "w") as package:
            package.writestr("playwright/__init__.py", "")
            package.writestr("playwright/__main__.py", (
                "import os, pathlib, sys\n"
                "if os.environ.get('FAILS') and os.environ['FAILS'] in sys.prefix: sys.exit('no network')\n"
                "if os.environ.get('PLAYWRIGHT_BROWSERS_PATH') == '0':\n"
                "    pathlib.Path(__file__).with_name('browser').write_text(' '.join(sys.argv[1:]))\n"))
            package.writestr(f"{info}/METADATA", "Metadata-Version: 2.1\nName: playwright\nVersion: 1.0\n")
            package.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nGenerator: t\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            package.writestr(f"{info}/RECORD", "")
        for checkout in checkouts:
            (checkout / "scripts" / "setup_ui" / "requirements.txt").write_text(f"{wheel.as_uri()}\n")
            (checkout / "scripts" / "setup_ui" / "enable_document_builder.py").write_text(
                "import pathlib, playwright, sys\n"
                "there = pathlib.Path(playwright.__file__).with_name('browser').exists()\n"
                "print('browser ready' if there else 'no browser'); sys.exit(0 if there else 3)\n")
            python = checkout / ".venv-ui" / "bin" / "python"
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("#!/bin/sh\necho 3.13.0\n")
            python.chmod(0o755)
        for checkout in before_the_pin:
            (checkout / "scripts" / "setup_ui" / "requirements.txt").unlink()
        base = Path(sys._base_executable).resolve()
        self.python.write_text('#!/bin/sh\n[ -n "$VENV_FAILS" ] && [ "$2" = venv ] && exit 1\n'
                               f'exec "{base}" -S "$@"\n')
        version = ".".join(map(str, sys.version_info[:3]))
        self.env.pop("CHROME_BINARY")
        return (run or self.run_step)(refresh=(f'PY_TARGET={version}\nPY_TARGET_BASE="{base.parent}"\n'
                                               f'gate_python() {{ echo "{wheel.as_uri()}"; }}\n' + rebuild_functions()), **env)

    def browser(self, checkout):
        return [path.read_text() for path in (checkout / ".venv-ui").glob("lib/python*/site-packages/playwright/browser")]

    def test_one_that_is_rebuilt_gets_its_browser_again(self):
        # Also when the shell names another interpreter: that one is used, and this one was rebuilt.
        out = self.rebuild(self.repo, **{utils.PYTHON_VARIABLE: "/other/.venv-ui/bin/python"})
        self.assertEqual(self.browser(self.repo), ["install --only-shell chromium"], out)
        self.assertIn("LOG Browser setup venv: browser ready\n", out)
        self.assertNotIn("WARN", out)
        # On the right Python now, so the next run changes nothing.
        out = self.run_step(refresh=(f'PY_TARGET={".".join(map(str, sys.version_info[:3]))}\n'
                                     f'PY_TARGET_BASE="{Path(sys._base_executable).resolve().parent}"\n' + rebuild_functions()))
        self.assertNotIn("rebuilding", out)
        self.assertNotIn("again", out)

    def test_each_one_that_is_rebuilt_gets_its_browser_again(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        out = self.rebuild(self.repo, other)
        for checkout in (self.repo, other):
            self.assertEqual(self.browser(checkout), ["install --only-shell chromium"], out)
        self.assertNotIn("WARN", out)

    def test_a_rebuild_that_fails_does_not_run_the_installer(self):
        # A recorded base that is already right, so the only thing that goes wrong is the rebuild command.
        (self.repo / ".venv-ui").mkdir()
        (self.repo / ".venv-ui" / "pyvenv.cfg").write_text(f"home = {Path(sys._base_executable).resolve().parent}\n")
        out = self.rebuild(self.repo, VENV_FAILS="1")
        self.assertIn("rebuilding", out)
        self.assertNotIn("installing the browser", out)
        self.assertEqual(self.browser(self.repo), [])
        self.assertNotIn("WARN", out)

    def repair_command(self, warning):
        return warning.split(f"To try again, in {self.repo}: ")[-1]

    def test_the_repair_command_runs_as_printed_whatever_the_path_holds(self):
        other = self.tmp / 'a "b" $HOME `c`'
        self.git("worktree", "add", "-q", "--detach", str(other))
        out = self.rebuild(other, FAILS=str(other), failures=1)  # the main checkout, which has none to install from
        self.assertEqual(self.browser(other), [], out)
        command = self.repair_command(warnings(out)[0])
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin" / "python3").symlink_to(self.python)
        proc = subprocess.run([BASH, "-c", command], cwd=self.repo, capture_output=True, text=True, timeout=300,
                              env={**self.env, "PATH": f"{self.tmp / 'bin'}{os.pathsep}{self.env['PATH']}"})
        self.assertEqual((proc.returncode, proc.stdout), (0, "browser ready\n"), command + proc.stderr)
        self.assertEqual(self.browser(other), ["install --only-shell chromium"])

    def test_a_browser_that_does_not_come_back_is_a_warning_that_names_the_environment(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        out = self.rebuild(self.repo, other, FAILS=str(self.repo))
        warned = warnings(out)
        self.assertEqual(len(warned), 1, out)
        self.assertIn(f"{self.repo}/.venv-ui was rebuilt, but it isn't ready", warned[0])
        self.assertIn("no network", warned[0])
        self.assertIn("validate_setup, the last step, decides whether the run fails", warned[0])
        self.assertIn(f"{OVERRIDE} To try again, in {self.repo}: ", warned[0])
        self.assertEqual(shlex.split(self.repair_command(warned[0])), ["python3", "-m", "tasks.setup_ui_utils", str(self.repo)])
        self.assertTrue((self.repo / ".venv-ui" / "bin" / "python").exists())  # kept: it was there before
        self.assertEqual(self.browser(self.repo), [])
        self.assertEqual(self.browser(other), ["install --only-shell chromium"])

    def test_with_a_rebuilt_one_that_is_not_ready_step_9_decides_whether_the_script_fails(self):
        proc = self.rebuild(self.repo, run=self.run_to_the_end, FAILS=str(self.repo))
        self.assertIn(f"{self.repo}/.venv-ui was rebuilt, but it isn't ready (", proc.stderr)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Done.", proc.stdout)

    def test_with_a_rebuilt_one_that_is_not_ready_the_script_fails_when_step_9_does(self):
        proc = self.rebuild(self.repo, run=self.run_to_the_end, FAILS=str(self.repo), step9_exit=1)
        self.assertIn(f"{self.repo}/.venv-ui was rebuilt, but it isn't ready (", proc.stderr)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("Done.", proc.stdout)
        last = [line for line in proc.stderr.splitlines() if line][-2:]
        self.assertIn("validate_setup failed", last[0])
        self.assertIn("1 step(s) failed", last[1])

    def test_a_worktree_at_a_revision_without_the_pin_does_not_fail_the_script(self):
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        proc = self.rebuild(self.repo, other, run=self.run_to_the_end, before_the_pin=[other])
        self.assertEqual(self.browser(self.repo), ["install --only-shell chromium"], proc.stdout + proc.stderr)
        self.assertIn(f"{other}/.venv-ui was rebuilt, but it isn't ready (", proc.stderr)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Done.", proc.stdout)


class NothingIsRebuiltThroughALink(unittest.TestCase):
    """The script's own steps 7 and 8 and refresh_venv, which the gate, TUI and browser setup environments share.
    The Python it would build with is a stand-in that only records what it is asked to do."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.python = self.script(self.tmp / "python", f'echo "$*" >> "{self.tmp / "built"}"\n'
                                                        '[ "$3" != --where ] || pwd')

    def script(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return path

    def environment(self, folder):
        """An environment on an older Python that records that it was asked for its version, and a file to keep."""
        self.script(folder / "bin" / "python", f'echo asked >> "{self.tmp / "probed"}"\necho 3.13.0')
        (folder / "marker").write_text("the only one")
        return folder

    def refresh(self, venv, label):
        text = ("set -euo pipefail\n"
                f'PY_TARGET=3.13.99\nPY_TARGET_BASE=/nowhere\nPY_TARGET_BIN="{self.python}"\n'
                + "".join(f'{name}() {{ printf "{name.upper()} %s\\n" "$*"; }}\n'
                          for name in ("log", "warn", "fail_later", "notice_later"))
                + "gate_python() { :; }\n" + rebuild_functions()
                + f'rc=0; refresh_venv {shlex.quote(str(venv))} "{label}" || rc=$?\necho "rc=$rc rebuilt=$VENV_REBUILT"\n')
        proc = subprocess.run([BASH, "-c", text], cwd=self.tmp, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc.stdout.splitlines()

    def run_block(self, block, checkout, create=False):
        """Run step 7 or 8 for one checkout: Git and the gate resolver are stand-ins that name it. With
        ``create``, step 8 may also create the checkout's missing ``.venv-ui``."""
        text = ("set -euo pipefail\n"
                f'REPO_ROOT={shlex.quote(str(checkout))}\nPY_TARGET=3.13.99\nPY_TARGET_BASE=/nowhere\nPY_TARGET_BIN="{self.python}"\n'
                + "".join(f'{name}() {{ printf "{name.upper()} %s\\n" "$*"; }}\n'
                          for name in ("log", "warn", "fail_later", "notice_later"))
                + f'gate_python() {{ [ "${{1:-}}" != --default-venv ] || echo {shlex.quote(str(checkout / ".venv"))}; }}\n'
                + f'git() {{ echo {shlex.quote(f"worktree {checkout}")}; }}\n'
                + rebuild_functions() + block + "echo WENT ON\n")
        env = {k: v for k, v in os.environ.items() if k not in ("RLM_GATE_PYTHON", utils.PYTHON_VARIABLE)}
        if not create:
            env[utils.PYTHON_VARIABLE] = "/named"
        proc = subprocess.run([BASH, "-c", text], cwd=self.tmp, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(proc.stdout.endswith("WENT ON\n"), proc.stdout)
        return proc.stdout.splitlines()

    def test_every_kind_of_link_is_named_and_left_alone(self):
        environments = (("Gate interpreter", step7(), ".venv", ".venv", "FAIL_LATER"),
                        ("TUI venv", step8(), ".harness/tui-venv", ".harness/tui-venv", "NOTICE_LATER"),
                        ("TUI venv", step8(), ".harness/tui-venv", ".harness", "NOTICE_LATER"),
                        ("Browser setup venv", step8(), ".venv-ui", ".venv-ui", "NOTICE_LATER"))
        number = 0
        for label, block, venv, linked, how in environments:
            for kind in ("a folder", "nothing", "itself", "a file"):
                with self.subTest(label=label, linked=linked, leads_to=kind):
                    number += 1
                    checkout, target = self.tmp / f"checkout {number}", self.tmp / f"elsewhere {number}"
                    link = checkout / linked
                    link.parent.mkdir(parents=True, exist_ok=True)
                    if kind == "a folder":
                        environment = self.environment(target / os.path.relpath(venv, linked))
                    elif kind == "a file":
                        target.write_text("the only one")
                    elif kind == "itself":
                        target = link
                    link.symlink_to(target)
                    out = self.run_block(block, checkout)
                    said = [line for line in out if line.split()[0] in ("WARN", "FAIL_LATER", "NOTICE_LATER")]
                    self.assertEqual(said, [f"{how} {label}: {link} is a link to {target}, "
                                            "so nothing there was rebuilt or installed"], out)
                    self.assertNotIn("not found — create it", "\n".join(out))
                    if kind == "a folder":
                        self.assertEqual((environment / "marker").read_text(), "the only one")
                    elif kind == "a file":
                        self.assertEqual(target.read_text(), "the only one")
                    self.assertFalse((self.tmp / "probed").exists())
                    self.assertFalse((self.tmp / "built").exists())

    def test_a_linked_main_browser_venv_is_not_taken_for_a_missing_one(self):
        for kind in ("a folder", "nothing", "itself", "a file"):
            with self.subTest(leads_to=kind):
                checkout, target = self.tmp / f"checkout {kind}", self.tmp / f"elsewhere {kind}"
                checkout.mkdir()
                link = checkout / ".venv-ui"
                if kind == "a folder":
                    self.environment(target)
                elif kind == "a file":
                    target.write_text("the only one")
                elif kind == "itself":
                    target = link
                link.symlink_to(target)
                (self.tmp / "built").unlink(missing_ok=True)
                out = self.run_block(step8(), checkout, create=True)
                said = [line for line in out if line.split()[0] in ("WARN", "FAIL_LATER", "NOTICE_LATER")]
                self.assertEqual(said, [f"NOTICE_LATER Browser setup venv: {link} is a link to {target}, "
                                        "so nothing there was rebuilt or installed"], out)
                self.assertNotIn("creating", "\n".join(out))
                self.assertEqual((self.tmp / "built").read_text(), "-m tasks.setup_ui_utils --where\n")

    def test_refresh_venv_refuses_a_link_by_itself(self):
        target = self.environment(self.tmp / "elsewhere")
        link = self.tmp / "checkout" / ".venv-ui"
        link.parent.mkdir()
        link.symlink_to(target)
        out = self.refresh(link, "Browser setup venv")
        self.assertEqual(out[-1], "rc=1 rebuilt=0", out)
        self.assertFalse((self.tmp / "built").exists())

    def test_a_real_folder_is_still_rebuilt_also_with_a_linked_python(self):
        venv = self.environment(self.tmp / "checkout" / ".venv-ui")
        python = venv / "bin" / "python"
        python.rename(self.tmp / "base python")
        python.symlink_to(self.tmp / "base python")
        out = self.refresh(venv, "Browser setup venv")
        self.assertEqual((self.tmp / "built").read_text(), f"-m venv --clear {venv}\n", out)
        self.assertEqual(out[-1], "rc=0 rebuilt=1")


if __name__ == "__main__":
    unittest.main()
