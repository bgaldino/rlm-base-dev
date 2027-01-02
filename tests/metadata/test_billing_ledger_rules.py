#!/usr/bin/env python3
"""The filtered ledger rules agree across the places that must match: the qb-billing and mfg-billing rows,
the class formula on both line objects, the filters in activateLedgerRuleFilters.apex, the CCI task, and the flow.

A mismatch fails in no visible way in an org: the line posts to 4100 instead.

Run: `python tests/metadata/test_billing_ledger_rules.py` (offline, no dependencies).
"""
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from _harness import Harness  # noqa: E402
from repo_paths import tracked_paths  # noqa: E402
from tasks import rlm_ledger_rules as task_module  # noqa: E402
from tasks.rlm_apex_file import ApexException  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
harness = Harness("billing ledger rules")
check = harness.equal

PLAN = REPO / "datasets/sfdmu/qb/en-US/qb-billing"
MFG_PLAN = REPO / "datasets/sfdmu/mfg/en-US/mfg-billing"
APEX = (REPO / "scripts/apex/activateLedgerRuleFilters.apex").read_text(encoding="utf-8")
FIELD = "RLM_Ledger_Class__c"
# class -> the account its lines credit on an invoice and debit on a credit memo
ACCOUNT = {"Subscription": "2200", "Deferred Service": "2210", "Service": "4200"}
GENERAL = {"InvoiceLine": "USD Revenue Rule", "CreditMemoLine": "USD CML Charges"}
DATES = {"InvoiceLine": ("InvoiceLineStartDate", "InvoiceLineEndDate"), "CreditMemoLine": ("StartDate", "EndDate")}


def rows(name, plan=PLAN):
    """The CSV's rows. A blank and `#N/A` load the same, so both read as ""."""
    with open(plan / name, encoding="utf-8-sig", newline="") as f:
        return [{k: "" if v == "#N/A" else v for k, v in r.items()} for r in csv.DictReader(f)]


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
        check(f"{name}: status, conditions, amount, entity",
              (rule.get("Status"), rule.get("FilterCriteria"), rule.get("TransactionAmountField"), rule.get("LegalEntity.Name")),
              ("Inactive", "All", "ChargeAmount", "Default Legal Entity - US"))
        check(f"{name}: debit and credit", (rule.get("DebitGeneralLedgerAccount.AccountingCode"),
                                            rule.get("CreditGeneralLedgerAccount.AccountingCode")), accounts)
    check("one rule per class on each object",
          Counter((RULES[n]["TransactionType"], v) for n, v in FILTERS.items() if n in RULES),
          Counter((o, v) for o in GENERAL for v in ACCOUNT))
    for obj, name in GENERAL.items():
        check(f"the general {obj} rule is Active at 1, on the same entity",
              (RULES[name]["Status"], RULES[name]["Priority"], RULES[name]["LegalEntity.Name"]), ("Active", "1", "Default Legal Entity - US"))


def test_nothing_posts_twice():
    active = Counter((r["LegalEntity.Name"], r["TransactionType"], r["Priority"])
                     for r in RULES.values() if r["Status"] == "Active")
    check("no two Active rules share entity, type and priority", [k for k, n in active.items() if n > 1], [])
    retired = apex_map("REPLACED_BY")
    check("no retired rule is still loaded", [n for n in retired if n in RULES], [])
    check("the three older rules, and the general rule that posts their lines now", retired, {name: "USD Revenue Rule" for name in (
        "USD Revenue Rule - Equipment", "USD Invoice Line Hardware",
        "USD Invoice Line Journal Entry Rule - SaaS Subscription Invoice (Deferred Revenue)")})


def test_accounts_ship():
    accounts = {r["AccountingCode"]: r for r in rows("GeneralLedgerAccount.csv")}
    for code in ("1100", "4100", *ACCOUNT.values()):
        check(f"account {code} is in the plan, on the rules' legal entity",
              accounts.get(code, {}).get("LegalEntity.Name"), "Default Legal Entity - US")


def posts_twice(sets):
    """[(entity, type, priority)] two rules without a filter share once every set is in one org. A rule of the
    same name is one record there, so it counts once."""
    merged = {r["Name"]: (r["LegalEntity.Name"], r["TransactionType"], r["Priority"])
              for rules in sets for r in rules if r["Name"] not in FILTERS and r["Status"] == "Active"}
    return sorted(k for k, n in Counter(merged.values()).items() if n > 1)


