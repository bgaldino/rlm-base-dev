#!/usr/bin/env python3
"""The records Billing Settings and the numbering policies look up exist in the mfg plans, and the
pricing, billing and fulfillment plans load again without deleting or duplicating.

`deploy_billing_id_settings` finds its records by name or account code, and fails when a query finds
nothing. The mfg tax treatment once had a name of its own, so a build with only the mfg data
could not have deployed Billing Settings. This reads the queries out of cumulusci.yml, so a query added or
changed there is checked too.

The second part pins what makes those three plans safe to load twice: no Insert and no deleteOldData, a
CSV key for every row that is the declared one and occurs once, and a parent written before the child
that names it (checked where the lookup has the parent object's own name).

Run from the repo root: python tests/metadata/test_mfg_billing_names.py (no org, no dependencies).
"""
import csv
import json
import os
import re
import sys
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

harness = Harness("mfg billing names")
check = harness.equal
REPO = Path(__file__).resolve().parents[2]
MFG = REPO / "datasets/sfdmu/mfg/en-US"
# The plan that owns each object the queries read. mfg-billing only looks LegalEntity up; mfg-tax loads first.
OWNER = {"BillingTreatment": "mfg-billing", "GeneralLedgerAccount": "mfg-billing",
         "LegalEntity": "mfg-tax", "TaxTreatment": "mfg-tax"}
QUERY = re.compile(r'replace_record_id_query:\s*"?SELECT Id FROM (\w+) WHERE (.+?)(?: LIMIT \d+)?"?(?:\s+#.*)?\s*$', re.M)
TERM = re.compile(r"(\w+) = '([^']*)'")


def queries(text):
    """[(object, {field: value})] for every id lookup in the deploy_billing_id_settings task."""
    task = re.search(r"^  deploy_billing_id_settings:\n(.*?)(?=^  \w+:|\Z)", text, re.M | re.S)
    found = [] if task is None else [(o, w) for o, w in QUERY.findall(task.group(1))]
    out = []
    for obj, where in found:
        terms = where.split(" AND ")
        parsed = [TERM.fullmatch(t.strip()) for t in terms]
        # A condition this cannot read must fail, not pass unchecked.
        out.append((obj, dict(m.groups() for m in parsed) if all(parsed) else None))
    return out, 0 if task is None else task.group(1).count("replace_record_id_query:")


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def passes(plan, obj):
    """[(pass number, export.json declaration)] for the object, excluded ones left out."""
    export = json.loads((plan / "export.json").read_text(encoding="utf-8"))
    sets = export.get("objectSets") or [export]
    return [(n, d) for n, s in enumerate(sets, 1) for d in s["objects"]
            if re.search(rf"\bFROM {obj}\b", d["query"]) and not d.get("excluded")]


def created(plan, obj):
    """The rows pass 1 creates; none when the object is excluded, missing or only looked up."""
    makes = any(n == 1 and d["operation"] in ("Upsert", "Insert") for n, d in passes(plan, obj))
    return rows(plan / f"{obj}.csv") if makes else []


def parent_rows(plan, obj):
    """The parent's rows the plan can look up: the ones it creates, or, for a parent it declares
    Readonly, the ones the plan that owns that parent creates."""
    looked_up = any(n == 1 and d["operation"].lower() == "readonly" for n, d in passes(plan, obj))
    return created(MFG / OWNER[obj], obj) if looked_up and obj in OWNER else created(plan, obj)


def missing_parents(obj, row):
    """The row's parent names ("Parent.Field" columns) that neither its plan nor the owner creates."""
    named = [(c.split("."), v) for c, v in row.items() if c.count(".") == 1 and v and v != "#N/A"]
    return [f"{p}.{f}={v}" for (p, f), v in named
            if v not in {r.get(f) for r in parent_rows(MFG / OWNER[obj], p)}]


def final_rows(obj):
    """The object's rows once the build is done with them. Pass 1 creates them; a later Update changes
    only a row that exists; scripts/apex/activateBillingRecords.apex then activates each billing
    treatment that has an item (the plan leaves treatments Draft, as qb-billing does)."""
    plan = MFG / OWNER[obj]
    out = created(plan, obj)
    for n, decl in passes(plan, obj):
        if n > 1 and decl["operation"] == "Update":
            for change in rows(plan / f"objectset_source/object-set-{n}/{obj}.csv"):
                for r in out:
                    if r["Name"] == change["Name"]:
                        r.update(change)
    if obj == "BillingTreatment":
        with_item = {i["BillingTreatment.Name"] for i in created(plan, "BillingTreatmentItem")}
        for r in out:
            if r["Name"] in with_item:
                r["Status"] = "Active"
    return out


