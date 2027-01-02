#!/usr/bin/env python3
"""Robot results must never contain a Salesforce session URL.

``sf org open --url-only`` prints ``https://<host>/secur/frontdoor.jsp?sid=...&otp=...``, a live
login. The setup suites used to pass it through Robot variables, so ``Go To ${target}`` and the
keyword return value wrote it into output.xml and log.html. ``SessionUrlGuard.py`` now keeps it in
Python. These cases run the real ``SetupToggles.robot`` / ``E2ECommon.robot`` navigation keywords in
a real Robot process, against a fake ``sf`` on PATH that prints a sentinel frontdoor URL and a stub
SeleniumLibrary that records what the browser would have loaded, then scan every result file
(including log.html's compressed strings) for the sentinel and the frontdoor pattern. No org,
browser or network is used.

The stub reproduces the real leak sources (selenium's remote_connection DEBUG request/response
lines and SeleniumLibrary's "Opening url" INFO line). Mutation tests copy the robot tree, switch the
protection off in the copy and require the scanner to find the leak, so a green run cannot mean
"nothing was ever emitted".

Run:  python tests/robot_resources/test_robot_session_url_logging.py     (needs robotframework and requests)
"""
import ast
import base64
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
import warnings
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scanner = _load("check_robot_session_urls", REPO / "scripts" / "ai" / "check_robot_session_urls.py")
# The redaction and the sf call are in the module SessionUrlGuard.py shares with the Playwright and
# Selenium helpers; the Robot runs below exercise the library itself.
guard = _load("session_url_under_test", REPO / "scripts" / "session_url.py")

SID = "00DSENTINELORGID0001!SENTINEL-SESSION-ID"
OTP = "SENTINELONETIMEPASSWORD"
FRONTDOOR = f"https://example.my.salesforce.com/secur/frontdoor.jsp?sid={SID}&otp={OTP}&retURL=%2Flightning%2Fsetup"

FAKE_SF = f"""#!/bin/sh
if [ "$FAKE_SF_FAIL" = "1" ]; then
  echo '{{"name":"Error","message":"sf failed near {FRONTDOOR}","exitCode":1,"status":1}}' >&2
  exit 1
fi
echo '{{"status":0,"result":{{"url":"{FRONTDOOR}"}}}}'
"""

# Stands for CumulusCI: notes each call. The stub's password page is gone after one.
FAKE_CCI = """#!/bin/sh
echo "$*" >> "$FAKE_CCI_LOG"
if [ -n "$FAKE_CCI_FAILS" ]; then echo "Error: refused here" >&2; exit 1; fi
"""

# Stand-ins for the two libraries the resources import; the real ones need a browser.
STUB_SELENIUM_LIBRARY = '''
import logging
import os

from robot.api import logger


def _emit(kind):
    # Proof the stub emitted a leak source, whatever Robot then did with it.
    with open(os.environ["STUB_EMIT_LOG"], "a") as f:
        f.write(kind + "\\n")


class _Driver:
    navigations = 0

    @property
    def current_url(self):
        url = os.environ.get("STUB_CURRENT_URL", "https://example.my.salesforce.com/lightning/page")
        logging.getLogger("selenium.webdriver.remote.remote_connection").debug(
            "Remote response: status=200 | data={\\"value\\":\\"%s\\"} | headers={}", url)
        _emit("response")
        return url

    def get(self, url):
        self.navigations += 1
        with open(os.environ["STUB_NAV_LOG"], "a") as f:
            f.write(url + "\\n")
        logging.getLogger("selenium.webdriver.remote.remote_connection").debug(
            "POST http://127.0.0.1:1/session/abc/url {\\"url\\": \\"%s\\"}", url)
        _emit("request")
        if os.environ.get("STUB_NAV_FAIL") == "1":
            raise RuntimeError("navigation to " + url + " failed")


class SeleniumLibrary:
    def __init__(self, *args, **kwargs):
        self.driver = _Driver()

    def go_to(self, url):
        logger.info("Opening url '%s'" % url)  # what the real SeleniumLibrary logs
        _emit("opening")
        self.driver.get(url)

    def get_title(self):
        page = os.environ.get("STUB_CHANGE_PW")
        if page == "stays" or page == "once" and not os.path.exists(os.environ["FAKE_CCI_LOG"]):
            return "Change Your Password | Salesforce"
        # STUB_LOGIN_ONCE: every other navigation lands on a login page, so each open is retried once.
        if os.environ.get("STUB_LOGIN_ONCE") == "1" and self.driver.navigations % 2 == 1:
            return "Login | Salesforce"
        return os.environ.get("STUB_TITLE", "Setup Home")

    def wait_until_page_contains_element(self, locator, timeout=None):
        pass

    def execute_javascript(self, *code):
        return True  # Open Setup Page's settle check: document complete and Aura ready

    def capture_page_screenshot(self, filename=None):
        pass
'''
STUB_SELENIUM = {"selenium/__init__.py": "", "selenium/webdriver.py": ""}

SUITE = """*** Settings ***
Resource    {resources}/SetupToggles.robot
Resource    {resources}/E2ECommon.robot

*** Variables ***
${{MANUAL_LOGIN_WAIT}}    0s
${{REVENUE_SETTINGS_URL}}    https://example.my.salesforce-setup.com/lightning/setup/RevenueSettings/home

*** Test Cases ***
Setup Page Through Org Alias
    Open Setup Page    /lightning/setup/Timeline/home

Revenue Settings Through Org Alias
    Open Revenue Settings Page

Explicit Plain Url
    Open Setup Page    url=https://example.my.salesforce-setup.com/lightning/setup/Timeline/home

Login Page Retry
    Open Setup Page    /lightning/setup/Timeline/home

Login Page That Stays Fails
    [Tags]    loginfail
    Run Keyword And Expect Error    *still*login page*    Open Setup Page    /lightning/setup/Timeline/home

E2E App And Record
    Navigate To App    Revenue Cloud
    Navigate To Record    Account    001000000000001AAA

Failing Navigation Is Redacted
    [Tags]    expect-fail
    Open Setup Page    /lightning/setup/Timeline/home

Change Password Flow
    [Tags]    changepw
    Open Setup Page    /lightning/setup/Timeline/home

Current Url Is Read Without Logging
    [Tags]    currenturl
    ${id}=    Get Record Id From Url
    Should Be Equal    ${id}    001000000000001AAA
    Current Url Should Be Record Page    Account
    Run Keyword And Expect Error    *not a Contact record page*    Current Url Should Be Record Page    Contact
    ${on_setup}=    Current Page Is On Setup Domain
    Should Be Equal    ${on_setup}    ${False}

Settle Wait Warns Once Off The Setup Domain
    [Tags]    settlewarn
    Open Setup Page    /lightning/setup/Timeline/home
    Open Setup Page    /lightning/setup/Timeline/home

Setup Domain Is Read Without Logging
    [Tags]    setupdomain
    ${on_setup}=    Current Page Is On Setup Domain
    Should Be Equal    ${on_setup}    ${True}
    Open Setup Page    /lightning/setup/Timeline/home

Log Level Is Restored After A Failed Navigation
    [Tags]    level
    Set Log Level    WARN
    Run Keyword And Expect Error    *    Go To Authenticated Page    my-alias    /lightning/setup/Timeline/home
    ${level}=    Set Log Level    DEBUG
    Should Be Equal    ${level}    WARN
"""


def render_suite(resources):
    return SUITE.replace("{resources}", str(resources)).replace("{{", "{").replace("}}", "}")


CURRENT_URL = f"https://example.my.salesforce.com/lightning/r/Account/001000000000001AAA/view?sid={SID}&otp={OTP}"
NAV_TAGS = ["expect-fail", "changepw", "currenturl", "setupdomain", "settlewarn", "level", "loginfail"]


def _pack(text):
    return base64.b64encode(zlib.compress(text.encode())).decode()


