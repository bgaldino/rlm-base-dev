#!/usr/bin/env python3
"""Offline tests for scripts/sf_rest.py and the two toolkit clients built on it (stdlib only; `sf` is replaced)."""
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(REPO / "scripts"),
                str(REPO / "skills" / "constraint-models" / "scripts"), str(REPO / "skills" / "decision-tables" / "scripts"),
                str(REPO / "skills" / "expression-sets" / "scripts"), str(REPO / "skills" / "sfdmu-data-plans" / "scripts")]
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

import sf_rest as m  # noqa: E402
from _harness import Harness  # noqa: E402
import audit_data_plans as audit  # noqa: E402
import sfdmu_product_view as view  # noqa: E402
import cml_tool as cml  # noqa: E402
from decision_tables import _client as dt  # noqa: E402
from expression_sets import _client as es  # noqa: E402

harness = Harness("sf_rest")
check, equal = harness.check, harness.equal

REFUSED = json.dumps([{"errorCode": "INVALID_FIELD", "message": "no such column"}])
EXPIRED = json.dumps([{"errorCode": "INVALID_SESSION_ID", "message": "expired"}])


class FakeSf:
    """Replaces subprocess.run: answers with `answers` in turn (the last one repeats) and records each call."""

    def __init__(self, *answers, variables=None):
        self.answers, self.calls, self.variables = list(answers) or ["{}"], [], variables or {}

    def __call__(self, command, **options):
        self.calls.append((command, options))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        code, out, err = answer if isinstance(answer, tuple) else (0, answer, "")
        return subprocess.CompletedProcess(command, code, out, err)

    def __enter__(self):
        self.real, self.before = subprocess.run, os.environ.get("SF_DISABLE_LOG_FILE")
        subprocess.run = self
        os.environ.pop("SF_DISABLE_LOG_FILE", None)
        os.environ.update(self.variables)
        return self

    def __exit__(self, *_):
        subprocess.run = self.real
        os.environ.pop("SF_DISABLE_LOG_FILE", None)
        if self.before is not None:
            os.environ["SF_DISABLE_LOG_FILE"] = self.before


def error_of(call, kind=m.SfRestError):
    try:
        call()
    except kind as exc:
        return exc
    return None


def sent(method, body=None, **options):
    with FakeSf() as sf:
        m.request(method, "/connect/x", body, target_org="o", **options)
    command, given = sf.calls[0]
    return command, given["input"], given["timeout"]


def test_command():
    url = f"/services/data/v{m.API_VERSION}/connect/x"
    equal("a read sends no body and waits two minutes", sent("GET"),
          (["sf", "api", "request", "rest", url, "-X", "GET", "--target-org", "o"], None, 120))
    equal("the method is upper-cased before it is judged", sent("head")[0][6], "HEAD")
    equal("... so a lower-case read is still a read", sent("head")[1:], (None, 120))
    equal("a write sends its body on stdin and waits ten minutes", sent("PATCH", {"a": "é"}),
          (["sf", "api", "request", "rest", url, "-X", "PATCH", "--target-org", "o", "-b", "-"], json.dumps({"a": "é"}), 600))
    equal("a write without a body sends an empty one, which `sf` wants", sent("DELETE")[1:], ("", 600))
    check("... and still names stdin", sent("DELETE")[0][-2:] == ["-b", "-"])
    equal("a given time limit wins, zero too", (sent("GET", timeout=7)[2], sent("POST", timeout=0)[2]), (7, 0))
    with FakeSf() as sf:
        m.run_sf(["x"])
    check("sf's output is read as text, both streams", sf.calls[0][1]["text"] is True and sf.calls[0][1]["capture_output"] is True)
    with FakeSf() as sf:
        m.request("GET", "//connect/x/", target_org="o")
    equal("a path loses its leading slashes only", sf.calls[0][0][4], url + "/")
    equal("the API version goes into the path", sent("GET", api_version="67.0")[0][4], "/services/data/v67.0/connect/x")


def test_log_file():
    def switch(variables=None, **options):
        with FakeSf(variables=variables) as sf:
            m.run_sf(["org", "list"], **options)
        environment = sf.calls[0][1]["env"]
        check("the rest of the environment is passed on", environment.get("PATH") == os.environ.get("PATH"))
        return environment.get("SF_DISABLE_LOG_FILE")

    equal("sf's log file is off by default", switch(), "true")
    equal("log_file=True leaves it on", switch(log_file=True), None)
    equal("the user's own value is kept", switch({"SF_DISABLE_LOG_FILE": "false"}), "false")
    equal("... with log_file=True as well", switch({"SF_DISABLE_LOG_FILE": "false"}, log_file=True), "false")


