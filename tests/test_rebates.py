#!/usr/bin/env python3
"""Offline tests for the manufacturing rebates: the job deploy (`tasks/rlm_dpe_definition.py`), the checked load
(`tasks/rlm_rebates_load.py`), and the names and dates that the bundle, the plan and the test script share.

Needs CumulusCI and PyYAML. Run: python tests/test_rebates.py
"""
import csv
import itertools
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
import tasks.rlm_checked_load as load_base  # noqa: E402

from cumulusci.core.config import ScratchOrgConfig  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

BUNDLE = REPO / "unpackaged/post_manufacturing_rebates"
PLAN = REPO / "datasets/sfdmu/mfg/en-US/mfg-rebates"
SCRIPT = REPO / "scripts/apex/createTestRebateJournal.apex"
[JOB_FILE] = BUNDLE.glob("batchCalcJobDefinitions/*")
JOB = JOB_FILE.name.split(".")[0]
FILE = JOB_FILE.read_text(encoding="utf-8")
CCI = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
USER = "user@example.test"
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

    def __init__(self, text, fail=(), retrieve_fail=(), retrieve_empty=(), query="", interrupt=(), unfinished=(), after=None):
        self.text, self.fail, self.retrieve_fail, self.after = text, set(fail), set(retrieve_fail), after
        self.retrieve_empty, self.query, self.interrupt = set(retrieve_empty), query, set(interrupt)
        self.unfinished, self.running = set(unfinished), None  # a deploy that lands when the next one starts
        self.sent, self.others, self.retrieves, self.argvs = [], [], 0, []

    def run(self, argv, **_kw):
        answer = lambda code, message="": subprocess.CompletedProcess(argv, code, json.dumps({"message": message}), "")
        self.argvs.append(argv)
        if argv[1:3] == ["data", "query"]:
            assert f"DeveloperName = '{JOB}'" in argv[argv.index("--query") + 1]
            records = [{"Id": "x"}] if self.text is not None else []
            return answer(1, "query refused") if self.query == "fails" else subprocess.CompletedProcess(
                argv, 0, self.query or json.dumps({"status": 0, "result": {"records": records}}), "")
        if argv[1:3] == ["project", "retrieve"]:
            self.retrieves += 1
            if self.retrieves in self.retrieve_fail:
                return answer(1, "retrieve refused")
            if self.text is not None and self.retrieves not in self.retrieve_empty:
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
        if self.running:
            self.store(self.running)
            self.running = None
        if len(self.sent) in self.unfinished:
            self.running = sent
            return answer(69, "still running")
        if len(self.sent) in self.fail:
            return answer(1, "deploy refused")
        if self.text and ACTIVE in self.text:
            if ACTIVE in sent:
                return answer(1, REFUSED)
        self.store(sent)
        if self.after:
            self.after(self)
        if len(self.sent) in self.interrupt:
            raise KeyboardInterrupt
        return answer(0)


    def store(self, sent):
        self.text = self.text.replace(ACTIVE, INACTIVE) if self.text and ACTIVE in self.text else sent


def deploy(org, path=BUNDLE):
    task = dpe.DeployDpeBundle.__new__(dpe.DeployDpeBundle)
    task.org_config = types.SimpleNamespace(username=USER, access_token="00Dxx0000000001!TOKEN")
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
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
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
    org = FakeOrg(as_the_org_returns_it(EDITED), fail={2, 4})
    error, _ = deploy(org)
    assert "could not be put back" in str(error) and "it is now Inactive" in str(error), error
    org.fail = set()
    assert deploy(org)[0] is None and org.text == FILE, "a rerun repairs it"


def test_a_new_body_that_cannot_be_undone_is_said_to_be_active():
    def spoil(org):
        if len(org.sent) == 2:
            org.text = org.text.replace("<label>Program Rebate Type</label>", "<label>Something else</label>")

    error, _ = deploy(FakeOrg(as_the_org_returns_it(EDITED), fail={3, 4}, after=spoil))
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
    assert org.text == as_the_org_returns_it(EDITED), "it was put back all the same"
    error, _ = deploy(FakeOrg(as_the_org_returns_it(EDITED), fail={2, 4}, retrieve_fail={2, 3}))
    assert "restore deploy failed" in str(error) and "may be Inactive" in str(error), error


