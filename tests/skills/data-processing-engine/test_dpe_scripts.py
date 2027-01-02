#!/usr/bin/env python3
"""Offline tests for the data-processing-engine skill's scripts. The sf CLI is faked; no org is touched.

    python tests/skills/data-processing-engine/test_dpe_scripts.py
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILL = REPO_ROOT / "skills" / "data-processing-engine"
sys.path[:0] = [str(SKILL / "scripts"), str(SKILL / "scripts" / "_shared")]
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

import deploy_dpe  # noqa: E402
import describe_dpe  # noqa: E402
import list_dpe  # noqa: E402
import run_dpe  # noqa: E402
import sf_rest  # noqa: E402
from dpe import _client  # noqa: E402
from dpe._client import DpeError  # noqa: E402

harness = Harness("dpe")
check = harness.check

XML = """<?xml version="1.0" encoding="UTF-8"?>
<BatchCalcJobDefinition xmlns="http://soap.sforce.com/2006/04/metadata">
  <aggregates><fields><aggregateFunction>Sum</aggregateFunction><alias>Total</alias>
    <sourceFieldName>Amount</sourceFieldName></fields><groupBy>AccountId</groupBy>
    <name>Agg</name><sourceName>Src</sourceName></aggregates>
  <atomicWritebacks><name>Both</name><writebackObjectRelationships>
    <childWritebackObjectField>P</childWritebackObjectField><childWritebackObjectName>W2</childWritebackObjectName>
    <parentWritebackObjectField>Id</parentWritebackObjectField><parentWritebackObjectName>W1</parentWritebackObjectName>
  </writebackObjectRelationships></atomicWritebacks>
  <customNodes><extensionName>Ext</extensionName><extensionNamespace>ns</extensionNamespace><name>C</name><sources>J</sources></customNodes>
  <datasources><name>Src</name><sourceName>Contact</sourceName><type>StandardObject</type></datasources>
  <filters><criteria><operator>Equals</operator><sequence>1</sequence><sourceFieldName>A</sourceFieldName><value>x</value></criteria>
    <filterCondition>1</filterCondition><name>F</name><sourceName>Src</sourceName></filters>
  <forecasts><dateFieldName>D</dateFieldName><forecastPeriodCount>4</forecastPeriodCount><name>Fc</name><sourceName>Src</sourceName></forecasts>
  <hierarchyPaths><hierarchyFieldName>H</hierarchyFieldName><name>Hp</name><parentFieldName>Up</parentFieldName>
    <selfFieldName>Id</selfFieldName><sourceName>Src</sourceName></hierarchyPaths>
  <joins><joinKeys><primarySourceFieldName>AccountId</primarySourceFieldName><secondarySourceFieldName>Id</secondarySourceFieldName></joinKeys>
    <name>J</name><primarySourceName>Agg</primarySourceName><secondarySourceName>Src</secondarySourceName><type>LeftOuter</type></joins>
  <processType>ContextService</processType><status>Active</status>
  <transforms><expressionFields><alias>T</alias><expression>BLANKVALUE({Total}, 0)</expression></expressionFields>
    <name>Tr</name><sourceName>J</sourceName><transformationType>Expression</transformationType></transforms>
  <writebacks><jsonStructureType>Simple</jsonStructureType><name>W1</name><sourceName>Tr</sourceName><storageType>JSON</storageType></writebacks>
</BatchCalcJobDefinition>"""


def raises(fn, *args, **kwargs):
    """The message of the DpeError that ``fn`` raises, or None."""
    try:
        fn(*args, **kwargs)
    except DpeError as exc:
        return str(exc)
    return None


def run_main(module, *argv):
    """``(exit code, stdout, stderr)`` of one command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = module.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def sf_answers(rc, out="", err=""):
    return mock.patch.object(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(["sf"], rc, out, err))


def test_names_are_checked():
    check("an API name passes", _client.check_name("Create_Usage_Summary_v4") == "Create_Usage_Summary_v4")
    for bad in ("x'; DROP", "a b", "", "../x", "1abc", "abc\n"):
        check(f"rejects {bad!r}", raises(_client.check_name, bad) is not None)
    check("a job id is checked before it goes into SOQL", raises(_client.poll_batch_job, "x' OR '1'='1", "o") is not None)