def test_no_sf_and_too_slow():
    def text(args, **options):
        with FakeSf(FileNotFoundError()):
            return str(error_of(lambda: m.run_sf(args, **options)))

    start = "The 'sf' CLI was not found on PATH. Install the Salesforce CLI and authenticate to your org ("
    with FakeSf(FileNotFoundError()):
        kind = type(error_of(lambda: m.request("GET", "x", target_org="o", error=es.ExpressionSetClientError)))
    check("a request without `run` raises the caller's error too", kind is es.ExpressionSetClientError)
    equal("no sf: the sign-in command names the org", text(["x", "--target-org", "o"]),
          start + "`sf org login web --alias o`).")
    equal("no sf and no org in the call", text(["x"]), start + "`sf org login web` with the alias you pass as --target-org).")
    equal("no sf and an org option without a value", text(["x", "--target-org"]), text(["x"]))
    equal("no sf, terse", text(["x", "--target-org", "o"], terse=True), start + "`sf org login web --alias <alias>`).")
    with FakeSf(subprocess.TimeoutExpired("sf", 9)):
        exc = error_of(lambda: m.run_sf(["a", "b"], timeout=9))
    equal("too slow", str(exc), "'sf a b' timed out after 9s.")
    check("the cause is kept", isinstance(exc.__cause__, subprocess.TimeoutExpired))


def test_failure_texts():
    def failed(answer, **options):
        with FakeSf(answer):
            return error_of(lambda: m.request("GET", "sobjects/A", target_org="o", **options))

    first = "sf api request GET 'sobjects/A' failed for org 'o'"
    sign_in = " and that you are authenticated (`sf org login web --alias o`)."
    long = "\n\nConfirm the SF CLI alias is correct (this is the *sf* alias, e.g. 'rlm-base__beta', not the CCI alias)" + sign_in
    short = "\n\nConfirm the SF CLI alias is correct (this is the *sf* alias or username, not the CCI alias)" + sign_in
    equal("a refusal: line, code and answer, no sign-in hint", str(failed((1, REFUSED, "warning"))),
          f"{first} [INVALID_FIELD]:\n{REFUSED}")
    equal("an expired session gets the hint", str(failed((1, EXPIRED, ""))), f"{first} [INVALID_SESSION_ID]:\n{EXPIRED}{long}")
    header = json.dumps([{"errorCode": "INVALID_AUTH_HEADER"}])
    equal("... so does a header the platform refuses", str(failed((1, header, ""))), f"{first} [INVALID_AUTH_HEADER]:\n{header}{long}")
    equal("no code: sf's own words and the hint", str(failed((1, "", "No authorization\n"))), f"{first}:\nNo authorization{long}")
    equal("terse: the platform's answer only", str(failed((1, REFUSED, ""), terse=True)), REFUSED)
    equal("terse: no hint for an expired session either", str(failed((1, EXPIRED, ""), terse=True)), EXPIRED)
    equal("terse without a code", str(failed((1, "", "No authorization"), terse=True)), f"{first}:\nNo authorization{short}")
    exc = failed((3, REFUSED, ""))
    equal("the error carries codes, body and exit code", (exc.error_codes, exc.body, exc.returncode), (["INVALID_FIELD"], REFUSED, 3))
    check("has_error_code", exc.has_error_code("INVALID_FIELD") and not exc.has_error_code("X"))
    equal("an error made by hand has empty ones", (m.SfRestError("x").error_codes, m.SfRestError("x").body, m.SfRestError("x").returncode),
          ([], "", None))
    for text, codes in ((None, []), ("", []), ("null", []), ("[1]", []), ('{"errorCode": "A"}', ["A"]),
                        ('[{"errorCode": "A"}, {"x": 1}, 2, {"errorCode": "B"}]', ["A", "B"]), ("<html>", [])):
        equal(f"error codes of {text!r}", m.error_codes(text), codes)


def test_answers():
    def answer(out):
        with FakeSf(out):
            return m.request("GET", "x", target_org="o")

    equal("an object", answer('{"a": 1}'), {"a": 1})
    equal("an empty answer", (answer(""), answer(" \n"), answer(None)), ({}, {}, {}))
    exc = error_of(lambda: answer("<" + "x" * 500))
    check("not JSON: named, with the first 400 characters", str(exc).startswith("Could not parse JSON from 'sf api request rest GET x': ")
          and str(exc).endswith("Raw output (truncated): <" + "x" * 399), str(exc))


