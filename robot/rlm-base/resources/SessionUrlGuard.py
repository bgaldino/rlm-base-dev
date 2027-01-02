"""Robot Framework library: authenticated Salesforce navigation without logging the session.

``sf org open --url-only`` prints a frontdoor URL that carries a live session
(``secur/frontdoor.jsp?sid=...``). Robot records keyword arguments, return
values, library log messages and failure text in ``output.xml`` and ``log.html``,
so a URL that passes through a Robot variable or a SeleniumLibrary ``Go To`` is
written to disk. This library keeps the URL inside Python for its whole life:
it is fetched, used for one ``driver.get`` and dropped. It is never returned to
Robot, never passed as a keyword argument and never logged.

While the URL exists the Robot log level is ``NONE`` (the prior level is always
restored in ``finally``), and any exception raised from that window is rewritten
with the known URL, its ``sid``/``otp`` values and every other session-bearing
URL redacted. If the pattern still matches afterwards the whole message is
withheld. Only the org alias and the setup path (no token) are ever visible.

The same applies to reading the current page URL (``Get Record Id From Current
Url``, ``Current Url Should Be Record Page``): the page URL can be a frontdoor
URL while a login redirect is in flight, so it is read with logging off and only
its path is ever reported.

``Set Scratch Org Password Once More`` is the other half of signing in: what a suite does when Salesforce
shows "Change Your Password" instead of the page (``scripts/scratch_password.py``, shared with Playwright).

Fetching the URL and redacting text are in ``scripts/session_url.py``, shared with the browser
helpers that do not use Robot. Tests: ``tests/robot_resources/test_robot_session_url_logging.py``.
"""

import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from robot.api import FatalError, logger
from robot.api.deco import keyword, library
from robot.errors import RobotError
from robot.libraries.BuiltIn import BuiltIn

_SCRIPTS = str(Path(__file__).resolve().parents[3] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.append(_SCRIPTS)  # last, so nothing in scripts/ can hide an installed package
from scratch_password import PasswordNotSet, is_password_page, set_password_once_more  # noqa: E402
from session_url import fetch_session_url, redact_session_urls  # noqa: E402

_RECORD_PATH_TEMPLATE = "/lightning/r/{sobject}/[a-zA-Z0-9]{{15,18}}"


@library(scope="GLOBAL", auto_keywords=False)
class SessionUrlGuard:
    @keyword("Go To Authenticated Page")
    def go_to_authenticated_page(self, org_alias, setup_path):
        """Opens ``setup_path`` in the current browser, logged in to ``org_alias``.

        Fetches a one-time frontdoor URL with ``sf org open --url-only --json``
        and navigates to it. The URL is never visible to Robot (see the module
        doc). Fails with a redacted message if the CLI or the navigation fails.
        """
        if not str(org_alias).strip():
            raise AssertionError("ORG_ALIAS must be set (e.g. robot -v ORG_ALIAS:my-scratch ...)")
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        logger.info(f"Opening {setup_path} in the target org through an authenticated session (URL not logged).")
        builtin = BuiltIn()
        previous = builtin.set_log_level("NONE")
        failure = None
        url = None
        try:
            url = fetch_session_url(org_alias, setup_path)
            builtin.get_library_instance("SeleniumLibrary").driver.get(url)
        except RobotError:
            raise  # Robot's own control flow (timeouts, missing library): never rewrite or swallow
        except Exception as exc:  # re-raised below, redacted, with the level restored
            failure = f"{type(exc).__name__}: {redact_session_urls(exc, url)}"
        finally:
            builtin.set_log_level(previous)
        if failure is not None:
            raise AssertionError(failure)

    @keyword("Is Change Password Page")
    def is_change_password_page(self, title):
        """Returns True when ``title`` is that of the page on which Salesforce asks for a new password."""
        return is_password_page(title)

    @keyword("Set Scratch Org Password Once More")
    def set_scratch_org_password_once_more(self):
        """Runs the CumulusCI task ``set_scratch_org_password`` for the org of this run; open a new session after it.

        The org is the Robot variable ``SCRATCH_ORG``, which the task that starts the suite always sets,
        empty for an org that is not a scratch org. Fails, naming the task, when it is empty or not set, when the
        task fails, and on a second call in one run. No password passes through here.

        The failure ends the whole Robot run: the tests after it would change settings in an org whose
        sign-in is not settled.
        """
        logger.warn("Salesforce asks for a new password; running set_scratch_org_password once.")
        try:
            set_password_once_more(BuiltIn().get_variable_value("${SCRATCH_ORG}"))
        except PasswordNotSet as exc:
            detail = redact_session_urls(exc.detail)
            raise FatalError(f"{exc}: {detail}" if detail else str(exc)) from None

    def _current_url(self):
        builtin = BuiltIn()
        previous = builtin.set_log_level("NONE")
        try:
            return builtin.get_library_instance("SeleniumLibrary").driver.current_url
        finally:
            builtin.set_log_level(previous)

    @keyword("Get Record Id From Current Url")
    def get_record_id_from_current_url(self):
        """Returns the 15-18 character record Id in the current page URL, or an empty string.

        The URL is read and matched with logging off and is never returned or logged.
        """
        path = urlsplit(self._current_url()).path
        for pattern in (r"/([a-zA-Z0-9]{15,18})/view", r"/([a-zA-Z0-9]{15,18})$"):
            found = re.search(pattern, path)
            if found:
                return found.group(1)
        return ""

    @keyword("Current Page Is On Setup Domain")
    def current_page_is_on_setup_domain(self):
        """Returns True when the current page is served from the Setup domain (``*.salesforce-setup.com``).

        A Setup page opened through a frontdoor login in a new browser can pass through
        my.salesforce.com and a complete, Aura-ready lightning.force.com page before
        Salesforce reloads it on the Setup domain (measured 2026-11-26: the intermediate
        page lasted about 3.5 s). ``Open Setup Page`` waits on this so a suite never
        acts on the page the reload is about to replace. The URL is read with logging
        off; only the boolean is returned, and a read failure names the error type only.
        """
        try:
            host = urlsplit(self._current_url()).hostname or ""
        except RobotError:
            raise
        except Exception as exc:  # the page may be mid-navigation; the caller retries
            raise AssertionError(f"Could not read the current page ({type(exc).__name__})") from None
        return host.lower().endswith(".salesforce-setup.com")

    @keyword("Current Url Should Be Record Page")
    def current_url_should_be_record_page(self, sobject):
        """Fails unless the current page is ``/lightning/r/<sobject>/<id>``. Reports the path only."""
        path = urlsplit(self._current_url()).path
        if not re.search(_RECORD_PATH_TEMPLATE.format(sobject=re.escape(str(sobject))), path):
            raise AssertionError(
                f"Current page is not a {sobject} record page (path: {redact_session_urls(path)})"
            )