def test_summary_covers_every_node_kind():
    s = _client.summarize_definition(XML)
    nodes = {n["name"]: n for n in s["nodes"]}
    check("status and process type", (s["status"], s["processType"]) == ("Active", "ContextService"))
    check("every kind is listed", sorted(n["kind"] for n in s["nodes"]) == sorted(
        ["aggregate", "compositeWriteback", "customNode", "datasource", "filter", "forecast", "hierarchyPath", "join",
         "transform", "writeback"]))
    check("a join shows its type and keys", nodes["J"]["detail"] == "LeftOuter on AccountId=Id" and nodes["J"]["sources"] == ["Agg", "Src"])
    check("a composite shows parent and child", nodes["Both"]["detail"] == "W1.Id -> W2.P" and nodes["Both"]["sources"] == ["W1", "W2"])
    check("a transform shows its formula", "T = BLANKVALUE({Total}, 0)" in nodes["Tr"]["detail"])
    check("an aggregate shows group and function", nodes["Agg"]["detail"] == "group by AccountId; Sum(Amount)->Total")
    check("a filter shows its rows", nodes["F"]["detail"] == "1; 1: A Equals x")
    check("the text form shows the wiring", "[join] J <- Agg, Src" in describe_dpe.describe(XML))
    check("the org's spelling of JSON storage is no difference",
          _client.summarize_definition(XML.replace(">JSON<", ">Json<"))["nodes"] == s["nodes"])
    check("another document is refused", raises(_client.summarize_definition, "<x/>") is not None)


def test_differences():
    text = (SKILL / "assets" / "sample-quote" / "Sample_Context_Aggregate.batchCalcJobDefinition").read_text(encoding="utf-8")
    diff = _client.differences
    check("the same file does not differ", diff(text, text) == [])
    check("the org's spelling of JSON storage does not differ", diff(text.replace(">Json<", ">JSON<"), text) == [])
    added = text.replace("<definitionRunMode>", "<isTemplate>false</isTemplate><definitionRunMode>")
    check("a default that the org adds does not differ", diff(text, added) == [])
    field = re.search(r"<targetFieldName>(\w+)</targetFieldName>", text).group(0)
    changed = text.replace(field, "<targetFieldName>Other</targetFieldName>", 1)
    check("a changed writeback field names its node", len(diff(text, changed)) == 1)
    check("a changed run mode is named", diff(text, text.replace(">OnDemand<", ">Batch<")) == ["definitionRunMode"])
    node = re.search(r"<filters>.*?</filters>", text, re.S).group(0)
    check("a node that only the org has is named", len(diff(text.replace(node, ""), text)) == 1)


def test_shipped_definitions_are_readable():
    files = sorted(SKILL.rglob("*.batchCalcJobDefinition"))
    check("the skill ships definitions", len(files) >= 3)
    for path in files:
        nodes = _client.summarize_definition(path.read_text(encoding="utf-8"))["nodes"]
        names = {n["name"] for n in nodes}
        check(f"{path.name}: every source is a node of the file", all(set(n["sources"]) <= names for n in nodes))
        check(f"{path.name}: no Inner join, which would drop a parent without children",
              not any(n["detail"].startswith("Inner") for n in nodes if n["kind"] == "join"))


def test_list():
    rows = {"records": [{"Name": "A", "IsTemplate": True}, {"Name": "B", "IsTemplate": False, "IsActive": True}], "done": True}
    with sf_answers(0, json.dumps(rows)):
        code, out, _ = run_main(list_dpe, "--target-org", "o")
        check("templates are left out, and the org is named", code == 0 and "1 definition(s) in o" in out and "\nA " not in out)
        check("--all shows templates", len(list_dpe.list_definitions("o", True)) == 2)


def test_exit_codes():
    with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError("sf")):
        check("no sf CLI gives 2", run_main(list_dpe, "--target-org", "o")[0] == 2)
    with sf_answers(1, "", "No authorization information found for o."):
        check("no sign-in gives 2", run_main(list_dpe, "--target-org", "o")[0] == 2)
    with sf_answers(1, '[{"errorCode":"INVALID_FIELD","message":"no"}]'):
        check("a refused query gives 1", run_main(list_dpe, "--target-org", "o")[0] == 1)
    check("two orgs give 2", run_main(list_dpe, "--target-org", "a", "--target-org", "b")[0] == 2)


def test_describe_command():
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "x.batchCalcJobDefinition"
        bad.write_text("<a><b></a>", encoding="utf-8")
        code, _, err = run_main(describe_dpe, "--file", str(bad))
        check("malformed XML is an error, not a traceback", code == 1 and "ERROR" in err)
    check("a file and an org together are refused", run_main(describe_dpe, "--file", "x", "--target-org", "o", "--name", "N")[0] == 2)
    with mock.patch.object(describe_dpe, "live_state", lambda *a: None):
        code, _, err = run_main(describe_dpe, "--target-org", "o", "--name", "Nope")
        check("a missing definition gives 1 and its name", code == 1 and "Nope" in err)


