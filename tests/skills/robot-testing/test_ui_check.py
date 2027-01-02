#!/usr/bin/env python3
"""Offline checks for skills/robot-testing/scripts/ui_check.py: no browser, org or network.

Run:  python tests/skills/robot-testing/test_ui_check.py
"""
import contextlib
import importlib.util
import io
import json
import logging
import subprocess
import sys
import traceback
import unittest
import warnings
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("ui_check", ROOT / "skills/robot-testing/scripts/ui_check.py")
ui_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui_check)

# The rule the script used before it had a helper of its own; tasks/__init__ pulls in CumulusCI, so by path.
spec = importlib.util.spec_from_file_location("soql_utils", ROOT / "tasks/soql_utils.py")
soql_utils = importlib.util.module_from_spec(spec)
spec.loader.exec_module(soql_utils)

HOST = "https://example.my.salesforce.com"
URL = "https://example.my.salesforce.com/secur/frontdoor.jsp?otp=SECRETOTP&cshc=abc&sid=SECRETSID"
REMOTE = "selenium.webdriver.remote.remote_connection"  # the logger that gets each command with what it sends


class UiCheckTest(unittest.TestCase):
    def login(self, sf_result, navigation_error=None):
        """Run frontdoor_login against a canned ``sf`` answer; return (driver, sf command)."""
        driver = mock.Mock(**{"get.side_effect": navigation_error})
        with mock.patch("subprocess.run", return_value=sf_result) as run, \
                mock.patch("shutil.which", return_value="/bin/sf"):
            ui_check.frontdoor_login(driver, "alias")
        return driver, run.call_args[0][0]

    def test_login_navigates_to_the_url_sf_returns(self):
        done = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        driver, command = self.login(done)
        driver.get.assert_called_once_with(URL)
        self.assertIn("--url-only", command)

    def test_failed_navigation_does_not_echo_the_url(self):
        done = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        with self.assertRaises(SystemExit) as ctx:
            self.login(done, RuntimeError("cannot reach " + URL))
        for secret in ("SECRETOTP", "SECRETSID", "abc"):
            self.assertNotIn(secret, str(ctx.exception))
        self.assertTrue(ctx.exception.__suppress_context__)  # a traceback would show the first error

    def test_missing_url_exits_without_echoing_output(self):
        for code in (0, 1):
            with self.assertRaises(ui_check.NotReady) as ctx:
                self.login(subprocess.CompletedProcess([], code, "not json " + URL, ""))
            self.assertNotIn("SECRET", str(ctx.exception))

    def test_rest_errors_are_redacted(self):
        error = ui_check.urllib.error.HTTPError("https://h/x", 400, "Bad", {}, io.BytesIO(("see " + URL).encode()))
        with mock.patch.object(ui_check.urllib.request, "urlopen", side_effect=error), \
                self.assertRaises(SystemExit) as ctx:
            ui_check._rest("https://h", "t", "GET", "/x")
        self.assertIn("HTTP 400", str(ctx.exception))
        self.assertNotIn("SECRET", str(ctx.exception))

    def started(self, command, *orgs):
        """Start one command with ``orgs``; return (exit code, the org its first org call got or None, stderr)."""
        rest = {"shot": ["--out", "x.png"], "set-password": ["--username", "u", "--password-env", "V"],
                "user-shot": ["--username", "u", "--password-env", "V", "--out", "x.png"]}[command]
        reached, err = [], io.StringIO()

        def first_call(*args):
            reached.extend(args)
            raise SystemExit("stopped here")

        with mock.patch.object(ui_check, "make_driver"), mock.patch.object(ui_check, "org_auth", first_call), \
                mock.patch.object(ui_check, "frontdoor_login", lambda driver, org, path: first_call(org)), \
                mock.patch.dict(ui_check.os.environ, {"V": "pw"}), contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as stop:
            ui_check.main([command, *rest, *orgs])
        return stop.exception.code, reached[0] if reached else None, err.getvalue()

    def test_one_org_and_only_one(self):
        for command in ("shot", "set-password", "user-shot"):
            for orgs, words in ((["--target-org", "one", "--target-org", "two"], "--target-org is given more than once"),
                                (["--target-org", " "], "--target-org is blank"),
                                (["--target-org", ""], "--target-org is blank"),
                                ([], "required: --target-org"), (["--org", "one"], "--target-org")):
                with self.subTest(command=command, orgs=orgs):
                    code, org, err = self.started(command, *orgs)
                    self.assertEqual((code, org), (2, None))
                    self.assertIn(words, err)
            self.assertEqual(self.started(command, "--target-org", "one")[:2], ("stopped here", "one"))

    def test_a_shortened_option_is_refused_before_any_call(self):
        for command in ("shot", "set-password", "user-shot"):
            with self.subTest(command=command):
                code, org, err = self.started(command, "--target", "one")
                self.assertEqual((code, org), (2, None))
                self.assertIn("--target-org", err)
        for short in ("--c", "--conf", "--confir"):
            with self.subTest(option=short), mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")) as auth, \
                    mock.patch.object(ui_check.urllib.request, "urlopen") as urlopen, \
                    mock.patch.dict(ui_check.os.environ, {"UI_CHECK_TEST_PW": "NEW"}), \
                    contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
                urlopen.return_value.__enter__.return_value.read.return_value = b'{"records": [{"Id": "USER_ID"}]}'
                ui_check.main(["set-password", "--target-org", "alias", "--username", "u@example.com",
                               "--password-env", "UI_CHECK_TEST_PW", short])
            self.assertEqual(stop.exception.code, 2)
            self.assertIn("unrecognized arguments: " + short, err.getvalue())
            auth.assert_not_called()
            urlopen.assert_not_called()

    def stopped(self, command, *patches):
        """Start ``command`` under ``patches``; return (exit code, the lines on stderr)."""
        more = {"shot": ["--out", "x.png"], "set-password": ["--username", "u", "--password-env", "V"],
                "user-shot": ["--username", "u", "--password-env", "V", "--out", "x.png"]}[command]
        err = io.StringIO()
        with mock.patch.dict(ui_check.os.environ, {"V": "pw"}), contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as stop:
            for patch in patches:
                patch.start()
                self.addCleanup(patch.stop)
            ui_check.main([command, "--target-org", "alias", *more])
        return stop.exception.code, err.getvalue().splitlines()

    def test_a_missing_tool_or_sign_in_exits_2_with_one_line(self):
        refused = subprocess.CompletedProcess([], 1, json.dumps(
            {"status": 1, "name": "NamedOrgNotFoundError", "message": "No authorization\nfound for alias. " + URL}), "")
        no_selenium = mock.patch.dict(sys.modules, {"selenium": None})
        no_sf = (mock.patch("shutil.which", return_value=None), mock.patch("subprocess.run", side_effect=FileNotFoundError("sf")))
        no_sign_in = (mock.patch("shutil.which", return_value="/bin/sf"), mock.patch("subprocess.run", return_value=refused))
        driver = mock.patch.object(ui_check, "make_driver")
        auth = mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN"))
        for command, patches, words in (
                ("shot", [no_selenium], "selenium"), ("user-shot", [no_selenium, auth], "selenium"),
                ("shot", [driver, *no_sf], "'sf'"), ("user-shot", [driver, *no_sf], "'sf'"), ("set-password", no_sf, "'sf'"),
                ("shot", [driver, *no_sign_in], "No authorization found"),
                ("user-shot", [driver, *no_sign_in], "No authorization found"),
                ("set-password", no_sign_in, "No authorization found")):
            with self.subTest(command=command, words=words):
                code, lines = self.stopped(command, *patches)
                self.doCleanups()
                self.assertEqual((code, len(lines)), (2, 1), lines)
                self.assertIn(words, lines[0])
                self.assertNotIn("SECRET", lines[0])

    def set_password(self, username, *more, found=True):
        """Run set-password against a fake transport; return (the requests it sent, what it printed).
        The requests are in ``self.sent`` too, for a run that ends with SystemExit."""
        def answer(request, timeout):
            self.sent.append(request)
            rows = {"records": [{"Id": "USER_ID"}] if found else []}
            return contextlib.nullcontext(io.BytesIO(json.dumps(rows).encode() if request.get_method() == "GET" else b""))
        self.sent, printed = [], io.StringIO()
        with mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")), \
                mock.patch.object(ui_check.urllib.request, "urlopen", side_effect=answer), \
                mock.patch.dict(ui_check.os.environ, {"UI_CHECK_TEST_PW": "NEW"}), contextlib.redirect_stdout(printed):
            ui_check.main(["set-password", "--target-org", "alias", "--username", username,
                           "--password-env", "UI_CHECK_TEST_PW", *more])
        return self.sent, printed.getvalue()

    def test_user_query_escapes_a_quote_and_a_backslash_as_before(self):
        name = "o'neil\\x@example.com"
        sent, _ = self.set_password(name)
        query = ui_check.urllib.parse.parse_qs(ui_check.urlparse(sent[0].full_url).query)["q"]
        self.assertEqual(query, ["SELECT Id FROM User WHERE Username = 'o\\'neil\\\\x@example.com'"])
        self.assertEqual(query, ["SELECT Id FROM User WHERE Username = " + soql_utils.soql_quote(name)])

    def test_without_confirm_nothing_is_posted(self):
        with mock.patch.object(ui_check, "_password", side_effect=AssertionError("the password was read")):
            sent, printed = self.set_password("u@example.com")
        self.assertEqual([request.get_method() for request in sent], ["GET"])
        self.assertIn("would set the password for u@example.com in alias; nothing was changed", printed)

    def test_confirm_posts_the_password_once(self):
        sent, printed = self.set_password("u@example.com", "--confirm")
        self.assertEqual([request.get_method() for request in sent], ["GET", "POST"])
        post = sent[1]
        self.assertEqual(post.full_url, HOST + "/services/data/v68.0/sobjects/User/USER_ID/password")
        self.assertEqual(post.data, b'{"NewPassword": "NEW"}')
        self.assertEqual(dict(post.header_items()),
                         {"Authorization": "Bearer TOKEN", "Content-type": "application/json"})
        self.assertEqual(printed, "password set for u@example.com in alias\n")

    def failed_set_password(self, failing, answer, value):
        """Run set-password --confirm where the ``failing`` request gets ``answer``; return all that it raised or wrote."""
        def transport(request, timeout):
            if request.get_method() == failing:
                raise ui_check.urllib.error.HTTPError(request.full_url, 400, "Bad", {}, io.BytesIO(answer.encode()))
            return contextlib.nullcontext(io.BytesIO(b'{"records": [{"Id": "USER_ID"}]}'))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")), \
                mock.patch.object(ui_check.urllib.request, "urlopen", side_effect=transport), \
                mock.patch.dict(ui_check.os.environ, {"UI_CHECK_TEST_PW": value}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            ui_check.main(["set-password", "--target-org", "alias", "--username", "u@example.com",
                           "--password-env", "UI_CHECK_TEST_PW", "--confirm"])
        return stop.exception.code, out.getvalue() + err.getvalue() + "".join(traceback.format_exception(stop.exception))

    def test_a_failed_password_request_shows_the_error_code_and_none_of_the_answer(self):
        value = 'TEST/"only"-\u00e9'
        escaped = json.dumps(value)[1:-1]
        post = "REST POST /sobjects/User/USER_ID/password failed: HTTP 400"
        for form in (value, escaped, escaped.replace("/", "\\/"), escaped.replace("\\u00e9", "\\u00E9")):
            for answer, message in (
                    ('[{"message": "refused: %s", "errorCode": "TOY_CODE1"}]' % form.replace(value, escaped), post + " TOY_CODE1"),
                    ('[{"message": "refused", "errorCode": "%s"}]' % form.replace(value, escaped), post),
                    ('[{"errorCode": "A_CODE"}, {"errorCode": "TOY_CODE\\n"}, {"errorCode": 7}, "refused"]', post + " A_CODE"),
                    ('{"message": "refused", "errorCode": "ONE_ROW"}', post + " ONE_ROW"),
                    ("refused: " + form, post), ('"refused"', post), ("", post)):
                with self.subTest(answer=answer):
                    code, shown = self.failed_set_password("POST", answer, value)
                    self.assertEqual(code, message)
                    for part in ("refused", "TEST", "only", form):
                        self.assertNotIn(part, shown)

    def test_a_failed_password_answer_nested_too_deep_shows_the_status_alone(self):
        for answer in ("[" * 200000, "[" * 200000 + "]" * 200000):
            code, shown = self.failed_set_password("POST", answer, "TESTVALUE")
            self.assertEqual(code, "REST POST /sobjects/User/USER_ID/password failed: HTTP 400")
            self.assertNotIn("RecursionError", shown)

    def test_a_failed_user_query_still_shows_its_answer(self):
        code, shown = self.failed_set_password("GET", "the query is wrong, see " + URL + " " + "x" * 400, "TEST-ONLY-VALUE")
        self.assertIn("HTTP 400 the query is wrong, see ", code)
        for part in ("SECRET", "frontdoor", "x" * 300):
            self.assertNotIn(part, shown)

    def test_unknown_user_ends_before_any_post(self):
        for more in ([], ["--confirm"]):
            with self.assertRaises(SystemExit) as stop:
                self.set_password("nobody@example.com", *more, found=False)
            self.assertEqual(stop.exception.code, "no such user")
            self.assertEqual([request.get_method() for request in self.sent], ["GET"])

    def test_page_text_is_redacted(self):
        with mock.patch.object(ui_check, "page_text", return_value=["see " + URL]), \
                mock.patch("builtins.print") as printed:
            ui_check._save(mock.Mock(title="t", current_url="https://h/p"), "x.png", True)
        self.assertNotIn("SECRET", str(printed.call_args_list))

    def test_login_page_after_login_is_not_a_pass(self):
        for url in ("https://x.my.salesforce.com/", "https://x.my.salesforce.com/login/?c=1",
                    "https://x.my.salesforce.com/_ui/system/security/ChangePassword"):
            driver = mock.Mock(current_url=url)
            with self.assertRaises(SystemExit):
                ui_check._require_logged_in(driver)
        ui_check._require_logged_in(mock.Mock(current_url="https://x.my.salesforce.com/lightning/page/home"))

    def selenium_at_debug(self):
        """Turn Selenium's DEBUG log on; return (the lines it gets, the loggers by name, their levels)."""
        lines = []
        levels = {"selenium": logging.DEBUG, REMOTE: logging.NOTSET, "selenium.toy.debug": logging.DEBUG,
                  "selenium.toy.error": logging.ERROR}
        handler = logging.Handler(logging.DEBUG)
        handler.emit = lambda record: lines.append(record.getMessage())
        loggers = {name: logging.getLogger(name) for name in levels}
        for name, level in levels.items():
            self.addCleanup(loggers[name].setLevel, loggers[name].level)
            loggers[name].setLevel(level)
        loggers["selenium"].addHandler(handler)
        self.addCleanup(loggers["selenium"].removeHandler, handler)
        return lines, loggers, levels

    def test_selenium_logs_no_sign_in_address_while_shot_opens_it(self):
        lines, loggers, levels = self.selenium_at_debug()
        done = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        for error in (None, RuntimeError("the page went away")):
            def opened(url):
                for name in (*levels, f"selenium.toy.first_opened_{error is None}"):  # the last one is new during the call
                    logging.getLogger(name).debug("open %s", url)
                    logging.getLogger(name).error("error line of %s", name)
                if error:
                    raise error
            lines.clear()
            with self.subTest(error=error):
                logging.getLogger(REMOTE).debug("before")
                with self.assertRaises(SystemExit) if error else contextlib.nullcontext():
                    self.login(done, opened)
                self.assertIn("before", lines)  # the handler hears DEBUG before the call
                self.assertIn(f"error line of {REMOTE}", lines)
                for part in (URL, "SECRET", "frontdoor"):
                    self.assertNotIn(part, "\n".join(lines))
                self.assertEqual({name: logger.level for name, logger in loggers.items()}, levels)

    def test_selenium_logs_nothing_while_the_password_is_typed(self):
        value = "TEST-ONLY-VALUE"
        lines, loggers, levels = self.selenium_at_debug()
        for error in (None, RuntimeError("the page went away")):
            def typed(element, text):
                for name in (*levels, f"selenium.toy.first_used_{error is None}"):  # the last one is new during the call
                    logging.getLogger(name).debug("%s: %s", element, text)
                    logging.getLogger(name).error("%s: error line of %s", element, name)
                if element == "password" and error:
                    raise error
            field = mock.Mock(**{"send_keys.side_effect": lambda text: typed("password", text)})
            user = mock.Mock(**{"send_keys.side_effect": lambda text: typed("username", text)})
            driver = mock.Mock(**{"find_element.return_value": user, "find_elements.return_value": [field]})
            lines.clear()
            with self.subTest(error=error), mock.patch.object(ui_check, "wait_ready"), \
                    mock.patch.dict(sys.modules, {"selenium.webdriver.common.by": mock.Mock()}):
                with self.assertRaises(RuntimeError) if error else contextlib.nullcontext():
                    ui_check._login_as(driver, HOST, "u@example.com", value)
                field.send_keys.assert_called_once_with(value)
                self.assertIn("username: u@example.com", lines)  # the handler hears DEBUG before the call
                self.assertIn(f"password: error line of {REMOTE}", lines)
                self.assertNotIn(value, "\n".join(lines))
                self.assertEqual({name: logger.level for name, logger in loggers.items()}, levels)

    def test_password_is_read_from_the_environment(self):
        args = mock.Mock(password_env="UI_CHECK_TEST_PW")
        with mock.patch.dict(ui_check.os.environ, {"UI_CHECK_TEST_PW": "pw"}):
            self.assertEqual(ui_check._password(args), "pw")
        with mock.patch.dict(ui_check.os.environ, {}, clear=False):
            ui_check.os.environ.pop("UI_CHECK_TEST_PW", None)
            with self.assertRaises(SystemExit):
                ui_check._password(args)

    def test_the_org_is_named_and_the_sign_in_is_not(self):
        driver = mock.Mock(current_url=HOST + "/lightning/page/home", title="Home")
        opened = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        for command, more in (("shot", []), ("user-shot", ["--username", "u@example.com", "--password-env", "V"])):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(command=command), mock.patch.object(ui_check, "make_driver", return_value=driver), \
                    mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")), \
                    mock.patch("shutil.which", return_value="/bin/sf"), mock.patch("subprocess.run", return_value=opened), \
                    mock.patch.object(ui_check, "wait_ready"), mock.patch.object(ui_check, "_login_as"), \
                    mock.patch.dict(ui_check.os.environ, {"V": "TESTVALUE"}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                ui_check.main([command, "--target-org", "alias", "--out", "x.png", *more])
                self.assertEqual(err.getvalue(), "org: alias\n")
                for secret in ("SECRET", "TOKEN", "TESTVALUE", HOST):
                    self.assertNotIn(secret, out.getvalue())

    def test_the_org_is_used_as_given_and_redacted_only_where_it_is_printed(self):
        driver = mock.Mock(current_url=HOST + "/lightning/page/home", title="Home")
        opened = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        user = ["--username", "u", "--password-env", "V"]
        for argv in (["shot", "--out", "x.png"], ["user-shot", *user, "--out", "x.png"], ["set-password", *user],
                     ["set-password", *user, "--confirm"]):
            for org, printed in ((URL, "<session-url-redacted>"), ("me+tag@example.com", "me+tag@example.com"),
                                 *((f"me+{name}=TAG@example.com", ui_check.redact_session_urls(f"me+{name}=TAG@example.com"))
                                   for name in ("sid", "otp", "cshc"))):
                shown = io.StringIO()
                with self.subTest(argv=argv, org=org), mock.patch.object(ui_check, "make_driver", return_value=driver), \
                        mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")) as auth, \
                        mock.patch.object(ui_check, "_rest", return_value={"records": [{"Id": "USER_ID"}]}), \
                        mock.patch("shutil.which", return_value="/bin/sf"), \
                        mock.patch("subprocess.run", return_value=opened) as sf, \
                        mock.patch.object(ui_check, "wait_ready"), mock.patch.object(ui_check, "_login_as"), \
                        mock.patch.dict(ui_check.os.environ, {"V": "TESTVALUE"}), \
                        contextlib.redirect_stdout(shown), contextlib.redirect_stderr(shown):
                    ui_check.main([*argv, "--target-org", org])
                    if argv[0] == "shot":
                        command = sf.call_args[0][0]
                        self.assertEqual(command[command.index("-o") + 1], org)
                    else:
                        auth.assert_called_once_with(org)
                    self.assertIn(f"org: {printed}\n", shown.getvalue())
                    for part in ("SECRET", "TAG"):
                        self.assertNotIn(part, shown.getvalue())

    def test_a_command_that_fails_after_the_sign_in_has_named_the_org(self):
        def refuse(request, timeout):
            if request.get_method() == refused:
                raise ui_check.urllib.error.HTTPError(HOST, 400, "no", {}, io.BytesIO(b"[" * 200000))
            return contextlib.nullcontext(io.BytesIO(json.dumps({"records": rows}).encode()))
        opened = subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": {"url": URL}}), "")
        driver = mock.Mock(**{"get.side_effect": RuntimeError("no page")})
        user = ["--username", "u", "--password-env", "V"]
        for label, argv, refused, rows in (
                ("no such user", ["set-password", *user], "", []), ("a refused GET", ["set-password", *user], "GET", []),
                ("a refused POST", ["set-password", *user, "--confirm"], "POST", [{"Id": "USER_ID"}]),
                ("no page, shot", ["shot", "--out", "x.png"], "", []), ("no page, user-shot", ["user-shot", *user, "--out", "x.png"], "", [])):
            err = io.StringIO()
            with self.subTest(label), warnings.catch_warnings(), \
                    mock.patch.object(ui_check, "make_driver", return_value=driver), \
                    mock.patch.object(ui_check, "org_auth", return_value=(HOST, "TOKEN")), \
                    mock.patch.object(ui_check.urllib.request, "urlopen", side_effect=refuse), \
                    mock.patch("shutil.which", return_value="/bin/sf"), mock.patch("subprocess.run", return_value=opened), \
                    mock.patch.dict(ui_check.os.environ, {"V": "TESTVALUE"}), \
                    mock.patch.dict(sys.modules, {n: mock.Mock() for n in ("selenium", "selenium.webdriver", "selenium.webdriver.common", "selenium.webdriver.common.by")}), \
                    contextlib.redirect_stderr(err), self.assertRaises((SystemExit, RuntimeError)):
                # Python 3.15 warns on stderr when the HTTPError of `refuse` is collected without a close. Only that
                # one is left out: any other warning still fails the comparison below.
                warnings.filterwarnings("ignore", r"Implicitly cleaning up <HTTPError 400: 'no'>$", ResourceWarning)
                ui_check.main([*argv, "--target-org", "alias"])
            self.assertEqual(err.getvalue(), "org: alias\n")

    def test_unwritten_screenshot_fails(self):
        with self.assertRaises(SystemExit):
            ui_check._save(mock.Mock(**{"save_screenshot.return_value": False}), "/no/such/dir/x.png", False)


if __name__ == "__main__":
    unittest.main()