def first_pass(plan):
    """[(object, declaration)] of pass 1, in load order, excluded ones left out."""
    export = json.loads((plan / "export.json").read_text(encoding="utf-8"))
    return [(re.search(r"\bFROM (\w+)", d["query"]).group(1), d)
            for d in (export.get("objectSets") or [export])[0]["objects"] if not d.get("excluded")]


def part(row, name):
    """A key part's value: its own column, or its place in a "Parent.$$A$B" lookup column.
    None when the CSV holds it in the key column only."""
    if name in row:
        return row[name]
    for h, v in row.items():
        parent, _, fields = h.partition(".$$")
        if fields and name in [f"{parent}.{f}" for f in fields.split("$")]:
            return v.split(";")[[f"{parent}.{f}" for f in fields.split("$")].index(name)]
    return None


def key_problems(plan):
    """Rows of an Upsert object whose key is not the declared one, or not their own. The plans carry a key
    of several fields in a "$$A$B" column too: the parts joined with ";", empty parts left out."""
    out = []
    for obj, d in first_pass(plan):
        found = rows(plan / f"{obj}.csv") if d["operation"].lower() == "upsert" else []
        if not found:
            continue
        parts = d["externalId"].split(";")
        column = parts[0] if len(parts) == 1 else "$$" + "$".join(parts)
        if [h for h in found[0] if h.startswith("$$")] != ([] if len(parts) == 1 else [column]):
            out.append(f"{obj}: no {column} column, or another key column")
            continue
        keys = [r.get(column) for r in found]
        built = [[v for v in (part(r, p) for p in parts) if v not in ("", "#N/A")] for r in found]
        same = [bool(b) and len(k.split(";")) == len(b) and all(v in (None, w) for v, w in zip(b, k.split(";")))
                for k, b in zip(keys, built)] if None not in keys else [False]
        if not all(same):
            out.append(f"{obj}: a key differs from its parts or is empty")
        if len(set(keys)) != len(keys):
            out.append(f"{obj}: a key occurs twice")
    return out


def late_parents(plan):
    order = [o for o, _ in first_pass(plan)]
    out = []
    for i, (obj, d) in enumerate(first_pass(plan)):
        path = plan / f"{obj}.csv"
        if d["operation"].lower() == "readonly" or not path.exists():
            continue
        with open(path, encoding="utf-8-sig", newline="") as f:
            named = {h.split(".")[0] for h in next(csv.reader(f), []) if "." in h and not h.startswith("$$")}
        out += [f"{obj} before {p}" for p in sorted(named & set(order[i + 1:]))]
    return out


text = (REPO / "cumulusci.yml").read_text(encoding="utf-8")
lookups, declared = queries(text)
print("Billing Settings lookups")
check("the task's lookups are found", bool(lookups), True)
check("every lookup in the task is read", len(lookups), declared)
for obj, where in lookups:
    if where is None or obj not in OWNER:
        check(f"{obj}: this test can read the lookup", False, True)
        continue
    hits = [r for r in final_rows(obj) if all(r.get(k) == v for k, v in where.items())]
    check(f"{obj} {where} matches one mfg record", len(hits), 1)
    check(f"{obj} {where}: its parents are created",
          [m for r in created(MFG / OWNER[obj], obj) + hits for m in missing_parents(obj, r)], [])

print("Billing frequency")
# False, the platform's default, refuses a line billed at another frequency than its pricing term. Pass 1
# only creates, so pass 3 has to carry the field too for a Draft treatment an org already holds.
for n, decl in passes(MFG / "mfg-billing", "BillingTreatment"):
    if decl["operation"].lower() == "readonly":
        continue  # looked up only
    path = MFG / "mfg-billing" / (f"objectset_source/object-set-{n}" if n > 1 else "") / "BillingTreatment.csv"
    check(f"pass {n} lets a line change its billing frequency on every treatment",
          ("CanChangeBillingFrequency" in decl["query"],
           {r["Name"]: r.get("CanChangeBillingFrequency") for r in rows(path)}),
          (True, {r["Name"]: "true" for r in created(MFG / "mfg-billing", "BillingTreatment")}))

