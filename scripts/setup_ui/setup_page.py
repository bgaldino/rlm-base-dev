"""A signed-in browser on Salesforce Setup pages, for settings the build does not deploy (Playwright).

One module per Setup step (``enable_document_builder.py``, ``enable_revenue_insights.py``) says which
controls to turn on; this one holds what every step needs: starting the browser, signing in, finding,
reading and clicking a control, turning on a list of controls page by page (``turn_on_pages``), and
recording what the page did. It runs under the ``.venv-ui`` environment, not under
CumulusCI's, so it imports neither CumulusCI nor Robot Framework.

**The session.** ``sf org open --url-only`` returns a live login. It is fetched here, used for one
navigation, and kept in memory only to redact later error text. Everything printed or written goes
through ``Results.clean``. There is no trace, video, HAR or saved sign-in state, and no option for
one: each records the session cookie, also when recording starts after sign-in. There is no
screenshot before the page is on the Setup domain.

**What a run leaves** in its results folder: ``result.json`` (what was found, clicked and read back)
and ``timeline.jsonl`` (about once a second, what the page showed), on every run, because a failure
can only be read against a normal run. A control that does not appear also leaves the component's
structure, console errors, failed requests by path, and a screenshot.
"""
import json
import os
import re
import sys
import time
import traceback
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scratch_password import TASK, PasswordNotSet, is_password_page, set_password_once_more  # noqa: E402
from session_url import fetch_session_url, redact_session_urls  # noqa: E402

REQUIREMENTS = Path(__file__).with_name("requirements.txt")
SETUP_DOMAIN = ".salesforce-setup.com"

LAUNCH_SECONDS = 90    # the browser to start; less than check_setup_ui allows, so that it hears the reason
PAGE_SECONDS = 60      # a Setup page or one of its controls to appear; 8 to 10 s is normal
SETTLE_SECONDS = 5     # a control shows "off" until its saved value has loaded
CHANGE_SECONDS = 30    # a control to become enabled, take the click and show the new state
SAVE_SECONDS = 3       # the change to reach the server before the page is reloaded
LOGIN_SECONDS = 5      # a login page has to stay this long: a redirect can pass through one
POLL_MS = 250

_URL = re.compile(r"(?:https?|wss?)://[^\s\"'<>]+", re.IGNORECASE)


class NotInstalled(Exception):
    """Playwright, its pinned version or its browser is missing: nothing was started."""


class StepFailed(Exception):
    """The step did not do its work. ``str()`` is one plain sentence; ``detail`` is for result.json."""

    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.detail = detail


@dataclass(frozen=True)
class Control:
    """One switch on a Setup page. ``state`` and ``target`` must each match exactly one element."""

    name: str
    component: str  # the page component that draws it, for the timeline and the evidence
    state: str      # the checkbox that holds the value
    target: str     # the label a person clicks; the checkbox is inside it


def _first_line(exc):
    lines = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {lines[0] if lines else ''}"


