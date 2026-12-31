#!/usr/bin/env python3
"""
Offline checks for tasks/rlm_deploy_expression_sets.py (the post-deploy version read-back).

    python tests/test_deploy_expression_sets.py

No org and no `sf` needed; runs with or without CumulusCI installed. The org's
ExpressionSetVersion rows are faked, and so is the deployed package (built here the
way the Deploy task's package is: source files minus what `.forceignore` excludes,
Draft flipped to Active). Why it exists (todo packs 172, 175): a deploy of the repo's
`_V1` succeeds and changes no price when the org executes another version of the
same definition, or when the deploy handler skips a version whose DeveloperName exists
under a different VersionNumber. The read-back turns both into a failed build — and
must expect only what was actually deployed.
"""
import base64
import importlib.util
import io
import json
import logging
import os
import re
import sys
import tempfile
import types
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location(
    "_rlm_test_deploy_expression_sets", REPO / "tasks" / "rlm_deploy_expression_sets.py"
)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


from expression_sets._overlay import apply_overlay  # noqa: E402
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("deploy expression sets")
check = harness.check


SOURCE_DIR = REPO / "force-app" / "main" / "default" / "expressionSetDefinition"
SOURCE_SUFFIX = ".expressionSetDefinition-meta.xml"
PRICING = "RLM_DefaultPricingProcedure"
V1 = f"{PRICING}_V1"
NOW = datetime(2026, 11, 24, tzinfo=timezone.utc)
# An upgraded org's version chain: three active; v40 ran. No Rank was read
# there, so these rows carry none (the resolver then falls back to VersionNumber).
UPGRADED_CHAIN = [
    {"ApiName": V1, "VersionNumber": 1, "IsActive": True},
    {"ApiName": f"{PRICING}_RLM_Rev_Mgmt_Def_and_Promo_Price_Proc_v20", "VersionNumber": 2,
     "IsActive": False},
    {"ApiName": f"{PRICING}_RLM_Rev_Mgmt_Def_and_Partner_Price_Proc_v30", "VersionNumber": 3,
     "IsActive": True},
    {"ApiName": f"{PRICING}_RLM_Rev_Mgmt_Def_Partner_Price_and_Ramp_v40", "VersionNumber": 4,
     "IsActive": True},
]


def forceignored_sources():
    """Expression set source files the repo's real .forceignore lists by exact path."""
    ignored = set()
    for line in (REPO / ".forceignore").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("force-app/main/default/expressionSetDefinition/") \
                and line.endswith(SOURCE_SUFFIX):
            ignored.add(line.rsplit("/", 1)[-1])
    return ignored