class RobotRunMixin:
    @classmethod
    def build_workspace(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        (root / "bin").mkdir()
        sf = root / "bin" / "sf"
        sf.write_text(FAKE_SF)
        sf.chmod(sf.stat().st_mode | stat.S_IEXEC)
        stubs = root / "stubs"
        (stubs / "selenium").mkdir(parents=True)
        (stubs / "SeleniumLibrary.py").write_text(STUB_SELENIUM_LIBRARY)
        for rel, body in STUB_SELENIUM.items():
            (stubs / rel).write_text(body)
        cci = root / "bin" / "cci"
        cci.write_text(FAKE_CCI)
        cci.chmod(cci.stat().st_mode | stat.S_IEXEC)
        cls.root, cls.stubs = root, stubs

    def make_tree(self, name, mutate=None):
        """Copy robot/rlm-base into the workspace (optionally mutating the guard) and write the suite."""
        tree = self.root / name
        shutil.copytree(REPO / "robot" / "rlm-base", tree / "robot" / "rlm-base",
                        ignore=shutil.ignore_patterns("results", "__pycache__"))
        (tree / "scripts").mkdir()
        for name in ("session_url.py", "sf_errors.py", "scratch_password.py"):  # what SessionUrlGuard.py loads from scripts/
            shutil.copy(REPO / "scripts" / name, tree / "scripts" / name)
        if mutate:
            guard_py = tree / "robot" / "rlm-base" / "resources" / "SessionUrlGuard.py"
            source = guard_py.read_text()
            mutated = mutate(source)
            self.assertNotEqual(mutated, source, "the mutation did not change the guard")
            guard_py.write_text(mutated)
        suite = tree / "suite.robot"
        suite.write_text(render_suite(tree / "robot" / "rlm-base" / "resources"))
        return tree, suite

    def run_robot(self, name, tree=None, suite=None, extra_env=None, loglevel="DEBUG", include=None, exclude=None,
                  scratch_org=None, robot_args=()):
        if tree is None:
            tree, suite = REPO, self.suite
        out = self.root / f"out-{name}"
        nav, emit = self.root / f"{name}.nav", self.root / f"{name}.emit"
        env = dict(os.environ)
        env.update(
            PATH=f"{self.root / 'bin'}{os.pathsep}{env['PATH']}",
            STUB_NAV_LOG=str(nav),
            STUB_EMIT_LOG=str(emit),
            STUB_CURRENT_URL=CURRENT_URL,
            FAKE_CCI_LOG=str(self.root / f"{name}.cci"),
        )
        env.update(extra_env or {})
        cmd = [sys.executable, "-m", "robot", "--pythonpath", str(self.stubs), "--outputdir", str(out),
               "--loglevel", loglevel, "--variable", "ORG_ALIAS:my-alias", "--variable", "LIGHTNING_RENDER_WAIT:0s",
               "--variable", "SETUP_PAGE_SETTLE_TIMEOUT:2s",
               "--variable", f"EXECDIR:{tree}"]
        if scratch_org:  # as a wrapper task passes it
            cmd += ["--variable", f"SCRATCH_ORG:{scratch_org}"]
        cmd += robot_args
        for tag in include or []:
            cmd += ["--include", tag]
        for tag in exclude or []:
            cmd += ["--exclude", tag]
        proc = subprocess.run(cmd + [str(suite)], cwd=tree, env=env, capture_output=True, text=True)
        emitted = emit.read_text().splitlines() if emit.exists() else []
        return proc, out, emitted


class SessionUrlLoggingTest(RobotRunMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build_workspace()
        suite = cls.root / "suite.robot"
        suite.write_text(render_suite(REPO / "robot" / "rlm-base" / "resources"))
        cls.suite = suite

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def assert_clean(self, proc, out, emitted):
        # The stub emitted leak sources, so a clean result is the protection, not silence.
        self.assertTrue(emitted, "stub emitted nothing: this test would pass vacuously")
        console = proc.stdout + proc.stderr
        self.assertNotIn(SID, console)
        self.assertNotIn(OTP, console)
        self.assertFalse(scanner.SESSION_URL_PATTERN.search(console), "session URL on the console")
        files = [p for p in out.rglob("*") if p.is_file()]
        self.assertTrue(any(p.name == "output.xml" for p in files))
        for path in files:
            if path.suffix in {".xml", ".html"}:
                text = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn(SID, text, path.name)
                self.assertNotIn(OTP, text, path.name)
        self.assertEqual(scanner.scan_paths([out]), [])

    def test_passing_suite_leaves_no_session_url(self):
        proc, out, emitted = self.run_robot("pass", exclude=NAV_TAGS, extra_env={"STUB_LOGIN_ONCE": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
        self.assert_clean(proc, out, emitted)
        loaded = (self.root / "pass.nav").read_text().splitlines()
        # The browser really got the frontdoor URL (so the guard is not just skipping navigation).
        self.assertIn(FRONTDOOR, loaded)
        self.assertGreaterEqual(len(loaded), 5)
        self.assertIn("https://example.my.salesforce-setup.com/lightning/setup/Timeline/home", loaded)

    def test_info_loglevel_also_clean(self):
        proc, out, emitted = self.run_robot("info", loglevel="INFO", exclude=NAV_TAGS)
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
        self.assert_clean(proc, out, emitted)
        # The guard's own line names no org: a CCI name can be a username, and the log is kept.
        log = (out / "output.xml").read_text(encoding="utf-8")
        self.assertIn("in the target org through an authenticated session", log)
        self.assertNotIn("in org my-alias", log)

    def test_failed_navigation_message_is_redacted(self):
        proc, out, emitted = self.run_robot("navfail", include=["expect-fail"], extra_env={"STUB_NAV_FAIL": "1"})
        self.assertEqual(proc.returncode, 1)
        self.assertIn("session-url-redacted", proc.stdout)
        self.assert_clean(proc, out, emitted)

    def test_failed_sf_message_is_redacted(self):
        proc, out, emitted = self.run_robot("sffail", include=["expect-fail"], extra_env={"FAKE_SF_FAIL": "1"})
        self.assertEqual(proc.returncode, 1)
        self.assertIn("sf org open failed", proc.stdout)
        self.assertFalse(emitted)  # sf failed before any navigation
        console = proc.stdout + proc.stderr
        self.assertNotIn(SID, console)
        self.assertEqual(scanner.scan_paths([out]), [])

    def test_login_page_that_stays_fails_after_one_fresh_session(self):
        proc, out, emitted = self.run_robot("loginfail", include=["loginfail"],
                                            extra_env={"STUB_TITLE": "Login | Salesforce"})
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])  # the test expects the failure
        self.assert_clean(proc, out, emitted)
        # The first open and one fresh session, then the failure: no manual-login wait with ORG_ALIAS.
        self.assertEqual((self.root / "loginfail.nav").read_text().splitlines(), [FRONTDOOR, FRONTDOOR])

    def change_password(self, name, scratch_org=None, robot_args=(), **env):
        """Open a Setup page that asks for a new password. Returns (exit code, output, opened, cci calls)."""
        proc, out, emitted = self.run_robot(name, include=["changepw"], extra_env=env, scratch_org=scratch_org,
                                          robot_args=robot_args)
        self.assert_clean(proc, out, emitted)
        calls = self.root / f"{name}.cci"
        return (proc.returncode, proc.stdout, (self.root / f"{name}.nav").read_text().splitlines(),
                calls.read_text().splitlines() if calls.exists() else [])

    def test_password_page_runs_the_task_once_and_opens_a_new_session(self):
        code, output, opened, calls = self.change_password("changepw", "my-org", STUB_CHANGE_PW="once")
        self.assertEqual(code, 0, output[-2000:])
        self.assertEqual(calls, ["task run set_scratch_org_password --org my-org"])
        self.assertEqual(opened, [FRONTDOOR, FRONTDOOR])

    def test_password_page_that_stays_stops_and_names_the_task(self):
        code, output, opened, calls = self.change_password("changepwstays", "my-org", STUB_CHANGE_PW="stays")
        self.assertEqual(code, 1)
        self.assertIn("set_scratch_org_password", output)
        self.assertEqual(len(calls), 1)
        self.assertEqual(opened, [FRONTDOOR, FRONTDOOR])

    def test_password_page_without_a_scratch_org_stops_at_once(self):
        code, output, opened, calls = self.change_password("changepwother", STUB_CHANGE_PW="stays")
        self.assertEqual(code, 1)
        self.assertIn("set_scratch_org_password", output)
        self.assertEqual((calls, opened), ([], [FRONTDOOR]))

    def test_an_org_named_in_the_environment_is_ignored(self):
        """Left in a shell, it need not be the org that the browser is in."""
        left_over = {"RLM_" + "SCRATCH_ORG": "left-over", "SCRATCH_ORG": "left-over"}  # the first was read once
        code, output, opened, calls = self.change_password("changepwenv", STUB_CHANGE_PW="stays", **left_over)
        self.assertEqual((calls, opened), ([], [FRONTDOOR]))
        self.assertEqual(code, 1)
        self.assertIn("not started for a scratch org", output)

    def test_robot_options_cannot_name_an_org_to_a_wrapper_for_no_scratch_org(self):
        """Robot takes a variable from ``ROBOT_OPTIONS`` when its command line does not set it."""
        sys.path.insert(0, str(REPO))
        self.addCleanup(sys.path.remove, str(REPO))
        from tasks.robot_utils import scratch_org_arguments

        passed = scratch_org_arguments(types.SimpleNamespace(name="my-org", scratch=False))
        code, output, opened, calls = self.change_password(
            "changepwoptions", STUB_CHANGE_PW="stays", ROBOT_OPTIONS="--variable SCRATCH_ORG:left-over",
            robot_args=passed)
        self.assertEqual((calls, opened), ([], [FRONTDOOR]))
        self.assertEqual(code, 1)
        self.assertIn("not started for a scratch org", output)

    def test_password_not_set_ends_the_whole_suite(self):
        """The real suite of three tests, each of which opens a page and turns a setting on."""
        tree, _ = self.make_tree("documentbuilder")
        suite = tree / "robot" / "rlm-base" / "tests" / "setup" / "enable_document_builder.robot"
        lines = suite.read_text().splitlines(keepends=True)
        # The stub library is the browser, so the suite neither opens nor closes one.
        suite.write_text("".join(line for line in lines if not line.startswith(("Suite Setup", "Suite Teardown"))))
        for name, env, pages in (
            ("the task fails and the page is gone at the next look", {"STUB_CHANGE_PW": "once", "FAKE_CCI_FAILS": "1"}, 1),
            ("the task passes and the page stays", {"STUB_CHANGE_PW": "stays"}, 2),
        ):
            with self.subTest(name):
                run = f"documentbuilder{pages}"
                proc, out, emitted = self.run_robot(run, tree=tree, suite=suite, extra_env=env,
                                                    scratch_org="my-org")
                self.assertIn("3 tests, 0 passed, 3 failed", proc.stdout)
                self.assertIn("set_scratch_org_password", proc.stdout)
                self.assertEqual(len((self.root / f"{run}.cci").read_text().splitlines()), 1)
                self.assertEqual((self.root / f"{run}.nav").read_text().splitlines(), [FRONTDOOR] * pages)
                self.assert_clean(proc, out, emitted)

    def test_current_url_is_never_logged(self):
        proc, out, emitted = self.run_robot("currenturl", include=["currenturl"])
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
        self.assertIn("response", emitted)
        self.assert_clean(proc, out, emitted)

    def test_setup_domain_is_read_without_logging(self):
        setup_url = "https://example.my.salesforce-setup.com/lightning/setup/Timeline/home?sid=" + SID
        proc, out, emitted = self.run_robot("setupdomain", include=["setupdomain"],
                                            extra_env={"STUB_CURRENT_URL": setup_url})
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
        self.assertIn("response", emitted)
        self.assert_clean(proc, out, emitted)
        # On the Setup domain the settle wait passes at once: no "did not settle" warning.
        self.assertNotIn('level="WARN"', (out / "output.xml").read_text(encoding="utf-8"))

    def test_settle_wait_warns_once_off_the_setup_domain(self):
        # The stub page stays on my.salesforce.com: the first Setup page waits out the settle
        # timeout and warns; the second is not asked for the Setup domain again.
        proc, out, emitted = self.run_robot("settlewarn", include=["settlewarn"])
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
        self.assert_clean(proc, out, emitted)
        root = ET.parse(out / "output.xml").getroot()
        # Messages inside the test only (the <errors> section repeats each warning).
        warns = [m for m in root.find("suite").iter("msg") if m.get("level") == "WARN"]
        self.assertEqual(len(warns), 1, [m.text for m in warns])
        self.assertIn("did not settle", warns[0].text)

    def test_log_level_restored_after_failed_navigation(self):
        proc, out, emitted = self.run_robot("level", include=["level"], extra_env={"STUB_NAV_FAIL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])  # the test asserts the sentinel level came back
        self.assert_clean(proc, out, emitted)

    def test_log_level_restored_after_navigation(self):
        proc, out, _ = self.run_robot("restored", exclude=NAV_TAGS, loglevel="INFO")
        self.assertEqual(proc.returncode, 0)
        xml = (out / "output.xml").read_text(encoding="utf-8")
        # Keywords after the navigation are still logged: the level was restored.
        self.assertIn("Wait Until Page Contains Element", xml)
        self.assertIn("Navigated to app: Revenue Cloud", xml)


class MutationTest(RobotRunMixin, unittest.TestCase):
    """With the protection switched off the scanner MUST find the leak (the check can fail)."""

    @classmethod
    def setUpClass(cls):
        cls.build_workspace()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def assert_leaks(self, name, mutate, loglevel="DEBUG", include=None, exclude=None, env=None, rc=None):
        tree, suite = self.make_tree(name, mutate)
        proc, out, emitted = self.run_robot(name, tree, suite, loglevel=loglevel, include=include,
                                            exclude=exclude, extra_env=env)
        if rc is not None:
            self.assertEqual(proc.returncode, rc, proc.stdout[-2000:])
        self.assertTrue(emitted, "stub emitted nothing")
        hits = scanner.scan_paths([out])
        self.assertTrue(hits, "scanner missed a deliberate leak")
        # The finding is the sentinel session, not an unrelated match: it must be in the decoded text.
        seen = []
        for hit in hits:
            text = hit.read_text(encoding="utf-8", errors="replace")
            seen.append(text)
            if hit.suffix in {".html", ".htm", ".js"}:
                seen.extend(scanner._decoded_strings(text))
        self.assertTrue(any(SID in t or OTP in t for t in seen), "finding does not contain the sentinel session")

    def test_level_not_lowered_leaks_selenium_debug_request(self):
        def mutate(src):
            head, sep, tail = src.partition("    def _current_url")
            return head.replace('set_log_level("NONE")', 'set_log_level("DEBUG")') + sep + tail
        self.assert_leaks("mut-level", mutate, exclude=NAV_TAGS, rc=0)

    def test_go_to_instead_of_driver_get_leaks_opening_url_line(self):
        def mutate(src):
            return src.replace('set_log_level("NONE")', 'set_log_level("INFO")').replace(
                'get_library_instance("SeleniumLibrary").driver.get(url)',
                'get_library_instance("SeleniumLibrary").go_to(url)')
        self.assert_leaks("mut-opening", mutate, loglevel="INFO", exclude=NAV_TAGS, rc=0)

    def test_redaction_off_leaks_failure_message(self):
        self.assert_leaks(
            "mut-redact",
            lambda src: src.replace("redact_session_urls(exc, url)", "exc"),
            include=["expect-fail"], env={"STUB_NAV_FAIL": "1"}, rc=1)

    def test_current_url_read_with_logging_on_leaks(self):
        def mutate(src):
            head, sep, tail = src.partition("    def _current_url")
            return head + sep + tail.replace('set_log_level("NONE")', 'set_log_level("DEBUG")')
        self.assert_leaks("mut-current", mutate, include=["currenturl"], rc=0)


class PerRunResultsTest(RobotRunMixin, unittest.TestCase):
    """Each run of a setup-suite task keeps its own results folder, and the scan reaches all of them."""

    # Every task module whose wrapper runs one setup suite, with its task class.
    WRAPPERS = {
        "rlm_analytics": "EnableAnalyticsReplication",
        "rlm_configure_core_pricing_setup": "ConfigureCorePricingSetup",
        "rlm_configure_product_discovery_settings": "ConfigureProductDiscoverySettings",
        "rlm_configure_revenue_settings": "ConfigureRevenueSettings",
        "rlm_enable_clm_context_service": "EnableClmContextService",
        "rlm_enable_constraints_settings": "EnableConstraintsSettings",
        "rlm_enable_document_builder_toggle": "EnableDocumentBuilderToggle",
        "rlm_enable_timeline": "EnableTimeline",
        "rlm_promotions_setup": "CheckDefaultPricingProcedure",
        "rlm_reorder_app_launcher": "ReorderAppLauncher",
    }

    @classmethod
    def setUpClass(cls):
        cls.build_workspace()
        os.environ.pop("RLM_SETUP_UI_PYTHON", None)  # these runs are the Robot ones: no Playwright here
        # The wrappers import these by name; load them before cumulusci shadows ``tasks``.
        sys.path.insert(0, str(REPO))
        import tasks.robot_utils  # noqa: F401
        import tasks.setup_ui_utils  # noqa: F401
        import tasks.soql_utils  # noqa: F401
        # This one needs three task modules that import CumulusCI, whose first import empties the package's path.
        try:
            import cumulusci.core.config.project_config  # noqa: F401
        except ImportError:
            pass
        tasks.__path__ = [str(REPO / "tasks")]
        import tasks.rlm_promotions_setup  # noqa: F401

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(REPO))
        cls.tmp.cleanup()

    def make_task(self, module_name, repo_root, options=None):
        # By path: once cumulusci is imported, the name ``tasks`` no longer reaches this repo's folder.
        module = _load(f"{module_name}_under_test", REPO / "tasks" / f"{module_name}.py")
        cls = getattr(module, self.WRAPPERS[module_name])
        task = cls.__new__(cls)
        task.options = options or {}
        task.org_config = types.SimpleNamespace(username="my-alias", name="my-org", scratch=True)
        task.project_config = types.SimpleNamespace(repo_root=str(repo_root), project__package__api_version="68.0")
        task.logger = logging.getLogger("per-run-results")
        return module, task

    def test_every_wrapper_keeps_both_runs(self):
        wired = {p.stem for p in (REPO / "tasks").glob("rlm_*.py")
                 if "robot/rlm-base/tests/setup/" in p.read_text(encoding="utf-8")}
        self.assertEqual(wired, set(self.WRAPPERS))
        for module_name in self.WRAPPERS:
            with self.subTest(module_name):
                root = self.root / module_name
                # This one starts Robot only for a toggle.
                options = {"pcm_cache": True} if module_name == "rlm_configure_product_discovery_settings" else None
                module, task = self.make_task(module_name, root, options)
                # A task whose default is a Playwright script runs this one when Playwright is absent.
                suite = root / getattr(module, "ROBOT_SUITE", module.DEFAULT_SUITE)
                suite.parent.mkdir(parents=True)
                suite.write_text("")
                runs = []

                def fake_robot(cmd, **_kwargs):
                    # What a suite needs when Salesforce asks for a new password.
                    self.assertEqual(cmd[cmd.index("SCRATCH_ORG:my-org") - 1], "--variable")
                    out = Path(cmd[cmd.index("--outputdir") + 1])
                    runs.append(out)
                    (out / "output.xml").write_text(f"run {len(runs)}")
                    (out / "log.html").write_text("")
                    if module_name == "rlm_promotions_setup":  # its answer; an empty one is "none selected"
                        (out / "default-pricing-procedure.txt").write_text("")
                    return subprocess.CompletedProcess(cmd, 1 if len(runs) == 1 else 0, "", "")

                stubs = [mock.patch.object(module.subprocess, "run", fake_robot)]
                if module_name == "rlm_configure_revenue_settings":
                    stubs.append(mock.patch.object(module, "check_pricing_procedure_context"))
                    # It first reads the page with another suite; none selected, so it selects the shipped one.
                    stubs.append(mock.patch.object(task, "_own_pricing_procedure", return_value=""))
                if module_name == "rlm_configure_product_discovery_settings":
                    stubs.append(mock.patch.object(module, "set_default_catalog", return_value=False))
                    stubs.append(mock.patch.object(module, "read_settings", return_value={}))
                if module_name == "rlm_enable_document_builder_toggle":  # it asks git where Playwright is
                    stubs.append(mock.patch.object(module, "check_setup_ui", return_value=(module.MISSING, "absent")))
                if module_name == "rlm_promotions_setup":  # after the page, it reads the procedure's steps
                    stubs.append(mock.patch.object(task, "_get_expression_set_id", return_value="es1"))
                    stubs.append(mock.patch.object(task, "_resolve_version_by_es_id", return_value={}))
                    stubs.append(mock.patch.object(task, "_preflight_save"))  # the save's own checks read versions
                    stubs.append(mock.patch.object(task, "_libraries", return_value=[]))  # no library made yet
                    used = set().union(*(module.step_references(s) for s in
                                         json.loads(module.OVERLAY.read_text(encoding="utf-8"))["addSteps"]))
                    stubs.append(mock.patch.object(task, "_get_expression_set_via_connect", return_value={
                        "versions": [{"steps": [{"name": "Applybundlebasedadjustments"}],
                                      "variables": [{"name": name} for name in used]}]}))
                if module_name == "rlm_reorder_app_launcher":
                    stubs.append(mock.patch.object(task, "_build_ordered_app_ids", return_value="app1"))
                logging.disable(logging.CRITICAL)
                try:
                    for stub in stubs:
                        stub.start()
                    # A failed attempt, then the retry: the failure's output must survive it.
                    with self.assertRaisesRegex((RuntimeError, getattr(module, "CommandException", RuntimeError)), suite.stem):
                        task._run_task()
                    task._run_task()
                finally:
                    mock.patch.stopall()
                    logging.disable(logging.NOTSET)
                results = root / "robot" / "rlm-base" / "results"
                self.assertEqual(sorted(results.iterdir()), sorted(runs))
                self.assertEqual([(r / "output.xml").read_text() for r in runs], ["run 1", "run 2"])
                for run in runs:
                    self.assertTrue(run.name.startswith(f"{suite.stem}_2"), run.name)

    def test_refused_toggle_leaves_no_results_folder(self):
        root = self.root / "refused"
        module, task = self.make_task("rlm_configure_product_discovery_settings", root, {"pcm_cache": "maybe"})
        suite = root / module.DEFAULT_SUITE
        suite.parent.mkdir(parents=True)
        suite.write_text("")
        with self.assertRaisesRegex(module.TaskOptionsError, "pcm_cache"):
            task._run_task()
        self.assertFalse((root / "robot" / "rlm-base" / "results").exists())

    def test_unusable_results_folder_fails_instead_of_looping(self):
        base = self.root / "dangling"
        base.symlink_to(self.root / "deleted")
        code = "import sys; from pathlib import Path; from tasks.robot_utils import robot_results_dir as f; " \
               "f(Path(sys.argv[1]), Path('a.robot'))"
        proc = subprocess.run([sys.executable, "-c", code, str(base)], cwd=REPO, capture_output=True, text=True,
                              timeout=20)
        self.assertIn("FileExistsError", proc.stderr)

    def run_wrapper_twice(self, name, mutate=None):
        """Run the real wrapper, which starts a real Robot process, and return the results tree."""
        tree, suite = self.make_tree(name, mutate)
        emit = self.root / f"{name}.emit"
        env = {
            "PATH": f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "STUB_NAV_LOG": str(self.root / f"{name}.nav"),
            "STUB_EMIT_LOG": str(emit),
            "STUB_CURRENT_URL": CURRENT_URL,
            "ROBOT_OPTIONS": " ".join(
                ["--pythonpath", str(self.stubs), "--loglevel", "DEBUG", "--variable", "LIGHTNING_RENDER_WAIT:0s",
                 "--variable", "SETUP_PAGE_SETTLE_TIMEOUT:2s", "--variable", "IN_APP_PROMPT_WAIT:0s", "--test", "SetupPageThroughOrgAlias"]),
        }
        _, task = self.make_task("rlm_enable_document_builder_toggle", tree, {"suite": suite.name})
        with mock.patch.dict(os.environ, env):
            task._run_task()
            task._run_task()
        self.assertTrue(emit.read_text(), "stub emitted nothing: this test would pass vacuously")
        self.assertEqual([p.name for p in scanner.default_paths(tree)], ["results"])
        runs = sorted((tree / "robot" / "rlm-base" / "results").iterdir())
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertTrue((run / "output.xml").is_file())
            self.assertTrue((run / "log.html").is_file())
        return runs, scanner.scan_paths(scanner.default_paths(tree))

    def test_two_real_runs_are_kept_without_a_session_url(self):
        _, hits = self.run_wrapper_twice("wrapper-clean")
        self.assertEqual(hits, [])

    def test_guard_off_is_found_in_every_run_folder(self):
        def mutate(src):
            head, sep, tail = src.partition("    def _current_url")
            return head.replace('set_log_level("NONE")', 'set_log_level("DEBUG")') + sep + tail
        runs, hits = self.run_wrapper_twice("wrapper-leak", mutate)
        self.assertEqual({hit.parent for hit in hits}, set(runs))


class RedactionTest(unittest.TestCase):
    def test_pattern_matches_plain_and_encoded_forms(self):
        for text in [
            "https://h/secur/frontdoor.jsp?x=1", "https://h/secur%2Ffrontdoor.jsp", "https://H/SECUR/FRONTDOOR.JSP",
            "https://h/p?sid=abc", "https://h/p?a=1&sid=abc", "x;otp=abc", "https%3A%2F%2Fh%2Fp%3Fsid%3Dabc",
            "p%3Fotp=abc", "a%26sid%3Dabc", "a%26OTP%3Dabc", "https://h/p?a=1&amp;sid=abc",
        ]:
            self.assertTrue(guard.SESSION_URL_PATTERN.search(text), text)
            self.assertTrue(scanner.SESSION_URL_PATTERN.search(text), text)

    def test_pattern_matches_bare_params_cookies_and_double_encoding(self):
        for text in [
            "sid=00D000000000000AA!AAAAAAAA; oid=00D000000000000",  # cookie string, starts with sid=
            "Cookie: foo=1; sid=abc", "'sid=abc'", "(otp=abc)", "a,sid=abc",
            "[sid=abc", "{otp=abc", ".sid=abc", "/sid=abc", "?cshc=abc", "cshc=abc", "line\\nsid=abc",
            "a\\u0026otp=abc", "a\\x26otp=abc", "p\\u003Fsid=abc",
            "https%253A%252F%252Fh%252Fp%253Fsid%253Dabc", "a%2526otp%253Dabc", "h/secur%252Ffrontdoor.jsp",
        ]:
            self.assertTrue(guard.SESSION_URL_PATTERN.search(text), text)
            self.assertTrue(scanner.SESSION_URL_PATTERN.search(text), text)

    def test_a_longer_name_that_ends_the_same_is_not_a_match(self):
        for text in ["ORACLE_SID=x", "resid=1", "hotp=1", "2sid=1"]:
            self.assertFalse(guard.SESSION_URL_PATTERN.search(text), text)
            self.assertFalse(scanner.SESSION_URL_PATTERN.search(text), text)

    def test_pattern_matches_a_raw_session_id(self):
        # Shape inferred from Salesforce session ids: 00D + 12-15 org-id chars, '!', 20+ token chars.
        for sid in ["00D000000000000AAA!AAAAAAAAAAAAAAAAAAAAAAAA", "00D000000000000!AAAAAAAAAA.AAAAAAAAAA_AA"]:
            self.assertTrue(guard.SESSION_URL_PATTERN.search(f"value {sid} end"), sid)
            self.assertTrue(scanner.SESSION_URL_PATTERN.search(sid), sid)
            self.assertEqual(guard.redact_session_urls(f"bad {sid}"), guard.WITHHELD)
        for encoded in ["00D000000000000AAA%21AAAAAAAAAAAAAAAAAAAAAAAA", "00D000000000000%2521AAAAAAAAAAAAAAAAAAAAAAAA"]:
            self.assertTrue(guard.SESSION_URL_PATTERN.search(f"cookie {encoded}"), encoded)
            self.assertTrue(scanner.SESSION_URL_PATTERN.search(encoded), encoded)
            self.assertEqual(guard.redact_session_urls(f"bad {encoded}"), guard.WITHHELD)
        # No left anchor: any prefix still matches (single or double percent-encoding, JS/JSON escapes,
        # a word character).
        tail = "A" * 24
        for encoded in ["x%3D00D000000000000%21" + tail, "%22sessionId%22%3A%2200D000000000000%21" + tail,
                        "a%2C00D000000000000%2521" + tail, "%253D00D000000000000%2521" + tail,
                        "%2522%253A%252200D000000000000%2521" + tail, "\\x3d00D000000000000!" + tail,
                        "x100D000000000000%21" + tail]:
            self.assertTrue(guard.SESSION_URL_PATTERN.search(encoded), encoded)
            self.assertTrue(scanner.SESSION_URL_PATTERN.search(encoded), encoded)
            self.assertEqual(guard.redact_session_urls(f"bad {encoded}"), guard.WITHHELD)
        for text in ["00D00000000000%21" + "A" * 24,  # id too short
                     "00D000000000000%21" + "A" * 19,  # token too short
                     "00D000000000000" + "A" * 24,  # no separator
                     "00D000000000000%21short", "00D000000000000!short",
                     "record 00D000000000000 is an org id"]:
            self.assertFalse(guard.SESSION_URL_PATTERN.search(text), text)
            self.assertFalse(scanner.SESSION_URL_PATTERN.search(text), text)

    def test_raw_values_with_plus_are_redacted(self):
        url = "https://h.my.salesforce.com/secur/frontdoor.jsp?sid=AAAA+BBBB+CCCC&otp=DDDD"
        out = guard.redact_session_urls("failed with value AAAA+BBBB+CCCC here", url)
        self.assertNotIn("AAAA+BBBB+CCCC", out)

    def test_bare_sid_message_is_withheld(self):
        self.assertEqual(guard.redact_session_urls("sid=00D000000000000AA!AAAAAAAA"), guard.WITHHELD)

    def test_pattern_leaves_ordinary_text(self):
        for text in ["sid and otp are words", "/lightning/setup/Timeline/home", "https://h/p?side=1&other=2",
                     "residual=1"]:
            self.assertFalse(guard.SESSION_URL_PATTERN.search(text), text)

    def test_guard_and_scanner_patterns_agree(self):
        self.assertEqual(guard.SESSION_URL_PATTERN.pattern, scanner.SESSION_URL_PATTERN.pattern)
        self.assertEqual(guard.SESSION_URL_PATTERN.flags, scanner.SESSION_URL_PATTERN.flags)

    def test_known_url_and_values_are_replaced(self):
        out = guard.redact_session_urls(f"failed: {FRONTDOOR} then", FRONTDOOR)
        self.assertEqual(out, f"failed: {guard.REDACTED} then")
        # A bare value (no URL around it) is replaced when the URL is known.
        out = guard.redact_session_urls(f"bad session {SID} and {OTP}", FRONTDOOR)
        self.assertNotIn(SID, out)
        self.assertNotIn(OTP, out)
        # Percent-encoded copy of the whole URL.
        from urllib.parse import quote
        out = guard.redact_session_urls(f"see {quote(FRONTDOOR, safe='')}", FRONTDOOR)
        self.assertNotIn("frontdoor", out.lower())

    def test_other_session_urls_are_replaced_without_a_known_url(self):
        out = guard.redact_session_urls("cannot load https://h.my.salesforce.com/p?sid=ZZZ999&a=1 now")
        self.assertEqual(out, f"cannot load {guard.REDACTED} now")

    def test_message_is_withheld_when_the_pattern_survives(self):
        # No scheme, so the URL redaction cannot see it; the pattern still matches.
        self.assertEqual(guard.redact_session_urls("at host/secur/frontdoor.jsp?sid=ZZZ999"), guard.WITHHELD)
        self.assertEqual(guard.redact_session_urls("odd ?otp=ZZZ999 fragment"), guard.WITHHELD)

    def fetch_with(self, stdout, stderr):
        class Result:
            returncode = 1

        Result.stdout, Result.stderr = stdout, stderr
        real_run, real_which = guard.subprocess.run, guard.shutil.which
        guard.subprocess.run, guard.shutil.which = (lambda *a, **k: Result()), (lambda name: "/bin/sf")
        try:
            with self.assertRaises(RuntimeError) as ctx:
                guard.fetch_session_url("x", "/p")
        finally:
            guard.subprocess.run, guard.shutil.which = real_run, real_which
        return str(ctx.exception)

    def test_sf_error_json_on_stderr_is_parsed(self):
        # The parsed message, not the raw stderr, is reported.
        msg = self.fetch_with("", '{"name":"Error","message":"no such org","exitCode":1}')
        self.assertEqual(msg, "sf org open failed (exit 1): no such org")
        self.assertNotIn('"exitCode"', msg)

    def test_sf_error_json_on_stdout_is_parsed(self):
        # Older sf wrote the error JSON to stdout.
        msg = self.fetch_with('{"name":"Error","message":"no such org","exitCode":1}', "")
        self.assertEqual(msg, "sf org open failed (exit 1): no such org")

    def test_ordinary_messages_pass_through(self):
        self.assertEqual(guard.redact_session_urls("timeout after 120s"), "timeout after 120s")


class ScannerTest(unittest.TestCase):
    """The check must be able to fail, including on log.html's compressed strings."""

    def scan(self, **files):
        with tempfile.TemporaryDirectory() as d:
            for name, body in files.items():
                (Path(d) / name.replace("__", ".")).write_text(body)
            return sorted(p.name for p in scanner.scan_paths([d]))

    @staticmethod
    def log_html(*chunks):
        return "<script>" + "".join(
            'window.output["strings"] = window.output["strings"].concat(' + c + ");\n" for c in chunks
        ) + "</script>"

    def test_detects_session_patterns(self):
        self.assertEqual(self.scan(
            a__xml=f"<msg>{FRONTDOOR}</msg>",
            b__xml="<msg>https://x.my.salesforce.com/home?foo=1&amp;sid=ABCDEF123456</msg>",
            c__xml="<msg>https://x.my.salesforce.com/x?otp=ABCDEF123456</msg>",
            d__xml="<msg>https%3A%2F%2Fx%2Fsecur%2Ffrontdoor.jsp</msg>".replace("%2Ffrontdoor", "%2Ffrontdoor"),
        ), ["a.xml", "b.xml", "c.xml", "d.xml"])

    def test_clean_text_passes(self):
        self.assertEqual(self.scan(ok__xml="<msg>Navigated to app: X; sid and otp are words; /lightning/page</msg>"), [])

    def test_detects_compressed_log_html_strings(self):
        html = self.log_html(json.dumps(["*plain", _pack(FRONTDOOR)]))
        self.assertFalse(scanner.SESSION_URL_PATTERN.search(html))
        self.assertEqual(self.scan(log__html=html), ["log.html"])

    def test_leak_in_a_later_chunk_and_encoded_in_compressed_string(self):
        html = self.log_html(
            json.dumps(["*clean", "*text with ); and ] inside"]),
            json.dumps([_pack("fine"), _pack("p%3Fsid%3Dabc")]),
        )
        self.assertEqual(self.scan(log__html=html), ["log.html"])

    def test_clean_multi_chunk_log_html_passes(self):
        html = self.log_html(json.dumps(["*a", _pack("b")]), json.dumps(["*c"]))
        self.assertEqual(self.scan(log__html=html), [])

    def test_robot_hex_escapes_are_decoded(self):
        chunk = '["*\\x3cp>hello\\x3c/p>", "' + _pack(FRONTDOOR) + '"]'
        self.assertEqual(self.scan(log__html=self.log_html(chunk)), ["log.html"])
        clean = '["*\\x3cp>hello\\x3c/p>"]'
        self.assertEqual(self.scan(log__html=self.log_html(clean)), [])

    def test_undecodable_chunk_is_a_finding(self):
        self.assertEqual(self.scan(log__html=self.log_html('["*ok", "unterminated')), ["log.html"])

    def test_split_log_js_files(self):
        leak = "window.strings1 = " + json.dumps(["*x", _pack(FRONTDOOR)]) + ";\n"
        clean = "window.strings2 = " + json.dumps(["*x", _pack("fine")]) + ";\n"
        broken = "window.strings3 = [\"*x\", ;\n"
        self.assertEqual(self.scan(**{"log-1__js": leak, "log-2__js": clean, "log-3__js": broken}),
                         ["log-1.js", "log-3.js"])

    def test_browser_traces_are_searched(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)

            def trace(name, **members):
                with zipfile.ZipFile(root / name, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("trace.trace", '{"type":"context-options"}')
                    for member, body in members.items():
                        archive.writestr(member.replace("__", "."), body)

            trace("clean.zip", trace__network='{"url":"https://x.my.salesforce.com/lightning/setup/Home/home"}')
            trace("request.zip", trace__network=json.dumps({"request": {"url": FRONTDOOR}}))
            trace("cookie.zip", trace__network=json.dumps({"name": "sid", "value": "00D000000000001!" + "A" * 40}))
            trace("image.zip", page__jpeg=b"\xff\xd8\xff" + FRONTDOOR.encode())
            trace("zipped-log.zip", log__html=self.log_html(json.dumps([_pack(FRONTDOOR)])))
            with zipfile.ZipFile(root / "nested.zip", "w") as archive:
                archive.write(root / "request.zip", "inner.zip")
            with zipfile.ZipFile(root / "lzma.zip", "w", zipfile.ZIP_LZMA) as archive:
                archive.writestr("a.txt", "fine " * 200)
            broken = bytearray((root / "lzma.zip").read_bytes())
            broken[45:60] = b"\xff" * 15
            (root / "lzma.zip").write_bytes(broken)
            (root / "damaged.zip").write_bytes(b"PK\x03\x04 not an archive")
            for loose in ("loose.network", "loose.trace", "loose.har"):
                (root / loose).write_text(json.dumps({"url": FRONTDOOR}))
            for shot in ("shot.png", "shot.jpg", "shot.jpeg"):
                (root / shot).write_bytes(b"\x89PNG" + FRONTDOOR.encode())
            (root / "clean.png").write_bytes(b"\x89PNG" + bytes(range(256)))
            self.assertFalse(scanner.SESSION_URL_PATTERN.search(
                (root / "request.zip").read_bytes().decode("utf-8", "replace")), "the leak is not compressed")
            self.assertEqual([p.name for p in scanner.scan_paths([root])],
                             ["cookie.zip", "damaged.zip", "image.zip", "loose.har", "loose.network",
                              "loose.trace", "lzma.zip", "nested.zip", "request.zip", "shot.jpeg", "shot.jpg",
                              "shot.png", "zipped-log.zip"])

    def test_suffix_case_does_not_hide_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("trace.network", json.dumps({"url": FRONTDOOR}))
            self.assertFalse(scanner.SESSION_URL_PATTERN.search(inner.getvalue().decode("utf-8", "replace")))
            (root / "TRACE.ZIP").write_bytes(inner.getvalue())
            with zipfile.ZipFile(root / "outer.zip", "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("inner.ZIP", inner.getvalue())
            (root / "OUT.XML").write_text(FRONTDOOR)
            (root / "LOG.HTML").write_text(self.log_html(json.dumps([_pack(FRONTDOOR)])))
            (root / "CLEAN.XML").write_text("fine")
            self.assertEqual(sorted(p.name for p in scanner.scan_paths([root])),
                             ["LOG.HTML", "OUT.XML", "TRACE.ZIP", "outer.zip"])

    def test_archive_member_over_the_size_cap_is_a_finding(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(scanner, "MAX_MEMBER_BYTES", 100):
            for name, size in (("at-cap.zip", 100), ("over-cap.zip", 101)):
                with zipfile.ZipFile(Path(d) / name, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("a.txt", "x" * size)
            self.assertEqual([p.name for p in scanner.scan_paths([d])], ["over-cap.zip"])

    def test_archive_members_that_share_a_name_are_all_searched(self):
        with tempfile.TemporaryDirectory() as d, warnings.catch_warnings():
            warnings.simplefilter("ignore")  # zipfile warns about the duplicate it is asked to write
            for name, bodies in (("first.zip", (FRONTDOOR, "fine")), ("last.zip", ("fine", FRONTDOOR)),
                                 ("clean.zip", ("fine", "fine"))):
                with zipfile.ZipFile(Path(d) / name, "w", zipfile.ZIP_DEFLATED) as archive:
                    for body in bodies:
                        archive.writestr("trace.network", body)
            self.assertEqual([p.name for p in scanner.scan_paths([d])], ["first.zip", "last.zip"])

    def test_default_paths_cover_every_harness_layout(self):
        # CLI harness: .harness/runs/<run>/scenarios/<id>/robot_results; TUI:
        # .harness/tui-runs/<workspace>/robot_results. A no-argument scan must reach both.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dirs = [root / "robot" / "rlm-base" / "results",
                    root / ".harness" / "runs" / "run-1" / "scenarios" / "ent" / "robot_results",
                    root / ".harness" / "tui-runs" / "tui-workspace-1" / "robot_results"]
            for p in dirs:
                p.mkdir(parents=True)
            self.assertEqual(sorted(scanner.default_paths(root)), sorted(dirs))
            (dirs[1] / "output.xml").write_text(FRONTDOOR)
            self.assertEqual([p.name for p in scanner.scan_paths(scanner.default_paths(root))],
                             ["output.xml"])

    def run_main(self, *paths):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scanner.main([str(p) for p in paths])
        return code, out.getvalue(), err.getvalue()

    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            result = Path(d) / "output.xml"
            result.write_text("<msg>fine</msg>")
            code, out, _ = self.run_main(d)
            self.assertEqual(code, 0)
            self.assertIn("read 1 file(s)", out)
            result.write_text(FRONTDOOR)
            self.assertEqual(self.run_main(d)[0], 1)
            self.assertEqual(self.run_main(os.path.join(d, "missing"))[0], 2)

    def test_named_path_with_nothing_to_read_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            empty, full, other = root / "empty", root / "full", root / "notes.md"
            empty.mkdir()
            full.mkdir()
            (full / "output.xml").write_text("<msg>fine</msg>")
            other.write_text("not a result file")
            for paths in ([empty], [full, empty], [other]):
                code, _, err = self.run_main(*paths)
                self.assertEqual(code, 2, paths)
                self.assertIn(str(paths[-1]), err)
            (full / "output.xml").write_text(FRONTDOOR)
            self.assertEqual(self.run_main(full, empty)[0], 1, "a finding outranks an empty path")
            # With no argument an empty results folder is a clean checkout, and the count says so.
            with mock.patch.object(scanner, "default_paths", return_value=[empty]):
                code, out, _ = self.run_main()
            self.assertEqual(code, 0)
            self.assertIn("read 0 file(s)", out)


# Parameter names of every public SeleniumLibrary 6.x function that takes a ``loglevel`` (a failed
# check logs the page source at that level). Regenerate from the installed library when the
# comparison test below fails; it is the fallback when SeleniumLibrary cannot be imported.
LOGLEVEL_SIG_FALLBACK = {
    'assert_page_contains': ('locator', 'tag', 'message', 'loglevel'),
    'assert_page_not_contains': ('locator', 'tag', 'message', 'loglevel'),
    'current_frame_should_contain': ('text', 'loglevel'),
    'current_frame_should_not_contain': ('text', 'loglevel'),
    'frame_should_contain': ('locator', 'text', 'loglevel'),
    'get_table_cell': ('locator', 'row', 'column', 'loglevel'),
    'log_source': ('loglevel',),
    'page_should_contain': ('text', 'loglevel'),
    'page_should_contain_button': ('locator', 'message', 'loglevel'),
    'page_should_contain_checkbox': ('locator', 'message', 'loglevel'),
    'page_should_contain_element': ('locator', 'message', 'loglevel', 'limit'),
    'page_should_contain_image': ('locator', 'message', 'loglevel'),
    'page_should_contain_link': ('locator', 'message', 'loglevel'),
    'page_should_contain_list': ('locator', 'message', 'loglevel'),
    'page_should_contain_radio_button': ('locator', 'message', 'loglevel'),
    'page_should_contain_textfield': ('locator', 'message', 'loglevel'),
    'page_should_not_contain': ('text', 'loglevel'),
    'page_should_not_contain_button': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_checkbox': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_element': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_image': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_link': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_list': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_radio_button': ('locator', 'message', 'loglevel'),
    'page_should_not_contain_textfield': ('locator', 'message', 'loglevel'),
    'table_cell_should_contain': ('locator', 'row', 'column', 'expected', 'loglevel'),
    'table_column_should_contain': ('locator', 'column', 'expected', 'loglevel'),
    'table_footer_should_contain': ('locator', 'expected', 'loglevel'),
    'table_header_should_contain': ('locator', 'expected', 'loglevel'),
    'table_row_should_contain': ('locator', 'row', 'expected', 'loglevel'),
    'table_should_contain': ('locator', 'expected', 'loglevel'),
}


def selib_loglevel_signatures():
    """``{function: parameter names}`` for every public function with a ``loglevel`` parameter.

    None only when SeleniumLibrary cannot be imported; an importable library that yields nothing
    returns ``{}`` so the comparison test fails instead of skipping.
    """
    try:
        import importlib
        import inspect
        import pkgutil

        import SeleniumLibrary.keywords as keywords
    except ImportError:
        return None
    found = {}
    for info in pkgutil.iter_modules(keywords.__path__):
        module = importlib.import_module(f"SeleniumLibrary.keywords.{info.name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__:
                continue
            for name, function in inspect.getmembers(cls, inspect.isfunction):
                params = tuple(inspect.signature(function).parameters)[1:]
                if not name.startswith("_") and "loglevel" in params:
                    found[name] = params
    return found


class RobotTreeSweepTest(unittest.TestCase):
    """Static guard: nothing in robot/ or tasks/ may read, log or navigate to a URL unguarded.

    Name based: it flags the keywords and calls below by text. It cannot see a URL reached through a
    keyword it does not know, so the live-run scan (check_robot_session_urls.py) stays the backstop.
    The forbidden keywords are those of the installed SeleniumLibrary that read
    ``driver.current_url`` (which selenium then logs at DEBUG), plus a few that do not themselves
    read it but sit in the same family and are barred by design (``Close Window`` and
    ``Get Window Handles`` only use ``driver.close()``/``driver.window_handles``): the location
    keywords, the window keywords, ``Log Source``, cookies, and every keyword that finds an element
    by an ``a``/``img``/``input`` tag (links, images, buttons, checkboxes, radio buttons, text
    fields). With an unprefixed locator the element finder reads the base URL, because those tags'
    key attributes include ``@href``/``@src``. Keywords that find by ``button``/``textarea``/``select``
    or no tag do not. A prefixed locator (``id:``, ``css:``, ``xpath:``) avoids the read, but this sweep
    is name based and cannot tell, so the keywords are barred outright; use ``Click Element`` with a
    prefixed locator instead.
    """

    FORBIDDEN = re.compile(
        r"\b(?:Get[ _]?Locations?|Location[ _]?Should[ _]?(?:Not[ _]?)?(?:Be|Contain)|Log[ _]?Location"
        r"|Wait[ _]?Until[ _]?Location[ _]?(?:Is|Is[ _]?Not|Contains|Does[ _]?Not[ _]?Contain)"
        r"|Get[ _]?Source|Log[ _]?Source|Get[ _]?Cookies?|Add[ _]?Cookie|Delete[ _]?(?:All[ _]?)?Cookies?"
        r"|Switch[ _]?Window|Close[ _]?Window|Get[ _]?Window[ _]?(?:Titles|Names|Identifiers|Handles)"
        r"|Click[ _]?(?:Link|Image|Button)|Mouse[ _]?Down[ _]?On[ _]?(?:Link|Image)"
        r"|Page[ _]?Should[ _]?(?:Not[ _]?)?Contain[ _]?(?:Link|Image|Button|Checkbox|Radio[ _]?Button|Textfield)"
        r"|(?:Select|Unselect)[ _]?Checkbox|Checkbox[ _]?Should[ _]?(?:Not[ _]?)?Be[ _]?Selected"
        r"|Textfield[ _]?(?:Should[ _]?Contain|Value[ _]?Should[ _]?Be)"
        r"|get_location|get_locations|current_url|page_source|window_handles)\b"
        r"|(?:window\.|document\.)location\b(?!\.pathname)"
        r"|\blocation\.(?:href|search|hash|origin|host|hostname|toString)\b"
        r"|\bdocument\.(?:URL|documentURI|baseURI|referrer)\b",
        re.IGNORECASE)
    # A failed ``*Should Contain*`` keyword logs the page source at its ``loglevel`` (TRACE by default),
    # so any other level (WARN/ERROR are recorded by every run) leaks it. Named form: a Robot
    # ``loglevel=X`` argument (after two or more spaces or a tab, no spaces around ``=``), a Python
    # ``f(..., loglevel=X)`` keyword, or a ``"loglevel": X`` dict entry; ``==``, ``--loglevel=`` and a
    # plain ``loglevel = X`` assignment are not arguments. The value must be TRACE or NONE.
    LOGLEVEL = re.compile(
        r"(?:(?:\s{2,}|\t)loglevel=(?!=)|[(,]\s*loglevel\s*=(?!=)|[\"']loglevel[\"']\s*:)"
        r"\s*(?![\"']?\s*(?:TRACE|NONE)\b)\S", re.IGNORECASE)
    # Positional form: the slot of ``loglevel`` in each function's installed signature.
    LOGLEVEL_SIG = selib_loglevel_signatures() or LOGLEVEL_SIG_FALLBACK  # {} (empty walk) also falls back; the comparison test then fails
    LOGLEVEL_OK = {"TRACE", "NONE"}
    # A wrapper's separators end the wrapped keyword's arguments only for that wrapper.
    ARG_STOPS = {"runkeywords": {"AND"}, "runkeywordif": {"ELSE", "ELSE IF"}, "runkeywordunless": {"ELSE", "ELSE IF"},
                 "if": {"ELSE", "ELSE IF"}}

    def slot_of(self, name):
        """(function, slot) for a Robot or Python keyword name, ignoring case, spaces, underscores and a library prefix."""
        wanted = re.sub(r"[ _]", "", re.sub(r"^\S+?\.", "", name.strip())).lower()
        for function, params in self.LOGLEVEL_SIG.items():
            if function.replace("_", "") == wanted:
                return function, params.index("loglevel") + 1
        return None, None

    def robot_positional_levels(self, text):
        """Offending positional levels in Robot text (``...`` continuation lines are joined)."""
        logical = []
        for number, line in enumerate(text.splitlines(), 1):
            if re.match(r"\s*\.\.\.(?:\s{2,}|\t|$)", line) and logical:
                logical[-1][1] += "    " + line.strip()[3:].strip()
            else:
                logical.append([number, line])
        found = []
        for number, line in logical:
            if self.DOC_LINE.match(line):
                continue
            tokens = re.split(r"\s{2,}|\t", line.strip())
            for index, token in enumerate(tokens):
                function, slot = self.slot_of(token)
                if function is None:
                    continue
                params = self.LOGLEVEL_SIG[function]
                stops = set()
                for earlier in tokens[:index]:
                    stops |= self.ARG_STOPS.get(re.sub(r"[ _]", "", re.sub(r"^\S+?\.", "", earlier)).lower(), set())
                args = []
                for arg in tokens[index + 1:]:
                    if arg in stops or arg.startswith("#"):
                        break
                    named = re.match(r"(\w+)=", arg)
                    if not (named and named.group(1) in params):
                        args.append(arg)
                if len(args) >= slot and args[slot - 1].upper() not in self.LOGLEVEL_OK:
                    found.append(number)
        return found

    def python_positional_levels(self, text):
        """Line numbers of calls that pass ``loglevel`` as anything but the constant TRACE or NONE.

        Covers the ``loglevel=`` keyword, the positional slot, and ``run_keyword*`` calls naming a
        keyword by a string. Not seen: ``getattr(...)(...)``, ``*args`` and ``**kwargs``.
        """
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []

        def bad(node):
            return not (isinstance(node, ast.Constant) and str(node.value).strip().upper() in self.LOGLEVEL_OK)

        def is_text(node, values=None):
            return isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                values is None or node.value in values)

        found = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if any(k.arg == "loglevel" and bad(k.value) for k in node.keywords):
                found.add(node.lineno)
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name.lower().startswith("run_keyword"):
                segments, current = [], []
                stops = self.ARG_STOPS.get(name.lower().replace("_", ""), set())
                for arg in node.args:
                    if is_text(arg, stops):
                        segments.append(current)
                        current = []
                    else:
                        current.append(arg)
                segments.append(current)
                if name.lower() == "run_keywords" and len(segments) == 1:
                    continue  # without AND every argument is a keyword name taking no arguments
                calls = []
                for segment in segments:
                    named = [i for i, a in enumerate(segment) if is_text(a) and self.slot_of(a.value)[0]]
                    if named:
                        calls.append((segment[named[0]].value, segment[named[0] + 1:]))
            else:
                calls = [(name, node.args)]
            for keyword_name, args in calls:
                function, slot = self.slot_of(keyword_name)
                if function is None or len(args) < slot or any(isinstance(a, ast.Starred) for a in args[:slot]):
                    continue
                if bad(args[slot - 1]):
                    found.add(node.lineno)
        return sorted(found)

    ORG_OPEN = re.compile(r"org\s+open\b.*(?:--url-only|\s-r\b)|[\"']org[\"'],\s*[\"']open[\"']|\burl-only\b")
    # Python files: prose (docstrings) may name the command; only code that runs it counts.
    ORG_OPEN_PY = re.compile(
        r"[\"']org[\"'],\s*[\"']open[\"']|[\"']sf org open|(?:run|Popen|check_output|check_call|call|shlex\.split)\(.*org\s+open")
    DOC_LINE = re.compile(r"\s*(?:#|\.\.\.|\[Documentation\]|Documentation\b)")

    def files(self, *roots, include_guard=False):
        found = []
        for root in roots:
            found += [p for p in sorted((REPO / root).rglob("*")) if p.suffix in {".robot", ".resource", ".py"}
                      and "results" not in p.parts and (include_guard or p.name != "SessionUrlGuard.py")]
        self.assertTrue(found, f"no files found under {roots}: a tree sweep would pass vacuously")
        return found

    def hits(self, pattern, files, skip_docs=False):
        found = []
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if skip_docs and self.DOC_LINE.match(line):
                    continue
                if pattern.search(line):
                    found.append(f"{path.relative_to(REPO)}:{number}")
        return found

    def test_forbidden_pattern_flags_each_reader(self):
        for line in ["    ${u}=    Get Location", "    Get Locations", "    Location Should Be    x",
                     "    Wait Until Location Contains    x", "    Log Location", "    Get Cookies",
                     "    Switch Window    NEW", "    Get Window Titles", "    Log Source", "    Click Link    x",
                     "    Execute JavaScript    return window.location.href", "    Execute JavaScript    return location.search",
                     "    Execute JavaScript    return document.URL", "    Execute JavaScript    return window.location",
                     "    Click Button    Save", "    Page Should Not Contain Button    Save",
                     "    Page Should Contain Checkbox    x", "    Select Checkbox    x", "    Unselect Checkbox    x",
                     "    Checkbox Should Be Selected    x", "    Checkbox Should Not Be Selected    x",
                     "    Page Should Contain Radio Button    x", "    Page Should Contain Textfield    x",
                     "    Textfield Should Contain    x    y", "    Textfield Value Should Be    x    y"]:
            self.assertTrue(self.FORBIDDEN.search(line), line)
        # Python spellings and Robot's case/space/underscore-insensitive names.
        for line in ['        selib.click_button("Save")', "        selib.select_checkbox('x')",
                     "        self.selenium.checkbox_should_be_selected(loc)", "        s.page_should_contain_textfield(x)",
                     "        s.textfield_value_should_be(a, b)", "    Click_Button    Save", "    clickbutton    Save",
                     "    Page_Should_Not_Contain_Button    x", "        s.click_link(x)", "        s.get_location()"]:
            self.assertTrue(self.FORBIDDEN.search(line), line)
        self.assertFalse(self.FORBIDDEN.search("    ... window.location.pathname ..."))
        # Prefixed locators and tags that do not read the URL stay allowed.
        for line in ["    Click Element    link:Home", "    Click Element    id:save", "    Input Text    id:x    y",
                     "    Textarea Should Contain    x    y", "    Radio Button Should Be Set To    g    v"]:
            self.assertFalse(self.FORBIDDEN.search(line), line)

    def test_loglevel_pattern_flags_any_named_level_but_trace_or_none(self):
        for line in ["    Page Should Contain    x    loglevel=WARN", "    Page Should Not Contain    x    loglevel=ERROR",
                     "    Table Cell Should Contain    t    1    1    x    loglevel=INFO", "    ...    loglevel=DEBUG",
                     "    Page Should Contain    x    loglevel=${LEVEL}", "    Page Should Contain    x    LogLevel=warn",
                     '        s.assert_page_contains(loc, "text field", None, loglevel="INFO")',
                     "        s.page_should_contain('x', loglevel = 'HTML')", '    opts = {"loglevel": "WARN"}',
                     "    Page Should Contain    x    loglevel=TRACEX", "        s.page_should_contain('x', loglevel=' WARN ')"]:
            self.assertTrue(self.LOGLEVEL.search(line), line)
        for line in ["    Page Should Contain    x", "    Page Should Contain    x    loglevel=TRACE",
                     "    Page Should Contain    x    loglevel=none", "    ...    loglevel=NONE",
                     '        s.assert_page_contains(loc, "text field", None, loglevel="TRACE")',
                     "    Page Should Contain    x    loglevel=trace", '    opts = {"loglevel": "none"}',
                     "    if loglevel==WARN:", "    Run    robot --loglevel=DEBUG suite", '    cmd = ["--loglevel=DEBUG"]',
                     "        loglevel = logging.INFO", "        s.page_should_contain('x', loglevel=' trace ')",
                     "        s.page_should_contain('x', loglevel=\" none\")"]:
            self.assertFalse(self.LOGLEVEL.search(line), line)

    def test_positional_loglevel_is_flagged_in_robot_and_python(self):
        robot_bad = [
            "    Page Should Contain    x    WARN", "    Page Should Not Contain    x    ${LEVEL}",
            "    Page Should Contain Element    css:x    msg    WARN", "    Table Cell Should Contain    t    1    1    x    WARN",
            "    Table Row Should Contain    t    1    x    INFO", "    Frame Should Contain    f    x    WARN",
            "    Current Frame Should Contain    x    DEBUG", "    Page_Should_Contain_Checkbox    c    m    HTML",
            "    Page Should Contain    x\n    ...    WARN", "    pageshouldcontain    x    WARN", "    Wait Until Keyword Succeeds    5x    1s    Page Should Contain    x    ERROR",
            "    Table Footer Should Contain    t    x    WARN", "    Table Header Should Contain    t    x    INFO",
            "    ${c}=    Get Table Cell    t    1    2    WARN", "    SeleniumLibrary.Page Should Contain    x    WARN",
            "    Page Should Contain    x    WARN    # note", "    Page Should Contain    index=5    WARN",
            "    Run Keyword If    ${ok}    Page Should Contain    x    WARN    ELSE    Log    done",
            "    Run Keywords    Page Should Contain    x    WARN    AND    Log    y",
            "    IF    ${ok}    Page Should Contain    x    WARN    ELSE    Log    y",
            "    Run Keyword    Page Should Contain    AND    WARN",
            "    Run Keywords    Page Should Contain    x    ELSE    WARN",
        ]
        for text in robot_bad:
            self.assertTrue(self.robot_positional_levels("*** Keywords ***\nK\n" + text), text)
        robot_ok = [
            "    Page Should Contain    x", "    Page Should Contain    x    TRACE", "    Page Should Contain    x    none",
            "    Page Should Contain Element    css:x    WARN", "    Page Should Contain Element    css:x    msg    TRACE",
            "    Table Cell Should Contain    t    1    1    WARN", "    Page Should Contain    x    loglevel=TRACE",
            "    Page Should Contain Element    id=x    msg    NONE", "    Log    WARN", "    Page Should Contain    x\n    ...    TRACE",
            "    [Documentation]    Page Should Contain    x    WARN",
            "    Table Footer Should Contain    t    x", "    Table Footer Should Contain    t    x    TRACE",
            "    ${c}=    Get Table Cell    t    1    2", "    ${c}=    Get Table Cell    t    1    2    NONE",
            "    Page Should Contain Element    css:x    limit=2", "    Page Should Contain Element    css:x    msg    TRACE    limit=2",
            "    Page Should Contain    x    # WARN", "    Run Keyword If    ${ok}    Page Should Contain    x    ELSE    Log    WARN",
            "    Run Keywords    Page Should Contain    x    AND    Log    WARN",
            "    SeleniumLibrary.Page Should Contain    x    TRACE",
            "    Run Keywords    Page Should Contain    x    TRACE    AND    Log    WARN",
            "    Run Keyword If    ${ok}    Page Should Contain    x    ELSE IF    ${y}    Log    WARN",
        ]
        for text in robot_ok:
            self.assertFalse(self.robot_positional_levels("*** Keywords ***\nK\n" + text), text)
        for code in ['s.page_should_contain("x", "WARN")', 's.page_should_not_contain("x", level)',
                     's.page_should_contain_element("css:x", "m", "INFO")', 's.table_cell_should_contain("t", 1, 1, "x", "WARN")',
                     's.assert_page_contains("l", "button", None, "DEBUG")', 's.frame_should_contain("f", "x", "ERROR")',
                     's.table_footer_should_contain("t", "x", "WARN")', 's.table_header_should_contain("t", "x", "WARN")',
                     's.get_table_cell("t", 1, 2, "WARN")', 's.page_should_contain(\n    "x",\n    loglevel = "WARN",\n)',
                     's.page_should_contain("x", loglevel=level)', 'BuiltIn().run_keyword("Page Should Contain", "x", "WARN")',
                     'b.run_keyword_if(ok, "Page Should Contain Element", "css:x", "m", "INFO")',
                     'b.run_keyword_if(c, "Page Should Contain", "x", "TRACE", "ELSE", "Page Should Contain", "y", "WARN")',
                     'b.run_keywords("Log", "z", "AND", "Page Should Contain", "x", "WARN")',
                     's.page_should_contain("x", " WARN ")', 'b.run_keyword("Page Should Contain", "AND", "WARN")',
                     'b.run_keyword_if(c, "Page Should Contain", "x", "AND", "WARN")']:
            self.assertTrue(self.python_positional_levels(code), code)
        for code in ['s.page_should_contain("x")', 's.page_should_contain("x", "TRACE")', 's.page_should_contain("x", "none")',
                     's.page_should_contain_element("css:x", "WARN")', 's.page_should_contain(*args)', 'log("x", "WARN")',
                     's.table_footer_should_contain("t", "x")', 's.get_table_cell("t", 1, 2, "TRACE")',
                     's.page_should_contain("x", loglevel="TRACE")', 'BuiltIn().run_keyword("Log", "x", "WARN")',
                     'BuiltIn().run_keyword("Page Should Contain", "x")', 'f(a, b)', 'run(loglevel="NONE")',
                     'b.run_keywords("Page Should Contain", "x", "AND", "Log", "y")',
                     'b.run_keywords("Page Should Contain", "x", "WARN")',
                     'b.run_keyword_if(c, "Page Should Contain", "x", "ELSE", "Page Should Contain", "y", "TRACE")',
                     's.page_should_contain("x", " trace ")']:
            self.assertFalse(self.python_positional_levels(code), code)

    def test_loglevel_slots_match_the_installed_signatures(self):
        real = selib_loglevel_signatures()
        if real is None:
            message = "SeleniumLibrary is not importable: the fallback loglevel slot table is unchecked"
            if os.environ.get("CI"):
                self.fail(message + " (install robotframework-seleniumlibrary; the gate check declares it)")
            self.skipTest(message)
        self.assertEqual(real, LOGLEVEL_SIG_FALLBACK,
                         "install the pinned SeleniumLibrary (>=6.9.0,<7, see PINS in scripts/ai/pr_gate.py); "
                         "regenerate LOGLEVEL_SIG_FALLBACK only if that version's signatures changed")

    def test_no_loglevel_other_than_trace_or_none_in_the_tree(self):
        files = self.files("robot", "tasks", include_guard=True)
        self.assertEqual(self.hits(self.LOGLEVEL, files), [],
                         "a failed Should Contain keyword would log the page source at that level")
        positional = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            lines = (self.python_positional_levels(text) if path.suffix == ".py"
                     else self.robot_positional_levels(text))
            positional += [f"{path.relative_to(REPO)}:{n}" for n in lines]
        self.assertEqual(positional, [], "positional loglevel other than TRACE or NONE")

    def test_no_unguarded_url_or_source_reads(self):
        self.assertEqual(self.hits(self.FORBIDDEN, self.files("robot", "tasks")), [],
                         "use SessionUrlGuard keywords instead")

    def test_org_open_only_in_the_guard(self):
        robot_files = [f for f in self.files("robot") if f.suffix == ".robot"]
        py_files = [f for f in self.files("robot", "tasks") if f.suffix == ".py"]
        found = self.hits(self.ORG_OPEN, robot_files, skip_docs=True) + self.hits(self.ORG_OPEN_PY, py_files)
        self.assertEqual(found, [], "only SessionUrlGuard.py may call sf org open --url-only / -r")
        self.assertTrue(self.ORG_OPEN_PY.search('cmd = ["org", "open", "-r"]'))
        self.assertTrue(self.ORG_OPEN.search("Run Process    sf org open -o x -r"))

    def test_go_to_never_takes_a_session_variable(self):
        allowed = re.compile(r"^\s*Go To\s{2,}(about:blank|\$\{url\})\s*$")
        found = []
        for path in self.files("robot"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.match(r"\s*Go To\s{2,}", line) and not allowed.match(line):
                    found.append(f"{path.relative_to(REPO)}:{number}")
        self.assertEqual(found, [])

    def test_no_committed_org_host_in_robot_tree(self):
        host = re.compile(r"https://[a-z0-9-]+\.(?:scratch\.)?my\.salesforce(?:-setup)?\.com", re.IGNORECASE)
        found = []
        for path in self.files("robot"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if host.search(line) and "your-org" not in line and "example" not in line:
                    found.append(f"{path.relative_to(REPO)}:{number}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
