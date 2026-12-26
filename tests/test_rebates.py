#!/usr/bin/env python3
"""Offline tests for the manufacturing rebates: the job deploy (`tasks/rlm_dpe_definition.py`), the checked load
(`tasks/rlm_rebates_load.py`), and the names and dates that the bundle, the plan and the test script share.

Needs CumulusCI and PyYAML. Run: python tests/test_rebates.py
"""
import csv
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import types
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Before cumulusci, whose import empties the tasks package's path: put it back for the next module.
import tasks  # noqa: E402

TASKS_PATH = list(tasks.__path__)
import tasks.rlm_dpe_definition as dpe  # noqa: E402

tasks.__path__ = TASKS_PATH
import tasks.rlm_rebates_load as load  # noqa: E402

from cumulusci.core.config import ScratchOrgConfig  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

BUNDLE = REPO / "unpackaged/post_manufacturing_rebates"
PLAN = REPO / "datasets/sfdmu/mfg/en-US/mfg-rebates"
SCRIPT = REPO / "scripts/apex/createTestRebateJournal.apex"
[JOB_FILE] = BUNDLE.glob("batchCalcJobDefinitions/*")
JOB = JOB_FILE.name.split(".")[0]
FILE = JOB_FILE.read_text(encoding="utf-8")
CCI = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
ACTIVE, INACTIVE = "<status>Active</status>", "<status>Inactive</status>"
REFUSED = "You can't edit an active Data Processing Engine definition. Deactivate this definition and try again."


