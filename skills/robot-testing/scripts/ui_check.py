#!/usr/bin/env python3
"""Standalone browser checks for a live org: frontdoor login, screenshot, shadow-DOM text.

For agents and humans who need to look at a Lightning page once, without a Robot suite.
Selenium and Chrome for Testing only; the org login comes from the sf CLI.

    python3 "<skill_dir>/scripts/ui_check.py" shot --target-org <sf alias or username> \\
        --path /lightning/o/Quote/list --out shot.png [--text]
    UI_CHECK_PASSWORD=<new password> python3 "<skill_dir>/scripts/ui_check.py" set-password \\
        --target-org <sf alias> --username <user> --password-env UI_CHECK_PASSWORD --confirm
    python3 "<skill_dir>/scripts/ui_check.py" user-shot --target-org <sf alias> --username <user> \\
        --password-env UI_CHECK_PASSWORD --path /lightning/page/home --out shot.png

Org access: deletes.
``set-password --confirm`` overwrites a password, which cannot be restored; it removes no record. Without
``--confirm`` it reads, as ``shot`` and ``user-shot`` do.

Exit codes: 0 done; 1 the work failed, or the password's environment variable is empty; 2 wrong options,
Selenium or the sf CLI is missing, or the sf CLI gives no sign-in to the org. The password's variable is
checked first, by ``user-shot`` and ``set-password --confirm``.

Each command names the org as you gave it, on stderr, once the sf CLI has given the sign-in and before it opens a
page or sends a request. The org is used as given; where it is printed, a sign-in address, or a name with
``sid=``, ``otp=`` or ``cshc=`` in it, is redacted.

``shot`` logs in as the org's sf user with the frontdoor URL. ``set-password`` and
``user-shot`` use another (test) user: a password set over REST, then the
identity-first login page. Without ``--confirm``, ``set-password`` looks up the user,
says whose password it would set and changes nothing; it does not read the password then.
A set password cannot be put back, and it cannot be read: a ``user-shot`` login is the check. Passwords are read from the named environment variable
only, never from the command line. When the request that sets a password fails, the message has the
HTTP status and the error codes of the answer, and none of its other text.

The frontdoor URL is a live session. It is read inside this process and used for one
``driver.get``; this script does not print it or put it in an exception message.
While ``shot`` opens that URL, and while ``user-shot`` types the password, Selenium's Python loggers are
held above DEBUG. ChromeDriver's own log, and anything outside those two calls, is not covered.
A screenshot is a viewport capture and shows no URL bar.
Do not write the URL, the sid or the password to files. Environment: CHROME_BINARY and CHROMEDRIVER_PATH (Chrome for
Testing; stock Chrome is blocked on managed workstations), HEADED=1 for a visible
window. Run it with a Python that has selenium (the CumulusCI pipx venv does).
"""

import argparse
import contextlib
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from session_url import fetch_session_url, redact_session_urls
    from sf_token import SfTokenError, org_auth
    from soql_literal import soql_quote
finally:  # a process that imports this file keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

# Collects visible text through open shadow roots; LWC synthetic shadow needs no
# special handling because its elements are ordinary light-DOM nodes.
_TEXT_JS = """
const out = [];
const walk = (root) => {
  for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot) walk(el.shadowRoot);
  }
  for (const n of root.querySelectorAll('h1,h2,h3,button,a,label,th,td,span,p,lightning-formatted-text')) {
    const t = (n.innerText || n.textContent || '').trim();
    if (t && t.length < 200) out.push(t);
  }
};
walk(document);
return Array.from(new Set(out));
"""


class NotReady(Exception):
    """Selenium, the sf CLI or a sign-in is missing: ``main`` prints the message on one line and exits 2."""


