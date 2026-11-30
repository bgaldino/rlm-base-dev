"""Unit tests for the pricing_procedure guard in tasks/rlm_configure_revenue_settings.py.

The platform refuses a default pricing procedure whose context definition does
not extend SalesTransactionContext__stdctx, after the Robot suite has already
cleared the existing default. The guard refuses first. No org: the SOQL runner
is stubbed.

Run:  <cci-venv-python> tests/test_configure_revenue_settings_guard.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tasks.robot_utils, tasks.soql_utils  # noqa: E402,F401  (load before cumulusci shadows the tasks namespace)
from tasks.rlm_configure_revenue_settings import (  # noqa: E402
    BASE_CONTEXT,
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
            return [{"ContextDefinitionApiName": c} for c in procedure_contexts]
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
                           {"RLM_ProductDiscoveryContext": "ProductDiscoveryContext__stdctx"}))
    check("another context is refused", msg is not None)
    check("the refusal names the rule and the context",
          bool(msg) and BASE_CONTEXT in msg and "RLM_ProductDiscoveryContext" in msg, str(msg))
    check("an unknown procedure is refused", _refused(_runner([], {})) is not None)
    check("an inheritance cycle terminates and is refused",
          _refused(_runner(["A"], {"A": "B", "B": "A"})) is not None)
    q = _runner([BASE_CONTEXT], {})
    check_pricing_procedure_context(q, "O'Neil")
    check("the label is escaped in SOQL", "'O\\'Neil'" in q.calls[0], q.calls[0])
    print(f"{_passed}/{_total} checks passed")
    return 0 if _passed == _total else 1


if __name__ == "__main__":
    sys.exit(main())
