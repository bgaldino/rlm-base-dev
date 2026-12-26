#!/usr/bin/env python3
"""The Playwright setup scripts (scripts/setup_ui/) and the CCI side that runs them: no browser, no org.

Covers what must hold without a live page: session material never reaches the output or a result
file, a missing environment runs the Robot suite with a warning, a Playwright failure never does,
and a failure is worded so that the build harness does not repeat the step. The same code in a real
browser: tests/test_setup_ui_browser.py.

Run:  python tests/test_setup_ui.py
"""
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# Everything the two task modules import by name comes first: importing cumulusci empties the
# ``tasks`` package path, so they are then loaded by path.
import tasks.robot_utils  # noqa: E402,F401
import tasks.setup_ui_utils as utils  # noqa: E402
import tasks.soql_utils  # noqa: E402,F401
from scripts.build_harness.harness.failure import infer_failure_signature, classify_signature  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


wrapper = _load("wrapper_under_test", "tasks/rlm_enable_document_builder_toggle.py")
validate = _load("validate_setup_under_test", "tasks/rlm_validate_setup.py")
scanner = _load("check_robot_session_urls", "scripts/ai/check_robot_session_urls.py")
setup_page = _load("setup_page", "scripts/setup_ui/setup_page.py")
step = _load("enable_document_builder", "scripts/setup_ui/enable_document_builder.py")

SID = "00DSENTINELORG0001!SENTINELSESSIONSENTINELSESSION"
OTP = "SENTINELONETIMEPASSWORD"
FRONTDOOR = f"https://example.my.salesforce.com/secur/frontdoor.jsp?sid={SID}&otp={OTP}&startURL=%2Flightning"


