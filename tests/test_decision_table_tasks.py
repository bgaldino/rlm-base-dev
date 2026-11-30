#!/usr/bin/env python3
"""
Offline regression tests for the decision-table refresh path.

Every assertion here exists because the thing it checks was BROKEN and shipped, or —
in the flow-shape case — was broken in a draft and caught only by hand. None of it
needs an org or a CumulusCI install: both task modules degrade on ImportError, the
same property `tests/test_rlm_apex_file.py` relies on.

    python tests/test_decision_table_tasks.py

Modelled on `tests/test_rlm_apex_file.py`, which exists solely because
FileBasedAnonymousApexTask shipped with `salesforce_task = False`. That defect class
then recurred twice more in this feature, which is what this file is for.
"""
import importlib.util
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import yaml


def load_task_module(stem):
    """
    Load a module from `tasks/` by explicit file path.

    ⚠ Not `from tasks.x import y`. `tasks/` has no `__init__.py`, so it is an implicit
    namespace package whose `__path__` is recomputed dynamically — and once one task
    module has pulled CumulusCI in, `tasks.__path__` collapses to `[]` and any SECOND
    `tasks.*` import fails with ModuleNotFoundError even though `sys.path` and the cwd
    are unchanged. `tests/test_rlm_apex_file.py` never hits this because it imports a
    single task module. Loading by path sidesteps the resolution entirely.
    """
    path = REPO / "tasks" / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(f"_rlm_test_{stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

# The shared aggregator (tests/_harness.py) replaces this suite's own: it reports a raising driver,
# a run that stops early and a check after the summary, which this file's hand-built accounting
# was hardened against over eleven review rounds. `expected` keeps the exact count (completeness,
# not just completion): raise it when you add checks. 199 = the 200 checks left after the
# cumulusci.yml when: lint moved to tests/test_cumulusci_when_guards.py; the old terminal
# sentinel check is gone, since finish() is now what proves the run reached the end.
harness = Harness("decision-table task", expected=199)
check = harness.check


# ---------------------------------------------------------------------------
# Test doubles. Defined up front because checks in EVERY section below drive a
# task against them — an earlier version placed _CapturingLogger in section 3, so a
# section-1b check that used it raised NameError before it could assert anything.
# ---------------------------------------------------------------------------
class _SilentLogger:
    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    def error(self, *a, **k):
        pass


class _CapturingLogger:
    """
    Records what a task told the operator, per level.

    ⚠ Interpolate %-style args. Both task modules mix f-strings with lazy
    `logger.info("  %s (%d): %s", ut, len(dts), ...)` formatting, and capturing only the
    template would silently drop every value — a check on the rendered text would then be
    asserting against `%s` placeholders and passing for the wrong reason.
    """

    def __init__(self):
        self.infos = []
        self.warnings = []
        self.errors = []
        self.debugs = []

    @staticmethod
    def _render(msg, args):
        """
        Render exactly as stdlib logging does — including RAISING on a bad format.

        ⚠ Do NOT swallow the error. `LogRecord.getMessage()` is `msg % self.args` and raises
        on a mismatch; verified: `LogRecord(..., "Refresh queued for %d", ("A_Table",))`
        raises TypeError. Returning the raw template instead would let a malformed
        production call PASS a substring assertion, because the literal half of the template
        survives — `"Refresh queued for %d"` still contains "Refresh queued". A test double
        that is more forgiving than production hides exactly the bug it should surface.

        ⚠ Skipping interpolation when args is empty is stdlib behaviour, not a divergence:
        `LogRecord(..., "100%% sure", ())` renders "100%% sure" unchanged. Verified.
        """
        text = str(msg)
        return text % args if args else text

    def info(self, msg, *a, **k):
        self.infos.append(self._render(msg, a))

    def warning(self, msg, *a, **k):
        self.warnings.append(self._render(msg, a))

    def error(self, msg, *a, **k):
        self.errors.append(self._render(msg, a))

    def debug(self, msg, *a, **k):
        self.debugs.append(self._render(msg, a))


# ---------------------------------------------------------------------------
# 1. --org acceptance. Both classes rejected --org until 2026-07-27, so every
#    refresh silently ran against the CCI DEFAULT org (issue #320).
# ---------------------------------------------------------------------------
print("\n[1] salesforce_task is set on both decision-table task classes")

_manage = load_task_module("rlm_manage_decision_tables")
_refresh = load_task_module("rlm_refresh_decision_table")
ManageDecisionTables = _manage.ManageDecisionTables
RefreshDecisionTable = _refresh.RefreshDecisionTable
requested_names = _manage.requested_names

check("ManageDecisionTables.salesforce_task is True", ManageDecisionTables.salesforce_task is True)
check("RefreshDecisionTable.salesforce_task is True", RefreshDecisionTable.salesforce_task is True)

# The flag alone does NOT bring an OAuth refresh — only BaseSalesforceTask overrides
# _update_credentials. Both classes hit the REST API directly, so both must override it
# themselves or an expired token means "refreshed nothing, reported success".
#
# ⚠ INVOKE the hook, do not just assert the attribute exists. An existence check passes
# if the body is replaced with `pass`, which is materially the original defect.


# ⚠ Record an ORDERED event sequence, not two independent booleans. A pair of flags is
# satisfied by `with save_if_changed(): pass` followed by refresh_oauth_token() OUTSIDE the
# block — which defeats the whole point, since save_if_changed diffs the config on exit and
# would see nothing to persist. Only the ordering enter → refresh → exit proves the refresh
# happened inside the persistence context.
class _FakeOrgConfig:
    def __init__(self, events):
        self.events = events
        self.refreshed_with = None

    def refresh_oauth_token(self, keychain):
        self.refreshed_with = keychain
        self.events.append("refresh")

    def save_if_changed(self):
        outer = self

        class _Ctx:
            def __enter__(self_inner):
                outer.events.append("enter")

            def __exit__(self_inner, *exc):
                outer.events.append("exit")
                return False

        return _Ctx()


class _FakeProjectConfig:
    def __init__(self, keychain):
        self.keychain = keychain


def credentials_hook_events(cls):
    """Invoke _update_credentials against fakes and return (events, refreshed_with_keychain)."""
    events = []
    sentinel = object()
    task = object.__new__(cls)
    task.org_config = _FakeOrgConfig(events)
    task.project_config = _FakeProjectConfig(sentinel)
    cls._update_credentials(task)
    return events, task.org_config.refreshed_with is sentinel


# ⚠ GUARDED. An unguarded driver that raises aborts the module: the harness's exit hook reports
# that as ABORTED, but every check after it is lost. Measured: a raising driver stopped the run
# after 2 of 86 checks. A guard here turns that into a named FAIL and lets every later check run.
for cls in (ManageDecisionTables, RefreshDecisionTable):
    try:
        events, right_keychain = credentials_hook_events(cls)
        check(f"{cls.__name__}._update_credentials refreshes with the keychain", right_keychain)
        check(
            f"{cls.__name__} refreshes INSIDE save_if_changed (enter→refresh→exit)",
            events == ["enter", "refresh", "exit"],
            str(events),
        )
    except Exception as exc:
        check(f"{cls.__name__}._update_credentials refreshes with the keychain", False,
              f"driver raised {type(exc).__name__}: {exc}")

# ---------------------------------------------------------------------------
# 1b. The pinned-client invariant. Every operation must go through `_sf` so calls
#     use the PROJECT's api_version, not whatever the org has drifted up to. An
#     earlier version pinned only the refresh, leaving the query and the only
#     WRITE unpinned.
# ---------------------------------------------------------------------------
print("\n[1b] only the sanctioned fallback bypasses the pinned client")

_manage_src = (REPO / "tasks" / "rlm_manage_decision_tables.py").read_text()
_unpinned_uses = _manage_src.count("self.org_config.salesforce_client")

# ⚠ A TRIPWIRE, not a proof — scope the claim honestly. This counts one literal spelling, so
# it catches the single most probable regression (pasting `sf = self.org_config.salesforce_client`
# into a new operation, which is exactly how the round-2 defect arose) and nothing else.
# `getattr(self.org_config, "salesforce_client")`, binding `oc = self.org_config` first, or
# constructing Salesforce(...) inline all bypass it silently — measured. Real enforcement is an
# AST walk; this is the cheap 90%. The one sanctioned use is the LOGGED fallback inside
# _pinned_salesforce_client.
check(
    "only the pinned fallback spells out org_config.salesforce_client",
    _unpinned_uses == 1,
    f"found {_unpinned_uses} uses, expected 1",
)

# ⚠ Drive the fallback branch itself. That branch exists because of the round-4 finding that a
# silent degradation is "a fix that stops the damage but does not propagate the signal" — and
# until now the signal-propagation fix was the unverified part. Unreachable in this repo
# (api_version is pinned to a truthy "67.0"), which is exactly why it would rot unnoticed.
# This is also the first reader of _CapturingLogger.warnings.
try:
    _unpinned_task = object.__new__(ManageDecisionTables)
    _unpinned_task.logger = _CapturingLogger()
    _unpinned_task.project_config = type("_P", (), {"project__package__api_version": None})()
    _unpinned_task.org_config = type("_O", (), {"salesforce_client": "sentinel-client"})()
    _returned = ManageDecisionTables._pinned_salesforce_client(_unpinned_task)
    check(
        "an absent api_version pin WARNS instead of degrading silently",
        any("NOT pinned" in w for w in _unpinned_task.logger.warnings),
        str(_unpinned_task.logger.warnings),
    )
    check(
        "and still returns a usable client rather than None",
        _returned == "sentinel-client",
        repr(_returned),
    )
except Exception as exc:
    check("an absent api_version pin WARNS instead of degrading silently", False,
          f"driver raised {type(exc).__name__}: {exc}")

# ---------------------------------------------------------------------------
# 2. Name normalisation. A comma-separated CLI string used to become ONE name.
# ---------------------------------------------------------------------------
print("\n[2] requested_names (the shared helper behind the task's _option_names) splits, trims and rejects an all-blank list or the wrong type")

try:  # GUARDED — see the note in section 1
    check('"A,B,C" splits into three', requested_names("A,B,C", "x", ValueError) == ["A", "B", "C"])
    check('" A , B " trims', requested_names(" A , B ", "x", ValueError) == ["A", "B"])
    check("a real list passes through", requested_names(["A", "B"], "x", ValueError) == ["A", "B"])
    check("single name still works", requested_names("A", "x", ValueError) == ["A"])
except Exception as exc:
    check('"A,B,C" splits into three (and the 3 sibling requested_names checks)', False,
          f"driver raised {type(exc).__name__}: {exc}")

for bad, why in ((" , ", "all-blank string"), ([" ", ""], "all-blank list"), (5, "wrong type")):
    try:
        requested_names(bad, "x", ValueError)
        check(f"{why} raises", False, "no exception")
    except ValueError:
        check(f"{why} raises", True)
    except Exception as exc:
        check(f"{why} raises", False, f"raised {type(exc).__name__}, not ValueError: {exc}")

# ---------------------------------------------------------------------------
# 3. Boolean coercion. CCI hands CLI options through as strings, so "false" is
#    truthy and would silently select an incremental refresh.
# ---------------------------------------------------------------------------
print("\n[3] is_incremental coerces string CLI input")

def _flag_of(cls, name, value):
    """cls._option_flag on a bare task whose only option is name=value (todo 488: soql_utils.option_flag)."""
    task = object.__new__(cls)
    task.options = {name: value}
    return cls._option_flag(task, name)


try:  # GUARDED — see the note in section 1
    check('"false" -> False', _flag_of(ManageDecisionTables, "is_incremental", "false") is False)
    check('"true"  -> True', _flag_of(ManageDecisionTables, "is_incremental", "true") is True)
    check("False   -> False", _flag_of(ManageDecisionTables, "is_incremental", False) is False)
except Exception as exc:
    check('"false" -> False (and the 2 sibling _option_flag checks)', False,
          f"driver raised {type(exc).__name__}: {exc}")

# An uninterpretable value is refused, naming the option, as CumulusCI's process_bool_arg refuses it.
try:
    _flag_of(ManageDecisionTables, "is_incremental", "maybe")
    check("uninterpretable value raises", False, "returned instead of raising")
except Exception as exc:
    check("uninterpretable value raises", "is_incremental must be true or false" in str(exc), str(exc))

# ⚠ Exercise the TASK CALL SITES, not just the helper. Deleting the process_bool_arg
# call from either task leaves the three checks above green while "false" once again
# reaches the payload as a truthy string.


class _Recorder:
    """Captures the payload each task hands to its transport."""

    def __init__(self):
        self.payloads = []


def manage_payload_for(raw_value):
    rec = _Recorder()
    task = object.__new__(ManageDecisionTables)
    task.options = {"developer_names": "A_Table", "is_incremental": raw_value}
    task.logger = _SilentLogger()
    task.org_config = object()
    task._sf_client = object()
    task._refresh_single_decision_table = lambda sf, name, inc: (
        rec.payloads.append(inc) or {"isSuccess": True, "outputValues": {"Status": "Queued"}}
    )
    ManageDecisionTables._refresh_decision_tables(task)
    return rec.payloads[0]


def refresh_payload_for(raw_value):
    rec = _Recorder()
    task = object.__new__(RefreshDecisionTable)
    task.options = {"developerNames": "A_Table", "isIncremental": raw_value}
    task.logger = _SilentLogger()
    task._prep_runtime = lambda: None
    task._query_decision_table_statuses = lambda names: {
        name.lower(): {"DeveloperName": name, "Status": "Active"}
        for name in names}
    task._refresh_decision_table = lambda name, inc: rec.payloads.append(inc) or True
    RefreshDecisionTable._run_task(task)
    return rec.payloads[0]


for label, fn in (("ManageDecisionTables", manage_payload_for), ("RefreshDecisionTable", refresh_payload_for)):
    try:
        got_false = fn("false")
        got_true = fn("true")
        check(f'{label} sends real False for "false"', got_false is False, repr(got_false))
        check(f'{label} sends real True for "true"', got_true is True, repr(got_true))
    except Exception as exc:  # surface rather than silently skip
        check(f"{label} boolean call-site check ran", False, f"{type(exc).__name__}: {exc}")

# Both tasks read booleans through soql_utils.option_flag (todo 488), so neither keeps an offline
# process_bool_arg to drift, and an int behaves as in CumulusCI (2 and -1 are True) in both.
for mod_label, cls, opt in (("manage", ManageDecisionTables, "is_incremental"),
                            ("refresh", RefreshDecisionTable, "isIncremental")):
    try:  # GUARDED — see the note in section 1
        ok = (_flag_of(cls, opt, "false") is False and _flag_of(cls, opt, "true") is True
              and _flag_of(cls, opt, 0) is False and _flag_of(cls, opt, 2) is True and _flag_of(cls, opt, -1) is True
              and not hasattr(_manage if mod_label == "manage" else _refresh, "process_bool_arg"))
        check(f"{mod_label} _option_flag vocabulary matches CCI, ints included, with no fallback left", ok)
    except Exception as exc:
        check(f"{mod_label} _option_flag vocabulary matches CCI, ints included, with no fallback left", False,
              f"raised {type(exc).__name__}: {exc}")
    try:
        _flag_of(cls, opt, "maybe")
        check(f"{mod_label} _option_flag raises on an uninterpretable value", False, "returned")
    except Exception as exc:
        check(f"{mod_label} _option_flag raises on an uninterpretable value", f"{opt} must be true or false" in str(exc),
              str(exc))

# ---------------------------------------------------------------------------
# 3b. The status gate. Only an explicit Queued counts as accepted — everything
#     else, including a missing outputValues or an unrecognised value, is a
#     failure. Round 2 shipped "anything but Failed", which let the code's own
#     'Unknown' fallback claim a queue that never happened.
#
#     ⚠ Drive BOTH classes. Each carries its own copy of this gate, and the copy
#     in RefreshDecisionTable is the one every refresh_dt_* step of every build
#     runs. Exercising only the manual task left the build path's gate free to be
#     deleted with every check still green — which is the same shape as the
#     original defect, one level up.
# ---------------------------------------------------------------------------
print("\n[3b] the status gate accepts ONLY an explicit Queued — in BOTH classes")

STATUS_CASES = [
    ({"isSuccess": True, "outputValues": {"Status": "Queued"}}, True, "Queued"),
    ({"isSuccess": True, "outputValues": {"Status": "queued"}}, True, "queued (case)"),
    ({"isSuccess": True, "outputValues": {"Status": " Queued "}}, True, "Queued (whitespace)"),
    ({"isSuccess": True, "outputValues": {"Status": "Failed"}}, False, "Failed"),
    ({"isSuccess": True, "outputValues": {"Status": "Accepted"}}, False, "unrecognised status"),
    ({"isSuccess": True, "outputValues": {"Status": "   "}}, False, "whitespace-only Status"),
    ({"isSuccess": True, "outputValues": {}}, False, "missing Status"),
    ({"isSuccess": True}, False, "missing outputValues"),
    ({"isSuccess": False, "errors": [{"message": "nope"}]}, False, "isSuccess False"),
    # ⚠ A failure carrying NO details. Every other negative case leaves a second error line
    # behind (the per-error loop), which masks the build path's generic failure line: downgrade
    # that line to a warning and those cases still see an error and stay green. This shape has
    # nothing else to log, so it is the only case that holds the generic line in place.
    ({"isSuccess": False}, False, "isSuccess False, no error details"),
]

QUEUE_FAILURE_MESSAGE = "Failed to queue a refresh"


def manage_result_for(response):
    """
    Drive ManageDecisionTables._refresh_decision_tables; return (logger, counted_a_queue).

    ⚠ Assert on the REASON, not merely that something raised. A bare
    `except Exception: return False` returns the expected answer for every not-queued case
    even when the method is broken outright — an AttributeError from a renamed internal
    reads exactly like a working fail-closed gate, so most of these checks would pass under
    a total breakage. Anything that is not the queue-failure exception is re-raised for the
    caller to record as a FAIL.

    ⚠ Returns the logger as well as the verdict, and the caller asserts on BOTH. An earlier
    version discarded the log entirely, so the manual task could announce a queue for the
    wrong table with a fabricated status and every check stayed green — the same hole round 6
    closed on the build path, left open on this one. That asymmetry is this branch's most
    persistent shape: fix one class, leave the sibling lying.
    """
    task = object.__new__(ManageDecisionTables)
    task.options = {"developer_names": "A_Table", "is_incremental": False}
    logger = _CapturingLogger()
    task.logger = logger
    task.org_config = object()
    task._sf_client = object()
    task._refresh_single_decision_table = lambda sf, name, inc: response
    try:
        ManageDecisionTables._refresh_decision_tables(task)
        return logger, True  # no raise => fail_count was 0 => it counted a queue
    except Exception as exc:
        if QUEUE_FAILURE_MESSAGE not in str(exc):
            raise
        return logger, False


def refresh_logs_for(response):
    """
    Drive the BUILD PATH gate — RefreshDecisionTable._refresh_decision_table — and return
    everything it told the operator.

    That method returns the verdict rather than raising on a refused request (it raises only
    on a response of an unexpected type, which _run_task catches): _run_task decides, after
    setting aside tables that are missing or inactive in the org (section 3c). So here the
    verdict is observable through the log and the return value. Asserting on error PRESENCE rather than on wording
    keeps the verdict check alive when the message is reworded — which this branch has now
    done twice.

    ⚠ Returns the whole logger, not just `errors`. An earlier version returned the error
    list alone, so the success path was never asserted at all: deleting the queued
    `logger.info` outright broke ZERO checks, and every refresh_dt_* step of every build
    would have run in total silence with the suite still green. Capturing a field and never
    reading it is not coverage.
    """
    task = object.__new__(RefreshDecisionTable)
    logger = _CapturingLogger()
    task.logger = logger
    task._build_url_and_headers = lambda endpoint: ("https://example.invalid/x", {})
    task._make_request = lambda method, url, **kwargs: response
    RefreshDecisionTable._refresh_decision_table(task, "A_Table", False)
    return logger


for response, should_queue, label in STATUS_CASES:
    verdict = "queued" if should_queue else "NOT queued"

    manage_label = f"ManageDecisionTables treats {label} as {verdict}"
    try:
        manage_logs, got = manage_result_for(response)
        check(manage_label, got is should_queue, f"counted queued={got}")

        # ⚠ Symmetric with the build path below. Round 6 pinned the announcement on
        # RefreshDecisionTable and left this class asserting nothing about its own log, so it
        # could announce a queue for the wrong table with a fabricated status and stay green.
        # Both classes now get the same two checks.
        manage_announced = any("Refresh queued" in m for m in manage_logs.infos)
        check(
            f"ManageDecisionTables announces a queue for {label} ONLY when it queued",
            manage_announced is should_queue,
            f"announced={manage_announced} infos={manage_logs.infos}",
        )
        if should_queue:
            manage_status = ((response.get("outputValues") or {}).get("Status") or "").strip()
            check(
                f"the manage {label} announcement names the table and the rendered status",
                any("A_Table" in m and f"Status: {manage_status}" in m for m in manage_logs.infos),
                str(manage_logs.infos),
            )
    except Exception as exc:
        check(manage_label, False, f"unexpected {type(exc).__name__}: {exc}")

    refresh_label = f"RefreshDecisionTable treats {label} as {verdict}"
    try:
        logs = refresh_logs_for(response)
        check(refresh_label, (not logs.errors) is should_queue, f"errors={logs.errors}")

        # ⚠ Assert the ANNOUNCEMENT for EVERY case, not only the queued ones. Silence is
        # indistinguishable from acceptance if only errors are read — but so is noise:
        # checking the announcement only when should_queue leaves a regression that logs
        # "Refresh queued" unconditionally, or from the FAILURE branch, entirely green. Its
        # error still satisfies the verdict check above and its contradictory success line is
        # never inspected. That is the dangerous direction — a failed request claiming a queue.
        announced = any("Refresh queued" in m for m in logs.infos)
        check(
            f"RefreshDecisionTable announces a queue for {label} ONLY when it queued",
            announced is should_queue,
            f"announced={announced} infos={logs.infos}",
        )
        # ⚠ Pin the CONTENT, not a literal prefix. "Refresh queued" is eight characters of
        # boilerplate: a message naming the wrong table with the status interpolation deleted
        # satisfies it. The expected status is the fixture's own value stripped — deriving it
        # from the response rather than re-implementing the production fallback.
        if should_queue:
            expected_status = ((response.get("outputValues") or {}).get("Status") or "").strip()
            check(
                f"the {label} announcement names the table and the rendered status",
                any("A_Table" in m and f"Status: {expected_status}" in m for m in logs.infos),
                str(logs.infos),
            )
    except Exception as exc:
        check(refresh_label, False, f"unexpected {type(exc).__name__}: {exc}")

# ⚠ The 'Unknown' sentinel must be applied AFTER the strip. '   ' is truthy, so an
# `or 'Unknown'` placed before .strip() never fires and the operator message renders a
# blank where the status belongs — at the exact moment the gate is trying to explain
# itself. Both classes normalise identically; this pins the rendering, not just the verdict.
#
# ⚠ GUARDED, like every other driver call. `_render` raises on a bad format (deliberately —
# it matches LogRecord.getMessage()), and an unguarded driver at module level turns that raise
# into an abort that silently drops every check below it. Measured: one malformed log call on a
# driven path stopped the run at 60 of 71, and the 11 lost were the entire flow-shape section —
# the checks guarding the very wiring defect this branch exists to fix.
try:
    blank_status_errors = refresh_logs_for({"isSuccess": True, "outputValues": {"Status": "   "}}).errors
    check(
        "a whitespace-only Status renders as Unknown, not blank",
        bool(blank_status_errors) and "Unknown" in blank_status_errors[0],
        str(blank_status_errors),
    )
except Exception as exc:
    check("a whitespace-only Status renders as Unknown, not blank", False,
          f"driver raised {type(exc).__name__}: {exc}")

# ⚠ The two classes carry SEPARATE copies of the async guidance, and "the build path and the
# manual path said different things" was round 2's top finding. A comment saying they must not
# drift is prose; this holds them.
#
# ⚠ Compare the WHOLE guidance clause on the RENDERED message, not a prefix in the source. A
# prefix check stops before the part that was corrected twice — flip one class to say a
# POST-refresh verdict and the shared opening survives in both files, so a check labelled
# "byte-identical" stays green while the two messages contradict each other. Rendering also
# sidesteps source line-wrapping, which is not a semantic difference.
GUIDANCE_START = "Completion is asynchronous"
_QUEUED = {"isSuccess": True, "outputValues": {"Status": "Queued"}}


def _guidance(logger):
    """Return the guidance clause of the first info line that carries it, else None."""
    for message in logger.infos:
        _, marker, tail = message.partition(GUIDANCE_START)
        if marker:
            return marker + tail
    return None


# ⚠ GUARDED — see the note above the whitespace driver. These two calls previously sat bare at
# module level, so a `_render` raise here aborted the file and took the whole flow-shape section
# with it.
try:
    _manage_guidance = _guidance(manage_result_for(_QUEUED)[0])
    _refresh_guidance = _guidance(refresh_logs_for(_QUEUED))
    check(
        "both classes render byte-identical async guidance",
        _manage_guidance is not None and _manage_guidance == _refresh_guidance,
        f"manage={_manage_guidance!r} refresh={_refresh_guidance!r}",
    )
except Exception as exc:
    check("both classes render byte-identical async guidance", False,
          f"driver raised {type(exc).__name__}: {exc}")

# ---------------------------------------------------------------------------
# 3c. Missing vs failed. The build path used to exit 0 whatever happened. It now
#     skips a configured table that is absent or inactive in the org (a list/org
#     mismatch: refresh_dt_default_pricing runs unconditionally) and fails only
#     when an ACTIVE table does not queue. Todo 49, Part 3.
# ---------------------------------------------------------------------------
print("\n[3c] the build path skips missing/inactive tables and fails on a real refresh failure")


def run_partition(names, statuses, queued, incremental=False, raises=()):
    """Drive RefreshDecisionTable._run_task; return (attempted, logger, raised message or None).

    `statuses` maps an org DeveloperName to its Status, keyed the way the real query returns
    it (lowercased); a name in `raises` makes the refresh call throw."""
    attempted = []
    task = object.__new__(RefreshDecisionTable)
    task.options = {"developerNames": names, "isIncremental": incremental}
    logger = _CapturingLogger()
    task.logger = logger
    task._prep_runtime = lambda: None
    task._query_decision_table_statuses = lambda requested: {
        name.lower(): {"DeveloperName": name, "Status": status}
        for name, status in statuses.items()}

    def refresh(name, inc):
        attempted.append(name)
        if name in raises:
            raise RuntimeError("connection reset")
        return name in queued

    task._refresh_decision_table = refresh
    try:
        RefreshDecisionTable._run_task(task)
        return attempted, logger, None
    except Exception as exc:
        return attempted, logger, str(exc)


try:
    attempted, logs, raised = run_partition(
        "Live_A,Gone_B,Off_C", {"Live_A": "Active", "Off_C": "Inactive"}, {"Live_A"})
    check("only the active table is attempted", attempted == ["Live_A"], str(attempted))
    check("a missing or inactive table does not fail the task", raised is None, str(raised))
    check("the missing table is reported", any("Gone_B" in m for m in logs.warnings), str(logs.warnings))
    check("the inactive table is reported with its status",
          any("Off_C (Inactive)" in m for m in logs.warnings), str(logs.warnings))

    attempted, logs, raised = run_partition(
        "Live_A,Live_B", {"Live_A": "Active", "Live_B": "Active"}, {"Live_A"})
    check("an active table that does not queue fails the task", raised is not None)
    check("the failure names the table, and only it",
          raised is not None and "Live_B" in raised and "Live_A" not in raised, str(raised))
    check("a failure does not stop the tables after it", attempted == ["Live_A", "Live_B"], str(attempted))

    attempted, logs, raised = run_partition("Gone_A", {}, set())
    check("nothing in the org: skipped, not failed", raised is None and attempted == [], str(raised))

    attempted, logs, raised = run_partition("Live_A,Live_A", {"Live_A": "Active"}, {"Live_A"})
    check("a name listed twice is refreshed once", attempted == ["Live_A"], str(attempted))

    attempted, logs, raised = run_partition(
        "Live_B,Live_A,live_b", {"Live_A": "Active", "Live_B": "Active"}, {"Live_A", "Live_B"})
    check("de-duplication keeps the configured order", attempted == ["Live_B", "Live_A"], str(attempted))

    attempted, logs, raised = run_partition("live_a,LIVE_A", {"Live_A": "Active"}, {"Live_A"})
    check("a name differing only in case is found, refreshed once, under the org's spelling",
          attempted == ["Live_A"] and raised is None, f"{attempted} {raised}")

    attempted, logs, raised = run_partition(
        "Live_A,Live_B", {"Live_A": "Active", "Live_B": "Active"}, {"Live_B"}, raises={"Live_A"})
    check("an exception on one table does not abandon the next, and fails the task",
          attempted == ["Live_A", "Live_B"] and raised is not None and "Live_A" in raised,
          f"{attempted} {raised}")

    # Release 264 does not consult IsIncrementalSyncEnabled, so an incremental request is
    # sent for every active table rather than refused.
    attempted, logs, raised = run_partition(
        "On_A,Off_B", {"On_A": "Active", "Off_B": "Active"}, {"On_A", "Off_B"}, incremental=True)
    check("an incremental request is sent for every active table, not refused",
          attempted == ["On_A", "Off_B"] and raised is None, f"{attempted} {raised}")
except Exception as exc:
    check("partition checks ran", False, f"{type(exc).__name__}: {exc}")

# The status query must fail loudly: without it a missing table looks like a failure.
try:
    task = object.__new__(RefreshDecisionTable)
    task._build_url_and_headers = lambda endpoint: ("https://example.invalid/" + endpoint, {})
    seen = {}
    task._make_request = lambda method, url, **kw: seen.update(method=method, url=url, **kw) or None
    try:
        RefreshDecisionTable._query_decision_table_statuses(task, ["A"])
        check("a failed status query raises", False, "returned")
    except Exception as exc:
        check("a failed status query raises", "DecisionTable" in str(exc), str(exc))
    task._make_request = lambda method, url, **kw: seen.update(method=method, url=url, **kw) or {
        "records": [{"DeveloperName": "A", "Status": "Active"}]}
    got = RefreshDecisionTable._query_decision_table_statuses(task, ["A", "O'Brien", "B\\C"])
    check("the status query keys records by lowercased DeveloperName",
          list(got) == ["a"] and got["a"]["Status"] == "Active", str(got))
    soql = (seen.get("params") or {}).get("q", "")
    check("the status query is a GET on the query endpoint with quotes and backslashes escaped",
          seen.get("method") == "get" and seen.get("url", "").endswith("/query")
          and "'O\\'Brien'" in soql and "'B\\\\C'" in soql,
          f"{seen.get('method')} {seen.get('url')} {soql}")
except Exception as exc:
    check("status query checks ran", False, f"{type(exc).__name__}: {exc}")

# _refresh_decision_table's return value is what _run_task counts, so pin it to the gate.
for response, should_queue, label in STATUS_CASES:
    try:
        task = object.__new__(RefreshDecisionTable)
        task.logger = _CapturingLogger()
        task._build_url_and_headers = lambda endpoint: ("https://example.invalid/x", {})
        task._make_request = lambda method, url, **kwargs: response
        got = RefreshDecisionTable._refresh_decision_table(task, "A_Table", False)
        check(f"_refresh_decision_table returns {should_queue} for {label}", got is should_queue, repr(got))
    except Exception as exc:
        check(f"_refresh_decision_table returns {should_queue} for {label}", False, f"{type(exc).__name__}: {exc}")

# A dropped connection is retried, not counted as a failure; one that never recovers raises.
try:
    class _ConnErr(Exception):
        pass

    class _Resp:
        ok = True

        def json(self):
            return {"records": []}

    class _FakeRequests:
        class exceptions:
            ConnectionError = _ConnErr
            Timeout = _ConnErr

        def __init__(self, failures):
            self.failures, self.calls = failures, 0

        def request(self, method, url, **kwargs):
            self.calls += 1
            if self.calls <= self.failures:
                raise _ConnErr("Connection reset by peer")
            return _Resp()

    real_requests, real_sleep = _refresh.requests, _refresh.time.sleep
    _refresh.time.sleep = lambda seconds: None
    try:
        task = object.__new__(RefreshDecisionTable)
        task.logger = _CapturingLogger()
        _refresh.requests = _FakeRequests(failures=_refresh.CONNECTION_ATTEMPTS - 1)
        got = RefreshDecisionTable._make_request(task, "post", "https://example.invalid/x")
        check("a dropped connection is retried until it succeeds",
              got == {"records": []} and _refresh.requests.calls == _refresh.CONNECTION_ATTEMPTS,
              f"{got} calls={_refresh.requests.calls}")
        _refresh.requests = _FakeRequests(failures=_refresh.CONNECTION_ATTEMPTS)
        try:
            RefreshDecisionTable._make_request(task, "post", "https://example.invalid/x")
            check("a connection that never recovers raises", False, "returned")
        except _ConnErr:
            check("a connection that never recovers raises",
                  _refresh.requests.calls == _refresh.CONNECTION_ATTEMPTS, f"calls={_refresh.requests.calls}")
    finally:
        _refresh.requests, _refresh.time.sleep = real_requests, real_sleep
except Exception as exc:
    check("connection retry checks ran", False, f"{type(exc).__name__}: {exc}")

# Issue 351: the action input is isDecisionTableIncremental. The action ignores an unknown
# key, so the old isIncremental ran every incremental request as a full refresh.
try:
    sent = {}
    task = object.__new__(RefreshDecisionTable)
    task.logger = _CapturingLogger()
    task._build_url_and_headers = lambda endpoint: ("https://example.invalid/x", {})
    task._make_request = lambda method, url, **kwargs: sent.update(kwargs["json"]["inputs"][0]) or _QUEUED
    RefreshDecisionTable._refresh_decision_table(task, "A_Table", True)
    check("RefreshDecisionTable sends isDecisionTableIncremental, not isIncremental",
          sent.get("isDecisionTableIncremental") is True and "isIncremental" not in sent, str(sent))

    class _Sf:
        def restful(self, endpoint, method=None, json=None):
            sent.clear()
            sent.update(json["inputs"][0])
            return [_QUEUED]

    task = object.__new__(ManageDecisionTables)
    ManageDecisionTables._refresh_single_decision_table(task, _Sf(), "A_Table", True)
    check("ManageDecisionTables sends isDecisionTableIncremental, not isIncremental",
          sent.get("isDecisionTableIncremental") is True and "isIncremental" not in sent, str(sent))

    # The manual task sends an incremental request for every table, not refusing any.
    attempted = []
    task = object.__new__(ManageDecisionTables)
    task.options = {"developer_names": "On_A,Off_B", "is_incremental": True}
    task.logger = _CapturingLogger()
    task.org_config = object()
    task._sf_client = object()
    task._refresh_single_decision_table = lambda sf, name, inc: attempted.append((name, inc)) or _QUEUED
    ManageDecisionTables._refresh_decision_tables(task)
    check("ManageDecisionTables sends an incremental request for every table",
          attempted == [("On_A", True), ("Off_B", True)], str(attempted))
except Exception as exc:
    check("incremental key checks ran", False, f"{type(exc).__name__}: {exc}")

# Both modes' guidance, in both modules, identical. In 264 a full request can run as an
# incremental, so BOTH modes must name both stamps.
try:
    for inc in (False, True):
        check(f"both modules carry the same guidance (incremental={inc})",
              _manage.queued_guidance(inc) == _refresh.queued_guidance(inc))
    for inc in (False, True):
        g = _refresh.queued_guidance(inc)
        check(f"guidance names both stamps (incremental={inc})",
              "LastIncrementalSyncDate" in g and "LastSyncDate" in g and "later of the two" in g, g)
except Exception as exc:
    check("guidance checks ran", False, f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------------------
# 4. Flow shape. A draft of this very change created a duplicate step key, and
#    YAML silently kept the last one — deleting refresh_dt_commerce from the flow.
#    Caught by hand once; this is what catches it next time.
# ---------------------------------------------------------------------------
print("\n[4] refresh_all_decision_tables step keys are contiguous and complete")

with open(REPO / "cumulusci.yml") as fh:
    cci = yaml.safe_load(fh)

declared_flags = set(cci["project"]["custom"])
steps = cci["flows"]["refresh_all_decision_tables"]["steps"]
keys = sorted(steps)
check("step keys are 1..N contiguous", keys == list(range(1, len(keys) + 1)), str(keys))

tasks_in_flow = {s.get("task") for s in steps.values()}
for required in ("refresh_dt_default_pricing", "refresh_dt_commerce", "refresh_dt_prm_pricing"):
    check(f"{required} present in the flow", required in tasks_in_flow)

# refresh_dt_default_pricing was referenced by NO flow at all, which is why
# StandardTax was never refreshed in any build. It must stay unconditional.
default_pricing = [s for s in steps.values() if s.get("task") == "refresh_dt_default_pricing"]
check(
    "refresh_dt_default_pricing has no when: guard",
    bool(default_pricing) and "when" not in default_pricing[0],
)

# A TSO ships the Commerce tables regardless of the commerce flag.
#
# ⚠ EVALUATE the expression across all four combinations. Asserting that the string
# merely contains "commerce" and "tso" passes for `commerce AND tso`, which would
# re-break the exact tso=true/commerce=false build the fix protects while leaving this
# check green.
commerce = [s for s in steps.values() if s.get("task") == "refresh_dt_commerce"]
when = commerce[0].get("when", "") if commerce else ""


# ⚠ CumulusCI evaluates `when:` with **Jinja2**, not Python — `cumulusci/core/flowrunner.py`
# builds an ImmutableSandboxedEnvironment (:71, :89) and calls compile_expression (:515).
# Use that engine when it is importable so the check is faithful. Python `eval` is the
# fallback, and the two differ in a way that matters: Jinja2 resolves an unknown attribute
# to a falsy Undefined and raises nothing, while `eval` raises AttributeError. The
# unknown-flag check below closes that gap in BOTH engines, which is why it is not optional.
try:
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    _jinja_env = ImmutableSandboxedEnvironment()
except ImportError:  # jinja2 ships with CumulusCI; absent in the bare offline environment
    _jinja_env = None


def _flag_ctx(commerce_flag, tso_flag):
    """
    A project_config stand-in carrying EVERY declared flag, defaulting False.

    ⚠ Every flag, not only the two under test. Populate just commerce and tso and a THIRD
    flag added to the gate is Undefined under Jinja2 — falsy, silently ignored, truth table
    unchanged, check still PASSES — while the offline eval fallback raises AttributeError.
    Same edit, opposite verdicts, and the faithful engine is the one that waves it through.
    Declaring them all makes both engines agree; the exact-flag-set check below then catches
    the edit in either environment.
    """
    class _Custom:
        pass

    custom = _Custom()
    for flag in declared_flags:
        setattr(custom, f"project__custom__{flag}", False)
    setattr(custom, "project__custom__commerce", commerce_flag)
    setattr(custom, "project__custom__tso", tso_flag)
    return custom


def evaluate_when(expr, commerce_flag, tso_flag):
    """
    Evaluate a cumulusci `when:` expression, in CCI's engine where available.

    ⚠ The `eval` is not an injection surface: `expr` is read from this repository's own
    cumulusci.yml, `__builtins__` is stripped, and the only name in scope is the local
    flag stand-in. It is the offline fallback for Jinja2, nothing more.
    """
    ctx = _flag_ctx(commerce_flag, tso_flag)
    if _jinja_env is not None:
        return bool(_jinja_env.compile_expression(expr)(project_config=ctx))
    return bool(eval(expr, {"__builtins__": {}}, {"project_config": ctx}))  # noqa: S307


engine = "jinja2 (CCI's own)" if _jinja_env is not None else "eval fallback — jinja2 absent"
expected = {(False, False): False, (False, True): True, (True, False): True, (True, True): True}
if not when:
    check("refresh_dt_commerce has a when: expression", False, "step absent or unguarded")
else:
    try:  # GUARDED — an uncompilable when: would otherwise abort the whole module here
        actual = {pair: evaluate_when(when, *pair) for pair in expected}
        check(
            f"refresh_dt_commerce truth table is commerce OR tso [{engine}]",
            actual == expected,
            f"{when} -> {actual}",
        )
    except Exception as exc:
        check(f"refresh_dt_commerce truth table is commerce OR tso [{engine}]", False,
              f"evaluating {when!r} raised {type(exc).__name__}: {exc}")
    # ⚠ Pin the OPERAND SET as well as the truth table. A third flag ORed into the gate
    # leaves all four rows unchanged — it only ever widens the condition — so the truth
    # table alone cannot see it. This check is engine-independent and sees it immediately.
    check(
        "the refresh_dt_commerce gate references exactly commerce and tso",
        set(re.findall(r"project__custom__(\w+)", when)) == {"commerce", "tso"},
        when,
    )

# ⚠ The one thing Jinja2 swallows silently is a flag name that does not exist: it is
# Undefined, therefore falsy, therefore the step never runs — and nothing errors. That is
# bit-for-bit the bug this branch exists to fix, so a typo in any `when:` would reintroduce
# it invisibly. Checked by name against the real flag list, which needs no engine at all.
#
# ⚠ Match the WHOLE reference, not just `project__custom__<name>`. A malformed PREFIX —
# `project__custom_rating`, one underscore short — produces no match for the narrow pattern,
# so an unknown-flag scan finds nothing to complain about and the typo sails through as a
# falsy Undefined. Extracting every `<namespace>.<attribute>` and requiring project_config
# attributes to be exactly `project__custom__<declared flag>` closes that hole.
#
# ⚠ Scanned across EVERY flow, not just this one. The marginal cost is one extra loop and
# widening it is what found the psg_debug defect below on the first run.
# ⚠ Validate the COMPLETE org_config reference, not just the namespace. Allowlisting
# `org_config` wholesale lets `org_config.scrtch` through — and CCI's OrgConfig resolves an
# unknown attribute to None rather than raising, so under Jinja2 that typo is falsy and the
# guarded step is silently skipped. That is bit-for-bit the defect class this check exists to
# catch, just in the other namespace. Verified live 2026-07-27: `org_config.scrtch` -> None.
# CumulusCI puts exactly two names in the when: context (flowrunner.py:511-513), and these are
# the only org_config attributes the repo uses; a static set needs no CumulusCI import, so the
# offline suite stays offline.
# The repo-wide cumulusci.yml when: guard lint that used to follow here is now
# tests/test_cumulusci_when_guards.py (todo 568).

# ---------------------------------------------------------------------------
# 5. Operator-facing text must not contradict the flow.
# ---------------------------------------------------------------------------
print("\n[5] the Commerce task description reflects the tso gate")

desc = cci["tasks"]["refresh_dt_commerce"]["description"]
check("description mentions tso", "tso" in desc.lower(), desc)

# ---------------------------------------------------------------------------
# 6. validate_lists attributes a missing list entry to the flag that gates its list
#    (pack 071). The gate is read from the flow steps, so it can't drift from them.
# ---------------------------------------------------------------------------
print("\n[6] validate_lists derives each list's gate from the flows")

_anchor_gates = _manage._anchor_gates
_evaluate_when = _manage._evaluate_when
_custom = cci["project"]["custom"]

_commerce_gates = _anchor_gates(cci, _custom["dt_commerce_decision_tables"])
check("the commerce list is gated by refresh_dt_commerce's step in refresh_all_decision_tables",
      [(g["flow"], g["task"]) for g in _commerce_gates] == [("refresh_all_decision_tables", "refresh_dt_commerce")],
      _commerce_gates)
check("its gate is the step's when: (commerce or tso)",
      _commerce_gates and "commerce" in (_commerce_gates[0]["when"] or "") and "tso" in (_commerce_gates[0]["when"] or ""),
      _commerce_gates)
_default_gates = _anchor_gates(cci, _custom["dt_default_pricing_decision_tables"])
check("the default-pricing list runs unconditionally",
      bool(_default_gates) and all(g["when"] is None for g in _default_gates), _default_gates)
_unattributed = [a for a in _custom if a.startswith("dt_") and a.endswith("_decision_tables")
                 and not _anchor_gates(cci, _custom[a])]
check("every dt_*_decision_tables list is used by some flow step", not _unattributed, _unattributed)

# Matching is by the names, in any order, and a step can carry the list itself.
_synthetic = {
    "tasks": {"t1": {"options": {"developerNames": ["B", "A"]}}},
    "flows": {"f": {"steps": {
        1: {"task": "t1", "when": "x"},
        2: {"task": "other", "options": {"developer_names": ["A", "B"]}},
        3: {"task": "unrelated"},
    }}},
}
check("a list matches regardless of order, at task or step level",
      [(g["step"], g["task"]) for g in _anchor_gates(_synthetic, ["A", "B"])] == [(1, "t1"), (2, "other")],
      _anchor_gates(_synthetic, ["A", "B"]))
check("an unconditional step evaluates True", _evaluate_when(None, object(), None) is True)

# A real when:, through CumulusCI's own evaluator where it is installed. Without it the
# function must say "can't tell" (None), never a verdict.
try:
    import cumulusci.core.flowrunner  # noqa: F401
    _have_cci = True
except ImportError:
    _have_cci = False
if not _have_cci:
    print("  SKIP  CumulusCI not installed: the next check only proves the offline None, not the evaluation")
_when = "project_config.project__custom__commerce or project_config.project__custom__tso"
_off, _on = _flag_ctx(False, False), _flag_ctx(False, True)
check("a real when: evaluates as the flow runner does (None without CumulusCI)",
      (_evaluate_when(_when, _off, None), _evaluate_when(_when, _on, None)) == ((False, True) if _have_cci else (None, None)),
      (_have_cci, _evaluate_when(_when, _off, None), _evaluate_when(_when, _on, None)))

_override = {
    "tasks": {"t1": {"options": {"developerNames": ["A", "B"]}}},
    "flows": {"f": {"steps": {1: {"task": "t1", "options": {"developerNames": ["C"]}}}}},
}
check("a step that overrides its task's list is attributed to its own list",
      _anchor_gates(_override, ["A", "B"]) == [] and len(_anchor_gates(_override, ["C"])) == 1,
      (_anchor_gates(_override, ["A", "B"]), _anchor_gates(_override, ["C"])))

_list_verdict = _manage._list_verdict
_g = [{"flow": "f", "step": 1, "task": "t", "when": "w"}, {"flow": "f", "step": 2, "task": "t", "when": "v"}]
check("verdict: no flow uses the list -> unexpected", _list_verdict([], [])[0] == _manage.UNEXPECTED)
check("verdict: any step runs -> unexpected", _list_verdict(_g, [False, True])[0] == _manage.UNEXPECTED)
check("verdict: every step off -> expected", _list_verdict(_g, [False, False])[0] == _manage.EXPECTED)
check("verdict: off plus can't-tell -> unknown", _list_verdict(_g, [False, None])[0] == _manage.UNKNOWN)
import tasks.soql_utils as _soql_utils  # noqa: E402
check("SOQL quoting is the shared tasks.soql_utils helper (its escaping cases are tested there)",
      _manage.soql_quote is _soql_utils.soql_quote)


def validate_lists_run(org_rows, when_values, strict=True):
    """
    Drive _validate_lists against a two-list config; return (raised message or None, logger).

    dt_x is gated by a flag, dt_y is unconditional. `when_values` maps each when: string to
    what the evaluator returns, or to an Exception to raise; the evaluator is stubbed so the
    verdict does not depend on CumulusCI being installed.
    """
    config = {
        "project": {"custom": {"dt_x_decision_tables": ["T1", "T2"], "dt_y_decision_tables": ["T3"]}},
        "tasks": {"rx": {"options": {"developerNames": ["T1", "T2"]}},
                  "ry": {"options": {"developerNames": ["T3"]}}},
        "flows": {"f": {"steps": {1: {"task": "rx", "when": "flag_x"}, 2: {"task": "ry"}}}},
    }

    class _Project:
        pass

    project = _Project()
    project.config = config
    task = object.__new__(ManageDecisionTables)
    task.options = {"strict": strict}
    task.logger = _CapturingLogger()
    task.project_config = project
    task.org_config = None
    task._query_decision_tables = lambda: [dict(r) for r in org_rows]
    task._statuses_of = lambda names: {}

    def fake_when(when, project_config, org_config):
        if when is None:
            return True
        value = when_values[when]
        if isinstance(value, Exception):
            raise value
        return value

    saved = _manage._evaluate_when
    _manage._evaluate_when = fake_when
    try:
        ManageDecisionTables._validate_lists(task)
        return None, task.logger
    except Exception as exc:
        return str(exc), task.logger
    finally:
        _manage._evaluate_when = saved


_rows = [{"DeveloperName": "T1", "UsageType": "U"}, {"DeveloperName": "T3", "UsageType": "U"}]
_msg, _log = validate_lists_run(_rows, {"flag_x": False})
check("strict passes when the only missing name's flag is off",
      _msg is None and any("expected" in line for line in _log.infos), (_msg, _log.infos[-8:]))
_msg, _ = validate_lists_run(_rows, {"flag_x": True})
check("strict fails, naming the table, when its flag is on", _msg is not None and "T2" in _msg, _msg)
_msg, _ = validate_lists_run([], {"flag_x": False})
check("strict fails with no active tables (the unconditional list is missing)",
      _msg is not None and "T3" in _msg and "T2" not in _msg, _msg)
_msg, _ = validate_lists_run(_rows, {"flag_x": ValueError("bad expression")})
check("strict fails when a when: cannot evaluate", _msg is not None and "T2" in _msg, _msg)
_msg, _ = validate_lists_run(_rows, {"flag_x": True}, strict=False)
check("without strict the same finding only reports", _msg is None, _msg)

# --- option handling: every option read goes through the shared helpers (todo 484) ---
class _QueryFake:
    def __init__(self):
        self.queries = []

    def query(self, soql):
        self.queries.append(soql)
        return {"records": [{"Id": "x", "DeveloperName": "T1", "Status": "Active"}]}


def opt_run(options, operation="query", custom=None):
    """Run an operation with a fake client; return (error text or None, fake). custom: project.custom config."""
    fake = _QueryFake()
    task = object.__new__(ManageDecisionTables)
    task.options = dict(options, operation=operation) if operation else dict(options)
    task.logger = _CapturingLogger()
    task.org_config = object()
    task._sf_client = fake
    fake.logger = task.logger  # so a check can read what the task reported
    if custom is not None:
        task.project_config = type("_P", (), {"config": {"project": {"custom": custom}}})()
    try:
        ManageDecisionTables._run_task(task)
        return None, fake
    except Exception as exc:
        return str(exc), fake


def opt_query(label, options, expect, operation="query"):
    """expect: substring that the first SOQL must contain, or a callable on it. A query MUST have been sent."""
    err, fake = opt_run(options, operation)
    if not fake.queries:
        check(label, False, f"no query was sent (err={err!r})")
        return
    soql = fake.queries[0]
    ok = err is None and (expect(soql) if callable(expect) else expect in soql)
    check(label, ok, repr((err, soql)))


def opt_refused(label, options, needle, operation="query"):
    err, fake = opt_run(options, operation)
    check(label, err is not None and needle in err and not fake.queries, repr((err, fake.queries)))


print("\n[opt] ManageDecisionTables options use the shared helpers")
opt_query("padded operation is trimmed and case-folded", {"operation": " Query "}, "FROM DecisionTable", operation=None)
opt_refused("None operation is refused cleanly, not AttributeError", {"operation": None}, "Unknown operation", operation=None)
opt_query("default status is Active", {}, "Status = 'Active'")
opt_query("None status is the default Active", {"status": None}, "Status = 'Active'")
opt_query("padded status is trimmed", {"status": " Inactive "}, "Status = 'Inactive'")
opt_query("empty status means no status filter", {"status": ""}, lambda q: "Status =" not in q)
opt_query("whitespace status means no status filter, not Status = ' '", {"status": "  "}, lambda q: "Status =" not in q)
opt_refused("list status is refused", {"status": ["Active"]}, "must be a single value")
opt_query("blank sort_by is the default", {"sort_by": " "}, "ORDER BY LastSyncDate Desc")
opt_query("padded sort_by is trimmed", {"sort_by": " DeveloperName "}, "ORDER BY DeveloperName")
opt_refused("int 0 sort_by is a value and invalid", {"sort_by": 0}, "sort_by")
opt_refused("list sort_by is refused", {"sort_by": ["A"]}, "must be a single value")
opt_query("blank sort_order is the default", {"sort_order": "  "}, "ORDER BY LastSyncDate Desc")
opt_query("padded sort_order is trimmed", {"sort_order": " asc "}, "ORDER BY LastSyncDate Asc")
opt_refused("int 0 sort_order is a value and invalid", {"sort_order": 0}, "sort_order")
opt_refused("list sort_order is refused", {"sort_order": ["Asc"]}, "must be a single value")
opt_query("blank limit means no LIMIT", {"limit": " "}, lambda q: "LIMIT" not in q)
opt_query("padded limit is accepted", {"limit": " 5 "}, lambda q: q.endswith("LIMIT 5"))
opt_query("int limit is accepted", {"limit": 5}, lambda q: q.endswith("LIMIT 5"))
opt_refused("int 0 limit is refused", {"limit": 0}, "positive integer")
opt_refused("list limit is refused", {"limit": [5]}, "must be a single value")
opt_query("whitespace developer_names means not set", {"developer_names": "  "}, lambda q: "DeveloperName IN" not in q)
opt_query("empty list developer_names means not set", {"developer_names": []}, lambda q: "DeveloperName IN" not in q)
opt_query("empty tuple developer_names means not set", {"developer_names": ()}, lambda q: "DeveloperName IN" not in q)
opt_query("list developer_names filter", {"developer_names": ["A", "B"]}, "DeveloperName IN ('A', 'B')")
opt_query("string developer_names filter", {"developer_names": " A , B "}, "DeveloperName IN ('A', 'B')")
opt_refused("list operation is refused", {"operation": ["query"]}, "must be a single value", operation=None)
opt_refused("whitespace developer_names on activate is 'required'", {"developer_names": " "}, "developer_names is required", operation="activate")
_err, _fake = opt_run({"strict": "maybe"}, "validate_lists")
check("unparseable strict is a TaskOptionsError naming the option, before any query",
      _err is not None and "strict must be true or false" in _err and not _fake.queries, repr((_err, _fake.queries)))
_err, _fake = opt_run({"is_incremental": "maybe"}, "refresh")
check("unparseable is_incremental on refresh is refused before the query for all active tables",
      _err is not None and "is_incremental must be true or false" in _err and not _fake.queries, repr((_err, _fake.queries)))
_err, _fake = opt_run({"strict": ["x"]}, "validate_lists")
check("list-typed strict is refused with the helper's error, before any query",
      _err is not None and "must be a single value" in _err and not _fake.queries, repr((_err, _fake.queries)))
for _label, _opts in (("int list_anchors", {"list_anchors": 5}), ("all-blank list list_anchors", {"list_anchors": [" ", ""]})):
    _err, _fake = opt_run(_opts, "validate_lists")
    check(f"{_label} is refused before any query, naming the option",
          _err is not None and "list_anchors" in _err and not _fake.queries, repr((_err, _fake.queries)))
_err, _fake = opt_run({"strict": " ", "list_anchors": "  "}, "validate_lists")
check("blank strict and list_anchors run to the end with no error; a query was sent",
      bool(_fake.queries) and _err is None, repr((_err, _fake.queries)))
_err, _fake = opt_run({"strict": "true", "list_anchors": "  "}, "validate_lists",
                      custom={"dt_x_decision_tables": ["T1", "NOT_IN_ORG"]})
check("blank list_anchors falls back to the config anchors (strict names the missing table)",
      bool(_fake.queries) and _err is not None and "NOT_IN_ORG" in _err, repr((_err, _fake.queries)))
_err, _fake = opt_run({"strict": " ", "list_anchors": "  "}, "validate_lists",
                      custom={"dt_x_decision_tables": ["T1", "NOT_IN_ORG"]})
check("blank strict is False: the same missing table only reports",
      bool(_fake.queries) and _err is None and any("NOT_IN_ORG" in line for line in _fake.logger.infos),
      repr((_err, _fake.queries, _fake.logger.infos[-6:])))

# todo 488: false requests no incremental; it is not a full refresh, and the log must not say so.
for _inc, _want in (("false", "(no incremental requested; the platform chooses the type)"),
                    ("  ", "(no incremental requested; the platform chooses the type)"),
                    (" true ", "(incremental requested)")):
    _err, _fake = opt_run({"developer_names": "A", "is_incremental": _inc}, "refresh")
    _lines = [line for line in _fake.logger.infos if line.startswith("Refreshing ")]
    check(f"refresh log for is_incremental {_inc!r} says {_want}, not 'full'",
          len(_lines) == 1 and _want in _lines[0] and "full" not in _lines[0], repr((_err, _lines)))

print("\n[opt-refresh] RefreshDecisionTable options use the shared helpers")


def ref_run(options):
    """Drive RefreshDecisionTable._run_task; return (error text or None, refresh calls, http calls).

    Every transport entry point is stubbed to record: a refused option must leave both lists empty."""
    calls, http = [], []
    task = object.__new__(RefreshDecisionTable)
    task.options = options
    task.logger = _SilentLogger()
    task._prep_runtime = lambda: http.append("prep")
    task._query_decision_table_statuses = lambda names: (http.append(("query", list(names))) or {
        n.lower(): {"DeveloperName": n, "Status": "Active"} for n in names})
    task._make_request = lambda *a, **k: http.append("request")
    task._refresh_decision_table = lambda name, inc: calls.append((name, inc)) or True
    try:
        RefreshDecisionTable._run_task(task)
        return None, calls, http
    except Exception as exc:
        return str(exc), calls, http


def ref_sent(label, options, expected):
    err, calls, _http = ref_run(options)
    check(label, err is None and calls == expected, repr((err, calls)))


def ref_refused(label, options, needle):
    err, calls, http = ref_run(options)
    check(label, err is not None and needle in err and not calls and not http, repr((err, calls, http)))


ref_sent("list developerNames (the cumulusci.yml anchor shape) refreshes each", {"developerNames": ["A", "B"]}, [("A", False), ("B", False)])
ref_sent("padded comma string developerNames", {"developerNames": " A , B ,, "}, [("A", False), ("B", False)])
ref_sent("isIncremental unset requests no incremental", {"developerNames": "A"}, [("A", False)])
ref_sent("isIncremental None requests no incremental", {"developerNames": "A", "isIncremental": None}, [("A", False)])
ref_sent("isIncremental empty string requests no incremental", {"developerNames": "A", "isIncremental": ""}, [("A", False)])
ref_sent("isIncremental whitespace requests no incremental, not a TypeError", {"developerNames": "A", "isIncremental": " "}, [("A", False)])
ref_sent("padded isIncremental true", {"developerNames": "A", "isIncremental": " true "}, [("A", True)])
ref_sent("bool isIncremental True", {"developerNames": "A", "isIncremental": True}, [("A", True)])
ref_sent("bool isIncremental False", {"developerNames": "A", "isIncremental": False}, [("A", False)])
ref_sent("int 0 isIncremental is a value: False", {"developerNames": "A", "isIncremental": 0}, [("A", False)])
ref_sent("int 1 isIncremental is a value: True", {"developerNames": "A", "isIncremental": 1}, [("A", True)])
ref_sent("developerNames repeated with different case refreshes once", {"developerNames": ["A", "a"]}, [("A", False)])
ref_refused("list isIncremental is refused, naming the option, before any request", {"developerNames": "A", "isIncremental": [True]}, "isIncremental must be a single value")
ref_refused("unparseable isIncremental is a TaskOptionsError naming the option", {"developerNames": "A", "isIncremental": "maybe"}, "isIncremental must be true or false")
ref_refused("missing developerNames is refused, naming the option", {}, "developerNames is required")
ref_refused("None developerNames is refused", {"developerNames": None}, "developerNames is required")
ref_refused("empty string developerNames is refused", {"developerNames": ""}, "developerNames is required")
ref_refused("whitespace developerNames is refused", {"developerNames": "  "}, "developerNames is required")
ref_refused("empty list developerNames is refused with the same message", {"developerNames": []}, "developerNames is required")
ref_refused("all-blank list developerNames is refused", {"developerNames": [" ", ""]}, "contains no names")
ref_refused("int 0 developerNames is refused, naming the option", {"developerNames": 0}, "must be a comma-separated string")
ref_refused("dict developerNames is refused", {"developerNames": {"a": 1}}, "must be a comma-separated string")
_err, _calls, _http = ref_run({"developerNames": "A"})
check("a valid call does reach the request path (the refusals above are not vacuous)",
      _err is None and _calls == [("A", False)] and ("query", ["A"]) in _http, repr((_err, _calls, _http)))

sys.exit(harness.finish())
