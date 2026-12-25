#!/usr/bin/env python3
"""Offline tests for the mfg-aaf tasks, `tasks/rlm_aaf_load.py` and `tasks/rlm_aaf_category_fix.py`.

The load runs the shipped mfg-aaf plan with `subprocess.run` stubbed, so SFDMU and `sf` never start:
the stub answers the queries from an in-memory org and records the plan copy SFDMU would have read.

Needs CumulusCI (the task modules import it):
    ~/.local/pipx/venvs/cumulusci/bin/python tests/test_aaf_tasks.py
"""
from __future__ import annotations

import csv
import json
import pathlib
import re
import shutil
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Before cumulusci, whose import empties the tasks package's path: put it back for the second module.
import tasks  # noqa: E402

TASKS_PATH = list(tasks.__path__)
import tasks.rlm_aaf_load as load  # noqa: E402

tasks.__path__ = TASKS_PATH
import tasks.rlm_aaf_category_fix as fix  # noqa: E402
import tasks.rlm_sfdmu as rs  # noqa: E402

from cumulusci.core.config import OrgConfig, ScratchOrgConfig  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("mfg-aaf tasks")
check = harness.equal

PLAN = REPO / "datasets/sfdmu/mfg/en-US/mfg-aaf"
TOKEN = "00Dxx0000000001!TOKEN"
FACT, PARTNER = load.FACT, load.PARTNER


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def nested(row, columns):
    """A query record: `{"Period": {"FullyQualifiedLabel": ...}}` for dotted columns."""
    record = {}
    for column in columns:
        parent, _, field = column.rpartition(".")
        if parent:
            record.setdefault(parent, {})[field] = row[column]
        else:
            record[column] = row[column]
    return record


FACTS = read(PLAN / f"{FACT}.csv")
PARENT_KEYS = {"AdvAccountForecastSet": "DeveloperName", "Period": "FullyQualifiedLabel",
               "Product2": "StockKeepingUnit", "ProductCategory": "Code"}


def full_org():
    """{object: records} holding every parent the plan reads, and the facts a good load leaves."""
    org = {"Account": []}
    for prefix, (name, key) in enumerate(PARENT_KEYS.items()):
        org[name] = [{"Id": f"{prefix:03d}{i:012d}AAA", key: row[key]}
                     for i, row in enumerate(read(PLAN / f"{name}.csv"))]
    org[FACT] = [nested(row, load.FACT_KEY) for row in FACTS]
    return org


class Scratch(ScratchOrgConfig):
    """A scratch config whose token and URL do not trigger org creation."""
    access_token = TOKEN
    instance_url = "https://example.my.salesforce.com"


class Persistent(OrgConfig):
    access_token = TOKEN
    instance_url = "https://example.my.salesforce.com"


SCRATCH = Scratch({"username": "scratch@example.com"}, "dev")


class Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, "", returncode


class Shell:
    """Stands in for subprocess.run: answers `sf data query`, records everything else."""

    def __init__(self, org, sfdmu_exit=0, query_exit=0):
        self.org, self.sfdmu_exit, self.query_exit = org, sfdmu_exit, query_exit
        self.queries, self.loads = [], []

    def __call__(self, cmd, **_kwargs):
        if isinstance(cmd, list):
            soql, org = cmd[cmd.index("-q") + 1], cmd[cmd.index("-o") + 1]
            self.queries.append((org, soql))
            if self.query_exit:
                return Result(json.dumps({"status": 1, "message": "query refused"}), self.query_exit)
            name = re.search(r" FROM (\w+)", soql).group(1)
            return Result(json.dumps({"status": 0, "result": {"records": self.org[name]}}))
        plan = pathlib.Path(re.search(r" -p (\S+)", cmd).group(1))
        self.loads.append({p.stem: read(p) for p in plan.glob("*.csv")})
        return Result(returncode=self.sfdmu_exit)


def make_task(cls, org_config, options, logs):
    task = cls.__new__(cls)
    task.org_config, task.options, task.return_values = org_config, options, {}
    task.logger = type("Log", (), {})()
    task.logger.info = task.logger.warning = task.logger.error = lambda message: logs.append(str(message))
    return task


def call(task, shell):
    """Run the task with the shell stubbed; returns the exception it raised, or None."""
    real, rs.subprocess.run = rs.subprocess.run, shell
    try:
        task._run_task()
    except Exception as exc:
        return exc
    finally:
        rs.subprocess.run = real
    return None