def test_both_data_sets():
    """qb-billing and mfg-billing each ship the rules, and one org may hold both. A record they share must
    say the same in both, or the last load changes the other's postings."""
    # Tracked files only: a local extraction (gitignored, datasets/sfdmu/extractions/) holds a copy.
    found = [str(p) for p in (REPO / "datasets/sfdmu").rglob("GeneralLedgerAcctAsgntRule.csv")]
    plans = sorted(map(Path, tracked_paths(found, str(REPO))))
    check("the two billing plans, and no other, ship ledger rules", {p.parent for p in plans}, {PLAN, MFG_PLAN})
    mfg_rules = {r["Name"]: r for r in rows("GeneralLedgerAcctAsgntRule.csv", MFG_PLAN)}
    check("mfg ships the general rules and all six filtered ones",
          sorted((set(FILTERS) | set(GENERAL.values())) - set(mfg_rules)), [])
    check("every mfg rule is qb's, word for word", [n for n, r in mfg_rules.items() if r != RULES.get(n)], [])
    accounts = {r["AccountingCode"]: r for r in rows("GeneralLedgerAccount.csv")}
    mfg_accounts = {r["AccountingCode"]: r for r in rows("GeneralLedgerAccount.csv", MFG_PLAN)}
    check("every mfg account is qb's, word for word",
          [c for c, r in mfg_accounts.items() if r != accounts.get(c)], [])
    check("no two sets post a rule without a filter for one entity, type and priority",
          posts_twice([rows(p.name, p.parent) for p in plans]), [])
    old = dict(RULES["USD Revenue Rule"], Name="USD Revenue Rule - Equipment")
    check("...and the old mfg rule beside qb's would be caught", posts_twice([RULES.values(), [old]]),
          [("Default Legal Entity - US", "InvoiceLine", "1")])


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


def squeeze(text):
    return re.sub(r"\s+", " ", text).strip()