def test_run():
    with mock.patch.object(run_dpe, "rest") as rest:
        code, out, _ = run_main(run_dpe, "--target-org", "o", "--name", "D", "--input", "k=a=b")
        check("without --confirm nothing is sent", code == 0 and not rest.called and '"k": "a=b"' in out)
    check("an input without = is refused", run_main(run_dpe, "--target-org", "o", "--name", "D", "--input", "k")[0] == 2)
    accepted = [{"isSuccess": True, "outputValues": {"batchJobId": "0lM000000000001AAA"}}]
    for status, want in (("Completed", 0), ("CompletedWithFailures", 1), ("Failed", 1)):
        with mock.patch.object(run_dpe, "rest", lambda *a: accepted), \
                mock.patch.object(run_dpe, "poll_batch_job", lambda *a, **k: {"Status": status}), \
                mock.patch.object(run_dpe, "failed_parts", lambda *a: [] if want == 0 else [{"Id": "p", "Status": "Failed"}]):
            check(f"{status} exits {want}", run_main(run_dpe, "--target-org", "o", "--name", "D", "--confirm")[0] == want)
    for label, reply in (("a refused run", [{"isSuccess": False, "errors": ["no"]}]),
                         ("an answer without a job id", [{"isSuccess": True, "outputValues": {}}])):
        with mock.patch.object(run_dpe, "rest", lambda *a: reply):
            check(f"{label} raises", raises(run_dpe.start, "D", {}, "o") is not None)
    with sf_answers(1, '[{"errorCode":"MISSING_RECORD","message":"Invalid Action Name: D"}]'):
        code, _, err = run_main(run_dpe, "--target-org", "o", "--name", "D", "--confirm")
        check("an inactive definition gives 1 and the hint", code == 1 and "Only an active definition" in err)


def test_poll():
    answers = iter([[{"Status": "InProgress"}], [{"Status": "Completed"}]])
    with mock.patch.object(_client, "soql", lambda *a: next(answers)):
        job = _client.poll_batch_job("0lM000000000001AAA", "o", sleep=lambda s: None)
    check("polling stops at a terminal status", job["Status"] == "Completed")
    clock = iter(range(0, 1000, 100))
    with mock.patch.object(_client, "soql", lambda *a: [{"Status": "Queued"}]):
        message = raises(_client.poll_batch_job, "0lM000000000001AAA", "o", timeout_s=250, sleep=lambda s: None, now=lambda: next(clock))
    check("polling gives up with the last status", "Queued" in (message or ""))


def test_status_and_file_names():
    check("status is switched", "<status>Inactive</status>" in deploy_dpe.set_status(XML, False))
    bare = XML.replace("<status>Active</status>", "")
    check("a missing status is added", deploy_dpe.set_status(bare, True).count("<status>Active</status>") == 1)
    for name in ("My_Def.batchCalcJobDefinition", "My_Def.batchCalcJobDefinition-meta.xml"):
        check(f"{name} is accepted", deploy_dpe.name_from_file(Path(name)) == "My_Def")
    check("another suffix is refused", raises(deploy_dpe.name_from_file, Path("My_Def.xml")) is not None)


class Org:
    """An org with at most one definition. ``fail`` holds the numbers of the deploys that it refuses."""

    def __init__(self, live, fail=(), stored=None, error=DpeError):
        self.live, self.fail, self.stored, self.error, self.deployed = live, fail, stored, error, []

    def deploy(self, name, xml, org):
        active = "<status>Active</status>" in xml
        self.deployed.append("Active" if active else "Inactive")
        if len(self.deployed) in self.fail:
            raise self.error(f"deploy {len(self.deployed)} refused")
        self.live = active

    def run(self, **kwargs):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(deploy_dpe, "live_state", lambda *a: self.live), \
                mock.patch.object(deploy_dpe, "retrieve", lambda *a: self.stored or XML), \
                mock.patch.object(deploy_dpe, "deploy_xml", self.deploy):
            try:
                return deploy_dpe.deploy_cycle("D", XML, "o", root=Path(tmp), **kwargs)
            except DpeError as exc:
                return f"ERROR {exc}"
            finally:
                self.backups = len(list((Path(tmp) / deploy_dpe.BACKUPS).glob("D-*"))) if (Path(tmp) / deploy_dpe.BACKUPS).exists() else 0


