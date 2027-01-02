#!/usr/bin/env python3
"""The Playwright setup scripts (scripts/setup_ui/) and the CCI side that runs them: no browser, no org.

Covers what must hold without a live page: session material never reaches the output or a result
file, a missing environment runs the Document Builder Robot suite with a warning (Revenue Insights
warns and changes nothing), a Playwright failure never runs a suite, and a failure is worded so
that the build harness does not repeat the step. The same code in a real browser:
tests/setup_ui/test_setup_ui_browser.py.

Run:  python tests/setup_ui/test_setup_ui.py
"""
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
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
insights_task = _load("insights_task_under_test", "tasks/rlm_enable_revenue_insights.py")
insights = _load("enable_revenue_insights", "scripts/setup_ui/enable_revenue_insights.py")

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

    def test_console_text_is_redacted_before_it_is_cut(self):
        with tempfile.TemporaryDirectory() as folder:
            results = setup_page.Results(folder)
            results.session_url = FRONTDOOR
            page = setup_page.SetupPage(mock.MagicMock(), "o", results)
            handlers = {call.args[0]: call.args[1] for call in page.page.on.call_args_list}
            text = "x" * 280 + " " + OTP  # cut first, half of the value would be left
            handlers["console"](mock.Mock(type="error", text=text))
            handlers["pageerror"](text)
            self.assertEqual([line for line in page.console if OTP[:10] in line], [])
            self.assertEqual(len(page.console), 2)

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


class CheckTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)  # a browser that the workstation names changes the exit code
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CHROME_BINARY", None)

    def test_the_reason_a_browser_does_not_start_is_on_the_first_line(self):
        # As Playwright words it: a new line and a box before the reason. The task shows one line.
        reason = "BrowserType.launch: \n╔═══╗\n║ Host system is missing dependencies ║\n║ sudo x install-deps ║\n╚═══╝"
        out = io.StringIO()
        said = setup_page.StepFailed("it did not start", setup_page._why_not_started(RuntimeError(reason)))
        with mock.patch.object(setup_page, "open_browser", side_effect=said), contextlib.redirect_stdout(out):
            self.assertEqual(setup_page.check_installed(), 1)
        self.assertEqual(out.getvalue(), "it did not start: BrowserType.launch: Host system is missing dependencies "
                                         "sudo x install-deps\n")

    def test_what_the_browser_prints_is_redacted_and_then_cut(self):
        url = "https://example.my.salesforce.com/secur/frontdoor.jsp?sid=00DSENTINEL!SENTINEL&otp=SENTINEL"
        noise = "\n".join(f"line {number} of a long log" for number in range(5000))
        for text in (f"first reason {url}\n{noise}\nlast reason", f"first reason\n{noise} {url} {noise}\nlast reason",
                     # Here a cut made first would keep the end of the token, without the address around it.
                     f"first reason {'x' * 9000} {url[:-13]}{'SENTINEL' * 9} {'x' * 4950} last reason"):
            out = io.StringIO()
            said = setup_page.StepFailed("it did not start", setup_page._why_not_started(RuntimeError(text)))
            with mock.patch.object(setup_page, "open_browser", side_effect=said), contextlib.redirect_stdout(out):
                self.assertEqual(setup_page.check_installed(), 1)
            self.assertNotIn("SENTINEL", out.getvalue())
            self.assertLess(len(out.getvalue()), 10100)
            self.assertIn("first reason", out.getvalue())
            self.assertIn("last reason", out.getvalue())

    def test_the_browser_gives_up_before_the_check_does(self):
        with mock.patch.object(utils.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run, \
                mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: sys.executable}):
            utils.check_setup_ui(REPO)
        self.assertLess(setup_page.LAUNCH_SECONDS + 20, run.call_args.kwargs["timeout"])


