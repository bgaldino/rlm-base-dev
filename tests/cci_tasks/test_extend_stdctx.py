"""Unit tests for tasks/rlm_extend_stdctx.py — the context-definition recovery
window and failure-message split (todo 126 / #264-64).

`_recover_context_id` polls the org for a context definition by developerName
after the creating POST's connection drops. The bug: it gave up after a fixed
3 attempts / ~90s, while the POST it recovers from documents itself as taking
"5-10 minutes on some org types" — so the recovery window was sized for a fast
commit, not the slow one it exists to wait out. Fixed by polling on a total
time budget (_RECOVER_BUDGET_SECONDS) with capped exponential backoff instead
of a fixed attempt count.

No browser or CumulusCI runtime is needed: the task is built with `__new__`
(no `__init__`, no keychain/org), `_recover_context_id` only calls
`self.logger` / `self._build_url_and_headers` / `self._make_request`, and all
three are faked here. `sleep`/`monotonic` are passed in as fakes so the test
drives the elapsed-budget loop without waiting in real time.

Run:  <cci-venv-python> tests/cci_tasks/test_extend_stdctx.py
"""

import os
import sys

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from tasks.rlm_extend_stdctx import (  # noqa: E402
    ExtendStandardContext,
    _RECOVER_BUDGET_SECONDS,
    _RECOVER_MAX_INTERVAL,
    _MAX_RETRIES,
)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("extend stdctx")
check = harness.check


class _NullLogger:
    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def _new_task():
    t = ExtendStandardContext.__new__(ExtendStandardContext)
    t.logger = _NullLogger()
    # _recover_context_id only needs a (url, headers) pair back; contents are
    # irrelevant to these tests since _make_request is faked below.
    t._build_url_and_headers = lambda endpoint: (f"https://example/{endpoint}", {})
    return t