class SessionTest(unittest.TestCase):
    """A page that puts the session in every place Playwright could hand back."""

    def run_leaky(self, steps):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        page = mock.MagicMock(url=FRONTDOOR)
        page.goto.side_effect = RuntimeError(f"net::ERR_FAILED at {FRONTDOOR}\nCall log: navigating to {FRONTDOOR}")

        @contextlib.contextmanager
        def browser():
            started = mock.MagicMock(version="1")
            started.new_context.return_value.new_page.return_value = page
            yield started

        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(setup_page, "fetch_session_url", return_value=FRONTDOOR):
            code = setup_page.run_step(steps, "my-org", folder, browser=browser)
        self.written = sorted(p.name for p in folder.iterdir())
        files = "".join(p.read_text() for p in folder.iterdir())
        return code, out.getvalue(), files, [p.name for p in scanner.scan_paths([folder])]

    @staticmethod
    def leak_everywhere(page, results):
        """Each kind of output, with the whole address and with the bare values."""
        results.session_url = FRONTDOOR
        for text in (FRONTDOOR, f"bare {SID}", f"bare {OTP}"):
            results.say(text)
            results.warn(text)
            results.row({"doing": text, text: "as a key"})
            results.data["evidence"].append({"console_errors": [text], "nested": {"text": (text,)}})
        raise setup_page.StepFailed(FRONTDOOR, f"{SID} {OTP}")

    def assert_clean(self, code, out, files, hits):
        self.assertEqual(code, 1)
        for text in (out, files):
            self.assertNotIn(SID, text)
            self.assertNotIn(OTP, text)
        self.assertEqual(hits, [])

    def test_failed_navigation(self):
        code, out, files, hits = self.run_leaky(step.steps)
        self.assert_clean(code, out, files, hits)
        self.assertIn("could not be opened", out)
        self.assertIn("ERR_FAILED", files)

    def test_planted_values(self):
        self.assert_clean(*self.run_leaky(self.leak_everywhere))

    def test_unexpected_error(self):
        def steps(page, results):
            results.session_url = FRONTDOOR
            raise ValueError(f"odd {FRONTDOOR}")
        code, out, files, hits = self.run_leaky(steps)
        self.assert_clean(code, out, files, hits)
        self.assertIn("test_setup_ui.py:", files)  # where it happened

    def test_these_tests_fail_without_the_redaction(self):
        with mock.patch.object(setup_page, "redact_session_urls", lambda text, url=None: str(text)), \
                mock.patch.object(setup_page, "_URL", re.compile("(?!)")):
            for steps in (step.steps, self.leak_everywhere):
                code, out, files, hits = self.run_leaky(steps)
                self.assertTrue(SID in out and SID in files, steps)
                self.assertEqual(hits, self.written)  # and the scan reads every kind of file a run leaves
        self.assertEqual(self.written, ["result.json", "timeline.jsonl"])

    def test_other_addresses_are_cut_to_their_path(self):
        with tempfile.TemporaryDirectory() as folder:
            clean = setup_page.Results(folder).clean
            self.assertEqual(clean("GET https://h.my.salesforce.com/aura?token=abc failed"), "GET /aura failed")
            self.assertEqual(clean("GET https://h.my.salesforce.com/p?a=fn(1)&token=abc failed"), "GET /p failed")
            self.assertEqual(clean("WebSocket to 'wss://h.my.salesforce.com/s?token=abc' failed"),
                             "WebSocket to '/s' failed")

    def test_requests_that_a_page_change_cancelled_are_left_out(self):
        page = setup_page.SetupPage(mock.MagicMock(), "o", mock.MagicMock())
        for problem in ("net::ERR_ABORTED", 500):
            page._request(mock.Mock(method="GET", url="https://h/p?x=1"), problem)
        self.assertEqual(list(page.requests), [{"method": "GET", "path": "/p", "problem": "500"}])

    def test_text_that_only_looks_like_an_address_does_not_lose_the_results(self):
        def steps(page, results):
            results.data["evidence"].append({"console_errors": ["GET https://[object Object]/x failed"]})
            raise setup_page.StepFailed("the control did not appear")
        code, _out, files, _hits = self.run_leaky(steps)
        self.assertEqual(code, 1)
        self.assertIn("the control did not appear", files)
        self.assertIn("GET <address>", files)

    def test_no_recording_of_any_kind(self):
        # A trace, video, HAR or saved state holds the session cookie of every request.
        for path in (REPO / "scripts" / "setup_ui").glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for name in ("tracing", "record_video", "record_har", "storage_state", "route_from_har", "force=True",
                         "channel="):
                self.assertNotIn(name, source, path.name)

    def test_playwrights_debug_output_is_off(self):
        # It prints each address it opens. The variables go before Playwright is imported.
        seen = {}

        def importer(name, *args, **kwargs):
            if name.startswith("playwright"):
                seen.update({key: os.environ.get(key) for key in ("DEBUG", "DEBUG_FILE", "PWDEBUG")})
                raise ImportError(name)
            return real(name, *args, **kwargs)
        real = __import__
        with mock.patch.dict(os.environ, {"DEBUG": "pw:api", "DEBUG_FILE": "/x", "PWDEBUG": "1"}), \
                mock.patch("builtins.__import__", importer), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(setup_page.check_installed(), utils._NOT_INSTALLED)
        self.assertEqual(seen, {"DEBUG": None, "DEBUG_FILE": None, "PWDEBUG": None})