print("Parents of the later passes")
# SFDMU finds a lookup's parent only among the records its own pass reads. A pass that reads only Draft
# policies leaves a new treatment of an Active policy without one, and the load still succeeds.
for plan in (MFG / "mfg-billing", REPO / "datasets/sfdmu/qb/en-US/qb-billing"):
    for child, parent, field in (("BillingTreatment", "BillingPolicy", "BillingPolicyId"),
                                 ("BillingPolicy", "BillingTreatment", "DefaultBillingTreatmentId")):
        updates = [n for n, d in passes(plan, child) if d["operation"] == "Update" and field in d["query"]]
        check(f"{plan.name}: one pass sets {child}.{field}", len(updates), 1)
        check(f"{plan.name}: that pass reads every {parent}, whatever its status",
              [(d["operation"], " WHERE " in d["query"].upper()) for n, d in passes(plan, parent) if n in updates],
              [("Readonly", False)])

# The build checks every treatment for a policy after both loads and before it activates them.
flow = re.search(r"^  prepare_billing:\n(.*?)(?=^  \w+:|\Z)", (REPO / "cumulusci.yml").read_text(encoding="utf-8"), re.M | re.S)
order = re.findall(r"^        task: (\w+)", flow.group(1), re.M)
wanted = ["insert_billing_data", "insert_mfg_billing_data", "validate_billing_structure", "activate_billing_records"]
check("prepare_billing: the loads, the policy check, then the activation", [s for s in order if s in wanted], wanted)
condition = re.search(r"^        task: validate_billing_structure\n        when: (.*)$", flow.group(1), re.M).group(1)
flag = "project_config.project__custom__"
check("it runs wherever one of the two plans loads", condition,
      f"{flag}billing and not {flag}refresh and ({flag}qb or {flag}mfg)")

print("Account names")
# The platform builds a ledger account's Name from its code and accounting name and ignores the Name it is
# sent, so a CSV name that differs is not what the org shows. The plan matches accounts on their code. Name "is a combination of the accounting code and the account name"
# and is not createable [Dev guide: docs/salesforce/264/dev-guide/articles/sforce-api-objects-generalledgeraccount.md].
accounts = created(MFG / "mfg-billing", "GeneralLedgerAccount")
check("every account's Name is its code and accounting name",
      [r["Name"] for r in accounts if r["Name"] != f"{r['AccountingCode']} {r['AccountingName']}"], [])
codes = [r["AccountingCode"] for r in accounts]
check("one account for each code", len(set(codes)), len(codes))
posting_rules = created(MFG / "mfg-billing", "GeneralLedgerAcctAsgntRule")
check("the plan creates accounts and posting rules", bool(accounts) and bool(posting_rules), True)
check("every posting rule's credit and debit account is one the plan creates",
      [f"{r['Name']}: {side} {r[f'{side}GeneralLedgerAccount.AccountingCode']}" for r in posting_rules
       for side in ("Credit", "Debit") if r[f"{side}GeneralLedgerAccount.AccountingCode"] not in codes], [])

print("Numbering policies")
policies = json.loads((MFG / "mfg-billing/SequencePolicies.json").read_text(encoding="utf-8"))
check("one policy for invoices and one for credit memos",
      sorted(p["targetObject"] for p in policies), ["CreditMemo", "Invoice"])
entities = {r["Name"] for plan in ("mfg-tax", "mfg-billing") for r in rows(MFG / plan / "LegalEntity.csv")}
for p in policies:
    for c in p["selectionConditions"]:
        check(f"{p['name']}: condition {c['conditionNumber']} names an mfg legal entity",
              c["filterField"] == "LegalEntityId" and c["filterValue"] in entities, True)

print("Tax policy")
defaults = {r["DefaultTaxTreatment.Name"] for r in rows(MFG / "mfg-tax/objectset_source/object-set-3/TaxPolicy.csv")}
treatments = {r["Name"] for r in rows(MFG / "mfg-tax/TaxTreatment.csv")}
check("the policy's default treatment is one the plan creates", defaults <= treatments and bool(defaults), True)

