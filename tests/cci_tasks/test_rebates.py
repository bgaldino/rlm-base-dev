#!/usr/bin/env python3
"""Offline tests for the manufacturing rebates: the job deploy (`tasks/rlm_dpe_definition.py`), the checked load
(`tasks/rlm_rebates_load.py`), and the names and dates that the bundle, the plan and the test script share.

Needs CumulusCI and PyYAML. Run: python tests/cci_tasks/test_rebates.py
"""
import contextlib
import csv
import itertools
import json
import logging
import os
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

REPO = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO))

# Before cumulusci, whose import empties the tasks package's path: put it back for the next module.
import tasks  # noqa: E402

TASKS_PATH = list(tasks.__path__)
import tasks.rlm_dpe_definition as dpe  # noqa: E402

tasks.__path__ = TASKS_PATH
import tasks.rlm_rebates_load as load  # noqa: E402
import tasks.rlm_checked_load as load_base  # noqa: E402

from cumulusci.core.config import ScratchOrgConfig, TaskConfig  # noqa: E402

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
    text = text.replace("</writebacks>", "<writebackUser>005000000000001AAA</writebackUser></writebacks>")
    text = text.replace("</expressionFields>", "<displayOrder>1</displayOrder></expressionFields>")
    first = re.search(r"    <aggregates>.*?</aggregates>\n", text, re.S).group(0)
    return text.replace(first, "").replace("    <apiVersion>", first + "    <apiVersion>")


EDITED = FILE.replace("<label>Program Rebate Type</label>", "<label>Edited in the org</label>")


class FakeOrg:
    """Plays `sf project retrieve/deploy` with the platform's rule for a definition, measured on 264 (2026-12-26):
    over an Active one, anything Active is refused, and an Inactive one changes the status and nothing else.

    `faults` maps ("deploy", n) or ("read", n), counted from 1, to what goes wrong there:
    deploy: "refused" (exit 1), "broken" (`sf` cannot start), "queued" (exit 1) and "unfinished" (exit 69), which land
    when the next deploy starts, "interrupted" (Ctrl-C after it landed), "cut" (Ctrl-C, and it lands like "queued").
    read: "refused", "empty" (exit 0 without a file), "garbled" (cut short), "broken", "interrupted".
    """

    def __init__(self, text, faults=None, query="", after=None):
        self.text, self.faults, self.query, self.after = text, dict(faults or {}), query, after
        self.sent, self.others, self.reads, self.argvs, self.pending = [], [], 0, [], None

    def run(self, argv, **_kw):
        answer = lambda code, message="": subprocess.CompletedProcess(argv, code, json.dumps({"message": message}), "")
        self.argvs.append(argv)
        if argv[1:3] == ["data", "query"]:
            assert f"DeveloperName = '{JOB}'" in argv[argv.index("--query") + 1]
            records = [{"Id": "x"}] if self.text is not None else []
            return answer(1, "query refused") if self.query == "fails" else subprocess.CompletedProcess(
                argv, 0, self.query or json.dumps({"status": 0, "result": {"records": records}}), "")
        if argv[1:3] == ["project", "retrieve"]:
            self.reads += 1
            fault = self.faults.get(("read", self.reads))
            if fault in RAISED:
                raise RAISED[fault]
            if fault == "refused":
                return answer(1, "retrieve refused")
            if self.text is not None and fault != "empty":
                folder = Path(argv[argv.index("--target-metadata-dir") + 1]) / "unpackaged/batchCalcJobDefinitions"
                folder.mkdir(parents=True)
                (folder / f"{JOB}.batchCalcJobDefinition").write_text(
                    self.text[:-9] if fault == "garbled" else self.text, encoding="utf-8")
            return answer(0)
        assert argv[1:3] == ["project", "deploy"], argv
        bundle = Path(argv[argv.index("--metadata-dir") + 1])
        assert "<version>68.0</version>" in (bundle / "package.xml").read_text()
        source = bundle / "batchCalcJobDefinitions" / f"{JOB}.batchCalcJobDefinition"
        if not source.exists():
            self.others.append(sorted(path.name for path in bundle.glob("*/*")))
            return answer(0)
        assert f"<members>{JOB}</members>" in (bundle / "package.xml").read_text()
        self.sent.append(source.read_text(encoding="utf-8"))
        fault = self.faults.get(("deploy", len(self.sent)))
        if fault == "broken":
            raise RAISED[fault]
        if fault == "refused":
            return answer(1, "deploy refused")
        self.settle()
        if fault in ("queued", "unfinished", "cut"):
            self.pending = self.sent[-1]
            if fault == "cut":
                raise KeyboardInterrupt
            return answer(69 if fault == "unfinished" else 1, "still running")
        if not self.land(self.sent[-1]):
            return answer(1, REFUSED)
        if self.after:
            self.after(self)
        if fault == "interrupted":
            raise RAISED[fault]
        return answer(0)

    def land(self, sent):
        if self.text and ACTIVE in self.text:
            if ACTIVE in sent:
                return False
            sent = self.text.replace(ACTIVE, INACTIVE)
        self.text = sent
        return True

    def settle(self):
        if self.pending:
            self.land(self.pending)
        self.pending = None


