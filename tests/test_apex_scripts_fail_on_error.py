#!/usr/bin/env python3
"""An anonymous Apex script of the build ends in an uncaught error when its work failed.

    python tests/test_apex_scripts_fail_on_error.py

CumulusCI fails an Apex step only when the script ends in an uncaught exception. A script that catches
the error and writes it to the debug log makes the step pass. No org: this reads the scripts'
source and cumulusci.yml. It finds a catch that does not rethrow and, in the scripts of MUST_FAIL, a request
or a partial-success DML call with no throw after it. It does not check that the throw is the right one, and
for the other scripts it does not look for such calls; LEFT_AS_IS names the known ones. So it finds a script
that never fails, not one that misses some of its failures, by an early return or a dropped condition: only a
run in an org shows that.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))

import yaml  # noqa: E402

from _harness import Harness  # noqa: E402

APEX = REPO / "scripts" / "apex"

# Script: the task that runs it. A catch in one of these must rethrow, a throw must follow each call whose
# failure is only a result, and no step may ignore its failure.
MUST_FAIL = {
    "activatePriceAdjustmentSchedules.apex": "activate_price_adjustment_schedules",
    "createRuleLibrary.apex": "create_rule_library",
    "createDRORuleLibrary.apex": "create_dro_rule_library",
    "createTaxEngine.apex": "create_tax_engine",
    "activateRatingRecords.apex": "activate_rating_records",
}
# Of those, the task that throws only with param1 strict: a build must pass it. On a refresh the flow does not.
ONLY_WITH_STRICT = {"activate_rating_records"}

# Scripts that can still end normally after some of their work failed, and why each is as it is. A script
# with a catch that does not rethrow and that is not named here fails this test.
LEFT_AS_IS = {
    "activateLedgerRuleFilters.apex": "on a refresh it reports a rule that is missing, or has another priority or "
                                      "other filter rows, and passes by design; a build that loads the data passes "
                                      "strict, which throws. A refused write always throws. "
                                      "test_billing_ledger_rules.py holds it to that",
    "clearUsageData.apex": "a partial delete is intended: the caller runs it again until nothing is left",
    "consumeUsageProfile.apex": "its catch collects the errors, and the script throws them together at the end",
    "deactivateDecisionTables.apex": "counts the tables that failed and goes on; no flow runs it",
    "updateExpressionSetVersions.apex": "logs the error; no task runs it",
}

harness = Harness("apex scripts fail on error")

_COMMENT_OR_TEXT = re.compile(r"'(?:\\.|[^'\\\n])*'|//[^\n]*|/\*.*?\*/", re.DOTALL)
_CATCH = re.compile(r"\bcatch\s*\([^)]*\)\s*\{", re.IGNORECASE)
# A call that returns its failure instead of throwing it: an HTTP request, or DML with allOrNone false.
_RETURNS_FAILURE = re.compile(r"\.\s*send\s*\(|\bDatabase\s*\.\s*(?:insert|update|upsert|delete)\s*\([^;]*?,\s*false\b",
                              re.IGNORECASE)


def _code_only(source):
    """``source`` without what is in comments and quoted text, its line breaks kept."""
    return _COMMENT_OR_TEXT.sub(lambda match: "\n" * match.group(0).count("\n") or " ", source)


def swallowed(source):
    """The line of each catch that can end without a throw.

    A catch passes when it has a ``throw`` of its own, not one inside a nested block, and no ``return``.
    """
    code, found = _code_only(source), []
    for match in _CATCH.finditer(code):
        depth, own, position = 1, [], match.end()
        while depth and position < len(code):
            char = code[position]
            depth += {"{": 1, "}": -1}.get(char, 0)
            if depth == 1:
                own.append(";" if char == "}" else char)
            position += 1
        statements = [statement.strip().lower() for statement in "".join(own).split(";")]
        rethrows = any(re.match(r"throw\b", statement) for statement in statements)
        if not rethrows or re.search(r"\breturn\b", code[match.end():position], re.IGNORECASE):
            found.append(code.count("\n", 0, match.start()) + 1)
    return found


def unread_failures(source):
    """The line of each call that returns its failure and has no throw after it."""
    code = _code_only(source)
    last = max((match.start() for match in re.finditer(r"\bthrow\b", code, re.IGNORECASE)), default=-1)
    return [code.count("\n", 0, match.start()) + 1 for match in _RETURNS_FAILURE.finditer(code) if match.start() > last]


def test_no_script_hides_a_failure_in_a_catch():
    names = sorted(path.name for path in APEX.glob("*.apex"))
    for name in [*MUST_FAIL, *LEFT_AS_IS]:
        harness.check(f"{name} is there", name in names, "remove it from this test's lists")
    harness.check("no script is in both lists", not set(MUST_FAIL) & set(LEFT_AS_IS))
    for name in names:
        if name not in LEFT_AS_IS:
            lines = swallowed((APEX / name).read_text(encoding="utf-8"))
            harness.check(f"{name}: no catch hides a failure", not lines,
                          f"the catch on line {', '.join(map(str, lines))} does not rethrow")
        if name in MUST_FAIL:
            lines = unread_failures((APEX / name).read_text(encoding="utf-8"))
            harness.check(f"{name}: a throw follows each call that returns its failure", not lines,
                          f"no throw after line {', '.join(map(str, lines))}")


def test_the_catch_check_fails_for_each_way_to_break_it():
    def script(handler):
        return f"try {{\n    update rows;\n}} catch (Exception e) {{ {handler} }}\n"

    hidden = {
        "only a debug line": "System.debug(e.getMessage());",
        "an empty catch": "",
        "a rethrow in a line comment": "System.debug(e); // throw e;\n",
        "a rethrow in a block comment": "System.debug(e); /* throw e; */",
        "a rethrow in a text": "System.debug('; throw e;');",
        "a rethrow only in one case": "if (strict) { throw e; }",
        "a rethrow only in one case, without braces": "if (strict) throw e;",
        "a return before the rethrow": "if (quiet) { return; } throw e;",
    }
    for name, handler in hidden.items():
        harness.equal(f"found on its line: {name}", swallowed(script(handler)), [3])
    harness.equal("found: a catch in capitals", swallowed(script("").replace("catch", "CATCH")), [3])
    harness.equal("found: the second of two", swallowed(script("throw e;") + script("")), [6])
    passes = {
        "a rethrow": script("System.debug(e); throw e;"),
        "a new exception": script("throw new CalloutException('stopped', e);"),
        "a rethrow after a block": script("if (x) { y(); } throw e;"),
        "no catch": "update rows;",
        "a catch in a comment": f"/* {script('')} */ update rows;",
    }
    for name, source in passes.items():
        harness.equal(f"passes: {name}", swallowed(source), [])


def test_the_returned_failure_check_fails_for_each_way_to_break_it():
    calls = {"a request": "HttpResponse res = http.send(req);", "an update": "Database.update(rows, false);",
             "a delete": "results = Database.delete(rows, false);",
             "DML in capitals, over two lines": "DATABASE.INSERT(rows,\n    FALSE);"}
    for name, call in calls.items():
        harness.equal(f"found: {name}, only logged", unread_failures(f"{call}\nSystem.debug('throw');"), [1])
        harness.equal(f"found: {name}, the throw before it", unread_failures(f"if (x) {{ throw e; }}\n{call}"), [2])
        harness.equal(f"passes: {name}, then a throw", unread_failures(f"{call}\nif (bad) {{ throw e; }}"), [])
    harness.equal("found: a throw in a comment", unread_failures("Database.update(rows, false); // throw e;"), [1])
    for call in ("Database.update(rows);", "Database.update(rows, true);", "update rows;"):
        harness.equal(f"passes: {call}", unread_failures(call), [])


def wiring_problems(cci):
    """Where cumulusci.yml does not run a script of MUST_FAIL, or ignores its failure."""
    found, flows = [], cci["flows"]
    for script, task in MUST_FAIL.items():
        entry = cci["tasks"].get(task) or {}
        if (entry.get("options") or {}).get("path") != f"scripts/apex/{script}":
            found.append(f"task {task}: it does not run {script}")
        if "ignore_failure" in entry:
            found.append(f"task {task}: ignore_failure")
        # The steps that run the task, then the steps that run a flow with such a step, and so on.
        pending, seen = [("task", task)], set()
        while pending:
            kind, name = pending.pop()
            for flow, definition in flows.items():
                for number, step in (definition.get("steps") or {}).items():
                    if step.get(kind) != name:
                        continue
                    if step.get("ignore_failure"):
                        found.append(f"flow {flow}, step {number}: ignore_failure")
                    if kind == "task" and name in ONLY_WITH_STRICT and (step.get("options") or {}).get("param1") != "strict":
                        continue
                    if flow not in seen:
                        seen.add(flow)
                        pending.append(("flow", flow))
        if "prepare_rlm_org" not in seen:
            found.append(f"flow prepare_rlm_org: it does not run {task}")
    return found


def _cci():
    return yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))


def test_the_build_stops_when_a_script_fails():
    harness.equal("cumulusci.yml", wiring_problems(_cci()), [])


def test_a_data_build_fails_on_a_draft_rating_record_and_a_refresh_only_logs_it():
    flag = "project_config.project__custom__"
    steps = [(step.get("when"), (step.get("options") or {}).get("param1"))
             for _, step in sorted(_cci()["flows"]["prepare_rating"]["steps"].items())
             if step.get("task") == "activate_rating_records"]
    harness.equal("prepare_rating runs one of the two steps: strict with refresh off, plain with refresh on", steps,
                  [(f"{flag}rating and {flag}rates and not {flag}refresh", "strict"),
                   (f"{flag}rating and {flag}rates and {flag}refresh", None)])


def test_the_build_check_fails_for_each_way_to_break_it():
    def step(cci, flow, kind, name):
        return next(item for item in cci["flows"][flow]["steps"].values() if item.get(kind) == name)

    for script, task in MUST_FAIL.items():
        flow = {"create_tax_engine": "prepare_tax", "activate_rating_records": "prepare_rating",
                "activate_price_adjustment_schedules": "prepare_price_adjustment_schedules"}.get(task, "prepare_core")
        broken = {
            "its step ignores a failure": lambda cci: step(cci, flow, "task", task).update(ignore_failure=True),
            "the step of its flow ignores a failure":
                lambda cci: step(cci, "prepare_rlm_org", "flow", flow).update(ignore_failure=True),
            "the task carries ignore_failure": lambda cci: cci["tasks"][task].update(ignore_failure=True),
            "the task runs another script": lambda cci: cci["tasks"][task]["options"].update(path="other.apex"),
            "its step is gone": lambda cci: step(cci, flow, "task", task).update(task="None"),
        }
        if task in ONLY_WITH_STRICT:
            broken["its step does not pass strict"] = lambda cci: step(cci, flow, "task", task).pop("options")
        for name, change in broken.items():
            cci = _cci()
            change(cci)
            harness.check(f"found: {task}: {name}", wiring_problems(cci))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
