#!/usr/bin/env python3
"""Offline tests for SalesforceAPI.py's wrapper around the shared sf token helper.

robot/rlm-base/resources/SalesforceAPI.py gets its instance URL and Bearer token
from ``scripts/sf_token.py`` (``org_auth``). The helper's own rules (the ``00D``
token check, the ``show-access-token`` fallback, and the no-leak rules) are
pinned in ``tests/script_tools/test_sf_token.py``. These cases pin only what the library adds:
it imports the helper from ``scripts/``, needs ORG_ALIAS, passes its timeout,
turns ``SfTokenError`` into the ``AssertionError`` Robot reports, and never puts
the token in a log record or an exception message.

`requests` and Robot Framework are stubbed in ``sys.modules`` before the
library loads, and ``org_auth`` or ``subprocess.run`` is replaced with a fake,
so no org is contacted and nothing beyond the stdlib is needed.

Run:  python tests/robot_resources/test_robot_salesforce_api_auth.py
"""
import importlib.util
import json
import logging
import os
import subprocess
import sys
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_HERE, "..", "..", "robot", "rlm-base", "resources", "SalesforceAPI.py")
_SCRIPTS = os.path.realpath(os.path.join(_HERE, "..", "..", "scripts"))

ALIAS = "rlm-base__beta"
INSTANCE = "https://example.my.salesforce.com"
# Sentinels, not real credentials: shaped like a token so the "00D" check
# accepts them, distinctive so a leak into any message is easy to spot.
TOKEN = "00DFAKEORGID0001!SENTINEL-TOKEN-DO-NOT-LEAK"
REDACTED = "[REDACTED] Use 'sf org auth show-access-token' to view."


class _FakeBuiltIn:
    alias = ALIAS

    def get_variable_value(self, name, default=None):
        return _FakeBuiltIn.alias if name == "${ORG_ALIAS}" else default


def _install_stubs():
    robot = types.ModuleType("robot")
    api = types.ModuleType("robot.api")
    deco = types.ModuleType("robot.api.deco")
    deco.keyword = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
    libraries = types.ModuleType("robot.libraries")
    builtin = types.ModuleType("robot.libraries.BuiltIn")
    builtin.BuiltIn = _FakeBuiltIn
    sys.modules.update({
        "robot": robot, "robot.api": api, "robot.api.deco": deco,
        "robot.libraries": libraries, "robot.libraries.BuiltIn": builtin,
        "requests": types.ModuleType("requests"),
    })


_install_stubs()
_spec = importlib.util.spec_from_file_location("SalesforceAPI", _SRC)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
sf_token = sys.modules["sf_token"]


# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

harness = Harness("robot salesforce api auth")
check = harness.check


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def _authenticate(fake_org_auth=None, fake_run=None):
    """Authenticate a fresh library with ``org_auth`` or ``subprocess.run`` faked.

    Returns ``(lib, error, log_messages)``; logs from the library and the helper
    are both captured.
    """
    capture = _Capture()
    loggers = (m._logger, sf_token._logger)
    for logger in loggers:
        logger.addHandler(capture)
        logger.setLevel(logging.DEBUG)
    original_auth, original_run = m.org_auth, sf_token.subprocess.run
    if fake_org_auth:
        m.org_auth = fake_org_auth
    if fake_run:
        sf_token.subprocess.run = fake_run
    lib = m.SalesforceAPI()
    error = None
    try:
        lib._ensure_authenticated()
    except AssertionError as exc:
        error = exc
    finally:
        m.org_auth, sf_token.subprocess.run = original_auth, original_run
        for logger in loggers:
            logger.removeHandler(capture)
    return lib, error, capture.messages


def _no_leak(label, error, logs):
    text = " ".join(logs) + (str(error) if error else "")
    check(f"{label}: token absent from logs and error", TOKEN not in text)


def test_helper_is_imported_from_scripts():
    print("test_helper_is_imported_from_scripts")
    check("org_auth is the shared helper's", m.org_auth is sf_token.org_auth)
    check("SfTokenError is the shared helper's", m.SfTokenError is sf_token.SfTokenError)
    check("helper loaded from the repo's scripts/",
          os.path.realpath(os.path.dirname(sf_token.__file__)) == _SCRIPTS, sf_token.__file__)
    check("the duplicate helpers are gone",
          not any(hasattr(m, name) for name in ("_looks_like_a_real_token", "_result_object"))
          and not hasattr(m.SalesforceAPI, "_fetch_access_token"))