class OneOrg(argparse.Action):
    # The parsed options then carry a mark, `_target_org_given`, also in vars(args). An org read into them again is refused.

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not (value or "").strip():  # None: a bare option with nargs="?", which the lint refuses
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def make_driver():
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
    except ImportError as exc:
        raise NotReady(f"this Python cannot import selenium ({exc}); use one that has it, "
                       "such as the one of the CumulusCI pipx venv") from None

    options = webdriver.ChromeOptions()
    binary = os.environ.get("CHROME_BINARY")
    if binary:
        options.binary_location = binary
    if os.environ.get("HEADED") != "1":
        options.add_argument("--headless=new")
    for arg in ("--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--window-size=1600,1000"):
        options.add_argument(arg)
    driver_path = os.environ.get("CHROMEDRIVER_PATH")
    service = Service(driver_path) if driver_path else Service()
    return webdriver.Chrome(service=service, options=options)


def _sign_in(org):
    """The org's address and token from the sf CLI. Names the org on stderr."""
    try:
        signed_in = org_auth(org)
    except FileNotFoundError:
        raise NotReady("the Salesforce CLI ('sf') was not found on PATH; install it or fix PATH") from None
    except SfTokenError as exc:
        raise NotReady(redact_session_urls(exc)) from None
    print("org:", redact_session_urls(org), file=sys.stderr)
    return signed_in


@contextlib.contextmanager
def _selenium_debug_off():
    """Hold Selenium's loggers above DEBUG, where it logs what it types and opens; put each level back after."""
    names = ["selenium", *(n for n in list(logging.root.manager.loggerDict) if n.startswith("selenium."))]
    loggers = [logging.getLogger(name) for name in names]
    before = [(logger, logger.level, logger.getEffectiveLevel()) for logger in loggers]
    try:
        for logger, _, effective in before:
            logger.setLevel(max(effective, logging.INFO))
        yield
    finally:
        for logger, level, _ in before:
            logger.setLevel(level)


def frontdoor_login(driver, org, path="/lightning/page/home"):
    """Log the sf user in and land on ``path``. The URL never leaves this function."""
    try:
        url = fetch_session_url(org, path)
    except RuntimeError as exc:  # already redacted
        raise NotReady(str(exc)) from None
    print("org:", redact_session_urls(org), file=sys.stderr)
    try:
        with _selenium_debug_off():
            driver.get(url)
    except Exception as exc:  # selenium messages can echo the URL
        raise SystemExit("frontdoor navigation failed: " + redact_session_urls(exc, url)) from None


def wait_ready(driver, seconds=40):
    from selenium.webdriver.support.ui import WebDriverWait

    WebDriverWait(driver, seconds).until(
        lambda d: d.execute_script("return document.readyState") == "complete")
    time.sleep(4)  # Lightning keeps rendering after load


def page_text(driver):
    return driver.execute_script(_TEXT_JS)


def _save(driver, out, want_text):
    if not driver.save_screenshot(out):  # returns False instead of raising
        raise SystemExit(f"screenshot not written: {out}")
    print("screenshot:", out)
    print("title:", driver.title)
    print("path:", urlparse(driver.current_url).path)
    if want_text:
        for line in page_text(driver)[:150]:
            print("  ", redact_session_urls(line))


def cmd_shot(args):
    driver = make_driver()
    try:
        frontdoor_login(driver, args.target_org, args.path)
        wait_ready(driver)
        _save(driver, args.out, args.text)
    finally:
        driver.quit()