class Results:
    """The files of one run. Nothing is printed or written without going through ``clean``."""

    def __init__(self, folder, clock=time.monotonic):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.started = clock()
        self.session_url = None  # set at sign-in; only ever used to redact
        self.data = {"engine": "playwright", "outcome": "failed", "controls": [], "warnings": [], "evidence": []}

    def clean(self, value):
        """``value`` with session material redacted, and every other URL cut to its path."""
        if isinstance(value, dict):
            return {self.clean(key): self.clean(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.clean(item) for item in value]
        if value is None or isinstance(value, (bool, int, float)):
            return value
        text = redact_session_urls(value, self.session_url)
        return _URL.sub(self._path_only, text)

    @staticmethod
    def _path_only(match):
        try:
            return urlsplit(match.group(0)).path or "/"
        except ValueError:  # not a real address: page scripts log things like https://[object Object]
            return "<address>"

    def seconds(self):
        return round(self.clock() - self.started, 1)

    def say(self, text):
        print(self.clean(text), flush=True)

    def warn(self, text):
        self.data["warnings"].append(self.clean(text))
        self.say(f"WARNING: {text}")

    def row(self, fields):
        with (self.folder / "timeline.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(self.clean({"seconds": self.seconds(), **fields})) + "\n")

    def save(self):
        self.data["seconds"] = self.seconds()
        text = json.dumps(self.clean(self.data), indent=2)
        (self.folder / "result.json").write_text(text + "\n", encoding="utf-8")


def pinned_version():
    return re.search(r"^playwright==(\S+)", REQUIREMENTS.read_text(encoding="utf-8"), re.MULTILINE).group(1)


def _why_not_started(exc):
    """What Playwright says about a browser that did not start, on one line: the caller of ``--check`` shows one.

    Less the browser's 2 KB of options, the lines that are there twice, and the box around some messages.
    Redacted here, because ``--check`` has no ``Results``: its output reaches the public log of a workflow.
    """
    lines = []
    for line in str(exc).splitlines():
        line = re.sub(r"^[\s║╔╚═-]*(\[pid=\d+\](\[\w+\])?)?\s*|[\s║╗╝═]*$", "", line)
        if line and "<launching>" not in line and line not in lines:
            lines.append(line)
    text = redact_session_urls(" ".join(lines))
    # Cut after that. Both ends: the reason comes before a crash's stack, and after other messages.
    return text if len(text) <= 10000 else f"{text[:5000]} ... {text[-5000:]}"


@contextmanager
def open_browser():
    """Yield a headless browser: ``CHROME_BINARY`` when set, else the one Playwright downloaded.

    Raises ``NotInstalled`` when something has to be installed first, and ``StepFailed`` when a
    browser that is there does not start.
    """
    # Playwright's own debug output prints each address it opens.
    for name in ("DEBUG", "DEBUG_FILE", "PWDEBUG"):
        os.environ.pop(name, None)
    # Before Playwright is imported. "0" is its word for a folder inside its own package, so inside .venv-ui;
    # unset or empty, it uses one cache per user. Here, so that every way to start this script gets it.
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "0"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise NotInstalled(f"Playwright is not installed for {sys.executable}") from None
    found, pinned = metadata.version("playwright"), pinned_version()
    if found != pinned:
        raise NotInstalled(f"Playwright {found} is installed, but {REQUIREMENTS.name} pins {pinned}")
    chosen = os.environ.get("CHROME_BINARY") or None
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, executable_path=chosen,
                                                  timeout=LAUNCH_SECONDS * 1000)
        except Exception as exc:
            if not chosen and "executable doesn't exist" in str(exc).lower():
                inside = os.environ["PLAYWRIGHT_BROWSERS_PATH"] == "0"
                raise NotInstalled("the browser for Playwright is not installed"
                                   + (f" inside {sys.prefix}" if inside else "")) from None
            raise StepFailed("the browser" + (" named by CHROME_BINARY" if chosen else "") + " did not start",
                             _why_not_started(exc)) from None
        try:
            yield browser
        finally:
            browser.close()


# Runs on the label just before the click, and decides when the click arrives: Playwright can wait up to
# CHANGE_SECONDS with the label it found, and a saved value that loads meanwhile would be clicked off.
_ONLY_WHEN_OFF_JS = """(label) => {
  if (!label.querySelector('input')) throw new Error('there is no checkbox in the label');
  const seen = {was: null};
  label.addEventListener('click', (event) => {
    const input = label.querySelector('input');
    // In its own click event a checkbox already shows the new value.
    if (input) seen.was = (event.target === input ? !input.checked : input.checked) ? 'on' : 'off';
    if (seen.was !== 'off') { event.preventDefault(); event.stopImmediatePropagation(); }
  }, {capture: true, once: true});  // once: the label then sends the checkbox a click of its own
  return seen;
}"""

_LOST = "the click did not arrive at the label"

# Failure evidence only; finding, reading and clicking use locators. Reads, never writes. Lightning
# pages can hold tokens in their source, so this lists chosen fields and never returns the markup.
_STRUCTURE_JS = """(roots) => {
  const rows = [];
  const walk = (node, depth) => {
    if (node.shadowRoot) walk(node.shadowRoot, depth);  // a Lightning component's content is in here
    for (const el of node.children || []) {
      if (rows.length >= 200) return;
      const tag = el.tagName.toLowerCase();
      if (tag === 'script' || tag === 'style') continue;
      if (tag.includes('-') || ['input', 'label', 'button', 'h1', 'h2', 'h3', 'p'].includes(tag)) {
        const box = el.getBoundingClientRect();
        const row = {depth, tag, box: [box.x, box.y, box.width, box.height].map(Math.round)};
        if (el.getAttribute('name')) row.name = el.getAttribute('name');
        if (el.dataset && el.dataset.name) row.data_name = el.dataset.name;
        if (tag === 'input') { row.on = el.checked; row.disabled = el.disabled; }
        else if (!el.children.length && el.innerText) row.text = el.innerText.trim();
        rows.push(row);
      }
      walk(el, depth + 1);
    }
  };
  roots.forEach((root) => walk(root, 0));
  return rows;
}"""
_COMPONENT_NAMES_JS = """() => {
  const names = new Set();
  const walk = (root) => root.querySelectorAll('*').forEach((el) => {
    if (el.tagName.includes('-')) names.add(el.tagName.toLowerCase());
    if (el.shadowRoot) walk(el.shadowRoot);
  });
  walk(document);
  return [...names].sort().slice(0, 300);
}"""


class SetupPage:
    """One browser page in one org. Every wait goes through ``_until``, which keeps the timeline."""

    def __init__(self, page, org, results, clock=time.monotonic, scratch_org=None):
        self.page = page
        self.org = org
        self.scratch_org = scratch_org  # CumulusCI's name of the org, only when it is a scratch org
        self.results = results
        self.clock = clock
        self.console = deque(maxlen=50)
        self.requests = deque(maxlen=50)
        self._row = None
        self._row_at = float("-inf")
        # Redacted before it is cut: half of a session value would not be recognised.
        page.on("console", lambda message: message.type == "error"
                and self.console.append(results.clean(message.text)[:300]))
        page.on("pageerror", lambda error: self.console.append(results.clean(str(error))[:300]))
        page.on("requestfailed", lambda request: self._request(request, request.failure))
        page.on("response", lambda response: response.status >= 400
                and self._request(response.request, response.status))

    def _request(self, request, problem):
        if "ERR_ABORTED" in str(problem):
            return  # a page change cancels whatever is still loading, dozens of requests each time
        self.requests.append({"method": request.method, "path": urlsplit(request.url).path, "problem": str(problem)})

    def _dismiss_prompt(self, _mask):
        """Click the "Dismiss" button on top of the mask, if there is one; a loading mask has none."""
        for button in reversed(self.page.locator("button:visible", has_text=re.compile(r"^\s*Dismiss\s*$")).all()):
            try:
                button.click(timeout=2000)  # refused when something covers the button
            except Exception:
                continue
            self.results.warn("Dismissed a Salesforce prompt that covered the page")
            return

    # ── reading the page ─────────────────────────────────────────────────────

    def _host(self):
        return (urlsplit(self.page.url).hostname or "").lower()  # never returned to a caller that logs

    def _title(self):
        try:
            return self.page.title().lower()
        except Exception:  # between two documents
            return ""

    def sample(self, control):
        """What the page shows now. Never fails: a page between two documents reads as loading."""
        page = self.page
        shown = {"domain": self._host().partition(".")[2]}
        try:
            component, state = page.locator(control.component), page.locator(control.state)
            shown["component"] = component.count()
            shown["content"] = any(text.strip() for text in component.all_inner_texts())
            shown["control"] = state.count()
            if shown["control"] == 1:
                shown["visible"] = state.is_visible()
                shown["enabled"] = state.is_enabled(timeout=500)
                shown["on"] = state.is_checked(timeout=500)
            shown["mask"] = page.locator("one-mask:visible").count()
            shown["spinner"] = page.locator("lightning-spinner:visible").count()
        except Exception as exc:
            shown["loading"] = type(exc).__name__
        return shown

    def _note(self, row):
        """Add ``row`` to the timeline when it differs from the last one, or after a second."""
        if row != self._row or self.clock() - self._row_at >= 1:
            self.results.row(row)
            self._row, self._row_at = row, self.clock()

    def _until(self, doing, control, seconds, done):
        """Poll until ``done(sample)`` is true; return that sample, or None when the time is up."""
        end = self.clock() + seconds
        while True:
            shown = self.sample(control)
            self._note({"doing": doing, "for": control.name, **shown})
            if "loading" not in shown and done(shown):
                return shown
            if self.clock() >= end:
                return None
            self.page.wait_for_timeout(POLL_MS)

    # ── opening pages ────────────────────────────────────────────────────────

    def sign_in(self, path):
        """Open Setup page ``path`` through a new session, and wait until the org serves it.

        A login page gets one new session. So does "Change Your Password", after a new password was set.
        """
        login_pages = 0
        while True:
            self._open_session(path)
            reached = self._reached(path)
            if reached == "setup":
                return
            if reached == "password":
                self.results.warn(f"Salesforce asks for a new password; running {TASK} once, then opening a new session")
                try:
                    set_password_once_more(self.scratch_org)
                except PasswordNotSet as exc:
                    raise StepFailed(str(exc), self.results.clean(exc.detail)) from None
                continue
            login_pages += 1
            if login_pages == 2:
                raise StepFailed("Salesforce still shows its login page. Check that the org is signed in, then rerun")
            self.results.warn("Salesforce showed its login page; opening a new session once")

    def _open_session(self, path):
        self.results.say(f"Opening {path} through an authenticated session (address not logged).")
        try:
            self.results.session_url = url = fetch_session_url(self.org, path)
        except RuntimeError as exc:  # already redacted
            raise StepFailed("the Salesforce CLI could not open the org", str(exc)) from None
        try:
            self.page.goto(url, wait_until="commit", timeout=PAGE_SECONDS * 1000)
        except Exception as exc:
            raise StepFailed(f"{path} could not be opened", self.results.clean(_first_line(exc))) from None

    def _reached(self, path):
        """"setup" on the Setup domain, "login" on a login page that stays, "password" when Salesforce asks
        for a new one; anything else fails.

        A new session passes through other domains, and through a complete page that Salesforce
        replaces a few seconds later, so only the final domain counts.
        """
        end, login_since = self.clock() + PAGE_SECONDS, None
        while self.clock() < end:
            title = self._title()
            self._note({"doing": "signing in", "domain": self._host().partition(".")[2], "title": title})
            if is_password_page(title):
                return "password"
            if "login" in title or "log in" in title:
                login_since = self.clock() if login_since is None else login_since
                if self.clock() - login_since >= LOGIN_SECONDS:
                    return "login"
            else:
                login_since = None
                if self._host().endswith(SETUP_DOMAIN):
                    return "setup"
            self.page.wait_for_timeout(POLL_MS)
        if urlsplit(self.page.url).path.startswith("/lightning/setup/"):
            self.results.warn("This org does not serve Setup from its Setup domain; continuing where it does")
            return "setup"
        raise StepFailed(f"{path} did not open within {PAGE_SECONDS} seconds")

    def open(self, path):
        """Open another Setup page in the session that is already signed in."""
        self.results.say(f"Opening {path}.")
        self._navigate(path, lambda: self.page.goto(f"https://{self._host()}{path}", wait_until="commit",
                                                    timeout=PAGE_SECONDS * 1000))

    def reload(self):
        self._navigate("the page", lambda: self.page.reload(wait_until="commit", timeout=PAGE_SECONDS * 1000))

    def _navigate(self, what, go):
        try:
            go()
        except Exception as exc:
            raise StepFailed(f"{what} could not be opened again", self.results.clean(_first_line(exc))) from None

    # ── controls ─────────────────────────────────────────────────────────────

    def read(self, control, expect_on=False):
        """Wait for ``control``, let its saved value load, and return True when it is on.

        A value that takes longer than ``SETTLE_SECONDS`` to load reads as off, so "off" is only what
        the page shows by now: ``turn_on`` looks again before it clicks. With ``expect_on`` the value
        gets up to ``CHANGE_SECONDS`` more.
        """
        self._find(control)
        self._until("settling", control, SETTLE_SECONDS, lambda shown: False)
        if expect_on:
            self._until("waiting for the saved value", control, CHANGE_SECONDS, lambda shown: shown.get("on"))
        end = self.clock() + PAGE_SECONDS
        while self.clock() < end:
            first = self.sample(control)
            self._until("settling", control, 1, lambda shown: False)
            second = self.sample(control)
            if "on" in first and first["on"] == second.get("on"):
                return first["on"]
        self.collect(control)
        raise StepFailed(f"{control.name} kept changing or disappearing while it was read")

    def _find(self, control):
        """Wait for ``control``. When it does not appear, keep the evidence and reload the page once."""
        for attempt in (1, 2):
            shown = self._until("waiting", control, PAGE_SECONDS, lambda shown: shown["control"] > 0)
            if shown:
                if shown["control"] != 1:
                    self.collect(control)
                    raise StepFailed(f"{control.name} matches {shown['control']} elements, so none was clicked")
                if attempt == 2:
                    self.results.warn(f"{control.name} appeared only after the page was reloaded; "
                                      "the first attempt's evidence is in result.json")
                return
            self.collect(control)
            if attempt == 1:
                self.results.say(f"{control.name} did not appear within {PAGE_SECONDS} seconds; reloading once.")
                self.reload()
        raise StepFailed(f"{control.name} did not appear within {PAGE_SECONDS} seconds, nor after a reload")

    def turn_on(self, control):
        """Click ``control`` once, unless it shows on by now. False when it was not clicked; else call ``wait_on``.

        True when it was clicked, None when it shows on and it cannot be told whether the click did that.

        A click on a switch whose saved value has just loaded would turn it off. So the value is looked
        at again here, and once more in the page when the click arrives.
        """
        shown = self._until("waiting to be enabled", control, CHANGE_SECONDS,
                            lambda shown: shown.get("enabled") or shown.get("on"))
        if not shown:
            self.collect(control)
            if "enabled" in self.sample(control):
                raise StepFailed(f"{control.name} is disabled, so it could not be turned on")
            raise StepFailed(f"{control.name} disappeared before it could be turned on")
        if shown["on"]:
            return self._loaded_late(control)
        # A Salesforce prompt ("Help Agent Now...") covers the page with a mask. Playwright calls the
        # handler when it finds the mask before the click, then waits for the mask to go. Only for the
        # click: a screenshot would wait for the mask too, and it is wanted with the mask in it.
        mask = self.page.locator("one-mask:visible").first
        self.page.add_locator_handler(mask, self._dismiss_prompt)
        try:
            was, problem = self._click(control)
        finally:
            self.page.remove_locator_handler(mask)
        if was == "off":
            self.results.say(f"{control.name}: clicked.")
            return True
        if was == "on":
            return self._loaded_late(control)
        if self.sample(control).get("on"):
            self.results.warn(f"{control.name} shows on by now, but it cannot be told whether a click did that: "
                              "the check in the page saw none")
            return None
        self.collect(control)
        raise StepFailed(f"the click on {control.name} did not go through", problem)

    def _click(self, control):
        """Click the label of ``control``; the page ignores the click when the switch is on by then.

        Returns what the switch was when the click arrived ("on", "off", or None when none arrived), and
        the problem, if any. What Playwright reports doesn't settle whether a click arrived: it can fail
        after one did, and succeed when the page drew the label again while the button was down.
        """
        end = self.clock() + CHANGE_SECONDS
        while True:
            seen, problem = None, ""
            try:
                # A real click on the label, as a person makes it. Playwright checks that exactly one
                # element matches and that nothing covers it; a forced click would skip the check.
                limit = max(1, end - self.clock()) * 1000
                label = self.page.locator(control.target).element_handle(timeout=limit)
                seen = label.evaluate_handle(_ONLY_WHEN_OFF_JS)
                label.click(timeout=limit)
            except Exception as exc:
                problem = self.results.clean(str(exc))[:2000]
            try:
                was = seen.evaluate("(seen) => seen.was") if seen else None
                if not was and not problem:
                    problem = _LOST
            except Exception:  # the page was replaced: go by Playwright, and by the value after the reload
                was = None if problem else "off"
            redrawn = problem == _LOST or "not attached" in problem
            # Never a second click on a switch that is on, even when no click was seen.
            if was or not redrawn or self.clock() >= end or self.sample(control).get("on"):
                return was, problem
            self.page.wait_for_timeout(POLL_MS)  # then once more, with the label as it is now

    def _loaded_late(self, control):
        self.results.warn(f"{control.name} showed off at first and on by the time of the click, so it was not clicked")
        return False

    def wait_on(self, control):
        """After the click: wait until ``control`` shows on, and give the change time to be saved."""
        changed = self._until("changing", control, CHANGE_SECONDS, lambda shown: shown.get("on"))
        self._until("saving", control, SAVE_SECONDS, lambda shown: False)
        if not changed:
            self.collect(control)
            raise StepFailed(f"{control.name} was clicked but did not turn on")

    # ── evidence ─────────────────────────────────────────────────────────────

    def collect(self, control):
        """Record what the page holds now. Its own problems are noted, never raised."""
        found = {"seconds": self.results.seconds(), "for": control.name, "page": self.sample(control),
                 "console_errors": list(self.console), "failed_requests": list(self.requests)}
        self.results.data["evidence"].append(found)
        try:
            component = self.page.locator(control.component)
            if component.count():  # all of them: the control may be in any one
                found["structure"] = component.evaluate_all(_STRUCTURE_JS)
                for row in found["structure"]:
                    if "text" in row:
                        row["text"] = self.results.clean(row["text"])[:120]
            else:
                found["components_on_page"] = self.page.evaluate(_COMPONENT_NAMES_JS)
            found["messages"] = self.page.locator(".toastMessage:visible, .slds-notify__content:visible").all_inner_texts()
            if self._host().endswith(SETUP_DOMAIN):  # never the sign-in or an intermediate page
                name = f"evidence_{len(self.results.data['evidence'])}.png"
                self.page.screenshot(path=str(self.results.folder / name))
                found["screenshot"] = name
        except Exception as exc:
            found["incomplete"] = _first_line(exc)


def turn_on_pages(page, results, pages):
    """Turn on each ``Control`` of ``pages``, a sequence of ``(path, controls)``, in that order.

    The first path is opened through a new session. A control that is already on is not clicked. Each
    control must read on after a reload of its page, and the earlier ones on the same page again at the
    end: a later change on the page could have turned one off.
    """
    for number, (path, controls) in enumerate(pages):
        if number:
            page.open(path)
        else:
            page.sign_in(path)
        rows = []
        for control in controls:
            row = {"name": control.name, "before": "on" if page.read(control) else "off", "clicked": False}
            rows.append(row)
            results.data["controls"].append(row)
            if row["before"] == "off":
                row["clicked"] = page.turn_on(control)
                if row["clicked"] is False:
                    row["before"] = "on"  # its saved value had not loaded when it was read
                else:
                    page.wait_on(control)
            if row["before"] == "on":
                results.say(f"{control.name}: already on.")
            page.reload()  # also what makes the page enable the next control
            _confirm(page, control, row)  # now, so that a lost change is not reported for the next control
            results.say(f"{control.name}: on after a reload.")
        for control, row in list(zip(controls, rows))[:-1]:
            _confirm(page, control, row)  # again: a later change on the page could have turned it off


def _confirm(page, control, row):
    row["after_reload"] = "on" if page.read(control, expect_on=True) else "off"
    if row["after_reload"] != "on":
        page.collect(control)
        raise StepFailed(f"{control.name} was not on after the page was reloaded")


def run_step(steps, org, folder, clock=time.monotonic, browser=open_browser, scratch_org=None):
    """Run ``steps(setup_page, results)`` in a new browser; write the results; return the exit code.

    ``scratch_org`` is for ``set_password_once_more``: CumulusCI's name of the org, if it is a scratch org."""
    results = Results(folder, clock)
    try:
        with browser() as started:
            results.data["browser"] = started.version
            context = started.new_context(viewport={"width": 1600, "height": 1000})
            steps(SetupPage(context.new_page(), org, results, clock, scratch_org), results)
        results.data["outcome"] = "passed"
        return 0
    except StepFailed as exc:
        results.data["failure"] = {"reason": str(exc), "detail": exc.detail}
    except Exception as exc:  # no step expected it; the place, not a traceback, which could quote the page
        at = traceback.extract_tb(exc.__traceback__)[-1]
        results.data["failure"] = {"reason": "the step stopped on an unexpected error",
                                   "detail": f"{_first_line(exc)} ({Path(at.filename).name}:{at.lineno})"}
    finally:
        results.save()
    failure = results.data["failure"]
    results.say(f"FAILED: {failure['reason']}." + (f"\n  {failure['detail']}" if failure["detail"] else ""))
    return 1


def check_installed():
    """Exit code for ``--check``: 0 when the browser starts, 3 when something must be installed, 4 when the
    browser that ``CHROME_BINARY`` names does not start, else 1."""
    try:
        with open_browser() as browser:
            print(f"Playwright {pinned_version()}, browser {browser.version}")
        return 0
    except NotInstalled as exc:
        print(exc)
        return 3
    except StepFailed as exc:
        print(f"{exc}: {exc.detail}" if exc.detail else exc)
        return 4 if os.environ.get("CHROME_BINARY") else 1