def test_dry_run():
    log = []
    with FakeSf() as sf:
        got = m.request("patch", "x", {"a": 1}, target_org="o", dry_run=True, logger=log.append)
        equal("a write is logged, not sent", (got, log, sf.calls), ({}, [f'[dry-run] PATCH /services/data/v{m.API_VERSION}/x {{"a": 1}}'], []))
        m.request("GET", "x", target_org="o", dry_run=True, logger=log.append)
        m.request("HEAD", "x", target_org="o", dry_run=True, logger=log.append)
    equal("a read is sent", (len(sf.calls), len(log)), (2, 1))
    out, err = io.StringIO(), io.StringIO()
    with FakeSf(), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        m.request("POST", "x", target_org="o", dry_run=True)
    equal("without a logger the line goes to stderr", (out.getvalue(), err.getvalue()), ("", f"[dry-run] POST /services/data/v{m.API_VERSION}/x \n"))
    big = {"b": "x" * 300, "a": 1}
    size = len(json.dumps(big))
    equal("a large body by size and keys", m.body_shape(big), f"<{size} bytes> keys=['a', 'b']")
    equal("... with the caller's counts", m.body_shape(big, lambda body: [f"n={len(body)}"]), f"<{size} bytes> keys=['a', 'b']; n=2")
    equal("a body of 200 characters is shown, one of 201 is not", (m.body_shape("x" * 198), m.body_shape("x" * 199)),
          ('"' + "x" * 198 + '"', "<201 bytes>"))
    equal("a long list, and none", (m.body_shape([1] * 200), m.body_shape(None)), ("<600 bytes, list of 200>", ""))


def test_records():
    asked = []

    def pages(*answers):
        rest = list(answers)
        asked.clear()
        return m.records("query?q=x", lambda path: asked.append(path) or rest.pop(0))

    more = f"/services/data/v{m.API_VERSION}/query/01g-2000"
    equal("every page is read", pages({"records": [{"Id": 1}], "done": False, "nextRecordsUrl": more}, {"records": [{"Id": 2}], "done": True}),
          [{"Id": 1}, {"Id": 2}])
    equal("the next page's path loses its version, which request() adds", asked, ["query?q=x", "query/01g-2000"])
    equal("a relative next page", (pages({"records": [], "done": False, "nextRecordsUrl": "/query/2"}, {"records": []}), asked[1]), ([], "query/2"))
    equal("no next page named: stop", pages({"records": [{"Id": 1}], "done": False}), [{"Id": 1}])
    equal("done wins over a next page", pages({"records": [], "done": True, "nextRecordsUrl": more}), [])
    equal("an answer that does not say whether it is done is the last one", pages({"records": [], "nextRecordsUrl": more}), [])
    equal("an answer or a row that is no object is left out", (pages([1]), pages({"records": [1, {"Id": 2}]})), ([], [{"Id": 2}]))


def test_transport():
    with FakeSf('{"records": [{"Id": 1}], "done": true}') as sf:
        org = m.Transport("o", "67.0")
        equal("soql gives the records", org.soql("SELECT Id FROM A WHERE N = 'b c'"), [{"Id": 1}])
        org.sobject("PATCH", "A", "01", {"b": 1})
        org.sobject("POST", "A", body={"b": 1})
        org.connect("GET", "connect/y")
    start = "/services/data/v67.0/"
    equal("each path, with org and version", [call[0][4] for call in sf.calls],
          [start + "query?q=SELECT%20Id%20FROM%20A%20WHERE%20N%20%3D%20%27b%20c%27", start + "sobjects/A/01", start + "sobjects/A", start + "connect/y"])
    check("every call names the org", all(call[0][8] == "o" for call in sf.calls))
    with FakeSf((1, REFUSED, "")) as sf:
        equal("its options reach the request", str(error_of(lambda: m.Transport("o", terse=True, log_file=True).soql("x"))), REFUSED)
    check("... the log switch too", "SF_DISABLE_LOG_FILE" not in sf.calls[0][1]["env"])