# The conditions that decide what the script writes, reports and refuses. Nothing offline can run Apex, and
# each of these wrong still compiles, so they are pinned word for word (white space and comments aside). Even a
# harmless rewrite of the script must therefore update the pins. An Apex test class could run the logic instead,
# but it would have to be deployed to every org. prepare_billing (billing, with qb or mfg) runs the script and
# reads its result back.
SCRIPT_LOGIC = {
    "param1 check, and only that, stops the writes": "Boolean checkOnly = modes.contains('check');",
    "reads param1 in full, and refuses an unknown word": """
Set<String> modes = new Set<String>();
for (String mode : '%%%PARAM_1%%%'.toLowerCase().split(',')) {
    modes.add(mode.trim());
}
modes.removeAll(new Set<String>{ '', '%%%' + 'param_1' + '%%%' });
Set<String> unknownModes = modes.clone();
unknownModes.removeAll(new Set<String>{ 'check', 'strict' });
if (!unknownModes.isEmpty()) {
    throw new LedgerRuleFilterException(""",
    "looks up the six rules, the older ones and the general ones, and every filter row they have": """
Set<String> allNames = new Set<String>(CLASS_BY_RULE.keySet());
allNames.addAll(REPLACED_BY.keySet());
allNames.addAll(REPLACED_BY.values());
Map<String, List<GeneralLedgerAcctAsgntRule>> rulesByName = new Map<String, List<GeneralLedgerAcctAsgntRule>>();
Set<Id> ruleIds = new Set<Id>();
for (GeneralLedgerAcctAsgntRule rule : [
    SELECT Id, Name, Status, Priority, LegalEntityId, TransactionType
    FROM GeneralLedgerAcctAsgntRule
    WHERE Name IN :allNames
]) {
    if (!rulesByName.containsKey(rule.Name)) {
        rulesByName.put(rule.Name, new List<GeneralLedgerAcctAsgntRule>());
    }
    rulesByName.get(rule.Name).add(rule);
    ruleIds.add(rule.Id);
}
Map<Id, List<BillingBatchFilterCriteria>> rowsByRule = new Map<Id, List<BillingBatchFilterCriteria>>();
for (BillingBatchFilterCriteria row : [
    SELECT BatchCriteriaId, ObjectName, ColumnEnum, CustomCriteriaFieldName, Operation, Value
    FROM BillingBatchFilterCriteria
    WHERE BatchCriteriaId IN :ruleIds
]) {
    if (!rowsByRule.containsKey(row.BatchCriteriaId)) {
        rowsByRule.put(row.BatchCriteriaId, new List<BillingBatchFilterCriteria>());
    }
    rowsByRule.get(row.BatchCriteriaId).add(row);
}""",
    "a missing rule counts as needing attention": """
    List<GeneralLedgerAcctAsgntRule> found = rulesByName.get(name);
    if (found == null) {
        blocked.add(name);
        report.add('MISSING   ' + name""",
    "looks at every rule of that name, with the rows it has": """
    for (GeneralLedgerAcctAsgntRule rule : found) {
        List<BillingBatchFilterCriteria> rows = rowsByRule.containsKey(rule.Id)
            ? rowsByRule.get(rule.Id) : new List<BillingBatchFilterCriteria>();""",
    "retires only where the general rule is in the org": """
for (String oldName : REPLACED_BY.keySet()) {
    String newName = REPLACED_BY.get(oldName);
    if (!rulesByName.containsKey(oldName) || !rulesByName.containsKey(newName)) {
        continue;
    }
    Map<Id, Integer> priorityByEntity = new Map<Id, Integer>();""",
    "a row is right only when it is the only one and every part matches": """
        Boolean rowIsRight = rows.size() == 1
            && rows[0].ObjectName == rule.TransactionType
            && rows[0].ColumnEnum == 'TransactionJournalingCustomField'
            && FIELD_NAME.equals(rows[0].CustomCriteriaFieldName)
            && rows[0].Operation == 'Equals'
            && rows[0].Value == CLASS_BY_RULE.get(name);
        if (!rows.isEmpty() && !rowIsRight) {
            blocked.add(name);
            report.add('LEFT      ' + name""",
    "a rule with another priority is left alone": "} else if (rule.Priority != 0) { blocked.add(name); report.add('LEFT      ' + name",
    "a ready rule is skipped": """
        } else if (rowIsRight && rule.Status == 'Active') {
            ready++;
            intended.put(rule.Id, CLASS_BY_RULE.get(name));
            report.add('READY     ' + name);
        } else {
            pending++;
            report.add((checkOnly ? 'NOT READY ' : 'ACTIVATED ') + name""",
    "a row is added only where there is none, with the rule set Inactive first": """
            if (rows.isEmpty()) {
                if (rule.Status == 'Active') {
                    toDeactivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Inactive'));
                }
                newRows.add(new BillingBatchFilterCriteria(
                    BatchCriteriaId = rule.Id,
                    ObjectName = rule.TransactionType,
                    ColumnEnum = 'TransactionJournalingCustomField',
                    CustomCriteriaFieldName = FIELD_NAME,
                    CriteriaFieldType = 'Text',
                    Operation = 'Equals',
                    Value = CLASS_BY_RULE.get(name),
                    CriteriaSequence = 1
                ));
            }
            toActivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Active'));
            intended.put(rule.Id, CLASS_BY_RULE.get(name));""",
    "only an Active general rule counts, per legal entity": """
    for (GeneralLedgerAcctAsgntRule rule : rulesByName.get(newName)) {
        if (rule.Status == 'Active') {
            priorityByEntity.put(rule.LegalEntityId, rule.Priority);
        }
    }""",
    "retires only an Active, unfiltered rule that is not behind the general one on its entity": """
        if (rule.Status == 'Active' && !rowsByRule.containsKey(rule.Id)
            && priorityByEntity.containsKey(rule.LegalEntityId)
            && rule.Priority <= priorityByEntity.get(rule.LegalEntityId)) {
            pending++;
            report.add((checkOnly ? 'TO RETIRE ' : 'RETIRED   ') + oldName""",
    "sets a retired rule Inactive, and says so in the intended state": """
            toDeactivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Inactive'));
            intended.put(rule.Id, 'Inactive');""",
    "writes in order, and never in check mode": "if (!checkOnly) { update toDeactivate; insert newRows; update toActivate; }",
    "prints the counts and a line for each rule": "' need attention.\\n' + String.join(report, '\\n'));",
    "a run that writes prints the state it intended": "if (!checkOnly) { System.debug(LoggingLevel.ERROR, 'INTENDED ' + JSON.serialize(intended)); }",
    "strict alone fails after the writes, names the rules, and does not say what it intended": """
System.debug(LoggingLevel.ERROR, '=== Filtered ledger rules' + (checkOnly ? ' (check only, nothing written)' : '')
    + ': ' + ready + ' ready, ' + pending + (checkOnly ? ' to fix' : ' changed (' + newRows.size() + ' filter rows added)')
    + ', ' + blocked.size() + ' need attention.\\n' + String.join(report, '\\n'));
if (!checkOnly && modes.contains('strict') && !blocked.isEmpty()) {
    throw new LedgerRuleFilterException(blocked.size() + ' ledger rule(s) need attention: ' + String.join(blocked, '; ')
        + '. This run is undone, so no rule was activated or retired and no filter row was added. The report above '
        + 'says what to do for each rule; then run activate_ledger_rule_filters again.');
}
if (!checkOnly) { System.debug(LoggingLevel.ERROR, 'INTENDED '""",
    "check,strict fails on a rule to fix and on one that needs attention": """
if (checkOnly && pending + blocked.size() > 0) {
    String advice = 'Lines of a rule that is not ready post to the general account. '
        + 'Run activate_ledger_rule_filters after every load of a billing plan.';
    if (modes.contains('strict')) {
        throw new LedgerRuleFilterException((pending + blocked.size()) + ' ledger rule(s) not ready. ' + advice);""",
}


