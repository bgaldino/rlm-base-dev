#!/usr/bin/env python3
"""Offline tests for scripts/dpe (list, describe, run). The sf CLI is faked; no org is touched.

    python tests/test_dpe_scripts.py
"""
import io
import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from _harness import Harness  # noqa: E402

from scripts.dpe import _dpe, list_dpe, run_dpe  # noqa: E402
from scripts.dpe import describe_dpe, deploy_dpe  # noqa: E402

harness = Harness("dpe")
check = harness.check

XML = """<?xml version="1.0" encoding="UTF-8"?>
<BatchCalcJobDefinition xmlns="http://soap.sforce.com/2006/04/metadata">
  <aggregates><fields><aggregateFunction>Sum</aggregateFunction><alias>Total</alias>
    <sourceFieldName>Amount</sourceFieldName></fields><groupBy>AccountId</groupBy>
    <name>Agg</name><sourceName>Src</sourceName></aggregates>
  <datasources><name>Src</name><sourceName>Contact</sourceName><type>StandardObject</type></datasources>
  <joins><name>J</name><primarySourceName>Agg</primarySourceName><secondarySourceName>Src</secondarySourceName></joins>
  <processType>ContextService</processType><status>Active</status>
</BatchCalcJobDefinition>"""


class FakeSf:
    """Replaces _dpe.run_sf; returns canned results keyed by a substring of the joined args."""

    def __init__(self, responses):
        self.responses, self.calls = responses, []

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        joined = " ".join(args)
        for key, val in self.responses:
            if key in joined:
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(f"unexpected sf call: {joined}")


def with_fake(fake, fn):
    orig = _dpe.run_sf
    _dpe.run_sf = fake
    try:
        return fn()
    finally:
        _dpe.run_sf = orig


def test_check_name():
    check("identifier accepted", _dpe.check_name("Create_Usage_Summary_v4") == "Create_Usage_Summary_v4")
    for bad in ("x'; DROP", "a b", "", "../x", "1abc"):
        try:
            _dpe.check_name(bad)
            check(f"rejects {bad!r}", False)
        except _dpe.DpeError:
            check(f"rejects {bad!r}", True)


def test_summarize():
    s = _dpe.summarize_definition(XML)
    check("status and process type", (s["status"], s["processType"]) == ("Active", "ContextService"))
    kinds = {n["name"]: n for n in s["nodes"]}
    check("three nodes", len(s["nodes"]) == 3)
    check("join reads both inputs", kinds["J"]["sources"] == ["Agg", "Src"])
    check("aggregate detail", "Sum(Amount)->Total" in kinds["Agg"]["detail"] and "AccountId" in kinds["Agg"]["detail"])
    check("describe prints the graph", "[join] J <- Agg, Src" in describe_dpe.describe(XML))


def test_list_hides_templates():
    rows = [{"Name": "A", "IsTemplate": True}, {"Name": "B", "IsTemplate": False}]
    fake = FakeSf([("BatchCalcJobDefinitionView", {"records": rows})])
    got = with_fake(fake, lambda: list_dpe.list_definitions("org"))
    check("templates hidden by default", [r["Name"] for r in got] == ["B"])
    got = with_fake(fake, lambda: list_dpe.list_definitions("org", True))
    check("--all shows templates", len(got) == 2)
    check("target org passed, never a token", all("--target-org" in c[0] and "access" not in " ".join(c[0]).lower()
                                                  for c in fake.calls))