class _FakeClock:
    """Drives monotonic()/sleep() without real time. Each sleep() call advances
    the clock by the requested duration and is recorded for assertion."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_recovers_after_more_than_the_old_attempt_cap():
    t = _new_task()
    clock = _FakeClock()
    calls = {"n": 0}

    def fake_make_request(method, url, headers=None, retryable=None, **kwargs):
        calls["n"] += 1
        # Miss for the first 6 probes (well past the old _MAX_RETRIES=3 cap),
        # then a hit.
        if calls["n"] < 7:
            return {"isSuccess": False}
        return {"isSuccess": True, "contextDefinitionId": "0ctXX0000000001"}

    t._make_request = fake_make_request
    result = t._recover_context_id(
        "Sales_Transaction_Context", sleep=clock.sleep, monotonic=clock.monotonic
    )
    check("recovers the id once a later probe hits", result == "0ctXX0000000001")
    check(
        "probed more times than the old fixed 3-attempt cap",
        calls["n"] > _MAX_RETRIES,
    )
    check("polled for less than the full budget (early hit)", clock.now < _RECOVER_BUDGET_SECONDS)


def test_exhausts_the_full_budget_when_never_visible():
    t = _new_task()
    clock = _FakeClock()

    def fake_make_request(method, url, headers=None, retryable=None, **kwargs):
        return {"isSuccess": False}

    t._make_request = fake_make_request
    result = t._recover_context_id(
        "Sales_Transaction_Context", sleep=clock.sleep, monotonic=clock.monotonic
    )
    check("returns None when the definition never becomes visible", result is None)
    check(
        "polls for materially longer than the old ~90s window",
        clock.now >= _RECOVER_BUDGET_SECONDS - 1,
    )
    check(
        "total simulated wait does not overshoot the budget by more than one interval",
        clock.now <= _RECOVER_BUDGET_SECONDS + _RECOVER_MAX_INTERVAL,
    )
    check(
        "no single backoff interval exceeds the configured cap",
        all(s <= _RECOVER_MAX_INTERVAL for s in clock.sleeps),
    )
    check(
        "backoff grows rather than staying flat "
        "(the final interval may be clipped shorter to fit the remaining budget)",
        max(clock.sleeps) > clock.sleeps[0],
    )


def test_probe_timeout_is_capped_to_the_remaining_budget():
    # A probe issued near the deadline must not itself be allowed to hang for
    # the full default (connect, read) timeout -- that could blow well past
    # _RECOVER_BUDGET_SECONDS on its own. requests applies (connect, read) as
    # two INDEPENDENT phase timeouts, not a combined wall-clock cap, so
    # min(X, remaining) on both components would still let a probe run up to
    # 2x remaining -- assert the *sum* against remaining-at-issue-time, not
    # each component against the original total budget (which (600, 600)
    # would pass trivially).
    t = _new_task()
    clock = _FakeClock()
    seen = []  # (remaining_at_issue, timeout) pairs

    def fake_make_request(method, url, headers=None, retryable=None, timeout=None, **kwargs):
        remaining_at_issue = _RECOVER_BUDGET_SECONDS - clock.now
        seen.append((remaining_at_issue, timeout))
        return {"isSuccess": False}

    t._make_request = fake_make_request
    t._recover_context_id(
        "Sales_Transaction_Context", sleep=clock.sleep, monotonic=clock.monotonic
    )
    check("every probe passed an explicit timeout", all(tm is not None for _, tm in seen))
    check(
        "connect + read timeout never exceeds remaining budget by more than the "
        "1s floor reserved for read",
        all(connect + read <= remaining_at_issue + 1 for remaining_at_issue, (connect, read) in seen),
    )
    check(
        "the final probe's timeout is capped well below the default 600s read timeout",
        seen[-1][1][1] < 600,
    )


def test_failure_messages_are_distinct_and_carry_the_right_guidance():
    t = _new_task()
    network_msg = t._recovery_failure_message("Sales_Transaction_Context", "network_drop")
    missing_id_msg = t._recovery_failure_message("Sales_Transaction_Context", "missing_id")
    dup_msg = t._recovery_failure_message("Sales_Transaction_Context", "duplicate_value")

    check("the three reasons produce distinct messages",
          len({network_msg, missing_id_msg, dup_msg}) == 3)
    check(
        "network_drop message tells the operator to re-run",
        "re-run" in network_msg.lower(),
    )
    check(
        "network_drop message explains the DUPLICATE_VALUE auto-recovery path",
        "duplicate_value" in network_msg.lower(),
    )
    check(
        "network_drop message claims the connection dropped",
        "connection drop" in network_msg.lower(),
    )
    check(
        "missing_id message does not falsely claim the connection dropped",
        "connection drop" not in missing_id_msg.lower(),
    )
    check(
        "missing_id message still tells the operator to re-run",
        "re-run" in missing_id_msg.lower(),
    )
    check(
        "duplicate_value message points at a visibility/permission problem",
        "visibility" in dup_msg.lower() or "permission" in dup_msg.lower(),
    )
    check(
        "duplicate_value message points at the Connect-API inspect path",
        "context-service" in dup_msg,
    )
    check(
        "duplicate_value message also names the same-Name/different-developerName "
        "collision case, not just visibility/permission",
        "developername" in dup_msg.lower() and "name" in dup_msg.lower(),
    )


class _Resp:
    pass


def _extend_task(responses, **options):
    """Task with a scripted _make_request; records every request made."""
    t = _new_task()
    t.options = {"developerName": "Dev", "baseReference": "Base", "defaultMapping": "Map", **options}
    t.context_id = "CTX"
    t._last_response_status = 404
    t.calls = []

    def fake(method, url, **kw):
        t.calls.append((method, url))
        return responses.pop(0) if responses else {}

    t._make_request = fake
    return t


def _raises(fn, exc, *needles):
    try:
        fn()
    except exc as e:
        return all(n in str(e) for n in needles)
    except Exception:
        return False
    return False


def test_nothing_to_extend_paths_fail_without_further_requests():
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
    t = _extend_task([None])
    check("unreadable definition raises", _raises(t._process_context_id, CumulusCIException, "Nothing was extended"))
    check("  and makes only the one GET", len(t.calls) == 1)
    t = _extend_task([{"contextDefinitionVersionList": []}])
    check("no version raises", _raises(t._process_context_id, CumulusCIException, "has no versions", "baseReference"))
    check("  and makes only the one GET", len(t.calls) == 1)
    t = _extend_task([{"contextDefinitionVersionList": [{"contextMappings": [{"name": "Other", "contextMappingId": "1"}]}]}])
    check("missing default mapping raises naming what exists",
          _raises(t._process_context_id, CumulusCIException, "'Map'", "Other"))
    check("  and no PATCH/activation follows", all(c[0] == "get" for c in t.calls) and len(t.calls) == 1)
    t = _extend_task([], plan_file="/nonexistent/plan.json", name="N")
    check("unreadable plan_file raises", _raises(t._apply_plan_if_present, TaskOptionsError, "plan_file"))
    check("  and makes no request", t.calls == [])
    check("unreadable plan_file is rejected before any request, with the other options",
          _raises(t._validate_task_options, TaskOptionsError, "plan_file"))
    import json, tempfile
    for body, needle in (('[]', "JSON object"), ('{"contextTagsByName": {"name": "T"}}', "contextTagsByName"),
                         ('{"contextNodes": [], "contextTagsByName": {}}', "contextTagsByName")):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write(body)
        t = _extend_task([], plan_file=handle.name, name="N")
        check(f"plan_file {body[:30]} is refused by validation, before any request",
              _raises(t._validate_task_options, TaskOptionsError, needle) and t.calls == [])
        os.unlink(handle.name)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump({"contextTagsByName": [], "contextNodes": []}, handle)
    t = _extend_task([], plan_file=handle.name, name="N")
    t._validate_task_options()
    check("a well-formed plan_file passes validation", t.calls == [])
    os.unlink(handle.name)


def test_existing_definition_with_a_mapping_not_yet_default_is_patched():
    t = _extend_task([{"contextDefinitionVersionList": [{"contextMappings": [{"name": "Map", "contextMappingId": "M1"}]}]}],
                     activate="false")
    t._existing_definition = True
    t._process_context_id()
    check("mapping found, not default: PATCH issued, no raise", [c[0] for c in t.calls] == ["get", "patch"])


_MAPPING_VERSION = {"contextDefinitionVersionList": [{"contextMappings": [{"name": "Map", "contextMappingId": "M1"}]}]}


def test_failed_writes_raise_instead_of_passing():
    from cumulusci.core.exceptions import CumulusCIException
    t = _extend_task([_MAPPING_VERSION, None], activate="false")
    t._last_response_status = 400
    check("failed default-mapping PATCH raises", _raises(t._process_context_id, CumulusCIException, "default context mapping", "HTTP 400"))
    t = _extend_task([_MAPPING_VERSION, {}, None], activate="true")
    t._last_response_status = None
    check("failed activation PATCH raises", _raises(t._process_context_id, CumulusCIException, "activate", "no response from the server"))
    for fn, arg in (("_post_context_nodes", []), ("_post_context_mappings", []),
                    ("_patch_context_mappings", []), ("_post_context_tags", {})):
        t = _extend_task([None])
        check(f"failed {fn} raises", _raises(lambda: getattr(t, fn)(arg), CumulusCIException, "plan's"))
    t = _extend_task([{"isSuccess": False, "errors": ["bad tag"]}])
    check("a 2xx reporting isSuccess false raises", _raises(lambda: t._post_context_tags({}), CumulusCIException, "bad tag"))


def test_tags_by_name_fail_when_they_cannot_resolve():
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
    t = _extend_task([None])
    check("failed definition GET raises", _raises(lambda: t._resolve_tags_by_name([{"name": "T", "nodeName": "N"}]),
                                                  CumulusCIException, "resolve the plan's tags"))
    tree = {"contextDefinitionVersionList": [{"contextNodes": [{"name": "N", "contextNodeId": "N1", "attributes": {
        "contextAttributes": [{"name": "A", "contextAttributeId": "A1"}]}}]}]}
    t = _extend_task([tree])
    check("resolvable specs resolve", t._resolve_tags_by_name([{"name": "T", "nodeName": "N"},
                                                               {"name": "U", "nodeName": "N", "attributeName": "A"}])
          == [{"contextNodeId": "N1", "name": "T"}, {"contextAttributeId": "A1", "name": "U"}])
    t = _extend_task([tree])
    check("unresolvable and malformed specs raise naming each",
          _raises(lambda: t._resolve_tags_by_name([{"name": "T", "nodeName": "Nope"},
                                                   {"name": "U", "nodeName": "N", "attributeName": "Nope"}, "bad"]),
                  CumulusCIException, "T (Nope)", "U (N.Nope)", "'bad'"))
    t = _extend_task([])
    check("non-list contextTagsByName raises", _raises(lambda: t._resolve_tags_by_name({}), TaskOptionsError, "list"))


def test_rerun_on_an_existing_definition_runs_end_to_end():
    default_version = {"contextDefinitionVersionList": [{"contextMappings": [
        {"name": "Map", "contextMappingId": "M1", "isDefault": True}]}]}
    t = _extend_task([None, default_version, {}], activate="true")
    scripted = t._make_request

    def make_request(method, url, **kw):
        response = scripted(method, url, **kw)
        if response is None:  # the failed create, as _make_request records it
            t._last_response_status = 400
            t._last_response_body = '[{"errorCode":"DUPLICATE_VALUE","message":"Definition Name already exists"}]'
        return response

    t._make_request = make_request
    t._recover_context_id = lambda developer_name: "CTX"
    t._extend_context_definition()
    check("duplicate create, definition read, then only the activation PATCH (mapping already default)",
          [c[0] for c in t.calls] == ["post", "get", "patch"] and not t.calls[-1][1].endswith("context-mappings"))
    check("  the definition is flagged existing", t._existing_definition is True)


def _missing_base_run(allow_skip):
    """_extend_context_definition against a POST the platform rejects with UNKNOWN_EXCEPTION.

    Returns (outcome, requests made): "skipped" or the raised error's text."""
    t = _new_task()
    t.options = {"developerName": "Dev", "baseReference": "Base", "name": "N",
                 "allow_skip_if_unavailable": allow_skip}
    t.calls = []

    def fake(method, url, **kw):
        t.calls.append((method, url))
        t._last_response_status = 500
        t._last_response_body = '[{"errorCode": "UNKNOWN_EXCEPTION", "message": "x"}]'
        return None

    t._make_request = fake
    try:
        t._extend_context_definition()
        return "skipped", t.calls
    except Exception as exc:  # noqa: BLE001 - the text is asserted
        return str(exc), t.calls


