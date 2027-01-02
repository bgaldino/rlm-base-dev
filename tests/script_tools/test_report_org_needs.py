#!/usr/bin/env python
"""Offline tests for scripts/report_org_needs.py.

They run the real script on this repository's skills and registry. `check` meets a stand-in `sf`,
which answers each query from a small file and writes down what it was asked; no org is reached.
The build steps are checked on a made-up cumulusci.yml, and once on the real one (PyYAML).

Run: python tests/script_tools/test_report_org_needs.py
"""
import io
import json
import os
import re
import shutil
import stat
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "scripts"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

import report_org_needs as tool  # noqa: E402
from _harness import Harness  # noqa: E402

gen = tool.gen
SKILLS, NEEDS = tool.load(REPO)
ORG = "some-alias"
FAKE_SF = '''#!{python} -IS
import json, re, sys
plan = json.load(open({plan!r}))
argv = sys.argv[1:]
with open({log!r}, "a") as log:
    log.write(json.dumps(argv) + "\\n")
query = argv[argv.index("--query") + 1]
for text, (stdout, stderr, code) in plan.get("raw", {{}}).items():
    if text in query:
        print(stdout)
        print(stderr, file=sys.stderr)
        sys.exit(code)
if plan.get("sleep"):
    import time
    time.sleep(plan["sleep"])
if any(text in query for text in plan.get("fail", [])):
    print(json.dumps({{"status": 1, "message": "the stand-in refuses this"}}))
    sys.exit(1)
# Each row holds the fields the query selected, and no other, as the CLI returns them.
fields = re.match("SELECT (.*?) FROM", query).group(1).split(", ")
names = [n for n in re.findall(r"'([^']*)'", query) if n not in plan.get("absent", [])]
if "FROM Organization" in query:
    names = [""]
rows = [{{"attributes": {{"type": "x"}}, **{{field: "00D000000000001AAA" if field == "Id"
          else n not in plan.get("inactive", []) if field == "IsActive" else n for field in fields}}}}
        for n in names]
for text, given in plan.get("rows", {{}}).items():
    if text in query:
        rows = given
print(json.dumps({{"status": 0, "result": {{"records": rows, "totalSize": len(rows)}}}}))
'''