def test_script():
    check("compares with Equals: 'Deferred Service' contains 'Service'",
          ("Operation = 'Equals'" in APEX, "'Contains'" in APEX), (True, False))
    check("deletes nothing", re.search(r"^\s*(delete|Database\.delete|undelete)\b", APEX, re.M), None)
    writes = re.findall(r"^\s*(?:update|insert|upsert)\b.*;|\bDatabase\.\w+", APEX, re.M)
    check("writes nothing else", [w.strip() for w in writes], ["update toDeactivate;", "insert newRows;", "update toActivate;"])
    code = squeeze(re.sub(r"^\s*//.*$", "", APEX, flags=re.M))
    for label, text in SCRIPT_LOGIC.items():
        check(label, code.count(squeeze(text)), 1)
    check("says how to keep an older rule", "give it a filter row and a priority" in APEX, True)
    # A catch would keep the writes of a failed strict run, which its message says are undone.
    check("nothing catches an error", re.findall(r"\bcatch\b", code, re.I), [])
    order = ["update toDeactivate;", "insert newRows;", "update toActivate;",
             "throw new LedgerRuleFilterException(blocked.size()", "'INTENDED "]
    check("the writes, then the strict throw, then the one INTENDED line",
          re.findall("|".join(re.escape(squeeze(text)) for text in order), code), [squeeze(text) for text in order])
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
    check("asks the org it was given", run.calls[0][run.calls[0].index("--target-org") + 1], "me")
    check("field on one object", task_module.objects_without_field("me", run=sf(BOTH[:1])), ["CreditMemoLine"])
    saved, task_module.subprocess.run = task_module.subprocess.run, sf(BOTH)
    try:
        check("calls sf when no stand-in is given", task_module.objects_without_field("me"), [])
    finally:
        task_module.subprocess.run = saved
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


RULE_ID, OLD_ID = "1KN000000000001AAA", "1KN000000000002AAA"
INTENT = {RULE_ID: "Service", OLD_ID: "Inactive"}


def org_state(rule=None, row=None, old=None, rows=None):
    """A stand-in for subprocess.run: one filtered rule with its row, and one retired rule, with these changes."""
    rules = [{"Id": RULE_ID, "Name": "Filtered", "Status": "Active", "Priority": 0, "TransactionType": "InvoiceLine", **(rule or {})},
             {"Id": OLD_ID, "Name": "Old", "Status": "Inactive", "Priority": 1, "TransactionType": "InvoiceLine", **(old or {})}]
    good = {"BatchCriteriaId": RULE_ID, "ObjectName": "InvoiceLine", "ColumnEnum": "TransactionJournalingCustomField",
            "CustomCriteriaFieldName": FIELD, "Operation": "Equals", "Value": "Service", **(row or {})}
    filters = [good] if rows is None else [good] * rows
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        records = filters if "FROM BillingBatchFilterCriteria" in " ".join(cmd) else rules
        return SimpleNamespace(returncode=0, stdout=json.dumps({"status": 0, "result": {"records": records}}), stderr="")
    run.calls = calls
    return run


