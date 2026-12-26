#!/usr/bin/env python3
"""Offline tests for the mfg-aaf tasks in `tasks/rlm_aaf_load.py`.

The load runs the shipped mfg-aaf plan with `subprocess.run` stubbed, so SFDMU and `sf` never start:
the stub answers the queries from an in-memory org and records the plan copy SFDMU would have read.

Needs CumulusCI (the task modules import it):
    ~/.local/pipx/venvs/cumulusci/bin/python tests/test_aaf_tasks.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

import yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Before cumulusci, whose import empties the tasks package's path: put it back for the next module.
import tasks  # noqa: E402

TASKS_PATH = list(tasks.__path__)
import tasks.rlm_aaf_load as load  # noqa: E402

tasks.__path__ = TASKS_PATH
import tasks.rlm_sfdmu as rs  # noqa: E402

from cumulusci.core.config import OrgConfig, ScratchOrgConfig  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("mfg-aaf tasks")
check = harness.equal

REAL_RUN = rs.subprocess.run
PLAN = REPO / "datasets/sfdmu/mfg/en-US/mfg-aaf"
TOKEN = "00Dxx0000000001!TOKEN"
FACT, PARTNER = load.FACT, load.PARTNER
CALCULATED = ("ForecastedRevenue", "ForecastedQuantity")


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
SENT = [column for column in FACTS[0] if not column.startswith("$$")]
FIGURES = [column for column in SENT if re.search(r"Revenue|Quantity", column)]
PARENT_KEYS = {"AdvAccountForecastSet": "DeveloperName", "Period": "FullyQualifiedLabel",
               "Product2": "StockKeepingUnit", "ProductCategory": "Code"}


def full_org():
    """{object: records} holding every parent the plan reads, and the facts a good load leaves."""
    org = {"Account": [], PARTNER: [], "FieldDefinition": [
        {"QualifiedApiName": column, "Scale": 0 if column.endswith("__c") else 6} for column in FIGURES]}
    for prefix, (name, key) in enumerate(PARENT_KEYS.items()):
        org[name] = [{"Id": f"{prefix:03d}{i:012d}AAA", key: row[key]}
                     for i, row in enumerate(read(PLAN / f"{name}.csv"))]
    org[FACT] = [nested({**row, **{c: None if row[c] == "#N/A" else float(row[c]) for c in FIGURES},
                         "PeriodStartDate": None}, SENT) for row in FACTS]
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
    """Stands in for subprocess.run: answers `sf data query`, records everything else.

    A load upserts the account and the partner by name. The facts are the ones the org was given.
    `spoil(org)` then changes what the load left."""

    def __init__(self, org, sfdmu_exit=0, query_exit=0, spoil=None):
        self.org, self.sfdmu_exit, self.query_exit = json.loads(json.dumps(org)), sfdmu_exit, query_exit
        self.spoil = spoil
        self.queries, self.loads = [], []

    def __call__(self, cmd, **_kwargs):
        if isinstance(cmd, list):
            soql, org = cmd[cmd.index("-q") + 1], cmd[cmd.index("-o") + 1]
            self.queries.append((org, soql))
            if self.query_exit:
                return Result(json.dumps({"status": 1, "message": "query refused"}), self.query_exit)
            name = re.search(r" FROM (\w+)", soql).group(1)
            columns = re.match(r"SELECT (.+?) FROM ", soql).group(1).split(", ")
            return Result(json.dumps({"status": 0, "result": {"records": [
                nested({c: rs.sfdmu_id_lookups._record_value(record, c) for c in columns}, columns)
                for record in self.org[name]]}}))
        plan = pathlib.Path(re.search(r" -p (\S+)", cmd).group(1))
        self.loads.append({p.stem: read(p) for p in plan.glob("*.csv")})
        for name in ("Account", PARTNER):
            rows = [nested(row, [c for c in row if not c.endswith("Id")]) for row in self.loads[-1][name]]
            names = {row["Name"] for row in rows}
            self.org[name] = [r for r in self.org[name] if r["Name"] not in names] + rows
        if self.spoil:
            self.spoil(self.org)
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
    # The org calculates both on save, and what it holds depends on the date, so the plan leaves them out.
    query = next(o["query"] for o in json.loads((PLAN / "export.json").read_text())["objectSets"][0]["objects"]
                 if f" FROM {FACT}" in o["query"])
    check("the calculated fields are not in the query", [f for f in CALCULATED if f in query], [])
    check("nor in the file", [f for f in CALCULATED if f in FACTS[0]], [])
    check("that key is unique in the shipped CSV", len({tuple(r[c] for c in load.FACT_KEY) for r in FACTS}), len(FACTS))


def test_the_build_uses_these_tasks():
    """The plain load and extract tasks would run too, without any of the checks below."""
    config = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))["tasks"]
    for name, cls in (("insert_mfg_aaf_data", load.LoadAAFData), ("extract_mfg_aaf_data", load.ExtractAAFData)):
        check(f"{name}: class and plan", (config[name]["class_path"], config[name]["options"]["pathtoexportjson"]),
              (f"{cls.__module__}.{cls.__name__}", str(PLAN.relative_to(REPO))))


def test_the_added_years_follow_the_rule():
    """The year before plus 5%, rounded half up; the previous year's orders are its orders; no orders yet."""
    forecast = [f"{who}{what}" for who in ("SalesAgreement", "Opportunity") for what in ("Revenue", "Quantity")]
    forecast += [f"RLM_MFG_Acct_Mgr_Forecasted_{what}__c" for what in ("Revenue", "Quantity")]
    by_key = {(r["Product.StockKeepingUnit"], r["Period.FullyQualifiedLabel"]): r for r in FACTS}
    check("ten products in each quarter of fiscal 2025 to 2029", Counter(period for _, period in by_key),
          {f"FQ{quarter} FY {year}": 10 for year in range(2025, 2030) for quarter in range(1, 5)})
    whole = lambda value: (Decimal(value) * Decimal("1.05")).quantize(Decimal(1), ROUND_HALF_UP)
    for year in (2027, 2028, 2029):
        pairs = [(row, by_key[sku, period.replace(str(year), str(year - 1))]) for (sku, period), row in by_key.items()
                 if period.endswith(str(year))]
        check(f"{year}: the forecasts are the year before plus 5%", [(new["Name"], c) for new, old in pairs
              for c in forecast if Decimal(new[c]) != whole(old[c])], [])
        check(f"{year}: the previous year's orders are its orders", [(new["Name"], what) for new, old in pairs
              for what in ("Revenue", "Quantity") if new[f"LastYearOrder{what}"] != old[f"Order{what}"]], [])
        check(f"{year}: orders are empty", {new[c] for new, _ in pairs for c in ("OrderRevenue", "OrderQuantity")},
              {"#N/A"})