def test_every_sf_call_targets_the_username():
    org = FakeOrg(as_the_org_returns_it(EDITED))
    assert deploy(org)[0] is None
    created = FakeOrg(None)
    assert deploy(created)[0] is None
    argvs = org.argvs + created.argvs
    assert {argv[1] for argv in argvs} == {"project", "data"} and len(argvs) > 8
    assert all(argv[argv.index("--target-org") + 1] == USER and "TOKEN" not in " ".join(argv) for argv in argvs)


def test_a_failing_first_retrieve_deploys_nothing():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, retrieve_fail={1})
    error, _ = deploy(org)
    assert "retrieve refused" in str(error) and "Nothing was deployed" in str(error), error
    assert org.sent == org.others == [] and org.text == held


def test_a_retrieve_without_a_file_is_not_an_absent_job():
    for held in (as_the_org_returns_it(EDITED), as_the_org_returns_it(EDITED).replace(ACTIVE, INACTIVE)):
        org = FakeOrg(held, retrieve_empty={1})
        error, log = deploy(org)
        assert "is on the org, but the retrieve returned no file" in str(error) and "Nothing was deployed" in str(error)
        assert org.sent == org.others == [] and org.text == held and "creating" not in log
    for answer, said in (("fails", "query refused"), ("not json", "could not be read"), ("{}", "could not be read")):
        org = FakeOrg(None, query=answer)
        error, _ = deploy(org)
        assert isinstance(error, dpe.CommandException) and said in str(error) and org.sent == org.others == [], error


def test_an_unread_state_is_put_back_from_the_copy_in_hand():
    for lost in ({"retrieve_fail": {2}}, {"retrieve_empty": {2}}):
        held = as_the_org_returns_it(EDITED)
        org = FakeOrg(held, fail={2}, **lost)
        error, _ = deploy(org)
        assert "replace deploy failed" in str(error) and "as it was before this run, Active" in str(error), error
        assert org.sent[-1] == held and org.text == held


def test_a_new_body_is_not_taken_for_the_old_one():
    # The org's copy lacks an element that the file uses: only the file's own names tell the two apart.
    held = re.sub(r"\s*<decimalPlaces>.*?</decimalPlaces>", "", FILE)
    assert held != FILE and "decimalPlaces" not in held
    org = FakeOrg(held, retrieve_fail={2})
    error, _ = deploy(org)
    assert "retrieve refused" in str(error) and "as it was before this run, Active" in str(error), error
    assert org.text == held, "the org's own copy is back"


def test_a_deactivation_that_outlasts_the_wait_is_still_undone():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, unfinished={1})
    error, _ = deploy(org)
    assert "still running" in str(error) and "as it was before this run, Active" in str(error), error
    assert org.text == held and org.sent == [held.replace(ACTIVE, INACTIVE)] * 2 + [held]
    org = FakeOrg(None, unfinished={1})
    error, _ = deploy(org)
    assert "is now missing" in str(error) and "had not finished and may still change that" in str(error), error


def test_an_interrupt_after_the_deactivation_puts_the_orgs_job_back():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, interrupt={1})
    error, log = deploy(org)
    assert isinstance(error, KeyboardInterrupt) and org.text == held and org.sent[-1] == held
    assert "Interrupted while replacing" in log and "as it was before this run, Active (read back)" in log
    org = FakeOrg(held, interrupt={1}, fail={3})
    error, log = deploy(org)
    assert isinstance(error, KeyboardInterrupt) and "it is now Inactive" in log, log


def test_an_interrupt_after_the_new_body_landed_puts_the_orgs_job_back():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, interrupt={2})
    error, log = deploy(org)
    assert isinstance(error, KeyboardInterrupt) and org.text == held and "as it was before this run" in log, log


def test_an_interrupt_while_putting_back_is_tried_once_more():
    held = as_the_org_returns_it(EDITED)
    for first in ({"fail": {2}, "interrupt": {3}}, {"interrupt": {1, 2}}):
        org = FakeOrg(held, **first)
        error, log = deploy(org)
        assert isinstance(error, KeyboardInterrupt) and org.text == held, log
        assert "trying once more" in log and "as it was before this run, Active (read back)" in log, log