class Load:
    """One LoadAAFData run on a copy of the shipped plan."""

    def __init__(self, org=None, options=None, org_config=SCRATCH, edit=None, **shell):
        work = pathlib.Path(tempfile.mkdtemp())
        plan = work / "plan"
        shutil.copytree(PLAN, plan)
        if edit:
            edit(plan)
        before = {p.name: p.read_bytes() for p in plan.iterdir()}
        self.shell, self.logs = Shell(org or full_org(), **shell), []
        task = make_task(load.LoadAAFData, org_config, {"pathtoexportjson": str(plan), **(options or {})}, self.logs)
        task._load_keychain = lambda: None
        self.error = call(task, self.shell)
        self.unchanged = before == {p.name: p.read_bytes() for p in plan.iterdir()}
        temp = getattr(task, "_temp_plan_dir", None)
        self.temp_removed = bool(temp) and not pathlib.Path(temp).exists()
        self.values = task.return_values
        self.fact_queries = [soql for _, soql in self.shell.queries if f" FROM {FACT}" in soql]
        shutil.rmtree(work)


def test_lookups_match_the_plan():
    objects = json.loads((PLAN / "export.json").read_text())["objectSets"][0]["objects"]
    name = lambda o: re.search(r" FROM (\w+)", o["query"]).group(1)
    readonly = sorted(name(o) for o in objects if o["operation"] == "Readonly")
    check("every Readonly object of the plan is resolved", sorted(i["object"] for i in load.AAF_LOOKUPS["lookups"]),
          readonly)
    check("the read-back key is the plan's externalId", ";".join(load.FACT_KEY),
          next(o["externalId"] for o in objects if name(o) == FACT))
    # The org sets both from the forecast set's formula whenever a fact is saved, whatever is sent.
    for unit in ("Revenue", "Quantity"):
        parts = (f"Account_Manager_Forecasted_{unit}__c", f"Opportunity{unit}", f"SalesAgreement{unit}")
        check(f"Forecasted{unit} is the average the org calculates",
              [r["Name"] for r in FACTS if abs(sum(float(r[p]) for p in parts) / 3 - float(r[f"Forecasted{unit}"])) > 1e-5],
              [])
    check("that key is unique in the shipped CSV", len({tuple(r[c] for c in load.FACT_KEY) for r in FACTS}), len(FACTS))


def test_load_resolves_parents():
    org = full_org()
    run = Load(org)
    check("a full org loads", run.error, None)
    check("SFDMU runs once", len(run.shell.loads), 1)
    ids = {name: {r[key]: r["Id"] for r in org[name]} for name, key in PARENT_KEYS.items()}
    loaded = run.shell.loads[0]
    for child, column, parent, key in (
            (FACT, "PeriodId", "Period", "Period.FullyQualifiedLabel"),
            (FACT, "ProductId", "Product2", "Product.StockKeepingUnit"),
            (FACT, "Category__c", "ProductCategory", "Category__r.Code"),
            (PARTNER, "AdvAccountForecastSetId", "AdvAccountForecastSet", "AdvAccountForecastSet.DeveloperName")):
        check(f"{child}.{column} holds the target org's Id", [r[column] for r in loaded[child]],
              [ids[parent][r[key]] for r in loaded[child]])
    check("the CLI is given the username", {org_name for org_name, _ in run.shell.queries}, {"scratch@example.com"})
    check("the token is never logged", any(TOKEN in line for line in run.logs), False)
    check("the tracked plan is unchanged", run.unchanged, True)
    check("the temp copy is removed", run.temp_removed, True)
    check("the read-back result is returned", run.values,
          {"facts_expected": len(FACTS), "facts_missing": 0, "facts_repeated": 0})


def test_a_parent_gap_stops_before_sfdmu():
    used = {"AdvAccountForecastSet": "CategoryForecastSet", "Period": "FQ1 FY 2025",
            "Product2": "ACET-50-200L", "ProductCategory": "Base Chemicals"}
    for name, value in used.items():
        key = PARENT_KEYS[name]
        org = full_org()
        org[name] = [r for r in org[name] if r[key] != value]
        run = Load(org)
        check(f"{name} missing: CommandException", type(run.error).__name__, "CommandException")
        check(f"{name} missing: the message names it", value in str(run.error), True)
        check(f"{name} missing: SFDMU never runs", run.shell.loads, [])
        check(f"{name} missing: plan unchanged, temp copy removed", (run.unchanged, run.temp_removed), (True, True))
    org = full_org()
    org["ProductCategory"].append({"Id": "004000000000099AAA", "Code": "Base Chemicals"})
    run = Load(org)
    check("two categories with one Code: refused", "tie for Base Chemicals" in str(run.error), True)
    check("two categories with one Code: SFDMU never runs", run.shell.loads, [])
    run = Load(query_exit=1)
    check("a failed query stops the load", ("query refused" in str(run.error), run.shell.loads), (True, []))