def test_allow_skip_if_unavailable_values():
    # todo 488: it was `str(v).lower() == "true"`, so " true ", "yes", "on" and [True] all read false,
    # and it was read only after the POST. Every case below must reach the POST.
    for value in (True, "true", " true ", "TRUE", "yes", "on", "y", 1):
        outcome, calls = _missing_base_run(value)
        check(f"allow_skip_if_unavailable={value!r} skips the missing base", outcome == "skipped" and calls)
    for value in (None, "", "   ", False, "false", " off ", 0):
        outcome, calls = _missing_base_run(value)
        check(f"allow_skip_if_unavailable={value!r} fails the missing base",
              "Base context definition not available" in outcome and calls)
    from cumulusci.core.exceptions import TaskOptionsError
    for value, needle in ((["true"], "allow_skip_if_unavailable must be a single value"),
                          ("maybe", "allow_skip_if_unavailable must be true or false")):
        t = _extend_task([], name="N", allow_skip_if_unavailable=value)
        check(f"allow_skip_if_unavailable={value!r} is refused by name at validation, before any request",
              _raises(t._validate_task_options, TaskOptionsError, needle) and t.calls == [])


# --- ExtendContextDefinitionsConcurrent (todo 526) ---------------------------------------

class _ListLogger(_NullLogger):
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)

    def error(self, msg):
        self.lines.append(msg)