# A definition small enough to run every fault on.
SMALL = (f"<BatchCalcJobDefinition><label>Program Rebate Type</label>{ACTIVE}<writebacks><name>W</name></writebacks>"
         "</BatchCalcJobDefinition>")
RAISED = {"broken": OSError("sf is gone"), "interrupted": KeyboardInterrupt()}
BACK = f"The org holds {JOB} as it was before this run, Active (read back)."
MAY_CHANGE = "A deploy may still be running on the org"


def deploy(org, path=BUNDLE, replace=True, tasks=None):
    task = dpe.DeployDpeBundle.__new__(dpe.DeployDpeBundle)
    task.org_config = types.SimpleNamespace(username=USER, name="my-org", access_token="00Dxx0000000001!TOKEN")
    task.project_config = types.SimpleNamespace(project__package__api_version="68.0", tasks=tasks or {
        "deploy_it": {"class_path": "tasks.rlm_dpe_definition.DeployDpeBundle", "options": {"path": str(path)}}})
    task.options, messages = {"path": str(path), "replace_when_different": replace}, []
    if replace is None:
        del task.options["replace_when_different"]
    task.logger = logging.getLogger(f"rebates{id(task)}")
    task.logger.setLevel(logging.INFO)
    handler = logging.Handler()
    handler.emit = lambda record: messages.append(f"{record.levelname} {record.getMessage()}")
    task.logger.addHandler(handler)
    with mock.patch.object(subprocess, "run", side_effect=org.run):
        try:
            task._run_task()
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
            return exc, "\n".join(messages)
    return None, "\n".join(messages)


def spoil(org):
    """The file's own body arrives with another label."""
    if org.sent[-1] in (FILE, SMALL):
        org.text = org.text.replace("<label>Program Rebate Type</label>", "<label>Something else</label>")


def test_an_absent_job_is_created_active():
    for replace in (True, False):
        org = FakeOrg(None)
        error, log = deploy(org, replace=replace)
        assert error is None, error
        assert org.sent == [FILE] and org.text == FILE and "creating it" in log
        assert org.others == [sorted(p.name.removesuffix("-meta.xml")
                                     for p in BUNDLE.glob("ObjectHierarchyRelationship/*"))]


def test_an_equal_active_job_is_left_alone():
    held = as_the_org_returns_it(FILE)
    for replace in (True, False):
        org = FakeOrg(held)
        error, log = deploy(org, replace=replace)
        assert error is None, error
        assert org.sent == [] and org.text == held and "left alone" in log and "WARNING" not in log
        assert len(org.others) == 1, "the mappings are deployed on every run"


def test_a_different_active_job_is_deactivated_as_it_is_then_replaced():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held)
    error, log = deploy(org)
    assert error is None, error
    assert org.sent == [held.replace(ACTIVE, INACTIVE), FILE] and org.text == FILE and org.reads == 2
    assert "the file has Program Rebate Type, the org Edited in the org" in log and "The file replaces it" in log


def test_an_inactive_job_is_activated_without_a_deactivation():
    for text in (FILE, EDITED):
        org = FakeOrg(as_the_org_returns_it(text).replace(ACTIVE, INACTIVE))
        error, _ = deploy(org)
        assert error is None and org.sent == [FILE] and org.text == FILE, error