def test_the_account_is_the_plans_own():
    accounts = read(PLAN / "Account.csv")
    check("the plan sends one account, with only a name", accounts, [{"Name": "Acme"}])
    check("the partner and every fact use it", {r["Account.Name"] for r in FACTS + read(PLAN / f"{PARTNER}.csv")}, {"Acme"})
    declared = next(o for o in json.loads((PLAN / "export.json").read_text())["objectSets"][0]["objects"]
                    if o["query"].split(" FROM ")[1].startswith("Account "))
    check("it is matched by name, and no other field is sent", (declared["operation"], declared["externalId"],
          declared["query"].split(" FROM ")[0]), ("Upsert", "Name", "SELECT Id, Name"))
    check("an org without it loads", Load().error, None)
    org = full_org()
    org["Account"] = [{"Name": "Acme"}]
    check("an org that has it loads", Load(org).error, None)
    org["Account"] *= 2
    run = Load(org)
    check("two accounts with the name: refused, naming it", (type(run.error).__name__, "named Acme" in str(run.error)),
          ("CommandException", True))
    check("two accounts with the name: SFDMU never runs", (run.shell.loads, run.temp_removed), ([], True))


def test_a_wrong_plan_path_is_named():
    work = pathlib.Path(tempfile.mkdtemp())
    for label, path in (("no such folder", work / "gone"), ("a folder with no export.json", work)):
        shell = Shell(full_org())
        task = make_task(load.LoadAAFData, SCRATCH, {"pathtoexportjson": str(path)}, [])
        task._load_keychain = lambda: None
        error = call(task, shell)
        check(f"{label}: the error names the path given", (type(error).__name__, str(path) in str(error)),
              ("FileNotFoundError", True))
        check(f"{label}: it says what is wrong", "export.json" in str(error), True)
        check(f"{label}: nothing is queried or loaded", (shell.queries, shell.loads), ([], []))
    shutil.rmtree(work)


def test_org_for_the_cli():
    run = Load(org_config=Persistent({"username": "user@example.com"}, "prod"), options={"targetusername": "alias"})
    check("persistent org: the option wins", {name for name, _ in run.shell.queries}, {"alias"})
    run = Load(org_config=Persistent({}, "token-only"))
    check("no username: refused, not sent the token", (type(run.error).__name__, run.shell.queries),
          ("TaskOptionsError", []))


def test_read_back():
    org = full_org()
    org[FACT] = org[FACT][1:]
    run = Load(org)
    check("a fact missing from the org fails the task", "1 of 80 missing" in str(run.error), True)
    check("the counts are returned on failure too", run.values["facts_missing"], 1)
    run = Load(org, options={"fail_on_row_errors": "false"})
    check("fail_on_row_errors false: a warning", (run.error, any("1 of 80 missing" in m for m in run.logs)), (None, True))
    org = full_org()
    org[FACT][0]["Category__r"] = None
    check("a fact with a blank lookup counts as missing", "1 of 80 missing" in str(Load(org).error), True)
    org = full_org()
    org[FACT].append(org[FACT][0])
    check("a repeated fact fails the task", "1 extra copies" in str(Load(org).error), True)
    org = full_org()
    other = json.loads(json.dumps(org[FACT][0]))
    other["Period"]["FullyQualifiedLabel"] = "FQ1 FY 2030"
    org[FACT].append(other)
    check("a fact under another key is left alone", Load(org).error, None)
    run = Load(options={"simulation": "true"})
    check("simulation: no read-back", (run.error, run.fact_queries, len(run.shell.loads)), (None, [], 1))
    run = Load(sfdmu_exit=1)
    check("a failed SFDMU run raises, with no read-back", (type(run.error).__name__, run.fact_queries),
          ("CommandException", []))

    def rename(plan):
        for name, column in ((PARTNER, "Name"), (FACT, load.PARTNER_NAME)):
            rows = read(plan / f"{name}.csv")
            write(plan / f"{name}.csv", [{**r, column: "Acme's"} for r in rows])
    check("a quote in a partner name is escaped", "IN ('Acme\\'s')" in Load(edit=rename).fact_queries[0], True)


def test_the_plans_own_lookups_win():
    def ship(plan):
        spec = {"lookups": [i for i in load.AAF_LOOKUPS["lookups"] if i["object"] == "Period"]}
        (plan / "parent_id_lookups.json").write_text(json.dumps(spec))
    run = Load(edit=ship)
    check("only the plan's own lookups are resolved",
          [soql for _, soql in run.shell.queries if not re.search(rf" FROM ({FACT}|Period|Account)\b", soql)], [])