class _FakeCreate:
    """Stands in for one extend_context_* task: waits at a shared barrier, so a run passes
    only if every enabled task is running at the same time, then succeeds, skips or fails."""

    def __init__(self, barrier, outcome):
        self.barrier, self.outcome, self.ran = barrier, outcome, False

    def __call__(self):
        self.barrier.wait(timeout=5)
        self.ran = True
        if self.outcome == "fail":
            raise RuntimeError("HTTP 400 - bad request")
        self.context_id = None if self.outcome == "skip" else "11O000000000001"


def _coordinator(steps, flags=None, max_workers=None):
    from types import SimpleNamespace
    from tasks.rlm_extend_stdctx import ExtendContextDefinitionsConcurrent
    t = ExtendContextDefinitionsConcurrent.__new__(ExtendContextDefinitionsConcurrent)
    t.logger = _ListLogger()
    t.project_config = SimpleNamespace(**{f"project__custom__{k}": v for k, v in (flags or {}).items()})
    t.org_config = SimpleNamespace(scratch=True)
    t._steps = t._parse_steps(steps)
    t._max_workers = t._parse_max_workers(max_workers)
    return t


def _with_fakes(t, outcomes):
    import threading
    barrier = threading.Barrier(len([n for n, _ in t._steps if n in outcomes]))
    fakes = {name: _FakeCreate(barrier, outcome) for name, outcome in outcomes.items()}
    t._build_task = lambda name: fakes[name]
    return fakes