def build_package(files):
    """A base64 MDAPI zip like Deploy._get_package_zip returns: package.xml plus one
    expressionSetDefinitions/<Name>.expressionSetDefinition per source file, with the
    activate task's Draft→Active transform applied."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("package.xml", "<Package/>")
        for f in files:
            name = f.name[: -len(SOURCE_SUFFIX)]
            text = f.read_text(encoding="utf-8").replace(
                "<status>Draft</status>", "<status>Active</status>")
            zf.writestr(f"expressionSetDefinitions/{name}.expressionSetDefinition", text)
    return base64.b64encode(buf.getvalue()).decode()


def expected(name=PRICING, api=V1, number=1, status="Active"):
    return {"definition": name, "apiName": api, "versionNumber": number, "status": status}


# ---------------------------------------------------------------------------
print("\n[1] the read-back expects exactly what the deploy sent")

ignored = forceignored_sources()
check("the repo's .forceignore excludes Salesforce_Pricing_Discovery_Procedure",
      f"Salesforce_Pricing_Discovery_Procedure{SOURCE_SUFFIX}" in ignored, ignored)
check("…and that file is in the deployed source path (so reading the path is wrong)",
      (SOURCE_DIR / f"Salesforce_Pricing_Discovery_Procedure{SOURCE_SUFFIX}").is_file())

sent = [f for f in sorted(SOURCE_DIR.glob(f"*{SOURCE_SUFFIX}")) if f.name not in ignored]
package = build_package(sent)
deployed = mod.deployed_versions(package)
names = {v["definition"] for v in deployed}
check("every packaged definition is read, and only those",
      names == {f.name[: -len(SOURCE_SUFFIX)] for f in sent}, sorted(names))
check("a .forceignore'd definition is not expected",
      "Salesforce_Pricing_Discovery_Procedure" not in names, sorted(names))
check("the pricing procedure is expected as deployed: _V1, VersionNumber 1, Active",
      [v for v in deployed if v["definition"] == PRICING] == [expected()],
      [v for v in deployed if v["definition"] == PRICING])
check("a version shipped Inactive stays Inactive in the package (not checked for executing)",
      [v["status"] for v in deployed if v["definition"] == "RLM_DefaultPricingDiscoveryProcedure"]
      == ["Inactive"])
check("no package (nothing deployed) → nothing expected", mod.deployed_versions(None) == [])

yml = (REPO / "cumulusci.yml").read_text(encoding="utf-8")
block = re.search(r"^  activate_and_deploy_expression_sets:\n(.*?)(?=^  \S)", yml, re.S | re.M)
body = block.group(1) if block else ""
check("activate_and_deploy_expression_sets runs this task class",
      "class_path: tasks.rlm_deploy_expression_sets.DeployExpressionSets" in body, body[:300])
check("its version_check is the safe default (fail)", "version_check: fail" in body)

# ---------------------------------------------------------------------------
print("\n[2] read-back findings")

fresh = {PRICING: [{"ApiName": V1, "VersionNumber": 1, "IsActive": True, "Rank": 1}]}
check("a fresh single-version org has no finding",
      mod.version_findings([expected()], fresh, NOW) == [])

chain = mod.version_findings([expected()], {PRICING: UPGRADED_CHAIN}, NOW)
check("upgraded org's chain (no Rank read): _V1 is active but v40 executes → finding",
      len(chain) == 1 and "does not execute" in chain[0]
      and "Partner_Price_and_Ramp_v40 (v4)" in chain[0], chain)
check("the chain finding points at editing or re-ranking the executing version",
      chain and "set_step_formula.py" in chain[0] and "re-rank" in chain[0], chain)
check("without an org, the finding prints no command",
      chain and "describe_expression_set.py" not in chain[0], chain)
with_org = mod.version_findings([expected()], {PRICING: UPGRADED_CHAIN}, NOW, target_org="u@x.test")
check("with the org's username, the finding prints a complete read-only inspect command "
      "for the executing version",
      with_org and f"python3 {mod.script_path('describe_expression_set.py')} "
      f"--target-org u@x.test --developer-name {PRICING} --version "
      f"{PRICING}_RLM_Rev_Mgmt_Def_Partner_Price_and_Ramp_v40 --labels" in with_org[0],
      with_org)

ranked = [dict(r, Rank=r["VersionNumber"]) for r in UPGRADED_CHAIN]
ranked[0]["Rank"] = 10
check("Rank decides: the deployed _V1 with the highest Rank executes → no finding",
      mod.version_findings([expected()], {PRICING: ranked}, NOW) == [])
check("…and the Rank/VersionNumber disagreement is warned about",
      "highest VersionNumber" in (mod.rank_order_warning(ranked, NOW) or ""))

expired = [{"ApiName": V1, "VersionNumber": 1, "IsActive": True,
            "EndDateTime": "2020-01-01T00:00:00.000+0000"}]
check("an active version whose window has ended does not execute → finding",
      "date window does not cover now" in " ".join(
          mod.version_findings([expected()], {PRICING: expired}, NOW)))

noop = mod.version_findings(
    [expected()], {PRICING: [{"ApiName": V1, "VersionNumber": 2, "IsActive": True}]}, NOW)
check("same DeveloperName under another VersionNumber is a finding, stated factually",
      len(noop) == 1 and "is VersionNumber 2 in the org but 1 in the deployed package"
      in noop[0] and "silent" not in noop[0], noop)
missing = mod.version_findings([expected()], {PRICING: UPGRADED_CHAIN[1:]}, NOW)
check("a deployed version absent from the org is a finding",
      len(missing) == 1 and "no ExpressionSetVersion named" in missing[0], missing)
inactive = mod.version_findings(
    [expected()], {PRICING: [{"ApiName": V1, "VersionNumber": 1, "IsActive": False}]}, NOW)
check("a version deployed Active that reads inactive is a finding",
      len(inactive) == 1 and "inactive" in inactive[0], inactive)
check("a version deployed Inactive is checked for existence and number only",
      mod.version_findings([expected(status="Inactive")], {PRICING: UPGRADED_CHAIN}, NOW) == [])

# ---------------------------------------------------------------------------
print("\n[3] the task")


class _FakeSf:
    def __init__(self, sets, versions):
        self.sets, self.versions, self.queries = sets, versions, []

    def query_all(self, soql):
        self.queries.append(soql)
        if "FROM ExpressionSetVersion" in soql:
            return {"records": self.versions}
        return {"records": self.sets}


def make_task(mode, rows, package_b64):
    task = object.__new__(mod.DeployExpressionSets)
    task.logs = []

    class _Capture(logging.Handler):
        def emit(handler, record):
            task.logs.append((record.levelname, record.getMessage()))

    task.logger = logging.getLogger(f"test_deploy_es_{id(task)}")
    task.logger.addHandler(_Capture())
    task.logger.setLevel(logging.INFO)
    task.logger.propagate = False
    task.options = {"version_check": mode}
    task.org_config = type("Org", (), {"name": "tk-org", "username": "u@x.test"})()
    task.version_check = mode
    task.overlay = None
    task._deployed_package = package_b64
    task._sf_client = _FakeSf(
        [{"Id": f"9QL{i}", "ExpressionSetDefinition": {"DeveloperName": d}}
         for i, d in enumerate(sorted(rows))],
        [dict(r, ExpressionSetId=f"9QL{i}")
         for i, d in enumerate(sorted(rows)) for r in rows[d]],
    )
    return task


def deployed_rows():
    return {v["definition"]: [{"ApiName": v["apiName"], "VersionNumber": v["versionNumber"],
                               "IsActive": v["status"] == "Active"}]
            for v in deployed}


ok = make_task("fail", deployed_rows(), package)
ok._check_versions()
check("a fresh build (the real deployed set, the ignored file absent from the org) passes",
      any(f"Version read-back: all {len(deployed)}" in m for _, m in ok.logs), ok.logs)
check("the read-back takes two queries, not one per definition",
      len(ok._sf_client.queries) == 2, ok._sf_client.queries)
check("the queries read Rank and the date window",
      "Rank" in ok._sf_client.queries[1] and "StartDateTime" in ok._sf_client.queries[1])

chain_rows = dict(deployed_rows(), **{PRICING: UPGRADED_CHAIN})
failing = make_task("fail", chain_rows, package)
try:
    failing._check_versions()
    raised = None
except mod.CumulusCIFailure as exc:
    raised = exc
check("version_check fail raises on a chain", raised is not None, failing.logs)
check("the failure says the deploy is applied and not to re-run the step",
      raised is not None and "already been applied" in str(raised)
      and "do not re-run it" in str(raised), raised)
check("each finding is logged as an error",
      any(level == "ERROR" and "does not execute" in m for level, m in failing.logs),
      failing.logs)

warning = make_task("warn", chain_rows, package)
warning._check_versions()
check("version_check warn logs the finding as a warning and continues",
      any(level == "WARNING" and "does not execute" in m for level, m in warning.logs)
      and not any(level == "ERROR" for level, _ in warning.logs), warning.logs)

check("the failure names the remedies: run the steps after this one (a harness resume "
      "would re-run it), edit or re-rank the executing version, warn only for future builds",
      raised is not None and "run the prepare_rlm_org steps after this one" in str(raised)
      and "resume restarts at the failed step" in str(raised)
      and "re-rank the executing version" in str(raised)
      and "set_step_formula.py" in str(raised)
      and "the task option -o version_check warn" in str(raised)
      and "the flow option -o activate_and_deploy_expression_sets__version_check warn"
      in str(raised)
      and "On a new build" in str(raised), raised)
check("the failure prints no command that would re-run the step on this org",
      raised is not None and "cci task run" not in str(raised)
      and "cci flow run" not in str(raised) and "--org" not in str(raised), raised)


class _BrokenSf(_FakeSf):
    def query_all(self, soql):
        raise RuntimeError("INVALID_SESSION_ID: session expired")


for mode in ("warn", "fail"):
    broken = make_task(mode, deployed_rows(), package)
    broken._sf_client = _BrokenSf([], [])
    try:
        broken._check_versions()
        broken_raised = None
    except mod.CumulusCIFailure as exc:
        broken_raised = exc
    if mode == "warn":
        check("warn mode: a read-back that cannot query warns and does not fail the build",
              broken_raised is None
              and any(level == "WARNING" and "could not run" in m for level, m in broken.logs),
              (broken_raised, broken.logs))
    else:
        check("fail mode: a read-back that cannot query fails, naming the cause",
              broken_raised is not None and "unverified" in str(broken_raised)
              and any("INVALID_SESSION_ID" in m for _, m in broken.logs),
              (broken_raised, broken.logs))

# The build harness must never retry this step: a retry re-runs a deploy the
# platform refuses on a built org. It classifies a failed step by one line of its
# output (the last with an error keyword; "transient" and "unknown" are retried),
# so render each failure the way `cci` prints a task failure ("Error: <message>",
# wrapped, then its help line) and classify it as the harness does.
from scripts.build_harness.harness.failure import (  # noqa: E402
    classify_signature,
    infer_failure_signature,
)


def cci_output(message, width):
    import textwrap
    lines = ["[11/25/26 07:53:52] Beginning task: DeployExpressionSets"]
    for i, paragraph in enumerate(str(message).split("\n")):
        lines.extend(textwrap.wrap(("Error: " if i == 0 else "") + paragraph, width) or [""])
    lines.append("Run this command for more information about debugging errors: cci error --help")
    return lines


class _ServerError(Exception):
    """Stands in for simple_salesforce's SalesforceGeneralError: carries ``status``."""

    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