def rows(name):
    with open(PLAN / f"{name}.csv", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def as_the_org_returns_it(text):
    """The org adds its own elements and returns the rest in another order."""
    if text is None:
        return None
    text = text.replace("</BatchCalcJobDefinition>", "    <apiVersion>68.0</apiVersion>\n    <definitionType>Calcservice"
                        "</definitionType>\n</BatchCalcJobDefinition>")
    text = text.replace("</writebacks>", "<shouldMngRowLockForGroupedRec>false</shouldMngRowLockForGroupedRec>"
                        "<writebackUser>005000000000001AAA</writebackUser></writebacks>")
    text = text.replace("</joins>", "<hasLookUpMultipleValues>false</hasLookUpMultipleValues></joins>")
    text = text.replace("</expressionFields>", "<displayOrder>1</displayOrder></expressionFields>")
    first = re.search(r"    <aggregates>.*?</aggregates>\n", text, re.S).group(0)
    return text.replace(first, "").replace("    <apiVersion>", first + "    <apiVersion>")


EDITED = FILE.replace("<label>Program Rebate Type</label>", "<label>Edited in the org</label>")


class FakeOrg:
    """Plays `sf project retrieve/deploy` with the platform's rule for a definition, measured on 264 (2026-12-26):
    over an Active one, anything Active is refused, and an Inactive one changes the status and nothing else."""

    def __init__(self, text, fail=(), retrieve_fail=(), after=None):
        self.text, self.fail, self.retrieve_fail, self.after = text, set(fail), set(retrieve_fail), after
        self.sent, self.others, self.retrieves = [], [], 0

    def run(self, argv, **_kw):
        answer = lambda code, message="": subprocess.CompletedProcess(argv, code, json.dumps({"message": message}), "")
        if argv[1:3] == ["project", "retrieve"]:
            self.retrieves += 1
            if self.retrieves in self.retrieve_fail:
                return answer(1, "retrieve refused")
            if self.text is not None:
                folder = Path(argv[argv.index("--target-metadata-dir") + 1]) / "unpackaged/batchCalcJobDefinitions"
                folder.mkdir(parents=True)
                (folder / f"{JOB}.batchCalcJobDefinition").write_text(self.text, encoding="utf-8")
            return answer(0)
        assert argv[1:3] == ["project", "deploy"], argv
        bundle = Path(argv[argv.index("--metadata-dir") + 1])
        assert "<version>68.0</version>" in (bundle / "package.xml").read_text()
        source = bundle / "batchCalcJobDefinitions" / f"{JOB}.batchCalcJobDefinition"
        if not source.exists():
            self.others.append(sorted(path.name for path in bundle.glob("*/*")))
            return answer(0)
        sent = source.read_text(encoding="utf-8")
        assert f"<members>{JOB}</members>" in (bundle / "package.xml").read_text()
        self.sent.append(sent)
        if len(self.sent) in self.fail:
            return answer(1, "deploy refused")
        if self.text and ACTIVE in self.text:
            if ACTIVE in sent:
                return answer(1, REFUSED)
            self.text = self.text.replace(ACTIVE, INACTIVE)
        else:
            self.text = sent
        if self.after:
            self.after(self)
        return answer(0)


def deploy(org, path=BUNDLE):
    task = dpe.DeployDpeBundle.__new__(dpe.DeployDpeBundle)
    task.org_config = types.SimpleNamespace(username="user@example.test")
    task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
    task.options, messages = {"path": str(path)}, []
    task.logger = logging.getLogger(f"rebates{id(task)}")
    task.logger.setLevel(logging.INFO)
    handler = logging.Handler()
    handler.emit = lambda record: messages.append(record.getMessage())
    task.logger.addHandler(handler)
    with mock.patch.object(subprocess, "run", side_effect=org.run):
        try:
            task._run_task()
        except Exception as exc:  # noqa: BLE001
            return exc, "\n".join(messages)
    return None, "\n".join(messages)


def test_an_absent_job_is_created_active():
    org = FakeOrg(None)
    error, log = deploy(org)
    assert error is None, error
    assert org.sent == [FILE] and org.text == FILE and "creating it" in log
    assert org.others == [sorted(p.name.removesuffix("-meta.xml") for p in BUNDLE.glob("ObjectHierarchyRelationship/*"))]


def test_an_equal_active_job_is_left_alone():
    held = as_the_org_returns_it(FILE)
    org = FakeOrg(held)
    error, log = deploy(org)
    assert error is None, error
    assert org.sent == [] and org.text == held and "left alone, not deactivated" in log
    assert len(org.others) == 1, "the mappings are deployed on every run"


def test_a_different_active_job_is_deactivated_as_it_is_then_replaced():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held)
    error, log = deploy(org)
    assert error is None, error
    assert org.sent == [held.replace(ACTIVE, INACTIVE), FILE] and org.text == FILE
    assert "Edited in the org" in log and "is replaced by it" in log


def test_an_inactive_job_is_activated_without_a_deactivation():
    for text in (FILE, EDITED):
        org = FakeOrg(as_the_org_returns_it(text).replace(ACTIVE, INACTIVE))
        error, _ = deploy(org)
        assert error is None and org.sent == [FILE] and org.text == FILE, error


def test_a_failed_replacement_puts_the_orgs_job_back_active():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, fail={2})
    error, _ = deploy(org)
    assert isinstance(error, dpe.CommandException) and "replace deploy failed: deploy refused" in str(error)
    assert "as it was before this run, Active (read back)" in str(error)
    assert org.text == held and org.sent[-1] == held


def test_a_refused_deactivation_changes_nothing():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, fail={1})
    error, _ = deploy(org)
    assert "deactivate deploy failed" in str(error) and "as it was before this run, Active" in str(error)
    assert org.text == held and len(org.sent) == 1


def test_a_body_that_reads_back_wrong_is_undone():
    held = as_the_org_returns_it(EDITED)

    def spoil(org):
        if len(org.sent) == 2:
            org.text = org.text.replace("<label>Program Rebate Type</label>", "<label>Something else</label>")

    org = FakeOrg(held, after=spoil)
    error, _ = deploy(org)
    assert "does not read back as the file" in str(error) and "as it was before this run, Active" in str(error)
    assert org.text == held