def test_the_first_two_years_are_the_sources():
    """The later years are computed from these 80 rows. Change them on purpose only, with those years and this checksum."""
    rows = sorted(sorted(row.items()) for row in FACTS if row["Period.FullyQualifiedLabel"][-4:] in ("2025", "2026"))
    check("the 80 facts of fiscal 2025 and 2026 are unchanged",
          (len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest()),
          (80, "203f948b1d0040e0494af72cb1872d4c990284fb8500c02804c79390c0f7a80d"))


def test_the_plan_deletes_nothing_and_exports_no_ids():
    plan = json.loads((PLAN / "export.json").read_text())
    check("no object is deleted before the load, whatever its operation",
          [o["query"] for one in plan["objectSets"] for o in one["objects"] if "deleteOldData" in o or "deleteQuery" in o], [])
    check("extracted files carry no Ids of the org they came from", plan["excludeIdsFromCSVFiles"], "true")
    check("the partner and every fact are Active", {r["Status"] for r in FACTS + read(PLAN / f"{PARTNER}.csv")}, {"Active"})


def test_the_forecast_set_averages_up_to_the_last_fact():
    """Period 1 was FQ2 FY 2025 when the plan was written. A fact beyond the range gets a forecast of 0."""
    path = REPO / ("unpackaged/post_manufacturing_aaf/forecast_set/AdvAccountForecastSet/"
                   "RLM_MFG_CategoryForecastSet.advAccountForecastSet-meta.xml")
    root = ET.parse(path).getroot()
    texts = lambda name: [" ".join(node.text.split()) for node in root.iter() if node.tag.endswith("}" + name)]
    ends = [int(end) for end in texts("endPeriod")]
    check("both formulas start at period 1", texts("startPeriod"), ["1", "1"])
    check("the set is Active", texts("status"), ["Active"])
    check("each forecast is the average of the three figures", dict(zip(texts("formulaType"), texts("formulaExpression"))),
          {what.upper(): f"(RLM_MFG_Acct_Mgr_Forecasted_{what}__c + Opportunity{what} + SalesAgreement{what})/3"
           for what in ("Revenue", "Quantity")})
    quarters = sorted({r["Period.FullyQualifiedLabel"] for r in FACTS}, key=lambda q: (q[-4:], q[:3]))
    check("both formulas end at the plan's last quarter", ends, [len(quarters[quarters.index("FQ2 FY 2025"):])] * 2)