class _TransientSf(_FakeSf):
    """A transient error on every query: retried, then it persists."""

    def query_all(self, soql):
        self.queries.append(soql)
        raise _ServerError(503, "HTTPSConnectionPool: Read timed out. (read timeout=30); "
                                "503 Service Unavailable; connection reset")


read_failures = [("a finding", raised)]
for sf_class in (_BrokenSf, _TransientSf):
    task_ = make_task("fail", deployed_rows(), package)
    task_._sf_client = sf_class([], [])
    task_._sleep = lambda seconds: None
    try:
        task_._check_versions()
    except mod.CumulusCIFailure as exc:
        read_failures.append((sf_class.__name__, exc))
check("every read-back failure ends with the fixed signature line",
      len(read_failures) == 3
      and all(str(e).splitlines()[-1] == mod.READBACK_FAILURE_SIGNATURE
              for _, e in read_failures), read_failures)
for name, exc in read_failures:
    for width in (60, 80, 120, 1000):
        signature = infer_failure_signature(cci_output(exc, width))
        check(f"harness classifies the read-back failure ({name}, width {width}) as "
              "deterministic, so it is not retried",
              signature == mod.READBACK_FAILURE_SIGNATURE
              and classify_signature(signature) == "deterministic", signature)

# Transient query errors are retried inside the task (2, then 4 s), so a blip does
# not fail a build whose deploy already succeeded; anything else fails at once.
class _FlakyOnceSf(_FakeSf):
    """The first query hits a connection reset; every later one succeeds."""

    def query_all(self, soql):
        if not self.queries:
            self.queries.append(soql)
            raise ConnectionResetError("connection reset by peer")
        return super().query_all(soql)