def test_deploy_cycle():
    org = Org(live=True)
    out = org.run()
    check("an active one is deactivated, then the new one goes in active", org.deployed == ["Inactive", "Active"] and "was active" in out)
    check("the org's version is saved", org.backups == 1)
    org = Org(live=None)
    org.run()
    check("a new one is a single deploy without a backup", org.deployed == ["Active"] and org.backups == 0)
    org = Org(live=False, stored=XML.replace("<status>Active<", "<status>Inactive<"))
    org.run()
    check("an inactive one is not deactivated, but is saved", org.deployed == ["Active"] and org.backups == 1)
    org = Org(live=False)
    org.run()
    check("one listed as inactive whose metadata says Active is deactivated first", org.deployed == ["Inactive", "Active"])
    org = Org(live=True)
    org.run(active=False)
    check("--keep-inactive leaves it inactive", org.deployed == ["Inactive", "Inactive"] and org.live is False)


def test_deploy_failures():
    org = Org(live=True, fail=(2,))
    out = org.run()
    check("a refused file: the cause, and the old one is active again",
          "deploy 2 refused" in out and "restored and is active" in out and org.live is True)
    org = Org(live=True, fail=(1,))
    out = org.run()
    check("a refused deactivation: the cause, and nothing to restore",
          "deploy 1 refused" in out and "as active, as before" in out and org.deployed == ["Inactive"])
    org = Org(live=False, fail=(1,))
    out = org.run()
    check("a refused deactivation of one listed as inactive is no failed restore",
          "as inactive, as before" in out and "RESTORE FAILED" not in out and org.deployed == ["Inactive"])
    for error in (OSError, KeyboardInterrupt):
        org = Org(live=True, fail=(2,), error=error)
        out = org.run()
        check(f"{error.__name__} during the deploy also restores", "restored and is active" in out and org.live is True)
    org = Org(live=True, fail=(2, 3))
    out = org.run()
    check("a failed restore keeps the first cause and names the copy",
          "deploy 2 refused" in out and "deploy 3 refused" in out and "IS NOT ACTIVE" in out and deploy_dpe.BACKUPS in out)
    org = Org(live=True, fail=(2, 3), error=KeyboardInterrupt)
    out = org.run()
    check("a second Ctrl-C, during the restore, says so too", "RESTORE FAILED" in out and deploy_dpe.BACKUPS in out, repr(out))
    for error in (DpeError, KeyboardInterrupt):
        org = Org(live=True, fail=(2,), error=error)
        real = org.deploy

        def late(name, xml, target):  # the restore is stored, but its answer does not come
            real(name, xml, target)
            if len(org.deployed) == 3:
                raise error("timed out")
        org.deploy = late
        out = org.run()
        check(f"a restore that went through all the same, {error.__name__}, is not called failed",
              "is active in the org" in out and "NOT ACTIVE" not in out and "timed out." in out, repr(out))
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "live_state", side_effect=DpeError("no answer")):
        out = deploy_dpe.restore("D", XML, Path(tmp), "o", listed=True, deactivated=True)
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "live_state", side_effect=[DpeError("reset"), False]):
        text = deploy_dpe.restore("D", XML, Path(tmp), "o", listed=True, deactivated=True)
    check("without a deploy there is no word of one that may finish", "NOT ACTIVE" in text and "still finish" not in text, text)
    check("a state that cannot be read is not called inactive", "could not be read" in out and "NOT ACTIVE" not in out, out)
    org = Org(live=None, fail=(1,))
    check("a refused new definition has nothing to restore", "nothing to restore" in org.run())
    org = Org(live=None, stored=XML.replace("LeftOuter", "Inner"))
    out = org.run()
    check("a stored node that differs is an error that names it", out.startswith("ERROR") and "these parts differ from the file: J" in out)


def test_failed_read_back():
    states = iter([None])

    def live(*a):
        for state in states:
            return state
        raise DpeError("no answer", returncode=1)

    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "live_state", live), \
            mock.patch.object(deploy_dpe, "deploy_xml"):
        try:
            deploy_dpe.deploy_cycle("D", XML, "o", root=Path(tmp))
            exc = None
        except DpeError as caught:
            exc = caught
    check("a failed read-back says that the deploy went through, and exits 1, not 2",
          exc is not None and "was deployed, but it could not be read back" in str(exc) and _client.exit_code(exc) == 1)