def test_a_job_on_the_org_is_left_alone_with_a_warning_by_default():
    edited, equal = as_the_org_returns_it(EDITED), as_the_org_returns_it(FILE)
    for held, named in ((edited, "Edited in the org"), (edited.replace(ACTIVE, INACTIVE), "the org Inactive"),
                        (equal.replace(ACTIVE, INACTIVE), "the org Inactive")):
        for off in (None, False, "false"):
            org = FakeOrg(held)
            error, log = deploy(org, replace=off)
            assert error is None and org.sent == [] and org.text == held, error
            assert len(org.others) == 1, "the mappings do not depend on the job"
            warning = log[log.index("WARNING"):]
            assert named in warning and " in all):" in warning and "It was left as it is" in warning
            assert "deactivates an Active one for a moment" in warning and "puts the org's own back" in warning
            assert "\ncci task run deploy_it --org <cci_alias> -o replace_when_different true\n" in warning
            assert "my-org" not in warning


def test_the_command_in_the_warning_runs():
    """Built as `cci task run` builds it, which gives the task no name. The reader fills in the org alias."""
    name = "deploy_post_manufacturing_rebates"
    org_config = ScratchOrgConfig({"username": USER}, "my-org")
    project_config = types.SimpleNamespace(project__package__api_version="68.0", tasks=CCI["tasks"])
    task = dpe.DeployDpeBundle(project_config, TaskConfig({"options": dict(CCI["tasks"][name]["options"])}), org_config)
    said = []
    task.logger = types.SimpleNamespace(info=lambda text: None, warning=said.append)
    with mock.patch.object(subprocess, "run", side_effect=FakeOrg(as_the_org_returns_it(EDITED)).run), \
            contextlib.chdir(REPO):
        task._run_task()
    assert f"cci task run {name} --org <cci_alias> -o replace_when_different true" in said[0].splitlines()
    assert name in CCI["tasks"] and "replace_when_different" in dpe.DeployDpeBundle.task_options


def test_no_command_is_printed_when_no_task_has_this_path():
    held = as_the_org_returns_it(EDITED)
    shipped = {"path": "unpackaged/post_manufacturing_rebates"}
    for others in ({"deploy_it": {"class_path": "tasks.rlm_dpe_definition.DeployDpeBundle", "options": shipped}},
                   {"deploy_it": {"class_path": "tasks.other.Other", "options": {"path": str(BUNDLE)}}},
                   {"deploy_it": {"class_path": "tasks.rlm_dpe_definition.DeployDpeBundle"}}):
        log = deploy(FakeOrg(held), replace=False, tasks=others)[1]
        assert "cci task run" not in log
        assert "run this task again with the same options and replace_when_different true" in log


def test_a_long_value_is_cut_in_the_log():
    held = FILE.replace("<label>Program Rebate Type</label>", f"<label>{'x' * 5000}</label>")
    [line] = dpe.definition_differences(FILE, held)
    assert "the file has Program Rebate Type, the org xxx" in line and "(5000 characters)" in line and len(line) < 300
    lines = dpe.definition_differences(f"<a><b>{'x' * 200}FILE{'y' * 99}</b></a>", f"<a><b>{'x' * 200}ORG!{'y' * 99}</b></a>")
    assert "xFILEy" in lines[0] and "xORG!y" in lines[0] and len(lines[0]) < 300, "the part that differs is shown"


def test_the_warning_names_the_first_differences_and_their_number():
    held = re.sub(r"<label>.*?</label>", "<label>x</label>", FILE)
    count = len(dpe.definition_differences(FILE, held))
    log = deploy(FakeOrg(held), replace=False)[1]
    assert count > 10 and f"({count} in all)" in log and log.count("\n  BatchCalcJobDefinition/") == 10


def test_a_build_leaves_a_job_on_the_org_alone():
    assert CCI["tasks"]["deploy_post_manufacturing_rebates"]["options"]["replace_when_different"] is False
    steps = [step for flow in CCI["flows"].values() for step in (flow.get("steps") or {}).values()
             if step.get("task") == "deploy_post_manufacturing_rebates"]
    assert len(steps) == 1 and "replace_when_different" not in (steps[0].get("options") or {})
    assert isinstance(deploy(FakeOrg(None), replace="maybe")[0], dpe.TaskOptionsError)