flaky = make_task("fail", deployed_rows(), package)
flaky._sf_client = _FlakyOnceSf(flaky._sf_client.sets, flaky._sf_client.versions)
waits = []
flaky._sleep = waits.append
try:
    flaky._check_versions()
    flaky_raised = None
except mod.CumulusCIFailure as exc:
    flaky_raised = exc
check("a transient error on the first query is retried and the read-back passes",
      flaky_raised is None and waits == [2] and len(flaky._sf_client.queries) == 3
      and any("retrying in 2s" in m for _, m in flaky.logs), (flaky_raised, waits))

persisting = make_task("fail", deployed_rows(), package)
persisting._sf_client = _TransientSf([], [])
waits = []
persisting._sleep = waits.append
try:
    persisting._check_versions()
    persisting_raised = None
except mod.CumulusCIFailure as exc:
    persisting_raised = exc
check("a transient error on every attempt fails after the retries, with the signature",
      persisting_raised is not None
      and len(persisting._sf_client.queries) == mod.READBACK_QUERY_ATTEMPTS
      and waits == [2, 4]
      and "The deploy succeeded, but the version read-back could not run"
      in str(persisting_raised)
      and "run the prepare_rlm_org steps after this one" in str(persisting_raised)
      and str(persisting_raised).splitlines()[-1] == mod.READBACK_FAILURE_SIGNATURE,
      (persisting_raised, waits))


class _AuthErrorSf(_FakeSf):
    def query_all(self, soql):
        self.queries.append(soql)
        raise _ServerError(401, "INVALID_SESSION_ID: Session expired or invalid")


class _SoqlErrorSf(_FakeSf):
    def query_all(self, soql):
        self.queries.append(soql)
        raise _ServerError(400, "MALFORMED_QUERY: unexpected token")


for label, sf in (("an auth error (401)", _AuthErrorSf([], [])),
                  ("a SOQL error (400)", _SoqlErrorSf([], [])),
                  ("an error with no status", _BrokenSf([], []))):
    once = make_task("fail", deployed_rows(), package)
    once._sf_client = sf
    waits = []
    once._sleep = waits.append
    try:
        once._check_versions()
        once_raised = None
    except mod.CumulusCIFailure as exc:
        once_raised = exc
    check(f"{label} is not retried: the read-back fails at once",
          once_raised is not None and waits == []
          and "could not run" in str(once_raised), (once_raised, waits))