def test_deploy_command():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "live_state", lambda *a: True), \
            mock.patch.object(deploy_dpe, "deploy_xml") as deploy, mock.patch.dict("os.environ", {"RLM_OUTPUT_ROOT": tmp}):
        path = Path(tmp) / "D.batchCalcJobDefinition"
        path.write_text(XML, encoding="utf-8")
        code, out, _ = run_main(deploy_dpe, "--target-org", "o", "--file", str(path), "--dry-run")
        check("--dry-run writes nothing and shows the steps", code == 0 and not deploy.called and "deactivate" in out)
        with mock.patch.object(deploy_dpe, "live_state", lambda *a: False), \
                mock.patch.object(deploy_dpe, "retrieve", lambda *a: XML):
            _, out, _ = run_main(deploy_dpe, "--target-org", "o", "--file", str(path), "--dry-run")
        check("--dry-run shows the deactivation of one that only its metadata calls active", "deactivate" in out)
        check("a missing file gives 2", run_main(deploy_dpe, "--target-org", "o", "--file", str(path) + "x")[0] == 2)


def test_deploy_package():
    seen = {}

    def fake(args, **kwargs):
        folder = Path(args[args.index("--metadata-dir") + 1])
        seen["files"] = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
        seen["folder"] = folder
        seen["org"] = args[args.index("--target-org") + 1] if "--target-org" in args else None

    with mock.patch.object(deploy_dpe, "run_sf", fake):
        deploy_dpe.deploy_xml("D", XML, "o")
    check("the package holds the definition and package.xml",
          seen["files"] == ["batchCalcJobDefinitions/D.batchCalcJobDefinition", "package.xml"])
    check("the temporary folder is removed", not seen["folder"].exists())
    check("the deploy names its org", seen["org"] == "o")


def test_what_a_deploy_must_not_pass_over():
    def states(*values):
        rest = list(values)
        return lambda *a: rest.pop(0) if len(rest) > 1 else rest[0]

    def cycle(live, stored):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(deploy_dpe, "live_state", live), mock.patch.object(deploy_dpe, "retrieve", stored), \
                mock.patch.object(deploy_dpe, "deploy_xml") as deploy:
            return raises(deploy_dpe.deploy_cycle, "D", XML, "o", root=Path(tmp)) or "", deploy.call_count

    text, deploys = cycle(states(None, False), states(XML))
    check("one that reads back inactive is an error", "IsActive does not read back as True" in text and deploys == 1)
    text, deploys = cycle(states(True), states(None))
    check("one that cannot be saved first is not overwritten", "nothing was changed" in text and not deploys)
    text, _ = cycle(states(None, True), states(None))
    check("one that cannot be compared afterwards is an error", "could not be retrieved to compare" in text)
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "deploy_xml"), \
            mock.patch.object(deploy_dpe, "live_state", lambda *a: False):
        text = deploy_dpe.restore("D", XML, Path(tmp), "o", listed=True, deactivated=True)
    check("one that may still finish in the org says so", "can still finish: check again with list_dpe.py" in text, text)
    check("a restore that reads back inactive is not called restored", "RESTORE FAILED" in text and "was restored" not in text)
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deploy_dpe, "live_state", lambda *a: None), \
            mock.patch.object(deploy_dpe, "deploy_xml", side_effect=DpeError("refused", returncode=1)), \
            mock.patch.dict("os.environ", {"RLM_OUTPUT_ROOT": tmp}):
        path = Path(tmp) / "D.batchCalcJobDefinition"
        path.write_text(XML, encoding="utf-8")
        code, _, err = run_main(deploy_dpe, "--target-org", "o", "--file", str(path))
    check("a deploy that failed exits 1", code == 1 and "refused" in err, repr((code, err)))


def test_every_command_needs_one_org():
    for module, argv in ((list_dpe, ()), (describe_dpe, ("--name", "D")), (deploy_dpe, ("--file", "D.batchCalcJobDefinition")),
                         (run_dpe, ("--name", "D"))):
        for label, org in (("no org", ()), ("a blank org", ("--target-org", " ")),
                           ("two orgs", ("--target-org", "a", "--target-org", "b"))):
            code, _, err = run_main(module, *argv, *org)
            check(f"{module.__name__}: {label} is refused", code == 2 and "--target-org" in err, repr((code, err[-200:])))


def test_failure_summary():
    env = {"result": {"details": {"componentFailures": [{"fullName": "A", "problem": "bad element"}]}}}
    check("names the component and the cause", _client.failure_summary(env) == "A: bad element")
    env["result"]["details"]["componentFailures"] = {"fullName": "B", "problem": "p"}
    check("a single failure object is accepted", _client.failure_summary(env) == "B: p")
    check("empty without deploy detail", _client.failure_summary({"message": "x"}) == "")
    with sf_answers(1, json.dumps(env)):
        check("a refused deploy raises with the cause", "B: p" in (raises(_client.run_sf, ["project", "deploy", "start"]) or ""))
    check("the shared REST helper is the skill's copy", "_shared" in sf_rest.__file__)


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