_STEPS = [{"task": "ctx_a"},
          {"task": "ctx_b", "when": "project_config.project__custom__billing"},
          {"task": "ctx_c", "when": "project_config.project__custom__rating"},
          {"task": "ctx_d"}]


def test_concurrent_gating_like_the_flow_runner():
    t = _coordinator(_STEPS, flags={"billing": True, "rating": False})
    check("a true when: runs and a false one is skipped",
          t._enabled_steps() == ["ctx_a", "ctx_b", "ctx_d"])
    check("  the skip is logged as the flow runner logs it",
          "Skipping task ctx_c (skipped unless project_config.project__custom__rating)" in t.logger.lines)
    fakes = _with_fakes(t, {"ctx_a": "ok", "ctx_b": "ok", "ctx_d": "ok"})
    t._run_task()
    check("every enabled task ran, all at once (shared barrier)", all(f.ran for f in fakes.values()))


def test_concurrent_failures_are_raised_together_after_every_task_finishes():
    from cumulusci.core.exceptions import CumulusCIException
    t = _coordinator(_STEPS, flags={"billing": True, "rating": True})
    fakes = _with_fakes(t, {"ctx_a": "fail", "ctx_b": "ok", "ctx_c": "skip", "ctx_d": "fail"})
    try:
        t._run_task()
        msg = None
    except CumulusCIException as exc:
        msg = str(exc)
    check("two failures raise one error", msg is not None and msg.startswith("2 of 4"))
    check("  it names each failed task and its cause",
          msg is not None and "ctx_a: HTTP 400" in msg and "ctx_d: HTTP 400" in msg)
    check("  it does not name the task that passed or the one that skipped",
          msg is not None and "ctx_b" not in msg and "ctx_c" not in msg)
    check("  every task ran to the end", all(f.ran for f in fakes.values()))


def test_concurrent_skip_for_unavailable_base_is_not_a_failure():
    t = _coordinator(_STEPS, flags={"billing": True, "rating": True})
    _with_fakes(t, {"ctx_a": "ok", "ctx_b": "skip", "ctx_c": "skip", "ctx_d": "ok"})
    t._run_task()  # raises on a failure
    check("skips do not fail the run, and are reported as skips",
          "[ctx_b] skipped: its base context definition is not available." in t.logger.lines)


def test_concurrent_option_parsing():
    from cumulusci.core.exceptions import TaskOptionsError
    from tasks.rlm_extend_stdctx import ExtendContextDefinitionsConcurrent as C
    for steps, needle in ((None, "non-empty list"), ([], "non-empty list"), ("ctx_a", "non-empty list"),
                          ([{"task": "a", "wen": "x"}], "{task, when}"), ([{"when": "x"}], "has no task"),
                          ([{"task": "a"}, {"task": " a "}], "names a twice")):
        check(f"steps={steps!r} is refused", _raises(lambda: C._parse_steps(steps), TaskOptionsError, needle))
    check("max_workers blank is the default", C._parse_max_workers("  ") is None)
    check("max_workers '3' from -o is 3", C._parse_max_workers("3") == 3)
    for value in ("0", "-1", "two", 1.5):
        check(f"max_workers={value!r} is refused",
              _raises(lambda: C._parse_max_workers(value), TaskOptionsError, "max_workers"))