def test_the_two_clients():
    """What differs between the toolkits stays as it was before they shared this helper."""
    for client, kind, terse in ((es, es.ExpressionSetClientError, False), (dt, dt.DecisionTableClientError, True)):
        name = client.__name__.split(".")[1]
        check(f"{name}: its error is an SfRestError of its own", issubclass(kind, m.SfRestError) and kind is not m.SfRestError)
        with FakeSf((1, EXPIRED, "")) as sf:
            exc = error_of(lambda: client.Transport("o").connect("GET", "x"), kind)
        equal(f"{name}: an expired session", str(exc) == EXPIRED, terse)
        equal(f"{name}: sf's log file", sf.calls[0][1]["env"].get("SF_DISABLE_LOG_FILE"), None if terse else "true")
        for answer, what in ((FileNotFoundError(), "no sf"), (subprocess.TimeoutExpired("sf", 1), "too slow"), ("<html>", "not JSON")):
            with FakeSf(answer):
                check(f"{name}: {what} is its own error", type(error_of(lambda: client.Transport("o").connect("GET", "x"), kind)) is kind)
        with FakeSf(FileNotFoundError()):
            equal(f"{name}: no sf, the org is named", "--alias o`" in str(error_of(lambda: client.Transport("o").connect("GET", "x"), kind)), not terse)
        with FakeSf((1, "", "x")):
            equal(f"{name}: words for the alias", "alias or username" in str(error_of(lambda: client.Transport("o").connect("GET", "x"), kind)), terse)
        with FakeSf('{"records": [{"Id": 1}], "done": true}') as sf:
            client.Transport("o").connect("POST", "x", timeout=7)
            equal(f"{name}: soql gives the records", client.Transport("o").soql("SELECT A B"), [{"Id": 1}])
        equal(f"{name}: a given time limit arrives", sf.calls[0][1]["timeout"], 7)
        equal(f"{name}: a query's path is quoted", sf.calls[1][0][4], "/services/data/v%s/query?q=SELECT%%20A%%20B" % m.API_VERSION)
        equal(f"{name}: the API version of the helper", client.DEFAULT_API_VERSION, m.API_VERSION)
        with FakeSf() as sf:
            org = client.Transport("o", api_version="67.0")
            org.soql("SELECT A"), org.connect("GET", "x")
        check(f"{name}: another API version reaches a query and a request",
              all(call[0][4].startswith("/services/data/v67.0/") for call in sf.calls), sf.calls)
    versions = {"versions": [{"steps": [1] * 90, "variables": [2]}, 7], "parameters": [1] * 40}
    log = []
    es.Transport("o", dry_run=True, logger=log.append).connect("PATCH", "x", versions)
    dt.Transport("o", dry_run=True, logger=log.append).connect("PATCH", "x", versions)
    check("expression sets: the dry run counts steps and variables", log[0].endswith("; versions[0]: 90 step(s), 1 variable(s)"), log[0])
    check("decision tables: the dry run counts parameters", log[1].endswith("; parameters=40"), log[1])


def test_the_model_blob():
    """Not JSON, so cml_tool.py reads it with run_sf."""
    with FakeSf('{"records": [{"Id": "D"}], "done": true}', "say \"hi\"\n\n") as sf:
        text = cml.read_model(m.Transport("o"), {"ApiName": "V", "VersionNumber": 1})
    command, options = sf.calls[-1]
    equal("the text comes back as it is, without the newline that sf adds", text, 'say "hi"\n')
    equal("the call", (command, options["timeout"]), (["sf", "api", "request", "rest", f"/services/data/v{m.API_VERSION}/sobjects/"
          "ExpressionSetDefinitionVersion/D/ConstraintModel", "--target-org", "o"], 120))


def test_the_three_scripts():
    """Each keeps the form of the toolkit it used before: which log switch, and which text for an expired session."""
    out = io.StringIO()
    for name, call, terse in (
            ("cml_tool", lambda: cml.main(["size", "--target-org", "o"]), False),
            ("sfdmu_product_view", lambda: view.main(["capture", "--target-org", "o", "--shape", "qb", "--sku", "S", "--out", os.devnull]), True),
            ("audit_data_plans", lambda: audit.main(["audit", "--target-org", "o"]), True)):
        out.seek(0), out.truncate()
        with FakeSf((1, EXPIRED, "")) as sf, contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            code = call()
        equal(f"{name}: an expired session ends with exit code 2", code, 2)
        equal(f"{name}: with its text", ("sf api request GET" in out.getvalue(), EXPIRED in out.getvalue()), (not terse, True))
        equal(f"{name}: with its log switch", {call[1]["env"].get("SF_DISABLE_LOG_FILE") for call in sf.calls}, {None if terse else "true"})


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