def test_success_sets_auth_state():
    print("test_success_sets_auth_state")
    calls = []

    def fake(alias, timeout):
        calls.append((alias, timeout))
        return INSTANCE, TOKEN

    lib, error, logs = _authenticate(fake_org_auth=fake)
    check("no error", error is None, error)
    check("org_auth called once with ORG_ALIAS and REQUEST_TIMEOUT",
          calls == [(ALIAS, m.SalesforceAPI.REQUEST_TIMEOUT)], calls)
    check("token stored", lib._access_token == TOKEN)
    check("instance URL stored", lib._instance_url == INSTANCE, lib._instance_url)
    check("Bearer header carries token", lib._headers()["Authorization"] == f"Bearer {TOKEN}")
    check("neither the org nor its instance address is logged",
          not any(ALIAS in msg or INSTANCE in msg for msg in logs), logs)
    check("authentication is still announced", any("for the target org" in msg for msg in logs), logs)
    _no_leak("success", error, logs)


def test_sf_token_error_becomes_assertion_error():
    print("test_sf_token_error_becomes_assertion_error")
    message = f"sf org display failed for org '{ALIAS}' (rc=1): NoOrgFound"

    def fake(alias, timeout):
        raise m.SfTokenError(message)

    lib, error, logs = _authenticate(fake_org_auth=fake)
    check("raises AssertionError", isinstance(error, AssertionError), error)
    check("keeps the helper's message", error is not None and str(error) == message, error)
    check("SfTokenError not chained",
          error is not None and error.__cause__ is None and error.__suppress_context__, error)
    check("no partial auth state", lib._access_token is None and lib._instance_url is None)


def test_missing_org_alias():
    print("test_missing_org_alias")
    calls = []
    _FakeBuiltIn.alias = ""
    try:
        lib, error, logs = _authenticate(fake_org_auth=lambda *a, **k: calls.append(a))
    finally:
        _FakeBuiltIn.alias = ALIAS
    check("raises AssertionError", isinstance(error, AssertionError), error)
    check("names ORG_ALIAS", error is not None and "ORG_ALIAS" in str(error), error)
    check("helper not called", calls == [], calls)


def test_already_authenticated_skips_helper():
    print("test_already_authenticated_skips_helper")
    calls = []
    original = m.org_auth
    m.org_auth = lambda *a, **k: calls.append(a)
    try:
        lib = m.SalesforceAPI()
        lib._access_token, lib._instance_url = TOKEN, INSTANCE
        lib._ensure_authenticated()
    finally:
        m.org_auth = original
    check("no helper call when already authenticated", calls == [], calls)


def _completed(*, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(["sf"], returncode, stdout=stdout, stderr=stderr)


def _scripted(responses):
    calls, queue = [], list(responses)

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    return calls, fake_run


def test_through_the_real_helper():
    # One pass through the real helper with only sf faked: the redacted-token
    # fallback, and two failures whose sf output holds the token.
    print("test_through_the_real_helper")
    display = _completed(stdout=json.dumps(
        {"status": 0, "result": {"instanceUrl": INSTANCE + "/", "accessToken": REDACTED}}))
    show = _completed(stdout=json.dumps({"status": 0, "result": {"accessToken": TOKEN}}))
    calls, fake_run = _scripted([display, show])
    lib, error, logs = _authenticate(fake_run=fake_run)
    check("fallback: no error", error is None, error)
    check("fallback: show-access-token ran second",
          len(calls) == 2 and calls[1][:4] == ["sf", "org", "auth", "show-access-token"], calls)
    check("fallback: token and trimmed instance URL stored",
          (lib._instance_url, lib._access_token) == (INSTANCE, TOKEN))
    check("fallback: logged", any("show-access-token" in msg for msg in logs), logs)
    _no_leak("fallback", error, logs)
    for label, failure in (
        ("fallback fails with token on stdout", _completed(returncode=1, stdout=f"partial {TOKEN}")),
        ("fallback times out holding the token",
         subprocess.TimeoutExpired(cmd="sf", timeout=30, output=TOKEN)),
    ):
        calls, fake_run = _scripted([display, failure])
        lib, error, logs = _authenticate(fake_run=fake_run)
        check(f"{label}: raises AssertionError", isinstance(error, AssertionError), error)
        check(f"{label}: names the alias", error is not None and ALIAS in str(error), error)
        check(f"{label}: nothing chained",
              error is not None and error.__cause__ is None and error.__suppress_context__, error)
        _no_leak(label, error, logs)


def main():
    for test in (
        test_helper_is_imported_from_scripts,
        test_success_sets_auth_state,
        test_sf_token_error_becomes_assertion_error,
        test_missing_org_alias,
        test_already_authenticated_skips_helper,
        test_through_the_real_helper,
    ):
        test()
    return harness.finish()


if __name__ == "__main__":
    raise SystemExit(main())