check("transient classification: 5xx, resets and timeouts yes; 4xx and others no",
      mod.is_transient_query_error(_ServerError(503, "x"))
      and mod.is_transient_query_error(ConnectionResetError())
      and mod.is_transient_query_error(TimeoutError())
      and mod.is_transient_query_error(type("ReadTimeout", (OSError,), {})())
      and not mod.is_transient_query_error(_ServerError(400, "MALFORMED_QUERY"))
      and not mod.is_transient_query_error(_ServerError(401, "INVALID_SESSION_ID"))
      and not mod.is_transient_query_error(RuntimeError("timed out")))

empty = make_task("fail", {}, None)
empty._check_versions()
check("nothing deployed → nothing to read back, no query",
      empty._sf_client.queries == [], empty._sf_client.queries)

check("version_check parses fail/warn, defaulting to fail",
      mod.version_check_mode(None) == "fail" and mod.version_check_mode(" WARN ") == "warn")
try:
    mod.version_check_mode("skip")
    bad = None
except mod.TaskOptionsError as exc:
    bad = exc
check("an invalid version_check is a TaskOptionsError naming the choices",
      bad is not None and "fail, warn" in str(bad), bad)


# _init_options / _run_task / _get_package_zip call super(): stand the Deploy base
# in with a stub (patched onto the real Deploy when CumulusCI is installed, or
# mixed in after DeployExpressionSets when it is not).
class _BaseStub:
    package = "UEsFBgAAAAAAAAAAAAAAAAAAAAAAAA=="  # an empty zip

    def _init_options(self, kwargs):
        self.options = dict(kwargs)

    def _get_package_zip(self, path):
        return _BaseStub.package

    def _run_task(self):
        self._get_package_zip("path")
        return "deployed"


def stubbed_task():
    base = mod.DeployExpressionSets.__mro__[1]
    if base is object:
        cls = type("_T", (mod.DeployExpressionSets, _BaseStub), {})
        return object.__new__(cls), lambda: None
    saved = {n: base.__dict__.get(n) for n in ("_init_options", "_get_package_zip", "_run_task")}
    for n in saved:
        setattr(base, n, _BaseStub.__dict__[n])

    def restore():
        for n, fn in saved.items():
            if fn is None:
                delattr(base, n)
            else:
                setattr(base, n, fn)
    return object.__new__(mod.DeployExpressionSets), restore


task, restore = stubbed_task()
try:
    try:
        task._init_options({"version_check": "nope"})
        init_error = None
    except mod.TaskOptionsError as exc:
        init_error = exc
    check("_init_options rejects an invalid version_check", init_error is not None, init_error)
    task._init_options({})
    check("_init_options defaults version_check to fail", task.version_check == "fail")

    task.logger = logging.getLogger("test_deploy_es_run")
    calls = []
    task._check_versions = lambda: calls.append("read-back")
    task._warn_promotions_step_gone = lambda: calls.append("promotions look")
    task.check_only = True
    check("check_only: the deploy runs and the read-back is skipped",
          task._run_task() == "deployed" and calls == [], calls)
    task.check_only = False
    check("a real deploy runs the read-back",
          task._run_task() == "deployed" and calls == ["promotions look", "read-back"], calls)
    check("_get_package_zip keeps the package it returns",
          task._deployed_package == _BaseStub.package)
    _BaseStub.package = {"ExpressionSetDefinition": ["X"]}  # a collision map, not a zip
    task._get_package_zip("path")
    check("a collision map (nothing deployed) is not kept as a package",
          task._deployed_package is None)
finally:
    restore()

check("the options are declared on the task",
      {"version_check", "overlay_file", "apply_overlay"} <= set(mod.DeployExpressionSets.task_options))

# ---------------------------------------------------------------------------
print("\n[4] the approval steps in the package (todo 620)")

OVERLAY_FILE = REPO / "datasets" / "expression_set_overlays" / "approval_flags.json"
check("the task merges the approvals overlay when the approvals flag is on",
      "overlay_file: datasets/expression_set_overlays/approval_flags.json" in body
      and "apply_overlay: $project_config.project__custom__approvals" in body)

overlay = mod.load_overlay(OVERLAY_FILE)
base_xml = mod.package_member(package, PRICING)
merged_package = mod.overlay_package(package, overlay)
merged_xml = mod.package_member(merged_package, PRICING)
MD = mod._MD_NS