def test_one_failed_read_does_not_undo_a_good_deploy():
    for fault in ("refused", "empty", "broken", "garbled"):
        org = FakeOrg(as_the_org_returns_it(EDITED), {("read", 2): fault})
        error, log = deploy(org)
        assert error is None and org.text == FILE and len(org.sent) == 2 and org.reads == 3, (fault, error)
        assert "read back Active and equal to the file" in log


def test_a_failed_replacement_puts_the_orgs_job_back_whatever_was_read():
    held = as_the_org_returns_it(EDITED)
    back = [held.replace(ACTIVE, INACTIVE), held]
    for faults, first, sent in (
            ({("deploy", 1): "refused"}, "deactivate deploy failed: deploy refused", [back[0]]),
            ({("deploy", 2): "refused"}, "replace deploy failed: deploy refused", [back[0], FILE]),
            ({("deploy", 2): "broken"}, "sf is gone", [back[0], FILE]),
            ({("read", 2): "refused", ("read", 3): "refused"}, "retrieve refused", [back[0], FILE])):
        org = FakeOrg(held, faults)
        error, log = deploy(org)
        assert isinstance(error, dpe.CommandException) and str(error).startswith(("Retrieving", "sf is", JOB)), error
        assert first in str(error) and BACK in str(error), error
        assert (MAY_CHANGE in str(error)) == (("read", 2) not in faults), error
        assert org.text == held and org.sent == sent + back and "it may be Inactive" in log


def test_a_body_that_reads_back_wrong_is_undone():
    held = as_the_org_returns_it(EDITED)
    org = FakeOrg(held, after=spoil)
    error, _ = deploy(org)
    assert "reads back different" in str(error) and "the org Something else" in str(error) and BACK in str(error), error
    assert org.text == held and MAY_CHANGE not in str(error)


def test_a_deploy_that_lands_late_is_undone_too():
    held = as_the_org_returns_it(EDITED)
    for kind in ("queued", "unfinished", "cut"):
        for n in (1, 2):
            org = FakeOrg(held, {("deploy", n): kind})
            error, log = deploy(org)
            org.settle()
            assert org.text == held and BACK in f"{error}{log}" and MAY_CHANGE in f"{error}{log}", (kind, n, error)


def test_what_could_not_be_put_back_is_said():
    held = as_the_org_returns_it(EDITED)
    error, _ = deploy(FakeOrg(held, {("deploy", 2): "refused", ("deploy", 4): "refused"}))
    assert f"{JOB} is now Inactive. Nothing that uses it will run" in str(error), error
    assert "Putting it back" in str(error) and "restore deploy failed" in str(error)
    both = {("deploy", 3): "refused", ("deploy", 4): "refused"}
    error, _ = deploy(FakeOrg(held, both, after=spoil))
    assert "is now Active, with other content than the file and than before this run" in str(error), error
    error, _ = deploy(FakeOrg(held, {**both, ("read", 2): "refused", ("read", 3): "refused"}))
    assert "is now Active, equal to the file" in str(error), error


def test_a_new_body_is_not_taken_for_the_old_one():
    # The org's copy lacks an element that the file has, which the comparison from its side would ignore.
    held = re.sub(r"\s*<decimalPlaces>.*?</decimalPlaces>", "", FILE)
    assert held != FILE and dpe.definition_differences(held, FILE) == []
    error, _ = deploy(FakeOrg(held, {("read", 2): "refused", ("read", 3): "refused", ("deploy", 3): "refused",
                                     ("deploy", 4): "refused"}))
    assert BACK not in str(error) and "is now Active, equal to the file" in str(error), error


def test_another_writeback_user_is_still_the_orgs_job():
    def stamp(org):
        org.text = org.text.replace("005000000000001AAA", "005000000000002AAA")

    org = FakeOrg(as_the_org_returns_it(EDITED), {("deploy", 2): "refused"}, after=stamp)
    error, _ = deploy(org)
    assert "005000000000002AAA" in org.text and BACK in str(error), error