def test_a_failed_restore_says_the_job_is_inactive():
    org = FakeOrg(as_the_org_returns_it(EDITED), fail={2, 3})
    error, _ = deploy(org)
    assert "could not be put back" in str(error) and "it is now Inactive" in str(error), error
    org.fail = set()
    assert deploy(org)[0] is None and org.text == FILE, "a rerun repairs it"


def test_a_new_body_that_cannot_be_undone_is_said_to_be_active():
    def spoil(org):
        if len(org.sent) == 2:
            org.text = org.text.replace("<label>Program Rebate Type</label>", "<label>Something else</label>")

    error, _ = deploy(FakeOrg(as_the_org_returns_it(EDITED), fail={3}, after=spoil))
    assert "it is now Active, with content" in str(error) and "will run until" not in str(error), error


def test_a_job_that_was_not_active_fails_with_its_end_state():
    def spoil(org):
        org.text = org.text.replace("<label>Program Rebate Type</label>", "<label>Something else</label>")

    inactive = as_the_org_returns_it(EDITED).replace(ACTIVE, INACTIVE)
    for held, state in ((None, "missing"), (inactive, "Inactive")):
        error, _ = deploy(FakeOrg(held, fail={1}))
        assert "deploy refused" in str(error) and f"is now {state}" in str(error), error
        error, _ = deploy(FakeOrg(held, after=spoil))
        assert "does not read back as the file" in str(error) and "is now Active, with content" in str(error), error


def test_an_unknown_end_state_is_said_to_be_unknown():
    org = FakeOrg(as_the_org_returns_it(EDITED), fail={2}, retrieve_fail={2, 3})
    error, _ = deploy(org)
    assert "unknown" in str(error) and "may be Inactive" in str(error), error


def test_a_failed_mapping_deploy_leaves_the_job_alone():
    org = FakeOrg(as_the_org_returns_it(EDITED))
    real = org.run
    org.run = lambda argv, **kw: (subprocess.CompletedProcess(argv, 1, '{"message": "no"}', "")
                                  if argv[1:3] == ["project", "deploy"] else real(argv, **kw))
    error, _ = deploy(org)
    assert "the other components' deploy failed" in str(error) and org.sent == [] and org.retrieves == 0


def test_what_counts_as_a_difference():
    same = lambda org: dpe.definition_differences(FILE, org)
    held = as_the_org_returns_it(FILE)
    assert same(FILE) == [] and same(held) == [], same(held)
    assert same(held.replace(ACTIVE, INACTIVE)) == ["only in the file: BatchCalcJobDefinition/status = Active",
                                                    "only in the org: BatchCalcJobDefinition/status = Inactive"]
    assert len(same(as_the_org_returns_it(EDITED))) == 2
    flag = "shouldMngRowLockForGroupedRec>"
    assert same(held.replace(f"<{flag}false", f"<{flag}true")), "an added element with another value than the default"
    swapped = FILE.replace("<sourceName>FilterRebatePrograms</sourceName>", "<sourceName>X</sourceName>", 1)
    assert same(swapped)
    one, two = "<a><b><c>1</c><d>2</d></b><b><c>3</c><d>4</d></b></a>", "<a><b><c>1</c><d>4</d></b><b><c>3</c><d>2</d></b></a>"
    assert dpe.definition_differences(one, two) == ["the same values, grouped in another way"]


def test_the_status_rewrite_changes_one_line_of_the_real_file():
    changed = dpe.with_status(JOB, FILE, "Inactive")
    lines = [(a.strip(), b.strip()) for a, b in zip(FILE.splitlines(), changed.splitlines()) if a != b]
    assert lines == [(ACTIVE, INACTIVE)] and len(FILE.splitlines()) == len(changed.splitlines())


