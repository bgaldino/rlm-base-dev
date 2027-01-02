"""Unit tests for the pricing_procedure guard in tasks/rlm_configure_revenue_settings.py.

The platform refuses a default pricing procedure whose context definition does
not extend SalesTransactionContext__stdctx, after the Robot suite has already
cleared the existing default. The guard refuses first. No org: the SOQL runner
is stubbed.

Run:  <cci-venv-python> tests/cci_tasks/test_configure_revenue_settings_guard.py
"""

import logging
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import tasks, tasks.robot_utils, tasks.soql_utils  # noqa: E402,F401  (load before cumulusci shadows the tasks namespace)
import tasks.rlm_configure_revenue_settings as revenue  # noqa: E402
from tasks.rlm_configure_revenue_settings import (  # noqa: E402
    BASE_CONTEXT,
    DEFAULT_PRICING_PROCEDURE,
    TaskOptionsError,
    check_pricing_procedure_context,
)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("configure revenue settings guard")
check = harness.check


def _runner(procedure_contexts, inherited):
    calls = []

    def query(soql):
        calls.append(soql)
        if "FROM ExpressionSetDefinitionContextDefinition" in soql:
            return [{"ExpressionSetDefinitionId": f"P{i}", "ContextDefinitionApiName": c}
                    for i, c in enumerate(procedure_contexts)]
        for name, parent in inherited.items():
            if f"= '{name}'" in soql:
                return [{"InheritedFrom": parent}]
        return []

    query.calls = calls
    return query


def _refused(q, label="P"):
    try:
        check_pricing_procedure_context(q, label)
    except TaskOptionsError as exc:
        return str(exc)
    return None


def _passes(q, label="P"):
    try:
        check_pricing_procedure_context(q, label)
    except TaskOptionsError:
        return False
    return True


def _task_log(options=None, selected="", read_error=None):
    """What the task logs on a successful run, and the Robot command it started. ``selected`` is the pricing
    procedure the Revenue Settings page selects, as the reader returns it; ``read_error`` fails the reader."""
    logged, cmds, reads, checks = _task_run(options, selected, read_error)
    return logged, cmds[0]