def test_an_interrupt_puts_the_orgs_job_back_and_is_raised():
    held = as_the_org_returns_it(EDITED)
    for step in (("deploy", 1), ("deploy", 2), ("read", 2)):
        org = FakeOrg(held, {step: "interrupted"})
        error, log = deploy(org)
        assert isinstance(error, KeyboardInterrupt) and org.text == held and BACK in log, (step, log)


def test_a_job_that_was_not_active_fails_with_its_end_state():
    inactive = as_the_org_returns_it(EDITED).replace(ACTIVE, INACTIVE)
    for held, state in ((None, "missing"), (inactive, "Inactive")):
        org = FakeOrg(held, {("deploy", 1): "refused"})
        error, _ = deploy(org)
        assert "deploy refused" in str(error) and f"is now {state}" in str(error) and len(org.sent) == 1, error
        org = FakeOrg(held, after=spoil)
        error, _ = deploy(org)
        assert "reads back different" in str(error) and "is now Active, with other content than the file." in str(error), error
        assert "than before" not in str(error) and "Without replace_when_different true, another run" in str(error), error
        assert len(org.sent) == 1, "there is nothing to put back"


def test_the_message_is_true_after_every_fault():
    """Each fault at each step of a run, alone and in pairs, for each job the org can hold."""
    edited = SMALL.replace("Program Rebate Type", "Edited in the org").replace(
        "</writebacks>", "<writebackUser>005000000000001AAA</writebackUser></writebacks>")
    folder = tempfile.TemporaryDirectory()
    path = Path(folder.name) / JOB_FILE.relative_to(BUNDLE)
    path.parent.mkdir()
    path.write_text(SMALL, encoding="utf-8")
    runs = 0
    faults = [(("deploy", n), kind) for n in range(1, 5)
              for kind in ("refused", "broken", "queued", "unfinished", "interrupted", "cut")]
    faults += [(("read", n), kind) for n in range(1, 5)
               for kind in ("refused", "empty", "garbled", "broken", "interrupted")]
    for held in (edited, edited.replace(ACTIVE, INACTIVE), None):
        for one, other in itertools.combinations_with_replacement(faults, 2):
            for after in (None, spoil):
                org = FakeOrg(held, dict([one, other]), after=after)
                error, log = deploy(org, folder.name)
                runs += 1
                said, case = f"{log}\n{error}", (held and held[-40:], one, other, bool(after), str(error), log)
                if error is None:
                    assert org.text == SMALL and not org.pending, case
                    continue
                if not org.sent:
                    assert org.text == held, case
                    continue
                if org.pending:
                    assert MAY_CHANGE in said or isinstance(error, KeyboardInterrupt) and (
                        "may be Inactive" in log or held != edited), case
                assert (BACK in said) <= (org.text == held == edited), case
                assert ("is now missing" in said) <= (org.text is None), case
                assert ("is now Inactive" in said) <= (org.text is not None and INACTIVE in org.text), case
                assert ("is now Active" in said) <= (org.text is not None and ACTIVE in org.text), case
                assert ("is now Active, equal to the file" in said) <= (org.text == SMALL), case
                assert any(end in said for end in (BACK, "is now ", "may be Inactive")) or held != edited, case
                if held == edited and one == other:
                    org.settle()
                    # Only Ctrl-C while the org's own copy is being put back leaves it Inactive, and the log says so.
                    assert ACTIVE in org.text or "is now Inactive" in said or (
                        isinstance(error, KeyboardInterrupt) and "may be Inactive" in log), case
    assert runs == 5940
    folder.cleanup()


def test_every_sf_call_targets_the_username():
    org = FakeOrg(as_the_org_returns_it(EDITED))
    assert deploy(org)[0] is None
    created = FakeOrg(None)
    assert deploy(created)[0] is None
    argvs = org.argvs + created.argvs
    assert {argv[1] for argv in argvs} == {"project", "data"} and len(argvs) > 8
    assert all(argv[argv.index("--target-org") + 1] == USER and "TOKEN" not in " ".join(argv) for argv in argvs)


