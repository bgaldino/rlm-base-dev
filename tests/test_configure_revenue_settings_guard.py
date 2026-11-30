"""Unit tests for the pricing_procedure guard in tasks/rlm_configure_revenue_settings.py.

The platform refuses a default pricing procedure whose context definition does
not extend SalesTransactionContext__stdctx, after the Robot suite has already
cleared the existing default. The guard refuses first. No org: the SOQL runner
is stubbed.

Run:  <cci-venv-python> tests/test_configure_revenue_settings_guard.py
"""

import os
import pathlib
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tasks.robot_utils, tasks.soql_utils  # noqa: E402,F401  (load before cumulusci shadows the tasks namespace)
from tasks.rlm_configure_revenue_settings import (  # noqa: E402
    BASE_CONTEXT,
    DEFAULT_PRICING_PROCEDURE,
    TaskOptionsError,
    check_pricing_procedure_context,
)

_passed = _total = 0


def check(label, cond, detail=""):
    global _passed, _total
    _total += 1
    if cond:
        _passed += 1
        print(f"  [PASS] {label}")
    else:
        print(f"  [FAIL] {label}  {detail}")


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


def main():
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
    suite = pathlib.Path(__file__).resolve().parent.parent / "robot/rlm-base/tests/setup/configure_revenue_settings.robot"
    found = re.findall(r"^\$\{PRICING_PROCEDURE\}[ \t]{2,}(.+?)[ \t]*$", suite.read_text(), re.M)
    check("the task default label equals the Robot suite default, so one procedure is checked and set",
          found == [DEFAULT_PRICING_PROCEDURE], f"{found} vs {DEFAULT_PRICING_PROCEDURE}")
    q = _runner([BASE_CONTEXT], {})
    check_pricing_procedure_context(q, "O'Neil")
    check("the label is escaped in SOQL", "'O\\'Neil'" in q.calls[0], q.calls[0])
    print(f"{_passed}/{_total} checks passed")
    return 0 if _passed == _total else 1


if __name__ == "__main__":
    sys.exit(main())