def version_parts(xml):
    version = mod.ET.fromstring(xml).find(f"{MD}versions")
    return tuple({e.findtext(f"{MD}name"): e for e in version.findall(f"{MD}{kind}")}
                 for kind in ("steps", "variables"))


def field(element, name):
    return element.findtext(f"{MD}{name}")


base_steps, base_vars = version_parts(base_xml)
steps, variables = version_parts(merged_xml)
new_steps = {s["name"]: s for s in overlay["addSteps"]}
check("the package gains the overlay's 12 steps and 8 variables, and nothing else",
      steps.keys() - base_steps.keys() == new_steps.keys() and len(new_steps) == 12
      and variables.keys() - base_vars.keys() == {v["name"] for v in overlay["addVariables"]}
      and base_steps.keys() <= steps.keys() and base_vars.keys() <= variables.keys())

anchor = int(field(base_steps["Calculatecostandmarginforpricedlines"], "sequenceNumber"))
top = {n: int(field(e, "sequenceNumber")) for n, e in steps.items() if not field(e, "parentStep")}
check("the four groups follow the cost and margin step in band order",
      [top[f"RLMApprovalFlags{n}"] for n in ("Reset", "Manager", "Director", "VP")]
      == [anchor + i for i in range(1, 5)], top)
check("every later top-level step moves down four and the order has no gap",
      sorted(top.values()) == list(range(1, len(top) + 1))
      and all(top[n] == int(field(e, "sequenceNumber"))
              + (4 if int(field(e, "sequenceNumber")) > anchor else 0)
              for n, e in base_steps.items() if not field(e, "parentStep")))


def without_sequence(element):
    return {k: v for k, v in mod._xml_fields(element).items() if k != "sequenceNumber"}


check("no existing step or variable changes in any other way",
      all(without_sequence(steps[n]) == without_sequence(e) for n, e in base_steps.items())
      and all(mod._xml_fields(variables[n]) == mod._xml_fields(e) for n, e in base_vars.items()))
check("the new steps carry the overlay's readable labels, so nothing has to restore them",
      all(field(steps[n], "label") == s["label"] != n for n, s in new_steps.items()))
blank = variables["RLMApprovalLabelNone"]
check("the blank indicator is sent with no value (stored as null)",
      blank.find(f"{MD}value") is None and field(variables["RLMApprovalLevelNone"], "value") == "0")
check("overlay-only and Connect-only names stay out of the XML",
      b"<placement" not in merged_xml and b"shouldExposeExecPathMsgOnly" not in merged_xml
      and all(field(e, "shouldExposExecPathMsgOnly") == "true" for e in steps.values()))
order = [c.tag.replace(MD, "") for c in steps["RLMApprovalFlagsAssignVP"]]
check("a new step's fields are in the source files' order", order == sorted(order), order)
check("the other definitions in the package are untouched",
      all(mod.package_member(package, n) == mod.package_member(merged_package, n)
          for n in names - {PRICING}))
check("the merged version still deploys as _V1, VersionNumber 1, Active",
      mod.deployed_versions(merged_package) == mod.deployed_versions(package))


def raises(fn, *needles):
    try:
        fn()
    except mod.TaskOptionsError as exc:
        return all(n in str(exc) for n in needles)
    return False


check("steps already in the source are refused, not doubled",
      raises(lambda: mod.overlay_package(merged_package, overlay), "already has", "not both"))
check("a package without the overlay's definition or version is refused",
      raises(lambda: mod.overlay_package(package, dict(overlay, expressionSetApiName="X")), "X")
      and raises(lambda: mod.overlay_package(package, dict(overlay, versionApiName="X_V9")), "X_V9"))
with tempfile.TemporaryDirectory() as tmp:
    bad = Path(tmp) / "bad.json"
    bad.write_text(json.dumps(dict(overlay, removeSteps=[{"name": "A"}])), encoding="utf-8")
    check("an overlay that removes or edits steps is refused",
          raises(lambda: mod.load_overlay(bad), "removeSteps is not supported"))
    check("a missing overlay file is refused",
          raises(lambda: mod.load_overlay(Path(tmp) / "none.json"), "Could not read"))


def stored_metadata(xml):
    """The Tooling Metadata an org returns for ``xml``: typed values, nulls for what is absent."""
    def value(element):
        if len(element):
            out = {"dataType": None}
            for child in element:
                key, item = child.tag.replace(MD, ""), value(child)
                if key in ("parameters", "criteria"):
                    out.setdefault(key, []).append(item)
                else:
                    out[key] = item
            return out
        text = element.text
        if element.tag == f"{MD}sequenceNumber":
            return int(text)
        return {"true": True, "false": False}.get(text, text)
    return {kind: [value(e) for e in part.values()]
            for kind, part in zip(("steps", "variables"), version_parts(xml))}