class FilesTest(unittest.TestCase):
    def test_same_playwright_as_the_doc_snapshots(self):
        other = (REPO / "scripts" / "doc_snapshot" / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn(f"playwright=={setup_page.pinned_version()} ", other)

    def test_no_file_is_dropped_by_the_ignore_rules(self):
        # .gitignore and .dockerignore both leave out every name that starts with "playwright".
        names = [p.name for p in (REPO / "scripts" / "setup_ui").iterdir()]
        self.assertFalse([name for name in names if name.startswith("playwright")])

    def test_export_comes_after_the_control_it_depends_on(self):
        names = [control.name for _, controls in step.PAGES for control in controls]
        self.assertEqual(names, ["Document Builder", "Design Document Templates", "Document Templates Export"])


class TaskTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for suite in (wrapper.DEFAULT_SUITE, wrapper.ROBOT_SUITE):
            (self.root / suite).parent.mkdir(parents=True)
            (self.root / suite).write_text("")
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(utils.PYTHON_VARIABLE, None)
        self.commands = []

    def run_task(self, options=None, check=0, run=0, reason="the page was empty", write=True):
        """Run the wrapper with its child processes faked. ``check`` and ``run`` are exit codes."""
        task = object.__new__(wrapper.EnableDocumentBuilderToggle)
        task.options = options or {}
        task.org_config = types.SimpleNamespace(username="my-org")
        task.project_config = types.SimpleNamespace(repo_root=str(self.root))
        task.logger = logging.getLogger("setup-ui-test")

        def child(cmd, **_kwargs):
            self.commands.append(cmd)
            if "--check" in cmd:
                return subprocess.CompletedProcess(cmd, check, "check says so\nmore", "")
            if "robot" not in cmd and run and write:
                folder = Path(cmd[cmd.index("--outputdir") + 1])
                (folder / "result.json").write_text(json.dumps({"failure": {"reason": reason}}))
            return subprocess.CompletedProcess(cmd, run, "line", "")

        error = None
        with mock.patch("subprocess.run", child), self.assertLogs("setup-ui-test", "INFO") as logs:
            try:
                task._run_task()
            except Exception as exc:
                error = exc
        self.logs = "\n".join(logs.output)
        return error

    def install(self):
        python = self.root / ".venv-ui" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text("")

    def engines(self):
        return ["robot" if "robot" in cmd else "playwright" for cmd in self.commands if "--check" not in cmd]

    def test_environment_absent_runs_robot_with_a_warning(self):
        self.assertIsNone(self.run_task())
        self.assertEqual(self.engines(), ["robot"])
        self.assertIn("WARNING", self.logs)
        self.assertIn(utils.SETUP_COMMAND, self.logs)
        result, = (self.root / wrapper.DEFAULT_OUTPUT_DIR).glob("*/result.json")
        self.assertEqual(json.loads(result.read_text()), {"engine": "robot", "reason": ".venv-ui does not exist"})

    def test_package_or_browser_not_installed_runs_robot_with_a_warning(self):
        self.install()
        self.assertIsNone(self.run_task(check=3))
        self.assertEqual(self.engines(), ["robot"])
        self.assertIn("check says so", self.logs)
        self.assertIn(utils.SETUP_COMMAND, self.logs)

    def test_a_named_environment_is_not_sent_to_the_clones_command(self):
        os.environ[utils.PYTHON_VARIABLE] = sys.executable
        self.assertIsNone(self.run_task(check=3))
        self.assertEqual(self.engines(), ["robot"])
        self.assertNotIn(utils.SETUP_COMMAND, self.logs)
        self.assertIn(utils.PYTHON_VARIABLE, self.logs)

    def test_playwright_runs_when_it_is_installed(self):
        self.install()
        self.assertIsNone(self.run_task())
        self.assertEqual(self.engines(), ["playwright"])
        self.assertNotIn("WARNING", self.logs)

    def test_playwright_failure_never_runs_robot(self):
        self.install()
        error = self.run_task(run=1)
        self.assertIsInstance(error, RuntimeError)
        self.assertIn("the page was empty", str(error))
        self.assertEqual(self.engines(), ["playwright"])

    def test_browser_that_does_not_start_never_runs_robot(self):
        self.install()
        error = self.run_task(check=1)
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(self.engines(), [])

    def test_robot_suite_can_still_be_chosen(self):
        self.install()
        self.assertIsNone(self.run_task({"suite": wrapper.ROBOT_SUITE}))
        self.assertEqual(self.engines(), ["robot"])
        self.assertNotIn("WARNING", self.logs)

    def test_harness_does_not_repeat_a_failed_step(self):
        self.install()
        for reason in ("the page was empty", "Timeout 60000ms exceeded", "sf timed out after 120s", "HTTP 503"):
            for options in ({"run": 1, "reason": reason}, {"run": 1, "write": False}, {"check": 1}):
                error = self.run_task(**options)
                # As the harness sees it: the log, then CumulusCI's own last lines.
                seen = self.logs.splitlines() + [f"Error: {error}", "Run this command for more information "
                                                 "about debugging errors: cci error --help"]
                self.assertNotEqual(classify_signature(infer_failure_signature(seen)), "transient", (options, error))

    def test_each_reason_the_script_can_give_reaches_the_user(self):
        # A reason that reads like a network problem would be replaced by a pointer to result.json.
        source = (REPO / "scripts" / "setup_ui" / "setup_page.py").read_text(encoding="utf-8")
        source += (REPO / "scripts" / "setup_ui" / "enable_document_builder.py").read_text(encoding="utf-8")
        reasons = re.findall(r'StepFailed\(\s*f?"([^"]+)"', source)
        self.assertGreater(len(reasons), 8)
        for reason in reasons:
            self.assertNotEqual(classify_signature(reason), "transient", reason)


class ValidateSetupTest(unittest.TestCase):
    def check(self, states, auto_fix=False, env=None, install=None):
        task = object.__new__(validate.ValidateSetup)
        task.logger = logging.getLogger("setup-ui-test")
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with mock.patch.object(validate, "check_setup_ui", side_effect=states), \
                mock.patch.object(validate, "install_setup_ui", side_effect=install) as self.installer, \
                mock.patch.dict(os.environ, env or {}):
            if not env:
                os.environ.pop(utils.PYTHON_VARIABLE, None)
            return task._check_setup_ui(auto_fix)

    def test_missing_is_a_warning_that_names_the_command(self):
        result = self.check([(utils.MISSING, "gone")])
        self.assertEqual(result["status"], validate.WARN)
        self.assertIn(utils.SETUP_COMMAND, result["detail"])
        self.installer.assert_not_called()

    def test_ready_passes(self):
        self.assertEqual(self.check([(utils.READY, "ok")])["status"], validate.PASS)

    def test_auto_fix_installs_and_checks_again(self):
        self.assertEqual(self.check([(utils.MISSING, "gone"), (utils.READY, "ok")], True)["status"], validate.FIXED)
        # Asked for and not delivered is a failure; not asked for is a warning (above).
        self.assertEqual(self.check([(utils.MISSING, "gone"), (utils.BROKEN, "no")], True)["status"], validate.FAIL)
        failed = self.check([(utils.MISSING, "gone")], True, install=RuntimeError("no network"))
        self.assertEqual(failed["status"], validate.FAIL)
        self.assertIn("no network", failed["detail"])

    def test_someone_elses_environment_is_left_alone(self):
        result = self.check([(utils.MISSING, "gone")], True, env={utils.PYTHON_VARIABLE: "/x"})
        self.assertEqual(result["status"], validate.FAIL)
        self.installer.assert_not_called()
        self.assertEqual(self.check([(utils.MISSING, "gone")], env={utils.PYTHON_VARIABLE: "/x"})["status"],
                         validate.WARN)

    def test_a_crash_of_the_check_names_the_error(self):
        crash = subprocess.CompletedProcess([], 1, "", "Traceback (most recent call last):\n  File x\nOSError: disk\n")
        with mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: sys.executable}), \
                mock.patch.object(utils.subprocess, "run", return_value=crash):
            self.assertEqual(utils.check_setup_ui(REPO), (utils.BROKEN, "OSError: disk"))

    def test_install_commands(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ), \
                mock.patch.object(utils.subprocess, "run", return_value=done) as run:
            os.environ.pop("CHROME_BINARY", None)
            utils.install_setup_ui(Path(root))
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual([cmd[1:4] for cmd in commands], [
                ["-m", "venv", "--clear"], ["-m", "pip", "install"], ["-m", "playwright", "install"]])
            self.assertNotIn("pipx", [word for cmd in commands for word in cmd])  # never CumulusCI's environment
            run.reset_mock()
            python = Path(root) / ".venv-ui" / "bin" / "python"
            python.parent.mkdir(parents=True)
            python.write_text("")
            os.environ["CHROME_BINARY"] = "/chrome"  # the browser is supplied, so none is downloaded
            utils.install_setup_ui(Path(root))
            self.assertEqual([call.args[0][2] for call in run.call_args_list], ["pip"])


if __name__ == "__main__":
    unittest.main()