def _error_codes(answer):
    """The error codes in a failed REST answer, each after a space, and nothing else of it."""
    try:
        rows = json.loads(answer)
    except (ValueError, RecursionError):  # no JSON, or nested past the decoder's limit
        return ""
    codes = [row.get("errorCode") for row in (rows if isinstance(rows, list) else [rows]) if isinstance(row, dict)]
    return "".join(" " + code for code in codes if isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", code))


def _rest(instance, token, method, path, body=None, show_answer=True):
    """One REST call. ``show_answer=False``: a failure shows the status and the error codes, not the answer."""
    req = urllib.request.Request(
        instance + "/services/data/v68.0" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        answer = exc.read()
        shown = " " + redact_session_urls(answer[:300].decode("utf-8", "replace")) if show_answer else _error_codes(answer)
        raise SystemExit("REST %s %s failed: HTTP %s%s" % (method, path, exc.code, shown))


def _password(args):
    value = os.environ.get(args.password_env)
    if not value:
        raise SystemExit("set the password in the environment variable %s" % args.password_env)
    return value


def cmd_set_password(args):
    """Set a password through the REST password resource (sf org generate password needs
    the user to be an org-authenticated user, which test users are not)."""
    password = _password(args) if args.confirm else None
    instance, token = _sign_in(args.target_org)
    soql = "SELECT Id FROM User WHERE Username = " + soql_quote(args.username)
    rows = _rest(instance, token, "GET", "/query?q=" + urllib.parse.quote(soql))["records"]
    if not rows:
        raise SystemExit("no such user")
    if not args.confirm:
        print("would set the password for %s in %s; nothing was changed. A set password cannot be put back; "
              "pass --confirm to set it" % (args.username, redact_session_urls(args.target_org)))
        return
    _rest(instance, token, "POST", "/sobjects/User/%s/password" % rows[0]["Id"], {"NewPassword": password},
          show_answer=False)
    print("password set for", args.username, "in", redact_session_urls(args.target_org))


def _require_logged_in(driver):
    """Stop instead of screenshotting the login or change-password page as if it were the app."""
    path = urlparse(driver.current_url).path
    if path.rstrip("/") == "" or "ChangePassword" in path or "login" in path.lower():
        raise SystemExit("login did not complete (on %s)" % (path or "/"))


def _login_as(driver, instance, username, password):
    """Identity-first login page. After an admin-set password the org lands on its
    change-password page; the session is already signed in, so navigating on skips it."""
    from selenium.webdriver.common.by import By

    driver.get(instance + "/")
    wait_ready(driver, 30)
    driver.find_element(By.ID, "username").send_keys(username)
    pw = driver.find_elements(By.ID, "password")
    if not pw or not pw[0].is_displayed():
        driver.find_element(By.ID, "Login").click()  # identity-first: continue, then password
        time.sleep(3)
        pw = driver.find_elements(By.ID, "password")
    if not pw:
        raise SystemExit("login did not complete: no password field on the login page")
    with _selenium_debug_off():
        pw[0].send_keys(password)
    driver.find_element(By.ID, "Login").click()
    wait_ready(driver, 40)


def cmd_user_shot(args):
    password = _password(args)
    driver = make_driver()
    try:
        instance, _ = _sign_in(args.target_org)
        _login_as(driver, instance, args.username, password)
        if args.app_path:  # open the app first: record pages render under the last-used app
            driver.get(instance + args.app_path)
            wait_ready(driver)
        driver.get(instance + args.path)
        wait_ready(driver)
        _require_logged_in(driver)
        _save(driver, args.out, args.text)
    finally:
        driver.quit()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    shot = sub.add_parser("shot", allow_abbrev=False, help="frontdoor login as the sf user, screenshot a path")
    shot.add_argument("--target-org", action=OneOrg, required=True, help="sf alias or username")
    shot.add_argument("--path", default="/lightning/page/home")
    shot.add_argument("--out", required=True)
    shot.add_argument("--text", action="store_true", help="also print visible text through shadow roots")
    shot.set_defaults(func=cmd_shot)
    pw = sub.add_parser("set-password", allow_abbrev=False, help="set a user's password over REST")
    pw.add_argument("--target-org", action=OneOrg, required=True, help="sf alias or username")
    pw.add_argument("--username", required=True)
    pw.add_argument("--password-env", required=True, help="env var holding the new password")
    pw.add_argument("--confirm", action="store_true",
                    help="set it; without this the command only says whose password it would set")
    pw.set_defaults(func=cmd_set_password)
    us = sub.add_parser("user-shot", allow_abbrev=False, help="log in as another user with a password, screenshot a path")
    us.add_argument("--target-org", action=OneOrg, required=True, help="sf alias or username")
    us.add_argument("--username", required=True)
    us.add_argument("--password-env", required=True, help="env var holding the password")
    us.add_argument("--path", default="/lightning/page/home")
    us.add_argument("--app-path", help="e.g. /lightning/app/c__<DeveloperName>, opened before --path")
    us.add_argument("--out", required=True)
    us.add_argument("--text", action="store_true")
    us.set_defaults(func=cmd_user_shot)
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except NotReady as exc:
        print(" ".join(str(exc).split()), file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