def run(*argv):
    """(exit code, stdout, stderr) of the script's main."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = tool.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def run_check(plan, *argv, org=ORG, python=sys.executable):
    """`check` against a stand-in `sf` that follows `plan`, and the commands it was given."""
    with TemporaryDirectory() as folder:
        log = Path(folder, "log")
        log.touch()
        Path(folder, "plan").write_text(json.dumps(plan), encoding="utf-8")
        fake = Path(folder, "sf")
        fake.write_text(FAKE_SF.format(python=python, plan=str(Path(folder, "plan")),
                                       log=str(log)), encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        # The stand-in's folder is the whole PATH: with more behind it, the system would go on to
        # the real `sf` when the stand-in cannot be started.
        os.symlink(shutil.which("git"), Path(folder, "git"))
        before = os.environ["PATH"]
        os.environ["PATH"] = folder
        try:
            code, out, err = run("check", "--target-org", org, *argv)
        finally:
            os.environ["PATH"] = before
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return code, out, err, calls


def line_of(out, start):
    return next((line.strip() for line in out.splitlines() if line.strip().startswith(start)), "")


def test_explain():
    code, out, err = run("explain", "--need", "usage-tools")
    check("explain gives a need's title, the skill that declares it, its things and its queries",
          code == 0 and NEEDS["usage-tools"]["title"] in out
          and "declared by: txn-data-harness" in out
          and "Apex class RLM_UsageOrchestrationController" in out
          and all(query in out for query, _ in gen.need_queries(NEEDS["usage-tools"])), out + err)
    check("and nothing of another need", "qb-catalog" not in out, out)
    code, out, _ = run("explain", "--skill", "txn-data-harness")
    check("--skill explains each need the skill declares, and no other",
          code == 0 and re.findall(r"^([a-z-]+): ", out, re.M)
          == list(SKILLS["txn-data-harness"].org_needs), out)
    code, out, _ = run("explain")
    check("without a choice, every need of the registry",
          code == 0 and re.findall(r"^([a-z-]+): ", out, re.M) == list(NEEDS), out)
    code, out, _ = run("explain", "--skill", "setup", "--skill", "todo-tracker")
    check('a skill with "none" and one with no key are told apart',
          code == 0 and 'setup: declares "none"' in out
          and "todo-tracker: has no org_needs key" in out, out)
    code, out, _ = run("explain", "--need", "usage-management-license", "--need", "dpe-license")
    check("a scratch feature is named, and a need nothing here brings says so",
          "scratch feature UsageManagement" in out
          and out.count("no folder or scratch feature of this repository is recorded") == 1, out)


def test_every_kind_of_need_has_words():
    check("each look_for type of the generator can be described",
          set(tool._KIND_WORDS) | {"record"} == set(gen.LOOK_FOR_TYPES), gen.LOOK_FOR_TYPES)


def test_bad_input():
    for label, argv, text in (
            ("an unknown need", ("explain", "--need", "nope"), "no need 'nope'"),
            ("an unknown skill", ("explain", "--skill", "nope"), "no skill 'nope'"),
            ("a folder without the registry", ("explain", "--root", str(REPO / "skills")),
             "is not here"),
            ("no mode", (), "required"),
            ("check without an org", ("check",), "--target-org"),
            ("a shortened --target-org", ("check", "--target", "other"), "--target-org"),
            ("--target-org without a value", ("check", "--target-org"), "--target-org")):
        code, out, err = run(*argv)
        check(f"{label}: exit 2, a line that names it, and nothing on stdout",
              code == 2 and text in err and out == "" and len(err.splitlines()) == 1, (code, out, err))
    for label, argv in (("a second org", ("--target-org", "other")),
                        ("an org option with a letter more", ("--target-orgs", "other")),
                        ("a shortened option", ("--ski", "setup"))):
        code, out, err, calls = run_check({}, *argv)
        check(f"{label} is refused in one line, before any call",
              code == 2 and calls == [] and len(err.splitlines()) == 1, (code, err, calls))
    for blank in ("", "  "):
        code, _, err, calls = run_check({}, org=blank)
        check(f"a blank org ({blank!r}) is refused before any call",
              code == 2 and "blank" in err and calls == [] and len(err.splitlines()) == 1,
              (code, err, calls))


def test_a_registry_the_generator_refuses():
    with TemporaryDirectory() as root:
        page = Path(root, "skills/s/SKILL.md")
        page.parent.mkdir(parents=True)
        page.write_text('---\nname: s\ndescription: S.\nmetadata:\n  area: "builds"\n  title: "S"\n'
                        '  router: "R"\n  min_door: "knowledge"\n  full_doors: "knowledge"\n'
                        '  org_needs: "gone"\n---\n\n# S\n\n## Validation Checks\n\n- x\n',
                        encoding="utf-8")
        Path(root, "config").mkdir()
        Path(root, gen.ORG_NEEDS).write_text('{"version": 1, "needs": {}}', encoding="utf-8")
        code, out, err = run("explain", "--root", root)
        check("a skill that names an unknown need: exit 2, naming the skill and the generator",
              code == 2 and out == "" and "skills/s/SKILL.md" in err
              and "generate_skill_manifest.py --check" in err, (code, out, err))
    with TemporaryDirectory() as root:
        Path(root, "skills/s/SKILL.md").mkdir(parents=True)  # a folder where the file should be
        Path(root, "config").mkdir()
        Path(root, gen.ORG_NEEDS).write_text('{"version": 1, "needs": {}}', encoding="utf-8")
        code, out, err = run("explain", "--root", root)
        check("a SKILL.md that cannot be opened: exit 2 and one line that names it, no traceback",
              code == 2 and out == "" and len(err.splitlines()) == 1
              and "skills/s/SKILL.md cannot be read (Is a directory)" in err, (code, out, err))
        Path(root, "skills/s/SKILL.md").rmdir()
        Path(root, "skills/s/SKILL.md").write_bytes(b"---\nname: s\xff\n---\n")
        code, out, err = run("explain", "--root", root)
        check("one that is not UTF-8: the same",
              code == 2 and out == "" and len(err.splitlines()) == 1
              and "skills/s/SKILL.md cannot be read ('utf-8' codec" in err, (code, out, err))
        shutil.copy(REPO / "skills/setup/SKILL.md", Path(root, "skills/s/SKILL.md"))
        try:
            skills = list(tool.load(Path(root))[0])
        except tool.Unusable as exc:
            skills = str(exc)
        check("a second load in the same process, once the file can be read, succeeds", skills == ["s"], skills)


def test_check_on_an_org_that_has_everything():
    code, out, err, calls = run_check({})
    asked = [call[call.index("--query") + 1] for call in calls]
    wanted = [query for need in NEEDS.values() for query, _ in gen.need_queries(need)]
    check("everything present: exit 0", code == 0 and "Not present" not in out, (code, out, err))
    check("each need is queried once, after one read that shows the org answers",
          asked == ["SELECT Id FROM Organization LIMIT 1", *wanted], asked)
    check("every call is an `sf data query` on the org that was named, and on no other",
          calls and all(call[:2] == ["data", "query"] and call.count("--target-org") == 1
                        and call[call.index("--target-org") + 1] == ORG for call in calls), calls)
    check("the org it read is printed as it was given, and nothing from its record",
          f"Org: {ORG}" in out and "00D" not in out + err, out + err)
    names = {group: line_of(out, text + ":") for group, text in tool._GROUPS.items()}
    listed = {group: set(re.findall(r"[a-z][a-z0-9-]+", line.partition(":")[2]))
              for group, line in names.items()}
    check("the skills are sorted by what they declare",
          listed["met"] == {s.id for s in SKILLS.values() if s.org_needs}
          and listed["none"] == {s.id for s in SKILLS.values() if s.org_needs == ()}
          and listed["unassessed"] == {s.id for s in SKILLS.values() if s.org_needs is None}
          and not listed["absent"] and not listed["unknown"], names)


def test_check_finds_what_is_missing():
    skill = ("--skill", "txn-data-harness")
    code, out, _, calls = run_check({"absent": ["RLM_UsageOrchestrationController"]}, *skill)
    check("one missing thing: exit 1, the need and the thing named, with what brings it",
          code == 1 and "Not present: usage-tools" in out
          and "not found: Apex class RLM_UsageOrchestrationController" in out
          and "task deploy_post_utils" in out and "not found: active flow" not in out, out)
    check("the others are present, and the skill is sorted with the need it lacks",
          line_of(out, "Present:") == "Present: " + ", ".join(
              n for n in SKILLS["txn-data-harness"].org_needs if n != "usage-tools")
          and line_of(out, tool._GROUPS["absent"]).endswith("txn-data-harness (usage-tools)"), out)
    check("only that skill's needs are queried", len(calls) == 1 + sum(
        len(gen.need_queries(NEEDS[n])) for n in SKILLS["txn-data-harness"].org_needs), calls)
    _, _, _, calls = run_check({}, *skill, "--need", "dpe-license")
    check("--skill and --need together ask for both", len(calls) == 2 + sum(
        len(gen.need_queries(NEEDS[n])) for n in SKILLS["txn-data-harness"].org_needs), calls)
    code, out, _, _ = run_check({"absent": ["ClauseManagementUser"]}, "--need", "contracts-license")
    check("one of two things that share a query: only the missing one is named", code == 1
          and "not found: permission set license ClauseManagementUser" in out
          and "not found: permission set license ContractManagementUser" not in out, out)
    code, out, _, _ = run_check({"absent": ["QB-DB"]}, "--need", "qb-catalog")
    check("a missing record", code == 1 and "not found: Product2 record with StockKeepingUnit QB-DB"
          in out, out)
    code, out, _, _ = run_check({"inactive": ["RLM_OrchestrateUsageManagement"]},
                                "--need", "usage-tools")
    check("a flow with no active version is not present, and the line says why",
          code == 1 and "the flow is there, with no active version" in out, out)


def test_check_that_cannot_tell():
    code, out, _, _ = run_check({"fail": ["FROM ApexClass"]}, "--skill", "txn-data-harness")
    check("a query that fails is not counted as present or as missing: exit 1 with the reason",
          code == 1 and "Could not tell: usage-tools" in out
          and "  Apex class RLM_UsageOrchestrationController: sf refused the read" in out
          and "Not present" not in out and "usage-tools" not in line_of(out, "Present:"), out)
    check("and the skill is sorted so",
          line_of(out, tool._GROUPS["unknown"] + ": txn").endswith("(usage-tools)"), out)
    code, out, _, _ = run_check({"fail": ["FROM ApexClass"],
                                 "absent": ["RLM_OrchestrateUsageManagement"]}, "--need", "usage-tools")
    check("a need with one thing missing and one query failed is not present, and both are said",
          code == 1 and "Not present: usage-tools" in out and "could not tell: Apex class" in out
          and "Could not tell: usage-tools" not in out, out)
    code, out, err, calls = run_check({"fail": ["FROM Organization"]})
    check("an org that cannot be read: exit 2, one line, and no further call",
          code == 2 and len(calls) == 1 and out == f"Org: {ORG}\n\n" and len(err.splitlines()) == 1
          and "cannot read the org given with --target-org: sf refused" in err, (code, out, err))
    code, out, err, _ = run_check({}, python="/nowhere/python")
    check("an sf that cannot be started: exit 2, one line",
          code == 2 and len(err.splitlines()) == 1 and "sf is missing or cannot be started" in err,
          (code, err))
    reader = tool.read_org.__globals__
    limit, reader["_SF_TIMEOUT"] = reader["_SF_TIMEOUT"], 0.2
    try:
        code, out, err, calls = run_check({"sleep": 5})
    finally:
        reader["_SF_TIMEOUT"] = limit
    check("an sf that does not answer in time: exit 2, one line that says so",
          code == 2 and len(err.splitlines()) == 1 and "sf did not answer in time" in err
          and "0.2" not in err, (code, err))
    code, out, _, calls = run_check({}, "--skill", "todo-tracker")
    check("a named skill with no key cannot be confirmed: exit 1, not assessed, no call",
          code == 1 and "Not assessed (no org_needs key): todo-tracker" in out and calls == [], out)
    code, out, _, calls = run_check({}, "--skill", "setup")
    check('a named skill with "none": exit 0 and no call',
          code == 0 and "Declares that it needs nothing: setup" in out and calls == [], out)


#: What a CLI can say that must not be passed on: a user, a host, an id, a command, free text, a token.
MARKS = ("mark-user@nowhere.invalid", "mark-host.nowhere.invalid", "00DMARKID0000001", "mark-command",
         "mark-raw-text", "mark-secret")
SAID = " ".join(MARKS[:5]) + "\n" + "\n".join(MARKS)
REPLIES = {
    "an error payload": (json.dumps({"status": 1, "name": SAID, "message": SAID, "stack": SAID}), SAID, 1),
    "an error whose fields have the wrong type": (json.dumps({
        "status": 1, "message": SAID, "result": {"details": {"componentFailures": 7}}}), SAID, 1),
    "an error on stderr alone": ("", SAID, 1),
    "text that is no JSON": (SAID, SAID, 0),
    "a success with no records": (json.dumps({"status": 0, "result": {
        "accessToken": MARKS[5], "password": MARKS[5], "said": SAID}}), SAID, 0),
    "a success from a process that failed": (json.dumps({"status": 0, "warnings": [SAID], "result": {
        "records": [], "totalSize": 0}}), SAID, 3),
    "a count that is not the rows'": (json.dumps({"status": 0, "result": {
        "records": SAID, "totalSize": SAID}}), SAID, 0),
}


def leaks(out, err):
    """The marks either stream holds, and the org wherever it is not in the one header line."""
    return [mark for mark in MARKS if mark in out + err] + [
        line for line in (out + err).splitlines() if ORG in line][1:] + [ORG] * (ORG in err)


def test_nothing_the_cli_says_is_passed_on():
    for label, reply in REPLIES.items():
        code, out, err, calls = run_check({"raw": {"FROM Organization": reply}})
        check(f"{label}, on the first read: exit 2, one line, and none of it on either stream",
              code == 2 and len(calls) == 1 and len(err.splitlines()) == 1 and leaks(out, err) == [],
              (code, out, err))
        code, out, err, _ = run_check({"raw": {"FROM ApexClass": reply}}, "--need", "usage-tools")
        check(f"{label}, on a later read: could not tell, and none of it on either stream",
              code == 1 and "Could not tell: usage-tools" in out and err == ""
              and out.startswith(f"Org: {ORG}\n") and leaks(out, err) == [], (code, out, err))


def test_a_row_without_what_was_asked_for():
    """Such a row shows neither that the thing is there nor that it is not."""
    flow = "RLM_OrchestrateUsageManagement"
    for label, need, text, rows in (
            ("a record row with no Id", "qb-catalog", "FROM Product2", [{}]),
            ("a record row whose Id is null", "qb-catalog", "FROM Product2", [{"Id": None}]),
            ("a record row whose Id is no id", "qb-catalog", "FROM Product2", [{"Id": "x"}]),
            ("a record row whose Id has the length of one and a hyphen", "qb-catalog", "FROM Product2",
             [{"Id": "01t-00000000001AAA"}]),
            ("a number for a row", "qb-catalog", "FROM Product2", [7]),
            ("an empty license row", "dpe-license", "FROM PermissionSetLicense", [{}]),
            ("a license row with another name", "dpe-license", "FROM PermissionSetLicense",
             [{"DeveloperName": "mark-raw-text"}]),
            ("a license row whose name has a long s for an s", "dpe-license", "FROM PermissionSetLicense",
             [{"DeveloperName": "DataProce\u017f\u017fingEnginePsl"}]),
            ("one good license row and one empty one", "contracts-license", "FROM PermissionSetLicense",
             [{"DeveloperName": "ContractManagementUser"}, {}]),
            ("a flow row without IsActive", "usage-tools", "FROM FlowDefinitionView", [{"ApiName": flow}]),
            ("a flow row whose IsActive is text", "usage-tools", "FROM FlowDefinitionView",
             [{"ApiName": flow, "IsActive": "true"}])):
        code, out, err, _ = run_check({"rows": {text: rows}}, "--need", need)
        check(f"{label}: could not tell, neither present nor missing",
              code == 1 and f"Could not tell: {need}" in out and "a row without the values" in out
              and line_of(out, "Present:") == "Present: none" and "Not present" not in out
              and leaks(out, err) == [], (code, out, err))
    for label, rows in (("no row", []), ("an empty row", [{}]), ("a number for a row", [7]),
                        ("a good row and then a number", [{"Id": "00D000000000001AAA"}, 7]),
                        ("an Id with a hyphen", [{"Id": "00D-00000000001AAA"}]),
                        ("two good rows", [{"Id": "00D000000000001AAA"}, {"Id": "00D000000000002AAA"}])):
        code, out, err, calls = run_check({"rows": {"FROM Organization": rows}})
        check(f"{label} for the org itself: exit 2, one line, and no further call",
              code == 2 and len(calls) == 1 and len(err.splitlines()) == 1
              and "does not show an org" in err, (code, out, err, calls))
    for active in (True, False):  # in either order
        rows = [{"ApiName": flow, "IsActive": active}, {"ApiName": flow, "IsActive": not active}]
        code, out, _, _ = run_check({"rows": {"FROM FlowDefinitionView": rows}}, "--need", "usage-tools")
        check(f"two rows for one flow, the first {'' if active else 'not '}active: could not tell",
              code == 1 and "Could not tell: usage-tools" in out and "rows that disagree" in out
              and "Not present" not in out, out)
    check("a Kelvin sign is no k", tool.usable("object", [{"object": "Kit"}], {"QualifiedApiName": "KIT"})
          and not tool.usable("object", [{"object": "Kit"}], {"QualifiedApiName": "\u212ait"}))
    row = {"DeveloperName": "dataprocessingenginepsl"}
    code, out, _, _ = run_check({"rows": {"FROM PermissionSetLicense": [row]}}, "--need", "dpe-license")
    check("a name in another case is the same name, as in the query", code == 0, out)
    field = [{"field": "Quote.RLM_L__c"}]
    check("a field is known by its own name, and a row without it is no answer",
          tool.missing_items("field", field, [{"QualifiedApiName": "RLM_L__c"}]) == []
          and tool.missing_items("field", field, []) == ["field Quote.RLM_L__c"]
          and not tool.usable("field", field, {}))


def test_build_steps():
    item = {"apex_class": "RLM_UsageOrchestrationController", "from": "unpackaged/post_utils"}
    deploy = {"class_path": "cumulusci.tasks.salesforce.Deploy"}
    build = tool.build_parts({
             "tasks": {"put": {**deploy, "options": {"path": "unpackaged/post_utils/"}},
                       "part": {**deploy, "options": {"path": "unpackaged/post_utils/flows"}},
                       "look": {"class_path": "tasks.x.ExtractSFDMUData",
                                "options": {"pathtoexportjson": "unpackaged/post_utils"}},
                       "other": {**deploy, "options": {"path": "unpackaged/post_docgen"}},
                       "bare": None},
             "flows": {"inner": {"steps": {2: {"task": "put",
                                              "when": "project_config.project__custom__utils"}}},
                       "prepare_rlm_org": {"steps": {7: {"flow": "inner", "when": "a and b"}}},
                       "aside": {"steps": {1: {"task": "put"}}},
                       "loop": {"steps": {1: {"flow": "loop"}, 2: {"task": "other"}}},
                       "bare": None, "hollow": {"steps": {1: None}}}})
    check("only a task that deploys or loads the folder with the file counts",
          tool.provider_tasks(REPO, build, item) == ["put"], tool.provider_tasks(REPO, build, item))
    check("the full build's route is given, outermost step first, each with its own condition",
          tool.provided_by(REPO, build, {"look_for": [item]})
          == ["task put: step 7 of prepare_rlm_org (when a and b), then step 2 of inner (when utils)"],
          tool.provided_by(REPO, build, {"look_for": [item]}))
    del build["flows"]["prepare_rlm_org"]
    check("with no route from the full build, every flow that runs it",
          tool.provided_by(REPO, build, {"look_for": [item]})
          == ["task put: step 2 of inner (when utils); or step 1 of aside"],
          tool.provided_by(REPO, build, {"look_for": [item]}))
    build["flows"] = {}
    check("and with none, that no flow runs it", tool.provided_by(REPO, build, {"look_for": [item]})
          == ["task put: no flow runs it"])
    check("a flow that calls itself ends", len(tool.build_routes(
        {"flows": {"loop": {1: {"flow": "loop"}, 2: {"task": "t"}}}}, "task", "t")) == 1)


def test_build_data_that_cannot_be_read():
    """The steps are left out with the same line, and nothing else changes: no error, no exit code."""
    line = "brought by: not looked up, cumulusci.yml has no tasks or no flows that can be read"
    for label, text in (
            ("a file that is a list", "- a\n"),
            ("tasks that are a list", "tasks: [a]\nflows: {}\n"),
            ("a task that is a string", "tasks: {t: text}\nflows: {}\n"),
            ("options that are a string", "tasks: {t: {class_path: x.Deploy, options: text}}\nflows: {}\n"),
            ("flows that are a string", "tasks: {}\nflows: text\n"),
            ("a flow that is a number", "tasks: {}\nflows: {f: 7}\n"),
            ("steps that are a list", "tasks: {}\nflows: {f: {steps: [{task: t}]}}\n"),
            ("a step that is a string", "tasks: {}\nflows: {f: {steps: {1: text}}}\n"),
            ("a task that is false", "tasks: {t: false}\nflows: {}\n"),
            ("options that are an empty list", "tasks: {t: {options: []}}\nflows: {}\n"),
            ("flows that are false", "tasks: {}\nflows: false\n"),
            ("a value the loader itself fails on", 'tasks: {}\nflows: {}\na: !!int ""\n')):
        with TemporaryDirectory() as root:
            for name in ("config", "orgs", "skills", "unpackaged", "force-app", "datasets"):
                os.symlink(REPO / name, Path(root, name))
            Path(root, "cumulusci.yml").write_text(text, encoding="utf-8")
            code, out, err = run("explain", "--need", "usage-tools", "--root", root)
            check(f"{label}: explain leaves the steps out and carries on",
                  code == 0 and line in out and err == "", (code, out, err))
            plan = {"absent": ["RLM_UsageOrchestrationController"]}
            code, out, err, _ = run_check(plan, "--need", "usage-tools", "--root", root)
            check(f"{label}: and so does check",
                  code == 1 and "Not present: usage-tools" in out and line in out and err == "",
                  (code, out, err))


def test_build_steps_of_this_repository():
    brought, why_not = tool.look_up(REPO, {
        f"{need_id}: {tool.describe(item)}": {"look_for": [item]} for need_id, need in NEEDS.items()
        for item in need["look_for"] if "from" in item})
    if not check("cumulusci.yml is read", brought and not why_not, why_not):
        return  # without PyYAML there is nothing to look at below
    unprovided = [name for name, lines in brought.items() if not lines]
    check("every thing the registry says comes from a folder has a task that brings it",
          unprovided == [], unprovided)
    saved = sys.modules.get("yaml")
    sys.modules["yaml"] = None  # what an import of a missing package meets
    try:
        code, out, _ = run("explain", "--need", "usage-tools")
    finally:
        sys.modules["yaml"] = saved
    check("without PyYAML the steps are left out and the output says why",
          code == 0 and "not looked up, PyYAML is not installed" in out and "step " not in out, out)


if __name__ == "__main__":
    harness = Harness("report_org_needs", expected=111)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