def test_read_back():
    run = org_state()
    held, wrong = task_module.read_back("me", INTENT, run=run)
    check("the intended state: both rules shown, nothing wrong", (len(held), wrong), (2, []))
    check("shows what it read", held[0], f"Filtered: Active, priority 0, filter rows: {FIELD} Equals Service")
    texts = sorted(c[c.index("-q") + 1] for c in run.calls)
    check("reads every field it compares, by rule Id", [re.sub(r"IN \(.*\)", "IN", q) for q in texts], [
        "SELECT BatchCriteriaId, ObjectName, ColumnEnum, CustomCriteriaFieldName, Operation, Value "
        "FROM BillingBatchFilterCriteria WHERE BatchCriteriaId IN",
        "SELECT Id, Name, Status, Priority, TransactionType FROM GeneralLedgerAcctAsgntRule WHERE Id IN"])
    check("asks for the intended rules", [set(re.findall(r"1KN\w+", q)) for q in texts], [set(INTENT)] * 2)
    check("reads the org it was given", {c[c.index("--target-org") + 1] for c in run.calls}, {"me"})
    for label, change in (
            ("a rule still Inactive", {"rule": {"Status": "Inactive"}}), ("another priority", {"rule": {"Priority": 1}}),
            ("no filter row", {"rows": 0}), ("two filter rows", {"rows": 2}), ("another value", {"row": {"Value": "Product"}}),
            ("another field", {"row": {"CustomCriteriaFieldName": "X__c"}}), ("another operation", {"row": {"Operation": "Contains"}}),
            ("the field name in another case, which the platform can not evaluate", {"row": {"CustomCriteriaFieldName": FIELD.lower()}}),
            ("a blank value", {"row": {"Value": None}}),
            ("another object", {"row": {"ObjectName": "CreditMemoLine"}}), ("another column", {"row": {"ColumnEnum": "X"}}),
            ("a retired rule still Active", {"old": {"Status": "Active"}})):
        check(f"{label} is wrong", len(task_module.read_back("me", INTENT, run=org_state(**change))[1]), 1)
    for value in ("SERVICE", "service"):
        check(f"the value {value} is right: the platform ignores its case",
              task_module.read_back("me", INTENT, run=org_state(row={"Value": value}))[1], [])
    check("a rule that is gone is wrong", len(task_module.read_back("me", {**INTENT, "1KN000000000003AAA": "Service"}, run=org_state())[1]), 1)
    check("nothing intended: nothing read", task_module.read_back("me", {}, run=sf(code=1)), ([], []))
    check("finds the intended state in the output", task_module.intended_state(["=== x", "INTENDED " + json.dumps(INTENT)]), INTENT)
    for label, lines in (("no line", ["x"]), ("cut line", ['INTENDED {"a']), ("two lines", ["INTENDED {}", "INTENDED {}"]),
                         ("no Id", ['INTENDED {"x\'y": "Service"}'])):
        try:
            outcome = task_module.intended_state(lines)
        except RuntimeError:
            outcome = "refused"
        check(f"{label}: does not pass as nothing intended", outcome, "refused")


def run_task(param1, missing, wrong=(), log=True, fails=False, errors=None, given=None):
    """What the task does: 'ran' (Apex sent), 'read back', 'warned', or 'refused'. The text of its error is added to
    `errors`, and the param1 the Apex step gets to `given`."""
    seen = []
    cls = type("Task", (task_module.ActivateLedgerRuleFilters,), {"__init__": lambda self: None})
    obj = cls()
    obj.org_config, obj.options = SimpleNamespace(username="me"), {"param1": param1}
    obj.logger = SimpleNamespace(warning=lambda m: seen.append("warned"), info=lambda m: seen.append("shown") if m == "READ BACK a rule" else None, debug=lambda m: None, error=lambda m: None)
    parent = task_module.FileBasedAnonymousApexTask
    names = ("objects_without_field", "read_back")
    saved, real = parent._run_task, {n: getattr(task_module, n) for n in names}

    def apex(self):
        seen.append("ran")
        if given is not None:
            given.append(self.options.get("param1"))
        if fails:
            self._check_result({"status": 1, "data": {"compiled": True, "success": False, "exceptionMessage": "x: rule A; rule B"}})
        logs = "12:00:00.0 (1)|USER_DEBUG|[1]|ERROR|INTENDED " + json.dumps(INTENT).replace('"', "&quot;") if log else ""
        self._check_result({"status": 0, "result": {"compiled": True, "success": True, "logs": logs}})

    def answer(org):
        check("checks the field in the task's org", org, "me")
        if isinstance(missing, Exception):
            raise missing
        return missing

    def held(org, intended):
        seen.append("read back")
        check("reads back what the script intended, in the task's org", (org, intended), ("me", INTENT))
        if isinstance(wrong, Exception):
            raise wrong
        return ["a rule"], list(wrong)
    parent._run_task, task_module.objects_without_field, task_module.read_back = apex, answer, held
    try:
        obj._run_task()
    except (task_module.CommandException, ApexException) as exc:
        seen.append("refused")
        if errors is not None:
            errors.append(str(exc))
    finally:
        parent._run_task = saved
        for n in names:
            setattr(task_module, n, real[n])
    return seen