def test_our_own_names_carry_the_prefix():
    """Object folders and the translation name platform objects; the page's words (labels, measures) have no prefix."""
    bundle = REPO / "unpackaged/post_manufacturing_aaf"
    names = [path.name.split(".")[0] for path in bundle.rglob("*-meta.xml") if "objectTranslations" not in path.parts]
    inside = ("relationshipName", "fullName", "forecastSetName", "advAcctForecastDimSrcName")
    names += [node.text for path in bundle.rglob("*-meta.xml") for node in ET.parse(path).iter()
              if node.tag.rpartition("}")[2] in inside]
    check("three fields, permission set, dimension source and forecast set, and the six names inside them", len(names), 12)
    check("each name starts with RLM_MFG_", [name for name in names if not name.startswith("RLM_MFG_")], [])


def test_the_permission_set_grants_no_delete():
    """A reload updates in place, so nothing here needs to delete a fact."""
    path = REPO / "unpackaged/post_manufacturing_aaf/permissions/permissionsets/RLM_MFG_AAF.permissionset-meta.xml"
    root = ET.parse(path).getroot()
    tag = lambda node: node.tag.rpartition("}")[2]
    grants = [{tag(child): child.text for child in node} for node in root if tag(node) == "objectPermissions"]
    check("read, create and edit on the fact, and nothing more",
          [(g["object"], sorted(k for k, v in g.items() if v == "true")) for g in grants],
          [(FACT, ["allowCreate", "allowEdit", "allowRead"])])
    fields = [{tag(child): child.text for child in node} for node in root if tag(node) == "fieldPermissions"]
    check("the three custom fields are editable", sorted((f["field"].partition(".")[2], f["editable"]) for f in fields),
          [("RLM_MFG_Acct_Mgr_Forecasted_Quantity__c", "true"), ("RLM_MFG_Acct_Mgr_Forecasted_Revenue__c", "true"),
           ("RLM_MFG_Category__c", "true")])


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
            (FACT, "RLM_MFG_Category__c", "ProductCategory", "RLM_MFG_Category__r.Code"),
            (PARTNER, "AdvAccountForecastSetId", "AdvAccountForecastSet", "AdvAccountForecastSet.DeveloperName")):
        check(f"{child}.{column} holds the target org's Id", [r[column] for r in loaded[child]],
              [ids[parent][r[key]] for r in loaded[child]])
    check("the CLI is given the username", {org_name for org_name, _ in run.shell.queries}, {"scratch@example.com"})
    check("the token is never logged", any(TOKEN in line for line in run.logs), False)
    check("the tracked plan is unchanged", run.unchanged, True)
    check("the temp copy is removed", run.temp_removed, True)
    check("the read-back result is returned", run.values,
          {name: {"expected": n, "missing": 0, "repeated": 0, "different": 0}
           for name, n in (("Account", 1), (PARTNER, 1), (FACT, len(FACTS)))})
    check("the log says so, and what is not compared",
          [m for m in run.logs if f"1 Account, 1 {PARTNER}, {len(FACTS)} {FACT}: each is on the org once and holds every value" in m
           and "ForecastedRevenue and ForecastedQuantity are not compared" in m] != [], True)