def test_a_first_deploy_still_running_is_not_forgotten():
    org = FakeOrg(as_the_org_returns_it(EDITED), unfinished={1})
    real = org.run

    def cut_off(argv, **kw):  # after the first definition deploy, no deploy reaches the org
        if argv[1:3] == ["project", "deploy"] and org.running:
            return subprocess.CompletedProcess(argv, 1, '{"message": "no connection"}', "")
        return real(argv, **kw)

    org.run = cut_off
    error, _ = deploy(org)
    assert org.running and "may still change that" in str(error), error


def test_what_could_not_be_put_back_is_labelled():
    error, _ = deploy(FakeOrg(as_the_org_returns_it(EDITED), fail={2, 4}))
    assert "only in the copy from before this run: BatchCalcJobDefinition/status = Active" in str(error), error
    assert "only in the org now: BatchCalcJobDefinition/status = Inactive" in str(error), error


def test_every_single_failure_ends_active_or_says_that_it_does_not():
    """Each deploy and retrieve of a replacement failing, unfinished or empty, alone and in pairs."""
    held = as_the_org_returns_it(EDITED)
    faults = [(kind, n) for kind in ("fail", "unfinished", "retrieve_fail", "retrieve_empty") for n in range(1, 6)]
    for one, other in itertools.product(faults, repeat=2):
        given = {}
        for kind, n in (one, other):
            given.setdefault(kind, set()).add(n)
        org = FakeOrg(held, **given)
        error, _ = deploy(org)
        said = str(error)
        if org.running:
            assert "may still change that" in said, (given, said)
        elif error is None:
            assert org.text == FILE, given
        elif "Nothing was deployed" in said or "as it was before" in said:
            assert org.text == held, (given, said)
        elif "now Inactive" in said:
            assert INACTIVE in org.text, (given, said)
        elif "now Active" in said:
            assert ACTIVE in org.text, (given, said)
        else:
            assert "unknown" in said, (given, said)
        if one == other and one[0] != "unfinished":
            assert org.text in (held, FILE), f"one failure must not leave the job Inactive: {given}, {said}"


def test_a_failed_mapping_deploy_leaves_the_job_alone():
    org = FakeOrg(as_the_org_returns_it(EDITED))
    real = org.run
    org.run = lambda argv, **kw: (subprocess.CompletedProcess(argv, 1, '{"message": "no"}', "")
                                  if argv[1:3] == ["project", "deploy"] else real(argv, **kw))
    error, _ = deploy(org)
    assert "the other components' deploy failed" in str(error) and org.sent == [] and org.text == as_the_org_returns_it(EDITED)


def test_what_counts_as_a_difference():
    same = lambda org: dpe.definition_differences(FILE, org)
    held = as_the_org_returns_it(FILE)
    assert same(FILE) == [] and same(held) == [], same(held)
    assert same(held.replace(ACTIVE, INACTIVE)) == ["only in the file: BatchCalcJobDefinition/status = Active",
                                                    "only in the org: BatchCalcJobDefinition/status = Inactive"]
    assert len(same(as_the_org_returns_it(EDITED))) == 2
    unknown = held.replace("</joins>", "<newInARelease><label>x</label><deep>1</deep></newInARelease></joins>")
    assert unknown != held and same(unknown) == [], "an element name the file never uses is the platform's"
    empty = held.replace("</joins>", "<description></description><label/></joins>")
    assert same(empty) == [], "an empty element is the same as none"
    for ours, theirs in (("false", "False"), ("<decimalPlaces>1<", "<decimalPlaces>1.0<"), (">Active<", "> Active\n<")):
        assert ours in held and same(held.replace(ours, theirs)) == [], ours
    differ = dpe.definition_differences
    assert differ("<a><b>x</b><c/></a>", "<a><b>x</b></a>") == [] and differ("<a><b>x</b><c/></a>", "<a><b>x</b><c>1</c></a>")
    assert differ("<a><b>007</b></a>", "<a><b>7</b></a>") and differ("<a><b>1</b></a>", "<a><b>1.01</b></a>")
    assert differ("<a><b>True</b></a>", "<a><b>false</b></a>") and differ("<a><b>x</b></a>", "<a/>")
    node = re.search(r"    <filters>.*?</filters>\n", FILE, re.S).group(0)
    extra = node.replace("<name>", "<name>Added")
    for changed in (held.replace(node.strip(), node.strip() + extra), held.replace(node.strip(), node.strip() * 2),
                    held.replace(node.strip(), "")):
        assert changed != held and same(changed), "a node added, doubled or removed in the org"
    swapped = FILE.replace("<sourceName>FilterRebatePrograms</sourceName>", "<sourceName>X</sourceName>", 1)
    assert same(swapped)
    one, two = "<a><b><c>1</c><d>2</d></b><b><c>3</c><d>4</d></b></a>", "<a><b><c>1</c><d>4</d></b><b><c>3</c><d>2</d></b></a>"
    assert dpe.definition_differences(one, two) == ["the same values, grouped in another way"]