def test_a_file_that_is_not_one_active_definition_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "bundle"
        shutil.copytree(BUNDLE, copy)
        path = copy / JOB_FILE.relative_to(BUNDLE)
        path.write_text(FILE.replace(ACTIVE, INACTIVE), encoding="utf-8")
        org = FakeOrg(None)
        assert isinstance(deploy(org, copy)[0], dpe.TaskOptionsError) and org.sent == org.others == []
        path.unlink()
        assert "found 0" in str(deploy(org, copy)[0])


# --- the load ---

class Scratch(ScratchOrgConfig):
    access_token, instance_url = "00Dxx0000000001!TOKEN", "https://example.my.salesforce.com"


OBJECTS = [name for name, _ in load.LoadRebatesData.WRITTEN]


def loaded():
    """What the org holds after a good load, as {object: [{column: value}]} with the composite lookups split."""
    org = {name: rows(name) for name in OBJECTS}
    for row in org["ProgramRebateTypeBenefit"]:
        row["ProgramRebateType.Name"], row["ProgramRebateType.RebateProgram.Name"] = (
            row["ProgramRebateType.$$Name$RebateProgram.Name"].split(";"))
    return org


class LoadOrg:
    """Answers `sf data query`; the SFDMU run leaves a good load, then `spoil(org)`."""

    def __init__(self, before, spoil=None):
        self.data, self.spoil, self.loads = before, spoil, 0

    def __call__(self, cmd, **_kw):
        if not isinstance(cmd, list):
            self.loads += 1
            self.data.update(loaded())
            if self.spoil:
                self.spoil(self.data)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        soql = cmd[cmd.index("-q") + 1]
        columns, name = re.match(r"SELECT (.+?) FROM (\w+)", soql).groups()
        records = []
        for row in self.data.get(name, []):
            record = {}
            for column in columns.split(", "):
                value, target = row.get(column), record
                *parents, field = column.split(".")
                for parent in parents:
                    target = target.setdefault(parent, {})
                number = isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?", value)
                target[field] = float(value) if number else {"true": True, "false": False, "": None}.get(value, value)
            records.append(record)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": 0, "result": {"records": records}}), "")


SCALES = [{"QualifiedApiName": column, "Scale": "2"} for column in
          ("AccrualRate", "BenefitValue", "MaximumQualifyingValue", "MinimumQualifyingValue")]
HAS_JOB = [{"DeveloperName": JOB}]


def run_load(before=None, spoil=None):
    before = {"BatchCalcJobDefinition": HAS_JOB, **(before or {})}
    org, logs = LoadOrg(before, spoil), []
    real = org.__call__

    def shell(cmd, **kw):
        if isinstance(cmd, list) and " FROM FieldDefinition " in cmd[cmd.index("-q") + 1]:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": 0, "result": {"records": [
                {**scale, "Scale": 2} for scale in SCALES]}}), "")
        return real(cmd, **kw)

    task = load.LoadRebatesData.__new__(load.LoadRebatesData)
    task.org_config = Scratch({"username": "scratch@example.com"}, "dev")
    task.options, task.return_values, task._load_keychain = {"pathtoexportjson": str(PLAN)}, {}, lambda: None
    log = lambda message: logs.append(str(message))
    task.logger = types.SimpleNamespace(info=log, warning=log, error=log)
    with mock.patch.object(subprocess, "run", side_effect=shell):
        try:
            task._run_task()
        except Exception as exc:  # noqa: BLE001
            return exc, org, logs
    return None, org, logs


def test_a_good_load_passes_and_says_what_it_read():
    error, org, logs = run_load()
    assert error is None, error
    assert org.loads == 1
    assert any("Read back 1 Account, 1 RebateProgram, 12 RebateProgramPayoutPeriod, 1 RebateProgramMember, "
               "1 ProgramRebateType, 3 ProgramRebateTypeBenefit" in line for line in logs), logs


