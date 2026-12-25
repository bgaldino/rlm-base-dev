#!/usr/bin/env python3
"""The filtered ledger rules agree across the five places that must match: the qb-billing rows, the class
formula on both line objects, the filters in activateLedgerRuleFilters.apex, the CCI task, and the flow.

A mismatch fails in no visible way in an org: the line posts to 4100 instead.

Run: `python tests/test_billing_ledger_rules.py` (offline, no dependencies).
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _harness import Harness  # noqa: E402
from tasks import rlm_ledger_rules as task_module  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
harness = Harness("billing ledger rules")
check = harness.equal

PLAN = REPO / "datasets/sfdmu/qb/en-US/qb-billing"
APEX = (REPO / "scripts/apex/activateLedgerRuleFilters.apex").read_text(encoding="utf-8")
FIELD = "RLM_Ledger_Class__c"
# class -> the account its lines credit on an invoice and debit on a credit memo
ACCOUNT = {"Subscription": "2200", "Deferred Service": "2210", "Service": "4200"}
GENERAL = {"InvoiceLine": "USD Revenue Rule", "CreditMemoLine": "USD CML Charges"}
DATES = {"InvoiceLine": ("InvoiceLineStartDate", "InvoiceLineEndDate"), "CreditMemoLine": ("StartDate", "EndDate")}


def rows(name):
    with open(PLAN / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def apex_map(name):
    body = re.search(rf"{name} = new Map<String, String>\{{(.*?)\}};", APEX, re.S)
    return dict(re.findall(r"'([^']+)' => '([^']+)'", body.group(1))) if body else {}


def formula(obj):
    tree = ElementTree.parse(REPO / f"unpackaged/post_billing/objects/{obj}/fields/{FIELD}.field-meta.xml")
    return tree.getroot().findtext("{http://soap.sforce.com/2006/04/metadata}formula")


RULES = {r["Name"]: r for r in rows("GeneralLedgerAcctAsgntRule.csv")}
FILTERS = apex_map("CLASS_BY_RULE")


def test_rules_and_filters():
    check("six filtered rules in the script", len(FILTERS), 6)
    check("every rule at priority 0 has a filter, and the reverse",
          {n for n, r in RULES.items() if r["Priority"] == "0"}, set(FILTERS))
    for name, value in FILTERS.items():
        rule = RULES.get(name, {})
        kind = rule.get("TransactionType")
        accounts = ("1100", ACCOUNT.get(value)) if kind == "InvoiceLine" else (ACCOUNT.get(value), "1100")
        check(f"{name}: status, conditions, amount", (rule.get("Status"), rule.get("FilterCriteria"), rule.get("TransactionAmountField")),
              ("Inactive", "All", "ChargeAmount"))
        check(f"{name}: debit and credit", (rule.get("DebitGeneralLedgerAccount.AccountingCode"),
                                            rule.get("CreditGeneralLedgerAccount.AccountingCode")), accounts)
    check("one rule per class on each object",
          Counter((RULES[n]["TransactionType"], v) for n, v in FILTERS.items() if n in RULES),
          Counter((o, v) for o in GENERAL for v in ACCOUNT))
    for obj, name in GENERAL.items():
        check(f"the general {obj} rule is Active at 1", (RULES[name]["Status"], RULES[name]["Priority"]), ("Active", "1"))


def test_nothing_posts_twice():
    active = Counter((r["LegalEntity.Name"], r["TransactionType"], r["Priority"])
                     for r in RULES.values() if r["Status"] == "Active")
    check("no two Active rules share entity, type and priority", [k for k, n in active.items() if n > 1], [])
    retired = apex_map("REPLACED_BY")
    check("no retired rule is still loaded", [n for n in retired if n in RULES], [])
    check("every replacement is the general invoice line rule", set(retired.values()), {GENERAL["InvoiceLine"]})


def test_accounts_ship():
    accounts = {r["AccountingCode"]: r for r in rows("GeneralLedgerAccount.csv")}
    for code in ("1100", "4100", *ACCOUNT.values()):
        check(f"account {code} is in the plan, on the rules' legal entity",
              accounts.get(code, {}).get("LegalEntity.Name"), "Default Legal Entity - US")


# Spelled out, so that a class on the wrong branch, or an arrears test turned round, fails here. In an
# org it fails nowhere: the line posts to the wrong account.
SERVICE = "OR(ISPICKVAL(Product2.Family, 'Services'), ISPICKVAL(Product2.Family, 'Service'))"
EXPECTED_FORMULA = ("IF(AND(END > START, NOT(CONTAINS(Product2.BillingPolicy.Name, 'Arrears'))), "
                    f"IF({SERVICE}, 'Deferred Service', 'Subscription'), IF({SERVICE}, 'Service', 'Product'))")


def test_formula():
    shapes = set()
    for obj, (start, end) in DATES.items():
        text = formula(obj)
        check(f"{obj}: compares {end} with {start}", f"{end} > {start}" in text, True)
        # The other string literals are the family values and the policy word.
        values = set(re.findall(r"'([^']+)'", text)) - {"Services", "Arrears"}
        check(f"{obj}: returns every filtered class and Product", values, set(ACCOUNT) | {"Product"})
        shapes.add(text.replace(end, "END").replace(start, "START"))
    check("both formulas are the same apart from the dates", len(shapes), 1)
    check("the formula picks each class on the right branch", {re.sub(r"\s+", " ", s).strip() for s in shapes}, {EXPECTED_FORMULA})
    check("both family spellings are read", all(f"'{f}'" in formula("InvoiceLine") for f in ("Services", "Service")), True)
    policies = {r["Name"] for r in rows("BillingPolicy.csv")}
    check("the policy word marks the arrears policy and no other", {p for p in policies if "Arrears" in p},
          {"Billing Policy - Arrears"})


def test_script():
    check("compares with Equals: 'Deferred Service' contains 'Service'",
          ("Operation = 'Equals'" in APEX, "'Contains'" in APEX), (True, False))
    check("deletes nothing", re.search(r"^\s*(delete|Database\.delete|undelete)\b", APEX, re.M), None)
    check("only a rule at priority 0 is touched", "else if (rule.Priority != 0) {" in APEX, True)
    writes = re.findall(r"^\s*(?:update|insert|upsert)\b.*;|^if \(!checkOnly\) \{$|\bDatabase\.\w+", APEX, re.M)
    check("writes in order, and never in check mode", [w.strip() for w in writes],
          ["if (!checkOnly) {", "update toDeactivate;", "insert newRows;", "update toActivate;"])
    check("names each rule it sets Inactive, and how to keep it",
          ("'RETIRED   ') + oldName" in APEX, "give it a filter row and a priority" in APEX), (True, True))
    check("retires only an unfiltered rule that is not behind the general one",
          ("!rowsByRule.containsKey(rule.Id)" in APEX, "rule.Priority <= priorityByEntity.get(rule.LegalEntityId)" in APEX),
          (True, True))
    check("field name", f"FIELD_NAME = '{FIELD}'" in APEX, True)
    check("the same field in the task", (task_module.LEDGER_FIELD, set(task_module.LEDGER_OBJECTS)), (FIELD, set(GENERAL)))


def sf(records=None, code=0, stdout=None):
    """A stand-in for subprocess.run that answers with these Tooling API rows."""
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        body = json.dumps({"status": code, "result": {"records": records}}) if stdout is None else stdout
        return SimpleNamespace(returncode=code, stdout=body, stderr="")
    run.calls = calls
    return run


BOTH = [{"TableEnumOrId": "InvoiceLine"}, {"TableEnumOrId": "CreditMemoLine"}]


def test_field_check():
    run = sf(BOTH)
    check("field on both objects", task_module.objects_without_field("me", run=run), [])
    check("asks the Tooling API, which lists a field nobody has access to", "--use-tooling-api" in run.calls[0], True)
    check("asks by the name without __c", "DeveloperName = 'RLM_Ledger_Class'" in " ".join(run.calls[0]), True)
    check("field on one object", task_module.objects_without_field("me", run=sf(BOTH[:1])), ["CreditMemoLine"])
    check("field on neither", task_module.objects_without_field("me", run=sf([])), ["InvoiceLine", "CreditMemoLine"])
    def no_cli(*_, **__):
        raise FileNotFoundError("sf")
    for label, run in (("a failed query", sf(BOTH, code=1)), ("no JSON", sf(stdout="oops")), ("no rows key", sf(None)),
                       ("no sf command", no_cli)):
        try:
            task_module.objects_without_field("me", run=run)
            outcome = "passed"
        except RuntimeError:
            outcome = "refused"
        check(f"{label} is not 'the field is there'", outcome, "refused")


def run_task(param1, missing):
    """What the task does: 'ran' (Apex sent), 'warned', or 'refused'."""
    seen = []
    task = SimpleNamespace(org_config=SimpleNamespace(username="me"), options={"param1": param1},
                           logger=SimpleNamespace(warning=lambda m: seen.append("warned")))
    cls = type("Task", (task_module.ActivateLedgerRuleFilters,), {"__init__": lambda self: None})
    obj = cls()
    obj.__dict__.update(vars(task))
    parent = task_module.FileBasedAnonymousApexTask
    saved, real = parent._run_task, task_module.objects_without_field

    def answer(_org):
        if isinstance(missing, Exception):
            raise missing
        return missing
    parent._run_task, task_module.objects_without_field = (lambda self: seen.append("ran")), answer
    try:
        obj._run_task()
    except task_module.CommandException:
        seen.append("refused")
    finally:
        parent._run_task, task_module.objects_without_field = saved, real
    return seen


def test_task():
    gone = ["InvoiceLine"]
    check("field there: runs the script", run_task(None, []), ["ran"])
    check("field missing: refuses before any Apex", run_task(None, gone), ["refused"])
    check("field missing, check: reports and does not fail", run_task("check", gone), ["warned"])
    check("field missing, check,strict: fails", run_task("check, strict", gone), ["refused"])
    check("field not readable: refuses, even in check", run_task("check", RuntimeError("x")), ["refused"])


def block(name, section):
    """The YAML lines of one task or flow in cumulusci.yml."""
    text = (REPO / "cumulusci.yml").read_text(encoding="utf-8")
    text = text[re.search(rf"^{section}:$", text, re.M).end():]
    found = re.search(rf"^  {name}:\n(.*?)(?=^  \S|^\S|\Z)", text, re.M | re.S)
    return found.group(1) if found else ""


def steps(flow):
    """[(number, task, the step's lines)] in file order."""
    parts = re.split(r"^      (\d+):\n", block(flow, "flows"), flags=re.M)
    out = []
    for number, body in zip(parts[1::2], parts[2::2]):
        named = re.search(r"^        task: (\S+)", body, re.M)
        out.append((int(number), named.group(1) if named else None, body))
    return out


def test_flows():
    task = block("activate_ledger_rule_filters", "tasks")
    check("task class and script", (re.search(r"class_path: (\S+)", task).group(1), re.search(r"path: (scripts\S+)", task).group(1)),
          ("tasks.rlm_ledger_rules.ActivateLedgerRuleFilters", "scripts/apex/activateLedgerRuleFilters.apex"))
    billing = {name: (n, body) for n, name, body in steps("prepare_billing")}
    check("runs after the field deploy and the data load",
          billing["deploy_post_billing"][0] < billing["insert_billing_data"][0] < billing["activate_ledger_rule_filters"][0], True)
    check("the build writes, it does not only check", "param1" in billing["activate_ledger_rule_filters"][1], False)
    ready = [body for _, name, body in steps("check_org_readiness") if name == "activate_ledger_rule_filters"]
    check("the readiness flow only checks", [re.findall(r"param1: (.*)", b) for b in ready], [["check"]])


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