def test_an_unknown_element_does_not_make_a_run_fail_or_a_rerun_deploy():
    def newer_release(org):
        org.text = org.text.replace("</joins>", "<newInARelease>x</newInARelease></joins>")

    org = FakeOrg(None, after=newer_release)
    assert deploy(org)[0] is None and "newInARelease" in org.text
    error, log = deploy(org)
    assert error is None and len(org.sent) == 1 and "left alone" in log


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


def run_load(before=None, spoil=None, plan=PLAN):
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
    task.options, task.return_values, task._load_keychain = {"pathtoexportjson": str(plan)}, {}, lambda: None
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


def changed_plan(folder, name, edit):
    """A copy of the plan whose CSV `name` holds `edit(row)` for each row; without the file when `edit` is None."""
    plan = Path(folder) / "plan"
    shutil.copytree(PLAN, plan)
    if edit is None:
        (plan / f"{name}.csv").unlink()
        return plan
    changed = [edit(row) for row in rows(name)]
    with open(plan / f"{name}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, list(changed[0]))
        writer.writeheader()
        writer.writerows(changed)
    return plan


def test_the_job_looked_for_is_the_one_the_rebate_type_names():
    for name, said in (("Another_Job", "no calculation job Another_Job"), ("", "names no calculation job"),
                       ("#N/A", "names no calculation job")):
        with tempfile.TemporaryDirectory() as tmp:
            plan = changed_plan(tmp, "ProgramRebateType", lambda row: {**row, "CalcObject.DeveloperName": name})
            error, org, _ = run_load(plan=plan)
            assert said in str(error) and "Nothing was loaded" in str(error) and org.loads == 0, error


def test_a_missing_csv_is_named():
    for name in ("ProgramRebateType", "Account", "RebateProgram"):
        with tempfile.TemporaryDirectory() as tmp:
            error, org, _ = run_load(plan=changed_plan(tmp, name, None))
            assert isinstance(error, load_base.CommandException) and f"no {name}.csv" in str(error) and org.loads == 0, error


def test_the_columns_that_are_not_compared_are_blank_and_named():
    task = load.LoadRebatesData
    uncompared = {f"{name}.{column}" for name in OBJECTS for column in rows(name)[0] if "$$" not in column
                  and column not in task._sent_columns(str(PLAN), name, list(rows(name)[0]))}
    assert uncompared == set(task.NOT_COMPARED), uncompared
    filled = [f"{name}.{column}" for name in OBJECTS for row in rows(name) for column in row
              if f"{name}.{column}" in task.NOT_COMPARED and row[column]]
    assert not filled, f"{filled} now hold a value that the read-back does not compare: extend it (tasks/rlm_rebates_load.py)"
    [line] = [line for line in run_load()[2] if "Read back" in line]
    assert all(column in line for column in task.NOT_COMPARED) and line == line.strip(), repr(line)
    for text in (CCI["tasks"]["insert_mfg_rebates_data"]["description"], (PLAN / "README.md").read_text(),
                 (BUNDLE / "README.md").read_text()):
        assert "unit of measure" in text or all(f"`{column}`" in text for column in task.NOT_COMPARED)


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