class FilesTest(unittest.TestCase):
    def test_same_playwright_as_the_doc_snapshots(self):
        other = (REPO / "scripts" / "doc_snapshot" / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^playwright==(\S+)", other, re.MULTILINE), [setup_page.pinned_version()])

    def test_no_file_is_dropped_by_the_ignore_rules(self):
        # .gitignore and .dockerignore both leave out every name that starts with "playwright".
        names = [p.name for p in (REPO / "scripts" / "setup_ui").iterdir()]
        self.assertFalse([name for name in names if name.startswith("playwright")])

    def test_the_scripts_load_on_the_oldest_supported_python(self):
        # .venv-ui is made with CumulusCI's Python, and the gate runs on a newer one. A backslash or a
        # reused quote inside an f-string expression is an error before 3.12, which ast does not report.
        import tokenize
        paths = [*(REPO / "scripts" / "setup_ui").glob("*.py"), REPO / "scripts" / "session_url.py",
                 REPO / "scripts" / "scratch_password.py",
                 *(REPO / "tasks" / name for name in (
                     "setup_ui_utils.py", "rlm_enable_document_builder_toggle.py", "rlm_enable_revenue_insights.py",
                     "rlm_validate_setup.py"))]
        for path in paths:
            quotes = []  # of the f-strings that are open; what is inside the first one is its expression
            with path.open("rb") as handle:
                for token in tokenize.tokenize(handle.readline):
                    kind = tokenize.tok_name[token.type]
                    if kind == "FSTRING_END":
                        quotes.pop()
                    if quotes and not (kind == "FSTRING_MIDDLE" and len(quotes) == 1):
                        where = f"{path.name}:{token.start[0]}"
                        self.assertNotIn("\\", token.string, where)
                        self.assertFalse(kind in ("STRING", "FSTRING_START") and quotes[-1] in token.string, where)
                    if kind == "FSTRING_START":
                        quotes.append(token.string.lstrip("rRfFbB"))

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
        os.environ.pop("CHROME_BINARY", None)
        no_git = mock.patch.object(utils, "main_checkout", return_value=None)  # its git would be the faked child
        no_git.start()
        self.addCleanup(no_git.stop)
        self.commands = []

    def run_task(self, options=None, check=0, run=0, reason="the page was empty", write=True, says="check says so",
                 scratch=True, username="my-org", name="my-scratch"):
        """Run the wrapper with its child processes faked. ``check`` and ``run`` are exit codes."""
        task = object.__new__(wrapper.EnableDocumentBuilderToggle)
        task.options = options or {}
        task.org_config = types.SimpleNamespace(username=username, name=name, scratch=scratch)
        task.project_config = types.SimpleNamespace(repo_root=str(self.root))
        task.logger = logging.getLogger("setup-ui-test")

        def child(cmd, **_kwargs):
            self.commands.append(cmd)
            if "--check" in cmd:
                return subprocess.CompletedProcess(cmd, check, f"{says}\nmore", "")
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

    def test_a_short_value_of_the_variable_runs_robot_with_a_warning(self):
        for value in ("missing-python", "/not-a-python"):
            os.environ[utils.PYTHON_VARIABLE] = value
            self.commands.clear()
            self.assertIsNone(self.run_task())
            self.assertEqual(self.engines(), ["robot"])
            self.assertIn(f"{utils.PYTHON_VARIABLE} ({value}) does not exist", self.logs)

    def test_playwright_runs_when_it_is_installed(self):
        self.install()
        self.assertIsNone(self.run_task())
        self.assertEqual(self.engines(), ["playwright"])
        self.assertNotIn("WARNING", self.logs)

    def test_playwright_is_told_the_org_only_when_it_is_a_scratch_org(self):
        # For when Salesforce asks for a new password. The script itself reads the command that the task made.
        self.install()
        for scratch, named in ((True, "my-scratch"), (False, None), (None, None)):
            with self.subTest(scratch=scratch), mock.patch.object(step, "run_step", return_value=0) as run_step:
                self.assertIsNone(self.run_task(scratch=scratch))
                command = self.commands[-1]
                self.assertEqual(step.main(command[2:]), 0)
                self.assertEqual(run_step.call_args.args[1], "my-org")
                self.assertEqual(run_step.call_args.kwargs, {"scratch_org": named})

    def test_a_borrowed_environment_without_its_browser_is_told_where_to_run_the_fix(self):
        said = utils.Detail(f"no browser ({utils._BORROWED}, /main/.venv-ui)", borrowed=True)
        with mock.patch.object(wrapper, "check_setup_ui", return_value=(utils.MISSING, said)):
            self.assertIsNone(self.run_task())
        self.assertEqual(self.engines(), ["robot"])
        self.assertIn(f"in the main checkout: {utils.SETUP_COMMAND}", self.logs)

    def test_the_org_is_not_logged_on_either_engine(self):
        for engine in ("robot", "playwright"):  # robot first: there is no environment yet
            with self.subTest(engine):
                if engine == "playwright":
                    self.install()
                self.commands.clear()
                self.assertIsNone(self.run_task(username="someone@example.com", name="my-scratch"))
                self.assertEqual(self.engines(), [engine])
                self.assertIn("someone@example.com", " ".join(self.commands[-1]))  # still passed on
                self.assertNotIn("someone@example.com", self.logs)
                self.assertNotIn("my-scratch", self.logs)
                self.assertIn("the target org", self.logs)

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

    def test_broken_environment_names_the_repair_command(self):
        self.install()
        self.assertIn(utils.SETUP_COMMAND, str(self.run_task(check=1)))
        os.environ[utils.PYTHON_VARIABLE] = sys.executable
        error = str(self.run_task(check=1))
        self.assertNotIn(utils.SETUP_COMMAND, error)
        self.assertIn(utils.PYTHON_VARIABLE, error)

    def test_broken_named_browser_is_not_sent_to_the_clones_command_alone(self):
        self.install()
        os.environ["CHROME_BINARY"] = "/chrome"  # auto_fix_ui installs no browser then
        self.assertIn("CHROME_BINARY", str(self.run_task(check=4, says=self.WRONG_BROWSER)))
        # Something else is broken: that browser is fine, and the command repairs the rest.
        self.assertNotIn("CHROME_BINARY", str(self.run_task(check=1)))
        os.environ[utils.PYTHON_VARIABLE] = sys.executable  # an environment that the command leaves alone
        error = str(self.run_task(check=4, says=self.WRONG_BROWSER))
        self.assertIn("Set CHROME_BINARY", error)
        self.assertNotIn(utils.SETUP_COMMAND, error)

    WRONG_BROWSER = "the browser named by CHROME_BINARY did not start: BrowserType.launch"

    def test_failure_names_only_a_file_that_is_there(self):
        self.install()
        self.assertIn("See result.json in", str(self.run_task(run=1)))
        self.assertNotIn("result.json", str(self.run_task(run=1, write=False)))

    def test_step_stopped_at_the_time_limit_keeps_its_output(self):
        def late(cmd, **_kwargs):
            (Path(cmd[cmd.index("--outputdir") + 1]) / "timeline.jsonl").write_text("{}\n")
            raise subprocess.TimeoutExpired(cmd, 1800, output=b"Document Builder: clicked.\n", stderr=None)
        with mock.patch.object(utils.subprocess, "run", late), self.assertLogs("setup-ui-test", "INFO") as logs, \
                self.assertRaises(RuntimeError) as raised:
            utils.run_setup_ui(self.root, Path("x.py"), "o", self.root, logging.getLogger("setup-ui-test"))
        self.assertIn("Document Builder: clicked.", "\n".join(logs.output))
        self.assertIn("stopped after 30 minutes", str(raised.exception))
        self.assertIn("See timeline.jsonl in", str(raised.exception))
        self.assertNotIn("result.json", str(raised.exception))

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
        for path in sorted((REPO / "scripts" / "setup_ui").glob("enable_*.py")):
            source += path.read_text(encoding="utf-8")
        source += (REPO / "scripts" / "scratch_password.py").read_text(encoding="utf-8")
        reasons = re.findall(r'(?:StepFailed|PasswordNotSet)\(\s*f?"([^"]+)"', source)
        self.assertGreater(len(reasons), 8)
        for reason in reasons:
            self.assertNotEqual(classify_signature(reason), "transient", reason)


class RobotWrapperLogTest(unittest.TestCase):
    """The other setup wrappers name no org and log no Robot command, whose variables name it."""

    WRAPPERS = {
        "rlm_analytics": "EnableAnalyticsReplication",
        "rlm_configure_core_pricing_setup": "ConfigureCorePricingSetup",
        "rlm_enable_clm_context_service": "EnableClmContextService",
        "rlm_enable_constraints_settings": "EnableConstraintsSettings",
        "rlm_enable_timeline": "EnableTimeline",
        "rlm_reorder_app_launcher": "ReorderAppLauncher",
        "rlm_robot_e2e": "RunE2ETests",
    }

    def test_the_org_and_the_command_are_not_logged(self):
        for module_name, class_name in self.WRAPPERS.items():
            with self.subTest(module_name), tempfile.TemporaryDirectory() as root:
                # Its one use of requests is in _build_ordered_app_ids, which is replaced below.
                unused = {"requests": mock.Mock()} if module_name == "rlm_reorder_app_launcher" else {}
                with mock.patch.dict(sys.modules, unused):
                    module = _load(f"{module_name}_under_test", f"tasks/{module_name}.py")
                task = object.__new__(getattr(module, class_name))
                task.options = {}
                task.org_config = types.SimpleNamespace(
                    username="someone@example.com", name="my-scratch", scratch=True)
                task.project_config = types.SimpleNamespace(repo_root=root, project__package__api_version="68.0")
                task.logger = logging.getLogger("setup-ui-test")
                suite = Path(root) / module.DEFAULT_SUITE
                suite.parent.mkdir(parents=True)
                suite.write_text("")
                commands = []

                def fake_run(cmd, **_kwargs):
                    commands.append(cmd)
                    return subprocess.CompletedProcess(cmd, 0, "", "")

                stubs = [mock.patch.object(module.subprocess, "run", fake_run)]
                if module_name == "rlm_reorder_app_launcher":
                    stubs.append(mock.patch.object(task, "_build_ordered_app_ids", return_value="app1"))
                for stub in stubs:
                    stub.start()
                    self.addCleanup(stub.stop)
                with self.assertLogs("setup-ui-test", "DEBUG") as captured:
                    task._run_task()
                logged = "\n".join(record.getMessage() for record in captured.records)

                self.assertEqual(len(commands), 1)
                self.assertIn("ORG_ALIAS:someone@example.com", commands[0])  # still passed on
                self.assertNotIn("someone@example.com", logged)
                self.assertNotIn("my-scratch", logged)
                self.assertNotIn(" ".join(commands[0]), logged)
                self.assertNotIn("--variable", logged)
                self.assertIn(f"for the target org: {suite}", logged)

    def test_the_output_of_a_failed_suite_is_logged_without_the_org(self):
        host, org_id = "my-domain.scratch.my.salesforce.com", "00Dxx0000000001AAA"
        # Past the 3000 and 1000 characters that the App Launcher task keeps: cut first, most of the host would stay.
        said = f"{host} as someone@example.com in {org_id}"
        padded = {"stdout": said + "x" * (3000 - len(said) + 1), "stderr": said + "x" * (1000 - len(said) + 1)}
        wrappers = {**self.WRAPPERS, "rlm_enable_document_builder_toggle": "EnableDocumentBuilderToggle",
                    "rlm_configure_revenue_settings": "ConfigureRevenueSettings",
                    "rlm_configure_product_discovery_settings": "ConfigureProductDiscoverySettings"}
        for module_name, class_name in wrappers.items():
            with self.subTest(module_name), tempfile.TemporaryDirectory() as root:
                module = _load(f"{module_name}_under_test", f"tasks/{module_name}.py")
                task = object.__new__(getattr(module, class_name))
                suite = Path(root) / "suite.robot"
                suite.write_text("")
                task.options = {"suite": "suite.robot", "outputdir": "out"}
                task.org_config = types.SimpleNamespace(username="someone@example.com", name="my-scratch", scratch=True,
                                                        instance_url=f"https://{host}", org_id=org_id)
                task.project_config = types.SimpleNamespace(repo_root=root, project__package__api_version="68.0")
                task.logger = logging.getLogger("setup-ui-test")
                failed = subprocess.CompletedProcess([], 9, padded["stdout"], padded["stderr"])
                run = task._run_task
                with contextlib.ExitStack() as stubs:
                    robot = stubs.enter_context(mock.patch.object(module.subprocess, "run", return_value=failed))
                    stubs.enter_context(mock.patch.object(module, "check_urllib3_for_robot"))
                    if module_name == "rlm_reorder_app_launcher":
                        stubs.enter_context(mock.patch.object(task, "_build_ordered_app_ids", return_value="app1"))
                    elif module_name == "rlm_configure_revenue_settings":
                        task.options["pricing_procedure"] = "A Procedure"  # named, so the page is not read for one
                        stubs.enter_context(mock.patch.object(module, "check_pricing_procedure_context"))
                    elif module_name == "rlm_configure_product_discovery_settings":
                        stubs.enter_context(mock.patch.object(module, "read_settings", return_value={}))
                        stubs.enter_context(mock.patch.object(module, "check_settings"))
                        run = lambda: task._turn_on_toggles(task.org_config.username, Path(root), {"X": True})  # noqa: E731
                    # The error of the failure branch itself: any other one means that the branch was not reached.
                    with self.assertLogs("setup-ui-test", "DEBUG") as captured, \
                            self.assertRaisesRegex(RuntimeError, r"failed \(exit code 9\)"):
                        run()
                robot.assert_called_once()
                logged = "\n".join(record.getMessage() for record in captured.records)
                self.assertIn("Robot stdout", logged)
                self.assertIn("Robot stderr", logged)
                for value in ("domain.scratch.my.salesforce.com", "someone@example.com", org_id[:15]):
                    self.assertNotIn(value, logged)
                self.assertEqual(2, logged.count("<instance> as <username> in <org_id>"))

    def test_the_end_to_end_task_logs_the_last_fifty_lines_of_each_stream(self):
        module = _load("rlm_robot_e2e_under_test", "tasks/rlm_robot_e2e.py")
        with tempfile.TemporaryDirectory() as root:
            task = object.__new__(module.RunE2ETests)
            (Path(root) / "suite.robot").write_text("")
            task.options = {"suite": "suite.robot", "outputdir": "out"}
            task.org_config = types.SimpleNamespace(username="someone@example.com", name="my-scratch", scratch=True)
            task.project_config = types.SimpleNamespace(repo_root=root)
            task.logger = logging.getLogger("setup-ui-test")
            out, err = ([f"{stream} {n} someone@example.com" for n in range(1, 63)] for stream in ("out", "err"))
            failed = subprocess.CompletedProcess([], 9, "\n".join(out), "\n".join(err))
            with mock.patch.object(module.subprocess, "run", return_value=failed), \
                    mock.patch.object(module, "check_urllib3_for_robot"), \
                    self.assertLogs("setup-ui-test", "WARNING") as captured, \
                    self.assertRaisesRegex(RuntimeError, r"failed \(exit code 9\)"):
                task._run_task()
        self.assertEqual(
            [f"Robot std{stream} (last 50 lines):\n... (truncated, 12 lines omitted)\n"
             + "\n".join(f"{stream} {n} <username>" for n in range(13, 63)) for stream in ("out", "err")],
            [record.getMessage() for record in captured.records])


class FakeSetupPage:
    """What ``turn_on_pages`` calls on a ``SetupPage``, for one switch: no browser."""

    def __init__(self, on=False, loads_late=False, saves=True):
        self.on, self.loads_late, self.saves = on, loads_late, saves
        self.calls = []

    def sign_in(self, path):
        self.calls.append(("sign_in", path))

    def open(self, path):
        self.calls.append(("open", path))

    def read(self, control, expect_on=False):
        self.calls.append(("read", control.name))
        return self.on

    def turn_on(self, control):
        if self.loads_late:  # the check in the page saw it on when the click arrived, and dropped it
            self.on = True
            return False
        self.calls.append(("click", control.name))
        self.on = self.saves
        return True

    def wait_on(self, control):
        self.calls.append(("wait_on", control.name))

    def reload(self):
        self.calls.append(("reload",))

    def collect(self, control):
        self.calls.append(("collect", control.name))


class RevenueInsightsStepTest(unittest.TestCase):
    """scripts/setup_ui/enable_revenue_insights.py: one switch, on the page helper."""

    def results(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return setup_page.Results(tmp.name)

    def run_steps(self, page):
        results = self.results()
        with contextlib.redirect_stdout(io.StringIO()):
            insights.steps(page, results)
        return results.data["controls"]

    def test_locators_are_the_measured_ones_and_name_only_revenue_insights(self):
        (path, (control,)), = insights.PAGES
        self.assertEqual(path, "/lightning/setup/RevenueSettings/home")
        self.assertEqual(control.state, 'input[name="revenueInsightsEnabled"]')
        self.assertEqual(control.target, 'lightning-primitive-input-toggle label:has(input[name="revenueInsightsEnabled"])')
        self.assertEqual(control.component, "runtime_revenue_admin_console-rev-lifecycle-mgmt-settings")
        # The Data Cloud switch beside it is never clicked or changed.
        source = (REPO / "scripts" / "setup_ui" / "enable_revenue_insights.py").read_text(encoding="utf-8")
        code = source.split('"""', 2)[2]  # less the docstring, which names it to say so
        self.assertNotIn("DataCloud", code)
        self.assertNotIn("DataCloud", repr(insights.PAGES))

    def test_the_step_uses_the_shared_page_helper(self):
        self.assertIs(insights.turn_on_pages, setup_page.turn_on_pages)
        self.assertIs(step.turn_on_pages, setup_page.turn_on_pages)
        self.assertIs(insights.run_step, setup_page.run_step)

    def test_off_is_clicked_once_and_read_back_after_a_reload(self):
        page = FakeSetupPage()
        rows = self.run_steps(page)
        self.assertEqual(rows, [{"name": "Revenue Insights", "before": "off", "clicked": True, "after_reload": "on"}])
        self.assertEqual(page.calls, [("sign_in", "/lightning/setup/RevenueSettings/home"), ("read", "Revenue Insights"),
                                      ("click", "Revenue Insights"), ("wait_on", "Revenue Insights"), ("reload",),
                                      ("read", "Revenue Insights")])

    def test_already_on_passes_and_clicks_nothing(self):
        page = FakeSetupPage(on=True)
        rows = self.run_steps(page)
        self.assertEqual(rows, [{"name": "Revenue Insights", "before": "on", "clicked": False, "after_reload": "on"}])
        self.assertNotIn(("click", "Revenue Insights"), page.calls)
        self.assertIn(("reload",), page.calls)  # read back all the same

    def test_value_that_loaded_late_is_not_clicked_off(self):
        page = FakeSetupPage(loads_late=True)
        rows = self.run_steps(page)
        self.assertEqual(rows, [{"name": "Revenue Insights", "before": "on", "clicked": False, "after_reload": "on"}])
        self.assertFalse([call for call in page.calls if call[0] in ("click", "wait_on")])

    def test_change_that_is_not_saved_fails(self):
        with self.assertRaisesRegex(setup_page.StepFailed, "Revenue Insights was not on after the page was reloaded"):
            self.run_steps(FakeSetupPage(saves=False))

    def test_missing_switch_fails_plainly(self):
        # The real helper on a page where the switch never appears: two waits, a reload between them, no click.
        playwright_page = mock.MagicMock(url="https://example.my.salesforce-setup.com/lightning/setup/RevenueSettings/home")
        playwright_page.locator.return_value.count.return_value = 0
        playwright_page.locator.return_value.all_inner_texts.return_value = []
        results = self.results()
        page = setup_page.SetupPage(playwright_page, "my-org", results)
        (_, (control,)), = insights.PAGES
        with mock.patch.multiple(setup_page, PAGE_SECONDS=0.05, SETTLE_SECONDS=0.01), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(setup_page.StepFailed) as raised:
            page.read(control)
        self.assertEqual(str(raised.exception), "Revenue Insights did not appear within 0.05 seconds, nor after a reload")
        playwright_page.reload.assert_called_once()
        self.assertEqual(len(results.data["evidence"]), 2)
        self.assertNotIn("click", [call[0] for call in playwright_page.locator.return_value.method_calls])

    def test_check_and_run_arguments(self):
        with mock.patch.object(insights, "run_step", return_value=0) as run_step, \
                mock.patch.object(insights, "check_installed", return_value=3) as check:
            self.assertEqual(insights.main(["--org", "u", "--outputdir", "o", "--scratch-org", "s"]), 0)
            self.assertEqual(insights.main(["--check"]), 3)
        self.assertEqual(run_step.call_args.args[:3], (insights.steps, "u", "o"))
        self.assertEqual(run_step.call_args.kwargs, {"scratch_org": "s"})
        check.assert_called_once_with()


class RevenueInsightsTaskTest(unittest.TestCase):
    """tasks/rlm_enable_revenue_insights.py: Playwright only, and a warning when it is not set up."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / insights_task.SCRIPT).parent.mkdir(parents=True)
        (self.root / insights_task.SCRIPT).write_text("")
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(utils.PYTHON_VARIABLE, None)
        os.environ.pop("CHROME_BINARY", None)
        lookup = mock.patch.object(utils, "main_checkout", return_value=None)  # no git call reaches the fake run
        lookup.start()
        self.addCleanup(lookup.stop)
        self.commands = []

    PASSED = json.dumps({"outcome": "passed", "controls": [
        {"name": "Revenue Insights", "before": "off", "clicked": True, "after_reload": "on"}]})

    def run_task(self, check=0, run=0, reason="Revenue Insights did not appear within 60 seconds, nor after a reload",
                 scratch=True, result=PASSED, username="my-org", name="my-scratch"):
        task = object.__new__(insights_task.EnableRevenueInsights)
        task.options = {}
        task.org_config = types.SimpleNamespace(username=username, name=name, scratch=scratch)
        task.project_config = types.SimpleNamespace(repo_root=str(self.root))
        task.logger = logging.getLogger("setup-ui-test")

        def child(cmd, **_kwargs):
            self.commands.append(cmd)
            if "--check" in cmd:
                return subprocess.CompletedProcess(cmd, check, "check says so\nmore", "")
            folder = Path(cmd[cmd.index("--outputdir") + 1])
            if run:
                (folder / "result.json").write_text(json.dumps({"failure": {"reason": reason}}))
            elif result is not None:
                (folder / "result.json").write_text(result)
            return subprocess.CompletedProcess(cmd, run, "Revenue Insights: clicked.", "")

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

    def runs(self):
        return [cmd for cmd in self.commands if "--check" not in cmd]

    def test_environment_absent_is_a_warning_that_names_the_command_and_changes_nothing(self):
        self.assertIsNone(self.run_task())
        self.assertEqual(self.runs(), [])
        self.assertIn("WARNING", self.logs)
        self.assertIn(utils.SETUP_COMMAND, self.logs)
        self.assertIn("cci task run enable_revenue_insights", self.logs)
        self.assertNotIn("Revenue Insights is on", self.logs)
        self.assertFalse((self.root / insights_task.DEFAULT_OUTPUT_DIR).exists())

    def test_package_or_browser_not_installed_is_a_warning_too(self):
        self.install()
        self.assertIsNone(self.run_task(check=3))
        self.assertEqual(self.runs(), [])
        self.assertIn("check says so", self.logs)
        self.assertIn(utils.SETUP_COMMAND, self.logs)

    def test_broken_environment_fails_and_names_the_repair_command(self):
        self.install()
        error = self.run_task(check=1)
        self.assertIsInstance(error, RuntimeError)
        self.assertIn(utils.SETUP_COMMAND, str(error))
        self.assertEqual(self.runs(), [])

    def test_runs_the_script_when_it_is_installed(self):
        self.install()
        self.assertIsNone(self.run_task())
        command, = self.runs()
        self.assertEqual(Path(command[1]), self.root / insights_task.SCRIPT)
        self.assertEqual(command[command.index("--org") + 1], "my-org")
        self.assertEqual(command[command.index("--scratch-org") + 1], "my-scratch")
        folder = Path(command[command.index("--outputdir") + 1])
        self.assertEqual(folder.parent, self.root / insights_task.DEFAULT_OUTPUT_DIR)
        self.assertTrue(folder.name.startswith("enable_revenue_insights_2"), folder.name)
        self.assertNotIn("WARNING", self.logs)
        self.assertIn("Revenue Insights is on", self.logs)
        self.assertIsNone(self.run_task(scratch=False))
        self.assertNotIn("--scratch-org", self.runs()[-1])

    def test_exit_0_without_a_result_that_shows_it_on_fails_the_step(self):
        self.install()
        off = json.dumps({"outcome": "passed", "controls": [{"name": "Revenue Insights", "after_reload": "off"}]})
        failed = json.dumps({"outcome": "failed", "controls": [{"name": "Revenue Insights", "after_reload": "on"}]})
        for result, words in ((None, "no result.json"), ("{not json", "could not be read"), ("[]", "passed outcome"),
                              (failed, "passed outcome"), (off, "on after a reload"),
                              (json.dumps({"outcome": "passed", "controls": 3}), "on after a reload"),
                              (json.dumps({"outcome": "passed", "controls": [{"name": "Other", "after_reload": "on"}]}),
                               "on after a reload")):
            error = self.run_task(result=result)
            self.assertIsInstance(error, RuntimeError, result)
            self.assertIn(words, str(error))
            self.assertNotIn("Revenue Insights is on", self.logs)
            seen = self.logs.splitlines() + [f"Error: {error}"]
            self.assertNotEqual(classify_signature(infer_failure_signature(seen)), "transient", result)

    def test_the_username_is_not_logged(self):
        self.install()
        self.assertIsNone(self.run_task(username="someone@example.com"))
        self.assertEqual(self.runs()[-1][self.runs()[-1].index("--org") + 1], "someone@example.com")
        self.assertNotIn("someone@example.com", self.logs)
        self.assertNotIn("my-scratch", self.logs)

    def test_the_username_is_not_logged_when_the_cci_name_is_the_username(self):
        self.install()
        self.assertIsNone(self.run_task(username="someone@example.com", name="someone@example.com"))
        self.assertEqual(self.runs()[-1][self.runs()[-1].index("--org") + 1], "someone@example.com")
        self.assertNotIn("someone@example.com", self.logs)
        self.assertIn("the target org", self.logs)

    def test_a_borrowed_environment_without_its_browser_is_told_where_to_run_the_fix(self):
        said = utils.Detail(f"no browser ({utils._BORROWED}, /main/.venv-ui)", borrowed=True)
        with mock.patch.object(insights_task, "check_setup_ui", return_value=(utils.MISSING, said)):
            self.assertIsNone(self.run_task())
        self.assertEqual(self.runs(), [])
        self.assertIn(f"in the main checkout: {utils.SETUP_COMMAND}", self.logs)

    def test_script_failure_fails_the_step_with_its_reason(self):
        self.install()
        error = self.run_task(run=1)
        self.assertIsInstance(error, RuntimeError)
        self.assertIn("Revenue Insights did not appear", str(error))
        self.assertIn("See result.json in", str(error))

    def test_harness_does_not_repeat_a_failed_step(self):
        self.install()
        for options in ({"run": 1}, {"run": 1, "reason": "Timeout 60000ms exceeded"}, {"check": 1}):
            error = self.run_task(**options)
            seen = self.logs.splitlines() + [f"Error: {error}"]
            self.assertNotEqual(classify_signature(infer_failure_signature(seen)), "transient", (options, error))

    def test_no_robot_suite(self):
        source = (REPO / "tasks" / "rlm_enable_revenue_insights.py").read_text(encoding="utf-8")
        self.assertNotIn("robot/rlm-base/tests/", source)
        self.assertNotIn("-m\", \"robot", source)


class BrowserPlaceTest(unittest.TestCase):
    """The browser is inside the environment: Playwright's per-user cache is neither filled nor used."""

    def places(self, ready=True, **env):
        """The browser folder that each program started from the environment is given. When the check says that
        there is no browser (not ``ready``), a forced install follows it."""
        seen = []

        def run(cmd, **kwargs):
            if "--version" not in cmd:
                kind = "check" if "--check" in cmd else "run" if "--org" in cmd else "force" if "--force" in cmd else cmd[2]
                seen.append((kind, (kwargs.get("env") or os.environ).get("PLAYWRIGHT_BROWSERS_PATH")))
            return subprocess.CompletedProcess(cmd, 0 if ready or "--check" not in cmd else 3, "ok", "")
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ), \
                mock.patch.object(utils, "main_checkout", return_value=None), \
                mock.patch.object(utils.subprocess, "run", side_effect=run):
            for name in ("CHROME_BINARY", utils.PYTHON_VARIABLE, "PLAYWRIGHT_BROWSERS_PATH"):
                os.environ.pop(name, None)
            os.environ.update(env)
            python = Path(root) / ".venv-ui" / "bin" / "python"
            python.parent.mkdir(parents=True)
            python.write_text("")
            utils.install_setup_ui(Path(root))
            utils.run_setup_ui(Path(root), Path("script.py"), "my-org", Path(root), logging.getLogger("setup-ui-test"))
        self.assertEqual([kind for kind, _ in seen], ["pip", "playwright", "check", *([] if ready else ["force"]), "run"])
        return {place for _, place in seen}

    def test_the_install_the_check_and_the_run_all_look_inside_the_environment(self):
        self.assertEqual(self.places(), {"0"})
        self.assertEqual(self.places(PLAYWRIGHT_BROWSERS_PATH=""), {"0"})  # Playwright reads empty as its cache
        self.assertEqual(self.places(ready=False), {"0"})

    def test_a_folder_that_the_caller_names_is_kept(self):
        self.assertEqual(self.places(PLAYWRIGHT_BROWSERS_PATH="/opt/browsers"), {"/opt/browsers"})
        self.assertEqual(self.places(ready=False, PLAYWRIGHT_BROWSERS_PATH="/opt/browsers"), {"/opt/browsers"})

    def test_a_browser_that_is_not_in_there_is_reported_as_such(self):
        started = mock.MagicMock()
        started.return_value.__enter__.return_value.chromium.launch.side_effect = RuntimeError(
            "BrowserType.launch: Executable doesn't exist at /x")
        for place, said in (("0", f"the browser for Playwright is not installed inside {sys.prefix}\n"),
                            ("/opt/browsers", "the browser for Playwright is not installed\n")):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": place}), \
                    mock.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"),
                                                  "playwright.sync_api": mock.Mock(sync_playwright=started)}), \
                    mock.patch.object(setup_page.metadata, "version", return_value=setup_page.pinned_version()), \
                    contextlib.redirect_stdout(out):
                os.environ.pop("CHROME_BINARY", None)
                self.assertEqual(setup_page.check_installed(), utils._NOT_INSTALLED)
            self.assertEqual(out.getvalue(), said)

    def test_the_script_started_by_hand_does_not_use_the_per_user_cache(self):
        # A stand-in for Playwright that looks for its browser where the real one does, and starts it.
        with tempfile.TemporaryDirectory() as tmp:
            home, packages = Path(tmp) / "home", Path(tmp) / "packages"
            package = packages / "playwright"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("")
            (package / "sync_api.py").write_text(
                "import contextlib, os, pathlib, subprocess, types\n"
                "@contextlib.contextmanager\n"
                "def sync_playwright():\n"
                "    place = os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or pathlib.Path.home() / 'cache'\n"
                "    place = pathlib.Path(__file__).parent if place == '0' else pathlib.Path(place)\n"
                "    def launch(**options):\n"
                "        if not (place / 'browser').exists():\n"
                "            raise RuntimeError(f\"Executable doesn't exist at {place}\")\n"
                "        subprocess.run([str(place / 'browser')], check=True)\n"
                "        return types.SimpleNamespace(version='2.0', close=lambda: None)\n"
                "    yield types.SimpleNamespace(chromium=types.SimpleNamespace(launch=launch))\n")
            info = packages / f"playwright-{setup_page.pinned_version()}.dist-info"
            info.mkdir()
            (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: playwright\nVersion: {setup_page.pinned_version()}\n")

            def browser(folder):
                folder.mkdir(exist_ok=True, parents=True)
                (folder / "browser").write_text('#!/bin/sh\necho x > "$0.started"\n')
                (folder / "browser").chmod(0o755)
                return folder / "browser.started"

            def check(**env):
                names = ("CHROME_BINARY", "PLAYWRIGHT_BROWSERS_PATH")
                base = {name: value for name, value in os.environ.items() if name not in names}
                return subprocess.run([sys.executable, str(REPO / utils._ANY_SCRIPT), "--check"], capture_output=True, text=True,
                                      timeout=60, env={**base, "HOME": str(home), "PYTHONPATH": str(packages), **env})
            cached = browser(home / "cache")
            for env in ({}, {"PLAYWRIGHT_BROWSERS_PATH": ""}):
                result = check(**env)
                self.assertEqual(result.returncode, utils._NOT_INSTALLED, result.stdout + result.stderr)
                self.assertIn("the browser for Playwright is not installed inside", result.stdout)
                self.assertFalse(cached.exists())
            named = browser(Path(tmp) / "named")  # a folder that the caller names is kept
            self.assertEqual(check(PLAYWRIGHT_BROWSERS_PATH=str(named.parent)).returncode, 0)
            self.assertTrue(named.exists())
            inside = browser(package)
            self.assertEqual(check().returncode, 0)
            self.assertTrue(inside.exists())
            self.assertFalse(cached.exists())


class LookupTest(unittest.TestCase):
    """Which environment a checkout uses, in real git checkouts. The interpreter is a stand-in."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        for name in [name for name in os.environ if name.startswith("GIT_DIR") or name.startswith("GIT_WORK")]:
            del os.environ[name]
        os.environ.pop(utils.PYTHON_VARIABLE, None)
        self.main, self.linked, self.clone = (self.tmp / name for name in ("main", "linked", "clone"))
        self.git("init", "-q", self.main)
        self.git("-C", self.main, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                 "commit", "-q", "--allow-empty", "-m", "x")
        self.git("-C", self.main, "worktree", "add", "-q", self.linked)
        self.git("clone", "-q", self.main, self.clone)

    def git(self, *args):
        subprocess.run(["git", *map(str, args)], check=True, capture_output=True, timeout=60)

    def install(self, checkout, body="echo ok"):
        python = checkout / ".venv-ui" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text(f"#!/bin/sh\n{body}\n")
        python.chmod(0o755)
        return python

    def test_a_linked_worktree_without_one_uses_the_main_checkouts(self):
        python = self.install(self.main)
        self.assertEqual(utils.setup_ui_python(self.linked), python)
        self.assertEqual(utils.check_setup_ui(self.linked),
                         (utils.READY, f"ok ({utils._BORROWED}, {self.main}/.venv-ui)"))
        self.assertEqual(utils.check_setup_ui(self.main), (utils.READY, "ok"))  # its own, so nothing to add

    def test_a_linked_worktree_with_its_own_uses_its_own(self):
        self.install(self.main)
        self.assertEqual(utils.setup_ui_python(self.linked).parents[2], self.main)
        own = self.install(self.linked)
        self.assertEqual(utils.setup_ui_python(self.linked), own)
        own.unlink()  # its own, damaged: that is the one to repair
        self.assertEqual(utils.setup_ui_python(self.linked), own)

    def test_a_link_to_the_main_checkouts_is_borrowed_and_never_installed_into(self):
        self.install(self.main, "echo old pin; exit 3")
        link = self.linked / ".venv-ui"
        link.symlink_to(self.main / ".venv-ui")
        state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual((state, detail), (utils.MISSING, f"old pin ({utils._BORROWED}, {self.main}/.venv-ui)"))
        self.assertTrue(utils.is_borrowed(detail))
        with mock.patch.object(utils, "_run_install") as install, self.assertRaisesRegex(RuntimeError, "Remove the link"):
            utils.install_setup_ui(self.linked)
        install.assert_not_called()
        self.assertTrue(link.is_symlink())
        # The checkout itself reached through a link: its environment is still its own.
        (self.tmp / "alias").symlink_to(self.main)
        self.assertEqual(utils.check_setup_ui(self.tmp / "alias"), (utils.MISSING, "old pin"))

    def test_a_link_to_a_working_one_says_whose_it_is(self):
        self.install(self.main)
        (self.linked / ".venv-ui").symlink_to(self.main / ".venv-ui")
        state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual((state, detail), (utils.READY, f"ok ({utils._BORROWED}, {self.main}/.venv-ui)"))

    def test_a_link_to_nothing_is_not_installed_into_either(self):
        link = self.linked / ".venv-ui"
        link.symlink_to(self.tmp / "removed")
        for start_over in (False, True):
            with mock.patch.object(utils, "_run_install") as install, self.assertRaisesRegex(RuntimeError, "Remove the link"):
                utils.install_setup_ui(self.linked, start_over=start_over)
            install.assert_not_called()
        self.assertEqual(os.readlink(link), str(self.tmp / "removed"))
        self.assertFalse((self.tmp / "removed").exists())

    def test_a_link_to_another_folder_is_named_as_that_and_not_as_the_main_checkouts(self):
        self.install(self.tmp / "elsewhere", "echo old pin; exit 3")
        self.install(self.main)
        target = self.tmp / "elsewhere" / ".venv-ui"
        for checkout in (self.linked, self.clone):
            shutil.rmtree(checkout / ".venv-ui", ignore_errors=True)
            (checkout / ".venv-ui").symlink_to(target)
            state, detail = utils.check_setup_ui(checkout)
            self.assertEqual((state, detail), (utils.MISSING, f"old pin (.venv-ui is a link to another folder, {target})"))
            self.assertFalse(utils.is_borrowed(detail))
            with mock.patch.object(utils, "_run_install") as install, self.assertRaisesRegex(RuntimeError, "Remove the link"):
                utils.install_setup_ui(checkout)
            install.assert_not_called()
            self.assertEqual(os.readlink(checkout / ".venv-ui"), str(target))

    def test_the_main_checkouts_own_link_to_another_folder_is_named_as_that(self):
        self.install(self.tmp / "elsewhere")
        (self.main / ".venv-ui").symlink_to(self.tmp / "elsewhere" / ".venv-ui")
        said = (utils.READY, f"ok (.venv-ui is a link to another folder, {self.tmp}/elsewhere/.venv-ui)")
        self.assertEqual(utils.check_setup_ui(self.main), said)
        # For a linked worktree that is the main checkout's environment, reached either way.
        borrowed = (utils.READY, f"ok ({utils._BORROWED}, {self.tmp}/elsewhere/.venv-ui)")
        self.assertEqual(utils.check_setup_ui(self.linked), borrowed)
        (self.linked / ".venv-ui").symlink_to(self.main / ".venv-ui")
        self.assertEqual(utils.check_setup_ui(self.linked), borrowed)

    def test_what_to_do_about_a_link_to_another_folder_is_to_remove_it(self):
        self.install(self.tmp / "elsewhere", "echo no; exit 3")
        (self.main / ".venv-ui").symlink_to(self.tmp / "elsewhere" / ".venv-ui")
        state, detail = utils.check_setup_ui(self.main)
        for how in (utils.how_to_set_up(state, detail), utils.how_to_set_up(utils.BROKEN, detail)):
            self.assertIn("Remove the link .venv-ui at the root of this checkout", how)
            self.assertIn("python3 -m tasks.setup_ui_utils", how)
            self.assertNotIn(utils.SETUP_COMMAND, how)
        wrong = utils.how_to_set_up(utils.BROKEN, utils.Detail(detail, link=True, wrong_browser=True))
        self.assertNotIn(utils.SETUP_COMMAND, wrong)

    def assert_says_to_remove_the_link(self, state, detail):
        how = utils.how_to_set_up(state, detail)
        self.assertIn("Remove the link .venv-ui at the root of this checkout", how)
        self.assertNotIn(utils.SETUP_COMMAND, how)

    def test_a_link_to_a_folder_with_no_interpreter_is_reported_as_that(self):
        self.install(self.main)
        empty = self.tmp / "empty"
        empty.mkdir()
        for checkout in (self.linked, self.clone):
            (checkout / ".venv-ui").symlink_to(empty)
            state, detail = utils.check_setup_ui(checkout)
            self.assertEqual((state, detail), (utils.MISSING, f".venv-ui is a link to {empty}, with no interpreter in it"))
            self.assertFalse(utils.is_borrowed(detail))
            self.assert_says_to_remove_the_link(state, detail)

    def test_a_link_that_leads_nowhere_is_reported_as_that(self):
        link = self.clone / ".venv-ui"
        for target in (self.tmp / "removed", link):  # dangling, and a link to itself
            if link.is_symlink():
                link.unlink()
            link.symlink_to(target)
            state, detail = utils.check_setup_ui(self.clone)
            self.assertEqual((state, detail), (utils.MISSING, ".venv-ui is a link that leads nowhere"))
            self.assert_says_to_remove_the_link(state, detail)

    def test_behind_a_link_that_leads_nowhere_the_main_checkouts_is_used_and_named(self):
        self.install(self.main, "echo no; exit 3")
        (self.linked / ".venv-ui").symlink_to(self.tmp / "removed")
        state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual((state, detail), (utils.MISSING, f"no ({utils._BORROWED}, {self.main}/.venv-ui)"))
        self.assertIn("at its root: remove the link .venv-ui, then run python3", utils.how_to_set_up(state, detail))

    def test_a_worktrees_own_environment_is_offered_after_removing_its_link(self):
        self.install(self.main, "echo no; exit 3")
        _, without = utils.check_setup_ui(self.linked)
        self.assertNotIn("remove the link", utils.how_to_set_up(utils.MISSING, without))
        (self.linked / ".venv-ui").symlink_to(self.main / ".venv-ui")
        state, detail = utils.check_setup_ui(self.linked)
        how = utils.how_to_set_up(state, detail)
        self.assertIn(f"in the main checkout: {utils.SETUP_COMMAND}", how)
        self.assertIn("at its root: remove the link .venv-ui, then run python3", how)

    def test_the_main_checkouts_is_still_borrowed_when_git_stops_answering(self):
        self.install(self.main)
        with mock.patch.object(utils, "environment_checkout", side_effect=[self.main, None, None]):
            state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual((state, detail), (utils.READY, f"ok ({utils._BORROWED}, {self.main}/.venv-ui)"))

    def test_an_error_text_does_not_decide_the_advice(self):
        self.install(self.clone, f"echo '{utils._LINKED}'; exit 1")
        state, detail = utils.check_setup_ui(self.clone)
        self.assertEqual(utils.how_to_set_up(state, detail), f"Repair it with: {utils.SETUP_COMMAND}")

    def test_the_variable_comes_before_both(self):
        self.install(self.main)
        with mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: "/not/there"}):
            self.assertEqual(utils.setup_ui_python(self.linked), Path("/not/there"))
            self.install(self.linked)
            self.assertEqual(utils.setup_ui_python(self.linked), Path("/not/there"))
            state, detail = utils.check_setup_ui(self.linked)  # and a wrong one is not passed over
        self.assertEqual((state, detail), (utils.MISSING, f"{utils.PYTHON_VARIABLE} (/not/there) does not exist"))

    def test_a_variable_that_names_a_usable_one_comes_before_the_main_checkouts(self):
        self.install(self.main, "echo main")
        named = self.install(self.tmp / "named", "echo named")
        with mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: str(named)}):
            for checkout in (self.linked, self.main):
                self.assertEqual(utils.setup_ui_python(checkout), named)
                self.assertEqual(utils.check_setup_ui(checkout), (utils.READY, "named"))
            self.install(self.linked, "echo own")  # and before the linked worktree's own
            self.assertEqual(utils.setup_ui_python(self.linked), named)
            self.assertEqual(utils.check_setup_ui(self.linked), (utils.READY, "named"))

    def test_an_independent_clone_has_only_its_own(self):
        self.install(self.main)
        self.assertEqual(utils.setup_ui_python(self.clone), self.clone / ".venv-ui" / "bin" / "python")
        self.assertEqual(utils.check_setup_ui(self.clone), (utils.MISSING, ".venv-ui does not exist"))

    def test_git_data_kept_elsewhere_makes_no_main_checkout_of_its_folder(self):
        separate = self.tmp / "separate"
        (self.tmp / "metadata").mkdir()
        self.git("clone", "-q", "--separate-git-dir", self.tmp / "metadata" / "store", self.main, separate)
        self.git("-C", separate, "worktree", "add", "-q", self.tmp / "separate-linked")
        self.install(self.tmp / "metadata")  # beside the data: not an environment of any checkout
        for checkout in (separate, self.tmp / "separate-linked"):
            self.assertEqual(utils.setup_ui_python(checkout), checkout / ".venv-ui" / "bin" / "python")
            self.assertEqual(utils.check_setup_ui(checkout), (utils.MISSING, ".venv-ui does not exist"))
            self.assertEqual(utils.environment_checkout(checkout), checkout)
        for checkout in (self.main, self.linked):
            self.assertEqual(utils.environment_checkout(checkout), self.main)

    def test_when_git_does_not_answer_no_checkout_is_named(self):
        for how in ({"return_value": subprocess.CompletedProcess([], 1, "", "")},
                    {"side_effect": subprocess.TimeoutExpired("git", 10)}, {"side_effect": FileNotFoundError("git")}):
            said = io.StringIO()
            with mock.patch.object(utils.subprocess, "run", **how), contextlib.redirect_stdout(said), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(utils.main(["--where"]), 1)
            self.assertEqual(said.getvalue(), "")

    def test_a_main_checkout_that_cannot_be_used_from_here_is_passed_over(self):
        own = self.linked / ".venv-ui" / "bin" / "python"
        self.assertEqual(utils.setup_ui_python(self.linked), own)  # it has none
        self.install(self.main).chmod(0o644)
        self.assertEqual(utils.setup_ui_python(self.linked), own)
        self.assertEqual(utils.check_setup_ui(self.linked), (utils.MISSING, ".venv-ui does not exist"))

    def test_the_main_checkouts_environment_with_another_pin_is_reported(self):
        # The real script with a stand-in package: the pin that counts is this checkout's.
        shutil.copytree(REPO / "scripts" / "setup_ui", self.linked / "scripts" / "setup_ui")
        for helper in (REPO / "scripts").glob("*.py"):
            shutil.copy(helper, self.linked / "scripts")
        package = self.tmp / "packages" / "playwright-0.0.1.dist-info"
        package.mkdir(parents=True)
        (package / "METADATA").write_text("Metadata-Version: 2.1\nName: playwright\nVersion: 0.0.1\n")
        (package.parent / "playwright").mkdir()
        (package.parent / "playwright" / "__init__.py").write_text("")
        (package.parent / "playwright" / "sync_api.py").write_text("sync_playwright = None\n")
        self.install(self.main, f'PYTHONPATH="{package.parent}" exec "{sys.executable}" -S "$@"')
        state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual(state, utils.MISSING, detail)
        self.assertIn("0.0.1", detail)
        self.assertIn(setup_page.pinned_version(), detail)
        self.assertIn(f"{self.main}/.venv-ui", detail)

    def test_an_environment_of_the_main_checkout_that_hangs_is_still_named_as_its(self):
        self.install(self.main)
        run = subprocess.run

        def slow(cmd, **kwargs):
            if "--check" in cmd:
                raise subprocess.TimeoutExpired(cmd, 1)
            return run(cmd, **kwargs)
        with mock.patch.object(utils.subprocess, "run", slow):
            state, detail = utils.check_setup_ui(self.linked)
        self.assertEqual(state, utils.BROKEN)
        self.assertTrue(utils.is_borrowed(detail), detail)


class ValidateSetupTest(unittest.TestCase):
    def check(self, states, auto_fix=False, env=None, install=None, required=True):
        task = object.__new__(validate.ValidateSetup)
        task.logger = logging.getLogger("setup-ui-test")
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with mock.patch.object(validate, "check_setup_ui", side_effect=states), \
                mock.patch.object(validate, "install_setup_ui", side_effect=install) as self.installer, \
                mock.patch.dict(os.environ, env or {}):
            for name in {utils.PYTHON_VARIABLE, "CHROME_BINARY"} - set(env or {}):
                os.environ.pop(name, None)
            return task._check_setup_ui(auto_fix, required)

    def test_missing_or_broken_fails_when_required_and_warns_when_not(self):
        for state in (utils.MISSING, utils.BROKEN):
            for required, status in ((True, validate.FAIL), (False, validate.WARN)):
                with self.subTest(state=state, required=required):
                    result = self.check([(state, "gone")], required=required)
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["detail"], f"gone\n  {utils.how_to_set_up(state, 'gone')}")
                    self.assertIn(utils.SETUP_COMMAND, result["detail"])
                    self.installer.assert_not_called()

    def test_ready_passes(self):
        for required in (True, False):
            self.assertEqual(self.check([(utils.READY, "ok")], required=required)["status"], validate.PASS)

    def test_the_task_requires_it_unless_told_not_to(self):
        for options, required in (({}, True), ({"require_ui": "true"}, True), ({"require_ui": "false"}, False),
                                  ({"require_ui": False}, False)):
            with self.subTest(options), mock.patch.object(utils.subprocess, "run", side_effect=OSError("not in a test")):
                task = object.__new__(validate.ValidateSetup)
                task.logger, task.options = logging.getLogger("setup-ui-test"), options
                seen = []
                passed = {"label": "x", "status": validate.PASS, "detail": ""}
                checks = {name: mock.Mock(return_value=passed) for name in dir(validate.ValidateSetup) if name.startswith("_check_")}
                checks["_check_setup_ui"] = lambda *args: seen.append(args) or passed
                with mock.patch.multiple(task, **checks, _log_summary=mock.Mock()):
                    task._run_task()
                self.assertEqual(seen, [(False, required)])
        self.assertIn("require_ui", validate.ValidateSetup.task_options)

    def test_a_missing_environment_fails_the_task_only_when_required(self):
        """The whole task, where every other check passes. That it raises is the default of fail_on_error."""
        passed = {"label": "x", "status": validate.PASS, "detail": ""}
        others = {name: mock.Mock(return_value=passed) for name in dir(validate.ValidateSetup)
                  if name.startswith("_check_") and name != "_check_setup_ui"}
        for options, raises in (({"require_ui": True}, True), ({"require_ui": False}, False),
                                ({"require_ui": True, "fail_on_error": False}, False)):
            task = object.__new__(validate.ValidateSetup)
            task.logger, task.options = mock.Mock(), options
            with self.subTest(options), mock.patch.multiple(task, **others), \
                    mock.patch.object(validate, "check_setup_ui", return_value=(utils.MISSING, "gone")), \
                    mock.patch.object(validate, "install_setup_ui") as installer:
                if raises:
                    with self.assertRaisesRegex(validate.TaskOptionsError, r"Playwright \(\.venv-ui\)"):
                        task._run_task()
                else:
                    task._run_task()
                installer.assert_not_called()

    def test_auto_fix_installs_and_checks_again(self):
        self.assertEqual(self.check([(utils.MISSING, "gone"), (utils.READY, "ok")], True)["status"], validate.FIXED)
        self.installer.assert_called_once_with(REPO, start_over=False)
        # What is there but does not work is not kept.
        self.assertEqual(self.check([(utils.BROKEN, "no"), (utils.READY, "ok")], True)["status"], validate.FIXED)
        self.installer.assert_called_once_with(REPO, start_over=True)
        # Asked for and not delivered is a failure, required or not. Required, it names the command.
        for required in (True, False):
            for state, said, install in ((utils.BROKEN, "set up, but no", None),
                                         (utils.MISSING, "could not be set up: no network", RuntimeError("no network"))):
                with self.subTest(required=required, said=said):
                    failed = self.check([(utils.MISSING, "gone"), (utils.BROKEN, "no")], True, install=install, required=required)
                    self.assertEqual(failed["status"], validate.FAIL)
                    self.assertEqual(failed["detail"], said + (f"\n  {utils.how_to_set_up(state)}" if required else ""))

    def test_a_wrong_chrome_binary_does_not_cost_a_working_environment(self):
        wrong = utils.Detail("no start", wrong_browser=True)
        self.check([(utils.BROKEN, wrong)] * 2, True, env={"CHROME_BINARY": "/x"})
        self.installer.assert_called_once_with(REPO, start_over=False)
        self.check([(utils.BROKEN, "FileNotFoundError: playwright/driver/node")] * 2, True, env={"CHROME_BINARY": "/x"})
        self.installer.assert_called_once_with(REPO, start_over=True)
        said = self.check([(utils.BROKEN, wrong)], env={"CHROME_BINARY": "/x"})
        self.assertIn("Set CHROME_BINARY", said["detail"])

    def test_the_check_says_by_its_exit_code_that_the_named_browser_did_not_start(self):
        failed = setup_page.StepFailed("the browser did not start", "why")
        for named, code in (("/x", utils._WRONG_BROWSER), ("", 1)):
            with mock.patch.object(setup_page, "open_browser", side_effect=failed), mock.patch.dict(os.environ, {"CHROME_BINARY": named}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(setup_page.check_installed(), code)
        for code, wrong in ((utils._WRONG_BROWSER, True), (1, False)):
            answer = subprocess.CompletedProcess([], code, "said", "")
            with mock.patch.object(utils.subprocess, "run", return_value=answer), \
                    mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: sys.executable}):
                state, detail = utils.check_setup_ui(REPO)
            self.assertEqual((state, utils.wrong_browser(detail)), (utils.BROKEN, wrong))

    def test_a_folder_name_does_not_make_it_a_wrong_browser(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "named by CHROME_BINARY"
            target.mkdir()
            (Path(root) / ".venv-ui").symlink_to(target)
            with mock.patch.dict(os.environ, {"CHROME_BINARY": ""}):
                os.environ.pop(utils.PYTHON_VARIABLE, None)
                state, detail = utils.check_setup_ui(Path(root))
                how = utils.how_to_set_up(state, detail)
        self.assertIn("Remove the link", how)
        self.assertNotIn("CHROME_BINARY to a browser", how)

    def test_the_main_checkouts_environment_is_left_alone_and_named(self):
        said = utils.Detail(f"no browser ({utils._BORROWED}, /main/.venv-ui)", borrowed=True)
        for state in (utils.MISSING, utils.BROKEN):
            for auto_fix, required, status in ((True, True, validate.FAIL), (False, True, validate.FAIL),
                                               (True, False, validate.FAIL), (False, False, validate.WARN)):
                result = self.check([(state, said)], auto_fix, required=required)
                self.assertEqual(result["status"], status)
                self.assertIn("/main/.venv-ui", result["detail"])
                self.assertIn(f"in the main checkout: {utils.SETUP_COMMAND}", result["detail"])
                self.installer.assert_not_called()
        # In use and working: passes, says whose it is, and is not installed over either.
        for auto_fix in (True, False):
            result = self.check([(utils.READY, said)], auto_fix)
            self.assertEqual(result["status"], validate.PASS)
            self.assertIn("/main/.venv-ui", result["detail"])
            self.installer.assert_not_called()

    def test_someone_elses_environment_is_left_alone(self):
        result = self.check([(utils.MISSING, "gone")], True, env={utils.PYTHON_VARIABLE: "/x"})
        self.assertEqual(result["status"], validate.FAIL)
        self.installer.assert_not_called()
        for required, status in ((True, validate.FAIL), (False, validate.WARN)):
            self.assertEqual(self.check([(utils.MISSING, "gone")], env={utils.PYTHON_VARIABLE: "/x"},
                                        required=required)["status"], status)

    def test_a_variable_with_a_short_value_that_is_not_there_is_missing(self):
        # No folder two levels up: that must not matter, because no environment is looked for there.
        for value in ("missing-python", "/not-a-python"):
            said = f"{utils.PYTHON_VARIABLE} ({value}) does not exist"
            with mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: value}):
                self.assertEqual(utils.check_setup_ui(REPO), (utils.MISSING, said))
            for auto_fix, status in ((False, validate.WARN), (True, validate.FAIL)):
                result = self.check(utils.check_setup_ui, auto_fix, env={utils.PYTHON_VARIABLE: value}, required=False)
                self.assertEqual(result["status"], status)
                self.assertIn(said, result["detail"])
                self.installer.assert_not_called()

    def test_the_harness_preflight_does_not_require_it_while_the_robot_fallback_is_there(self):
        # The flow step is in tests/cci_tasks/test_enable_revenue_insights.py, which can read YAML. When the Document
        # Builder task loses its Robot suite, both calls lose the option and both tests go.
        self.assertTrue((REPO / wrapper.ROBOT_SUITE).is_file(), "no Robot fallback: a build can require Playwright now")
        preflight = (REPO / "scripts/build_harness/harness/scenario_runner.py").read_text(encoding="utf-8")
        self.assertEqual(preflight.count('"validate_setup", "-o", "require_ui", "false"]'), 1)

    def test_a_crash_of_the_check_names_the_error(self):
        crash = subprocess.CompletedProcess([], 1, "", "Traceback (most recent call last):\n  File x\nOSError: disk\n")
        with mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: sys.executable}), \
                mock.patch.object(utils.subprocess, "run", return_value=crash):
            self.assertEqual(utils.check_setup_ui(REPO), (utils.BROKEN, "OSError: disk"))

    def test_install_commands(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ), \
                mock.patch.object(utils, "check_setup_ui", return_value=(utils.READY, "")), \
                mock.patch.object(utils.subprocess, "run", return_value=done) as run:
            os.environ.pop("CHROME_BINARY", None)
            utils.install_setup_ui(Path(root))
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual([cmd[1:4] for cmd in commands], [
                ["-m", "venv", "--clear"], ["-m", "pip", "install"], ["-m", "playwright", "install"]])
            self.assertNotIn("--force", commands[2])
            self.assertNotIn("pipx", [word for cmd in commands for word in cmd])  # never CumulusCI's environment
            python = Path(root) / ".venv-ui" / "bin" / "python"
            python.parent.mkdir(parents=True)
            python.write_text("")
            run.reset_mock()
            os.environ["CHROME_BINARY"] = "/chrome"  # the browser is supplied, so none is downloaded
            utils.install_setup_ui(Path(root))
            self.assertEqual([call.args[0][2:4] for call in run.call_args_list], [["pip", "--version"], ["pip", "install"]])

    def test_the_forced_install_is_the_same_command_with_force(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ), \
                mock.patch.object(utils, "check_setup_ui", return_value=(utils.MISSING, "")), \
                mock.patch.object(utils.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            os.environ.pop("CHROME_BINARY", None)
            utils.install_setup_ui(Path(root))
            first = [str(Path(root) / ".venv-ui" / "bin" / "python"), "-m", "playwright", "install", "--only-shell", "chromium"]
            self.assertEqual([call.args[0] for call in run.call_args_list][2:], [first, first + ["--force"]])

    def repair(self, fails=None, states=(utils.READY,), start_over=True, there="all", left_over=False, how=None):
        """Install where ``there`` says what is there. Returns the commands, whose Python is left, and the error."""
        commands = []

        def run(cmd, **kwargs):
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, int(there == "no pip"), "", "")
            commands.append(" ".join(cmd[2:4] + [word for word in cmd if word == "--force"]))
            if cmd[2] == "venv":
                (venv / "bin").mkdir(parents=True)
                (venv / "bin" / "python").write_text("new")
            if fails and fails in commands[-1]:
                if how:
                    raise how
                return subprocess.CompletedProcess(cmd, 1, "", "the reason")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ), \
                mock.patch.object(utils.subprocess, "run", side_effect=run), \
                mock.patch.object(utils, "check_setup_ui", side_effect=[(state, "") for state in states]):
            os.environ.pop("CHROME_BINARY", None)
            venv = Path(root) / ".venv-ui"
            if there:
                (venv / "bin").mkdir(parents=True)
                (venv / "mark").write_text("")
                if there == "dangling link":
                    (venv / "bin" / "python").symlink_to(Path(root) / "removed")
                else:
                    (venv / "bin" / "python").write_text("old")
            if left_over:  # by a run that was killed
                (Path(root) / ".venv-ui.old" / "bin").mkdir(parents=True)
            error = None
            try:
                utils.install_setup_ui(Path(root), start_over=start_over)
            except BaseException as exc:
                error = exc
            self.assertFalse((Path(root) / ".venv-ui.old").exists())
            python = None if not venv.exists() else "old" if (venv / "mark").exists() else "new"
            return commands, python, error

    def test_a_repair_starts_over_and_replaces_the_browser_only_if_it_still_does_not_start(self):
        # A forced install whose download fails has already deleted the browser that was there.
        rebuilt = ["venv --clear", "pip install", "playwright install"]
        self.assertEqual(self.repair(), (rebuilt, "new", None))
        self.assertEqual(self.repair(left_over=True), (rebuilt, "new", None))
        for state in (utils.BROKEN, utils.MISSING):
            self.assertEqual(self.repair(states=[state]), (rebuilt + ["playwright install --force"], "new", None))
        self.assertEqual(self.repair(start_over=False), (rebuilt[1:], "old", None))
        # Playwright's mark is there and its browser is not: only a forced install brings it back.
        self.assertEqual(self.repair(start_over=False, states=[utils.MISSING]),
                         (rebuilt[1:] + ["playwright install --force"], "old", None))
        # Nothing there that can be completed. The state of all three is MISSING, so nobody asks to start over.
        for there in (None, "dangling link", "no pip"):
            self.assertEqual(self.repair(start_over=False, there=there), (rebuilt, "new", None))

    def test_a_repair_that_fails_keeps_the_environment_that_was_there(self):
        for step in ("venv", "pip", "playwright", "--force"):
            for how in (None, KeyboardInterrupt(), subprocess.TimeoutExpired("", 900)):  # None: it says why, and exits 1
                with self.subTest(step, how=how):
                    _, python, error = self.repair(fails=step, states=[utils.BROKEN], how=how)
                    self.assertEqual(python, "old")
                    self.assertIn("the reason", str(error)) if how is None else self.assertIs(error, how)
        self.assertEqual(self.repair(fails="pip", start_over=False, there="dangling link")[1], "old")
        for step in ("pip", "playwright"):  # one that is being completed is not removed either
            self.assertEqual(self.repair(fails=step, start_over=False)[1], "old")

    def test_the_direct_command_does_nothing_when_another_interpreter_is_named(self):
        said = io.StringIO()
        with tempfile.TemporaryDirectory() as root, mock.patch.object(utils.subprocess, "run") as run, \
                mock.patch.dict(os.environ, {utils.PYTHON_VARIABLE: sys.executable}), contextlib.redirect_stdout(said):
            self.assertEqual(utils.main([root]), 1)
            self.assertEqual(list(Path(root).iterdir()), [])
        run.assert_not_called()
        self.assertIn(f"{utils.PYTHON_VARIABLE} is set, so nothing was installed. Unset it", said.getvalue())
        self.assertEqual(len(said.getvalue().splitlines()), 1)

    def direct(self, root, state=utils.BROKEN, fails=False):
        """The direct command with its programs faked, and a final check that says ``state``. Its output."""
        venv = Path(root) / ".venv-ui"

        def run(cmd, **kwargs):
            if cmd[2] == "venv":
                (venv / "bin").mkdir(parents=True)
                (venv / "bin" / "python").write_text("new")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        said = io.StringIO()
        with mock.patch.dict(os.environ, {"CHROME_BINARY": "/chrome"}), mock.patch.object(utils.subprocess, "run", run), \
                mock.patch.object(utils, "check_setup_ui", return_value=(state, "no")), contextlib.redirect_stdout(said):
            os.environ.pop(utils.PYTHON_VARIABLE, None)
            self.assertEqual(utils.main([str(root)]), 0 if state == utils.READY and not fails else 1)
        self.assertEqual(len(said.getvalue().splitlines()), 1)
        return said.getvalue()

    def test_one_that_does_not_work_stays_and_the_message_says_what_to_do(self):
        steps = {utils.BROKEN: "the Document Builder and Revenue Insights steps stop and say how to repair it", utils.MISSING: "the Document Builder step runs its Robot suite and the Revenue Insights step changes nothing, each with a warning"}
        for there in (False, True):
            for state, step in steps.items():
                with self.subTest(state, there=there), tempfile.TemporaryDirectory() as folder:
                    root = Path(folder) / "a  checkout"  # two spaces: the commands have to keep them
                    venv = root / ".venv-ui"
                    files = {"bin/python": "new"}
                    if there:
                        files = {"bin/python": "old", "mark": "mine"}
                        (venv / "bin").mkdir(parents=True)
                        for name, text in files.items():
                            (venv / name).write_text(text)
                    self.assertEqual(self.direct(root, state), (
                        f"no. {venv} stays there; with it, {step}. "
                        f"To repair it, in {REPO}: python3 -m tasks.setup_ui_utils '{root}'. To remove it: rm -rf '{venv}'\n"))
                    self.assertEqual({str(path.relative_to(venv)): path.read_text() for path in venv.rglob("*") if path.is_file()},
                                     files)

    def test_the_direct_command_says_only_what_is_ready_when_it_is(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.direct(root, utils.READY), "no\n")
            self.assertTrue((Path(root) / ".venv-ui").exists())

    def test_the_old_one_of_a_stopped_repair_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as root:
            venv, old = Path(root) / ".venv-ui", Path(root) / ".venv-ui.old"
            old.mkdir()
            (old / "mark").write_text("the only one")
            for state in (utils.READY, utils.BROKEN):
                said = self.direct(root, state, fails=True)
                self.assertIn(f"{old} is there without a {venv}", said)
                self.assertIn("Rename it back to .venv-ui, or remove it", said)
                self.assertFalse(os.path.lexists(venv))
                self.assertEqual((old / "mark").read_text(), "the only one")

    def test_a_first_install_that_fails_leaves_nothing(self):
        for step in ("venv", "pip", "playwright"):
            with self.subTest(step):
                _, python, error = self.repair(fails=step, start_over=False, there=None)
                self.assertIsNone(python)
                self.assertIn("the reason", str(error))


if __name__ == "__main__":
    unittest.main()