print("\n[5] the stored steps are read back, and reruns")

good = stored_metadata(merged_xml)
check("a stored version equal to the package has no finding",
      mod.stored_content_findings(merged_xml, V1, good) == [])
lost = mod.stored_content_findings(merged_xml, V1, stored_metadata(base_xml))
check("approval steps the org did not store are findings",
      len(lost) == 2 and "RLMApprovalFlagsReset (missing)" in lost[0]
      and "RLMApprovalLabelNone (missing)" in lost[1], lost)
reordered = json.loads(json.dumps(good).replace("'", "&#39;"))
for step in reordered["steps"]:
    ((step.get("customElement") or {}).get("parameters") or []).sort(key=lambda p: p["name"], reverse=True)
check("the test copy really is reordered and encoded", reordered != good
      and "&#39;" in json.dumps(reordered) and [
          p["name"] for s in reordered["steps"] for p in (s.get("customElement") or {}).get("parameters") or []]
      != [p["name"] for s in good["steps"] for p in (s.get("customElement") or {}).get("parameters") or []])
check("parameters in another order, or text with HTML entities, is not a finding",
      mod.stored_content_findings(merged_xml, V1, reordered) == [])
relabelled = json.loads(json.dumps(good))
next(s for s in relabelled["steps"] if s["name"] == "RLMApprovalFlagsVP")["label"] = "RLMApprovalFlagsVP"
found = mod.stored_content_findings(merged_xml, V1, relabelled)
check("a label the org did not keep is a finding",
      len(found) == 1 and "RLMApprovalFlagsVP (different label)" in found[0], found)


class _ToolingSf(_FakeSf):
    metadata = good

    def toolingexecute(self, action, params=None):
        if isinstance(self.metadata, Exception):
            raise self.metadata
        self.queries.append(params["q"])
        return {"records": [{"Metadata": self.metadata}] if self.metadata else []}


def read_back(metadata, mode="fail", **row):
    rows = deployed_rows()
    for item in rows[PRICING]:
        item.update(row)
    task = make_task(mode, rows, merged_package)
    task.overlay = overlay
    task.options = {"overlay_file": "overlay.json"}
    task._sf_client.__class__ = _ToolingSf
    task._sf_client.metadata = metadata
    try:
        task._check_versions()
    except mod.CumulusCIFailure:
        return task, True
    return task, False


task, failed = read_back(good)
check("the task passes when the stored steps match",
      not failed and any("stored steps and variables match" in m for _, m in task.logs), task.logs)
check("the stored version is found by definition and VersionNumber",
      f"DeveloperName = '{PRICING}'" in task._sf_client.queries[-1]
      and "VersionNumber = 1" in task._sf_client.queries[-1], task._sf_client.queries)
check("it fails when the approval steps are not stored, and when nothing is",
      read_back(stored_metadata(base_xml))[1] and read_back(None)[1])
check("the finding says how to add the missing steps",
      any("run apply_expression_set_overlay with overlay_file overlay.json" in m
          for _, m in read_back(stored_metadata(base_xml))[0].logs))
check("version_check warn reports the same difference and continues",
      not read_back(stored_metadata(base_xml), "warn")[1])
broken = read_back(ValueError("bad query"), "warn", IsActive=False)[0]
check("a stored-step query that fails is a finding and hides no version finding",
      any("bad query" in m for _, m in broken.logs)
      and any("inactive" in m for _, m in broken.logs), broken.logs)
check("a stored-step query that fails is enough to fail the task",
      read_back(ValueError("bad query"))[1])
check("with no overlay the read-back makes no extra query",
      len(ok._sf_client.queries) == 2)

# A full rerun starts from the source again: step 3 sends it without the approval steps and
# step 19 with them, so the org ends the same whatever it held before.
check("the source holds no approval step, so a rerun rebuilds the same package",
      not any("Approval" in n for n in base_steps)
      and mod.package_member(mod.overlay_package(package, overlay), PRICING) == merged_xml)


def connect_form(metadata):
    """The stored version as Connect returns it: no label, the field's full spelling, and
    empty lists where the metadata form has nothing."""
    out = json.loads(json.dumps(metadata))
    for step in out["steps"]:
        step.pop("label")
        step["shouldExposeExecPathMsgOnly"] = step.pop("shouldExposExecPathMsgOnly")
        step.update({f"{k}MessageTokenMappings": [] for k in ("failed", "noResult", "passed")})
    return {"versions": [dict(out, apiName=V1)]}