def test_the_load_stops_when_the_job_is_not_on_the_org():
    error, org, _ = run_load({"BatchCalcJobDefinition": []})
    assert JOB in str(error) and "Nothing was loaded" in str(error) and org.loads == 0
    assert "deploy_post_manufacturing_rebates" in str(error)


def test_the_load_stops_on_two_records_of_one_name():
    for name, value, label in (("Account", "Acme", "account"), ("RebateProgram", "Global Incentive Program", "rebate program")):
        error, org, _ = run_load({name: [{"Name": value}] * 2})
        assert f"More than one {label}" in str(error) and value in str(error) and org.loads == 0, error


def test_the_read_back_catches_each_wrong_value():
    for name in OBJECTS:
        sent = load.LoadRebatesData._sent_columns(str(PLAN), name, list(loaded()[name][0]) + list(rows(name)[0]))
        assert sent, name
        for column in sent:
            error, _, _ = run_load(spoil=lambda org: org[name][0].update({column: "9999"}))
            assert "does not hold what the plan sends" in str(error), f"{name}.{column}"
    error, _, _ = run_load(spoil=lambda org: org["ProgramRebateType"][0].update({"CalcObject.DeveloperName": None}))
    assert "CalcObject.DeveloperName sent " + JOB + ", org holds blank" in str(error), error


def test_the_read_back_covers_every_object_and_key_the_plan_writes():
    plan = json.loads((PLAN / "export.json").read_text())["objectSets"][0]["objects"]
    written = {re.search(r" FROM (\w+)", item["query"]).group(1): item["externalId"] for item in plan
               if item["operation"] == "Upsert"}
    keys = {name: ";".join(key) for name, key in load.LoadRebatesData.WRITTEN}
    # The tier also needs its type's program: a type's name is unique only in its program.
    keys["ProgramRebateTypeBenefit"] = keys["ProgramRebateTypeBenefit"].removesuffix(";ProgramRebateType.RebateProgram.Name")
    assert keys == written and list(keys) == list(written)


# --- names, wiring and dates ---

def test_every_component_starts_with_the_manufacturing_prefix():
    names = [path.name for path in BUNDLE.glob("*/*")]
    assert len(names) == 5 and all(name.startswith("RLM_MFG_") for name in names), names


def test_the_job_has_one_name_everywhere():
    assert {row["DeveloperName"] for row in rows("BatchCalcJobDefinition")} == {JOB}
    assert {row["CalcObject.DeveloperName"] for row in rows("ProgramRebateType")} == {JOB}
    assert f"final String JOB = '{JOB}';" in SCRIPT.read_text()


def test_the_build_uses_these_tasks():
    for name, cls in (("deploy_post_manufacturing_rebates", dpe.DeployDpeBundle), ("insert_mfg_rebates_data", load.LoadRebatesData)):
        assert CCI["tasks"][name]["class_path"] == f"{cls.__module__}.{cls.__name__}"
    assert CCI["tasks"]["deploy_post_manufacturing_rebates"]["options"] == {"path": str(BUNDLE.relative_to(REPO))}


def test_the_test_journal_is_in_no_flow():
    named = {step.get("task") for flow in CCI["flows"].values() for step in (flow.get("steps") or {}).values()}
    assert "insert_mfg_rebates_data" in named and "create_test_rebate_journal" not in named


def test_the_payout_periods_cover_the_program_without_a_gap():
    [program] = rows("RebateProgram")
    periods = sorted((date.fromisoformat(row["StartDate"]), date.fromisoformat(row["EndDate"]))
                     for row in rows("RebateProgramPayoutPeriod"))
    assert periods[0][0] == date.fromisoformat(program["StartDate"])
    assert periods[-1][1] == date.fromisoformat(program["EndDate"])
    assert all(after[0] == before[1] + timedelta(days=1) for before, after in zip(periods, periods[1:]))


if __name__ == "__main__":
    sys.exit(Harness("manufacturing rebates").run_tests(globals()))