def test_a_parent_gap_stops_before_sfdmu():
    used = {"AdvAccountForecastSet": "RLM_MFG_CategoryForecastSet", "Period": "FQ1 FY 2025",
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
    for label, extra in (("with the plan's own lookups", {"edit": ship_lookups}),
                         ("in a simulation", {"options": {"simulation": "true"}})):
        run = Load(org, **extra)
        check(f"two accounts {label}: refused all the same", ("named Acme" in str(run.error), run.shell.loads), (True, []))
    org["Account"], org[PARTNER] = [], [{"Name": "Acme Forecast"}]
    check("an org that has the partner loads", Load(org).error, None)
    org[PARTNER] *= 2
    run = Load(org)
    check("two partners with the name: refused, naming it",
          ("forecast partner on the org is named Acme Forecast" in str(run.error), run.shell.loads), (True, []))


def test_the_name_check_reads_the_plans_names():
    def rename(plan):
        for name in ("Account", PARTNER):
            write(plan / f"{name}.csv", [{**row, "Name": "O'Neil"} for row in read(plan / f"{name}.csv")])
    queries = [soql for _, soql in Load(edit=rename).shell.queries]
    for name in ("Account", PARTNER):
        check(f"{name}: a quote in the name is escaped", f"SELECT Name FROM {name} WHERE Name IN ('O\\'Neil')" in queries, True)

        def empty(plan, name=name):
            path = plan / f"{name}.csv"
            path.write_text(path.read_text().splitlines()[0] + "\n")
        run = Load(edit=empty)
        check(f"{name}: an empty file is named, and nothing is loaded",
              (type(run.error).__name__, f"{name}.csv names no" in str(run.error), run.shell.loads),
              ("CommandException", True, []))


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
    check("a fact missing from the org fails the task", f"of {len(FACTS)}, 1 missing" in str(run.error), True)
    check("the counts are returned on failure too", run.values[FACT]["missing"], 1)
    run = Load(org, options={"fail_on_row_errors": "false"})
    check("fail_on_row_errors false: a warning", (run.error, any(f"of {len(FACTS)}, 1 missing" in m for m in run.logs)), (None, True))
    org = full_org()
    org[FACT][0]["RLM_MFG_Category__r"] = None
    check("a fact with a blank lookup counts as missing", f"of {len(FACTS)}, 1 missing" in str(Load(org).error), True)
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


def test_read_back_compares_the_values():
    key = ";".join(FACTS[0][column] for column in load.FACT_KEY)
    for column in SENT:
        if column in load.FACT_KEY:
            continue
        was = full_org()[FACT][0][column]

        def spoil(org, column=column, was=was):
            org[FACT][0][column] = was + 1 if isinstance(was, float) else "2020-01-01" if was is None else "Other"
        run = Load(spoil=spoil)
        check(f"{column} wrong on one fact: fails, naming the fact and the field",
              (f"differs: {key}: {column} sent" in str(run.error), run.values and run.values[FACT]["different"]), (True, 1))
    check("every column of the file is compared, or is in the key",
          sorted(SENT), sorted(set(load.LoadAAFData._sent_columns(str(PLAN), FACT, list(FACTS[0])))))

    def on_first(**fields):
        return lambda org: org[FACT][0].update(fields)

    run = Load(spoil=on_first(SalesAgreementRevenue=None))
    check("a blank where a number was sent", "SalesAgreementRevenue sent 7200, org holds blank" in str(run.error), True)
    run = Load(spoil=on_first(SalesAgreementRevenue=0.0))
    check("a zero is not a blank", "org holds 0.0" in str(run.error), True)
    blank = next(i for i, row in enumerate(FACTS) if row["OrderRevenue"] == "#N/A")
    run = Load(spoil=lambda org: org[FACT][blank].update(OrderRevenue=0.0))
    check("a zero where a blank was sent", "OrderRevenue sent blank, org holds 0.0" in str(run.error), True)
    run = Load(spoil=on_first(Product={"StockKeepingUnit": "OTHER"}))
    check("a wrong product: the fact counts as missing, by name",
          f"of {len(FACTS)}, 1 missing" in str(run.error) and f"missing: {key}" in str(run.error), True)
    run = Load(spoil=lambda org: [fact.update(Status="Draft") for fact in org[FACT]])
    check("many wrong facts: all counted, five named",
          (f"{len(FACTS)} with other values" in str(run.error), str(run.error).count("differs:")), (True, 5))
    run = Load(spoil=on_first(Status="Draft"), options={"fail_on_row_errors": "false"})
    check("fail_on_row_errors false: a warning", (run.error, any("Status sent Active, org holds Draft" in m for m in run.logs)),
          (None, True))
    run = Load(spoil=on_first(ForecastedRevenue=1.0))
    check("the calculated fields are neither queried nor compared",
          (run.error, [f for f in CALCULATED if f in run.fact_queries[0]]), (None, []))


def test_read_back_covers_the_partner_and_the_account():
    for label, fields, message in (
            ("status", {"Status": "Inactive"}, "Status sent Active, org holds Inactive"),
            ("account", {"Account": {"Name": "Other"}}, "Account.Name sent Acme, org holds Other"),
            ("forecast set", {"AdvAccountForecastSet": {"DeveloperName": "Other"}},
             "AdvAccountForecastSet.DeveloperName sent RLM_MFG_CategoryForecastSet, org holds Other"),
            ("forecast set, blank", {"AdvAccountForecastSet": None}, "org holds blank")):
        run = Load(spoil=lambda org, fields=fields: org[PARTNER][0].update(fields))
        check(f"the partner's {label} is compared", f"differs: Acme Forecast: " in str(run.error) and message in str(run.error), True)
    for name in ("Account", PARTNER):
        run = Load(spoil=lambda org, name=name: org[name].clear())
        check(f"{name} not on the org after the load: fails", f"{name}: of 1, 1 missing" in str(run.error), True)
        run = Load(spoil=lambda org, name=name: org[name].append(org[name][0]))
        check(f"{name} twice after the load: fails", "1 extra copies" in str(run.error), True)


def test_numbers_at_the_fields_scale():
    for sent, held, scale, same in (("7200", 7200.0, 6, True), ("7200.00", 7200, 6, True), ("0.1234565", 0.123457, 6, True),
                                    ("10.5", 11.0, 0, True), ("-10.5", -11.0, 0, True), ("10.4", 11.0, 0, False),
                                    ("7200", 7200.000001, 6, False), ("0", None, 6, False), ("0", 0.0, 6, True),
                                    ("#N/A", 0.0, 6, False), ("#N/A", None, 6, True), ("", None, None, True),
                                    ("abc", 1.0, 6, False), ("Active", "Active", 0, True), ("true", True, 0, True)):
        check(f"{sent!r} sent, {held!r} held at scale {scale}", load._same(sent, held, scale), same)


def test_the_scale_is_the_orgs():
    def decimals(plan):
        write(plan / f"{FACT}.csv", [{**FACTS[0], "SalesAgreementRevenue": "7200.55"}, *FACTS[1:]])
    for held, passes in ((7200.55, True), (7201.0, False)):
        run = Load(edit=decimals, spoil=lambda org, held=held: org[FACT][0].update(SalesAgreementRevenue=held))
        check(f"7200.55 sent, {held} held in a field with six decimals", run.error is None, passes)


def test_a_column_the_query_leaves_out_is_not_compared():
    def add(plan):
        write(plan / f"{FACT}.csv", [{**row, "Notes": "x", "ForecastedRevenue": "0"} for row in read(plan / f"{FACT}.csv")])
        path = plan / "export.json"
        path.write_text(path.read_text().replace("SELECT Id, Name, AccountId, Status, AdvAcct",
                                                 "SELECT Id, ForecastedRevenue, Name, AccountId, Status, AdvAcct"))
    run = Load(edit=add)
    check("SFDMU does not send it, and the org sets a calculated field itself",
          (run.error, [c for c in ("Notes", "ForecastedRevenue") if c in run.fact_queries[0]]), (None, []))


def test_the_read_back_reads_a_plan_as_sfdmu_does():
    key_only = f"SELECT Id, Name FROM {FACT}"

    def edited(change):
        def edit(plan):
            path = plan / "export.json"
            data = json.loads(path.read_text())
            objects = data["objectSets"][0]["objects"]
            change(data, objects, next(o for o in objects if f"FROM {FACT}" in o["query"]))
            path.write_text(json.dumps(data))
        return edit

    def lower(_data, _objects, fact):
        fact["query"] = fact["query"].replace("SELECT", "select").replace(" FROM ", " from ")

    cases = {"objects at the top level": lambda data, objects, _fact: (data.pop("objectSets"), data.update(objects=objects)),
             "select and from in lower case": lower,
             "an excluded declaration first": lambda _data, objects, fact: objects.insert(
                 0, {**fact, "query": key_only, "excluded": True}),
             "a second pass": lambda data, _objects, fact: data["objectSets"].insert(
                 0, {"objects": [{**fact, "query": key_only}]})}
    for label, change in cases.items():
        check(f"{label}: a right load passes", Load(edit=edited(change)).error, None)
        run = Load(edit=edited(change), spoil=lambda org: org[FACT][0].update(SalesAgreementRevenue=1.0))
        check(f"{label}: a wrong value fails", "SalesAgreementRevenue sent 7200, org holds 1.0" in str(run.error), True)

    for label, setting in (("only reads", {"operation": "Readonly"}), ("excludes", {"excluded": True})):
        def unsent(_data, objects, _fact, setting=setting):
            next(o for o in objects if f"FROM {PARTNER}" in o["query"]).update(setting)
        check(f"a record the plan {label}: its values are the org's",
              Load(edit=edited(unsent), spoil=lambda org: org[PARTNER][0].update(Status="Inactive")).error, None)
    run = Load(edit=lambda plan: write(plan / "Account.csv", [{"Id": "001000000000001AAA", "Name": "Acme"}]))
    check("an Id in the file is the source org's: not compared", run.error, None)
    run = Load(edit=lambda plan: write(plan / f"{FACT}.csv", FACTS + [{**FACTS[0], "Status": "Draft"}]))
    check("the same key twice in the file: refused", "same record more than once" in str(run.error), True)


def ship_lookups(plan):
    spec = {"lookups": [i for i in load.AAF_LOOKUPS["lookups"] if i["object"] == "Period"]}
    (plan / "parent_id_lookups.json").write_text(json.dumps(spec))


def test_the_plans_own_lookups_win():
    run = Load(edit=ship_lookups)
    check("only the plan's own lookups are resolved",
          [soql for _, soql in run.shell.queries if not re.search(rf" FROM ({FACT}|{PARTNER}|Period|Account|FieldDefinition)\b", soql)], [])


def extract(codes):
    """One ExtractAAFData run in which SFDMU writes one fact per code, or no file for none; (error, processed rows)."""
    root = pathlib.Path(tempfile.mkdtemp())
    facts = [{**row, "RLM_MFG_Category__r.Code": code} for row, code in zip(FACTS, codes)]
    for row in facts:
        del row[next(column for column in row if column.startswith("$$"))]  # not a field, so never extracted

    def sfdmu(cmd, **kwargs):
        if isinstance(cmd, list):
            return REAL_RUN(cmd, **kwargs)  # the post-process script
        plan = pathlib.Path(re.search(r" -p (\S+)", cmd).group(1))
        check("SFDMU is not asked for the calculated fields",
              [f for f in CALCULATED if f in (plan / "export.json").read_text()], [])
        if facts:
            write(plan / f"{FACT}.csv", facts)
        else:
            (plan / f"{FACT}.csv").unlink(missing_ok=True)
        return Result()

    task = make_task(load.ExtractAAFData, SCRATCH, {"pathtoexportjson": str(PLAN), "output_dir": str(root)}, [])
    task._load_keychain = lambda: None
    error, processed = call(task, sfdmu), root / "processed" / f"{FACT}.csv"
    rows = read(processed) if processed.exists() else None
    shutil.rmtree(root)
    return error, rows


def test_extraction_needs_every_category_code():
    codes = [row["RLM_MFG_Category__r.Code"] for row in FACTS]
    error, rows = extract(codes)
    check("every code filled: post-processed", (error, len(rows or [])), (None, len(FACTS)))
    check("and the key column is the plan's", [next(iter(r.values())) for r in rows or []],
          [next(iter(r.values())) for r in FACTS])
    for label, blank in (("empty", ""), ("#N/A", "#N/A")):
        error, rows = extract(codes[:-1] + [blank])
        check(f"one code {label}: refused, with the fact and what to look at",
              (type(error).__name__, [text in str(error) for text in
                                      (f"1 of {len(FACTS)}", FACTS[-1]["Name"], "RLM_MFG_Category__c", "SFDMU")]),
              ("CommandException", [True] * 4))
        check(f"one code {label}: nothing to load is written", rows, None)
    error, rows = extract([])
    check("no fact file: refused", (type(error).__name__, "holds no facts" in str(error), rows),
          ("CommandException", True, None))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