class FakeRest:
    """Replaces _dpe.rest; records (method, path, body) and returns a canned reply."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, method, path, org, body=None, **kw):
        self.calls.append((method, path, body))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def with_rest(fake, fn):
    orig = _dpe.rest
    _dpe.rest = fake
    try:
        return fn()
    finally:
        _dpe.rest = orig


def test_run_start_and_poll():
    ok = [{"isSuccess": True, "outputValues": {"batchJobId": "0lM000000000001AAA"}}]
    fake = FakeRest(ok)
    jid = with_rest(fake, lambda: run_dpe.start("My_Def", {"k": "v"}, "org"))
    check("job id returned", jid == "0lM000000000001AAA")
    check("body carries inputs", '"inputs"' in json.dumps(fake.calls[0][2]) and fake.calls[0][0] == "POST")
    for label, reply in (("rejected run", [{"isSuccess": False, "errors": ["no"]}]),
                         ("missing job id", [{"isSuccess": True, "outputValues": {}}])):
        try:
            with_rest(FakeRest(reply), lambda: run_dpe.start("My_Def", {}, "org"))
            check(f"{label} raises", False)
        except _dpe.DpeError:
            check(f"{label} raises", True)

    seq = iter([{"records": [{"Status": "InProgress"}]}, {"records": [{"Status": "Completed"}]}])

    class Seq(FakeSf):
        def __call__(self, args, **kw):
            return next(seq)

    job = with_fake(Seq([]), lambda: _dpe.poll_batch_job("0lM000000000001AAA", "org", sleep=lambda s: None))
    check("poll stops at terminal status", job["Status"] == "Completed")

    t = iter(range(0, 1000, 100))
    stuck = FakeSf([("BatchJob", {"records": [{"Status": "Queued"}]})])
    try:
        with_fake(stuck, lambda: _dpe.poll_batch_job("0lM000000000001AAA", "org", timeout_s=250,
                                                      sleep=lambda s: None, now=lambda: next(t)))
        check("poll times out", False)
    except _dpe.DpeError as exc:
        check("poll times out", "not terminal" in str(exc))
    try:
        _dpe.poll_batch_job("x' OR '1'='1", "org")
        check("job id validated", False)
    except _dpe.DpeError:
        check("job id validated", True)


def _with_subprocess(proc, fn):
    orig = subprocess.run
    subprocess.run = lambda *a, **k: proc
    try:
        return fn()
    finally:
        subprocess.run = orig


def _proc(rc, out="", err=""):
    return subprocess.CompletedProcess(["sf"], rc, out, err)


def test_rest_and_error_text():
    got = _with_subprocess(_proc(0, '{"a": 1}'), lambda: _dpe.rest("GET", "x", "org"))
    check("rest returns the body", got == {"a": 1})
    cases = [
        ("REST error array", '[{"errorCode":"MISSING_RECORD","message":"Action name not found: X"}]', "",
         "MISSING_RECORD: Action name not found: X"),
        ("action error", '[{"actionName":"X","errors":[{"statusCode":"INVALID","message":"bad"}],"isSuccess":false}]',
         "", "INVALID: bad"),
        ("stderr noise filtered", "", " ›   Warning: @salesforce/cli update available from 1 to 2\nreal failure", "real failure"),
    ]
    for label, out, err, want in cases:
        try:
            _with_subprocess(_proc(1, out, err), lambda: _dpe.rest("POST", "x", "org", {}))
            check(label, False)
        except _dpe.DpeError as exc:
            check(label, want in str(exc) and "update available" not in str(exc))
    try:
        _with_subprocess(_proc(0, "not json"), lambda: _dpe.rest("GET", "x", "org"))
        check("non-JSON success raises", False)
    except _dpe.DpeError:
        check("non-JSON success raises", True)


def test_inputs_and_not_found_hint():
    reply = {"inputs": [{"name": "waitingPeriod", "type": "DOUBLE", "required": False}]}
    got = with_rest(FakeRest(reply), lambda: _dpe.action_inputs("My_Def", "org"))
    check("action inputs mapped", got == [{"name": "waitingPeriod", "type": "DOUBLE", "required": False}])
    err = FakeRest(_dpe.DpeError("POST x failed: MISSING_RECORD: Action name not found: My_Def"))
    buf = io.StringIO()
    old, sys.stderr = sys.stderr, buf
    try:
        rc = with_rest(err, lambda: run_dpe.main(["--target-org", "o", "--name", "My_Def", "--confirm"]))
    finally:
        sys.stderr = old
    check("not-found exits 1 with the ACTIVE hint", rc == 1 and "ACTIVE" in buf.getvalue())


def test_describe_bad_xml():
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as fh:
        fh.write("<a><b></a>")
    buf = io.StringIO()
    old, sys.stderr = sys.stderr, buf
    try:
        rc = describe_dpe.main(["--file", fh.name])
    finally:
        sys.stderr = old
        os.unlink(fh.name)
    check("malformed XML is an error, not a traceback", rc == 1 and "ERROR" in buf.getvalue())


def test_run_requires_confirm():
    fake = FakeSf([])
    rc = with_fake(fake, lambda: run_dpe.main(["--target-org", "o", "--name", "My_Def"]))
    check("no --confirm means no sf call", rc == 0 and fake.calls == [])


def test_set_status():
    check("flips Active to Inactive", "<status>Inactive</status>" in deploy_dpe.set_status(XML, "Inactive")
          and "<status>Active</status>" not in deploy_dpe.set_status(XML, "Inactive"))
    bare = XML.replace("<status>Active</status>", "")
    check("adds a missing status", deploy_dpe.set_status(bare, "Active").count("<status>Active</status>") == 1)
    for bad in (lambda: deploy_dpe.set_status(XML, "Bogus"), lambda: deploy_dpe.set_status("<x/>", "Active")):
        try:
            bad()
            check("bad input rejected", False)
        except _dpe.DpeError:
            check("bad input rejected", True)


class _Cycle:
    """Stubs the three org-touching calls of deploy_dpe and records the deployed statuses."""

    def __init__(self, live, fail_on=None):
        self.live, self.fail_on, self.deployed = live, fail_on, []

    def run(self, fn):
        import tempfile
        from pathlib import Path
        saved = (deploy_dpe.live_state, _dpe.retrieve_definition, deploy_dpe.deploy_xml)
        me = self

        def state(name, org):
            return me.live

        def retrieve(name, org, out):
            out = Path(out)
            out.mkdir(parents=True, exist_ok=True)
            f = out / f"{name}.batchCalcJobDefinition"
            f.write_text(XML, encoding="utf-8")
            return f

        def deploy(name, xml, org, work):
            status = "Active" if "<status>Active</status>" in xml else "Inactive"
            me.deployed.append(status)
            if me.fail_on and len(me.deployed) == me.fail_on:
                raise _dpe.DpeError("formula error")
            me.live = status == "Active"

        deploy_dpe.live_state, _dpe.retrieve_definition, deploy_dpe.deploy_xml = state, retrieve, deploy
        try:
            with tempfile.TemporaryDirectory() as td:
                return fn(Path(td))
        finally:
            deploy_dpe.live_state, _dpe.retrieve_definition, deploy_dpe.deploy_xml = saved


def test_deploy_cycle():
    c = _Cycle(live=True)
    out = c.run(lambda td: deploy_dpe.deploy_cycle("My_Def", XML, "org", work_root=td))
    check("active definition: deactivate then activate", c.deployed == ["Inactive", "Active"] and "Active" in out)
    c = _Cycle(live=None)
    c.run(lambda td: deploy_dpe.deploy_cycle("My_Def", XML, "org", work_root=td))
    check("new definition: one deploy, no backup", c.deployed == ["Active"])
    c = _Cycle(live=False)
    c.run(lambda td: deploy_dpe.deploy_cycle("My_Def", XML, "org", work_root=td))
    check("inactive definition is not deactivated first", c.deployed == ["Active"])
    c = _Cycle(live=True)
    c.run(lambda td: deploy_dpe.deploy_cycle("My_Def", XML, "org", keep_inactive=True, work_root=td))
    check("--keep-inactive stops at Inactive", c.deployed == ["Inactive", "Inactive"] and c.live is False)
    c = _Cycle(live=True, fail_on=2)
    try:
        c.run(lambda td: deploy_dpe.deploy_cycle("My_Def", XML, "org", work_root=td))
        check("rejected deploy raises", False)
    except _dpe.DpeError as exc:
        check("rejected deploy raises with restore note", "restored" in str(exc))
    check("failure restores the previous definition active", c.deployed == ["Inactive", "Active", "Active"] and c.live is True)


def test_failure_summary():
    env = {"result": {"details": {"componentFailures": [{"fullName": "A", "problem": "bad element"}]}}}
    check("names the failed component and cause", _dpe._failure_summary(env) == "A: bad element")
    one = {"result": {"details": {"componentFailures": {"fullName": "B", "problem": "p"}}}}
    check("accepts a single failure object", _dpe._failure_summary(one) == "B: p")
    check("empty when there is no deploy detail", _dpe._failure_summary({"message": "x"}) == "")


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