# prepare_approvals_pricing on an org that already has the steps: same graph, so the Connect
# write stores what was there. On an org without them, it reaches the deployed package's order.
built = connect_form(good)
check("replaying the overlay on a built org changes no step or variable",
      apply_overlay(built, overlay, version_api_name=V1) == built)
late = apply_overlay(connect_form(stored_metadata(base_xml)), overlay, version_api_name=V1)
check("adding the overlay later gives the same step order as the build",
      {s["name"]: (s.get("parentStep"), s["sequenceNumber"]) for s in late["versions"][0]["steps"]}
      == {s["name"]: (s.get("parentStep"), s["sequenceNumber"]) for s in good["steps"]})

task, restore = stubbed_task()
start_dir = os.getcwd()
try:
    # CumulusCI reads options before it changes to the repo root, so start from elsewhere.
    os.chdir(tempfile.gettempdir())
    _BaseStub.package = package
    task.logger = logging.getLogger("test_deploy_es_overlay")
    results = {}
    for flag in ("True", "False"):
        task.project_config = types.SimpleNamespace(repo_root=str(OVERLAY_FILE.parents[2]))
        task._init_options({"overlay_file": "datasets/expression_set_overlays/approval_flags.json",
                            "apply_overlay": flag})
        results[flag] = task._get_package_zip("path")
    check("approvals on: the merged package is sent and kept for the read-back",
          mod.package_member(results["True"], PRICING) == merged_xml)
    check("approvals off: the package is byte for byte what it was",
          results["False"] == package and task._deployed_package == package)
finally:
    os.chdir(start_dir)
    restore()

print("\n[promotions] a rebuild that drops the promotions pricing step says so once, and never stops")


def promotions_logs(settings, package_=package):
    """The log of the look alone; ``settings`` is what the org answers, or an exception."""
    task_ = make_task("fail", deployed_rows(), package_)
    task_.project_config = types.SimpleNamespace(repo_root=str(REPO))
    reads = []

    def fake(username, cwd):
        reads.append(username)
        if isinstance(settings, Exception):
            raise settings
        return settings

    real, mod.read_settings = mod.read_settings, fake
    try:
        task_._warn_promotions_step_gone()
    finally:
        mod.read_settings = real
    return task_.logs, reads


FIELD = mod.DEFAULT_LIBRARY_FIELD
logs, reads = promotions_logs({FIELD: mod.PROMOTIONS_LIBRARY})
check("an org that ran the flow: exactly one warning, which names the cure",
      [level for level, _ in logs] == ["WARNING"]
      and "cci flow run prepare_promotions_default" in logs[0][1], logs)
check("…after one read of the settings", len(reads) == 1, reads)
check("a build on a procedure of its own is said to leave no procedure selected, with the recovery",
      "leaves no procedure selected" in logs[0][1] and "unmeasured" not in logs[0][1]
      and all(part in logs[0][1] for part in ("with no procedure selected, run", "resume the build",
                                              "select your own procedure again"))
      and logs[0][1].index("with no procedure selected, run") < logs[0][1].index("resume the build")
      < logs[0][1].index("select your own procedure again"), logs)
check("an org that never ran the flow: one read and nothing printed",
      promotions_logs({"defaultCatalog": "x"}) == ([], ["u@x.test"]))
check("another default library, which the flow did not make: nothing printed",
      promotions_logs({FIELD: "Somebody_Elses"})[0] == [])
logs, _ = promotions_logs(RuntimeError("retrieve failed"))
check("a read that fails is one info line, not a warning and not a stop",
      [level for level, _ in logs] == ["INFO"] and "retrieve failed" in logs[0][1], logs)
other = build_package([f for f in sent if not f.name.startswith(PRICING + ".")])
check("a deploy without the pricing procedure reads nothing",
      promotions_logs({FIELD: mod.PROMOTIONS_LIBRARY}, other) == ([], []))
check("nothing deployed: reads nothing",
      promotions_logs({FIELD: mod.PROMOTIONS_LIBRARY}, None) == ([], []))
promotions_source = (REPO / "tasks" / "rlm_promotions.py").read_text(encoding="utf-8")
check("the library and field names are those of the promotions tasks",
      f'TRANSACTION_LIBRARY = "{mod.PROMOTIONS_LIBRARY}"' in promotions_source
      and f'DEFAULT_LIBRARY_FIELD = "{FIELD}"' in promotions_source)

sys.exit(harness.finish())