HEADER = ("Name", "Category__r.Code", "Status")
ORG_FACTS = [{"Name": "a", "Category__r": {"Code": "Base"}}, {"Name": "b", "Category__r": None}]


class Fix:
    """One FixAAFCategoryExtraction run in a temp repo with one extraction."""

    def __init__(self, raw, processed=None, records=ORG_FACTS, options=None, org_config=SCRATCH, header=HEADER,
                 extraction="2026-01-02T030405", extra_dirs=(), **shell):
        root = pathlib.Path(tempfile.mkdtemp())
        base = root / "datasets/sfdmu/extractions/mfg-aaf"
        base.mkdir(parents=True)
        for name in extra_dirs:
            (base / name).mkdir()
        run = base / extraction
        files = [(run / f"{FACT}.csv", raw), (run / "processed" / f"{FACT}.csv", processed)]
        for path, rows in files:
            if rows is not None:
                write(path, [dict(zip(header, row)) for row in rows])
        before = [path.read_bytes() if path.exists() else None for path, _ in files]
        self.shell, self.logs = Shell({FACT: records}, **shell), []
        task = make_task(fix.FixAAFCategoryExtraction, org_config, options or {}, self.logs)
        task.project_config = type("Project", (), {"repo_root": str(root)})()
        self.error = call(task, self.shell)
        after = [path.read_bytes() if path.exists() else None for path, _ in files]
        self.unchanged = before == after
        self.codes = [[r["Category__r.Code"] for r in read(path)] if path.exists() else None for path, _ in files]
        self.crlf = any(b"\r" in data for data in after if data)
        self.values = task.return_values
        shutil.rmtree(root)


def test_category_fix():
    run = Fix([("a", "#N/A", "x"), ("b", "#N/A", "x"), ("a", "Kept", "x")], [("a", "", "x"), ("b", "", "x")])
    check("both files are filled; a set code and a fact with no category are kept", (run.error, run.codes),
          (None, [["Base", "#N/A", "Kept"], ["Base", ""]]))
    check("no CRLF is written", run.crlf, False)
    check("the counts are returned", sorted(run.values["rows_filled"].values()), [1, 1])
    check("the CLI is given the username", {name for name, _ in run.shell.queries}, {"scratch@example.com"})
    check("no processed/ copy: the raw file alone", Fix([("a", "#N/A", "x")]).codes, [["Base"], None])
    run = Fix([("a", "#N/A", "x")], extra_dirs=("zzz", "2025-01-01T000000"))
    check("the newest timestamped extraction is used", (run.error, run.codes[0]), (None, ["Base"]))
    persistent = Persistent({"username": "user@example.com"}, "prod")
    run = Fix([("a", "#N/A", "x")], org_config=persistent, options={"sourceusername": " alias "})
    check("persistent org: the option wins", {name for name, _ in run.shell.queries}, {"alias"})


def test_category_fix_refusals():
    good = [("a", "#N/A", "x")]
    cases = {
        "a fact the org does not have": (dict(raw=good, processed=[("gone", "", "x")]), "not on the org"),
        "an empty org": (dict(raw=good, records=[]), "not on the org"),
        "a Name with two categories": (dict(raw=good, records=ORG_FACTS + [{"Name": "a", "Category__r": {"Code": "Z"}}]),
                                       "more than one category"),
        "a failed query": (dict(raw=good, query_exit=1), "query refused"),
        "no raw CSV": (dict(raw=None, processed=good), "not found"),
        "no extraction": (dict(raw=good, extraction="notes"), "No extraction found"),
        "a missing column": (dict(raw=good, header=("Name", "Other", "Status")), "missing column"),
        "a composite built from the code": (dict(raw=good, header=("Name", "Category__r.Code", "$$Name$Category__r.Code")),
                                            "is built from"),
    }
    for label, (kwargs, text) in cases.items():
        if label == "a missing column":
            # The result reader needs the column, so only the error is looked at here.
            root = pathlib.Path(tempfile.mkdtemp())
            write(root / f"{FACT}.csv", [dict(zip(kwargs["header"], good[0]))])
            task = make_task(fix.FixAAFCategoryExtraction, SCRATCH, {"extraction_dir": str(root)}, [])
            error = call(task, Shell({FACT: ORG_FACTS}))
            check(f"{label}: refused", text in str(error), True)
            shutil.rmtree(root)
            continue
        run = Fix(**kwargs)
        check(f"{label}: refused", (type(run.error).__name__, text in str(run.error)), ("CommandException", True))
        check(f"{label}: neither file is written", run.unchanged, True)


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
