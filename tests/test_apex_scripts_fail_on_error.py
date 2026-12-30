#!/usr/bin/env python3
"""An anonymous Apex script of the build ends in an uncaught error when its work failed.

    python tests/test_apex_scripts_fail_on_error.py

CumulusCI fails an Apex step only when the script ends in an uncaught exception. A script that catches
the error and writes it to the debug log makes the step pass. No org: this reads the scripts'
source and cumulusci.yml. It finds a catch that does not rethrow. It does not find a script that counts or
logs a refused request or a partly failed update without a catch; LEFT_AS_IS names the known ones.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))

import yaml  # noqa: E402

from _harness import Harness  # noqa: E402

APEX = REPO / "scripts" / "apex"

# Script: the task that runs it. A catch in one of these must rethrow, and no step may ignore its failure.
MUST_FAIL = {
    "activatePriceAdjustmentSchedules.apex": "activate_price_adjustment_schedules",
    "createRuleLibrary.apex": "create_rule_library",
    "createDRORuleLibrary.apex": "create_dro_rule_library",
}

# Scripts that can still end normally after some of their work failed, and why each is as it is. A script
# with a catch that does not rethrow and that is not named here fails this test.
LEFT_AS_IS = {
    "activateLedgerRuleFilters.apex": "logs the rules it could not change; only its strict check mode throws",
    "activateRatingRecords.apex": "counts or logs partly failed updates and deletes in several places, and goes on",
    "clearUsageData.apex": "a partial delete is intended: the caller runs it again until nothing is left",
    "consumeUsageProfile.apex": "its catch collects the errors, and the script throws them together at the end",
    "createTaxEngine.apex": "logs a refused request, and does not tell a provider that is already there from a failure",
    "deactivateDecisionTables.apex": "counts the tables that failed and goes on; no flow runs it",
    "updateExpressionSetVersions.apex": "logs the error; no task runs it",
}

harness = Harness("apex scripts fail on error")

_COMMENT_OR_TEXT = re.compile(r"'(?:\\.|[^'\\\n])*'|//[^\n]*|/\*.*?\*/", re.DOTALL)
_CATCH = re.compile(r"\bcatch\s*\([^)]*\)\s*\{", re.IGNORECASE)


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


def test_the_build_check_fails_for_each_way_to_break_it():
    def step(cci, flow, kind, name):
        return next(item for item in cci["flows"][flow]["steps"].values() if item.get(kind) == name)

    for script, task in MUST_FAIL.items():
        flow = "prepare_core" if "library" in task else "prepare_price_adjustment_schedules"
        broken = {
            "its step ignores a failure": lambda cci: step(cci, flow, "task", task).update(ignore_failure=True),
            "the step of its flow ignores a failure":
                lambda cci: step(cci, "prepare_rlm_org", "flow", flow).update(ignore_failure=True),
            "the task carries ignore_failure": lambda cci: cci["tasks"][task].update(ignore_failure=True),
            "the task runs another script": lambda cci: cci["tasks"][task]["options"].update(path="other.apex"),
            "its step is gone": lambda cci: step(cci, flow, "task", task).update(task="None"),
        }
        for name, change in broken.items():
            cci = _cci()
            change(cci)
            harness.check(f"found: {task}: {name}", wiring_problems(cci))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