def test_an_unread_job_stops_the_run_before_any_deploy():
    edited = as_the_org_returns_it(EDITED)
    for held in (edited, edited.replace(ACTIVE, INACTIVE)):
        for fault, said in (("refused", "retrieve refused"), ("broken", "sf is gone"),
                            ("empty", "is on the org, but the retrieve returned no file"),
                            ("garbled", f"the org's copy of {JOB} is not valid XML")):
            org = FakeOrg(held, {("read", 1): fault})
            error, log = deploy(org, replace=fault != "garbled")
            assert said in str(error) and "Nothing was deployed" in str(error) and "creating" not in log, error
            assert org.sent == org.others == [] and org.text == held
        for statuses in ("", ACTIVE + ACTIVE):
            org = FakeOrg(re.sub(r"<status>\w+</status>", statuses, held))
            error, _ = deploy(org)
            assert "expected one <status>" in str(error) and "Nothing was deployed" in str(error), error
            assert org.others == org.sent == []
    unread = f"no file for {JOB}, and the answer to the query for it could not be read"
    for answer, said in (("fails", "query refused"), ("not json", unread), ("{}", unread), ("null", unread),
                         ('{"result": null}', unread), ('{"result": {}}', unread), ('{"result": []}', unread),
                         ('{"result": {"records": null}}', unread), ('{"result": {"records": {}}}', unread)):
        org = FakeOrg(None, query=answer)
        error, log = deploy(org, replace=False)
        assert "creating" not in log and org.others == org.sent == [], (answer, error)
        assert isinstance(error, dpe.CommandException) and "Nothing was deployed" in str(error), error
        assert said in str(error), error
        assert org.sent == org.others == []


def test_a_failed_mapping_deploy_leaves_the_job_alone():
    org = FakeOrg(as_the_org_returns_it(EDITED))
    real = org.run
    org.run = lambda argv, **kw: (subprocess.CompletedProcess(argv, 1, '{"message": "no"}', "")
                                  if argv[1:3] == ["project", "deploy"] else real(argv, **kw))
    error, _ = deploy(org)
    assert "the other components' deploy failed" in str(error) and org.sent == []
    assert f"{JOB} was not touched" in str(error) and MAY_CHANGE in str(error)
    assert org.text == as_the_org_returns_it(EDITED)