def test_task():
    gone = ["InvoiceLine"]
    check("field there: runs the script, then reads the rules back", run_task(None, []), ["ran", "read back", "shown"])
    check("the org holds something else: fails", run_task(None, [], wrong=["x"]), ["ran", "read back", "shown", "refused"])
    check("the read-back can not run: fails", run_task(None, [], wrong=RuntimeError("x")), ["ran", "read back", "refused"])
    check("the script did not say what it intended: fails", run_task(None, [], log=False), ["ran", "refused"])
    given = []
    check("a script that throws fails the task", [run_task(m, [], fails=True, given=given) for m in (None, "strict", "check,strict")], [["ran", "refused"]] * 3)
    errors = []
    run_task("strict", [], fails=True, errors=errors)
    check("the task's error is the script's message, which names the rules", ["rule A; rule B" in e for e in errors], [True])
    check("strict that passes is read back", [run_task(m, [], given=given) for m in ("strict", " Strict")], [["ran", "read back", "shown"]] * 2)
    check("the script gets the param1 the task was given", given, [None, "strict", "check,strict", "strict", " Strict"])
    check("strict, and the org holds something else: fails", run_task("strict", [], wrong=["x"]), ["ran", "read back", "shown", "refused"])
    check("check mode reads nothing back", [run_task(m, []) for m in ("check", "Check, strict")], [["ran"], ["ran"]])
    check("field missing: refuses before any Apex", run_task(None, gone), ["refused"])
    check("field missing, check: reports and does not fail", run_task("check", gone), ["warned"])
    check("an empty part of param1 changes nothing", run_task("check,", gone), ["warned"])
    check("field missing, check,strict: fails", run_task("check, strict", gone), ["refused"])
    check("field missing, strict: refuses before any Apex", run_task("strict", gone), ["refused"])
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
    # By step number: the script has two steps, one for a build and one for a refresh.
    billing = {name: n for n, name, _ in reversed(steps("prepare_billing"))}
    ledger = [(n, body) for n, name, body in steps("prepare_billing") if name == "activate_ledger_rule_filters"]
    check("runs after the field deploy and the data load",
          all(billing["deploy_post_billing"] < billing[load] < n for n, _ in ledger
              for load in ("insert_billing_data", "insert_mfg_billing_data")), True)
    flag = "project_config.project__custom__"
    either = f"({flag}qb or {flag}mfg)"
    guard = f"{flag}billing and {either}"

    def when(body):
        return re.findall(r"^        when: (.*)$", body, re.M)
    check("a build that loads the data fails on a rule that needs attention, a refresh only reports it",
          [(when(body), re.findall(r"^          param1: (.*)$", body, re.M)) for _, body in ledger],
          [([f"{flag}billing and not {flag}refresh and {either}"], ["strict"]),
           ([f"{flag}billing and {flag}refresh and {either}"], [])])
    check("no step ignores a failure", [n for n, body in ledger if "ignore_failure" in body], [])
    check("the plans load wherever the strict step runs",
          [when(body) for _, name, body in steps("prepare_billing") if name in ("insert_billing_data", "insert_mfg_billing_data")],
          [[f"{flag}billing and not {flag}refresh and {flag}{data}"] for data in ("qb", "mfg")])
    ready = [body for _, name, body in steps("check_org_readiness") if name == "activate_ledger_rule_filters"]
    check("the readiness flow only checks", [re.findall(r"param1: (.*)", b) for b in ready], [["check"]])
    check("the readiness step runs under the same condition", [when(b) for b in ready], [[guard]])


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