print("Loading twice")
for name in ("mfg-pricing", "mfg-billing", "mfg-dro"):
    export = json.loads((MFG / name / "export.json").read_text(encoding="utf-8"))
    objects = [d for s in export.get("objectSets") or [export] for d in s["objects"]]
    label = [(re.search(r"\bFROM (\w+)", d["query"]).group(1), d) for d in objects]
    check(f"{name} has objects", bool(label), True)
    check(f"{name} inserts nothing without matching",
          [o for o, d in label if d["operation"].lower() not in ("upsert", "update", "readonly")], [])
    check(f"{name} deletes nothing", [o for o, d in label if d.get("deleteOldData")], [])
    check(f"{name}: each row's key is the declared one, and occurs once", key_problems(MFG / name), [])
    check(f"{name}: parents are written before their children", late_parents(MFG / name), [])

pricing = json.loads((MFG / "mfg-pricing/export.json").read_text(encoding="utf-8"))["objectSets"][0]["objects"]
order = [re.search(r"\bFROM (\w+)", d["query"]).group(1) for d in pricing]
schedule = pricing[order.index("PriceAdjustmentSchedule")]
# An Update never creates, and a tier whose schedule is not there yet is rejected.
check("mfg-pricing creates a missing price adjustment schedule", schedule["operation"], "Upsert")
check("mfg-pricing writes the schedules before their tiers",
      order.index("PriceAdjustmentSchedule") < order.index("PriceAdjustmentTier"), True)
# The entry key leaves the price book out, so an entry in a custom price book would match too.
entries = pricing[order.index("PricebookEntry")]
check("mfg-pricing matches entries of the standard price book only",
      "WHERE Pricebook2.IsStandard = true" in entries["query"], True)
# That filter hides a custom price book's entries, so a row for one would never find its record.
books = [r["Pricebook2.$$Name$IsStandard"] for r in rows(MFG / "mfg-pricing/PricebookEntry.csv")]
check("every mfg-pricing entry is in the standard price book", (bool(books), set(books)),
      (True, {"Standard Price Book;true"}))
# With skipExistingRecords, a corrected price would load without an error and never reach the org.
check("mfg-pricing updates the records it finds",
      [o for o, d in zip(order, pricing) if d.get("skipExistingRecords")], [])

check("mfg-billing only looks the legal entity up (mfg-tax writes it)",
      [d["operation"] for _, d in passes(MFG / "mfg-billing", "LegalEntity")], ["Readonly"])
check("mfg-billing looks up legal entities mfg-tax creates",
      {r["Name"] for r in rows(MFG / "mfg-billing/LegalEntity.csv")}
      <= {r["Name"] for r in created(MFG / "mfg-tax", "LegalEntity")}, True)

# SFDMU finds a lookup's parent only among the records its own pass reads. A pass that reads only Draft
# treatments clears the default of a Draft policy whose treatment is Active, and the load can still succeed.
setters = [n for n, d in passes(MFG / "mfg-tax", "TaxPolicy") if "DefaultTaxTreatmentId" in d["query"]]
check("mfg-tax: one pass sets the policy's default treatment", len(setters), 1)
check("mfg-tax: that pass reads every treatment, whatever its status",
      [(d["operation"], " WHERE " in d["query"].upper())
       for n, d in passes(MFG / "mfg-tax", "TaxTreatment") if n in setters], [("Readonly", False)])
check("mfg-tax activates the treatments in an earlier pass",
      [n < setters[0] for n, d in passes(MFG / "mfg-tax", "TaxTreatment") if d["operation"] == "Update"], [True])

# The item's Name is an auto-number, so another org gives its items other names.
check("mfg-dro matches a workspace item on its workspace and step group",
      dict(first_pass(MFG / "mfg-dro"))["FulfillmentWorkspaceItem"]["externalId"],
      "FulfillmentWorkspace.Name;FulfillmentStepDefinitionGroup.Name")

# SourceIdentifier held product ids of the org the data came from. The platform fills it from the rule's source product, and a
# reload overwrote that. SourceClassIdentifier, its twin for a source classification, was empty. qb-dro loads neither.
rule = dict(first_pass(MFG / "mfg-dro"))["ProductFulfillmentDecompRule"]
with (MFG / "mfg-dro/ProductFulfillmentDecompRule.csv").open(encoding="utf-8", newline="") as f:
    header = next(csv.reader(f))
check("mfg-dro loads no record id into a decomposition rule",
      [c for c in ("SourceIdentifier", "SourceClassIdentifier")
       if c in header or re.search(rf"\b{c}\b", rule["query"])], [])

sys.exit(harness.finish())