def test_what_counts_as_a_difference():
    same = lambda org: dpe.definition_differences(FILE, org)
    held = as_the_org_returns_it(FILE)
    assert same(FILE) == [] and same(held) == [], same(held)
    assert same(held.replace(ACTIVE, INACTIVE)) == [
        "BatchCalcJobDefinition/status: the file has Active, the org Inactive"]
    assert same(as_the_org_returns_it(EDITED)) == [
        "BatchCalcJobDefinition/datasources/label: the file has Program Rebate Type, the org Edited in the org"]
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
    assert differ("<a><b>x</b></a>", "<a><b>x</b><b>x</b></a>") and differ("<a><b>x</b><b>x</b></a>", "<a><b>x</b></a>")
    # A default that the org does not return: only `false`, and only where the element is missing.
    assert differ("<a><b>x</b><c>False</c></a>", "<a><b>x</b></a>") == []
    assert differ("<a><c>false</c></a>", "<a><c>true</c></a>") and differ("<a><c>0</c></a>", "<a/>")
    assert differ("<a><c>true</c></a>", "<a/>") and differ("<a><c>false</c><c>x</c></a>", "<a><c>x</c></a>")
    # A name counts only at the place where the file has it.
    key = held.replace("<joinKeys>", "<joinKeys><isPrimaryKey>false</isPrimaryKey>")
    assert "<isPrimaryKey>" in FILE and key != held and same(key) == []
    # An item may match more than one of the org's: the pairs are found whatever the order.
    items = ["<b><x>1</x></b>", "<b><x>1</x><y>2</y></b>", "<b><x>1</x><z>3</z></b>"]
    for mine, theirs in itertools.product(itertools.permutations(items), repeat=2):
        assert differ(f"<a>{''.join(mine)}</a>", f"<a>{''.join(theirs)}</a>") == []
    assert differ(f"<a>{''.join(items)}</a>", f"<a>{items[0]}{items[1] * 2}</a>")
    for flag in ("hasLookUpMultipleValues", "shouldMngRowLockForGroupedRec"):
        assert f"<{flag}>false<" in FILE and same(held.replace(f"<{flag}>false<", f"<{flag}>true<")), flag
    node = re.search(r"    <filters>.*?</filters>\n", FILE, re.S).group(0)
    extra = node.replace("<name>", "<name>Added")
    for changed in (held.replace(node.strip(), node.strip() + extra), held.replace(node.strip(), node.strip() * 2),
                    held.replace(node.strip(), "")):
        assert changed != held and same(changed), "a node added, doubled or removed in the org"
    swapped = FILE.replace("<sourceName>FilterRebatePrograms</sourceName>", "<sourceName>X</sourceName>", 1)
    assert same(swapped)
    one, two = "<a><b><c>1</c><d>2</d></b><b><c>3</c><d>4</d></b></a>", "<a><b><c>1</c><d>4</d></b><b><c>3</c><d>2</d></b></a>"
    assert differ(one, two), "the same values, grouped in another way"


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
    assert any("Read back 1 Account, 1 RebateProgram, 24 RebateProgramPayoutPeriod, 1 RebateProgramMember, "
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
    for name in OBJECTS:
        with tempfile.TemporaryDirectory() as tmp:
            error, org, _ = run_load(plan=changed_plan(tmp, name, None))
            assert isinstance(error, load_base.CommandException) and f"no {name}.csv" in str(error) and org.loads == 0, error


def test_a_csv_without_rows_is_refused_before_the_load():
    for name in OBJECTS:
        with tempfile.TemporaryDirectory() as tmp:
            plan = changed_plan(tmp, name, lambda row: row)
            (plan / f"{name}.csv").write_text(",".join(rows(name)[0]) + "\n", encoding="utf-8")
            error, org, _ = run_load(plan=plan)
            assert re.search(f"{name}.csv (has no rows|has a row|names no)", str(error)) and "Nothing was loaded" in str(error), error
            assert org.loads == 0


def test_the_columns_that_are_not_compared_are_blank_and_named():
    task = load.LoadRebatesData
    uncompared = {f"{name}.{column}" for name in OBJECTS for column in rows(name)[0] if "$$" not in column
                  and column not in task._sent_columns(str(PLAN), name, list(rows(name)[0]))}
    assert uncompared == set(task.NOT_COMPARED), uncompared
    filled = [f"{name}.{column}" for name in OBJECTS for row in rows(name) for column in row
              if f"{name}.{column}" in task.NOT_COMPARED and row[column]]
    assert not filled, f"{filled} now hold a value that the read-back does not compare: extend it (tasks/rlm_rebates_load.py)"
    logs = run_load()[2]
    [line] = [line for line in logs if "Read back" in line]
    assert "Not compared, and blank in the files: " + ", ".join(task.NOT_COMPARED) in line and line == line.strip(), line
    assert not any("NOT compared" in line for line in logs)
    for text in (CCI["tasks"]["insert_mfg_rebates_data"]["description"], (PLAN / "README.md").read_text(),
                 (BUNDLE / "README.md").read_text()):
        assert "unit of measure" in text or all(f"`{column}`" in text for column in task.NOT_COMPARED)


def test_an_uncompared_column_that_holds_a_value_is_warned_about():
    for column in load.LoadRebatesData.NOT_COMPARED:
        name, _, field = column.partition(".")
        with tempfile.TemporaryDirectory() as tmp:
            first = rows(name)[0]
            plan = changed_plan(tmp, name, lambda row: {**row, field: "Something"} if row == first else row)
            error, _, logs = run_load(plan=plan)
            failed, _, logged = run_load(spoil=lambda org: org["ProgramRebateType"].clear(), plan=plan)
        assert failed and any("NOT compared" in line and column in line for line in logged), "also beside a difference"
        assert error is None, error
        [warning] = [line for line in logs if "NOT compared" in line]
        [line] = [line for line in logs if "Read back" in line]
        assert column in warning and column not in line and "apart from the columns named in the warning" in line
        others = [other for other in load.LoadRebatesData.NOT_COMPARED if other != column]
        assert all(other in line and other not in warning for other in others), (warning, line)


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
    assert CCI["tasks"]["deploy_post_manufacturing_rebates"]["options"] ["path"] == str(BUNDLE.relative_to(REPO))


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