def test_concurrent_builds_real_tasks_each_with_its_own_state():
    """_build_task gives each task its own instance, a prefixed logger, and no token refresh."""
    import logging
    from types import SimpleNamespace
    from cumulusci.core.config import TaskConfig
    t = _coordinator([{"task": "extend_context_x"}])
    t.logger = logging.getLogger("test526")
    t.flow = None
    options = {"name": "N", "description": "D", "developerName": "Dev", "baseReference": "Base",
               "startDate": "2020-01-01T00:00:00.000Z", "contextTtl": 10, "defaultMapping": "M",
               "activate": True}
    t.project_config = SimpleNamespace(get_task=lambda name: TaskConfig(
        {"class_path": "tasks.rlm_extend_stdctx.ExtendStandardContext", "options": dict(options)}))
    a, b = t._build_task("extend_context_a"), t._build_task("extend_context_b")
    check("a real ExtendStandardContext per task", type(a) is ExtendStandardContext and a is not b)
    check("  its log lines carry its name", a.logger.process("x", {})[0] == "[extend_context_a] x")
    check("  it does not refresh the token again", a._update_credentials() is None and
          a._update_credentials is not ExtendStandardContext._update_credentials)
    # The recovery poll's budget lives in each call's own locals, so two tasks polling at once
    # each get the whole budget.
    import threading
    results = {}

    def poll(task, key):
        clock = _FakeClock()
        task.logger = _NullLogger()
        task._build_url_and_headers = lambda endpoint: ("u", {})
        task._make_request = lambda *a, **k: {"isSuccess": False}
        task._recover_context_id("Dev", sleep=clock.sleep, monotonic=clock.monotonic)
        results[key] = clock.now

    threads = [threading.Thread(target=poll, args=(task, key)) for key, task in (("a", a), ("b", b))]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    check("  two tasks polling at once each get the full recovery budget",
          results == {"a": _RECOVER_BUDGET_SECONDS, "b": _RECOVER_BUDGET_SECONDS})


def test_concurrent_flow_wiring_keeps_every_gate():
    """extend_context_definitions = the CLM Context Service toggle (clm only, todo 536), the
    coordinator, then apply_context_contract_pricing; the coordinator's steps carry the eleven
    creates and the when: gates the flow steps had."""
    import yaml
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    with open(os.path.join(root, "cumulusci.yml"), encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    flow = config["flows"]["extend_context_definitions"]["steps"]
    check("flow steps: the clm-gated toggle, the coordinator, apply_context_contract_pricing",
          {k: (v.get("task"), v.get("when")) for k, v in flow.items()}
          == {1: ("enable_clm_context_service", "project_config.project__custom__clm"),
              2: ("extend_context_definitions_concurrent", None),
              3: ("apply_context_contract_pricing", None)})
    steps = config["tasks"]["extend_context_definitions_concurrent"]["options"]["steps"]
    gate = "project_config.project__custom__"
    expected = [("extend_context_sales_transaction", None), ("extend_context_product_discovery", None),
                ("extend_context_cart", gate + "commerce"), ("extend_context_billing", gate + "billing"),
                ("extend_context_collection_plan_segment", gate + "billing"),
                ("extend_context_fulfillment_asset", gate + "dro"),
                ("extend_context_contracts", gate + "clm"), ("extend_context_contracts_extraction", gate + "clm"),
                ("extend_context_rate_management", gate + "rating"),
                ("extend_context_rating_discovery", gate + "rating"), ("extend_context_asset", None)]
    check("the coordinator's steps are the eleven creates with their gates",
          [(s["task"], s.get("when")) for s in steps] == expected)
    check("  each one is still a task that runs alone", all(s["task"] in config["tasks"] for s in steps))


def main():
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    print(f"Running {len(tests)} test groups...\n")
    for t in tests:
        t()
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