def _task_run(options=None, selected="", read_error=None, seen=None):
    """Run the task: its log, the Robot commands it started, the reader's calls and the context checks it asked.
    ``seen``, a dict, gets the commands and checks also when the task raises."""
    repo = pathlib.Path(__file__).resolve().parent.parent.parent
    task = object.__new__(revenue.ConfigureRevenueSettings)
    task.org_config = SimpleNamespace(username="someone@example.com", name="my-scratch", scratch=True)
    task.project_config = SimpleNamespace(repo_root=str(repo), project__package__api_version="68.0")
    task.logger = logging.getLogger("revenue-settings-log")
    task.logger.propagate = False
    task.logger.setLevel(logging.DEBUG)
    records, commands = [], []
    handler = logging.Handler()
    handler.emit = lambda record: records.append(record.getMessage())
    task.logger.addHandler(handler)

    def fake_robot(cmd, **_kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    reads = []

    def reader(org_config, repo_root, unchanged="This task changed no promotions setup."):
        reads.append((org_config, repo_root, unchanged))
        if read_error:
            raise TaskOptionsError(f"{read_error} {unchanged}")
        return selected

    # The task imports the reader when it runs; the promotions module that holds it is not loaded here.
    promotions = SimpleNamespace(read_default_pricing_procedure=reader)
    with tempfile.TemporaryDirectory() as out, mock.patch.object(revenue.subprocess, "run", fake_robot), \
            mock.patch.object(revenue, "check_pricing_procedure_context") as checked, \
            mock.patch.object(revenue, "check_urllib3_for_robot"), \
            mock.patch.dict(sys.modules, {"tasks.rlm_promotions_setup": promotions}):
        task.options = {"outputdir": out, **(options or {})}
        try:
            task._run_task()
        finally:
            task.logger.removeHandler(handler)
            if seen is not None:
                seen.update(commands=commands, checks=[c.args[1] for c in checked.call_args_list])
    return "\n".join(records), commands, reads, [c.args[1] for c in checked.call_args_list]


def _own_procedure_checks():
    """A rebuild leaves the org's own selected pricing procedure alone unless pricing_procedure is passed."""
    logged, cmds, reads, checks = _task_run(selected="My Pricing Procedure")
    check("a procedure of the org's own is read from the page once, with the note for this task",
          len(reads) == 1 and reads[0][2] == "Revenue Settings was not changed.", str(reads))
    check("a procedure of the org's own is kept: the suite is given it, so it leaves the pill as it is",
          "PRICING_PROCEDURE:My Pricing Procedure" in cmds[0], str(cmds[0]))
    check("a procedure of the org's own is not checked against the shipped label", checks == [], str(checks))
    check("a procedure of the org's own is named in a warning that says it is kept and how to select the shipped one",
          "'My Pricing Procedure'" in logged and "is kept" in logged
          and f'-o pricing_procedure "{DEFAULT_PRICING_PROCEDURE}"' in logged, logged)
    check("a kept procedure is not reported as configured",
          "Revenue Settings configured: Usage Rating, Instant Pricing, Create Orders Flow." in logged, logged)
    for selected, what in (("", "none selected"), (DEFAULT_PRICING_PROCEDURE, "the shipped one selected")):
        logged, cmds, reads, checks = _task_run(selected=selected)
        # Passed explicitly: a PRICING_PROCEDURE in an inherited ROBOT_OPTIONS must not replace the checked one.
        check(f"with {what}, the shipped procedure is checked and passed to the suite",
              checks == [DEFAULT_PRICING_PROCEDURE] and f"PRICING_PROCEDURE:{DEFAULT_PRICING_PROCEDURE}" in cmds[0]
              and "is kept" not in logged and "configured: Pricing Procedure, " in logged, f"{checks} {cmds[0]}")
    logged, cmds, reads, checks = _task_run({"pricing_procedure": DEFAULT_PRICING_PROCEDURE},
                                            selected="My Pricing Procedure")
    check("an explicit pricing_procedure is set as before: no read, checked, passed to the suite",
          reads == [] and checks == [DEFAULT_PRICING_PROCEDURE]
          and f"PRICING_PROCEDURE:{DEFAULT_PRICING_PROCEDURE}" in cmds[0], f"{reads} {checks}")
    logged, cmds, reads, checks = _task_run({"pricing_procedure": "Another Pricing Procedure"},
                                            selected="My Pricing Procedure")
    check("an explicit pricing_procedure that is not the shipped one reaches the suite unchanged, checked, no read",
          reads == [] and checks == ["Another Pricing Procedure"]
          and "PRICING_PROCEDURE:Another Pricing Procedure" in cmds[0]
          and f"PRICING_PROCEDURE:{DEFAULT_PRICING_PROCEDURE}" not in cmds[0], f"{reads} {checks} {cmds[0]}")
    seen = {}
    try:
        _task_run(read_error="The org's default pricing procedure could not be read.", seen=seen)
        refused = None
    except TaskOptionsError as exc:
        refused = str(exc)
    check("a page that could not be read stops the task before the suite, saying Revenue Settings was not changed",
          bool(refused) and refused.endswith("Revenue Settings was not changed.")
          and seen == {"commands": [], "checks": []}, f"{refused} {seen}")
    repo = pathlib.Path(__file__).resolve().parent.parent.parent
    tasks.__path__ = [str(repo / "tasks")]  # the CumulusCI import empties it; cci puts it back when it loads the project
    import inspect
    from tasks.rlm_promotions_setup import read_default_pricing_procedure as real_reader
    check("the reader the task imports takes the note the task passes",
          "unchanged" in inspect.signature(real_reader).parameters, str(inspect.signature(real_reader)))
    yml = (repo / "cumulusci.yml").read_text()
    task_block = yml.split("\n  configure_revenue_settings:\n", 1)[1].split("\n\n", 1)[0]
    check("cumulusci.yml passes no pricing_procedure by default, so a build does not count as passing the option",
          "pricing_procedure:" not in task_block, task_block)


def main():
    logged, cmd = _task_log()
    check("the suite still gets the org", "ORG_ALIAS:someone@example.com" in cmd)
    named = [bad for bad in ("someone@example.com", "my-scratch", "ORG_ALIAS", "--variable", " ".join(cmd))
             if bad in logged]
    check("the task logs no org value and no Robot command", not named, str(named))
    check("the task still logs its step and suite",
          f"for the target org: {pathlib.Path(__file__).resolve().parent.parent.parent / revenue.DEFAULT_SUITE}" in logged, logged)
    _own_procedure_checks()
    check("extension of the base context passes",
          _passes(_runner(["RLM_SalesTransactionContext"],
                          {"RLM_SalesTransactionContext": BASE_CONTEXT})))
    check("the base context itself passes", _passes(_runner([BASE_CONTEXT], {})))
    check("a chained extension passes", _passes(_runner(["A"], {"A": "B", "B": BASE_CONTEXT})))
    msg = _refused(_runner(["RLM_ProductDiscoveryContext"],
                           {"RLM_ProductDiscoveryContext": "ProductDiscoveryContext__stdctx",
                            "ProductDiscoveryContext__stdctx": None}))
    check("another context is refused as not an extension", bool(msg) and "not an extension" in msg, str(msg))
    check("the refusal names the rule and the context",
          bool(msg) and BASE_CONTEXT in msg and "RLM_ProductDiscoveryContext" in msg, str(msg))
    msg = _refused(_runner(["RLM_ProductDiscoveryContext"],
                           {"RLM_ProductDiscoveryContext": "ProductDiscoveryContext__stdctx"}))
    check("a standard parent that returns no row is still refused as not an extension",
          bool(msg) and "not an extension" in msg, str(msg))
    msg = _refused(_runner(["ProductDiscoveryContext__stdctx"], {}))
    check("a procedure bound directly to another standard context is refused as not an extension",
          bool(msg) and "not an extension" in msg, str(msg))
    q = _runner(["A", "A"], {"A": "Other__stdctx"})
    q_rows = q("FROM ExpressionSetDefinitionContextDefinition")
    one_procedure = lambda soql: ([dict(r, ExpressionSetDefinitionId="P0") for r in q_rows]
                                  if "FROM ExpressionSetDefinitionContextDefinition" in soql else q(soql))
    msg = _refused(one_procedure)
    check("two junction rows of one procedure do not say the label matches several procedures",
          bool(msg) and "matches" not in msg, str(msg))
    msg = _refused(_runner([], {}))
    check("an unknown procedure is refused, saying it was not found",
          bool(msg) and "was not found" in msg, str(msg))
    msg = _refused(_runner(["A"], {"A": "B", "B": "A"}))
    check("an inheritance cycle terminates and says it could not resolve the chain",
          bool(msg) and "could not resolve" in msg and "not an extension" not in msg, str(msg))
    msg = _refused(_runner(["A"], {"A": "Gone"}))
    check("a parent with no context definition row says it was not found, not that it is not an extension",
          bool(msg) and "'Gone'" in msg and "was not found" in msg and "not an extension" not in msg, str(msg))
    chain = {f"C{i}": f"C{i + 1}" for i in range(6)}
    chain["C6"] = BASE_CONTEXT
    msg = _refused(_runner(["C0"], chain))
    check("a chain deeper than the cap says it could not resolve, not that it is not an extension",
          bool(msg) and "could not resolve" in msg, str(msg))
    check("a chain of exactly the cap depth still passes",
          _passes(_runner(["C2"], chain)))
    msg = _refused(_runner(["RLM_SalesTransactionContext", "RLM_ProductDiscoveryContext"],
                           {"RLM_SalesTransactionContext": BASE_CONTEXT}))
    check("two matches where one fails is refused and says the label is shared",
          bool(msg) and "RLM_ProductDiscoveryContext" in msg and "matches 2 procedures" in msg, str(msg))
    check("two matches that both pass pass",
          _passes(_runner(["A", "B"], {"A": BASE_CONTEXT, "B": BASE_CONTEXT})))
    suite = pathlib.Path(__file__).resolve().parent.parent.parent / "robot/rlm-base/tests/setup/configure_revenue_settings.robot"
    found = re.findall(r"^\$\{PRICING_PROCEDURE\}[ \t]{2,}(.+?)[ \t]*$", suite.read_text(), re.M)
    check("the task default label equals the Robot suite default, so one procedure is checked and set",
          found == [DEFAULT_PRICING_PROCEDURE], f"{found} vs {DEFAULT_PRICING_PROCEDURE}")
    q = _runner([BASE_CONTEXT], {})
    check_pricing_procedure_context(q, "O'Neil")
    check("the label is escaped in SOQL", "'O\\'Neil'" in q.calls[0], q.calls[0])
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
